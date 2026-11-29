"""Score arms' `eval` outputs against the oracle (docs/protocol.md §5).

Usage (from the repository root):

    uv run --python 3.12 python -I scripts/score.py \\
        --eval-root data/results/<profile>/cpu/accuracy/<timestamp>/eval --out data/results/<profile>/cpu/accuracy/<timestamp>/score

Layout read:

* `<eval-root>/<arm>/<set>/<stem>.out`: the arm's `eval` output for `data/instances/<set>/<stem>.bin`
  (docs/arm-contract.md layout), and the optional `<stem>.out.status` sidecar;
* `data/oracle/<set>/<stem>.npy` (scripts/oracle.py) and `data/instances/<set>/<stem>.bin`;
* optional `benchmarks/contracts/<arm>.yaml`: the arm's documented values at special inputs, a list of
  `{function, input, expected, source}` rules, optionally limited by `type: f64|df64` and
  `orders: [n, ...]`. `input` is `nan|+inf|-inf|+0|-0|negative` or one exact input as a hex float;
  `expected` is a class (`finite +0 -0 0 +inf -inf nan`) or an exact hex-float value. A file
  with no rule for a function scores that function's contract as "no rule".

Writes `<out>/score.json` (every number) and `<out>/tables.md` (generated: one table per
function, type and set, rows are arms, an arm without the function is "not provided"; then the
classification tables).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from benchlib import fp, meta, scoring, layout  # noqa: E402
from benchlib.functions import FUNCS, file_keys, stem  # noqa: E402


def load_contract(contracts_dir: Path, arm: str) -> dict[str, list[dict]] | None:
    """The arm's rules by function, or None when the arm has no contract file."""
    p = contracts_dir / f"{arm}.yaml"
    if not p.exists():
        return None
    rules: dict[str, list[dict]] = {}
    for r in yaml.safe_load(p.read_text()) or []:
        rules.setdefault(r["function"], []).append(r)
    return rules


def input_hexes(x: np.ndarray, typ: str) -> list[str]:
    if typ == "f64":
        return [float.hex(float(v)) for v in x]
    return [f"({float.hex(float(h))}, {float.hex(float(l))})" for h, l in zip(x[0::2], x[1::2])]


def score_file(arm_out: Path, rec: np.ndarray, x: np.ndarray, typ: str, name: str, tags, rules,
               order: int | None = None, has_contract: bool = False):
    a = np.fromfile(arm_out, dtype="<f8")
    n = len(rec)
    want = n if typ == "f64" else 2 * n
    if a.size != want:
        return {"error": f"{arm_out}: {a.size} values, expected {want}"}
    hexes = input_hexes(x, typ)
    if typ == "f64":
        res = scoring.score_f64(a, rec, hexes, FUNCS[name].condition_aware)
        hi, av = x, a
    else:
        res = scoring.score_df64(a[0::2], a[1::2], rec, hexes)
        hi, av = x[0::2], a[0::2]
    ac = scoring.value_class(av)
    status = arm_out.with_name(arm_out.name + ".status")
    if status.exists():
        st = np.fromfile(status, dtype=np.uint8)
        res["status_errors"] = int((st != 0).sum()) if st.size == n else f"bad size {st.size}"
    applicable = [r for r in rules if scoring.rule_applies(r, typ, order)]
    if applicable:
        res["contract"] = scoring.contract_mismatch(applicable, hi, ac, av, typ, order)
    else:
        res["contract"] = "no rule" if has_contract else "no contract file"
    if tags is not None:
        for key in ("ulp", "ulp_condition_aware", "rel_2^-106", "rel_2^-106_below_2^-969"):
            if key in res and res[key].get("n"):
                res[key]["worst_tag"] = tags[res[key]["worst_index"]]
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--eval-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--oracle", default=str(layout.ORACLE_DATA))
    ap.add_argument("--inputs", default=str(layout.INPUT_DATA))
    ap.add_argument("--contracts-dir", default=str(layout.CONTRACTS))
    ap.add_argument("--sets", default="R,B")
    ap.add_argument("--only", default=None, help="comma-separated function names")
    args = ap.parse_args()

    eval_root, oracle, inputs = Path(args.eval_root), Path(args.oracle), Path(args.inputs)
    arms = sorted(p.name for p in eval_root.iterdir() if p.is_dir())
    only = set(args.only.split(",")) if args.only else None
    contracts = {a: load_contract(Path(args.contracts_dir), a) for a in arms}
    results: dict = {}
    for set_ in args.sets.split(","):
        for name, order in file_keys():
            if only is not None and name not in only:
                continue
            for typ in ("f64", "df64"):
                st = stem(name, order, typ)
                op = oracle / set_ / f"{st}.npy"
                if not op.exists():
                    continue
                rec = np.load(op)
                x = np.fromfile(inputs / set_ / f"{st}.bin", dtype="<f8")
                tp = inputs / set_ / f"{st}.tags.json"
                tags = json.loads(tp.read_text()) if tp.exists() else None
                cell = {}
                for arm in arms:
                    out = eval_root / arm / set_ / f"{st}.out"
                    if not out.exists():
                        cell[arm] = "not provided"
                        continue
                    con = contracts[arm]
                    cell[arm] = score_file(
                        out, rec, x, typ, name, tags, (con or {}).get(name, []),
                        order=order, has_contract=con is not None,
                    )
                results.setdefault(set_, {})[st] = cell

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    doc = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "campaign": meta.git_state(),
        "eval_root": str(eval_root),
        "arms": arms,
        "results": results,
    }
    (out / "score.json").write_text(json.dumps(doc, indent=1) + "\n")
    (out / "tables.md").write_text(render(doc))
    print(f"wrote {out / 'score.json'} and {out / 'tables.md'}")


def _title(st: str) -> tuple[str, str]:
    parts = st.split(".")
    typ = parts[-1]
    fn = parts[0] + (f"(n={parts[1][1:]})" if len(parts) == 3 else "")
    return fn, typ


def render(doc: dict) -> str:
    f = scoring.fmt
    L = [
        "# Accuracy tables",
        "",
        "Generated by `scripts/score.py` from the arms' `eval` outputs and `data/oracle`; do not",
        "edit. Errors per docs/protocol.md §5: f64 in ulps of the exact value (Zimmermann),",
        "Df64 relative in units of 2^-106. Quantiles are attained values (`method=higher`).",
        "Unresolved oracle points are excluded and counted; ±0, ±inf and NaN are in the",
        "classification tables, never in the error columns.",
        "",
        f"Campaign commit `{doc['campaign']['commit']}`{' (dirty)' if doc['campaign']['dirty'] else ''}.",
        "",
    ]
    for set_, cells in doc["results"].items():
        for st, cell in cells.items():
            fn, typ = _title(st)
            name = st.split(".")[0]
            L += [f"## {fn}, {typ}, set {set_}", ""]
            if typ == "f64":
                ca = FUNCS[name].condition_aware
                head = "| Arm | n | max | p99.9 | p99 | mean | CR | faithful | worst input |"
                sep = "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"
                if ca:
                    head += " max/κ | p99.9/κ | p99/κ |"
                    sep += " ---: | ---: | ---: |"
                L += [head, sep]
                for arm, r in cell.items():
                    if isinstance(r, str):
                        L.append(f"| {arm} | {r} |")
                        continue
                    if "error" in r:
                        L.append(f"| {arm} | {r['error']} |")
                        continue
                    u = r["ulp"]
                    if not u.get("n"):
                        L.append(f"| {arm} | 0 | - | - | - | - | - | - | - |" + (" - | - | - |" if ca else ""))
                        continue
                    row = (
                        f"| {arm} | {u['n']} | {f(u['max'])} | {f(u['p99.9'])} | {f(u['p99'])} | {f(u['mean'])}"
                        f" | {100 * u['correctly_rounded']:.2f}% | {100 * u['faithful']:.2f}% | `{u['worst_input']}` |"
                    )
                    if ca:
                        c = r["ulp_condition_aware"]
                        row += f" {f(c['max'])} | {f(c['p99.9'])} | {f(c['p99'])} |"
                    L.append(row)
            else:
                L += [
                    "| Arm | n | max | p99.9 | p99 | mean | worst input | n (< 2^-969) | max (< 2^-969) |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
                ]
                for arm, r in cell.items():
                    if isinstance(r, str):
                        L.append(f"| {arm} | {r} |")
                        continue
                    if "error" in r:
                        L.append(f"| {arm} | {r['error']} |")
                        continue
                    u, lo = r["rel_2^-106"], r["rel_2^-106_below_2^-969"]
                    if u.get("n"):
                        main = f"{u['n']} | {f(u['max'])} | {f(u['p99.9'])} | {f(u['p99'])} | {f(u['mean'])} | `{u['worst_input']}`"
                    else:
                        main = "0 | - | - | - | - | -"
                    low = f"{lo['n']} | {f(lo['max'])}" if lo.get("n") else "0 | -"
                    L.append(f"| {arm} | {main} | {low} |")
            unres = {arm: r["unresolved_excluded"] for arm, r in cell.items() if isinstance(r, dict) and "unresolved_excluded" in r}
            if unres:
                L += ["", f"Unresolved oracle points excluded: {max(unres.values())}."]
            L.append("")
    L += ["# Classification", "", "Mismatches against the oracle's class (its rounded value or its limit) and", "against each arm's documented contract (`arms/<arm>/contract.yaml`).", ""]
    for set_, cells in doc["results"].items():
        for st, cell in cells.items():
            fn, typ = _title(st)
            rows = []
            for arm, r in cell.items():
                if isinstance(r, str) or "error" in r:
                    continue
                c = r["classification"]
                con = r["contract"]
                con_s = con if isinstance(con, str) else f"{con['mismatch']} of {con['checked']}"
                bad = "; ".join(f"{k}: {v}" for k, v in c["pairs"].items() if "mismatch" in k)
                rows.append(f"| {arm} | {c['classified']} | {c['mismatch']} | {con_s} | {bad or '-'} |")
            if rows:
                L += [f"## {fn}, {typ}, set {set_}", "", "| Arm | classified | vs oracle | vs contract | mismatches (oracle -> arm) |", "| --- | ---: | ---: | --- | --- |", *rows, ""]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    _ = fp  # the hex helpers are used through scoring
    main()
