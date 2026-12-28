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

## Correction (2026-12-27): measured and published

The pre-run notes above were written before the runs. The first bullet is superseded: the profile
`evo2-zen5-16c-smt-off` was added (one cell per exclusive Slurm job, pinned to CPU 8, boost off,
performance governor), and the 2026-12-23 runs on it are recorded under
`data/results/evo2-zen5-16c-smt-off/cpu/{minimize,interpolate}/` at the pin
`74958ecdbc8c528b33e0b3f22476fa16cc287850`. Their pages are
`result/evo2-zen5-16c-smt-off/cpu/{minimize,interpolate}.md` with the `.summary.json` sidecars,
re-derived by `scripts/publish_results.py --check` and listed by `scripts/generate_readme_results.py`.

The second bullet's pin statement is also superseded: `pins/tenferro-sci-rs.rev` is now
`74958ecdbc8c528b33e0b3f22476fa16cc287850` and the `specials` arm builds against `tsci-specials` at
that pin. The published `specials` page, its switch points and its input sets still belong to
b26ba74, which was never pushed, and have not been re-measured at the new pin. That re-pin remains a
separate follow-up, as recorded in issue #1's scope split.
