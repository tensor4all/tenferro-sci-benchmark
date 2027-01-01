# FFT line-selection before/after on evo2 (tenferro-sci-rs#403, head 3d2b784c)

One-off paired diagnostic for tenferro-sci-rs PR #403 (line-selective
in-place batched C2C FFT, for #402).

The earlier `9cbed187a98779ae7241f7030ebf62e0972d628d` rows are already
merged in tenferro-sci-benchmark#9 (merged 2027-01-01 11:16 at
`052ca76d4ca5e5e2323921fa5dca88c301b0dea5`; campaign head
`9cbed187a98779ae7241f7030ebf62e0972d628d`). This is the **lines-only**
campaign at the new head `3d2b784c`.

Campaign context relative to `9cbed187a98779ae7241f7030ebf62e0972d628d`:

- The 16³ bands=8 cell at 8T (where the gate fails below) was **not** in the
  `9cbed187a98779ae7241f7030ebf62e0972d628d` campaign (#9), which measured
  27³ and 132³ at bands 1, 4, 16 only. It is a newly measured cell here, not
  a regression relative to `9cbed187a98779ae7241f7030ebf62e0972d628d`.
- `3d2b784c` is the regression fix for the 27³ bands=4 at 8T slowdown seen at
  `9cbed187a98779ae7241f7030ebf62e0972d628d` (~1.94x slower than full there;
  now 0.777-0.937x at `3d2b784c`).

- head (after): `3d2b784c5de072d35afb7ce23579501810c3deec`
- base (before, merge-base with origin/main):
  `ab01521837b4596138753754346a9243c4f99bd3`

## Cells

- **lines** (`fft_probe`, built at both revisions; head defines
  `--cfg probe_lines`): the diamond-Si spheres of issue #402, shape
  `[n0, n1, n2, 1, bands]`, dtypes c64,c32, G->r (`ifftn_in_place`,
  `FftLines::nonzero_input` on axis 0, axes [0,1,2]) and r->G
  (`fftn_in_place`, `FftLines::needed_output` on axis 0, axes [2,1,0]).
  - 1T: 27^3, bands 2,4,8,16.
  - 8T: 27^3, bands 1,2,4,8,16; plus 16^3, bands 8.
  - Each as `head-full-vs-selected` (head full vs head selected) and
    `base-vs-head-full` (base full vs head full).
- Caller buffer placement is shifted by 0, 1, 8, 4096 elements across the 4
  outer ABBA rounds and recorded per row (`offset_elems`, `offset_bytes`,
  `buf_addr`). Results equal the full transform: max abs difference is
  recorded per row and the selected arm asserts it.

## Method

One build job gates the two cell jobs (`afterok`); cell jobs are `afterany`
between thread counts. One job per thread count (1T and 8T) runs all pairs
with before/after arms alternating ABBA in the same job, 4 outer rounds.
CPU sets: 1T measured CPU 0, observer CPUs 8-15; 8T measured CPUs 0-7,
observer CPUs 8-15. Host, nproc, MHz, CPU set, observer, Slurm job id,
placement and idle-window busy fraction are recorded per pass and joined to
every summary row. Job scripts start with `cd "$SLURM_SUBMIT_DIR"` and are
submitted from the work folder on evo2: `~/work/p414.1-sci403-3d2b784c/`.
Results stay under that folder, never in a slot.

The helper scripts here are the exact scripts that ran: `fft_paired.py`
sha256 `5767798b88bb5a5174389aa9ab9e3720a1a4cf4fa905961a4e280d77652416eb`
(recorded as `script_sha` in every `cell.json`), `fft_probe.rs` sha256
`e0ccb6548a829d928e56905578c992e58d40bccccee390f1f8c44eb3e1da6610` (both
bench-file hashes in `build/bench-files.sha256`), `build_paired.sh` sha256
`83df42daebaf681a335d21c6808daf3177f06d12d9faed61632111842483f9a1`,
`summarize.py` sha256
`b79e0f90f6908e75d93968e8e6e8d95f20d30a1c442c668eb158d6b276ef0690`,
`run.sbatch` sha256
`2385d0ef18eca52cfcd1acf53adcdfe02ade211fb1584350a2caf7aeabe40108`.

## Submit / rehearsal

Submit folder on evo2: `~/work/p414.1-sci403-3d2b784c` (all runs started from
that folder; `sbatch --test-only` passed for the build and both cell
commands).

- Rehearsal on evo (host `EVO-X1Pro`, 2027-01-01): built both revisions with
  the same scripts and ran a 1T rehearsal cell covering the lines cells;
  selected results matched the full transform and record files were written
  (`rehearsal/rehearsal-cell-1T.json`).
- Submitted on evo2 (2027-01-01 10:53 JST / 01:53 UTC) from the work folder:
  build `10705` `A-p414b-build` (nice 12500, 25 min limit), cell `1T`
  `10706` `A-p414b-1T` (nice 14500, 45 min limit, `afterok:10705`), cell `8T`
  `10707` `A-p414b-8T` (nice 13000, 30 min limit,
  `afterok:10705,afterany:10706`); all `perf`, `--exclusive`.
- Final state: `10705`, `10706`, `10707` all `COMPLETED` with exit code
  `0:0`; build finished 2027-01-01T10:53:37 JST (01:53 UTC), cell records
  finished 10:55 (1T) and 10:58 (8T).

## Results (run 10705-10707)

- BEFORE (base): `ab01521837b4596138753754346a9243c4f99bd3`
- AFTER (head): `3d2b784c5de072d35afb7ce23579501810c3deec`
- Host `EVO-X2`, 16 logical CPUs (`nproc=16`, `nproc_all=16`, SMT off),
  boost `0`, governor `performance`, rustc `1.100.0`, cargo `1.100.0`.
- Binaries (sha256): base `fft_probe`
  `99081ab8cac4b0ae91ee845556c629acbd2071fffaff3fc84785f4769ee39937`,
  head `fft_probe`
  `10fb16e791d07c83649187363e8d550cd6cdd95ceb2dce9bbf7d322b1012bfb4`.
- MHz: per-pass mean 1T 2851.9-2976.3 (per-summary-row median 2869.2-2910.6;
  min 2000.0 pass-start sample, max 2987.9); 8T per-pass mean 2000.0-2791.0
  (per-summary-row median 2061.4-2718.5; min 2000.0, max 3007.2).
- Raw records: 6 `cell.json` and 48 pass JSONs under `results/`, 0 discarded
  attempts; `summary/summary.csv` and `summary/summary.json` hold **80 rows**
  (40 `head-full-vs-selected` + 40 `base-vs-head-full`), each with 4 before
  and 4 after passes, placements, host, nproc, MHz, CPU set, observer and
  job ids.
- `lines` base-vs-head-full (default path unchanged): **40 rows**, median
  ratio **1.002**, range 0.979-1.025; max abs diff 0.
- `lines` head-full-vs-selected: **40 rows**, median selected/full ratio
  **0.677**, range 0.539-1.406; max abs diff 2.998e-8 (c32 r->G), 3.103e-17
  (c64 r->G), and 0 for G->r in both dtypes.
- **Gate (no measured shape slower than full): FAILS.** At 8T the 16^3
  bands=8 shape (not in the `9cbed187a98779ae7241f7030ebf62e0972d628d`
  campaign; a newly measured cell) is
  **slower** than full in all four dtype/direction rows:
  c32 G->r 0.0265 -> 0.0373 ms (ratio 1.406), c32 r->G 0.0295 -> 0.0392 ms
  (1.332), c64 G->r 0.0330 -> 0.0426 ms (1.292), c64 r->G 0.0359 -> 0.0436
  ms (1.214). All 27^3 rows are faster or equal: 1T ratios 0.577-0.643,
  8T ratios 0.539-1.001 (the single >1 row is 8T c32 27^3 bands=2 G->r,
  0.0283 -> 0.0283 ms, ratio 1.001, within noise). Slowest 27^3 shape:
  8T c32 bands=2 G->r (1.001) and 8T c64 bands=2 G->r (0.883).

Model: deepseek/deepseek-v4p1-flash-1214

## Tables (`summary/summary.md`)

## lines base-vs-head-full-16

### 8T c64

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 16³ | G->r | 8 | 0.0329 | 0.0328 | 0.995 | 1.01 | 0.000e+00 | 0,1,8,4096 |
| 16³ | r->G | 8 | 0.0361 | 0.0356 | 0.985 | 1.02 | 0.000e+00 | 0,1,8,4096 |
### 8T c32

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 16³ | G->r | 8 | 0.0260 | 0.0267 | 1.025 | 0.98 | 0.000e+00 | 0,1,8,4096 |
| 16³ | r->G | 8 | 0.0291 | 0.0296 | 1.016 | 0.98 | 0.000e+00 | 0,1,8,4096 |

## lines base-vs-head-full-27

### 1T c64

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 2 | 0.1620 | 0.1612 | 0.995 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.1871 | 0.1883 | 1.006 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.3241 | 0.3243 | 1.000 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.3776 | 0.3814 | 1.010 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.6516 | 0.6519 | 1.000 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.7589 | 0.7657 | 1.009 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 16 | 1.3125 | 1.3027 | 0.993 | 1.01 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 1.5212 | 1.5293 | 1.005 | 0.99 | 0.000e+00 | 0,1,8,4096 |
### 1T c32

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 2 | 0.1376 | 0.1374 | 0.999 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.1572 | 0.1572 | 1.000 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.2741 | 0.2744 | 1.001 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.3145 | 0.3145 | 1.000 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.5481 | 0.5491 | 1.002 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.6294 | 0.6293 | 1.000 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 16 | 1.1009 | 1.1017 | 1.001 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 1.2610 | 1.2612 | 1.000 | 1.00 | 0.000e+00 | 0,1,8,4096 |
### 8T c64

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 1 | 0.0820 | 0.0803 | 0.979 | 1.02 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 1 | 0.0932 | 0.0926 | 0.994 | 1.01 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 2 | 0.0353 | 0.0353 | 1.001 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.0382 | 0.0383 | 1.003 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.0596 | 0.0597 | 1.001 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.0655 | 0.0657 | 1.003 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.1100 | 0.1106 | 1.005 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.1221 | 0.1227 | 1.004 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 16 | 0.1996 | 0.1999 | 1.002 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 0.2259 | 0.2278 | 1.008 | 0.99 | 0.000e+00 | 0,1,8,4096 |
### 8T c32

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 1 | 0.0687 | 0.0687 | 0.999 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 1 | 0.0784 | 0.0785 | 1.002 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 2 | 0.0281 | 0.0277 | 0.988 | 1.01 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.0302 | 0.0305 | 1.009 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.0475 | 0.0482 | 1.015 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.0519 | 0.0528 | 1.019 | 0.98 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.0868 | 0.0879 | 1.013 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.0962 | 0.0972 | 1.010 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | G->r | 16 | 0.1577 | 0.1589 | 1.007 | 0.99 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 0.1781 | 0.1800 | 1.010 | 0.99 | 0.000e+00 | 0,1,8,4096 |

## lines head-full-vs-selected-16

### 8T c64

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 16³ | G->r | 8 | 0.0330 | 0.0426 | 1.292 | 0.77 | 0.000e+00 | 0,1,8,4096 |
| 16³ | r->G | 8 | 0.0359 | 0.0436 | 1.214 | 0.82 | 3.103e-17 | 0,1,8,4096 |
### 8T c32

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 16³ | G->r | 8 | 0.0265 | 0.0373 | 1.406 | 0.71 | 0.000e+00 | 0,1,8,4096 |
| 16³ | r->G | 8 | 0.0295 | 0.0392 | 1.332 | 0.75 | 2.998e-08 | 0,1,8,4096 |

## lines head-full-vs-selected-27

### 1T c64

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 2 | 0.1643 | 0.1009 | 0.614 | 1.63 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.1887 | 0.1126 | 0.597 | 1.68 | 7.941e-18 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.3301 | 0.1987 | 0.602 | 1.66 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.3795 | 0.2220 | 0.585 | 1.71 | 1.041e-17 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.6671 | 0.3950 | 0.592 | 1.69 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.7669 | 0.4428 | 0.577 | 1.73 | 1.041e-17 | 0,1,8,4096 |
| 27³ | G->r | 16 | 1.3298 | 0.7907 | 0.595 | 1.68 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 1.5300 | 0.8835 | 0.577 | 1.73 | 1.041e-17 | 0,1,8,4096 |
### 1T c32

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 2 | 0.1374 | 0.0883 | 0.643 | 1.56 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.1574 | 0.0980 | 0.623 | 1.61 | 4.657e-09 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.2747 | 0.1721 | 0.627 | 1.60 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.3142 | 0.1918 | 0.611 | 1.64 | 5.521e-09 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.5491 | 0.3388 | 0.617 | 1.62 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.6301 | 0.3789 | 0.601 | 1.66 | 5.521e-09 | 0,1,8,4096 |
| 27³ | G->r | 16 | 1.1048 | 0.6720 | 0.608 | 1.64 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 1.2617 | 0.7531 | 0.597 | 1.68 | 7.081e-09 | 0,1,8,4096 |
### 8T c64

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 1 | 0.0805 | 0.0470 | 0.584 | 1.71 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 1 | 0.0924 | 0.0499 | 0.539 | 1.85 | 7.785e-18 | 0,1,8,4096 |
| 27³ | G->r | 2 | 0.0358 | 0.0316 | 0.883 | 1.13 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.0385 | 0.0331 | 0.860 | 1.16 | 7.941e-18 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.0605 | 0.0499 | 0.825 | 1.21 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.0659 | 0.0512 | 0.777 | 1.29 | 1.041e-17 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.1112 | 0.0866 | 0.778 | 1.28 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.1230 | 0.0886 | 0.720 | 1.39 | 1.041e-17 | 0,1,8,4096 |
| 27³ | G->r | 16 | 0.2019 | 0.1493 | 0.740 | 1.35 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 0.2273 | 0.1616 | 0.711 | 1.41 | 1.041e-17 | 0,1,8,4096 |
### 8T c32

| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 27³ | G->r | 1 | 0.0686 | 0.0406 | 0.591 | 1.69 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 1 | 0.0785 | 0.0436 | 0.555 | 1.80 | 4.657e-09 | 0,1,8,4096 |
| 27³ | G->r | 2 | 0.0283 | 0.0283 | 1.001 | 1.00 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 2 | 0.0309 | 0.0301 | 0.972 | 1.03 | 4.657e-09 | 0,1,8,4096 |
| 27³ | G->r | 4 | 0.0483 | 0.0452 | 0.937 | 1.07 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 4 | 0.0534 | 0.0469 | 0.879 | 1.14 | 5.521e-09 | 0,1,8,4096 |
| 27³ | G->r | 8 | 0.0878 | 0.0769 | 0.876 | 1.14 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 8 | 0.0974 | 0.0813 | 0.834 | 1.20 | 5.521e-09 | 0,1,8,4096 |
| 27³ | G->r | 16 | 0.1594 | 0.1371 | 0.860 | 1.16 | 0.000e+00 | 0,1,8,4096 |
| 27³ | r->G | 16 | 0.1810 | 0.1476 | 0.815 | 1.23 | 7.081e-09 | 0,1,8,4096 |
