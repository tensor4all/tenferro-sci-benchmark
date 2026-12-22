# 2026-12-22: profile `evo2-zen5-16c-smt-off`, one pin, per-cell Slurm runs (issue #1)

tenferro-sci-rs `74958ecdbc8c528b33e0b3f22476fa16cc287850`, an ancestor of `main`
(f324c43bdbfbc03b5b2db1a2f9473eb1596c556e at the time), not its tip.

## Done

- Profile `evo2-zen5-16c-smt-off` declared; the solver runner measures one cell per job and records
  host, logical CPUs, MHz and Slurm job per row; it refuses boost on or another governor.
- One pin: `pins/tenferro-sci-rs-solvers.rev` removed, the solver suites read
  `pins/tenferro-sci-rs.rev`. The `specials` arm and the mapping controls build against
  `tsci-specials` (feature `xprec`; `xprec` 0.2.3 -> 0.2.4, as the library's lock).
- Jobs submitted on evo2 from `~/work/tenferro-sci-p28-20261222/` at harness commit
  327e4c3d4456933391ece9ebfe9779e99afe8994: build 1296, dry run 1297, minimize cells 1298-1324,
  collect 1325, interpolate cells 1326-1340, collect 1341. Jobs 1250-1295, an earlier submission,
  were cancelled before any started (a cell shorter than 0.25 s had no frequency sample).

## Not done

- No result yet: the jobs were queued behind a running job when this was written.
- **`specials` is not re-derived at this pin.** The old pin b26ba74 is a local commit that is not on
  GitHub, so `scripts/relocate_switch_points.py` cannot diff from it. `switch_points.yaml`, the input
  sets, the oracle and the accuracy pages stay at their commits. `test_pin_matches` is a strict
  expected failure until the switch points are transcribed again, and `gen_inputs.py` refuses them.
