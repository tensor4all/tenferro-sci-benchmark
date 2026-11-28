// Arm `arb106`: Arb (part of FLINT 3.6.0, on GMP 6.3.0 and MPFR 4.2.2) at 106-bit working
// precision (`prec = 106`), for the Df64 table only (protocol §2). Each function returns a ball;
// the arm writes its midpoint as the nearest normalized double-double (hi = RN(mid),
// lo = RN(mid - hi), mid - hi exact). The oracle is Arb too (python-flint 0.9.0, FLINT 3.6.0),
// but run with Ziv's strategy up to 8192 bits; this arm is the same library at one fixed
// precision, as a user calling it at 106 bits would get.
//
// | canonical | call (FLINT 3.6.0 documentation, arb_hypgeom.h, arb.h) | derived |
// | --- | --- | --- |
// | `j0 j1`, `y0 y1`, `yn` | `arb_hypgeom_bessel_j(res, nu, x, 106)`, `arb_hypgeom_bessel_y(...)`, `nu = 0, 1, n` | no |
// | `i0 i1` | `arb_hypgeom_bessel_i(res, nu, x, 106)`, `nu = 0, 1` | no |
// | `k0 k1`, `kn` | `arb_hypgeom_bessel_k(res, nu, x, 106)`, `nu = 0, 1, n` | no |
// | `k0e k1e` | `arb_hypgeom_bessel_k_scaled(res, nu, x, 106)` = `e^z K_nu(z)` | no |
// | `exp1`, `expn` | `arb_hypgeom_expint(res, s, x, 106)` = E_s(x), `s = 1, n` | no |
// | `expi` | `arb_hypgeom_ei(res, x, 106)` | no |
// | `si ci shi chi` | `arb_hypgeom_si/ci/shi/chi(res, x, 106)` (Ci and Chi: "The result is indeterminate if z < 0", so the canonical real part for x < 0 is not provided there) | no |
// | `spence` | `arb_hypgeom_dilog(res, 1 - x, 106)`, SciPy's convention Li2(1 - x), 1 - x formed exactly (arf_sub at exact precision) | yes (exact argument transform) |
// | `lambertw0 lambertwm1` | `arb_lambertw(res, x, flags, 106)`, `flags = 0` (W0), `1` (W-1) | no |
//
// Not provided: `i0e i1e` (Arb's arb_hypgeom_bessel_i_scaled is documented as e^{-z} I_nu(z),
// not e^{-|z|} I_nu(z): for x < 0 it is a different function, and e^{-|x|} from the adapter
// would be an identity), `scaled_exp1`, `exprel` (no such Arb function). The integer orders are
// passed as exact balls `nu = n`; Arb's Bessel functions take a real order, and these calls are
// its documented integer-order use (Arb has no separate integer-order API).
//
// Input: the pair (hi, lo) becomes the exact ball hi + lo (arf_add at ARF_PREC_EXACT, radius 0).
// Status: 1 when the result ball is not finite (arb_is_finite false: Arb could not bound the value,
// for example an argument outside the real domain, where Arb documents an indeterminate result);
// such a result is written as NaN in both words. The ball variables are allocated once.
#include <flint/arb.h>
#include <flint/arb_hypgeom.h>

#include "dd_convert.hpp"
#include "harness.hpp"

using harness::Dd;
using harness::Res;

static const char INFO[] =
#include "build-info.inc"
    ;

namespace {
constexpr slong PREC = 106;
arb_t xin, z, nu, res;
arf_t a, b, t;

inline void load(double hi, double lo) {
    arf_set_d(a, hi);
    arf_set_d(b, lo);
    arf_add(arb_midref(xin), a, b, ARF_PREC_EXACT, ARF_RND_DOWN); // exact
    mag_zero(arb_radref(xin));
}

inline Res<Dd> out() {
    if (!arb_is_finite(res)) return Res<Dd>{Dd{std::nan(""), std::nan("")}, true};
    const arf_struct *m = arb_midref(res);
    double hi = arf_get_d(m, ARF_RND_NEAR);
    if (!std::isfinite(hi)) return Res<Dd>{harness::dd_from_parts(hi, 0.0), false};
    arf_set_d(a, hi);
    arf_sub(t, m, a, ARF_PREC_EXACT, ARF_RND_DOWN); // exact
    return Res<Dd>{Dd{hi, arf_get_d(t, ARF_RND_NEAR)}, false};
}

#define AR(NAME, CALL, DERIVED)                                                                               \
    do {                                                                                                      \
        v.push_back(harness::df64_status(NAME, [](double hi, double lo) {                                     \
            load(hi, lo);                                                                                     \
            CALL;                                                                                             \
            return out();                                                                                     \
        }));                                                                                                  \
        if (DERIVED) v.back().mark_derived();                                                                 \
    } while (0)
#define AR_N(NAME, CALL)                                                                                       \
    v.push_back(harness::df64_order_status(NAME, [](long n, double hi, double lo) {                           \
        load(hi, lo);                                                                                         \
        arb_set_si(nu, n);                                                                                    \
        CALL;                                                                                                 \
        return out();                                                                                         \
    }))
} // namespace

int main(int argc, char **argv) {
    arb_init(xin);
    arb_init(z);
    arb_init(nu);
    arb_init(res);
    arf_init(a);
    arf_init(b);
    arf_init(t);
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    AR("j0", (arb_set_si(nu, 0), arb_hypgeom_bessel_j(res, nu, xin, PREC)), false);
    AR("j1", (arb_set_si(nu, 1), arb_hypgeom_bessel_j(res, nu, xin, PREC)), false);
    AR("y0", (arb_set_si(nu, 0), arb_hypgeom_bessel_y(res, nu, xin, PREC)), false);
    AR("y1", (arb_set_si(nu, 1), arb_hypgeom_bessel_y(res, nu, xin, PREC)), false);
    AR("i0", (arb_set_si(nu, 0), arb_hypgeom_bessel_i(res, nu, xin, PREC)), false);
    AR("i1", (arb_set_si(nu, 1), arb_hypgeom_bessel_i(res, nu, xin, PREC)), false);
    AR("k0", (arb_set_si(nu, 0), arb_hypgeom_bessel_k(res, nu, xin, PREC)), false);
    AR("k1", (arb_set_si(nu, 1), arb_hypgeom_bessel_k(res, nu, xin, PREC)), false);
    AR("k0e", (arb_set_si(nu, 0), arb_hypgeom_bessel_k_scaled(res, nu, xin, PREC)), false);
    AR("k1e", (arb_set_si(nu, 1), arb_hypgeom_bessel_k_scaled(res, nu, xin, PREC)), false);
    AR_N("kn", arb_hypgeom_bessel_k(res, nu, xin, PREC));
    AR_N("yn", arb_hypgeom_bessel_y(res, nu, xin, PREC));
    AR("exp1", (arb_set_si(nu, 1), arb_hypgeom_expint(res, nu, xin, PREC)), false);
    AR("expi", arb_hypgeom_ei(res, xin, PREC), false);
    AR_N("expn", arb_hypgeom_expint(res, nu, xin, PREC));
    AR("si", arb_hypgeom_si(res, xin, PREC), false);
    AR("ci", arb_hypgeom_ci(res, xin, PREC), false);
    AR("shi", arb_hypgeom_shi(res, xin, PREC), false);
    AR("chi", arb_hypgeom_chi(res, xin, PREC), false);
    AR("spence",
       (arf_one(a), arf_sub(arb_midref(z), a, arb_midref(xin), ARF_PREC_EXACT, ARF_RND_DOWN), mag_zero(arb_radref(z)),
        arb_hypgeom_dilog(res, z, PREC)),
       true);
    AR("lambertw0", arb_lambertw(res, xin, 0, PREC), false);
    AR("lambertwm1", arb_lambertw(res, xin, 1, PREC), false);
    return harness::run_main(arm, argc, argv);
}
