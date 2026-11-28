// Negative controls for the mapping check (docs/protocol.md §2) through the C++ harness
// (arms/cxx-harness): adapters that are deliberately wrong in the ways a real adapter could be,
// over xsf (f64) and libquadmath (df64). Every entry must be reported as `MAPPING` by
// `scripts/check_mapping.py --no-notes`. Not a campaign arm; never scored.
//
// | name listed | what it really computes | the mistake |
// | --- | --- | --- |
// | `spence` | `Li2(x) = xsf::cephes::spence(1 - x)` | the other dilogarithm convention |
// | `exp1` | `xsf::expi(x)` | E1 against Ei |
// | `k0e` | `xsf::cyl_bessel_k0(x)` | a missing scale factor |
// | `yn` | `xsf::cephes::yn(n + 1, x)` | an order off by one |
// | `ci` | `Si(x)` from `xsf::sici` | the wrong half of `sici` |
// | `lambertwm1` | `xsf::lambertw(x, 0, 1e-8)` (W0) | the wrong branch |
// | `j0` (df64) | `j1q` | the wrong order, double-double |
// | `y1` (df64) | `y0q` | the wrong order, double-double |
#include <quadmath.h>

#include "dd_convert.hpp"
#include "harness.hpp"
#include "xsf/cephes/spence.h"
#include "xsf/cephes/yn.h"
#include "xsf/cpu/bessel.h"
#include "xsf/expint.h"
#include "xsf/lambertw.h"
#include "xsf/sici.h"

static double si_of(double x) {
    double s, c;
    xsf::sici(x, s, c);
    return s;
}

int main(int argc, char **argv) {
    harness::Arm arm{"{\"arm\": \"mapping-controls-cxx\", \"library\": \"xsf and libquadmath (deliberately mis-mapped)\"}", {}};
    auto &v = arm.entries;
    v.push_back(harness::f64("spence", [](double x) { return xsf::cephes::spence(1.0 - x); }));
    v.push_back(harness::f64("exp1", [](double x) { return xsf::expi(x); }));
    v.push_back(harness::f64("k0e", [](double x) { return xsf::cyl_bessel_k0(x); }));
    v.push_back(harness::f64_order("yn", [](long n, double x) { return xsf::cephes::yn(static_cast<int>(n + 1), x); }));
    v.push_back(harness::f64("ci", [](double x) { return si_of(x); }));
    v.push_back(harness::f64("lambertwm1", [](double x) { return xsf::lambertw(x, 0L, 1e-8); }));
    v.push_back(harness::df64("j0", [](double hi, double lo) { return harness::dd_from_q(j1q(harness::q_from_dd(hi, lo))); }));
    v.push_back(harness::df64("y1", [](double hi, double lo) { return harness::dd_from_q(y0q(harness::q_from_dd(hi, lo))); }));
    return harness::run_main(arm, argc, argv);
}
