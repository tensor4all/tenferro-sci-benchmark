"""Generate the worst-case search set W of the full hypergeometric run (docs/protocol-hypergeometric-v2.md).

Usage (from the repository root, on the clean campaign commit of the seed run, after it is scored):

    uv run --python 3.12 python -I scripts/gen_hypergeometric_v2_w.py \\
        --data data/hypergeometric-v2-full --seed-run data/hypergeometric-v2-full/runs/accuracy-<pin> \\
        --out data/hypergeometric-v2-full/W

The definition follows protocol version 1's W (scripts/gen_w.py), extended to argument tuples:

* **Cells.** One per (arm, function, type) with outputs on R and B in the seed run.
* **Seeds.** The `SEEDS` = 100 points of R and B (inside the arm's declared domain) with the largest
  error of the main column: f64 the ulp error, Df64 the relative error in units of 2^-106 over the
  points with `|y| >= 2^-969`. A point counts where the scorer counts it (oracle resolved and
  finite, arm finite). Ties go to the earlier file (R regions in manifest order, then B) and the
  lower index.
* **Neighbourhood.** Each argument of a seed in turn, the others fixed, moved by `s * 2^k` steps,
  `k = 0..20`, `s = -1, +1`: f64 by representable steps (the ordinal of the bit pattern), Df64 by
  `s * 2^k * ulp(hi) * 2^-53` from the exact `hi + lo`, rounded to the nearest double-double
  (`gen_w.neighbours_f64`, `gen_w.neighbours_df64`). Non-finite candidates are dropped. At most
  `100 * 42 * arity` candidates per cell, one round.
* **Shared set.** One W file per (function, type): the union over the cells, in a fixed order (arms
  by name, seeds by rank, then argument, `k` and `s`), without duplicates and without points of R
  or B. Every arm that provides the function is evaluated on the whole file; the tags name every
  (arm, seed, argument, step) that produced each point.

W is written as a data directory of its own (`--out`), with its `instances-manifest.json`, so that
the oracle, the evaluation and the scoring scripts run on it with `--data <out>` and the manifests of
R and B stay unchanged. `seeds.json` lists every seed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

import gen_w  # noqa: E402
from benchlib import fp, meta  # noqa: E402
from benchlib.functions import HYPERGEOMETRIC_FUNCS  # noqa: E402
from score_hypergeometric_v2 import ARMS_FILE, domain_mask  # noqa: E402

SEEDS = 100
KMAX = 20


def rows_of(path: Path, typ: str, arity: int) -> np.ndarray:
    words = np.fromfile(path, dtype="<f8")
    return words.reshape((-1, arity if typ == "f64" else 2 * arity))


def row_key(row: np.ndarray) -> bytes:
    return np.ascontiguousarray(row, dtype="<f8").tobytes()


def neighbours(row: np.ndarray, typ: str, arity: int) -> list[tuple[np.ndarray, int, str]]:
    """(candidate, argument, step label) in the fixed order: argument, then k, then s."""
    out = []
    for j in range(arity):
        if typ == "f64":
            for v, label in gen_w.neighbours_f64(float(row[j]), KMAX):
                cand = row.copy()
                cand[j] = v
                out.append((cand, j, label))
        else:
            for (h, l), label in gen_w.neighbours_df64(float(row[2 * j]), float(row[2 * j + 1]), KMAX):
                cand = row.copy()
                cand[2 * j], cand[2 * j + 1] = h, l
                out.append((cand, j, label))
    return [(c, j, label) for c, j, label in out if np.all(np.isfinite(c))]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True, help="the data directory of R and B")
    ap.add_argument("--seed-run", type=Path, required=True, help="the scored accuracy run on R and B")
    ap.add_argument("--out", type=Path, required=True, help="the new data directory of W")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only; the manifest is marked smoke")
    args = ap.parse_args()
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing to generate on a checkout with tracked changes")
    data, run, out = args.data.resolve(), args.seed_run.resolve(), args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"refusing to overwrite a non-empty directory: {out}")
    im_path, om_path = data / "instances-manifest.json", data / "oracle-manifest.json"
    im, om = json.loads(im_path.read_text()), json.loads(om_path.read_text())
    rm_path = run / "run-manifest.json"
    rm = json.loads(rm_path.read_text())
    if rm.get("inputs_manifest_sha256") != meta.sha256_file(im_path) or rm.get("oracle_manifest_sha256") != meta.sha256_file(om_path):
        raise SystemExit("the seed run was not evaluated on these inputs and this oracle")
    if rm.get("files_failed"):
        raise SystemExit("the seed run has failed files")
    if not args.allow_dirty and rm.get("campaign", {}).get("commit") != state["commit"]:
        raise SystemExit("the seed run names a different campaign commit")
    with ARMS_FILE.open() as f:
        arm_config = {a["name"]: a for a in yaml.safe_load(f)["arms"]}
    oracle = {(r["set"], r["function"], r["region"], r["type"]): r for r in om["files"]}
    evals = {(r["arm"], r["set"], r["function"], r["region"], r["type"]): r for r in rm["files"]}

    manifest = {
        "protocol_version": 2,
        "kind": "protocol" if not args.allow_dirty and im.get("kind") == "protocol" else "smoke",
        "campaign": state,
        "profile": f"{im.get('profile', 'midsize')}-W",
        "seed_run": str(run.relative_to(ROOT)) if run.is_relative_to(ROOT) else str(run),
        "seed_run_manifest_sha256": meta.sha256_file(rm_path),
        "rb_inputs_manifest_sha256": meta.sha256_file(im_path),
        "rb_oracle_manifest_sha256": meta.sha256_file(om_path),
        "definition": {"seeds": SEEDS, "kmax": KMAX, "steps_per_argument": 2 * (KMAX + 1),
                       "rounds": 1, "metric": "f64 ulp error; Df64 relative error in 2^-106 units, |y| >= 2^-969"},
        "files": [],
    }
    seeds_doc = []
    (out / "instances" / "W").mkdir(parents=True, exist_ok=True)
    for name, fn in HYPERGEOMETRIC_FUNCS.items():
        for typ in ("f64", "df64"):
            files = [r for r in im["files"] if r["function"] == name and r["type"] == typ and r["set"] in ("R", "B")]
            files.sort(key=lambda r: (r["set"] != "R",))  # R regions in manifest order, then B
            inputs = [rows_of(data / "instances" / r["path"], typ, fn.arity) for r in files]
            records = [np.load(ROOT / oracle[(r["set"], name, r["region"], typ)]["path"]) for r in files]
            existing = {row_key(row) for rows in inputs for row in rows}
            points: list[np.ndarray] = []
            tags: list[list[str]] = []
            index_of: dict[bytes, int] = {}
            arms = sorted(a for a in rm["arms"] if typ in arm_config[a]["functions"].get(name, []))
            for arm in arms:
                domain = arm_config[arm]["domains"].get(name, "all")
                errs = []
                for r, rows, rec in zip(files, inputs, records):
                    ev = evals.get((arm, r["set"], name, r["region"], typ))
                    if ev is None or ev.get("exit") != 0:
                        raise SystemExit(f"{arm} has no output for {r['path']}")
                    outp = run / "eval" / arm / r["set"] / Path(r["path"]).with_suffix(".out").name
                    if meta.sha256_file(outp) != ev["output_sha256"]:
                        raise SystemExit(f"{outp}: SHA-256 does not match the seed run")
                    e = gen_w.point_errors(np.fromfile(outp, dtype="<f8"), rec, typ)
                    e[~domain_mask(domain, rows, typ, fn.arity)] = np.nan
                    errs.append(e)
                for rank, (fi, idx, err) in enumerate(gen_w.worst(errs, SEEDS)):
                    seed_row = inputs[fi][idx]
                    seed_tag = f"{arm}:{files[fi]['set']}/{files[fi]['region']}:{idx}"
                    seeds_doc.append({"arm": arm, "function": name, "type": typ, "rank": rank, "set": files[fi]["set"],
                                      "region": files[fi]["region"], "index": idx, "error": err,
                                      "input": [fp.hexf(float(v)) for v in seed_row]})
                    for cand, j, label in neighbours(seed_row, typ, fn.arity):
                        key = row_key(cand)
                        tag = f"{seed_tag}:{fn.arguments[j]}{label}"
                        if key in existing:
                            continue
                        if key in index_of:
                            tags[index_of[key]].append(tag)
                            continue
                        index_of[key] = len(points)
                        points.append(cand)
                        tags.append([tag])
            if not points:
                continue
            path = out / "instances" / "W" / f"{name}.W.{typ}.bin"
            payload = np.asarray(points, dtype="<f8").tobytes(order="C")
            path.write_bytes(payload)
            tag_path = path.with_suffix(".tags.json")
            tag_path.write_text(json.dumps([";".join(t) for t in tags], indent=0) + "\n")
            manifest["files"].append({
                "set": "W", "function": name, "region": "W", "type": typ, "arity": fn.arity,
                "count": len(points), "path": str(path.relative_to(out / "instances")),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "tags_path": str(tag_path.relative_to(out / "instances")), "tags_sha256": meta.sha256_file(tag_path),
                "arms": arms,
            })
            print(f"W {name} {typ}: {len(points)} points from {len(arms)} arms", flush=True)
    (out / "seeds.json").write_text(json.dumps(seeds_doc, indent=1) + "\n")
    manifest["seeds_sha256"] = meta.sha256_file(out / "seeds.json")
    (out / "instances-manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"wrote {len(manifest['files'])} W files to {out / 'instances'}")


if __name__ == "__main__":
    main()
