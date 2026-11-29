"""The §7 gate's reading of yn's Df64 bound at b26ba74 (scripts/specials_gate.py)."""

import math
import sys
from pathlib import Path

import mpmath as mp
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import specials_gate as g  # noqa: E402


def test_yn_units_are_the_documented_ones():
    # lib.rs at b26ba74: (4 |n| + 128) 2^-106 M_n for |n| >= 2
    assert [g.yn_df64_units(n) for n in (2, 100, -1000)] == [136.0, 528.0, 4128.0]


def test_yn_lower_bound_does_not_overflow_at_the_top_of_the_range():
    x = np.array([10.0, 1e300, 1.7976931348623157e308])
    got = g.yn_lower(x)
    assert np.all(np.isfinite(got)) and np.all(got > 0)
    for xi, gi in zip(x, got):
        assert math.isclose(gi, math.sqrt(2 / math.pi) / math.sqrt(xi), rel_tol=1e-15)
    # the naive sqrt(2/(pi x)) is 0 there (pi x overflows): the gate's first version allowed only
    # c |Y_n| at x = 1.6 * 2^1023 and reported 0.92 of the bound where the error is 4.3 units of M_n
    with np.errstate(over="ignore"):
        assert np.sqrt(2.0 / (np.pi * x[2])) == 0.0


def test_yn_lower_bound_is_below_the_modulus():
    # x M_n(x)^2 decreases to 2/pi for n >= 1 (Watson 13.74)
    for n, x in ((1, 3.0), (2, 2.5), (10, 11.0), (100, 150.0), (1000, 2000.0)):
        m = g.yn_modulus_arb(n, x, 0.0, float(mp.bessely(n, x)))
        assert g.yn_lower(x) <= m
        mp.mp.dps = 30
        assert math.isclose(m, float(mp.sqrt(mp.besselj(n, x) ** 2 + mp.bessely(n, x) ** 2)), rel_tol=1e-12)
