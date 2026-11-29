# tenferro-sci-benchmark

Accuracy and speed of the `specials` crate of
[tenferro-sci-rs](https://github.com/tensor4all/tenferro-sci-rs), compared
with independent implementations of the same functions (Boost.Math, glibc,
GSL, xsf, Julia, Rust crates, and others).

**Status: being set up. There are no timing results yet. The accuracy runs (`eval` only) at the first pin (8560122) are `runs/2026-11-28-eval-b` (Rust arms), `runs/2026-11-28-eval-c` (C/C++/Fortran, GSL and the Df64 multiprecision arms) and `runs/2026-11-28-eval-d` (Julia and SciPy arms); at the second pin (c4f6c2e, the fixed `specials`) `runs/2026-11-29-eval-e` holds every arm on R, B and W (outputs that did not change are linked from the earlier runs, `reused.json`); at the third pin (d34c317) `runs/2026-11-29-eval-f` holds every arm on the corrected R (Df64 low words below 2^-968, workstream F), B at switch points version 3 and W after its second round, with the changed points of the other arms evaluated alone and spliced (`scripts/eval_delta.py`), and the three pins' `specials` on identical inputs; at the fourth pin (b26ba74, the third round of fixes) `runs/2026-11-29-eval-g` holds `specials` on R, B and W (inputs unchanged except 4,074 new W points in `si`, `ci` Df64, evaluated for `arb106` by `scripts/eval_delta.py`; every other output linked, `reused.json`) and the four pins' `specials` on identical inputs.** The protocol was written
before any measurement. The oracle, the input sets R, B and W and the scorer
exist, and so do all the arms of protocol §2 (see the worklog). `docs/specials-before-after.md` compares the three pins, and `docs/specials-gate.md` checks `specials` against its documented accuracy (protocol §7). The shape follows
[tlinalg-benchmark](https://github.com/tensor4all/tlinalg-benchmark); moving
the recording onto
[campaign-toolkit](https://github.com/tensor4all/campaign-toolkit) is an open
item (see the worklog).

| | |
| --- | --- |
| Protocol (declared before any run) | [`docs/protocol.md`](docs/protocol.md) |
| Measured revision | `pins/tenferro-sci-rs.rev`, written by `scripts/pin.sh` |
| Arm interface | [`docs/arm-contract.md`](docs/arm-contract.md) |
| Design record | [`docs/worklog.md`](docs/worklog.md) |

## Layout

| Path | Contents |
| --- | --- |
| `oracle/` | Arb and MPFR reference generation (`oracle.py`); `manifest.json`, `mpfr-report.md` and `cost-sample.json` are committed, `data/` is not |
| `inputs/` | Input-set generators (`gen_inputs.py`, sets R and B; `gen_w.py`, set W from a run's outputs), the switch points of the measured source (`switch_points.yaml`, derived values from `derive_switch_points.py`) and `manifest.json`; `data/` is not committed |
| `benchlib/` | Shared Python: exact binary64 arithmetic, the canonical functions, the Arb and MPFR references, the metrics |
| `scripts/score.py` | Scores arms' `eval` outputs against the oracle (JSON and generated tables) |
| `tests/` | Known values, Arb identities, the generators and the scorer |
| `arms/` | One adapter per independent implementation, each a separate executable; `rust-harness`, `cxx-harness` and `julia-harness` (the shared harnesses), `<arm>/contract.yaml` (documented special values), `mapping-notes.yaml` (library defects behind mapping-check failures), `_deps/` (pinned third-party sources and builds; not committed) |
| `scripts/check_mapping.py` | The mapping check of protocol §2 (report in `docs/mapping-check.md`, negative controls in `docs/mapping-controls.md`) |
| `scripts/run_eval.py` | Runs every arm's `eval` on R, B or W and writes the run manifest |
| `scripts/link_reused.py` | Links earlier runs' outputs into a run where binary, input and output SHA-256 still match (`reused.json`) |
| `scripts/eval_delta.py` | Evaluates only the points of a changed input and splices them with an earlier run's outputs (checked against whole-file evaluations with `--verify`) |
| `scripts/specials_gate.py` | The §7 gate: `specials` against the bounds of its lib.rs (`docs/specials-gate.md`) |
| `scripts/relocate_switch_points.py` | Re-locates the switch points' file:line from one tenferro-sci-rs commit to another |
| `inputs/gen_timing_arrays.py` | The timed arrays of protocol §6 (regimes from the switch points, 4096 R points each with their R indices; rule in `benchlib/regimes.py`); `inputs/timing-arrays.json` is committed, the arrays are not |
| `scripts/time_suite.py` | The timing suite: `plan` (cells, expected hashes from an eval run, chunks), `commands` (one `ai-run measure --cpus 8` job per chunk), `run` (one chunk; outputs checked against `eval` bit for bit), `status` |
| `scripts/analyze_timing.py` | Medians with bootstrap intervals, the A/A gate, CLEAN-only chunks, the generated timing tables |
| `runs/` | Run directories (manifest, raw samples, ai-run reports) |
| `result/` | Pages generated from runs |

## Commands

Python runs through uv with the exact pins of `pyproject.toml` (`uv.lock`).
On the shared host, heavy commands go through `ai-run build`.

```sh
uv run --python 3.12 python -I -m pytest                      # tests
ai-run build --mem 3G -- uv run --python 3.12 python -I inputs/gen_inputs.py
ai-run build --mem 4G -- uv run --python 3.12 python -I oracle/oracle.py
ai-run build --mem 4G -- uv run --python 3.12 python -I oracle/oracle.py --merge --sets W   # only new or changed files
ai-run build --mem 4G -- uv run --python 3.12 python -I inputs/gen_w.py --eval-root runs/<run>/eval
uv run --python 3.12 python -I scripts/score.py --eval-root runs/<run>/eval --out runs/<run>/score
```

The generators refuse to run on a checkout with uncommitted changes, so the
commit in each manifest describes the code that wrote the data.

The `specials` adapter lives in this repository (`arms/specials/src/main.rs`).
`arms/specials/build.sh` takes the library from `arms/specials/src-pin/`, a
clean `git clone` of tenferro-sci-rs checked out detached at exactly
`pins/tenferro-sci-rs.rev`, and refuses to build if that checkout is at another
commit or has any change. Its `build-info.json` records the pin, the campaign
commit (which identifies the adapter) and the SHA-256 of the arm's `Cargo.lock`.

The C, C++ and Fortran arms (`xsf`, `xsf-real`, `boost`, `boost-nopromote`, `boost-float128`,
`boost-cpp_double_double`, `glibc`, `libquadmath`, `specfun`, `voigt-li2`, `veberic-lambertw`,
`gsl`, `mpfr106`, `arb106`) are thin `main.cpp` files over one shared C++ harness,
`arms/cxx-harness` (the same command line, eval and timed loops as the Rust harness). Each
`build.sh` fetches its pinned sources (release tarball SHA-256 or git commit) into the gitignored
`arms/_deps/`, builds any library there (GSL, GMP, MPFR, FLINT), compiles with `-O2 -DNDEBUG`
and no `-march`, and records every command in `build-info.json`:

```sh
ai-run build --mem 4G -- arms/<arm>/build.sh                       # each arm
ai-run build --mem 2G -- arms/cxx-harness/build-selftest.sh        # the harness's toy arm
uv run --python 3.12 python -I -m pytest arms/cxx-harness/tests    # its tests
```

Every Rust arm (`specials`, `libm`, `puruspe`, `lambert_w`, `scirs2-special`,
`russell_lab`) is a thin binary over one shared harness, `arms/rust-harness`,
so the `eval` and timed loops are the same code for all of them:

```sh
ai-run build --mem 4G -- arms/<arm>/build.sh                       # each arm
ai-run build --mem 3G -- sh -c 'cd arms/rust-harness && cargo test --release'
ai-run build --mem 3G -- uv run --python 3.12 python -I scripts/check_mapping.py --out docs/mapping-check
ai-run build --mem 8G -- uv run --python 3.12 python -I scripts/run_eval.py --run runs/<run>
```

The Julia arms (`julia-specialfunctions`, `julia-bessels`, `julia-lambertw`) are small packages over
one shared harness, `arms/julia-harness` (`BenchHarness`, the same command line and loops). Each has
an exact compat pin in its `Project.toml` and a committed `Manifest.toml` (versions and git tree
hashes); `build.sh` installs exactly that into the project-local depot `arms/_deps/julia-depot`
(never `~/.julia`), precompiles the arm with the run flags (`-O2 --check-bounds=auto`, one thread)
so that the loops are cached in its package image, and writes `bin/<arm>`, a shell wrapper with the
fixed environment. The SciPy arm (`scipy`, SciPy 1.16.3) is `arms/scipy/arm.py` in its own uv
project (`arms/scipy/pyproject.toml`, `uv.lock`), so the oracle's lock is not changed:

```sh
ai-run build --mem 4G -- arms/<arm>/build.sh                       # each Julia arm, and arms/scipy
ai-run build --mem 4G -- arms/julia-harness/build-selftest.sh      # the Julia harness's toy arm
uv run --python 3.12 python -I -m pytest arms/julia-harness/tests arms/scipy/tests
```
