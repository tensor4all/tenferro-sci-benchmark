// Arm `gsl`: the GNU Scientific Library 2.8 (GPL-3.0-or-later), built as a static library into a
// local prefix and linked into this executable only (protocol §2: a GPL arm is its own
// executable, never linked with another arm's library or with tenferro). f64 only.
//
// | canonical | call (GSL 2.8 manual, "Special Functions") |
// | --- | --- |
// | `j0 j1 y0 y1` | `gsl_sf_bessel_J0/J1/Y0/Y1(x)` |
// | `yn` | `gsl_sf_bessel_Yn(n, x)` |
// | `i0 i1`, `i0e i1e` | `gsl_sf_bessel_I0/I1(x)`, `gsl_sf_bessel_I0_scaled/I1_scaled(x)` = `exp(-|x|) I(x)` |
// | `k0 k1`, `k0e k1e` | `gsl_sf_bessel_K0/K1(x)`, `gsl_sf_bessel_K0_scaled/K1_scaled(x)` = `exp(x) K(x)` |
// | `kn` | `gsl_sf_bessel_Kn(n, x)` |
// | `exp1 expi expn` | `gsl_sf_expint_E1(x)`, `gsl_sf_expint_Ei(x)`, `gsl_sf_expint_En(n, x)` |
// | `si ci shi chi` | `gsl_sf_Si(x)`, `gsl_sf_Ci(x)`, `gsl_sf_Shi(x)`, `gsl_sf_Chi(x)` |
// | `spence` | `gsl_sf_dilog(1.0 - x)` (derived: GSL's dilogarithm is Li2(z) of a double z, so the adapter rounds 1 - x; see cpp/arms/voigt-li2/main.cpp for the same mapping and its error) |
// | `exprel` | `gsl_sf_exprel(x)` |
// | `lambertw0 lambertwm1` | `gsl_sf_lambert_W0(x)`, `gsl_sf_lambert_Wm1(x)` |
//
// Not provided: `scaled_exp1` (GSL has gsl_sf_expint_E1_scaled = e^x E1(x); x e^x E1(x) would be an
// adapter identity). Only `spence` is derived.
//
// Errors: the timed and evaluated function is GSL's ordinary API, the plain `double gsl_sf_f(x)`
// form. It calls the `_e` form and, when that returns a status other than GSL_SUCCESS (domain
// error, overflow, underflow, loss of accuracy, maximum iterations), reports it through
// `gsl_error`, which calls the installed error handler (specfunc/eval.h EVAL_RESULT ->
// GSL_ERROR_VAL), and returns the value. The default handler aborts; this arm installs a handler
// that only records the error (`gsl_set_error_handler(&record)`), so status = 1 exactly when GSL
// reported an error for the call. The `_e` forms would give the same status and value but return
// through a gsl_sf_result struct, which is not the API a caller normally uses.
#include <gsl/gsl_errno.h>
#include <gsl/gsl_sf_bessel.h>
#include <gsl/gsl_sf_dilog.h>
#include <gsl/gsl_sf_exp.h>
#include <gsl/gsl_sf_expint.h>
#include <gsl/gsl_sf_lambert.h>
#include <gsl/gsl_sf_hyperg.h>

#include "harness.hpp"

using harness::Res;

static int gsl_err = 0;
static void record(const char *, const char *, int, int) { gsl_err = 1; }

static const char INFO[] =
#include "build-info.inc"
    ;

#define G(NAME, EXPR)                                                                                          \
    v.push_back(harness::f64_status(NAME, [](double x) {                                                      \
        gsl_err = 0;                                                                                          \
        double y_ = (EXPR);                                                                                   \
        return Res<double>{y_, gsl_err != 0};                                                                 \
    }))
#define GN(NAME, EXPR)                                                                                         \
    v.push_back(harness::f64_order_status(NAME, [](long n, double x) {                                        \
        gsl_err = 0;                                                                                          \
        double y_ = (EXPR);                                                                                   \
        return Res<double>{y_, gsl_err != 0};                                                                 \
    }))
#define GT(NAME, ARITY, EXPR)                                                                                   \
    v.push_back(harness::f64_tuple_status(NAME, ARITY, [](const double *x) {                                   \
        gsl_err = 0;                                                                                          \
        double y_ = (EXPR);                                                                                  \
        return Res<double>{y_, gsl_err != 0};                                                                 \
    }))

int main(int argc, char **argv) {
    gsl_set_error_handler(&record);
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    G("j0", gsl_sf_bessel_J0(x));
    G("j1", gsl_sf_bessel_J1(x));
    G("y0", gsl_sf_bessel_Y0(x));
    G("y1", gsl_sf_bessel_Y1(x));
    G("i0", gsl_sf_bessel_I0(x));
    G("i1", gsl_sf_bessel_I1(x));
    G("i0e", gsl_sf_bessel_I0_scaled(x));
    G("i1e", gsl_sf_bessel_I1_scaled(x));
    G("k0", gsl_sf_bessel_K0(x));
    G("k1", gsl_sf_bessel_K1(x));
    G("k0e", gsl_sf_bessel_K0_scaled(x));
    G("k1e", gsl_sf_bessel_K1_scaled(x));
    GN("kn", gsl_sf_bessel_Kn(static_cast<int>(n), x));
    GN("yn", gsl_sf_bessel_Yn(static_cast<int>(n), x));
    G("exp1", gsl_sf_expint_E1(x));
    G("expi", gsl_sf_expint_Ei(x));
    GN("expn", gsl_sf_expint_En(static_cast<int>(n), x));
    G("si", gsl_sf_Si(x));
    G("ci", gsl_sf_Ci(x));
    G("shi", gsl_sf_Shi(x));
    G("chi", gsl_sf_Chi(x));
    G("spence", gsl_sf_dilog(1.0 - x));
    v.back().mark_derived();
    G("exprel", gsl_sf_exprel(x));
    G("lambertw0", gsl_sf_lambert_W0(x));
    G("lambertwm1", gsl_sf_lambert_Wm1(x));
    GT("hyp2f1", 4, gsl_sf_hyperg_2F1(x[0], x[1], x[2], x[3]));
    GT("hyp1f1", 3, gsl_sf_hyperg_1F1(x[0], x[1], x[2]));
    GT("hyperu", 3, gsl_sf_hyperg_U(x[0], x[1], x[2]));
    return harness::run_main(arm, argc, argv);
}
