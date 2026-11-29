"""The reference of docs/protocol.md §3 for every input file of `data/instances/manifest.json`.

Usage (from the repository root; hours of CPU at full size, `--workers` processes in parallel):

    # cost estimate on a deterministic sample, no data written
    uv run --python 3.12 python -I scripts/oracle.py \\
        --sample 300 --report data/oracle/cost-sample.json
    # the full generation
    uv run --python 3.12 python -I scripts/oracle.py

Per input it writes one record (`benchlib.arbref.RECORD_DTYPE` plus the MPFR and cost fields of
`OUT_DTYPE`) to `data/oracle/<set>/<stem>.npy`: the correctly rounded f64, the nearest normalized
double-double, the class, kappa for the condition-aware functions, the resolved flags, and the
MPFR value where MPFR provides the function. The committed outputs are `data/oracle/manifest.json`
(versions, the input manifest's hash, the campaign commit, per-file counts, unresolved counts,
the precision histogram, the cost, the output SHA-256) and `data/oracle/mpfr-report.{json,md}` (every
MPFR comparison count and every disagreement).

`--merge` keeps the records of every file whose input is unchanged and computes only the others
(new files, such as set W, or files whose SHA-256 changed): an existing manifest entry is reused
when the input SHA-256 it was computed from (its `input_sha256`, or for a manifest written before
that field, the entry of the inputs manifest named by `--legacy-inputs-manifest`, whose own
SHA-256 must be the old manifest's `inputs_manifest_sha256`) equals the current one and its
`.npy` still has the recorded SHA-256. The merged manifest lists every file with
`input_sha256` and `reused: true|false`; the run's totals are under `last_run`.

    uv run --python 3.12 python -I scripts/oracle.py \
        --merge --legacy-inputs-manifest data/instances/v1-d072559/manifest.json

`--point-archive INPUTS_DIR --point-archive-oracle ORACLE_DIR` (with `--merge`) also reuses
records point by point in the files that still have to be computed: where the archive holds the
file's previous input (`INPUTS_DIR/<set>/<name>.bin`) and record (`ORACLE_DIR/<set>/<stem>.npy`),
each with the SHA-256 that `ORACLE_DIR/manifest.json` recorded for it, a point whose input words
are bit-identical to a point of the previous input takes that point's record, and only the other
points are computed. As a check, reused points are recomputed and compared field by field
(all but the timing fields `t_arb`, `t_mpfr`): every reused point of a file with at most
`--check-all-below` points, else `--check-reused` of them evenly spaced; a difference is reported
per file (`check_mismatch`) and makes the run exit 1. The manifest lists per file
`points_reused`, `points_computed` and `points_checked`.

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
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import arbref, fp, meta, mpfrref, layout  # noqa: E402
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
DATA = layout.ORACLE_DATA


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
    ap.add_argument("--point-archive", default=None, help="archived previous inputs (<dir>/<set>/<name>.bin)")
    ap.add_argument("--point-archive-oracle", default=None, help="archived previous records and their manifest.json")
    ap.add_argument("--check-reused", type=int, default=256, help="reused points recomputed per large file")
    ap.add_argument("--check-all-below", type=int, default=10000, help="files up to this size recheck every reused point")
    args = ap.parse_args()
    if args.workers > 6:
        raise SystemExit("at most 6 worker processes (the campaign's job budget, AGENTS.md)")

    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing: the campaign checkout has uncommitted changes")
    in_manifest_path = layout.INPUTS_MANIFEST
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
        left = [f["path"] for f in in_manifest["files"] if f["set"] not in sets and not f["set"].endswith("-tags")
                and layout.recorded_key(f["path"]) not in reused]
        if left:
            # They would be dropped from the merged manifest (workstream F ran into it with W).
            raise SystemExit(f"--merge: {len(left)} changed files outside --sets {args.sets} (e.g. {left[0]}); add their set")
        entries = [f for f in entries if layout.recorded_key(f["path"]) not in reused]
        print(f"merge: {len(reused)} files reused, {len(entries)} to compute", flush=True)

    archive = None
    if args.point_archive:
        if not args.merge or not args.point_archive_oracle:
            raise SystemExit("--point-archive needs --merge and --point-archive-oracle")
        archive = point_archive(Path(args.point_archive), Path(args.point_archive_oracle))
    tasks = []
    inputs = {}
    plans = {}
    for f in entries:
        p = layout.resolve_recorded(f["path"])
        if meta.sha256_file(p) != f["sha256"]:
            raise SystemExit(f"{p}: SHA-256 differs from data/instances/manifest.json")
        idx = np.arange(f["count"])
        if args.sample and f["set"] == "R":
            idx = np.unique(np.linspace(0, f["count"] - 1, args.sample).astype(np.int64))
        key = (f["set"], f["function"], f["order"], f["type"])
        if archive is not None:
            plan = point_plan(f, p, archive, args.check_reused, args.check_all_below)
            if plan is not None:
                plans[key] = plan
                idx = np.concatenate([plan["compute"], plan["check"]])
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
    empty = [k for k, r in remaining.items() if r == 0]
    if empty:
        raise SystemExit(f"nothing to compute or check in {empty}: lower --check-reused")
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
            rec = np.concatenate([chunks[c] for c in sorted(chunks)]) if chunks else np.zeros(0, OUT_DTYPE)
            f, idx = inputs[key]
            plan = plans.get(key)
            if plan is not None:
                rec, idx = merge_points(rec, plan, f)
            st = file_stats(rec, f["type"])
            st.update({k: f[k] for k in ("set", "function", "order", "type")})
            st["input"] = f["path"]
            st["input_count"] = f["count"]
            if plan is not None:
                st.update({"points_reused": int(len(plan["reuse_new"])), "points_computed": int(len(plan["compute"])),
                           "points_checked": int(len(plan["check"])), "check_mismatch": plan["mismatch"],
                           "t_arb_s_run": plan["t_arb_s_run"], "t_mpfr_s_run": plan["t_mpfr_s_run"],
                           "mpfr_compared_run": plan["mpfr_compared_run"], "reused_from": plan["source"]})
            if not args.sample:
                p = DATA / f["set"] / f"{Path(f['path']).name[: -len('.bin')]}.npy"
                p.parent.mkdir(parents=True, exist_ok=True)
                np.save(p, rec)
                st["output"] = str(p.relative_to(ROOT))
                st["sha256"] = meta.sha256_file(p)
            per_file.append(st)
            hi, lo = load_slice(layout.resolve_recorded(f["path"]), f["type"], idx)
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
    bad_checks = [st["input"] for st in per_file if st.get("check_mismatch")]

    # This run's cost: for point-merged files only the points computed here (and the check).
    cpu_arb = sum(s.get("t_arb_s_run", s["t_arb_s"]) for s in per_file)
    cpu_mpfr = sum(s.get("t_mpfr_s_run", s["t_mpfr_s"]) for s in per_file)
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
        "mpfr_compared": sum(s.get("mpfr_compared_run", s["mpfr_compared"]) for s in per_file),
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
        out = Path(args.report) if args.report else layout.ORACLE / "cost-sample.json"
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
        if plans:
            pf = [st for st in per_file if "points_reused" in st]
            last_run["point_reuse"] = {
                "archive_inputs": args.point_archive, "archive_oracle": args.point_archive_oracle,
                "files": len(pf), "points_reused": sum(st["points_reused"] for st in pf),
                "points_computed": sum(st["points_computed"] for st in pf),
                "points_checked": sum(st["points_checked"] for st in pf),
                "check_mismatch": sum(st["check_mismatch"] for st in pf),
                "note": "points = computed + checked (the check recomputes reused points); this run's cpu_arb_s, "
                        "cpu_mpfr_s and mpfr_compared cover both; the per-file t_*_s and mpfr_compared are over the "
                        "whole file (the reused records keep their old costs), t_*_s_run and mpfr_compared_run this run's",
            }
        order = {layout.recorded_key(f["path"]): i for i, f in enumerate(in_manifest["files"])}
        per_file = sorted(keep + per_file, key=lambda st: order[layout.recorded_key(st["input"])])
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
    (layout.ORACLE_MANIFEST).write_text(json.dumps(summary, indent=1) + "\n")
    write_mpfr_report(per_file, all_dis, summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "files"}, indent=1))
    if bad_checks:
        print(f"CHECK FAILED: reused records differ from recomputed ones in {bad_checks}")
        raise SystemExit(1)


CHECK_FIELDS = [n for n in OUT_DTYPE.names if n not in ("t_arb", "t_mpfr")]


def point_archive(inputs_dir: Path, oracle_dir: Path) -> dict:
    """The archived previous oracle manifest's entries by input path, with the archive dirs."""
    man = json.loads((oracle_dir / "manifest.json").read_text())
    return {"inputs": inputs_dir, "oracle": oracle_dir, "entries": {layout.recorded_key(st["input"]): st for st in man["files"]},
            "manifest_sha256": meta.sha256_file(oracle_dir / "manifest.json")}


def _keys(path: Path, typ: str) -> list:
    a = np.fromfile(path, dtype="<u8")
    if typ == "f64":
        return a.tolist()
    return list(zip(a[0::2].tolist(), a[1::2].tolist()))


def point_plan(f: dict, path: Path, archive: dict, n_check: int, check_all_below: int) -> dict | None:
    """Which points of the input file at `path` reuse an archived record (bit-identical input
    words), which are computed, and which reused ones are recomputed as a check."""
    st = archive["entries"].get(layout.recorded_key(f["path"]))
    if st is None or "output" not in st or "input_sha256" not in st:
        return None
    name = Path(f["path"]).name
    old_in = archive["inputs"] / f["set"] / name
    old_rec = archive["oracle"] / f["set"] / f"{name[: -len('.bin')]}.npy"
    if not old_in.exists() or not old_rec.exists():
        return None
    if meta.sha256_file(old_in) != st["input_sha256"]:
        raise SystemExit(f"{old_in}: not the input the archived record was made from")
    if meta.sha256_file(old_rec) != st["sha256"]:
        raise SystemExit(f"{old_rec}: SHA-256 differs from the archived oracle manifest")
    old_keys = _keys(old_in, f["type"])
    old_pos = {}
    for i, k in enumerate(old_keys):
        old_pos.setdefault(k, i)
    new_keys = _keys(path, f["type"])
    reuse_new, reuse_old, compute = [], [], []
    for i, k in enumerate(new_keys):
        # The same index where the point did not change (so its record is the archived one byte
        # for byte, timing included), else the first archived point with the same input words.
        j = i if i < len(old_keys) and old_keys[i] == k else old_pos.get(k)
        if j is None:
            compute.append(i)
        else:
            reuse_new.append(i)
            reuse_old.append(j)
    reuse_new = np.array(reuse_new, dtype=np.int32)
    if len(reuse_new) <= check_all_below or f["count"] <= check_all_below:
        check = reuse_new
    else:
        check = reuse_new[np.unique(np.linspace(0, len(reuse_new) - 1, n_check).astype(np.int64))]
    return {"compute": np.array(compute, dtype=np.int64), "check": check, "reuse_new": reuse_new,
            "reuse_old": np.array(reuse_old, dtype=np.int32), "old_rec": old_rec, "mismatch": 0,
            "source": {"input": str(old_in), "record": str(old_rec),
                       "record_sha256": st["sha256"], "archive_manifest_sha256": archive["manifest_sha256"]}}


def merge_points(computed: np.ndarray, plan: dict, f: dict) -> tuple[np.ndarray, np.ndarray]:
    """The whole file's records: archived ones where reused, computed ones elsewhere; the check
    part of `computed` is compared with the archived records it recomputed."""
    old = np.load(plan["old_rec"])
    nc = len(plan["compute"])
    plan["t_arb_s_run"] = round(float(computed["t_arb"].astype(np.float64).sum()) / 1e6, 3)
    plan["t_mpfr_s_run"] = round(float(computed["t_mpfr"].astype(np.float64).sum()) / 1e6, 3)
    plan["mpfr_compared_run"] = int(((computed["mpfr_m"] != mpfrref.METHOD_NONE)
                                     & (computed["mpfr_m"] != mpfrref.METHOD_UNSTABLE)).sum())
    rec = np.zeros(f["count"], dtype=OUT_DTYPE)
    rec[plan["reuse_new"]] = old[plan["reuse_old"]]
    rec[plan["compute"]] = computed[:nc]
    chk = computed[nc:]
    if len(chk):
        ref = rec[plan["check"]]
        bad = np.zeros(len(chk), dtype=bool)
        for k in CHECK_FIELDS:
            a, b = chk[k], ref[k]
            if a.dtype.kind == "f":
                bad |= a.view(f"<u{a.dtype.itemsize}") != b.view(f"<u{b.dtype.itemsize}")
            else:
                bad |= a != b
        plan["mismatch"] = int(bad.sum())
    return rec, np.arange(f["count"])


def reusable_entries(in_manifest: dict, legacy: str | None) -> tuple[dict, dict]:
    """The entries of the current oracle manifest that still describe the current inputs, by
    input path; and the old manifest (with its MPFR disagreements under `_disagreements`)."""
    old = json.loads((layout.ORACLE_MANIFEST).read_text())
    legacy_sha = None
    if any("input_sha256" not in st for st in old["files"]):
        if legacy is None:
            raise SystemExit("the oracle manifest has entries without input_sha256: pass --legacy-inputs-manifest")
        if meta.sha256_file(Path(legacy)) != old["inputs_manifest_sha256"]:
            raise SystemExit(f"{legacy} is not the inputs manifest the oracle manifest was made from")
        legacy_sha = {layout.recorded_key(f["path"]): f["sha256"] for f in json.loads(Path(legacy).read_text())["files"]}
    rep = layout.ORACLE / "mpfr-report.json"
    old["_disagreements"] = json.loads(rep.read_text())["disagreements"] if rep.exists() else []
    current = {layout.recorded_key(f["path"]): f["sha256"] for f in in_manifest["files"]}
    out = {}
    for st in old["files"]:
        src = st.get("input_sha256") or legacy_sha.get(layout.recorded_key(st["input"]))
        npy = layout.resolve_recorded(st.get("output", ""))
        if (
            src is not None
            and current.get(layout.recorded_key(st["input"])) == src
            and "output" in st
            and npy.exists()
            and meta.sha256_file(npy) == st["sha256"]
        ):
            out[layout.recorded_key(st["input"])] = {**st, "input_sha256": src}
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
    (layout.ORACLE / "mpfr-report.json").write_text(json.dumps(rep, indent=1) + "\n")
    lines = [
        "# MPFR cross-check of the Arb oracle",
        "",
        "Generated by `scripts/oracle.py`; do not edit. Every point whose oracle class is finite and",
        "whose f64 is resolved is compared with MPFR's correctly rounded f64 where MPFR provides the",
        "function (docs/protocol.md §3). `mpfr-y0y1-recurrence` rows are not MPFR's `yn` (too slow",
        "there, see `scripts/benchlib/mpfrref.py`) and are listed apart.",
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
    (layout.ORACLE / "mpfr-report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
