"""The oracle against published values, one or more per canonical function.

Each value is given to 20 significant digits, so the correctly rounded f64 of the oracle must lie
within half an ulp of it (plus the 1e-20 relative of the truncated decimal). A wrong mapping
(the order and argument swapped in E_n, the wrong branch of W, a missing scaling, the sign
convention of spence) moves the value by far more than that.

Sources: A&S = Abramowitz and Stegun, *Handbook of Mathematical Functions* (1964), tables at
x = 1 and x = 2 of chapters 5 (exponential, sine and cosine integrals) and 9 (Bessel functions,
including the scaled I and K of Table 9.8 and the zeros of Table 9.5); DLMF = NIST Digital Library
of Mathematical Functions, with the closed forms cited per row. The constants Omega (W0(1)),
Gompertz's constant (e E1(1)) and the zero of Ei are also OEIS decimal expansions.
"""

import math

import pytest
from flint import arb, ctx

from benchlib import fp
from benchlib.arbref import FLAG_F64, evaluate

# (function, order, x, reference value, source)
KNOWN = [
    ("j0", None, 1.0, "0.76519768655796655145", "A&S ch. 9, J0(1)"),
    ("j1", None, 1.0, "0.44005058574493351596", "A&S ch. 9, J1(1)"),
    ("j1", None, -1.0, "-0.44005058574493351596", "J1 odd (DLMF 10.4.1)"),
    ("y0", None, 1.0, "0.088256964215676957983", "A&S ch. 9, Y0(1)"),
    ("y1", None, 1.0, "-0.78121282130028871655", "A&S ch. 9, Y1(1)"),
    ("i0", None, 1.0, "1.2660658777520083356", "A&S ch. 9, I0(1)"),
    ("i1", None, 1.0, "0.56515910399248502721", "A&S ch. 9, I1(1)"),
    ("k0", None, 1.0, "0.42102443824070833334", "A&S ch. 9, K0(1)"),
    ("k1", None, 1.0, "0.60190723019723457474", "A&S ch. 9, K1(1)"),
    ("kn", 1, 1.0, "0.60190723019723457474", "K_1(1), A&S ch. 9"),
    ("yn", 1, 1.0, "-0.78121282130028871655", "Y_1(1), A&S ch. 9"),
    ("exp1", None, 1.0, "0.21938393439552027368", "A&S ch. 5, E1(1)"),
    ("exp1", None, 2.0, "0.048900510708061119567", "A&S ch. 5, E1(2)"),
    ("expi", None, 1.0, "1.8951178163559367555", "A&S ch. 5, Ei(1)"),
    ("expi", None, -1.0, "-0.21938393439552027368", "Ei(-1) = -E1(1) (DLMF 6.2.6)"),
    ("scaled_exp1", None, 1.0, "0.59634736232319407434", "e E1(1), Gompertz's constant"),
    ("expn", 1, 2.0, "0.048900510708061119567", "E_1(2) = E1(2)"),
    # E_2(1) = e^-1 - E_1(1) (DLMF 8.19.12); the swapped call would give E_1(2) = 0.0489...
    ("expn", 2, 1.0, "0.14849550677592204792", "e^-1 - E1(1), DLMF 8.19.12"),
    ("si", None, 1.0, "0.94608307036718301494", "A&S ch. 5, Si(1)"),
    ("si", None, -1.0, "-0.94608307036718301494", "Si is odd (DLMF 6.2.9)"),
    ("ci", None, 1.0, "0.33740392290096813466", "A&S ch. 5, Ci(1)"),
    ("ci", None, -1.0, "0.33740392290096813466", "Re Ci(-1) = Ci(1) (SciPy's convention)"),
    ("shi", None, 1.0, "1.0572508753757285146", "A&S ch. 5, Shi(1)"),
    ("chi", None, 1.0, "0.83786694098020824089", "A&S ch. 5, Chi(1)"),
    ("exprel", None, 1.0, "1.7182818284590452354", "e - 1"),
    ("lambertw0", None, 1.0, "0.56714329040978387300", "Omega constant, W0(1)"),
]


def _ref(s: str) -> float:
    return float(s)


@pytest.mark.parametrize("name,order,x,ref,source", KNOWN)
def test_published_value(name, order, x, ref, source):
    r = evaluate(name, order, x, 0.0, "f64")
    assert r["flags"] & FLAG_F64
    want = _ref(ref)
    tol = 0.5 * fp.ulp_of_float(want) + abs(want) * 1e-19
    assert abs(r["rn"] - want) <= tol, (name, order, x, r["rn"], ref, source)


def _closed(thunk) -> float:
    ctx.prec = 300
    v = thunk()
    m, e = v.mid().man_exp()
    return fp.round_dyadic(int(m), int(e))


@pytest.mark.parametrize(
    "name,x,thunk,source",
    [
        ("spence", 0.0, lambda: arb.pi() ** 2 / 6, "Li2(1) = pi^2/6, DLMF 25.12.3"),
        ("spence", 1.0, lambda: arb(0), "Li2(0) = 0"),
        (
            "spence",
            0.5,
            lambda: arb.pi() ** 2 / 12 - arb(2).log() ** 2 / 2,
            "Li2(1/2) = pi^2/12 - ln^2(2)/2, DLMF 25.12",
        ),
        ("spence", 2.0, lambda: -(arb.pi() ** 2) / 12, "Li2(-1) = -pi^2/12, DLMF 25.12"),
    ],
)
def test_spence_closed_forms(name, x, thunk, source):
    """spence(x) = Li2(1 - x) (SciPy's convention); the other convention, Li2(x), would give
    pi^2/6 at x = 1 and NaN at x = 2."""
    r = evaluate(name, None, x, 0.0, "f64")
    assert r["rn"] == _closed(thunk), source


@pytest.mark.parametrize(
    "n,value",
    [(2, 1.0), (3, 0.5), (5, 0.25), (1000, 1 / 999)],
)
def test_expn_at_zero(n, value):
    """E_n(0) = 1/(n - 1) for n >= 2 (DLMF 8.19.6 with x -> 0)."""
    r = evaluate("expn", n, 0.0, 0.0, "f64")
    assert r["rn"] == value


@pytest.mark.parametrize(
    "name,zero,source",
    [
        ("j0", "2.4048255576957727686", "A&S Table 9.5, j_{0,1}"),
        ("j1", "3.8317059702075123156", "A&S Table 9.5, j_{1,1}"),
        ("y0", "0.89357696627916752158", "A&S Table 9.5, y_{0,1}"),
        ("y1", "2.1971413260310170351", "A&S Table 9.5, y_{1,1}"),
        ("expi", "0.37250741078136663446", "DLMF 6.13, the zero of Ei"),
    ],
)
def test_zero_is_bracketed(name, zero, source):
    """The function changes sign between the f64 neighbours of a published zero."""
    z = float(zero)
    lo = evaluate(name, None, fp.next_down(z), 0.0, "f64")["rn"]
    hi = evaluate(name, None, fp.next_up(z), 0.0, "f64")["rn"]
    assert math.copysign(1.0, lo) != math.copysign(1.0, hi), source


def test_lambertw_branches():
    """W_{-1}(-ln(2)/2) = -2 ln 2 and W_0(-ln(2)/2) = -ln 2 (both solve w e^w = -ln(2)/2), DLMF 4.13."""
    x = _closed(lambda: -arb(2).log() / 2)
    w0 = evaluate("lambertw0", None, x, 0.0, "f64")["rn"]
    wm = evaluate("lambertwm1", None, x, 0.0, "f64")["rn"]
    assert abs(w0 - (-math.log(2))) < 1e-15
    assert abs(wm - (-2 * math.log(2))) < 1e-15


def test_scaled_bessel_values():
    """A&S Table 9.8 tabulates e^-x I_n(x) and e^x K_n(x); at x = 1 they are the products of the
    unscaled values above with e^-1 and e."""
    e = math.e
    for name, ref in [
        ("i0e", 1.2660658777520083356 / e),
        ("i1e", 0.56515910399248502721 / e),
        ("k0e", 0.42102443824070833334 * e),
        ("k1e", 0.60190723019723457474 * e),
    ]:
        r = evaluate(name, None, 1.0, 0.0, "f64")
        assert abs(r["rn"] - ref) <= 4 * fp.ulp_of_float(ref), name
