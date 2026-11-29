"""Reuse earlier runs' `eval` outputs in a new run directory, as symbolic links, where they still
describe the current inputs and binaries, and record every reuse with its evidence.

    uv run --python 3.12 python -I scripts/link_reused.py --run data/results/<profile>/cpu/accuracy/<new timestamp> \\
        --from data/results/zen3plus-cpu/cpu/accuracy/20261128_082324 --from data/results/zen3plus-cpu/cpu/accuracy/20261128_092902 --from data/results/zen3plus-cpu/cpu/accuracy/20261128_220204 \\
        --old-inputs-manifest data/instances/v1-d072559/manifest.json

An output `<from>/eval/<arm>/<set>/<stem>.out` of a source run is linked into
`<run>/eval/<arm>/<set>/` when all of these hold:

* the new run did not evaluate that file itself (its `manifest*.json` files list what it ran);
* the source run's manifest lists the file with exit 0 and an `output_sha256`, and the file on
  disk still has that SHA-256 (its `.status` sidecar is linked with it);
* the source ran the arm's own binary (`arms/<arm>/bin/<arm>`, not an archived build), and that
  binary still has the SHA-256 the source run recorded;
* the input file has the same SHA-256 now (`data/instances/manifest.json`) as in the inputs manifest the
  source run used (`--old-inputs-manifest`, checked against the run's `inputs_manifest_sha256`,
  or the current inputs manifest when the run recorded that one).

Every `manifest*.json` of a source run whose `eval_dir` is `eval` is read (run_eval.py's and
eval_delta.py's invocations); a file found in several sources is linked from the first.
Files the source run skipped or failed are listed as unavailable with the source's reason.
Writes `<run>/reused.json` (every link: arm, set, stem, source run, output and input SHA-256,
status count) and prints a summary per arm.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import layout, meta  # noqa: E402


def own_files(run: Path) -> set[tuple[str, str, str]]:
    out = set()
    for m in run.glob("manifest*.json"):
        for f in json.loads(m.read_text())["files"]:
            out.add((f["arm"], f["set"], f["stem"]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--from", dest="sources", action="append", required=True)
    ap.add_argument("--sets", default=None, help="comma-separated sets to link (default: all)")
    ap.add_argument("--old-inputs-manifest", action="append", default=[],
                    help="an inputs manifest a source run used (matched by SHA-256)")
    args = ap.parse_args()
    run = Path(args.run)
    own = own_files(run)
    sets = None if args.sets is None else set(args.sets.split(","))
    cur_inputs = json.loads((layout.INPUTS_MANIFEST).read_text())
    cur_sha = {layout.recorded_key(f["path"]): f["sha256"] for f in cur_inputs["files"]}
    known = {meta.sha256_file(layout.INPUTS_MANIFEST): cur_sha}
    for p in args.old_inputs_manifest:
        known[meta.sha256_file(Path(p))] = {layout.recorded_key(f["path"]): f["sha256"] for f in json.loads(Path(p).read_text())["files"]}

    links, unavailable, refused = [], [], Counter()
    done: set = set()
    manifests = []
    for src in map(Path, args.sources):
        for mp in sorted(src.glob("manifest*.json")):
            m = json.loads(mp.read_text())
            if m.get("eval_dir", "eval") == "eval" and not str(m.get("kind", "")).startswith("cost"):
                manifests.append((src, mp, m))
    for src, mp, m in manifests:
        old_sha = known.get(m["inputs_manifest_sha256"])
        if old_sha is None:
            sys.exit(f"{mp}: its inputs manifest {m['inputs_manifest_sha256']} was not given")
        bin_ok = {}
        for arm, a in m["arms"].items():
            exe = layout.resolve_recorded(a["binary"])
            bin_ok[arm] = (exe == layout.arm_exe(arm) and exe.exists()
                           and meta.sha256_file(exe) == a["binary_sha256"])
        for f in m["files"]:
            key = (f["arm"], f["set"], f["stem"])
            if key in own or key in done or (sets is not None and f["set"] not in sets):
                continue
            inp = layout.input_key(f["set"], f["stem"])
            if not bin_ok[f["arm"]]:
                refused["binary changed"] += 1
                continue
            if old_sha.get(inp) is None or old_sha.get(inp) != cur_sha.get(inp):
                refused["input changed"] += 1
                continue
            if f["exit"] != 0 or "output_sha256" not in f:
                unavailable.append({**{k: f[k] for k in ("arm", "set", "stem")}, "source": str(src), "reason": f"exit {f['exit']}"})
                continue
            out = src / "eval" / f["arm"] / f["set"] / f"{f['stem']}.out"
            if meta.sha256_file(out) != f["output_sha256"]:
                sys.exit(f"{out}: SHA-256 differs from {src}/manifest.json")
            dst = run / "eval" / f["arm"] / f["set"] / out.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            for a, b in ((out, dst), (out.with_name(out.name + ".status"), dst.with_name(dst.name + ".status"))):
                if a.exists():
                    if b.is_symlink() or b.exists():
                        b.unlink()
                    b.symlink_to(os.path.relpath(a.resolve(), b.parent.resolve()))
            done.add(key)
            links.append({**{k: f[k] for k in ("arm", "set", "stem", "function", "type", "order")},
                          "source": str(src), "manifest": mp.name, "output_sha256": f["output_sha256"],
                          "input_sha256": cur_sha[inp], "status_errors": f.get("status_errors")})
        for f in m.get("files_skipped", []):
            key = (f["arm"], f["set"], f["stem"])
            inp = layout.input_key(f["set"], f["stem"])
            if key not in own and key not in done and old_sha.get(inp) == cur_sha.get(inp) and (sets is None or f["set"] in sets):
                unavailable.append({**{k: f[k] for k in ("arm", "set", "stem")}, "source": str(src), "reason": f"skipped: {f['reason']}"})
    seen: set = set()
    unavailable = [u for u in unavailable if (u["arm"], u["set"], u["stem"]) not in done | own
                   and not ((u["arm"], u["set"], u["stem"]) in seen or seen.add((u["arm"], u["set"], u["stem"])))]
    doc = {
        "campaign": meta.git_state(),
        "sources": args.sources,
        "inputs_manifest_sha256": meta.sha256_file(layout.INPUTS_MANIFEST),
        "rule": "linked when the binary, the input file and the output file have the SHA-256 the source run recorded",
        "linked": links,
        "unavailable": unavailable,
        "not_linked": dict(refused),
    }
    if sets is not None:
        doc["sets"] = sorted(sets)
    (run / "reused.json").write_text(json.dumps(doc, indent=1) + "\n")
    per_arm = Counter(l["arm"] for l in links)
    for arm, n in sorted(per_arm.items()):
        print(f"{arm}: {n} linked")
    print(f"{len(links)} linked, {len(unavailable)} unavailable, not linked: {dict(refused)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
