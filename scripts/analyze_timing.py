"""Analyse a timing run (scripts/time_suite.py): per-cell medians with bootstrap intervals, the A/A
gate of docs/protocol.md §6, and the generated tables.

    uv run --python 3.12 python -I scripts/analyze_timing.py --run data/results/<profile>/cpu/timing/<timestamp>

Reads `<run>/plan.json` and, per suite (A, B) and chunk, the latest attempt that counts: it holds
every cell of the chunk, and its isolation verdict is CLEAN (docs/timing-policy.md: an external
gate's report for that very chunk and attempt with verdict CLEAN and exit 0, or, without a gate,
the attempt's own isolation self-check CLEAN). Any other attempt (CONTAMINATED, a failed or
interrupted process, a missing report) is listed as rejected
and its samples are not used; such a chunk is run again as a new attempt (`time_suite.py
commands` prints it), and the suite stays valid. Only an INCONCLUSIVE A/A reruns a whole suite.

Per cell and suite: the median ns/call over the repetitions and its 95 % percentile-bootstrap
interval (10,000 resamples, seeded from the suite and the cell id, so the analysis is
reproducible). A cell whose timed outputs differ from `eval`'s is discarded (§6), a documented
non-reproducible cell likewise (`known`), and neither enters the A/A gate or the tables of
timings; both are listed. The A/A ratio of a cell is median(B) / median(A); the gate is
`benchlib.timestats.aa_gate`. The reported timing is suite A's; suite B is the replicate.

Writes `<out>/timing.json` and `<out>/timing-tables.md` (default `<out>` = `<run>/analysis`):
per function, order, type and mode, every arm's ns/call with its interval, its ratio to `specials`
(arm / specials) and its A/A ratio; SciPy in its own table ("Python ufunc, includes dispatch");
the cells where `specials` is more than 2x slower than the fastest other arm (protocol §7:
follow-up candidates; the accuracy class of §7 is not applied here); the discarded, failed and
untimed cells; the rejected attempts.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import time_suite  # noqa: E402

from benchlib import timestats  # noqa: E402
from benchlib.functions import FUNCS  # noqa: E402

SLOWER_FACTOR = 2.0
SUITES = ("A", "B")


def load_suite(run: Path, plan: dict, suite: str, accept_unisolated: bool = False) -> tuple[dict, list, list]:
    """Cell records of the counted attempts, the rejected attempts, and the chunks without one."""
    cells, rejected, missing = {}, [], []
    for ch in plan["chunks"]:
        k = ch["chunk"]
        used = None
        for a in reversed(time_suite.chunk_attempts(run, suite, k)):
            ok, why = time_suite.attempt_state(run, plan, suite, k, a, require_isolation=not accept_unisolated)
            if ok and used is None:
                used = a
            elif not ok:
                rejected.append({"suite": suite, "chunk": k, "attempt": a, "reason": why})
        if used is None:
            missing.append(k)
            continue
        d = run / f"suite-{suite}" / f"chunk-{k:03d}" / f"attempt-{used}"
        for c in plan["cells"]:
            if c["chunk"] == k:
                rec = json.loads((d / f"{c['id']}.json").read_text())
                rec["attempt"] = used
                cells[c["id"]] = rec
    return cells, rejected, missing


def cell_warnings(rec: dict, settings: dict) -> list[str]:
    """Signs that a repetition did not time what it should: Julia compiling or collecting garbage
    inside the timed repetitions, or a repetition shorter than --min-rep-ms."""
    r = rec.get("result") or {}
    w = []
    if r.get("compile_ns_timed"):
        w.append(f"JIT compilation in the timed repetitions ({r['compile_ns_timed']} ns)")
    if r.get("gc_ns_timed"):
        w.append(f"GC in the timed repetitions ({r['gc_ns_timed']} ns)")
    reps = r.get("rep_ms") or []
    argv = rec.get("argv") or []
    min_rep = float(argv[argv.index("--min-rep-ms") + 1]) if "--min-rep-ms" in argv else settings.get("min_rep_ms")
    if min_rep and reps and min(reps) < 0.9 * min_rep:
        w.append(f"shortest repetition {min(reps):.1f} ms < 0.9 x min_rep_ms")
    return w


def cell_stats(rec: dict, suite: str) -> dict | None:
    if rec.get("check") != "ok":
        return None
    med, lo, hi = timestats.median_ci(rec["result"]["ns_per_call"], f"{suite}/{rec['id']}")
    return {"median": med, "lo": lo, "hi": hi, "reps": len(rec["result"]["ns_per_call"])}


def analyse(run: Path, accept_unisolated: bool = False) -> dict:
    plan = json.loads((run / "plan.json").read_text())
    suites, rejected, missing = {}, [], {}
    for s in SUITES:
        cells, rej, miss = load_suite(run, plan, s, accept_unisolated)
        suites[s] = cells
        rejected += rej
        missing[s] = miss
    per_cell = {}
    ratios = []
    for c in plan["cells"]:
        cid = c["id"]
        e = {"id": cid}
        for s in SUITES:
            rec = suites[s].get(cid)
            e[s] = None if rec is None else {"check": rec["check"], "exit": rec["exit"], "attempt": rec["attempt"],
                                             "stats": cell_stats(rec, s), "discard_reason": rec.get("discard_reason"),
                                             "warnings": cell_warnings(rec, plan["settings"])}
        a = e["A"] and e["A"]["stats"]
        b = e["B"] and e["B"]["stats"]
        e["aa_ratio"] = timestats.ratio(a["median"], b["median"]) if a and b else None
        if e["aa_ratio"] is not None and math.isfinite(e["aa_ratio"]):
            ratios.append(e["aa_ratio"])
        per_cell[cid] = e
    complete = not any(missing.values())
    gate = timestats.aa_gate(ratios) if complete else {"verdict": "INCOMPLETE", "cells": len(ratios)}
    return {"plan": plan, "cells": per_cell, "rejected": rejected, "missing_chunks": missing,
            "complete": complete, "aa": gate}


def fmt(x: float | None) -> str:
    if x is None or not math.isfinite(x):
        return "–"
    return f"{x:.3g}" if x < 1000 else f"{x:.4g}"


def follow_ups(plan: dict, cells: dict) -> list[dict]:
    groups: dict[tuple, dict] = {}
    for c in plan["cells"]:
        if c["arm"] in time_suite.THROUGHPUT_ONLY:
            continue
        st = cells[c["id"]]["A"] and cells[c["id"]]["A"]["stats"]
        if st:
            groups.setdefault((c["stem"], c["regime"], c["mode"]), {})[c["arm"]] = st["median"]
    out = []
    for (stem, regime, mode), g in groups.items():
        if "specials" not in g:
            continue
        others = {a: v for a, v in g.items() if a != "specials"}
        if not others:
            continue
        fa = min(others, key=others.get)
        if g["specials"] > SLOWER_FACTOR * others[fa]:
            out.append({"stem": stem, "regime": regime, "mode": mode, "specials_ns": g["specials"],
                        "fastest": fa, "fastest_ns": others[fa], "factor": g["specials"] / others[fa]})
    return out


def tables(res: dict) -> str:
    plan, cells = res["plan"], res["cells"]
    L = ["# Timing (generated by scripts/analyze_timing.py; do not edit)", ""]
    g = res["aa"]
    L += [f"Run: plan of campaign commit `{plan['campaign']['commit']}`, pin `{plan['measured_pin']}`, "
          f"settings {plan['settings']}; every chunk pinned to one isolated CPU, counted only with a CLEAN isolation "
          "verdict (docs/timing-policy.md).", ""]
    L += [f"**A/A: {g['verdict']}**" + (f" (median ratio {g['median_ratio']:.4f}, {g['cells_outside']} of {g['cells']} cells "
                                        f"outside [0.90, 1.10] = {100 * g['fraction_outside']:.2f} %)" if "median_ratio" in g else ""), ""]
    if not res["complete"]:
        L += [f"Chunks without a CLEAN attempt: A {res['missing_chunks']['A']}, B {res['missing_chunks']['B']}.", ""]
    L += ["ns/call is suite A's median over the repetitions, with its 95 % bootstrap interval; "
          "÷ specials is arm / specials on the same array and mode; A/A is median(B) / median(A).", ""]
    by: dict[tuple, list] = {}
    fnum = {f: i for i, f in enumerate(FUNCS)}
    for c in plan["cells"]:
        by.setdefault((fnum[c["function"]], -1 if c["order"] is None else c["order"], c["type"], c["mode"]), []).append(c)
    sp: dict[tuple, float] = {}
    for c in plan["cells"]:
        st = cells[c["id"]]["A"] and cells[c["id"]]["A"]["stats"]
        if c["arm"] == "specials" and st:
            sp[(c["stem"], c["regime"], c["mode"])] = st["median"]
    scipy_rows = []
    for key in sorted(by):
        cs = by[key]
        f, n, ty, mode = cs[0]["function"], cs[0]["order"], cs[0]["type"], cs[0]["mode"]
        rows = []
        for c in sorted(cs, key=lambda c: (c["regime"] == "mixed", int(c["regime"][1:]) if c["regime"] != "mixed" else 0, c["arm"])):
            e = cells[c["id"]]
            st = e["A"] and e["A"]["stats"]
            if c["arm"] in time_suite.THROUGHPUT_ONLY:
                scipy_rows.append((c, e, st))
                continue
            if not st:
                continue
            ref = sp.get((c["stem"], c["regime"], c["mode"]))
            pts = f"{c['r_points']} ({c['distinct']})" + (f", {c['dropped']} left out" if c["dropped"] else "")
            rows.append(f"| {c['regime']} {c['label']} | {pts} | {c['arm']} | {fmt(st['median'])} | "
                        f"[{fmt(st['lo'])}, {fmt(st['hi'])}] | {fmt(timestats.ratio(ref, st['median'])) if ref else '–'} | {fmt(e['aa_ratio'])} |")
        if rows:
            title = f"{f}" + (f" n = {n}" if n is not None else "") + f", {ty}, {mode}"
            L += [f"## {title}", "", "| regime | R points (distinct) | arm | ns/call | 95 % CI | ÷ specials | A/A |",
                  "| --- | ---: | --- | ---: | --- | ---: | ---: |", *rows, ""]
    L += ["## SciPy (Python ufunc, includes dispatch)", "",
          "One ufunc call over the 4096-point array per pass, divided by 4096; not comparable with the per-call tables above.", "",
          "| function | type | regime | ns/call | 95 % CI | A/A |", "| --- | --- | --- | ---: | --- | ---: |"]
    for c, e, st in scipy_rows:
        if st:
            nm = c["function"] + (f" n = {c['order']}" if c["order"] is not None else "")
            L.append(f"| {nm} | {c['type']} | {c['regime']} {c['label']} | {fmt(st['median'])} | [{fmt(st['lo'])}, {fmt(st['hi'])}] | {fmt(e['aa_ratio'])} |")
    L += ["", "## Follow-up candidates (protocol §7): `specials` more than 2x slower than the fastest other arm", "",
          "The fastest arm of any accuracy; §7 restricts the comparison to arms of the same accuracy class, which is a reading left to the reader here.", "",
          "| stem | regime | mode | specials ns | fastest arm | its ns | factor |", "| --- | --- | --- | ---: | --- | ---: | ---: |"]
    for u in sorted(res["follow_ups"], key=lambda u: -u["factor"]):
        L.append(f"| {u['stem']} | {u['regime']} | {u['mode']} | {fmt(u['specials_ns'])} | {u['fastest']} | {fmt(u['fastest_ns'])} | {u['factor']:.2f} |")
    L += ["", "## Discarded and failed cells", "", "| cell | suite | check | reason |", "| --- | --- | --- | --- |"]
    for cid, e in cells.items():
        for s in SUITES:
            if e[s] and e[s]["check"] != "ok":
                L.append(f"| {cid} | {s} | {e[s]['check']} | {e[s]['discard_reason']} |")
    L += ["", "## Warnings (the cell is kept; see `cell_warnings`)", "", "| cell | suite | warning |", "| --- | --- | --- |"]
    for cid, e in cells.items():
        for s in SUITES:
            for w in (e[s] or {}).get("warnings", []):
                L.append(f"| {cid} | {s} | {w} |")
    L += ["", "## Not timed", "", "| arm | stem | regime | reason |", "| --- | --- | --- | --- |"]
    for t in plan["not_timed"]:
        L.append(f"| {t['arm']} | {t['stem']} | {t.get('regime', 'all')} | {t['reason']} |")
    L += ["", "## Rejected attempts", "", "| suite | chunk | attempt | reason |", "| --- | ---: | ---: | --- |"]
    for r in res["rejected"]:
        L.append(f"| {r['suite']} | {r['chunk']} | {r['attempt']} | {r['reason']} |")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--accept-unisolated", action="store_true",
                    help="tests and dry runs only: count complete attempts without a CLEAN isolation verdict (the output is then not a result)")
    args = ap.parse_args()
    run = time_suite.absp(args.run)
    res = analyse(run, args.accept_unisolated)
    res["follow_ups"] = follow_ups(res["plan"], res["cells"])
    out = Path(args.out) if args.out else run / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    doc = {k: v for k, v in res.items() if k != "plan"}
    doc["plan_sha256"] = time_suite.meta.sha256_file(run / "plan.json")
    doc["accept_unisolated"] = args.accept_unisolated
    (out / "timing.json").write_text(json.dumps(doc, indent=1) + "\n")
    (out / "timing-tables.md").write_text(tables(res))
    g = res["aa"]
    print(f"A/A {g['verdict']}; {len(res['rejected'])} rejected attempts; missing chunks A {len(res['missing_chunks']['A'])}, "
          f"B {len(res['missing_chunks']['B'])}; {len(res['follow_ups'])} follow-up candidates; wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
