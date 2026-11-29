"""`specials` at its pins (8560122, c4f6c2e, d34c317, b26ba74) on the same inputs: accuracy, class
and contract mismatches per function and type on R, B and W, and the bit identity of the last pin's
f64 outputs with the `xsf` arm.

Usage (from the repository root):

    uv run --python 3.12 python -I scripts/specials_before_after.py \\
        --pin 8560122=data/results/<profile>/cpu/accuracy/<timestamp>/score-8560122/score.json:data/results/<profile>/cpu/accuracy/<timestamp>/eval-8560122/specials \\
        --pin c4f6c2e=data/results/<profile>/cpu/accuracy/<timestamp>/score-c4f6c2e/score.json:data/results/<profile>/cpu/accuracy/<timestamp>/eval-c4f6c2e/specials \\
        --pin d34c317=data/results/<profile>/cpu/accuracy/<timestamp>/score/score.json:data/results/<profile>/cpu/accuracy/<timestamp>/eval/specials \\
        --pin b26ba74=data/results/<profile>/cpu/accuracy/<new timestamp>/score/score.json:data/results/<profile>/cpu/accuracy/<new timestamp>/eval/specials \\
        --xsf data/results/<profile>/cpu/accuracy/<timestamp>/eval/xsf --xsf-real data/results/<profile>/cpu/accuracy/<timestamp>/eval/xsf-real --out result/zen3plus-cpu/cpu/specials_before_after.md

Every pin is evaluated on the current inputs (R with workstream F's Df64 correction, B at switch
points version 3, W after its third round), the earlier ones by their archived binaries
(`extern/archive/specials-<pin>/`), so all columns are on identical inputs (a pin's outputs and scores
may come from an earlier run whose inputs are byte-identical: the R, B and W `.bin` files did not
change from d34c317 to b26ba74). Each pin's column uses the score file given for it, scored with
the contract of its run. Writes the Markdown report (generated; do not edit) and a JSON file next to
it.

Bit identity counts the points whose 64-bit patterns are equal; "same value" also counts two NaNs
with different payloads as equal. The input ranges where the last pin's f64 code is documented
to differ from xsf (`fixed_mask`, from the d34c317 source, whose f64 code b26ba74 keeps, and
data/instances/switch_points.yaml) are given
per function; every point outside them must have the same value as xsf.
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
import yaml  # noqa: E402

from benchlib import meta, layout  # noqa: E402
from benchlib.functions import FUNCS, ORDERS, stem  # noqa: E402

Z0 = -0.36787944117144232160
SETS = ("R", "B", "W")


def _yaml_values() -> dict:
    """Per-order derived f64 switch points of data/instances/switch_points.yaml used for the fixed ranges."""
    doc = yaml.safe_load((layout.SWITCH_POINTS).read_text())
    out = {"kn_guard": {}, "yn_step": {}, "exprel": None, "cosh": None}
    for e in doc["entries"]:
        if e["type"] != "f64" or e["kind"] != "derived":
            continue
        v = float.fromhex(e["value"])
        if e["function"] == "kn" and e["file"].endswith("xsf/kn.rs") and "next.is_finite" not in e["expr"]:
            out["kn_guard"][e["orders"][0]] = v
        elif e["function"] == "yn" and e["file"].endswith("xsf/yn.rs"):
            out["yn_step"][e["orders"][0]] = v
        elif e["function"] == "exprel" and e["file"].endswith("xsf/log_exp.rs"):
            out["exprel"] = v
        elif e["function"] == "shi" and e["file"].endswith("xsf/shichi.rs"):
            out["cosh"] = v
    return out


SW = _yaml_values()

FIXED_LABEL = {
    "k0": "x < 2^-1021 (ln_half)",
    "k0e": "x < 2^-1021 (ln_half)",
    "k1": "x < 2^-1021 (ln_half)",
    "k1e": "x < 2^-1021 (ln_half)",
    "kn": "x > 2 or n > 31 (the recurrence from k0e, k1e: xsf's series is kept only for x <= 2, n <= 31, "
          "lib.rs:101); x < 2^-1021 (ln_half); x <= the series overflow test (n = 2..31), per order from "
          "data/instances/switch_points.yaml",
    "expn": "n > 50 (the large-n expansion no longer stops on a small term, xsf/expn.rs:9-12)",
    "y1": "0 < x <= 2^-1024 (-(2/pi)/x)",
    "yn": "0 < x <= 2^-1024 (through y1); 0 < x <= where the recurrence's last step overflows (rescaled by 2^-64; "
          "per order from data/instances/switch_points.yaml)",
    "lambertw0": "z - Z0 < 2^-8 (branch_sqrt), z = Z0",
    "lambertwm1": "z - Z0 < 2^-9 (branch_sqrt), z = Z0; x = ±0 (-inf, lib.rs:1197)",
    "exprel": f"x > {SW['exprel']!r} (expm1 overflows: e^x in two halves)",
    "shi": f"|x| > {SW['cosh']!r} (cosh overflows: e^x/2 in two halves)",
    "chi": f"|x| > {SW['cosh']!r} (cosh overflows: e^x/2 in two halves)",
}


def fixed_mask(name: str, order, x: np.ndarray) -> np.ndarray | None:
    with np.errstate(invalid="ignore"):
        if name in ("k0", "k0e", "k1", "k1e"):
            return x < 2.0**-1021
        if name == "kn":
            m = (x > 2.0) | (order > 31) | (x < 2.0**-1021)
            if order in SW["kn_guard"]:
                m |= x <= SW["kn_guard"][order]
            return m
        if name == "expn":
            return np.full(x.shape, order > 50)
        if name == "y1":
            return (x > 0) & (x <= 2.0**-1024)
        if name == "yn":
            m = (x > 0) & (x <= 2.0**-1024)
            if order in SW["yn_step"]:
                m |= (x > 0) & (x <= SW["yn_step"][order])
            return m
        if name in ("lambertw0", "lambertwm1"):
            lim = 2.0**-8 if name == "lambertw0" else 2.0**-9
            m = (x >= Z0) & (x - Z0 < lim)
            return m | (x == 0.0) if name == "lambertwm1" else m
        if name == "exprel":
            return x > SW["exprel"]
        if name in ("shi", "chi"):
            return np.abs(x) > SW["cosh"]
    return None


def fmt(v) -> str:
    if v is None:
        return "–"
    if isinstance(v, str):
        return v
    if math.isinf(v):
        return "inf"
    return f"{v:.3g}" if v < 1e3 else f"{v:.2e}"


def cell_stats(score: dict, set_: str, st: str) -> dict | None:
    r = score["results"].get(set_, {}).get(st, {}).get("specials")
    if not isinstance(r, dict) or "error" in r:
        return None
    key = "ulp" if st.endswith(".f64") else "rel_2^-106"
    u = r[key]
    ca = r.get("ulp_condition_aware")
    con = r["contract"]
    return {
        "max": u["max"] if u.get("n") else None,
        "max_ca": ca["max"] if ca and ca.get("n") else None,
        "class": r["classification"]["mismatch"],
        "contract": con["mismatch"] if isinstance(con, dict) else None,
        "contract_checked": con["checked"] if isinstance(con, dict) else 0,
    }


def agg(cells: list[dict | None]) -> dict:
    cells = [c for c in cells if c is not None]
    mx = [c["max"] for c in cells if c["max"] is not None]
    mca = [c["max_ca"] for c in cells if c["max_ca"] is not None]
    return {
        "max": max(mx) if mx else None,
        "max_ca": max(mca) if mca else None,
        "class": sum(c["class"] for c in cells),
        "contract": sum(c["contract"] or 0 for c in cells),
        "contract_checked": sum(c["contract_checked"] for c in cells),
    }


def stems_of(name: str, typ: str) -> list[tuple[int | None, str]]:
    orders = ORDERS if FUNCS[name].has_order else (None,)
    return [(n, stem(name, n, typ)) for n in orders]


def ranges(x: np.ndarray) -> str:
    """Contiguous runs of binade exponents of |x| with the sign, e.g. `+[2^-1074, 2^-1021)`."""
    x = x[np.isfinite(x)]
    if x.size == 0:
        return "–"
    parts = []
    for sign, sel in (("-", x < 0), ("+", x >= 0)):
        v = np.abs(x[sel])
        if v.size == 0:
            continue
        _, ex = np.frexp(v)
        ex = np.unique(ex - 1)
        runs, start, prev = [], ex[0], ex[0]
        for e in ex[1:]:
            if e != prev + 1:
                runs.append((start, prev))
                start = e
            prev = e
        runs.append((start, prev))
        parts += [f"{sign}[2^{a}, 2^{b + 1})" for a, b in runs]
    return ", ".join(parts) + f"; min {float(np.min(x))!r}, max {float(np.max(x))!r}"


def same_value(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    fa, fb = a.view("<f8"), b.view("<f8")
    return (a == b) | (np.isnan(fa) & np.isnan(fb))


def bit_identity(name: str, prev_dir: Path, last_dir: Path, xsf: dict) -> list[dict]:
    rows = []
    others = ["xsf"] + (["xsf-real"] if name in ("kn", "lambertw0", "lambertwm1") else [])
    for order, st in stems_of(name, "f64"):
        for set_ in SETS:
            ip = layout.INPUT_DATA / set_ / f"{st}.bin"
            if not ip.exists():
                continue
            x = np.fromfile(ip, dtype="<f8")
            a = np.fromfile(last_dir / set_ / f"{st}.out", dtype="<u8")
            b = np.fromfile(prev_dir / set_ / f"{st}.out", dtype="<u8")
            changed = ~same_value(a, b)
            fixed = fixed_mask(name, order, x)
            if fixed is None:
                fixed = np.zeros(x.size, dtype=bool)
            for other in others:
                p = xsf[other] / set_ / f"{st}.out"
                if not p.exists():
                    continue
                o = np.fromfile(p, dtype="<u8")
                bits, same = a == o, same_value(a, o)
                diff = ~same
                rows.append({
                    "function": name, "order": order, "set": set_, "vs": other, "points": int(x.size),
                    "bit_identical": int(bits.sum()), "same_value": int(same.sum()),
                    "outside_fixed": int((~fixed).sum()), "outside_fixed_same": int((same & ~fixed).sum()),
                    "different_outside_fixed": int((diff & ~fixed).sum()),
                    "different_ranges": ranges(x[diff]),
                    "different_outside_ranges": ranges(x[diff & ~fixed]),
                    "changed_from_previous": int(changed.sum()), "changed_ranges": ranges(x[changed]),
                    "changed_outside_fixed": int((changed & ~fixed).sum()),
                })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pin", action="append", required=True, metavar="LABEL=SCORE_JSON:EVAL_DIR")
    ap.add_argument("--xsf", required=True)
    ap.add_argument("--xsf-real", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    pins = []
    for p in args.pin:
        label, rest = p.split("=", 1)
        sc, ev = rest.split(":", 1)
        pins.append((label, json.loads(Path(sc).read_text()), Path(ev), sc))
    labels = [p[0] for p in pins]

    acc = []
    for name in FUNCS:
        for typ in ("f64", "df64"):
            row = {"function": name, "type": typ}
            sts = [s for _, s in stems_of(name, typ)]
            for label, score, _, _ in pins:
                for set_ in SETS:
                    row[f"{set_}:{label}"] = agg([cell_stats(score, set_, s) for s in sts])
            per_order = []
            if FUNCS[name].has_order:
                for n, s in stems_of(name, typ):
                    per_order.append({"order": n, **{f"{set_}:{label}": cell_stats(score, set_, s)
                                                     for label, score, _, _ in pins for set_ in SETS}})
            row["per_order"] = per_order
            acc.append(row)
    xsf = {"xsf": Path(args.xsf), "xsf-real": Path(args.xsf_real)}
    bits = [r for name in FUNCS for r in bit_identity(name, pins[-2][2], pins[-1][2], xsf)]

    doc = {"campaign": meta.git_state(), "pins": labels, "measured_pin": meta.measured_pin(),
           "sources": {lab: {"score": sc, "eval": str(ev)} for lab, _, ev, sc in pins},
           "xsf": args.xsf, "xsf_real": args.xsf_real, "accuracy": acc, "bit_identity": bits}
    out = Path(args.out)
    out.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")

    arrow = " → ".join
    L = [
        f"# `specials` at {len(labels)} pins ({arrow(labels)})",
        "",
        "Generated by `scripts/specials_before_after.py`; do not edit. Every column is on the same inputs:",
        "R (with the Df64 low words of workstream F's correction), B at switch points version 3 and W after",
        "its third round (workstream G). The earlier pins are their archived binaries run on these inputs",
        "(`extern/archive/specials-<pin>/`); sources:",
        "",
    ] + [f"- `{lab}`: `{sc}`, outputs `{ev}`" for lab, _, ev, sc in pins] + [
        "",
        "f64 maxima in ulps (the condition-aware maximum in parentheses where §5 defines it), Df64 in units",
        "of 2^-106 over |y| >= 2^-969; over all orders for kn, yn and expn. Class: points whose class",
        "differs from the oracle's, summed over R, B and W. Contract: mismatches against",
        "`arms/specials/contract.yaml` of each pin's run (rules checked, at the last pin). Each cell lists the",
        "pins in order; `(=)` marks a value that is the same at all of them.",
        "",
        f"Campaign commit `{doc['campaign']['commit']}`{' (dirty)' if doc['campaign']['dirty'] else ''}.",
        "",
        "## Accuracy and classification",
        "",
        "| function | type | R max | B max | W max | class (R+B+W) | contract (R+B+W) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    def mx(a):
        if a is None:
            return "–"
        return fmt(a["max"]) + (f" ({fmt(a['max_ca'])})" if a["max_ca"] is not None else "")

    def cell(vals):
        return vals[-1] + " (=)" if len(set(vals)) == 1 else arrow(vals)

    for r in acc:
        cols = [cell([mx(r[f"{set_}:{lab}"]) for lab in labels]) for set_ in SETS]
        cls = [str(sum(r[f"{s}:{lab}"]["class"] for s in SETS)) for lab in labels]
        con = [str(sum(r[f"{s}:{lab}"]["contract"] for s in SETS)) for lab in labels]
        chk = sum(r[f"{s}:{labels[-1]}"]["contract_checked"] for s in SETS)
        L.append(f"| {r['function']} | {r['type']} | {' | '.join(cols)} | {cell(cls)} | {cell(con)} of {chk} |")
    L += ["", "## Per order (kn, yn, expn)", "",
          "| function | type | n | R max | B max | W max | class (R+B+W) |", "| --- | --- | ---: | --- | --- | --- | --- |"]
    for r in acc:
        for p in r["per_order"]:
            cols = [cell([mx(p[f"{s}:{lab}"]) for lab in labels]) for s in SETS]
            cls = [str(sum((p[f"{s}:{lab}"] or {"class": 0})["class"] for s in SETS)) for lab in labels]
            L.append(f"| {r['function']} | {r['type']} | {p['order']} | {' | '.join(cols)} | {cell(cls)} |")

    L += ["", f"## Bit identity of `specials` f64 at {labels[-1]} with xsf on R, B and W", "",
          "Per function (orders and sets summed): points with the same 64-bit pattern as the `xsf` arm (SciPy's entry",
          "points), and for kn and Lambert W also as `xsf-real` (the entry points the port follows); \"same value\"",
          "also counts NaNs with different payloads. \"Outside the fixed ranges\" are the inputs where the code is",
          "documented as xsf's: every point there must have the same value.", "",
          "| function | vs | bit-identical | same value | same value outside fixed ranges | different outside | fixed ranges |",
          "| --- | --- | ---: | ---: | ---: | ---: | --- |"]
    by = {}
    for b in bits:
        k = (b["function"], b["vs"])
        t = by.setdefault(k, {"points": 0, "bit_identical": 0, "same_value": 0, "outside_fixed": 0,
                              "outside_fixed_same": 0, "different_outside_fixed": 0})
        for f in t:
            t[f] += b[f]
    for (fn, vs), t in by.items():
        pct = lambda v, d: f"{100 * v / d:.4f} %" if d else "–"  # noqa: E731
        L.append(f"| {fn} | {vs} | {pct(t['bit_identical'], t['points'])} | {pct(t['same_value'], t['points'])} | "
                 f"{pct(t['outside_fixed_same'], t['outside_fixed'])} | {t['different_outside_fixed']} | {FIXED_LABEL.get(fn, '–')} |")
    L += ["", f"Where specials f64 differs from xsf, and where its output changed from {labels[-2]} to {labels[-1]} (by file):", "",
          "| file | set | vs | different | at | changed | changed at | changed outside fixed |",
          "| --- | --- | --- | ---: | --- | ---: | --- | ---: |"]
    for b in bits:
        nd = b["points"] - b["same_value"]
        if nd or b["changed_from_previous"]:
            st = b["function"] + ("" if b["order"] is None else f" n={b['order']}")
            L.append(f"| {st} | {b['set']} | {b['vs']} | {nd} | {b['different_ranges']} | {b['changed_from_previous']} | "
                     f"{b['changed_ranges']} | {b['changed_outside_fixed']} |")
    out.write_text("\n".join(L) + "\n")
    print(f"wrote {out} and {out.with_suffix('.json')}")


if __name__ == "__main__":
    main()
