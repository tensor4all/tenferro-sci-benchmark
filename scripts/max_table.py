"""Compact maximum-error table (Markdown) per function and arm over both sets and all orders, from
one or more score.json files (scripts/score.py), so arms scored in different runs share a table.
f64 in ulps with the condition-aware maximum in parentheses; df64 in units of 2^-106.

    python scripts/max_table.py f64|df64 runs/<run-a>/score/score.json runs/<run-b>/score/score.json
"""
# Compact max-error table per function and arm over R and B and all orders, from score.json files.
import json, math, sys
from collections import defaultdict
typ = sys.argv[1]; files = sys.argv[2:]
agg = defaultdict(lambda: [-1.0, -1.0]); arms = []
fns = []
for f in files:
    d = json.load(open(f))
    for a in d["arms"]:
        if a not in arms: arms.append(a)
    for set_, cells in d["results"].items():
        for st, cell in cells.items():
            p = st.split("."); name, t = p[0], p[-1]
            if t != typ: continue
            if name not in fns: fns.append(name)
            for arm, r in cell.items():
                if not isinstance(r, dict) or "error" in r: continue
                u = r["ulp"] if t == "f64" else r["rel_2^-106"]
                if u.get("n"):
                    m = u["max"]; m = math.inf if m is None or m != m else m
                    agg[(name, arm)][0] = max(agg[(name, arm)][0], m)
                ca = r.get("ulp_condition_aware")
                if ca and ca.get("n"):
                    m = ca["max"]; m = math.inf if m is None or m != m else m
                    agg[(name, arm)][1] = max(agg[(name, arm)][1], m)
use = [a for a in arms if any((fn, a) in agg for fn in fns)]
def f(v): return f"{v:.3g}" if v < 1e3 else f"{v:.2e}"
print("| function | " + " | ".join(use) + " |"); print("| --- |" + " ---: |" * len(use))
for fn in fns:
    row = []
    for a in use:
        if (fn, a) not in agg: row.append("–"); continue
        m, c = agg[(fn, a)]
        row.append((f(m) if m >= 0 else "?") + (f" ({f(c)})" if c >= 0 else ""))
    print(f"| {fn} | " + " | ".join(row) + " |")
