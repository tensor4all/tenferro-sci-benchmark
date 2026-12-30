#!/usr/bin/env python3
"""Aggregate the pass JSONs of the tenferro-sci-rs#396 FFT probe.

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

BASE_SHA = "007a9f120b63b2818297a179ea79026d8cded4f6"
HEAD_SHA = "6520d13685561715af6cd42a776a68e33c71f83d"
FFT_TRANSFORMS = ["fft!", "ifft!", "fft", "ifft", "rfft", "irfft"]


def load_passes(results: pathlib.Path):
    passes = []
    for path in sorted(results.glob("*T/*/*/*.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        meta = data.get("meta") or {}
        if "side" not in meta or "rows" not in data:
            continue
        data["_path"] = str(path)
        passes.append(data)
    return passes


def summarize_key(entries):
    by_side = defaultdict(list)
    for e in entries:
        by_side[e["meta"]["side"]].append(e)
    out = {}
    for side in ("before", "after"):
        items = by_side.get(side, [])
        mins = [r["min_ns_per_elem"] for e in items for r in [e["row"]]]
        meds = [r["median_ns_per_elem"] for e in items for r in [e["row"]]]
        metas = [e["meta"] for e in items]
        mhz_mins = [m["mhz_min"] for m in metas if m.get("mhz_min") is not None]
        mhz_maxs = [m["mhz_max"] for m in metas if m.get("mhz_max") is not None]
        mhz_means = [m["mhz_mean"] for m in metas if m.get("mhz_mean") is not None]
        out[side] = {
            "n_passes": len(items),
            "ns": statistics.median(mins) if mins else None,
            "pass_min": min(mins) if mins else None,
            "pass_max": max(mins) if mins else None,
            "median_ns": statistics.median(meds) if meds else None,
            "mhz_min": min(mhz_mins) if mhz_mins else None,
            "mhz_mean": statistics.median(mhz_means) if mhz_means else None,
            "mhz_max": max(mhz_maxs) if mhz_maxs else None,
            "bits": sorted({r.get("bits") for e in items for r in [e["row"]] if r.get("bits")}),
            "huge_kib": sorted({r.get("huge_kib") for e in items for r in [e["row"]] if r.get("huge_kib") is not None}),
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

    # key -> list of {meta, row}
    groups = defaultdict(list)
    for data in passes:
        meta = data["meta"]
        for row in data["rows"]:
            if meta["suite"] == "fft_cubes":
                key = ("fft_cubes", meta["page_mode"], meta["threads"], row["dtype"],
                       row["n"], row["transform"])
            else:
                key = ("strided_width", meta["page_mode"], meta["threads"], row["dtype"],
                       row["shape"], row["width"])
            groups[key].append({"meta": meta, "row": row})

    rows_out = []
    for key in sorted(groups, key=lambda k: (
            k[0],
            0 if k[1] == "4k" else 1,
            k[2],
            {"c64": 0, "c32": 1}.get(k[3], 9),
            k[4] if k[0] == "fft_cubes" else tuple(int(x) for x in k[4].split(":")),
            FFT_TRANSFORMS.index(k[5]) if k[0] == "fft_cubes" and k[5] in FFT_TRANSFORMS else (k[5] if k[0] == "strided_width" else 99))):
        suite, page_mode, threads, dtype, case, detail = key
        summary = summarize_key(groups[key])
        before, after = summary["before"], summary["after"]
        if before["ns"] is None or after["ns"] is None:
            continue
        ratio = after["ns"] / before["ns"] if before["ns"] else None
        meta = before["metas"][0] if before["metas"] else after["metas"][0]
        all_metas = before["metas"] + after["metas"]
        job_ids = sorted({str(m.get("slurm_job_id")) for m in all_metas if m.get("slurm_job_id")})
        hosts = sorted({str(m.get("host")) for m in all_metas})
        bits_match = None
        if suite == "fft_cubes":
            bits_match = (len(set(before["bits"] + after["bits"])) == 1)
        row = {
            "suite": suite,
            "page_mode": page_mode,
            "threads": threads,
            "dtype": dtype,
            "case": case,
            "detail": detail,
            "transform": detail if suite == "fft_cubes" else "",
            "width": detail if suite == "strided_width" else "",
            "shape": case if suite == "strided_width" else "",
            "before_ns": f"{before['ns']:.4f}",
            "after_ns": f"{after['ns']:.4f}",
            "ratio": f"{ratio:.4f}" if ratio is not None else "",
            "before_pass_min": f"{before['pass_min']:.4f}",
            "before_pass_max": f"{before['pass_max']:.4f}",
            "after_pass_min": f"{after['pass_min']:.4f}",
            "after_pass_max": f"{after['pass_max']:.4f}",
            "before_median_ns": f"{before['median_ns']:.4f}",
            "after_median_ns": f"{after['median_ns']:.4f}",
            "before_passes": before["n_passes"],
            "after_passes": after["n_passes"],
            "host": ",".join(hosts),
            "nproc": meta.get("nproc"),
            "nproc_all": meta.get("nproc_all"),
            "cpu_set": meta.get("cpu_set"),
            "mhz_min": min([v for v in (before["mhz_min"], after["mhz_min"]) if v is not None], default=None),
            "mhz_max": max([v for v in (before["mhz_max"], after["mhz_max"]) if v is not None], default=None),
            "mhz_mean": statistics.median([v for v in (before["mhz_mean"], after["mhz_mean"]) if v is not None]) if any(v is not None for v in (before["mhz_mean"], after["mhz_mean"])) else None,
            "boost": meta.get("boost"),
            "governor": meta.get("governor"),
            "slurm_job_ids": ",".join(job_ids),
            "before_bits": before["bits"][0] if before["bits"] else "",
            "after_bits": after["bits"][0] if after["bits"] else "",
            "bits_match": "" if bits_match is None else str(bits_match).lower(),
            "huge_kib": ",".join(str(v) for v in sorted(set(before["huge_kib"] + after["huge_kib"]))),
            "fft_rounds": meta.get("rounds") if suite == "fft_cubes" else "",
            "strided_rounds": meta.get("rounds") if suite == "strided_width" else "",
            "outer_rounds": meta.get("outer_rounds"),
        }
        rows_out.append(row)

    fieldnames = list(rows_out[0].keys())
    with (out_dir / "summary.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)
    (out_dir / "summary.json").write_text(json.dumps(rows_out, indent=2) + "\n")

    # Markdown summary
    md = []
    md.append("# FFT before/after summary (tenferro-sci-rs#396, evo2 quiet host)\n")
    md.append(f"- base: `{BASE_SHA}`\n- head: `{HEAD_SHA}`\n")
    hosts = sorted({r["host"] for r in rows_out})
    job_ids = sorted({j for r in rows_out for j in r["slurm_job_ids"].split(",") if j})
    md.append(f"- host: {', '.join(hosts)}; Slurm jobs: {', '.join(job_ids)}\n")
    md.append("- values are ns per element, median of the per-pass minima over the outer ABBA rounds; "
              "each cell shows `before → after (after/before)`.\n")

    fft = [r for r in rows_out if r["suite"] == "fft_cubes"]
    if fft:
        md.append("\n## fft_cubes\n")
        md.append("Page modes: 4K = default, 2M = `GLIBC_TUNABLES=glibc.malloc.hugetlb=1`. "
                  "Bits compared across all passes; mismatch count: "
                  f"{sum(1 for r in fft if r['bits_match'] != 'true')}.\n")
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
                                cells.append(f"{float(r['before_ns']):.3f} → {float(r['after_ns']):.3f} ({float(r['ratio']):.2f})")
                        md.append(f"| {dtype} {n}³{'×35' if n == 24 else ''} | " + " | ".join(cells) + " |\n")

    strided = [r for r in rows_out if r["suite"] == "strided_width"]
    if strided:
        md.append("\n## strided_width\n")
        for threads in sorted({r["threads"] for r in strided}):
            for dtype in sorted({r["dtype"] for r in strided}, key=lambda d: 0 if d == "c64" else 1):
                subset = [r for r in strided if r["threads"] == threads and r["dtype"] == dtype]
                if not subset:
                    continue
                widths = sorted({int(r["detail"]) for r in subset})
                shapes = sorted({r["case"] for r in subset}, key=lambda s: tuple(int(x) for x in s.split(":")))
                md.append(f"\n### strided_width {threads}T {dtype}\n\n")
                md.append("| shape | " + " | ".join(str(w) for w in widths) + " |\n")
                md.append("|---|" + "---|" * len(widths) + "\n")
                for shape in shapes:
                    cells = []
                    for width in widths:
                        match = [r for r in subset if r["case"] == shape and int(r["detail"]) == width]
                        if not match:
                            cells.append("-")
                        else:
                            r = match[0]
                            cells.append(f"{float(r['before_ns']):.2f}→{float(r['after_ns']):.2f}({float(r['ratio']):.2f})")
                    md.append(f"| {shape} | " + " | ".join(cells) + " |\n")
    (out_dir / "summary.md").write_text("".join(md))
    print(f"wrote {out_dir / 'summary.csv'} ({len(rows_out)} rows), summary.json, summary.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
