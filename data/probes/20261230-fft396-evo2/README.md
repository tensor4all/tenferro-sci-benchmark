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

## Results (run 10198-10201)

- BEFORE (base): `007a9f120b63b2818297a179ea79026d8cded4f6`
- AFTER (head): `6520d13685561715af6cd42a776a68e33c71f83d`
- Host `EVO-X2`, 16 logical CPUs (`nproc=16`, `nproc_all=16`, SMT off),
  boost `0`, governor `performance`.
- Slurm jobs: build `10198`; cells `10199` (1T, mean MHz 2980.8-2986.0,
  max 2992.9), `10200` (8T, mean 2738.3-2952.5, max 3012.4), `10201`
  (16T, mean 2583.8-2937.0, max 3015.4); one 2000.0 MHz sample occurs at
  pass start in every cell. All jobs `perf`, `--exclusive`, no `--nice`.
- `summary/summary.csv` and `summary/summary.json` hold **744 rows**
  (**360 `fft_cubes`** + **384 `strided_width`**), each with 3 before and 3
  after passes, host, nproc, MHz, CPU set and job ids; `summary/summary.md` is
  the formatted table. Raw pass records are in `results/` (8 `cell.json`,
  48 pass JSONs, 2 discarded attempts).
- Bit matches: `fft_cubes` has **360/360 rows with `bits_match=true` (0
  mismatches)**. **384 `strided_width` rows have `bits_match != true`**: all
  384 have an empty `bits_match` because `strided_width` asserts bit equality
  inside the bench process and prints no hash field; all passes completed with
  the assertion passing.

## Method / status

First chain (build 10164, cells 10165-10167) failed at once: the wrong line was
`SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)`, which under Slurm
resolved to the spool copy (`/var/spool/slurmd/job10164`) and so could not find
`build_paired.sh`. The intermediate fix `446c7d6` used `SLURM_SUBMIT_DIR`;
repair commit `25e0217` resolves helper scripts from the absolute submit
folder `/home/shinaoka/work/p389.2-tenferro-sci396` (overridable with
`P389_SCRIPT_DIR` for a rehearsal elsewhere), and the helper scripts are copied
into that submit folder.

Rehearsal with the repaired scripts ran on evo (host `shinaoka-EVO-X1Pro`),
from the different folder `~/projects/workers/evo-w13/p389.2/rehearsal`
(`P389_REHEARSAL=1 P389_SCRIPT_DIR=/home/shinaoka/projects/workers/evo-w13/p389.2/scripts
P389_SLOT_ROOT=.../slot P389_WORK_DIR=.../work bash .../scripts/run.sbatch
build|cell 1|cell 8|cell 16`): build and all three thread cells passed through
their record files, `summarize.py` produced all 200 rehearsal keys with no bit
mismatch.

Chain resubmitted on evo2 (2026-12-30 22:51 JST, before the absolute-path
hardening): build 10198 COMPLETED 22:58, cells 10199 (1T) COMPLETED 23:29,
10200 (8T) COMPLETED 23:35, 10201 (16T) COMPLETED 23:45, with `afterok` from
the build and `afterany` between cells; all 8 cell records and 48 pass files
are present. Raw rows and logs live under `~/work/p389.2-tenferro-sci396` on
evo2.

Harvest from the evo slot:

```sh
mkdir -p ~/projects/workers/evo-w13/p389.2/harvest
ssh -o BatchMode=yes evo2 'tar -C "$HOME/work" -czf - p389.2-tenferro-sci396' \
  | tar -C ~/projects/workers/evo-w13/p389.2/harvest -xzf -
python3 data/probes/20261230-fft396-evo2/summarize.py \
  ~/projects/workers/evo-w13/p389.2/harvest/p389.2-tenferro-sci396/results \
  --out-dir ~/projects/workers/evo-w13/p389.2/harvest/p389.2-tenferro-sci396/summary
```

The rehearsal used small sizes (`sizes=24`, `rounds=1`, outer ABBA 3 rounds)
for all three thread cells and both suites, covering both strided shapes
(`24:24:24`, `576:24:1`), both page modes and all dtypes/widths.

campaign-toolkit issue: tensor4all/campaign-toolkit#222 (submit/submit_chain
cannot express this before/after layout).
