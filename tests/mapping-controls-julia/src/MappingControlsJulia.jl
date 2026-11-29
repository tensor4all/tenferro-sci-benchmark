# Negative controls for the mapping check (docs/protocol.md §2) through the Julia harness
# (scripts/julia/julia-harness): adapters that are deliberately wrong in the ways a real Julia adapter could
# be, over the three Julia arms' libraries. Every entry must be reported as `MAPPING` by
# `scripts/check_mapping.py --no-notes`. Not a campaign arm; never scored.
#
# | name listed | what it really computes | the mistake |
# | --- | --- | --- |
# | `expn` | `SpecialFunctions.expint(x, n)` = E_x(n) | the argument order of `expint(nu, z)` |
# | `exp1` | `SpecialFunctions.expinti(x)` | E1 against Ei |
# | `yn` | `SpecialFunctions.bessely(n + 1, x)` | an order off by one |
# | `ci` | `SpecialFunctions.sinint(x)` | Si for Ci |
# | `k0e` | `Bessels.besselk0(x)` | a missing scale factor |
# | `i1e` | `Bessels.besseli1(x)` | a missing scale factor |
# | `lambertwm1` | `LambertW.lambertw(x, 0)` | the wrong branch |
module MappingControlsJulia

using BenchHarness
import Bessels, LambertW, SpecialFunctions as SF

const ARM = Arm("{\"arm\": \"mapping-controls-julia\", \"library\": \"SpecialFunctions.jl, Bessels.jl, LambertW.jl (deliberately mis-mapped)\"}", Any[
    entry_f64_order("expn", (n, x) -> SF.expint(x, n)),
    entry_f64("exp1", x -> SF.expinti(x)),
    entry_f64_order("yn", (n, x) -> SF.bessely(n + 1, x)),
    entry_f64("ci", x -> SF.sinint(x)),
    entry_f64("k0e", x -> Bessels.besselk0(x)),
    entry_f64("i1e", x -> Bessels.besseli1(x)),
    entry_f64("lambertwm1", x -> LambertW.lambertw(x, 0)),
])

BenchHarness.workload(ARM)

main(args) = run_main(ARM, args)

end # module
