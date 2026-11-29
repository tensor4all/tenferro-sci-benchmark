"""Write `<run>/index.json`: what a run directory holds when it was filled by several invocations
(the measured pins, every manifest with its SHA-256, kind, sets, arms and file counts, and the
reuse record), so one file names the whole run.

    uv run --python 3.12 python -I scripts/run_index.py data/results/<profile>/cpu/accuracy/<timestamp>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import meta  # noqa: E402


def main() -> None:
    run = Path(sys.argv[1])
    out = {"run": str(run), "campaign": meta.git_state(), "measured_pin": meta.measured_pin(), "manifests": []}
    pins = set()
    for m in sorted(run.glob("manifest*.json")):
        d = json.loads(m.read_text())
        arm_pins = {a: v["build_info"].get("measured_pin") for a, v in d["arms"].items() if v["build_info"].get("measured_pin")}
        pins.update(arm_pins.values())
        out["manifests"].append({
            "file": m.name, "sha256": meta.sha256_file(m), "campaign": d["campaign"], "sets": d["sets"],
            "arms": sorted(d["arms"]), "specials_pin": arm_pins, "eval_dir": d.get("eval_dir", "eval"),
            "kind": d.get("kind"), "files": len(d["files"]), "failed": d["files_failed"], "skipped": len(d["files_skipped"]),
            "unavailable": len(d.get("files_unavailable", [])),
            "include": d.get("include", []), "inputs_manifest_sha256": d["inputs_manifest_sha256"],
            "oracle_manifest_sha256": d["oracle_manifest_sha256"],
        })
    r = run / "reused.json"
    if r.exists():
        d = json.loads(r.read_text())
        srcs = {}
        for s in d["sources"]:
            sm = json.loads((Path(s) / "manifest.json").read_text())
            srcs[s] = {"measured_pin": sm["measured_pin"], "manifest_sha256": meta.sha256_file(Path(s) / "manifest.json")}
            pins.add(sm["measured_pin"])
        out["reused"] = {"file": "reused.json", "sha256": meta.sha256_file(r), "linked": len(d["linked"]),
                         "unavailable": len(d["unavailable"]), "sources": srcs}
    out["pins_involved"] = sorted(pins)
    (run / "index.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {run / 'index.json'}: pins {sorted(pins)}")


if __name__ == "__main__":
    main()
