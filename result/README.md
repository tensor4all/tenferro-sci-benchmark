# Results

Latest human-facing pages, one directory per `target_profile`: generated, never typed. The root
[README](../README.md) lists the same pages as a generated table; this file says in which order to
read them. Historical versions are in git history; the records every page was generated from are
under [`data/results/`](../data/results/) ([layout](../docs/results.md)).

## `evo2-zen5-16c-smt-off` (AMD Ryzen AI MAX+ 395, 16 logical CPUs, SMT off, Slurm)

The target profile of the `minimize` and `interpolate` suites; one cell per exclusive Slurm job.

- [minimize](evo2-zen5-16c-smt-off/cpu/minimize.md): iterations, objective/gradient evaluations,
  projected gradient norm and time per iteration of BFGS and L-BFGS-B against SciPy and argmin,
  with its sidecar `minimize.summary.json`.
- [interpolate](evo2-zen5-16c-smt-off/cpu/interpolate.md): AAA fit time and evaluation time per
  point against SciPy, with its sidecar `interpolate.summary.json`.

## `zen3plus-cpu` (AMD Ryzen 9 6900HX, WSL2; timings are development measurements)

Read first, the suites:

- [accuracy](zen3plus-cpu/cpu/accuracy.md): every arm against the oracle on R ∪ B ∪ W
  (protocol §5), with its sidecar `accuracy.summary.json`.
- timing (`zen3plus-cpu/cpu/timing.md`): published after the first formal timing run that passes
  the A/A gate (protocol §6, [timing policy](../docs/timing-policy.md)). Not yet measured.

Then the diagnostic reports, each answering one question (no suite declaration):

- [specials_gate](zen3plus-cpu/cpu/specials_gate.md): `specials` against its documented accuracy
  (protocol §7).
- [specials_before_after](zen3plus-cpu/cpu/specials_before_after.md): the measured pins on identical
  inputs, and bit identity with xsf.
- [xsf_vs_specials](zen3plus-cpu/cpu/xsf_vs_specials.md) and [scipy_vs_xsf](zen3plus-cpu/cpu/scipy_vs_xsf.md):
  the port against its upstream at the first pin, and SciPy 1.16.3 against the xsf arm.
- The mapping checks of protocol §2 and their negative controls:
  [Rust arms](zen3plus-cpu/cpu/mapping_check_rust.md), [C/C++/Fortran arms](zen3plus-cpu/cpu/mapping_check_cxx.md),
  [Julia and SciPy arms](zen3plus-cpu/cpu/mapping_check_julia_scipy.md);
  controls [Rust](zen3plus-cpu/cpu/mapping_controls_rust.md), [C++](zen3plus-cpu/cpu/mapping_controls_cxx.md),
  [Julia](zen3plus-cpu/cpu/mapping_controls_julia.md).

A page covers one question. Accuracy and timing numbers are never placed in one table, and SciPy's
timings (one ufunc call over an array, dispatch included) are never placed next to per-call
timings.
