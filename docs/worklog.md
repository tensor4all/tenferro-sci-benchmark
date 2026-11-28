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
