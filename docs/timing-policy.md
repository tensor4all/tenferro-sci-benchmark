# Timing policy

This page states how the timing suite of [protocol §6](protocol.md#6-timing) is run on a host:
what is timed, how a chunk is isolated, which attempts count, and what is checked. It applies to
every timing run (`data/results/<target_profile>/cpu/timing/<timestamp>/`); the accuracy runs are
not timed. `scripts/time_suite.py` enforces it and `scripts/analyze_timing.py` reads it back.

## What is timed

Evaluation only, as protocol §6 fixes it: inputs are loaded, outputs allocated and every arm
initialised before the clock starts; 0.5 s of time-based priming per cell, then 15 repetitions of
at least 0.2 s; the statistic is the median ns/call with a 95 % bootstrap interval. Throughput sums
the results into an opaque accumulator, latency chains the calls through a mask the compiler cannot
see. Every timed array is a subset of the accuracy inputs, and the outputs of the timed loop are
compared with the accuracy run's outputs bit for bit (a differing cell is discarded and listed).

The cell list (arms, orders, regimes, modes) is declared in
[`benchmarks/cpu/timing.yaml`](../benchmarks/cpu/timing.yaml) and turned into a plan of chunks of
about 15 minutes by `scripts/time_suite.py plan`. A plan names the campaign commit, the binaries'
and arrays' SHA-256 and the expected output hash of every cell.

## Isolation

A chunk is one process. It is evidence only when nothing else used the core it ran on:

1. **One CPU.** The process is pinned to exactly one CPU: its affinity mask
   (`os.sched_getaffinity`) holds one CPU. `time_suite.py run` refuses to start otherwise.
   The plain way is `taskset -c <cpu> ...`; an isolation gate may pin it instead.
2. **Its SMT siblings idle.** The other hardware threads of that core
   (`/sys/devices/system/cpu/cpu<cpu>/topology/thread_siblings_list`) run nothing.
3. **The machine quiet.** No build, test or other measurement runs meanwhile; the rest of the
   machine stays below one busy CPU in total.

Choose the CPU once per host and keep everything else off it and its siblings for the whole
suite: run builds, tests and your own shell on other cores (`taskset -c <other cores>` or the
host's own partitioning). Build every arm before the first chunk; a build started during a suite
lands on whatever core the scheduler picks.

### The isolation self-check

Without an external gate, the chunk checks its own isolation from the kernel's per-CPU counters
(`/proc/stat`) and records it in its `chunk.json` under `isolation.self_check`
(`scripts/benchlib/isolation.py`):

| when | measured | limit |
| --- | --- | --- |
| a 2 s window before the chunk | the CPU busy; its siblings busy; the other CPUs busy in total | 0.05; 0.05; 1.0 CPU |
| over the chunk | time the CPU spent on anything but this process and its children, as a fraction of the wall time; the siblings busy; the other CPUs in total | 0.03; 0.03; 1.0 CPU |
| a 2 s window after the chunk | as before | as before |

The verdict is CLEAN when every value is within its limit, else CONTAMINATED with the reasons.
If the window before the chunk is not quiet, the chunk does not start at all (exit status 75,
nothing written), so a busy machine costs no attempt number.

### An external isolation gate

A host may run each chunk under its own isolation gate: a wrapper that pins the process, keeps the
other work off the measured cores and judges the run afterwards. The chunk names the gate
(`--isolation-gate NAME`, or `$TIMING_ISOLATION_GATE`) and the path the gate writes its report to
(`--isolation-report <run>/suite-<S>/reports/chunk-<KKK>.attempt-<N>.json`). The report is a JSON
object; the repository reads only:

- `verdict`: required, CLEAN accepts;
- `exit`: when present, the process's exit status, which must be 0;
- `cmd`: when present, the command, which must contain `--suite S --chunk K --attempt N` of this
  very attempt.

With a gate, the gate's verdict decides; the chunk still records its affinity and the quiet window
before the chunk, and the self-check over the chunk, next to it. `time_suite.py commands --wrap
'<gate prefix with {report}>' --gate NAME` prints the wrapped commands.

### Where the verdict is recorded

Per attempt, in `suite-<S>/chunk-<KKK>/attempt-<N>/chunk.json`: the CPU, its siblings, the gate's
name and report path (if any) and the self-check. The run's `run.yaml` names this policy and where
the records are; `analyze_timing.py` lists, for every chunk, the attempt it used and why every other
attempt was rejected.

## Which attempts count

- An attempt is one execution of one chunk (`--attempt N`). It is **never overwritten**: a rerun is
  attempt N + 1.
- An attempt counts when it is complete (every cell of the chunk present, `chunk.json` complete)
  and its isolation verdict is CLEAN. Per chunk the latest such attempt is used.
- A CONTAMINATED, failed or interrupted chunk is simply run again as the next attempt
  (`time_suite.py commands` prints exactly the chunks still missing); the suite stays valid.
- Suite B repeats suite A (the A/A replicate of protocol §6). If the median A/A ratio over all cells
  is outside [0.97, 1.03], or more than 5 % of the cells are outside [0.90, 1.10], the run is
  INCONCLUSIVE and both suites are rerun completely, never in part.
- The reported value is suite A's median.

## Checks before a chunk starts

`time_suite.py run` refuses a formal chunk unless:

- the checkout is clean and the measured code (`CODE_PATHS` in `scripts/time_suite.py`: the driver,
  `scripts/benchlib`, the input and array manifests, the arms' sources, the pin) is the same as at
  the plan's campaign commit (later commits of results or worklogs do not invalidate a plan);
- every arm binary and every timed array has the SHA-256 the plan recorded;
- the process is pinned to one CPU, and (without a gate) the window before is quiet;
- the attempt directory does not exist yet.

## A host without a gate

```sh
# once: build every arm (README, "Building the arms"), then plan
uv run --python 3.12 python -I scripts/time_suite.py plan --run <timing run> --eval-run <accuracy run> \
    --cost-from <dry-run suite directory>
# per suite, the chunks still missing, each pinned to the chosen CPU
uv run --python 3.12 python -I scripts/time_suite.py commands --run <timing run> --suite A --cpu <cpu>
# run the printed lines one after another; then
uv run --python 3.12 python -I scripts/time_suite.py status --run <timing run>
uv run --python 3.12 python -I scripts/analyze_timing.py --run <timing run>
```

## Verification

`uv run --python 3.12 python -I -m pytest tests/test_isolation.py tests/test_time_suite.py
tests/test_analyze_timing.py`: the counters and the verdict on synthetic `/proc/stat` snapshots, the
refusal without a single-CPU affinity, the generic and wrapped commands, which attempt counts (gate
report, self-check, an attempt recorded before this policy, an interrupted one), the bootstrap and
the A/A gate at its edges.
