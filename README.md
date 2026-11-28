# tenferro-sci-benchmark

Accuracy and speed of the `specials` crate of
[tenferro-sci-rs](https://github.com/tensor4all/tenferro-sci-rs), compared
with independent implementations of the same functions (Boost.Math, glibc,
GSL, xsf, Julia, Rust crates, and others).

**Status: being set up. There are no results yet.** The protocol was written
before any measurement. The shape follows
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
| `oracle/` | Arb and MPFR reference generation (python-flint, gmpy2) |
| `inputs/` | Input-set generators (R, B, W); generated files are not committed |
| `arms/` | One adapter per independent implementation, each a separate executable |
| `runs/` | Run directories (manifest, raw samples, ai-run reports) |
| `result/` | Pages generated from runs |

The `specials` arm itself is built from the measured checkout, so the
recorded commit describes both the library and its adapter.
