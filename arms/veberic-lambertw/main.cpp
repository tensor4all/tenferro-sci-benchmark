// Arm `veberic-lambertw`: Darko Veberic's C++ Lambert W (https://github.com/DarkoVeberic/LambertW,
// commit c214605a70eba6015f124a86aabf204a612f2ac0, the head of master; the repository has no
// tags), `utl::LambertW<branch>(double)` from LambertW.cc, f64 only.
//
// | canonical | call |
// | --- | --- |
// | `lambertw0` | `utl::LambertW<0>(x)` |
// | `lambertwm1` | `utl::LambertW<-1>(x)` |
//
// Nothing else in scope. No entry is derived. Errors are in the value only (NaN outside the
// domain, no flag): no status sidecar. FukushimaLambertW.cc (the same repository's port of
// Fukushima's algorithm) is not the library's default entry point and is not used.
//
// Licence: README.md "Released under dual licence: the GPL version 2 and the two-clause BSD
// license", with LICENSE-BSD-2C.txt (Copyright (c) 2014 Darko Veberic) and LICENSE-GPL-v2.txt in
// the repository; the source files themselves (LambertW.h, LambertW.cc, Horner.h) still carry a
// 2011 GPL-3.0-or-later notice. This arm uses the BSD-2-Clause option the README offers; it is a
// separate executable either way.
#include "LambertW.h"
#include "harness.hpp"

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    arm.entries.push_back(harness::f64("lambertw0", [](double x) { return utl::LambertW<0>(x); }));
    arm.entries.push_back(harness::f64("lambertwm1", [](double x) { return utl::LambertW<-1>(x); }));
    return harness::run_main(arm, argc, argv);
}
