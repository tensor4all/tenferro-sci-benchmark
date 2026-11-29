// Arm `glibc`: the system libm (GNU C Library), f64 only.
//
// Provided canonical functions and their mapping (glibc manual, "Special Functions"):
//
// | canonical | call |
// | --- | --- |
// | `j0 j1 y0 y1` | `::j0(x)`, `::j1(x)`, `::y0(x)`, `::y1(x)` |
// | `yn` | `::yn(n, x)`, `n = --order` as `int` (the orders in use are 0..=1000) |
//
// Nothing else in scope: glibc's libm has `jn` (no canonical function), `expm1` and `exp`, but no
// modified Bessel functions, exponential or trigonometric integrals, dilogarithm, `exprel` or
// Lambert W (an adapter-made `expm1(x)/x` would be an identity, not the library). No entry is
// derived. glibc also has `_Float128` versions (`j0f128`, ...); they share their source with
// libquadmath (sysdeps/ieee754/ldbl-128) and are not a separate arm.
//
// Status: glibc reports errors through `errno` (`math_errhandling` has MATH_ERRNO; manual:
// "y0 ... If x is negative, y0 signals a domain error; if it is zero, y0 signals overflow and
// returns -inf"). Each call clears `errno` first; status = 1 when the call set it (EDOM or
// ERANGE). The floating-point exception flags are not read: an underflow flag on a correctly
// tiny result is not an error of the function.
#include <cerrno>
#include <math.h>

#include "harness.hpp"

using harness::Res;

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    v.push_back(harness::f64_status("j0", [](double x) {
        errno = 0;
        double y = ::j0(x);
        return Res<double>{y, errno != 0};
    }));
    v.push_back(harness::f64_status("j1", [](double x) {
        errno = 0;
        double y = ::j1(x);
        return Res<double>{y, errno != 0};
    }));
    v.push_back(harness::f64_status("y0", [](double x) {
        errno = 0;
        double y = ::y0(x);
        return Res<double>{y, errno != 0};
    }));
    v.push_back(harness::f64_status("y1", [](double x) {
        errno = 0;
        double y = ::y1(x);
        return Res<double>{y, errno != 0};
    }));
    v.push_back(harness::f64_order_status("yn", [](long n, double x) {
        errno = 0;
        double y = ::yn(static_cast<int>(n), x);
        return Res<double>{y, errno != 0};
    }));
    return harness::run_main(arm, argc, argv);
}
