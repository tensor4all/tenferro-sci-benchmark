# Arm `julia-lambertw`: LambertW.jl 1.0.0 (J. Lapeyre, MIT), f64 only, through its documented API
# `lambertw(z, k::Integer=0, maxits::Integer=1000)` (src/LambertW.jl:46-84 at 1.0.0).
#
# | canonical | call | note |
# | --- | --- | --- |
# | `lambertw0` | `lambertw(x, 0)` | the real method (`lambertw_branch_zero`, Halley iteration, default `maxits = 1000`); `x < -1/e` throws a `DomainError` |
# | `lambertwm1` | `lambertw(x, -1)` | the real method (`lambertw_branch_one`); outside `[-1/e, 0]` throws a `DomainError`; `x == 0` returns `-Inf` |
#
# The branch point is the package's own `-one(T)/convert(T, e)` (= -1/RN(e) rounded), at which both
# branches return -1 (documented: `lambertw(-1/MathConstants.e, -1) == -1.0`). Not provided: every
# other canonical function. No entry is derived. No Df64 entry: the package documents Real and
# Complex arguments and BigFloat constants, not DoubleFloats' Double64. Errors: `DomainError` is
# thrown; the harness writes NaN with status 1 for a call that throws.
module ArmLambertW

using BenchHarness
import LambertW

const INFO_PATH = joinpath(@__DIR__, "..", "build-info.json")
include_dependency(INFO_PATH)
isfile(INFO_PATH) || error("scripts/julia/julia-lambertw/build-info.json is missing: run scripts/julia/julia-lambertw/build.sh")
const INFO = read(INFO_PATH, String)

const ARM = Arm(INFO, Any[
    entry_f64("lambertw0", x -> LambertW.lambertw(x, 0)),
    entry_f64("lambertwm1", x -> LambertW.lambertw(x, -1)),
])

BenchHarness.workload(ARM)

main(args) = run_main(ARM, args)

end # module
