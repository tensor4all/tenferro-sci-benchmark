"""The exact rounding helpers against CPython's correctly rounded int/int division."""

import math
import random
from fractions import Fraction

from benchlib import fp


def reference(m: int, e: int) -> float:
    """CPython rounds Fraction -> float correctly (nearest even, gradual underflow), raising
    OverflowError where the rounded value would be infinite."""
    try:
        v = float(Fraction(m) * Fraction(2) ** e)
    except OverflowError:
        return math.inf if m > 0 else -math.inf
    if v == 0.0 and m < 0:
        return -0.0
    return v


def test_round_dyadic_matches_cpython_on_random_dyadics():
    rng = random.Random(1)
    for _ in range(20000):
        nb = rng.randint(1, 200)
        m = rng.getrandbits(nb) | 1
        if rng.random() < 0.5:
            m = -m
        e = rng.randint(-1300, 1100) - nb
        got, want = fp.round_dyadic(m, e), reference(m, e)
        assert fp.bits(got) == fp.bits(want), (m, e, got, want)


def test_round_dyadic_ties_subnormals_and_overflow():
    # exactly half the smallest subnormal rounds to +0 (even), just above it to 2^-1074
    assert fp.round_dyadic(1, -1075) == 0.0
    assert fp.round_dyadic(3, -1076) == fp.MIN_SUBNORMAL
    assert fp.bits(fp.round_dyadic(-1, -1075)) == fp.bits(-0.0)
    # 2^1024 - 2^970 is the first value that rounds to infinity
    assert fp.round_dyadic((1 << 54) - 1, 970) == math.inf
    assert fp.round_dyadic((1 << 55) - 3, 969) == fp.MAX
    # a tie between two normals goes to the even significand
    assert fp.round_dyadic((1 << 53) + 1, -53) == 1.0
    assert fp.round_dyadic((1 << 53) + 3, -53) == 1.0 + 2.0**-51


def test_nearest_dd_is_normalized_and_close():
    rng = random.Random(2)
    for _ in range(5000):
        m = rng.getrandbits(180) | (1 << 179)
        e = rng.randint(-1100, 800)
        hi, lo = fp.nearest_dd(m, e)
        if not math.isfinite(hi):
            continue
        assert fp.is_normalized(hi, lo)
        exact = Fraction(m) * Fraction(2) ** e
        err = abs(Fraction(hi) + Fraction(lo) - exact)
        if abs(exact) > 2.0**-960:
            assert err <= abs(exact) * Fraction(2) ** -106


def test_scaled_td_keeps_159_bits_at_every_scale():
    rng = random.Random(3)
    for _ in range(3000):
        m = rng.getrandbits(300) | (1 << 299)
        e = rng.randint(-1500, 1100)
        s, u0, u1, u2 = fp.scaled_td(m, e)
        assert 1.0 <= abs(u0) < 2.0
        exact = Fraction(m) * Fraction(2) ** (e - s)
        err = abs(Fraction(u0) + Fraction(u1) + Fraction(u2) - exact)
        assert err <= exact * Fraction(2) ** -158
