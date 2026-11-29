"""Run every arm's `eval` on the input sets and write the run manifest (no timing).

Usage (from the repository root, after the arms are built from a committed checkout):

    uv run --python 3.12 python -I scripts/run_eval.py \\
        --run data/results/<profile>/cpu/accuracy/<timestamp> --jobs 6
    uv run --python 3.12 python -I scripts/run_eval.py \\
        --run <scratch> --sample-points 65536 --allow-dirty      # cost estimate only

For each arm, `<arm> list` gives the (function, type) pairs; each is evaluated on every file of
each set (`data/instances/<set>/<stem>.bin`, all orders) into
`<run>/eval/<arm>/<set>/<stem>.out` (and `.out.status`), the layout `scripts/score.py` reads.
Up to `--jobs` single-threaded arm processes run at once. `--skip PATTERN=REASON` leaves out
files whose `<arm>/<set>/<stem>` matches (for example one whose evaluation is infeasible); they
are listed in the manifest with the reason, and the scorer reports them as not provided.
`--include PATTERN` (repeatable) runs only the files whose `<arm>/<set>/<stem>` matches one of the
patterns (the others are neither run nor listed); `--manifest NAME` names the manifest file in the
run directory (default `manifest.json`), so that a run directory can hold several invocations;
`--eval-dir NAME` the output directory (default `eval`); `--bin-dir ARM=DIR` runs an archived
build of ARM (`DIR/ARM` and `DIR/build-info.json`), for example the previous pin's `specials`.

`<run>/manifest.json` records the campaign commit, the measured pin, each arm's build-info,
binary SHA-256 and `list`, the SHA-256 of `data/instances/manifest.json` and `data/oracle/manifest.json`,
the host, and per file the arm's exit status, the SHA-256 of its output and the number of status
errors. With `--sample-points N` only the first N points of each R file are evaluated (B files
whole), and the CPU time is scaled to the full set as an estimate; such a run is not a result.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import layout, meta, runrecord  # noqa: E402
from benchlib.functions import FUNCS, ORDERS, stem  # noqa: E402

def suite_arms() -> str:
    """Every arm of the accuracy suite (benchmarks/cpu/accuracy.yaml), comma-separated."""
    import yaml

    return ",".join(a["name"] for a in yaml.safe_load((layout.BENCHMARKS / "cpu" / "accuracy.yaml").read_text())["arms"])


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


def jobs_for(arm: str, exe: Path, sets: list[str], inputs: Path) -> tuple[list[dict], list[dict]]:
    listed = [json.loads(l) for l in subprocess.run([str(exe), "list"], capture_output=True, text=True, check=True).stdout.splitlines()]
    jobs = []
    for e in listed:
        orders = ORDERS if FUNCS[e["function"]].has_order else (None,)
        for set_ in sets:
            for n in orders:
                st = stem(e["function"], n, e["type"])
                if (inputs / set_ / f"{st}.bin").exists():
                    jobs.append({"arm": arm, "set": set_, "stem": st, "function": e["function"], "type": e["type"], "order": n})
    return listed, jobs


def run_job(j: dict, exe: Path, inputs: Path, run: Path, sample: int | None, timeout: float, eval_dir: str = "eval") -> dict:
    src = inputs / j["set"] / f"{j['stem']}.bin"
    out = run / eval_dir / j["arm"] / j["set"] / f"{j['stem']}.out"
    out.parent.mkdir(parents=True, exist_ok=True)
    for old in (out, out.with_name(out.name + ".status")):
        if old.is_symlink():
            old.unlink()  # a link_reused.py link: never write through it into the source run
    if sample is not None and j["set"] == "R":
        words = 1 if j["type"] == "f64" else 2
        tmp = out.with_suffix(".sample.bin")
        tmp.write_bytes(src.read_bytes()[: sample * 8 * words])
        src = tmp
    cmd = [str(exe), "eval", "--function", j["function"], "--type", j["type"], "--input", str(src), "--output", str(out)]
    if j["order"] is not None:
        cmd += ["--order", str(j["order"])]
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        code, err = p.returncode, p.stderr[-2000:]
    except subprocess.TimeoutExpired:
        code, err = "timeout", f"killed after {timeout} s"
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    res = {**j, "exit": code}
    if err:
        res["stderr"] = err
    if code == 0 and out.exists():
        h = hashlib.sha256(out.read_bytes()).hexdigest()
        res["output_sha256"] = h
        st = out.with_name(out.name + ".status")
        if st.exists():
            res["status_errors"] = sum(1 for b in st.read_bytes() if b)
    else:
        out.unlink(missing_ok=True)
    # Children's CPU time is process-wide, so with several threads this is only a rough share;
    # the estimate uses the total below.
    res["_cpu_s"] = (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)
    if sample is not None and j["set"] == "R":
        src.unlink(missing_ok=True)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--arms", default=None, help="comma-separated arms (default: every arm of benchmarks/cpu/accuracy.yaml)")
    ap.add_argument("--sets", default="R,B")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=1800.0, help="seconds per file")
    ap.add_argument("--inputs", default=str(layout.INPUT_DATA))
    ap.add_argument("--sample-points", type=int, default=None)
    ap.add_argument("--allow-dirty", action="store_true", help="only with --sample-points")
    ap.add_argument("--skip", action="append", default=[], metavar="PATTERN=REASON",
                    help="leave out the files whose '<arm>/<set>/<stem>' matches the fnmatch PATTERN; "
                         "recorded in the manifest with the REASON (repeatable)")
    ap.add_argument("--include", action="append", default=[], metavar="PATTERN",
                    help="run only the files whose '<arm>/<set>/<stem>' matches one of these fnmatch patterns")
    ap.add_argument("--manifest", default="manifest.json", help="manifest file name in the run directory")
    ap.add_argument("--bin-dir", action="append", default=[], metavar="ARM=DIR",
                    help="take ARM's executable and build-info.json from DIR (an archived build) instead of the arm's own bin/")
    ap.add_argument("--eval-dir", default="eval", help="output directory name in the run directory")
    args = ap.parse_args()

    state = meta.git_state()
    if state["dirty"] and not (args.allow_dirty and args.sample_points):
        sys.exit("refusing to run on a checkout with uncommitted changes (the manifest names the commit)")
    if args.jobs > 6:
        sys.exit("at most 6 parallel arm processes (the campaign's job budget, AGENTS.md)")
    run, inputs = Path(args.run), Path(args.inputs)
    sets = args.sets.split(",")
    arms, all_jobs = {}, []
    bin_dirs = dict(x.split("=", 1) for x in args.bin_dir)
    for arm in (args.arms or suite_arms()).split(","):
        exe = layout.arm_exe(arm)
        info_path = layout.arm_build_info(arm)
        if arm in bin_dirs:
            exe = (layout.resolve_recorded(bin_dirs[arm]) / arm).resolve()
            info_path = exe.parent / "build-info.json"
        info = json.loads(info_path.read_text())
        if info["campaign"]["dirty"] and not args.allow_dirty:
            sys.exit(f"{arm}: built from a dirty checkout; rebuild from the committed tree")
        listed, jobs = jobs_for(arm, exe, sets, inputs)
        probe = exe.with_name(exe.name + "-panic-probe")
        arms[arm] = {"build_info": info, "binary": str(exe.relative_to(ROOT.resolve())), "binary_sha256": meta.sha256_file(exe),
                     "panic_probe_sha256": meta.sha256_file(probe) if probe.exists() else None, "list": listed}
        all_jobs += [(j, exe) for j in jobs]
    if args.include:
        all_jobs = [(j, exe) for j, exe in all_jobs
                    if any(fnmatch.fnmatchcase(f"{j['arm']}/{j['set']}/{j['stem']}", p) for p in args.include)]
    skips = [tuple(x.split("=", 1)) if "=" in x else (x, "") for x in args.skip]
    skipped = []
    kept = []
    for j, exe in all_jobs:
        key = f"{j['arm']}/{j['set']}/{j['stem']}"
        hit = next((r for p, r in skips if fnmatch.fnmatchcase(key, p)), None)
        if hit is None:
            kept.append((j, exe))
        else:
            skipped.append({**j, "reason": hit})
    all_jobs = kept
    # Longest first (the high orders and the Df64 files), so the pool ends together.
    all_jobs.sort(key=lambda je: (je[0]["set"] != "R", je[0]["type"] != "df64", -(je[0]["order"] or 0)))
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        results = list(ex.map(lambda je: run_job(je[0], je[1], inputs, run, args.sample_points, args.timeout, args.eval_dir), all_jobs))
    wall = time.monotonic() - t0
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_s = cpu.ru_utime + cpu.ru_stime
    for r in results:
        r.pop("_cpu_s", None)
    failed = [r for r in results if r["exit"] != 0]
    out_bytes = sum((run / args.eval_dir / r["arm"] / r["set"] / f"{r['stem']}.out").stat().st_size for r in results if r["exit"] == 0)
    doc = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "kind": "eval (accuracy only, no timing)" if args.sample_points is None else f"cost estimate, first {args.sample_points} points of each R file",
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "inputs_manifest_sha256": meta.sha256_file(layout.INPUTS_MANIFEST),
        "oracle_manifest_sha256": meta.sha256_file(layout.ORACLE_MANIFEST),
        "host": host(),
        "jobs": args.jobs,
        "sets": sets,
        "arms": arms,
        "files": results,
        "files_failed": len(failed),
        "files_skipped": skipped,
        "include": args.include,
        "bin_dirs": bin_dirs,
        "eval_dir": args.eval_dir,
        "output_bytes": out_bytes,
    }
    if args.sample_points is not None:
        doc["estimate"] = {"wall_s": wall, "cpu_s": cpu_s, "note": "R files scale by 2^20 / sample; B files are whole"}
    run.mkdir(parents=True, exist_ok=True)
    (run / args.manifest).write_text(json.dumps(doc, indent=1) + "\n")
    if args.sample_points is None:
        try:
            record = runrecord.base_record(run, kind="accuracy: eval (no timing)")
        except SystemExit:
            record = None  # a scratch run outside data/results: no run.yaml
        if record is not None:
            record.update({"manifests": "manifest*.json (one per invocation; every output's SHA-256)",
                           "raw": {"committed": False, "dirs": [args.eval_dir]},
                           "isolation": "not applicable: accuracy runs are not timed"})
            runrecord.write_run_yaml(run, record)
    print(f"{len(results)} files, {len(failed)} failed, {len(skipped)} skipped, {out_bytes / 1e9:.2f} GB; wrote {run / args.manifest}")
    for r in failed:
        print(f"FAILED {r['arm']} {r['set']} {r['stem']}: exit {r['exit']} {r.get('stderr', '')[:300]}")
    if args.sample_points is not None:
        print(f"sample: wall {wall:.1f} s, children CPU {cpu_s:.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
