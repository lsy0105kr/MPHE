#include "experiment_data.h"
#include "openfhe.h"
#include "cryptocontext-ser.h"
#include "scheme/ckksrns/ckksrns-ser.h"
#include "ciphertext-ser.h"
#include "key/key-ser.h"
#include <nlohmann/json.hpp>
#include <fstream>
#include <filesystem>
#include <set>
#include <sstream>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <exception>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace mphe {
namespace {

using namespace lbcrypto;
using Context = CryptoContext<DCRTPoly>;
using Encrypted = Ciphertext<DCRTPoly>;
using Clock = std::chrono::steady_clock;
using PartyKey = KeyPair<DCRTPoly>;
using EvalSumMap = std::shared_ptr<std::map<std::uint32_t, EvalKey<DCRTPoly>>>;

struct Party {
    std::string name;
    PartyKey key;
};

struct TreeStats {
    std::size_t joins{0};
    std::size_t levels{0};
};

Context MakeContext(std::uint32_t batch_size = kSlots, bool score_pre = false) {
    CCParams<CryptoContextCKKSRNS> parameters;
    parameters.SetBatchSize(batch_size);
    parameters.SetMultiplicativeDepth(3);
    parameters.SetScalingModSize(50);
    parameters.SetSecurityLevel(HEStd_128_classic);
    if (score_pre) parameters.SetPREMode(INDCPA);
    auto context = GenCryptoContext(parameters);
    context->Enable(PKE);
    context->Enable(KEYSWITCH);
    context->Enable(LEVELEDSHE);
    context->Enable(ADVANCEDSHE);
    context->Enable(MULTIPARTY);
    if (score_pre) context->Enable(PRE);
    return context;
}

template <class T, class Join>
std::pair<T, TreeStats> BalancedTree(std::vector<T> nodes, Join join) {
    if (nodes.empty()) throw std::runtime_error("Cannot combine an empty contribution list");
    TreeStats stats;
    while (nodes.size() > 1) {
        std::vector<T> next;
        next.reserve((nodes.size() + 1) / 2);
        for (std::size_t i = 0; i + 1 < nodes.size(); i += 2) {
            next.push_back(join(nodes[i], nodes[i + 1]));
            ++stats.joins;
        }
        if (nodes.size() % 2 != 0) next.push_back(nodes.back());
        nodes = std::move(next);
        ++stats.levels;
    }
    return {std::move(nodes.front()), stats};
}

void ValidatePublicContribution(const Context& context, const PublicKey<DCRTPoly>& base,
                                const PublicKey<DCRTPoly>& contribution, const std::string& name) {
    if (!contribution || contribution->GetCryptoContext() != context)
        throw std::runtime_error(name + " public key uses a different or missing context");
    const auto& base_elements = base->GetPublicElements();
    const auto& contribution_elements = contribution->GetPublicElements();
    // In the v1.6.1 CKKS public key representation, element 1 is the common a.
    if (base_elements.size() < 2 || contribution_elements.size() < 2 ||
        !(base_elements[1] == contribution_elements[1]))
        throw std::runtime_error(name + " public key contribution does not share pk_A's common a");
}

struct JointKeys {
    std::vector<Party> parties;
    PublicKey<DCRTPoly> public_key;
    std::string tag;
    TreeStats public_tree;
};

JointKeys GenerateJointPublicKeys(const Context& context, const std::vector<std::string>& companies,
                                  const std::string& key_tag = {}) {
    std::vector<Party> parties;
    parties.reserve(companies.size());
    parties.push_back({companies.at(0), context->KeyGen()});
    if (!parties.front().key.good()) throw std::runtime_error("Company " + companies.front() + " key generation failed");
    const auto base_public_key = parties.front().key.publicKey;

    std::vector<PublicKey<DCRTPoly>> public_contributions{base_public_key};
    for (std::size_t i = 1; i < companies.size(); ++i) {
        const auto& label = companies[i];
        auto key = context->MultipartyKeyGen(base_public_key, false, true);
        if (!key.good()) throw std::runtime_error("Company " + label + " key generation failed");
        parties.push_back({label, std::move(key)});
        const auto& contribution = parties.back().key.publicKey;
        ValidatePublicContribution(context, base_public_key, contribution, parties.back().name);
        public_contributions.push_back(contribution);
    }

    auto [joint_public_key, public_tree] = BalancedTree(
        std::move(public_contributions), [&](const auto& lhs, const auto& rhs) {
            return context->MultiAddPubKeys(lhs, rhs, key_tag);
        });
    const auto tag = joint_public_key->GetKeyTag();
    if (joint_public_key->GetCryptoContext() != context)
        throw std::runtime_error("Joint public key uses a different context");
    if (joint_public_key->GetPublicElements().size() < 2 ||
        !(joint_public_key->GetPublicElements()[1] == base_public_key->GetPublicElements()[1]))
        throw std::runtime_error("Joint public key does not retain pk_A's common a");
    return {std::move(parties), std::move(joint_public_key), tag, public_tree};
}

// sum_keys: joint EvalSum keys for the 512-slot inner product. rotations: joint rotation keys for packed layouts.
JointKeys GenerateJointKeys(const Context& context, std::size_t count, std::ostream& log = std::cout,
                            bool sum_keys = true, const std::vector<std::int32_t>& rotations = {}) {
    std::vector<std::string> companies;
    companies.reserve(count);
    for (std::size_t i = 0; i < count; ++i) companies.push_back(CompanyName(i));
    auto keys = GenerateJointPublicKeys(context, companies);
    const auto& parties = keys.parties;
    const auto& tag = keys.tag;

    std::vector<EvalKey<DCRTPoly>> switch_contributions;
    switch_contributions.reserve(count);
    switch_contributions.push_back(context->KeySwitchGen(parties[0].key.secretKey, parties[0].key.secretKey));
    for (std::size_t i = 1; i < count; ++i) {
        switch_contributions.push_back(context->MultiKeySwitchGen(
            parties[i].key.secretKey, parties[i].key.secretKey, switch_contributions.front()));
    }
    auto [joint_switch_key, switch_tree] = BalancedTree(
        std::move(switch_contributions), [&](const auto& lhs, const auto& rhs) {
            return context->MultiAddEvalKeys(lhs, rhs, tag);
        });

    EvalSumMap joint_sum_keys;
    TreeStats sum_tree;
    if (sum_keys) {
        context->EvalSumKeyGen(parties[0].key.secretKey);
        auto base_sum_keys = std::make_shared<std::map<std::uint32_t, EvalKey<DCRTPoly>>>(
            context->GetEvalSumKeyMap(parties[0].key.secretKey->GetKeyTag()));
        std::vector<EvalSumMap> sum_contributions{base_sum_keys};
        for (std::size_t i = 1; i < count; ++i) {
            sum_contributions.push_back(context->MultiEvalSumKeyGen(parties[i].key.secretKey, base_sum_keys, tag));
        }
        auto joined = BalancedTree(
            std::move(sum_contributions), [&](const auto& lhs, const auto& rhs) {
                return context->MultiAddEvalSumKeys(lhs, rhs, tag);
            });
        joint_sum_keys = joined.first;
        sum_tree = joined.second;
        context->InsertEvalSumKey(joint_sum_keys);
        context->ClearEvalSumKeys(parties[0].key.secretKey->GetKeyTag());
    }
    if (!rotations.empty()) {
        // Same shared-a flow as the sum keys: A generates, the others extend A's keys, contributions are added.
        context->EvalAtIndexKeyGen(parties[0].key.secretKey, rotations);
        auto base_rotation_keys = std::make_shared<std::map<std::uint32_t, EvalKey<DCRTPoly>>>(
            context->GetEvalAutomorphismKeyMap(parties[0].key.secretKey->GetKeyTag()));
        std::vector<EvalSumMap> rotation_contributions{base_rotation_keys};
        for (std::size_t i = 1; i < count; ++i) {
            rotation_contributions.push_back(
                context->MultiEvalAtIndexKeyGen(parties[i].key.secretKey, base_rotation_keys, rotations, tag));
        }
        auto joined = BalancedTree(
            std::move(rotation_contributions), [&](const auto& lhs, const auto& rhs) {
                return context->MultiAddEvalAutomorphismKeys(lhs, rhs, tag);
            });
        for (const auto& [index, eval_key] : *joined.first) {
            (void)index;
            if (eval_key->GetKeyTag() != tag)
                throw std::runtime_error("Final rotation key tag does not match the joint public key");
        }
        context->InsertEvalAutomorphismKey(joined.first, tag);
        context->ClearEvalAutomorphismKeys(parties[0].key.secretKey->GetKeyTag());
    }

    std::vector<EvalKey<DCRTPoly>> mult_contributions;
    mult_contributions.reserve(count);
    for (const auto& party : parties)
        mult_contributions.push_back(context->MultiMultEvalKey(party.key.secretKey, joint_switch_key, tag));
    auto [joint_mult_key, mult_tree] = BalancedTree(
        std::move(mult_contributions), [&](const auto& lhs, const auto& rhs) {
            return context->MultiAddEvalMultKeys(lhs, rhs, tag);
        });
    context->InsertEvalMultKey({joint_mult_key});

    if (joint_switch_key->GetKeyTag() != tag || joint_mult_key->GetKeyTag() != tag)
        throw std::runtime_error("Final evaluation-key tag does not match the joint public key");
    if (joint_sum_keys) for (const auto& [index, eval_key] : *joint_sum_keys) {
        (void)index;
        if (eval_key->GetKeyTag() != tag)
            throw std::runtime_error("Final evaluation-sum key tag does not match the joint public key");
    }
    log << "Public-key tree joins=" << keys.public_tree.joins << " levels=" << keys.public_tree.levels << '\n';
    log << "Eval-key trees switch=" << switch_tree.joins << '/' << switch_tree.levels
              << " sum=" << sum_tree.joins << '/' << sum_tree.levels
              << " mult=" << mult_tree.joins << '/' << mult_tree.levels << '\n';
    return keys;
}

Encrypted EncryptVector(const Context& context, const PublicKey<DCRTPoly>& joint_public_key,
                        const Embedding& values) {
    return context->Encrypt(joint_public_key,
                            context->MakeCKKSPackedPlaintext(values, 1, 0, nullptr, kSlots));
}

double Milliseconds(Clock::duration duration) {
    return std::chrono::duration<double, std::milli>(duration).count();
}

#include "worker.h"

}  // namespace
}  // namespace mphe

int main(int argc, char** argv) {
    try {
        return mphe::RunWorker(argc, argv);
    } catch (const std::exception& error) {
        std::cerr << "Worker failed: " << error.what() << '\n';
        return 1;
    }
}
