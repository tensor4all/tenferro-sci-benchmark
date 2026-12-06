"""Analyse the full run's timing (docs/protocol-hypergeometric-v2.md): suite A and its A/A replicate.

Usage (from the repository root):

    uv run --python 3.12 python -I scripts/aa_hypergeometric_v2_timing.py --run <timing run> \\
        --suite-a 1 --suite-b 2 --gate-report-a <report A> --gate-report-b <report B>

Suites A and B are two complete attempts of `scripts/time_hypergeometric_v2.py` on the same plan,
each in one isolated measurement whose isolation report (a JSON object with `verdict` and `exit`,
docs/timing-policy.md) must say CLEAN and 0. Per cell: the median ns/call of suite A over its
repetitions with a 95 % percentile-bootstrap interval (`benchlib.timestats.median_ci`), the median of
suite B, and the A/A ratio median(B) / median(A). The gate is protocol version 1's §6
(`benchlib.timestats.aa_gate`): INCONCLUSIVE when the median ratio is outside [0.97, 1.03] or more
than 5 % of the cells are outside [0.90, 1.10]; an INCONCLUSIVE pair is rerun completely. The
reported timing is suite A's. Writes `<run>/aa/timing-aa.json` and `<run>/aa/timing-aa.md`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import meta, timestats  # noqa: E402


def load_attempt(run: Path, attempt: int, plan_sha: str, report: Path) -> dict:
    path = run / f"attempt-{attempt:03d}" / "timing-results.json"
    rec = json.loads(path.read_text())
    if rec.get("plan_sha256") != plan_sha:
        raise SystemExit(f"{path}: made from a different plan")
    if rec.get("partial") or not rec.get("complete") or not rec.get("all_cells_ok"):
        raise SystemExit(f"{path}: not a complete attempt with every cell checked")
    gate = json.loads(report.read_text())
    if gate.get("verdict") != "CLEAN" or gate.get("exit") != 0:
        raise SystemExit(f"{report}: isolation verdict {gate.get('verdict')!r}, exit {gate.get('exit')!r}")
    return {"record": rec, "sha256": meta.sha256_file(path), "gate_report": str(report), "gate_sha256": meta.sha256_file(report)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--suite-a", type=int, required=True, help="attempt number of suite A")
    ap.add_argument("--suite-b", type=int, required=True, help="attempt number of suite B")
    ap.add_argument("--gate-report-a", type=Path, required=True)
    ap.add_argument("--gate-report-b", type=Path, required=True)
    args = ap.parse_args()
    if args.suite_a == args.suite_b:
        raise SystemExit("suites A and B must be different attempts")
    run = args.run.resolve()
    plan_path = run / "timing-plan.json"
    plan = json.loads(plan_path.read_text())
    plan_sha = meta.sha256_file(plan_path)
    a = load_attempt(run, args.suite_a, plan_sha, args.gate_report_a)
    b = load_attempt(run, args.suite_b, plan_sha, args.gate_report_b)
    cells_a = {c["id"]: c for c in a["record"]["cells"]}
    cells_b = {c["id"]: c for c in b["record"]["cells"]}
    ids = [c["id"] for c in plan["cells"]]
    if set(ids) != set(cells_a) or set(ids) != set(cells_b):
        raise SystemExit("an attempt does not hold exactly the plan's cells")
    rows, ratios = [], []
    for cid in ids:
        ca, cb = cells_a[cid], cells_b[cid]
        med_a, lo_a, hi_a = timestats.median_ci(ca["result"]["ns_per_call"], f"A/{cid}")
        med_b, _, _ = timestats.median_ci(cb["result"]["ns_per_call"], f"B/{cid}")
        ratio = med_b / med_a
        ratios.append(ratio)
        rows.append({"id": cid, "arm": ca["arm"], "function": ca["function"], "type": ca["type"], "array": ca["array"],
                     "points": ca["points"], "median_ns_a": med_a, "ci95_ns_a": [lo_a, hi_a], "median_ns_b": med_b,
                     "aa_ratio": ratio})
    gate = timestats.aa_gate(ratios)
    out = {
        "protocol_version": 2,
        "kind": "timing-aa",
        "campaign": meta.git_state(),
        "plan_sha256": plan_sha,
        "settings": plan["settings"],
        "suite_a": {"attempt": args.suite_a, "results_sha256": a["sha256"], "gate_report": a["gate_report"], "gate_report_sha256": a["gate_sha256"]},
        "suite_b": {"attempt": args.suite_b, "results_sha256": b["sha256"], "gate_report": b["gate_report"], "gate_report_sha256": b["gate_sha256"]},
        "aa_gate": gate,
        "cells": rows,
    }
    out_dir = run / "aa"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "timing-aa.json").write_text(json.dumps(out, indent=1) + "\n")
    lines = ["# Hypergeometric timing, protocol v2 full run", "",
             f"Generated from `timing-aa.json`. Throughput, {plan['settings']['reps']} repetitions per cell. "
             f"The time is suite A's median ns/call with its 95 % bootstrap interval; A/A is median(B) / median(A).", "",
             f"A/A gate: **{gate['verdict']}** (median ratio {gate.get('median_ratio', float('nan')):.4f}, "
             f"{gate.get('cells_outside', 0)} of {gate['cells']} cells outside [0.90, 1.10]).", "",
             "| Function | Type | Array | Arm | Points | ns/call (A) | 95 % interval | A/A |",
             "| --- | --- | --- | --- | ---: | ---: | --- | ---: |"]
    for r in sorted(rows, key=lambda r: (r["function"], r["type"], r["array"], r["median_ns_a"])):
        lines.append(f"| {r['function']} | {r['type']} | {r['array']} | {r['arm']} | {r['points']} | {r['median_ns_a']:.1f} | "
                     f"{r['ci95_ns_a'][0]:.1f}–{r['ci95_ns_a'][1]:.1f} | {r['aa_ratio']:.3f} |")
    (out_dir / "timing-aa.md").write_text("\n".join(lines) + "\n")
    print(f"A/A {gate['verdict']}: {gate}")


if __name__ == "__main__":
    main()
