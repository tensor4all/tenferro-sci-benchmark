// Arm `xsf`: the C++ headers of scipy/xsf at commit 31177fd9a458539cf05c04d215341245d0245e53 (the
// commit `specials` f64 is ported from), f64 only, through the entry points SciPy 1.16.3's ufuncs
// call (scipy/special/_special_ufuncs.cpp and xsf_wrappers.cpp at tag v1.16.3).
//
// | canonical | call (SciPy ufunc -> xsf) |
// | --- | --- |
// | `j0 j1 y0 y1` | `xsf::cyl_bessel_j0/j1/y0/y1(x)` (cephes `j0 j1 y0 y1`) |
// | `i0 i0e i1 i1e` | `xsf::cyl_bessel_i0/i0e/i1/i1e(x)` (cephes) |
// | `k0 k0e k1 k1e` | `xsf::cyl_bessel_k0/k0e/k1/k1e(x)` (cephes) |
// | `kn` | `xsf::cyl_bessel_k(double(n), x)`: SciPy's `kn` is `special_cyl_bessel_k_int`, the real-order AMOS `K_v` at `v = n`, not cephes `kn` |
// | `yn` | `xsf::cephes::yn(int(n), x)` (`cephes_yn_wrap`) |
// | `exp1 expi scaled_exp1` | `xsf::exp1(x)`, `xsf::expi(x)`, `xsf::scaled_exp1(x)` (SciPy's `exp1`, `expi`, `_scaled_exp1`) |
// | `expn` | `xsf::cephes::expn(int(n), x)` (`cephes_expn_wrap`) |
// | `si ci`, `shi chi` | `xsf::sici(x, si, ci)`, `xsf::shichi(x, shi, chi)` (real overloads, cephes); one of the pair is kept |
// | `spence` | `xsf::cephes::spence(x)` (`cephes_spence`), SciPy's convention `Li2(1 - x)`: the canonical one |
// | `exprel` | `xsf::exprel(x)` |
// | `lambertw0`, `lambertwm1` | `real(xsf::lambertw(complex(x, 0), k, 1e-8))`, `k = 0, -1`: SciPy's `lambertw(x, k)` (default `tol = 1e-8`) is the complex `_lambertw` ufunc (`Dld_D`), whose result for a real `x` is a complex number; the arm keeps its real part, as `lambertw(x, k).real` in SciPy's own examples. Outside the real domain the real part is finite where the canonical value is NaN |
// | `hyp2f1` | `xsf::hyp2f1(a, b, c, x)` |
// | `hyp1f1` | `xsf::hyp1f1(a, b, x)` |
// | `hyperu` | `xsf::hypu(a, b, x)` |
//
// The real-argument overloads that `specials` ports where SciPy calls another entry point
// (cephes `kn`, and the real `xsf::lambertw(double, long, double)`) are the separate arm
// `xsf-real`. No entry is derived. Every entry has a status sidecar: 1 when xsf reported an
// sf_error during the call (sf_error.hpp).
#include <complex>

#include "harness.hpp"
#include "sf_error.hpp"
#include "xsf/cephes/expn.h"
#include "xsf/cephes/spence.h"
#include "xsf/cephes/yn.h"
#include "xsf/cpu/bessel.h"
#include "xsf/cpu/specfun.h"
#include "xsf/expint.h"
#include "xsf/hyp2f1.h"
#include "xsf/lambertw.h"
#include "xsf/log_exp.h"
#include "xsf/sici.h"

static const char INFO[] =
#include "build-info.inc"
    ;

static inline double si_of(double x) {
    double s, c;
    xsf::sici(x, s, c);
    return s;
}
static inline double ci_of(double x) {
    double s, c;
    xsf::sici(x, s, c);
    return c;
}
static inline double shi_of(double x) {
    double s, c;
    xsf::shichi(x, s, c);
    return s;
}
static inline double chi_of(double x) {
    double s, c;
    xsf::shichi(x, s, c);
    return c;
}

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    XSF_ENTRY(v, "j0", xsf::cyl_bessel_j0(x));
    XSF_ENTRY(v, "j1", xsf::cyl_bessel_j1(x));
    XSF_ENTRY(v, "y0", xsf::cyl_bessel_y0(x));
    XSF_ENTRY(v, "y1", xsf::cyl_bessel_y1(x));
    XSF_ENTRY(v, "i0", xsf::cyl_bessel_i0(x));
    XSF_ENTRY(v, "i1", xsf::cyl_bessel_i1(x));
    XSF_ENTRY(v, "i0e", xsf::cyl_bessel_i0e(x));
    XSF_ENTRY(v, "i1e", xsf::cyl_bessel_i1e(x));
    XSF_ENTRY(v, "k0", xsf::cyl_bessel_k0(x));
    XSF_ENTRY(v, "k1", xsf::cyl_bessel_k1(x));
    XSF_ENTRY(v, "k0e", xsf::cyl_bessel_k0e(x));
    XSF_ENTRY(v, "k1e", xsf::cyl_bessel_k1e(x));
    XSF_ENTRY_N(v, "kn", xsf::cyl_bessel_k(static_cast<double>(n), x));
    XSF_ENTRY_N(v, "yn", xsf::cephes::yn(static_cast<int>(n), x));
    XSF_ENTRY(v, "exp1", xsf::exp1(x));
    XSF_ENTRY(v, "expi", xsf::expi(x));
    XSF_ENTRY(v, "scaled_exp1", xsf::scaled_exp1(x));
    XSF_ENTRY_N(v, "expn", xsf::cephes::expn(static_cast<int>(n), x));
    XSF_ENTRY(v, "si", si_of(x));
    XSF_ENTRY(v, "ci", ci_of(x));
    XSF_ENTRY(v, "shi", shi_of(x));
    XSF_ENTRY(v, "chi", chi_of(x));
    XSF_ENTRY(v, "spence", xsf::cephes::spence(x));
    XSF_ENTRY(v, "exprel", xsf::exprel(x));
    XSF_ENTRY(v, "lambertw0", std::real(xsf::lambertw(std::complex<double>(x, 0.0), 0L, 1e-8)));
    XSF_ENTRY(v, "lambertwm1", std::real(xsf::lambertw(std::complex<double>(x, 0.0), -1L, 1e-8)));
    v.push_back(harness::f64_tuple_status("hyp2f1", 4, [](const double *x) {
        xsf_arm::sf_err = 0;
        const double y = xsf::hyp2f1(x[0], x[1], x[2], x[3]);
        return harness::Res<double>{y, xsf_arm::sf_err != 0};
    }));
    v.push_back(harness::f64_tuple_status("hyp1f1", 3, [](const double *x) {
        xsf_arm::sf_err = 0;
        const double y = xsf::hyp1f1(x[0], x[1], x[2]);
        return harness::Res<double>{y, xsf_arm::sf_err != 0};
    }));
    v.push_back(harness::f64_tuple_status("hyperu", 3, [](const double *x) {
        xsf_arm::sf_err = 0;
        const double y = xsf::hypu(x[0], x[1], x[2]);
        return harness::Res<double>{y, xsf_arm::sf_err != 0};
    }));
    return harness::run_main(arm, argc, argv);
}
