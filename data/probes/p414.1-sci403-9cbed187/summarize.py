#!/usr/bin/env python3
"""Aggregate the pass JSONs of the p414.1 tenferro-sci-rs#403 probe.

Usage: summarize.py <results dir> [--out-dir DIR]
Writes summary.csv, summary.json and summary.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import statistics
from collections import defaultdict

BASE_SHA = "ab01521837b4596138753754346a9243c4f99bd3"
HEAD_SHA = "9cbed187a98779ae7241f7030ebf62e0972d628d"
FFT_TRANSFORMS = ["fft!", "ifft!", "fft", "ifft", "rfft", "irfft"]


def load_passes(results: pathlib.Path):
    passes = []
    for path in sorted(results.glob("*T/*/*/*/*.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        meta = data.get("meta") or {}
        if "arm" not in meta or "rows" not in data:
            continue
        data["_path"] = str(path)
        passes.append(data)
    return passes


def summarize_key(entries):
    by_arm = defaultdict(list)
    for e in entries:
        by_arm[e["meta"]["arm"]].append(e)
    out = {}
    for arm in ("before", "after"):
        items = by_arm.get(arm, [])
        metas = [e["meta"] for e in items]
        rows = [e["row"] for e in items]
        if metas[0]["suite"] == "lines":
            ns = [r["min_ms"] for r in rows]
            med = [r["median_ms"] for r in rows]
            ns_pe = [r["min_ns_per_elem"] for r in rows]
            med_pe = [r["median_ns_per_elem"] for r in rows]
        else:
            ns = [r["min_ns_per_elem"] for r in rows]
            med = [r["median_ns_per_elem"] for r in rows]
            ns_pe = ns
            med_pe = med
        mhz_mins = [m["mhz_min"] for m in metas if m.get("mhz_min") is not None]
        mhz_maxs = [m["mhz_max"] for m in metas if m.get("mhz_max") is not None]
        mhz_means = [m["mhz_mean"] for m in metas if m.get("mhz_mean") is not None]
        out[arm] = {
            "n_passes": len(items),
            "value": statistics.median(ns) if ns else None,
            "value_min": min(ns) if ns else None,
            "value_max": max(ns) if ns else None,
            "median_value": statistics.median(med) if med else None,
            "ns_per_elem": statistics.median(ns_pe) if ns_pe else None,
            "median_ns_per_elem": statistics.median(med_pe) if med_pe else None,
            "placements": sorted({m.get("placement") for m in metas}),
            "buf_addrs": sorted({r.get("buf_addr") for r in rows if r.get("buf_addr")}),
            "max_abs_diff": max([r.get("max_abs_diff", 0.0) for r in rows], default=None),
            "mhz_min": min(mhz_mins) if mhz_mins else None,
            "mhz_mean": statistics.median(mhz_means) if mhz_means else None,
            "mhz_max": max(mhz_maxs) if mhz_maxs else None,
            "bits": sorted({r.get("bits") for r in rows if r.get("bits")}),
            "metas": metas,
        }
    return out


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
        suite = meta["suite"]
        label = meta.get("label") or pathlib.Path(data["_path"]).parent.name
        for row in data["rows"]:
            if suite == "fft_cubes":
                key = (suite, label, meta["page_mode"], meta["threads"], row["dtype"],
                       row["n"], row["transform"])
            else:
                key = (suite, label, meta["page_mode"], meta["threads"], row["dtype"],
                       row["case"], row["bands"], row["dir"])
            groups[key].append({"meta": meta, "row": row})

    def sort_key(k):
        suite, label, page_mode, threads, dtype, case, *rest = k
        if suite == "fft_cubes":
            return (suite, label, 0 if page_mode == "4k" else 1, threads,
                    {"c64": 0, "c32": 1}.get(dtype, 9), int(case),
                    FFT_TRANSFORMS.index(rest[0]) if rest[0] in FFT_TRANSFORMS else 99)
        return (suite, label, 0 if page_mode == "4k" else 1, threads,
                {"c64": 0, "c32": 1}.get(dtype, 9), int(case), int(rest[0]),
                0 if rest[1] == "G->r" else 1)

    rows_out = []
    for key in sorted(groups, key=sort_key):
        summary = summarize_key(groups[key])
        before, after = summary["before"], summary["after"]
        if before["value"] is None or after["value"] is None:
            continue
        ratio = after["value"] / before["value"] if before["value"] else None
        speedup = before["value"] / after["value"] if after["value"] else None
        meta = before["metas"][0] if before["metas"] else after["metas"][0]
        all_metas = before["metas"] + after["metas"]
        job_ids = sorted({str(m.get("slurm_job_id")) for m in all_metas if m.get("slurm_job_id")})
        hosts = sorted({str(m.get("host")) for m in all_metas})
        suite, label, page_mode, threads, dtype, case, *rest = key
        if suite == "fft_cubes":
            detail = rest[0]
            bands = dirn = ""
            transform = detail
            bits_match = (len(set(before["bits"] + after["bits"])) == 1)
        else:
            bands, dirn = rest
            transform = ""
            bits_match = None
            detail = dirn
        row = {
            "suite": suite,
            "label": label,
            "page_mode": page_mode,
            "threads": threads,
            "dtype": dtype,
            "case": case,
            "bands": bands,
            "dir": dirn,
            "transform": transform,
            "before_value": f"{before['value']:.6f}",
            "after_value": f"{after['value']:.6f}",
            "unit": "ms" if suite == "lines" else "ns_per_elem",
            "ratio_after_over_before": f"{ratio:.4f}" if ratio is not None else "",
            "speedup_before_over_after": f"{speedup:.4f}" if speedup is not None else "",
            "before_min": f"{before['value_min']:.6f}",
            "before_max": f"{before['value_max']:.6f}",
            "after_min": f"{after['value_min']:.6f}",
            "after_max": f"{after['value_max']:.6f}",
            "before_ns_per_elem": f"{before['ns_per_elem']:.6f}",
            "after_ns_per_elem": f"{after['ns_per_elem']:.6f}",
            "before_passes": before["n_passes"],
            "after_passes": after["n_passes"],
            "before_placements": ",".join(str(v) for v in before["placements"]),
            "after_placements": ",".join(str(v) for v in after["placements"]),
            "before_buf_addrs": ",".join(str(v) for v in before["buf_addrs"]),
            "after_buf_addrs": ",".join(str(v) for v in after["buf_addrs"]),
            "max_abs_diff": f"{max(before['max_abs_diff'] or 0.0, after['max_abs_diff'] or 0.0):.3e}",
            "host": ",".join(hosts),
            "nproc": meta.get("nproc"),
            "nproc_all": meta.get("nproc_all"),
            "cpu_set": meta.get("cpu_set"),
            "observer_cpus": ",".join(str(c) for c in (meta.get("observer_cpus") or [])),
            "mhz_min": min([v for v in (before["mhz_min"], after["mhz_min"]) if v is not None], default=None),
            "mhz_max": max([v for v in (before["mhz_max"], after["mhz_max"]) if v is not None], default=None),
            "mhz_mean": statistics.median([v for v in (before["mhz_mean"], after["mhz_mean"]) if v is not None]) if any(v is not None for v in (before["mhz_mean"], after["mhz_mean"])) else None,
            "boost": meta.get("boost"),
            "governor": meta.get("governor"),
            "slurm_job_ids": ",".join(job_ids),
            "before_side": meta.get("before_side"),
            "after_side": meta.get("after_side"),
            "before_sha": meta.get("before_sha"),
            "after_sha": meta.get("after_sha"),
            "before_bits": before["bits"][0] if before["bits"] else "",
            "after_bits": after["bits"][0] if after["bits"] else "",
            "bits_match": "" if bits_match is None else str(bits_match).lower(),
            "outer_rounds": meta.get("outer_rounds"),
            "rounds": meta.get("rounds"),
        }
        rows_out.append(row)

    if not rows_out:
        raise SystemExit("no paired rows found")
    fieldnames = list(rows_out[0].keys())
    with (out_dir / "summary.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)
    (out_dir / "summary.json").write_text(json.dumps(rows_out, indent=2) + "\n")

    md = []
    md.append("# p414.1 line-selective FFT summary (tenferro-sci-rs#403, evo2)\n\n")
    md.append(f"- base: `{BASE_SHA}`\n- head: `{HEAD_SHA}`\n")
    hosts = sorted({r["host"] for r in rows_out})
    job_ids = sorted({j for r in rows_out for j in r["slurm_job_ids"].split(",") if j})
    md.append(f"- host: {', '.join(hosts)}; Slurm jobs: {', '.join(job_ids)}\n")
    md.append("- `lines`: median min_ms over passes (each pass is one process; placements varied per round).\n")
    md.append("- `fft_cubes`: median ns/elem over passes; ratio = head/base.\n")

    lines = [r for r in rows_out if r["suite"] == "lines"]
    for label in sorted({r["label"] for r in lines}):
        md.append(f"\n## lines {label}\n\n")
        for threads in sorted({r["threads"] for r in lines}):
            for dtype in sorted({r["dtype"] for r in lines}, key=lambda d: 0 if d == "c64" else 1):
                subset = [r for r in lines if r["label"] == label and r["threads"] == threads and r["dtype"] == dtype]
                if not subset:
                    continue
                md.append(f"### {threads}T {dtype}\n\n")
                md.append("| case | dir | bands | before ms | after ms | ratio | speedup | max_abs_diff | placements |\n")
                md.append("|---|---|---:|---:|---:|---:|---:|---:|---|\n")
                for r in subset:
                    md.append(
                        f"| {r['case']}³ | {r['dir']} | {r['bands']} | {float(r['before_value']):.4f} | "
                        f"{float(r['after_value']):.4f} | {float(r['ratio_after_over_before']):.3f} | "
                        f"{float(r['speedup_before_over_after']):.2f} | {r['max_abs_diff']} | {r['before_placements']} |\n")

    fft = [r for r in rows_out if r["suite"] == "fft_cubes"]
    if fft:
        md.append("\n## fft_cubes base vs head\n\n")
        md.append(f"bits mismatches: {sum(1 for r in fft if r['bits_match'] != 'true')}\n")
        for page_mode in ("4k", "2m"):
            for threads in sorted({r["threads"] for r in fft}):
                for dtype in sorted({r["dtype"] for r in fft}, key=lambda d: 0 if d == "c64" else 1):
                    subset = [r for r in fft if r["page_mode"] == page_mode and r["threads"] == threads and r["dtype"] == dtype]
                    if not subset:
                        continue
                    md.append(f"\n### fft_cubes {page_mode} {threads}T {dtype}\n\n")
                    md.append("| n | " + " | ".join(FFT_TRANSFORMS) + " |\n")
                    md.append("|---|" + "---|" * len(FFT_TRANSFORMS) + "\n")
                    for n in sorted({int(r["case"]) for r in subset}):
                        cells = []
                        for transform in FFT_TRANSFORMS:
                            match = [r for r in subset if int(r["case"]) == n and r["transform"] == transform]
                            if not match:
                                cells.append("-")
                            else:
                                r = match[0]
                                cells.append(f"{float(r['before_value']):.3f}→{float(r['after_value']):.3f} ({float(r['ratio_after_over_before']):.2f})")
                        md.append(f"| {dtype} {n}³{'×35' if n == 24 else ''} | " + " | ".join(cells) + " |\n")
    (out_dir / "summary.md").write_text("".join(md))
    print(f"wrote {out_dir / 'summary.csv'} ({len(rows_out)} rows), summary.json, summary.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
