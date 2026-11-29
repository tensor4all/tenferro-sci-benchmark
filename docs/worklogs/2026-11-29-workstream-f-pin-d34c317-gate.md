# 2026-11-29: workstream F, the corrected Df64 R, the pin d34c317, switch points v3, and the §7 gate

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


## Pre-run note: R's Df64 low words below 2^-968 (written before the regeneration whose data is kept)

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

## Pre-run note: switch points version 3 (written before the B regeneration whose data is kept)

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

## What was done (commits 160c8ce..HEAD; no timing was run, and no number below is a speed)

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
