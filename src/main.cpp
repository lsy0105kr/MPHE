#include "experiment_data.h"
#include "openfhe.h"

#include <algorithm>
#include <chrono>
#include <exception>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <stdexcept>

namespace mphe {
namespace {

using namespace lbcrypto;
using Context = CryptoContext<DCRTPoly>;
using Encrypted = Ciphertext<DCRTPoly>;
using Clock = std::chrono::steady_clock;

Context MakeContext() {
    CCParams<CryptoContextCKKSRNS> parameters;
    parameters.SetBatchSize(kSlots);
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

void RegisterJointEvaluationKeys(const Context& context, const PrivateKey<DCRTPoly>& share_a,
                                 const PrivateKey<DCRTPoly>& share_b,
                                 const PublicKey<DCRTPoly>& joint_public_key) {
    const auto& joint_tag = joint_public_key->GetKeyTag();

    // A starts the shared key-switch and slot-sum keys. B contributes to both.
    const auto switch_a = context->KeySwitchGen(share_a, share_a);
    context->EvalSumKeyGen(share_a);
    const auto sum_a = std::make_shared<std::map<std::uint32_t, EvalKey<DCRTPoly>>>(
        context->GetEvalSumKeyMap(share_a->GetKeyTag()));

    const auto switch_b = context->MultiKeySwitchGen(share_b, share_b, switch_a);
    const auto switch_joint = context->MultiAddEvalKeys(switch_a, switch_b, joint_tag);
    const auto sum_b = context->MultiEvalSumKeyGen(share_b, sum_a, joint_tag);
    context->InsertEvalSumKey(context->MultiAddEvalSumKeys(sum_a, sum_b, joint_tag));

    // Each company extends the joint switch key using its own share.
    const auto mult_a = context->MultiMultEvalKey(share_a, switch_joint, joint_tag);
    const auto mult_b = context->MultiMultEvalKey(share_b, switch_joint, joint_tag);
    context->InsertEvalMultKey({context->MultiAddEvalMultKeys(mult_a, mult_b, joint_tag)});
    context->ClearEvalSumKeys(share_a->GetKeyTag());
}

Encrypted EncryptVector(const Context& context, const PublicKey<DCRTPoly>& joint_public_key,
                        const Embedding& values) {
    return context->Encrypt(joint_public_key,
                            context->MakeCKKSPackedPlaintext(values, 1, 0, nullptr, kSlots));
}

// The compute server receives ciphertexts and a context with evaluation keys.
std::vector<Encrypted> EvaluateMatches(const Context& context, const Encrypted& query,
                                       const std::vector<Encrypted>& templates) {
    std::vector<Encrypted> matches;
    matches.reserve(templates.size());
    for (const auto& enrolled : templates) {
        matches.push_back(context->EvalInnerProduct(query, enrolled, kSlots));
    }
    return matches;
}

std::vector<double> FuseScores(const Context& context, const std::vector<Encrypted>& partial_a,
                               const std::vector<Encrypted>& partial_b) {
    std::vector<double> scores;
    scores.reserve(partial_a.size());
    for (std::size_t i = 0; i < partial_a.size(); ++i) {
        Plaintext score;
        const auto result = context->MultipartyDecryptFusion({partial_a[i], partial_b[i]}, &score);
        if (!result.isValid || !score) {
            throw std::runtime_error("Multiparty decryption failed for template index " + std::to_string(i));
        }
        scores.push_back(score->GetCKKSPackedValue().at(0).real());
    }
    return scores;
}

double Milliseconds(Clock::duration duration) {
    return std::chrono::duration<double, std::milli>(duration).count();
}

const char* Decision(bool allow) {
    return allow ? "allow" : "reject";
}

bool RunExperiment(const Context& context, const KeyPair<DCRTPoly>& company_a,
                   const KeyPair<DCRTPoly>& company_b, const std::vector<Template>& templates,
                   const std::vector<Encrypted>& encrypted_templates, const std::vector<Query>& queries) {
    std::cout << "\nTemplates=" << templates.size() << " (" << templates.size() / 2 << " per company)\n";
    bool passed = true;
    double max_error = 0.0;
    Clock::duration total_match{};
    Clock::duration total_decrypt{};

    for (const auto& query : queries) {
        std::cout << "\nQuery " << query.name << '\n';

        // The gate encrypts one frame once for all of this query's comparisons.
        const auto encrypted_query = EncryptVector(context, company_b.publicKey, query.values);
        const auto start_match = Clock::now();
        const auto matches = EvaluateMatches(context, encrypted_query, encrypted_templates);
        const auto start_decrypt = Clock::now();

        // A and B produce partial decryptions. The experiment fuses their outputs.
        const auto partial_a = context->MultipartyDecryptLead(matches, company_a.secretKey);
        const auto partial_b = context->MultipartyDecryptMain(matches, company_b.secretKey);
        const auto ckks_scores = FuseScores(context, partial_a, partial_b);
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
            const bool finite = std::isfinite(ckks);
            const double error = finite ? std::abs(ckks - plain) : std::numeric_limits<double>::infinity();
            plain_best = std::max(plain_best, plain);
            ckks_best = std::max(ckks_best, ckks);
            max_error = std::max(max_error, error);
            query_passed &= finite && error <= kMaxError;
            std::cout << "  " << enrolled.name << " fp64=" << plain << " ckks=" << ckks
                      << " abs_error=" << error << '\n';
        }

        const bool plain_allow = plain_best >= kThreshold;
        const bool ckks_allow = ckks_best >= kThreshold;
        query_passed &= plain_allow == query.expected_allow && ckks_allow == query.expected_allow;
        passed &= query_passed;
        std::cout << "  decision fp64=" << Decision(plain_allow) << " ckks=" << Decision(ckks_allow)
                  << " expected=" << Decision(query.expected_allow) << " " << (query_passed ? "PASS" : "FAIL") << '\n';
        std::cout << "  match_ms=" << Milliseconds(match_time)
                  << " joint_decrypt_ms=" << Milliseconds(decrypt_time) << '\n';
    }

    std::cout << "Summary templates=" << templates.size() << " comparisons=" << templates.size() * queries.size()
              << " max_abs_error=" << max_error << " match_total_ms=" << Milliseconds(total_match)
              << " joint_decrypt_total_ms=" << Milliseconds(total_decrypt) << " " << (passed ? "PASS" : "FAIL")
              << '\n';
    return passed;
}

bool Run() {
    const auto context = MakeContext();
    const auto company_a = context->KeyGen();
    if (!company_a.good()) {
        throw std::runtime_error("Company A key generation failed");
    }
    const auto company_b = context->MultipartyKeyGen(company_a.publicKey);
    if (!company_b.good()) {
        throw std::runtime_error("Company B key generation failed");
    }
    RegisterJointEvaluationKeys(context, company_a.secretKey, company_b.secretKey, company_b.publicKey);

    std::cout << std::setprecision(12) << "CKKS slots=" << kSlots << " ring_dimension=" << context->GetRingDimension()
              << " threshold=" << kThreshold << " max_error=" << kMaxError << '\n';
    std::vector<Template> templates{{"A1", WalshVector(0)}, {"B1", WalshVector(1)}};
    const auto unknown = WalshVector(2);
    const std::vector<Query> queries{{"A-like", MixWithUnknown(templates[0].values, unknown), true},
                                     {"B-like", MixWithUnknown(templates[1].values, unknown), true},
                                     {"unknown", unknown, false}};

    std::vector<Encrypted> encrypted_templates;
    templates.reserve(2 * kTemplatesPerCompany);
    encrypted_templates.reserve(2 * kTemplatesPerCompany);
    for (const auto& enrolled : templates) {
        encrypted_templates.push_back(EncryptVector(context, company_b.publicKey, enrolled.values));
    }
    if (!RunExperiment(context, company_a, company_b, templates, encrypted_templates, queries)) {
        return false;
    }

    // Walsh masks 3 through 32 are distinct from the three vectors above.
    for (std::uint32_t mask = 3; templates.size() < 2 * kTemplatesPerCompany; ++mask) {
        const char company = mask % 2 == 1 ? 'A' : 'B';
        const auto number = templates.size() / 2 + 1;
        templates.push_back({company + std::to_string(number), WalshVector(mask)});
        encrypted_templates.push_back(EncryptVector(context, company_b.publicKey, templates.back().values));
    }
    return RunExperiment(context, company_a, company_b, templates, encrypted_templates, queries);
}

}  // namespace
}  // namespace mphe

int main() {
    try {
        return mphe::Run() ? 0 : 1;
    } catch (const std::exception& error) {
        std::cerr << "Experiment failed: " << error.what() << '\n';
        return 1;
    }
}
