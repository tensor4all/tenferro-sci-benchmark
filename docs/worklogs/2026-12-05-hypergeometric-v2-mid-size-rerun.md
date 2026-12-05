# 2026-12-05: issue #15 hypergeometric v2 mid-size campaign, rerun after the fixes

Campaign commit: `7b0f820`. The measured `specials` source is pinned to
`ade47da7122fea177ddb35b17a0c7334f0725919` (`pins/tenferro-sci-rs.rev`), the head of
tenferro-sci-rs PR #115 after the fixes for the failures of the first mid-size campaign
(`2026-12-05-hypergeometric-v2-mid-size.md`, pin `343de70`). All 12 declared arms were rebuilt
from the campaign commit.

## Changes to the harness before this campaign

- Every arm is timed on the same points of a cell. The first campaign's plan left out each
  arm's points with a library error flag, so the arms were timed on different subsets: SciPy's
  `hyperu` cells kept 214 to 364 of 512 points, and the points left out were the slow ones.
  Flagged points are now timed, and the runner checks the timed flag count against the accuracy
  evaluation.
- The exception is a point on which the library panics: the Rust arms abort on a panic, so it
  cannot be timed. The plan leaves out exactly the points the accuracy evaluation records as
  panics, and records how many (`excluded_panics`; only mathru's `hyp2f1` has any). An
  intermediate attempt at `e330ca7` timed them and failed five mathru cells; it was not kept.
- The Df64 scorer returned NaN, which the summaries dropped, where an output is so far above the
  oracle that its scaled words overflow. It is now an infinite error.
- The protocol states the timing isolation requirement without naming a host tool.
- The three campaign manifests of `3f5ba72` moved to `runs/campaign-3f5ba72/`, because this campaign
  regenerates them.

## Inputs and oracle

The inputs and the timing arrays were regenerated at the campaign commit with the fixed seed. They
are byte-identical to those of `3f5ba72`: every file checksum in `instances-manifest.json` and
`timing-arrays-manifest.json` matches the archived manifest. The oracle was recomputed. Its
precision histograms, unresolved counts and failures match `3f5ba72` file for file; the output
checksums differ only through the per-point Arb time stored in each record. The before and after
results of `specials` are therefore on the same points and the same reference values.

The boundary set B is generated from thresholds written in `scripts/gen_hypergeometric_v2.py`
for the `343de70` source. The routing thresholds `specials` added since (for example
`max(abs(a), abs(b), abs(c)) = 20` and `0.9 < x < 1` for f64 `hyp2f1`) are not in it yet; the
full campaign regenerates B for its pin.

## Accuracy and timing

The accuracy run completed 186 arm/input files without file-level failures; the boundary-point
isolation records are in its run manifest. The timing plan selected 183 cells and excluded three
outside declared arm domains. The formal attempt ran on one CPU under the host's isolation gate;
its report is `CLEAN`, the command exited 0, and all 183 cells passed their checks.

The run records are in:

- `data/hypergeometric-v2/instances-manifest.json`
- `data/hypergeometric-v2/timing-arrays-manifest.json`
- `data/hypergeometric-v2/oracle-manifest.json`
- `data/hypergeometric-v2/runs/accuracy-7b0f820/` (`score/summary.md`)
- `data/hypergeometric-v2/runs/timing-7b0f820/` (`attempt-001/timing-summary.md`)

## Commands

Run from the campaign commit; the host's job wrapper is recorded in the isolation report
(`runs/timing-7b0f820/ai-run-attempt-001.json`):

```text
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2.py
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2_timing_arrays.py
uv run --python 3.12 python -I scripts/oracle_hypergeometric_v2.py --workers 6
scripts/build_hypergeometric_v2_arms.sh
uv run --python 3.12 python -I scripts/run_hypergeometric_v2_eval.py --run data/hypergeometric-v2/runs/accuracy-7b0f820 --jobs 6 --timeout 1800 --point-timeout 10
uv run --python 3.12 python -I scripts/score_hypergeometric_v2.py --run data/hypergeometric-v2/runs/accuracy-7b0f820
uv run --python 3.12 python -I scripts/plan_hypergeometric_v2_timing.py --eval-run data/hypergeometric-v2/runs/accuracy-7b0f820 --run data/hypergeometric-v2/runs/timing-7b0f820
uv run --python 3.12 python -I scripts/time_hypergeometric_v2.py --run data/hypergeometric-v2/runs/timing-7b0f820 --attempt 1
```

The numerical tables are in the generated score and timing artifacts; this worklog does not copy
them. Raw inputs, oracle arrays, arm outputs and timing arrays remain ignored by Git; their
checksums and references are in the committed manifests and plans.
