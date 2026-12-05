// SLATEC DCHU, the Fortran 77 Tricomi U routine, compiled as an independent public-domain arm.
#include "harness.hpp"

extern "C" {
double dchu_(double *a, double *b, double *x);
extern int t4a_slatec_status_;
}

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    arm.entries.push_back(harness::f64_tuple_status("hyperu", 3, [](const double *x) {
        t4a_slatec_status_ = 0;
        double a = x[0], b = x[1], z = x[2];
        const double y = dchu_(&a, &b, &z);
        return harness::Res<double>{y, t4a_slatec_status_ != 0};
    }));
    return harness::run_main(arm, argc, argv);
}
