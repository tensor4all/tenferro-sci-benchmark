# 2026-11-29: workstream H, the timing infrastructure of §6 (arrays, driver, analysis) and its dry run

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


## What was done (commits e7ce69c..HEAD; no measurement was run: no `ai-run measure` job, and no number below is a speed)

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
