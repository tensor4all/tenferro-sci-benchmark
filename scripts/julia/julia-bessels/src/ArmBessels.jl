# Arm `julia-bessels`: Bessels.jl 0.2.8 (JuliaMath, MIT), pure Julia, f64 only, through its
# documented API (src/*.jl at 0.2.8).
#
# | canonical | call | note |
# | --- | --- | --- |
# | `j0 j1 y0 y1` | `besselj0(x)`, `besselj1(x)`, `bessely0(x)`, `bessely1(x)` | `bessely0/1(x < 0)` throws a `DomainError` (bessely.jl:43-49) |
# | `i0 i1` | `besseli0(x)`, `besseli1(x)` | |
# | `i0e i1e` | `besseli0x(x)`, `besseli1x(x)` | documented as `I_0(x)*e^{-x}`, `I_1(x)*e^{-x}`; the code scales by `exp(-abs(x))` (besseli.jl:79-90, 123-139), the canonical `e^{-abs(x)} I(x)`, which equals the documented form for x >= 0 (decision in the worklog) |
# | `k0 k1` | `besselk0(x)`, `besselk1(x)` | `x <= 0` throws (besselk.jl:82, 120), including `x = 0` |
# | `k0e k1e` | `besselk0x(x)`, `besselk1x(x)` | `K(x)*e^{x}`; `x <= 0` throws |
# | `kn` | `besselk(n, x)`, `n::Int` | the integer-order method `_besselk(nu::Integer, x)` (besselk.jl:247-258): K0/K1 for n = 0, 1, else uniform asymptotics or upward recurrence |
# | `yn` | `bessely(n, x)`, `n::Int` | the integer-order method `_bessely(nu::Integer, x)` (bessely.jl:326-345); `x < 0` throws |
#
# Not provided: every other canonical function (the package has Bessel, Hankel and Airy functions
# only). No entry is derived. No Df64 entry: the package's extended-precision code is for BigFloat
# (src/Float128), not DoubleFloats' Double64. Errors: `DomainError` is thrown; the harness writes NaN
# with status 1 for a call that throws.
module ArmBessels

using BenchHarness
import Bessels

const INFO_PATH = joinpath(@__DIR__, "..", "build-info.json")
include_dependency(INFO_PATH)
isfile(INFO_PATH) || error("scripts/julia/julia-bessels/build-info.json is missing: run scripts/julia/julia-bessels/build.sh")
const INFO = read(INFO_PATH, String)

const ARM = Arm(INFO, Any[
    entry_f64("j0", x -> Bessels.besselj0(x)),
    entry_f64("j1", x -> Bessels.besselj1(x)),
    entry_f64("y0", x -> Bessels.bessely0(x)),
    entry_f64("y1", x -> Bessels.bessely1(x)),
    entry_f64("i0", x -> Bessels.besseli0(x)),
    entry_f64("i1", x -> Bessels.besseli1(x)),
    entry_f64("i0e", x -> Bessels.besseli0x(x)),
    entry_f64("i1e", x -> Bessels.besseli1x(x)),
    entry_f64("k0", x -> Bessels.besselk0(x)),
    entry_f64("k1", x -> Bessels.besselk1(x)),
    entry_f64("k0e", x -> Bessels.besselk0x(x)),
    entry_f64("k1e", x -> Bessels.besselk1x(x)),
    entry_f64_order("kn", (n, x) -> Bessels.besselk(n, x)),
    entry_f64_order("yn", (n, x) -> Bessels.bessely(n, x)),
])

BenchHarness.workload(ARM)

main(args) = run_main(ARM, args)

end # module
