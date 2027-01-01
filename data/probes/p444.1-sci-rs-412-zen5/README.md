# p444.1 tenferro-sci-rs#412 quiet Zen 5 row (evo2)

One-off paired diagnostic for tenferro-sci-rs PR #412 / issue #410: the
`einsum_into` conjugated fast ASCII binary-dot path on a quiet Zen 5 host
(evo2, `EVO-X2`, AMD RYZEN AI MAX+ 395 w/ Radeon 8060S, nproc 16).

- BEFORE (base main, parent of the #412 squash merge):
  `c0dc690561c7ebba440fdfb0e65164b790d56b97`
- AFTER (PR #412 head, tree identical to squash commit `a9151da6` on main):
  `14b318f3c0b0e056f74145cdc8c684f0d8af501d`
- Binaries sha256 (einsum_conj_probe):
  - BEFORE `4232bcb5a6103c3e295b2579c2f9bb4cc5da0151b183f67d504f28c6252475f4`
  - AFTER  `008d12490d8091d04b155c51e532dfd5769f9556e1795590d98dfb86e5f6285d`

References:

- https://github.com/tensor4all/tenferro-sci-rs/issues/410
- https://github.com/tensor4all/tenferro-sci-rs/pull/412

## Shape and protocol

- Product: `A 400x12`, `B 400x4`, c64, spec `ki,kj->ij`, lhs conjugated,
  `Dest::overwrite`. Probe source `einsum_conj_probe.rs`.
- Arms: `before_conj` / `after_conj` (`einsum_into("ki,kj->ij", conj=[Yes, No],
  Dest::overwrite)`), `before_plain` / `after_plain` (same call, default options),
  `ref_conj` (`dot_general_read_into_accum` with `lhs_conj = true`).
- Two Slurm jobs on evo2 (`perf`, `--exclusive`, class B): 1T job `10869`
  pinned `taskset -c 0`, 4T job `10870` pinned `taskset -c 0-3`; observer CPUs
  `8-15`. Build job `10868` built both commits with `-j4`.
- Environment: plain env, all 9 thread-limit variables UNSET
  (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`,
  `RAYON_NUM_THREADS`, `RAYON_RS_NUM_THREADS`, `BLIS_NUM_THREADS`,
  `VECLIB_MAXIMUM_THREADS`, `NUMEXPR_NUM_THREADS`, `TENFERRO_NUM_THREADS`).
- Idle gate before and after each launch: `BENCHMARK_IDLE_WINDOW_SECONDS=3`,
  `BENCHMARK_IDLE_MAX_BUSY=0.05`; observed max busy 0.0000 (1T) and 0.0067 (4T).
- ABBA alternating launches: 5 arms in mirrored order on even rounds, 4 outer
  rounds = 8 separate process launches per cell and arm; each launch times
  2000 calls after 100 warmup calls; table value is the median over launches
  (per-launch value is the per-call median). 40 launches per cell.
- Host state: governor `performance`, boost `0`, max_freq 3000.0 MHz
  (`cpuinfo_max_freq`/`scaling_max_freq` 3000000 kHz).
- Work folder on evo2: `~/work/p444.1-sci-rs-412-zen5/` (results and logs
  harvested into this directory, paths sanitized to `~`).

## Results

### 1T (job 10869, taskset -c 0)

| arm | launches | median us | p5 us | p95 us | allocs | max_abs_diff | MHz median | MHz p5 | MHz p95 |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| before_conj | 8 | 4.7750 | 4.7400 | 4.7958 | 25 | 0.000e+00 | 2983.2 | 2000.0 | 2993.9 |
| after_conj | 8 | 3.7350 | 3.7035 | 3.7465 | 1 | 0.000e+00 | 2983.2 | 2000.0 | 2992.9 |
| before_plain | 8 | 3.7097 | 3.7000 | 3.7465 | 2 | 0.000e+00 | 2982.8 | 2000.0 | 2993.6 |
| after_plain | 8 | 3.7000 | 3.6900 | 3.7096 | 1 | 0.000e+00 | 2983.8 | 2000.0 | 2993.3 |
| ref_conj | 8 | 3.3200 | 3.3035 | 3.3330 | 0 | 0.000e+00 | 2985.8 | 2000.0 | 2994.0 |

MHz p5 is 2000.0 because the first two of eight frequency samples of a launch
are taken before the core ramps from its idle 2000 MHz to ~3 GHz.

### 4T (job 10870, taskset -c 0-3)

| arm | launches | median us | p5 us | p95 us | allocs | max_abs_diff | MHz median | MHz p5 | MHz p95 |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| before_conj | 8 | 8.5550 | 8.3725 | 8.9693 | 25 | 0.000e+00 | 2968.9 | 2000.0 | 2988.0 |
| after_conj | 8 | 7.6500 | 7.6331 | 7.8326 | 1 | 0.000e+00 | 2967.4 | 2000.0 | 2988.1 |
| before_plain | 8 | 7.6390 | 7.5736 | 7.7895 | 2 | 0.000e+00 | 2968.0 | 2000.0 | 2987.6 |
| after_plain | 8 | 7.6350 | 7.5205 | 7.9950 | 1 | 0.000e+00 | 2967.2 | 2000.0 | 2984.5 |
| ref_conj | 8 | 7.4398 | 7.2090 | 7.7940 | 0 | 0.000e+00 | 2968.7 | 2000.0 | 2986.1 |

## AFTER / BEFORE ratios and 10 % threshold verdict

Ordered worst ratio first (largest AFTER/BEFORE); the plain arm is the control
(the change touches the conjugated path). Issue #410 threshold: a ratio above
1.10 is a regression.

| row | ratio AFTER/BEFORE | verdict (> 1.10 is a regression) |
|---|---:|---|
| conjugated 4T | 0.8942 | within threshold: no regression (10.6 % faster) |
| conjugated 1T | 0.7822 | within threshold: no regression (21.8 % faster) |
| control plain 4T | 0.9995 | within threshold: unchanged |
| control plain 1T | 0.9974 | within threshold: unchanged |

Supplementary ratios (not the AFTER/BEFORE regression row):

| ratio | value | over 1.10 |
|---|---:|---|
| after_conj / after_plain 1T | 1.0095 | no |
| after_conj / after_plain 4T | 1.0020 | no |
| before_conj / before_plain 1T | 1.2872 | YES |
| before_conj / before_plain 4T | 1.1199 | YES |
| after_conj / ref_conj 1T | 1.1250 | YES (12.5 % over dot_general reference) |
| after_conj / ref_conj 4T | 1.0283 | no |

## Jobs

- `10868` `B-p444.1-build` — COMPLETED (exit 0, 30 min limit)
- `10869` `B-p444.1-cell-1t` — COMPLETED (exit 0, 20 min limit)
- `10870` `B-p444.1-cell-4t` — COMPLETED (exit 0, 20 min limit)

See `jobs.tsv`, `results/`, `logs/`, `summary.csv`, `summary.json`,
`binaries.json`.
