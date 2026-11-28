// Arm `specfun`: W. J. Cody's SPECFUN, ACM TOMS Algorithm 715 (TOMS 19(1), 1993, with the
// changes of the Price remark, TOMS 22(2)), Fortran 77, f64 only. The Fortran function
// subprograms are called through the bind(C) wrappers of specfun_c.f90.
//
// | canonical | call (TOMS 715 primary entry) |
// | --- | --- |
// | `j0 y0` | `BESJ0(X)`, `BESY0(X)` (packet CALJY0) |
// | `j1 y1` | `BESJ1(X)`, `BESY1(X)` (packet CALJY1) |
// | `i0 i0e` | `BESI0(X)`, `BESEI0(X)` = `exp(-|X|) I0(X)` (packet CALCI0) |
// | `i1 i1e` | `BESI1(X)`, `BESEI1(X)` = `exp(-|X|) I1(X)` (packet CALCI1) |
// | `k0 k0e` | `BESK0(X)`, `BESEK0(X)` = `exp(X) K0(X)` (packet CALCK0) |
// | `k1 k1e` | `BESK1(X)`, `BESEK1(X)` = `exp(X) K1(X)` (packet CALCK1) |
// | `expi` | `EI(X)` = Ei(X), `X .NE. 0` (packet CALCEI) |
// | `exp1` | `EONE(X)` = `-Ei(-X)` = E1(X), `X .GT. 0` (packet CALCEI) |
//
// Not provided: `kn yn` (TOMS 715 has RKBESL and RYBESL, sequences of real orders alpha + k
// from a fractional part alpha in [0, 1); a real-order routine at an integer order is not counted
// as provided, workstream B decision 5), `expn`, `scaled_exp1` (EXPEI is exp(-x) Ei(x), and
// x e^x E1(x) would need an adapter identity), `si ci shi chi spence exprel lambertw*`. No entry
// is derived. Errors are in the value only (the packets return documented values such as
// -XINF or XINF and set no flag), so there is no status sidecar.
#include "harness.hpp"

extern "C" {
double specfun_besj0(double);
double specfun_besy0(double);
double specfun_besj1(double);
double specfun_besy1(double);
double specfun_besi0(double);
double specfun_besei0(double);
double specfun_besi1(double);
double specfun_besei1(double);
double specfun_besk0(double);
double specfun_besek0(double);
double specfun_besk1(double);
double specfun_besek1(double);
double specfun_ei(double);
double specfun_eone(double);
}

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    v.push_back(harness::f64("j0", [](double x) { return specfun_besj0(x); }));
    v.push_back(harness::f64("j1", [](double x) { return specfun_besj1(x); }));
    v.push_back(harness::f64("y0", [](double x) { return specfun_besy0(x); }));
    v.push_back(harness::f64("y1", [](double x) { return specfun_besy1(x); }));
    v.push_back(harness::f64("i0", [](double x) { return specfun_besi0(x); }));
    v.push_back(harness::f64("i1", [](double x) { return specfun_besi1(x); }));
    v.push_back(harness::f64("i0e", [](double x) { return specfun_besei0(x); }));
    v.push_back(harness::f64("i1e", [](double x) { return specfun_besei1(x); }));
    v.push_back(harness::f64("k0", [](double x) { return specfun_besk0(x); }));
    v.push_back(harness::f64("k1", [](double x) { return specfun_besk1(x); }));
    v.push_back(harness::f64("k0e", [](double x) { return specfun_besek0(x); }));
    v.push_back(harness::f64("k1e", [](double x) { return specfun_besek1(x); }));
    v.push_back(harness::f64("expi", [](double x) { return specfun_ei(x); }));
    v.push_back(harness::f64("exp1", [](double x) { return specfun_eone(x); }));
    return harness::run_main(arm, argc, argv);
}
