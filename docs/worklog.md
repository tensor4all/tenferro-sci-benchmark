# Worklog

## 2026-11-28: campaign started

- Scope: the functions of tenferro-sci-rs#10 and #12 (both on local branches,
  PRs held until this campaign's results). Arms: permissive C/C++/Fortran,
  Rust crates, Julia and SciPy, and GSL (GPL, separate executable).
- No existing tenferro-sci benchmark in any tensor4all repository: code search
  over the organisation for `tenferro-sci`, `specials`, `tenferro-special`,
  `besselj`, `lambertw`, `expint` found only design and paper documents. The
  only adjacent hit is tenferro-benchmark's `public_api_coverage.yaml`, which
  uses `jax.scipy.special.erf` as the counterpart of tenferro's core `erf` op.
- Location: created as `tensor4all/tenferro-sci-benchmark`, in the shape of
  tlinalg-benchmark. Moving the recording onto campaign-toolkit is open: the
  toolkit is built around timing, and this campaign also records accuracy.
- Measured revision: `pins/tenferro-sci-rs.rev`, written by `scripts/pin.sh`.
  The first pin, `8560122`, is the local branch `specials-integration`
  (`specials-bessel-int-12` with `specials-expint-10` merged in). It is not on
  GitHub yet, because the #10 and #12 PRs wait for this campaign. Until the
  branches are pushed, a reader cannot fetch that commit; the run manifests
  record it anyway.
- Oracle: Arb through python-flint 0.9.0, and MPFR 4.2.2 through gmpy2 2.3.2,
  both checked to cover every function in scope. python-flint's argument
  order is `arb(x).expint(n)` for `E_n(x)`; it was first called the other way
  round in the feasibility check, and the generator must test it.
- Not mpmath: `mpmath.expint(200, 400)` returns different negative values at
  300 and 400 bits (found in the #10 review).
- Host: WSL2 guest, AMD Ryzen 9 6900HX (8 cores, 16 threads, SMT pairs
  (0,1)…(14,15), one shared 16 MiB L3). `ai-run` measures on CPUs 8–15
  (physical cores 4–7) and builds on 0–7 (physical cores 0–3).

## 2026-11-28: workstream A, the oracle, the sets R and B, and the scorer

Built (commits 880a7c5..HEAD):

- **Protocol clarification (pre-run, 880a7c5).** §4 now says how the Df64 R
  inputs get their low words: `hi` drawn as for f64, `lo` uniform in
  `[-ulp(hi)/2, ulp(hi)/2]`, then TwoSum. It was committed before the first
  generation whose data is kept. Trial generations while the generator was
  being debugged were deleted.
- **Environment.** `pyproject.toml` with exact pins and `uv.lock`:
  python-flint 0.9.0 (FLINT 3.6.0), gmpy2 2.3.2 (MPFR 4.2.2, GMP 6.3.0),
  numpy 2.5.5, mpmath 1.4.1 (only for Bessel-zero guesses), pyyaml 6.0.4,
  pytest 9.2.0, CPython 3.12.16. Every script runs as
  `uv run --python 3.12 python -I`.
- **Oracle (§3).** `benchlib/arbref.py`, `oracle/oracle.py`. Ziv 128 to 8192
  bits on the exact input (`hi + lo` as an integer times a power of two).
  *f64 resolved* means both ends of the ball round to the same f64. The ball
  also has to lie in one binade, with a radius at most 2^-20 ulp; without
  that, §5's error in ulps of the exact value's binade is not determined.
  This is a stricter reading of "rounds to a single f64", not a looser one.
  *Df64 resolved* means the radius is at most 2^-140 |mid| (checked as
  binade(rad) < binade(mid) - 140, slightly stricter). Each record holds
  `RN(y)`, `(y - RN(y))/ulp(y)`, the nearest normalized double-double, `y` as
  a scaled triple-double (159 bits), the class, kappa (j0 j1 y0 y1 yn expi ci
  chi) and the flags. An exact zero ball (spence(1) = Li2(0)) is the unsigned
  zero.
- **Classes at special inputs** (`benchlib/functions.py`) are mathematics, not
  any arm's convention. Examples: `J0(±inf)` is an unsigned 0, `I1(-0) = -0`,
  `W0(-0) = -0`, and `Ci(-inf)` is 0 (the real part). `W` at `RN(-1/e)` is NaN,
  because that f64 lies 1.2e-17 below -1/e. `E_0(x < 0) = e^-x/x` is real.
  The specials documentation differs at several of these points (NaN at
  `J0(inf)`, `+0` for `I1(-0)` and `W0(-0)`, `-1` at `RN(-1/e)`), so each arm's
  contract goes in `arms/<arm>/contract.yaml` and is scored separately.
- **MPFR (§3).** `benchlib/mpfrref.py` covers j0 j1 y0 y1 yn, eint for Ei,
  -eint(-x) for E1 and E_1, and li2(1 - x) with 1 - x exact. It runs at every
  point whose oracle class is finite and whose f64 is resolved. jn has no
  canonical function, so it has no points.
- **Inputs (§4).** `inputs/gen_inputs.py`, `inputs/switch_points.yaml`,
  `inputs/manifest.json`, seed 20261128. R has 2^20 points per (function,
  order, type): 68 pairs, 142,606,336 points. B has 51,598 points over 136
  files, each point with a provenance tag. Switch points: 170 entries, per
  function j0 6, y0 6, j1 5, y1 5, i0 4, i0e 2, i1 4, i1e 2, k0 4, k0e 3, k1 4,
  k1e 3, kn 6, yn 9, exp1 4, expi 9, scaled_exp1 6, expn 10, si 5, ci 5, shi 9,
  chi 9, spence 7, exprel 6, lambertw0 24, lambertwm1 13. Each B file uses the
  points of both code paths (xsf f64 and generic Df64). The zeros of J0, J1,
  Y0, Y1 come from an mpmath guess and an Arb sign change on the f64 bracket.
  The nearest f64 is chosen by the sign at the bracket's midpoint, and the
  nearest double-double by Arb bisection to 2^-112. The thresholds are the
  inputs where RN of the result crosses 2^1024 - 2^970, 2^-1022 and 2^-1075
  (and 2^-969 for Df64), found by Arb bisection over the f64 inputs. Generating
  the inputs took 43 s.
- **Scorer (§5).** `benchlib/scoring.py`, `scripts/score.py`. Arm outputs go in
  `<eval-root>/<arm>/<set>/<stem>.out`, the result in `score.json` and the
  generated `tables.md`.
- **Tests** (`uv run --python 3.12 python -I -m pytest`, 515 tests):
  published values for every function, Arb identities with negative controls
  (the swapped `expint` call, spence's other convention, a missing scale
  factor), the generators, the switch points against `git show 8560122:<file>`,
  and the scorer on synthetic records with exact expected errors.
- **Scorer mutations.** Each mutation below made a test fail:
  - the error ignores `(y - RN(y))/ulp`: 14 failures;
  - the unsigned limit 0 no longer matches a signed zero: 1;
  - correctly rounded counted as `< 0.5`: 1;
  - the 2^-969 group boundary moved to 2^-968 or 2^-970: 1 each, after
    `test_df64_group_boundary_is_2_minus_969` was added;
  - the ulp taken from RN(y)'s binade instead of the exact value's: 2.

  A mutation that keeps a file's size can reuse a stale `.pyc` within one
  second, so rerun it alone or clear `__pycache__`.

Full generation (`oracle/manifest.json`, campaign commit e1fd9d4, clean):

- **Cost.** The sample (`oracle/cost-sample.json`, 5000 points per R file and
  all of B) projected 18,733 CPU-s, or 3,122 s wall at 6 workers. The actual
  run took 3,196 s wall with 6 workers under `ai-run build --mem 4G` (exit 0,
  peak about 1.5 GB anonymous): 13,933 CPU-s Arb and 4,974 CPU-s MPFR. The
  costliest files are yn, kn and expn at n = 500 and 1000. The data is 13 GB
  under `oracle/data/`.
- **Points and precisions.** 142,657,934 points, **0 unresolved** at 8192
  bits. Final precision: 128 bits 56.8M, 256 61.8M, 512 20.9M, 1024 2.31M,
  2048 755k, 4096 77k. 1,062 points are special inputs or lie outside the
  real domain.
- **MPFR.** 47,763,726 points compared, **0 disagreements**. 44,488,276 used
  MPFR's own functions; 3,275,450 used the yn y0/y1 recurrence (point 4
  below), with no case where 256 and 320 bits disagree. Details are in
  `oracle/mpfr-report.md`.
- **Scorer end to end.** An arm that returns the oracle's own `RN(y)` and
  double-double scores max 0.49999 ulp and 100 % correctly rounded on R and B
  for j0, yn(1000) and expn(51), and under 0.5 units of 2^-106 for j0 and
  lambertw0 Df64, with no class mismatch.

Decisions and open points (for the user):

1. *R for two-argument functions.* "Per function, 2^20 points" is read as
   2^20 per (function, order), one file per order. The other reading is 2^20
   per function in total, about 70k per order.
2. *One table per (function, type, set)*: for kn, yn and expn the scorer makes
   one table per order.
3. *`lambertw` R*: "log-spaced in the distance to -1/e" is taken as random
   log-uniform distances, from the smallest an f64 above -1/e has (4.3e-17) up
   to 1/e. W0 splits its 2^20 points half on [-1/e, 0), half on x > 0. The
   double-double distances below 1e-17 are in B (-1/e ± 2^-k, k = 56..112).
4. *MPFR's yn is infeasible at high order.* Measured: `mpfr_yn(1000, x)`
   takes 27 to 74 ms even where the result overflows, 2.8 s at x = 10^4 and
   42 s at 3·10^4. `mpfr_yn(200, x)` takes 0.96 s at 6000 and 15.6 s at
   20,000. Above about 2n² it switches to the asymptotic expansion and takes
   tens of µs. Run as the protocol says, the n = 200, 500 and 1000 files would
   need on the order of 10^5 CPU-s each. There, and for n > 100 below 2n² in
   general, the check uses MPFR's y0, y1 and the forward recurrence at 256 and
   320 bits, which must agree. Those points are counted apart in
   `oracle/mpfr-report.md` and are not the protocol's MPFR check. Accepting
   this, or another second reference, needs a decision.
5. *Classification follows §5 literally.* When the oracle rounds to ±0 and the
   arm returns a subnormal, or the oracle is finite and the arm overflows, the
   point is a class mismatch and is kept out of the ulp statistics.
6. *What counts as a switch point* is in the header of `switch_points.yaml`.
   Loop exits, term counts such as xsf's `20 + 80/x`, guards on intermediate
   overflow and order switches are left out. The hyp3f0 iteration cap of xsf
   `shichi` is included, located with the kernel's own operations.
7. *The task list in `oracle.py`* holds every chunk's index array (about 1 GB
   in the main process for the full run). It fits in `--mem 4G`, but the next
   change should pass index ranges instead.

Deferred: the set W (it needs the arms), the arms themselves and their
contract files, and moving the recording onto campaign-toolkit.
