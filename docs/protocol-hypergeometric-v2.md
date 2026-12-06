# Hypergeometric comparison, protocol version 2

This is a versioned extension for issue #15. It leaves protocol version 1 and its files unchanged;
version-1 and version-2 results are not combined. Inputs, oracle records, evaluations and timings
live under `data/hypergeometric-v2/`.

## Subject and domains

The pinned `specials` implementation provides these real functions:

| Function | Definition | Real-domain selection for R |
| --- | --- | --- |
| `hyp2f1(a,b,c,x)` | Gauss ₂F₁(a,b;c;x) | `x < 1`; random `c` avoids poles by construction |
| `hyp1f1(a,b,x)` | Kummer ₁F₁(a;b;x) | finite real parameters and argument; random `b` avoids poles |
| `hyperu(a,b,x)` | Tricomi U(a,b,x) | `x > 0` |

The B set includes poles, terminating parameters, non-finite inputs, and points outside these
random domains. The oracle records the mathematical classification or an unresolved result; an arm
that documents a narrower domain is scored only on its provided subset and is labelled
`domain-restricted`, never as an accuracy failure.

## Arms

Every arm is an independent executable or array-call adapter. The measured `specials` arm uses
both `f64` and `Df64`. Other arms provide only the types their public APIs support.

| Arm | Functions and limits |
| --- | --- |
| `specials` | all three, `f64` and `Df64` |
| `xsf`, SciPy 1.16.3 | all three, `f64`; SciPy is one ufunc call per array |
| Boost.Math 1.92 | `hyp1f1`; `hyp2f1` through `hypergeometric_pFq` for `|x|<1` |
| GSL | `hyp2f1` for `|x|<1`, `hyp1f1`, `hyperu` |
| `scirs2-special` 0.6.5 | documented functions in the pinned crate |
| Rust `hypergeometric` 0.1.5 | all three |
| Rust `numra-special` 0.1.5 | `hyp1f1`, `hyp2f1` |
| Rust `mathru` 0.16.2 | `hyp2f1` |
| Julia HypergeometricFunctions.jl | all three |
| SLATEC | `hyperu` (`DCHU`) |
| ACM TOMS 707 | `hyp1f1` (`CONHYP`, real inputs) |

Michel–Stoitsov CPC AEAE is excluded: its CPC-specific terms limit use to one research group and
restrict redistribution, which is not suitable for this public campaign. Every included source is
version-pinned and its licence and hash are recorded in the arm build record. The `numra-special`
arm is governed by the [Numra Academic & Research License](https://numra-rs.org/license): this
comparison is for non-commercial academic/research use, and its source is not redistributed here.
ACM TOMS 707 is used only for this non-commercial research comparison under the
[ACM Algorithms Policy](https://www.cs.kent.ac.uk/projects/toms/AlgPolicy.html); the ACM copyright
notice and algorithm citation remain alongside its adapter.

An arm's public domain restrictions and documented special values live in
`benchmarks/contracts/<arm>.yaml`. Fixed-point mapping checks run before accuracy or timing.

## Inputs

The seed is `20261205`. R contains 4096 rows in each of five stated argument regions, per function
and scalar type. `a`, `b`, and `c` are signed log-uniform in magnitude on `[1e-3, 1e3]`; sampled
parameters are continuous and do not intentionally hit integer poles. Region selection is:

* `hyp2f1`: `|x|<0.5`, `0.5<x<0.9`, `0.9<x<1`, `-1<x<-0.5`, and `x<-1` with `|x|` log-uniform
  from 1 to 1000;
* `hyp1f1`: negative large (`-1000` to `-10`), negative mid (`-10` to `-1`), near zero
  (`-1` to `1`), positive mid (`1` to `10`), and positive large (`10` to `1000`);
* `hyperu`: `x` log-uniform in `[1e-6,1e3]`, divided into the five logarithmic bands named in the
  input manifest.

Df64 rows store each argument as a normalized `(hi,lo)` pair; `lo` is sampled uniformly from
`[-ulp(hi)/2, ulp(hi)/2]` before TwoSum normalization. Input files are little-endian binary64,
point-major: `k` words per f64 row, and `2k` words per Df64 row, with hi then lo for each argument.
The manifest records the seed, region, row count, type, and SHA-256 of every file.

B is a fixed, tagged set containing every routing threshold in the pinned `specials` source at
`next_down`, exact, and `next_up`; low-word-only Df64 crossings; integer and near-integer parameter
relations (including `c-a-b`, `b-a`, `b`, and nonpositive integer `a`, `b`, and `c`); `x` at zero,
`-1`, `0.5`, `1` and large magnitudes; and NaN, signed zeros and infinities. Each tag identifies
the boundary and the argument varied. B files are evaluated in 32-row chunks. A chunk that exits
or reaches the configured point-timeout (10 seconds by default) is split until its failing input
is isolated; an isolated failure is stored as NaN with status 1 and its boundary tag in the run
manifest, while the other B points remain scoreable.

Timing uses 512-point subsets of each R region plus one shuffled mixed array. It uses throughput
only, five repetitions per cell, the harness's normal priming and minimum-repetition durations,
and the timing isolation policy in `docs/timing-policy.md`. Every timed output hash is checked
against the corresponding accuracy evaluation. Every arm is timed on the same points of a cell (all
points inside its declared domain): a point whose library error flag is set is computed and timed
like any other, and the timed pass's status-error count must equal the accuracy evaluation's count
on those points when the adapter reports it. The one exception is a point on which the library
panics: the Rust arms abort on a panic, so such a point cannot be timed; it is left out of that
arm's cell and the plan records how many (`excluded_panics`). SciPy's timed whole-array ufunc call cannot expose per-element status without changing
the measured operation, so that count is recorded as unavailable by contract while its output hash
is still checked. Only a timing run whose isolation report (`docs/timing-policy.md`) is CLEAN is
retained.

## Reference and scoring

The primary oracle is python-flint Arb with exact dyadic inputs and Ziv precision escalation
128, 256, 512, ..., 8192 bits. An f64 value resolves when both ball endpoints round to the same
f64 and meet the existing `arbref` radius criterion. A Df64 value resolves when the ball radius
is at most `2^-140 |midpoint|`. A file taking over 60 seconds is retried in 128-row chunks; a
chunk taking over 30 seconds is split recursively. A single point still running after 30 seconds
is recorded as finite but unresolved with its index and timeout reason. Unresolved points are
listed and excluded from numeric and classification statistics; classification mismatches on
resolved points remain visible. The timeout policy and per-file details are recorded in
`oracle-manifest.json`.

The oracle is cross-checked against mpmath (`scripts/crosscheck_hypergeometric_v2.py`), whose
hypergeometric functions are an implementation independent of Arb's. mpmath is not an oracle: on the
version-2 sets it returns, at every precision, values wrong by hundreds of orders of magnitude where
a large negative `c` (`2F1`) or `b` (`M`, `U`) makes the series terms grow only after many small
ones. Every finite resolved point is evaluated with mpmath on its exact inputs at 256, 512, ...,
8192 bits until two precisions agree to `2^-130`, and compared with the oracle's midpoint: f64 must
round to the oracle's value and agree to `2^-10 ulp`, Df64 to `2^-120` relative. Every disagreement
is arbitrated by a third reference (`scripts/arbitrate_hypergeometric_v2.py`): the defining series
summed term by term at 3000 and 6000 bits past the index beyond which no term grows, with a
geometric bound of the tail (`U` by DLMF 13.2.42). A disagreement the series settles against Arb is
an oracle defect, recorded and investigated, not averaged away.

Arb's `hypgeom_1f1` is wrong where the series terminates before a non-positive integer `b` (`a` a
non-positive integer, `a > b`) with `x < 0`: python-flint 0.9.0 returns `4.8e-19` with radius
`9e-95` for `M(-2, -5, -50) = 106` and NaN for `M(-2, -5, -700) = 24221`. No point of the version-2
sets is of this kind with `x < 0` (the B set's three terminating points have `x > 0`, where Arb
returns the exact polynomials); the cross-check would list one.

For f64, report max, p99, faithful fraction (`<1 ulp`), correctly-rounded fraction (`<=0.5 ulp`),
and the exact hexadecimal worst input per arm, function, type, and region. For Df64, report relative
error in units of `2^-106`, the exact input pair, and classification counts. Domain-restricted
arms have an explicit `not provided` result for points outside their documented domains. Timing
reports median ns/call over the five repetitions and the isolation report path.

The results directory is a record. Pages and summaries are generated from its manifest and raw
outputs; values are not copied into prose by hand.
