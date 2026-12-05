# Arm contract

Every arm, including `specials` itself, is one executable with the same command
line. Accuracy is scored centrally (`scripts/oracle.py`, `scripts/score.py`), never inside
an arm, so that every implementation is judged by the same code against the same
reference.

## Canonical functions

The names and the mathematical definitions are fixed here. An adapter maps its
library's convention onto them and says how in a comment.

| Name | Definition | Arguments |
| --- | --- | --- |
| `j0 j1 y0 y1` | J₀, J₁, Y₀, Y₁ | `x` |
| `i0 i1`, `i0e i1e` | I₀, I₁; `e^{-|x|} I_ν(x)` | `x` |
| `k0 k1`, `k0e k1e` | K₀, K₁; `e^{x} K_ν(x)` | `x` |
| `kn yn` | K_n, Y_n for integer `n` | `--order n`, `x` |
| `exp1` | E₁(x) = ∫₁^∞ e^{-xt}/t dt (real, `x > 0`) | `x` |
| `expi` | Ei(x) (principal value) | `x` |
| `scaled_exp1` | `x e^x E₁(x)` | `x` |
| `expn` | Eₙ(x), integer `n ≥ 0` | `--order n`, `x` |
| `si ci` | Si(x); Ci(x), the real part for `x < 0` (SciPy's convention) | `x` |
| `shi chi` | Shi(x); Chi(x), the real part for `x < 0` | `x` |
| `spence` | SciPy's convention: `spence(x) = Li₂(1 − x)` for `x ≥ 0` | `x` |
| `exprel` | `(e^x − 1)/x`, 1 at 0 | `x` |
| `lambertw0`, `lambertwm1` | the real branches W₀ and W₋₁ | `x` |

An arm that does not provide a function says so in `list` and is never asked for
it. It does not substitute an identity: an arm without `k0e` does not compute
`exp(x) * k0(x)`, because that would measure the adapter, not the library. An
exception is allowed only where the library documents the identity as its own
API, and the adapter's `list` output then marks the function `derived`.

## Data files

The data files are raw little-endian IEEE binary64, with no header.

- **f64:** one value per input.
- **Df64:** two values per input, `hi` then `lo`, normalized (`hi + lo == hi`
  when rounded to `f64`). Outputs use the same layout. A quad or MPFR arm
  rounds its result to the nearest normalized double-double.
- **Version-2 fixed-arity functions:** an input point has `arity` scalar
  arguments, stored point-major. For Df64, each argument is its own `hi, lo`
  pair. The function returns one scalar, so outputs remain one f64 or one Df64
  per point. Tuple entries report their `arity` in `list` and support
  throughput timing only.

The order `n` is given on the command line, so a file holds the `x` values for
one order only.

## Commands

```text
<arm> info
<arm> list
<arm> eval  --function F --type {f64,df64} [--order N] --input IN --output OUT
<arm> time  --function F --type {f64,df64} [--order N] --input IN
            --mode {throughput,latency} --prime-ms 500 --reps 15 --min-rep-ms 200
```

- `info` prints one JSON object: `arm`, `library`, `version` (or commit),
  `licence`, `language`, `compiler` and `flags`, as the build recorded them.
- `list` prints one JSON object per line: `function`, `type`, `arity`, and
  `derived: bool`. Unary entries have `arity: 1`.
- `eval` writes one output per input, in input order. It never stops on a NaN,
  an infinity or a library error flag. A library that reports errors out of
  band (`errno`, GSL status, a C++ exception) has its value written as the
  library returns it, and the error recorded in a sidecar `OUT.status`: one
  byte per input, 0 for ok and 1 for an error.
- `time` follows `docs/protocol.md` §6:
  - It loads the input before any timing.
  - It primes for `--prime-ms` of wall time.
  - It then runs `--reps` repetitions. Each repetition loops over the whole
    input as many times as it takes to reach `--min-rep-ms`.
  - It prints one JSON object: `ns_per_call` (one per repetition),
    `calls_per_rep`, `prime_ms_actual`, and `outputs_sha256`. The hash is
    taken over the outputs of the last pass, in the `eval` layout, so the timed
    loop can be checked against `eval` bit for bit.
  - Throughput sums the results into an opaque accumulator. Latency chains
    the calls through the bit mask of §6.

## Building

Each arm has a `build.sh` in its source directory (`src/arms/<arm>/` for Rust, `cpp/arms/<arm>/`
for C, C++ and Fortran, `scripts/julia/<arm>/` for Julia, `scripts/scipy_arm/` for SciPy) that
writes its executable to `bin/<arm>` and its `build-info.json` in that same directory (both
gitignored). That file records the compiler version, the flags, and every library version or
commit. A library fetched from the network is pinned by commit or release hash, fetched into
`extern/deps/<name>/` and checked against the pin, and the hash is recorded. The `specials` arm is
built from the pinned tenferro-sci-rs checkout `extern/tenferro-sci-rs`
(`pins/tenferro-sci-rs.rev`, `scripts/setup_extern_deps.sh`). An arm's documented values at
special inputs are declared in `benchmarks/contracts/<arm>.yaml`, and the library defects behind
explained mapping-check cells in `benchmarks/mapping-notes.yaml`.
