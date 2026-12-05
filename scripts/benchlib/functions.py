"""The canonical functions of docs/arm-contract.md: domains, special values and Arb evaluators.

Classification codes (`CLS_*`) describe the mathematical value at an input:

* `FINITE`: a nonzero real value, which the oracle evaluates in Arb (its rounding may still
  underflow to zero or overflow to infinity; that is the class of the rounded value, see
  `scripts/oracle.py`).
* `POS_ZERO`, `NEG_ZERO`: the value (or the one-sided limit at a signed zero or an infinity) is
  zero with that sign.
* `ZERO`: the limit is zero with no sign (an oscillating function at infinity, such as
  `J0(+inf)`).
* `POS_INF`, `NEG_INF`: the value or limit is that infinity.
* `NAN`: no real value: a NaN input, a point outside the real domain (the function is complex
  there, for example `Y0(x < 0)`), or an infinity where no limit exists.

The values at the special inputs (NaN, ±0, ±inf) and outside the domain are mathematics, not
any arm's convention: an arm's documented contract is compared separately by the scorer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from flint import arb

CLS_FINITE = 0
CLS_POS_ZERO = 1
CLS_NEG_ZERO = 2
CLS_ZERO = 3
CLS_POS_INF = 4
CLS_NEG_INF = 5
CLS_NAN = 6

CLS_NAMES = {
    CLS_FINITE: "finite",
    CLS_POS_ZERO: "+0",
    CLS_NEG_ZERO: "-0",
    CLS_ZERO: "0",
    CLS_POS_INF: "+inf",
    CLS_NEG_INF: "-inf",
    CLS_NAN: "nan",
}

# The orders of the two-argument functions (docs/protocol.md §4).
ORDERS = (0, 1, 2, 3, 5, 10, 20, 31, 32, 50, 51, 100, 200, 500, 1000)


@dataclass(frozen=True)
class Special:
    """The value at a special input: a class, and for `CLS_FINITE` an Arb thunk."""

    cls: int
    value: Callable[[], arb] | None = None


@dataclass(frozen=True)
class Func:
    name: str
    has_order: bool
    # Behaviour for finite x < 0: "real" (evaluate), "nan" (complex value), "abs" (the real part,
    # which is the value at |x|: Ci and Chi), or "lambertw" (decided in `special_value`).
    negative: str
    # Signs drawn in R: True when x < 0 is in the real domain (docs/protocol.md §4).
    signed_r: bool
    # Functions in the condition-aware list of docs/protocol.md §5.
    condition_aware: bool = False
    # MPFR cross-check name (gmpy2), or None.
    mpfr: str | None = None


@dataclass(frozen=True)
class TupleFunc:
    """A fixed-arity real function added by the versioned hypergeometric extension.

    `arguments` names the positional scalar arguments in the input row. These records are kept
    separate from the version-1 unary/order catalog so existing input and result manifests retain
    their original meaning.
    """

    name: str
    arguments: tuple[str, ...]
    regions: tuple[str, ...]

    @property
    def arity(self) -> int:
        return len(self.arguments)


HYPERGEOMETRIC_FUNCS: dict[str, TupleFunc] = {
    f.name: f
    for f in (
        TupleFunc("hyp2f1", ("a", "b", "c", "x"), ("abs-x-lt-0.5", "0.5-x-0.9", "0.9-x-lt-1", "minus-1-x-minus-0.5", "x-lt-minus-1")),
        TupleFunc("hyp1f1", ("a", "b", "x"), ("x-minus-large", "x-minus-mid", "x-near-zero", "x-plus-mid", "x-plus-large")),
        TupleFunc("hyperu", ("a", "b", "x"), ("x-1e-6-1e-3", "x-1e-3-1e-1", "x-1e-1-10", "x-10-40", "x-40-1e3")),
    )
}


def _abs(x: arb) -> arb:
    return -x if x < 0 else x


FUNCS: dict[str, Func] = {
    f.name: f
    for f in [
        Func("j0", False, "real", True, condition_aware=True, mpfr="j0"),
        Func("j1", False, "real", True, condition_aware=True, mpfr="j1"),
        Func("y0", False, "nan", False, condition_aware=True, mpfr="y0"),
        Func("y1", False, "nan", False, condition_aware=True, mpfr="y1"),
        Func("i0", False, "real", True),
        Func("i1", False, "real", True),
        Func("i0e", False, "real", True),
        Func("i1e", False, "real", True),
        Func("k0", False, "nan", False),
        Func("k1", False, "nan", False),
        Func("k0e", False, "nan", False),
        Func("k1e", False, "nan", False),
        Func("kn", True, "nan", False),
        Func("yn", True, "nan", False, condition_aware=True, mpfr="yn"),
        Func("exp1", False, "nan", False, mpfr="exp1"),
        Func("expi", False, "real", True, condition_aware=True, mpfr="eint"),
        Func("scaled_exp1", False, "nan", False),
        Func("expn", True, "nan", False),
        Func("si", False, "real", True),
        Func("ci", False, "abs", True, condition_aware=True),
        Func("shi", False, "real", True),
        Func("chi", False, "abs", True, condition_aware=True),
        Func("spence", False, "nan", False, mpfr="li2"),
        Func("exprel", False, "real", True),
        Func("lambertw0", False, "lambertw", False),
        Func("lambertwm1", False, "lambertw", False),
    ]
}


def file_keys() -> list[tuple[str, int | None]]:
    """Every (function, order) that has its own input file."""
    keys: list[tuple[str, int | None]] = []
    for f in FUNCS.values():
        if f.has_order:
            keys.extend((f.name, n) for n in ORDERS)
        else:
            keys.append((f.name, None))
    return keys


def stem(name: str, order: int | None, typ: str) -> str:
    """File stem: `j0.f64`, `kn.n5.df64`."""
    return f"{name}.n{order}.{typ}" if order is not None else f"{name}.{typ}"


# ---------------------------------------------------------------------------
# Special inputs.
# ---------------------------------------------------------------------------


def _signed_zero(neg: bool) -> Special:
    return Special(CLS_NEG_ZERO if neg else CLS_POS_ZERO)


def _const(v: Callable[[], arb]) -> Special:
    return Special(CLS_FINITE, v)


def _one() -> arb:
    return arb(1)


def special_value(name: str, n: int | None, hi: float, x_is_neg: bool) -> Special | None:
    """The value at a NaN, signed zero or infinite input, or None for a finite nonzero input
    (whose domain is checked by `domain_class`). `x_is_neg` is the sign bit of the input."""
    if math.isnan(hi):
        return Special(CLS_NAN)
    if hi == 0.0:
        return _at_zero(name, n, x_is_neg)
    if math.isinf(hi):
        return _at_inf(name, n, hi < 0)
    return None


def _at_zero(name: str, n: int | None, neg: bool) -> Special:
    pinf, ninf = Special(CLS_POS_INF), Special(CLS_NEG_INF)
    table: dict[str, Special] = {
        "j0": _const(_one),
        "j1": _signed_zero(neg),
        "y0": ninf,
        "y1": ninf,
        "i0": _const(_one),
        "i1": _signed_zero(neg),
        "i0e": _const(_one),
        "i1e": _signed_zero(neg),
        "k0": pinf,
        "k1": pinf,
        "k0e": pinf,
        "k1e": pinf,
        "kn": pinf,
        "yn": ninf,
        "exp1": pinf,
        "expi": ninf,
        # x e^x E1(x) -> 0 from above as x -> 0+ (the domain is x >= 0, and -0 == 0).
        "scaled_exp1": Special(CLS_POS_ZERO),
        "si": _signed_zero(neg),
        "ci": ninf,
        "shi": _signed_zero(neg),
        "chi": ninf,
        "spence": _const(lambda: arb.pi() ** 2 / 6),
        "exprel": _const(_one),
        # W0(x) = x - x^2 + ...: odd to first order, so W0(-0) = -0.
        "lambertw0": _signed_zero(neg),
        "lambertwm1": ninf,
    }
    if name == "expn":
        assert n is not None
        if n <= 1:
            return pinf
        return _const(lambda: arb(1) / arb(n - 1))
    return table[name]


def _at_inf(name: str, n: int | None, neg: bool) -> Special:
    pinf, ninf, nan, zero = (
        Special(CLS_POS_INF),
        Special(CLS_NEG_INF),
        Special(CLS_NAN),
        Special(CLS_ZERO),
    )
    pz, nz = Special(CLS_POS_ZERO), Special(CLS_NEG_ZERO)
    if not neg:
        table = {
            "j0": zero,
            "j1": zero,
            "y0": zero,
            "y1": zero,
            "i0": pinf,
            "i1": pinf,
            "i0e": pz,
            "i1e": pz,
            "k0": pz,
            "k1": pz,
            "k0e": pz,
            "k1e": pz,
            "kn": pz,
            "yn": zero,
            "exp1": pz,
            "expi": pinf,
            "scaled_exp1": _const(_one),
            "expn": pz,
            "si": _const(lambda: arb.pi() / 2),
            "ci": zero,
            "shi": pinf,
            "chi": pinf,
            "spence": ninf,
            "exprel": pinf,
            "lambertw0": pinf,
            "lambertwm1": nan,
        }
    else:
        table = {
            "j0": zero,
            "j1": zero,
            "y0": nan,
            "y1": nan,
            "i0": pinf,
            "i1": ninf,
            "i0e": pz,
            "i1e": nz,
            "k0": nan,
            "k1": nan,
            "k0e": nan,
            "k1e": nan,
            "kn": nan,
            "yn": nan,
            "exp1": nan,
            "expi": nz,
            "scaled_exp1": nan,
            # E_0(x) = e^-x / x is real for x < 0 and tends to -inf; E_n, n >= 1, is complex.
            "expn": ninf if n == 0 else nan,
            "si": _const(lambda: -arb.pi() / 2),
            "ci": zero,  # the real part, Ci(|x|) -> 0
            "shi": ninf,
            "chi": pinf,  # the real part, Chi(|x|) -> +inf
            "spence": nan,
            "exprel": pz,
            "lambertw0": nan,
            "lambertwm1": nan,
        }
    return table[name]


def domain_class(name: str, n: int | None, x: arb) -> int:
    """For a finite nonzero exact input: CLS_FINITE inside the real domain, CLS_NAN outside."""
    f = FUNCS[name]
    if f.negative == "lambertw":
        # Below -1/e neither branch is real; W_{-1} is real on [-1/e, 0) only. `x` is exact and
        # -1/e is irrational, so the comparison terminates (raise the precision until it does).
        prec = 64
        while True:
            d = _with_prec(prec, lambda: x + 1 / arb.const_e())
            if d > 0:
                below = False
                break
            if d < 0:
                below = True
                break
            prec *= 2
        if below:
            return CLS_NAN
        if name == "lambertwm1" and x > 0:
            return CLS_NAN
        return CLS_FINITE
    if x < 0 and f.negative == "nan":
        if name == "expn" and n == 0:
            return CLS_FINITE
        return CLS_NAN
    return CLS_FINITE


def _with_prec(prec: int, thunk: Callable[[], arb]) -> arb:
    from flint import ctx

    old = ctx.prec
    ctx.prec = prec
    try:
        return thunk()
    finally:
        ctx.prec = old


# ---------------------------------------------------------------------------
# Arb evaluators for a finite nonzero input inside the domain.
# ---------------------------------------------------------------------------


def _scaled_exp1(x: arb) -> arb:
    # F(x) = x e^x E1(x) = x U(1, 1, x) (DLMF 13.6.6 and 6.2.1). The product form is faster for
    # moderate x; for large x, e^x and E1(x) separately lose the ball, U does not.
    if x < 700:
        return x * x.exp() * x.expint(1)
    return x * x.hypgeom_u(1, 1)


def _i1e(x: arb) -> arb:
    v = _abs(x).bessel_i(1, scaled=True)
    return -v if x < 0 else v


EVAL: dict[str, Callable[[arb, int | None], arb]] = {
    "j0": lambda x, n: x.bessel_j(0),
    "j1": lambda x, n: x.bessel_j(1),
    "y0": lambda x, n: x.bessel_y(0),
    "y1": lambda x, n: x.bessel_y(1),
    "i0": lambda x, n: x.bessel_i(0),
    "i1": lambda x, n: x.bessel_i(1),
    "i0e": lambda x, n: _abs(x).bessel_i(0, scaled=True),
    "i1e": lambda x, n: _i1e(x),
    "k0": lambda x, n: x.bessel_k(0),
    "k1": lambda x, n: x.bessel_k(1),
    "k0e": lambda x, n: x.bessel_k(0, scaled=True),
    "k1e": lambda x, n: x.bessel_k(1, scaled=True),
    "kn": lambda x, n: x.bessel_k(n),
    "yn": lambda x, n: x.bessel_y(n),
    "exp1": lambda x, n: x.expint(1),
    "expi": lambda x, n: x.ei(),
    "scaled_exp1": lambda x, n: _scaled_exp1(x),
    # python-flint: arb(x).expint(n) is E_n(x) (argument first, order second).
    "expn": lambda x, n: x.expint(n),
    "si": lambda x, n: x.si(),
    "ci": lambda x, n: _abs(x).ci(),
    "shi": lambda x, n: x.shi(),
    "chi": lambda x, n: _abs(x).chi(),
    "spence": None,  # type: ignore[dict-item]  # needs the exact 1 - x: see oracle.evaluate
    "exprel": lambda x, n: x.expm1() / x,
    "lambertw0": lambda x, n: x.lambertw(0),
    "lambertwm1": lambda x, n: x.lambertw(-1),
}


def condition_number(name: str, n: int | None, x: arb, y: arb) -> arb:
    """kappa = |x f'(x) / f(x)| (docs/protocol.md §5) from the derivative identities."""
    ax = _abs(x)
    if name == "j0":  # J0' = -J1
        return _abs(x * x.bessel_j(1) / y)
    if name == "j1":  # J1' = J0 - J1/x
        return _abs(x * x.bessel_j(0) / y - 1)
    if name == "y0":  # Y0' = -Y1
        return _abs(x * x.bessel_y(1) / y)
    if name == "y1":  # Y1' = Y0 - Y1/x
        return _abs(x * x.bessel_y(0) / y - 1)
    if name == "yn":  # Yn' = Y_{n-1} - (n/x) Yn; Y0' = -Y1
        assert n is not None
        if n == 0:
            return _abs(x * x.bessel_y(1) / y)
        return _abs(x * x.bessel_y(n - 1) / y - n)
    if name == "expi":  # Ei' = e^x / x
        return _abs(x.exp() / y)
    if name == "ci":  # d/dx Ci(|x|) = cos(x)/x
        return _abs(ax.cos() / y)
    if name == "chi":  # d/dx Chi(|x|) = cosh(x)/x
        return _abs(ax.cosh() / y)
    raise KeyError(name)
