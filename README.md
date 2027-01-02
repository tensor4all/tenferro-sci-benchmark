# tenferro-sci-benchmark

Protocol: [protocol version 1](docs/protocol.md), declared before any measurement; timing runs
follow the [timing policy](docs/timing-policy.md).

Accuracy and speed of the `specials` crate of
[tenferro-sci-rs](https://github.com/tensor4all/tenferro-sci-rs) (Bessel functions of integer
order, exponential and trigonometric integrals, `spence`, `exprel`, Lambert W; `f64` and
`xprec::Df64`), compared with independent implementations of the same functions: xsf, Boost.Math,
glibc libm, libquadmath, Netlib SPECFUN, GSL, MPFR, Arb, five Rust crates, three Julia packages and
SciPy. The layout and vocabulary follow
[tenferro-benchmark](https://github.com/tensor4all/tenferro-benchmark) ([docs/results.md](docs/results.md)).

## Latest Results

Two target profiles (`benchmarks/profiles.yaml`):

- **`evo2-zen5-16c-smt-off`** (AMD Ryzen AI MAX+ 395, 16 cores, SMT off, boost off, performance
  governor, Slurm): the target profile of the `minimize` and `interpolate` suites.
- **`zen3plus-cpu`** (AMD Ryzen 9 6900HX, Zen 3+, WSL2): the `specials` pages. Its timings are
  development measurements (protocol §9).

- Source of truth: the tracked pages under [`result/`](result/), one directory per profile, each
  generated from the run it names (`scripts/publish_results.py`; `--check` re-derives them, and the
  tests run it). Numbers are never copied into this README; the table below is generated
  (`scripts/generate_readme_results.py`, checked by `tests/test_readme_results.py`).
- Read the accuracy suite first, then the timing suite, then the diagnostic reports, which answer
  one question each ([result/README.md](result/README.md) gives the read order).

<!-- results:begin -->
| Target profile | Suite | Kind | Report |
|---|---|---|---|
| `evo2-zen5-16c-smt-off` | `cpu/interpolate` | timing | [result/evo2-zen5-16c-smt-off/cpu/interpolate.md](result/evo2-zen5-16c-smt-off/cpu/interpolate.md) |
| `evo2-zen5-16c-smt-off` | `cpu/minimize` | timing | [result/evo2-zen5-16c-smt-off/cpu/minimize.md](result/evo2-zen5-16c-smt-off/cpu/minimize.md) |
| `zen3plus-cpu` | `cpu/accuracy` | accuracy | [result/zen3plus-cpu/cpu/accuracy.md](result/zen3plus-cpu/cpu/accuracy.md) |
| `zen3plus-cpu` | `cpu/mapping_check_cxx` | diagnostic | [result/zen3plus-cpu/cpu/mapping_check_cxx.md](result/zen3plus-cpu/cpu/mapping_check_cxx.md) |
| `zen3plus-cpu` | `cpu/mapping_check_julia_scipy` | diagnostic | [result/zen3plus-cpu/cpu/mapping_check_julia_scipy.md](result/zen3plus-cpu/cpu/mapping_check_julia_scipy.md) |
| `zen3plus-cpu` | `cpu/mapping_check_rust` | diagnostic | [result/zen3plus-cpu/cpu/mapping_check_rust.md](result/zen3plus-cpu/cpu/mapping_check_rust.md) |
| `zen3plus-cpu` | `cpu/mapping_controls_cxx` | diagnostic | [result/zen3plus-cpu/cpu/mapping_controls_cxx.md](result/zen3plus-cpu/cpu/mapping_controls_cxx.md) |
| `zen3plus-cpu` | `cpu/mapping_controls_julia` | diagnostic | [result/zen3plus-cpu/cpu/mapping_controls_julia.md](result/zen3plus-cpu/cpu/mapping_controls_julia.md) |
| `zen3plus-cpu` | `cpu/mapping_controls_rust` | diagnostic | [result/zen3plus-cpu/cpu/mapping_controls_rust.md](result/zen3plus-cpu/cpu/mapping_controls_rust.md) |
| `zen3plus-cpu` | `cpu/scipy_vs_xsf` | diagnostic | [result/zen3plus-cpu/cpu/scipy_vs_xsf.md](result/zen3plus-cpu/cpu/scipy_vs_xsf.md) |
| `zen3plus-cpu` | `cpu/specials_before_after` | diagnostic | [result/zen3plus-cpu/cpu/specials_before_after.md](result/zen3plus-cpu/cpu/specials_before_after.md) |
| `zen3plus-cpu` | `cpu/specials_gate` | diagnostic | [result/zen3plus-cpu/cpu/specials_gate.md](result/zen3plus-cpu/cpu/specials_gate.md) |
| `zen3plus-cpu` | `cpu/xsf_vs_specials` | diagnostic | [result/zen3plus-cpu/cpu/xsf_vs_specials.md](result/zen3plus-cpu/cpu/xsf_vs_specials.md) |
<!-- results:end -->

Status: accuracy is measured at four pins of `specials` (8560122, c4f6c2e, d34c317, b26ba74) on
the sets R, B and W; the protocol §7 gate is the `specials_gate` page. No formal timing run exists
yet: the plan for the cell list decided before any formal timing (protocol §6) is the latest run
under `data/results/zen3plus-cpu/cpu/timing/`.

Raw runs (`run.yaml`, manifests, scores, plans, timing attempts) are in
`data/results/<target_profile>/<suite_id>/<timestamp>/`; the raw eval outputs are not committed
(every output's SHA-256 is in a manifest). See [docs/results.md](docs/results.md).

## `minimize` and `interpolate`

The suites [`cpu/minimize`](benchmarks/cpu/minimize.yaml) (tsci-optimize against SciPy and argmin)
and [`cpu/interpolate`](benchmarks/cpu/interpolate.yaml) (tsci-interpolate's AAA against SciPy's)
measure tenferro-sci-rs at [`pins/tenferro-sci-rs.rev`](pins/tenferro-sci-rs.rev) on the target
profile `evo2-zen5-16c-smt-off`. Both suites are published from the 2026-12-23 runs on this profile; the
pages are linked in the results table above.

The pin is also what the `specials` arm builds against (crate `tsci-specials`, feature `xprec`), but
the `specials` pages, input sets and switch points are of earlier commits, named in each page and
record; they have not been re-derived or re-measured at the current pin.

A formal measurement is one cell (a problem and method, or an AAA case) per exclusive Slurm job:

```sh
# on the selected bench host (default evo2), <campaign dir> outside any worker slot, holding repo/
# (a clean checkout of this repository) under the host's work root
<campaign dir>/repo/scripts/evo2/submit.sh [--host <name>] <campaign dir> 27 15  # build, dry run, cells, collect
# then copy <campaign dir>/repo/data/results/evo2-zen5-16c-smt-off/ into a checkout and publish
uv run --python 3.12 python -I scripts/publish_results.py minimize --run <run directory>
uv run --python 3.12 python -I scripts/publish_results.py interpolate --run <run directory>
uv run --python 3.12 python -I scripts/generate_readme_results.py
```

Bench host settings (expected hostname and work root) come from
[`campaign_toolkit/hosts.yaml`](https://github.com/tensor4all/campaign-toolkit): `evo2` is the
default, `scripts/evo2/submit.sh` takes `--host <name>`, refuses to run when the local hostname
does not match the entry, and requires `<campaign dir>` under the host's work root. Weekly runs
stay on `evo2`; the hardware profile `evo2-zen5-16c-smt-off` and the job names do not change with
the host. To add a host, follow "Add a bench host" in the toolkit README; no host address or key
belongs in this repository.

A cell refuses a host that is not the profile's CPU, has boost on or another governor, is not pinned
to one CPU or is not quiet; it runs A and B and is kept only if both isolation self-checks are CLEAN.
Every row records the host, its logical CPU count, the measured CPU's MHz and the Slurm job.
`scripts/solver_suite.py smoke <suite>` (after `src/solvers/build.sh`) checks the arms anywhere and
is not a measurement.

## What is compared

| | |
| --- | --- |
| Functions, orders, types, sets, arms | [`benchmarks/cpu/accuracy.yaml`](benchmarks/cpu/accuracy.yaml) |
| Timing cell list | [`benchmarks/cpu/timing.yaml`](benchmarks/cpu/timing.yaml) |
| Measured revision | [`pins/tenferro-sci-rs.rev`](pins/tenferro-sci-rs.rev), written by `scripts/pin.sh` |
| Arm interface | [`docs/arm-contract.md`](docs/arm-contract.md) |
| Reference | Arb (FLINT 3.6.0 through python-flint) with Ziv's strategy up to 8192 bits; MPFR 4.2.2 as the second reference (protocol §3) |
| Design record | [`docs/worklogs/`](docs/worklogs/) |

## Prerequisites

- Rust (`cargo`, stable; the runs used rustc 1.98.1), and `gcc`, `g++`, `gfortran` (GCC 11.4),
  `make`, `curl`, `git`, `tar`.
- [uv](https://docs.astral.sh/uv/): the Python environment of the oracle, the scorer and the
  scripts is `pyproject.toml` + `uv.lock` (Python 3.12, exact pins); every script runs as
  `uv run --python 3.12 python -I scripts/<script>.py`. The SciPy arm has its own uv project
  (`scripts/scipy_arm/`).
- Julia 1.12.7 on `PATH` (for example through [juliaup](https://github.com/JuliaLang/juliaup)) for the
  Julia arms; packages go into the repository-local depot `extern/deps/julia-depot`, never `~/.julia`.
- The measured library: a tenferro-sci-rs checkout at `extern/tenferro-sci-rs`, checked out at the
  pin by `./scripts/setup_extern_deps.sh`. Where the pin is not on GitHub yet (the pins measured so
  far were local commits), point it at a checkout that has it:
  `TENFERRO_SCI_RS_REPO=../tenferro-sci-rs ./scripts/setup_extern_deps.sh`.
- Disk: about 3 GB of input sets, 19 GB of oracle records and 2 to 9 GB of outputs per accuracy run.

## Setup

```sh
uv sync
./scripts/setup_extern_deps.sh
scripts/build_arms.sh              # every arm; each build.sh fetches its pinned sources into extern/deps
scripts/build_arms.sh --selftests  # the harnesses' toy arms and the negative controls
```

Build from a committed checkout: each `build-info.json` records the campaign commit and whether it
was dirty, and `run_eval.py` refuses an arm built from a dirty checkout.

## Running

Every new run gets a directory `data/results/<profile>/<suite>/<UTC timestamp>/` (`run.yaml` is
written by the first script that fills it):

```sh
export BENCHMARK_TARGET_PROFILE=zen3plus-cpu
```

### Inputs and oracle (only when they are regenerated)

```sh
uv run --python 3.12 python -I scripts/gen_inputs.py              # R and B (data/instances/)
uv run --python 3.12 python -I scripts/oracle.py                  # the oracle (hours of CPU; --workers)
uv run --python 3.12 python -I scripts/gen_w.py --eval-root <accuracy run>/eval   # set W from a run
uv run --python 3.12 python -I scripts/oracle.py --merge --sets W # only new or changed files
uv run --python 3.12 python -I scripts/gen_timing_arrays.py       # the timed arrays (data/instances/T)
```

### Accuracy

```sh
run=$(uv run --python 3.12 python -I scripts/new_run.py --suite cpu/accuracy)
uv run --python 3.12 python -I scripts/run_eval.py --run "$run" --sets R,B,W --jobs 6
uv run --python 3.12 python -I scripts/score.py --eval-root "$run/eval" --out "$run/score" --sets R,B,W
uv run --python 3.12 python -I scripts/summarize_score.py "$run/score"
uv run --python 3.12 python -I scripts/publish_results.py accuracy --run "$run"
uv run --python 3.12 python -I scripts/generate_readme_results.py
```

`scripts/link_reused.py` links outputs of earlier runs whose binary, input and output SHA-256 are
unchanged, and `scripts/eval_delta.py` evaluates only the changed points of an input; the diagnostic
reports are `scripts/specials_gate.py`, `specials_before_after.py`, `xsf_vs_specials.py`,
`scipy_vs_xsf.py` and `check_mapping.py` (each script's header has its command).

### Timing

One chunk at a time, pinned to one isolated CPU whose SMT siblings stay idle
([timing policy](docs/timing-policy.md)):

```sh
run=$(uv run --python 3.12 python -I scripts/new_run.py --suite cpu/timing)
uv run --python 3.12 python -I scripts/time_suite.py plan --run "$run" \
    --eval-run <accuracy run> --cost-from <dry-run suite directory>
uv run --python 3.12 python -I scripts/time_suite.py commands --run "$run" --suite A --cpu <cpu>
# run the printed lines one after another, then suite B the same way
uv run --python 3.12 python -I scripts/time_suite.py status --run "$run"
uv run --python 3.12 python -I scripts/analyze_timing.py --run "$run"
uv run --python 3.12 python -I scripts/publish_results.py timing --run "$run"
```

A host with an external isolation gate wraps the chunks in it instead
(`commands --wrap '<prefix with {report}>' --gate <name>`); the gate's report then decides.

### Tests

```sh
uv run --python 3.12 python -I -m pytest                 # unit tests, declarations, run records, pages, README
uv run --python 3.12 python -I -m pytest tests/harness   # the C++ and Julia harnesses and the SciPy arm (built first)
(cd src/harness && cargo test --release)                 # the Rust harness
```

## Layout

| Path | Contents | tenferro-benchmark |
| --- | --- | --- |
| `benchmarks/` | suite declarations (`cpu/accuracy.yaml`, `cpu/timing.yaml`), `profiles.yaml`, the arms' contracts (`contracts/<arm>.yaml`) and `mapping-notes.yaml` | `benchmarks/` |
| `src/` | the Rust harness (`src/harness`) and the Rust arms (`src/arms/<arm>`, each its own cargo project and lock) | `src/` |
| `cpp/` | the C++ harness (`cpp/harness`) and the C, C++ and Fortran arms (`cpp/arms/<arm>`) | `cpp/` |
| `scripts/` | generators, the oracle, scoring, timing, publishing (Python; library `scripts/benchlib`), the Julia harness and arms (`scripts/julia/`), the SciPy arm (`scripts/scipy_arm/`), build and setup scripts | `scripts/` |
| `schemas/` | JSON schemas of the suite declarations, `run.yaml` and the summary sidecars | `schemas/` |
| `data/instances/`, `data/oracle/` | the input sets' and the oracle's committed manifests (the data itself is generated, gitignored) | `data/instances/` |
| `data/results/` | runs: `<target_profile>/<suite_id>/<timestamp>/` with `run.yaml` | `data/results/` |
| `result/` | generated pages per target profile, with `.summary.json` sidecars | `result/` |
| `docs/` | protocol, arm contract, timing policy, result layout, worklogs (`docs/worklogs/`) | `docs/` |
| `pins/`, `extern/` | the measured revision; the gitignored checkout of tenferro-sci-rs at it, third-party sources (`extern/deps`), archived binaries (`extern/archive`) | `pins/`, `extern/` |
| `tests/` | unit tests; `tests/harness` (needs the built selftests); the negative-control arms `tests/mapping-controls*` | `tests/` |

## Links

- [AGENTS.md](AGENTS.md): rules for agents working here.
- [docs/protocol.md](docs/protocol.md), [docs/timing-policy.md](docs/timing-policy.md),
  [docs/arm-contract.md](docs/arm-contract.md), [docs/results.md](docs/results.md).
- Moving the recording onto [campaign-toolkit](https://github.com/tensor4all/campaign-toolkit) is an
  open item (the toolkit is built around timing; this campaign also records accuracy); the bench
  host table is used through the toolkit.
