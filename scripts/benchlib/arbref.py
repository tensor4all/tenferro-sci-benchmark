"""The Arb reference of docs/protocol.md §3: Ziv's strategy on exact binary inputs.

`evaluate(name, order, hi, lo, target)` returns one oracle record (a dict with the fields of
`RECORD_DTYPE`). `target` is "f64" or "df64" and selects the stopping rule:

* **f64 resolved**: both ends of the ball round (nearest, ties to even, binary64 with gradual
  underflow) to the same `f64`, including the sign of a zero; for a finite nonzero rounded value
  both ends lie in the same binade (the ulp of §5 is that of the exact value's binade); and the
  radius is at most `2^-20 ulp(y)`, so the error `(y - RN(y)) / ulp(y)` used by the scorer is
  known to about 1e-6 ulp.
* **df64 resolved**: the ball excludes zero and its radius is at most `2^-140 |mid|`.

The precision runs 128, 256, ..., 8192 bits; a record that does not resolve is flagged and
excluded from every statistic by the scorer.
"""

from __future__ import annotations

import math

import numpy as np
from flint import arb, ctx

from . import fp
from .functions import (
    CLS_FINITE,
    CLS_NAN,
    CLS_NEG_INF,
    CLS_NEG_ZERO,
    CLS_POS_INF,
    CLS_POS_ZERO,
    CLS_ZERO,
    EVAL,
    FUNCS,
    condition_number,
    domain_class,
    special_value,
)

PRECISIONS = (128, 256, 512, 1024, 2048, 4096, 8192)

FLAG_F64 = 1  # f64 resolved
FLAG_DD = 2  # df64 resolved
FLAG_SPECIAL = 4  # value from the special-value table (no Arb evaluation of the function)
FLAG_KAPPA = 8  # kappa computed

# Sentinel for the scale fields when the value is zero, infinite, or outside the double range.
NO_SCALE = -(2**31)

RECORD_DTYPE = np.dtype(
    [
        ("cls", "u1"),  # mathematical class (functions.CLS_*)
        ("flags", "u1"),
        ("prec", "u2"),  # final working precision
        ("rn", "<f8"),  # correctly rounded f64 of the exact value (or the class's value)
        ("r_ulp", "<f8"),  # (y - rn) / ulp(y), finite nonzero rn only
        ("ulp_e", "<i4"),  # exponent of ulp(y), finite nonzero rn only, else NO_SCALE
        ("dd_hi", "<f8"),  # nearest normalized double-double to the midpoint
        ("dd_lo", "<f8"),
        ("s", "<i4"),  # y = 2^s (u0 + u1 + u2), 1 <= |u0| < 2, for |y| in the double range
        ("u0", "<f8"),
        ("u1", "<f8"),
        ("u2", "<f8"),
        ("kappa", "<f8"),  # |x f'(x)/f(x)|, condition-aware functions only, else NaN
    ]
)


def exact_input(hi: float, lo: float) -> tuple[int, int]:
    """The exact value `hi + lo` as a dyadic `(m, e)`."""
    m1, e1 = fp.to_dyadic(hi)
    m2, e2 = fp.to_dyadic(lo)
    if m2 == 0:
        return m1, e1
    if m1 == 0:
        return m2, e2
    E = min(e1, e2)
    return (m1 << (e1 - E)) + (m2 << (e2 - E)), E


def _arb_exact(m: int, e: int) -> arb:
    a = arb((m, e))
    assert a.is_exact()
    return a


def _class_value(cls: int) -> float:
    return {
        CLS_FINITE: math.nan,
        CLS_POS_ZERO: 0.0,
        CLS_NEG_ZERO: -0.0,
        CLS_ZERO: 0.0,
        CLS_POS_INF: math.inf,
        CLS_NEG_INF: -math.inf,
        CLS_NAN: math.nan,
    }[cls]


def _empty(cls: int, flags: int) -> dict:
    v = _class_value(cls)
    return {
        "cls": cls,
        "flags": flags,
        "prec": 0,
        "rn": v,
        "r_ulp": math.nan,
        "ulp_e": NO_SCALE,
        "dd_hi": v,
        "dd_lo": 0.0,
        "s": NO_SCALE,
        "u0": math.nan,
        "u1": math.nan,
        "u2": math.nan,
        "kappa": math.nan,
    }


def _ball_ends(y: arb) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]] | None:
    """(mid, lower, upper) of a finite ball as exact dyadics."""
    if not y.is_finite():
        return None
    mm, me = y.mid().man_exp()
    rm, re = y.rad().man_exp()
    mm, me, rm, re = int(mm), int(me), int(rm), int(re)
    if rm == 0:
        return (mm, me), (mm, me), (mm, me)
    lo = fp.dyadic_sub(mm, me, rm, re)
    up = fp.dyadic_sub(mm, me, -rm, re)
    return (mm, me), lo, up


def _f64_check(ends) -> tuple[bool, float]:
    (mm, me), (lm, le), (um, ue) = ends
    a = fp.round_dyadic(lm, le)
    b = fp.round_dyadic(um, ue)
    if fp.bits(a) != fp.bits(b):
        return False, a
    if a == 0.0 or math.isinf(a):
        # Rounded to a signed zero or an infinity: the class is decided, no ulp is needed.
        # (Equal bits of the two ends exclude a ball that contains zero.)
        return True, a
    if lm == 0 or um == 0:
        return False, a
    bl, bu = fp.binade(lm, le), fp.binade(um, ue)
    if max(bl, -1022) != max(bu, -1022):
        return False, a
    # Radius at most 2^-20 ulp(y).
    rad_m, rad_e = fp.dyadic_sub(um, ue, mm, me)
    ulp_e = fp.ulp_exponent_of_exact(bl)
    if rad_m != 0 and fp.binade(rad_m, rad_e) >= ulp_e - 20:
        return False, a
    return True, a


def _dd_check(ends) -> bool:
    (mm, me), (lm, le), (um, ue) = ends
    if mm == 0 or lm == 0 or um == 0 or (lm < 0) != (um < 0):
        return False
    rad_m, rad_e = fp.dyadic_sub(um, ue, mm, me)
    if rad_m == 0:
        return True
    # rad <= 2^-140 |mid|  <=  binade(rad) < binade(mid) - 140 (sufficient, slightly stricter).
    return fp.binade(rad_m, rad_e) < fp.binade(mm, me) - 140


def _fill(rec: dict, ends, rn: float) -> None:
    (mm, me), _, _ = ends
    rec["rn"] = rn
    hi, lo = fp.nearest_dd(mm, me)
    rec["dd_hi"], rec["dd_lo"] = hi, lo
    if mm == 0:
        return
    b = fp.binade(mm, me)
    if -1200 <= b <= 1100:
        s, u0, u1, u2 = fp.scaled_td(mm, me)
        rec["s"], rec["u0"], rec["u1"], rec["u2"] = s, u0, u1, u2
    if math.isfinite(rn) and rn != 0.0:
        ue = fp.ulp_exponent_of_exact(b)
        rnm, rne = fp.to_dyadic(rn)
        dm, de = fp.dyadic_sub(mm, me, rnm, rne)
        rec["ulp_e"] = ue
        rec["r_ulp"] = fp.round_dyadic(dm, de - ue, emin_quantum=None) if dm else 0.0


def _arb_value(name: str, order: int | None, m: int, e: int) -> arb:
    if name == "spence":
        # spence(x) = Li2(1 - x), with 1 - x formed exactly.
        om, oe = fp.dyadic_sub(1, 0, m, e)
        z = _arb_exact(om, oe)
        return z.polylog(2)
    return EVAL[name](_arb_exact(m, e), order)


def evaluate(name: str, order: int | None, hi: float, lo: float, target: str) -> dict:
    """One oracle record for the input `hi + lo` (`lo = 0` for an f64 input)."""
    f = FUNCS[name]
    want = FLAG_F64 if target == "f64" else FLAG_DD
    neg_bit = math.copysign(1.0, hi) < 0
    sp = special_value(name, order, hi, neg_bit)
    m, e = (0, 0) if sp is not None else exact_input(hi, lo)
    if sp is None:
        cls = domain_class(name, order, _arb_exact(m, e))
        if cls != CLS_FINITE:
            return _empty(cls, FLAG_F64 | FLAG_DD | FLAG_SPECIAL)
    elif sp.cls != CLS_FINITE:
        return _empty(sp.cls, FLAG_F64 | FLAG_DD | FLAG_SPECIAL)

    rec = _empty(CLS_FINITE, FLAG_SPECIAL if sp is not None else 0)
    old = ctx.prec
    try:
        for prec in PRECISIONS:
            ctx.prec = prec
            y = sp.value() if sp is not None else _arb_value(name, order, m, e)
            if y.is_exact() and y.is_zero():
                # An exact zero at a finite input (spence(1) = Li2(0) = 0): Arb has no
                # underflow, so the value is zero, and its sign is a convention.
                out = _empty(CLS_ZERO, FLAG_F64 | FLAG_DD | rec["flags"])
                out["prec"] = prec
                return out
            ends = _ball_ends(y)
            rec["prec"] = prec
            if ends is None:
                continue
            ok64, rn = _f64_check(ends)
            okdd = _dd_check(ends)
            flags = (FLAG_F64 if ok64 else 0) | (FLAG_DD if okdd else 0)
            if flags & want or prec == PRECISIONS[-1]:
                rec["flags"] |= flags
                if ok64 or okdd:
                    _fill(rec, ends, rn if ok64 else fp.round_dyadic(*ends[0]))
                if f.condition_aware and sp is None and (ok64 or okdd):
                    k = condition_number(name, order, _arb_exact(m, e), y)
                    if k.is_finite():
                        rec["kappa"] = float(k.mid())
                        rec["flags"] |= FLAG_KAPPA
                if flags & want:
                    break
    finally:
        ctx.prec = old
    return rec


def rounded_class(rec) -> int:
    """Class of the correctly rounded f64 (finite nonzero, ±0 from underflow, ±inf from
    overflow, or the mathematical class of a special value)."""
    cls = int(rec["cls"])
    if cls != CLS_FINITE:
        return cls
    rn = float(rec["rn"])
    if rn == 0.0:
        return CLS_NEG_ZERO if math.copysign(1.0, rn) < 0 else CLS_POS_ZERO
    if math.isinf(rn):
        return CLS_POS_INF if rn > 0 else CLS_NEG_INF
    return CLS_FINITE
