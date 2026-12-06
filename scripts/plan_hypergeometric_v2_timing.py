"""Plan the protocol-v2 throughput cells and pin their input/output provenance."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from benchlib import meta  # noqa: E402
from benchlib.functions import HYPERGEOMETRIC_FUNCS  # noqa: E402

DATA = ROOT / "data" / "hypergeometric-v2"
ARMS_FILE = ROOT / "benchmarks" / "hypergeometric-v2" / "arms.yaml"
SETTINGS = {"mode": "throughput", "prime_ms": 500, "reps": 5, "min_rep_ms": 200}


def sha(path: Path) -> str:
    return meta.sha256_file(path)


def domain_allows(domain: str, words: np.ndarray, typ: str, arity: int) -> bool:
    if domain == "all":
        return True
    x = float(words[arity - 1]) if typ == "f64" else float(words[2 * arity - 2] + words[2 * arity - 1])
    if domain == "x_lt_1":
        return x < 1.0
    if domain == "abs_x_lt_1":
        return abs(x) < 1.0
    if domain == "x_gt_0":
        return x > 0.0
    raise ValueError(f"unknown declared domain: {domain}")


PANICKED = re.compile(r"^eval: (\d+) input\(s\) panicked in the library", re.M)


def flags_are_panics(rec: dict) -> bool:
    """Whether every flagged point of an accuracy evaluation is a panic. The Rust arms are built
    with `panic = "abort"` (src/harness/src/lib.rs): the timed loop cannot pass such a point, so it
    is left out of the arm's timing and counted. Other flags (errno, a library status, a caught
    exception) do not stop the call, and those points are timed."""
    flagged = int(rec.get("status_errors") or 0)
    m = PANICKED.search(rec.get("stderr", ""))
    panicked = int(m.group(1)) if m else 0
    if panicked and panicked != flagged:
        raise SystemExit(f"{rec['arm']}/{rec['function']}/{rec['region']}/{rec['type']}: "
                         f"{panicked} panics among {flagged} flagged points cannot be told apart")
    return panicked > 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--eval-run", type=Path, required=True, help="completed protocol-v2 accuracy run")
    ap.add_argument("--run", type=Path, required=True, help="new, unique timing result directory")
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--reps", type=int, default=SETTINGS["reps"], help="timed repetitions per cell (the full run: 15)")
    args = ap.parse_args()
    if args.reps < 1:
        raise SystemExit("--reps must be positive")
    settings = {**SETTINGS, "reps": args.reps}
    state = meta.git_state()
    if state["dirty"]:
        raise SystemExit("refusing to plan timing from a dirty campaign checkout")
    run = args.run.resolve()
    if run.exists() and any(run.iterdir()):
        raise SystemExit(f"refusing to overwrite a non-empty timing directory: {run}")
    eval_run = args.eval_run.resolve()
    run_manifest_path = eval_run / "run-manifest.json"
    run_manifest = json.loads(run_manifest_path.read_text())
    if run_manifest.get("protocol_version") != 2 or run_manifest.get("kind") != "accuracy":
        raise SystemExit("expected a protocol-v2 accuracy run")
    if run_manifest.get("campaign", {}).get("dirty") or run_manifest.get("campaign", {}).get("commit") != state["commit"]:
        raise SystemExit("accuracy run and current timing campaign must name the same clean commit")
    if "R" not in run_manifest.get("sets", []) or run_manifest.get("files_failed"):
        raise SystemExit("the accuracy run must contain successful R evaluations")

    data = args.data.resolve()
    im_path = data / "instances-manifest.json"
    tm_path = data / "timing-arrays-manifest.json"
    im, tm = json.loads(im_path.read_text()), json.loads(tm_path.read_text())
    if im.get("protocol_version") != 2 or im.get("kind") != "protocol":
        raise SystemExit("expected clean protocol-v2 input data")
    if tm.get("protocol_version") != 2 or tm.get("kind") != "protocol":
        raise SystemExit("expected clean protocol-v2 timing arrays")
    if im.get("campaign", {}).get("dirty") or im.get("campaign", {}).get("commit") != state["commit"]:
        raise SystemExit("inputs do not name this clean campaign commit")
    if run_manifest.get("inputs_manifest_sha256") != sha(im_path) or tm.get("inputs_manifest_sha256") != sha(im_path):
        raise SystemExit("the accuracy run or timing arrays use a different R input manifest")
    if tm.get("campaign", {}).get("dirty") or tm.get("campaign", {}).get("commit") != state["commit"]:
        raise SystemExit("timing arrays name a different campaign commit")
    if run_manifest.get("arms_manifest_sha256") != sha(ARMS_FILE):
        raise SystemExit("the accuracy run uses a different arms.yaml")

    with ARMS_FILE.open() as f:
        config = yaml.safe_load(f)
    arm_config = {a["name"]: a for a in config["arms"]}
    selected_arms = list(run_manifest["arms"])
    if set(selected_arms) - set(arm_config):
        raise SystemExit("accuracy run contains an arm missing from arms.yaml")
    input_records = {(r["set"], r["function"], r["region"], r["type"]): r for r in im["files"]}
    eval_records = {(r["arm"], r["set"], r["function"], r["region"], r["type"]): r for r in run_manifest["files"]}
    input_rows: dict[tuple[str, str, str], np.ndarray] = {}
    for (set_name, fn, region, typ), rec in input_records.items():
        if set_name != "R":
            continue
        path = data / "instances" / rec["path"]
        if sha(path) != rec["sha256"]:
            raise SystemExit(f"input checksum mismatch: {path}")
        width = rec["arity"] if typ == "f64" else 2 * rec["arity"]
        input_rows[(fn, region, typ)] = np.fromfile(path, dtype="<f8").reshape((-1, width))

    eval_rows: dict[tuple[str, str, str, str], tuple[np.ndarray, np.ndarray, dict, Path]] = {}
    for arm in selected_arms:
        info = run_manifest["arms"][arm]
        binary = (ROOT / info["executable"]).resolve()
        build_info = (ROOT / info["build_info_path"]).resolve()
        if sha(binary) != info["binary_sha256"] or sha(build_info) != info["build_info_sha256"]:
            raise SystemExit(f"{arm}: binary or build-info changed since accuracy run")
        bi = info["build_info"]
        if bi.get("campaign", {}).get("dirty") or bi.get("campaign", {}).get("commit") != state["commit"]:
            raise SystemExit(f"{arm}: build was not made from this clean campaign commit")
        for fn, types in arm_config[arm]["functions"].items():
            for typ in types:
                for region in HYPERGEOMETRIC_FUNCS[fn].regions:
                    rec = eval_records.get((arm, "R", fn, region, typ))
                    if rec is None or rec.get("exit") != 0:
                        raise SystemExit(f"{arm}/{fn}/{region}/{typ}: missing successful R eval output")
                    output_path = eval_run / "eval" / arm / "R" / f"{fn}.{region}.{typ}.out"
                    if sha(output_path) != rec["output_sha256"]:
                        raise SystemExit(f"eval output checksum mismatch: {output_path}")
                    out_width = 1 if typ == "f64" else 2
                    output = np.fromfile(output_path, dtype="<f8").reshape((-1, out_width))
                    sidecar = output_path.with_name(output_path.name + ".status")
                    status = np.fromfile(sidecar, dtype=np.uint8) if sidecar.exists() else np.zeros(len(output), dtype=np.uint8)
                    if len(status) != len(output):
                        raise SystemExit(f"{arm}/{fn}/{region}/{typ}: bad status sidecar size")
                    eval_rows[(arm, fn, region, typ)] = (output, status, rec, output_path)

    array_records = {(r["function"], r["type"], r["array"]): r for r in tm["files"]}
    run.mkdir(parents=True, exist_ok=True)
    (run / "arrays").mkdir(exist_ok=True)
    cells, not_timed = [], []
    for arm in selected_arms:
        arm_def = arm_config[arm]
        for fn, types in arm_def["functions"].items():
            arity = HYPERGEOMETRIC_FUNCS[fn].arity
            domain = arm_def["domains"].get(fn, "all")
            for typ in types:
                for array_name in (*HYPERGEOMETRIC_FUNCS[fn].regions, "mixed"):
                    arr_rec = array_records[(fn, typ, array_name)]
                    array_path = data / "timing-arrays" / arr_rec["path"]
                    if sha(array_path) != arr_rec["sha256"]:
                        raise SystemExit(f"timing array checksum mismatch: {array_path}")
                    words = np.fromfile(array_path, dtype="<f8")
                    word_width = arity if typ == "f64" else 2 * arity
                    rows = words.reshape((-1, word_width))
                    refs = arr_rec["refs"]
                    if len(refs) != len(rows):
                        raise SystemExit(f"{array_path}: refs do not align with input rows")
                    kept_rows, kept_outputs, kept_refs = [], [], []
                    dropped_domain = dropped_status = dropped_panic = 0  # dropped_status: kept, flagged points
                    for row, ref in zip(rows, refs):
                        region, index = ref["region"], int(ref["index"])
                        source_rows = input_rows.get((fn, region, typ))
                        if source_rows is None or index < 0 or index >= len(source_rows):
                            raise SystemExit(f"{array_path}: invalid R source reference {region}/{index}")
                        if not np.array_equal(row, source_rows[index]):
                            raise SystemExit(f"{array_path}: row does not match R source reference {region}/{index}")
                        if not domain_allows(domain, row, typ, arity):
                            dropped_domain += 1
                            continue
                        output, status, eval_rec, output_path = eval_rows[(arm, fn, region, typ)]
                        if index >= len(output):
                            raise SystemExit(f"{arm}/{fn}/{region}/{typ}: R index {index} is out of range")
                        # Every arm is timed on the same in-domain points: a point whose
                        # library error flag is set is still computed and timed, and the
                        # runner checks the flag count against the accuracy evaluation. Only a
                        # point that panics (the timed binary aborts) is left out and counted.
                        if status[index] != 0:
                            if flags_are_panics(eval_rec):
                                dropped_panic += 1
                                continue
                            dropped_status += 1
                        kept_rows.append(row)
                        kept_outputs.append(output[index])
                        kept_refs.append(ref)
                    cell_key = f"{arm}.{fn}.{typ}.{array_name}.throughput"
                    if not kept_rows:
                        reason = "outside declared domain" if dropped_domain else "every point panics in the library"
                        not_timed.append({"id": cell_key, "arm": arm, "function": fn, "type": typ,
                                          "array": array_name, "reason": reason,
                                          "domain_excluded": dropped_domain, "panic_excluded": dropped_panic})
                        continue
                    arm_array_dir = run / "arrays" / arm
                    arm_array_dir.mkdir(parents=True, exist_ok=True)
                    filename = f"{fn}.{array_name}.{typ}.bin"
                    cell_input_path = arm_array_dir / filename
                    input_bytes = np.asarray(kept_rows, dtype="<f8").reshape(-1).tobytes()
                    output_bytes = np.asarray(kept_outputs, dtype="<f8").reshape(-1).tobytes()
                    cell_input_path.write_bytes(input_bytes)
                    refs_rel = Path("arrays") / arm / f"{fn}.{array_name}.{typ}.refs.json"
                    refs_path = run / refs_rel
                    refs_path.write_text(json.dumps(kept_refs, separators=(",", ":")) + "\n")
                    cell = {
                        "id": cell_key,
                        "arm": arm,
                        "function": fn,
                        "type": typ,
                        "arity": arity,
                        "array": array_name,
                        "domain": domain,
                        "mode": "throughput",
                        "points": len(kept_rows),
                        "input_path": str(cell_input_path.relative_to(run)),
                        "input_sha256": hashlib.sha256(input_bytes).hexdigest(),
                        "refs_path": str(refs_rel),
                        "refs_sha256": sha(refs_path),
                        "source_refs": kept_refs,
                        "source_array": str(Path("timing-arrays") / arr_rec["path"]),
                        "source_array_sha256": arr_rec["sha256"],
                        "excluded_domain": dropped_domain,
                        "expected_status_errors": dropped_status,
                        "excluded_panics": dropped_panic,
                        "expected_output_sha256": hashlib.sha256(output_bytes).hexdigest(),
                        "settings": settings,
                        "binary_path": run_manifest["arms"][arm]["executable"],
                        "binary_sha256": run_manifest["arms"][arm]["binary_sha256"],
                        "eval_outputs": sorted({
                            f"R/{fn}.{ref['region']}.{typ}.out": eval_rows[(arm, fn, ref["region"], typ)][2]["output_sha256"]
                            for ref in kept_refs
                        }.items()),
                    }
                    cells.append(cell)

    plan = {
        "protocol_version": 2,
        "kind": "timing-plan",
        "campaign": state,
        "created_from_accuracy_run": str(eval_run.relative_to(ROOT)) if eval_run.is_relative_to(ROOT) else str(eval_run),
        "data": str(data.relative_to(ROOT)) if data.is_relative_to(ROOT) else str(data),
        "run_manifest_sha256": sha(run_manifest_path),
        "inputs_manifest_sha256": sha(im_path),
        "timing_arrays_manifest_sha256": sha(tm_path),
        "arms_manifest": str(ARMS_FILE.relative_to(ROOT)),
        "arms_manifest_sha256": sha(ARMS_FILE),
        "settings": settings,
        "affinity_cpu_required": 1,
        "cells": cells,
        "not_timed": not_timed,
    }
    plan_path = run / "timing-plan.json"
    plan_path.write_text(json.dumps(plan, indent=1) + "\n")
    est_s = len(cells) * (settings["prime_ms"] + settings["reps"] * settings["min_rep_ms"]) / 1000
    print(f"{len(cells)} timing cells, {len(not_timed)} not timed, about {est_s / 60:.1f} min; wrote {plan_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
