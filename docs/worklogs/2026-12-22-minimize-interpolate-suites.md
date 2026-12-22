# 2026-12-22: the `minimize` and `interpolate` suites (issue #1)

tenferro-sci-rs `74958ecdbc8c528b33e0b3f22476fa16cc287850` (`pins/tenferro-sci-rs-solvers.rev`; `main`
at f324c43 contains it). Declarations: `benchmarks/cpu/{minimize,interpolate}.yaml`, under protocol
version 1's timing method; `docs/protocol.md` is unchanged.

## Not done, and why

- **No timing run and no result page.** The host of this work is an AMD Ryzen AI 9 HX 470 with
  frequency boost enabled. The only declared profile, `zen3plus-cpu`, is a Ryzen 9 6900HX.
- **`specials` not re-measured; `pins/tenferro-sci-rs.rev` stays at b26ba74.** Moving it means the
  crate rename (`specials` to `tsci-specials`) in the arm, new switch points, input sets, oracle and
  accuracy run, then timing on the profile's host. Until then there is no one-pin snapshot.

## Decisions to check

- The `specials` timing suite's chunk and gate machinery is not reused: the two suites are seconds
  to minutes long, so a formal run is A and B in one process with the isolation self-check.
- The arm is one Rust binary (`src/solvers`) and one SciPy script, outside the arm contract of
  `docs/arm-contract.md`, which is about arrays of function values.
- argmin's gradient test uses the L2 norm (see the declaration).
- `baryrat` is not installed in `scripts/scipy_arm`; no row.
