"""Exact binary64 and double-double helpers shared by the generators, the oracle and the scorer.

Every conversion here is exact integer arithmetic on dyadic numbers `m * 2**e`; nothing goes
through a decimal string or a rounded float operation (docs/protocol.md §3: inputs reach the
oracle without a decimal round trip).
"""

from __future__ import annotations

import math
import struct

MAX = 1.7976931348623157e308
MIN_NORMAL = 2.0**-1022
MIN_SUBNORMAL = 2.0**-1074

# Round-to-nearest overflows at and above this value (MAX + ulp(MAX)/2 = 2^1024 - 2^970).
OVERFLOW_BOUND = (1 << 1024) - (1 << 970)


def bits(x: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def from_bits(b: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", b & 0xFFFFFFFFFFFFFFFF))[0]


def hexf(x: float) -> str:
    """The input or output in hexadecimal: C99 `%a` form and the raw bits."""
    if math.isnan(x):
        return f"nan (0x{bits(x):016x})"
    return f"{float.hex(x)} (0x{bits(x):016x})"


def next_up(x: float) -> float:
    return math.nextafter(x, math.inf)


def next_down(x: float) -> float:
    return math.nextafter(x, -math.inf)


def step_ulps(x: float, k: int) -> float:
    """`x` moved by `k` representable steps (k < 0 moves down)."""
    for _ in range(abs(k)):
        x = next_up(x) if k > 0 else next_down(x)
    return x


def to_dyadic(x: float) -> tuple[int, int]:
    """Finite `x` as `(m, e)` with `x == m * 2**e` exactly (m may be 0 or negative)."""
    if not math.isfinite(x):
        raise ValueError("to_dyadic needs a finite value")
    if x == 0.0:
        return 0, 0
    m, e = math.frexp(x)  # x = m * 2**e, 0.5 <= |m| < 1, exact
    return int(m * (1 << 53)), e - 53


def round_dyadic(m: int, e: int, prec: int = 53, emin_quantum: int | None = -1074) -> float:
    """`m * 2**e` rounded to nearest, ties to even, to `prec` bits.

    With `emin_quantum = -1074` this is IEEE binary64 rounding with gradual underflow, and values
    at or above `2**1024 - 2**970` give infinity. With `emin_quantum = None` there is no lower
    exponent limit (the result must then be representable as a float; used for scaled values).
    A negative value that rounds to zero gives `-0.0`.
    """
    if m == 0:
        return 0.0
    neg = m < 0
    a = -m if neg else m
    nb = a.bit_length()
    ev = nb - 1 + e  # a * 2**e lies in [2**ev, 2**(ev+1))
    q = ev - (prec - 1)
    if emin_quantum is not None and q < emin_quantum:
        q = emin_quantum
    shift = q - e
    if shift <= 0:
        r = a << (-shift)
    elif shift > nb:
        # a * 2**e < 2**(q-1): below half a quantum, rounds to zero.
        r = 0
    elif shift == nb:
        # a * 2**e in [2**(q-1), 2**q): half a quantum or more.
        r = 0 if a == (1 << (nb - 1)) else 1
    else:
        r = a >> shift
        rem = a - (r << shift)
        half = 1 << (shift - 1)
        if rem > half or (rem == half and (r & 1)):
            r += 1
    if r == 0:
        return -0.0 if neg else 0.0
    # r <= 2**prec and q is the quantum exponent; the product is exact unless it overflows.
    if emin_quantum is not None and r.bit_length() + q > 1024:
        return -math.inf if neg else math.inf
    v = math.ldexp(float(r), q)
    return -v if neg else v


def binade(m: int, e: int) -> int:
    """`floor(log2(|m * 2**e|))` for `m != 0`."""
    return abs(m).bit_length() - 1 + e


def ulp_exponent_of_exact(ev: int) -> int:
    """Exponent of Zimmermann's ulp for an exact value in binade `ev`: `2**(ev-52)`, and the
    subnormal ulp `2**-1074` below the normal range."""
    return max(ev - 52, -1074)


def dyadic_sub(m1: int, e1: int, m2: int, e2: int) -> tuple[int, int]:
    """Exact `m1*2**e1 - m2*2**e2`."""
    if m2 == 0:
        return m1, e1
    if m1 == 0:
        return -m2, e2
    E = min(e1, e2)
    return (m1 << (e1 - E)) - (m2 << (e2 - E)), E


def nearest_dd(m: int, e: int) -> tuple[float, float]:
    """The normalized double-double nearest to `m * 2**e` (binary64 range, gradual underflow).

    `hi = RN(y)`, `lo = RN(y - hi)`, and `RN(hi + lo) == hi`. Overflow gives `(±inf, 0)`.
    """
    hi = round_dyadic(m, e)
    if not math.isfinite(hi):
        return hi, 0.0
    if hi == 0.0:
        return hi, 0.0
    hm, he = to_dyadic(hi)
    rm, re = dyadic_sub(m, e, hm, he)
    lo = round_dyadic(rm, re)
    if lo != 0.0 and hi + lo != hi:
        # `lo` rounded up to exactly half an ulp of `hi` and the tie went away from `hi`:
        # take the neighbour of `lo` towards zero, which keeps the pair normalized.
        lo = math.nextafter(lo, 0.0)
    return hi, lo


def scaled_td(m: int, e: int) -> tuple[int, float, float, float]:
    """`m * 2**e = 2**s * (u0 + u1 + u2)` with `1 <= |u0| < 2`, each `u_i` the rounded remainder
    (no exponent limit, so about 159 bits whatever the size of the value)."""
    s = binade(m, e)
    es = e - s
    u0 = round_dyadic(m, es, emin_quantum=None)
    r_m, r_e = dyadic_sub(m, es, *to_dyadic(u0))
    u1 = round_dyadic(r_m, r_e, emin_quantum=None) if r_m else 0.0
    if u1:
        r_m, r_e = dyadic_sub(r_m, r_e, *to_dyadic(u1))
    u2 = round_dyadic(r_m, r_e, emin_quantum=None) if (r_m and u1) else 0.0
    return s, u0, u1, u2


def renormalize(hi: float, lo: float) -> tuple[float, float]:
    """TwoSum: the normalized pair with the same exact sum (finite inputs)."""
    s = hi + lo
    bb = s - hi
    err = (hi - (s - bb)) + (lo - bb)
    return s, err


def is_normalized(hi: float, lo: float) -> bool:
    if not math.isfinite(hi):
        return lo == 0.0
    return hi + lo == hi and (hi != 0.0 or lo == 0.0)


def ulp_of_float(x: float) -> float:
    """The spacing above `|x|` in its binade (for generating inputs, not for scoring)."""
    x = abs(x)
    if x < MIN_NORMAL:
        return MIN_SUBNORMAL
    _, ex = math.frexp(x)
    return math.ldexp(1.0, ex - 53)
