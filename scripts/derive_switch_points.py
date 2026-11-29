"""The derived switch points of data/instances/switch_points.yaml (version 2 at tenferro-sci-rs c4f6c2e,
version 3 at d34c317) that are not a literal of the source: each is computed here, printed as
YAML-ready hex floats, and copied into the YAML (tests/test_switch_points.py recomputes the
binary64 ones and checks the Arb ones at the value and its next_up).

    uv run --python 3.12 python -I scripts/derive_switch_points.py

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

Version 3 (d34c317):

* `exprel_expm1_overflow`: the largest x with `RN(e^x - 1)` finite (Arb; xsf/log_exp.rs
  `em1.is_infinite()`, e^x in two halves above it); `math.expm1` (the C library's, as Rust's
  `exp_m1`) agrees on this host.
* `shichi_cosh_overflow`: the largest x with `RN(cosh x)` finite (Arb; xsf/shichi.rs
  `ch.is_infinite() || sh.is_infinite()`, cosh overflows first); `math.cosh` agrees.
* `yn_step_overflow(n, typ)`: the largest x at which the last step of the forward recurrence
  overflows while it is rescaled by 2^-64 (xsf/yn.rs `an.is_infinite()`, generic/bessel.rs
  `!an.is_finite() && inv.is_finite()`), in exact arithmetic: f64 evaluates `(r Y_(n-1)) / x` with
  `r = 2(n - 1)`, so the step overflows where `max(|r Y_(n-1)|, |r Y_(n-1)| / x)` reaches
  `2^1024 - 2^970`; Df64 evaluates `((2/x) (n - 1)) Y_(n-1)`, so where `|r Y_(n-1)| / x` does.
  `|Y_(n-1)|` decreases on `(0, 0.8 n)`, and the last step is the largest, so it is the first to
  overflow. Below the point the rescaled step runs; where `Y_n` itself overflows it gives -inf.
* `kn_unscale_quarter(n)`: where `p = v exp(-r)` overflows in kn's `unscale_exp` (xsf/kn.rs and
  generic/bessel.rs `p.is_infinite()`, the quarter-then-scale path). With one rescaling,
  `v = exp(x) K_n(x) 2^-512` and `p = K_n(x) 2^(q - 512)`, `q = round(x log2 e)` (binary64 product,
  rounded half away from zero, as `f64::round`). It is reachable only where `K_n` is finite there
  (`q > 512`), which among the campaign's orders is `n = 1000`. The points are the ends of the
  x-intervals on which `p >= 2^1024 - 2^970` above the second rescaling point (where
  `exp(x) K_n(x) = (2^1024 - 2^970) 2^512`); exact-arithmetic locations, as `kn_rescale`.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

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


T_OVF = (1 << 54) - 1, 970  # 2^1024 - 2^970


def _arb_sign(thunk, x) -> int:
    """The sign of an Arb expression of x, raising the precision until it is decided."""
    from flint import ctx

    for prec in (128, 256, 512, 1024, 2048, 4096, 8192):
        ctx.prec = prec
        d = thunk()
        if d > 0:
            return 1
        if d < 0:
            return -1
    raise RuntimeError(f"undecided at {x!r}")


def _arb_x(x: float):
    from flint import arb

    return arb(fp.to_dyadic(x))


def _t_ovf():
    from flint import arb

    return arb(T_OVF)


def exprel_expm1_overflow() -> float:
    pred = lambda x: _arb_sign(lambda: _arb_x(x).expm1() - _t_ovf(), x) < 0  # noqa: E731
    return _bisect_last_true(pred, 700.0, 720.0)


def shichi_cosh_overflow() -> float:
    pred = lambda x: _arb_sign(lambda: _arb_x(x).cosh() - _t_ovf(), x) < 0  # noqa: E731
    return _bisect_last_true(pred, 700.0, 720.0)


def yn_step_overflows(n: int, typ: str, x: float) -> bool:
    """The last step of the Y_n recurrence at x overflows (exact arithmetic; see above)."""

    def d():
        xa = _arb_x(x)
        p = abs(xa.bessel_y(n - 1)) * (2 * (n - 1))
        q = p / xa
        v = p if (typ == "f64" and x >= 1.0) else q  # f64: the larger of the two
        return v - _t_ovf()

    return _arb_sign(d, x) >= 0


def yn_step_overflow(n: int, typ: str) -> float:
    return _bisect_last_true(lambda x: yn_step_overflows(n, typ, x), fp.MIN_SUBNORMAL, 0.8 * max(n, 1))


def round_half_away(v: float) -> int:
    q = math.floor(v)
    return q + 1 if v - q >= 0.5 else q


def kn_q(x: float) -> int:
    return round_half_away(x * 1.4426950408889634)  # core::f64::consts::LOG2_E, binary64 product


def kn_p_overflows(n: int, x: float) -> bool:
    """p = K_n(x) 2^(q(x) - 512) >= 2^1024 - 2^970 (one rescaling)."""
    from flint import arb

    q = kn_q(x)
    return _arb_sign(lambda: _arb_x(x).bessel_k(n) * arb(2) ** (q - 512) - _t_ovf(), x) >= 0


def kn_rescale_m(n: int, m: int) -> float:
    """The largest x with exp(x) K_n(x) >= (2^1024 - 2^970) 2^(512 (m - 1)) (m = 1: kn_rescale)."""
    from flint import arb

    def above(x):
        return _arb_sign(lambda: _arb_x(x).exp() * _arb_x(x).bessel_k(n) - _t_ovf() * arb(2) ** (512 * (m - 1)), x) > 0

    return _bisect_last_true(above, fp.MIN_SUBNORMAL, 1e5)


def kn_unscale_quarter(n: int) -> list[float]:
    """The ends of the intervals of p >= T above the second rescaling point (empty where
    unreachable: K_n is above the f64 range there, q <= 512). Each interval [a, b] gives a (its
    first x, where one rescaling starts or q steps up) and b (its last x)."""
    x2 = fp.next_up(kn_rescale_m(n, 2))  # the first x with one rescaling
    if kn_q(x2) <= 512:
        return []
    x1 = kn_rescale_m(n, 1)  # above it, no rescaling
    out = []
    x = x2
    while x <= x1:
        q = kn_q(x)
        # the last f64 with the same q (binary64 rounding of x LOG2_E is monotone in x)
        last = min(_bisect_last_true(lambda y: kn_q(y) == q, x, x + 1.0), x1)
        if kn_p_overflows(n, x):
            if kn_p_overflows(n, last):
                end = last
            else:
                end = _bisect_last_true(lambda y: kn_p_overflows(n, y), x, last)
            out += [x, end]
        x = fp.next_up(last)
    return out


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
    v = exprel_expm1_overflow()
    print(f"exprel_expm1_overflow: {fp.hexf(v)} {v!r} (math.expm1 finite {math.isfinite(math.expm1(v))}, next_up overflows {_overflows(math.expm1, fp.next_up(v))})")
    v = shichi_cosh_overflow()
    print(f"shichi_cosh_overflow: {fp.hexf(v)} {v!r} (math.cosh finite {math.isfinite(math.cosh(v))}, next_up overflows {_overflows(math.cosh, fp.next_up(v))})")
    for n in ORDERS:
        if n >= 2:
            for typ in ("f64", "df64"):
                v = yn_step_overflow(n, typ)
                print(f"yn_step_overflow n={n} {typ}: {fp.hexf(v)} {v!r}")
    for n in ORDERS:
        if n >= 2:
            pts = kn_unscale_quarter(n)
            print(f"kn_unscale_quarter n={n}: {[fp.hexf(v) for v in pts]} {pts!r}")


def _overflows(f, x: float) -> bool:
    try:
        return math.isinf(f(x))
    except OverflowError:
        return True


if __name__ == "__main__":
    main()
