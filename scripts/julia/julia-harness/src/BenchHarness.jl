"""
    BenchHarness

The arm contract of `docs/arm-contract.md` for every Julia arm: `info`, `list`, `eval` (with the
`OUT.status` sidecar) and `time`. It is the Julia counterpart of `src/harness/src/lib.rs`
and `cpp/harness/include/harness.hpp`, and its loops are structurally the same:

* An arm is a small package that builds one [`Entry`](@ref) per (canonical function, scalar
  type), each holding a function that calls its library, and hands them to [`run_main`](@ref).
  The harness owns the command line, the file layout, the eval loop, the sidecar and the timed
  loops of `docs/protocol.md` §6.
* Each entry is specialized: `Entry{S,F}` carries the type of its function, and the pass
  functions are generic over it (`where {F}`), so Julia compiles one copy of each loop per entry
  with the library call inlined exactly as the compiler chooses for that function. The only
  dynamic dispatch is the one call that selects the entry.

# Layout

Raw little-endian binary64. `f64`: one value per point; `df64`: two values per point, `hi` then
`lo`. The `.status` sidecar holds one byte per point (0 ok, 1 an out-of-band library error).

# Library errors

Julia libraries report errors out of band by throwing (`DomainError`, SpecialFunctions'
`AmosException`, ...). In `eval` every call is wrapped in `try`/`catch`: a call that throws is
written as NaN (both words for `df64`) with status 1, and `eval` reports the count and the first
message on stderr. Every Julia entry is therefore a status entry (`"status": true` in `list`),
and the sidecar is always written. The timed loops do not catch (as the Rust and C++ timed loops
do not unwind or catch): an exception there ends `time` with an error, so a timed array must not
contain such inputs, and `status_errors_last_pass` is always 0.

# Timing (`docs/protocol.md` §6), the same rules as the Rust and C++ harnesses

* The input is loaded and the output buffer allocated before the clock starts.
* Priming: whole passes over the input until `--prime-ms` of wall time has passed
  (`prime_ms_actual` is what it took, a whole number of passes). The priming rate fixes
  `passes_per_rep`, the smallest whole number of passes that reaches `--min-rep-ms` at that rate,
  so every repetition makes the same `calls_per_rep` calls.
* Each pass stores every result in the output buffer (both modes), so the outputs of the last
  pass are the buffer itself and `outputs_sha256` hashes it in the `eval` layout.
* Throughput: the results are also summed into an accumulator (`hi` and `lo` words separately for
  `df64`) that is made opaque after every pass; the input pointer is made opaque before every
  pass, so no pass can be hoisted or merged.
* Latency: input `i` is `from_bits(bits(x[i]) ^ (bits(f(previous)) & m))` (both words for
  `df64`, through `reinterpret`), with `m` loaded from the global `Ref` `LATENCY_MASK` (protocol
  §6: "a global `Ref` in Julia") and then made opaque; the mask is 0 in every real run.
* The pass functions are `@noinline`, so each pass is a real call that the caller cannot merge
  with the next one, and the pass bodies are the same machine code in priming and in the timed
  repetitions.

# JIT compilation and the timed region

Julia compiles a method the first time it is called with new argument types. Each arm package
runs [`workload`](@ref) while it is precompiled, so the eval and timed loops of every entry, with
the library calls inlined, are compiled ahead of time and cached in the arm's package image; the
first call of a fresh process then normally compiles nothing. Whatever still compiles at run time
happens in the first priming pass, never in a timed repetition: `time` enables
`Base.cumulative_compile_timing` and reports the compile time spent during priming
(`compile_ns_priming`) and during the timed repetitions (`compile_ns_timed`, which must be 0), and
the GC time and bytes allocated during the timed repetitions (`gc_ns_timed`, `allocd_bytes_timed`).

# Opaque values

Rust uses `std::hint::black_box`, the C++ harness empty GCC extended-asm statements. Here the
same effect comes from an empty LLVM inline-asm statement through `Base.llvmcall`
(`call i64 asm sideeffect "", "=r,0"`): LLVM must assume that the `sideeffect` asm reads its
operand and produces an unknown value in the same register, so

* `opaque_ptr(p)`: the compiler cannot prove that two passes read the same memory through `p`,
  so a pass cannot be hoisted (the C++ `opaque_ptr`, `asm volatile("" : "+r"(p))`);
* `opaque_u64(m)`: the latency mask: the compiler cannot see that `m` is zero, so each call's
  input depends on the previous call's result, and the calls form one dependent chain (the C++
  `opaque_u64`). With `m = 0` the inputs are exactly `x[i]`, so the outputs equal `eval`'s bit for
  bit (checked by the tests);
* `opaque_acc(v)`: the accumulator after every pass, with a `~{memory}` clobber as the C++
  `opaque_value` (`asm volatile("" : "+m"(v) : : "memory")`): the sum, and so every result it
  depends on, must be computed, and it cannot be dropped or folded across passes.

`Base.donotdelete` would also keep the accumulator alive, but it does not hide a value from the
optimizer (it is documented as preventing dead-code elimination only), so it cannot stand in for
the pointer and the mask; one mechanism is used for all three.
"""
module BenchHarness

using SHA: sha256

export Dd, Entry, Arm, entry_f64, entry_f64_order, entry_df64, entry_df64_order,
       entry_tuple_f64, entry_tuple_df64, run_main, run_command

# ---- opaque values (see the module docstring) ----

@inline function opaque_u64(x::UInt64)
    Base.llvmcall(("""
        define i64 @entry(i64 %x) #0 {
        top:
          %y = call i64 asm sideeffect "", "=r,0"(i64 %x)
          ret i64 %y
        }
        attributes #0 = { alwaysinline }
        """, "entry"), UInt64, Tuple{UInt64}, x)
end

@inline function opaque_acc(x::Float64)
    u = Base.llvmcall(("""
        define i64 @entry(i64 %x) #0 {
        top:
          %y = call i64 asm sideeffect "", "=r,0,~{memory}"(i64 %x)
          ret i64 %y
        }
        attributes #0 = { alwaysinline }
        """, "entry"), UInt64, Tuple{UInt64}, reinterpret(UInt64, x))
    return reinterpret(Float64, u)
end

@inline opaque_ptr(p::Ptr{T}) where {T} = Ptr{T}(opaque_u64(UInt64(UInt(p))))

# ---- scalar types ----

"""A double-double as the contract stores it: `hi`, then `lo`."""
struct Dd
    hi::Float64
    lo::Float64
end

nwords(::Type{Float64}) = 1
nwords(::Type{Dd}) = 2
typename(::Type{Float64}) = "f64"
typename(::Type{Dd}) = "df64"
nanof(::Type{Float64}) = NaN
nanof(::Type{Dd}) = Dd(NaN, NaN)
zeroof(::Type{Float64}) = 0.0
zeroof(::Type{Dd}) = Dd(0.0, 0.0)

@inline chain(x::Float64, prev::Float64, m::UInt64) =
    reinterpret(Float64, reinterpret(UInt64, x) ⊻ (reinterpret(UInt64, prev) & m))
@inline chain(x::Dd, prev::Dd, m::UInt64) = Dd(chain(x.hi, prev.hi, m), chain(x.lo, prev.lo, m))

@inline accumulate2(a0::Float64, a1::Float64, y::Float64) = (a0 + y, a1)
@inline accumulate2(a0::Float64, a1::Float64, y::Dd) = (a0 + y.hi, a1 + y.lo)

# ---- entries ----

"""
One (function, type) an arm provides. `f` maps `x::S` to `S`, or `(n::Int, x::S)` to `S` for a
function with `--order`. `derived`: the library documents the identity used as its own API
(docs/arm-contract.md).
"""
struct Entry{S,F}
    name::String
    has_order::Bool
    arity::Int
    derived::Bool
    f::F
end

entry_f64(name, f; derived::Bool = false) = Entry{Float64,typeof(f)}(name, false, 1, derived, f)
entry_f64_order(name, f; derived::Bool = false) = Entry{Float64,typeof(f)}(name, true, 1, derived, f)
entry_df64(name, f; derived::Bool = false) = Entry{Dd,typeof(f)}(name, false, 1, derived, f)
entry_df64_order(name, f; derived::Bool = false) = Entry{Dd,typeof(f)}(name, true, 1, derived, f)

struct TupleEntry{S,N,F}
    name::String
    has_order::Bool
    arity::Int
    derived::Bool
    f::F
end

function entry_tuple_f64(name, f; arity::Int, derived::Bool = false)
    arity > 1 || throw(ArgumentError("tuple entries need at least two arguments"))
    g = xs -> f(xs...)
    return TupleEntry{Float64,arity,typeof(g)}(name, false, arity, derived, g)
end

function entry_tuple_df64(name, f; arity::Int, derived::Bool = false)
    arity > 1 || throw(ArgumentError("tuple entries need at least two arguments"))
    g = xs -> f(xs...)
    return TupleEntry{Dd,arity,typeof(g)}(name, false, arity, derived, g)
end

scalartype(::Entry{S}) where {S} = S
scalartype(::TupleEntry{S}) where {S} = S

"""`x -> f(n, x)` for an entry with an order."""
struct WithOrder{F}
    f::F
    n::Int
end
@inline (w::WithOrder)(x) = w.f(w.n, x)

"""An arm: its build record (`build-info.json`, printed by `info`) and its entries."""
struct Arm
    info_json::String
    entries::Vector{Any}
end

struct UsageError <: Exception
    msg::String
end
Base.showerror(io::IO, e::UsageError) = print(io, e.msg)

# ---- eval ----

"""
Evaluates every point once, in input order. Returns the outputs, one status byte per point, the
number of calls that threw and the first message.
"""
function eval_points(f::F, xs::Vector{S}) where {F,S}
    n = length(xs)
    out = Vector{S}(undef, n)
    st = zeros(UInt8, n)
    nexc = 0
    first = ""
    for i in 1:n
        y = try
            f(xs[i])::S
        catch err
            nexc += 1
            nexc == 1 && (first = sprint(showerror, err))
            st[i] = 0x01
            nanof(S)
        end
        out[i] = y
    end
    return out, st, nexc, first
end

function eval_tuple_points(f::F, xs::Vector{I}, ::Type{S}) where {F,I,S}
    n = length(xs)
    out = Vector{S}(undef, n)
    st = zeros(UInt8, n)
    nexc = 0
    first = ""
    for i in 1:n
        y = try
            f(xs[i])::S
        catch err
            nexc += 1
            nexc == 1 && (first = sprint(showerror, err))
            st[i] = 0x01
            nanof(S)
        end
        out[i] = y
    end
    return out, st, nexc, first
end

# ---- the timed loops ----

const LATENCY_MASK = Ref{UInt64}(0)

@noinline function pass_throughput!(f::F, px::Ptr{S}, po::Ptr{S}, n::Int,
                                    acc::Base.RefValue{Tuple{Float64,Float64}}) where {F,S}
    px = opaque_ptr(px)
    a0, a1 = acc[]
    for i in 1:n
        y = f(unsafe_load(px, i))::S
        unsafe_store!(po, y, i)
        a0, a1 = accumulate2(a0, a1, y)
    end
    acc[] = (opaque_acc(a0), opaque_acc(a1))
    return nothing
end

@noinline function pass_tuple_throughput!(f::F, px::Ptr{I}, po::Ptr{S}, n::Int,
                                          acc::Base.RefValue{Tuple{Float64,Float64}}) where {F,I,S}
    px = opaque_ptr(px)
    a0, a1 = acc[]
    for i in 1:n
        y = f(unsafe_load(px, i))::S
        unsafe_store!(po, y, i)
        a0, a1 = accumulate2(a0, a1, y)
    end
    acc[] = (opaque_acc(a0), opaque_acc(a1))
    return nothing
end

@noinline function pass_latency!(f::F, px::Ptr{S}, po::Ptr{S}, n::Int,
                                 prev::Base.RefValue{S}) where {F,S}
    px = opaque_ptr(px)
    m = opaque_u64(LATENCY_MASK[])
    p = prev[]
    for i in 1:n
        y = f(chain(unsafe_load(px, i), p, m))::S
        unsafe_store!(po, y, i)
        p = y
    end
    prev[] = p
    return nothing
end

struct TimeOpts
    throughput::Bool
    prime_ms::Float64
    reps::Int
    min_rep_ms::Float64
    mask::UInt64   # 0 in every real run; the tests set it to show that the chain is real
end

struct TimeResult
    ns_per_call::Vector{Float64}
    rep_ms::Vector{Float64}
    calls_per_rep::UInt64
    passes_per_rep::UInt64
    points::Int
    prime_ms_actual::Float64
    prime_passes::UInt64
    outputs::Vector{UInt8}       # eval layout, the last pass
    compile_ns_priming::UInt64
    compile_ns_timed::UInt64
    gc_ns_timed::UInt64
    allocd_bytes_timed::Int64
end

compile_ns() = Base.cumulative_compile_time_ns()[1]

@inline function onepass!(f::F, throughput::Bool, px::Ptr{S}, po::Ptr{S}, n::Int, acc, prev) where {F,S}
    if throughput
        pass_throughput!(f, px, po, n, acc)
    else
        pass_latency!(f, px, po, n, prev)
    end
end

function time_points(f::F, xs::Vector{S}, opts::TimeOpts) where {F,S}
    n = length(xs)
    out = fill(zeroof(S), n)
    acc = Ref((0.0, 0.0))
    prev = Ref(zeroof(S))
    LATENCY_MASK[] = opts.mask
    tp = opts.throughput
    ns = Vector{Float64}(undef, opts.reps)
    rms = Vector{Float64}(undef, opts.reps)
    Base.cumulative_compile_timing(true)
    local prime_ms_actual, prime_passes, passes, c0, c1, c2, gcd
    GC.@preserve xs out begin
        px = pointer(xs)
        po = pointer(out)
        c0 = compile_ns()
        t0 = time_ns()
        prime_passes = UInt64(0)
        while true
            onepass!(f, tp, px, po, n, acc, prev)
            prime_passes += 1
            (time_ns() - t0) * 1e-6 >= opts.prime_ms && break
        end
        prime_ms_actual = (time_ns() - t0) * 1e-6
        c1 = compile_ns()
        per_pass_ms = prime_ms_actual / prime_passes
        passes = UInt64(1)
        if per_pass_ms > 0.0
            passes = max(UInt64(1), UInt64(ceil(opts.min_rep_ms / per_pass_ms)))
        end
        gc0 = Base.gc_num()
        for k in 1:opts.reps
            t = time_ns()
            for _ in 1:passes
                onepass!(f, tp, px, po, n, acc, prev)
            end
            e = time_ns() - t
            ns[k] = e / (Float64(passes) * Float64(max(n, 1)))
            rms[k] = e * 1e-6
        end
        c2 = compile_ns()
        gcd = Base.GC_Diff(Base.gc_num(), gc0)
    end
    Base.cumulative_compile_timing(false)
    return TimeResult(ns, rms, passes * UInt64(n), passes, n, prime_ms_actual, prime_passes,
                      copy(reinterpret(UInt8, out)), c1 - c0, c2 - c1, UInt64(gcd.total_time),
                      Int64(gcd.allocd))
end

function time_tuple_points(f::F, xs::Vector{I}, ::Type{S}, opts::TimeOpts) where {F,I,S}
    opts.throughput || throw(UsageError("tuple functions support throughput timing only"))
    n = length(xs)
    out = fill(zeroof(S), n)
    acc = Ref((0.0, 0.0))
    ns = Vector{Float64}(undef, opts.reps)
    rms = Vector{Float64}(undef, opts.reps)
    Base.cumulative_compile_timing(true)
    local prime_ms_actual, prime_passes, passes, c0, c1, c2, gcd
    GC.@preserve xs out begin
        px = pointer(xs)
        po = pointer(out)
        c0 = compile_ns()
        t0 = time_ns()
        prime_passes = UInt64(0)
        while true
            pass_tuple_throughput!(f, px, po, n, acc)
            prime_passes += 1
            (time_ns() - t0) * 1e-6 >= opts.prime_ms && break
        end
        prime_ms_actual = (time_ns() - t0) * 1e-6
        c1 = compile_ns()
        per_pass_ms = prime_ms_actual / prime_passes
        passes = per_pass_ms > 0.0 ? max(UInt64(1), UInt64(ceil(opts.min_rep_ms / per_pass_ms))) : UInt64(1)
        gc0 = Base.gc_num()
        for k in 1:opts.reps
            t = time_ns()
            for _ in 1:passes
                pass_tuple_throughput!(f, px, po, n, acc)
            end
            e = time_ns() - t
            ns[k] = e / (Float64(passes) * Float64(max(n, 1)))
            rms[k] = e * 1e-6
        end
        c2 = compile_ns()
        gcd = Base.GC_Diff(Base.gc_num(), gc0)
    end
    Base.cumulative_compile_timing(false)
    return TimeResult(ns, rms, passes * UInt64(n), passes, n, prime_ms_actual, prime_passes,
                      copy(reinterpret(UInt8, out)), c1 - c0, c2 - c1, UInt64(gcd.total_time), Int64(gcd.allocd))
end

# ---- one entry, specialized on its function ----

function need_order(e, order::Union{Nothing,Int})
    if e.has_order
        order === nothing && throw(UsageError("this function needs --order"))
    else
        order === nothing || throw(UsageError("this function takes no --order"))
    end
end

function points(::Type{S}, bytes::Vector{UInt8}) where {S}
    w = 8 * nwords(S)
    length(bytes) % w == 0 || throw(UsageError("odd number of words for df64"))
    return copy(reinterpret(S, bytes))
end

function tuple_points(::Type{S}, ::Val{N}, bytes::Vector{UInt8}) where {S,N}
    w = 8 * nwords(S) * N
    length(bytes) % w == 0 || throw(UsageError("input does not contain whole $N-argument points"))
    flat = copy(reinterpret(S, bytes))
    return [ntuple(j -> flat[(i - 1) * N + j], N) for i in 1:(length(flat) ÷ N)]
end

function entry_eval(e::Entry{S,F}, order, bytes::Vector{UInt8}) where {S,F}
    need_order(e, order)
    xs = points(S, bytes)
    if e.has_order
        out, st, nexc, first = eval_points(WithOrder(e.f, order::Int), xs)
    else
        out, st, nexc, first = eval_points(e.f, xs)
    end
    return copy(reinterpret(UInt8, out)), st, nexc, first
end

function entry_time(e::Entry{S,F}, order, bytes::Vector{UInt8}, opts::TimeOpts) where {S,F}
    need_order(e, order)
    xs = points(S, bytes)
    if e.has_order
        return time_points(WithOrder(e.f, order::Int), xs, opts)
    else
        return time_points(e.f, xs, opts)
    end
end

function entry_eval(e::TupleEntry{S,N,F}, order, bytes::Vector{UInt8}) where {S,N,F}
    need_order(e, order)
    xs = tuple_points(S, Val(N), bytes)
    out, st, nexc, first = eval_tuple_points(e.f, xs, S)
    return copy(reinterpret(UInt8, out)), st, nexc, first
end

function entry_time(e::TupleEntry{S,N,F}, order, bytes::Vector{UInt8}, opts::TimeOpts) where {S,N,F}
    need_order(e, order)
    xs = tuple_points(S, Val(N), bytes)
    return time_tuple_points(e.f, xs, S, opts)
end

# ---- the command line ----

function parse_args(a::Vector{String})
    m = Dict{String,String}()
    i = 1
    while i <= length(a)
        startswith(a[i], "--") || throw(UsageError("unexpected argument " * a[i]))
        k = a[i][3:end]
        i + 1 <= length(a) || throw(UsageError("--" * k * " needs a value"))
        m[k] = a[i+1]
        i += 2
    end
    return m
end

getarg(m, k) = haskey(m, k) ? m[k] : throw(UsageError("missing --" * k))

function getfloat(m, k, def)
    haskey(m, k) || return def
    v = tryparse(Float64, m[k])
    v === nothing && throw(UsageError("bad --" * k * " " * m[k]))
    return v
end

function getint(k, s)
    v = tryparse(Int, s)
    v === nothing && throw(UsageError("bad --" * k * " " * s))
    return v
end

"""Shortest round-trip decimal of a finite value, a JSON number (as Rust's `{:?}`)."""
num(x::Float64) = repr(x)
json_f64s(v) = "[" * join(num.(v), ",") * "]"
jb(b::Bool) = b ? "true" : "false"

function read_bytes(path)
    isfile(path) || throw(UsageError(path * ": cannot open"))
    b = read(path)
    length(b) % 8 == 0 || throw(UsageError(path * ": " * string(length(b)) * " bytes is not a whole number of f64"))
    return b
end

function write_bytes(path, data::Vector{UInt8})
    try
        write(path, data)
    catch
        throw(UsageError(path * ": cannot create"))
    end
    return nothing
end

function one_line(s::String)
    t = strip(s)
    return replace(t, '\n' => ' ') * "\n"
end

"""
Runs one command line (without the program name); returns the text for stdout, or throws
`UsageError` (or the library's exception, from `time`).
"""
function run_command(arm::Arm, args::Vector{String})
    isempty(args) && throw(UsageError("usage: <arm> info|list|eval|time ..."))
    cmd = args[1]
    rest = parse_args(args[2:end])
    cmd == "info" && return one_line(arm.info_json)
    if cmd == "list"
        io = IOBuffer()
        for e in arm.entries
            print(io, "{\"function\":\"", e.name, "\",\"type\":\"", typename(scalartype(e)), "\",\"derived\":",
                  jb(e.derived), ",\"order\":", jb(e.has_order), ",\"arity\":", e.arity, ",\"status\":true}\n")
        end
        return String(take!(io))
    end
    (cmd == "eval" || cmd == "time") || throw(UsageError("unknown command " * cmd))
    fname = getarg(rest, "function")
    ty = getarg(rest, "type")
    idx = findfirst(e -> e.name == fname && typename(scalartype(e)) == ty, arm.entries)
    idx === nothing && throw(UsageError("not provided: " * fname * " " * ty))
    entry = arm.entries[idx]
    order = haskey(rest, "order") ? getint("order", rest["order"]) : nothing
    input = getarg(rest, "input")
    bytes = read_bytes(input)
    if cmd == "eval"
        output = getarg(rest, "output")
        need_order(entry, order)
        out, st, nexc, first = entry_eval(entry, order, bytes)
        write_bytes(output, out)
        write_bytes(output * ".status", st)
        if nexc > 0
            println(stderr, "eval: ", nexc, " input(s) threw an exception in the library, written as NaN with status 1. First: ",
                    replace(first, '\n' => ' '))
        end
        return ""
    end
    mode = getarg(rest, "mode")
    (mode == "throughput" || mode == "latency") || throw(UsageError("bad --mode " * mode))
    mask = UInt64(0)
    if haskey(rest, "latency-mask-for-test")
        s = rest["latency-mask-for-test"]
        s2 = startswith(s, "0x") ? s[3:end] : s
        v = isempty(s2) ? nothing : tryparse(UInt64, s2; base = 16)
        v === nothing && throw(UsageError("bad --latency-mask-for-test " * s))
        mask = v
    end
    reps = haskey(rest, "reps") ? getint("reps", rest["reps"]) : 15
    opts = TimeOpts(mode == "throughput", getfloat(rest, "prime-ms", 500.0), reps, getfloat(rest, "min-rep-ms", 200.0), mask)
    need_order(entry, order)
    r = entry_time(entry, order, bytes, opts)
    h = bytes2hex(sha256(r.outputs))
    return string("{\"function\":\"", fname, "\",\"type\":\"", ty, "\",\"order\":", order === nothing ? "null" : string(order),
                  ",\"mode\":\"", mode, "\",\"points\":", r.points, ",\"ns_per_call\":", json_f64s(r.ns_per_call),
                  ",\"rep_ms\":", json_f64s(r.rep_ms), ",\"calls_per_rep\":", r.calls_per_rep, ",\"passes_per_rep\":",
                  r.passes_per_rep, ",\"prime_ms_actual\":", num(r.prime_ms_actual), ",\"prime_passes\":", r.prime_passes,
                  ",\"latency_mask_nonzero\":", jb(mask != 0), ",\"status_errors_last_pass\":0",
                  ",\"compile_ns_priming\":", r.compile_ns_priming, ",\"compile_ns_timed\":", r.compile_ns_timed,
                  ",\"gc_ns_timed\":", r.gc_ns_timed, ",\"allocd_bytes_timed\":", r.allocd_bytes_timed,
                  ",\"outputs_sha256\":\"", h, "\"}\n")
end

"""The arm's main: runs the command line; returns 0, or 2 with `error: ...` on stderr."""
function run_main(arm::Arm, args::Vector{String})
    try
        s = run_command(arm, args)
        write(stdout, s)
        flush(stdout)
        return 0
    catch err
        println(stderr, "error: ", replace(sprint(showerror, err), '\n' => ' '))
        return 2
    end
end

# ---- precompilation ----

"""
Runs every entry's eval and timed loops once on a few points (and order 1), so that, called at
the top level of an arm package, the compiled loops are cached in its package image. Exceptions
from the library are expected for some entries (for example W-1 at a positive point) and ignored:
the code is compiled by then.
"""
function workload(arm::Arm)
    run_command(arm, ["list"])
    run_command(arm, ["info"])
    xs = [0.5, 1.5, -0.2, 7.0]
    for e in arm.entries
        S = scalartype(e)
        args = e.arity == 1 ? xs : [0.25 + 0.125 * i for i in 1:(length(xs) * e.arity)]
        w = S === Float64 ? args : [v for x in args for v in (x, x * 1e-17)]
        bytes = copy(reinterpret(UInt8, w))
        order = e.has_order ? 1 : nothing
        try
            entry_eval(e, order, bytes)
        catch
        end
        for tp in (true, false)
            e.arity > 1 && !tp && continue
            try
                entry_time(e, order, bytes, TimeOpts(tp, 0.0, 1, 0.0, UInt64(0)))
            catch
            end
        end
    end
    mktempdir() do d
        e = arm.entries[1]
        inp, out = joinpath(d, "in.bin"), joinpath(d, "out.bin")
        args = e.arity == 1 ? xs : [0.25 + 0.125 * i for i in 1:(length(xs) * e.arity)]
        words = scalartype(e) === Float64 ? args : [v for x in args for v in (x, x * 1e-17)]
        write(inp, copy(reinterpret(UInt8, words)))
        o = e.has_order ? ["--order", "1"] : String[]
        ty = typename(scalartype(e))
        run_main(Arm(arm.info_json, Any[e]), vcat(["eval", "--function", e.name, "--type", ty, "--input", inp, "--output", out], o))
        if e.arity == 1
            redirect_stdout(devnull) do
                run_main(Arm(arm.info_json, Any[e]), vcat(["time", "--function", e.name, "--type", ty, "--input", inp, "--mode",
                                                           "throughput", "--prime-ms", "0", "--reps", "1", "--min-rep-ms", "0"], o))
            end
        end
    end
    return nothing
end

end # module
