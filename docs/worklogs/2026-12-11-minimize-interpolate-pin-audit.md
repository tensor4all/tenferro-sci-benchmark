# 2026-12-11: `minimize` and `interpolate` suites for issue #1 — the pin b26ba74 has neither

## What was asked

[tensor4all/tenferro-sci-benchmark#1](https://github.com/tensor4all/tenferro-sci-benchmark/issues/1):
two suites next to `specials`, `minimize` (time per iteration and evaluations to convergence on its
reference problems, against SciPy 1.16.3 `minimize(method="L-BFGS-B" | "BFGS")` and `argmin`) and
`interpolate` (AAA fit and per-point evaluation against SciPy's AAA), same protocol, timing policy
and result layout as the existing suites.

The work order for this attempt required, before writing any suite, to confirm at the **pinned**
revision — not at another checkout, and without changing the pin — that both APIs are public and
usable. They are not. This file records the check and its evidence so that the next attempt starts
from the finding instead of repeating it.

## The pin's tree is inspectable, the pin's commit is not

`pins/tenferro-sci-rs.rev` is `b26ba7468d08fc84fbd57dc21106cfa7c1a983c6`, the local integration of
the two `specials` branches (docs/worklogs/2026-11-29-workstream-g-pin-b26ba74.md: "Integration
b26ba74 (tree = ce35e24)"). That commit is not on GitHub:

```console
$ gh api repos/tensor4all/tenferro-sci-rs/commits/b26ba7468d08fc84fbd57dc21106cfa7c1a983c6
{"message":"No commit found for SHA: b26ba74...","status":"422"}
```

Its **tree**, however, is `ce35e24` ("test(specials): expint_findings_3 allows clippy's
approx_constant for its references (#10)", 2026-11-29), which `git branch -r --contains` lists as
reachable from `origin/main`, so `git show ce35e24:...` reads exactly the files the pin measures.
Tree `22f29b66b912a17710a709c2a1463be03ad53b54`. Nothing below is inferred from a later commit.

## What the pin's tree contains

- Workspace members (`git show ce35e24:Cargo.toml`):
  `members = ["crates/minimize", "crates/specials"]`.
- **`interpolate` does not exist at the pin.** No file in the tree mentions it:
  `git ls-tree -r --name-only ce35e24 | grep -ci "interpolate\|aaa"` → `0`. AAA landed later
  (`crates/interpolate/src/aaa/`, first-parent on `main` as `15f407a`, "interpolate: AAA, a port of
  scipy.interpolate.AAA (SciPy 1.16.3) ... (#46)", 2026-11-29 15:15 +0900).
- **`minimize` at the pin is the line search only.** `crates/minimize/src/` is `lib.rs`, `real.rs`
  and `linesearch/{config,dcstep,driver,more_thuente,mod}.rs`; the public surface is
  `minimize::linesearch::{MoreThuente, MoreThuenteConfig, Point, Reason, Stage, Step, Termination,
  StartError, ConfigError, scalar_search_wolfe1, Wolfe1Error, Wolfe1Options, Wolfe1Outcome,
  Wolfe1Report}` and nothing else. The crate docs say it in words:

  > Not in this crate yet: `line_search_wolfe1` on vectors, the zoom search
  > (`scalar_search_wolfe2`), Armijo and Hager–Zhang searches.

  There is no BFGS, no L-BFGS and no L-BFGS-B: no module, no function, and no `minimize(...)`
  driver to run a problem to convergence. The only occurrence of "L-BFGS-B" anywhere in
  `crates/` is `crates/minimize/tests/lbfgsb_params.rs`, which feeds `DCSRCH` *SciPy's* L-BFGS-B
  constants (`ftol = 1e-3`, `gtol = 0.9`, `xtol = 0.1`) — a test of the line search, not an
  optimizer. Its own module comment puts those constants "deliberately nowhere in `src/` ... so a
  caller such as a future L-BFGS-B passes its own numbers".

So of the two suites, `interpolate` has no API at the pin at all, and `minimize` has no optimizer:
the scope of issue #1 (iterations to convergence, evaluations to convergence, `minimize(method=...)`
on both sides) cannot be written or timed against b26ba74 without either changing the pin or
vendoring the missing code, both of which were excluded.

## Where the APIs are, and what a re-pin would cost

Everything issue #1 needs is on `origin/main` today (`74958ec`), merged after the pin:

| Piece | First on `main` |
| --- | --- |
| L-BFGS (`lbfgs`) | `9554478`, "Merge pull request #41 ... minimize-lbfgs-40", 2026-11-28 |
| BFGS (`bfgs`) | `ddc7b85`, "Merge pull request #42 ... minimize-bfgs-40", 2026-11-29 |
| zoom line search (`scalar_search_wolfe2`) | `2a6ef3c`, "Merge pull request #54 ... zoom-linesearch-49", 2026-11-30 |
| L-BFGS-B (`lbfgsb`), least squares, scalar roots | `b45fb13` (#145), 2026-12-07 |
| AAA (`aaa`) and barycentric evaluation | `15f407a` (#46), 2026-11-29 |

`b01f677` ("chore: rename independent cores to tsci-*", 2026-12-05) renames the crates, so at
`74958ec` the three subjects are `crates/tsci-specials`, `crates/tsci-optimize` (`lbfgs`, `lbfgsb`,
`bfgs`, `linesearch` with the zoom search, `least_squares`, scalar roots and minimizers) and
`crates/tsci-interpolate` (`aaa`, `barycentric`, `floater_hormann`, polynomial/piecewise splines).
The reference data issue #1 calls "its reference data" is at
`crates/tsci-optimize/tests/data/{linesearch,zoom,lbfgs,lbfgsb,bfgs,cg,nelder_mead,minimize_scalar,
root_scalar,minpack,finite_diff}` (the pin has only `crates/minimize/tests/data/linesearch/`) and
`crates/tsci-interpolate/tests/aaa_accuracy.rs` with `src/aaa/reference_tests.rs`.

A re-pin is therefore a decision about the whole campaign, not a local edit: the pin is what the
published `specials` accuracy pages, the §7 gate and the timing plan were measured at, and moving
it changes both the revision *and* the crate names the `specials` adapter compiles against
(`specials::…` → `tsci_specials::…`). Per docs/protocol.md that is a protocol-version decision for
the owner, so this attempt changed nothing: `pins/tenferro-sci-rs.rev`, `extern/`, the workflows and
`benchmarks/` are untouched, and no measurement was run.

## What the next attempt needs from the owner

1. A pin whose tree has `tsci-optimize` (or `minimize`) with the `lbfgs`/`lbfgsb`/`bfgs` drivers and
   `tsci-interpolate` with `aaa` — i.e. `main` at or after `b45fb13` for L-BFGS-B, `15f407a` for AAA.
2. Whether that pin replaces `b26ba74` for the whole campaign (new protocol version, `specials`
   adapter renamed, accuracy/timing pages re-measured) or the two new suites are declared as a
   second campaign against a second profile/pin alongside the current one. The repository has no
   second-pin mechanism yet (`benchmarks/profiles.yaml` is about hardware).

## Open points

- `interpolate`'s second baseline: SciPy 1.16.3 ships `AAA`, `baryrat` is not installed in this
  harness environment (`scripts/scipy_arm/` pins SciPy and NumPy only), and `argmin` is not part of
  anything in this repository yet; adding either is a dependency decision, not a build step.
- The `minimize` baseline `argmin` (Rust) will need its own arm crate with a pinned version, like
  `src/arms/lambert_w`.
- SciPy's `minimize` returns at a tolerance, not at an evaluation count; "evaluations to
  convergence with the same tolerances on both sides" needs a written definition of the stopping
  rule per method (`ftol`/`gtol`/`maxiter`) before the first run, as protocol §6 does for timing.
