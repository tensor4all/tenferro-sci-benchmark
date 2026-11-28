# tenferro-sci-benchmark

Accuracy and speed of the `specials` crate of
[tenferro-sci-rs](https://github.com/tensor4all/tenferro-sci-rs), compared
with independent implementations of the same functions (Boost.Math, glibc,
GSL, xsf, Julia, Rust crates, and others).

**Status: being set up. There are no timing results yet; the first accuracy run of the Rust arms (`eval` only) is `runs/2026-11-28-eval-b`.** The protocol was written
before any measurement. The oracle, the input sets R and B and the scorer
exist, and so do the Rust arms (see the worklog); the other arms and the set W do not yet. The shape follows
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
| `inputs/` | Input-set generator (`gen_inputs.py`, sets R and B), the switch points of the measured source (`switch_points.yaml`) and `manifest.json`; `data/` is not committed |
| `benchlib/` | Shared Python: exact binary64 arithmetic, the canonical functions, the Arb and MPFR references, the metrics |
| `scripts/score.py` | Scores arms' `eval` outputs against the oracle (JSON and generated tables) |
| `tests/` | Known values, Arb identities, the generators and the scorer |
| `arms/` | One adapter per independent implementation, each a separate executable; `rust-harness` (the shared Rust harness), `<arm>/contract.yaml` (documented special values), `mapping-notes.yaml` (library defects behind mapping-check failures) |
| `scripts/check_mapping.py` | The mapping check of protocol §2 (report in `docs/mapping-check.md`, negative controls in `docs/mapping-controls.md`) |
| `scripts/run_eval.py` | Runs every arm's `eval` on R and B and writes the run manifest |
| `runs/` | Run directories (manifest, raw samples, ai-run reports) |
| `result/` | Pages generated from runs |

## Commands

Python runs through uv with the exact pins of `pyproject.toml` (`uv.lock`).
On the shared host, heavy commands go through `ai-run build`.

```sh
uv run --python 3.12 python -I -m pytest                      # tests
ai-run build --mem 3G -- uv run --python 3.12 python -I inputs/gen_inputs.py
ai-run build --mem 4G -- uv run --python 3.12 python -I oracle/oracle.py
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

Every Rust arm (`specials`, `libm`, `puruspe`, `lambert_w`, `scirs2-special`,
`russell_lab`) is a thin binary over one shared harness, `arms/rust-harness`,
so the `eval` and timed loops are the same code for all of them:

```sh
ai-run build --mem 4G -- arms/<arm>/build.sh                       # each arm
ai-run build --mem 3G -- sh -c 'cd arms/rust-harness && cargo test --release'
ai-run build --mem 3G -- uv run --python 3.12 python -I scripts/check_mapping.py --out docs/mapping-check
ai-run build --mem 8G -- uv run --python 3.12 python -I scripts/run_eval.py --run runs/<run>
```
