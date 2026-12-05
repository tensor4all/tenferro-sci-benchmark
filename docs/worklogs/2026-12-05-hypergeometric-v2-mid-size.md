# 2026-12-05: issue #15 hypergeometric v2 mid-size campaign

Campaign commit: `3f5ba72d2e2656f31d32db44d7f08c2814e3686a`. The measured `specials`
source is pinned to `343de705ebffb59a393d915447934bac13317c86`. All 12 declared arms were built
from the campaign commit. The extern checkout remained clean at the pin.

## Oracle and accuracy run

The Arb oracle now escalates precision for non-finite intermediate balls unless the input is
mathematically outside the real domain or at a pole. It clears an earlier precision failure once
a later precision resolves the requested rounding. The timing validator records SciPy's status
count as unavailable by adapter contract; the timed output hash is still checked.

Generated the protocol inputs and timing arrays with the fixed seed. The oracle completed all 36
files; unresolved points are retained in its manifest and excluded from scoring. The accuracy run
completed 186 arm/input files without file-level failures. Its boundary-point isolation records
remain in the run manifest. The scorer produced 186 rows without error rows.

The run records are in (the three campaign manifests were moved next to the run when the next
campaign regenerated them):

- `data/hypergeometric-v2/runs/campaign-3f5ba72/instances-manifest.json`
- `data/hypergeometric-v2/runs/campaign-3f5ba72/timing-arrays-manifest.json`
- `data/hypergeometric-v2/runs/campaign-3f5ba72/oracle-manifest.json`
- `data/hypergeometric-v2/runs/accuracy-3f5ba72/`

## Timing

The timing plan selected 183 cells and excluded three cells outside declared arm domains. The
formal attempt used one CPU through `ai-run measure`; its report is `CLEAN`, the command exited 0,
and every cell passed its checks. SciPy's 18 cells have status validation marked unavailable by
adapter contract, with output hashes verified. The exact timing table is in
`data/hypergeometric-v2/runs/timing-3f5ba72/attempt-001/timing-summary.md`.

## Commands

Builds and non-timing heavy work ran through `ai-run build`; the measurement ran through
`ai-run measure`:

```text
ai-run build --mem 6G -- scripts/build_hypergeometric_v2_arms.sh
ai-run build --mem 6G -- uv run --python 3.12 python -I scripts/oracle_hypergeometric_v2.py --workers 6
ai-run build --mem 6G -- uv run --python 3.12 python -I scripts/run_hypergeometric_v2_eval.py --run data/hypergeometric-v2/runs/accuracy-3f5ba72 --jobs 6 --timeout 1800 --point-timeout 10
ai-run build --mem 4G -- uv run --python 3.12 python -I scripts/score_hypergeometric_v2.py --run data/hypergeometric-v2/runs/accuracy-3f5ba72
ai-run build --mem 4G -- uv run --python 3.12 python -I scripts/plan_hypergeometric_v2_timing.py --eval-run data/hypergeometric-v2/runs/accuracy-3f5ba72 --run data/hypergeometric-v2/runs/timing-3f5ba72
ai-run measure --mem 4G --cpus 8 --report data/hypergeometric-v2/runs/timing-3f5ba72/ai-run-attempt-001.json -- uv run --python 3.12 python -I scripts/time_hypergeometric_v2.py --run data/hypergeometric-v2/runs/timing-3f5ba72 --attempt 1
```

The numerical tables are recorded in the generated score and timing artifacts; this worklog does
not copy or interpret benchmark rankings. Raw inputs, oracle arrays, arm outputs and timing arrays
remain ignored by Git; their checksums and references are in the committed manifests and plans.
