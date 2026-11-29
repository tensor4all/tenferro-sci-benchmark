"""Evaluate arms only on the points of an input file that changed since an earlier run, and splice
the outputs: every other point keeps the earlier run's output for the bit-identical input.

    ai-run build --mem 6G --jobs 6 -- uv run --python 3.12 python -I scripts/eval_delta.py \\
        --run runs/<run> --sets R --arms arb106,boost-float128 \\
        --from runs/2026-11-28-eval-c --old-inputs inputs/data/v2-c6a6284 \\
        --old-inputs-manifest inputs/data/v1-d072559/manifest.json --manifest manifest-R-delta.json

A file `<arm>/<set>/<stem>` of what the arm lists is spliced when:

* its current input (`inputs/manifest.json`) differs from the one a source run (`--from`, every
  `manifest*.json` in it whose `eval_dir` is `eval`) evaluated, and that source lists it with exit
  0 and an `output_sha256` that the file on disk still has;
* the source ran the arm's current binary (`arms/<arm>/bin/<arm>`, same path and SHA-256);
* the input the source evaluated is in `--old-inputs` (`<dir>/<set>/<name>.bin`) with the SHA-256
  of the inputs manifest the source used (`--old-inputs-manifest`, matched by its SHA-256 to the
  source's `inputs_manifest_sha256`).

Then the points of the current file whose input words appear bit for bit in the old input (the
same index where unchanged, else the first equal point) take the old output (and status byte),
and only the others are evaluated, in one `eval` call on a file of those points
(`<run>/delta/<arm>/<set>/<stem>.bin`). The spliced output goes to `<run>/eval/<arm>/<set>/<stem>.out`
(the layout score.py reads). An arm's output depends only on its input point (the arm contract;
the known exception, GSL's uninitialized values on two overflow paths, is f64 only), which
`--verify PATTERN` checks: those files are also evaluated whole and compared bit for bit with the
splice. A file with no source output (skipped or failed there) is listed as unavailable with the
source's reason; `--skip PATTERN=REASON` leaves files out as run_eval.py does.

The manifest (`--manifest`, in the run directory) has run_eval.py's shape (`files` with `arm`,
`set`, `stem`, `exit`, `output_sha256`, `status_errors`), so link_reused.py and the scorer treat
the files as this run's, and per file the evidence: `delta` (source run and output SHA-256, old
input path and SHA-256, points reused and evaluated, the delta input's and output's SHA-256).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import meta  # noqa: E402
from run_eval import host, jobs_for  # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def keys(a: np.ndarray, words: int) -> list:
    a = a.view("<u8")
    return a.tolist() if words == 1 else list(zip(a[0::2].tolist(), a[1::2].tolist()))


def plan(new_in: Path, old_in: Path, words: int):
    """(reuse_new, reuse_old, evaluate) index arrays."""
    nk = keys(np.fromfile(new_in, dtype="<f8"), words)
    ok = keys(np.fromfile(old_in, dtype="<f8"), words)
    first = {}
    for i, k in enumerate(ok):
        first.setdefault(k, i)
    rn, ro, ev = [], [], []
    for i, k in enumerate(nk):
        j = i if i < len(ok) and ok[i] == k else first.get(k)
        if j is None:
            ev.append(i)
        else:
            rn.append(i)
            ro.append(j)
    return np.array(rn, dtype=np.int64), np.array(ro, dtype=np.int64), np.array(ev, dtype=np.int64), len(nk)


def run_eval_file(exe: Path, j: dict, src: Path, out: Path, timeout: float):
    cmd = [str(exe), "eval", "--function", j["function"], "--type", j["type"], "--input", str(src), "--output", str(out)]
    if j["order"] is not None:
        cmd += ["--order", str(j["order"])]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stderr[-2000:]
    except subprocess.TimeoutExpired:
        return "timeout", f"killed after {timeout} s"


def splice_one(job: dict, run: Path, timeout: float, verify: bool) -> dict:
    j, exe, src = job["job"], job["exe"], job["source"]
    words = 1 if j["type"] == "f64" else 2
    new_in = ROOT / "inputs" / "data" / j["set"] / f"{j['stem']}.bin"
    rn, ro, ev, count = plan(new_in, src["old_input"], words)
    res = {k: j[k] for k in ("arm", "set", "stem", "function", "type", "order")}
    old_out = np.fromfile(src["output"], dtype="<f8").reshape(-1, words)
    old_st_p = src["output"].with_name(src["output"].name + ".status")
    old_st = np.fromfile(old_st_p, dtype=np.uint8) if old_st_p.exists() else None
    out = run / "eval" / j["arm"] / j["set"] / f"{j['stem']}.out"
    out.parent.mkdir(parents=True, exist_ok=True)
    for old in (out, out.with_name(out.name + ".status")):
        if old.is_symlink():
            old.unlink()  # a link_reused.py link: never write through it into the source run
    full = np.full((count, words), np.nan)
    status = np.zeros(count, dtype=np.uint8)
    full[rn] = old_out[ro]
    if old_st is not None:
        status[rn] = old_st[ro]
    d = {"source_run": src["run"], "source_output_sha256": src["output_sha256"], "old_input": str(src["old_input"]),
         "old_input_sha256": src["old_input_sha256"], "points": count, "points_reused": int(len(rn)),
         "points_evaluated": int(len(ev))}
    code, err = 0, ""
    has_status = old_st is not None
    if len(ev):
        db = run / "delta" / j["arm"] / j["set"] / f"{j['stem']}.bin"
        db.parent.mkdir(parents=True, exist_ok=True)
        np.fromfile(new_in, dtype="<f8").reshape(-1, words)[ev].astype("<f8").tofile(db)
        do = db.with_suffix(".out")
        t0 = time.monotonic()
        code, err = run_eval_file(exe, j, db, do, timeout)
        d["delta_wall_s"] = round(time.monotonic() - t0, 2)
        d["delta_input_sha256"] = sha(db)
        if code == 0:
            d["delta_output_sha256"] = sha(do)
            full[ev] = np.fromfile(do, dtype="<f8").reshape(-1, words)
            dst = do.with_name(do.name + ".status")
            if dst.exists():
                status[ev] = np.fromfile(dst, dtype=np.uint8)
                has_status = True
    res["exit"] = code
    if err:
        res["stderr"] = err
    res["delta"] = d
    if code == 0:
        full.reshape(-1).astype("<f8").tofile(out)
        st_path = out.with_name(out.name + ".status")
        if has_status:
            status.tofile(st_path)
            res["status_errors"] = int((status != 0).sum())
        elif st_path.exists() or st_path.is_symlink():
            st_path.unlink()
        res["output_sha256"] = sha(out)
        if verify:
            vo = run / "delta" / j["arm"] / j["set"] / f"{j['stem']}.full.out"
            vcode, verr = run_eval_file(exe, j, new_in, vo, timeout)
            v = {"exit": vcode}
            if vcode == 0:
                a, b = np.fromfile(vo, dtype="<u8"), np.fromfile(out, dtype="<u8")
                v["identical"] = bool(a.size == b.size and np.array_equal(a, b))
                v["points_differing"] = int((a.reshape(-1, words) != b.reshape(-1, words)).any(axis=1).sum()) if a.size == b.size else None
                vs = vo.with_name(vo.name + ".status")
                if vs.exists() and has_status:
                    v["status_identical"] = bool(np.array_equal(np.fromfile(vs, dtype=np.uint8), status))
            res["verify_full"] = v
    else:
        out.unlink(missing_ok=True)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--arms", required=True)
    ap.add_argument("--sets", default="R")
    ap.add_argument("--from", dest="sources", action="append", required=True)
    ap.add_argument("--old-inputs", required=True)
    ap.add_argument("--old-inputs-manifest", action="append", default=[])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=7200.0)
    ap.add_argument("--include", action="append", default=[])
    ap.add_argument("--skip", action="append", default=[], metavar="PATTERN=REASON")
    ap.add_argument("--verify", action="append", default=[], metavar="PATTERN")
    args = ap.parse_args()
    if meta.git_state()["dirty"]:
        sys.exit("refusing to run on a checkout with uncommitted changes")
    if args.jobs > 6:
        sys.exit("at most 6 parallel arm processes on this host")
    run = Path(args.run)
    sets = args.sets.split(",")
    cur = {f["path"]: f["sha256"] for f in json.loads((ROOT / "inputs" / "manifest.json").read_text())["files"]}
    known = {meta.sha256_file(ROOT / "inputs" / "manifest.json"): cur}
    for p in args.old_inputs_manifest:
        known[meta.sha256_file(Path(p))] = {f["path"]: f["sha256"] for f in json.loads(Path(p).read_text())["files"]}

    # Source outputs by (arm, set, stem); the latest source given wins.
    avail, unavail = {}, {}
    for srun in map(Path, args.sources):
        for mp in sorted(srun.glob("manifest*.json")):
            m = json.loads(mp.read_text())
            if m.get("eval_dir", "eval") != "eval" or str(m.get("kind", "")).startswith("cost"):
                continue
            used = known.get(m["inputs_manifest_sha256"])
            if used is None:
                sys.exit(f"{mp}: its inputs manifest {m['inputs_manifest_sha256']} was not given")
            for f in m["files"]:
                k = (f["arm"], f["set"], f["stem"])
                a = m["arms"][f["arm"]]
                rec = {"run": str(srun), "manifest": mp.name, "binary": a["binary"], "binary_sha256": a["binary_sha256"],
                       "input_sha256": used.get(f"inputs/data/{f['set']}/{f['stem']}.bin")}
                if f["exit"] == 0 and "output_sha256" in f:
                    avail[k] = {**rec, "output_sha256": f["output_sha256"],
                                "output": srun / "eval" / f["arm"] / f["set"] / f"{f['stem']}.out"}
                    unavail.pop(k, None)
                else:
                    unavail[k] = {**rec, "reason": f"exit {f['exit']} in {srun}/{mp.name}"}
            for f in m.get("files_skipped", []):
                k = (f["arm"], f["set"], f["stem"])
                if k not in avail:
                    unavail[k] = {"run": str(srun), "reason": f"skipped in {srun}/{mp.name}: {f['reason']}"}

    arms_doc, jobs, unavailable, unchanged, skipped = {}, [], [], [], []
    skips = [tuple(x.split("=", 1)) if "=" in x else (x, "") for x in args.skip]
    for arm in args.arms.split(","):
        exe = ROOT / "arms" / arm / "bin" / arm
        info = json.loads((ROOT / "arms" / arm / "build-info.json").read_text())
        bsha = meta.sha256_file(exe)
        listed, js = jobs_for(arm, exe, sets, ROOT / "inputs" / "data")
        arms_doc[arm] = {"build_info": info, "binary": str(exe.relative_to(ROOT)), "binary_sha256": bsha, "list": listed}
        for j in js:
            key = f"{j['arm']}/{j['set']}/{j['stem']}"
            if args.include and not any(fnmatch.fnmatchcase(key, p) for p in args.include):
                continue
            hit = next((r for p, r in skips if fnmatch.fnmatchcase(key, p)), None)
            if hit is not None:
                skipped.append({**j, "reason": hit})
                continue
            k = (j["arm"], j["set"], j["stem"])
            inp = f"inputs/data/{j['set']}/{j['stem']}.bin"
            s = avail.get(k)
            if s is None:
                u = unavail.get(k, {"reason": "no source output"})
                unavailable.append({**j, "reason": u["reason"]})
                continue
            if s["input_sha256"] == cur.get(inp):
                unchanged.append(key)  # nothing to splice: link_reused.py links it
                continue
            if s["binary"] != f"arms/{arm}/bin/{arm}" or s["binary_sha256"] != bsha:
                sys.exit(f"{key}: the source ran another binary ({s['binary']} {s['binary_sha256'][:12]})")
            if sha(s["output"]) != s["output_sha256"]:
                sys.exit(f"{s['output']}: SHA-256 differs from its manifest")
            old_in = Path(args.old_inputs) / j["set"] / f"{j['stem']}.bin"
            if not old_in.exists() or sha(old_in) != s["input_sha256"]:
                sys.exit(f"{old_in}: missing or not the input {s['run']} evaluated")
            jobs.append({"job": j, "exe": exe, "verify": any(fnmatch.fnmatchcase(key, p) for p in args.verify),
                         "source": {**s, "old_input": old_in, "old_input_sha256": s["input_sha256"]}})
    jobs.sort(key=lambda x: (x["job"]["type"] != "df64", -(x["job"]["order"] or 0)))
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        results = list(ex.map(lambda jb: splice_one(jb, run, args.timeout, jb["verify"]), jobs))
    wall = time.monotonic() - t0
    for r, jb in zip(results, jobs):
        r["delta"]["source_output"] = str(jb["source"]["output"])
    failed = [r for r in results if r["exit"] != 0]
    doc = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "kind": "eval (accuracy only, no timing): delta evaluation of the changed points, spliced with an earlier run's outputs",
        "campaign": meta.git_state(),
        "measured_pin": meta.measured_pin(),
        "inputs_manifest_sha256": meta.sha256_file(ROOT / "inputs" / "manifest.json"),
        "oracle_manifest_sha256": meta.sha256_file(ROOT / "oracle" / "manifest.json"),
        "host": host(),
        "jobs": args.jobs,
        "sets": sets,
        "sources": args.sources,
        "old_inputs": args.old_inputs,
        "arms": arms_doc,
        "files": results,
        "files_failed": len(failed),
        "files_skipped": skipped,
        "files_unavailable": unavailable,
        "files_unchanged": unchanged,
        "eval_dir": "eval",
        "wall_s": round(wall, 1),
        "points_evaluated": sum(r["delta"]["points_evaluated"] for r in results),
        "points_reused": sum(r["delta"]["points_reused"] for r in results),
    }
    run.mkdir(parents=True, exist_ok=True)
    (run / args.manifest).write_text(json.dumps(doc, indent=1) + "\n")
    ver = [r for r in results if "verify_full" in r]
    print(f"{len(results)} files spliced ({doc['points_evaluated']} points evaluated, {doc['points_reused']} reused), "
          f"{len(failed)} failed, {len(unavailable)} unavailable, {len(skipped)} skipped, {len(unchanged)} unchanged; "
          f"wrote {run / args.manifest}")
    if ver:
        print(f"verify: {sum(1 for r in ver if r['verify_full'].get('identical'))} of {len(ver)} identical to a whole-file eval")
    for r in failed:
        print(f"FAILED {r['arm']} {r['set']} {r['stem']}: exit {r['exit']} {r.get('stderr', '')[:300]}")
    for u in unavailable:
        print(f"unavailable {u['arm']}/{u['set']}/{u['stem']}: {u['reason']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
