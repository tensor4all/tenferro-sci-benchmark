"""The derived switch points of inputs/switch_points.yaml (version 2, tenferro-sci-rs c4f6c2e) that
are not a literal of the source: each is computed here, printed as YAML-ready hex floats, and
copied into the YAML (tests/test_switch_points.py recomputes the f64 ones).

    uv run --python 3.12 python -I inputs/derive_switch_points.py

* `y1_inv_overflow`: the largest x with `RN(1/x) = +inf` (xsf/j1.rs `(1.0 / x).is_infinite()`;
  the branch is taken at and below it).
* `lambertw_branch_fix`: `Z0 + 2^-8` and `Z0 + 2^-9`, exact in f64 (xsf/lambertw.rs
  `branch_sqrt`, `d < limit` with `d = z - Z0` exact by Sterbenz; the branch is taken below).
* `kn_series_guard(n)`: the largest x <= 2 at which one of the four overflow tests of xsf's `kn`
  series fires for order n (xsf/kn.rs, the `return kn_recurrence(n as u64, x)` lines), found by
  bisection over the f64 ordinals with the tests transcribed in IEEE binary64 (Python floats; the
  Rust code has no fused operations there). The tests are monotone in x on (0, 2]: checked here
  on 4000 points per order.
* `kn_rescale(n)`: where `exp(x) K_n(x)` crosses `2^1024 - 2^970` (the scaled recurrence value
  that `RN` overflows), by Arb bisection over the f64 inputs: below it the recurrence of xsf/kn.rs
  and generic/bessel.rs rescales by 2^-512. The scaled values grow with j, so the last step
  (`K_n`) is the first to overflow. This is the location in exact arithmetic; the computed
  recurrence carries up to about 0.75 ulp per order of relative error, so the computed switch can
  sit a few ulps of x away (the B neighbours are +-1 ulp; set W searches further).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchlib import fp  # noqa: E402

MAX = sys.float_info.max
Z0 = -0.36787944117144232160


def _ord(x: float) -> int:
    return fp.bits(x)  # positive x only


def _bisect_last_true(pred, lo: float, hi: float) -> float:
    """The largest f64 x in [lo, hi] with pred(x), for pred true at lo, false at hi and
    monotone (true below, false above)."""
    assert pred(lo) and not pred(hi), (lo, hi)
    a, b = _ord(lo), _ord(hi)
    while b - a > 1:
        m = (a + b) // 2
        if pred(fp.from_bits(m)):
            a = m
        else:
            b = m
    return fp.from_bits(a)


def y1_inv_overflow() -> float:
    return _bisect_last_true(lambda x: math.isinf(1.0 / x), fp.MIN_SUBNORMAL, 1e-300)


def lambertw_branch_fix() -> dict[str, float]:
    out = {}
    for name, limit in (("lambertw0", 2.0**-8), ("lambertwm1", 2.0**-9)):
        z = Z0 + limit
        assert z - Z0 == limit  # exact
        out[name] = z
    return out


def kn_series_guard_fires(n: int, x: float) -> bool:
    """The overflow tests of xsf/kn.rs's series (n >= 2, 0 < x <= 2), in binary64."""
    tox = 2.0 / x
    fn_ = 1.0
    k = 1.0
    for _ in range(1, n):
        k += 1.0
        fn_ *= k
    zmn = tox
    nk1f = fn_ / float(n)
    kf = 1.0
    s = nk1f
    z = -(0.25 * x * x)
    zn = 1.0
    for i in range(1, n):
        nk1f /= float(n - i)
        kf *= float(i)
        zn *= z
        t = nk1f * zn / kf
        s += t
        if (MAX - abs(t)) < abs(s):
            return True
        if (tox > 1.0) and ((MAX / tox) < zmn):
            return True
        zmn *= tox
    s *= 0.5
    t = abs(s)
    if (zmn > 1.0) and ((MAX / zmn) < t):
        return True
    if (t > 1.0) and ((MAX / t) < zmn):
        return True
    return False


def kn_series_guard(n: int) -> float:
    pred = lambda x: kn_series_guard_fires(n, x)  # noqa: E731
    x = _bisect_last_true(pred, fp.MIN_SUBNORMAL, 2.0)
    # Monotone: true on a log grid below x, false above.
    for i in range(2000):
        lo = x * 2.0 ** (-(i + 1) * 1074 / 2000.0)
        if lo >= fp.MIN_SUBNORMAL:
            assert pred(lo), (n, lo)
        hi = x * 2.0 ** ((i + 1) * math.log2(2.0 / x) / 2000.0)
        if hi <= 2.0 and hi > x:
            assert not pred(hi), (n, hi)
    return x


def kn_rescale(n: int) -> float:
    from flint import arb, ctx

    def above(x: float) -> bool:
        m, e = fp.to_dyadic(x)
        for prec in (128, 256, 512, 1024, 2048, 4096, 8192):
            ctx.prec = prec
            xa = arb((m, e))
            target = arb(((1 << 54) - 1, 970))  # exact at any precision
            d = xa.exp() * xa.bessel_k(n) - target
            if d > 0:
                return True
            if d < 0:
                return False
        raise RuntimeError(f"undecided at {x!r}")

    return _bisect_last_true(above, fp.MIN_SUBNORMAL, 1e5)


def main() -> None:
    print(f"y1_inv_overflow: {fp.hexf(y1_inv_overflow())} {y1_inv_overflow()!r}")
    for k, v in lambertw_branch_fix().items():
        print(f"lambertw_branch_fix {k}: {fp.hexf(v)} {v!r}")
    for n in (2, 3, 5, 10, 20, 31):
        v = kn_series_guard(n)
        print(f"kn_series_guard n={n}: {fp.hexf(v)} {v!r}")
    from benchlib.functions import ORDERS

    for n in ORDERS:
        if n >= 2:
            v = kn_rescale(n)
            print(f"kn_rescale n={n}: {fp.hexf(v)} {v!r}")


if __name__ == "__main__":
    main()
