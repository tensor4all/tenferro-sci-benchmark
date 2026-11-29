// Arm `voigt-li2`: the real dilogarithm `polylogarithm::Li2(double)` of Alexander Voigt's
// Polylogarithm library (https://github.com/Expander/polylogarithm, release v7.0.0,
// src/cpp/Li2.cpp: "a rational function approximation with a maximum error of 5e-17",
// arXiv:2201.01678), f64 only.
//
// | canonical | call |
// | --- | --- |
// | `spence` | `polylogarithm::Li2(1.0 - x)` (derived, see below) |
//
// SciPy's convention, which the oracle uses, is spence(x) = Li2(1 - x) with 1 - x exact
// (benchlib: Arb's dilogarithm at the exact 1 - x; MPFR's li2 likewise). The library takes the
// argument z of Li2(z) as a double, so the adapter has to form z = RN(1 - x). That subtraction
// is exact only for 0.5 <= x <= 2^53 (Sterbenz for x <= 2; for 2 <= x < 2^53, 1 is a multiple of
// ulp(x)); for x < 0.5 it rounds x to a multiple of 2^-53 (x < 2^-54 becomes Li2(1) = pi^2/6) and
// for x > 2^53 it rounds 1 - x to a neighbour of -x. The arm then measures Li2 at the rounded
// argument, which adds an error of the adapter's own: at most |dLi2/dz| * ulp(z)/2 =
// |ln x| / (1 - x) * 2^-54 absolute for x < 0.5 (about 9 ulp of the result near x = 2^-54, less
// elsewhere) and under 0.06 ulp for x > 2^53. Because that error is the adapter's, the entry is
// listed `derived`; its accuracy is attributable to the library only where 1 - x is exact
// (docs/worklogs/2026-11-28-workstream-c-cxx-arms.md, splits the error by that). There is no identity that avoids
// the rounding without reimplementing the function.
//
// spence(x < 0) is Li2(z > 1), complex; the library's real Li2 returns the real part there (the
// canonical value is NaN). Nothing else in scope: the library has polylogarithms and Clausen
// functions only. Errors are in the value only (noexcept, no flags): no status sidecar.
#include "Li2.hpp"
#include "harness.hpp"

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    arm.entries.push_back(harness::f64("spence", [](double x) { return polylogarithm::Li2(1.0 - x); }).mark_derived());
    return harness::run_main(arm, argc, argv);
}
