"""`specials` at the first pin (8560122) against the second (c4f6c2e): accuracy, class and contract
mismatches per function and type, and the bit identity of `specials` f64 with the `xsf` arm on R.

Usage (from the repository root):

    uv run --python 3.12 python -I scripts/specials_before_after.py \\
        --before-score runs/2026-11-28-eval-b/score/score.json \\
        --before-b-score runs/2026-11-29-eval-e/score-8560122-B/score.json \\
        --after-score runs/2026-11-29-eval-e/score/score.json \\
        --before-r runs/2026-11-28-eval-b/eval/specials/R \\
        --after-r runs/2026-11-29-eval-e/eval/specials/R \\
        --xsf-r runs/2026-11-29-eval-e/eval/xsf/R --xsf-real-r runs/2026-11-29-eval-e/eval/xsf-real/R \\
        --out docs/specials-before-after.md

Both columns are on the same inputs: R is byte-identical at both pins (`inputs/manifest.json`), and
"before" on B is the archived 8560122 binary run on the current B (the version-2 switch points,
`runs/2026-11-29-eval-e/manifest-8560122-B.json`), so the B points added for the fixes are
measured at both commits. The R scores of 8560122 are those of runs/2026-11-28-eval-b (same R
inputs and oracle records). Writes the Markdown report (generated; do not edit) and a JSON file
next to it.

Bit identity counts the points whose 64-bit patterns are equal. The ranges a fix was meant to
change (`FIXED`, from the c4f6c2e source) are given per function; every point that differs from
xsf after but not before is located, and the number outside those ranges must be 0.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from benchlib import meta, scoring  # noqa: E402
from benchlib.functions import FUNCS, ORDERS, stem  # noqa: E402

Z0 = -0.36787944117144232160

# The input ranges where c4f6c2e's f64 code is meant to differ from xsf (crates/specials/src/xsf at
# c4f6c2e): a predicate on x per function (all orders for kn and yn).
FIXED = {
    "k0": ("x < 2^-1021 (ln_half)", lambda x: x < 2.0**-1021),
    "k0e": ("x < 2^-1021 (ln_half)", lambda x: x < 2.0**-1021),
    "k1": ("x < 2^-1021 (ln_half)", lambda x: x < 2.0**-1021),
    "k1e": ("x < 2^-1021 (ln_half)", lambda x: x < 2.0**-1021),
    "y1": ("x <= 2^-1024 (-(2/pi)/x)", lambda x: (x > 0) & (x <= 2.0**-1024)),
    "yn": ("x <= 2^-1024 (through y1)", lambda x: (x > 0) & (x <= 2.0**-1024)),
    "lambertw0": ("z - Z0 < 2^-8 (branch_sqrt), z = Z0", lambda x: (x >= Z0) & (x - Z0 < 2.0**-8)),
    "lambertwm1": ("z - Z0 < 2^-9 (branch_sqrt), z = Z0", lambda x: (x >= Z0) & (x - Z0 < 2.0**-9)),
}


def _kn_switches() -> tuple[dict, dict]:
    """The f64 kn series-guard and rescaling points of inputs/switch_points.yaml, by order."""
    import yaml

    doc = yaml.safe_load((ROOT / "inputs" / "switch_points.yaml").read_text())
    guard, rescale = {}, {}
    for e in doc["entries"]:
        if e["function"] == "kn" and e["type"] == "f64" and e["kind"] == "derived" and e["file"].endswith("xsf/kn.rs"):
            (rescale if "next.is_finite" in e["expr"] else guard)[e["orders"][0]] = float.fromhex(e["value"])
    return guard, rescale


KN_GUARD, KN_RESCALE = _kn_switches()
KN_FIXED = ("x < 2^-1021 (ln_half); x <= the series overflow test (n = 2..31); x < where exp(x) K_n(x) "
            "overflows (the rescaled recurrence), per order from inputs/switch_points.yaml")


def fixed_mask(name: str, order, x: np.ndarray) -> np.ndarray | None:
    if name == "kn":
        m = x < 2.0**-1021
        if order in KN_GUARD:
            m |= x <= KN_GUARD[order]
        if order in KN_RESCALE:
            m |= x < KN_RESCALE[order]
        return m
    f = FIXED.get(name)
    return None if f is None else f[1](x)


def fixed_label(name: str) -> str:
    return KN_FIXED if name == "kn" else FIXED.get(name, ("–",))[0]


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
        "worst": u.get("worst_input"),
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


def bit_identity(name: str, roots: dict) -> list[dict]:
    rows = []
    others = ["xsf"] + (["xsf-real"] if name in ("kn", "lambertw0", "lambertwm1") else [])
    for order, st in stems_of(name, "f64"):
        x = np.fromfile(ROOT / "inputs" / "data" / "R" / f"{st}.bin", dtype="<f8")
        b = np.fromfile(roots["before"] / f"{st}.out", dtype="<u8")
        a = np.fromfile(roots["after"] / f"{st}.out", dtype="<u8")
        changed = a != b
        for other in others:
            p = roots[other] / f"{st}.out"
            if not p.exists():
                continue
            o = np.fromfile(p, dtype="<u8")
            sb, sa = b == o, a == o
            new_diff = sb & ~sa
            fixed = fixed_mask(name, order, x)
            outside = int((new_diff & ~fixed).sum()) if fixed is not None else int(new_diff.sum())
            rows.append({
                "function": name, "order": order, "vs": other, "points": int(x.size),
                "identical_before": int(sb.sum()), "identical_after": int(sa.sum()),
                "newly_different": int(new_diff.sum()), "newly_identical": int((~sb & sa).sum()),
                "newly_different_outside_fixed": outside,
                "newly_different_ranges": ranges(x[new_diff]),
                "changed_before_to_after": int(changed.sum()),
                "changed_ranges": ranges(x[changed]),
            })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for k in ("before-score", "before-b-score", "after-score", "before-r", "after-r", "xsf-r", "xsf-real-r", "out"):
        ap.add_argument(f"--{k}", required=True)
    args = ap.parse_args()
    before = json.loads(Path(args.before_score).read_text())
    before_b = json.loads(Path(args.before_b_score).read_text())
    after = json.loads(Path(args.after_score).read_text())
    roots = {"before": Path(args.before_r), "after": Path(args.after_r), "xsf": Path(args.xsf_r), "xsf-real": Path(args.xsf_real_r)}

    acc = []
    for name in FUNCS:
        for typ in ("f64", "df64"):
            row = {"function": name, "type": typ}
            for set_, bsrc in (("R", before), ("B", before_b)):
                sts = [s for _, s in stems_of(name, typ)]
                row[f"{set_}_before"] = agg([cell_stats(bsrc, set_, s) for s in sts])
                row[f"{set_}_after"] = agg([cell_stats(after, set_, s) for s in sts])
            per_order = []
            if FUNCS[name].has_order:
                for n, s in stems_of(name, typ):
                    per_order.append({"order": n, **{f"{set_}_{w}": cell_stats(src, set_, s)
                                                     for set_, w, src in (("R", "before", before), ("R", "after", after),
                                                                          ("B", "before", before_b), ("B", "after", after))}})
            row["per_order"] = per_order
            acc.append(row)
    bits = [r for name in FUNCS for r in bit_identity(name, roots)]

    doc = {"campaign": meta.git_state(), "pins": {"before": "8560122a75c740b15483b51b3209537a52db8d8b", "after": meta.measured_pin()},
           "sources": vars(args), "accuracy": acc, "bit_identity_R": bits}
    out = Path(args.out)
    out.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")

    L = [
        "# `specials` before and after the fixes (8560122 → c4f6c2e)",
        "",
        "Generated by `scripts/specials_before_after.py`; do not edit. Before: tenferro-sci-rs 8560122",
        "(R: runs/2026-11-28-eval-b; B: the archived 8560122 binary on the current B,",
        "runs/2026-11-29-eval-e/manifest-8560122-B.json). After: c4f6c2e (runs/2026-11-29-eval-e). The",
        "inputs are the same on both sides: R is byte-identical, B is version 2 of the switch points.",
        "f64 maxima in ulps (condition-aware maximum in parentheses where §5 defines it), Df64 in units",
        "of 2^-106; over all orders for kn, yn and expn. Class: points whose class differs from the",
        "oracle's. Contract: mismatches against `arms/specials/contract.yaml` (rules checked).",
        "",
        f"Campaign commit `{doc['campaign']['commit']}`{' (dirty)' if doc['campaign']['dirty'] else ''}.",
        "",
        "## Accuracy and classification",
        "",
        "| function | type | R max | B max | R class | B class | contract (R+B) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    def mx(a):
        return fmt(a["max"]) + (f" ({fmt(a['max_ca'])})" if a["max_ca"] is not None else "")

    def arrow(b, a):
        return f"{b} → {a}" if b != a else f"{a} (=)"

    for r in acc:
        rb, ra, bb, ba = r["R_before"], r["R_after"], r["B_before"], r["B_after"]
        cb = rb["contract"] + bb["contract"]
        ca = ra["contract"] + ba["contract"]
        L.append(f"| {r['function']} | {r['type']} | {arrow(mx(rb), mx(ra))} | {arrow(mx(bb), mx(ba))} | "
                 f"{arrow(rb['class'], ra['class'])} | {arrow(bb['class'], ba['class'])} | "
                 f"{arrow(cb, ca)} of {ra['contract_checked'] + ba['contract_checked']} |")
    L += ["", "## Per order (kn, yn, expn)", "",
          "| function | type | n | R max | B max | R class | B class |", "| --- | --- | ---: | --- | --- | --- | --- |"]
    for r in acc:
        for p in r["per_order"]:
            def g(k, f):
                c = p[k]
                return None if c is None else c[f]
            def m2(k):
                c = p[k]
                if c is None:
                    return "–"
                return fmt(c["max"]) + (f" ({fmt(c['max_ca'])})" if c["max_ca"] is not None else "")
            L.append(f"| {r['function']} | {r['type']} | {p['order']} | {arrow(m2('R_before'), m2('R_after'))} | "
                     f"{arrow(m2('B_before'), m2('B_after'))} | {arrow(g('R_before', 'class'), g('R_after', 'class'))} | "
                     f"{arrow(g('B_before', 'class'), g('B_after', 'class'))} |")
    L += ["", "## Bit identity of `specials` f64 with xsf on R", "",
          "Per function (orders summed): points bit-identical to the `xsf` arm (SciPy's entry points) before and",
          "after, and for kn and Lambert W also to `xsf-real` (the entry points the port follows). \"Newly",
          "different\": identical before, different after; \"outside\": those of them outside the fixed ranges.", "",
          "| function | vs | before | after | newly different | newly identical | outside fixed ranges | fixed ranges |",
          "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    by = {}
    for b in bits:
        k = (b["function"], b["vs"])
        t = by.setdefault(k, {"points": 0, "identical_before": 0, "identical_after": 0, "newly_different": 0,
                              "newly_identical": 0, "newly_different_outside_fixed": 0})
        for f in t:
            t[f] += b[f]
    for (fn, vs), t in by.items():
        pct = lambda v: f"{100 * v / t['points']:.4f} %"  # noqa: E731
        L.append(f"| {fn} | {vs} | {pct(t['identical_before'])} | {pct(t['identical_after'])} | {t['newly_different']} | "
                 f"{t['newly_identical']} | {t['newly_different_outside_fixed']} | {fixed_label(fn)} |")
    L += ["", "Where the output changed from 8560122 to c4f6c2e, and where it newly differs from xsf (R, by file):", "",
          "| file | vs | changed | changed at | newly different from xsf at |", "| --- | --- | ---: | --- | --- |"]
    for b in bits:
        if b["changed_before_to_after"] or b["newly_different"]:
            st = b["function"] + ("" if b["order"] is None else f" n={b['order']}")
            L.append(f"| {st} | {b['vs']} | {b['changed_before_to_after']} | {b['changed_ranges']} | "
                     f"{b['newly_different']}: {b['newly_different_ranges']} |")
    out.write_text("\n".join(L) + "\n")
    print(f"wrote {out} and {out.with_suffix('.json')}")


if __name__ == "__main__":
    main()
