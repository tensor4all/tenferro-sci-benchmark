// Arm `xsf-real`: the same xsf headers as the arm `xsf` (commit
// 31177fd9a458539cf05c04d215341245d0245e53), through the real-argument entry points that
// `specials` f64 ports where SciPy's ufunc calls a different one. f64 only.
//
// | canonical | call | SciPy's ufunc instead calls |
// | --- | --- | --- |
// | `kn` | `xsf::cephes::kn(int(n), x)` (specials `src/xsf/kn.rs` ports this, with documented deviations) | `xsf::cyl_bessel_k(double(n), x)` (AMOS) |
// | `lambertw0`, `lambertwm1` | `xsf::lambertw(x, k, 1e-8)`, the real overload `lambertw(double, long, double)` (Fukushima's minimax; `tol` unused), `k = 0, -1` | the complex `lambertw` |
//
// No entry is derived. Status: 1 when xsf reported an sf_error during the call (../xsf/sf_error.hpp).
#include "harness.hpp"
#include "sf_error.hpp"
#include "xsf/cephes/kn.h"
#include "xsf/lambertw.h"

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    XSF_ENTRY_N(v, "kn", xsf::cephes::kn(static_cast<int>(n), x));
    XSF_ENTRY(v, "lambertw0", xsf::lambertw(x, 0L, 1e-8));
    XSF_ENTRY(v, "lambertwm1", xsf::lambertw(x, -1L, 1e-8));
    return harness::run_main(arm, argc, argv);
}
