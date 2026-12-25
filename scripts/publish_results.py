"""Publish the maintained result pages from explicitly selected runs, and check them.

    uv run --python 3.12 python -I scripts/publish_results.py accuracy --run <accuracy run>
    uv run --python 3.12 python -I scripts/publish_results.py timing --run <timing run>
    uv run --python 3.12 python -I scripts/publish_results.py --check

`accuracy` renders `result/<profile>/cpu/accuracy.md` and its sidecar `accuracy.summary.json`
(schemas/accuracy-summary.schema.json) from the run's committed `score/score.json`
(scripts/score.py): the maximum-error tables of every arm (f64 and Df64, R ∪ B ∪ W, † where the
run left out a file), and per function and arm the maxima, where they occur and the class,
contract and status counts. The full tables (one per function, type and set) stay in the run
directory (`score/tables.md`).

`timing` renders `result/<profile>/cpu/timing.md` and `timing.summary.json`
(schemas/timing-summary.schema.json) from the run's `analysis/timing.json` and
`analysis/timing-tables.md` (scripts/analyze_timing.py). A timing page is published only from an
analysis that counted isolated attempts alone (not `--accept-unisolated`).

`--check` re-renders every page of the maintained profiles (benchmarks/profiles.yaml) from the
run its summary names and fails on a byte difference. A page names the run it was rendered from,
and that run is its only source.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import yaml  # noqa: E402

import max_table  # noqa: E402
import solver_suite  # noqa: E402
import summarize_score  # noqa: E402
from benchlib import layout, meta, runrecord, schema, scoring  # noqa: E402
from benchlib.functions import FUNCS, file_keys, stem  # noqa: E402

DEVICE = "cpu"


def _sha(p: Path) -> str:
    return meta.sha256_file(p)


def _run_doc(run: Path) -> dict:
    p = run / "run.yaml"
    if not p.exists():
        sys.exit(f"{layout.rel(run)}: no run.yaml")
    return yaml.safe_load(p.read_text())


def _suite_arms() -> list[str]:
    return [a["name"] for a in yaml.safe_load((layout.BENCHMARKS / "cpu" / "accuracy.yaml").read_text())["arms"]]


# ---------------------------------------------------------------------------
# accuracy
# ---------------------------------------------------------------------------


def accuracy_rows(doc: dict) -> list[dict]:
    """One row per (function, order, type, arm) of the suite: maxima over the sets of score.json."""
    arms = [a for a in _suite_arms() if a in doc["arms"]]
    rows = []
    for name, order in file_keys():
        for typ in ("f64", "df64"):
            st = stem(name, order, typ)
            cells = {s: doc["results"].get(s, {}).get(st) for s in doc["results"]}
            if not any(cells.values()):
                continue
            for arm in arms:
                row = {"function": name, "order": order, "type": typ, "arm": arm}
                rs = [c.get(arm) for c in cells.values() if c]
                got = [r for r in rs if isinstance(r, dict) and "error" not in r]
                if not got:
                    provided = any(isinstance(r, dict) for r in rs)
                    row["status"] = "not measured" if provided else "not provided"
                    rows.append(row)
                    continue
                key = "ulp" if typ == "f64" else "rel_2^-106"
                us = [r[key] for r in got if r[key].get("n")]
                row["status"] = "ok" if us else "no points"
                row["points"] = sum(u["n"] for u in us)
                row["max"] = _num(max((_inf(u["max"]) for u in us), default=None))
                cas = [r["ulp_condition_aware"] for r in got if r.get("ulp_condition_aware", {}).get("n")]
                if cas:
                    row["max_condition_aware"] = _num(max(_inf(u["max"]) for u in cas))
                row["class_mismatches"] = sum(r["classification"]["mismatch"] for r in got)
                cons = [r["contract"] for r in got if isinstance(r["contract"], dict)]
                row["contract_mismatches"] = sum(c["mismatch"] for c in cons) if cons else None
                if any(not isinstance(r, dict) or "error" in r for r in rs):
                    row["reason"] = "a file of this cell was not measured in the run (skipped, failed or unavailable)"
                rows.append(row)
    return rows


def _inf(m):
    return float("inf") if m is None or m != m else m


def _num(m):
    return "inf" if m == float("inf") else m


def render_accuracy(run: Path) -> tuple[str, str, Path]:
    rd = _run_doc(run)
    score_p = run / "score" / "score.json"
    doc = json.loads(score_p.read_text())
    profile, suite = rd["target_profile"], rd["suite_id"]
    arms = [a for a in _suite_arms() if a in doc["arms"]]
    rel_run = layout.rel(run)
    sets = list(doc["results"])
    L = ["# Accuracy of `specials` against independent implementations", "",
         f"- Suite: `{suite}`", f"- Target profile: `{profile}`", f"- Suite file: `{rd['suite_file']}`",
         f"- Run metadata: `{rel_run}/run.yaml`", f"- Timestamp: `{rd['timestamp']}`",
         f"- Measured: tenferro-sci-rs `{rd['tenferro_sci_rs']['commit']}` (`specials`)",
         f"- Scores: `{rel_run}/score/score.json` (scripts/score.py, campaign commit `{doc['campaign']['commit']}`)",
         f"- Sets: {' ∪ '.join(sets)}; every arm of the run, its outputs linked from earlier runs where they did not change "
         "(the run's `reused.json`)", "",
         f"Generated by `scripts/publish_results.py accuracy` from the run above; do not edit. {rd.get('summary', '')}", "",
         "Units (protocol §5): f64 in ulps of the exact value, with the condition-aware maximum (max/κ) in parentheses "
         "where §5 defines it; Df64 relative error in units of 2^-106 (results above 2^-969). – not provided; † a file of "
         "that function was not measured in the run, so the maximum is over fewer files. Points whose class differs "
         "from the oracle's are counted in the per-arm table, never in a maximum.", "",
         f"The full tables, one per function, type and set: `{rel_run}/score/tables.md`.", ""]
    for typ, title in (("f64", "f64 (ulps)"), ("df64", "Df64 (units of 2^-106)")):
        tbl = max_table.render(typ, [str(score_p)], arms=",".join(a for a in arms if _has_type(doc, a, typ)),
                               mark_missing=[str(r) for r in output_sources(run)])
        L += [f"## Maximum error, {title}", "", tbl.rstrip("\n"), ""]
    L += ["## Per function and arm", "", summarize_score.render_tables(doc, arms).rstrip("\n"), ""]
    md = "\n".join(L)
    summary = {
        "schema_version": 1, "target_profile": profile, "suite_id": suite, "timestamp": rd["timestamp"],
        "tenferro_sci_rs_commit": rd["tenferro_sci_rs"]["commit"],
        "source_runs": [{"run": rel_run, "score": layout.rel(score_p), "sha256": _sha(score_p)}],
        "hardware": {"cpu": rd["host"].get("cpu"), "platform": rd["host"].get("platform")},
        "units": {"f64": "ulp of the exact value (protocol §5)", "df64": "relative error in units of 2^-106"},
        "sets": sets, "rows": accuracy_rows(doc),
    }
    bad = schema.validate(summary, "accuracy-summary")
    if bad:
        sys.exit("accuracy summary does not match its schema: " + "; ".join(bad[:5]))
    out = layout.RESULT_PAGES / profile / DEVICE / "accuracy.md"
    return md, json.dumps(summary, indent=1) + "\n", out


def output_sources(run: Path) -> list[Path]:
    """The run and every run its outputs are linked from (`reused.json` sources, transitively): a
    file one of them left out is marked † in the maximum tables."""
    out, todo = [], [run]
    while todo:
        r = todo.pop(0)
        if r in out:
            continue
        out.append(r)
        ru = r / "reused.json"
        if ru.exists():
            todo += [layout.resolve_recorded(s) for s in json.loads(ru.read_text()).get("sources", [])]
    return out


def _has_type(doc: dict, arm: str, typ: str) -> bool:
    return any(st.endswith("." + typ) and isinstance(c.get(arm), dict) for s in doc["results"].values() for st, c in s.items())


# ---------------------------------------------------------------------------
# timing
# ---------------------------------------------------------------------------


def render_timing(run: Path) -> tuple[str, str, Path]:
    rd = _run_doc(run)
    an = run / "analysis"
    res = json.loads((an / "timing.json").read_text())
    if res.get("accept_unisolated"):
        sys.exit(f"{layout.rel(an)}: analysed with --accept-unisolated; not a result")
    plan = json.loads((run / "plan.json").read_text())
    profile, suite = rd["target_profile"], rd["suite_id"]
    rel_run = layout.rel(run)
    head = ["# Speed of `specials` against independent implementations", "",
            f"- Suite: `{suite}`", f"- Target profile: `{profile}`", f"- Suite file: `{rd['suite_file']}`",
            f"- Run metadata: `{rel_run}/run.yaml`", f"- Timestamp: `{rd['timestamp']}`",
            f"- Measured: tenferro-sci-rs `{rd['tenferro_sci_rs']['commit']}` (`specials`)",
            f"- Timing policy: `docs/timing-policy.md`; analysis `{rel_run}/analysis/timing.json`", "",
            "Generated by `scripts/publish_results.py timing` from the run above; do not edit. "
            "Throughput and latency rows are separate tables and are never compared with each other.", ""]
    body = (an / "timing-tables.md").read_text()
    body = body.split("\n", 1)[1] if body.startswith("# ") else body
    md = "\n".join(head) + body
    rows = []
    for c in plan["cells"]:
        e = res["cells"][c["id"]]
        a = e.get("A") or {}
        st = a.get("stats") or {}
        row = {"case": c["stem"], "group": f"{c['regime']} {c.get('label', '')}".strip(), "backend": c["arm"],
               "regime": c["mode"], "median": st.get("median"), "ci_lo": st.get("lo"), "ci_hi": st.get("hi"),
               "aa_ratio": e.get("aa_ratio"), "status": "ok" if st else (a.get("check") or "missing"),
               "verified": a.get("check") == "ok"}
        if a.get("discard_reason"):
            row["reason"] = a["discard_reason"]
        rows.append(row)
    summary = {"schema_version": 1, "target_profile": profile, "suite_id": suite, "timestamp": rd["timestamp"],
               "tenferro_sci_rs_commit": rd["tenferro_sci_rs"]["commit"],
               "source_runs": [{"run": rel_run, "analysis": layout.rel(an / "timing.json"), "sha256": _sha(an / "timing.json")}],
               "hardware": {"cpu": rd["host"].get("cpu"), "platform": rd["host"].get("platform")}, "unit": "ns/call",
               "aa": res["aa"], "rows": rows}
    bad = schema.validate(summary, "timing-summary")
    if bad:
        sys.exit("timing summary does not match its schema: " + "; ".join(bad[:5]))
    return md, json.dumps(summary, indent=1) + "\n", layout.RESULT_PAGES / profile / DEVICE / "timing.md"


RENDER = {"cpu/accuracy": render_accuracy, "cpu/timing": render_timing,
          "cpu/minimize": solver_suite.render, "cpu/interpolate": solver_suite.render}


def publish(kind: str, run: Path) -> int:
    md, summary, out = RENDER[f"cpu/{kind}"](run)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    out.with_suffix(".summary.json").write_text(summary)
    print(f"wrote {layout.rel(out)} and {layout.rel(out.with_suffix('.summary.json'))}")
    return 0


def check() -> int:
    """Every maintained page that has a summary sidecar, re-rendered from the run it names."""
    bad = 0
    pages = 0
    for profile, info in runrecord.declared_profiles().items():
        if info["role"] != "maintained":
            continue
        for side in sorted((layout.RESULT_PAGES / profile / DEVICE).glob("*.summary.json")):
            doc = json.loads(side.read_text())
            run = layout.ROOT / doc["source_runs"][0]["run"]
            md, summary, out = RENDER[doc["suite_id"]](run)
            page = side.with_name(side.name.replace(".summary.json", ".md"))
            pages += 1
            for path, want in ((page, md), (side, summary)):
                have = path.read_text() if path.exists() else ""
                if have != want:
                    bad += 1
                    print(f"STALE {layout.rel(path)} (re-rendered from {doc['source_runs'][0]['run']})")
                    sys.stdout.writelines(list(difflib.unified_diff(have.splitlines(True), want.splitlines(True),
                                                                    "committed", "re-rendered", n=1))[:40])
    print(f"{pages} pages checked, {bad} stale files")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("kind", nargs="?", choices=("accuracy", "timing", "minimize", "interpolate"))
    ap.add_argument("--run", default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        return check()
    if not args.kind or not args.run:
        ap.error("accuracy|timing --run <run directory>, or --check")
    return publish(args.kind, layout.ROOT / args.run if not Path(args.run).is_absolute() else Path(args.run))


if __name__ == "__main__":
    sys.exit(main())
