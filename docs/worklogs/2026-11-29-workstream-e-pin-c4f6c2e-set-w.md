# 2026-11-29: workstream E, the fixed `specials` (pin c4f6c2e), switch points v2, and set W

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


## Pre-run note: the definition of set W (written before the first W generation whose data is kept)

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

## What was done (commits f10a083..HEAD; no timing was run, and no number below is a speed)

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
