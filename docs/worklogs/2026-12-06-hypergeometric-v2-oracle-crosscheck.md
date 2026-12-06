# 2026-12-06: issue #15 hypergeometric v2 oracle cross-check

The Arb oracle of campaign `73d5b5c` (`data/hypergeometric-v2/oracle-manifest.json`) was
cross-checked against mpmath 1.4.1 (gmpy backend), an implementation of the three functions
independent of Arb's, by `scripts/crosscheck_hypergeometric_v2.py` at `8c3fa21`. The input and
oracle files were checked against their manifests first. The method and criteria are in
`docs/protocol-hypergeometric-v2.md` (Reference and scoring).

## Result

Of the R and B points in both types, 125,040 agree and 144 disagree. mpmath settled on every point
(two precisions agreed to `2^-130`). 111 points have a non-finite oracle class (not compared), and the
61 points the oracle left unresolved are excluded, as in the scoring. The largest difference among
agreeing points is `7.9e-7 ulp` in f64 and `3.8e-37` relative in Df64.

The 144 disagreements are:

- 133 in `hyp2f1`, `0.5 < x < 0.9`;
- 3 in `hyp2f1`, `|x| < 1/2`;
- 3 in `hyp1f1`, `x-plus-large`;
- 5 in `hyperu`, `x-40-1e3`.

Every one has a large negative `c` (`2F1`) or `b` (`M`, `U`), and most are gross: for example,
`2F1(1.848, -0.00152, -660.3, 0.570)` is `1.0000024` in mpmath and `5.55e81` in Arb.

`scripts/arbitrate_hypergeometric_v2.py` (at `6760cc6`) summed the defining series of each at 3000
and 6000 bits, both settled. The series agrees with Arb on all 144: to at most `5.8e-29` relative,
within the oracle's resolution of each point (`2^-60` for f64 records, `2^-120` for Df64). It
differs from mpmath on all 144, by at least `1.9e-33`. mpmath returned the same wrong values at 256
and 512 bits: its series stops among the small terms before the large negative parameter makes them
grow, the failure the protocol's §3 records for `expint`.

## Arb defect found on the way

Checking the reference data of tenferro-sci-rs (`crates/tsci-specials/tests/data/hyp*.csv`, mpmath
at 256 bits) against the same Arb evaluation showed that Arb's `hypgeom_1f1` is wrong where the
series terminates before a non-positive integer `b` with `x < 0`. python-flint 0.9.0 returns:

- `4.8e-19` with radius `9e-95` for `M(-2, -5, -50)`, which is the polynomial `1 + 0.4x + 0.05x^2 =
  106`;
- NaN for `M(-2, -5, -700) = 24221`;
- the exact `2.65` for `M(-2, -5, 3)`.

No point of the version-2 sets reaches the defect. The B set's three terminating points with a
non-positive integer `b` or `c` (`2F1(-1, 0.75, -2, 0.5)`, `2F1(0.75, -1, -2, 0.5)`,
`M(-1, -2, 0.5)`) have `x > 0`, and the oracle's values there are the exact polynomials.

The rest of that data check:

- **Agreement.** The other 1,369 rows agree with Arb to at most `8.2e-33` relative, apart from
  rows whose Df64 low word is subnormal (values near `1e-300` and below) and rows where both sides
  overflow.
- **The row Arb did not resolve.** `2F1(-12345.5, 0.75, 1.5, 0.5)` is unresolved at 8192 bits;
  Arb resolves it at 32768 bits to `0.001038465890446838493435816 ± 3.3e-28`, which agrees with
  the data.

## Commands

Run from `6760cc6` (`crosscheck.json` was written at `8c3fa21`, whose script is unchanged at
`6760cc6`), under the host's job gate:

```text
uv run --python 3.12 python -I scripts/crosscheck_hypergeometric_v2.py --run data/hypergeometric-v2/runs/crosscheck-8c3fa21 --workers 6
uv run --python 3.12 python -I scripts/arbitrate_hypergeometric_v2.py --run data/hypergeometric-v2/runs/crosscheck-8c3fa21
```

Records: `data/hypergeometric-v2/runs/crosscheck-8c3fa21/` (`crosscheck.json`, `summary.md`,
`arbitration.json`).
