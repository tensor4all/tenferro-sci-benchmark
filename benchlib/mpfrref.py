"""The second, independent reference of docs/protocol.md §3: MPFR through gmpy2.

`mpfr_value(name, order, hi, lo)` returns `(rounded f64, method)` or None where MPFR does not
provide the function. Methods:

* `METHOD_DIRECT`: the MPFR function itself, correctly rounded to binary64 with gradual underflow
  (`gmpy2.ieee(64)`): `j0 j1 y0 y1 yn`, `eint` for `expi`, `-eint(-x)` for E1 (`exp1` and
  `expn` with n = 1), `li2(1 - x)` for `spence` with `1 - x` formed exactly.
* `METHOD_RECURRENCE`: `yn` where `mpfr_yn` is too slow to run on the sets (see `yn_direct_ok`):
  MPFR's `y0` and `y1` and the forward recurrence `Y_(k+1) = (2k/x) Y_k - Y_(k-1)` (stable: Y is
  the dominant solution for x < n, and errors grow only linearly for x > n), at 256 and at 320
  bits; the two must round to the same f64, otherwise the method is METHOD_UNSTABLE and the
  point is not compared. This is not the protocol's MPFR check: the report counts it apart.

Inputs are converted exactly (`hi + lo` as an integer times a power of two). The comparison is
made only where the Arb oracle's class is finite (a real value at a finite input in the domain);
the special inputs and the points outside the domain have no MPFR counterpart under the same
convention (for example MPFR's `j0(+inf) = +0` is a convention, the oracle's limit is an
unsigned 0).
"""

from __future__ import annotations

import math

import gmpy2
from gmpy2 import mpfr

from . import fp
from .arbref import exact_input

METHOD_NONE = 0
METHOD_DIRECT = 1
METHOD_RECURRENCE = 2
METHOD_UNSTABLE = 3

METHOD_NAMES = {
    METHOD_NONE: "none",
    METHOD_DIRECT: "mpfr",
    METHOD_RECURRENCE: "mpfr-y0y1-recurrence",
    METHOD_UNSTABLE: "recurrence-unstable",
}

PROVIDED = {"j0", "j1", "y0", "y1", "yn", "exp1", "expi", "spence", "expn"}

_IEEE = gmpy2.ieee(64)


def provides(name: str, order: int | None) -> bool:
    if name == "expn":
        return order == 1
    return name in PROVIDED


def yn_direct_ok(n: int, x: float) -> bool:
    """Where `mpfr_yn` (MPFR 4.2.2) runs in reasonable time.

    Measured on this host (worklog 2026-11-28): the cost of `mpfr_yn(n, x)` grows with n for
    every x below MPFR's switch to the asymptotic expansion (27-74 ms at n = 1000 even where the
    result overflows, 15 ms at n = 500, 2.7 ms at n = 200) and steeply with x up to that switch
    (n = 200: 0.96 s at x = 6000, 15.6 s at 20000, 58 us at 30000; n = 1000: 2.8 s at 10^4, 42 s
    at 3 * 10^4, 73 us at 10^6). Direct for n <= 100 (at most about 0.2 s, at x = 3000) and, for
    larger n, above x = 2 n^2, where the asymptotic expansion runs.
    """
    return n <= 100 or x > 2.0 * n * n


def _exact_mpfr(m: int, e: int) -> mpfr:
    with gmpy2.local_context(gmpy2.context(), precision=max(abs(m).bit_length(), 2)):
        v = gmpy2.mul_2exp(mpfr(m), e)
    return v


def _round_mpfr(v: mpfr) -> float:
    """An MPFR value (any precision and exponent) rounded to binary64, nearest even."""
    if gmpy2.is_nan(v):
        return math.nan
    if gmpy2.is_infinite(v):
        return math.inf if v > 0 else -math.inf
    if gmpy2.is_zero(v):
        return -0.0 if gmpy2.is_signed(v) else 0.0
    m, e = v.as_mantissa_exp()
    return fp.round_dyadic(int(m), int(e))


def _direct(fn, x: mpfr) -> float:
    with gmpy2.local_context(_IEEE):
        return float(fn(x))


def _yn_recurrence(n: int, x: mpfr, prec: int) -> float:
    with gmpy2.local_context(gmpy2.context(), precision=prec):
        a, b = gmpy2.y0(x), gmpy2.y1(x)
        if n == 0:
            return _round_mpfr(a)
        two_over_x = 2 / x
        for k in range(1, n):
            a, b = b, (two_over_x * k) * b - a
        return _round_mpfr(b)


def mpfr_value(name: str, order: int | None, hi: float, lo: float) -> tuple[float, int]:
    m, e = exact_input(hi, lo)
    x = _exact_mpfr(m, e)
    if name == "j0":
        return _direct(gmpy2.j0, x), METHOD_DIRECT
    if name == "j1":
        return _direct(gmpy2.j1, x), METHOD_DIRECT
    if name == "y0":
        return _direct(gmpy2.y0, x), METHOD_DIRECT
    if name == "y1":
        return _direct(gmpy2.y1, x), METHOD_DIRECT
    if name == "yn":
        assert order is not None
        if yn_direct_ok(order, abs(hi)):
            return _direct(lambda v: gmpy2.yn(order, v), x), METHOD_DIRECT
        a = _yn_recurrence(order, x, 256)
        b = _yn_recurrence(order, x, 320)
        if fp.bits(a) != fp.bits(b):
            return a, METHOD_UNSTABLE
        return a, METHOD_RECURRENCE
    if name == "expi":
        return _direct(gmpy2.eint, x), METHOD_DIRECT
    if name == "exp1" or (name == "expn" and order == 1):
        # E1(x) = -Ei(-x) for x > 0: -x is formed exactly, and RN(-Ei(-x)) = -RN(Ei(-x)).
        return -_direct(gmpy2.eint, _exact_mpfr(-m, e)), METHOD_DIRECT
    if name == "spence":
        om, oe = fp.dyadic_sub(1, 0, m, e)
        return _direct(gmpy2.li2, _exact_mpfr(om, oe)), METHOD_DIRECT
    raise KeyError(name)
