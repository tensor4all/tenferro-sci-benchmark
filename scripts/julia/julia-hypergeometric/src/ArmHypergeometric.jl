module ArmHypergeometric

using BenchHarness
import HypergeometricFunctions as HF

const INFO_PATH = joinpath(@__DIR__, "..", "build-info.json")
include_dependency(INFO_PATH)
isfile(INFO_PATH) || error("scripts/julia/julia-hypergeometric/build-info.json is missing: run scripts/julia/julia-hypergeometric/build.sh")
const INFO = read(INFO_PATH, String)

const ARM = Arm(INFO, Any[
    entry_tuple_f64("hyp2f1", (a, b, c, x) -> HF.pFq((a, b), (c,), x); arity=4),
    entry_tuple_f64("hyp1f1", (a, b, x) -> HF.pFq((a,), (b,), x); arity=3),
    entry_tuple_f64("hyperu", (a, b, x) -> HF.U(a, b, x); arity=3),
])

BenchHarness.workload(ARM)

main(args) = run_main(ARM, args)

end # module
