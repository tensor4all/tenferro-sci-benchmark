# Arm `julia-specialfunctions`: SpecialFunctions.jl 2.9.2 (JuliaMath, MIT), f64 only, through its
# documented API. Every call goes through the generic method the user calls; where the package
# dispatches further, the comment names the code that runs (src/bessel.jl, src/expint.jl,
# src/sincosint.jl at 2.9.2).
#
# | canonical | call | runs |
# | --- | --- | --- |
# | `j0 j1` | `besselj0(x)`, `besselj1(x)` | OpenLibm `j0`, `j1` (bessel.jl:206-220) |
# | `y0 y1` | `bessely0(x)`, `bessely1(x)` | OpenLibm `y0`, `y1`; a NaN result for a non-NaN `x` (x < 0) throws a `DomainError` (`nan_dom_err`) |
# | `i0 i1` | `besseli(0, x)`, `besseli(1, x)` | AMOS `zbesi` (OpenSpecFun_jll), kode 1, real part of the complex result; x < 0 is allowed for an integer order |
# | `i0e i1e` | `besselix(0, x)`, `besselix(1, x)` | AMOS `zbesi`, kode 2; documented as `I_nu(x) e^{-abs(Re x)}`, the canonical scaling |
# | `k0 k1` | `besselk(0, x)`, `besselk(1, x)` | AMOS `zbesk`, kode 1; `x == 0` returns `Inf`, `x < 0` throws |
# | `k0e k1e` | `besselkx(0, x)`, `besselkx(1, x)` | AMOS `zbesk`, kode 2 (`K_nu(x) e^x`) |
# | `kn` | `besselk(n, x)`, `n::Int` | AMOS `zbesk` at the real order `float(n)`: the package has no separate integer-order K (as SciPy's `kn`, which is also AMOS at `v = n`) |
# | `yn` | `bessely(n, x)`, `n::Int` | an integer order dispatches to OpenLibm `yn(n, x)` (bessel.jl:436-440, 610-616); `x < 0` throws |
# | `exp1` | `expint(x)` | E_1, `expint_opt` (expint.jl:78); `x < 0` throws ("convert to complex first") |
# | `expi` | `expinti(x)` | Ei, documented as `-Re E_1(-x)`, the principal value (expint.jl:552-604) |
# | `expn` | `expint(n, x)`, `n::Int` | `E_nu(z)`, argument order (nu, z) as documented (expint.jl:507-521); `n = 1, x > 0` goes to `expint_opt` |
# | `si` | `sinint(x)` | sincosint.jl:1 |
# | `ci` | `cosint(x)` | documented for `x > 0` only; `x < 0` throws a `DomainError` (sincosint.jl:101-106), so Ci(x < 0) is NaN with status 1 here |
#
# Not provided: `scaled_exp1` (the package's `expintx(x)` is `e^x E_1(x)`, without the factor `x`
# of the canonical `x e^x E_1(x)`; no documented identity), `shi`, `chi`, `spence`, `exprel`,
# `lambertw0`, `lambertwm1` (not in the package; Lambert W moved to LambertW.jl). No entry is
# derived. No Df64 entry: the package documents Float32/Float64/BigFloat methods, not
# DoubleFloats' Double64.
#
# Errors: the package throws (`DomainError`, `AmosException` for AMOS ierr 1, 2, 4, 5; ierr 3,
# partial loss of accuracy, is accepted silently, bessel.jl:247-296); the harness writes NaN with
# status 1 for a call that throws.
module ArmSpecialFunctions

using BenchHarness
import SpecialFunctions as SF

const INFO_PATH = joinpath(@__DIR__, "..", "build-info.json")
include_dependency(INFO_PATH)
isfile(INFO_PATH) || error("scripts/julia/julia-specialfunctions/build-info.json is missing: run scripts/julia/julia-specialfunctions/build.sh")
const INFO = read(INFO_PATH, String)

const ARM = Arm(INFO, Any[
    entry_f64("j0", x -> SF.besselj0(x)),
    entry_f64("j1", x -> SF.besselj1(x)),
    entry_f64("y0", x -> SF.bessely0(x)),
    entry_f64("y1", x -> SF.bessely1(x)),
    entry_f64("i0", x -> SF.besseli(0, x)),
    entry_f64("i1", x -> SF.besseli(1, x)),
    entry_f64("i0e", x -> SF.besselix(0, x)),
    entry_f64("i1e", x -> SF.besselix(1, x)),
    entry_f64("k0", x -> SF.besselk(0, x)),
    entry_f64("k1", x -> SF.besselk(1, x)),
    entry_f64("k0e", x -> SF.besselkx(0, x)),
    entry_f64("k1e", x -> SF.besselkx(1, x)),
    entry_f64_order("kn", (n, x) -> SF.besselk(n, x)),
    entry_f64_order("yn", (n, x) -> SF.bessely(n, x)),
    entry_f64("exp1", x -> SF.expint(x)),
    entry_f64("expi", x -> SF.expinti(x)),
    entry_f64_order("expn", (n, x) -> SF.expint(n, x)),
    entry_f64("si", x -> SF.sinint(x)),
    entry_f64("ci", x -> SF.cosint(x)),
])

BenchHarness.workload(ARM)

main(args) = run_main(ARM, args)

end # module
