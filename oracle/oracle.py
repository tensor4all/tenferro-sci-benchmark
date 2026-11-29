"""The reference of docs/protocol.md §3 for every input file of `inputs/manifest.json`.

Usage (from the repository root, through ai-run on the shared machine):

    # cost estimate on a deterministic sample, no data written
    ai-run build --mem 3G -- ~/.local/bin/uv run --python 3.12 python -I oracle/oracle.py \\
        --sample 300 --report oracle/cost-sample.json
    # the full generation
    ai-run build --mem 4G -- ~/.local/bin/uv run --python 3.12 python -I oracle/oracle.py

Per input it writes one record (`benchlib.arbref.RECORD_DTYPE` plus the MPFR and cost fields of
`OUT_DTYPE`) to `oracle/data/<set>/<stem>.npy`: the correctly rounded f64, the nearest normalized
double-double, the class, kappa for the condition-aware functions, the resolved flags, and the
MPFR value where MPFR provides the function. The committed outputs are `oracle/manifest.json`
(versions, the input manifest's hash, the campaign commit, per-file counts, unresolved counts,
the precision histogram, the cost, the output SHA-256) and `oracle/mpfr-report.{json,md}` (every
MPFR comparison count and every disagreement).

`--merge` keeps the records of every file whose input is unchanged and computes only the others
(new files, such as set W, or files whose SHA-256 changed): an existing manifest entry is reused
when the input SHA-256 it was computed from (its `input_sha256`, or for a manifest written before
that field, the entry of the inputs manifest named by `--legacy-inputs-manifest`, whose own
SHA-256 must be the old manifest's `inputs_manifest_sha256`) equals the current one and its
`.npy` still has the recorded SHA-256. The merged manifest lists every file with
`input_sha256` and `reused: true|false`; the run's totals are under `last_run`.

    ai-run build --mem 4G -- ~/.local/bin/uv run --python 3.12 python -I oracle/oracle.py \
        --merge --legacy-inputs-manifest inputs/data/v1-d072559/manifest.json

The target of each file is its type: f64 files stop when the f64 is resolved, df64 files when
the double-double criterion holds (`benchlib.arbref`). The MPFR check compares the rounded f64
in both, at every point whose oracle class is finite and whose f64 is resolved.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import os
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from benchlib import arbref, fp, meta, mpfrref  # noqa: E402
from benchlib.functions import CLS_FINITE  # noqa: E402

OUT_DTYPE = np.dtype(
    arbref.RECORD_DTYPE.descr
    + [
        ("mpfr", "<f8"),  # MPFR's rounded f64, NaN where not compared
        ("mpfr_m", "u1"),  # mpfrref.METHOD_*
        ("t_arb", "<f4"),  # microseconds
        ("t_mpfr", "<f4"),
    ]
)

CHUNK = 2048
DATA = ROOT / "oracle" / "data"


def load_slice(path: Path, typ: str, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = np.memmap(path, dtype="<f8", mode="r")
    if typ == "f64":
        hi = np.array(a[idx])
        return hi, np.zeros_like(hi)
    return np.array(a[2 * idx]), np.array(a[2 * idx + 1])


def work(task):
    name, order, typ, key, path, idx, do_mpfr = task
    hi, lo = load_slice(path, typ, idx)
    out = np.zeros(len(hi), dtype=OUT_DTYPE)
    for i in range(len(hi)):
        h, l = float(hi[i]), float(lo[i])
        t0 = time.perf_counter()
        rec = arbref.evaluate(name, order, h, l, typ)
        t1 = time.perf_counter()
        for k, v in rec.items():
            out[i][k] = v
        out[i]["mpfr"] = math.nan
        out[i]["mpfr_m"] = mpfrref.METHOD_NONE
        if (
            do_mpfr
            and rec["cls"] == CLS_FINITE
            and rec["flags"] & arbref.FLAG_F64
            and not rec["flags"] & arbref.FLAG_SPECIAL
        ):
            v, method = mpfrref.mpfr_value(name, order, h, l)
            out[i]["mpfr"] = v
            out[i]["mpfr_m"] = method
        t2 = time.perf_counter()
        out[i]["t_arb"] = (t1 - t0) * 1e6
        out[i]["t_mpfr"] = (t2 - t1) * 1e6
    return name, order, typ, key, out


def file_stats(rec: np.ndarray, typ: str) -> dict:
    flag = arbref.FLAG_F64 if typ == "f64" else arbref.FLAG_DD
    finite = rec["cls"] == CLS_FINITE
    unresolved = finite & ((rec["flags"] & flag) == 0)
    precs, counts = np.unique(rec["prec"][finite], return_counts=True)
    cmp = rec["mpfr_m"] != mpfrref.METHOD_NONE
    compared = cmp & (rec["mpfr_m"] != mpfrref.METHOD_UNSTABLE)
    agree = compared & (rec["mpfr"].view("<u8") == rec["rn"].view("<u8"))
    by_method = {}
    for m, label in mpfrref.METHOD_NAMES.items():
        sel = rec["mpfr_m"] == m
        if m != mpfrref.METHOD_NONE and sel.any():
            by_method[label] = {
                "count": int(sel.sum()),
                "agree": int((sel & agree).sum()),
            }
    return {
        "count": int(len(rec)),
        "finite": int(finite.sum()),
        "special_or_outside_domain": int((~finite).sum()),
        "unresolved": int(unresolved.sum()),
        "unresolved_f64": int((finite & ((rec["flags"] & arbref.FLAG_F64) == 0)).sum()),
        "unresolved_dd": int((finite & ((rec["flags"] & arbref.FLAG_DD) == 0)).sum()),
        "precision_histogram": {str(int(p)): int(c) for p, c in zip(precs, counts)},
        "kappa": int(((rec["flags"] & arbref.FLAG_KAPPA) != 0).sum()),
        "mpfr_compared": int(compared.sum()),
        "mpfr_agree": int(agree.sum()),
        "mpfr_disagree": int((compared & ~agree).sum()),
        "mpfr_by_method": by_method,
        "t_arb_s": round(float(rec["t_arb"].astype(np.float64).sum()) / 1e6, 3),
        "t_mpfr_s": round(float(rec["t_mpfr"].astype(np.float64).sum()) / 1e6, 3),
        "t_arb_max_ms": round(float(rec["t_arb"].max()) / 1e3, 2) if len(rec) else 0.0,
        "t_mpfr_max_ms": round(float(rec["t_mpfr"].max()) / 1e3, 2) if len(rec) else 0.0,
    }


def disagreements(entry: dict, rec: np.ndarray, hi: np.ndarray, lo: np.ndarray, idx) -> list:
    out = []
    cmp = (rec["mpfr_m"] == mpfrref.METHOD_DIRECT) | (rec["mpfr_m"] == mpfrref.METHOD_RECURRENCE)
    bad = np.nonzero(cmp & (rec["mpfr"].view("<u8") != rec["rn"].view("<u8")))[0]
    for j in bad:
        a, m = float(rec["rn"][j]), float(rec["mpfr"][j])
        steps = None
        if math.isfinite(a) and math.isfinite(m):
            steps = abs(fp.bits(abs(a)) - fp.bits(abs(m))) if (a >= 0) == (m >= 0) else None
        out.append(
            {
                "set": entry["set"],
                "function": entry["function"],
                "order": entry["order"],
                "type": entry["type"],
                "index": int(idx[j]),
                "input_hi": fp.hexf(float(hi[j])),
                "input_lo": fp.hexf(float(lo[j])),
                "arb": fp.hexf(a),
                "mpfr": fp.hexf(m),
                "method": mpfrref.METHOD_NAMES[int(rec["mpfr_m"][j])],
                "arb_prec": int(rec["prec"][j]),
                "f64_steps_apart": steps,
            }
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--sets", default="R,B")
    ap.add_argument("--only", default=None, help="comma-separated function names")
    ap.add_argument("--sample", type=int, default=0, help="points per R file (cost estimate)")
    ap.add_argument("--report", default=None, help="cost-sample report path")
    ap.add_argument("--no-mpfr", action="store_true")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only")
    ap.add_argument("--merge", action="store_true", help="reuse the records of unchanged inputs")
    ap.add_argument("--legacy-inputs-manifest", default=None,
                    help="the inputs manifest an old oracle manifest (without input_sha256) was made from")
    args = ap.parse_args()
    if args.workers > 6:
        raise SystemExit("at most 6 worker processes on the shared machine")

    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing: the campaign checkout has uncommitted changes")
    in_manifest_path = ROOT / "inputs" / "manifest.json"
    in_manifest = json.loads(in_manifest_path.read_text())
    sets = args.sets.split(",")
    only = set(args.only.split(",")) if args.only else None
    entries = [
        f
        for f in in_manifest["files"]
        if f["set"] in sets and (only is None or f["function"] in only)
    ]
    reused: dict = {}
    old_summary = None
    if args.merge:
        if args.sample:
            raise SystemExit("--merge and --sample exclude each other")
        reused, old_summary = reusable_entries(in_manifest, args.legacy_inputs_manifest)
        entries = [f for f in entries if f["path"] not in reused]
        print(f"merge: {len(reused)} files reused, {len(entries)} to compute", flush=True)

    tasks = []
    inputs = {}
    for f in entries:
        p = ROOT / f["path"]
        if meta.sha256_file(p) != f["sha256"]:
            raise SystemExit(f"{p}: SHA-256 differs from inputs/manifest.json")
        idx = np.arange(f["count"])
        if args.sample and f["set"] == "R":
            idx = np.unique(np.linspace(0, f["count"] - 1, args.sample).astype(np.int64))
        key = (f["set"], f["function"], f["order"], f["type"])
        inputs[key] = (f, idx)
        do_mpfr = not args.no_mpfr and mpfrref.provides(f["function"], f["order"])
        for s in range(0, len(idx), CHUNK):
            tasks.append((f["function"], f["order"], f["type"], (key, s), p, idx[s : s + CHUNK], do_mpfr))
    # The expensive functions first, so that they do not end the run alone (a stable sort keeps
    # the chunks of one file together).
    order_hint = {"yn": 0, "kn": 1, "expn": 2}
    tasks.sort(key=lambda t: order_hint.get(t[0], 9))
    total_points = sum(len(t[5]) for t in tasks)
    print(f"{len(entries)} files, {len(tasks)} chunks, {total_points} points", flush=True)

    t0 = time.time()
    parts: dict = {}
    remaining = {k: math.ceil(len(v[1]) / CHUNK) for k, v in inputs.items()}
    per_file = []
    all_dis = []
    done_points = 0
    with mp.get_context("spawn").Pool(args.workers) as pool:
        for name, order, typ, (key, s), out in pool.imap_unordered(work, tasks):
            parts.setdefault(key, {})[s] = out
            remaining[key] -= 1
            done_points += len(out)
            if remaining[key] != 0:
                continue
            chunks = parts.pop(key)
            rec = np.concatenate([chunks[c] for c in sorted(chunks)])
            f, idx = inputs[key]
            st = file_stats(rec, f["type"])
            st.update({k: f[k] for k in ("set", "function", "order", "type")})
            st["input"] = f["path"]
            st["input_count"] = f["count"]
            if not args.sample:
                p = DATA / f["set"] / f"{Path(f['path']).name[: -len('.bin')]}.npy"
                p.parent.mkdir(parents=True, exist_ok=True)
                np.save(p, rec)
                st["output"] = str(p.relative_to(ROOT))
                st["sha256"] = meta.sha256_file(p)
            per_file.append(st)
            hi, lo = load_slice(ROOT / f["path"], f["type"], idx)
            all_dis.extend(disagreements(f, rec, hi, lo, idx))
            del rec, chunks, hi, lo
            el = time.time() - t0
            print(
                f"[{el:8.1f}s] {done_points}/{total_points} {key[0]}/{name}"
                f"{'' if order is None else '.n' + str(order)}.{typ} done"
                f" (unresolved {st['unresolved']}, mpfr disagree {st['mpfr_disagree']})",
                flush=True,
            )
    wall = time.time() - t0
    rusage = resource.getrusage(resource.RUSAGE_CHILDREN)

    cpu_arb = sum(s["t_arb_s"] for s in per_file)
    cpu_mpfr = sum(s["t_mpfr_s"] for s in per_file)
    summary = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "inputs_manifest_sha256": meta.sha256_file(in_manifest_path),
        "versions": meta.versions(),
        "workers": args.workers,
        "wall_s": round(wall, 1),
        "cpu_arb_s": round(cpu_arb, 1),
        "cpu_mpfr_s": round(cpu_mpfr, 1),
        "children_maxrss_mb": round(rusage.ru_maxrss / 1024, 1),
        "points": total_points,
        "unresolved": sum(s["unresolved"] for s in per_file),
        "mpfr_compared": sum(s["mpfr_compared"] for s in per_file),
        "mpfr_disagree": len(all_dis),
    }
    if args.sample:
        proj = []
        for s in per_file:
            scale = s["input_count"] / max(s["count"], 1)
            proj.append(
                {
                    "file": s["input"],
                    "sampled": s["count"],
                    "projected_cpu_s": round((s["t_arb_s"] + s["t_mpfr_s"]) * scale, 1),
                    "projected_arb_s": round(s["t_arb_s"] * scale, 1),
                    "projected_mpfr_s": round(s["t_mpfr_s"] * scale, 1),
                    "t_arb_max_ms": s["t_arb_max_ms"],
                    "t_mpfr_max_ms": s["t_mpfr_max_ms"],
                    "unresolved": s["unresolved"],
                }
            )
        tot = sum(p["projected_cpu_s"] for p in proj)
        summary["sample_points_per_R_file"] = args.sample
        summary["projected_cpu_s"] = round(tot, 1)
        summary["projected_wall_s_at_workers"] = round(tot / args.workers, 1)
        summary["files"] = sorted(proj, key=lambda p: -p["projected_cpu_s"])
        summary["disagreements"] = all_dis
        out = Path(args.report) if args.report else ROOT / "oracle" / "cost-sample.json"
        out.write_text(json.dumps(summary, indent=1) + "\n")
        print(json.dumps({k: v for k, v in summary.items() if k not in ("files", "disagreements")}, indent=1))
        print("top files:")
        for p in summary["files"][:25]:
            print(f"  {p['projected_cpu_s']:10.1f} s  {p['file']} (max {p['t_arb_max_ms']} ms arb, {p['t_mpfr_max_ms']} ms mpfr)")
        return

    for st in per_file:
        st["input_sha256"] = next(f["sha256"] for f in entries if f["path"] == st["input"])
        st["reused"] = False
    if args.merge:
        old_dis = [d for d in old_summary.get("_disagreements", [])]
        keep = list(reused.values())
        for st in keep:
            st["reused"] = True
        all_dis = [d for d in old_dis if any(d["set"] == k["set"] and d["function"] == k["function"]
                                             and d["order"] == k["order"] and d["type"] == k["type"] for k in keep)] + all_dis
        last_run = {k: summary[k] for k in ("campaign", "workers", "wall_s", "cpu_arb_s", "cpu_mpfr_s",
                                            "children_maxrss_mb", "points", "unresolved", "mpfr_compared", "mpfr_disagree")}
        last_run["files_computed"] = len(per_file)
        last_run["files_reused"] = len(keep)
        order = {f["path"]: i for i, f in enumerate(in_manifest["files"])}
        per_file = sorted(keep + per_file, key=lambda st: order[st["input"]])
        summary["last_run"] = last_run
        summary["previous_runs"] = old_summary.get("previous_runs", []) + [
            {k: old_summary[k] for k in old_summary if k not in ("files", "previous_runs", "_disagreements")}
        ]
        summary["points"] = sum(st["count"] for st in per_file)
        summary["unresolved"] = sum(st["unresolved"] for st in per_file)
        summary["mpfr_compared"] = sum(st["mpfr_compared"] for st in per_file)
        summary["mpfr_disagree"] = len(all_dis)
        summary["cpu_arb_s"] = round(sum(st["t_arb_s"] for st in per_file), 1)
        summary["cpu_mpfr_s"] = round(sum(st["t_mpfr_s"] for st in per_file), 1)
        for k in ("wall_s", "workers", "children_maxrss_mb"):
            summary.pop(k, None)
    summary["files"] = per_file
    (ROOT / "oracle" / "manifest.json").write_text(json.dumps(summary, indent=1) + "\n")
    write_mpfr_report(per_file, all_dis, summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "files"}, indent=1))


def reusable_entries(in_manifest: dict, legacy: str | None) -> tuple[dict, dict]:
    """The entries of the current oracle manifest that still describe the current inputs, by
    input path; and the old manifest (with its MPFR disagreements under `_disagreements`)."""
    old = json.loads((ROOT / "oracle" / "manifest.json").read_text())
    legacy_sha = None
    if any("input_sha256" not in st for st in old["files"]):
        if legacy is None:
            raise SystemExit("the oracle manifest has entries without input_sha256: pass --legacy-inputs-manifest")
        if meta.sha256_file(Path(legacy)) != old["inputs_manifest_sha256"]:
            raise SystemExit(f"{legacy} is not the inputs manifest the oracle manifest was made from")
        legacy_sha = {f["path"]: f["sha256"] for f in json.loads(Path(legacy).read_text())["files"]}
    rep = ROOT / "oracle" / "mpfr-report.json"
    old["_disagreements"] = json.loads(rep.read_text())["disagreements"] if rep.exists() else []
    current = {f["path"]: f["sha256"] for f in in_manifest["files"]}
    out = {}
    for st in old["files"]:
        src = st.get("input_sha256") or legacy_sha.get(st["input"])
        npy = ROOT / st.get("output", "")
        if (
            src is not None
            and current.get(st["input"]) == src
            and "output" in st
            and npy.exists()
            and meta.sha256_file(npy) == st["sha256"]
        ):
            out[st["input"]] = {**st, "input_sha256": src}
    return out, old


def write_mpfr_report(per_file: list, dis: list, summary: dict) -> None:
    rows = [s for s in per_file if s["mpfr_compared"] or s["mpfr_by_method"]]
    rep = {
        "campaign": summary["campaign"],
        "versions": {k: summary["versions"][k] for k in ("python_flint", "flint", "gmpy2", "mpfr")},
        "compared": sum(s["mpfr_compared"] for s in rows),
        "agree": sum(s["mpfr_agree"] for s in rows),
        "disagree": len(dis),
        "files": [
            {k: s[k] for k in ("set", "function", "order", "type", "mpfr_compared", "mpfr_agree", "mpfr_disagree", "mpfr_by_method")}
            for s in rows
        ],
        "disagreements": dis,
    }
    (ROOT / "oracle" / "mpfr-report.json").write_text(json.dumps(rep, indent=1) + "\n")
    lines = [
        "# MPFR cross-check of the Arb oracle",
        "",
        "Generated by `oracle/oracle.py`; do not edit. Every point whose oracle class is finite and",
        "whose f64 is resolved is compared with MPFR's correctly rounded f64 where MPFR provides the",
        "function (docs/protocol.md §3). `mpfr-y0y1-recurrence` rows are not MPFR's `yn` (too slow",
        "there, see `benchlib/mpfrref.py`) and are listed apart.",
        "",
        f"Campaign commit `{summary['campaign']['commit']}`; python-flint {rep['versions']['python_flint']}"
        f" (FLINT {rep['versions']['flint']}), gmpy2 {rep['versions']['gmpy2']} ({rep['versions']['mpfr']}).",
        "",
        f"**{rep['compared']} points compared, {rep['agree']} agree, {rep['disagree']} disagree.**",
        "",
        "| Set | Function | Type | Method | Compared | Agree |",
        "| --- | --- | --- | --- | ---: | ---: |",
    ]
    for s in rows:
        fn = s["function"] + ("" if s["order"] is None else f" (n={s['order']})")
        for m, c in s["mpfr_by_method"].items():
            lines.append(f"| {s['set']} | {fn} | {s['type']} | {m} | {c['count']} | {c['agree']} |")
    lines += ["", "## Disagreements", ""]
    if not dis:
        lines.append("None.")
    else:
        lines += [
            "| Set | Function | Type | Index | Input (hi) | Input (lo) | Arb | MPFR | Method | Steps |",
            "| --- | --- | --- | ---: | --- | --- | --- | --- | --- | ---: |",
        ]
        for d in dis:
            fn = d["function"] + ("" if d["order"] is None else f" (n={d['order']})")
            lines.append(
                f"| {d['set']} | {fn} | {d['type']} | {d['index']} | `{d['input_hi']}` | `{d['input_lo']}`"
                f" | `{d['arb']}` | `{d['mpfr']}` | {d['method']} | {d['f64_steps_apart']} |"
            )
    (ROOT / "oracle" / "mpfr-report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
