"""scripts/time_suite.py: the bit-for-bit check of a timed cell against eval, the exceptions, the
cell order and chunking, the cost model, and which attempt of a chunk counts."""

import hashlib
import json
import math
import os
import stat
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import time_suite  # noqa: E402

from benchlib import regimes  # noqa: E402

FAKE_ARM = """#!{py}
# A stand-in arm: `time` evaluates 2*x (or x+1 with FAKE_WRONG set) over the input and prints the
# contract's JSON with the SHA-256 of its outputs.
import hashlib, json, os, sys
import numpy as np
a = sys.argv[1:]
x = np.fromfile(a[a.index("--input") + 1], dtype="<f8")
y = x + 1.0 if os.environ.get("FAKE_WRONG") else 2.0 * x
print(json.dumps({{"ns_per_call": [1.0, 1.1, 0.9], "rep_ms": [1, 1, 1], "calls_per_rep": len(x), "passes_per_rep": 1,
                  "prime_ms_actual": 1.0, "points": len(x), "outputs_sha256": hashlib.sha256(y.astype("<f8").tobytes()).hexdigest()}}))
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    exe = tmp_path / "fake-arm"
    exe.write_text(FAKE_ARM.format(py=sys.executable))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    r = np.array([1.5, -2.0, 3.25, 7.0, 0.125, 9.0])  # "R"
    ev = 2.0 * r  # "eval" outputs on R
    idx = np.array([4, 0, 0, 5])
    arr = tmp_path / "a.bin"
    arr.write_bytes(regimes.gather(r, "f64", idx).astype("<f8").tobytes())
    plan = {"arms": {"fake": {"binary": str(exe)}}}
    cell = {"id": "fake.x.f64.b0.throughput", "arm": "fake", "function": "x", "order": None, "type": "f64",
            "stem": "x.f64", "regime": "b0", "mode": "throughput", "array": str(arr), "points": 4,
            "expected_sha256": regimes.expected_sha256(ev, "f64", idx), "exception": None}
    monkeypatch.delenv("FAKE_WRONG", raising=False)
    return plan, cell, tmp_path


S = {"prime_ms": 1.0, "reps": 3, "min_rep_ms": 1.0}


def test_matching_outputs_pass_the_check(fake):
    plan, cell, d = fake
    rec = time_suite.run_cell(plan, cell, S, d / "out", 60)
    assert rec["check"] == "ok" and not rec["discarded"]
    assert json.loads((d / "out" / f"{cell['id']}.json").read_text())["check"] == "ok"


def test_differing_outputs_are_kept_and_discarded(fake, monkeypatch):
    plan, cell, d = fake
    monkeypatch.setenv("FAKE_WRONG", "1")
    rec = time_suite.run_cell(plan, cell, S, d / "out", 60)
    assert rec["check"] == "differs" and rec["discarded"] and rec["result"]["ns_per_call"]


def test_known_nonreproducible_cell_is_discarded_with_its_reason(fake, monkeypatch):
    plan, cell, d = fake
    cell["exception"] = {"kind": "nonreproducible", "reason": "cache"}
    monkeypatch.setenv("FAKE_WRONG", "1")
    rec = time_suite.run_cell(plan, cell, S, d / "out", 60)
    assert rec["check"] == "known" and rec["discarded"] and rec["discard_reason"] == "cache"


def test_failed_time_call(fake):
    plan, cell, d = fake
    cell["array"] = str(d / "missing.bin")
    rec = time_suite.run_cell(plan, cell, S, d / "out", 60)
    assert rec["check"] == "failed" and rec["discarded"]


def test_check_function():
    c = {"expected_sha256": "ab", "exception": None}
    assert time_suite.check(c, {"outputs_sha256": "ab"}) == "ok"
    assert time_suite.check(c, {"outputs_sha256": "cd"}) == "differs"
    assert time_suite.check(c, None) == "failed"
    assert time_suite.check({**c, "exception": {"reason": "r"}}, {"outputs_sha256": "cd"}) == "known"


def test_gsl_small_x_overflow_predicate():
    # n = 2: ln_pre1 = -2 ln(x/2) + ln(1!) > LOG_DBL_MAX - 3  <=>  x < 2 exp(-(LOG_DBL_MAX - 3)/2)
    edge = 2.0 * math.exp(-(time_suite.GSL_LOG_DBL_MAX - 3.0) / 2.0)
    x = np.array([edge / 2, edge * 2, 4.0, 6.0, 1e-300])
    assert list(time_suite.gsl_small_x_overflow(2, x)) == [True, False, False, False, True]
    assert not time_suite.gsl_small_x_overflow(1, x).any() and not time_suite.gsl_small_x_overflow(None, x).any()
    # n = 1000 overflows up to x ~ 362, but the small-x path only runs for x <= 5
    assert list(time_suite.gsl_small_x_overflow(1000, np.array([4.9, 5.1, 100.0]))) == [True, False, False]


def test_cost_model():
    s = {"prime_ms": 500.0, "reps": 15, "min_rep_ms": 200.0}
    assert time_suite.est_cell_s(0.1, 0.05, s) == pytest.approx(0.05 + 0.5 + 15 * 0.2)
    # a 300 ms pass: two passes of priming, one pass per repetition
    assert time_suite.est_cell_s(300.0, 0.0, s) == pytest.approx(0.6 + 15 * 0.3)


def cells_for(arms, regs=("b0", "b1", "mixed"), modes=("throughput", "latency")):
    return [{"id": f"{a}.{r}.{m}", "arm": a, "function": "j0", "order": None, "type": "f64", "regime": r, "mode": m, "est_s": 4.0}
            for a in arms for r in regs for m in modes]


def test_order_interleaves_arms_and_rotates():
    out = time_suite.order_cells(cells_for(["a", "b", "c"]))
    groups = [out[i:i + 3] for i in range(0, len(out), 3)]
    for g in groups:
        assert len({c["arm"] for c in g}) == 3 and len({(c["regime"], c["mode"]) for c in g}) == 1
    firsts = [g[0]["arm"] for g in groups]
    assert firsts[:3] == ["a", "b", "c"]
    assert out == time_suite.order_cells(list(reversed(cells_for(["a", "b", "c"]))))


def test_chunks_respect_the_target():
    cs = time_suite.order_cells(cells_for(["a", "b", "c"]))
    ch = time_suite.cut_chunks(cs, 13.0)
    assert [c["cells"] for c in ch] == [3] * 6 and all(c["est_s"] <= 13.0 for c in ch)
    assert sorted({c["chunk"] for c in cs}) == list(range(6))


def write_report(run, suite, k, att, verdict="CLEAN", exit_=0, cmd=None):
    """An external isolation gate's report: only `verdict` is required; `exit` and `cmd` are checked
    when present."""
    p = time_suite.report_path(run, suite, k, att)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"verdict": verdict, "exit": exit_, "reasons": [] if verdict == "CLEAN" else ["busy"],
                             "cmd": cmd or f"x time_suite.py run --run r --suite {suite} --chunk {k} --attempt {att} --isolation-report y"}))


def write_attempt(run, suite, k, att, ids, complete=True, gate=True, self_check=None):
    d = run / f"suite-{suite}" / f"chunk-{k:03d}" / f"attempt-{att}"
    d.mkdir(parents=True)
    iso = {"cpu": 8, "smt_siblings": [9], "gate": "test-gate" if gate else None,
           "gate_report": str(time_suite.report_path(run, suite, k, att)) if gate else None}
    if self_check is not None:
        iso["self_check"] = {"verdict": self_check, "reasons": [] if self_check == "CLEAN" else ["foreign time"]}
    (d / "chunk.json").write_text(json.dumps({"status": "complete" if complete else "running", "isolation": iso}))
    for i in ids:
        (d / f"{i}.json").write_text(json.dumps({"id": i}))


def test_which_attempt_counts(tmp_path):
    plan = {"cells": [{"id": "c1", "chunk": 0}, {"id": "c2", "chunk": 0}]}
    write_attempt(tmp_path, "A", 0, 1, ["c1", "c2"])
    write_report(tmp_path, "A", 0, 1, verdict="CONTAMINATED")
    assert time_suite.valid_attempt(tmp_path, plan, "A", 0) is None
    assert "CONTAMINATED" in time_suite.attempt_state(tmp_path, plan, "A", 0, 1)[1]
    write_attempt(tmp_path, "A", 0, 2, ["c1"])  # interrupted: a cell missing
    write_report(tmp_path, "A", 0, 2)
    assert time_suite.valid_attempt(tmp_path, plan, "A", 0) is None
    write_attempt(tmp_path, "A", 0, 3, ["c1", "c2"])
    write_report(tmp_path, "A", 0, 3, cmd="--suite A --chunk 0 --attempt 1")  # another command's report
    assert time_suite.valid_attempt(tmp_path, plan, "A", 0) is None
    write_attempt(tmp_path, "A", 0, 4, ["c1", "c2"])
    write_report(tmp_path, "A", 0, 4, exit_=1)
    assert time_suite.valid_attempt(tmp_path, plan, "A", 0) is None
    write_attempt(tmp_path, "A", 0, 5, ["c1", "c2"])
    write_report(tmp_path, "A", 0, 5)
    assert time_suite.valid_attempt(tmp_path, plan, "A", 0) == 5
    assert time_suite.chunk_attempts(tmp_path, "A", 0) == [1, 2, 3, 4, 5]


def test_self_check_decides_without_a_gate(tmp_path):
    plan = {"cells": [{"id": "c1", "chunk": 0}]}
    write_attempt(tmp_path, "A", 0, 1, ["c1"], gate=False, self_check="CONTAMINATED")
    ok, why = time_suite.attempt_state(tmp_path, plan, "A", 0, 1)
    assert not ok and "self-check CONTAMINATED" in why
    write_attempt(tmp_path, "A", 0, 2, ["c1"], gate=False)  # no self-check recorded
    assert not time_suite.attempt_state(tmp_path, plan, "A", 0, 2)[0]
    write_attempt(tmp_path, "A", 0, 3, ["c1"], gate=False, self_check="CLEAN")
    assert time_suite.attempt_state(tmp_path, plan, "A", 0, 3) == (True, "CLEAN (self-check)")
    assert time_suite.valid_attempt(tmp_path, plan, "A", 0) == 3


def test_gate_verdict_overrides_the_self_check(tmp_path):
    plan = {"cells": [{"id": "c1", "chunk": 0}]}
    write_attempt(tmp_path, "A", 0, 1, ["c1"], self_check="CLEAN")
    assert time_suite.attempt_state(tmp_path, plan, "A", 0, 1)[1].startswith("no isolation report")
    write_report(tmp_path, "A", 0, 1, verdict="CONTAMINATED")
    assert not time_suite.attempt_state(tmp_path, plan, "A", 0, 1)[0]
    write_attempt(tmp_path, "A", 0, 2, ["c1"], self_check="CONTAMINATED")
    write_report(tmp_path, "A", 0, 2)
    assert time_suite.attempt_state(tmp_path, plan, "A", 0, 2) == (True, "CLEAN (isolation gate)")


def test_attempts_recorded_before_the_isolation_record(tmp_path):
    # chunk.json of 2026-11-29 (before the restructure) names the gate's report as `report`.
    plan = {"cells": [{"id": "c1", "chunk": 0}]}
    d = tmp_path / "suite-A" / "chunk-000" / "attempt-1"
    d.mkdir(parents=True)
    (d / "c1.json").write_text("{}")
    rp = time_suite.report_path(tmp_path, "A", 0, 1)
    (d / "chunk.json").write_text(json.dumps({"status": "complete", "report": str(rp)}))
    write_report(tmp_path, "A", 0, 1, exit_=143)
    assert time_suite.attempt_state(tmp_path, plan, "A", 0, 1) == (False, "exit 143")


def test_formal_run_refuses_without_a_single_cpu(tmp_path, monkeypatch):
    plan = {"settings": {"prime_ms": 1.0, "reps": 1, "min_rep_ms": 1.0}, "arms": {}, "cells": [], "campaign": {"commit": "HEAD", "dirty": False}}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    monkeypatch.setattr(time_suite.os, "sched_getaffinity", lambda pid: {0, 1})
    monkeypatch.setattr(sys, "argv", ["time_suite.py", "run", "--run", str(tmp_path), "--suite", "A", "--chunk", "0"])
    with pytest.raises(SystemExit) as e:
        time_suite.main()
    assert "pinned to one isolated CPU" in str(e.value)


def test_commands_generic_and_gate_forms(tmp_path, monkeypatch, capsys):
    plan = {"chunks": [{"chunk": 0}, {"chunk": 1}], "cells": [{"id": "c1", "chunk": 0}, {"id": "c2", "chunk": 1}]}
    run = tmp_path / "run"
    run.mkdir()
    (run / "plan.json").write_text(json.dumps(plan))
    write_attempt(run, "A", 0, 1, ["c1"], gate=False, self_check="CLEAN")  # chunk 0 done
    monkeypatch.setattr(sys, "argv", ["time_suite.py", "commands", "--run", str(run), "--suite", "A", "--cpu", "5"])
    time_suite.main()
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and out[0].startswith("taskset -c 5 ") and "--chunk 1 --attempt 1" in out[0]
    monkeypatch.setattr(sys, "argv", ["time_suite.py", "commands", "--run", str(run), "--suite", "A",
                                      "--wrap", "gate --report {report} --label 'x {chunk}/{n}' --", "--gate", "g"])
    time_suite.main()
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and out[0].startswith("gate --report ") and "--label 'x 1/2'" in out[0]
    assert out[0].endswith("--isolation-gate g --isolation-report " + time_suite.rel(time_suite.report_path(run, "A", 1, 1)))


def test_same_code_compares_the_measured_paths():
    assert time_suite.same_code("HEAD")
    assert not time_suite.same_code("cfa95b1")  # before scripts/time_suite.py existed
