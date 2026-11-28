// Arm `libquadmath`: GCC's quad-precision math library (`__float128`, 113-bit significand), for
// the Df64 table only.
//
// Provided canonical functions and their mapping (GCC libquadmath manual, "Math Library
// Routines"):
//
// | canonical | call |
// | --- | --- |
// | `j0 j1 y0 y1` | `j0q(x)`, `j1q(x)`, `y0q(x)`, `y1q(x)` |
// | `yn` | `ynq(n, x)`, `n = --order` as `int` |
//
// Nothing else in scope: libquadmath has `jnq`, `expm1q` and `expq`, but no modified Bessel
// functions, exponential integrals, dilogarithm, `exprel` or Lambert W. No entry is derived.
//
// Df64: the input pair is converted to `__float128` as `(__float128)hi + (__float128)lo`, which is
// exact when the pair fits in 113 bits (include/dd_convert.hpp); the result is rounded to the
// nearest normalized double-double, `hi = RN(y)`, `lo = RN(y - hi)`.
//
// Errors are in the value only: libquadmath documents no error reporting and does not set
// `errno` (checked: `y0q(-1)` returns NaN and `y0q(0)` returns -inf with `errno` unchanged), so
// there is no status sidecar.
#include <quadmath.h>

#include "dd_convert.hpp"
#include "harness.hpp"

using harness::Dd;

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    using harness::dd_from_q;
    using harness::q_from_dd;
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    v.push_back(harness::df64("j0", [](double hi, double lo) { return dd_from_q(j0q(q_from_dd(hi, lo))); }));
    v.push_back(harness::df64("j1", [](double hi, double lo) { return dd_from_q(j1q(q_from_dd(hi, lo))); }));
    v.push_back(harness::df64("y0", [](double hi, double lo) { return dd_from_q(y0q(q_from_dd(hi, lo))); }));
    v.push_back(harness::df64("y1", [](double hi, double lo) { return dd_from_q(y1q(q_from_dd(hi, lo))); }));
    v.push_back(harness::df64_order("yn", [](long n, double hi, double lo) {
        return dd_from_q(ynq(static_cast<int>(n), q_from_dd(hi, lo)));
    }));
    return harness::run_main(arm, argc, argv);
}
