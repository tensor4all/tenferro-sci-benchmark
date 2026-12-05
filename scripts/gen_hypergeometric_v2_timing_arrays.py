"""Generate the fixed 512-point protocol-v2 timing arrays and their R-index references."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import meta  # noqa: E402
from benchlib.functions import HYPERGEOMETRIC_FUNCS  # noqa: E402

SEED = 20261205
POINTS = 512
DEFAULT_DATA = ROOT / "data" / "hypergeometric-v2"


def rng_for(key: str) -> np.random.Generator:
    words = hashlib.sha256(key.encode()).digest()
    seed = [int.from_bytes(words[i : i + 4], "little") for i in range(0, 16, 4)]
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([SEED, *seed])))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--points", type=int, default=POINTS, help="points per region and mixed array")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only; output manifest is marked smoke")
    args = ap.parse_args()
    if args.points < 1:
        raise SystemExit("--points must be positive")
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing to generate timing arrays on a checkout with tracked changes")
    data = args.data.resolve()
    inputs_manifest_path = data / "instances-manifest.json"
    inputs = json.loads(inputs_manifest_path.read_text())
    if inputs.get("protocol_version") != 2 or (inputs.get("kind") != "protocol" and not args.allow_dirty):
        raise SystemExit("expected clean protocol-v2 inputs (use --allow-dirty for smoke data)")
    by_key = {(r["function"], r["region"], r["type"]): r for r in inputs["files"] if r["set"] == "R"}
    expected_keys = {
        (name, region, typ)
        for name, fn in HYPERGEOMETRIC_FUNCS.items()
        for region in fn.regions
        for typ in ("f64", "df64")
    }
    if set(by_key) != expected_keys:
        raise SystemExit("R input manifest does not contain exactly the expected function/region/type files")
    raw_files: dict[tuple[str, str, str], np.ndarray] = {}
    for key, rec in by_key.items():
        path = data / "instances" / rec["path"]
        if meta.sha256_file(path) != rec["sha256"]:
            raise SystemExit(f"{path}: SHA-256 differs from the inputs manifest")
        raw_files[key] = np.fromfile(path, dtype="<f8")

    out_dir = data / "timing-arrays"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "protocol_version": 2,
        "kind": "protocol" if inputs.get("kind") == "protocol" and not args.allow_dirty else "smoke",
        "campaign": state,
        "seed": SEED,
        "points_per_array": args.points,
        "inputs_manifest_sha256": meta.sha256_file(inputs_manifest_path),
        "layout": "little-endian binary64; point-major, matching the corresponding R file",
        "files": [],
    }
    for name, fn in HYPERGEOMETRIC_FUNCS.items():
        for typ in ("f64", "df64"):
            region_refs: dict[str, list[tuple[str, int]]] = {}
            for region in fn.regions:
                rec = by_key[(name, region, typ)]
                count = int(rec["count"])
                if count < args.points:
                    raise SystemExit(f"{name}/{region}/{typ}: only {count} R points for a {args.points}-point array")
                indices = rng_for(f"T/{name}/{region}/{typ}").choice(count, size=args.points, replace=False)
                region_refs[region] = [(region, int(i)) for i in indices]
            mixed_rng = rng_for(f"T/{name}/mixed/{typ}")
            q, r = divmod(args.points, len(fn.regions))
            refs: list[tuple[str, int]] = []
            for region_index, region in enumerate(fn.regions):
                take = q + int(region_index < r)
                count = int(by_key[(name, region, typ)]["count"])
                if count < take:
                    raise SystemExit(f"{name}/{region}/{typ}: only {count} R points for the mixed array quota {take}")
                ix = mixed_rng.choice(count, size=take, replace=False)
                refs.extend((region, int(i)) for i in ix)
            order = mixed_rng.permutation(len(refs))
            region_refs["mixed"] = [refs[int(i)] for i in order]

            for array_name, array_refs in region_refs.items():
                width = fn.arity if typ == "f64" else 2 * fn.arity
                words = np.empty((len(array_refs), width), dtype="<f8")
                positions: dict[str, list[tuple[int, int]]] = {}
                for position, (region, index) in enumerate(array_refs):
                    positions.setdefault(region, []).append((position, index))
                for region, refs in positions.items():
                    selected = np.asarray([index for _, index in refs], dtype=np.int64)
                    source = raw_files[(name, region, typ)].reshape((-1, width))
                    words[[position for position, _ in refs]] = source[selected]
                words = words.reshape(-1)
                rel_path = Path(name) / f"{name}.{array_name}.{typ}.bin"
                out_path = out_dir / rel_path
                out_path.parent.mkdir(parents=True, exist_ok=True)
                payload = words.tobytes(order="C")
                out_path.write_bytes(payload)
                manifest["files"].append({
                    "function": name,
                    "type": typ,
                    "arity": fn.arity,
                    "array": array_name,
                    "count": len(array_refs),
                    "path": str(rel_path),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "refs": [{"region": region, "index": index} for region, index in array_refs],
                })

    manifest_path = data / "timing-arrays-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"wrote {len(manifest['files'])} timing arrays; manifest {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
