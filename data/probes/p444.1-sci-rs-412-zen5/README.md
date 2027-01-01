# p444.1 tenferro-sci-rs#412 quiet Zen 5 row (evo2)

One-off paired diagnostic for tenferro-sci-rs PR #412 / issue #410: the
`einsum_into` conjugated fast ASCII binary-dot path on a quiet Zen 5 host
(evo2, `EVO-X2`, AMD RYZEN AI MAX+ 395).

- BEFORE (base main, parent of the #412 squash merge):
  `c0dc690561c7ebba440fdfb0e65164b790d56b97`
- AFTER (PR #412 head, squash commit on main `a9151da63cc774a0d26803608116183f5c7d6e09`
  has the same tree `d6c267c7446651ccb627772670d99ea6c1567910`):
  `14b318f3c0b0e056f74145cdc8c684f0d8af501d`

References:

- https://github.com/tensor4all/tenferro-sci-rs/issues/410
- https://github.com/tensor4all/tenferro-sci-rs/pull/412

## Requirement and threshold

Issue #410 acceptance: `einsum_into` with conj on `A 400x12, B 400x4` and
`A 400x60, B 400x60` is within 10 % of `dot_general_into` with conj, at 1 and
4 threads. PR #412's timing rows compare `einsum_into` conj against
`dot_general_into` conj on minisforum (loaded i9): 1.061 at 1T and 1.065 at
4T on the small product. This probe measures the small product on evo2 with
three modes on each side plus a direct reference:

- `before_conj` / `after_conj`: `einsum_into("ki,kj->ij", conj=[Yes, No], Dest::overwrite)`
- `before_plain` / `after_plain`: `einsum_into("ki,kj->ij", default options, Dest::overwrite)`
- `ref_conj`: `dot_general_read_into_accum` with `lhs_conj = true`

so it reports both the brief's conjugated/plain ratio and the issue's
conjugated/`dot_general` ratio.

## Shape and protocol

- Product: `A 400x12`, `B 400x4`, c64, spec `ki,kj->ij`, lhs conjugated,
  `Dest::overwrite`. Probe source `einsum_conj_probe.rs`.
- One job per thread count on evo2 (`perf`, `--exclusive`, class B):
  1T `taskset -c 0`, 4T `taskset -c 0-3`; observer CPUs 8-15.
- Arms alternate symmetrically over 5 arms, mirrored on even rounds, 4 outer
  rounds = 8 separate process launches per cell and arm; per-launch timing is
  the median of 2000 per-call samples (warmup 100); table value is the median
  over launches.
- Idle gate before and after each launch: `BENCHMARK_IDLE_WINDOW_SECONDS=3`,
  `BENCHMARK_IDLE_MAX_BUSY=0.05`.
- Every pass records host, CPU set, observer CPUs, MHz samples
  (median/p5/p95), nproc, thread-limit env vars as SET/UNSET,
  `Cpus_allowed_list`, exact command, allocation counts, max abs difference
  and the sha256 of both binaries.
- Work folder on evo2: `~/work/p444.1-sci-rs-412-zen5/` (results and logs
  stay there until harvested).

## Jobs

Submitted on evo2 from the work folder (class B: nice 20000 + 100 x minutes,
partition `perf`, `--exclusive`):

- `10868` `B-p444.1-build` (nice 23000, 30 min, builds both commits with `-j4`)
- `10869` `B-p444.1-cell-1t` (nice 22000, 20 min, `afterok:10868`)
- `10870` `B-p444.1-cell-4t` (nice 22000, 20 min, `afterok:10868,afterany:10869`)

At submission the class A job `10865` (`A-p441.2-t1`) was still running, so
all three class B jobs were pending (build: Resources; cells: Dependency).
Results and logs remain in `~/work/p444.1-sci-rs-412-zen5/` until harvest.
