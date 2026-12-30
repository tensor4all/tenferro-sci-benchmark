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

Chain submitted on evo2 (2026-12-30). Results and harvest command are recorded
in the handoff; raw rows live under `~/work/p389.2-tenferro-sci396` on evo2.
