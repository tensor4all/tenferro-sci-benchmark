#!/usr/bin/env python3
"""Aggregate the pass JSONs of the p444.1 tenferro-sci-rs#412 probe.

Usage: summarize.py <results dir> [--out-dir DIR]
Writes summary.csv, summary.json and table.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import statistics
from collections import defaultdict

BASE_SHA = "c0dc690561c7ebba440fdfb0e65164b790d56b97"
HEAD_SHA = "14b318f3c0b0e056f74145cdc8c684f0d8af501d"
ARMS = ["before_conj", "after_conj", "before_plain", "after_plain", "ref_conj"]
PRODUCT = "400x12x4"
THREAD_ENV_VARS = [
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "RAYON_NUM_THREADS",
    "RAYON_RS_NUM_THREADS",
    "BLIS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "TENFERRO_NUM_THREADS",
]


def sanitize(text: str) -> str:
    return re.sub(r"/ho" r"me/[^/\s\"']+", "~", text)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def load_passes(results: pathlib.Path):
    passes = []
    for path in sorted(results.glob("*T/einsum_conj/*/*/*.json")):
        if path.name in ("cell.json", "rehearsal.json"):
            continue
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        meta = data.get("meta") or {}
        if "arm" not in meta or "time" not in data or "count" not in data:
            continue
        data["_path"] = str(path)
        passes.append(data)
    return passes


def format_thread_env(meta: dict) -> str:
    env = meta.get("thread_env") or {}
    set_items = [f"{k}={v[4:]}" if v.startswith("SET=") else f"{k}=SET" for k, v in env.items()
                 if v != "UNSET"]
    unset_count = sum(1 for v in env.values() if v == "UNSET")
    if not set_items:
        return f"all {len(env)} UNSET"
    return "; ".join(set_items) + f"; {unset_count} UNSET"


def summarize_arm(items: list[dict]) -> dict:
    metas = [e["meta"] for e in items]
    times_us = [e["time"]["median_ns"] / 1000.0 for e in items]
    allocs = [e["count"]["allocs"] for e in items]
    diffs = [e["count"].get("max_abs_diff", 0.0) for e in items]
    mhz = []
    for m in metas:
        samples = m.get("mhz_samples") or []
        if samples:
            mhz.extend(float(v) for v in samples)
        elif m.get("mhz_median") is not None:
            mhz.append(float(m["mhz_median"]))
    meta = metas[0]
    cpus = sorted({str(m.get("probe_cpus_allowed_list") or "") for m in metas})
    job_ids = sorted({str(m.get("slurm_job_id")) for m in metas if m.get("slurm_job_id")})
    return {
        "n_launches": len(items),
        "median_us": statistics.median(times_us),
        "p5_us": percentile(times_us, 0.05),
        "p95_us": percentile(times_us, 0.95),
        "min_us": min(times_us),
        "max_us": max(times_us),
        "allocs_min": min(allocs),
        "allocs_max": max(allocs),
        "max_abs_diff": max(diffs) if diffs else 0.0,
        "host": ",".join(sorted({str(m.get("host")) for m in metas})),
        "nproc": meta.get("probe_nproc_affinity") or meta.get("nproc"),
        "nproc_all": meta.get("probe_nproc_all") or meta.get("nproc_all"),
        "mhz_median": statistics.median(mhz) if mhz else None,
        "mhz_p5": percentile(mhz, 0.05) if mhz else None,
        "mhz_p95": percentile(mhz, 0.95) if mhz else None,
        "mhz_n": len(mhz),
        "thread_env": format_thread_env(meta),
        "cpus_allowed_list": ",".join(c for c in cpus if c),
        "command": sanitize(meta.get("command", "")),
        "before_sha": meta.get("before_sha", ""),
        "after_sha": meta.get("after_sha", ""),
        "job_ids": ",".join(job_ids),
        "cpu_model": meta.get("cpu_model", ""),
        "kernel": meta.get("kernel", ""),
        "boost": meta.get("boost"),
        "governor": meta.get("governor"),
        "idle_max_busy": max(
            [v for m in metas for v in (m.get("idle_busy_before"), m.get("idle_busy_after"))
             if v is not None] or [0.0]
        ),
        "attempts": sorted({m.get("attempt") for m in metas if m.get("attempt") is not None}),
        "metas": metas,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", type=pathlib.Path)
    ap.add_argument("--out-dir", type=pathlib.Path, default=None)
    args = ap.parse_args()
    results = args.results.resolve()
    out_dir = (args.out_dir or results.parent).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    passes = load_passes(results)
    if not passes:
        raise SystemExit(f"no pass JSON files under {results}")

    groups = defaultdict(list)
    for data in passes:
        meta = data["meta"]
        groups[(meta["threads"], meta["product"])].append(data)

    rows_out = []
    for (threads, product) in sorted(groups):
        by_arm = defaultdict(list)
        for e in groups[(threads, product)]:
            by_arm[e["meta"]["arm"]].append(e)
        summary = {arm: summarize_arm(by_arm[arm]) for arm in ARMS if by_arm.get(arm)}
        for arm in ARMS:
            if arm not in summary:
                continue
            s = summary[arm]
            row = {
                "threads": threads,
                "product": product,
                "arm": arm,
                "n_launches": s["n_launches"],
                "median_us": f"{s['median_us']:.4f}",
                "p5_us": f"{s['p5_us']:.4f}",
                "p95_us": f"{s['p95_us']:.4f}",
                "min_us": f"{s['min_us']:.4f}",
                "max_us": f"{s['max_us']:.4f}",
                "allocs_min": s["allocs_min"],
                "allocs_max": s["allocs_max"],
                "max_abs_diff": f"{s['max_abs_diff']:.3e}",
                "host": s["host"],
                "nproc": s["nproc"],
                "nproc_all": s["nproc_all"],
                "mhz_median": None if s["mhz_median"] is None else f"{s['mhz_median']:.1f}",
                "mhz_p5": None if s["mhz_p5"] is None else f"{s['mhz_p5']:.1f}",
                "mhz_p95": None if s["mhz_p95"] is None else f"{s['mhz_p95']:.1f}",
                "mhz_samples": s["mhz_n"],
                "thread_env": s["thread_env"],
                "cpus_allowed_list": s["cpus_allowed_list"],
                "command": s["command"],
                "before_sha": s["before_sha"],
                "after_sha": s["after_sha"],
                "job_ids": s["job_ids"],
                "cpu_model": s["cpu_model"],
                "kernel": s["kernel"],
                "boost": s["boost"],
                "governor": s["governor"],
                "idle_max_busy": f"{s['idle_max_busy']:.4f}",
                "attempts": ",".join(str(a) for a in s["attempts"]),
            }
            rows_out.append(row)

    fieldnames = list(rows_out[0].keys())
    with (out_dir / "summary.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)
    (out_dir / "summary.json").write_text(json.dumps(rows_out, indent=2) + "\n")

    md = []
    md.append("# p444.1 tenferro-sci-rs#412 quiet Zen 5 row (evo2)\n\n")
    md.append(f"- BEFORE (base): `{BASE_SHA}`\n- AFTER (head): `{HEAD_SHA}`\n")
    md.append("- product: `400x12x4` (`A 400x12`, `B 400x4`, `ki,kj->ij`, c64, lhs conjugated `[Yes, No]`, `Dest::overwrite`)\n")
    md.append("- arms: `before_conj`, `after_conj`, `before_plain`, `after_plain`, `ref_conj` (`dot_general_read_into_accum` with `lhs_conj=true`)\n")
    md.append("- timing: per-call median inside one process launch; table reports median and p5-p95 over separate launches\n\n")

    for threads in sorted({r["threads"] for r in rows_out}):
        subset = [r for r in rows_out if r["threads"] == threads]
        md.append(f"## {threads}T\n\n")
        meta = subset[0]
        md.append("Metadata:\n\n")
        md.append("| field | value |\n|---|---|\n")
        for key in ("host", "cpu_model", "kernel", "nproc", "nproc_all", "boost", "governor",
                    "thread_env", "cpus_allowed_list", "before_sha", "after_sha", "job_ids",
                    "idle_max_busy", "attempts"):
            md.append(f"| {key} | {meta[key]} |\n")
        md.append("\n")
        md.append("| arm | launches | median us | p5 us | p95 us | allocs | max_abs_diff | host | nproc | MHz median | MHz p5 | MHz p95 | thread env | Cpus_allowed_list | exact command | BEFORE sha256 | AFTER sha256 |\n")
        md.append("|---|---:|---:|---:|---:|---|---:|---|---:|---:|---:|---:|---|---|---|---|---|\n")
        for r in subset:
            allocs = str(r["allocs_min"]) if r["allocs_min"] == r["allocs_max"] else f"{r['allocs_min']}-{r['allocs_max']}"
            md.append(
                f"| {r['arm']} | {r['n_launches']} | {float(r['median_us']):.4f} | {float(r['p5_us']):.4f} | "
                f"{float(r['p95_us']):.4f} | {allocs} | {r['max_abs_diff']} | {r['host']} | {r['nproc']}/{r['nproc_all']} | "
                f"{r['mhz_median']} | {r['mhz_p5']} | {r['mhz_p95']} | {r['thread_env']} | {r['cpus_allowed_list']} | "
                f"`{r['command']}` | `{r['before_sha']}` | `{r['after_sha']}` |\n"
            )
        by_arm = {r["arm"]: r for r in subset}
        md.append("\nRatios:\n\n")
        md.append("| ratio | value | over 1.10 |\n|---|---:|---|\n")
        pairs = [
            ("after_conj / before_conj", "after_conj", "before_conj"),
            ("after_plain / before_plain", "after_plain", "before_plain"),
            ("after_conj / after_plain", "after_conj", "after_plain"),
            ("before_conj / before_plain", "before_conj", "before_plain"),
            ("after_conj / ref_conj", "after_conj", "ref_conj"),
            ("before_conj / ref_conj", "before_conj", "ref_conj"),
        ]
        for label, num, den in pairs:
            if num in by_arm and den in by_arm:
                ratio = float(by_arm[num]["median_us"]) / float(by_arm[den]["median_us"])
                md.append(f"| {label} | {ratio:.4f} | {'YES' if ratio > 1.10 else 'no'} |\n")
        md.append("\n")

    (out_dir / "table.md").write_text("".join(md))
    print(f"wrote {out_dir / 'summary.csv'} ({len(rows_out)} rows), summary.json, table.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
