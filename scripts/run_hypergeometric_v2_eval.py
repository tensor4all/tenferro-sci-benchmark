"""Run the protocol-v2 hypergeometric arms on the versioned R, B and W inputs.

B files are evaluated in 32-row chunks; a chunk that exits or times out is halved until the failing
point is isolated, and that point is stored as NaN with status 1. With `--chunk-rows N` (the full
run) R and W files are evaluated the same way in N-row chunks with `--timeout` each; a failing chunk
is retried in 32-row pieces with `--point-timeout`. Without it an R or W file is one call, and a
failure fails the file (the mid-size runs).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import platform
import re
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import yaml  # noqa: E402

from benchlib import meta  # noqa: E402
from benchlib.functions import HYPERGEOMETRIC_FUNCS  # noqa: E402

DATA = ROOT / "data" / "hypergeometric-v2"
ARMS_FILE = ROOT / "benchmarks" / "hypergeometric-v2" / "arms.yaml"


def sha(path: Path) -> str:
    return meta.sha256_file(path)


def host() -> dict:
    cpu = ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {"platform": platform.platform(), "cpu": cpu, "nproc": os.cpu_count()}


PIECE_ROWS = 32


# The harness's summary of the points that panicked (src/harness); the timing plan reads it from
# the file's `stderr` to leave those points out (`flags_are_panics`).
PANICKED = re.compile(r"^eval: (\d+) input\(s\) panicked in the library", re.M)


def eval_boundary_file(job: dict, exe: Path, src: Path, out: Path, tags_path: Path | None,
                       point_timeout: float, first_rows: int = PIECE_ROWS,
                       first_timeout: float | None = None) -> tuple[bytes, bytes, list[dict], float]:
    raw = src.read_bytes()
    input_words = job["arity"] * (1 if job["type"] == "f64" else 2)
    input_width = input_words * 8
    output_width = (1 if job["type"] == "f64" else 2) * 8
    if len(raw) % input_width:
        raise ValueError(f"{src}: input size is not divisible by {input_width}")
    count = len(raw) // input_width
    tags = json.loads(tags_path.read_text()) if tags_path and tags_path.exists() else None
    outputs = bytearray(count * output_width)
    statuses = bytearray(count)
    failures: list[dict] = []
    elapsed = 0.0
    sequence = 0
    panicked = 0
    notes: list[str] = []  # the stderr of the pieces that completed, in order
    nan_word = struct.pack("<d", math.nan)

    with tempfile.TemporaryDirectory(prefix=f".{out.name}.", dir=out.parent) as temp_name:
        temp = Path(temp_name)

        def eval_range(start: int, end: int, timeout: float) -> None:
            nonlocal elapsed, sequence, panicked
            seq = sequence
            sequence += 1
            in_path = temp / f"input-{seq}.bin"
            out_path = temp / f"output-{seq}.bin"
            in_path.write_bytes(raw[start * input_width : end * input_width])
            cmd = [str(exe), "eval", "--function", job["function"], "--type", job["type"],
                   "--input", str(in_path), "--output", str(out_path)]
            t0 = time.monotonic()
            try:
                process = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
                elapsed += time.monotonic() - t0
                sidecar = out_path.with_name(out_path.name + ".status")
                expected_bytes = (end - start) * output_width
                status = sidecar.read_bytes() if sidecar.exists() else bytes(end - start)
                if (process.returncode == 0 and out_path.exists() and out_path.stat().st_size == expected_bytes
                        and len(status) == end - start):
                    outputs[start * output_width : end * output_width] = out_path.read_bytes()
                    statuses[start:end] = status
                    if process.stderr.strip():
                        m = PANICKED.search(process.stderr)
                        panicked += int(m.group(1)) if m else 0
                        notes.append(f"rows {start}..{end}: {process.stderr.strip()}")
                    for path in (in_path, out_path, sidecar):
                        path.unlink(missing_ok=True)
                    return
                error = {"kind": "exit", "exit": process.returncode, "stderr": process.stderr[-1000:]}
            except subprocess.TimeoutExpired:
                elapsed += time.monotonic() - t0
                error = {"kind": "timeout", "timeout_s": timeout}
            in_path.unlink(missing_ok=True)
            out_path.unlink(missing_ok=True)

            if end - start > PIECE_ROWS:
                for piece in range(start, end, PIECE_ROWS):
                    eval_range(piece, min(piece + PIECE_ROWS, end), point_timeout)
                return
            if end - start > 1:
                middle = start + (end - start) // 2
                eval_range(start, middle, point_timeout)
                eval_range(middle, end, point_timeout)
                return

            outputs[start * output_width : (start + 1) * output_width] = nan_word * (1 if job["type"] == "f64" else 2)
            statuses[start] = 1
            failure = {"input_index": start, **error}
            if tags is not None and start < len(tags):
                failure["tag"] = tags[start]
            failures.append(failure)

        for start in range(0, count, first_rows):
            eval_range(start, min(start + first_rows, count), first_timeout or point_timeout)

    out.write_bytes(outputs)
    stderr = "\n".join(notes)
    if panicked:
        # The same first line as an evaluation of the whole file, with the sum over the pieces.
        stderr = (f"eval: {panicked} input(s) panicked in the library, written as NaN with status 1 "
                  f"(the sum over the pieces below)\n{stderr}")
    return bytes(outputs), bytes(statuses), failures, elapsed, stderr


def run_job(job: dict, exe: Path, inputs_dir: Path, out_dir: Path, timeout: float, point_timeout: float,
            chunk_rows: int = 0) -> dict:
    src = inputs_dir / job["path"]
    out = out_dir / job["arm"] / job["set"] / Path(job["path"]).name
    out = out.with_suffix(".out")
    out.parent.mkdir(parents=True, exist_ok=True)
    if job["set"] == "B" or chunk_rows:
        first_rows, first_timeout = (PIECE_ROWS, point_timeout) if job["set"] == "B" else (chunk_rows, timeout)
        t0 = time.monotonic()
        try:
            _, status, point_failures, wall_s, stderr = eval_boundary_file(
                job, exe, src, out, inputs_dir / job["tags_path"] if job.get("tags_path") else None, point_timeout,
                first_rows, first_timeout,
            )
            result = {k: v for k, v in job.items() if k != "path"}
            status_path = out.with_name(out.name + ".status")
            status_path.write_bytes(status)
            result.update({"path": job["path"], "exit": 0, "wall_s": wall_s,
                           "output_sha256": sha(out), "point_failures": point_failures})
            result["status_errors"] = int(sum(status_path.read_bytes()))
            if stderr:
                result["stderr"] = stderr if len(stderr) <= 3000 else stderr[:1500] + "\n...\n" + stderr[-1500:]
            return result
        except Exception as error:
            return {k: v for k, v in job.items() if k != "path"} | {
                "path": job["path"], "exit": "error", "wall_s": time.monotonic() - t0,
                "stderr": f"{type(error).__name__}: {error}"[-3000:],
            }
    cmd = [str(exe), "eval", "--function", job["function"], "--type", job["type"], "--input", str(src), "--output", str(out)]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        code = p.returncode
        stderr = p.stderr[-3000:]
    except subprocess.TimeoutExpired:
        code, stderr = "timeout", f"killed after {timeout} seconds"
    result = {k: v for k, v in job.items() if k != "path"}
    result.update({"path": job["path"], "exit": code, "wall_s": time.monotonic() - t0})
    if stderr:
        result["stderr"] = stderr
    if code == 0 and out.exists():
        result["output_sha256"] = sha(out)
        status = out.with_name(out.name + ".status")
        if status.exists():
            result["status_errors"] = int(sum(status.read_bytes()))
    else:
        out.unlink(missing_ok=True)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True, help="new, unique run directory")
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--arms", default=None, help="comma-separated arm names; default is arms.yaml")
    ap.add_argument("--sets", default="R,B")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=1800.0)
    ap.add_argument("--point-timeout", type=float, default=10.0, help="per 32-row piece while recovering a file")
    ap.add_argument("--chunk-rows", type=int, default=0, help="evaluate R and W files in chunks of this many rows (0: whole files)")
    args = ap.parse_args()
    if not 1 <= args.jobs <= 6:
        raise SystemExit("--jobs must be between 1 and 6")
    if args.timeout <= 0 or args.point_timeout <= 0:
        raise SystemExit("timeouts must be positive")
    if args.chunk_rows < 0:
        raise SystemExit("--chunk-rows must not be negative")
    state = meta.git_state()
    if state["dirty"]:
        raise SystemExit("refusing to evaluate from a dirty campaign checkout")
    run = args.run.resolve()
    if run.exists() and any(run.iterdir()):
        raise SystemExit(f"refusing to overwrite a non-empty run directory: {run}")
    data = args.data.resolve()
    im_path = data / "instances-manifest.json"
    om_path = data / "oracle-manifest.json"
    im, om = json.loads(im_path.read_text()), json.loads(om_path.read_text())
    if im.get("protocol_version") != 2 or im.get("kind") != "protocol":
        raise SystemExit("the inputs manifest is not a clean protocol-v2 instance set")
    if om.get("protocol_version") != 2 or om.get("kind") != "protocol":
        raise SystemExit("the Arb manifest is not a protocol-v2 oracle")
    if om.get("unresolved") != sum(int(rec.get("unresolved", 0)) for rec in om.get("files", [])):
        raise SystemExit("the Arb manifest's unresolved count does not match its file records")
    if om.get("inputs_manifest_sha256") != sha(im_path):
        raise SystemExit("the Arb oracle was generated from a different inputs manifest")
    for rec in im["files"]:
        p = data / "instances" / rec["path"]
        if sha(p) != rec["sha256"]:
            raise SystemExit(f"input checksum mismatch: {p}")
        if rec.get("tags_path"):
            tag_path = data / "instances" / rec["tags_path"]
            if sha(tag_path) != rec["tags_sha256"]:
                raise SystemExit(f"input tag checksum mismatch: {tag_path}")
    for rec in om["files"]:
        p = ROOT / rec["path"]
        if sha(p) != rec["output_sha256"]:
            raise SystemExit(f"oracle checksum mismatch: {p}")
    with ARMS_FILE.open() as f:
        config = yaml.safe_load(f)
    by_name = {a["name"]: a for a in config["arms"]}
    selected = args.arms.split(",") if args.arms else [a["name"] for a in config["arms"]]
    if len(set(selected)) != len(selected) or set(selected) - set(by_name):
        raise SystemExit(f"unknown or duplicate arm selection: {selected}")
    sets = args.sets.split(",")
    if not set(sets) <= {"R", "B", "W"}:
        raise SystemExit("only R, B and W are defined for protocol v2")

    arms, jobs = {}, []
    for name in selected:
        arm = by_name[name]
        exe = (ROOT / arm["executable"]).resolve()
        info_path = (ROOT / arm["build_info"]).resolve()
        if not exe.is_file() or not info_path.is_file():
            raise SystemExit(f"{name}: build the arm first")
        info = json.loads(info_path.read_text())
        if info.get("campaign", {}).get("dirty") or info.get("campaign", {}).get("commit") != state["commit"]:
            raise SystemExit(f"{name}: build-info does not name this clean campaign commit")
        listed = [json.loads(line) for line in subprocess.run([str(exe), "list"], check=True, capture_output=True, text=True).stdout.splitlines() if line.strip()]
        actual = {(e["function"], e["type"]): int(e.get("arity", 1)) for e in listed if e["function"] in HYPERGEOMETRIC_FUNCS}
        declared = {(fn, typ): HYPERGEOMETRIC_FUNCS[fn].arity for fn, types in arm["functions"].items() for typ in types}
        if actual != declared:
            raise SystemExit(f"{name}: arms.yaml entries {declared} differ from binary list {actual}")
        arms[name] = {"executable": str(exe.relative_to(ROOT)), "build_info_path": str(info_path.relative_to(ROOT)),
                      "build_info_sha256": sha(info_path), "binary_sha256": sha(exe), "build_info": info, "list": listed}
        for inp in im["files"]:
            if inp["set"] in sets and inp["type"] in arm["functions"].get(inp["function"], []):
                jobs.append({"arm": name, **inp})

    out_dir = run / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda j: run_job(j, (ROOT / by_name[j["arm"]]["executable"]).resolve(),
                                                  data / "instances", out_dir, args.timeout, args.point_timeout,
                                                  args.chunk_rows), jobs))
    wall_s = time.monotonic() - t0
    failed = [x for x in results if x["exit"] != 0]
    point_failures = sum(len(x.get("point_failures", [])) for x in results)
    run.mkdir(parents=True, exist_ok=True)
    doc = {
        "protocol_version": 2,
        "kind": "accuracy",
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "inputs_manifest_sha256": sha(im_path),
        "oracle_manifest_sha256": sha(om_path),
        "arms_manifest": str(ARMS_FILE.relative_to(ROOT)),
        "arms_manifest_sha256": sha(ARMS_FILE),
        "arms": arms,
        "sets": sets,
        "jobs": args.jobs,
        "point_timeout_seconds": args.point_timeout,
        "chunk_rows": args.chunk_rows or None,
        "timeout_seconds": args.timeout,
        "wall_s": wall_s,
        "host": host(),
        "files": results,
        "files_failed": len(failed),
    }
    (run / "run-manifest.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(f"{len(results)} files, {len(failed)} failed, {point_failures} isolated B-point failures; wrote {run / 'run-manifest.json'}")
    for result in failed:
        print(f"FAILED {result['arm']} {result['function']} {result['region']} {result['type']}: {result.get('stderr', '')[:300]}")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
