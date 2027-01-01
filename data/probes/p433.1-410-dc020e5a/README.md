# p433.1 einsum_into with lhs conjugation before/after on evo2 (tenferro-sci-rs#410, head dc020e5a)

One-off paired diagnostic for tenferro-sci-rs#410 and #411:

- base (before): `3f04b999a242e6ba9f91d4c25d9035fc453bbb55`
- head (after): `dc020e5a40254b7a7f96b21d3114d0de25b0022e`
- merge commit of PR #411 (not measured):
  `78f863718f3a9e6517bd9398521c4d5eb76cc82f`

References:

- https://github.com/tensor4all/tenferro-sci-rs/issues/410
- https://github.com/tensor4all/tenferro-sci-rs/pull/411 (merged)

## Naming note

`tenferro-tensor` 0.19.1 has no `dot_general_into`. The direct reference arm
here uses `dot_general_read_into_accum` with
`DotGeneralAccumulation::overwrite(C64)` and `lhs_conj = true`.

## Cells

`einsum_conj_probe` (`ki,kj->ij`, lhs conjugated, C64) at two products and
two thread counts:

- products: `400x12x4` (iters 2000), `400x60x60` (iters 500), warmup 100.
- arms: `before` (base binary, `einsum_into` with lhs conj), `after` (head
  binary, `einsum_into` with lhs conj), `ref` (head binary,
  `dot_general_read_into_accum` with `lhs_conj = true`).
- 1T measured CPU 0, observer CPUs 8-15; 4T measured CPUs 0-3, observer CPUs
  8-15.
- 4 outer rounds of ABCCBA per product (8 pass medians per arm); pass medians
  are `time.median_ns / 1000` in microseconds.

## Host and jobs

Host `EVO-X2`: AMD RYZEN AI MAX+ 395 w/ Radeon 8060S, kernel
`7.0.0-44-generic`, `nproc=16`, `nproc_all=16` (SMT off), boost `0`, governor
`performance`, rustc `1.100.0`, cargo `1.100.0`. Slurm partition `perf`,
`--exclusive`.

Jobs (states from the scheduler record; `jobcomp.log`/`scontrol` was not
copied with the results):

- `10788` build: `COMPLETED`, exit `0:0`, 18:15:42-18:16:36 JST
- `10789` cell 1T: `COMPLETED`, exit `0:0`, 18:16:36-18:21:28 JST
- `10790` cell 4T: `COMPLETED`, exit `0:0`, 18:21:28-18:26:19 JST

Binaries (sha256): base `einsum_conj_probe`
`230c7b57cc625dd8fbd45a83a8253c216d792a2f80a686c439993e54c5d4c9dc`,
head `einsum_conj_probe`
`48c093a6fc64b13eff81fde611aeb2c3ca30bf9491ce9023a015992e11dc6199`.
Probe source sha256 (same on both sides, `build/bench-files.sha256`):
`98d96662c5473494a2aeb37094144c8028420e7306b4fd550e57ad1dc7601ff9`.
Helper scripts: `einsum_paired.py`
`b798b2c19d9d2a10a322812e6a889adf25f455f6cbb5f8e54cea9f2310055e93`
(matches `script_sha` in every `cell.json`), `build_paired.sh`
`b8d27b47c6e2cfe3eb4ae7deedc25f5aa48390a002e7bd3aa12055b54a155487`,
`run.sbatch`
`c46fbee68d0fb1d633d977cffcb16d7e92154db69f9e41141d81209e54463381`.

## Results (`summary.tsv`)

Medians are over the 8 pass medians per arm; p5-p95 are linear-interpolated
percentiles across those 8 pass medians. Alloc counts are per warmed call.

| threads | product | before us | after us | ref us | after/before | after/ref | allocs before/after/ref |
|---|---|---:|---:|---:|---:|---:|---|
| 1T | 400x12x4 | 11.250 | 4.660 | 3.335 | 0.4142 | 1.3973 | 115/25/0 |
| 1T | 400x60x60 | 150.975 | 134.333 | 132.636 | 0.8898 | 1.0128 | 115/25/0 |
| 4T | 400x12x4 | 15.444 | 8.540 | 7.270 | 0.5529 | 1.1746 | 115/25/0 |
| 4T | 400x60x60 | 80.372 | 65.946 | 64.158 | 0.8205 | 1.0279 | 149/40/15 |

**10 % gate (report-only):** after/ref `1.3973` (1T) and `1.1746` (4T) on
`400x12x4` **FAIL** the 10 % gate; after/ref `1.0128` (1T) and `1.0279` (4T)
on `400x60x60` pass. after/before improves on all four cells
(`0.4142`, `0.8898`, `0.5529`, `0.8205`). Max abs difference is 0 on every
pass.

Idle gate: each pass required the 3 s pre/post idle check on the measured CPUs
to report busy fraction <= 0.05. All 96 passes passed on `attempt == 1` (0
discarded attempts); the observed maximum was `idle_busy_before` = 0.0033 and
`idle_busy_after` = 0.0033.

Recorded CPU MHz per pass (from the pass JSONs): 1T mean 2000.0-2988.3 MHz
(max 2996.6), 4T mean 2000.0-2606.7 MHz (max 2994.7).

## Files

- `results/{1T,4T}/einsum_conj/dc020e5a/{400x12x4,400x60x60}/`: 96 pass
  JSON/stdout pairs (24 per cell/product); the two `cell.json` records live
  at `results/{1T,4T}/einsum_conj/dc020e5a/cell.json`. `argv` and build
  provenance paths sanitized from `/home/<user>/...` to `~/work/...`.
- `logs/`: `build-10788.log` and the three Slurm stdout logs, sanitized the
  same way.
- `jobs.tsv`: job ids, dependencies and states.
- `build/binaries.json`, `build/bench-files.sha256`: build provenance,
  sanitized.
- `summary.tsv`: per-cell medians, ratios, p5-p95 and alloc counts.

## Method scripts

The scripts already on this branch are the exact scripts that ran:
`einsum_conj_probe.rs`, `build_paired.sh`, `einsum_paired.py`, `run.sbatch`.
(`einsum_paired.py` keeps its recorded sha256; its docstring still names a
runner-template `summarize.py` that is not part of this probe.)
The work folder on evo2 was `~/work/p433.1-410-dc020e5a/` (results stayed
there, never in a slot).
