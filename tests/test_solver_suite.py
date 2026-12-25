"""The minimize and interpolate suites (scripts/solver_suite.py): the declarations against the
reference data at the pin (when the checkout is there), the page renderer and the host refusal."""

import json
import os
import re

import pytest
import yaml

import solver_suite
from benchlib import layout

DATA = solver_suite.SRC / "crates"


def test_pin_is_a_full_commit():
    assert re.fullmatch(r"[0-9a-f]{40}", solver_suite.pin())


@pytest.mark.skipif(not DATA.exists(), reason="src/solvers/build.sh has not made the checkout")
def test_declared_problems_exist_in_the_reference_data():
    items = solver_suite.build_input("minimize", solver_suite.SMOKE_TIMING)["items"]
    decl = solver_suite.declaration("minimize")
    assert len(items) == len(decl["bfgs_runs"]) * len(decl["methods"]) + len(decl["lbfgsb_runs"])
    cases = solver_suite.build_input("interpolate", solver_suite.SMOKE_TIMING)["items"]
    assert cases and all(len(c["x_re"]) >= decl_min() and len(c["z_re"]) == len(c["x_re"]) - 1 for c in cases)


def decl_min():
    return solver_suite.declaration("interpolate")["min_samples"]


def test_formal_run_refuses_another_machine(monkeypatch):
    monkeypatch.setattr(solver_suite.runrecord, "host_record", lambda: {"cpu": "Some Other CPU"})
    with pytest.raises(SystemExit, match="refusing"):
        solver_suite.check_host("zen3plus-cpu")


def test_page_has_the_full_pin_in_its_table_header(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    commit = "0" * 40
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(
        {"suite_id": "cpu/minimize", "target_profile": "zen3plus-cpu", "timestamp": "t",
         "tenferro_sci_rs": {"commit": commit},
         "harness": {"commit": "1" * 40}}))
    row = {"hostname": "h", "nproc": 16, "mhz": 3000, "slurm_job_id": "7", "id": "p", "method": "BFGS", "arm": "scipy", "nit": 2, "nfev": 3, "njev": 3, "gnorm_inf": 0.0,
           "termination": "ok", "solve_ns": [4000.0]}
    rep = {"rows": [row]}
    (tmp_path / "samples.json").write_text(json.dumps({"versions": {}, "replicates": {"A": rep, "B": rep}}))
    page, summary, out = solver_suite.render(tmp_path)
    lines = page.splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith("| tenferro-sci-rs | problem"))
    assert lines[header - 2] == f"tenferro-sci-rs `{commit}`"
    assert lines[0] == f"tenferro-sci-rs `{commit}`"
    assert f"| `{commit}` | p | BFGS | scipy | 2 | 3 / 3 | 0.0e+00 | 2 | 1.000 | ok | h | 16 | 3000 / 3000 | 7 |" in lines
    assert json.loads(summary)["tenferro_sci_rs"] == commit and out.name == "minimize.md"


def test_page_says_why_the_pin_does_not_contain_main(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    commit = solver_suite.pin()
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(
        {"suite_id": "cpu/minimize", "target_profile": "evo2-zen5-16c-smt-off", "timestamp": "t",
         "tenferro_sci_rs": {"commit": commit}, "harness": {"commit": "1" * 40}}))
    rep = {"rows": []}
    (tmp_path / "samples.json").write_text(json.dumps({"versions": {}, "replicates": {"A": rep, "B": rep}}))
    lines = solver_suite.render(tmp_path)[0].splitlines()
    assert lines[0] == f"tenferro-sci-rs `{commit}`"
    assert "does not contain tenferro-sci-rs `main`" in lines[1]


@pytest.mark.parametrize("boost,governors,word",[("on", ["performance"], "boost"),
                                                  ("off", ["powersave"], "governors")])
def test_formal_run_refuses_boost_or_another_governor(monkeypatch, boost, governors, word):
    monkeypatch.setattr(solver_suite.runrecord, "host_record",
                        lambda: {"cpu": "AMD RYZEN AI MAX+ 395 w/ Radeon 8060S"})
    monkeypatch.setattr(solver_suite, "power_state", lambda: {"boost": boost, "governors": governors})
    with pytest.raises(SystemExit, match=word):
        solver_suite.check_host("evo2-zen5-16c-smt-off")


@pytest.mark.parametrize("job_id", [None, ""])
def test_formal_cell_requires_slurm_job_id(monkeypatch, tmp_path, job_id):
    if job_id is None:
        monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    else:
        monkeypatch.setenv("SLURM_JOB_ID", job_id)
    with pytest.raises(SystemExit, match="formal cell requires SLURM_JOB_ID"):
        solver_suite.cell("minimize", 0, "evo2-zen5-16c-smt-off", tmp_path, dry=False)
    assert not list(tmp_path.iterdir())


def a_cell(index, **changes):
    rep = {"rows": [{"id": f"p{index}", "arm": "scipy"}], "mhz": {"median": 3000},
           "isolation": {"verdict": "CLEAN"}}
    doc = {"index": index, "cells": 2, "name": f"p{index}", "dry_run": False, "slurm_job_id": str(index),
           "started": "2026-12-22T00:00:00Z", "power": {}, "replicates": {"A": rep, "B": rep}}
    doc |= {k: "same" for k in solver_suite.SAME_IN_EVERY_CELL if k != "cells"}
    return doc | changes


def test_merge_keeps_every_cell_and_records_its_host_and_clock():
    doc = solver_suite.merge([a_cell(1), a_cell(0)])
    assert [r["id"] for r in doc["replicates"]["A"]["rows"]] == ["p0", "p1"]
    assert doc["replicates"]["B"]["rows"][1] == {"id": "p1", "arm": "scipy", "hostname": "same", "nproc": "same",
                                                 "mhz": 3000, "slurm_job_id": "1"}


@pytest.mark.parametrize("cells", [[a_cell(0)], [a_cell(0), a_cell(1, dry_run=True)],
                                   [a_cell(0), a_cell(1, binary_sha256="other")]])
def test_merge_refuses_a_missing_dry_or_differing_cell(cells):
    with pytest.raises(SystemExit, match="refusing"):
        solver_suite.merge(cells)


@pytest.mark.parametrize("replicate,got", [({"isolation": {"verdict": "CONTAMINATED"}}, "CONTAMINATED"),
                                           ({"isolation": {}}, "missing"), (None, "missing")])
def test_merge_requires_clean_isolation_for_both_replicates(replicate, got):
    second = a_cell(1)
    if replicate is None:
        del second["replicates"]["B"]
    else:
        second["replicates"]["B"] = second["replicates"]["B"] | replicate
    with pytest.raises(SystemExit, match=rf"cell 1 replicate B needs a CLEAN isolation verdict \(got {got}\)"):
        solver_suite.merge([a_cell(0), second])


@pytest.mark.parametrize("job_id", [None, ""])
def test_merge_requires_recorded_slurm_job_id(job_id):
    with pytest.raises(SystemExit, match="cell 1 has no Slurm job ID"):
        solver_suite.merge([a_cell(0), a_cell(1, slurm_job_id=job_id)])


def test_merge_rejects_null_median_mhz():
    second = a_cell(1)
    second["replicates"]["B"] = second["replicates"]["B"] | {"mhz": {"median": None}}
    with pytest.raises(SystemExit, match="cell 1 replicate B has no median MHz"):
        solver_suite.merge([a_cell(0), second])


def test_dry_timing_clears_isolation_tick_quantization():
    t = solver_suite.DRY_TIMING
    min_arm_s = (t["prime_ms"] + t["reps"] * t["min_rep_ms"]) / 1e3
    tick_s = 1.0 / os.sysconf("SC_CLK_TCK")
    assert 2 * tick_s / min_arm_s < solver_suite.isolation.FOREIGN_MAX_FRAC
