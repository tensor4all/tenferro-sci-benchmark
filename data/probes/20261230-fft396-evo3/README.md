# FFT strided_width repeat chain on evo2 (tenferro-sci-rs#396)

Repeat diagnostic for two `strided_width` cases from the p389.2 run
(`data/probes/20261230-fft396-evo2/`).

- head (after): `6520d13685561715af6cd42a776a68e33c71f83d`
- base (before, merge-base with origin/main): `007a9f120b63b2818297a179ea79026d8cded4f6`

## Cells

Both are `strided_width`, page mode 4K (no `GLIBC_TUNABLES`), widths 1..16,
rounds=7, **6 outer ABBA rounds** (6 before + 6 after passes):

- `a`: shape `128:128:128`, dtype `c64`, threads 16, CPU set 0-15.
- `b`: shape `36864:192:1`, dtype `c32`, threads 1, CPU set 4.

The bench executable always times both dtypes for a shape; `fft_paired.py`
records only the requested dtype. One Slurm job per cell (`perf`,
`--exclusive`, 60 min limit), build job is the `afterok` parent of both cells
and the cells are chained with `afterany`.

## Submit / rehearsal

Submit folder on evo2: `/home/shinaoka/work/p389.3-tenferro-sci396` (all
helper paths are absolute there). Scratch checkouts and targets live under
`~/projects/workers/evo-w13/p389.3` on evo2.

Rehearsal on evo runs the same two real cell configurations with
`P389_REHEARSAL=1` from a different folder before submission.

- Rehearsal (host `shinaoka-EVO-X1Pro`, 2026-12-30): both real cells passed,
  `rehearsal/rehearsal-cell-a.json` (16T, `128:128:128` c64, CPU set 4-11,
  finished 14:51:36 UTC) and `rehearsal/rehearsal-cell-b.json` (1T,
  `36864:192:1` c32, CPU set 4, finished 14:55:06 UTC), 6 outer ABBA rounds,
  rounds=7, all 16 widths.
- Submitted on evo2 (2026-12-30 23:55 UTC) from
  `/home/shinaoka/work/p389.3-tenferro-sci396`: build `10252`, cell `a`
  `10253` (`afterok:10252`), cell `b` `10254` (`afterok:10252,afterany:10253`),
  all `perf`, `--exclusive`, 60 min limit. All three job ids were held
  immediately (`scontrol hold`), see `jobs.tsv`.

Harvest from the evo slot:

```sh
mkdir -p ~/projects/workers/evo-w13/p389.3/harvest
ssh -o BatchMode=yes evo2 'tar -C "$HOME/work" -czf - p389.3-tenferro-sci396' \
  | tar -C ~/projects/workers/evo-w13/p389.3/harvest -xzf -
python3 data/probes/20261230-fft396-evo3/summarize.py \
  ~/projects/workers/evo-w13/p389.3/harvest/p389.3-tenferro-sci396/results \
  --out-dir ~/projects/workers/evo-w13/p389.3/harvest/p389.3-tenferro-sci396/summary
```
