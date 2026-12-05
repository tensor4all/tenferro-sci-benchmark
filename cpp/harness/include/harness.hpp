// The arm contract of docs/arm-contract.md for every C/C++/Fortran arm: info, list, eval (with
// the OUT.status sidecar) and time. It is the C++ counterpart of src/harness/src/lib.rs, and
// its loops are structurally the same:
//
// * An arm is a thin `main` that registers one Entry per (canonical function, scalar type), each
//   holding a lambda that calls its library, and hands them to harness::run_main. The harness
//   owns the command line, the file layout, the eval loop, the sidecar and the timed loops of
//   docs/protocol.md §6.
// * Each entry is monomorphized: drive<S, F> is a template over the lambda type, so the library
//   call is inlined into the loop exactly as the compiler chooses for that function, and the only
//   indirect call is the one that selects the entry (std::function, once per command).
//
// Layout: raw little-endian binary64. f64: one value per point; df64: two values per point, hi
// then lo. The .status sidecar holds one byte per point (0 ok, 1 an out-of-band library error:
// errno, a GSL status, an xsf sf_error, a C++ exception).
//
// Library errors in eval. C/C++ libraries do not panic; an out-of-band error is reported by the
// entry's lambda as Res::err. A C++ exception escaping the library is caught in eval only, per
// call: the value is written as NaN (both words for df64) with status 1, and the sidecar is then
// written even for an entry without other out-of-band errors (as the Rust harness does for a
// panic). The timed loops do not catch (as the Rust timed loops do not unwind): an exception there
// ends `time` with an error, so a timed array must not contain such inputs.
//
// Timing (docs/protocol.md §6), the same rules as the Rust harness:
// * The input is loaded and the output buffer allocated before the clock starts.
// * Priming: whole passes over the input until --prime-ms of wall time has passed
//   (prime_ms_actual is what it took, a whole number of passes). The priming rate fixes
//   passes_per_rep, the smallest whole number of passes that reaches --min-rep-ms at that rate, so
//   every repetition makes the same calls_per_rep calls.
// * Each pass stores every result in the output buffer (both modes), so the outputs of the last
//   pass are the buffer itself and outputs_sha256 hashes it in the eval layout.
// * Throughput: the results are also summed into an accumulator (hi and lo words separately for
//   df64) that is made opaque after every pass; the input pointer is made opaque before every
//   pass, so no pass can be hoisted or merged.
// * Latency: input i is from_bits(bits(x[i]) ^ (bits(f(previous)) & m)) (both words for df64), with
//   m = opaque(mask) and mask = 0 in every real run.
//
// Opaque values. Rust uses std::hint::black_box. Here the same effect comes from empty GCC/Clang
// extended-asm statements, which the compiler must assume read and modify their operands:
// * opaque_value(v): asm volatile("" : "+m"(v) : : "memory") -- v must be materialized in memory
//   and may have been changed, so the accumulation cannot be dropped or folded across passes;
// * opaque_ptr(p): asm volatile("" : "+r"(p)) -- the compiler cannot prove two passes read the
//   same memory through p, so a pass cannot be hoisted;
// * opaque_u64(m): asm volatile("" : "+r"(m)) -- the latency mask: the compiler cannot see that
//   m is zero, so each call's input depends on the previous call's result, and the calls form one
//   dependent chain. With m = 0 the inputs are exactly x[i], so the outputs equal eval's bit for
//   bit (checked by the tests).
#pragma once

#include <cmath>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <functional>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace harness {

// ---- opaque values (see the header comment) ----
template <class T>
inline __attribute__((always_inline)) void opaque_value(T &v) {
    asm volatile("" : "+m"(v) : : "memory");
}
template <class T>
inline __attribute__((always_inline)) T *opaque_ptr(T *p) {
    asm volatile("" : "+r"(p));
    return p;
}
inline __attribute__((always_inline)) uint64_t opaque_u64(uint64_t m) {
    asm volatile("" : "+r"(m));
    return m;
}

inline uint64_t bits(double x) {
    uint64_t u;
    std::memcpy(&u, &x, 8);
    return u;
}
inline double from_bits(uint64_t u) {
    double x;
    std::memcpy(&x, &u, 8);
    return x;
}

// A double-double as the contract stores it: hi, then lo.
struct Dd {
    double hi, lo;
};

// A library result: the value and the out-of-band error flag.
template <class S>
struct Res {
    S y;
    bool err;
};

template <class S>
struct Scalar;

template <>
struct Scalar<double> {
    static constexpr const char *TYPE = "f64";
    static constexpr size_t WORDS = 1;
    static inline double read(const double *w) { return w[0]; }
    static inline void write(double v, double *w) { w[0] = v; }
    static inline double chain(double x, double prev, uint64_t m) { return from_bits(bits(x) ^ (bits(prev) & m)); }
    static inline void accumulate(double *acc, double y) { acc[0] += y; }
    static inline double nan() { return std::nan(""); }
    static inline double zero() { return 0.0; }
};

template <>
struct Scalar<Dd> {
    static constexpr const char *TYPE = "df64";
    static constexpr size_t WORDS = 2;
    static inline Dd read(const double *w) { return Dd{w[0], w[1]}; }
    static inline void write(Dd v, double *w) {
        w[0] = v.hi;
        w[1] = v.lo;
    }
    static inline Dd chain(Dd x, Dd prev, uint64_t m) {
        return Dd{from_bits(bits(x.hi) ^ (bits(prev.hi) & m)), from_bits(bits(x.lo) ^ (bits(prev.lo) & m))};
    }
    static inline void accumulate(double *acc, Dd y) {
        acc[0] += y.hi;
        acc[1] += y.lo;
    }
    static inline Dd nan() { return Dd{std::nan(""), std::nan("")}; }
    static inline Dd zero() { return Dd{0.0, 0.0}; }
};

enum class Mode { Throughput, Latency };

struct TimeOpts {
    Mode mode;
    double prime_ms;
    size_t reps;
    double min_rep_ms;
    uint64_t mask; // 0 in every real run; the tests set it to show that the chain is real
};

struct TimeResult {
    std::vector<double> ns_per_call, rep_ms;
    uint64_t calls_per_rep = 0, passes_per_rep = 0, prime_passes = 0, status_errors_last_pass = 0;
    size_t points = 0;
    double prime_ms_actual = 0;
    std::vector<double> outputs; // eval layout, the last pass
};

struct EvalResult {
    std::vector<double> outputs;  // eval layout
    std::vector<uint8_t> status;  // one byte per point
    uint64_t exceptions = 0;      // C++ exceptions caught (status 1, value NaN)
    std::string first_exception;  // what() of the first
};

// Monotonic wall clock in ns (CLOCK_MONOTONIC, as Rust's Instant on Linux).
uint64_t now_ns();

// ---- the driver: one monomorphized copy per entry lambda ----
template <class S, class F>
EvalResult eval_points(const F &f, const std::vector<double> &words) {
    using T = Scalar<S>;
    const size_t n = words.size() / T::WORDS;
    EvalResult r;
    r.outputs.assign(n * T::WORDS, 0.0);
    r.status.assign(n, 0);
    for (size_t i = 0; i < n; i++) {
        S x = T::read(&words[i * T::WORDS]);
        Res<S> y;
        try {
            y = f(x);
        } catch (const std::exception &e) {
            y = Res<S>{T::nan(), true};
            if (r.exceptions++ == 0) r.first_exception = e.what();
        } catch (...) {
            y = Res<S>{T::nan(), true};
            if (r.exceptions++ == 0) r.first_exception = "(not a std::exception)";
        }
        T::write(y.y, &r.outputs[i * T::WORDS]);
        r.status[i] = y.err ? 1 : 0;
    }
    return r;
}

template <class S, class F>
EvalResult eval_tuple_points(const F &f, const std::vector<double> &words, size_t arity) {
    using T = Scalar<S>;
    const size_t n = words.size() / (T::WORDS * arity);
    std::vector<S> xs(words.size() / T::WORDS);
    for (size_t i = 0; i < xs.size(); i++) xs[i] = T::read(&words[i * T::WORDS]);
    EvalResult r;
    r.outputs.assign(n * T::WORDS, 0.0);
    r.status.assign(n, 0);
    for (size_t i = 0; i < n; i++) {
        Res<S> y;
        try {
            y = f(xs.data() + i * arity);
        } catch (const std::exception &e) {
            y = Res<S>{T::nan(), true};
            if (r.exceptions++ == 0) r.first_exception = e.what();
        } catch (...) {
            y = Res<S>{T::nan(), true};
            if (r.exceptions++ == 0) r.first_exception = "(not a std::exception)";
        }
        T::write(y.y, &r.outputs[i * T::WORDS]);
        r.status[i] = y.err ? 1 : 0;
    }
    return r;
}

template <class S, class F>
__attribute__((noinline)) void pass_throughput(const F &f, const S *x, S *out, size_t n, double *acc, uint64_t *errs) {
    x = opaque_ptr(x);
    double a[2] = {acc[0], acc[1]};
    uint64_t e = 0;
    for (size_t i = 0; i < n; i++) {
        Res<S> r = f(x[i]);
        out[i] = r.y;
        Scalar<S>::accumulate(a, r.y);
        e += r.err;
    }
    opaque_value(a[0]);
    opaque_value(a[1]);
    acc[0] = a[0];
    acc[1] = a[1];
    opaque_value(e);
    *errs = e;
}

template <class S, class F>
__attribute__((noinline)) void pass_latency(const F &f, const S *x, S *out, size_t n, uint64_t m, S *prev,
                                            uint64_t *errs) {
    x = opaque_ptr(x);
    S p = *prev;
    uint64_t e = 0;
    for (size_t i = 0; i < n; i++) {
        Res<S> r = f(Scalar<S>::chain(x[i], p, m));
        out[i] = r.y;
        p = r.y;
        e += r.err;
    }
    *prev = p;
    opaque_value(e);
    *errs = e;
}

template <class S, class F>
TimeResult time_points(const F &f, const std::vector<double> &words, const TimeOpts &opts) {
    using T = Scalar<S>;
    const size_t n = words.size() / T::WORDS;
    std::vector<S> xs(n), out(n, T::zero());
    for (size_t i = 0; i < n; i++) xs[i] = T::read(&words[i * T::WORDS]);
    double acc[2] = {0.0, 0.0};
    uint64_t errs = 0;
    S prev = T::zero();
    const uint64_t m = opaque_u64(opts.mask);
    const Mode mode = opts.mode;
    auto pass = [&]() {
        if (mode == Mode::Throughput)
            pass_throughput<S, F>(f, xs.data(), out.data(), n, acc, &errs);
        else
            pass_latency<S, F>(f, xs.data(), out.data(), n, m, &prev, &errs);
    };

    TimeResult r;
    const uint64_t t0 = now_ns();
    uint64_t prime_passes = 0;
    for (;;) {
        pass();
        prime_passes++;
        if ((now_ns() - t0) * 1e-6 >= opts.prime_ms) break;
    }
    const double prime_ms_actual = (now_ns() - t0) * 1e-6;
    const double per_pass_ms = prime_ms_actual / static_cast<double>(prime_passes);
    uint64_t passes = 1;
    if (per_pass_ms > 0.0) {
        passes = static_cast<uint64_t>(std::ceil(opts.min_rep_ms / per_pass_ms));
        if (passes < 1) passes = 1;
    }
    for (size_t k = 0; k < opts.reps; k++) {
        const uint64_t t = now_ns();
        for (uint64_t p = 0; p < passes; p++) pass();
        const uint64_t e = now_ns() - t;
        r.ns_per_call.push_back(static_cast<double>(e) / (static_cast<double>(passes) * static_cast<double>(n ? n : 1)));
        r.rep_ms.push_back(e * 1e-6);
    }
    opaque_value(acc[0]);
    opaque_value(acc[1]);

    r.outputs.resize(n * T::WORDS);
    for (size_t i = 0; i < n; i++) T::write(out[i], &r.outputs[i * T::WORDS]);
    r.calls_per_rep = passes * n;
    r.passes_per_rep = passes;
    r.points = n;
    r.prime_ms_actual = prime_ms_actual;
    r.prime_passes = prime_passes;
    r.status_errors_last_pass = errs;
    return r;
}

template <class S, class F>
__attribute__((noinline)) void pass_tuple_throughput(const F &f, const S *xs, S *out, size_t n, size_t arity,
                                                    double *acc, uint64_t *errs) {
    xs = opaque_ptr(xs);
    double a[2] = {acc[0], acc[1]};
    uint64_t e = 0;
    for (size_t i = 0; i < n; i++) {
        Res<S> r = f(xs + i * arity);
        out[i] = r.y;
        Scalar<S>::accumulate(a, r.y);
        e += r.err;
    }
    opaque_value(a[0]);
    opaque_value(a[1]);
    acc[0] = a[0];
    acc[1] = a[1];
    opaque_value(e);
    *errs = e;
}

template <class S, class F>
TimeResult time_tuple_points(const F &f, const std::vector<double> &words, size_t arity, const TimeOpts &opts) {
    using T = Scalar<S>;
    const size_t n = words.size() / (T::WORDS * arity);
    std::vector<S> xs(words.size() / T::WORDS), out(n, T::zero());
    for (size_t i = 0; i < xs.size(); i++) xs[i] = T::read(&words[i * T::WORDS]);
    double acc[2] = {0.0, 0.0};
    uint64_t errs = 0;
    auto pass = [&]() { pass_tuple_throughput<S, F>(f, xs.data(), out.data(), n, arity, acc, &errs); };

    TimeResult r;
    const uint64_t t0 = now_ns();
    uint64_t prime_passes = 0;
    for (;;) {
        pass();
        prime_passes++;
        if ((now_ns() - t0) * 1e-6 >= opts.prime_ms) break;
    }
    const double prime_ms_actual = (now_ns() - t0) * 1e-6;
    const double per_pass_ms = prime_ms_actual / static_cast<double>(prime_passes);
    uint64_t passes = 1;
    if (per_pass_ms > 0.0) passes = std::max<uint64_t>(1, static_cast<uint64_t>(std::ceil(opts.min_rep_ms / per_pass_ms)));
    for (size_t k = 0; k < opts.reps; k++) {
        const uint64_t t = now_ns();
        for (uint64_t p = 0; p < passes; p++) pass();
        const uint64_t e = now_ns() - t;
        r.ns_per_call.push_back(static_cast<double>(e) / (static_cast<double>(passes) * static_cast<double>(n ? n : 1)));
        r.rep_ms.push_back(e * 1e-6);
    }
    opaque_value(acc[0]);
    opaque_value(acc[1]);
    r.outputs.resize(n * T::WORDS);
    for (size_t i = 0; i < n; i++) T::write(out[i], &r.outputs[i * T::WORDS]);
    r.calls_per_rep = passes * n;
    r.passes_per_rep = passes;
    r.points = n;
    r.prime_ms_actual = prime_ms_actual;
    r.prime_passes = prime_passes;
    r.status_errors_last_pass = errs;
    return r;
}

// One (function, type) an arm provides.
struct Entry {
    std::string function, type;
    size_t arity = 1;
    bool has_order = false, derived = false, status = false;
    std::function<EvalResult(std::optional<long>, const std::vector<double> &)> eval;
    std::function<TimeResult(std::optional<long>, const std::vector<double> &, const TimeOpts &)> time;
    Entry &mark_derived() {
        derived = true;
        return *this;
    }
};

long need_order(std::optional<long> o);
void no_order(std::optional<long> o);

// f64 -> f64, errors in the value only.
template <class F>
Entry f64(const char *name, F f) {
    auto g = [f](double x) { return Res<double>{f(x), false}; };
    Entry e{name, "f64"};
    e.eval = [g](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_points<double>(g, w);
    };
    e.time = [g](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        return time_points<double>(g, w, t);
    };
    return e;
}

// f64 -> Res<double> (value, out-of-band error flag).
template <class F>
Entry f64_status(const char *name, F f) {
    Entry e{name, "f64"};
    e.status = true;
    e.eval = [f](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_points<double>(f, w);
    };
    e.time = [f](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        return time_points<double>(f, w, t);
    };
    return e;
}

template <class F>
Entry f64_tuple(const char *name, size_t arity, F f) {
    Entry e{name, "f64"};
    e.arity = arity;
    e.eval = [f, arity](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_tuple_points<double>([&](const double *x) { return Res<double>{f(x), false}; }, w, arity);
    };
    e.time = [f, arity](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        if (t.mode != Mode::Throughput) throw std::invalid_argument("tuple functions support throughput timing only");
        return time_tuple_points<double>([&](const double *x) { return Res<double>{f(x), false}; }, w, arity, t);
    };
    return e;
}

template <class F>
Entry f64_tuple_status(const char *name, size_t arity, F f) {
    Entry e{name, "f64"};
    e.arity = arity;
    e.status = true;
    e.eval = [f, arity](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_tuple_points<double>([&](const double *x) { return f(x); }, w, arity);
    };
    e.time = [f, arity](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        if (t.mode != Mode::Throughput) throw std::invalid_argument("tuple functions support throughput timing only");
        return time_tuple_points<double>([&](const double *x) { return f(x); }, w, arity, t);
    };
    return e;
}

// (n, f64) -> f64.
template <class F>
Entry f64_order(const char *name, F f) {
    Entry e{name, "f64"};
    e.has_order = true;
    e.eval = [f](std::optional<long> o, const std::vector<double> &w) {
        const long n = need_order(o);
        auto g = [f, n](double x) { return Res<double>{f(n, x), false}; };
        return eval_points<double>(g, w);
    };
    e.time = [f](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        const long n = need_order(o);
        auto g = [f, n](double x) { return Res<double>{f(n, x), false}; };
        return time_points<double>(g, w, t);
    };
    return e;
}

// (n, f64) -> Res<double>.
template <class F>
Entry f64_order_status(const char *name, F f) {
    Entry e{name, "f64"};
    e.has_order = true;
    e.status = true;
    e.eval = [f](std::optional<long> o, const std::vector<double> &w) {
        const long n = need_order(o);
        auto g = [f, n](double x) { return f(n, x); };
        return eval_points<double>(g, w);
    };
    e.time = [f](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        const long n = need_order(o);
        auto g = [f, n](double x) { return f(n, x); };
        return time_points<double>(g, w, t);
    };
    return e;
}

// (hi, lo) -> Dd.
template <class F>
Entry df64(const char *name, F f) {
    auto g = [f](Dd x) { return Res<Dd>{f(x.hi, x.lo), false}; };
    Entry e{name, "df64"};
    e.eval = [g](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_points<Dd>(g, w);
    };
    e.time = [g](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        return time_points<Dd>(g, w, t);
    };
    return e;
}

// (hi, lo) -> Res<Dd>.
template <class F>
Entry df64_status(const char *name, F f) {
    auto g = [f](Dd x) { return f(x.hi, x.lo); };
    Entry e{name, "df64"};
    e.status = true;
    e.eval = [g](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_points<Dd>(g, w);
    };
    e.time = [g](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        return time_points<Dd>(g, w, t);
    };
    return e;
}

template <class F>
Entry df64_tuple(const char *name, size_t arity, F f) {
    Entry e{name, "df64"};
    e.arity = arity;
    e.eval = [f, arity](std::optional<long> o, const std::vector<double> &w) {
        no_order(o);
        return eval_tuple_points<Dd>([&](const Dd *x) { return Res<Dd>{f(x), false}; }, w, arity);
    };
    e.time = [f, arity](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        no_order(o);
        if (t.mode != Mode::Throughput) throw std::invalid_argument("tuple functions support throughput timing only");
        return time_tuple_points<Dd>([&](const Dd *x) { return Res<Dd>{f(x), false}; }, w, arity, t);
    };
    return e;
}

// (n, hi, lo) -> Dd.
template <class F>
Entry df64_order(const char *name, F f) {
    Entry e{name, "df64"};
    e.has_order = true;
    e.eval = [f](std::optional<long> o, const std::vector<double> &w) {
        const long n = need_order(o);
        auto g = [f, n](Dd x) { return Res<Dd>{f(n, x.hi, x.lo), false}; };
        return eval_points<Dd>(g, w);
    };
    e.time = [f](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        const long n = need_order(o);
        auto g = [f, n](Dd x) { return Res<Dd>{f(n, x.hi, x.lo), false}; };
        return time_points<Dd>(g, w, t);
    };
    return e;
}

// (n, hi, lo) -> Res<Dd>.
template <class F>
Entry df64_order_status(const char *name, F f) {
    Entry e{name, "df64"};
    e.has_order = true;
    e.status = true;
    e.eval = [f](std::optional<long> o, const std::vector<double> &w) {
        const long n = need_order(o);
        auto g = [f, n](Dd x) { return f(n, x.hi, x.lo); };
        return eval_points<Dd>(g, w);
    };
    e.time = [f](std::optional<long> o, const std::vector<double> &w, const TimeOpts &t) {
        const long n = need_order(o);
        auto g = [f, n](Dd x) { return f(n, x.hi, x.lo); };
        return time_points<Dd>(g, w, t);
    };
    return e;
}

// An arm: its embedded build record (build-info.json, printed by info) and its entries.
struct Arm {
    const char *info_json;
    std::vector<Entry> entries;
};

// Runs one command line (without the program name); returns the text for stdout, or throws
// UsageError.
struct UsageError : std::runtime_error {
    using std::runtime_error::runtime_error;
};
std::string run_command(const Arm &arm, const std::vector<std::string> &args);

// The arm's main: runs the command line, exits 0, or 2 with "error: ..." on stderr.
int run_main(const Arm &arm, int argc, char **argv);

std::string sha256_hex(const void *data, size_t len);

} // namespace harness
