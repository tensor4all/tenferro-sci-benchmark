"""The accuracy metrics of docs/protocol.md §5, vectorized over one (function, type, set) file.

* **f64.** `err = |a - y| / ulp(y)`, `ulp(y) = 2^(e-52)` with `e` the binade of the exact `y`
  and `2^-1074` for subnormal `y` (Zimmermann). The oracle stores `rn = RN(y)`, `ulp_e` and
  `r = (y - rn) / ulp(y)`, so `err = |(a - rn) 2^-ulp_e - r|`: `a - rn` is exact when the two are
  within a factor 2 (Sterbenz) and the scaling by a power of two is exact, so the error is exact
  up to the rounding of `r` and of the final subtraction (about 1e-16 ulp).
* **Condition-aware.** `err / max(1, kappa)` for the functions of `functions.Func.condition_aware`.
* **Df64.** `|(a_hi + a_lo) - y| / |y|` in units of `2^-106`, with `y = 2^s (u0 + u1 + u2)`
  (about 159 bits) from the oracle; the arm's pair is scaled by `2^-s` exactly. Results with
  `|y| < 2^-969` (a subnormal low word) are a separate group.
* **Classification.** A point whose oracle value rounds to ±0 or ±inf, or has no finite value
  (a limit or NaN), or whose arm result is ±0, ±inf or NaN, is compared by class and never
  enters the error statistics. The unsigned limit 0 (for example `J0(+inf)`) matches either
  signed zero. Unresolved oracle points are excluded from everything and counted.
"""

from __future__ import annotations

import math

import numpy as np

from . import arbref
from .functions import (
    CLS_FINITE,
    CLS_NAMES,
    CLS_NAN,
    CLS_NEG_INF,
    CLS_NEG_ZERO,
    CLS_POS_INF,
    CLS_POS_ZERO,
    CLS_ZERO,
)

DD_LOW_SUBNORMAL_S = -969  # |y| < 2^-969 <=> s < -969


def value_class(a: np.ndarray) -> np.ndarray:
    """Class of floating-point results (CLS_FINITE for finite nonzero)."""
    c = np.full(a.shape, CLS_FINITE, dtype=np.uint8)
    neg = np.signbit(a)
    c[np.isnan(a)] = CLS_NAN
    c[np.isposinf(a)] = CLS_POS_INF
    c[np.isneginf(a)] = CLS_NEG_INF
    z = a == 0.0
    c[z & ~neg] = CLS_POS_ZERO
    c[z & neg] = CLS_NEG_ZERO
    return c


def oracle_class(rec: np.ndarray, typ: str) -> np.ndarray:
    """Class of the oracle's rounded value: the mathematical class, or for a finite value the
    class of RN(y) (f64) or of the double-double's hi word (df64)."""
    c = rec["cls"].copy()
    fin = c == CLS_FINITE
    v = rec["rn"] if typ == "f64" else rec["dd_hi"]
    c[fin] = value_class(v[fin])
    return c


def resolved(rec: np.ndarray, typ: str) -> np.ndarray:
    flag = arbref.FLAG_F64 if typ == "f64" else arbref.FLAG_DD
    return (rec["cls"] != CLS_FINITE) | ((rec["flags"] & flag) != 0)


def class_match(oc: np.ndarray, ac: np.ndarray) -> np.ndarray:
    unsigned = (oc == CLS_ZERO) & ((ac == CLS_POS_ZERO) | (ac == CLS_NEG_ZERO))
    return (oc == ac) | unsigned


def f64_ulp_error(a: np.ndarray, rec: np.ndarray) -> np.ndarray:
    """Error in ulps of the exact value; meaningful where both are finite and nonzero."""
    with np.errstate(over="ignore", invalid="ignore"):
        d = a - rec["rn"]
        scaled = np.ldexp(d, -rec["ulp_e"].astype(np.int64).clip(-1100, 1100))
        return np.abs(scaled - rec["r_ulp"])


def _two_sum(a, b):
    s = a + b
    bb = s - a
    return s, (a - (s - bb)) + (b - bb)


def dd_rel_error(a_hi: np.ndarray, a_lo: np.ndarray, rec: np.ndarray) -> np.ndarray:
    """Relative error of a double-double result in units of 2^-106."""
    s = rec["s"].astype(np.int64).clip(-1200, 1200)
    with np.errstate(over="ignore", invalid="ignore"):
        A = np.ldexp(a_hi, -s)
        B = np.ldexp(a_lo, -s)
        d1, e1 = _two_sum(A, -rec["u0"])
        d2, e2 = _two_sum(B, -rec["u1"])
        diff = d1 + (d2 + (e1 + e2 - rec["u2"]))
        y = rec["u0"] + rec["u1"]
        err = np.abs(diff) / np.abs(y) * 2.0**106
    # An output so far above the oracle that its scaled words overflow (inf - inf would be NaN,
    # which the summaries would drop): the error is infinite.
    return np.where(np.isfinite(A) & np.isfinite(B), err, np.inf)


def summary(err: np.ndarray, inputs_hex: list[str] | None = None, f64: bool = True) -> dict:
    """max, p99.9, p99, mean (and for f64 the correctly rounded and faithful fractions) and the
    worst point. Quantiles are taken with `method="higher"`: each is an error some point has."""
    n = int(err.size)
    if n == 0:
        return {"n": 0}
    out = {
        "n": n,
        "max": float(err.max()),
        "p99.9": float(np.quantile(err, 0.999, method="higher")),
        "p99": float(np.quantile(err, 0.99, method="higher")),
        "mean": float(err.mean()),
    }
    if f64:
        out["correctly_rounded"] = float((err <= 0.5).mean())
        out["faithful"] = float((err < 1.0).mean())
    i = int(np.argmax(err))
    out["worst_index"] = i
    if inputs_hex is not None:
        out["worst_input"] = inputs_hex[i]
    return out


def class_table(oc: np.ndarray, ac: np.ndarray) -> dict:
    """Counts of (oracle class -> arm class) over the classified points, with mismatches."""
    pairs: dict[str, int] = {}
    m = class_match(oc, ac)
    for o, a, ok in zip(oc.tolist(), ac.tolist(), m.tolist()):
        key = f"{CLS_NAMES[o]} -> {CLS_NAMES[a]}" + ("" if ok else " (mismatch)")
        pairs[key] = pairs.get(key, 0) + 1
    return {"classified": int(oc.size), "mismatch": int((~m).sum()), "pairs": pairs}


def _hexfloat(s: str) -> float | None:
    t = s.lstrip("+-")
    if not t.startswith("0x"):
        return None
    return float.fromhex(s)


def input_selector_mask(sel: str, hi: np.ndarray) -> np.ndarray:
    """Inputs named by a contract rule: nan, +inf, -inf, +0, -0, negative (finite x < 0), or one
    exact input given as a hexadecimal float (for example `-0x1.78b56362cef38p-2`, compared with
    the `hi` word)."""
    v = _hexfloat(sel)
    if v is not None:
        return hi == v
    neg = np.signbit(hi)
    return {
        "nan": np.isnan(hi),
        "+inf": np.isposinf(hi),
        "-inf": np.isneginf(hi),
        "+0": (hi == 0.0) & ~neg,
        "-0": (hi == 0.0) & neg,
        "negative": np.isfinite(hi) & (hi < 0.0),
    }[sel]


CLASS_BY_NAME = {v: k for k, v in CLS_NAMES.items()}


def rule_applies(r: dict, typ: str | None, order: int | None) -> bool:
    """A rule may be limited to one type (`type: f64|df64`) and to some orders (`orders: [..]`)."""
    if r.get("type") is not None and typ is not None and r["type"] != typ:
        return False
    if r.get("orders") is not None and order is not None and order not in r["orders"]:
        return False
    return True


def contract_mismatch(
    rules: list[dict],
    hi: np.ndarray,
    ac: np.ndarray,
    a: np.ndarray | None = None,
    typ: str | None = None,
    order: int | None = None,
) -> dict:
    """Each rule `{input: <selector>, expected: <class name or hex value>}` checked on the matching
    inputs. A class name (`finite +0 -0 0 +inf -inf nan`) is compared by class; a hexadecimal
    float is an exact value of the result (its `hi` word for df64; `a` holds those words), so a
    documented finite value such as `W(RN(-1/e)) = -1` can be checked."""
    out = {"rules": 0, "checked": 0, "mismatch": 0, "details": []}
    for r in rules:
        if not rule_applies(r, typ, order):
            continue
        out["rules"] += 1
        mask = input_selector_mask(r["input"], hi)
        if not mask.any():
            continue
        exp = str(r["expected"])
        v = _hexfloat(exp)
        if v is None:
            got = ac[mask]
            ok = class_match(np.full(got.shape, CLASS_BY_NAME[exp], dtype=np.uint8), got)
        else:
            if a is None:
                raise ValueError("a value rule needs the arm's results")
            got = a[mask]
            ok = (got == v) & (np.signbit(got) == (math.copysign(1.0, v) < 0))
        out["checked"] += int(mask.sum())
        bad = int((~ok).sum())
        out["mismatch"] += bad
        if bad:
            out["details"].append({"input": r["input"], "expected": exp, "mismatch": bad})
    return out


def score_f64(a: np.ndarray, rec: np.ndarray, hexes: list[str], condition_aware: bool) -> dict:
    ok = resolved(rec, "f64")
    oc = oracle_class(rec, "f64")
    ac = value_class(a)
    both = ok & (oc == CLS_FINITE) & (ac == CLS_FINITE)
    cls_pts = ok & ~both
    err = f64_ulp_error(a[both], rec[both])
    idx = np.nonzero(both)[0]
    res = {
        "points": int(a.size),
        "unresolved_excluded": int((~ok).sum()),
        "ulp": summary(err, [hexes[i] for i in idx]),
        "classification": class_table(oc[cls_pts], ac[cls_pts]),
    }
    if res["ulp"]["n"]:
        w = idx[res["ulp"]["worst_index"]]
        res["ulp"]["worst_output"] = float.hex(float(a[w]))
        res["ulp"]["worst_oracle"] = float.hex(float(rec["rn"][w]))
        res["ulp"]["worst_index"] = int(w)
    if condition_aware:
        kap = rec["kappa"][both]
        kap = np.where(np.isnan(kap), 1.0, kap)
        cerr = err / np.maximum(1.0, kap)
        res["ulp_condition_aware"] = summary(cerr, [hexes[i] for i in idx])
        if res["ulp_condition_aware"]["n"]:
            res["ulp_condition_aware"]["worst_index"] = int(idx[res["ulp_condition_aware"]["worst_index"]])
    return res


def score_df64(a_hi: np.ndarray, a_lo: np.ndarray, rec: np.ndarray, hexes: list[str]) -> dict:
    ok = resolved(rec, "df64")
    oc = oracle_class(rec, "df64")
    ac = value_class(a_hi)
    both = ok & (oc == CLS_FINITE) & (ac == CLS_FINITE)
    cls_pts = ok & ~both
    low = rec["s"] < DD_LOW_SUBNORMAL_S
    res = {
        "points": int(a_hi.size),
        "unresolved_excluded": int((~ok).sum()),
        "classification": class_table(oc[cls_pts], ac[cls_pts]),
    }
    for label, sel in (("rel_2^-106", both & ~low), ("rel_2^-106_below_2^-969", both & low)):
        idx = np.nonzero(sel)[0]
        err = dd_rel_error(a_hi[sel], a_lo[sel], rec[sel])
        s = summary(err, [hexes[i] for i in idx], f64=False)
        if s["n"]:
            w = idx[s["worst_index"]]
            s["worst_index"] = int(w)
            s["worst_output"] = [float.hex(float(a_hi[w])), float.hex(float(a_lo[w]))]
            s["worst_oracle"] = [float.hex(float(rec["dd_hi"][w])), float.hex(float(rec["dd_lo"][w]))]
        res[label] = s
    return res


def fmt(v: float | None, digits: int = 3) -> str:
    if v is None:
        return "-"
    if math.isinf(v):
        return "inf"
    if v == 0:
        return "0"
    if abs(v) >= 1e4 or abs(v) < 1e-3:
        return f"{v:.{digits - 1}e}"
    return f"{v:.{digits}g}"
