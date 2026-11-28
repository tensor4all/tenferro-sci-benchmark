"""Identities checked in Arb through the oracle's own evaluators (`benchlib.functions.EVAL`,
`benchlib.arbref._arb_value`), so that a wrong mapping (argument order, branch, scaling, sign
convention) fails here. Each identity is evaluated as a ball at rising precision (Arb's balls
widen in some regimes, for example J and Y near x = 100 at 256 bits); it holds when a ball
contains 0 and is tight, and fails as soon as a ball excludes 0. Negative controls show that
the checks reject plausible wrong mappings.
"""

import pytest
from flint import arb, ctx

from benchlib import fp
from benchlib.arbref import _arb_value, evaluate
from benchlib.functions import EVAL

XS = [0.125, 0.5, 1.0, 3.0, 7.5, 30.0, 123.25, 1e5]


def F(name, x, n=None):
    m, e = fp.to_dyadic(x)
    return _arb_value(name, n, m, e)


def check(thunk, bits: int = 150) -> bool:
    """`thunk()` returns `(residual, scale)` at the current precision. True when, at some
    precision up to 4096 bits, the residual's ball contains 0 and is below 2^-bits |scale|;
    False as soon as a ball excludes 0 (the identity is violated), or if it never gets tight."""
    old = ctx.prec
    try:
        for prec in (256, 512, 1024, 2048, 4096):
            ctx.prec = prec
            r, scale = thunk()
            if not r.contains(0):
                return False
            if abs(r).upper() < abs(scale).lower() * arb(2) ** (-bits):
                return True
        return False
    finally:
        ctx.prec = old


@pytest.mark.parametrize("x", XS)
def test_wronskian_j_y(x):
    """J1 Y0 - J0 Y1 = 2/(pi x) (DLMF 10.5.2 with nu = 0)."""
    X = arb(x)
    assert check(
        lambda: (F("j1", x) * F("y0", x) - F("j0", x) * F("y1", x) - 2 / (arb.pi() * X), 1 / X)
    )


@pytest.mark.parametrize("x", XS)
def test_wronskian_i_k(x):
    """I0 K1 + I1 K0 = 1/x (DLMF 10.28.2 with nu = 0), unscaled and scaled (the scale factors
    e^-x and e^x cancel)."""
    X = arb(x)
    assert check(lambda: (F("i0", x) * F("k1", x) + F("i1", x) * F("k0", x) - 1 / X, 1 / X))
    assert check(lambda: (F("i0e", x) * F("k1e", x) + F("i1e", x) * F("k0e", x) - 1 / X, 1 / X))


@pytest.mark.parametrize("x", [-3.0, -0.5, 0.5, 3.0, 700.0])
def test_scaled_i_k(x):
    """i0e = e^-|x| I0, i1e = e^-|x| I1 (odd), k0e = e^x K0, k1e = e^x K1."""
    X = arb(x)
    assert check(lambda: (F("i0e", x) - (-abs(X)).exp() * F("i0", x), F("i0e", x)))
    assert check(lambda: (F("i1e", x) - (-abs(X)).exp() * F("i1", x), F("i1e", x)))
    if x > 0:
        assert check(lambda: (F("k0e", x) - X.exp() * F("k0", x), F("k0e", x)))
        assert check(lambda: (F("k1e", x) - X.exp() * F("k1", x), F("k1e", x)))


def test_scaled_negative_control():
    """Without the scale factor the check fails."""
    assert not check(lambda: (F("k0e", 3.0) - F("k0", 3.0), F("k0e", 3.0)))


@pytest.mark.parametrize("x", [0.5, 2.0, 40.0])
@pytest.mark.parametrize("n", [1, 5, 31, 100])
def test_order_recurrences(x, n):
    """K_(n+1) = K_(n-1) + (2n/x) K_n and Y_(n+1) = (2n/x) Y_n - Y_(n-1) (DLMF 10.29.1, 10.6.1),
    and K_0, Y_1 agree with k0, y1."""
    X = arb(x)
    assert check(
        lambda: (F("kn", x, n + 1) - F("kn", x, n - 1) - 2 * n / X * F("kn", x, n), F("kn", x, n + 1))
    )
    assert check(
        lambda: (
            F("yn", x, n + 1) - 2 * n / X * F("yn", x, n) + F("yn", x, n - 1),
            abs(F("yn", x, n + 1)) + abs(F("yn", x, n - 1)),
        )
    )
    assert check(lambda: (F("kn", x, 0) - F("k0", x), F("k0", x)))
    assert check(lambda: (F("yn", x, 1) - F("y1", x), F("y1", x)))


@pytest.mark.parametrize("x", [1e-10, 0.5, 1.0, 20.0, 700.0])
def test_e1_is_minus_ei_of_minus_x(x):
    """E1(x) = -Ei(-x) for x > 0 (DLMF 6.2.6), and E_1 = E1."""
    assert check(lambda: (F("exp1", x) + F("expi", -x), F("exp1", x)))
    assert check(lambda: (F("expn", x, 1) - F("exp1", x), F("exp1", x)))


@pytest.mark.parametrize("x", [0.5, 1.0, 5.0, 26.0])
@pytest.mark.parametrize("n", [1, 2, 10, 51, 100])
def test_expn_recurrence_fixes_the_argument_order(x, n):
    """n E_(n+1)(x) = e^-x - x E_n(x) (DLMF 8.19.12). python-flint's `arb(x).expint(n)` is
    E_n(x); the negative control evaluates the swapped call `arb(n).expint(x)`, which fails."""
    X = arb(x)
    assert check(lambda: (n * F("expn", x, n + 1) - ((-X).exp() - X * F("expn", x, n)), (-X).exp()))

    def swapped(nn):
        return arb(nn).expint(X)

    assert not check(lambda: (n * swapped(n + 1) - ((-X).exp() - X * swapped(n)), (-X).exp()))


@pytest.mark.parametrize("x", [2.0**-60, 0.1, 0.3, 0.75, 1.0 - 2.0**-30])
def test_spence_reflection(x):
    """spence(x) + spence(1 - x) = pi^2/6 - ln(x) ln(1 - x) for 0 < x < 1 (DLMF 25.12.6 with
    spence(x) = Li2(1 - x)); spence(1 - x) = Li2(x) is taken from the exact x."""
    X = arb(x)
    assert check(
        lambda: (F("spence", x) + X.polylog(2) - (arb.pi() ** 2 / 6 - X.log() * (1 - X).log()), arb(1))
    )


@pytest.mark.parametrize("x", [2.5, 10.0, 1e10, 1e300])
def test_spence_inversion(x):
    """Li2(1 - x) + Li2(1 - 1/x) = -ln^2(x)/2 for x > 0 (DLMF 25.12.4 with z = 1 - x)."""
    X = arb(x)
    assert check(lambda: (F("spence", x) + (1 - 1 / X).polylog(2) + X.log() ** 2 / 2, X.log() ** 2))


def test_spence_convention_negative_control():
    """spence(0.1) is Li2(0.9), not Li2(0.1) (the other common convention)."""
    X = arb(0.1)
    assert not check(lambda: (F("spence", 0.1) - X.polylog(2), X.polylog(2)))
    assert check(lambda: (F("spence", 0.1) - (1 - X).polylog(2), arb(1)))


@pytest.mark.parametrize("x", [0.5, 1.0, 9.0, 100.0])
def test_shi_chi_ei(x):
    """Shi + Chi = Ei and Chi - Shi = -E1 for x > 0 (DLMF 6.2.15, 6.2.16)."""
    assert check(lambda: (F("shi", x) + F("chi", x) - F("expi", x), F("expi", x)))
    assert check(lambda: (F("chi", x) - F("shi", x) + F("exp1", x), F("shi", x)))


@pytest.mark.parametrize("x", [0.5, 3.0, 1e3])
def test_odd_even_and_real_part(x):
    """Si and Shi are odd; Ci(-x) and Chi(-x) are the real parts Ci(x), Chi(x) (the imaginary
    part is pi, DLMF 6.4.4 and 6.4.5), as the arm contract says."""
    assert check(lambda: (F("si", -x) + F("si", x), F("si", x)))
    assert check(lambda: (F("shi", -x) + F("shi", x), F("shi", x)))
    assert check(lambda: (F("ci", -x) - F("ci", x), F("ci", x)))
    assert check(lambda: (F("chi", -x) - F("chi", x), F("chi", x)))


@pytest.mark.parametrize("x", [-0.36787944117144, -0.3, -0.01, -1e-300])
def test_lambertw_both_branches(x):
    """w e^w = x on W0 and W-1, with W0 > -1 > W-1 off the branch point (DLMF 4.13)."""
    X = arb(x)
    for name in ("lambertw0", "lambertwm1"):
        assert check(lambda: (EVAL[name](X, None) * EVAL[name](X, None).exp() - X, X))
    ctx.prec = 256
    assert EVAL["lambertw0"](X, None) > -1 > EVAL["lambertwm1"](X, None)


@pytest.mark.parametrize("x", [1e-300, 1e-5, 0.5, -0.5, -40.0, 700.0])
def test_exprel(x):
    """x exprel(x) + 1 = e^x."""
    X = arb(x)
    assert check(lambda: (X * F("exprel", x) + 1 - X.exp(), X.exp() + 1))


@pytest.mark.parametrize("x", [650.0, 699.0, 701.0, 800.0])
def test_scaled_exp1_both_formulas(x):
    """x e^x E1(x) = x U(1, 1, x) on both sides of the switch in `functions._scaled_exp1`."""
    X = arb(x)
    assert check(lambda: (X * X.exp() * X.expint(1) - X * X.hypgeom_u(1, 1), arb(1)))


@pytest.mark.parametrize(
    "name,n,x",
    [("j0", None, 1e22), ("yn", 51, 25.5), ("expn", 51, 25.5), ("k1", None, 600.0), ("ci", None, 1e15)],
)
def test_ziv_result_matches_an_independent_high_precision_rounding(name, n, x):
    """The record's correctly rounded f64 equals the rounding of a separate 512-bit
    evaluation, and its double-double is within 2^-106 relative of it."""
    r = evaluate(name, n, x, 0.0, "df64")
    ctx.prec = 512
    y = F(name, x, n)
    m, e = y.mid().man_exp()
    assert fp.bits(fp.round_dyadic(int(m), int(e))) == fp.bits(r["rn"])
    assert abs(arb(r["dd_hi"]) + arb(r["dd_lo"]) - y) < abs(y) * arb(2) ** -106
