"""Compare two inputs manifests file by file (the SHA-256 of every R, B and tag file) and print
the files that are new, removed or changed, with point counts. Used to check that a regeneration
leaves R byte-identical and changes B only where the switch points changed.

    python scripts/compare_inputs.py OLD_MANIFEST NEW_MANIFEST [--json OUT]
"""
from __future__ import annotations

import argparse
import json
from collections import Counter


def key(f: dict) -> tuple:
    return (f["set"], f["path"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--json", default=None)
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
    if args.json:
        json.dump(rows, open(args.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
