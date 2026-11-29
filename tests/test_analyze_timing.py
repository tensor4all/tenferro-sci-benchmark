"""scripts/analyze_timing.py and scripts/benchlib/timestats.py: the bootstrap interval, the A/A gate at its
edges, and the rejection of attempts that are not CLEAN."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_timing  # noqa: E402
import time_suite  # noqa: E402

from benchlib import timestats  # noqa: E402

REPS = [10.0, 10.2, 9.9, 10.1, 10.4, 9.8, 10.0, 10.3, 10.1, 9.95, 10.05, 10.2, 9.9, 10.0, 12.0]


def test_bootstrap_is_deterministic_per_key():
    a = timestats.median_ci(REPS, "A/cell")
    assert a == timestats.median_ci(REPS, "A/cell")
    assert a[0] == float(np.median(REPS))
    assert a[1] <= a[0] <= a[2]
    # With few resamples the interval moves with the stream: the same key gives the same interval,
    # different keys give different ones.
    x = list(np.random.default_rng(3).normal(10.0, 0.5, 15))
    few = [timestats.median_ci(x, f"A/c{i}", resamples=37) for i in range(20)]
    assert few == [timestats.median_ci(x, f"A/c{i}", resamples=37) for i in range(20)]
    assert len(set(few)) > 5


def test_bootstrap_of_constant_samples_is_a_point():
    assert timestats.median_ci([5.0] * 15, "k") == (5.0, 5.0, 5.0)


def test_bootstrap_rejects_non_finite():
    with pytest.raises(ValueError):
        timestats.median_ci([1.0, float("nan")], "k")


def ratios(median, outside, n=100):
    """n ratios with the given median and `outside` of them beyond [0.90, 1.10]."""
    r = [median] * (n - outside) + [1.5] * (outside // 2) + [0.5] * (outside - outside // 2)
    return r


@pytest.mark.parametrize("med,verdict", [(0.97, "PASS"), (1.03, "PASS"), (0.9699, "INCONCLUSIVE"), (1.0301, "INCONCLUSIVE")])
def test_aa_median_range_is_closed(med, verdict):
    assert timestats.aa_gate(ratios(med, 0))["verdict"] == verdict


def test_aa_five_percent_outside_passes_six_does_not():
    assert timestats.aa_gate(ratios(1.0, 5))["verdict"] == "PASS"
    g = timestats.aa_gate(ratios(1.0, 6))
    assert g["verdict"] == "INCONCLUSIVE" and g["cells_outside"] == 6 and g["median_in_range"]


def test_aa_cell_range_is_closed():
    g = timestats.aa_gate([0.90] * 50 + [1.10] * 50 + [1.0])
    assert g["cells_outside"] == 0
    g = timestats.aa_gate([0.8999] * 3 + [1.0] * 97)
    assert g["cells_outside"] == 3


# --- a synthetic run: two chunks, attempts with and without CLEAN reports ---------------------------


def make_run(tmp_path, b_chunk1_clean=True):
    cells = [{"id": f"arm{a}.j0.f64.b0.throughput", "arm": f"arm{a}", "function": "j0", "order": None, "type": "f64",
              "stem": "j0.f64", "regime": "b0", "label": "|x| in [0, 5)", "mode": "throughput", "r_points": 100, "distinct": 100,
              "dropped": 0, "chunk": a // 2} for a in range(4)]
    cells[0]["arm"] = "specials"
    cells[0]["id"] = "specials.j0.f64.b0.throughput"
    plan = {"campaign": {"commit": "x"}, "measured_pin": "p", "settings": {}, "cells": cells,
            "chunks": [{"chunk": 0}, {"chunk": 1}], "not_timed": []}
    (tmp_path / "plan.json").write_text(json.dumps(plan))

    def attempt(suite, k, att, verdict, scale):
        d = tmp_path / f"suite-{suite}" / f"chunk-{k:03d}" / f"attempt-{att}"
        d.mkdir(parents=True)
        rp = time_suite.report_path(tmp_path, suite, k, att)
        (d / "chunk.json").write_text(json.dumps({"status": "complete", "isolation": {"gate": "test-gate", "gate_report": str(rp)}}))
        for c in cells:
            if c["chunk"] == k:
                ns = [v * scale * (1 + int(c["arm"][-1:] == "3")) for v in REPS]
                (d / f"{c['id']}.json").write_text(json.dumps({"id": c["id"], "check": "ok", "exit": 0, "result": {"ns_per_call": ns}}))
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps({"verdict": verdict, "exit": 0, "reasons": [] if verdict == "CLEAN" else ["busy"],
                                  "cmd": f"... --suite {suite} --chunk {k} --attempt {att} --isolation-report ..."}))

    attempt("A", 0, 1, "CONTAMINATED", 5.0)  # rejected: its 5x timings must not be used
    attempt("A", 0, 2, "CLEAN", 1.0)
    attempt("A", 1, 1, "CLEAN", 1.0)
    attempt("B", 0, 1, "CLEAN", 1.01)
    attempt("B", 1, 1, "CLEAN" if b_chunk1_clean else "CONTAMINATED", 1.01)
    return tmp_path


def test_contaminated_attempt_is_rejected_and_rerun_counts(tmp_path):
    res = analyze_timing.analyse(make_run(tmp_path))
    assert res["complete"]
    assert res["rejected"] == [{"suite": "A", "chunk": 0, "attempt": 1, "reason": "verdict CONTAMINATED: busy"}]
    st = res["cells"]["specials.j0.f64.b0.throughput"]
    assert st["A"]["attempt"] == 2 and st["A"]["stats"]["median"] == pytest.approx(np.median(REPS))
    assert st["aa_ratio"] == pytest.approx(1.01)
    assert res["aa"]["verdict"] == "PASS" and res["aa"]["cells"] == 4


def test_suite_without_a_clean_chunk_is_incomplete(tmp_path):
    res = analyze_timing.analyse(make_run(tmp_path, b_chunk1_clean=False))
    assert not res["complete"] and res["missing_chunks"]["B"] == [1]
    assert res["aa"]["verdict"] == "INCOMPLETE"


def test_tables_and_follow_ups(tmp_path):
    res = analyze_timing.analyse(make_run(tmp_path))
    res["follow_ups"] = analyze_timing.follow_ups(res["plan"], res["cells"])
    assert res["follow_ups"] == []  # specials is not the slow one here
    md = analyze_timing.tables(res)
    assert "**A/A: PASS**" in md and "| arm3 |" in md and "## Rejected attempts" in md
    # make specials 3x slower than arm1
    for p in tmp_path.glob("suite-A/chunk-000/attempt-2/specials.*.json"):
        r = json.loads(p.read_text())
        r["result"]["ns_per_call"] = [3 * v for v in r["result"]["ns_per_call"]]
        p.write_text(json.dumps(r))
    res = analyze_timing.analyse(tmp_path)
    fu = analyze_timing.follow_ups(res["plan"], res["cells"])
    assert len(fu) == 1 and fu[0]["fastest"] == "arm1" and fu[0]["factor"] == pytest.approx(3.0)
