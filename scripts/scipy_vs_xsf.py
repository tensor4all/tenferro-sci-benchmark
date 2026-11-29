"""SciPy 1.16.3 against the `xsf` arm: how often the SciPy wheel's output equals the xsf arm's
(the same entry points, compiled here from xsf 31177fd) bit for bit, per function and set, and
where they differ, which of the two is closer to the oracle. SciPy 1.16.3 vendors xsf 33768a0 (an
ancestor of 31177fd, 336 commits earlier; arms/scipy/build.sh checks the sdist), so the report
also lists, per function, the xsf headers on its path that changed between the two commits.

Usage (from the repository root, after both eval runs exist and the xsf checkout is fetched):

    uv run --python 3.12 python -I scripts/scipy_vs_xsf.py \\
        --scipy data/results/zen3plus-cpu/cpu/accuracy/20261128_220204/eval/scipy --xsf data/results/zen3plus-cpu/cpu/accuracy/20261128_092902/eval/xsf \\
        --out result/zen3plus-cpu/cpu/scipy_vs_xsf.md

"Bit-identical" compares the 64-bit patterns; "same value" also counts any two NaNs as equal.
Errors are in ulps of the exact value (benchlib.scoring.f64_ulp_error) where the oracle is a
resolved finite value and the arm's value is finite; "closer" compares those errors (a non-finite
value against a finite oracle counts as infinitely far). Writes the Markdown report (generated; do
not edit) and a JSON file next to it.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import meta, scoring, layout  # noqa: E402
from benchlib.functions import CLS_FINITE, CLS_NAMES, FUNCS, ORDERS, stem  # noqa: E402

XSF_REPO = layout.DEPS / "xsf-31177fd" / "src"
SCIPY_XSF = "33768a09623689efdf7bcaf0afa167341dda0758"
ARM_XSF = "31177fd9a458539cf05c04d215341245d0245e53"
TOP = 3

# The xsf headers each SciPy entry point reaches (scipy/special/_special_ufuncs.cpp and
# xsf_wrappers.cpp at v1.16.3, the include chains of the arm `xsf`); shared helpers last.
SHARED = ["include/xsf/config.h", "include/xsf/error.h", "include/xsf/cephes/const.h", "include/xsf/cephes/polevl.h",
          "include/xsf/evalpoly.h", "include/xsf/tools.h", "include/xsf/trig.h"]
PATHS = {
    "j0": ["include/xsf/cephes/j0.h"], "y0": ["include/xsf/cephes/j0.h"],
    "j1": ["include/xsf/cephes/j1.h"], "y1": ["include/xsf/cephes/j1.h"],
    "i0": ["include/xsf/cephes/i0.h", "include/xsf/cephes/chbevl.h"], "i0e": ["include/xsf/cephes/i0.h", "include/xsf/cephes/chbevl.h"],
    "i1": ["include/xsf/cephes/i1.h", "include/xsf/cephes/chbevl.h"], "i1e": ["include/xsf/cephes/i1.h", "include/xsf/cephes/chbevl.h"],
    "k0": ["include/xsf/cephes/k0.h", "include/xsf/cephes/i0.h", "include/xsf/cephes/chbevl.h"],
    "k0e": ["include/xsf/cephes/k0.h", "include/xsf/cephes/i0.h", "include/xsf/cephes/chbevl.h"],
    "k1": ["include/xsf/cephes/k1.h", "include/xsf/cephes/i1.h", "include/xsf/cephes/chbevl.h"],
    "k1e": ["include/xsf/cephes/k1.h", "include/xsf/cephes/i1.h", "include/xsf/cephes/chbevl.h"],
    "kn": ["include/xsf/amos/amos.h@include/xsf/cpu/amos/amos.h", "include/xsf/amos.h@include/xsf/cpu/amos.h",
           "include/xsf/bessel.h@include/xsf/cpu/bessel.h"],
    "yn": ["include/xsf/cephes/yn.h", "include/xsf/cephes/j0.h", "include/xsf/cephes/j1.h"],
    "exp1": ["include/xsf/expint.h", "include/xsf/specfun/specfun.h@include/xsf/cpu/specfun/specfun.h"],
    "expi": ["include/xsf/expint.h", "include/xsf/specfun/specfun.h@include/xsf/cpu/specfun/specfun.h"],
    "expn": ["include/xsf/cephes/expn.h", "include/xsf/cephes/gamma.h"],
    "si": ["include/xsf/sici.h", "include/xsf/cephes/sici.h"], "ci": ["include/xsf/sici.h", "include/xsf/cephes/sici.h"],
    "shi": ["include/xsf/sici.h", "include/xsf/cephes/shichi.h"], "chi": ["include/xsf/sici.h", "include/xsf/cephes/shichi.h"],
    "spence": ["include/xsf/cephes/spence.h"],
    "exprel": ["include/xsf/log_exp.h"],
    "lambertw0": ["include/xsf/lambertw.h"], "lambertwm1": ["include/xsf/lambertw.h"],
}


def changed(path: str) -> str:
    """'changed' / 'same' / 'absent' for a header between the two commits (old@new for a move)."""
    old, _, new = path.partition("@")
    new = new or old
    def show(c, p):
        r = subprocess.run(["git", "-C", str(XSF_REPO), "show", f"{c}:{p}"], capture_output=True)
        return r.stdout if r.returncode == 0 else None
    a, b = show(SCIPY_XSF, old), show(ARM_XSF, new)
    if a is None or b is None:
        return "absent"
    return "same" if a == b else "changed"


def commits(paths: list[str]) -> list[str]:
    """`git log --oneline` of the commits between the two that touch these headers (both names of a move)."""
    files = sorted({q for p in paths for q in p.split("@")})
    r = subprocess.run(["git", "-C", str(XSF_REPO), "log", "--oneline", "--no-decorate", f"{SCIPY_XSF}..{ARM_XSF}", "--", *files],
                       capture_output=True, text=True, check=True)
    return r.stdout.splitlines()


def errors(a: np.ndarray, rec: np.ndarray) -> np.ndarray:
    ok = scoring.resolved(rec, "f64") & (scoring.oracle_class(rec, "f64") == CLS_FINITE)
    e = np.full(a.shape, np.nan)
    fin = ok & np.isfinite(a)
    e[fin] = scoring.f64_ulp_error(a[fin], rec[fin])
    e[ok & ~np.isfinite(a)] = np.inf
    return e


def compare(name: str, order, set_: str, sroot: Path, xroot: Path) -> dict | None:
    st = stem(name, order, "f64")
    ps, px = sroot / set_ / f"{st}.out", xroot / set_ / f"{st}.out"
    if not (ps.exists() and px.exists()):
        return None
    s, o = np.fromfile(ps, dtype="<f8"), np.fromfile(px, dtype="<f8")
    x = np.fromfile(layout.INPUT_DATA / set_ / f"{st}.bin", dtype="<f8")
    rec = np.load(layout.ORACLE_DATA / set_ / f"{st}.npy", mmap_mode="r")
    bit = s.view(np.uint64) == o.view(np.uint64)
    same = bit | (np.isnan(s) & np.isnan(o))
    diff = ~same
    es, eo = errors(s, rec), errors(o, rec)
    dd = np.nonzero(diff)[0]
    both = dd[~(np.isnan(es[dd]) | np.isnan(eo[dd]))]
    gap = np.abs(np.nan_to_num(es[dd], nan=0.0, posinf=1e308) - np.nan_to_num(eo[dd], nan=0.0, posinf=1e308))
    top = dd[np.argsort(-gap, kind="stable")][:TOP]
    return {
        "function": name, "order": order, "set": set_, "points": int(s.size),
        "bit_identical": int(bit.sum()), "same_value": int(same.sum()), "differ": int(diff.sum()),
        "scipy_closer": int((es[both] < eo[both]).sum()), "xsf_closer": int((eo[both] < es[both]).sum()),
        "equal_error": int((es[both] == eo[both]).sum()), "no_oracle": int(dd.size - both.size),
        "max_err_scipy_at_diff": float(np.max(es[both])) if both.size else None,
        "max_err_xsf_at_diff": float(np.max(eo[both])) if both.size else None,
        "examples": [{"x": float.hex(float(x[i])), "scipy": float.hex(float(s[i])), "xsf": float.hex(float(o[i])),
                      "oracle": float.hex(float(rec["rn"][i])) if rec["cls"][i] == CLS_FINITE else CLS_NAMES[int(rec["cls"][i])],
                      "err_scipy": None if math.isnan(es[i]) else float(es[i]),
                      "err_xsf": None if math.isnan(eo[i]) else float(eo[i])} for i in top],
    }


def pct(a: int, b: int) -> str:
    return "–" if b == 0 else f"{100.0 * a / b:.4f} %".replace(".0000 %", " %")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--scipy", required=True)
    ap.add_argument("--xsf", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    sroot, xroot = Path(args.scipy), Path(args.xsf)
    rows = []
    for name, f in FUNCS.items():
        for set_ in ("R", "B"):
            for n in (ORDERS if f.has_order else (None,)):
                r = compare(name, n, set_, sroot, xroot)
                if r is not None:
                    rows.append(r)
    funcs = []
    for r in rows:
        if r["function"] not in funcs:
            funcs.append(r["function"])
    headers = {fn: [(p, changed(p)) for p in PATHS.get(fn, [])] for fn in funcs}
    logs = {fn: commits(PATHS.get(fn, [])) for fn in funcs}
    shared = [(p, changed(p)) for p in SHARED]
    doc = {"protocol_version": meta.PROTOCOL_VERSION, "campaign": meta.git_state(), "scipy_xsf": SCIPY_XSF,
           "arm_xsf": ARM_XSF, "rows": rows, "headers": {k: dict(v) for k, v in headers.items()}, "commits": logs, "shared": dict(shared)}
    out = Path(args.out)
    out.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")

    L = ["# SciPy 1.16.3 against the xsf arm", "",
         "Generated by `scripts/scipy_vs_xsf.py`; do not edit. The arm `scipy` (the SciPy 1.16.3 wheel, xsf "
         f"`{SCIPY_XSF[:7]}` vendored) against the arm `xsf` (the same entry points, xsf `{ARM_XSF[:7]}` compiled "
         "here with g++ 11.4 -O2), on every R and B point both evaluated. Bit-identical: same 64-bit pattern; "
         "same value: NaNs counted equal. Where the outputs differ: which one is closer to the oracle (ulps).", "",
         f"Campaign commit `{doc['campaign']['commit']}`{' (dirty)' if doc['campaign']['dirty'] else ''}.", "",
         "## Per function (all orders)", "",
         "| function | set | points | bit-identical | same value | differ | SciPy closer | xsf closer | equal error | max err SciPy / xsf at differing points | headers on the path changed between the commits |",
         "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"]
    for fn in funcs:
        hdr = ", ".join(f"`{p.split('@')[-1].removeprefix('include/xsf/')}`" for p, c in headers[fn] if c == "changed") or "none"
        for set_ in ("R", "B"):
            rs = [r for r in rows if r["function"] == fn and r["set"] == set_]
            if not rs:
                continue
            t = {k: sum(r[k] for r in rs) for k in ("points", "bit_identical", "same_value", "differ", "scipy_closer", "xsf_closer", "equal_error")}
            ms = [r["max_err_scipy_at_diff"] for r in rs if r["max_err_scipy_at_diff"] is not None]
            mx = [r["max_err_xsf_at_diff"] for r in rs if r["max_err_xsf_at_diff"] is not None]
            m = f"{scoring.fmt(max(ms))} / {scoring.fmt(max(mx))}" if ms else ""
            L.append(f"| {fn} | {set_} | {t['points']} | {t['bit_identical']} ({pct(t['bit_identical'], t['points'])}) | "
                     f"{pct(t['same_value'], t['points'])} | {t['differ']} | {t['scipy_closer']} | {t['xsf_closer']} | "
                     f"{t['equal_error']} | {m} | {hdr} |")
    L += ["", "Shared headers changed between the commits: " + (", ".join(f"`{p.removeprefix('include/xsf/')}`" for p, c in shared if c == "changed") or "none") + ".",
          "", "## Per order (kn, yn, expn), cells that differ", "",
          "| function | n | set | points | bit-identical | differ | SciPy closer | xsf closer | max err SciPy / xsf at differing points |",
          "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for r in rows:
        if r["order"] is None or r["differ"] == 0:
            continue
        m = f"{scoring.fmt(r['max_err_scipy_at_diff'])} / {scoring.fmt(r['max_err_xsf_at_diff'])}" if r["max_err_scipy_at_diff"] is not None else ""
        L.append(f"| {r['function']} | {r['order']} | {r['set']} | {r['points']} | {r['bit_identical']} | {r['differ']} | "
                 f"{r['scipy_closer']} | {r['xsf_closer']} | {m} |")
    L += ["", f"## Commits {SCIPY_XSF[:7]}..{ARM_XSF[:7]} on each differing function's own headers", "",
          "(`git log --oneline` in scipy/xsf; formatting-only and refactoring commits included. Shared headers are "
          "not listed.)", ""]
    for fn in funcs:
        if not any(r["differ"] for r in rows if r["function"] == fn):
            continue
        L.append(f"- **{fn}**: " + ("; ".join(c.replace("`", "") for c in logs[fn]) or "none"))
    L += ["", "## Largest differences (up to 3 per cell)", "",
          "| function | n | set | x | SciPy | xsf | oracle | err SciPy | err xsf |",
          "| --- | ---: | --- | --- | --- | --- | --- | ---: | ---: |"]
    for r in rows:
        for e in r["examples"]:
            L.append(f"| {r['function']} | {'' if r['order'] is None else r['order']} | {r['set']} | `{e['x']}` | `{e['scipy']}` | "
                     f"`{e['xsf']}` | `{e['oracle']}` | {scoring.fmt(e['err_scipy'])} | {scoring.fmt(e['err_xsf'])} |")
    out.with_suffix(".md").write_text("\n".join(L) + "\n")
    tot = sum(r["points"] for r in rows if r["set"] == "R")
    bi = sum(r["bit_identical"] for r in rows if r["set"] == "R")
    print(f"wrote {out.with_suffix('.md')}: R {bi}/{tot} bit-identical ({pct(bi, tot)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
