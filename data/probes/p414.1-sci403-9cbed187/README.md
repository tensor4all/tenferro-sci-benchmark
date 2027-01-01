# FFT line-selection before/after on evo2 (tenferro-sci-rs#403)

One-off paired diagnostic for tenferro-sci-rs PR #403 (line-selective
in-place batched C2C FFT, Closes #402).

- head (after): `9cbed187a98779ae7241f7030ebf62e0972d628d`
- base (before, merge-base with origin/main):
  `ab01521837b4596138753754346a9243c4f99bd3`

## Cells

- **lines** (`fft_probe`, custom, built at both revisions; head defines
  `--cfg probe_lines`): the 27^3 (537 plane waves, 85/729 active axis-0
  sticks, 297/729 active axis-1 slabs) and 132^3 (103,379 plane waves,
  2,905/17,424 active sticks, 8,580/17,424 active slabs) diamond-Si spheres of
  issue #402, shape `[n0, n1, n2, 1, bands]`, dtypes c64,c32, bands 1,4,16,
  G->r (`ifftn_in_place`, `FftLines::nonzero_input` on axis 0, axes [0,1,2])
  and r->G (`fftn_in_place`, `FftLines::needed_output` on axis 0, axes
  [2,1,0]), full vs selected on head and full base vs full head. Caller
  buffer placement is shifted by 0, 1, 8, 32 elements across the 4 outer ABBA
  rounds and recorded per row (`offset_elems`, `offset_bytes`, `buf_addr`).
  Results equal the full transform: max abs difference is recorded per row and
  the selected arm asserts it.
- **fft_cubes** (existing suite probe `crates/tenferro-fft/benches/fft_cubes.rs`,
  copied to both checkouts and patched identically with a `pad=` heap
  placement argument): sizes 24,128,192,200,256; dtypes c64,c32; threads 1 and
  8; rounds=5; page modes 4k and 2m; 4 outer ABBA rounds with heap pad
  0,4096,65536,262144 bytes recorded per pass. Checks that every existing FFT
  row stays within 3 % of base main.

## Method

One build job gates the two cell jobs (`afterok`); cell jobs are `afterany`
between thread counts. One job per thread count (1T and 8T) runs all pairs
with before/after arms alternating ABBA in the same job, >= 3 rounds, at most
60 minutes per job. CPU sets: 1T measured CPU 0, observer CPUs 8-15; 8T
measured CPUs 0-7, observer CPUs 8-15. Host, nproc, MHz, CPU set, observer,
Slurm job id, placement and idle-window busy fraction are recorded per pass
and joined to every summary row. Job scripts start with
`cd "$SLURM_SUBMIT_DIR"` and are submitted from the work folder on evo2:
`~/work/p414.1-sci403-9cbed187/`. Results stay under that folder, never in a
slot.

## Submit / rehearsal

Submit folder on evo2: `~/work/p414.1-sci403-9cbed187` (helper scripts copied
there; all runs started from that folder; `sbatch --test-only` passed for the
build and both cell commands).

- Rehearsal on evo (host `shinaoka-EVO-X1Pro`, 2026-12-31/2027-01-01): built
  both revisions with the same scripts and ran a 1T rehearsal cell covering
  both suites (lines boxes 27,132 x dtypes c64,c32 x bands 1,4,16 x G->r/r->G
  for head full-vs-selected and base-vs-head full; fft_cubes sizes 24,128 x
  dtypes c64,c32 x 4k, 2 rounds); selected results matched the full transform
  and record files were written (`rehearsal/rehearsal-cell-1T.json`).
- Submitted on evo2 (2027-01-01 00:23 UTC) from the work folder:
  build `10679` (nice 12500, 25 min limit), cell `1T` `10680` (nice 14500,
  45 min limit, `afterok:10679`), cell `8T` `10681` (nice 13000, 30 min
  limit, `afterok:10679,afterany:10680`); all `perf`, `--exclusive`.
- First look after submission: `10679` RUNNING on `EVO-X2`; `10680` and
  `10681` PENDING (Dependency). Build `binaries.json` and cell records are
  written under the work folder; harvest and summary rows follow in a harvest
  worker.

Harvest from the evo slot:

```sh
mkdir -p ~/work/p414.1-harvest
ssh -o BatchMode=yes evo2 'tar -C "$HOME/work" -czf - p414.1-sci403-9cbed187' \
  | tar -C ~/work/p414.1-harvest -xzf -
```
