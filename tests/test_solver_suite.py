"""The minimize and interpolate suites (scripts/solver_suite.py): the declarations against the
reference data at the pin (when the checkout is there), the page renderer and the host refusal."""

import json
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
         "tenferro_sci_rs": {"commit": commit}}))
    row = {"id": "p", "method": "BFGS", "arm": "scipy", "nit": 2, "nfev": 3, "njev": 3, "gnorm_inf": 0.0,
           "termination": "ok", "solve_ns": [4000.0]}
    rep = {"rows": [row]}
    (tmp_path / "samples.json").write_text(json.dumps({"versions": {}, "replicates": {"A": rep, "B": rep}}))
    page, summary, out = solver_suite.render(tmp_path)
    lines = page.splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith("| problem"))
    assert lines[header - 2] == f"tenferro-sci-rs `{commit}`"
    assert "| p | BFGS | scipy | 2 | 3 / 3 | 0.0e+00 | 2 | 1.000 | ok |" in lines
    assert json.loads(summary)["tenferro_sci_rs"] == commit and out.name == "minimize.md"
