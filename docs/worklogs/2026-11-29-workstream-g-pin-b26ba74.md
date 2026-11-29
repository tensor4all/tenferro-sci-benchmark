# 2026-11-29: workstream G, the pin b26ba74 (the third round of `specials` fixes), W round three, and the §7 gate

Moved unchanged from `docs/worklog.md` on 2026-11-29 (one file per workstream). Paths are those of the time: `runs/<id>`, `inputs/`, `oracle/`, `arms/<arm>`, `benchlib/`; [docs/results.md](../results.md) maps each to where it is now. Commands written as run through the host's job gate (`ai-run build`/`ai-run measure`) record how this host ran them; the repository does not depend on that tool ([docs/timing-policy.md](../timing-policy.md)).


## What was done (commits f7df7cf..HEAD; no timing was run, and no number below is a speed)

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
