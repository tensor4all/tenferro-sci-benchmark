# 2026-12-05: issue #15 hypergeometric v2 mid-size campaign, second rerun

Campaign commit: `026ba05`. The measured `specials` source is pinned to
`dedca63d58b01db4e97de7bdbe70efadd478b8f2` (`pins/tenferro-sci-rs.rev`), the head of
tenferro-sci-rs PR #115 after the fixes for the large-parameter `hyp2f1` failures that the first
rerun (`2026-12-05-hypergeometric-v2-mid-size-rerun.md`, pin `ade47da`) left. The harness is
unchanged since that rerun; the three campaign manifests of `7b0f820` moved to
`runs/campaign-7b0f820/` (`64d44d3`), because this campaign regenerates them. All 12 declared arms
were rebuilt from the campaign commit.

## Inputs and oracle

The inputs and the timing arrays were regenerated at the campaign commit with the fixed seed. Every
file checksum in `instances-manifest.json` and `timing-arrays-manifest.json` matches the archived
manifests of `7b0f820`; the instance manifests differ only in the campaign commit. The oracle was
recomputed: its precision histograms, unresolved counts and failures match `7b0f820` file for file,
and the output checksums differ through the per-point Arb time (`t_arb`) stored in each record. The
before and after results of `specials` are therefore on the same points and the same reference
values.

As in the first rerun, the boundary set B is generated from thresholds written for the `343de70`
source; the routing thresholds `specials` added since are not in it yet.

## Accuracy and timing

The accuracy run completed 186 arm/input files without file-level failures; the boundary-point
isolation records are in its run manifest. The timing plan selected 183 cells and excluded three
outside declared arm domains.

The first timing invocation was refused by the runner before any cell was timed: the job had been
given eight CPUs, and the runner requires affinity to exactly one. No attempt directory was
written and its host report is not kept. The formal attempt 1 then ran on one CPU under the host's
isolation gate; its report is `CLEAN`, the command exited 0, and all 183 cells passed their checks.

The run records are in:

- `data/hypergeometric-v2/instances-manifest.json`
- `data/hypergeometric-v2/timing-arrays-manifest.json`
- `data/hypergeometric-v2/oracle-manifest.json`
- `data/hypergeometric-v2/runs/accuracy-026ba05/` (`score/summary.md`)
- `data/hypergeometric-v2/runs/timing-026ba05/` (`attempt-001/timing-summary.md`)

## Commands

Run from the campaign commit; the host's job wrapper is recorded in the isolation report
(`runs/timing-026ba05/ai-run-attempt-001.json`). The pin was not yet on GitHub when the campaign
ran, so `extern/tenferro-sci-rs` fetched it from a local checkout of the PR branch before
`TENFERRO_SCI_RS_UPDATE=1 scripts/setup_extern_deps.sh` checked it out:

```text
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2.py
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2_timing_arrays.py
uv run --python 3.12 python -I scripts/oracle_hypergeometric_v2.py --workers 6
scripts/build_hypergeometric_v2_arms.sh
uv run --python 3.12 python -I scripts/run_hypergeometric_v2_eval.py --run data/hypergeometric-v2/runs/accuracy-026ba05 --jobs 6 --timeout 1800 --point-timeout 10
uv run --python 3.12 python -I scripts/score_hypergeometric_v2.py --run data/hypergeometric-v2/runs/accuracy-026ba05
uv run --python 3.12 python -I scripts/plan_hypergeometric_v2_timing.py --eval-run data/hypergeometric-v2/runs/accuracy-026ba05 --run data/hypergeometric-v2/runs/timing-026ba05
uv run --python 3.12 python -I scripts/time_hypergeometric_v2.py --run data/hypergeometric-v2/runs/timing-026ba05 --attempt 1
```

The numerical tables are in the generated score and timing artifacts; this worklog does not copy
them. Raw inputs, oracle arrays, arm outputs and timing arrays remain ignored by Git; their
checksums and references are in the committed manifests and plans.
