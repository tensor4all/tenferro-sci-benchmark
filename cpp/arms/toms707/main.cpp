// ACM TOMS Algorithm 707 (CONHYP), called through a Fortran wrapper for real arguments.
// Copyright 1989 Michigan Technological University. The source retains its original notice.
// Nardin, Perger and Bhalla, ACM TOMS 18(3), 345-349 (1992), Algorithm 707.
#include "harness.hpp"
#include <limits>

extern "C" void t4a_conhyp_real_(double *a, double *b, double *x, double *y);

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    arm.entries.push_back(harness::f64_tuple("hyp1f1", 3, [](const double *x) {
        double y = std::numeric_limits<double>::quiet_NaN();
        double a = x[0], b = x[1], z = x[2];
        t4a_conhyp_real_(&a, &b, &z, &y);
        return y;
    }));
    return harness::run_main(arm, argc, argv);
}
