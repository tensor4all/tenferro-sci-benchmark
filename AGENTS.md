# Agent workflow

Rules for anyone, human or agent, who changes this repository or runs its benchmarks. They
complement the shared tensor4all agent rules
(<https://github.com/tensor4all/tensor4all-agent-rules>, `rules/benchmark/*` and the
*Performance-Gated Experiment Protocol* of `rules/common/performance.md`), which apply in full.

## Read first

1. [`docs/protocol.md`](docs/protocol.md): everything a result depends on, declared before the
   first run. Results never change it; a change of substance is a new protocol version, and runs of
   different versions are not compared.
2. [`docs/arm-contract.md`](docs/arm-contract.md): what an arm is and how it is built.
3. [`docs/timing-policy.md`](docs/timing-policy.md) before running anything timed.
4. [`docs/results.md`](docs/results.md): where runs, records and pages live.
5. The latest worklog under [`docs/worklogs/`](docs/worklogs/).

## Result source of truth

- Generated pages live under `result/<target_profile>/...` and are generated from explicitly
  selected runs (`scripts/publish_results.py`, the diagnostic scripts). Never type a number into a
  page, the README or an overview document; the README's results table is generated
  (`scripts/generate_readme_results.py`) and holds links only.
- A run directory (`data/results/<target_profile>/<suite_id>/<timestamp>/`) is a record: its
  `run.yaml` and manifests are written once and never rewritten. A timing attempt is never
  overwritten; a rerun is the next attempt.
- Every number comes with the run it was taken from. A page that cannot be re-derived from its run
  (`publish_results.py --check`) is stale.

## Pins and checkouts

- The measured revision is `pins/tenferro-sci-rs.rev`, written by `scripts/pin.sh` from a clean
  checkout (resolved from git, never typed).
- The `specials` arm builds only from `extern/tenferro-sci-rs`, a clean clone at exactly the pin,
  made and verified by `scripts/setup_extern_deps.sh`. Do not point a build at another checkout,
  and do not edit or commit in the measured repository while a run is in flight.
- Third-party sources are fetched by each arm's `build.sh` into `extern/deps/<name>/`, checked
  against the SHA-256 or commit pinned in the script; nothing fetched is executed except the
  library's own build system. Record every source, version, licence and hash in `build-info.json`.

## Arms

- Every arm, including `specials`, is its own executable with the command line of the arm
  contract. GPL and LGPL libraries (GSL, MPFR, Arb, glibc, libquadmath) are built as separate
  executables and are never linked into a tenferro crate. No arm's code is read for porting.
- Accuracy is scored centrally (`scripts/score.py` against `data/oracle/`), never inside an arm.
- An arm's documented special values are declared in `benchmarks/contracts/<arm>.yaml` with the
  documentation's source; a mapping-check failure caused by the library itself is explained in
  `benchmarks/mapping-notes.yaml` with the evidence.
- Build from a committed checkout (`scripts/build_arms.sh`): the build records the campaign commit
  and whether it was dirty, and `scripts/run_eval.py` refuses an arm built from a dirty checkout.

## Running

- Accuracy runs (`scripts/run_eval.py`, `eval_delta.py`, `link_reused.py`, `score.py`) are not
  timed and may run several arm processes in parallel; the campaign's budget is at most 6 parallel
  processes (`--jobs`), and the scripts refuse more.
- Timing follows [`docs/timing-policy.md`](docs/timing-policy.md): one chunk at a time, pinned to
  one isolated CPU, its SMT siblings idle, the machine quiet; build everything first; keep your own
  shell, builds and tests off the measured core and its siblings; an attempt counts only with a
  CLEAN isolation verdict. A discarded attempt stays discarded: rerun it as the next attempt, never
  edit it.
- Generators (`scripts/gen_inputs.py`, `gen_w.py`, `gen_timing_arrays.py`, `scripts/oracle.py`)
  and plans refuse a dirty checkout; commit first.
- Heavy jobs: the full oracle is hours of CPU and about 1.5 GB per worker; an accuracy run of every
  arm on R is up to about 8 GB of outputs per run and minutes to hours of CPU (mpfr106 and
  boost-cpp_double_double dominate; see the worklogs for measured costs).

## Target profiles

`benchmarks/profiles.yaml` declares the profiles; `suite_id` never encodes hardware.

### `evo2-zen5-16c-smt-off`

The target profile of the `minimize` and `interpolate` suites: evo2 (16 logical CPUs, SMT off in
firmware), boost off, performance governor. Everything runs through Slurm, one cell per exclusive
job (`scripts/evo2/`), pinned to CPU 8; nothing is measured on the login shell and results stay
outside worker slots until they are copied in to be published.

### `zen3plus-cpu`

AMD Ryzen 9 6900HX laptop (Zen 3+, 8 cores, 16 threads, SMT pairs (0,1) ... (14,15), one 16 MiB L3
shared by all cores), Linux under WSL2, shared with other work. Its timings are development
measurements (protocol §9).

- The timing chunks are pinned to CPU 8; its SMT sibling 9 stays idle. Builds, tests and other
  sessions keep to CPUs 0–7 while a suite runs.
- The host runs measurements through a local isolation gate that pins the chunk, keeps other jobs
  off CPUs 8–15 and writes a JSON report with a `verdict`. Print its commands with
  `scripts/time_suite.py commands --suite A --wrap '<the gate's command prefix with {report}>' --gate <its name>`;
  without it, `--cpu 8` prints the plain `taskset` form and the chunk's own self-check decides.

## Worklogs

Each workstream records what was done, the decisions taken and the open points in
`docs/worklogs/YYYY-MM-DD-<topic>.md` (one file per workstream). A worklog records what happened; it
is not rewritten later except to add a correction marked as such. Pre-run notes (a definition or
decision written before the run whose data is kept) are committed before that run.

## Useful checks

```sh
uv run --python 3.12 python -I -m pytest                          # unit tests, declarations, records, pages
uv run --python 3.12 python -I -m pytest tests/harness            # after scripts/build_arms.sh --selftests and the SciPy arm
uv run --python 3.12 python -I scripts/publish_results.py --check # pages re-derived from their runs
uv run --python 3.12 python -I scripts/generate_readme_results.py --check
(cd src/harness && cargo test --release)                          # the Rust harness
```
