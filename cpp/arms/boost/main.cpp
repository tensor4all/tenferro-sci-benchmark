// Arms `boost`, `boost-nopromote`, `boost-float128` and `boost-cpp_double_double`: Boost.Math
// (header-only) from the Boost 1.92.0 release. One source, four executables, selected by
// BOOST_ARM_VARIANT at compile time (each arm's build.sh):
//
// | variant | arm | type | evaluation |
// | --- | --- | --- | --- |
// | 1 | `boost` | f64 | `double`, the default policy's `promote_double<true>`: double arguments are evaluated in `long double` (x87, 64-bit significand) and rounded back |
// | 2 | `boost-nopromote` | f64 | `double` with `promote_double<false>`: evaluated in `double` |
// | 3 | `boost-float128` | df64 | `boost::multiprecision::float128` (`__float128`, 113 bits, libquadmath for the elementary functions) |
// | 4 | `boost-cpp_double_double` | df64 | `boost::multiprecision::cpp_double_double` (a double-double, `cpp_double_fp_backend<double>`, new in Boost 1.89) |
//
// Policy: Boost's default policy, except that every error that throws by default is reported
// through errno instead (Boost.Math "Error Handling Policies": `errno_on_error` sets ::errno and
// returns the value the error category documents, NaN for a domain error, +-inf for an overflow):
// domain_error, pole_error, overflow_error, evaluation_error and rounding_error are
// `errno_on_error`. underflow_error, denorm_error and indeterminate_result_error keep their
// default `ignore_error`. Status: each call clears errno first; status = 1 when errno is set
// afterwards, by a Boost policy or by a C library call inside the function (for example glibc's
// exp/expl setting ERANGE on underflow).
//
// Mapping (canonical -> call; `Pol` is the policy above, `x` is `T`):
//
// | canonical | call |
// | --- | --- |
// | `j0 j1` | `cyl_bessel_j(0, x, Pol())`, `cyl_bessel_j(1, x, Pol())`: an `int` order selects Boost's integer-order path (bessel.hpp, `bessel_int_tag`: `bessel_j0`/`bessel_j1`) when T has at most 64 bits; for float128 and cpp_double_double the library's own dispatch uses its general algorithm (`bessel_no_int_tag`, bessel.hpp `bessel_traits`) |
// | `y0 y1`, `yn` | `cyl_neumann(n, x, Pol())`, `n = 0, 1, --order` as `int` |
// | `i0 i1` | `cyl_bessel_i(0, x, Pol())`, `cyl_bessel_i(1, x, Pol())` |
// | `k0 k1`, `kn` | `cyl_bessel_k(n, x, Pol())`, `n = 0, 1, --order` as `int` |
// | `exp1` | `expint(1, x, Pol())` (Boost's `expint(n, z)` is E_n; E_1 at n = 1) |
// | `expn` | `expint(n, x, Pol())`, `n = --order` as `unsigned` |
// | `expi` | `expint(x, Pol())` (Ei) |
// | `lambertw0`, `lambertwm1` | `lambert_w0(x, Pol())`, `lambert_wm1(x, Pol())` |
//
// Not provided (no Boost.Math function): the exponentially scaled `i0e i1e k0e k1e`
// (an adapter-made `exp(-|x|) * i0(x)` would be an identity), `scaled_exp1`, `si ci shi chi`,
// `spence` (Boost.Math 1.92 has no dilogarithm), `exprel` (Boost has `expm1`, not `exprel`).
// No entry is derived.
//
// Df64 (variants 3 and 4): the input pair (hi, lo) becomes T exactly where T can hold it:
// float128 as `(__float128)hi + (__float128)lo` (exact when the pair fits in 113 bits), and
// cpp_double_double from its backend's (hi, lo) constructor (the pair itself). The result is
// rounded to the nearest normalized double-double: float128 as hi = RN(y), lo = RN(y - hi);
// cpp_double_double is already a double-double and its two words are written as they are.
#include <cerrno>
#include <limits>

#include <boost/math/special_functions/bessel.hpp>
#include <boost/math/special_functions/expint.hpp>
#include <boost/math/special_functions/hypergeometric_1F1.hpp>
#include <boost/math/special_functions/hypergeometric_pFq.hpp>
#include <boost/math/special_functions/lambert_w.hpp>
#include <boost/version.hpp>

#include "dd_convert.hpp"
#include "harness.hpp"

#if BOOST_ARM_VARIANT == 3
#include <boost/multiprecision/float128.hpp>
#elif BOOST_ARM_VARIANT == 4
#include <boost/multiprecision/cpp_double_fp.hpp>
#endif

using harness::Dd;
using harness::Res;
namespace bm = boost::math;
namespace bp = boost::math::policies;

using Pol = bp::policy<bp::domain_error<bp::errno_on_error>, bp::pole_error<bp::errno_on_error>,
                       bp::overflow_error<bp::errno_on_error>, bp::evaluation_error<bp::errno_on_error>,
                       bp::rounding_error<bp::errno_on_error>
#if BOOST_ARM_VARIANT == 2
                       ,
                       bp::promote_double<false>
#endif
                       >;

#if BOOST_ARM_VARIANT == 1 || BOOST_ARM_VARIANT == 2
using T = double;
#define ENTRY(NAME, EXPR)                                                                                      \
    v.push_back(harness::f64_status(NAME, [](double x) {                                                      \
        errno = 0;                                                                                            \
        double y_ = (EXPR);                                                                                   \
        return Res<double>{y_, errno != 0};                                                                   \
    }))
#define ENTRY_N(NAME, EXPR)                                                                                    \
    v.push_back(harness::f64_order_status(NAME, [](long n, double x) {                                        \
        errno = 0;                                                                                            \
        double y_ = (EXPR);                                                                                   \
        return Res<double>{y_, errno != 0};                                                                   \
    }))
#define ENTRY_TUPLE(NAME, ARITY, EXPR)                                                                         \
    v.push_back(harness::f64_tuple_status(NAME, ARITY, [](const double *x) {                                  \
        errno = 0;                                                                                            \
        try {                                                                                                 \
            double y_ = (EXPR);                                                                              \
            return Res<double>{y_, errno != 0};                                                               \
        } catch (...) {                                                                                       \
            return Res<double>{std::numeric_limits<double>::quiet_NaN(), true};                               \
        }                                                                                                     \
    }))
#else
#if BOOST_ARM_VARIANT == 3
using T = boost::multiprecision::float128;
static inline T to_T(double hi, double lo) { return T(harness::q_from_dd(hi, lo)); }
static inline Dd from_T(const T &y) { return harness::dd_from_q(y.backend().value()); }
#else
using T = boost::multiprecision::cpp_double_double;
static inline T to_T(double hi, double lo) {
    T x;
    x.backend() = boost::multiprecision::backends::cpp_double_fp_backend<double>(hi, lo);
    return x;
}
static inline Dd from_T(const T &y) {
    return harness::dd_from_parts(y.backend().crep().first, y.backend().crep().second);
}
#endif
#define ENTRY(NAME, EXPR)                                                                                      \
    v.push_back(harness::df64_status(NAME, [](double hi, double lo) {                                         \
        errno = 0;                                                                                            \
        const T x = to_T(hi, lo);                                                                             \
        const T y_ = (EXPR);                                                                                  \
        return Res<Dd>{from_T(y_), errno != 0};                                                               \
    }))
#define ENTRY_N(NAME, EXPR)                                                                                    \
    v.push_back(harness::df64_order_status(NAME, [](long n, double hi, double lo) {                           \
        errno = 0;                                                                                            \
        const T x = to_T(hi, lo);                                                                             \
        const T y_ = (EXPR);                                                                                  \
        return Res<Dd>{from_T(y_), errno != 0};                                                               \
    }))
#endif

static const char INFO[] =
#include "build-info.inc"
    ;

int main(int argc, char **argv) {
    harness::Arm arm{INFO, {}};
    auto &v = arm.entries;
    ENTRY("j0", bm::cyl_bessel_j(0, x, Pol()));
    ENTRY("j1", bm::cyl_bessel_j(1, x, Pol()));
    ENTRY("y0", bm::cyl_neumann(0, x, Pol()));
    ENTRY("y1", bm::cyl_neumann(1, x, Pol()));
    ENTRY("i0", bm::cyl_bessel_i(0, x, Pol()));
    ENTRY("i1", bm::cyl_bessel_i(1, x, Pol()));
    ENTRY("k0", bm::cyl_bessel_k(0, x, Pol()));
    ENTRY("k1", bm::cyl_bessel_k(1, x, Pol()));
    ENTRY_N("kn", bm::cyl_bessel_k(static_cast<int>(n), x, Pol()));
    ENTRY_N("yn", bm::cyl_neumann(static_cast<int>(n), x, Pol()));
    ENTRY("exp1", bm::expint(1u, x, Pol()));
    ENTRY("expi", bm::expint(x, Pol()));
    ENTRY_N("expn", bm::expint(static_cast<unsigned>(n), x, Pol()));
    ENTRY("lambertw0", bm::lambert_w0(x, Pol()));
    ENTRY("lambertwm1", bm::lambert_wm1(x, Pol()));
#if BOOST_ARM_VARIANT == 1 || BOOST_ARM_VARIANT == 2
    ENTRY_TUPLE("hyp2f1", 4, bm::hypergeometric_pFq({x[0], x[1]}, {x[2]}, x[3], static_cast<double*>(nullptr), Pol()));
    ENTRY_TUPLE("hyp1f1", 3, bm::hypergeometric_1F1(x[0], x[1], x[2], Pol()));
#endif
    return harness::run_main(arm, argc, argv);
}
