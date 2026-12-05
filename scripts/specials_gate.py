"""The §7 gate of docs/protocol.md for `specials`: every function against the accuracy its
documentation states (crates/tsci-specials/src/lib.rs at the pin; crates/specials before
tenferro-sci-rs f9c6ad7), over R ∪ B ∪ W, with the class and contract mismatches of the run.

    uv run --python 3.12 python -I scripts/specials_gate.py \\
        --eval data/results/<profile>/cpu/accuracy/<timestamp>/eval/specials --score data/results/<profile>/cpu/accuracy/<timestamp>/score/score.json --out result/zen3plus-cpu/cpu/specials_gate.md

The documented bounds are transcribed below (`BOUNDS`, with their lib.rs lines at the pin) and
applied per point, in the units of protocol §5:

* **Df64** (the mapping table's "Df64 tolerance against mpmath (relative)"): the relative error in
  units of 2^-106 over the main group (`|y| >= 2^-969`). Where the documentation adds an
  absolute term next to the zeros (j0 j1 y0 y1 ci chi expi), the allowance at a point is
  `rel |y| + abs(x)`, read as "rel plus abs" for every point (away from the zeros the absolute term
  is negligible against `rel |y|`); the column "max / bound" is the largest ratio of the error
  to that allowance. `yn` (from b26ba74): `(4 |n| + 128) 2^-106 M_n(x)` for `|n| >= 2`, with the
  modulus `M_n = sqrt(J_n^2 + Y_n^2)`; it is checked first with the smaller
  `max(|Y_n|, sqrt(2/(pi x)))` (`M_n >= |Y_n|`, and `x M_n^2 >= 2/pi` for `n >= 1`, Watson §13.74),
  and only the points over that are checked again with `M_n` from Arb (`J_n` by `bessel_j`, `Y_n`
  the oracle's value; "modulus by Arb" in the per-order table); `yn(0, .)` and `yn(±1, .)` take
  the bound of `y0` and `y1`. Results below 2^-969 (a subnormal low word) are documented as having `f64`
  accuracy and are shown apart, not gated. Lambert W's bound holds "up to x + 1/e = 1e-33": closer
  points are shown apart, not gated.
* **f64**: the mapping table states a bound only for `kn` (`1.25 |n| + 16` ulp, per order) and the
  documentation of `lambertw` one next to the branch point (4 ulp, within `z - Z0 < 2^-8` for W0
  and `2^-9` for W-1, the two-word range of `branch_sqrt`). Elsewhere the `f64` kernels are
  documented as xsf's ("agree with scipy.special to within a few ulp", lib.rs:7-9): no numeric
  bound, so the accuracy is not gated (status NO BOUND, the measured maximum shown); their bit
  identity with xsf is in result/zen3plus-cpu/cpu/specials_before_after.md.

Status: FAIL where the maximum exceeds the bound, or where the run has a class or contract
mismatch (§7: "no classification mismatch against the documented contract"; a class mismatch
against the oracle, for example +inf where the value is finite, is an infinite error, so it fails
too unless a contract rule the binary meets covers it or the documentation allows it: kn's
overflow within its error bound of `f64::MAX`, a Df64 zero within a documented absolute error,
and an f64 value equal to the xsf arm's where no f64 bound is stated, since the documentation
there is "xsf's kernel"; the allowed ones are listed apart); PASS otherwise; NO BOUND for f64 rows without a stated bound and
without mismatches. Generated; do not edit the output.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import meta, scoring, layout  # noqa: E402
from benchlib.functions import CLS_FINITE, FUNCS, ORDERS, stem  # noqa: E402

U106 = 2.0**106
YN_ARB: dict = {}  # order -> points whose yn allowance was computed with Arb's M_n
Z0 = -0.36787944117144232160
INV_E = 0.36787944117144232159552377016146086744581113103176


def j_abs(x):  # "absolute, about 1e-30 1/sqrt(1 + abs(x)), next to the zeros"
    return 1e-30 / np.sqrt(1.0 + np.abs(x))


def ci_abs(x):  # "an absolute 2e-31 next to its zeros (times the amplitude 1/abs(x) above 4)"
    ax = np.abs(x)
    return np.where(ax > 4.0, 2e-31 / np.maximum(ax, 4.0), 2e-31)


def c_abs(x):
    return np.full(np.shape(x), 2e-31)


# function -> Df64 bound: (relative, absolute term or None, source, text)
DF64 = {
    "j0": (2e-29, j_abs, "lib.rs:96", "2e-29 for |x| up to 1e308; absolute, about 1e-30/sqrt(1+|x|), next to the zeros"),
    "j1": (2e-29, j_abs, "lib.rs:96", "as j0"),
    "y0": (2e-29, j_abs, "lib.rs:97", "2e-29 (absolute next to the zeros, as j0)"),
    "y1": (2e-29, j_abs, "lib.rs:97", "2e-29 (absolute next to the zeros, as j0)"),
    "i0": (1e-30, None, "lib.rs:98", "1e-30"),
    "i1": (1e-30, None, "lib.rs:98", "1e-30"),
    "i0e": (1e-30, None, "lib.rs:98", "1e-30"),
    "i1e": (1e-30, None, "lib.rs:98", "1e-30"),
    "k0": (1e-30, None, "lib.rs:99", "1e-30 (results below 1e-292: f64 accuracy)"),
    "k1": (1e-30, None, "lib.rs:99", "1e-30 (results below 1e-292: f64 accuracy)"),
    "k0e": (1e-30, None, "lib.rs:99", "1e-30 (results below 1e-292: f64 accuracy)"),
    "k1e": (1e-30, None, "lib.rs:99", "1e-30 (results below 1e-292: f64 accuracy)"),
    "kn": (None, None, "lib.rs:101", "(3.5 |n| + 40) 2^-106 (results below about 1e-292: subnormal low word)"),
    "yn": (None, None, "lib.rs:102, 2906-2938", "(4 |n| + 128) 2^-106 times M_n = sqrt(J_n^2 + Y_n^2) for |n| >= 2; n = 0, 1 as y0, y1"),
    "exp1": (1e-29, None, "lib.rs:56", "1e-29 (x below about 670: the result has a normal low word)"),
    "expi": (1e-29, c_abs, "lib.rs:57", "1e-29, plus an absolute 2e-31 next to its zero at 0.3725"),
    "scaled_exp1": (1e-29, None, "lib.rs:58", "1e-29"),
    "expn": (1e-29, None, "lib.rs:59", "1e-29 (integer n)"),
    "si": (1e-30, None, "lib.rs:60", "1e-30"),
    "ci": (1e-29, ci_abs, "lib.rs:61", "1e-29 plus an absolute 2e-31 next to its zeros (times 1/|x| above 4)"),
    "shi": (1e-30, None, "lib.rs:62", "1e-30"),
    "chi": (1e-30, c_abs, "lib.rs:62", "1e-30, plus an absolute 2e-31 next to its zero at 0.5238"),
    "spence": (1e-30, None, "lib.rs:63", "1e-30"),
    "exprel": (1e-30, None, "lib.rs:64", "1e-30"),
    "lambertw0": (1e-30, None, "lib.rs:65", "1e-30 (up to x + 1/e = 1e-33 from the branch point)"),
    "lambertwm1": (1e-30, None, "lib.rs:65", "1e-30 (up to x + 1/e = 1e-33 from the branch point)"),
}
F64_SOURCE = {
    "kn": ("lib.rs:101, 2866", "1.25 |n| + 16 ulp"),
    "lambertw0": ("lib.rs:1204-1205", "4 ulp next to the branch point (z - Z0 < 2^-8); elsewhere xsf's kernel"),
    "lambertwm1": ("lib.rs:1204-1205", "4 ulp next to the branch point (z - Z0 < 2^-9); elsewhere xsf's kernel"),
}
F64_NONE = ("lib.rs:7-9", "xsf's kernel (\"agree with scipy.special to within a few ulp\"): no number")
BRANCH = {"lambertw0": 2.0**-8, "lambertwm1": 2.0**-9}


def kn_df64_units(n: int) -> float:
    return 3.5 * abs(n) + 40.0


def kn_f64_ulp(n: int) -> float:
    return 1.25 * abs(n) + 16.0


def yn_df64_units(n: int) -> float:
    """The units of 2^-106 M_n of yn's documented Df64 bound (|n| >= 2)."""
    return 4.0 * abs(n) + 128.0


def yn_lower(x):
    """sqrt(2/(pi x)), a lower bound of M_n(x) for n >= 1; written so that pi x cannot overflow."""
    return np.sqrt(2.0 / np.pi) / np.sqrt(x)


def yn_modulus_arb(n: int, xh: float, xl: float, y: float) -> float:
    """M_n(x) = sqrt(J_n(x)^2 + Y_n(x)^2) to a few digits, with J_n from Arb at x = xh + xl and
    Y_n the oracle's value."""
    from flint import arb, ctx

    p = 128
    while True:
        ctx.prec = p
        j = (arb(xh) + arb(xl)).bessel_j(abs(n))
        if j.is_finite() and j.rad() < (abs(j.mid()) + arb(abs(y))) * arb(2) ** -40:
            return float((j * j + arb(y) ** 2).sqrt().mid())
        p *= 2
        if p > 1 << 16:
            raise RuntimeError(f"J_{n}({xh!r} + {xl!r}) does not converge")


def load(set_: str, st: str, eval_dir: Path):
    out = eval_dir / set_ / f"{st}.out"
    rp = layout.ORACLE_DATA / set_ / f"{st}.npy"
    if not out.exists() or not rp.exists():
        return None
    return (np.fromfile(out, dtype="<f8"), np.load(rp), np.fromfile(layout.INPUT_DATA / set_ / f"{st}.bin", dtype="<f8"))


def df64_points(a, rec, x, name, order):
    """(err in 2^-106, allowance in 2^-106, x_hi, x_lo, low_group_err, near_branch_err) for
    the counted points."""
    hi, lo = a[0::2], a[1::2]
    xh, xl = x[0::2], x[1::2]
    ok = scoring.resolved(rec, "df64") & (scoring.oracle_class(rec, "df64") == CLS_FINITE) & (scoring.value_class(hi) == CLS_FINITE)
    low = ok & (rec["s"] < scoring.DD_LOW_SUBNORMAL_S)
    main = ok & ~low
    if name in BRANCH:
        # x + 1/e below 1e-33: outside the documented range
        near = main & (np.abs((xh - Z0) + xl + (INV_E - (-Z0))) < 1e-33)
        main = main & ~near
    else:
        near = np.zeros_like(main)
    e = scoring.dd_rel_error(hi[main], lo[main], rec[main])
    rel, absf, _, _ = DF64[name]
    if name == "kn":
        allow = np.full(e.shape, kn_df64_units(order))
    elif name == "yn" and abs(order) <= 1:
        y = np.abs(rec["rn"][main])
        allow = 2e-29 * U106 + j_abs(xh[main]) / y * U106
    elif name == "yn":
        y = np.abs(rec["rn"][main])
        c = yn_df64_units(order)
        with np.errstate(over="ignore", divide="ignore"):
            lower = yn_lower(xh[main])
        allow = c * np.maximum(1.0, lower / y)
        for i in np.nonzero(e > allow)[0]:
            m = yn_modulus_arb(order, float(xh[main][i]), float(xl[main][i]), float(rec["rn"][main][i]))
            allow[i] = c * max(1.0, m / float(y[i]))
            YN_ARB[order] = YN_ARB.get(order, 0) + 1
    else:
        allow = np.full(e.shape, rel * U106)
        if absf is not None:
            y = np.abs(rec["rn"][main])
            allow = allow + absf(xh[main]) / y * U106
    el = scoring.dd_rel_error(hi[low], lo[low], rec[low]) if low.any() else np.empty(0)
    en = scoring.dd_rel_error(hi[near], lo[near], rec[near]) if near.any() else np.empty(0)
    return e, allow, xh[main], xl[main], el, en


def f64_points(a, rec, x, name, order):
    ok = scoring.resolved(rec, "f64") & (scoring.oracle_class(rec, "f64") == CLS_FINITE) & (scoring.value_class(a) == CLS_FINITE)
    e = scoring.f64_ulp_error(a[ok], rec[ok])
    xs = x[ok]
    if name == "kn":
        allow = np.full(e.shape, kn_f64_ulp(order))
    elif name in BRANCH:
        inside = (xs >= Z0) & (xs - Z0 < BRANCH[name])
        allow = np.where(inside, 4.0, np.inf)
    else:
        allow = np.full(e.shape, np.inf)
    return e, allow, xs


def cell_counts(score: dict, sets, st: str) -> tuple[int, int, int, list]:
    cls = con = checked = 0
    pairs = []
    for s in sets:
        r = score["results"].get(s, {}).get(st, {}).get("specials")
        if not isinstance(r, dict) or "error" in r:
            continue
        cls += r["classification"]["mismatch"]
        for k, v in r["classification"].get("pairs", {}).items():
            o, a = k.split(" -> ")
            if v and not _class_ok(o, a):
                pairs.append((s, k, v))
        c = r["contract"]
        if isinstance(c, dict):
            con += c["mismatch"]
            checked += c["checked"]
    return cls, con, checked, pairs


def _class_ok(o: str, a: str) -> bool:
    return o == a or (o == "0" and a in ("+0", "-0"))


def fmt(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    if isinstance(v, str):
        return v
    if math.isinf(v):
        return "inf"
    if v == 0:
        return "0"
    return f"{v:.3g}" if abs(v) < 1e4 else f"{v:.2e}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--eval", required=True, help="the specials eval directory (<run>/eval/specials)")
    ap.add_argument("--score", required=True)
    ap.add_argument("--sets", default="R,B,W")
    ap.add_argument("--xsf", default=None, help="the xsf arm's eval directory (<run>/eval/xsf)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    eval_dir = Path(args.eval)
    score = json.loads(Path(args.score).read_text())
    import yaml

    all_rules = yaml.safe_load(layout.contract_path("specials").read_text()) or []
    sets = args.sets.split(",")
    rows = []
    for name in FUNCS:
        for typ in ("f64", "df64"):
            orders = ORDERS if FUNCS[name].has_order else (None,)
            per_order = []
            rules = [r for r in all_rules if r["function"] == name]
            for n in orders:
                st = stem(name, n, typ)
                errs, allows, worst = [], [], None
                low_max = near_max = None
                ccount = [0, 0, 0]  # all, covered by the contract, allowed by kn's documentation
                cpairs: dict = {}
                apairs: dict = {}
                for s in sets:
                    d = load(s, st, eval_dir)
                    if d is None:
                        continue
                    a, rec, x = d
                    if typ == "df64":
                        e, al, xh, xl, el, en = df64_points(a, rec, x, name, n)
                        if el.size:
                            low_max = max(low_max or 0.0, float(el.max()))
                        if en.size:
                            near_max = max(near_max or 0.0, float(en.max()))
                        inp = [f"({float.hex(float(h))}, {float.hex(float(l))})" for h, l in zip(xh, xl)] if e.size else []
                    else:
                        e, al, xs = f64_points(a, rec, x, name, n)
                        inp = None
                    if e.size:
                        i = int(np.argmax(e))
                        if worst is None or e[i] > worst["err"]:
                            worst = {"err": float(e[i]), "set": s, "input": inp[i] if inp is not None else float.hex(float(xs[i]))}
                        errs.append(e)
                        allows.append(al)
                    xo = Path(args.xsf) / s / f"{st}.out" if args.xsf else None
                    t, c, al_, pr, pa = class_points(a, rec, x, typ, name, n, rules,
                                                     xo if xo is not None and xo.exists() else None)
                    ccount = [ccount[0] + t, ccount[1] + c, ccount[2] + al_]
                    for tgt, src_ in ((cpairs, pr), (apairs, pa)):
                        for k, v in src_.items():
                            d = tgt.setdefault(f"{s}: {k}", {"count": 0, "examples": []})
                            d["count"] += v["count"]
                            d["examples"] = (d["examples"] + v["examples"])[:3]
                cls, con, checked, pairs = cell_counts(score, sets, st)
                e = np.concatenate(errs) if errs else np.empty(0)
                al = np.concatenate(allows) if allows else np.empty(0)
                fin = np.isfinite(al)
                per_order.append({
                    "order": n, "stem": st, "points": int(e.size), "max": float(e.max()) if e.size else None,
                    "worst": worst, "bounded_points": int(fin.sum()),
                    "max_bounded": float(e[fin].max()) if fin.any() else None,
                    "ratio": float((e[fin] / al[fin]).max()) if fin.any() else None,
                    "over": int((e[fin] > al[fin]).sum()) if fin.any() else 0,
                    "bound_units": ((kn_df64_units(n) if typ == "df64" else kn_f64_ulp(n)) if name == "kn" else
                                    (yn_df64_units(n) if abs(n) >= 2 else 2e-29 * U106) if name == "yn" and typ == "df64"
                                    else None),
                    "modulus_by_arb": YN_ARB.pop(n, 0) if name == "yn" and typ == "df64" else None,
                    "low_group_max": low_max, "near_branch_max": near_max,
                    "class": cls, "contract": con, "contract_checked": checked, "class_pairs": pairs,
                    "class_allowed": ccount[1] + ccount[2], "class_contract": ccount[1], "class_kn": ccount[2],
                    "class_rest": cpairs, "class_allowed_pairs": apairs,
                })
                if ccount[0] != cls:
                    raise SystemExit(f"{st}: {ccount[0]} class mismatches recounted, the score has {cls}")
            rows.append({"function": name, "type": typ, "orders": per_order})

    def status(r, po):
        has_bound = any(p["bounded_points"] for p in po)
        cls = sum(p["class"] for p in po)
        con = sum(p["contract"] for p in po)
        over = sum(p["over"] for p in po)
        bad_cls = cls - sum(p["class_allowed"] for p in po) > 0
        if con or bad_cls or over:
            why = []
            if over:
                why.append(f"{over} points over the bound")
            if bad_cls:
                why.append(f"{cls - sum(p['class_allowed'] for p in po)} class mismatches")
            if con:
                why.append(f"{con} contract mismatches")
            return "FAIL", "; ".join(why)
        if not has_bound:
            return "NO BOUND", ("class mismatches allowed by the documentation" if cls else "")
        return "PASS", ("class mismatches allowed by the documentation" if cls else "")

    doc = {"campaign": meta.git_state(), "measured_pin": meta.measured_pin(), "sets": sets, "eval": str(eval_dir),
           "score": args.score, "rows": []}
    L = [
        "# `specials` against its documented accuracy (protocol §7)",
        "",
        "Generated by `scripts/specials_gate.py`; do not edit. Measured revision tenferro-sci-rs "
        f"`{meta.measured_pin()}`; outputs `{eval_dir}`, classification and contract from `{args.score}`;"
        f" sets {' ∪ '.join(sets)}. Campaign commit `{doc['campaign']['commit']}`"
        f"{' (dirty)' if doc['campaign']['dirty'] else ''}.",
        "",
        "Bounds are those of the crate's src/lib.rs at the pin (source column), in the units of",
        "protocol §5: f64 in ulps, Df64 in units of 2^-106 of the relative error (1e-30 = 81.1, 1e-29 = 811,",
        "2e-29 = 1623). \"max\" is over the counted points of every order; \"max / bound\" is the largest ratio of",
        "the error to the allowance at its point (with the absolute term where documented); \"over\" counts",
        "the points above it. \"class\" is the number of class mismatches against the oracle, and in parentheses",
        "those not covered by a contract rule the binary meets (arms/specials/contract.yaml) nor by kn's documented",
        "overflow allowance. Df64 \"below 2^-969\" and \"x + 1/e < 1e-33\" are outside the documented range and",
        "shown, not gated. See the script's header for the reading of each bound and of the status.",
        "",
        "| function | type | documented (source) | max | max / bound | over | class | contract | below 2^-969 / near branch | status |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    fails = []
    for r in rows:
        po = r["orders"]
        name, typ = r["function"], r["type"]
        if typ == "df64":
            src, text = DF64[name][2], DF64[name][3]
        else:
            src, text = F64_SOURCE.get(name, F64_NONE)
        mx = max((p["max"] for p in po if p["max"] is not None), default=None)
        ratios = [p["ratio"] for p in po if p["ratio"] is not None]
        ratio = max(ratios) if ratios else None
        over = sum(p["over"] for p in po)
        cls = sum(p["class"] for p in po)
        con = sum(p["contract"] for p in po)
        chk = sum(p["contract_checked"] for p in po)
        lows = [p["low_group_max"] for p in po if p["low_group_max"] is not None]
        nears = [p["near_branch_max"] for p in po if p["near_branch_max"] is not None]
        side = " / ".join(x for x in (fmt(max(lows)) if lows else "", fmt(max(nears)) if nears else "") if x) or "–"
        stt, why = status(r, po)
        r.update({"status": stt, "why": why, "max": mx, "ratio": ratio, "over": over, "class": cls, "contract": con})
        doc["rows"].append(r)
        unc = cls - sum(p["class_allowed"] for p in po)
        text = text.replace("|", "\\|")
        L.append(f"| {name} | {typ} | {text} ({src}) | {fmt(mx)} | {fmt(ratio)} | {over} | {cls} ({unc}) | {con} of {chk} | {side} | "
                 f"**{stt}**{': ' + why if why else ''} |")
        if stt == "FAIL":
            fails.append(r)
    L += ["", "## Per order (kn, yn, expn)", "",
          "Bound: units of 2^-106 (relative; for yn with |n| >= 2, of 2^-106 M_n). \"modulus by Arb\": yn points",
          "over the bound with max(|Y_n|, sqrt(2/(pi x))) in place of M_n, checked again with Arb's M_n.", "",
          "| function | type | n | bound | max | max / bound | over | class | modulus by Arb | worst input (set) |",
          "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for r in rows:
        if not FUNCS[r["function"]].has_order:
            continue
        for p in r["orders"]:
            bnd = p["bound_units"]
            if bnd is None and r["type"] == "df64":
                bnd = DF64[r["function"]][0] * U106
            w = p["worst"]
            L.append(f"| {r['function']} | {r['type']} | {p['order']} | {fmt(bnd) if bnd is not None else '–'} | {fmt(p['max'])} | "
                     f"{fmt(p['ratio'])} | {p['over']} | {p['class']} | "
                     f"{'–' if p['modulus_by_arb'] is None else p['modulus_by_arb']} | {'–' if w is None else w['input'] + ' (' + w['set'] + ')'} |")
    L += ["", "## Class mismatches allowed by the documentation", "",
          "Not counted as failures; listed so that each can be checked (\"covered by the contract\" are the documented",
          "special values of arms/specials/contract.yaml, counted per row in the table above and not listed here).", ""]
    any_allowed = False
    for r in rows:
        for p in r["orders"]:
            for k, v in p["class_allowed_pairs"].items():
                any_allowed = True
                L.append(f"- {p['stem']} {k} ×{v['count']} (e.g. {'; '.join(v['examples'])})")
    if not any_allowed:
        L.append("None.")
    L += ["", "## Failures", ""]
    if not fails:
        L.append("None.")
    for r in fails:
        L.append(f"- **{r['function']} {r['type']}**: {r['why']}.")
        for p in r["orders"]:
            if p["over"] or p["class"] > p["class_allowed"] or p["contract"]:
                w = p["worst"]
                parts = []
                if p["over"]:
                    parts.append(f"{p['over']} of {p['bounded_points']} points over, max {fmt(p['max_bounded'])} "
                                 f"({fmt(p['ratio'])} times the allowance), worst {w['input']} in {w['set']}")
                if p["class"] > p["class_allowed"]:
                    parts.append("class mismatches not covered by the contract: " + "; ".join(
                        f"{k} ×{v['count']} (e.g. {', '.join(v['examples'])})" for k, v in p["class_rest"].items()))
                if p["contract"]:
                    parts.append(f"{p['contract']} contract mismatches")
                L.append(f"  - {p['stem']}: " + "; ".join(parts))
    out = Path(args.out)
    out.write_text("\n".join(L) + "\n")
    out.with_suffix(".json").write_text(json.dumps(doc, indent=1, default=float) + "\n")
    print(f"wrote {out}: " + ", ".join(f"{k} {sum(1 for r in rows if r['status'] == k)}" for k in ("PASS", "FAIL", "NO BOUND")))
    return 0


CLS = {v: k for k, v in __import__("benchlib.functions", fromlist=["CLS_NAMES"]).CLS_NAMES.items()}
NAMES = __import__("benchlib.functions", fromlist=["CLS_NAMES"]).CLS_NAMES


def class_points(a, rec, x, typ: str, name: str, n, rules, xsf_out=None) -> tuple[int, int, int, dict, dict]:
    """The class mismatches of one file against the oracle: (all, covered by a contract rule
    the arm meets, allowed by the documentation, {pair: {count, examples}} of the rest, the same
    for the allowed ones). Allowed: kn's overflow within its bound of f64::MAX; a Df64 zero where
    the documented absolute term covers |y| (j0 j1 y0 y1 ci chi expi); an f64 value equal to the
    xsf arm's where no f64 bound is stated (the documented kernel)."""
    hi = a if typ == "f64" else a[0::2]
    xh = x if typ == "f64" else x[0::2]
    xl = None if typ == "f64" else x[1::2]
    ok = scoring.resolved(rec, typ)
    oc, ac = scoring.oracle_class(rec, typ), scoring.value_class(hi)
    bad = ok & ~scoring.class_match(oc, ac)
    covered = np.zeros_like(bad)
    for r in rules:
        if not scoring.rule_applies(r, typ, n):
            continue
        m = scoring.input_selector_mask(r["input"], xh)
        exp = str(r["expected"])
        v = scoring._hexfloat(exp)
        if v is None:
            meets = scoring.class_match(np.full(ac.shape, scoring.CLASS_BY_NAME[exp], dtype=np.uint8), ac)
        else:
            meets = (hi == v) & (np.signbit(hi) == (math.copysign(1.0, v) < 0))
        covered |= m & meets
    allowed = np.zeros_like(bad)
    why = np.full(bad.shape, "", dtype=object)
    if name == "kn":
        m = kn_allowed(hi, rec, oc, ac, typ, n)
        allowed |= m
        why[m] = "kn overflow within the bound of f64::MAX"
    if typ == "df64" and name == "yn":
        # a zero where the documented allowance covers |y|: y0's for n <= 1, else
        # (4 |n| + 128) 2^-106 max(|y|, sqrt(2/(pi x))) <= (4 |n| + 128) 2^-106 M_n
        with np.errstate(invalid="ignore", over="ignore", divide="ignore"):
            if abs(n) <= 1:
                lim = 2e-29 * np.abs(rec["rn"]) + j_abs(xh)
            else:
                lim = yn_df64_units(n) / U106 * np.maximum(np.abs(rec["rn"]), yn_lower(xh))
            m = (oc == CLS_FINITE) & ((ac == scoring.CLS_POS_ZERO) | (ac == scoring.CLS_NEG_ZERO)) & (np.abs(rec["rn"]) <= lim)
        allowed |= m
        why[m] = "zero within the documented absolute error"
    if typ == "df64" and DF64[name][1] is not None:
        absf = DF64[name][1]
        with np.errstate(invalid="ignore", over="ignore"):
            m = (oc == CLS_FINITE) & ((ac == scoring.CLS_POS_ZERO) | (ac == scoring.CLS_NEG_ZERO)) & \
                (np.abs(rec["rn"]) <= DF64[name][0] * np.abs(rec["rn"]) + absf(xh))
        allowed |= m
        why[m] = "zero within the documented absolute error"
    if typ == "f64" and xsf_out is not None and name != "kn":
        xs = np.fromfile(xsf_out, dtype="<f8")
        same = (xs.view("<u8") == hi.view("<u8")) | (np.isnan(xs) & np.isnan(hi))
        if name in BRANCH:
            same &= ~((xh >= Z0) & (xh - Z0 < BRANCH[name]))
        allowed |= same
        why[same & (why == "")] = "the same value as the xsf arm (the documented f64 kernel)"
    rest = bad & ~covered & ~allowed

    def table(sel, label=None):
        out = {}
        for i in np.nonzero(sel)[0]:
            k = f"{NAMES[int(oc[i])]} -> {NAMES[int(ac[i])]}" + (f" ({why[i]})" if label else "")
            d = out.setdefault(k, {"count": 0, "examples": []})
            d["count"] += 1
            if len(d["examples"]) < 3:
                inp = float.hex(float(xh[i])) if xl is None else f"({float.hex(float(xh[i]))}, {float.hex(float(xl[i]))})"
                d["examples"].append(f"{inp}: oracle {float.hex(float(rec['rn'][i]))}, specials {float.hex(float(hi[i]))}")
        return out

    return (int(bad.sum()), int((bad & covered).sum()), int((bad & allowed & ~covered).sum()), table(rest),
            table(bad & allowed & ~covered, True))


def kn_allowed(hi, rec, oc, ac, typ: str, n: int) -> np.ndarray:
    """The class mismatches of kn that its documentation allows: it lets the classification
    follow the computed value "within the error below of f64::MAX", so +inf for a finite K_n(x)
    within (1.25 n + 16) ulp (Df64: (3.5 n + 40) 2^-106) of the overflow threshold, and a finite
    value where the oracle overflows by less than that, are allowed; any other is not."""
    rel = kn_f64_ulp(n) * 2.0**-52 if typ == "f64" else kn_df64_units(n) * 2.0**-106
    # In units of 2^1000, so that the threshold 2^1024 - 2^970 (where RN overflows) is finite.
    t = 2.0**24 - 2.0**-30
    y = np.abs(rec["u0"].astype(np.float64)) * np.exp2(rec["s"].astype(np.float64) - 1000.0)
    near = np.where(oc == CLS_FINITE, y * (1 + rel) >= t * (1 - 2.0**-50), False)
    # the oracle overflows: allowed where the arm's value is within the bound below the threshold
    with np.errstate(invalid="ignore"):
        over = (oc == scoring.CLS_POS_INF) & (ac == CLS_FINITE) & (np.abs(hi) * 2.0**-1000 >= t * (1 - rel) * (1 - 2.0**-50))
    return (near & (ac == scoring.CLS_POS_INF)) | over


if __name__ == "__main__":
    sys.exit(main())
