"""Compare two inputs manifests file by file (the SHA-256 of every R, B and tag file) and print
the files that are new, removed or changed, with point counts. Used to check that a regeneration
leaves R byte-identical and changes B only where the switch points changed.

    python scripts/compare_inputs.py OLD_MANIFEST NEW_MANIFEST [--json OUT] [--old-data DIR]

With `--old-data DIR` (an archive holding the old files at `DIR/<set>/<name>`), every changed
`.bin` file found there is also compared point by point: the points equal at the same index, the
old points missing from the new file (by exact bit pattern, any index), and for Df64 R files the
points with `|hi| >= 2^-968` that differ (the R correction of workstream F must leave them
byte-identical) and the range of `|hi|` of the points that differ.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import layout  # noqa: E402


def key(f: dict) -> tuple:
    return (f["set"], layout.recorded_key(f["path"]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--json", default=None)
    ap.add_argument("--old-data", default=None, help="directory with the old files, for the point-by-point comparison")
    args = ap.parse_args()
    old = {key(f): f for f in json.load(open(args.old))["files"]}
    new = {key(f): f for f in json.load(open(args.new))["files"]}
    rows = {"same": [], "changed": [], "new": [], "removed": []}
    for k, f in new.items():
        o = old.get(k)
        if o is None:
            rows["new"].append({"set": f["set"], "path": f["path"], "count": f["count"]})
        elif o["sha256"] == f["sha256"]:
            rows["same"].append({"set": f["set"], "path": f["path"]})
        else:
            rows["changed"].append({"set": f["set"], "path": f["path"], "count_old": o["count"], "count_new": f["count"],
                                    "sha256_old": o["sha256"], "sha256_new": f["sha256"]})
    for k, f in old.items():
        if k not in new:
            rows["removed"].append({"set": f["set"], "path": f["path"]})
    for kind in ("same", "changed", "new", "removed"):
        c = Counter(r["set"] for r in rows[kind])
        print(f"{kind}: {sum(c.values())} ({', '.join(f'{s} {n}' for s, n in sorted(c.items())) or '-'})")
    for r in rows["changed"]:
        print(f"  changed {r['path']}: {r['count_old']} -> {r['count_new']} points")
    for r in rows["new"] + rows["removed"]:
        print(f"  {'new' if r in rows['new'] else 'removed'} {r['path']}")
    if args.old_data:
        rows["points"] = []
        for r in rows["changed"]:
            if not r["path"].endswith(".bin"):
                continue
            set_, name = r["path"].split("/")[-2:]
            op = Path(args.old_data) / set_ / name
            if not op.exists():
                continue
            words = 2 if ".df64." in name else 1
            a = np.fromfile(op, dtype="<u8").reshape(-1, words)
            b = np.fromfile(layout.resolve_recorded(r["path"]), dtype="<u8").reshape(-1, words)
            n = min(len(a), len(b))
            same_index = np.all(a[:n] == b[:n], axis=1)
            keys_b = {tuple(v) for v in b.tolist()}
            missing = sum(1 for v in a.tolist() if tuple(v) not in keys_b)
            row = {"path": r["path"], "old": len(a), "new": len(b), "same_index": int(same_index.sum()),
                   "old_points_missing": missing}
            if set_ == "R" and words == 2 and len(a) == len(b):
                hi_old = np.abs(a[:, 0].view("<f8"))
                big = hi_old >= 2.0**-968
                diff = ~same_index
                row["differ"] = int(diff.sum())
                row["differ_with_hi_ge_2^-968"] = int((diff & big).sum())
                row["lo_zero_below_2^-968_old"] = int((~big & (a[:, 1] == 0)).sum())
                row["below_2^-968"] = int((~big).sum())
                if diff.any():
                    h = hi_old[diff]
                    row["differ_hi_range"] = [float(h.min()), float(h.max())]
            rows["points"].append(row)
        diffs = [p for p in rows["points"] if "differ" in p]
        if diffs:
            print(f"Df64 R point by point: {len(diffs)} files, {sum(p['differ'] for p in diffs)} points differ, "
                  f"{sum(p['differ_with_hi_ge_2^-968'] for p in diffs)} of them with |hi| >= 2^-968; "
                  f"|hi| of the differing points in [{min(p['differ_hi_range'][0] for p in diffs if p['differ']):.6g}, "
                  f"{max(p['differ_hi_range'][1] for p in diffs if p['differ']):.6g}]; "
                  f"old points with |hi| < 2^-968: {sum(p['below_2^-968'] for p in diffs)}, of them lo = 0: "
                  f"{sum(p['lo_zero_below_2^-968_old'] for p in diffs)}")
        other = [p for p in rows["points"] if "differ" not in p]
        if other:
            print(f"other changed files point by point: {len(other)}, old points missing from the new file: "
                  f"{sum(p['old_points_missing'] for p in other)}, new points: {sum(p['new'] - p['old'] for p in other)}")
    if args.json:
        json.dump(rows, open(args.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
