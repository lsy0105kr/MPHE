// Experiment 1: depth and parameter cost of turning n per-person scores into one membership bit.
//
// Circuit on an encrypted score vector s (person i in slot i, unused slots = -1):
//   inner product  (simulated by one plaintext multiply + rescale: depth 1)
//   per-person comparison  b_i = (1 + f3^k((s_i - theta)/2)) / 2        (depth 4k; each f3 EvalPoly drops 4)
//   OR over people  out = 1 - prod_i (1 - b_i)   via rotate-and-multiply  (depth ceil(log2 B))
// We let OpenFHE choose the ring dimension from SetMultiplicativeDepth and report what it picked,
// the real level consumed, key sizes, timing. A CSV of real score rows checks the 1-bit output
// against the plaintext decision max_i s_i >= theta.
//
// Usage:
//   compare_depth --n N --k K --delta D [--theta T]
//   compare_depth --n N --k K --delta D --scores file.csv --theta T   (decision check; prints JSON)
#include "openfhe.h"
#include "cryptocontext-ser.h"
#include "scheme/ckksrns/ckksrns-ser.h"
#include "key/key-ser.h"
#include <chrono>
#include <cmath>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace lbcrypto;
using Clock = std::chrono::steady_clock;
static double ms(Clock::duration d) { return std::chrono::duration<double, std::milli>(d).count(); }

// f3(x) = (35x - 35x^3 + 21x^5 - 5x^7)/16
static std::vector<double> kF3 = {0, 35.0 / 16, 0, -35.0 / 16, 0, 21.0 / 16, 0, -5.0 / 16};

// Compose p(x) with the linear map x = a*s + b: return coefficients in s.
static std::vector<double> composeLinear(const std::vector<double>& p, double a, double b) {
    std::vector<double> out(p.size(), 0.0);
    std::vector<double> power = {1.0};  // (a s + b)^0
    for (std::size_t j = 0; j < p.size(); ++j) {
        for (std::size_t t = 0; t < power.size(); ++t) out[t] += p[j] * power[t];
        std::vector<double> next(power.size() + 1, 0.0);  // multiply power by (a s + b)
        for (std::size_t t = 0; t < power.size(); ++t) {
            next[t + 1] += power[t] * a;
            next[t] += power[t] * b;
        }
        power = next;
    }
    return out;
}
static std::vector<double> halfOneMinus(const std::vector<double>& p) {  // (1 - p(x))/2
    std::vector<double> out(p.size(), 0.0);
    for (std::size_t j = 0; j < p.size(); ++j) out[j] = -0.5 * p[j];
    out[0] += 0.5;
    return out;
}

struct Args { int n = 192, k = 6, delta = 50, depth = 0; double theta = 0.293; std::string scores; };

// Counts serialized bytes without keeping them: key sizes without doubling peak memory.
struct CountBuf : std::streambuf {
    std::size_t n = 0;
    int_type overflow(int_type c) override { ++n; return c; }
    std::streamsize xsputn(const char*, std::streamsize k) override { n += k; return k; }
};

int main(int argc, char** argv) {
    Args a;
    for (int i = 1; i < argc; ++i) {
        std::string f = argv[i];
        auto next = [&] { return std::string(argv[++i]); };
        if (f == "--n") a.n = std::stoi(next());
        else if (f == "--k") a.k = std::stoi(next());
        else if (f == "--delta") a.delta = std::stoi(next());
        else if (f == "--theta") a.theta = std::stod(next());
        else if (f == "--scores") a.scores = next();
        else if (f == "--depth") a.depth = std::stoi(next());
    }
    int B = 1; while (B < a.n) B <<= 1;                 // batch = next power of two >= n
    int logB = static_cast<int>(std::lround(std::log2(B)));
    // k >= 1: ip (1) + f3 EvalPoly x k (4 each, measured) + OR (logB).
    // k == 0: score-disclosure baseline, inner product only (depth 1; --depth 3 mirrors the demo's parameters).
    int depth = a.k == 0 ? 1 : 1 + 4 * a.k + logB;
    if (a.depth > 0) depth = a.depth;

    CCParams<CryptoContextCKKSRNS> p;
    p.SetMultiplicativeDepth(depth);
    p.SetScalingModSize(a.delta);
    p.SetFirstModSize(60);
    p.SetSecurityLevel(HEStd_128_classic);
    p.SetBatchSize(B);
    auto cc = GenCryptoContext(p);
    cc->Enable(PKE); cc->Enable(KEYSWITCH); cc->Enable(LEVELEDSHE); cc->Enable(ADVANCEDSHE);

    auto key_start = Clock::now();
    auto keys = cc->KeyGen();
    cc->EvalMultKeyGen(keys.secretKey);
    std::vector<int32_t> rots; for (int r = 1; r < B && a.k > 0; r <<= 1) rots.push_back(r);
    if (!rots.empty()) cc->EvalAtIndexKeyGen(keys.secretKey, rots);
    double key_ms = ms(Clock::now() - key_start);

    std::uint32_t N = cc->GetRingDimension();
    auto Q = cc->GetCryptoParameters()->GetElementParams()->GetModulus();
    int logQ = Q.GetMSB();
    CountBuf mult_cnt, rot_cnt;
    { std::ostream os(&mult_cnt); cc->SerializeEvalMultKey(os, SerType::BINARY, keys.publicKey->GetKeyTag()); }
    if (!rots.empty()) { std::ostream os(&rot_cnt); cc->SerializeEvalAutomorphismKey(os, SerType::BINARY, keys.publicKey->GetKeyTag()); }

    // Polynomials: first iteration folds the affine (s - theta)/2; last iteration folds (1 - f3)/2.
    auto first = composeLinear(kF3, 0.5, -0.5 * a.theta);
    auto lastFirst = halfOneMinus(composeLinear(kF3, 0.5, -0.5 * a.theta));  // k == 1
    auto last = halfOneMinus(kF3);

    auto evalBit = [&](const std::vector<double>& scores) {
        std::vector<double> slots(B, -1.0);
        for (int i = 0; i < a.n && i < (int)scores.size(); ++i) slots[i] = scores[i];
        auto pt = cc->MakeCKKSPackedPlaintext(slots);
        auto ct = cc->Encrypt(keys.publicKey, pt);
        // simulated inner product: multiply by all-ones plaintext and rescale (depth 1)
        auto ones = cc->MakeCKKSPackedPlaintext(std::vector<double>(B, 1.0));
        ct = cc->EvalMult(ct, ones);
        int lvl_ip = ct->GetLevel();
        // comparison
        if (a.k == 0) {
            // baseline: the n scores are decrypted as they are
        } else if (a.k == 1) {
            ct = cc->EvalPoly(ct, lastFirst);
        } else {
            ct = cc->EvalPoly(ct, first);
            for (int it = 2; it < a.k; ++it) ct = cc->EvalPoly(ct, kF3);
            ct = cc->EvalPoly(ct, last);                 // now holds t_i = 1 - b_i
        }
        int lvl_cmp = ct->GetLevel();
        // OR: t <- t * Rot(t, r); after log2(B) steps every slot holds prod_i t_i
        for (int r = 1; r < B && a.k > 0; r <<= 1) ct = cc->EvalMult(ct, cc->EvalRotate(ct, r));
        int lvl_or = ct->GetLevel();
        Plaintext out; cc->Decrypt(keys.secretKey, ct, &out);
        out->SetLength(1);
        double prod = out->GetCKKSPackedValue()[0].real();  // prod(1 - b_i); output = 1 - prod
        return std::make_tuple(1.0 - prod, lvl_ip, lvl_cmp, lvl_or);
    };

    if (!a.scores.empty()) {
        std::ifstream in(a.scores);
        std::string line; int agree = 0, total = 0; double worst = 1e9;
        while (std::getline(in, line)) {
            std::vector<double> row; std::stringstream ss(line); std::string cell;
            while (std::getline(ss, cell, ',')) if (!cell.empty()) row.push_back(std::stod(cell));
            if (row.empty()) continue;
            double plain_max = -2; for (int i = 0; i < a.n && i < (int)row.size(); ++i) plain_max = std::max(plain_max, row[i]);
            bool plain = plain_max >= a.theta;
            auto [bit, li, lc, lo] = evalBit(row); (void)li; (void)lc; (void)lo;
            bool cipher = bit >= 0.5;
            agree += (cipher == plain); ++total;
            if (cipher != plain) worst = std::min(worst, std::abs(plain_max - a.theta));
        }
        std::cout << "{\"check\": true, \"n\": " << a.n << ", \"k\": " << a.k << ", \"theta\": " << a.theta
                  << ", \"queries\": " << total << ", \"agree\": " << agree
                  << ", \"worst_margin\": " << (total == agree ? 0.0 : worst) << "}\n";
        return 0;
    }

    // timing: one circuit eval on a random score vector
    std::vector<double> rnd(a.n); for (auto& v : rnd) v = (double)rand() / RAND_MAX * 1.2 - 0.3;
    auto q_start = Clock::now();
    auto [bit, lvl_ip, lvl_cmp, lvl_or] = evalBit(rnd); (void)bit;
    double query_ms = ms(Clock::now() - q_start);

    std::cout << "{"
              << "\"n\": " << a.n << ", \"k\": " << a.k << ", \"delta\": " << a.delta
              << ", \"B\": " << B << ", \"theory_depth\": " << depth
              << ", \"level_after_ip\": " << lvl_ip << ", \"level_after_cmp\": " << lvl_cmp
              << ", \"level_after_or\": " << lvl_or
              << ", \"ring_dim\": " << N << ", \"logQ\": " << logQ
              << ", \"key_ms\": " << key_ms
              << ", \"relin_key_bytes\": " << mult_cnt.n
              << ", \"rotation_key_bytes\": " << rot_cnt.n
              << ", \"query_ms\": " << query_ms
              << "}\n";
    return 0;
}
