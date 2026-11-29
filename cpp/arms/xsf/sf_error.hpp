// xsf's error reporting for the xsf arms. Compiled with SP_SPECFUN_ERROR, xsf declares
// `void xsf::set_error(const char *func_name, sf_error_t code, const char *fmt, ...)` and calls it
// on every special-function error (domain, singular, overflow, underflow, loss of precision, ...),
// as SciPy's ufuncs do. Here it only records that it was called with a code other than
// SF_ERROR_OK: the entry's status is 1 when the call raised one. The value is what xsf returns
// (set_error_and_nan sets its NaN whatever the handler does).
#pragma once
#include <cstdarg>

#include "xsf/error.h"

namespace xsf_arm {
inline int sf_err = 0;
}

namespace xsf {
void set_error(const char *, sf_error_t code, const char *, ...) {
    if (code != SF_ERROR_OK) xsf_arm::sf_err = 1;
}
} // namespace xsf

// One f64 entry: status from set_error. EXPR uses `x`.
#define XSF_ENTRY(v, NAME, EXPR)                                                                              \
    (v).push_back(harness::f64_status(NAME, [](double x) {                                                    \
        xsf_arm::sf_err = 0;                                                                                  \
        double y_ = (EXPR);                                                                                   \
        return harness::Res<double>{y_, xsf_arm::sf_err != 0};                                               \
    }))
#define XSF_ENTRY_N(v, NAME, EXPR)                                                                            \
    (v).push_back(harness::f64_order_status(NAME, [](long n, double x) {                                      \
        xsf_arm::sf_err = 0;                                                                                  \
        double y_ = (EXPR);                                                                                   \
        return harness::Res<double>{y_, xsf_arm::sf_err != 0};                                               \
    }))
