// Conversions between the contract's double-double words and wider formats, shared by the Df64
// arms (libquadmath, boost-float128, mpfr106, arb106).
//
// Output: a value y of a wider format becomes the nearest normalized double-double,
//   hi = RN(y), lo = RN(y - hi),
// where y - hi is exact (hi is the nearest double to y, so y - hi has at most p - 53 + 1
// significant bits for a p-bit y). A non-finite hi (NaN, or an overflow to +-inf) gets
// lo = NaN for NaN and lo = 0 for an infinity.
#pragma once

#include <cmath>

#include "harness.hpp"

namespace harness {

inline Dd dd_from_parts(double hi, double lo_exact_rounded) {
    if (!std::isfinite(hi)) return Dd{hi, std::isnan(hi) ? hi : 0.0};
    return Dd{hi, lo_exact_rounded};
}

#ifdef __SIZEOF_FLOAT128__
// __float128 (113-bit significand). The input pair converts as (__float128)hi + (__float128)lo,
// one correctly rounded addition: exact whenever hi + lo fits in 113 bits (every pair whose lo
// has no bit below 2^-112 |hi|; see the arm's build notes for how many inputs do not).
inline __float128 q_from_dd(double hi, double lo) { return static_cast<__float128>(hi) + static_cast<__float128>(lo); }
inline bool q_from_dd_exact(double hi, double lo) {
    __float128 s = q_from_dd(hi, lo);
    return s - static_cast<__float128>(hi) == static_cast<__float128>(lo);
}
inline Dd dd_from_q(__float128 y) {
    double hi = static_cast<double>(y);
    if (!std::isfinite(hi)) return dd_from_parts(hi, 0.0);
    return Dd{hi, static_cast<double>(y - static_cast<__float128>(hi))};
}
#endif

} // namespace harness
