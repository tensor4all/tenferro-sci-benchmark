"""The mapping check of docs/protocol.md §2: before any measurement, each arm's adapter is run on a
small fixed set of ordinary points per function and compared with the oracle, so that a wrong
convention (spence's argument, E1 against Ei, a missing scale factor, the wrong branch or order)
is caught as a mapping error and not scored as an inaccuracy.

Usage (from the repository root, after the arms are built):

    uv run --python 3.12 python -I scripts/check_mapping.py --out result/zen3plus-cpu/cpu/mapping_check_rust
    uv run --python 3.12 python -I scripts/check_mapping.py --arm-bin <exe> --arm-name <name> \\
        --out <dir> --no-notes            # e.g. the negative controls in tests/mapping-controls

Points: for every (function, order, type) file of set R, up to `POINTS` inputs chosen
deterministically (evenly spaced in x among the candidates) whose oracle value is resolved and
finite, with `0.05 <= |x| <= 30` (`max(30, 2n)` for the order-n functions, whose values overflow
below about `x = n` at high order; `[-0.36, -0.01]` for `lambertwm1`; `[-0.36, -0.05]` and
`[0.05, 30]` for `lambertw0`) and `1e-280 <= |RN(y)| <= 1e280`.

Per point, the relative error `|a - y| / |y|` against the oracle (`RN(y)` for f64, the
double-double for df64). Tiers: **ok** at most `OK_F64 = 1e-10` (f64) or `OK_DF64 = 1e-25`
(df64); **inaccurate** at most `WRONG = 1e-3`; **wrong** above it, or a non-finite result, or a
status error. A cell with any wrong point is a mapping error (`MAPPING`) unless
`arms/mapping-notes.yaml` explains it as a defect of the library itself, with evidence; the
script exits 1 if any unexplained mapping error remains. An inaccurate cell is reported, not a
failure: accuracy is the scorer's job.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from benchlib import meta, scoring, layout  # noqa: E402
from benchlib.functions import CLS_FINITE, FUNCS, ORDERS, stem  # noqa: E402

POINTS = 8
OK_F64 = 1e-10
OK_DF64 = 1e-25
WRONG = 1e-3


def window(name: str, x: np.ndarray, order: int | None = None) -> np.ndarray:
    top = 30.0 if order is None else max(30.0, 2.0 * order)
    if name == "lambertwm1":
        return (x >= -0.36) & (x <= -0.01)
    ax = np.abs(x)
    if name == "lambertw0":
        return (ax <= 30.0) & (((x >= 0.05) & (x > 0.0)) | ((x <= -0.05) & (x >= -0.36)))
    return (ax >= 0.05) & (ax <= top)


def pick_points(name: str, order: int | None, typ: str, oracle: Path, inputs: Path):
    """Indices, input words and oracle records of the fixed points of one R file."""
    st = stem(name, order, typ)
    rec = np.load(oracle / "R" / f"{st}.npy", mmap_mode="r")
    words = np.fromfile(inputs / "R" / f"{st}.bin", dtype="<f8")
    hi = words if typ == "f64" else words[0::2]
    ok = scoring.resolved(rec, typ) & (rec["cls"] == CLS_FINITE)
    v = np.abs(rec["rn"] if typ == "f64" else rec["dd_hi"])
    cand = np.nonzero(ok & window(name, hi, order) & (v >= 1e-280) & (v <= 1e280))[0]
    if cand.size == 0:
        return None
    cand = cand[np.argsort(hi[cand], kind="stable")]
    sel = cand[np.unique(np.linspace(0, cand.size - 1, min(POINTS, cand.size)).round().astype(int))]
    if typ == "f64":
        w = hi[sel]
    else:
        w = np.stack([words[0::2][sel], words[1::2][sel]], axis=1).reshape(-1)
    return sel, np.ascontiguousarray(w, dtype="<f8"), np.array(rec[sel])


def rel_errors(a: np.ndarray, rec: np.ndarray, typ: str) -> np.ndarray:
    with np.errstate(all="ignore"):
        if typ == "f64":
            return np.abs(a - rec["rn"]) / np.abs(rec["rn"])
        hi, lo = a[0::2], a[1::2]
        return np.abs((hi - rec["dd_hi"]) + (lo - rec["dd_lo"])) / np.abs(rec["dd_hi"])


def tiers(err: np.ndarray, a_hi: np.ndarray, status: np.ndarray | None, typ: str) -> np.ndarray:
    """0 ok, 1 inaccurate, 2 wrong, per point."""
    ok = OK_F64 if typ == "f64" else OK_DF64
    t = np.where(err <= ok, 0, np.where(err <= WRONG, 1, 2))
    bad = ~np.isfinite(a_hi) | ~np.isfinite(err)
    if status is not None:
        bad |= status != 0
    return np.where(bad, 2, t)


def verdict(t: np.ndarray) -> str:
    if (t == 2).any():
        return "MAPPING"
    if (t == 1).any():
        return "inaccurate"
    return "ok"


def load_notes(path: Path) -> list[dict]:
    return (yaml.safe_load(path.read_text()) or []) if path.exists() else []


def note_for(notes: list[dict], arm: str, name: str, typ: str, order: int | None) -> dict | None:
    for n in notes:
        if n["arm"] == arm and n["function"] == name and n.get("type", typ) == typ:
            if n.get("orders") is None or order in n["orders"]:
                return n
    return None


def check_arm(arm: str, exe: Path, oracle: Path, inputs: Path, notes: list[dict], tmp: Path) -> list[dict]:
    listed = [json.loads(l) for l in subprocess.run([str(exe), "list"], capture_output=True, text=True, check=True).stdout.splitlines()]
    rows = []
    for e in listed:
        name, typ = e["function"], e["type"]
        orders = ORDERS if FUNCS[name].has_order else (None,)
        for order in orders:
            picked = pick_points(name, order, typ, oracle, inputs)
            row = {"arm": arm, "function": name, "type": typ, "order": order}
            if picked is None:
                rows.append({**row, "verdict": "no points"})
                continue
            idx, w, rec = picked
            inp, out = tmp / "in.bin", tmp / "out.bin"
            w.tofile(inp)
            st = out.with_name(out.name + ".status")
            st.unlink(missing_ok=True)
            cmd = [str(exe), "eval", "--function", name, "--type", typ, "--input", str(inp), "--output", str(out)]
            if order is not None:
                cmd += ["--order", str(order)]
            subprocess.run(cmd, check=True)
            a = np.fromfile(out, dtype="<f8")
            status = np.fromfile(st, dtype=np.uint8) if st.exists() else None
            err = rel_errors(a, rec, typ)
            a_hi = a if typ == "f64" else a[0::2]
            t = tiers(err, a_hi, status, typ)
            v = verdict(t)
            w_hi = w if typ == "f64" else w[0::2]
            j = int(np.nanargmax(np.where(np.isfinite(err), err, np.inf)))
            row.update(
                points=int(idx.size),
                max_rel=float(np.nanmax(np.where(np.isfinite(err), err, np.inf))),
                wrong=int((t == 2).sum()),
                inaccurate=int((t == 1).sum()),
                worst={"index": int(idx[j]), "x": float.hex(float(w_hi[j])), "arm": float.hex(float(a_hi[j])),
                       "oracle": float.hex(float(rec["rn"][j] if typ == "f64" else rec["dd_hi"][j]))},
                verdict=v,
            )
            if v == "MAPPING":
                n = note_for(notes, arm, name, typ, order)
                if n is not None:
                    row["verdict"] = "explained"
                    row["note"] = n["note"]
            rows.append(row)
    return rows


def render(doc: dict) -> str:
    L = [
        "# Mapping check (docs/protocol.md §2)",
        "",
        "Generated by `scripts/check_mapping.py`; do not edit. Each row: up to "
        f"{POINTS} ordinary points of set R per (arm, function, type, order), relative error",
        f"against the oracle. ok: every point within {OK_F64:g} (f64) or {OK_DF64:g} (df64);",
        f"inaccurate: within {WRONG:g}; MAPPING: a point beyond {WRONG:g}, non-finite or with a status",
        "error, i.e. a wrong convention unless `arms/mapping-notes.yaml` shows a library defect",
        "(verdict `explained`).",
        "",
        f"Campaign commit `{doc['campaign']['commit']}`{' (dirty)' if doc['campaign']['dirty'] else ''}.",
        "",
        "| Arm | binary sha256 |",
        "| --- | --- |",
        *[f"| {a} | `{h}` |" for a, h in doc["binaries"].items()],
        "",
        "## Summary",
        "",
        "| Arm | cells | ok | inaccurate | explained | MAPPING | no points |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in doc["binaries"]:
        rs = [r for r in doc["rows"] if r["arm"] == arm]
        c = {k: sum(r["verdict"] == k for r in rs) for k in ("ok", "inaccurate", "explained", "MAPPING", "no points")}
        L.append(f"| {arm} | {len(rs)} | {c['ok']} | {c['inaccurate']} | {c['explained']} | {c['MAPPING']} | {c['no points']} |")
    L += ["", "## Cells that are not ok", "", "| Arm | function | type | n | verdict | wrong/inacc. of pts | max rel | worst x | arm | oracle | note |",
          "| --- | --- | --- | ---: | --- | --- | ---: | --- | --- | --- | --- |"]
    for r in doc["rows"]:
        if r["verdict"] == "ok":
            continue
        if r["verdict"] == "no points":
            L.append(f"| {r['arm']} | {r['function']} | {r['type']} | {r['order'] if r['order'] is not None else ''} | no points | | | | | | |")
            continue
        w = r["worst"]
        L.append(
            f"| {r['arm']} | {r['function']} | {r['type']} | {r['order'] if r['order'] is not None else ''} | {r['verdict']} | "
            f"{r['wrong']}/{r['inaccurate']} of {r['points']} | {scoring.fmt(r['max_rel'])} | `{w['x']}` | `{w['arm']}` | `{w['oracle']}` | {r.get('note', '')} |"
        )
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True, help="writes <out>.json and <out>.md")
    ap.add_argument("--arms", default="specials,libm,puruspe,lambert_w,scirs2-special,russell_lab")
    ap.add_argument("--arm-bin", default=None, help="check one executable instead of arms/<arm>/bin/<arm>")
    ap.add_argument("--arm-name", default=None)
    ap.add_argument("--notes", default=str(layout.MAPPING_NOTES))
    ap.add_argument("--no-notes", action="store_true", help="ignore the explanations (negative controls)")
    ap.add_argument("--oracle", default=str(layout.ORACLE_DATA))
    ap.add_argument("--inputs", default=str(layout.INPUT_DATA))
    args = ap.parse_args()

    if args.arm_bin:
        arms = {args.arm_name or Path(args.arm_bin).name: Path(args.arm_bin)}
    else:
        arms = {a: layout.arm_exe(a) for a in args.arms.split(",")}
    notes = [] if args.no_notes else load_notes(Path(args.notes))
    rows = []
    with tempfile.TemporaryDirectory() as td:
        for arm, exe in arms.items():
            rows += check_arm(arm, exe, Path(args.oracle), Path(args.inputs), notes, Path(td))
    doc = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "campaign": meta.git_state(),
        "binaries": {a: meta.sha256_file(e) for a, e in arms.items()},
        "thresholds": {"points": POINTS, "ok_f64": OK_F64, "ok_df64": OK_DF64, "wrong": WRONG},
        "rows": rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")
    out.with_suffix(".md").write_text(render(doc))
    bad = [r for r in rows if r["verdict"] == "MAPPING"]
    for r in bad:
        print(f"MAPPING {r['arm']} {r['function']} {r['type']} n={r['order']}: max rel {r['max_rel']:.3g}, worst {r['worst']}")
    print(f"wrote {out.with_suffix('.md')}: {len(rows)} cells, {len(bad)} unexplained mapping errors")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
