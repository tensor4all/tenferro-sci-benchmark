"""Run and record one non-overwritable protocol-v2 timing attempt."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import meta  # noqa: E402

DATA = ROOT / "data" / "hypergeometric-v2"


def sha(path: Path) -> str:
    return meta.sha256_file(path)


def resolve_repo_path(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def write_json(path: Path, value: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=1) + "\n")
    tmp.replace(path)


def load_and_validate(run: Path, state: dict) -> tuple[dict, list[dict]]:
    plan_path = run / "timing-plan.json"
    plan = json.loads(plan_path.read_text())
    if plan.get("protocol_version") != 2 or plan.get("kind") != "timing-plan":
        raise SystemExit("expected a protocol-v2 timing plan")
    campaign = plan.get("campaign", {})
    if campaign.get("dirty") or campaign.get("commit") != state["commit"]:
        raise SystemExit("timing plan and current checkout must name the same clean commit")
    if plan.get("affinity_cpu_required") != 1:
        raise SystemExit("timing plan does not require a single-CPU affinity")

    # The plan names its data directory (the full run's is not the mid-size default).
    data = resolve_repo_path(plan["data"]) if "data" in plan else DATA
    input_manifest = data / "instances-manifest.json"
    timing_manifest = data / "timing-arrays-manifest.json"
    arms_manifest = ROOT / plan["arms_manifest"]
    eval_run = resolve_repo_path(plan["created_from_accuracy_run"])
    run_manifest = eval_run / "run-manifest.json"
    expected_hashes = (
        (input_manifest, plan["inputs_manifest_sha256"]),
        (timing_manifest, plan["timing_arrays_manifest_sha256"]),
        (arms_manifest, plan["arms_manifest_sha256"]),
        (run_manifest, plan["run_manifest_sha256"]),
    )
    for path, expected in expected_hashes:
        if sha(path) != expected:
            raise SystemExit(f"manifest changed since timing planning: {path}")

    cells = plan.get("cells", [])
    if not cells:
        raise SystemExit("timing plan contains no cells")
    for cell in cells:
        binary = resolve_repo_path(cell["binary_path"])
        input_path = run / cell["input_path"]
        refs_path = run / cell["refs_path"]
        source_array = data / cell["source_array"]
        for path, expected in (
            (binary, cell["binary_sha256"]),
            (input_path, cell["input_sha256"]),
            (refs_path, cell["refs_sha256"]),
            (source_array, cell["source_array_sha256"]),
        ):
            if sha(path) != expected:
                raise SystemExit(f"{cell['id']}: checksum mismatch: {path}")
        expected_bytes = cell["points"] * cell["arity"] * (1 if cell["type"] == "f64" else 2) * 8
        if input_path.stat().st_size != expected_bytes:
            raise SystemExit(f"{cell['id']}: unexpected timing input size")
        for relative, expected in cell["eval_outputs"]:
            output_path = eval_run / "eval" / cell["arm"] / relative
            if sha(output_path) != expected:
                raise SystemExit(f"{cell['id']}: accuracy output changed: {output_path}")
    return plan, cells


def run_cell(cell: dict, run: Path, timeout_s: float, env: dict[str, str]) -> dict:
    executable = resolve_repo_path(cell["binary_path"])
    input_path = run / cell["input_path"]
    settings = cell["settings"]
    argv = [
        str(executable),
        "time",
        "--function", cell["function"],
        "--type", cell["type"],
        "--input", str(input_path),
        "--mode", cell["mode"],
        "--prime-ms", str(settings["prime_ms"]),
        "--reps", str(settings["reps"]),
        "--min-rep-ms", str(settings["min_rep_ms"]),
    ]
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s, env=env)
        exit_code: int | str = proc.returncode
        stdout, stderr = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        exit_code = "timeout"
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = f"timed out after {timeout_s:g} seconds"
    wall_s = time.monotonic() - t0
    result = None
    parse_error = None
    if exit_code == 0:
        try:
            result = json.loads(stdout.strip().splitlines()[-1])
        except (ValueError, IndexError) as exc:
            parse_error = str(exc)

    check = "ok"
    reasons = []
    status_validation = "checked"
    if exit_code != 0:
        check = "failed"
        reasons.append(f"exit={exit_code}")
    if result is None:
        check = "failed"
        reasons.append(parse_error or "no JSON timing result")
    else:
        for key in ("function", "type", "mode", "points"):
            wanted = cell["function"] if key == "function" else cell["type"] if key == "type" else cell["mode"] if key == "mode" else cell["points"]
            if result.get(key) != wanted:
                check = "failed"
                reasons.append(f"{key}={result.get(key)!r}, expected {wanted!r}")
        if result.get("outputs_sha256") != cell["expected_output_sha256"]:
            check = "differs" if check == "ok" else check
            reasons.append("timed output hash differs from accuracy output")
        status_errors = result.get("status_errors_last_pass")
        if status_errors is None:
            scipy_status_unavailable = (
                cell["arm"] == "scipy"
                and result.get("note", "").endswith("status not taken in time")
            )
            if scipy_status_unavailable:
                status_validation = "unavailable_by_adapter_contract"
            else:
                check = "failed"
                reasons.append(f"status_errors_last_pass={status_errors!r}")
        elif status_errors != cell.get("expected_status_errors", 0):
            check = "failed"
            reasons.append(
                f"status_errors_last_pass={status_errors!r}, "
                f"accuracy evaluation flagged {cell.get('expected_status_errors', 0)}"
            )
        samples = result.get("ns_per_call")
        reps = int(cell["settings"]["reps"])
        if (not isinstance(samples, list) or len(samples) != reps
                or any(not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in samples)):
            check = "failed"
            reasons.append("ns_per_call must contain one positive finite value per repetition")

    samples = result.get("ns_per_call", []) if result else []
    rec = {
        "id": cell["id"],
        "arm": cell["arm"],
        "function": cell["function"],
        "type": cell["type"],
        "array": cell["array"],
        "mode": cell["mode"],
        "points": cell["points"],
        "excluded_panics": cell.get("excluded_panics", 0),
        "argv": [str(executable.relative_to(ROOT)), *argv[1:]],
        "started_utc": started,
        "wall_s": round(wall_s, 6),
        "exit": exit_code,
        "stderr": stderr[-2000:] if stderr else "",
        "result": result,
        "expected_output_sha256": cell["expected_output_sha256"],
        "status_validation": status_validation,
        "check": check,
        "reasons": reasons,
    }
    if samples and all(isinstance(x, (int, float)) and math.isfinite(x) for x in samples):
        rec["median_ns_per_call"] = statistics.median(samples)
    return rec


def summary_markdown(record: dict) -> str:
    lines = [
        "# Hypergeometric v2 timing attempt",
        "",
        f"- Campaign commit: `{record['campaign']['commit']}`",
        f"- Attempt: `{record['attempt']}`",
        f"- Complete: `{record['complete']}`",
        f"- Partial selection: `{record['partial']}`",
        f"- Affinity CPUs: `{record['affinity_cpus']}`",
        f"- Cells: {len(record['cells'])} total, {sum(c['check'] == 'ok' for c in record['cells'])} ok, "
        f"{sum(c['check'] == 'differs' for c in record['cells'])} differs, "
        f"{sum(c['check'] == 'failed' for c in record['cells'])} failed",
        "",
        "| Arm | Function | Type | Array | Points | Median ns/call | Check |",
        "| --- | --- | --- | --- | ---: | ---: | --- |",
    ]
    if any(c.get("status_validation") == "unavailable_by_adapter_contract" for c in record["cells"]):
        lines[9:9] = [
            "- SciPy cannot report per-element status during its timed array ufunc call; output hashes are still checked.",
            "",
        ]
    for c in record["cells"]:
        median = f"{c['median_ns_per_call']:.6g}" if "median_ns_per_call" in c else "—"
        points = f"{c['points']} ({c['excluded_panics']} panics left out)" if c.get("excluded_panics") else f"{c['points']}"
        lines.append(f"| {c['arm']} | {c['function']} | {c['type']} | {c['array']} | {points} | {median} | {c['check']} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True, help="directory containing timing-plan.json")
    ap.add_argument("--attempt", type=int, required=True, help="positive, never-reused attempt number")
    ap.add_argument("--timeout", type=float, default=600.0, help="timeout in seconds per cell")
    ap.add_argument("--cell-id", action="append", help="run only this cell (repeatable; records a partial attempt)")
    args = ap.parse_args()
    if args.attempt < 1 or args.timeout <= 0:
        raise SystemExit("--attempt and --timeout must be positive")
    run = args.run.resolve()
    state = meta.git_state()
    if state["dirty"]:
        raise SystemExit("refusing to time from a checkout with tracked changes")
    plan, cells = load_and_validate(run, state)

    if not hasattr(os, "sched_getaffinity"):
        raise SystemExit("single-CPU affinity cannot be verified on this platform")
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) != 1:
        raise SystemExit(f"timing requires affinity to exactly one CPU; current mask is {cpus}")

    if args.cell_id:
        selected = set(args.cell_id)
        known = {c["id"] for c in cells}
        if selected - known:
            raise SystemExit(f"unknown cell id(s): {', '.join(sorted(selected - known))}")
        cells = [c for c in cells if c["id"] in selected]
    if not cells:
        raise SystemExit("no timing cells selected")

    attempt_name = f"attempt-{args.attempt:03d}"
    attempt_dir = run / attempt_name
    if attempt_dir.exists():
        raise SystemExit(f"refusing to overwrite an existing attempt: {attempt_dir}")
    attempt_dir.mkdir(parents=True)
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    record = {
        "protocol_version": 2,
        "kind": "timing-attempt",
        "campaign": state,
        "plan_sha256": sha(run / "timing-plan.json"),
        "attempt": args.attempt,
        "partial": len(cells) != len(plan["cells"]),
        "complete": False,
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "affinity_cpus": cpus,
        "settings": plan["settings"],
        "cells": [],
    }
    results_path = attempt_dir / "timing-results.json"
    write_json(results_path, record)

    any_bad = False
    for index, cell in enumerate(cells, start=1):
        print(f"[{index}/{len(cells)}] {cell['id']}", flush=True)
        rec = run_cell(cell, run, args.timeout, env)
        record["cells"].append(rec)
        if rec["check"] != "ok":
            any_bad = True
        write_json(results_path, record)

    record["complete"] = True
    record["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    record["wall_s"] = round(sum(c["wall_s"] for c in record["cells"]), 6)
    record["all_cells_ok"] = not any_bad
    write_json(results_path, record)
    (attempt_dir / "timing-summary.md").write_text(summary_markdown(record))
    print(f"wrote {len(record['cells'])} timing cells to {results_path}", flush=True)
    return 0 if not any_bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
