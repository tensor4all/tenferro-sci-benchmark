# A toy arm for the Julia harness's own tests (tests/harness/test_julia_harness.py), the
# counterpart of cpp/harness/selftest/selftest.cpp and src/harness's harness-selftest.
# Not an arm of the campaign.
module HarnessSelftest

using BenchHarness

const ARM = Arm("{\n\"arm\": \"julia-harness-selftest\",\n\"library\": \"none\"\n}\n", Any[
    # sq(x) = x*x + 1/4: never zero, so a nonzero latency mask changes the next input.
    entry_f64("sq", x -> x * x + 0.25),
    # Base.sqrt throws a DomainError for x < 0: an out-of-band error (NaN, status 1 in eval).
    entry_f64("sqrt_status", x -> sqrt(x)),
    # lin(n, x) = n x + 1/2.
    entry_f64_order("lin", (n, x) -> n * x + 0.5),
    # dot2(a, b) = a + 2b: fixed-arity tuple input in argument order.
    entry_tuple_f64("dot2", (a, b) -> a + 2.0 * b; arity = 2),
    # dd2(a, b) = (a.hi + 2b.hi, a.lo + 2b.lo).
    entry_tuple_df64("dd2", (a, b) -> Dd(a.hi + 2.0 * b.hi, a.lo + 2.0 * b.lo); arity = 2),
    # dd(hi, lo) = (2 hi + 1, 3 lo): distinguishes the two words.
    entry_df64("dd", x -> Dd(2.0 * x.hi + 1.0, 3.0 * x.lo)),
    entry_df64_order("ddn", (n, x) -> Dd(x.hi + n, x.lo); derived = true),
    # Throws at x = 13 (a library exception); x + 1 elsewhere.
    entry_f64("throw13", x -> x == 13.0 ? throw(DomainError(x, "thirteen")) : x + 1.0),
    entry_df64("throw13", x -> x.hi == 13.0 ? throw(DomainError(x.hi, "thirteen")) : Dd(x.hi + 1.0, x.lo)),
])

BenchHarness.workload(ARM)

main(args) = run_main(ARM, args)

end # module
