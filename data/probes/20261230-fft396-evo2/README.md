# FFT before/after on evo2 quiet host (tenferro-sci-rs#396)

One-off paired diagnostic for tenferro-sci-rs PR #396 (gather blocks of
neighbouring lines for strided CPU axes).

- head (after): `6520d13685561715af6cd42a776a68e33c71f83d`
- base (before, merge-base with origin/main): `007a9f120b63b2818297a179ea79026d8cded4f6`

The bench files `crates/tenferro-fft/benches/fft_cubes.rs` and
`crates/tenferro-fft/benches/strided_width.rs` exist only at the head; the
build copies both files (and their `[[bench]]` entries in
`crates/tenferro-fft/Cargo.toml`) into the base checkout, so the same bench
code runs on both revisions.

## Cells

- `fft_cubes`: sizes 24,128,192,200,256; dtypes c64,c32; threads 1, 8, 16;
  rounds=5; page modes 4K (no `GLIBC_TUNABLES`) and 2M
  (`GLIBC_TUNABLES=glibc.malloc.hugetlb=1`); 3 outer ABBA rounds (3 passes per
  side per page mode). Mandatory 8T c32 24^3x35 and 200^3 cells included.
- `strided_width`: sizes 128,192,200; threads 1, 16; rounds=7; widths 1..16;
  axes 1,2; 3 outer ABBA rounds.

CPU sets on evo2 (16 logical CPUs, SMT off, L3 domains 0-7 and 8-15):
1T CPU 4, 8T CPUs 0-7, 16T CPUs 0-15. One Slurm job per thread count
(`perf`, `--exclusive`), build job is the `afterok` parent of the cells and
cell-to-cell dependencies are `afterany`.

## Method / status

First chain (build 10164, cells 10165-10167) failed at once: `run.sbatch`
derived `SCRIPT_DIR` from `BASH_SOURCE`, which under Slurm points into the
spool copy, not the submit directory. `run.sbatch` now prefers
`SLURM_SUBMIT_DIR`; the rehearsal was rerun after the fix and passed.

Chain resubmitted on evo2 (2026-12-30 22:51 JST): build 10198, cells 10199
(1T), 10200 (8T), 10201 (16T), with `afterok` from the build and `afterany`
between cells. Raw rows and logs live under `~/work/p389.2-tenferro-sci396`
on evo2; the script checkout is `~/projects/workers/evo-w11/p389.2/probe`.

Harvest from the evo slot:

```sh
mkdir -p ~/projects/workers/evo-w11/p389.2/harvest
ssh -o BatchMode=yes evo2 'tar -C "$HOME/work" -czf - p389.2-tenferro-sci396' \
  | tar -C ~/projects/workers/evo-w11/p389.2/harvest -xzf -
python3 data/probes/20261230-fft396-evo2/summarize.py \
  ~/projects/workers/evo-w11/p389.2/harvest/p389.2-tenferro-sci396/results \
  --out-dir ~/projects/workers/evo-w11/p389.2/harvest/p389.2-tenferro-sci396/summary
```

The rehearsal ran on evo from `~/projects/workers/evo-w11/p389.2/rehearsal`
with the same `run.sbatch` and small sizes (`sizes=24`, `rounds=1`, outer ABBA
3 rounds) for all three thread cells and both suites; it passed, and
`summarize.py` produced rows for all 200 rehearsal keys with no bit mismatch.

campaign-toolkit issue: tensor4all/campaign-toolkit#222 (submit/submit_chain
cannot express this before/after layout).
