# 2026-12-05: issue #15 hypergeometric v2 mid-size campaign, third rerun

Campaign commit: `00a900f`. The measured library is pinned to
`e98428a4823281ef40a6ddc2b2b22d6ef1366cb9` (`pins/tenferro-sci-rs.rev`), the head of
tenferro-sci-rs PR #115 after the first round of the `hyp2f1` performance audit. The second rerun
(`2026-12-05-hypergeometric-v2-mid-size-rerun-2.md`, pin `dedca63`) measured the array means of
`hyp2f1` at two to five times those of `ade47da`; this campaign measures the changes made for it.

Between the two pins, tenferro-sci-rs `main` renamed the crate `specials` to `tsci-specials`
(`f9c6ad7`, merged into the PR at `124c8e4`). The campaign commit follows it: the arm keeps its ID
`specials` and its adapter, and depends on `tsci-specials` under that name; `build.sh` records the
new crate name and also checks the library's new registry dependencies (`colmat`, `num-complex`,
`thiserror`) against the pinned `Cargo.lock`. `tests/mapping-controls` enables the `xprec` feature,
which its Df64 adapters need. The three campaign manifests of `026ba05` moved to
`runs/campaign-026ba05/` (`9e42a3d`), because this campaign regenerates them. All 12 declared arms
were rebuilt from the campaign commit. The pin was on GitHub before the campaign ran.

## Inputs and oracle

The inputs and the timing arrays were regenerated at the campaign commit with the fixed seed. Every
file checksum in `instances-manifest.json` and `timing-arrays-manifest.json` matches the archived
manifests of `026ba05`. The oracle was recomputed: apart from the per-file times and the checksum of
the instance manifest (which records the campaign commit), `oracle-manifest.json` matches
`026ba05`, its 61 unresolved points included.

## Accuracy and timing

The accuracy run completed 186 arm/input files without file-level failures; the boundary-point
isolation records are in its run manifest. The timing plan selected 183 cells and excluded three
outside declared arm domains. Timing attempt 1 ran on one CPU under the host's isolation gate; its
report is `CLEAN`, the command exited 0, and all 183 cells passed their checks.

The run records are in:

- `data/hypergeometric-v2/instances-manifest.json`
- `data/hypergeometric-v2/timing-arrays-manifest.json`
- `data/hypergeometric-v2/oracle-manifest.json`
- `data/hypergeometric-v2/runs/accuracy-00a900f/` (`score/summary.md`)
- `data/hypergeometric-v2/runs/timing-00a900f/` (`attempt-001/timing-summary.md`)

## Commands

Run from the campaign commit; the host's job wrapper is recorded in the isolation report
(`runs/timing-00a900f/ai-run-attempt-001.json`). `extern/tenferro-sci-rs` was fetched from GitHub
by `TENFERRO_SCI_RS_UPDATE=1 scripts/setup_extern_deps.sh`:

```text
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2.py
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2_timing_arrays.py
uv run --python 3.12 python -I scripts/oracle_hypergeometric_v2.py --workers 6
scripts/build_hypergeometric_v2_arms.sh
uv run --python 3.12 python -I scripts/run_hypergeometric_v2_eval.py --run data/hypergeometric-v2/runs/accuracy-00a900f --jobs 6 --timeout 1800 --point-timeout 10
uv run --python 3.12 python -I scripts/score_hypergeometric_v2.py --run data/hypergeometric-v2/runs/accuracy-00a900f
uv run --python 3.12 python -I scripts/plan_hypergeometric_v2_timing.py --eval-run data/hypergeometric-v2/runs/accuracy-00a900f --run data/hypergeometric-v2/runs/timing-00a900f
uv run --python 3.12 python -I scripts/time_hypergeometric_v2.py --run data/hypergeometric-v2/runs/timing-00a900f --attempt 1
```

The numerical tables are in the generated score and timing artifacts; this worklog does not copy
them. Raw inputs, oracle arrays, arm outputs and timing arrays remain ignored by Git; their
checksums and references are in the committed manifests and plans.
