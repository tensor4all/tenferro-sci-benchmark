// A toy arm for the C++ harness's own tests (tests/harness/test_cxx_harness.py), the counterpart
// of src/harness/src/bin/harness-selftest.rs. Not an arm of the campaign.
#include <cmath>
#include <stdexcept>

#include "harness.hpp"

using harness::Dd;
using harness::Res;

int main(int argc, char **argv) {
    harness::Arm arm{"{\n\"arm\": \"cxx-harness-selftest\",\n\"library\": \"none\"\n}\n", {}};
    auto &v = arm.entries;
    // sq(x) = x*x + 1/4: never zero, so a nonzero latency mask changes the next input.
    v.push_back(harness::f64("sq", [](double x) { return x * x + 0.25; }));
    // sqrt with an out-of-band error flag for x < 0 (value NaN, as returned).
    v.push_back(harness::f64_status("sqrt_status", [](double x) { return Res<double>{std::sqrt(x), x < 0.0}; }));
    // lin(n, x) = n x + 1/2.
    v.push_back(harness::f64_order("lin", [](long n, double x) { return static_cast<double>(n) * x + 0.5; }));
    // dot2(a, b) = a + 2b: fixed-arity tuple input in argument order.
    v.push_back(harness::f64_tuple("dot2", 2, [](const double *x) { return x[0] + 2.0 * x[1]; }));
    // dd2(a, b) = (a.hi + 2b.hi, a.lo + 2b.lo).
    v.push_back(harness::df64_tuple("dd2", 2, [](const Dd *x) {
                    return Dd{x[0].hi + 2.0 * x[1].hi, x[0].lo + 2.0 * x[1].lo};
                }));
    // dd(hi, lo) = (2 hi + 1, 3 lo): distinguishes the two words.
    v.push_back(harness::df64("dd", [](double hi, double lo) { return Dd{2.0 * hi + 1.0, 3.0 * lo}; }));
    v.push_back(harness::df64_order("ddn", [](long n, double hi, double lo) {
                    return Dd{hi + static_cast<double>(n), lo};
                }).mark_derived());
    // Throws at x = 13 (a library exception); x + 1 elsewhere.
    v.push_back(harness::f64("throw13", [](double x) {
        if (x == 13.0) throw std::domain_error("thirteen");
        return x + 1.0;
    }));
    v.push_back(harness::df64("throw13", [](double hi, double lo) {
        if (hi == 13.0) throw std::domain_error("thirteen");
        return Dd{hi + 1.0, lo};
    }));
    return harness::run_main(arm, argc, argv);
}
