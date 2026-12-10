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

struct EnrolledTemplate {
    std::string name;
    std::size_t owner;
    bool representative;
    Embedding values;
};

struct TreeStats {
    std::size_t joins{0};
    std::size_t levels{0};
};

Context MakeContext(std::uint32_t batch_size = kSlots) {
    CCParams<CryptoContextCKKSRNS> parameters;
    parameters.SetBatchSize(batch_size);
    parameters.SetMultiplicativeDepth(3);
    parameters.SetScalingModSize(50);
    parameters.SetSecurityLevel(HEStd_128_classic);
    auto context = GenCryptoContext(parameters);
    context->Enable(PKE);
    context->Enable(KEYSWITCH);
    context->Enable(LEVELEDSHE);
    context->Enable(ADVANCEDSHE);
    context->Enable(MULTIPARTY);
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

// sum_keys: joint EvalSum keys for the 512-slot inner product. rotations: joint rotation keys for packed layouts.
JointKeys GenerateJointKeys(const Context& context, std::size_t count, std::ostream& log = std::cout,
                            bool sum_keys = true, const std::vector<std::int32_t>& rotations = {}) {
    std::vector<Party> parties;
    parties.reserve(count);
    parties.push_back({"A", context->KeyGen()});
    if (!parties.front().key.good()) throw std::runtime_error("Company A key generation failed");
    const auto base_public_key = parties.front().key.publicKey;

    std::vector<PublicKey<DCRTPoly>> public_contributions{base_public_key};
    for (std::size_t i = 1; i < count; ++i) {
        const auto label = CompanyName(i);
        auto key = context->MultipartyKeyGen(base_public_key, false, true);
        if (!key.good()) throw std::runtime_error(std::string("Company ") + label + " key generation failed");
        parties.push_back({label, std::move(key)});
        const auto& contribution = parties.back().key.publicKey;
        ValidatePublicContribution(context, base_public_key, contribution, parties.back().name);
        public_contributions.push_back(contribution);
    }

    auto [joint_public_key, public_tree] = BalancedTree(
        std::move(public_contributions), [&](const auto& lhs, const auto& rhs) {
            return context->MultiAddPubKeys(lhs, rhs);
        });
    const auto tag = joint_public_key->GetKeyTag();
    if (joint_public_key->GetCryptoContext() != context)
        throw std::runtime_error("Joint public key uses a different context");
    if (joint_public_key->GetPublicElements().size() < 2 ||
        !(joint_public_key->GetPublicElements()[1] == base_public_key->GetPublicElements()[1]))
        throw std::runtime_error("Joint public key does not retain pk_A's common a");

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
    log << "Public-key tree joins=" << public_tree.joins << " levels=" << public_tree.levels << '\n';
    log << "Eval-key trees switch=" << switch_tree.joins << '/' << switch_tree.levels
              << " sum=" << sum_tree.joins << '/' << sum_tree.levels
              << " mult=" << mult_tree.joins << '/' << mult_tree.levels << '\n';
    return {std::move(parties), std::move(joint_public_key), tag, public_tree};
}

Encrypted EncryptVector(const Context& context, const PublicKey<DCRTPoly>& joint_public_key,
                        const Embedding& values) {
    return context->Encrypt(joint_public_key,
                            context->MakeCKKSPackedPlaintext(values, 1, 0, nullptr, kSlots));
}

std::vector<Encrypted> EvaluateMatches(const Context& context, const Encrypted& query,
                                       const std::vector<Encrypted>& templates) {
    std::vector<Encrypted> matches;
    matches.reserve(templates.size());
    for (const auto& enrolled : templates)
        matches.push_back(context->EvalInnerProduct(query, enrolled, kSlots));
    return matches;
}

std::vector<double> FuseScores(const Context& context, const std::vector<Encrypted>& matches,
                               const std::vector<Party>& parties) {
    std::vector<std::vector<Encrypted>> partials(parties.size());
    for (std::size_t p = 0; p < parties.size(); ++p) {
        partials[p] = p == 0 ? context->MultipartyDecryptLead(matches, parties[p].key.secretKey)
                             : context->MultipartyDecryptMain(matches, parties[p].key.secretKey);
    }
    std::vector<double> scores;
    scores.reserve(matches.size());
    for (std::size_t i = 0; i < matches.size(); ++i) {
        std::vector<Encrypted> one_score;
        one_score.reserve(parties.size());
        for (std::size_t p = 0; p < parties.size(); ++p) one_score.push_back(partials[p][i]);
        Plaintext score;
        const auto result = context->MultipartyDecryptFusion(one_score, &score);
        if (!result.isValid || !score)
            throw std::runtime_error("Multiparty decryption failed for template index " + std::to_string(i));
        scores.push_back(score->GetCKKSPackedValue().at(0).real());
    }
    return scores;
}

double Milliseconds(Clock::duration duration) {
    return std::chrono::duration<double, std::milli>(duration).count();
}

const char* Decision(bool allow) { return allow ? "allow" : "reject"; }

std::vector<Query> MakeQueries(const std::vector<Embedding>& representatives, const Embedding& unknown) {
    std::vector<Query> queries;
    for (std::size_t i = 0; i < representatives.size(); ++i) {
        const std::string name = "company-" + std::to_string(i + 1) + "-like";
        queries.push_back({name, MixWithUnknown(representatives[i], unknown), true, static_cast<int>(i)});
    }
    queries.push_back({"unregistered", unknown, false, -1});
    return queries;
}

bool RunExperiment(const Context& context, const JointKeys& joint,
                   const std::vector<EnrolledTemplate>& templates,
                   const std::vector<Encrypted>& encrypted_templates,
                   const std::vector<Query>& queries) {
    std::cout << "\nTemplates=" << templates.size() << " (" << templates.size() / joint.parties.size()
              << " per company)\n";
    bool passed = true;
    double max_error = 0.0;
    Clock::duration total_match{};
    Clock::duration total_decrypt{};
    for (const auto& query : queries) {
        std::cout << "\nQuery " << query.name << '\n';
        const auto encrypted_query = EncryptVector(context, joint.public_key, query.values);
        const auto start_match = Clock::now();
        const auto matches = EvaluateMatches(context, encrypted_query, encrypted_templates);
        const auto start_decrypt = Clock::now();
        const auto ckks_scores = FuseScores(context, matches, joint.parties);
        const auto end_decrypt = Clock::now();
        const auto match_time = start_decrypt - start_match;
        const auto decrypt_time = end_decrypt - start_decrypt;
        total_match += match_time;
        total_decrypt += decrypt_time;

        double plain_best = -std::numeric_limits<double>::infinity();
        double ckks_best = -std::numeric_limits<double>::infinity();
        bool query_passed = true;
        for (std::size_t i = 0; i < templates.size(); ++i) {
            const auto& enrolled = templates[i];
            const double plain = PlainScore(query.values, enrolled.values);
            const double ckks = ckks_scores[i];
            const double expected_score = query.expected_owner == static_cast<int>(enrolled.owner) &&
                                                  enrolled.representative
                                              ? 0.8
                                              : 0.0;
            const bool finite = std::isfinite(ckks);
            const double error = finite ? std::abs(ckks - plain) : std::numeric_limits<double>::infinity();
            plain_best = std::max(plain_best, plain);
            ckks_best = std::max(ckks_best, ckks);
            max_error = std::max(max_error, error);
            query_passed &= finite && error <= kMaxError && std::abs(plain - expected_score) <= kMaxError;
            std::cout << "  " << enrolled.name << " fp64=" << plain << " ckks=" << ckks
                      << " abs_error=" << error << '\n';
        }
        const bool plain_allow = plain_best >= kThreshold;
        const bool ckks_allow = ckks_best >= kThreshold;
        query_passed &= plain_allow == query.expected_allow && ckks_allow == query.expected_allow;
        passed &= query_passed;
        std::cout << "  decision fp64=" << Decision(plain_allow) << " ckks=" << Decision(ckks_allow)
                  << " expected=" << Decision(query.expected_allow) << ' '
                  << (query_passed ? "PASS" : "FAIL") << '\n';
        std::cout << "  match_ms=" << Milliseconds(match_time)
                  << " joint_decrypt_ms=" << Milliseconds(decrypt_time) << '\n';
    }
    std::cout << "Summary parties=" << joint.parties.size() << " templates=" << templates.size()
              << " comparisons=" << templates.size() * queries.size() << " max_abs_error=" << max_error
              << " match_total_ms=" << Milliseconds(total_match)
              << " joint_decrypt_total_ms=" << Milliseconds(total_decrypt) << ' '
              << (passed ? "PASS" : "FAIL") << '\n';
    return passed;
}

bool RunProfile(const Context& context, const JointKeys& joint, std::size_t templates_per_company) {
    const auto count = joint.parties.size();
    const std::size_t template_count = count * templates_per_company;
    const auto unknown = WalshVector(511);
    std::vector<EnrolledTemplate> templates;
    std::vector<Encrypted> encrypted_templates;
    std::vector<Embedding> representatives;
    templates.reserve(template_count);
    encrypted_templates.reserve(template_count);
    representatives.reserve(count);
    std::uint32_t next_extra_mask = static_cast<std::uint32_t>(count);
    for (std::size_t owner = 0; owner < count; ++owner) {
        representatives.push_back(WalshVector(static_cast<std::uint32_t>(owner)));
        for (std::size_t index = 0; index < templates_per_company; ++index) {
            const std::uint32_t mask = index == 0 ? static_cast<std::uint32_t>(owner) : next_extra_mask++;
            const auto values = WalshVector(mask);
            const auto name = joint.parties[owner].name + std::to_string(index + 1);
            templates.push_back({name, owner, index == 0, values});
            encrypted_templates.push_back(EncryptVector(context, joint.public_key, values));
        }
    }
    return RunExperiment(context, joint, templates, encrypted_templates,
                         MakeQueries(representatives, unknown));
}

std::size_t ParsePartyCount(int argc, char** argv) {
    if (argc == 1) return 2;
    if (argc != 3 || std::string(argv[1]) != "--parties")
        throw std::runtime_error("Usage: mpckks_membership [--parties N] (synthetic: 2..511)");
    std::size_t used = 0;
    const std::string value = argv[2];
    const auto count = std::stoul(value, &used);
    if (used != value.size()) throw std::runtime_error("Invalid party count");
    if (count < 2 || count > 511) throw std::runtime_error("Synthetic profile supports 2..511 parties; use --worker for larger N");
    return count;
}

bool Run(std::size_t count) {
    const auto context = MakeContext();
    auto joint = GenerateJointKeys(context, count);
    std::cout << std::setprecision(12) << "CKKS slots=" << kSlots
              << " ring_dimension=" << context->GetRingDimension()
              << " parties=" << count << " threshold=" << kThreshold
              << " max_error=" << kMaxError << " final_key_tag=" << joint.tag << '\n';
    if (!RunProfile(context, joint, 1)) return false;
    if (count == 2) return RunProfile(context, joint, 16);
    if (count == 3) return RunProfile(context, joint, 16);
    return true;
}

#include "benchmark.h"
#include "worker.h"

}  // namespace
}  // namespace mphe

int main(int argc, char** argv) {
    try {
        if (argc > 1 && std::string(argv[1]) == "--worker") return mphe::RunWorker(argc, argv);
        for (int i = 1; i < argc; ++i)
            if (std::string(argv[i]) == "--benchmark") return mphe::RunBenchmark(argc, argv) ? 0 : 1;
        return mphe::Run(mphe::ParsePartyCount(argc, argv)) ? 0 : 1;
    } catch (const std::exception& error) {
        std::cerr << "Experiment failed: " << error.what() << '\n';
        return 1;
    }
}
