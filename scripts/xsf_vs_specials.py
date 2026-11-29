"""`specials` f64 against its upstream, xsf at the same commit: how often the port's output equals
xsf's bit for bit, where they disagree most, and, for the defects workstream B found in
`specials`, whether xsf behaves the same (inherited) or not (introduced by the port).

Usage (from the repository root, after both eval runs exist):

    uv run --python 3.12 python -I scripts/xsf_vs_specials.py \\
        --specials data/results/zen3plus-cpu/cpu/accuracy/20261128_082324/eval/specials --xsf data/results/zen3plus-cpu/cpu/accuracy/20261128_092902/eval/xsf \\
        --xsf-real data/results/zen3plus-cpu/cpu/accuracy/20261128_092902/eval/xsf-real --out result/zen3plus-cpu/cpu/xsf_vs_specials.md

Inputs: the `eval` outputs (`<root>/<set>/<stem>.out`) of the arms `specials` (f64), `xsf`
(SciPy's entry points) and `xsf-real` (cephes `kn` and the real `lambertw`, the entry points the
port follows), the oracle (`data/oracle`) and the inputs (`data/instances`). The specific findings
(a)-(f) also run the three arm executables on single inputs (`arms/<arm>/bin/<arm> eval`) and
evaluate the oracle there (benchlib.arbref). Writes the Markdown report (generated; do not
edit) and a JSON file next to it.

"Bit-identical" compares the 64-bit patterns; "same value" also counts any two NaNs as equal.
Errors are in ulps of the exact value (benchlib.scoring.f64_ulp_error) where the oracle and the
arm are finite; a class difference (one finite, the other not, or different signs of infinity)
is shown as the class.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import arbref, fp, meta, scoring, layout  # noqa: E402
from benchlib.functions import CLS_FINITE, CLS_NAMES, FUNCS, ORDERS, stem  # noqa: E402

TOP = 5


def counterpart(name: str) -> list[str]:
    """xsf arms to compare `specials` with: kn and Lambert W also against the real entry points."""
    return ["xsf", "xsf-real"] if name in ("kn", "lambertw0", "lambertwm1") else ["xsf"]


def load(root: Path, set_: str, st: str) -> np.ndarray | None:
    p = root / set_ / f"{st}.out"
    return np.fromfile(p, dtype="<f8") if p.exists() else None


def errors(a: np.ndarray, rec: np.ndarray) -> np.ndarray:
    """ulp error where the oracle is a resolved finite value and the arm is finite, else NaN."""
    ok = scoring.resolved(rec, "f64") & (scoring.oracle_class(rec, "f64") == CLS_FINITE) & np.isfinite(a)
    e = np.full(a.shape, np.nan)
    e[ok] = scoring.f64_ulp_error(a[ok], rec[ok])
    return e


def describe(v: float, e: float) -> str:
    if math.isnan(e):
        return f"`{float.hex(float(v))}`"
    return f"`{float.hex(float(v))}` ({scoring.fmt(float(e))} ulp)"


def compare(name: str, order: int | None, set_: str, roots: dict[str, Path]) -> dict | None:
    st = stem(name, order, "f64")
    s = load(roots["specials"], set_, st)
    if s is None:
        return None
    x = np.fromfile(layout.INPUT_DATA / set_ / f"{st}.bin", dtype="<f8")
    rec = np.load(layout.ORACLE_DATA / set_ / f"{st}.npy", mmap_mode="r")
    es = errors(s, rec)
    out = {"function": name, "order": order, "set": set_, "points": int(s.size), "vs": {}}
    for other in counterpart(name):
        o = load(roots[other], set_, st)
        if o is None:
            continue
        bit = s.view(np.uint64) == o.view(np.uint64)
        same = bit | (np.isnan(s) & np.isnan(o))
        eo = errors(o, rec)
        # Disagreements ranked by how far apart the two errors are; a point where exactly one of
        # the two is finite (or both non-finite but different) ranks first.
        diff = ~same
        gap = np.where(np.isnan(es) | np.isnan(eo), np.inf, np.abs(es - eo))
        idx = np.nonzero(diff)[0]
        idx = idx[np.argsort(-gap[idx], kind="stable")][:TOP]
        worse_s = int(np.sum(diff & (np.nan_to_num(es, nan=np.inf) > np.nan_to_num(eo, nan=np.inf))))
        worse_o = int(np.sum(diff & (np.nan_to_num(eo, nan=np.inf) > np.nan_to_num(es, nan=np.inf))))
        out["vs"][other] = {
            "bit_identical": int(bit.sum()),
            "same_value": int(same.sum()),
            "specials_worse": worse_s,
            "xsf_worse": worse_o,
            "max_err_specials": float(np.nanmax(es)) if np.isfinite(es).any() else None,
            "max_err_xsf": float(np.nanmax(eo)) if np.isfinite(eo).any() else None,
            "largest": [
                {
                    "x": float.hex(float(x[i])),
                    "specials": float.hex(float(s[i])),
                    "xsf": float.hex(float(o[i])),
                    "oracle": float.hex(float(rec["rn"][i])) if rec["cls"][i] == CLS_FINITE else CLS_NAMES[int(rec["cls"][i])],
                    "err_specials": None if math.isnan(es[i]) else float(es[i]),
                    "err_xsf": None if math.isnan(eo[i]) else float(eo[i]),
                }
                for i in idx
            ],
        }
    return out


# ---------------------------------------------------------------------------
# Single points: run the arms and the oracle.
# ---------------------------------------------------------------------------


def run_arm(arm: str, name: str, order: int | None, xs: list[float]) -> list[float]:
    exe = layout.arm_exe(arm)
    with tempfile.TemporaryDirectory() as td:
        inp, out = Path(td) / "in.bin", Path(td) / "out.bin"
        inp.write_bytes(struct.pack(f"<{len(xs)}d", *xs))
        cmd = [str(exe), "eval", "--function", name, "--type", "f64", "--input", str(inp), "--output", str(out)]
        if order is not None:
            cmd += ["--order", str(order)]
        subprocess.run(cmd, check=True, capture_output=True)
        b = out.read_bytes()
    return list(struct.unpack(f"<{len(b) // 8}d", b))


def oracle_point(name: str, order: int | None, x: float) -> tuple[str, float | None, dict]:
    r = arbref.evaluate(name, order, x, 0.0, "f64")
    if r["cls"] != CLS_FINITE:
        return CLS_NAMES[int(r["cls"])], None, r
    return float.hex(float(r["rn"])), float(r["rn"]), r


def point_err(v: float, r: dict) -> float | None:
    if r["cls"] != CLS_FINITE or not math.isfinite(v):
        return None
    rec = np.zeros(1, dtype=arbref.RECORD_DTYPE)
    for k in ("rn", "ulp_e", "r_ulp"):
        rec[k] = r[k]
    return float(scoring.f64_ulp_error(np.array([v]), rec)[0])


def points_table(name: str, order: int | None, xs: list[float], arms: list[str]) -> list[dict]:
    vals = {a: run_arm(a, name, order, xs) for a in arms}
    rows = []
    for i, x in enumerate(xs):
        o_hex, o_val, r = oracle_point(name, order, x)
        row = {"function": name, "order": order, "x": float.hex(x), "x_dec": repr(x), "oracle": o_hex}
        for a in arms:
            v = vals[a][i]
            row[a] = float.hex(v)
            row[a + "_dec"] = repr(v)
            row[a + "_err"] = point_err(v, r)
        rows.append(row)
    return rows


def count_in(name: str, order: int | None, set_: str, roots: dict, arms: list[str], sel) -> dict:
    """Per arm: how many points of one file, selected by `sel(x, rec)`, are finite, +inf, -inf,
    NaN, 0, and the maximum ulp error among them."""
    st = stem(name, order, "f64")
    x = np.fromfile(layout.INPUT_DATA / set_ / f"{st}.bin", dtype="<f8")
    rec = np.load(layout.ORACLE_DATA / set_ / f"{st}.npy", mmap_mode="r")
    m = sel(x, rec)
    res = {"function": name, "order": order, "set": set_, "selected": int(m.sum())}
    for a in arms:
        v = load(roots[a], set_, st)
        if v is None:
            continue
        vm = v[m]
        e = errors(v, rec)[m]
        res[a] = {
            "+inf": int(np.isposinf(vm).sum()),
            "-inf": int(np.isneginf(vm).sum()),
            "nan": int(np.isnan(vm).sum()),
            "zero": int((vm == 0).sum()),
            "finite": int(np.isfinite(vm).sum()),
            "max_err": float(np.nanmax(e)) if np.isfinite(e).any() else None,
        }
        if a != "specials" and "specials" in res:
            s = load(roots["specials"], set_, st)[m]
            res[a]["bit_identical_to_specials"] = int((s.view(np.uint64) == vm.view(np.uint64)).sum())
    return res


def oracle_finite(rec) -> np.ndarray:
    return scoring.resolved(rec, "f64") & (scoring.oracle_class(rec, "f64") == CLS_FINITE)


def worst_input(score: dict, name: str, arm: str) -> tuple[str, int | None, str, float]:
    best = (None, None, None, -1.0)
    for set_, cells in score["results"].items():
        for st, cell in cells.items():
            parts = st.split(".")
            if parts[0] != name or parts[-1] != "f64" or arm not in cell or not isinstance(cell[arm], dict):
                continue
            u = cell[arm].get("ulp", {})
            if u.get("n") and u["max"] > best[3]:
                order = int(parts[1][1:]) if len(parts) == 3 else None
                best = (set_, order, u["worst_input"], u["max"])
    return best


def findings(roots: dict, score_b: dict) -> list[dict]:
    S, X, XR = "specials", "xsf", "xsf-real"
    sub = lambda x, rec: (np.abs(x) < 2.0**-1022) & (x > 0)  # noqa: E731
    out = []
    # (a) K0, K0e, kn(0, .) at subnormal x.
    a_counts = [count_in(f, n, "R", roots, [S, X] + ([XR] if f == "kn" else []), lambda x, rec: sub(x, rec) & oracle_finite(rec))
                for f, n in (("k0", None), ("k0e", None), ("kn", 0))]
    a_pts = points_table("k0", None, [3 * 2.0**-1074, 2.0**-1074, 2.0**-1060, 2.0**-1030], [S, X])
    a_pts += points_table("k0e", None, [3 * 2.0**-1074], [S, X])
    a_pts += points_table("kn", 0, [2.0**-1074, 3 * 2.0**-1074], [S, X, XR])
    out.append({"id": "a", "title": "K0, K0e, kn(0, .) at subnormal x", "counts": a_counts, "points": a_pts})
    # (b) K1, K1e at 2^-1074.
    b_pts = points_table("k1", None, [2.0**-1074, 3 * 2.0**-1074], [S, X]) + points_table("k1e", None, [2.0**-1074], [S, X])
    b_pts += points_table("kn", 1, [2.0**-1074], [S, X, XR])
    out.append({"id": "b", "title": "K1, K1e (and kn(1, .)) at 2^-1074", "points": b_pts})
    # (c) Y1 -> -inf for x in 3.5e-309..5.5e-309.
    band = lambda x, rec: (x >= 3.5e-309) & (x <= 5.5e-309)  # noqa: E731
    c_counts = [count_in("y1", None, "R", roots, [S, X], band), count_in("yn", 1, "R", roots, [S, X], band)]
    c_pts = points_table("y1", None, [3.5e-309, 4.5e-309, 5.5e-309], [S, X])
    out.append({"id": "c", "title": "f64 Y1 = -inf for x in [3.5e-309, 5.5e-309]", "counts": c_counts, "points": c_pts})
    # (d) kn at high order: +inf where finite.
    fin_inf = lambda x, rec: oracle_finite(rec)  # noqa: E731
    d_counts = [count_in("kn", n, "R", roots, [S, X, XR], fin_inf) for n in (200, 500, 1000)]
    d_pts = points_table("kn", 1000, [527.5077850690734], [S, X, XR]) + points_table("kn", 500, [99.96015023305078], [S, X, XR])
    out.append({"id": "d", "title": "kn at n = 200, 500, 1000: +inf where K_n(x) is finite", "counts": d_counts, "points": d_pts})
    # (e) W0, W-1 at next_up(RN(-1/e)).
    x0 = fp.next_up(float.fromhex("-0x1.78b56362cef38p-2"))
    e_pts = points_table("lambertw0", None, [x0, fp.next_up(x0)], [S, X, XR]) + points_table("lambertwm1", None, [x0, fp.next_up(x0)], [S, X, XR])
    out.append({"id": "e", "title": "W0 and W-1 at next_up(RN(-1/e))", "points": e_pts})
    # (f) the spence and expn maxima of specials f64.
    f_pts = []
    for name in ("spence", "expn"):
        set_, order, xh, mx = worst_input(score_b, name, S)
        f_pts += points_table(name, order, [float.fromhex(xh)], [S, X])
        f_pts[-1]["where"] = f"set {set_}" + (f", n = {order}" if order is not None else "")
    out.append({"id": "f", "title": "the spence and expn maxima of specials f64 (data/results/zen3plus-cpu/cpu/accuracy/20261128_082324)", "points": f_pts})
    return out


# ---------------------------------------------------------------------------
# Report.
# ---------------------------------------------------------------------------


def pct(a: int, n: int) -> str:
    return f"{100.0 * a / n:.4f}" if n else "-"


def render(doc: dict) -> str:
    L = [
        "# `specials` f64 against xsf at the same commit",
        "",
        "Generated by `scripts/xsf_vs_specials.py`; do not edit. `specials` f64 is a port of scipy/xsf",
        f"at commit `{doc['xsf_commit']}`; the arm `xsf` calls xsf through SciPy 1.16.3's entry points,",
        "`xsf-real` through the real-argument entry points the port follows where SciPy's differ (cephes",
        "`kn`; the real `lambertw(double, long, double)`). Outputs: `specials` from",
        f"`{doc['inputs']['specials']}`, xsf from `{doc['inputs']['xsf']}`. Campaign commit",
        f"`{doc['campaign']['commit']}`{' (dirty)' if doc['campaign']['dirty'] else ''}.",
        "",
        "Bit-identical: equal 64-bit patterns. Same value: also any NaN equal to any NaN. specials",
        "worse / xsf worse: points that differ where that side's ulp error is larger (a non-finite",
        "result where the oracle is finite counts as an infinite error). Max errors are in ulps over",
        "the points where both the oracle and the arm are finite.",
        "",
        "## Agreement per function and set",
        "",
        "| function | vs | set | points | bit-identical % | same value % | specials worse | xsf worse | max err specials | max err xsf |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    agg: dict = {}
    for c in doc["cells"]:
        for other, v in c["vs"].items():
            k = (c["function"], other, c["set"])
            a = agg.setdefault(k, {"points": 0, "bit": 0, "same": 0, "ws": 0, "wo": 0, "ms": -1.0, "mo": -1.0, "orders": 0})
            a["points"] += c["points"]
            a["bit"] += v["bit_identical"]
            a["same"] += v["same_value"]
            a["ws"] += v["specials_worse"]
            a["wo"] += v["xsf_worse"]
            a["ms"] = max(a["ms"], v["max_err_specials"] if v["max_err_specials"] is not None else -1.0)
            a["mo"] = max(a["mo"], v["max_err_xsf"] if v["max_err_xsf"] is not None else -1.0)
            a["orders"] += 1
    for (f, other, set_), a in agg.items():
        fn = f + (f" (all {a['orders']} orders)" if a["orders"] > 1 else "")
        L.append(
            f"| {fn} | {other} | {set_} | {a['points']} | {pct(a['bit'], a['points'])} | {pct(a['same'], a['points'])} | {a['ws']} | {a['wo']} | "
            f"{scoring.fmt(a['ms']) if a['ms'] >= 0 else '-'} | {scoring.fmt(a['mo']) if a['mo'] >= 0 else '-'} |"
        )
    L += ["", "### Per order (kn, yn, expn)", "", "| function | n | vs | set | points | bit-identical % | specials worse | xsf worse |", "| --- | ---: | --- | --- | ---: | ---: | ---: | ---: |"]
    for c in doc["cells"]:
        if c["order"] is None:
            continue
        for other, v in c["vs"].items():
            L.append(f"| {c['function']} | {c['order']} | {other} | {c['set']} | {c['points']} | {pct(v['bit_identical'], c['points'])} | {v['specials_worse']} | {v['xsf_worse']} |")
    L += ["", f"## Largest disagreements (up to {TOP} per function, set and order)", "",
          "| function | n | vs | set | x | specials | xsf | oracle |", "| --- | ---: | --- | --- | --- | --- | --- | --- |"]
    for c in doc["cells"]:
        for other, v in c["vs"].items():
            for d in v["largest"]:
                es = float("nan") if d["err_specials"] is None else d["err_specials"]
                eo = float("nan") if d["err_xsf"] is None else d["err_xsf"]
                L.append(
                    f"| {c['function']} | {c['order'] if c['order'] is not None else ''} | {other} | {c['set']} | `{d['x']}` | "
                    f"{describe(float.fromhex(d['specials']), es)} | {describe(float.fromhex(d['xsf']), eo)} | `{d['oracle']}` |"
                )
    L += ["", "## The workstream B findings", ""]
    for fnd in doc["findings"]:
        L += [f"### ({fnd['id']}) {fnd['title']}", ""]
        for cnt in fnd.get("counts", []):
            arms = [a for a in ("specials", "xsf", "xsf-real") if a in cnt]
            n_txt = "" if cnt["order"] is None else f" n = {cnt['order']}"
            L.append(f"{cnt['function']}{n_txt}, set {cnt['set']}, {cnt['selected']} selected points:")
            L.append("")
            L.append("| arm | finite | +inf | -inf | NaN | zero | max err (ulp) | bit-identical to specials |")
            L.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
            for a in arms:
                r = cnt[a]
                L.append(f"| {a} | {r['finite']} | {r['+inf']} | {r['-inf']} | {r['nan']} | {r['zero']} | {scoring.fmt(r['max_err']) if r['max_err'] is not None else '-'} | {r.get('bit_identical_to_specials', '-')} |")
            L.append("")
        L += ["| function | n | x | oracle | specials | xsf | xsf-real |", "| --- | ---: | --- | --- | --- | --- | --- |"]
        for p in fnd["points"]:
            cells = []
            for a in ("specials", "xsf", "xsf-real"):
                if a in p:
                    e = p[a + "_err"]
                    cells.append(f"`{p[a]}` = {p[a + '_dec']}" + (f" ({scoring.fmt(e)} ulp)" if e is not None else ""))
                else:
                    cells.append("")
            where = f" ({p['where']})" if "where" in p else ""
            L.append(f"| {p['function']}{where} | {p['order'] if p['order'] is not None else ''} | `{p['x']}` = {p['x_dec']} | `{p['oracle']}` | " + " | ".join(cells) + " |")
        L.append("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--specials", required=True)
    ap.add_argument("--xsf", required=True)
    ap.add_argument("--xsf-real", required=True)
    ap.add_argument("--score-b", default=str(layout.resolve_recorded("runs/2026-11-28-eval-b/score/score.json")))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    roots = {"specials": Path(args.specials), "xsf": Path(args.xsf), "xsf-real": Path(args.xsf_real)}
    cells = []
    for name, f in FUNCS.items():
        for order in (ORDERS if f.has_order else (None,)):
            for set_ in ("R", "B"):
                c = compare(name, order, set_, roots)
                if c is not None and c["vs"]:
                    cells.append(c)
    score_b = json.loads(Path(args.score_b).read_text())
    info = json.loads(layout.arm_build_info("xsf").read_text())
    doc = {
        "campaign": meta.git_state(),
        "xsf_commit": info["version"],
        "inputs": {k: str(v) for k, v in roots.items()},
        "cells": cells,
        "findings": findings(roots, score_b),
    }
    out = Path(args.out)
    out.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")
    out.write_text(render(doc))
    print(f"wrote {out} ({len(cells)} cells)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
