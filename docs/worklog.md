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

## 2026-11-28: workstream B, the Rust arms (harness, `specials`, five crates)

Built (commits 4bf3d2b..HEAD; no timing was run, and no number below is a speed):

- **Shared harness** (`arms/rust-harness`, 4bf3d2b). One library implements the arm contract:
  `info` (the embedded `build-info.json`), `list`, `eval` (input order, eval layout, the
  `.status` sidecar) and `time` (§6: input loaded first, time-based priming, `--reps`
  repetitions of a fixed `passes_per_rep` taken from the priming rate so that each reaches
  `--min-rep-ms`, `outputs_sha256` of the last pass). Throughput sums into an accumulator that
  goes through `black_box` after every pass (the input slice goes through `black_box` before
  every pass); latency feeds `from_bits(bits(x[i]) ^ (bits(f(prev)) & m))` with
  `m = black_box(0)`. Each arm is a thin binary that registers closures per (function, type);
  `drive` is generic over the closure, so the library call is inlined into the same loop code in
  every arm. Every arm is its own cargo project and executable with the §6 release profile
  (`codegen-units = 1`, `lto = "fat"`, `panic = "abort"`, empty `RUSTFLAGS`), its own committed
  `Cargo.lock` (used with `--locked`) and its own `build-info.json` (compiler, flags, crate
  versions and crates.io checksums, the `Cargo.lock` SHA-256, the campaign commit). Build with
  `ai-run build --mem 4G -- arms/<arm>/build.sh`.
- **`specials`** (f132b19). The adapter is in this repository; `arms/specials/build.sh` takes
  the library from `arms/specials/src-pin`, a `git clone` of the sibling tenferro-sci-rs
  checked out detached at the pin, and refuses if HEAD is not the pin or the tree has any change
  (untracked files included). A clone rather than a worktree, so the measured repository is not
  touched at all. The arm's `Cargo.lock` was seeded from the pinned one, and the build checks
  that `xprec`, `few_special_functions` and `num-traits` are the versions of the pin's own lock
  (0.2.3, 0.2.1, 0.2.19). All 26 canonical functions, f64 and Df64 (52 entries); the mapping is
  the table in `arms/specials/src/main.rs` (`lambertw(x, 0)`/`(x, -1)`, `kn(n, x)`, `yn(n, x)`,
  `expn(n, x)`, `sici(x).0/.1`, `shichi(x).0/.1`; Df64 through `<Df64 as Real>::from_dd`).
- **Crate arms** (f132b19). Current crates.io releases, pinned in each `Cargo.lock`:

  | Arm | Version | Licence | crates.io SHA-256 | Provides (f64 only) |
  | --- | --- | --- | --- | --- |
  | `libm` | 0.2.16 | MIT | `b6d2cec3eae94f9f509c767b45932f1ada8350c4bdb85af2fcab4a3c14807981` | j0 j1 y0 y1 yn |
  | `puruspe` | 0.4.4 | MIT OR Apache-2.0 | `2c9d62b4ad8b456f2ac8a171567bd475cae8cecd53ff5a46fce4f261eef17648` | j0 j1 y0 y1 i0 i1 k0 k1 kn yn |
  | `lambert_w` | 2.1.12 | MIT OR Apache-2.0 | `bc34a81983c0c71f38f750e8d1a6b285dced4052ded45fb63bf91d890a76a57c` | lambertw0 lambertwm1 |
  | `scirs2-special` | 0.6.5 | Apache-2.0 | `94350d85540394d20e3eec505052ed052df28c7c0e0d77bebc02d7a9533d2670` | j0 j1 y0 y1 i0 i1 i0e i1e k0 k1 k0e k1e yn exp1 expn si ci shi chi spence exprel lambertw0 |
  | `russell_lab` | 5.6.0 | MIT | `6c5c6cb6a8c54f76ae1bbd00f01cae2614a2d5855197e921d1de96c200f92f54` | j0 j1 y0 y1 i0 i1 k0 k1 kn yn |

  No arm is blocked: `russell_lab` 5.6.0 defaults to its native Rust BLAS/LAPACK and links no
  system library. No entry is `derived`. `scirs2-special` is the only arm with out-of-band
  errors (`Result`): an `Err` is written as NaN with status 1. Each adapter's header lists what
  it maps and what it leaves out.
- **Contracts** (`arms/<arm>/contract.yaml`, 7014b64 for the format). Rules only where the
  arm's own documentation states a value that differs from the mathematical class, with the
  file:line: `specials` 18 rules (NaN at J0/J1(±inf), Y0/Y1/Yn(+inf), I0/I1(±inf), Ci(-inf),
  spence f64(+inf), E0(x < 0); +0 at I1(-0) and W0(-0); -1 at RN(-1/e) for f64 W0 and W-1);
  `scirs2-special` 3 (Chi(±0) an error, spence(-1) = -pi^2/12); `libm`, `puruspe`, `lambert_w`
  and `russell_lab` none (their documented values agree with the mathematics, or they document
  none), so their files are empty and score "no rule". The format was extended: an input can be
  one exact hex float, `expected` can be an exact hex-float value, and a rule can be limited to
  a type or to orders (`tests/test_scorer.py`).
- **Mapping check** (§2; `scripts/check_mapping.py`, 89858d5; report `docs/mapping-check.md`,
  4e984a6). Up to 8 ordinary R points per (arm, function, type, order), spread over x, against
  the oracle: ok within 1e-10 (f64) or 1e-25 (Df64), "inaccurate" within 1e-3, "MAPPING" beyond
  it, at a non-finite result or a status error. 283 cells: `specials` 132 ok, `libm` 19,
  `puruspe` 35, `lambert_w` 2, `scirs2-special` 4 ok and 12 inaccurate, `russell_lab` 36;
  **0 unexplained mapping errors**. 43 cells fail for defects of the libraries themselves, each
  explained with the evidence in `arms/mapping-notes.yaml` (correct values elsewhere in the same
  cell, and the source line of the defect): `specials` kn(500, 1000) returns +inf for finite
  values (4 cells); `puruspe` i1 uses `x.exp()` for x <= -15 (bessel.rs:1009) and kn underflows
  above x ~ 745 (3); `russell_lab` kn the same underflow (2); `scirs2-special` j1, y0, y1, yn,
  exp1, expn, si, ci, shi, chi, spence (34; for example y0's rational coefficients are listed
  constant-first but evaluated as leading-first, and its own doc example asserts
  `shi(1.5) < -1`). **Negative controls** (`tests/mapping-controls`, an arm of deliberately wrong
  adapters over `specials`; `docs/mapping-controls.md`): spence as Li2(x) (f64 and Df64), E1
  and Ei swapped both ways, k0e as K0, i1e as I1, W-1 as W0, yn at order n+1 (15 orders), ci as
  Si: **23 of 23 cells are MAPPING** with `--no-notes`.
- **Tests.** Harness, through the command line of a toy arm (`cargo test --release` and
  `cargo test` under `ai-run build`): 10 passed in both profiles: eval order and layout, the
  order argument, the status sidecar, the Df64 hi/lo layout, `outputs_sha256` equal to the
  SHA-256 of `eval`'s output in both modes (f64, status, order and Df64 entries, with NaN and
  -inf inputs), the latency chain (mask 0 leaves the outputs equal to `eval`'s, a nonzero test
  mask changes them, for f64 and both Df64 words), a library panic, and the panic probe
  (dev profile only; the release toy aborts and the test says so). Python
  (`uv run --python 3.12 python -I -m pytest`): 522 passed (515 before), including the new contract rules and
  `tests/test_check_mapping.py` (tiers, status errors, Df64 words, spence's other convention
  as a mapping error, note matching, windows). On the real arms, `time` (1 rep) against `eval`
  on the first 4096 R points of every entry: 196 cells equal bit for bit; 2 differ (below); 2
  skipped (below).
- **Eval run** `runs/2026-11-28-eval-b` (8ecb7ac): `scripts/run_eval.py` (6 arm processes in
  one `ai-run build --mem 6G --jobs 6` job) ran every arm on every R and B file of what it
  lists: 566 files, 0 failed, 2.95 GB of raw output (not committed). A 1/16 sample first
  predicted well under a minute and 3 GB; the whole job took 37 s wall, and `score.py` 148 s
  (costs, not measurements). Committed: `manifest.json` (campaign commit 4e984a6 clean, pin,
  every arm's build-info and binary SHA-256s, input and oracle manifest SHA-256s, per file the
  output SHA-256 and status count) and `score/` (`score.json`, `tables.md`, and `summary.md`
  from the new `scripts/summarize_score.py`).

Maximum error over R and B and all orders (f64 in ulps, condition-aware max/κ in parentheses
where §5 defines it; Df64 in units of 2^-106; – not provided). The plain maxima of j0 j1 y0 y1
are at B points next to their zeros; see the condition-aware value.

| function | specials | libm | puruspe | lambert_w | scirs2-special | russell_lab | specials Df64 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 1.70e+16 (4.25) | 4.50e+14 (2.3) | 1.87e+23 (58.3) | – | 1.83e+29 (6.31e+11) | 4.50e+14 (2.3) | 5.90e+34 |
| j1 | 4.23e+15 (3.91) | 1.10e+15 (2.17) | 4.85e+21 (554) | – | 2.50e+29 (2.98e+12) | 1.80e+16 (1.80e+16) | 4.13e+33 |
| y0 | 1.05e+16 (7.33) | 1.42e+15 (3.71) | 3.03e+21 (75.1) | – | 2.16e+31 (5.13e+17) | 1.00e+15 (2.82) | 1.31e+34 |
| y1 | 2.34e+16 (6.78) | 5.56e+15 (2.82) | 2.22e+21 (501) | – | 7.98e+33 (2.58e+18) | 5.56e+15 (2.82) | 4.20e+33 |
| i0 | 4.16 | – | 8.43 | – | 4.25e+09 | 8.43 | 47.2 |
| i1 | 12.6 | – | 9.01e+15 | – | 4.82e+09 | 8.93 | 43.5 |
| i0e | 7.54 | – | – | – | 3.76e+09 | – | 40.8 |
| i1e | 9.01 | – | – | – | 4.34e+09 | – | 46.4 |
| k0 | 2.53e+12 | – | 10.8 | – | 2.53e+12 | 10.8 | 3.14e+28 |
| k1 | 5.76 | – | 14.6 | – | 4.05e+15 | 14.6 | 20.3 |
| k0e | 2.53e+12 | – | – | – | 2.53e+12 | – | 3.14e+28 |
| k1e | 4.63 | – | – | – | 3.07e+15 | – | 21 |
| kn | 2.53e+12 | – | 7.56e+15 | – | – | 7.56e+15 | 3.14e+28 |
| yn | 9.93e+05 (24.1) | 8.70e+05 (8.28) | 1.01e+23 (1.04e+04) | – | 1.01e+23 (1.45e+20) | 8.70e+05 (8.28) | 3.14e+28 |
| exp1 | 10.6 | – | – | – | 5.35e+15 | – | 243 |
| expi | 376 (5.03) | – | – | – | – | – | 1.09e+03 |
| scaled_exp1 | 8.9 | – | – | – | – | – | 391 |
| expn | 513 | – | – | – | 5.76e+301 | – | 363 |
| si | 3.24 | – | – | – | 4.50e+15 | – | 2.54e+06 |
| ci | 5.16e+03 (5.91) | – | – | – | inf (inf) | – | 9.67e+34 |
| shi | 14.9 | – | – | – | 5.45e+19 | – | 46.4 |
| chi | 679 (1.89) | – | – | – | 3.49e+20 (6.93e+19) | – | 569 |
| spence | 21.7 | – | – | – | 2.28e+16 | – | 8.11 |
| exprel | 1.49 | – | – | – | 1.49 | – | 4.84 |
| lambertw0 | 1.86e+07 | – | – | 7.81 | 2.00e+292 | – | 6.93 |
| lambertwm1 | 9.31e+06 | – | – | 6.66 | – | – | 4.34 |

Findings about `specials` (facts from this run; nothing in the library was changed):

1. **Df64 `sici` panics.** `si` and `ci` Df64 panic on 457,961 and 457,285 of the 2^20 R
   points (|x| from about 8e29 up, not every such point), at `xprec` 0.2.3
   `src/circular.rs:111` and `:78` (`assert!(x.hi.abs() <= 0.7854)`); no B point panics. The
   non-panicking huge arguments are inaccurate: Df64 `ci` 9.7e34 units of 2^-106 at x ~ 2^92,
   `si` 2.5e6 units at x ~ 2^85 (the documented Si tolerance is 1e-30 everywhere).
2. **Subnormal arguments.** K0, K0e, `kn(0, .)` (f64 and Df64), and Y0 and `yn(0, .)` (Df64)
   lose accuracy for subnormal x, consistent with halving x in the subnormal range (`x/2`
   rounds): K0(3·2^-1074) = 743.1697 against 743.4574, 2.5e12 ulp in f64 and 3.1e28 units in
   Df64; k0 f64 has p99.9 = 1.0e12 ulp on R. At the smallest subnormal x = 2^-1074, where the
   values are finite or infinite as follows, the results are: K0 and K0e finite, f64 +inf and
   Df64 NaN (293 and 272 R points); `kn(0, .)` finite, NaN in f64 and Df64 (276); Df64 Y0 and `yn(0, .)` finite, NaN
   (294, 295); K1, K1e, `kn(1, .)` +inf, NaN in f64 and Df64 (338, 289, 261); Df64 Y1 and
   `yn(n >= 1, .)` -inf, NaN (253 to 327 per order). f64 Y1 and `yn(1, .)` return -inf where the
   value is finite, for x from 3.5e-309 to 5.5e-309 (391 and 348 R points), and Df64
   `expn(0, .)` returns NaN where E0 overflows to +inf (25,045 R points, x <= 5.5e-309).
3. **High-order `kn`.** f64 and Df64 return +inf for finite K_n(x) at n = 200, 500 and 1000
   (17, 138 and 399 R points; for example kn(500, 99.96) against 3.35e279), and Df64 returns +0
   for finite values at n = 200, 500 and 1000 (9, 101 and 289 R points).
4. **Lambert W at the branch point.** f64 `lambertw0` has 1.86e7 ulp and `lambertwm1` 9.3e6
   ulp at next_up(RN(-1/e)) = -0x1.78b56362cef37p-2, where the `lambert_w` crate has at most
   7.8 and 6.7 ulp over all points. At RN(-1/e) itself f64 W0 returns -0.9999999999999999,
   not the documented -1 (the one contract mismatch of the run; W-1 returns -1).
5. **Spence at +inf** is NaN for Df64 as well; the documentation says only that f64 is NaN
   there (the limit is -inf).
6. Elsewhere the f64 maxima on R are a few ulp to a few hundred (i0 4.2, i1 12.6, exp1 10.6,
   si 3.2, shi 14.9, spence 21.7, exprel 1.5, expn 513 at n = 200), and the condition-aware
   maxima of j0 j1 y0 y1 yn expi ci chi are at most 24.1. The Df64 maxima outside points 1 to 3
   are 4 to 1,090 units of 2^-106; the largest (expi 1,090, chi 569) are next to the zeros of Ei
   and Chi, where the documented tolerance has an absolute term.

Other arms, for the record: `scirs2-special` is inaccurate or wrong in most functions (mapping
notes); its polylog keeps a global cache keyed by x rounded to 3 decimals
(`src/optimizations.rs:95-130`), so `spence` depends on the evaluation history and its timed
outputs differ from `eval`'s (the 2 differing cells above). `puruspe` I1(x <= -15) is wrong
by its `x.exp()`; `puruspe` Y1(0) and K1(0) are NaN. `libm` and `russell_lab` (both from
the fdlibm/Go lineage) have the same maxima for j0 y0 y1 yn, but not identical outputs.

Decisions and open points (for the user):

1. *Panics and `panic = "abort"`.* `eval` must not stop, but §6 fixes `panic = "abort"`. The
   harness runs `eval` in a child process; on a panic it asks a **panic probe**, the same source
   built with the profile `eval-probe` (`panic = "unwind"`, `bin/<arm>-panic-probe`), which
   inputs panic, re-checks up to 8 of them in the abort binary (each must panic there too),
   writes them as NaN with status 1, and evaluates the rest in one batch; without a probe it
   falls back to streaming restarts (too slow for 457k panics). All written values come from
   the protocol binary. This is a second build per arm next to "one executable"; the
   alternative is a protocol change to `panic = "unwind"`.
2. *Timed loops store every result* into the output buffer, in both modes, so that the hash is
   of the timed loop itself. That is one store per call for every arm, and the 4096-point
   arrays then use 64 KiB (f64) or 128 KiB (Df64) with their outputs, not the 32 KiB of §6.
3. *Df64 accumulator and chain*: throughput sums `hi` and `lo` separately in f64 (not a
   double-double addition); latency masks each word with the same word of the previous result.
4. *`calls_per_rep`* is one number: `passes_per_rep` is fixed from the priming rate; `rep_ms`
   is reported per repetition, so a repetition shorter than `--min-rep-ms` is visible.
5. *What counts as provided*: an integer-order function at a fixed order (`puruspe::Jn(0, x)`
   for j0, which dispatches to its own j0) is provided; a real-order function at an integer
   order (`scirs2_special::kv(n as f64, x)` for kn) and the real part of a complex branch
   (`scirs2_special::lambert_w(z, -1, tol).re` for W-1) are not. `scirs2` `lambert_w_real` uses
   its documented default `tol = 1e-8`; its `exp1`/`expn` are the SciPy-named `scipy_compat`
   functions, not `logint::e1`/`expint` (e1 returns fixed constants within 1e-3 of 0.1, 0.5, 1,
   2 and 5, `src/logint.rs:304-314`). `puruspe` re-exports `lambert_w` 1.x; that is left out.
   `lambert_w` is built with its default features (`libm` for `ln` and `sqrt`).
6. *Contract rules* are written only for explicit values or documented errors; domain prose
   ("must be positive") is not read as a value. `specials`' `yn` doc says "-inf (times (-1)^n)
   at x = 0"; for n >= 0 the binary returns -inf for every order, and no rule was written.
7. *The 43 explained mapping-check cells* rest on my reading of the libraries' sources
   (`arms/mapping-notes.yaml`); they are worth a second look before anything is published.
8. *Scorer edge* (workstream A code, not changed): where the error and κ are both infinite the
   condition-aware column is NaN (`scirs2-special` ci), and `score.json` then contains
   `Infinity`/`NaN`, which strict JSON readers reject.
9. *For the timing session*: `specials` si/ci Df64 cannot be timed on arrays that contain
   panicking inputs (`time` aborts), so timed arrays must leave out the inputs with status 1 in
   this run; `scirs2-special` spence will fail the bit-for-bit check by design of its cache.
10. `arms/specials/src-pin` is a clone of the local tenferro-sci-rs repository, so a reader
    needs the unpushed commit 8560122 there, as the worklog's first entry says.

## 2026-11-28: workstream C, the C/C++/Fortran arms, GSL and the Df64 multiprecision arms

Built (commits 8e3ca25..HEAD; no timing was run, and no number below is a speed):

- **Shared C++ harness** (`arms/cxx-harness`, 8e3ca25). `include/harness.hpp` and
  `src/harness.cpp` implement the arm contract with the same rules as `arms/rust-harness`: `info`
  (the embedded `build-info.json`), `list` (same JSON line), `eval` (input order, eval layout, the
  `.status` sidecar), and `time` with the same priming rule, `passes_per_rep` from the priming
  rate, a store of every result per pass, the throughput accumulator (hi and lo separately) made
  opaque after every pass, the input pointer made opaque before every pass, the latency chain
  `from_bits(bits(x) ^ (bits(prev) & m))` with `m = opaque(mask)`, and `outputs_sha256` of the
  last pass (its own SHA-256). "Opaque" is an empty GCC extended-asm statement:
  `asm volatile("" : "+m"(v) : : "memory")` for the accumulator and error count,
  `asm volatile("" : "+r"(p))` for the input pointer and the mask (documented in the header).
  Entries are templates over the lambda, so the library call is inlined into the loops as in the
  Rust `drive`. C/C++ libraries do not panic; a C++ exception escaping a library is caught in
  `eval` only (NaN, status 1, sidecar written, as the Rust harness does for a panic) and ends
  `time` with an error. Fortran is called through `bind(C)` wrappers. Build helpers:
  `scripts/fetch.sh` (each source into its own new directory under the gitignored `arms/_deps/`,
  checked by SHA-256 or commit, nothing run from it but the library's own build system),
  `scripts/common.sh` (records every compile command before running it),
  `scripts/write_info.py` (`build-info.json` with compiler, the exact commands, every pinned source
  and its hash, glibc, the campaign commit).
- **Flags.** `g++ -std=c++17 -O2 -DNDEBUG`, `gcc -O2 -DNDEBUG`, `gfortran -O2`, no `-march`;
  libraries built here use the same CFLAGS, and GMP, MPFR and FLINT are configured for the
  generic `x86_64-pc-linux-gnu` host (no CPU-specific flags or assembly; FLINT adds `-g`).
  `-DNDEBUG` is added to §6's `-O2` (decision 1 below).
- **Arms** (79ba2d0). Each is its own executable with `build.sh`, `build-info.json` (gitignored,
  embedded and printed by `info`), `contract.yaml` and its mapping table in `main.cpp`. Sources
  pinned and fetched by the build into `arms/_deps/` (gitignored):

  | Arm | Library, version | Pin (SHA-256 or commit) | Licence | Provides |
  | --- | --- | --- | --- | --- |
  | `xsf` | scipy/xsf headers, SciPy 1.16.3's ufunc entry points | commit `31177fd9a458539cf05c04d215341245d0245e53` | BSD-3-Clause | f64: all 26 (kn = real-order AMOS `cyl_bessel_k(double(n), x)`, W = real part of the complex `lambertw`) |
  | `xsf-real` | the same headers, the entry points `specials` ports | same | BSD-3-Clause | f64: kn (cephes `kn`), lambertw0, lambertwm1 (real overload) |
  | `boost` | Boost.Math 1.92.0, `promote_double<true>` (default) | `5c1d40cb8e19adbf740a4ec2da35b3e58f3f5804b1dce44deb53df72193cbc6c` (boost_1_92_0.tar.bz2, as published in its .json) | BSL-1.0 | f64: j0 j1 y0 y1 yn i0 i1 k0 k1 kn exp1 expi expn lambertw0 lambertwm1 |
  | `boost-nopromote` | same, `promote_double<false>` | same | BSL-1.0 | same 15, f64 |
  | `boost-float128` | same on `multiprecision::float128` | same | BSL-1.0 | same 15, Df64 |
  | `boost-cpp_double_double` | same on `multiprecision::cpp_double_double` (present since 1.89) | same | BSL-1.0 | same 15, Df64 |
  | `glibc` | system libm, glibc 2.35 (Ubuntu 2.35-0ubuntu3.18) | `libm.so.6` SHA-256 `045fdb0436a8fb0d651f039e3444a9cbffc011d379c82b979cebf43571053eca` | LGPL-2.1-or-later | f64: j0 j1 y0 y1 yn |
  | `libquadmath` | GCC 11.4.0 libquadmath (`libquadmath.so.0.0.0`) | recorded in build-info | LGPL-2.1-or-later | Df64: j0 j1 y0 y1 yn |
  | `specfun` | W. J. Cody, ACM TOMS 715 (netlib `toms/715.gz`) | `20b54bd1fc540544045d96c4090dc38dfe909d8c62699824d88c1d07c5652448` | ACM Software Copyright and License Agreement | f64: j0 j1 y0 y1 i0 i1 i0e i1e k0 k1 k0e k1e expi exp1 |
  | `voigt-li2` | Polylogarithm 7.0.0 (A. Voigt), `Li2(double)` | `0dad8e0fa4757bf18cf72dbf679182ec4c62d1373e1df140b2a4155051683ad9` (GitHub tag archive) | MIT | f64: spence (derived) |
  | `veberic-lambertw` | D. Veberic LambertW, `utl::LambertW<b>` | commit `c214605a70eba6015f124a86aabf204a612f2ac0` (master; no tags) | BSD-2-Clause option (see decision 6) | f64: lambertw0 lambertwm1 |
  | `gsl` | GSL 2.8, static, own executable | `6a99eeed15632c6354895b1dd542ed5a855c0f15d9ad1326c6fe2b2c9e423190` (GPG-verified) | GPL-3.0-or-later | f64: all but scaled_exp1 (25; spence derived) |
  | `mpfr106` | MPFR 4.2.2 on GMP 6.3.0, 106 bits | MPFR `b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01`, GMP `a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898` (both GPG-verified) | LGPL-3.0-or-later | Df64: j0 j1 y0 y1 yn expi exp1 (derived, -eint(-x)) spence (derived, exact 1 - x) |
  | `arb106` | Arb in FLINT 3.6.0, prec 106 | FLINT `b95e2c7792f5eea4a1c8d2d42c4098434756832e57a094b295eb5dfdc9b4c36b` (+ GMP, MPFR above) | LGPL-3.0-or-later | Df64: j0 j1 y0 y1 yn i0 i1 k0 k1 k0e k1e kn exp1 expn expi si ci shi chi spence (derived) lambertw0 lambertwm1 |

  Build: `ai-run build --mem 4G -- arms/<arm>/build.sh` (6G for `arb106`). GSL (configure +
  make -j4) took 40 s, GMP + MPFR with their `make check` 73 s (GMP 178 tests, MPFR 198, all
  pass), FLINT 90 s; FLINT's own test suite was not run. Not built: none was skipped.
- **Contracts** (`arms/<arm>/contract.yaml`): rules only for values the library's own
  documentation states, with the source. `specfun` 23 (XINF = 1.79D308, a finite number, for Y at
  x <= 0 (negated), K and scaled K at x <= 0, EI(0) = -XINF, EONE(0) = XINF, EONE(x < 0) "USE
  ABS(X)"); Boost (all four arms) 10 (cyl_neumann a domain error at x <= 0, cyl_bessel_j at
  x == 0 and v != 0, `lambert_w0/wm1(-1/e)` exactly -1 for f64); `xsf` 4 (the Cephes ERROR
  MESSAGES tables: K0, K1 "x <= 0 INFINITY", yn "x = 0 INFINITY", read literally); `gsl` 3
  (E1 and En defined as real parts, dilog the real part); `mpfr106` 1 (li2 the real part);
  `arb106` 2 (Ci, Chi indeterminate for x < 0); `glibc`, `libquadmath`, `voigt-li2`,
  `veberic-lambertw`, `xsf-real` none. Contract mismatches in the run (documentation against
  the binary): Boost J1(+-0) = 0 and Y0(+-0) = -inf (documented as domain errors), xsf K0, K1(x <
  0) = NaN and yn(+-0) = -inf (tables say INFINITY), GSL E_n(x < 0) NaN at 41 of 46 points.
- **Mapping check** (`docs/mapping-check-cxx.md`, e7debeb): 521 cells, 0 unexplained. ok: xsf 68,
  xsf-real 10, boost 57, boost-nopromote 53, boost-float128 57, boost-cpp_double_double 55, glibc
  19, libquadmath 19, specfun 14, voigt-li2 1, veberic-lambertw 2, gsl 60, mpfr106 22, arb106 26
  (+ 32 inaccurate: Arb at 106 bits loses up to 5e-6 relative, e.g. K0 near x = 30). 22 cells
  explained in `arms/mapping-notes.yaml` with points that agree in the same cell and the source
  line: xsf-real kn n >= 32 (cephes `kn.h:106-109`, +inf for n > 31); boost-nopromote expn n =
  500, 1000 (status from glibc `pow` underflow, `expint.hpp:448`; values within 1.3e-16) and kn
  n = 500, 1000 (`bessel_kn` recurrence underflows in double above x ~ 745); the same kn limit
  for boost-cpp_double_double (plus a factor-2 error at kn(1000, 672)); gsl kn n = 500, 1000
  (`bessel_Kn.c:153-160`), expn n >= 100 (`expint.c:452`), ci x < 0 (documented domain); arb106
  yn n >= 100 (finite balls that do not determine the value, radii checked with python-flint at
  prec 106) and ci, chi x < 0 (documented indeterminate). **Negative controls**
  (`tests/mapping-controls-cxx`, xsf and libquadmath deliberately mis-mapped: spence as Li2(x),
  E1 as Ei, k0e as K0, yn at n + 1, ci as Si, W-1 as W0, Df64 j0 as J1 and y1 as Y0;
  `docs/mapping-controls-cxx.md`): **22 of 22 cells are MAPPING** with `--no-notes`.
- **Tests.** `uv run --python 3.12 python -I -m pytest arms/cxx-harness/tests` (on the selftest
  built by `build-selftest.sh` under `ai-run build`): 10 passed: info and list, eval order and
  layout, the order argument (missing and unexpected), the status sidecar, the Df64 hi/lo
  layout, `outputs_sha256` equal to hashlib's SHA-256 of `eval`'s output in both modes (f64,
  status, order and Df64 entries, with NaN and -inf inputs; `calls_per_rep = passes_per_rep *
  points`, 3 repetitions, priming at least `--prime-ms`), the latency chain (mask 0 equals
  `eval`, mask 1 changes the outputs, both Df64 words chained, throughput ignores the mask), a
  usage error, a C++ exception (NaN with status 1 in `eval`, `time` fails), and the harness's
  SHA-256 at block-boundary sizes up to 100,003 points. On the real arms
  (`arms/cxx-harness/tests/time_vs_eval.py`, `time` with 1 repetition against `eval`, every
  entry and order): f64 arms on 4096 R points 616 cells equal, 26 differ (all gsl yn/kn, see
  decision 12); boost-float128 and boost-cpp_double_double on 1024 points 228 equal; mpfr106
  and arb106 on 64 points 172 equal; 0 failed. No timing number from these runs is used.
- **Eval run** `runs/2026-11-28-eval-c` (536532d): `scripts/run_eval.py` (6 arm processes in one
  `ai-run build --mem 6G --jobs 6`, `--timeout 7200`) on every R and B file of what the 14 arms
  list: 1027 files evaluated, 5.96 GB raw output (not committed), 15 skipped and 1 failed:
  - Cost first: a 512-point (f64) or 256-point (Df64) sample per R file plus every B file,
    extrapolated: all f64 and libquadmath arms about 0.5 CPU-h in total; boost-float128 0.4,
    arb106 0.6, boost-cpp_double_double 15.0 (14.7 of it `expn` n >= 2), mpfr106 more than 340
    CPU-h (`yn` n = 1000: the 256-point sample did not finish in 300 s).
  - Skipped (`--skip`, reasons in the manifest): mpfr106 R `yn` n = 1000 (infeasible);
    boost-cpp_double_double R `expn` n = 2..1000 (13 files, 1,389 to 5,803 CPU-s each from the
    sample); boost-cpp_double_double B `lambertwm1` (`lambert_wm1(-0x1p-1022)` does not return:
    killed after 20 s alone and 300 s in the sample; the other 205 inputs are fast).
  - Failed: mpfr106 R `yn` n = 500, killed at the 7200 s per-file timeout (the sample predicted
    1,700 CPU-s; the first 256 points were not representative). mpfr106 R `yn` n = 200 finished.
    The job took 7,390 s wall (a cost, not a measurement), almost all of it these two files.
  - `scripts/score.py` and `scripts/summarize_score.py` wrote `score/score.json`, `tables.md`
    and `summary.md`; `scripts/spence_split.py` wrote `score/spence-split.md`. Scored together
    with the specials outputs of eval-b only in the tables below (score.py scores one eval root).

Maximum error over R and B and all orders (f64 in ulps, condition-aware max/κ in parentheses
where §5 defines it; Df64 in units of 2^-106; – not provided). `specials` is from
runs/2026-11-28-eval-b, the other columns from runs/2026-11-28-eval-c. Skipped or failed files
(above) are not in the maxima. The plain maxima of j0 j1 y0 y1 are at B points next to zeros.

| function | specials | boost | boost-nopromote | glibc | gsl | specfun | veberic-lambertw | voigt-li2 | xsf | xsf-real |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 1.70e+16 (4.25) | 5.21e+12 (0.501) | 1.64e+16 (17.8) | 4.50e+14 (2.3) | 4.56e+15 (3.95) | 1.08e+17 (5.94) | – | – | 1.70e+16 (4.25) | – |
| j1 | 4.23e+15 (3.91) | 2.56e+13 (0.5) | 6.97e+16 (26.7) | 4.46e+14 (2.54) | 3.34e+16 (2.37) | 8.55e+16 (3.53) | – | – | 4.23e+15 (3.91) | – |
| y0 | 1.05e+16 (7.33) | 7.80e+12 (0.501) | 1.21e+16 (3.22e+12) | 5.92e+15 (4.08) | 2.17e+16 (6.1) | 9.27e+15 (5.75) | – | – | 1.05e+16 (7.33) | – |
| y1 | 2.34e+16 (6.78) | 5.23e+12 (0.501) | 9.76e+15 (6) | 5.56e+15 (2.82) | 4.47e+15 (3.97) | 3.09e+16 (3.85e+13) | – | – | 2.34e+16 (6.78) | – |
| i0 | 4.16 | 0.5 | 3.54 | – | 5.24 | 3.85e+13 | – | – | 4.16 | – |
| i1 | 12.6 | 0.5 | 3.75 | – | 4.94 | 3.85e+13 | – | – | 12.6 | – |
| i0e | 7.54 | – | – | – | 6.31 | 7.3 | – | – | 7.54 | – |
| i1e | 9.01 | – | – | – | 2.68e+08 | 7.02 | – | – | 9.01 | – |
| k0 | 2.53e+12 | 0.501 | 2.98 | – | 3.1 | 4.99 | – | – | 2.53e+12 | – |
| k1 | 5.76 | 0.5 | 3.23 | – | 3.23 | 2.69e+16 | – | – | 5.76 | – |
| k0e | 2.53e+12 | – | – | – | 3.08 | 4.77 | – | – | 2.53e+12 | – |
| k1e | 4.63 | – | – | – | 2.66 | 2.69e+16 | – | – | 4.63 | – |
| kn | 2.53e+12 | 0.512 | 7.56e+15 | – | 9.00e+15 | – | – | – | 3.86e+03 | 2.53e+12 |
| yn | 9.93e+05 (24.1) | 7.12e+03 (0.501) | 3.22e+12 (3.22e+12) | 8.70e+05 (8.28) | 9.01e+15 (4.50e+15) | – | – | – | 9.93e+05 (24.1) | – |
| exp1 | 10.6 | 0.616 | 4.91 | – | 4.7 | 4.93 | – | – | 10.6 | – |
| expi | 376 (5.03) | 0.858 (0.508) | 9.77e+11 (9.77e+11) | – | 376 (8.36) | 3.85e+13 (9.77e+11) | – | – | 376 (5.03) | – |
| scaled_exp1 | 8.9 | – | – | – | – | – | – | – | 8.9 | – |
| expn | 513 | 0.595 | 144 | – | 1.08e+03 | – | – | – | 8.58e+09 | – |
| si | 3.24 | – | – | – | 2.07 | – | – | – | 3.24 | – |
| ci | 5.16e+03 (5.91) | – | – | – | inf (inf) | – | – | – | 5.16e+03 (5.91) | – |
| shi | 14.9 | – | – | – | 5.04 | – | – | – | 14.9 | – |
| chi | 679 (1.89) | – | – | – | 191 (5.6) | – | – | – | 679 (1.89) | – |
| spence | 21.7 | – | – | – | 9.67 | – | – | 16 | 21.7 | – |
| exprel | 1.49 | – | – | – | 241 | – | – | – | 1.49 | – |
| lambertw0 | 1.86e+07 | 5.20e+07 | 5.20e+07 | – | 4.50e+15 | – | 5.20e+07 | – | 1.86e+07 | 1.86e+07 |
| lambertwm1 | 9.31e+06 | 2.60e+07 | 2.60e+07 | – | 9.31e+06 | – | 2.60e+07 | – | 9.31e+06 | 9.31e+06 |

Df64:

| function | specials | arb106 | boost-cpp_double_double | boost-float128 | libquadmath | mpfr106 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 5.90e+34 | 3.15e+35 | 6.85e+37 | 1.13e+33 | 1.12e+33 | 0.998 |
| j1 | 4.13e+33 | 1.13e+36 | 5.39e+37 | 2.95e+33 | 2.95e+33 | 1 |
| y0 | 1.31e+34 | 1.19e+52 | 5.05e+37 | 9.27e+31 | 9.26e+31 | 0.998 |
| y1 | 4.20e+33 | 4.04e+53 | 1.05e+37 | 1.67e+33 | 5.68e+32 | 1 |
| i0 | 47.2 | 71.6 | 1.28e+03 | 0.512 | – | – |
| i1 | 43.5 | 74.7 | 1.28e+03 | 1 | – | – |
| i0e | 40.8 | – | – | – | – | – |
| i1e | 46.4 | – | – | – | – | – |
| k0 | 3.14e+28 | 1.31e+47 | 1.29e+03 | 0.59 | – | – |
| k1 | 20.3 | 1.64e+14 | 1.28e+03 | 0.728 | – | – |
| k0e | 3.14e+28 | 7.74e+46 | – | – | – | – |
| k1e | 21 | 2.31e+14 | – | – | – | – |
| kn | 3.14e+28 | 1.40e+47 | 8.11e+31 | 1.56 | – | – |
| yn | 3.14e+28 | 1.03e+156 | 6.50e+38 | 4.09e+04 | 6.57e+03 | 1 |
| exp1 | 243 | 1.53e+15 | 1.27e+03 | 0.629 | – | 0.999 |
| expi | 1.09e+03 | 114 | 3.32e+14 | 0.629 | – | 0.998 |
| scaled_exp1 | 391 | – | – | – | – | – |
| expn | 363 | 1.57e+15 | 1.28e+03 | 6.93 | – | – |
| si | 2.54e+06 | 2 | – | – | – | – |
| ci | 9.67e+34 | 183 | – | – | – | – |
| shi | 46.4 | 12.8 | – | – | – | – |
| chi | 569 | 12.1 | – | – | – | – |
| spence | 8.11 | 8.41 | – | – | – | 0.999 |
| exprel | 4.84 | – | – | – | – | – |
| lambertw0 | 6.93 | 21.7 | 3.79e+16 | 5.83e+13 | – | – |
| lambertwm1 | 4.34 | 38.9 | 3.86e+09 | 4.36e+13 | – | – |

Spence by the exactness of 1 - x (`score/spence-split.md`, set R, max ulp): exact 1 - x
(27,360 points) specials 21.7, gsl 7.24, voigt-li2 16; inexact specials 14.3, gsl 9.67,
voigt-li2 13. The adapters' rounding of 1 - x does not dominate either library's maximum.

Findings about the other arms (facts from this run): Boost with `promote_double` is the most
accurate f64 arm almost everywhere (at most 0.86 ulp outside the zeros and the W branch point;
j0 j1 y0 y1 yn condition-aware 0.5); without it Y_n and Ei lose 3e12 and 1e12 ulp at subnormal x.
Every W implementation except the `lambert_w` crate is off by 5e7 (Boost, Veberic) or 1.9e7
(xsf, specials) ulp at next_up(RN(-1/e)); GSL W0 reaches 4.5e15 ulp at x = 2^-137. SPECFUN
returns XINF = 1.79e308 for I0/I1 overflow and K1 near the smallest normal (2.7e16 ulp).
libquadmath and boost-float128 lose to ~2^-80 relative near zeros (Df64 table) like every
fixed-precision arm; mpfr106 is within 1 unit of 2^-106 wherever it ran. Arb at 106 bits is not
a reference: its midpoints are off by up to 1e156 units where its radius says so.

**xsf vs specials** (`docs/xsf-vs-specials.md`, generated by `scripts/xsf_vs_specials.py`,
5a21d95). On R, specials f64 is bit-identical to the arm `xsf` at 100 % of the points for every
function except kn and expn: j0 j1 y0 y1 i0 i0e i1 i1e k0 k0e k1 k1e yn (all orders) exp1 expi
scaled_exp1 si ci shi chi spence exprel lambertw0 lambertwm1. kn: 98.2 % against SciPy's AMOS
entry point and 76.9 % against cephes `kn` (xsf-real; it returns +inf for every n > 31).
expn: 99.9995 % (78 points differ). On B the same functions are 100 % bit-identical (exp1 96.7 %
bit-identical, 100 % the same value: NaN payloads), expn 95.9 % (xsf is worse at all 25 differing
points: 8.6e9 ulp at E_51(25.5), the x = n/2 defect specials fixed), kn 57.5 % / 56.5 %, W0 94.8 %
(complex path) / 100 % (real), W-1 81.6 % / 95.9 %. The six findings of workstream B:

- (a) K0, K0e and kn(0, .) at subnormal x: **inherited.** xsf `k0`/`k0e` give the same
  743.1697090759197 at 3·2^-1074 (true 743.4574) and are bit-identical to specials at all
  26,017 / 26,025 subnormal R points; cephes `kn(0, .)` (xsf-real) is bit-identical at all
  26,084 too, including the 276 NaN. SciPy's own `kn` (AMOS) returns +inf at every subnormal x.
- (b) K1 and K1e at 2^-1074 = NaN: **inherited** (xsf `k1`, `k1e` NaN there; cephes `kn(1, .)` NaN;
  AMOS +inf, which is the correct class).
- (c) f64 Y1 = -inf for x in 3.5e-309..5.5e-309: **inherited** (all 392 y1 and 349 yn(1, .) R
  points in the band are -inf in both, bit-identical).
- (d) kn at n = 200/500/1000 returning +inf where finite: **introduced by the port's own
  recurrence, but the function it replaces is worse.** cephes `kn` returns +inf at every one of
  the 3,728 / 1,695 / 851 finite R points; specials returns +inf at 17 / 138 / 399 of them; SciPy's
  AMOS entry point at 38 / 17 / 9 (and 0 at 31 / 28 / 23 more, max 9e15 ulp). K_1000(527.5077850690734)
  = 6.7655e113: specials +inf, cephes +inf, AMOS 6.765524658553195e113 (984 ulp).
- (e) W0/W-1 at next_up(RN(-1/e)) = -0.3678794411714423: **inherited.** xsf's real `lambertw`
  and SciPy's complex path both give exactly specials' -0.9999999826278985 (W0, 1.86e7 ulp) and
  -1.0000000173721015 (W-1, 9.31e6 ulp); the next input up has 1.28e7 and 6.38e6 ulp in all three.
- (f) spence 21.7 ulp (R, x = 2.016494515180341) and expn 513 ulp (R, n = 200, x =
  437.8510097883973): **inherited**, xsf gives the same output bit for bit at both points.

Decisions and open points (for the user):

1. *`-DNDEBUG`.* §6 says `-O2`, no `-march`. Without `-DNDEBUG`, Boost.Math's
   `BOOST_MATH_ASSERT(x >= 0)` in `bessel_j0`/`bessel_y0`/`bessel_jy` aborts the process at a
   NaN argument, so `eval` could not run any B file. Every C/C++ arm (and the libraries built
   here) is compiled with `-O2 -DNDEBUG`, the usual release define (CMake Release, SciPy's meson
   release build; Rust's release profile likewise drops `debug_assert!`). If that is read as a
   protocol change, it needs a protocol version.
2. *No LTO for C/C++.* Header-only libraries (xsf, Boost) are inlined into the harness loops;
   libraries compiled as separate units or archives (Voigt's Li2.cpp, Veberic's LambertW.cc,
   SPECFUN, GSL, MPFR, Arb) are called across a translation-unit boundary, with `-O2` and no
   `-flto` (§6 names only `-O2`). The Rust arms use `lto = "fat"`. This matters for the timing
   session, not for accuracy.
3. *Status semantics differ per library.* glibc and Boost: `errno` set during the call (Boost
   with its `errno_on_error` policies, as instructed); this includes C-library flags set inside
   Boost (glibc `pow` underflow in `expint.hpp:448` gives status 1 on correct values, see the
   mapping notes). GSL: the recording error handler. xsf: `sf_error` through `set_error`. MPFR:
   the NaN or erange flag. Arb: a non-finite ball. specfun, libquadmath, Voigt, Veberic: none.
   The status column is therefore not comparable across arms.
4. *Spence with a rounded argument* (`voigt-li2`, `gsl`): both libraries take Li2(z) of a
   double, so the adapter forms z = RN(1 - x), exact only for 0.5 <= x <= 2^53. These entries
   are listed `derived` and `runs/2026-11-28-eval-c/score/spence-split.md` splits their error
   by the exactness of 1 - x. I also mark `derived` the MPFR and Arb entries that transform the
   argument or result exactly (MPFR `exp1 = -eint(-x)`, documented by MPFR; `spence = li2(1 -
   x)` with 1 - x exact). `derived` thus means "the adapter does arithmetic of its own", which is
   broader than arm-contract.md's wording; the alternative is to list only the inexact ones.
5. *Df64 input to `__float128`* (libquadmath, boost-float128): `(__float128)hi +
   (__float128)lo` is exact only when the pair fits in 113 bits. Every R pair of the two files
   checked (j0, yn n = 5) fits; 863 of the 28,878 Df64 B pairs (all files) do not, and those
   reach the library rounded by at most 2^-113 relative. MPFR and Arb get the exact input.
6. *Veberic licence.* The README offers "dual licence: the GPL version 2 and the two-clause BSD
   license" and the repository has LICENSE-BSD-2C.txt, but LambertW.h/.cc/Horner.h still carry a
   2011 GPL-3.0-or-later header. The arm uses the README's BSD-2 option; as a separate executable
   it is fine under either.
7. *TOMS 715 licence*: "Use of ACM Algorithms is subject to the ACM Software Copyright and
   License Agreement" (netlib.org/toms), which restricts commercial use; benchmarking only.
8. *SPECFUN's double-precision selection* edits the source as its header instructs ("change all
   occurrences of CD in columns 1 and 2 to blanks"); the extracted file's SHA-256 is recorded.
9. *Which xsf entry points.* `xsf` follows SciPy 1.16.3's ufuncs: `kn` is the real-order AMOS
   `cyl_bessel_k(double(n), x)` and `lambertw` is complex (the arm keeps the real part, as
   `lambertw(x).real`; outside the real domain that real part is finite where the canonical
   value is NaN). `xsf-real` has the entry points `specials` ports (cephes `kn`, the real
   `lambertw`), so both questions (vs SciPy, vs the port's own source) can be answered.
10. *Arb's scaled I* (`arb_hypgeom_bessel_i_scaled`) is documented as `e^{-z} I(z)`, a different
    function from the canonical `e^{-|x|} I(x)` for x < 0, so `arb106` does not provide
    `i0e`/`i1e`.
11. *Arb at a fixed 106 bits* writes the ball's midpoint even when the radius says it does not
    determine the value (Y_n at n >= 100, K0 near x = 30 with 2e-4 relative radius); status is
    only set for a non-finite ball. Flagging wide balls as status 1 is the alternative.
12. *GSL plain forms return uninitialized memory* on two overflow paths
    (`specfunc/bessel_Kn.c:54`, `bessel_Yn.c:51`: `GSL_ERROR(...)` before `result->val` is set;
    `eval.h` EVAL_RESULT returns `result.val`). Those points have status 1 and values that change
    from run to run (the time-vs-eval check found 26 differing yn/kn cells, a different set on each
    run), so the SHA-256 of the affected GSL `eval` outputs is not reproducible.
13. *Skipped and failed files* need a decision: mpfr106 `yn` n = 500 and 1000 (R) would need a
    longer timeout and many CPU-hours (or the yn recurrence workaround of the oracle, which would
    no longer be MPFR's yn); boost-cpp_double_double `expn` n >= 2 (R) about 15 CPU-h; its
    `lambertwm1` B file needs the one non-returning input left out (a harness-side watchdog would
    be new machinery). A rerun of only these files into this run directory would need
    run_eval.py to merge manifests.
14. *Scoring across runs*: score.py scores one eval root, so `specials` and the new arms are in
    separate score.json files. The tables above come from `scripts/max_table.py` over both
    (the f64 one restricted to the f64 C/C++ arms and specials); a combined score.py run over
    both eval roots is a small change if wanted.

## 2026-11-28: workstream D, the Julia arms and the SciPy arm

Built (commits 5dcee72..HEAD; no timing was run, and no number below is a speed):

- **Shared Julia harness** (`arms/julia-harness`, package `BenchHarness`, 5dcee72). The arm contract
  with the same rules as the Rust and C++ harnesses: `info` (build-info.json, read at precompile
  time and baked into the arm's package image), `list` (same JSON line), `eval` (input order, eval
  layout, the `.status` sidecar), `time` (same priming rule, `passes_per_rep` from the priming rate,
  a store of every result per pass, the throughput accumulator, hi and lo separately, made opaque
  after every pass, the input pointer made opaque before every pass, the latency chain
  `reinterpret(Float64, bits(x) ⊻ (bits(prev) & m))`, `outputs_sha256` of the last pass, SHA stdlib).
  Entries are `Entry{S,F}` and the `@noinline` pass functions are generic over `F`, so each library
  call is inlined into its own copy of the loops. Opacity: an empty LLVM inline-asm statement through
  `Base.llvmcall` (`call i64 asm sideeffect "", "=r,0"`, with a `~{memory}` clobber for the
  accumulator), the counterpart of the C++ `asm volatile`; `sideeffect` asm cannot be removed and its
  output is unknown, so a pass cannot be hoisted, the sum cannot be dropped, and the compiler cannot
  see that the mask is 0. The mask itself is loaded from a global `Ref` (protocol §6) and then made
  opaque. `Base.donotdelete` was not used: it prevents dead-code elimination but does not hide a
  value. Library errors are exceptions (`DomainError`, `AmosException`): `eval` catches per call
  (NaN, status 1, count and first message on stderr), so every Julia entry is a status entry and
  the sidecar is always written; the timed loops do not catch (`time` fails), as in the other
  harnesses. JIT: each arm package runs `BenchHarness.workload` at precompile time, so the eval and
  timed loops are compiled into its package image; `time` reports `compile_ns_priming` and
  `compile_ns_timed` (from `Base.cumulative_compile_timing`) and `gc_ns_timed`/`allocd_bytes_timed`.
  On the real arms both compile fields were 0 in the checks below; `--trace-compile` of an `eval`
  shows only the argument-parsing closure and the error printing compiling at run time, not the loops.
- **Environment.** Julia 1.12.7 (commit 6d172b025e4, LLVM 18.1.7; `bin/julia` SHA-256
  `582718c20c563d824b88a08e2a9d0afcf5015b3053f425697cecc79ec4e9ea36`), the juliaup installation
  `/root/.julia/juliaup/julia-1.12.7+0.x64.linux.gnu`. Depot `arms/_deps/julia-depot` (gitignored)
  plus the installation's own `share/julia` (stdlib caches), `JULIA_LOAD_PATH=@:@stdlib`; nothing is
  read from or written to `~/.julia`'s package depot. Each arm is a package with an exact compat pin
  and a committed `Manifest.toml` (every package by version and git tree hash; `BenchHarness` a path
  dependency); `build.sh` runs `Pkg.instantiate()`, writes build-info.json
  (`arms/julia-harness/scripts/write_info.jl`: versioninfo(), the binaries' SHA-256, flags, CPU,
  threads, every Manifest package with tree hash and licence file, the shared libraries the library
  loads with SHA-256, the sources' SHA-256, the campaign commit), precompiles with the run flags and
  checks `Base.isprecompiled`, and writes `bin/<arm>`, a shell wrapper (its comment lines carry the
  SHA-256 of build-info.json and of the package image, so run_eval's binary hash covers them). Flags:
  `--startup-file=no --history-file=no --color=no --threads=1,0 --gcthreads=1 -O2 --check-bounds=auto
  --compiled-modules=yes --pkgimages=yes`, `OPENBLAS_NUM_THREADS=1` (SpecialFunctions loads
  LinearAlgebra through LogExpFunctions). The default CPU target is the host (`znver3`): see decision 2.
- **Arms** (b6c9be4, 3921cd2):

  | Arm | Library, version | Pin | Licence | Provides (f64 only) |
  | --- | --- | --- | --- | --- |
  | `julia-specialfunctions` | SpecialFunctions.jl 2.9.2; AMOS in OpenSpecFun_jll 0.5.6+0; OpenLibm_jll 0.8.7+0 (stdlib) | tree `d1a08b3cb5d1470a2b6dc98ba644f1436d5a740f`; OpenSpecFun_jll tree `1346c9208249809840c91b26703912dff463d335`, `libopenspecfun.so` SHA-256 `12c3a3b62eb99ea6…`; `libopenlibm.so` `38395d1ab83bf1ef…` | MIT; AMOS public domain, Faddeeva MIT (OpenSpecFun LICENSE.md); OpenLibm BSD-style/MIT/ISC | j0 j1 y0 y1 i0 i1 i0e i1e k0 k1 k0e k1e kn yn exp1 expi expn si ci (19) |
  | `julia-bessels` | Bessels.jl 0.2.8 (pure Julia) | tree `4435559dc39793d53a9e3d278e185e920b4619ef` | MIT | j0 j1 y0 y1 i0 i1 i0e i1e k0 k1 k0e k1e kn yn (14) |
  | `julia-lambertw` | LambertW.jl 1.0.0 | tree `c6cd4fe119e21ebb1ca8adfaf32c989465c8d920` | MIT | lambertw0 lambertwm1 |
  | `scipy` | SciPy 1.16.3, numpy 2.5.5 (wheels), CPython 3.12.16; xsf `33768a09623689efdf7bcaf0afa167341dda0758` vendored | wheels `scipy-1.16.3-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` SHA-256 `72d1717fd3b5e6ec747327ce9bda32d5463f472c9dce9f54499e81fbd50245a1`, `numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` `704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507` (uv.lock, verified by `uv sync --frozen`) | BSD-3-Clause (the wheels bundle libgfortran/libquadmath, GPL-3.0 with the runtime exception, and OpenBLAS) | all but scaled_exp1 (25) |

  Mapping (each module's header and `arms/scipy/arm.py`): SpecialFunctions `besselj0/j1`,
  `bessely0/1` (OpenLibm), `besseli/besselix/besselk/besselkx(0|1, x)` (AMOS; the package has no
  order-0/1 functions), `besselk(n, x)` (AMOS at the real order `float(n)`, as SciPy's `kn`),
  `bessely(n, x)` (an integer order dispatches to OpenLibm `yn`), `expint(x)` (E1), `expinti(x)`
  (Ei), `expint(n, x)` (argument order (ν, z), as documented), `sinint`, `cosint` (documented and
  defined for x > 0 only). Not provided: `scaled_exp1` (`expintx(x)` is `e^x E1(x)`, without the
  factor x), shi, chi, spence, exprel, Lambert W. Bessels: the order-0/1 functions and the integer-
  order methods of `besselk(n, x)`, `bessely(n, x)`. LambertW: `lambertw(x, 0)`, `lambertw(x, -1)`
  (real methods, default `maxits = 1000`). SciPy: the public ufuncs (`kn`, `yn`, `expn` through the
  `ld->d` loop; `sici`/`shichi` with one output kept; `lambertw(x, k).real`, as in the xsf arm);
  `scaled_exp1` exists only as the private `scipy.special._ufuncs._scaled_exp1` and is not provided.
  No entry is `derived`. No Df64 arm: none of the three packages documents DoubleFloats' Double64
  (Bessels' extended-precision code is for BigFloat, LambertW and SpecialFunctions document Real,
  Complex and BigFloat).
- **SciPy arm.** Its own uv project `arms/scipy/pyproject.toml` + `uv.lock` (scipy==1.16.3,
  numpy==2.5.5, the oracle's numpy): adding scipy to the root project would add a package to the
  oracle's uv.lock (its versions unchanged, but its hash, which describes the oracle's environment,
  would change). `eval`: one ufunc call over the whole input (`out=`), errors ignored. Status: SciPy's
  documented mechanism is `scipy.special.errstate`/`seterr`; `raise` raises once per call without
  the element, so each input is evaluated again alone under `errstate(all="raise")` and has status
  1 when that raises; the one-element value is compared with the array value (0 mismatches on every
  file of the run). `time`: throughput only, one call of the public function over the array per pass
  (same priming, reps, `passes_per_rep`, `outputs_sha256` of the last pass; no accumulator, Python
  neither eliminates nor hoists a call); `--mode latency` is a usage error (a chain needs one ufunc
  call per element, which times Python's dispatch). `build.sh` checks that all 111 files of
  `subprojects/xsf/include` in the pinned sdist equal xsf 33768a0 (the v1.16.3 submodule commit from
  the GitHub tree API) and records SciPy's build configuration (gcc 10.2.1 for C, C++ and Fortran)
  and numpy's BLAS (scipy-openblas 0.3.34, irrelevant: no special function calls BLAS).
- **Contracts.** `julia-lambertw` 2 rules (the docstring's jldoctest: `lambertw(-1/MathConstants.e,
  0|-1) == -1.0`, at `-0x1.78b56362cef38p-2`; 0 mismatches in the run); `julia-specialfunctions`,
  `julia-bessels`, `scipy` none (domains in prose only; SciPy's stated real parts of Ci and Chi for
  x < 0 are the canonical convention).
- **Mapping check** (`docs/mapping-check-d.md`, 908a9b5): 172 cells, **0 unexplained**:
  `julia-specialfunctions` 60 ok + 1 explained (ci: `cosint` is documented for x > 0 and throws
  for x < 0, `src/sincosint.jl:105-106`; the four x > 0 points agree to 1.2e-15), `julia-bessels` 42
  ok, `julia-lambertw` 2 ok, `scipy` 63 ok + 4 explained (kn n = 100, 200, 500, 1000: values within
  2.6e-13 and bit-identical to the xsf arm at all 32 points, status 1 from SciPy's mapping of the
  floating-point exception flags, `xsf/numpy.h:35-48` at 33768a0). **Negative controls**
  (`tests/mapping-controls-julia`, `docs/mapping-controls-julia.md`): `expint(x, n)` for E_n(x)
  (swapped arguments), `expinti` for E1, `bessely(n + 1, x)`, `sinint` for Ci, Bessels `besselk0`
  for K0e and `besseli1` for I1e, `lambertw(x, 0)` for W-1: **35 of 35 cells are MAPPING** with
  `--no-notes`.
- **Tests.** `uv run --python 3.12 python -I -m pytest arms/julia-harness/tests arms/scipy/tests
  arms/cxx-harness/tests` under `ai-run build`: **34 passed** (Julia harness 11: info and list, eval
  order and layout, the order argument (missing and unexpected), the status sidecar from a thrown
  `DomainError`, the Df64 hi/lo layout and an odd word count, `outputs_sha256` equal to hashlib's
  SHA-256 of `eval`'s output in both modes for f64, order and Df64 entries with NaN and -inf inputs,
  `compile_ns_timed == 0`, the latency chain (mask 0 equals `eval`, mask 1 changes the outputs,
  both Df64 words, throughput ignores the mask), a usage error, an exception (NaN with status 1 in
  `eval`, `time` fails), the SHA-256 at block-boundary sizes up to 100,003 points, and the optimized
  IR of both pass functions containing the asm barriers; SciPy 13: list, eval equal to direct
  scipy.special calls bit for bit for 9 functions including the sici/shichi halves and lambertw's
  real part, the orders, per-element status, time hash equal to eval hash and latency refused; C++
  harness 10, unchanged). The root suite: 522 passed. On the real arms
  (`arms/cxx-harness/tests/time_vs_eval.py`, extended with `--modes` and `--drop-status`): Julia
  arms 210 cells equal bit for bit, 0 differ, 0 failed (4096 R points per entry and order, the
  72,198 inputs that throw left out, since a timed loop does not catch); SciPy 67 cells equal
  (throughput).
- **Eval run** `runs/2026-11-28-eval-d` (61aa3a3): `scripts/run_eval.py --jobs 6` in one
  `ai-run build --mem 6G --jobs 6`, every R and B file of what the four arms list: **344 files, 0
  failed, 0 skipped**, 1.44 GB raw output (not committed). A 1/64 sample first predicted under two
  minutes; the job took 58 s wall and `score.py` 78 s (costs, not measurements). Committed:
  `manifest.json` (campaign commit 908a9b5 clean), `score/score.json`, `tables.md`, `summary.md`.
  `scripts/max_table.py` gained `--arms` (columns) and `--best LABEL=ARM,...` (the smallest maximum
  among a group, with the arm's name; ties go to the first listed).

Maximum error over R and B and all orders (f64 in ulps, condition-aware max/κ in parentheses where
§5 defines it; – not provided). `specials` from eval-b, `xsf` and the best C/C++/Fortran arm (boost,
boost-nopromote, glibc, gsl, specfun, veberic-lambertw, voigt-li2, xsf, xsf-real) from eval-c, the
rest from eval-d. Points whose class differs from the oracle's (for example a NaN where the value is
finite) are not in these maxima; they are counted in `summary.md`.

| function | specials | xsf | scipy | julia-specialfunctions | julia-bessels | julia-lambertw | best C/C++ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 1.70e+16 (4.25) | 1.70e+16 (4.25) | 1.87e+23 (58.3) | 4.50e+14 (2.3) | 2.50e+16 (1.85) | – | 5.21e+12 (0.501) boost |
| j1 | 4.23e+15 (3.91) | 4.23e+15 (3.91) | 4.85e+21 (554) | 1.10e+15 (2.17) | 2.15e+17 (1.82) | – | 2.56e+13 (0.5) boost |
| y0 | 1.05e+16 (7.33) | 1.05e+16 (7.33) | 3.03e+21 (75.1) | 1.42e+15 (2.62) | 5.21e+16 (7.37) | – | 7.80e+12 (0.501) boost |
| y1 | 2.34e+16 (6.78) | 2.34e+16 (6.78) | 2.22e+21 (501) | 5.56e+15 (2.82) | 2.96e+17 (7.09) | – | 5.23e+12 (0.501) boost |
| i0 | 4.16 | 4.16 | 4.16 | 5.83 | 4.18 | – | 0.5 boost |
| i1 | 12.6 | 12.6 | 12.6 | 510 | 4.46 | – | 0.5 boost |
| i0e | 7.54 | 7.54 | 7.54 | 6.08 | 3.08 | – | 6.31 gsl |
| i1e | 9.01 | 9.01 | 9.01 | 510 | 2.89 | – | 7.02 specfun |
| k0 | 2.53e+12 | 2.53e+12 | 2.53e+12 | 467 | 3.93 | – | 0.501 boost |
| k1 | 5.76 | 5.76 | 5.76 | 424 | 3.8 | – | 0.5 boost |
| k0e | 2.53e+12 | 2.53e+12 | 2.53e+12 | 52.1 | 2.84 | – | 3.08 gsl |
| k1e | 4.63 | 4.63 | 4.63 | 16.1 | 3.53 | – | 2.66 gsl |
| kn | 2.53e+12 | 3.86e+03 | 3.86e+03 | 4.96e+03 | 2.69e+03 | – | 0.512 boost |
| yn | 9.93e+05 (24.1) | 9.93e+05 (24.1) | 1.01e+23 (1.04e+04) | 8.70e+05 (8.28) | 1.11e+14 (84.7) | – | 7.12e+03 (0.501) boost |
| exp1 | 10.6 | 10.6 | 10.6 | 34.4 | – | – | 0.616 boost |
| expi | 376 (5.03) | 376 (5.03) | 376 (5.03) | 472 (32.9) | – | – | 0.858 (0.508) boost |
| scaled_exp1 | 8.9 | 8.9 | – | – | – | – | 8.9 xsf |
| expn | 513 | 8.58e+09 | 8.58e+09 | 1.01e+04 | – | – | 0.595 boost |
| si | 3.24 | 3.24 | 3.24 | 4.62 | – | – | 2.07 gsl |
| ci | 5.16e+03 (5.91) | 5.16e+03 (5.91) | 5.16e+03 (5.91) | 1.84e+12 (1.84e+12) | – | – | 5.16e+03 (5.91) xsf |
| shi | 14.9 | 14.9 | 14.9 | – | – | – | 5.04 gsl |
| chi | 679 (1.89) | 679 (1.89) | 679 (1.89) | – | – | – | 191 (5.6) gsl |
| spence | 21.7 | 21.7 | 21.7 | – | – | – | 9.67 gsl |
| exprel | 1.49 | 1.49 | 1.49 | – | – | – | 1.49 xsf |
| lambertw0 | 1.86e+07 | 1.86e+07 | 4.21e+07 | – | – | 4.08e+10 | 1.86e+07 xsf |
| lambertwm1 | 9.31e+06 | 9.31e+06 | 4.50e+11 | – | – | 1.04e+08 | 9.31e+06 gsl |

Findings about the new arms (facts from this run; nothing in any library was changed):

1. **SpecialFunctions.jl.** J0, J1, Y0, Y1, Y_n are OpenLibm (fdlibm lineage): the same plain
   maxima as the Rust `libm` arm for j0, j1, yn (4.50e14, 1.10e15, 8.70e5 ulp), condition-aware at
   most 8.28. The AMOS functions throw instead of returning a limit: `AmosException(2)` (overflow)
   for I0/I1 beyond |x| ~ 713 and for K at tiny x, and `AmosException(4)` for every |x| > 2^30 in
   `besselix`, `besselk`, `besselkx`, where the values are finite or 0; those points are NaN with
   status 1 (for example 496,295 of the R points of i0e and 528,255 of k0e are class mismatches). I1
   and I1e underflow to 0 for tiny |x| (31,923 R points of i1 where the value is finite), and lose up
   to 510 ulp at |x| ~ 2^-862; K0 and K1 lose up to 467 and 424 ulp at x ~ 668 and 676. `expint(x)`
   returns NaN without an exception for x above about 4.5e61, where E1 underflows to +0 (409,610 R
   points; `expinti(-x)` the same, 204,873), and `expinti(x)` returns +Inf for x > 710 where Ei is
   finite up to x ~ 716 (`src/expint.jl:578`). Ci at the smallest subnormal is off by 1.84e12 ulp. E_n
   reaches 1.01e4 ulp (n = 200).
2. **Bessels.jl** is within 4.5 ulp for every I and K function over all points (k0 3.93 at
   subnormal x, where specials and xsf have 2.53e12), and kn at most 2.69e3 (n = 1000). Few class
   mismatches: K0, K1, K0e, K1e at x = ±0 (`besselk0(0)` throws, "x must be nonnegative"; the value
   is +inf), I1 underflowing to ±0 at tiny |x| (268 R points), Y1 and yn(1, .) returning -inf for x
   in about 3.5e-309..5.5e-309 (391 and 348 R points, the band of workstream B's finding 2 for
   specials), and kn overflowing to +inf near the overflow threshold (3 to 27 R points per order
   n >= 31). Its J and Y maxima on R (7.5e6 to 5.4e7 ulp) are near zeros: condition-aware at most
   7.37; Y_n reaches 1.11e14 ulp at n = 500 (84.7 condition-aware).
3. **LambertW.jl.** W0 stops after one Halley step for x above about 1.6e307:
   `lambertw(0x1.3a25a9bcf091ep+1022, 0)` = 702.042462497494 against 702.0471020043188 (4.08e10 ulp;
   the iteration reports convergence). W-1 next to the branch point: 1.04e8 ulp at
   next_up(next_up(RN(-1/e))) (-1.0000000000000007 against -1.0000000231518922).
4. **SciPy 1.16.3** equals the `xsf` arm bit for bit wherever the code path is the same, and is worse
   wherever xsf changed after 33768a0 (below): j0 j1 y0 y1 yn lose all digits at large x (j0 1.87e23
   ulp at x = 0x1.a961bbf434534p+1015), W-1 reaches 4.50e11 ulp near the branch point, I0/I1/Ei
   overflow prematurely, E_n returns 0 where the value is subnormal. Status: SciPy also reports the
   floating-point exception flags of a loop (overflow, underflow, invalid, divide), so its status
   counts (for example 539,591 of the j0 R points) are not comparable with the xsf arm's; at 33768a0
   the overflow and underflow labels of that mapping are swapped (`xsf/numpy.h:39-45`, fixed in
   xsf 1a98056, #475).

**SciPy against xsf** (`docs/scipy-vs-xsf.md`, generated by `scripts/scipy_vs_xsf.py`, 4f6d1bd).
SciPy 1.16.3 vendors xsf **33768a0** (xsf 0.1.3, 2025-10-10), not the xsf arm's 31177fd
(2026-11-21), which is 336 commits later; the comparison is therefore between two commits. On R,
58,534,981 of 70,254,592 points (83.32 %) are bit-identical. 100 % bit-identical on R: i0e i1e k0 k1
k0e k1e kn (all orders, AMOS) exp1 si ci shi chi spence exprel (on B every one of these is 100 % the
same value; the bit differences are NaN payloads). Since the code paths are unchanged there, gcc 10.2.1
(the wheel) and g++ 11.4 -O2 (the arm) produce the same results. The differences, each explained by
xsf commits on the function's own headers (listed in the report):

- j0, y0 (51.4 %, 51.3 % identical on R), j1 (18.6 %), y1 (51.3 %), yn (51.4 %): xsf 839af78
  "Fix j0 for large arguments (#131)", 139b7e8 (#140, y0), a2162b3 (#143, j1), 46cecef (#231, y1)
  replace `cos(x - pi/4)` by an expansion in `cos(x)`, `sin(x)` for x >= 10 (`cephes/j0.h:189-195`, `:234-240` at
  31177fd), and 3e98753 (#162), 2eaad73 (#152) change tiny x. The xsf arm is closer to the oracle at
  508,616 of the 509,245 differing j0 points (SciPy at 629).
- i0, i1 (4 R points each), expi (5): premature overflow fixed in 1254d0e (#240) and
  08e785e (#581); SciPy returns +inf where the value is below 2^1024.
- expn (427 R points over the 15 orders, 45 B): 57f3866 (#536) returns subnormal results for
  x > MAXLOG; SciPy returns 0 or a less accurate subnormal (up to 1.6e12 ulp), the xsf arm <= 0.5 ulp
  at those points.
- lambertw0 (34.6 %), lambertwm1 (4.0 %): at 31177fd the complex `lambertw` shortcuts to the new real
  minimax method (Fukushima) for real z in the real domain (f5a4b15, #119; checked: the complex
  function's body is otherwise the same apart from the `std` to `cxx` rename and 3cd4366's
  `cevalpoly` to `evalpoly`); SciPy 1.16.3 runs the Halley iteration with `tol = 1e-8`. Neither wins
  everywhere (W0: SciPy closer at 351,976, xsf at 333,303 differing R points), but the maxima are
  4.21e7/4.50e11 (SciPy) against 1.86e7/9.31e6 (xsf).

So the xsf arm (and specials, ported from 31177fd) is the newer xsf, and the `scipy` arm is what a
SciPy 1.16.3 user gets.

Decisions and open points (for the user):

1. *Real-order calls for integer orders.* SpecialFunctions has no integer-order K: `kn` is
   `besselk(n, x)`, AMOS at the real order `float(n)` (as SciPy's own `kn`, which the xsf arm follows),
   and `i0`..`k1e` are `besseli/besselix/besselk/besselkx(0|1, x)` because the package has no
   dedicated order-0/1 functions. Workstream B's rule (decision 5) left out `scirs2_special::kv(n as
   f64, x)` for `kn`; here the instructions named `besselk` at integer n. If B's rule is to hold
   everywhere, `kn` (and arguably the order-0/1 entries) of `julia-specialfunctions` should be marked
   not provided; `bessely(n, x)` dispatches to an integer-order `yn` and is unaffected.
2. *Julia's default compilation targets the host CPU.* Protocol §6 says "Julia uses its default
   compilation"; the default JIT and package-image target is `native` (`znver3` here), so `muladd`
   and `evalpoly` in Bessels.jl, LambertW.jl and the pure-Julia parts of SpecialFunctions may compile
   to FMA, while the Rust and C/C++ arms are built for generic x86-64 (OpenLibm and AMOS are prebuilt
   binaries and are unaffected). The accuracy of those Julia arms is therefore that of this CPU; a
   run with `-C x86-64` would be a second table. Recorded in each build-info (`julia.cpu_name`).
3. *Status of the Julia arms* is "the call threw": DomainError, AmosException for AMOS ierr 1, 2, 4,
   5. SpecialFunctions accepts AMOS ierr 3 (half the digits lost) silently, and `expint` returns NaN
   without throwing, so status 0 does not mean an accurate value. The SciPy status includes the
   floating-point flags (finding 4). The status columns are comparable across neither.
4. *SciPy's status per element* re-evaluates every input alone under `errstate(all="raise")`
   (about 1 µs of Python per point; the whole run took 58 s). The values written are always the
   array call's.
5. *SciPy `time`* times the public function, so it includes Python's call and ufunc dispatch once
   per 4096 values, and `lambertw` (a Python wrapper without `out=`) allocates its complex result
   every pass. No latency mode.
6. *Which xsf is "SciPy"*: the `scipy` column is xsf 33768a0 compiled by SciPy's build. If the
   campaign wants an xsf column at the SciPy commit built with the campaign's flags, that would be a
   further arm (`xsf` at 33768a0); the bit-identical functions above suggest it would equal `scipy`.
7. *Bessels' `besseli0x`/`besseli1x`* are documented as `I(x) e^{-x}` but scale by `exp(-abs(x))`
   (`src/besseli.jl:79-90`), the canonical `e^{-|x|} I(x)`; the arm provides them as i0e/i1e (the
   mapping check agrees at x < 0). Arb's scaled I was left out in workstream C for a documented
   `e^{-z} I(z)` whose values do differ for x < 0.
8. *SciPy's `scaled_exp1`* exists only as the private `_ufuncs._scaled_exp1`, so it is not provided
   (the xsf arm calls `xsf::scaled_exp1` directly).
9. *The Julia executable* is a shell wrapper (`bin/<arm>`); its SHA-256 in the run manifest covers
   build-info.json and the package image through comment lines, and the package image embeds
   build-info.json (`info`). Each `eval` process starts Julia (about 0.2 s here), which is why the
   per-file cost does not matter at this run's size.
10. *The General registry* in the depot is whatever Pkg fetched on 2026-11-28; it only resolves
    package locations, since every package is fixed by its Manifest tree hash.

## 2026-11-29: workstream E, the fixed `specials` (pin c4f6c2e), switch points v2, and set W

### Pre-run note: the definition of set W (written before the first W generation whose data is kept)

Protocol §4 says only "for each arm, the 100 worst points of R ∪ B seed a deterministic local
search over ±2^k ulp, k = 0..20; the search is part of the run and its budget is recorded". The
reading used, implemented in `inputs/gen_w.py` (tested in `tests/test_gen_w.py`):

- *Cells and seeds.* One cell per (arm, function, order, type) with an `eval` output on R or B.
  Its seeds are the 100 points of R ∪ B with the largest error of §5's main column (f64: ulps;
  Df64: units of 2^-106 over `|y| >= 2^-969`), among the points the scorer counts (oracle resolved
  and finite, arm finite). Class mismatches are not seeds. Ties: R before B, then the lower index.
- *Neighbourhood.* For each seed, 42 candidates, `s · 2^k` steps with `s = ±1`, `k = 0..20`. f64:
  steps of the IEEE ordinal (as `nextafter`, across binades and zero; non-finite results dropped).
  Df64: `x + s · 2^k · u` with `x = hi + lo` exact and `u = ulp(hi) · 2^-53`, the unit of the
  106-bit significand, rounded to the nearest normalized double-double; so the Df64 search moves
  the input by at most 2^-85 relative, in the low word.
- *One round.* Every seed's neighbourhood is evaluated once; there is no re-centring on a worse
  neighbour (a second round would need the oracle and every arm inside the loop).
- *Budget.* At most 100 · 42 = 4,200 candidates per cell. W is one file per (function, order,
  type): the union over the arms' cells in a fixed order (arms by name, seeds by rank, `k`, `s`),
  without duplicates and without points already in R or B. Every arm that provides the function
  is evaluated on the whole file. Same oracle rules as R and B (Ziv to 8192 bits, MPFR check).
- *Cost rule.* Estimated first (from a generation whose data was deleted: 2,441,106 points over 136
  files; at the R/B per-point oracle cost of each stem, about 550 CPU-s). If oracle plus eval
  were to exceed about 2 h wall, the budget would shrink in this order: seeds per cell 100 → 50 →
  25, then `k = 0..10`; an arm/file whose eval alone is infeasible is skipped with the reason, as
  in R (mpfr106 `yn` n = 500, 1000).

### What was done (commits f10a083..HEAD; no timing was run, and no number below is a speed)

- **Re-pin** (f10a083). `scripts/pin.sh` on the integration worktree wrote
  `c4f6c2eaebe7a7994abdea4503d0037671b475e5` (`specials-integration`, clean) to
  `pins/tenferro-sci-rs.rev`. Between 8560122 and c4f6c2e: 4f5b3ef, 8734b86, 8e29a44, 9f18bbc,
  4f70511 (#12) and c5ae6c0, 1a634cc, 918187d (#10) plus merges; the specials sources changed in
  generic/{bessel,expint,mod,reduce (new),spence}.rs, lib.rs and xsf/{j1,k0,k1,kn,lambertw}.rs.
  `arms/specials/src-pin` was fetched from the local tenferro-sci-rs and checked out detached at
  the new pin; the arm was rebuilt (`build.sh`; the pin's Cargo.lock has the same xprec 0.2.3,
  few_special_functions 0.2.1, num-traits 0.2.19). The 8560122 binaries and their build-info are
  kept in `arms/_deps/specials-8560122/` (gitignored), and `run_eval.py --bin-dir` can run them:
  run on today's unchanged B files they reproduce eval-b's output SHA-256 on all 58. The run
  manifests of eval-b, c and d (pin 8560122) are untouched; the B inputs and B oracle records of
  version 1 are archived in `inputs/data/v1-d072559/` and `oracle/data/v1-d072559/` (with the
  version-1 manifests, gitignored).
- **Contract** (`arms/specials/contract.yaml`). The same 18 rules, with the lib.rs lines of c4f6c2e.
  The new documentation agrees with the binary at `W(RN(-1/e)) = -1` for f64 W0 (the one contract
  mismatch of eval-b is gone) and gives Df64 `spence(+inf) = -inf`, the mathematical limit, so no
  rule; the f64 rule (NaN) stays.
- **Switch points v2** (aeef855). All 170 entries re-located by a line-level diff of each file
  between the pins (every old line was in an unchanged block, so no entry's code changed): 110
  moved, 60 unchanged, none removed. Moves: generic/bessel.rs -77 (29 entries, the Payne-Hanek code
  moved to reduce.rs), generic/expint.rs +2/+6/+7 (32), xsf/lambertw.rs +35/+41 (31), xsf/j1.rs +6/
  +10 (9), xsf/k0.rs +18 (3), xsf/k1.rs +5 (3), xsf/kn.rs +12 (1), generic/spence.rs +4 (2). 59
  added:
  - f64: `(1.0 / x).is_infinite()` in y1 (j1.rs:143; y1, yn; derived value 2^-1024, the largest x
    with RN(1/x) = +inf); `h + h == x` in `ln_half` (k0.rs:78; k0 k0e k1 k1e kn; 2^-1021);
    `d < limit` in `branch_sqrt` (lambertw.rs:56; Z0 + 2^-8 for W0, Z0 + 2^-9 for W-1) and
    `z == Z0` (lambertw.rs:800); the four overflow tests of xsf's kn series that now run the
    recurrence (kn.rs:96 for n = 2, 3; kn.rs:103 for n = 5, 10, 20, 31: the first that fires,
    located by bisection with the tests in binary64); the 2^-512 rescaling `!next.is_finite()` in
    kn_recurrence (kn.rs:168, every order n >= 2, where exp(x) K_n(x) crosses 2^1024 - 2^970, by
    Arb bisection).
  - Df64: `ln_half`'s `x.approx_f64() < 2^-1021` (bessel.rs:89; y0 y1 yn k0 k0e k1 k1e kn);
    `div_tiny`'s `< 2^-1000` (mod.rs:105; y1 yn k1 k1e kn, expn n = 0); `xf < 1.0` for E_0
    (expint.rs:219); `x.approx_f64() <= K_UNDERFLOW` with `e == 0` in kn (bessel.rs:593; n >= 1);
    the rescaling `!next.is_finite()` in kn (bessel.rs:577, every n >= 2, the same Arb values).

  Reading of the inclusion rules (header of the YAML): an overflow guard that returns a special
  value or stops stays out, as in version 1, but one that selects another formula or a scaling is
  a switch point (the kn series tests and the rescaling). Still out: kn's guards on the result's
  estimated exponent (`> 1026.0`, `< -1080.0`; B's result thresholds cover them), the second
  `!next.is_finite()` (returns +inf), `x.is_infinite()` in spence, the zero tests in reduce.rs, and
  div_tiny inside jy_series for y0 (its value is discarded). The derived values are computed by
  `inputs/derive_switch_points.py`; `tests/test_switch_points.py` checks every entry against
  `git show c4f6c2e:<file>` and recomputes the binary64 ones. For the f64 orders n <= 31 the
  rescaling point equals the series test (n = 3, 10) or lies above it (n = 5, 20 by 1 and 2 ulps,
  n = 31 by 477,699 ulps, 8e-11 relative), where the series still runs, so in f64 it is reached
  only below the test; n = 2 is the exception (rescaling at 1.0548e-154, series test at 2^-511:
  the window where K_2 is now finite).
- **Inputs** (88289aa). `gen_inputs.py` with the same seed: **all 136 R files byte-identical**
  to `inputs/manifest.json` of d072559 (SHA-256 compared file by file with
  `scripts/compare_inputs.py`; R does not read the switch points or the pin). B: 78 of 136 `.bin`
  files changed (y0, y1, k0, k1, k0e, k1e, kn all 15 orders, yn all 15 orders, expn n = 0,
  lambertw0, lambertwm1; f64 and Df64 each), 808 points added, every old point kept (each changed
  file is a superset of its version-1 file); 58 unchanged. 134 tag files changed (the line numbers
  in the tags), 2 unchanged.
- **Oracle on the changed B files** (78d693d). `oracle.py --merge` computes only the files whose
  input SHA-256 differs from the one their record was made from (for the version-1 manifest,
  which has no per-file input hash, the archived d072559 inputs manifest, checked against the
  oracle manifest's `inputs_manifest_sha256`) and whose `.npy` still has its SHA-256; the merged
  manifest lists `input_sha256` and `reused` per file. 78 computed (27,002 points, 0 unresolved,
  23,770 MPFR comparisons, 0 disagreements), 194 reused. The 26,194 old points of the changed
  files got records identical in every field to the archived ones.
- **Eval** `runs/2026-11-29-eval-e`. `manifest.json` (campaign 76439f4, pin c4f6c2e): `specials`
  on all R and B (272 files) and every other arm on the 78 changed B files (564 files); 0 failed;
  boost-cpp_double_double B lambertwm1 skipped again (the non-returning input of eval-c is still in
  the file). `reused.json` (`scripts/link_reused.py`): 1,100 outputs of eval-b (184), eval-c (686)
  and eval-d (230) linked, each because the arm's binary, the input file and the output file have
  the SHA-256 the source run recorded; 15 unavailable (the files eval-c skipped or that failed).
  `manifest-8560122-B.json`: the archived 8560122 `specials` on all 136 current B files, the
  "before" side on the same B (`eval-8560122/`). `manifest-W.json`: every arm on W (below).
  `index.json` (`scripts/run_index.py`) lists the manifests, both pins and the reuse record.
- **Before and after** (`docs/specials-before-after.md`, `scripts/specials_before_after.py`):
  per function and type, max error, class and contract mismatches at 8560122 and c4f6c2e on the
  same R and B; bit identity of specials f64 with xsf on R.
- **Set W** (`inputs/gen_w.py`, a13f722; definition in the pre-run note above, written and committed
  in 83fe614 before this generation; one earlier trial generation for the cost estimate was
  deleted). Seeds from the R and B outputs of `runs/2026-11-29-eval-e/eval` (all 24 arms, current
  and linked): 976 cells, 4,016,292 candidates, **2,441,106 points** in 136 files (4,195 to 36,163
  per file) after removing duplicates and R/B points; the generation is deterministic (the trial
  produced the same count). `inputs/data/W/seeds.json` lists every seed. Cost: oracle 108 s wall
  (6 workers, 643 CPU-s: 504 Arb, 139 MPFR), **0 unresolved, 759,373 MPFR comparisons, 0
  disagreements** (e15d8f0); eval of every providing arm on all W files, 974 files, 0 failed,
  2,408 s wall (`manifest-W.json`), almost all of it mpfr106 `yn` n = 200 (16,632 points); skipped
  mpfr106 `yn` n = 500 and 1000 (infeasible, as on R). Total about 42 min, under the 2 h rule, so
  the budget was not shrunk. Scored together with R and B: `runs/2026-11-29-eval-e/score/`
  (`score.json`, `tables.md`, `summary.md`).
- **Tests** (`uv run --python 3.12 python -I -m pytest`): **650 passed** (522 before; +118 for the
  59 new switch entries, +1 recomputing the binary64 derived points, +9 in `tests/test_gen_w.py`:
  the f64 neighbourhood (steps, binade and zero crossing, the finite-range edge), the Df64 unit
  `ulp(hi) 2^-53` with exact steps, seed choice and ties, the class exclusion, deduplication across
  arms and against R/B, determinism). Mutations of `gen_w.py`, each failing: `k = 0..19` (5
  failures), no deduplication against R/B (1), ties to the later index (1), the Df64 unit 2^-106
  instead of 2^-105 at hi = 1 (2).

Maximum error over R ∪ B ∪ W and all orders, every arm from `runs/2026-11-29-eval-e/score/score.json`
(`scripts/max_table.py --mark-missing`; f64 in ulps with the condition-aware max/κ in parentheses where
§5 defines it; – not provided; † a file of that function was skipped or failed, so the maximum is over
fewer files):

| function | specials | xsf | xsf-real | boost | boost-nopromote | glibc | gsl | specfun | voigt-li2 | veberic-lambertw | libm | puruspe | lambert_w | scirs2-special | russell_lab | julia-specialfunctions | julia-bessels | julia-lambertw | scipy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 1.70e+16 (4.25) | 1.70e+16 (4.25) | – | 5.21e+12 (0.501) | 1.64e+16 (17.8) | 4.50e+14 (2.3) | 4.56e+15 (3.95) | 1.08e+17 (5.94) | – | – | 4.50e+14 (2.3) | 1.87e+23 (58.3) | – | 1.83e+29 (6.31e+11) | 4.50e+14 (2.3) | 4.50e+14 (2.3) | 2.50e+16 (1.85) | – | 1.87e+23 (58.3) |
| j1 | 4.23e+15 (3.91) | 4.23e+15 (3.91) | – | 2.56e+13 (0.5) | 6.97e+16 (26.7) | 4.46e+14 (2.54) | 3.34e+16 (2.37) | 8.55e+16 (3.53) | – | – | 1.10e+15 (2.17) | 4.85e+21 (554) | – | 2.50e+29 (2.98e+12) | 1.80e+16 (1.80e+16) | 1.10e+15 (2.17) | 2.15e+17 (1.82) | – | 4.85e+21 (554) |
| y0 | 1.05e+16 (7.33) | 1.05e+16 (7.33) | – | 7.80e+12 (0.501) | 1.21e+16 (3.22e+12) | 5.92e+15 (4.08) | 2.17e+16 (6.1) | 9.27e+15 (5.75) | – | – | 1.42e+15 (3.71) | 3.03e+21 (75.1) | – | 2.16e+31 (5.13e+17) | 1.00e+15 (2.82) | 1.42e+15 (2.62) | 5.21e+16 (7.37) | – | 3.03e+21 (75.1) |
| y1 | 2.34e+16 (6.78) | 2.34e+16 (6.78) | – | 5.23e+12 (0.501) | 9.76e+15 (6) | 5.56e+15 (2.82) | 4.47e+15 (3.97) | 3.09e+16 (3.85e+13) | – | – | 5.56e+15 (2.82) | 2.22e+21 (501) | – | 7.98e+33 (2.58e+18) | 5.56e+15 (2.82) | 5.56e+15 (2.82) | 2.96e+17 (7.09) | – | 2.22e+21 (501) |
| i0 | 4.16 | 4.16 | – | 0.501 | 4.14 | – | 6.48 | 3.85e+13 | – | – | – | 8.48 | – | 4.25e+09 | 8.43 | 8.93 | 5.67 | – | 4.16 |
| i1 | 14.4 | 14.4 | – | 0.501 | 4.6 | – | 6.49 | 3.85e+13 | – | – | – | 9.01e+15 | – | 4.82e+09 | 9.25 | 511 | 5.45 | – | 14.4 |
| i0e | 7.61 | 7.61 | – | – | – | – | 6.34 | 8.63 | – | – | – | – | – | 3.76e+09 | – | 7.65 | 3.66 | – | 7.61 |
| i1e | 9.15 | 9.15 | – | – | – | – | 2.68e+08 | 7.39 | – | – | – | – | – | 4.34e+09 | – | 512 | 3.31 | – | 9.15 |
| k0 | 12.6 | 2.53e+12 | – | 0.501 | 3 | – | 4.08 | 5.88 | – | – | – | 12.6 | – | 2.53e+12 | 12.6 | 506 | 4.29 | – | 2.53e+12 |
| k1 | 6.83 | 6.83 | – | 0.501 | 3.34 | – | 4.69 | 2.69e+16 | – | – | – | 16.4 | – | 4.05e+15 | 16.4 | 508 | 4.25 | – | 6.83 |
| k0e | 12.8 | 2.53e+12 | – | – | – | – | 3.22 | 7.1 | – | – | – | – | – | 2.53e+12 | – | 62.1 | 3.11 | – | 2.53e+12 |
| k1e | 5.16 | 5.16 | – | – | – | – | 2.93 | 2.69e+16 | – | – | – | – | – | 3.07e+15 | – | 19.1 | 3.63 | – | 5.16 |
| kn | 588 | 4.75e+03 | 2.53e+12 | 0.583 | 7.56e+15 | – | 9.01e+15 | – | – | – | – | 7.56e+15 | – | – | 7.56e+15 | 6.67e+03 | 3.00e+03 | – | 4.75e+03 |
| yn | 9.93e+05 (24.1) | 9.93e+05 (24.1) | – | 7.12e+03 (0.501) | 3.22e+12 (3.22e+12) | 8.70e+05 (8.28) | 2.03e+16 (4.50e+15) | – | – | – | 8.70e+05 (8.28) | 1.01e+23 (1.04e+04) | – | 1.01e+23 (1.45e+20) | 8.70e+05 (8.28) | 8.70e+05 (8.28) | 7.00e+15 (84.7) | – | 1.01e+23 (1.04e+04) |
| exp1 | 14.2 | 14.2 | – | 0.628 | 5.86 | – | 5.94 | 7.43 | – | – | – | – | – | 5.35e+15 | – | 42.2 | – | – | 14.2 |
| expi | 1.19e+03 (5.33) | 1.19e+03 (5.33) | – | 0.916 (0.508) | 9.77e+11 (9.77e+11) | – | 567 (8.36) | 3.85e+13 (9.77e+11) | – | – | – | – | – | – | – | 473 (34.1) | – | – | 1.19e+03 (5.33) |
| scaled_exp1 | 10.9 | 10.9 | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – |
| expn | 513 | 8.58e+09 | – | 0.614 | 223 | – | 1.34e+03 | – | – | – | – | – | – | 5.76e+301 | – | 1.01e+04 | – | – | 8.58e+09 |
| si | 3.28 | 3.28 | – | – | – | – | 2.17 | – | – | – | – | – | – | 4.50e+15 | – | 5.75 | – | – | 3.28 |
| ci | 1.71e+04 (10.2) | 1.71e+04 (10.2) | – | – | – | – | inf (inf) | – | – | – | – | – | – | inf (inf) | – | 1.84e+12 (1.84e+12) | – | – | 1.71e+04 (10.2) |
| shi | 17.5 | 17.5 | – | – | – | – | 6.25 | – | – | – | – | – | – | 5.45e+19 | – | – | – | – | 17.5 |
| chi | 1.17e+03 (1.89) | 1.17e+03 (1.89) | – | – | – | – | 1.61e+03 (6.53) | – | – | – | – | – | – | 3.49e+20 (6.93e+19) | – | – | – | – | 1.17e+03 (1.89) |
| spence | 21.8 | 21.8 | – | – | – | – | 9.67 | – | 16.5 | – | – | – | – | 2.28e+16 | – | – | – | – | 21.8 |
| exprel | 1.49 | 1.49 | – | – | – | – | 248 | – | – | – | – | – | – | 1.49 | – | – | – | – | 1.49 |
| lambertw0 | 23.3 | 1.86e+07 | 1.86e+07 | 5.20e+07 | 5.20e+07 | – | 4.50e+15 | – | – | 5.20e+07 | – | – | 9.1 | 2.00e+292 | – | – | – | 4.08e+10 | 4.21e+07 |
| lambertwm1 | 6.66 | 9.31e+06 | 9.31e+06 | 2.60e+07 | 2.60e+07 | – | 9.31e+06 | – | – | 2.60e+07 | – | – | 6.66 | – | – | – | – | 1.04e+08 | 4.50e+11 |

Df64 (units of 2^-106):

| function | specials | arb106 | boost-cpp_double_double | boost-float128 | libquadmath | mpfr106 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 5.90e+34 | 3.15e+35 | 6.85e+37 | 1.13e+33 | 1.12e+33 | 0.998 |
| j1 | 4.13e+33 | 1.13e+36 | 5.39e+37 | 2.95e+33 | 2.95e+33 | 1 |
| y0 | 1.31e+34 | 1.19e+52 | 5.05e+37 | 9.27e+31 | 9.26e+31 | 0.999 |
| y1 | 4.20e+33 | 4.04e+53 | 3.15e+37 | 1.67e+33 | 5.68e+32 | 1 |
| i0 | 50.2 | 77.1 | 1.31e+03 | 0.512 | – | – |
| i1 | 50.5 | 76.9 | 1.34e+03 | 1 | – | – |
| i0e | 49.3 | – | – | – | – | – |
| i1e | 49.8 | – | – | – | – | – |
| k0 | 24.4 | 1.80e+47 | 1.30e+03 | 0.961 | – | – |
| k1 | 24.2 | 2.31e+14 | 1.29e+03 | 0.993 | – | – |
| k0e | 20.7 | 1.17e+47 | – | – | – | – |
| k1e | 27.2 | 3.79e+14 | – | – | – | – |
| kn | 6.20e+06 | 2.38e+47 | 8.11e+31 | 2.35 | – | – |
| yn | 1.17e+07 | 3.65e+156 | 6.50e+38 | 6.10e+04 | 6.57e+03 | 1 † |
| exp1 | 359 | 1.53e+15 | 1.28e+03 | 0.991 | – | 0.999 |
| expi | 1.70e+03 | 150 | 3.32e+14 | 0.991 | – | 0.999 |
| scaled_exp1 | 392 | – | – | – | – | – |
| expn | 368 | 1.57e+15 | 1.31e+03 † | 7.48 | – | – |
| si | 14.9 | 2 | – | – | – | – |
| ci | 2.44e+05 | 1.59e+03 | – | – | – | – |
| shi | 46.8 | 17.7 | – | – | – | – |
| chi | 1.63e+03 | 19.2 | – | – | – | – |
| spence | 8.69 | 8.49 | – | – | – | 0.999 |
| exprel | 4.94 | – | – | – | – | – |
| lambertw0 | 7.44 | 43.2 | 3.79e+16 | 5.83e+13 | – | – |
| lambertwm1 | 4.73 | 45.1 | 7.18e+16 † | 4.36e+13 | – | – |

Findings about `specials` at c4f6c2e (facts from these runs):

1. **The fixed defects are gone on R and B** (`docs/specials-before-after.md`, same inputs on both
   sides): K0, K0e, kn(0, .) at subnormal x 2.53e12 → 11.7 / 10.2 / 8.6 ulp f64 and 3.1e28 → 16.8 /
   14.1 / 14.9 units Df64; every class mismatch of workstream B's findings 2 and 3 is gone (K1, K1e,
   kn(1) at 2^-1074, f64 Y1 and yn(1) in 3.5e-309..5.6e-309, Df64 Y0/Y1/yn at tiny x, Df64 E_0
   below 5.6e-309 (25,045 R points), kn +inf/+0 at n = 200, 500, 1000); Df64 Si, Ci no longer panic
   (457,961 / 457,285 R points) and their R maxima are 14.4 and 2.4e5 units (from 2.5e6 and 9.7e34);
   f64 W0/W-1 next to the branch point 1.86e7 / 9.31e6 → 20.6 / 6.66 ulp on R (the maxima are now
   elsewhere: W0 at the series switch |z| = 0.055); within z - Z0 < 2^-8 (2^-9) the f64 maxima over R,
   B and W are 3.45 and 2.07 ulp (documented: within 4). The contract mismatch at RN(-1/e) is gone;
   0 contract mismatches on R, B and W. Df64 spence(+inf) is -inf.
2. **Bit identity with xsf on R** stays 100 % for every function outside the fixed ranges, and every
   point that newly differs lies in them (0 outside): y1 99.9627 % (391 points, x in
   [3.54e-309, 5.55e-309]), yn 99.9978 % (348, the same band, n = 1), k0 98.8636 % and k0e
   98.8525 % (11,916 / 12,032, x < 2^-1021), k1 and k1e 99.968 % / 99.972 % (338 / 289, x = 2^-1074),
   W0 56.19 % and W-1 14.28 % (459,360 / 898,803, z - Z0 below 2^-8 / 2^-9: half of W0's R and all of
   W-1's lie there), kn against AMOS 98.2303 → 98.2302 % (291 newly different at n = 2, 200, 500,
   1000 in the series-fallback and rescaling windows, 262 newly identical) and against cephes `kn`
   76.90 → 76.81 % (12,911, the same windows and x < 2^-1021). expn stays 99.9995 %.
3. **kn is above its documented accuracy at high orders.** Df64 over R ∪ B ∪ W: 275 units of 2^-106 at
   n = 100 and 527 at n = 200 (documented 3e-30 = 243), 1,110 at n = 500 (1.5e-32 n = 608) and 1,680
   at n = 1000 (1,217); lib.rs also states 8.3e-30 (673 units) at n = 1000. f64: 107 ulp at n = 100 and
   588 at n = 1000, where lib.rs states 73 and 559 (and "up to 0.75 ulp per order": 75 and 750). The
   points newly finite after the rescaling fix are part of it (R n = 1000: 364 → 552 ulp, 891 → 1,470
   units).
4. **New Df64 defect next to the subnormal range.** Df64 K0, kn(0, .), Y0 and yn(0, .) at the B point
   (2^-1000, ∓2^-1074) (a normalized pair, from the div_tiny switch's low-word neighbours) are off by
   6.2e6 units of 2^-106 (7.6e-26 relative; documented 1e-30 for K0, 2e-29 for Y0). A probe with the
   arm binary on single inputs (not part of any set) shows the pattern: it happens when the low word
   is an odd multiple of 2^-1074 and hi is at or above 2^-1021, where `ln_half` takes `ln(x * 0.5)`
   and the half of the low word is inexact: K0 and Y0 at (2^-1021, 2^-1074) 1.27e13 units, (2^-1015,
   2^-1074) 2.0e11, (2^-1000, 2^-1074) 6.2e6, (2^-990, 2^-1074) 6.1e3, below 6 units from 2^-980 up
   and with even low words; K1 is unaffected (its 1/x term dominates). The version-2 switch point at
   2^-1021 is the one `ln_half` tests, but its low-word pairs (2^-1021, ±2^-1074) are not both
   normalized, so B has neither.
5. **In W** the plain ulp maxima grow next to zeros, as expected: f64 Ei 376 → 1,190, Ci 5,160 →
   17,100, Chi 679 → 1,170, yn up to 4.5e5 (n = 2, 51), while the condition-aware maxima stay small
   (Ei 5.33, Ci 10.2 (5.91 on R ∪ B), Chi 1.59, yn at most 5.77 at n = 3); specials is bit-identical
   to xsf on these W files (Ei, Ci, Chi, yn n = 2, 51, 200 checked). Elsewhere W raises the maxima by a few ulps or units at most (i1 12.6 → 14.4, k0 11.7 →
   12.6, k0e 10.2 → 12.8, exp1 10.6 → 14.2; Df64 exp1 243 → 359, k1e 21 → 27, kn n = 5 15 → 25).
   Class mismatches in W: f64 yn returns -inf where Y_n is finite (n = 50, 51, 100, 200: 4, 6, 58,
   352 points; at n = 200 for x up to 4.195 where |Y_200| is only 5.8e307, a factor 3 below the
   overflow; xsf gives -inf at all of them, so it is inherited, as the 17 R points), and Df64 yn
   n = 500, 1000 returns -inf within 1.7e-13 and 3.4e-13 relative below the largest finite value (126
   points each).
6. **W probes little in Df64.** The Df64 neighbourhood moves the input by at most 2^-85 relative,
   so it stays in the low word, and it collapses where the low word is subnormal (every candidate
   rounds back to the seed): it could not find point 4.

Other arms, for the record: W finds nothing new about the other arms' maxima beyond their R ∪ B
values except where noted in the table (for example boost-cpp_double_double W-1 3.86e9 → 7.18e16
units, gsl yn 9.0e15 → 2.0e16 ulp, julia-bessels kn 2.69e3 → 3.0e3).

Decisions and open points (for the user):

1. *The inclusion rule for switch points* was read anew for version 2: an overflow guard that
   selects another formula or a scaling counts (kn's series tests and its 2^-512 rescaling), one
   that only returns a special value does not. The rescaling points are located in exact arithmetic
   (Arb), not in the computed recurrence; the B neighbours are ±1 ulp of that location.
2. *Set W as defined* (pre-run note): one round, no re-centring; Df64 steps of the 106-bit unit,
   which cannot leave the low word (finding 6). A Df64 neighbourhood on the hi word as well, or a
   second round, would need a decision (the protocol says only "±2^k ulp").
3. *R's Df64 low words are 0 below 2^-968.* `gen_inputs.r_df64` scales a 53-bit integer by
   `ldexp(ulp(hi), -54)`, which underflows to 0 when ulp(hi) 2^-54 is below the subnormal range: all
   3,520,683 Df64 R points with |hi| < 2^-968 (over the 68 Df64 files) have lo = 0, and the smallest
   |hi| with a nonzero lo is 2^-968. Protocol §4 asks for lo uniform in [-ulp(hi)/2, ulp(hi)/2],
   which below 2^-968 means the 2^-1074 grid. Fixing it changes R (and its oracle, about 2.5 % of each
   Df64 file), so it was not done here; it is why R never showed finding 4.
4. *Findings 3 and 4 are gate failures under §7* ("every function meets the accuracy stated in the
   mapping table") unless the documentation changes; both are in tenferro-sci-rs, which this
   workstream did not touch.
5. *Reuse across runs* rests on SHA-256 equality of binary, input and output (`reused.json`); the
   before side on B ran the archived 8560122 binary from `arms/_deps/specials-8560122/`, whose
   build-info records the campaign commit it was built from (dc5ab83), not a rebuild. A reader without the local branches can reproduce neither pin (both still unpushed).
6. *Oracle manifest format*: `oracle/manifest.json` now carries `input_sha256` and `reused` per
   file and `last_run`/`previous_runs` for the totals; its top-level `points` (now 145,099,848) is
   the sum over all files, not the last invocation.

## 2026-11-29: workstream F, the corrected Df64 R, the pin d34c317, switch points v3, and the §7 gate

### Pre-run note: R's Df64 low words below 2^-968 (written before the regeneration whose data is kept)

This is a **correction of the R generator to conform to protocol §4**, not a protocol change. It
was found after results existed (workstream E, decision 3): `gen_inputs.r_df64` drew
`lo = k · ulp(hi) · 2^-54` with `k` a uniform integer in `[-2^53, 2^53]`, and for `|hi| < 2^-968`
the factor `ulp(hi) · 2^-54` is below `2^-1074` and rounds to 0, so every Df64 R point with
`|hi| < 2^-968` had `lo = 0` (3,520,683 points over the 68 Df64 R files). §4 says `lo` is uniform
in `[-ulp(hi)/2, ulp(hi)/2]`, then TwoSum.

The corrected rule, for `|hi| < 2^-968` only (`r_df64`, `tiny_lo_bound`):

- The representable values of `[-ulp(hi)/2, ulp(hi)/2]` there are the multiples `m · 2^-1074`
  with `|m| <= M`, `M = ulp(hi) / 2^-1073 = 2^(e + 1021)` for `hi` in the binade `2^e`,
  `e = -1021 .. -969` (so `M = 1 .. 2^52`). `lo` is one of them, drawn uniformly: `m` is uniform
  on the `2M + 1` integers `[-M, M]` (closed, as the `k` draw is).
- Where `ulp(hi)/2 < 2^-1074`, i.e. `|hi| < 2^-1021` (subnormal `hi` and the binade `2^-1022`,
  where `ulp(hi) = 2^-1074` and the interval is `[-2^-1075, 2^-1075]`), the interval holds no
  representable value but 0, so **`lo = 0`** there, as §4 requires; no draw is made.
- The `m` come from the same generator (`rng_for("R/<stem>")`), in one second draw after the
  whole `k` draw: one integer per point with `M >= 1`, in index order. So `k` and every point
  with `|hi| >= 2^-968` are unchanged bit for bit, and so is every point with `|hi| < 2^-1021`;
  only the points with `2^-1021 <= |hi| < 2^-968` change (where `m != 0`, and where TwoSum moves
  `hi` when `|lo| = ulp(hi)/2`).
- Tests (`tests/test_inputs.py`): the drawn `lo` is a multiple of `2^-1074` within `ulp(hi)/2`,
  0 below `2^-1021`, uniform on `[-M, M]` in every binade `2^-1021 .. 2^-969` (all values present
  and equally frequent for `M <= 4`), and every other pair is bit-identical to the old
  generator. Mutations, each failing: the old underflowing product restored (2 failures); `M`
  twice too large (1).

**What it invalidates.** Every Df64 score that involves the changed points: the Df64 R tables of
every Df64 arm (`specials` Df64, `arb106`, `boost-float128`, `boost-cpp_double_double`,
`libquadmath`, `mpfr106`) in runs 2026-11-28-eval-b, -c and 2026-11-29-eval-e, and every
statistic over R ∪ B ∪ W that includes them (the Df64 max tables of workstreams B to E, and
`docs/specials-before-after.md` for Df64 R). The Df64 seeds of set W that came from changed R
points were chosen on inputs §4 does not produce; the W points themselves stay valid inputs. The
f64 results and the Df64 B results are not affected. The oracle records are recomputed only for
the changed points (the others are byte-identical inputs), and the Df64 arms are evaluated on the
changed points only, with the other outputs carried over by SHA-256 (below).

### Pre-run note: switch points version 3 (written before the B regeneration whose data is kept)

`inputs/switch_points.yaml` version 3 at d34c317: 229 entries re-located by
`scripts/relocate_switch_points.py` (a line-level diff per file, c4f6c2e → d34c317), the eight
Df64 `ln_half` entries rewritten (the code changed: `x.approx_f64() < 2^-1021` became `h + h == x`),
and 33 entries added for the new branches, read with workstream E's rule (an overflow guard that
selects another formula or scaling counts; one that returns a special value does not). One B-rule
addition, entry-specific: `lo_words` adds the Df64 pair `(2^-1021, 2^-1074)` for the `ln_half`
entries, the normalized pair whose low word alone makes the halving inexact (protocol §4: "each
switch also gets a normalized pair whose low word alone crosses it"; the generic pairs need both
signs normalized, and `(2^-1021, -2^-1074)` is not). B is regenerated with the corrected R in one
`gen_inputs.py` run; every old B point stays in its file.

### What was done (commits 160c8ce..HEAD; no timing was run, and no number below is a speed)

- **R correction** (160c8ce, the pre-run note above). Regenerated with R and B in one run (e518804).
  `scripts/compare_inputs.py --old-data inputs/data/v2-c6a6284` (the version-2 inputs, archived):
  all 68 f64 R files byte-identical, and the Df64 lambertwm1 file (no `|hi| < 2^-968`); the other
  67 Df64 R files differ in **1,734,472 points, 0 of them with `|hi| >= 2^-968`** (their `|hi|`
  lies in [2^-1021, 2^-968): 4.45e-308 to 4.0e-292); every one of the 3,520,683 old points below
  2^-968 had lo = 0. The points with `|hi| < 2^-1021` keep lo = 0, as §4 requires.
- **Oracle, point by point** (`oracle.py --point-archive`, 01e6be0..ce58bee). A changed file reuses
  the archived record of every bit-identical input (the same index where unchanged) and computes
  the rest; reused points are recomputed as a check (every one in files of at most 10,000 points,
  256 evenly spaced in larger ones), all fields but the timing. R and B: **1,734,756 points computed**
  (1,734,472 R, 284 B), **0 unresolved, 593,287 MPFR comparisons, 0 disagreements**; 68,535,603
  records reused, 32,635 recomputed as the check, **0 differ**; cost 71 s wall, 6 workers, 313 CPU-s
  Arb, 93 CPU-s MPFR. Independently, all 69,568,696 unchanged Df64 R points have records
  byte-identical (timing included) to the archived ones. W (after its second round): 2,148 computed,
  0 unresolved, 0 MPFR disagreements, 231,092 reused, 11,816 rechecked, 0 differ. A first merge
  without `--sets W` dropped the 15 changed W files from the manifest; it was restored from git
  and rerun, and `--merge` now refuses that case.
- **Re-pin** (7b3f9d5). `scripts/pin.sh` wrote `d34c3173923df53d115118290fc74cd097905874`
  (`specials-integration`, clean); src-pin fetched and checked out detached; the arm rebuilt
  (same xprec 0.2.3, few_special_functions 0.2.1, num-traits 0.2.19). The c4f6c2e binaries and
  build-info are in `arms/_deps/specials-c4f6c2e/` (binary SHA-256 18b7a2fb…, the one eval-e
  recorded). Run on the current inputs, the archived c4f6c2e binary reproduces eval-e's output
  SHA-256 on all 157 + 121 files whose inputs did not change (R, B; W), and 8560122 reproduces
  eval-b on 121 and eval-e's 8560122-on-B on 88. Source changes c4f6c2e..d34c317 (read in full):
  generic/bessel.rs (`ln_half` tests `h + h == x`; `unscale_exp` quarters `v` where `v e^-r`
  overflows; Df64 `yn` repeats an overflowing step on values scaled by 2^-64 unless 2/x overflows),
  generic/expint.rs (`ei_asymptotic(x, s)` split out of `expi`; Df64 shichi takes
  `ei_asymptotic(x, 1/2)` for 716 < |x| <= 718 and +inf above 718), xsf/kn.rs (the same quarter),
  xsf/yn.rs (the 2^-64 rescaled step), xsf/log_exp.rs (exprel: e^x in two halves where expm1
  overflows), xsf/shichi.rs (e^x/2 in two halves where cosh or sinh overflows), lib.rs (docs).
- **Contract.** The 18 rules re-located (lib.rs +1 from line 1137, +17 from 2851); the changed
  documentation states no new special value. One rule added (91ce78b): `expn(0, -inf) = NaN`, which
  lib.rs:1086's "NaN for ... x < 0" covers but the old rule's `negative` selector (finite x < 0) did
  not; the binary returns NaN there (at all three pins).
- **Switch points v3** (55434b1; pre-run note above). 229 entries through
  `scripts/relocate_switch_points.py c4f6c2e d34c317`: 92 moved (generic/bessel.rs +8,
  generic/expint.rs +8, xsf/kn.rs +4, xsf/log_exp.rs +4, xsf/shichi.rs +5), 129 unchanged, 8 in a
  changed block (the Df64 `ln_half` entries, rewritten as `h + h == x`, compare `full`, the same
  value 2^-1021, with `lo_words`). Notes and `via` updated: expi's `xf > 700` is now in
  `ei_asymptotic`; shi/chi Df64's `xf > 717.0 in expi` is no longer reached by shichi (above 716
  it calls `ei_asymptotic` directly) and is kept so that B keeps its points. 33 added: f64 exprel
  `em1.is_infinite()` (709.782712893384, the last x with RN(e^x - 1) finite), f64 shi/chi
  `ch.is_infinite() || sh.is_infinite()` (710.4758600739439, mirrored), Df64 shi/chi
  `ax <= 716.0` and `ax > 718.0` (mirrored), f64 yn `an.is_infinite()` and Df64 yn
  `!an.is_finite() && inv.is_finite()` for every order n >= 2 (13 each: the last x where the last
  step overflows, f64 `max(|2(n-1) Y_(n-1)|, |2(n-1) Y_(n-1)|/x)`, Df64 `|2(n-1) Y_(n-1)|/x`,
  against 2^1024 - 2^970 by Arb bisection; they differ between the types only for n = 200, 500,
  1000, where x > 1: f64 4.2016, 89.897, 375.94; Df64 4.1716, 89.079, 373.54). Left out (header):
  Df64 yn's `inv.is_finite()` (keeps -inf) and kn's quarter path, which needs `q > 512` with one
  rescaling and is unreachable at every campaign order (`kn_unscale_quarter` returns no interval;
  n = 1000 has q = 501 at its second rescaling point). `tests/test_switch_points.py` checks every
  file:line at d34c317, recomputes exprel's and cosh's points (and checks them against the host's
  C library), and checks each yn point (overflowing at the value, not at next_up) and the kn
  unreachability. The derived yn points are where the code switches to the ulp: the f64 outputs
  that changed from c4f6c2e to d34c317 end exactly at them (for example n = 200 up to
  4.2016071485473425, n = 1000 up to 375.9416678273449), and exprel's start at next_up(709.782712893384).
- **B v3** (e518804). 48 of 136 `.bin` files changed, **284 points added, 0 old points missing**:
  y0, y1, k0, k1, k0e, k1e Df64 +1 each (the `(2^-1021, 2^-1074)` pair), kn Df64 +1 at every order,
  yn Df64 +1 (n = 0, 1), +5 (n = 2..32), +8 (50, 51, 100), +15 (200, 500, 1000), yn f64 +3 (50, 51,
  100) and +6 (200, 500, 1000), shi and chi +18 f64 and +42 Df64, exprel +3 f64 and +7 Df64; 88
  unchanged; 128 tag files changed (line numbers).
- **Eval** `runs/2026-11-29-eval-f` (index.json lists every manifest). `specials` at d34c317 on all
  R, B, W (`manifest.json`, `manifest-W.json`; 408 files). Every other arm on the 48 changed B files,
  whole (`manifest-B.json`, 224 files, 0 failed). The Df64 arms on the corrected R points only
  (`scripts/eval_delta.py`, `manifest-R-delta.json`): 201 files spliced, **5,205,150 points
  evaluated**, 205,558,626 outputs carried over from eval-c by SHA-256 (binary, old input, old
  output); five spliced files also evaluated whole (boost-float128 j0, libquadmath y1, arb106 k0,
  boost-cpp_double_double kn n = 5, mpfr106 exp1): **5 of 5 bit-identical**. Every other arm on the
  2,148 new W points (`manifest-W-delta.json`): 88 files, 12,751 points, 2 of 2 whole-file checks
  identical. The rest linked (`reused.json`, `link_reused.py`, now reading every eval manifest of a
  source and linking only an arm's own binary): 1,989 outputs (R 624, B 615, W 750) from eval-e
  (1,104), eval-c (477), eval-d (227), eval-b (181). **Not measured** (the user's decision, kept from
  E): mpfr106 yn n = 500, 1000 on R and W, boost-cpp_double_double expn n >= 2 on R and its B
  lambertwm1 file: 18 files, marked † in the max tables. The archived 8560122 and c4f6c2e binaries
  ran on all of R, B and W (`manifest-8560122.json`, `manifest-c4f6c2e.json`). Scores: `score/`
  (every arm, R ∪ B ∪ W, with `max-f64.md`, `max-df64.md`, `summary.md`), `score-8560122/`,
  `score-c4f6c2e/`.
- **Set W, second round** (10b88e4; `gen_w.py --union`, tested with a mutation): the seed selection
  of E's definition on the eval-f R and B outputs (976 cells, 4,017,468 candidates); **2,148 new
  points** appended to the 2,441,106 of the first round, in 15 files (most in yn n = 500, 1000 Df64,
  yn n = 50..200 f64, kn n = 1 Df64); 5 old W points are now also in B and stay in W. Cost far under
  the 2 h rule.
- **Before and after** (`docs/specials-before-after.md`): three columns on the same R, B, W.
  **xsf bit identity at d34c317** (R ∪ B ∪ W, against the entry points the port follows: xsf-real
  for kn and Lambert W, xsf otherwise): **100 % the same value outside the fixed ranges for every
  function**. The ranges: k0 k0e k1 k1e x < 2^-1021; kn x > 2 or n > 31 (the documented recurrence),
  x < 2^-1021, x <= the series overflow test; y1 0 < x <= 2^-1024; yn the same plus x <= the step
  overflow point per order; exprel x > 709.782712893384; shi, chi |x| > 710.4758600739439; expn
  n > 50 (the large-n fix, inherited from 8560122); W0, W-1 z - Z0 < 2^-8 / 2^-9 and z = Z0, and
  W-1(±0) = -inf (lib.rs:1195; xsf's real kernel gives NaN). Every f64 output that changed from
  c4f6c2e to d34c317 lies in a fixed range (yn 709, shi 23, chi 22, exprel 71 points; kn none).
- **Gate** (`docs/specials-gate.md`, `scripts/specials_gate.py`): per function and type, lib.rs's
  bound in §5's units, the maximum over R ∪ B ∪ W, the ratio to the per-point allowance, class
  and contract mismatches. **PASS 24, FAIL 5, NO BOUND 23** (f64 rows whose only documented accuracy
  is "xsf's kernel"). The FAILs are reported, not fixed (below).
- **Tests** (`uv run --python 3.12 python -I -m pytest`): **725 passed** (650 before): the R
  correction (3, with the mutations of the pre-run note), `lo_words` (1), the v3 switch points
  (33 file:line entries, the v3 derived values, the Df64 ln_half entries), `eval_delta.plan` (2),
  `gen_w.union_file` (1; mutation without the existing-W exclusion fails). No harness was touched.

Maximum error over R ∪ B ∪ W and all orders, every arm (`runs/2026-11-29-eval-f/score/max-f64.md`,
`max-df64.md`; f64 in ulps, condition-aware in parentheses; Df64 in units of 2^-106; – not provided;
† not measured for some orders, see above). f64 is unchanged from workstream E's table except
`specials` exprel 1.49 → 2.29 (the new two-half window); Df64:

| function | specials | arb106 | boost-cpp_double_double | boost-float128 | libquadmath | mpfr106 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| j0 | 5.90e+34 | 3.15e+35 | 6.85e+37 | 1.13e+33 | 1.12e+33 | 0.998 |
| j1 | 4.13e+33 | 1.13e+36 | 5.39e+37 | 2.95e+33 | 2.95e+33 | 1 |
| y0 | 1.31e+34 | 1.19e+52 | 5.05e+37 | 9.27e+31 | 9.26e+31 | 0.999 |
| y1 | 4.20e+33 | 4.04e+53 | 3.15e+37 | 1.67e+33 | 5.68e+32 | 1 |
| i0 | 50.2 | 77.1 | 1.31e+03 | 0.512 | – | – |
| i1 | 50.5 | 76.9 | 1.34e+03 | 1 | – | – |
| i0e | 49.3 | – | – | – | – | – |
| i1e | 49.8 | – | – | – | – | – |
| k0 | 24.4 | 1.80e+47 | 1.30e+03 | 0.961 | – | – |
| k1 | 24.2 | 2.31e+14 | 1.29e+03 | 0.993 | – | – |
| k0e | 20.7 | 1.17e+47 | – | – | – | – |
| k1e | 27.2 | 3.79e+14 | – | – | – | – |
| kn | 1.68e+03 | 2.38e+47 | 8.11e+31 | 2.35 | – | – |
| yn | 1.17e+07 | 3.65e+156 | 6.50e+38 | 6.10e+04 | 6.57e+03 | 1 † |
| exp1 | 359 | 1.53e+15 | 1.28e+03 | 0.991 | – | 0.999 |
| expi | 1.70e+03 | 150 | 3.32e+14 | 0.991 | – | 0.999 |
| scaled_exp1 | 392 | – | – | – | – | – |
| expn | 368 | 1.57e+15 | 1.31e+03 † | 7.48 | – | – |
| si | 14.9 | 2 | – | – | – | – |
| ci | 2.44e+05 | 1.59e+03 | – | – | – | – |
| shi | 46.8 | 17.7 | – | – | – | – |
| chi | 1.63e+03 | 19.2 | – | – | – | – |
| spence | 8.69 | 8.49 | – | – | – | 0.999 |
| exprel | 4.94 | – | – | – | – | – |
| lambertw0 | 7.44 | 43.2 | 3.79e+16 | 5.83e+13 | – | – |
| lambertwm1 | 4.73 | 45.1 | 7.18e+16 † | 4.36e+13 | – | – |

Findings (facts from these runs):

1. **The corrected R exposes E's finding 4 at c4f6c2e, and d34c317 fixes it.** On the corrected R,
   c4f6c2e's Df64 K0, K0e, kn(0, .), Y0, yn(0, .) reach 1.27e13 units of 2^-106 (on the old R, with
   lo = 0 below 2^-968, 16.8); d34c317 gives 16.8, 14.1, 14.9, 3.52e6 (Y0's is next to a zero: within
   the documented absolute term) and 5.86e5. On B, the `(2^-1021, 2^-1074)` pair: 1.27e13 → 4.9 (K0).
   No other arm's Df64 R maximum changed with the correction (one low-group maximum did:
   boost-cpp_double_double J1 below 2^-969, 0 → 9.0e15).
2. **Other fixes of d34c317, on the same inputs:** f64 yn class mismatches 724 → 15 and Df64 657 → 15
   over R ∪ B ∪ W (the 15 left are the documented NaN at +inf); f64 shi/chi 24/22 → 1/0 and exprel
   71 → 0 (the finite values next to the overflow); Df64 kn on B 1.27e13 → 314 and on W 1.68e3 (n =
   1000, below the new bound 3,540). The new points cost little accuracy: f64 yn n = 500 on B 5.01 →
   27.8 ulp, exprel 1.44 → 2.29 ulp on W.
3. **§7 gate FAILs** (all in Df64; none is fixed here):
   - `yn` Df64: lib.rs states 2e-29 with no absolute term; 11,531 points over it (every order),
     up to 1.17e7 units (7.2e3 times the bound) next to zeros at large x. With y0's documented
     absolute term (1e-30/sqrt(1 + x)) added, orders n <= 100 would pass (ratio at most 0.52), but
     n = 200, 500, 1000 would still exceed it by up to 1.9, 10 and 6.3 times (38, 317 and 551 points,
     x from about 200 to 1500).
   - `ci` Df64: 5 R points over "1e-29 plus 2e-31/|x| above 4", at most 1.73 times the allowance,
     at |x| near 2^466 (for example (-0x1.c8f96c958204cp+466, -0x1.afb8a4b3e95e6p+412)).
   - `si`, `shi`, `i1e` Df64 at -0: +0 where the documentation says the functions are odd
     (the oracle's -0); one B point each. f64 returns the same +0 as xsf (allowed, listed apart).
4. **Class mismatches allowed by the documentation** (listed in the gate): f64 values equal to xsf's
   (zeros of J1, Y0, Y1 returned as +0 at B points next to the zeros; I1e, K0, K1, E1, Ei returning
   2^-1074 where RN gives 0; Si/Shi(-0) = +0), Df64 Y0/Y1 zeros within the absolute error term, and
   kn's overflow within its bound of f64::MAX (3 B points).
5. **W found little that is new**: the second round's seeds mostly reproduce the first round's
   neighbourhoods, and the Df64 neighbourhood still collapses where the low word is subnormal (E's
   finding 6), so the corrected R points add none.

Decisions and open points (for the user):

1. *Delta evaluation.* For the arms other than `specials`, only the changed points were evaluated
   and spliced with the earlier outputs (by bit-identical input), on the arm contract's premise that
   an output depends only on its input; 7 whole-file checks were bit-identical. GSL's
   non-reproducible overflow values (workstream C, decision 12) are f64 and were not spliced.
2. *The gate's reading* (header of `scripts/specials_gate.py`): "rel plus abs" for the documented
   absolute terms at every point; f64 rows without a stated number are NO BOUND, not PASS; a class
   mismatch fails unless a contract rule, kn's overflow allowance, a Df64 zero within the absolute
   term, or (f64 without a bound) equality with the xsf arm covers it. Stricter or looser readings
   change the status of the rows listed in "allowed".
3. *The new contract rule* `expn(0, -inf) = NaN` reads lib.rs's "x < 0" as including -inf.
4. *kn's quarter path* is not exercised by any campaign order (it needs n of about 1100 or more);
   testing it would need a further order in R and B, which is a protocol question.
5. *The yn Df64 and Df64 odd-at-zero FAILs* are in tenferro-sci-rs (documentation or code); per
   the repository rules they are reported, not worked around here.
6. Both measured pins (c4f6c2e, d34c317) are still unpushed local commits.

## 2026-11-29: workstream G, the pin b26ba74 (the third round of `specials` fixes), W round three, and the §7 gate

### What was done (commits f7df7cf..HEAD; no timing was run, and no number below is a speed)

- **The fixes measured** (tenferro-sci-rs, local commits, unpushed): the five §7 FAILs of workstream F.
  `specials-bessel-int-12` 850db3a: Df64 `i1`, `i1e` return `-0` at `-0` (`i1` with it, so that the
  two agree; the f64 kernels keep xsf's `+0`, now documented per type); `yn`'s Df64 accuracy is
  documented as `(4|n| + 128) 2^-106 M_n(x)`, `M_n = sqrt(J_n^2 + Y_n^2)`, for `|n| >= 2` (and `y0`'s,
  `y1`'s for `n = 0, ±1`), with an error analysis of the forward recurrence (the algorithm is
  unchanged). `specials-expint-10` ce35e24: Df64 `Si`, `Shi` return `-0` at `-0`; Df64 `sici` evaluates
  the continued fraction of `aux_fg` (4 < |x| < 80) backward with `2N + 10` terms (Lentz's product
  had accumulated up to 200/380 units of 2^-106 in `f`/`g`, which `Ci = f sin x - g cos x` exposes
  next to its zeros). Integration b26ba74 (tree = ce35e24).
  Correction to F's finding 3: the five `ci` points over the allowance were in **W next to the zero
  at 6.4270**, not near |x| = 2^466; the gate's "worst input" column is the largest error, and the
  2^466 point was at 0.155 of its allowance.
- **Re-pin** (f7df7cf). `scripts/pin.sh` wrote `b26ba7468d08fc84fbd57dc21106cfa7c1a983c6`; the d34c317
  binaries and build-info archived in `arms/_deps/specials-d34c317/` (binary SHA-256 853cccb1…, the one
  eval-f recorded); src-pin fetched and checked out detached; the arm rebuilt from the committed
  checkout (6fcb1092…; same xprec, few_special_functions, num-traits). Source changes
  d34c317..b26ba74 read in full: generic/bessel.rs (`i1`, `i1e` return `x` at ±0), generic/expint.rs
  (`sici`, `shichi` return `x` at ±0; `aux_fg` backward evaluation), lib.rs (docs), tests, scripts.
  **f64 code unchanged.**
- **Contract** (f7df7cf): the 18 rules re-located (lib.rs +1 in sici, +2 from shichi to lambertw and
  from j0 to i1, +4 at yn); `i1 -0 -> +0` is now f64 only (Df64 `-0` is the mathematical class); new
  f64 rules `i1e`, `si`, `shi` `-0 -> +0` (now documented; F counted them as "the xsf arm's value").
- **Switch points**: version 3 re-located by `scripts/relocate_switch_points.py d34c317 b26ba74
  --write` (72 moved, 190 unchanged, **0 in a changed block**); the fixes add no switch point (zero
  tests; the backward fraction's term count is no comparison of x with a constant). So **no B v4**:
  `inputs/gen_inputs.py` at the new pin (9b3293d) left R, B and W byte-identical
  (`scripts/compare_inputs.py`: 588 files the same, 92 B tag files changed, the lines only). Oracle
  `--merge` (22ec787): 408 files reused, 0 points computed.
- **Eval** `runs/2026-11-29-eval-g` (index.json). `specials` at b26ba74 on R, B (`manifest.json`) and W
  (`manifest-W.json`), 408 files, 0 failed. The outputs changed from d34c317 only where the code
  changed: Df64 `ci` (R 2,102, B 18, W 42 points) and `si` (R 1,292, B 17, W 4,175) all with
  4 <= |x| < 80 or x = -0, and `i1`, `i1e`, `shi` at -0 (B, 1 each); **every f64 output identical**.
- **Set W, third round** (b974f34; `gen_w.py --union` on the eval-g
  outputs): new seeds only in the Df64 `si` and `ci` cells of `specials`, so **4,074 points** appended
  (W/si.df64 8,400 -> 12,432, W/ci.df64 8,400 -> 8,442); the old points are the files' prefixes
  (SHA-256 checked); W now 2,447,328 points. Oracle on the two files: 20,874 points, 0 unresolved,
  0 MPFR disagreements. `specials` re-run on W; `arb106` (the only other arm with Df64 si/ci) by
  `scripts/eval_delta.py` from eval-e's outputs: 4,074 points evaluated, 16,800 reused, `ci` also
  evaluated whole: bit-identical. Every other output linked (`link_reused.py`, `reused.json`): 2,500
  (eval-e 1,102, eval-f 513, eval-c 477, eval-d 227, eval-b 181). **Not measured** (kept): the same 18
  files as in F (mpfr106 yn n = 500, 1000 on R and W; boost-cpp_double_double expn n >= 2 on R and its
  B lambertwm1), † in the max tables.
- **The four pins on identical inputs**: the archived 8560122, c4f6c2e and d34c317 binaries ran on all
  of R, B and W (`manifest-<pin>.json`); on the 406 files whose input did not change each reproduces
  eval-f's output for that pin (SHA-256). Scores: `score/` (every arm), `score-<pin>/`. The old pins are
  scored with the current contract (so their Df64 `i1(-0) = +0` is now a class mismatch).
- **Before and after** (`docs/specials-before-after.md`, four columns): Df64 `si` max R 14.4 -> 4.17,
  B 9.14 -> 2.47, W 14.9 -> 5.87; `ci` B 88.4 -> 23.1 (R 2.44e5 and W 1.10e5 unchanged: next to zeros at
  large |x|, within the absolute term); class mismatches `i1` 3 -> 2, `i1e`, `si`, `shi` 1 -> 0. **xsf
  bit identity at b26ba74: as at d34c317** (100 % the same value outside the fixed ranges against the
  entry points the port follows; 0 f64 outputs changed from d34c317).
- **Gate** (`docs/specials-gate.md`; `scripts/specials_gate.py` now reads yn's new bound: the allowance
  `(4|n| + 128) 2^-106 max(|Y_n|, sqrt(2/(pi x)))` first, which is at most the documented one, and
  Arb's `M_n` for the points over it; `yn(0|1, .)` as `y0`, `y1`): **PASS 29, FAIL 0, NO BOUND 23**
  (F: 24, 5, 23). yn Df64 at most 0.693 of the bound (n = 200), no point needed Arb's `M_n`; ci 0.435
  (F: 1.73); si, shi, i1e no class mismatch left. Allowed class mismatches 19 -> 16 (the f64 `-0 -> +0`
  of si, shi, i1e are now contract rules).
- **Tests** (`uv run --python 3.12 python -I -m pytest`): **728 passed** (725 before): the gate's yn
  units, its overflow-free `sqrt(2/(pi x))` (a first version computed `pi x`, which overflows above
  f64::MAX/pi, and reported 0.92 of the bound at x = 1.6 * 2^1023 where the error is 4.3 units of
  `M_n`), and `M_n` against mpmath.

Maximum error over R ∪ B ∪ W, every arm (`runs/2026-11-29-eval-g/score/max-f64.md`, `max-df64.md`):
the f64 table is identical to eval-f's; the Df64 table differs in one cell, `specials` si 14.9 -> 5.87
(arb106's si and ci maxima are unchanged by the new W points).

Decisions and open points (for the user):

1. *No B v4*: the switch points' lines moved, their values did not; inputs were regenerated only to
   carry the new lines and pin (byte-identical data).
2. *`i1(-0)` in Df64* changed with `i1e(-0)` (documented "as SciPy" before); the contract rule follows.
3. *The gate's reading of yn*: the conservative `max(|Y_n|, sqrt(2/(pi x)))` decides every campaign
   point; Arb's `M_n` would be used only where it fails.
4. All four measured pins are unpushed local commits.

## 2026-11-29: workstream H, the timing infrastructure of §6 (arrays, driver, analysis) and its dry run

### What was done (commits e7ce69c..HEAD; no measurement was run: no `ai-run measure` job, and no number below is a speed)

- **Regimes** (`benchlib/regimes.py`, e7ce69c). Per (function, order, type) the bands are cut at the
  switch points of `inputs/switch_points.yaml` (v3, pin b26ba74) whose `type` is the type's code path
  and whose `orders` contain the order; a `mirror` entry cuts at ±value; `special-return` entries
  count (returning a special value is a branch). The key is the high word (`x`, or `hi` for Df64). On
  a signed R domain whose every cut is mirrored, the kernels work on `|x|` and so do the bands (one
  band holds both signs: j0 j1 i0 i1 i0e i1e si ci shi chi). Comparisons with 0 are not switch points,
  but `expi` selects its formula by sign (`x < 0` is `-E1(-x)`, xsf/expint.rs:52, generic/expint.rs:122),
  so `expi` alone gets a cut at 0. Bands are `[c_i, c_{i+1})`; empty bands are dropped; no R point lies
  on a cut (`on_cut` 0 in every file), so the `<`/`<=` side is moot. Per type, the cuts and band
  counts (`inputs/timing-arrays.json` has the bounds, the R population and the contributing
  entries of every band):

  | function | f64 (key; cuts → bands) | Df64 |
  | --- | --- | --- |
  | j0 | \|x\|; 3e-8, 1e-5, 5, 10 → 5 | \|x\|; 2, 40 → 3 |
  | j1 | \|x\|; 1.49e-8, 5, 10 → 4 | \|x\|; 2, 40 → 3 |
  | y0 | x; 3e-8, 1e-5, 5, 10 → 5 | x; 4.45e-308, 2, 40 → 4 |
  | y1 | x; 5.56e-309, 1.49e-8, 5, 10 → 5 | x; 4.45e-308, 9.33e-302, 2, 40 → 5 |
  | i0, i1 | \|x\|; 8, 709.8 → 3 | \|x\|; 40, 720 → 3 |
  | i0e, i1e | \|x\|; 8 → 2 | \|x\|; 40 → 2 |
  | k0, k1 | x; 4.45e-308, 2 → 3 | k0: 4.45e-308, 1, 40, 760 → 5; k1: + 9.33e-302 → 6 |
  | k0e, k1e | x; 4.45e-308, 2 → 3 | k0e: 4.45e-308, 1, 40 → 4; k1e: + 9.33e-302 → 5 |
  | kn | n = 0, 1: 3; n = 2: 5; others 4 (2, 4.45e-308, the series/rescaling points per order) | n = 0, 1: 6; others 7 |
  | yn | n = 0, 1: 7; others 8 (the y0/y1 seeds' cuts and the step overflow point per order) | n = 0, 1: 5; others 6 |
  | exp1 | x; 1 → 2 | x; 1, 700, 746 → 4 |
  | expi | x; -1, 0, 40, 709.8 → 5 | x; -746, -700, -1, 0, 80, 700, 717 → 8 |
  | scaled_exp1 | x; 1, 1250 → 3 | x; 1, 1e4, 1e40 → 4 |
  | expn | n = 0 and n >= 51: 3; 1 <= n <= 50: 4 | n = 0: 5; others 4 |
  | si, ci | \|x\|; 4, 8 → 3 | \|x\|; 4, 80, 2^50 → 4 |
  | shi, chi | \|x\|; 8, 18, 88, 707.1, 710.5, 1000 → 7 | \|x\|; 40, 80, 700, 716, 717, 718 → 6 |
  | spence | x; 0.5, 1, 1.5, 2 → 5 | x; 0.5, 1, 2 → 4 |
  | exprel | x; ±2.2e-16, 709.8, 717 → 5 | x; -80, ±1e-40, 700, 717 → 6 |
  | lambertw0 | x; -1/e, -0.364, ±0.055, 2.18, 43.2, ... 1.41e104 (the 20 rational pieces) → 22 | x; -1/e, -0.322, ±0.01, 3 → 5 |
  | lambertwm1 | x; -1/e, -0.366, -0.354, ... -6.1e-79 → 10 | x; -1/e, -0.322 → 2 |

  694 bands over the 136 R files, plus one `mixed` array per file: **830 arrays**.
- **Arrays** (`inputs/gen_timing_arrays.py`; `inputs/timing-arrays.json` generated at e7ce69c, ab0d098;
  the data in `inputs/data/T/`, 53 MB, not committed). Each array: 4096 R points (the R file's SHA-256
  is checked against `inputs/manifest.json` first) and their indices into R (`.idx`, uint32). A band
  with at least 4096 R points: 4096 drawn without replacement. **A band with m < 4096 R points
  (204 of 694; 80 under 512, 43 under 64, the smallest 1 point: shi/chi Df64 in [716, 717))**: every
  point `4096 // m` times plus `4096 % m` drawn without replacement, shuffled, so the array keeps the
  4096 of §6 and uses each point of the band equally often; the band is not merged with a neighbour
  (that would mix branches), and its R population and distinct count are shown next to every timing.
  `mixed`: 4096 of the whole file without replacement. One PCG64 stream per array, seeded from the
  campaign seed and `T/<stem>/<regime>`.
- **Orders**: every campaign order is in the arrays and the plan; whether all are timed is the open
  decision below (cost).
- **Driver** (`scripts/time_suite.py`, fc96980). `plan` lists the cells: every arm with an `eval`
  output on R in `runs/2026-11-29-eval-g` gets every regime of the (function, order, type) in both modes
  (SciPy throughput only); for each cell the expected `outputs_sha256` is the SHA-256 of that eval
  output at the array's R indices, recorded with the output's real path behind eval-g's links, its
  SHA-256, the manifest that recorded it and that manifest's binary SHA-256 (the manifest whose binary
  is the current one is preferred: the f64 `specials` outputs are recorded identically by every pin's
  manifest); all 11,544 cells have the current binary (`binary_matches_eval`). Order: by function,
  order, type, regime, mode, and within that group by arm with the arm list rotated one place per group
  (consecutive cells are different arms on the same array). Chunks of about 15 min estimated wall time,
  each one `ai-run measure --cpus 8` job (`commands` prints them, with `--mem 2G`, a label and the
  report path `<run>/suite-<S>/reports/chunk-<KKK>.attempt-<N>.json`). `run` refuses a formal run
  outside `ai-run measure` on CPU 8 (`AI_RUN_MODE`, `AI_RUN_CPUS`), on a dirty checkout or one whose
  measured code (`CODE_PATHS`) differs from the plan's clean commit (3f5d257; later worklog or result
  commits are fine), or with a binary or array whose SHA-256 changed since the plan; it writes one JSON per
  cell (the arm's JSON, wall time, check) and `chunk.json` (settings, report path, affinity, host,
  campaign state). An attempt directory is never overwritten: a rerun is attempt N + 1.
- **Exceptions** (in the plan, each with its reason):
  - *Inputs left out per arm* (the cell's array is the shared one minus them, with its own indices and
    hash, in `<run>/arrays/`): Julia arms, status-1 inputs (an exception ends `time`); Rust entries
    without `status` that have status-1 points (panics; none at this pin, so no Rust cell is affected);
    GSL `kn`/`yn` n >= 2, the status-1 inputs on the small-x overflow path (`x <= 5` and
    `-n ln(x/2) + ln((n-1)!) > GSL_LOG_DBL_MAX - 3`, bessel_Kn.c:54, bessel_Yn.c:51), whose values are
    uninitialised (workstream C, decision 12); GSL's other status-1 values are deterministic and stay.
    Full set: 118 arrays lose inputs (julia-specialfunctions 68, gsl 50); 107 arrays lose all and are
    not timed (gsl yn 44, kn 27 below the overflow point; julia-specialfunctions kn 30, and i0 i1 k0 k1
    k0e k1e one each, the bands where AMOS throws).
  - *History-dependent outputs* (run and kept; a cell whose hash differs is `known` and discarded):
    `scirs2-special` `spence` (its global cache, workstream B) and, **found by this dry run**, Boost.Math's
    Lambert W on `float128` and `cpp_double_double`: `lambert_w.hpp:132` has
    `static const T max_diff = root_epsilon<T>() * fabs(w_est)`, so the Halley stopping tolerance is
    fixed by the first input of the process. Checked with the arm binaries: `eval` on the 4096-point
    array equals `time` on it, and is reproducible, but differs from `eval` on the whole R file in the
    low word at 7 (float128) and 913 (cpp_double_double) of the 4096 points of W-1 Df64 band b2, and
    reversing the array changes 2 and 257 outputs. The accuracy run itself therefore depends on R's
    order for these two arms (low words only, values around 1e-17 relative to 1e-16 of the result).
  - *Not timed for want of an eval output*: mpfr106 `yn` n = 500, 1000; boost-cpp_double_double `expn`
    n >= 2 (skipped in the eval runs as infeasible).
- **Analysis** (`scripts/analyze_timing.py`, `benchlib/timestats.py`). Per suite and chunk, the latest
  attempt whose `ai-run` report is for that command (`--suite S --chunk K --attempt N` in `cmd`), has
  `verdict` CLEAN and exit 0, and holds every cell of the chunk; every other attempt is listed as
  rejected and unused. A CONTAMINATED chunk is just run again as the next attempt (`commands` prints it)
  and the suite stays valid: §6's whole-suite rerun is for an INCONCLUSIVE A/A only. Per cell: median
  ns/call over the 15 repetitions, 95 % percentile bootstrap (10,000 resamples, seeded from suite and
  cell id). A/A: median(B)/median(A) over the cells valid in both; PASS iff the median ratio is in
  [0.97, 1.03] and at most 5 % of cells are outside [0.90, 1.10] (both ranges closed); a suite with a
  chunk lacking a valid attempt is INCOMPLETE. Reported timings are suite A's (B is the replicate).
  Tables (`timing-tables.md`): per function, order, type and mode, every arm with CI, arm/specials and
  the A/A ratio; SciPy in its own table ("Python ufunc, includes dispatch"); `specials` more than 2x
  slower than the fastest other arm (§7 follow-up candidates; the "same accuracy class" restriction is
  not applied, see below); discarded, failed and untimed cells; rejected attempts; warnings (Julia
  `compile_ns_timed` or `gc_ns_timed` non-zero, a repetition under 0.9 x `--min-rep-ms`).
- **Tests** (`tests/test_timing_arrays.py`, `test_time_suite.py`, `test_analyze_timing.py`; root suite
  **770 passed**, 728 before): the band rule (|x| bands, mirrored cuts, the expi sign cut, orders and
  type, Df64 by `hi`), the draws (without replacement, equal use of a small band, one point, keyed
  determinism), band membership and R-subset on synthetic data and on six generated stems (array words
  = R at the indices, every point in its band, R population and distinct counts), regeneration of two
  manifest entries, the expected hash in both layouts; the check through a stand-in arm (match, differ
  kept and discarded, known exception, failed call), the GSL predicate, the cost model, interleaving,
  chunk sizes, which attempt counts (CONTAMINATED, incomplete, another command's report, exit 1, then
  CLEAN); the bootstrap (determinism per key, constant samples, non-finite), the gate's edges (median
  0.97 and 1.03 pass, 0.9699 and 1.0301 do not; 5 of 100 cells outside pass, 6 do not; 0.90 and 1.10
  are inside), a CONTAMINATED attempt rejected and its rerun used, an incomplete suite, follow-ups.
  **Mutations**, each failing (13): draws with replacement (4 failures), no mirrored negative cut (1),
  Df64 gathered as f64 (5), one stream per stem (1), one repetition too few in small bands (3), a
  differing hash counted ok (3), the GSL predicate without `x <= 5` (1), attempt completeness unchecked
  (1), open median range (2), 5 % as strict (1), verdict unchecked (3), bootstrap seed ignoring the key
  (1), open cell range (1).
- **Dry run** (`ai-run build --mem 5G --jobs 6`, 6 workers, `--prime-ms 20 --reps 3 --min-rep-ms 10`,
  every cell of the full plan; records kept in the gitignored `runs/2026-11-29-time-h-dry/raw/`, not
  results): **11,544 cells, all ran (0 failed); 11,532 hashes equal eval's bit for bit; 8 `known`
  (scirs2 spence, 8 of its 12 cells differ); 4 differed**: boost-float128 and boost-cpp_double_double
  `lambertwm1` Df64 b2, both modes, the Lambert W finding above, after which the exception was added
  and those 36 Boost Lambert W cells were run again (`suite-DRY2-boost-lambertw`): 32 ok, 4 known. The
  pipeline was also run end to end on two chunks of a reduced plan per suite (dry, no report,
  `analyze_timing.py --accept-unreported`, output in scratch): INCOMPLETE as expected, tables generated.
  Wall time 663 s.
- **Cost estimate** (from the dry run's pass time per cell and per-arm process start, with the formal
  settings: start + priming in whole passes until 500 ms + 15 repetitions of whole passes reaching 200
  ms; `plan --cost-from runs/2026-11-29-time-h-dry/raw/suite-DRY`). Process start: Rust and C++ arms
  about 0.03 s, Julia about 0.6 s, SciPy about 0.45 s. 11,144 cells have a pass under 200 ms (median
  estimate 3.51 s per cell); 400 cells are slower (arb106 200, boost-float128 83, mpfr106 77,
  boost-cpp_double_double 36, libquadmath 4: 2.65 h together), the largest mpfr106 `yn` n = 200 Df64
  (b5 and mixed, about 17 to 26 min per cell, about 83 min for those four).

  | cell list | cells | per suite | A + B | chunks |
  | --- | ---: | ---: | ---: | ---: |
  | full: every order, latency on every regime | 11,544 | 13.8 h | 27.6 h | 58 |
  | orders {0,1,2,5,10,31,32,100,1000} | 8,203 | 8.7 h | 17.5 h | 36 |
  | every order, latency on `mixed` only | 6,870 | 8.3 h | 16.6 h | 35 |
  | the 9 orders, latency on `mixed` only | 4,893 | 5.2 h | 10.4 h | 21 |
  | the 9 orders, latency on `mixed` only, bands of >= 64 R points | 4,733 | 5.0 h | 10.1 h | 21 |
  | orders {0,1,10,100,1000}, latency on `mixed` only | 3,536 | 3.8 h | 7.6 h | 16 |

  The orders of `kn`, `yn` and `expn` are 90 of the 136 files and 10.6 of the 13.8 h (`yn` alone 6.3 h).
  Every full suite is above the ~5 h limit, so no cell list was committed to; see decision 1.

Decisions and open points (for the user):

1. *The cell list* (`plan` options `--orders`, `--latency`, `--min-band-points`). Proposal: the nine
   orders {0, 1, 2, 5, 10, 31, 32, 100, 1000} (both sides of kn's n > 31 and expn's n > 50 switch
   except 50/51, plus the extremes; 200 and 500 dropped, which also drops the four mpfr106 `yn` n = 200
   cells of about 83 min) and the latency chain on the `mixed` array only (throughput on every regime):
   5.2 h per suite, 10.4 h for A and B in 21 chunks. §6 defines both modes and the regimes but does not
   say that every regime is timed in both; the latency chain's purpose (no overlap of calls) is shown
   by one array per function. Adding 50 and 51 (expn's n > 50 switch): 5,553 cells, 5.9 h per suite,
   11.7 h for A and B, 24 chunks.
2. *Boost multiprecision Lambert W* depends on the evaluation history (lambert_w.hpp:132), which also
   means its accuracy outputs in eval-c depend on R's order; reported, not worked around. Its cells
   whose hash still matches count.
3. *Bands with few R points* are timed on repeated inputs (down to one point); `--min-band-points`
   can leave them out (64: 43 bands; on the proposed list 4,733 cells, 5.0 h instead of 5.2 h per suite).
4. *Follow-up candidates* compare `specials` with the fastest other arm regardless of accuracy; §7's
   "same accuracy class" needs a definition (for example from `runs/2026-11-29-eval-g/score`) before the
   list is read as issue candidates.
5. *Reported value*: suite A's medians, with B as the replicate; pooling the two would be the
   alternative.
6. *`--mem 2G`* per chunk: the dry run's peak with 6 workers was 0.8 GB, Julia's resident size 0.3 GB.

## 2026-11-29: cell list of the first formal timing run (decided before any formal timing)

The user chose, from workstream H's cost table: the nine orders {0, 1, 2, 5, 10, 31, 32, 100, 1000}
for `kn`, `yn` and `expn`; latency on the `mixed` array only (throughput on every regime); `mpfr106`
and `arb106` not timed (accuracy references only). Small bands are kept (no `--min-band-points`).
Suite A's medians are reported, suite B is the A/A replicate. Recorded in `docs/protocol.md` §6 as a
pre-run note before the plan was made. The §7 "same accuracy class" for follow-up candidates is still
open and is defined before the timing tables are read as issue candidates.
