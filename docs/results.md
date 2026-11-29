# Result layout and metadata

The layout and vocabulary follow
[tenferro-benchmark](https://github.com/tensor4all/tenferro-benchmark) (`docs/results.md` there):
`suite_id` names the workload, `target_profile` the hardware it ran on, a run is a timestamped
directory with a `run.yaml`, and the human-facing pages are generated from explicitly selected runs
into `result/<target_profile>/...` next to a machine-readable `.summary.json`.

## Target profiles

Declared in [`benchmarks/profiles.yaml`](../benchmarks/profiles.yaml):

- `zen3plus-cpu` (maintained): the AMD Ryzen 9 6900HX laptop (Zen 3+, 8 cores / 16 threads, one
  16 MiB L3), Linux under WSL2, shared with other work. Its timings are development measurements
  (protocol §9).

A run names its profile with `--profile` or `$BENCHMARK_TARGET_PROFILE`.

## Suites

| `suite_id` | Declaration | What it measures |
| --- | --- | --- |
| `cpu/accuracy` | [`benchmarks/cpu/accuracy.yaml`](../benchmarks/cpu/accuracy.yaml) | every arm's `eval` on the input sets R, B and W, scored against the oracle (protocol §3 to §5) |
| `cpu/timing` | [`benchmarks/cpu/timing.yaml`](../benchmarks/cpu/timing.yaml) | ns/call of the timed loops, throughput and latency, suites A and B (protocol §6, [timing policy](timing-policy.md)) |

tenferro-benchmark's suites are all timing suites; the accuracy suite has no counterpart there and
follows the same layout. Its "backends" are this campaign's arms
([arm contract](arm-contract.md)); each arm's documented values at special inputs are declared in
`benchmarks/contracts/<arm>.yaml` and the explained mapping-check cells in
`benchmarks/mapping-notes.yaml`.

## Runs

```text
data/results/<target_profile>/<suite_id>/<timestamp>/run.yaml
data/results/zen3plus-cpu/cpu/accuracy/20261129_142308/run.yaml
data/results/zen3plus-cpu/cpu/timing/<timestamp>/run.yaml
```

`<timestamp>` is the UTC start of the run (`YYYYMMDD_HHMMSS`); `scripts/new_run.py --suite <id>`
prints a new one. `run.yaml` (schema [`schemas/benchmark-run.schema.json`](../schemas/benchmark-run.schema.json))
records the profile, suite and suite file, the measured tenferro-sci-rs commit and whether its
checkout was dirty, the campaign commit, the host (CPU, platform, SMT siblings, L3 domains), the
run's kind and status (`result`, `dry-run`, `superseded`) and which files are its records. It is
written once, when the run directory is made (`scripts/run_eval.py`, `scripts/time_suite.py plan`).

Unlike tenferro-benchmark, `run.yaml` also names the campaign commit: the manifests already record
it per invocation, and a run here spans several invocations and commits (accuracy runs add
manifests; timing runs add attempts).

What a run directory holds:

| | accuracy run | timing run |
| --- | --- | --- |
| committed | `run.yaml`; `manifest*.json` (one per `run_eval.py`/`eval_delta.py` invocation: arms, build-info, binary SHA-256, every output's SHA-256); `reused.json`, `index.json`; `score*/` (`score.json`, the generated `tables.md`, `summary.md`, `max-*.md`) | `run.yaml`; `plan.json`; `arrays/` (per-arm arrays with inputs left out); `suite-<S>/chunk-<KKK>/attempt-<N>/` (one JSON per cell and `chunk.json` with the isolation record); `suite-<S>/reports/` (a gate's reports); `analysis/` |
| not committed | `eval/`, `eval-<pin>/`, `delta/`: the raw outputs (tens of GB; links into earlier runs where an output did not change) | dry runs' `raw/` |

### Runs migrated from the earlier layout

Until 2026-11-29 the runs were `runs/<id>/`. They moved unchanged (the raw outputs on disk, their
links rewritten; [worklog](worklogs/2026-11-29-layout-restructure.md)); each `run.yaml` keeps
`legacy_run_id`, and `scripts/benchlib/layout.py` resolves the `runs/<id>/...`, `inputs/...`,
`oracle/...` and `arms/...` paths the older manifests record.

| `legacy_run_id` | run directory | |
| --- | --- | --- |
| `2026-11-28-eval-b` | `data/results/zen3plus-cpu/cpu/accuracy/20261128_082324` | Rust arms, pin 8560122 |
| `2026-11-28-eval-c` | `data/results/zen3plus-cpu/cpu/accuracy/20261128_092902` | C/C++/Fortran, GSL, Df64 multiprecision arms |
| `2026-11-28-eval-d` | `data/results/zen3plus-cpu/cpu/accuracy/20261128_220204` | Julia and SciPy arms |
| `2026-11-29-eval-e` | `data/results/zen3plus-cpu/cpu/accuracy/20261129_051234` | pin c4f6c2e, set W |
| `2026-11-29-eval-f` | `data/results/zen3plus-cpu/cpu/accuracy/20261129_100922` | pin d34c317 |
| `2026-11-29-eval-g` | `data/results/zen3plus-cpu/cpu/accuracy/20261129_142308` | pin b26ba74 (the latest accuracy run) |
| `2026-11-29-time-h-dry` | `data/results/zen3plus-cpu/cpu/timing/20261129_152435` | dry run (cost estimate, not a result) |
| `2026-11-29-time-h` | `data/results/zen3plus-cpu/cpu/timing/20261129_195047` | first formal plan, superseded (no attempt counts) |

## Inputs and the oracle

tenferro-benchmark keeps its problem instances in `data/instances/`. Here the instances are the
input sets, and the oracle records are their reference values; neither has a counterpart there:

| path | committed | generated (gitignored) |
| --- | --- | --- |
| `data/instances/` | `manifest.json` (every file of R, B and W with its SHA-256), `switch_points.yaml`, `timing-arrays.json` | `R/`, `B/`, `W/` (raw little-endian binary64), `T/` (the timed arrays), `v1-d072559/`, `v2-c6a6284/` (earlier versions) |
| `data/oracle/` | `manifest.json` (every record file's SHA-256), `mpfr-report.{json,md}`, `cost-sample.json` | `R/`, `B/`, `W/` (`.npy` records), earlier versions |

The generators (`scripts/gen_inputs.py`, `gen_w.py`, `gen_timing_arrays.py`, `scripts/oracle.py`)
refuse a dirty checkout, so each manifest names the commit that wrote the data.

## Pages

Latest human-facing pages are under `result/<target_profile>/cpu/`; the README lists them in a
table generated by `scripts/generate_readme_results.py` (checked by `tests/test_readme_results.py`).

| page | made by | from |
| --- | --- | --- |
| `accuracy.md` + `accuracy.summary.json` | `scripts/publish_results.py accuracy --run <accuracy run>` | the run's `score/score.json` |
| `timing.md` + `timing.summary.json` | `scripts/publish_results.py timing --run <timing run>` | the run's `analysis/` (`scripts/analyze_timing.py`) |
| `specials_before_after.md`, `specials_gate.md` (+ `.json`) | `scripts/specials_before_after.py`, `scripts/specials_gate.py` | the latest accuracy run (the pins' outputs on identical inputs) |
| `xsf_vs_specials.md`, `scipy_vs_xsf.md` (+ `.json`) | `scripts/xsf_vs_specials.py`, `scripts/scipy_vs_xsf.py` | the runs of 2026-11-28 (pin 8560122, B version 1) |
| `mapping_check_*.md`, `mapping_controls_*.md` (+ `.json`) | `scripts/check_mapping.py` | the arm binaries and the oracle at the commit each page names |

`publish_results.py --check` re-renders every `.summary.json` page of the maintained profiles from
the run it names and fails on a byte difference. The diagnostic pages are each generated by their
script from the run or binaries their header names; they have no suite declaration and no
summary sidecar (as in tenferro-benchmark), and their `.json` is the script's full output.
Historical versions of a page are in git history.

The summaries' schemas are [`schemas/accuracy-summary.schema.json`](../schemas/accuracy-summary.schema.json)
(one row per function, order, type and arm: the maximum over the sets in protocol §5's units, the
class and contract mismatch counts) and [`schemas/timing-summary.schema.json`](../schemas/timing-summary.schema.json)
(tenferro-benchmark's summary rows, with the 95 % bootstrap interval in place of the IQR).
