"""Generate the timed arrays of docs/protocol.md §6 from set R (the rule is in benchlib/regimes.py).

Usage (from the repository root):

    ai-run build --mem 2G -- uv run --python 3.12 python -I inputs/gen_timing_arrays.py

For every R file `inputs/data/R/<stem>.bin` (checked against `inputs/manifest.json` first) and
every regime of its (function, order, type), writes

* `inputs/data/T/<stem>/<regime>.bin`: the 4096 inputs, in the eval layout (raw little-endian
  binary64; `hi, lo` per Df64 input), and
* `inputs/data/T/<stem>/<regime>.idx`: their indices into the R file (little-endian uint32),

and the committed manifest `inputs/timing-arrays.json`: the switch-point file and pin, per stem
the key (`abs`/`signed`), the cuts (hex and decimal), the entries they come from, and per regime
its bounds, its R population, the number of distinct inputs, and the SHA-256 of both files.
The data is regenerated, not committed (`inputs/data/` is ignored); the SHA-256s pin it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from benchlib import meta, regimes  # noqa: E402
from benchlib.functions import file_keys, stem  # noqa: E402

DATA = ROOT / "inputs" / "data"
MANIFEST = ROOT / "inputs" / "timing-arrays.json"


def r_sha256s() -> dict[str, str]:
    m = json.loads((ROOT / "inputs" / "manifest.json").read_text())
    return {Path(f["path"]).stem: f["sha256"] for f in m["files"] if f["set"] == "R"}


def build(entries: list[dict], name: str, order: int | None, typ: str, raw: np.ndarray, out_dir: Path | None) -> dict:
    st = stem(name, order, typ)
    bands = regimes.bands_for(entries, name, order, typ)
    h = regimes.hi_words(raw, typ)
    arrays = regimes.arrays_for(bands, raw, st)
    rec = {
        "stem": st,
        "function": name,
        "order": order,
        "type": typ,
        "key": bands.key,
        "cuts": [c.hex() for c in bands.cuts],
        "cuts_decimal": [repr(c) for c in bands.cuts],
        "entries": bands.entries,
        "on_cut": bands.on_cut(h),
        "regimes": [],
    }
    for a in arrays:
        words = regimes.gather(raw, typ, a.indices).astype("<f8")
        idx = a.indices.astype("<u4")
        r = {
            "regime": a.regime,
            "lo": None if a.lo is None else a.lo.hex(),
            "hi": None if a.hi is None else a.hi.hex(),
            "label": "whole R, shuffled" if a.regime == regimes.MIXED else regimes.band_label(bands, a.lo, a.hi),
            "r_points": a.r_points,
            "distinct": a.distinct,
            "points": int(len(a.indices)),
        }
        r["bin_sha256"] = hashlib.sha256(words.tobytes()).hexdigest()
        r["idx_sha256"] = hashlib.sha256(idx.tobytes()).hexdigest()
        if out_dir is not None:
            d = out_dir / st
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{a.regime}.bin").write_bytes(words.tobytes())
            (d / f"{a.regime}.idx").write_bytes(idx.tobytes())
        rec["regimes"].append(r)
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--allow-dirty", action="store_true", help="testing only")
    ap.add_argument("--check", action="store_true", help="regenerate in memory and compare with the manifest")
    args = ap.parse_args()
    state = meta.git_state()
    if state["dirty"] and not (args.allow_dirty or args.check):
        sys.exit("refusing: the campaign checkout has uncommitted changes")
    doc = yaml.safe_load((ROOT / "inputs" / "switch_points.yaml").read_text())
    if doc["pinned_commit"] != meta.measured_pin():
        sys.exit("inputs/switch_points.yaml is not for the pinned tenferro-sci-rs commit")
    entries = doc["entries"]
    shas = r_sha256s()
    stems = []
    for name, order in file_keys():
        for typ in ("f64", "df64"):
            st = stem(name, order, typ)
            p = DATA / "R" / f"{st}.bin"
            if meta.sha256_file(p) != shas[st]:
                sys.exit(f"{p}: SHA-256 differs from inputs/manifest.json")
            raw = np.fromfile(p, dtype="<f8")
            stems.append(build(entries, name, order, typ, raw, None if args.check else DATA / "T"))
    out = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "generator": "inputs/gen_timing_arrays.py",
        "rule": "benchlib/regimes.py",
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "switch_points_sha256": meta.sha256_file(ROOT / "inputs" / "switch_points.yaml"),
        "inputs_manifest_sha256": meta.sha256_file(ROOT / "inputs" / "manifest.json"),
        "seed": regimes.SEED,
        "array_points": regimes.ARRAY_POINTS,
        "layout": "T/<stem>/<regime>.bin: eval layout (binary64 LE); .idx: uint32 LE indices into R/<stem>.bin",
        "stems": stems,
    }
    n_arr = sum(len(s["regimes"]) for s in stems)
    n_small = sum(1 for s in stems for r in s["regimes"] if r["r_points"] < regimes.ARRAY_POINTS)
    if args.check:
        old = json.loads(MANIFEST.read_text())
        same = [(a["stem"], a["regimes"]) for a in old["stems"]] == [(a["stem"], a["regimes"]) for a in stems]
        print(f"{n_arr} arrays; manifest {'identical' if same else 'DIFFERS'}")
        return 0 if same else 1
    MANIFEST.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(stems)} stems, {n_arr} arrays ({n_small} bands with fewer than {regimes.ARRAY_POINTS} R points); "
          f"on-cut points {sum(s['on_cut'] for s in stems)}; wrote {MANIFEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
