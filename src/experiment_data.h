#ifndef MPHE_EXPERIMENT_DATA_H
#define MPHE_EXPERIMENT_DATA_H

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <numeric>
#include <string>
#include <vector>

namespace mphe {

constexpr std::uint32_t kSlots = 512;
constexpr std::size_t kTemplatesPerCompany = 16;
constexpr double kThreshold = 0.7;
constexpr double kMaxError = 1e-4;

inline std::string CompanyName(std::size_t index) {
    std::string name;
    do { name.insert(name.begin(), static_cast<char>('A' + index % 26));
         if (index < 26) break;
         index = index / 26 - 1;
    } while (true);
    return name;
}

using Embedding = std::vector<double>;

struct Template {
    std::string name;
    Embedding values;
};

struct Query {
    std::string name;
    Embedding values;
    bool expected_allow;
    int expected_owner{-1};
};

inline Embedding WalshVector(std::uint32_t mask) {
    const double magnitude = 1.0 / std::sqrt(static_cast<double>(kSlots));
    Embedding values(kSlots);
    for (std::uint32_t index = 0; index < kSlots; ++index) {
        double value = magnitude;
        // Parity of the bitwise intersection determines the Walsh sign.
        for (auto bits = index & mask; bits != 0; bits &= bits - 1) {
            value = -value;
        }
        values[index] = value;
    }
    return values;
}

inline Embedding MixWithUnknown(const Embedding& enrolled, const Embedding& unknown) {
    Embedding query(kSlots);
    for (std::size_t i = 0; i < query.size(); ++i) {
        query[i] = 0.8 * enrolled[i] + 0.6 * unknown[i];
    }
    return query;
}

inline double PlainScore(const Embedding& query, const Embedding& enrolled) {
    return std::inner_product(query.begin(), query.end(), enrolled.begin(), 0.0);
}

}  // namespace mphe

#endif
