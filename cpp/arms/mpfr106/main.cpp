// Arm `mpfr106`: GNU MPFR 4.2.2 (on GMP 6.3.0) at 106-bit working precision, for the Df64 table
// only (protocol §2). MPFR's functions are correctly rounded: each result is RN to 106 bits of
// the exact value at the exact input, which is then written as the nearest normalized
// double-double (exact: a 106-bit value is hi = RN(y) plus lo = y - hi, and y - hi has at most 54
// significant bits).
//
// | canonical | call (MPFR 4.2.2 manual, "Special Functions") | derived |
// | --- | --- | --- |
// | `j0 j1 y0 y1` | `mpfr_j0/j1/y0/y1(y, x, MPFR_RNDN)` | no |
// | `yn` | `mpfr_yn(y, n, x, MPFR_RNDN)`, `n = --order` | no |
// | `expi` | `mpfr_eint(y, x, MPFR_RNDN)` (Ei for x > 0; for x < 0 the manual says it is "the opposite of the E1 function at -op", which is Ei(x) again) | no |
// | `exp1` | `-mpfr_eint(-x)`: the identity the manual documents for negative arguments, E1(t) = -eint(-t); both negations are exact | yes |
// | `spence` | `mpfr_li2(y, 1 - x, MPFR_RNDN)`, SciPy's convention Li2(1 - x), with 1 - x formed exactly in MPFR (enough bits, then shrunk to its own minimal precision) | yes (exact argument transform) |
//
// `derived` marks every entry where the adapter does arithmetic of its own on the argument or
// the result; here that arithmetic is exact, so it adds no error. Not provided: MPFR has no
// modified Bessel functions, E_n for n >= 2, Si/Ci/Shi/Chi, exprel or Lambert W (jn exists
// but has no canonical function).
//
// Input: the pair (hi, lo) is added exactly (mpfr_add at 2300 bits, enough for any pair of
// doubles, then mpfr_prec_round to mpfr_min_prec, which is exact), so the function sees exactly
// hi + lo. Status: MPFR's flags are cleared before the call and status = 1 when the call raised
// the NaN or erange flag (a NaN result or a domain error; the 106-bit exponent range is MPFR's
// default and does not overflow for double inputs). The variables are allocated once, as a
// caller reusing mpfr_t variables would.
#include <mpfr.h>

#include "dd_convert.hpp"
#include "harness.hpp"

using harness::Dd;
using harness::Res;

static const char INFO[] =
#include "build-info.inc"
    ;

namespace {
constexpr mpfr_prec_t PREC = 106;
constexpr mpfr_prec_t WIDE = 2300;
mpfr_t xin, z, y, t;

inline void load(double hi, double lo) {
    mpfr_set_prec(xin, WIDE);
    mpfr_set_d(xin, hi, MPFR_RNDN);
    if (lo != 0.0 && mpfr_number_p(xin)) {
        mpfr_add_d(xin, xin, lo, MPFR_RNDN); // exact at WIDE bits
        mpfr_prec_round(xin, mpfr_min_prec(xin) < 2 ? 2 : mpfr_min_prec(xin), MPFR_RNDN); // exact
    }
}

inline bool flags() { return mpfr_nanflag_p() || mpfr_erangeflag_p(); }

// The nearest normalized double-double of the 106-bit y.
inline Dd out(const mpfr_t v) {
    double hi = mpfr_get_d(v, MPFR_RNDN);
    if (!std::isfinite(hi)) return harness::dd_from_parts(hi, 0.0);
    mpfr_sub_d(t, v, hi, MPFR_RNDN); // exact
    return Dd{hi, mpfr_get_d(t, MPFR_RNDN)};
}

#define MP(NAME, CALL, DERIVED)                                                                               \
    do {                                                                                                      \
        v.push_back(harness::df64_status(NAME, [](double hi, double lo) {                                     \
            load(hi, lo);                                                                                     \
            mpfr_clear_flags();                                                                               \
            CALL;                                                                                             \
            bool e = flags();                                                                                 \
            return Res<Dd>{out(y), e};                                                                        \
        }));                                                                                                  \
        if (DERIVED) v.back().mark_derived();                                                                 \
    } while (0)
} // namespace

int main(int argc, char **argv) {
    mpfr_init2(xin, WIDE);
    mpfr_init2(z, WIDE);
    mpfr_init2(y, PREC);
    mpfr_init2(t, PREC);
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    MP("j0", mpfr_j0(y, xin, MPFR_RNDN), false);
    MP("j1", mpfr_j1(y, xin, MPFR_RNDN), false);
    MP("y0", mpfr_y0(y, xin, MPFR_RNDN), false);
    MP("y1", mpfr_y1(y, xin, MPFR_RNDN), false);
    v.push_back(harness::df64_order_status("yn", [](long n, double hi, double lo) {
        load(hi, lo);
        mpfr_clear_flags();
        mpfr_yn(y, n, xin, MPFR_RNDN);
        bool e = flags();
        return Res<Dd>{out(y), e};
    }));
    MP("expi", mpfr_eint(y, xin, MPFR_RNDN), false);
    MP("exp1", (mpfr_neg(xin, xin, MPFR_RNDN), mpfr_eint(y, xin, MPFR_RNDN), mpfr_neg(y, y, MPFR_RNDN)), true);
    MP("spence",
       (mpfr_set_prec(z, WIDE), mpfr_ui_sub(z, 1, xin, MPFR_RNDN),
        (mpfr_number_p(z) && !mpfr_zero_p(z)) ? mpfr_prec_round(z, mpfr_min_prec(z) < 2 ? 2 : mpfr_min_prec(z), MPFR_RNDN) : 0,
        mpfr_li2(y, z, MPFR_RNDN)),
       true);
    return harness::run_main(arm, argc, argv);
}
