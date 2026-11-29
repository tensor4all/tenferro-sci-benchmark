"""Compact maximum-error table (Markdown) per function and arm over both sets and all orders, from
one or more score.json files (scripts/score.py), so arms scored in different runs share a table.
f64 in ulps with the condition-aware maximum in parentheses; df64 in units of 2^-106.

    python scripts/max_table.py f64|df64 data/results/<profile>/cpu/accuracy/<timestamp-a>/score/score.json data/results/<profile>/cpu/accuracy/<timestamp-b>/score/score.json
    python scripts/max_table.py f64 <score.json>... --arms specials,xsf,scipy,julia-bessels \\
        --best "best C/C++=boost,boost-nopromote,glibc,gsl,specfun,veberic-lambertw,voigt-li2,xsf,xsf-real"

`--arms` selects and orders the columns (default: every arm with a value, in file order). `--best
LABEL=ARM,...` (repeatable) adds a column with the smallest plain maximum among those arms for each
function, with the arm's name and its condition-aware maximum. An arm scored in several files
keeps the larger maximum. `--mark-missing RUN_DIR` (repeatable) marks with `†` every cell for which
the run left out a file of that function and type (skipped, failed or unavailable in its
`manifest*.json`, or unavailable in its `reused.json`), so a maximum over fewer files is visible; `--sets R,B` limits
the sets.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict


def fmt(v: float) -> str:
    return f"{v:.3g}" if v < 1e3 else f"{v:.2e}"


def cell(m: float, c: float) -> str:
    return (fmt(m) if m >= 0 else "?") + (f" ({fmt(c)})" if c >= 0 else "")


def render(typ: str, files: list[str], arms: str | None = None, best: list[str] = (), mark_missing: list[str] = (),
           sets: str | None = None) -> str:
    """The table as Markdown text (the CLI prints it)."""
    from pathlib import Path

    missing = set()
    for rd in map(Path, mark_missing):
        lists = []
        for m in rd.glob("manifest*.json"):
            d = json.loads(m.read_text())
            lists += d.get("files_skipped", []) + d.get("files_unavailable", []) + [f for f in d["files"] if f["exit"] != 0]
        if (rd / "reused.json").exists():
            lists += json.loads((rd / "reused.json").read_text())["unavailable"]
        for f in lists:
            if sets is None or f["set"] in sets.split(","):
                p = f["stem"].split(".")
                missing.add((p[0], p[-1], f["arm"]))
    agg: dict = defaultdict(lambda: [-1.0, -1.0])
    all_arms: list[str] = []
    fns: list[str] = []
    for f in files:
        d = json.load(open(f))
        for a in d["arms"]:
            if a not in all_arms:
                all_arms.append(a)
        for set_, cells in d["results"].items():
            if sets is not None and set_ not in sets.split(","):
                continue
            for st, c in cells.items():
                p = st.split(".")
                name, t = p[0], p[-1]
                if t != typ:
                    continue
                if name not in fns:
                    fns.append(name)
                for arm, r in c.items():
                    if not isinstance(r, dict) or "error" in r:
                        continue
                    u = r["ulp"] if t == "f64" else r["rel_2^-106"]
                    if u.get("n"):
                        m = u["max"]
                        m = math.inf if m is None or m != m else m
                        agg[(name, arm)][0] = max(agg[(name, arm)][0], m)
                    ca = r.get("ulp_condition_aware")
                    if ca and ca.get("n"):
                        m = ca["max"]
                        m = math.inf if m is None or m != m else m
                        agg[(name, arm)][1] = max(agg[(name, arm)][1], m)
    use = arms.split(",") if arms else [a for a in all_arms if any((fn, a) in agg for fn in fns)]
    groups = [(lab, grp.split(",")) for lab, _, grp in (b.partition("=") for b in best)]
    out = ["| function | " + " | ".join(use + [lab for lab, _ in groups]) + " |",
           "| --- |" + " ---: |" * (len(use) + len(groups))]
    for fn in fns:
        row = []
        for a in use:
            mark = " †" if (fn, typ, a) in missing else ""
            row.append(cell(*agg[(fn, a)]) + mark if (fn, a) in agg else "–")
        for _, grp in groups:
            have = [(agg[(fn, a)][0], a) for a in grp if (fn, a) in agg and agg[(fn, a)][0] >= 0]
            if not have:
                row.append("–")
                continue
            m, a = min(have, key=lambda t: t[0])  # ties: the first listed arm
            row.append(f"{cell(m, agg[(fn, a)][1])} {a}")
        out.append(f"| {fn} | " + " | ".join(row) + " |")
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("type", choices=["f64", "df64"])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--arms", default=None)
    ap.add_argument("--best", action="append", default=[], metavar="LABEL=ARM,...")
    ap.add_argument("--mark-missing", action="append", default=[], metavar="RUN_DIR")
    ap.add_argument("--sets", default=None)
    args = ap.parse_args()
    print(render(args.type, args.files, args.arms, args.best, args.mark_missing, args.sets), end="")


if __name__ == "__main__":
    main()
