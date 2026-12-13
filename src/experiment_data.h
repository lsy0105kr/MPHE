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

inline double PlainScore(const Embedding& query, const Embedding& enrolled) {
    return std::inner_product(query.begin(), query.end(), enrolled.begin(), 0.0);
}

}  // namespace mphe

#endif
