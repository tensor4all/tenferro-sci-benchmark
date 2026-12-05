# 2026-12-05: issue #15 hypergeometric v2 mid-size campaign, fourth rerun

Campaign commit: `73d5b5c`. The measured library is pinned to
`f3d9cd17aafb7434ac42885371ac6ad20c54421d` (`pins/tenferro-sci-rs.rev`), the head of
tenferro-sci-rs PR #115 after the second round of the `hyp2f1` performance audit. Since the third
rerun (`2026-12-05-hypergeometric-v2-mid-size-rerun-3.md`, pin `e98428a`) the library changed only
in `hyp2f1`:

- The Gauss series no longer ends where its term ratio dips and then rises above 1 again (`a73c524`).
- Each series is summed once, and `Df64` screens a series in f64 before summing it (`ebdb63a`).

The only change from the campaign of the third rerun is the pin (`73d5b5c`). The three campaign
manifests of `00a900f` moved to `runs/campaign-00a900f/` (`a0f855f`), because this campaign
regenerates them. All 12 declared arms were rebuilt from the campaign commit. The pin was on GitHub
before the campaign ran.

## Inputs and oracle

The inputs and the timing arrays were regenerated at the campaign commit with the fixed seed. Every
file checksum in `instances-manifest.json` and `timing-arrays-manifest.json` matches the archived
manifests of `00a900f`. The oracle was recomputed. In `oracle-manifest.json` only these differ from
`00a900f`:

- the campaign commit and the checksum of the instance manifest;
- the per-file times;
- the per-file `output_sha256`.

Its precision histograms, failures and 61 unresolved points are unchanged. `output_sha256` hashes
records that include each point's Arb time (`t_arb`), so it changes on every run. It also changed
between `026ba05` and `00a900f`; the third rerun's worklog left it out of its list.

## Accuracy and timing

The accuracy run completed 186 arm/input files without file-level failures; the boundary-point
isolation records are in its run manifest. Against the third rerun, the outputs of every arm are
bit-identical except two points of `specials` `hyp2f1` (R, `0.5-x-0.9`, f64, indices 536 and 3418).
Those are the two points where the f64 sum used to end in the dip; they are now regression rows of
the library's reference data. The timing plan selected 183 cells and excluded three outside
declared arm domains. Timing attempt 1 ran on one CPU under the host's isolation gate; its report is
`CLEAN`, the command exited 0, and all 183 cells passed their checks.

The run records are in:

- `data/hypergeometric-v2/instances-manifest.json`
- `data/hypergeometric-v2/timing-arrays-manifest.json`
- `data/hypergeometric-v2/oracle-manifest.json`
- `data/hypergeometric-v2/runs/accuracy-73d5b5c/` (`score/summary.md`)
- `data/hypergeometric-v2/runs/timing-73d5b5c/` (`attempt-001/timing-summary.md`)

## Commands

Run from the campaign commit; the host's job wrapper is recorded in the isolation report
(`runs/timing-73d5b5c/ai-run-attempt-001.json`). `extern/tenferro-sci-rs` was fetched from GitHub
by `TENFERRO_SCI_RS_UPDATE=1 scripts/setup_extern_deps.sh`:

```text
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2.py
uv run --python 3.12 python -I scripts/gen_hypergeometric_v2_timing_arrays.py
uv run --python 3.12 python -I scripts/oracle_hypergeometric_v2.py --workers 6
scripts/build_hypergeometric_v2_arms.sh
uv run --python 3.12 python -I scripts/run_hypergeometric_v2_eval.py --run data/hypergeometric-v2/runs/accuracy-73d5b5c --jobs 6 --timeout 1800 --point-timeout 10
uv run --python 3.12 python -I scripts/score_hypergeometric_v2.py --run data/hypergeometric-v2/runs/accuracy-73d5b5c
uv run --python 3.12 python -I scripts/plan_hypergeometric_v2_timing.py --eval-run data/hypergeometric-v2/runs/accuracy-73d5b5c --run data/hypergeometric-v2/runs/timing-73d5b5c
uv run --python 3.12 python -I scripts/time_hypergeometric_v2.py --run data/hypergeometric-v2/runs/timing-73d5b5c --attempt 1
```

The numerical tables are in the generated score and timing artifacts; this worklog does not copy
them. Raw inputs, oracle arrays, arm outputs and timing arrays remain ignored by Git; their
checksums and references are in the committed manifests and plans.
