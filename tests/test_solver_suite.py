"""The minimize and interpolate suites (scripts/solver_suite.py): the declarations against the
reference data at the pin (when the checkout is there), the page renderer and the host refusal."""

import copy
import json
import os
import re
from pathlib import Path

import pytest
import yaml

import solver_suite
from benchlib import layout, solver_metrics, timestats

DATA = solver_suite.SRC / "crates"
ROOT = Path(__file__).resolve().parents[1]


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
    assert (f"| `{commit}` | p | BFGS | scipy | 2 | 3 / 3 | 0.0e+00 | 0.0e+00 | 2 | 1.000 | ok | h | 16 | "
            "3000 / 3000 | 7 |") in lines
    assert json.loads(summary)["tenferro_sci_rs"] == commit and out.name == "minimize.md"


def test_page_says_why_the_pin_does_not_contain_main(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    commit = solver_suite.pin()
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(
        {"suite_id": "cpu/minimize", "target_profile": "evo2-zen5-16c-smt-off", "timestamp": "t",
         "tenferro_sci_rs": {"commit": commit}, "harness": {"commit": "1" * 40}}))
    row = {"hostname": "h", "nproc": 16, "mhz": 3000, "slurm_job_id": "7", "id": "p", "method": "BFGS",
           "arm": "scipy", "nit": 2, "nfev": 3, "njev": 3, "gnorm_inf": 0.0, "termination": "ok",
           "solve_ns": [4000.0]}
    rep = {"rows": [row]}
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
    rep = {"rows": [{"id": f"p{index}", "arm": "scipy", "solve_ns": [1000.0]}], "mhz": {"median": 3000},
           "isolation": {"verdict": "CLEAN"}}
    doc = {"suite": "minimize", "index": index, "cells": 2, "name": f"p{index}", "dry_run": False,
           "slurm_job_id": str(index), "started": "2026-12-22T00:00:00Z", "power": {},
           "replicates": {"A": rep, "B": copy.deepcopy(rep)}}
    doc |= {k: "same" for k in solver_suite.SAME_IN_EVERY_CELL if k not in ("cells", "suite")}
    return doc | changes


def test_merge_keeps_every_cell_and_records_its_host_and_clock():
    doc = solver_suite.merge([a_cell(1), a_cell(0)])
    assert [r["id"] for r in doc["replicates"]["A"]["rows"]] == ["p0", "p1"]
    assert doc["replicates"]["B"]["rows"][1] == {"id": "p1", "arm": "scipy", "solve_ns": [1000.0],
                                                 "hostname": "same", "nproc": "same", "mhz": 3000,
                                                 "slurm_job_id": "1"}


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


@pytest.mark.parametrize("x,g,bounds,want", [
    ([0.5, -1.0], [-1.5, 0.0], [(None, 0.5), (None, None)], 0.0),  # upper bound, outward
    ([0.0, 0.0], [2.0, -3.0], [(0.0, None), (None, None)], 3.0),  # lower bound, outward in x0
    ([0.5, 0.0], [1.5, -0.2], [(None, 0.5), (None, None)], 1.5),  # bound, inward gradient kept
    ([0.1], [2.0], [(0.0, 1.0)], 0.1),  # interior near lower bound: clipped by distance
    ([0.3, -0.4], [0.1, -0.9], [(-2.0, 2.0), (-2.0, 2.0)], 0.9),  # interior
    ([1.0, 1.0], [-4.0, 0.5], [(0.0, 2.0), (0.0, 3.0)], 1.0),  # clipped by both bounds
    ([0.5, 0.5], [3.0, -3.0], [(0.5, 0.5), (None, None)], 3.0),  # fixed coordinate zeroed
    ([1.0, 1.0], [-4.0, 0.5], None, 4.0),  # no bounds: raw norm
])
def test_projected_gradient_norm_inf(x, g, bounds, want):
    assert solver_metrics.projected_gradient_norm_inf(x, g, bounds) == want


def test_projected_gradient_rejects_mismatched_shapes():
    with pytest.raises(ValueError):
        solver_metrics.projected_gradient_norm_inf([0.0], [0.0, 1.0])
    with pytest.raises(ValueError):
        solver_metrics.projected_gradient_norm_inf([0.0], [0.0], [(None, None), (None, None)])


def committed(suite):
    path = next((ROOT / "data" / "results" / "evo2-zen5-16c-smt-off" / "cpu" / suite).glob("*/samples.json"))
    return json.loads(path.read_text())


@pytest.mark.parametrize("suite", ["minimize", "interpolate"])
def test_committed_runs_pass_the_aa_gate(suite):
    gates = solver_suite.check_aa(suite, committed(suite))
    assert all(g["verdict"] == "PASS" for g in gates.values())


@pytest.mark.parametrize("suite,metric", [("minimize", "solve_ns"), ("interpolate", "fit_ns"),
                                           ("interpolate", "eval_ns_per_point")])
def test_inconclusive_aa_metric_is_refused(suite, metric):
    doc = copy.deepcopy(committed(suite))
    for row in doc["replicates"]["B"]["rows"]:
        row[metric] = [1.04 * v for v in row[metric]]
    with pytest.raises(SystemExit, match=rf"{suite} A/A {metric} is INCONCLUSIVE"):
        solver_suite.check_aa(suite, doc)


def test_merge_refuses_an_inconclusive_run():
    first, second = a_cell(0), a_cell(1)
    for cell in (first, second):
        cell["replicates"]["B"]["rows"][0]["solve_ns"] = [1040.0]
    with pytest.raises(SystemExit, match="minimize A/A solve_ns is INCONCLUSIVE"):
        solver_suite.merge([first, second])


def test_aa_gate_fails_closed_on_malformed_rows():
    base = committed("minimize")
    bad = copy.deepcopy(base)
    bad["replicates"]["A"]["rows"].append(copy.deepcopy(bad["replicates"]["A"]["rows"][0]))
    with pytest.raises(SystemExit, match="duplicate replicate A row"):
        solver_suite.check_aa("minimize", bad)
    bad = copy.deepcopy(base)
    bad["replicates"]["B"]["rows"].pop()
    with pytest.raises(SystemExit, match="A/A rows differ"):
        solver_suite.check_aa("minimize", bad)
    bad = copy.deepcopy(base)
    bad["replicates"]["A"]["rows"][0]["solve_ns"] = []
    with pytest.raises(SystemExit, match="has no solve_ns"):
        solver_suite.check_aa("minimize", bad)
    bad = copy.deepcopy(base)
    bad["replicates"]["A"]["rows"][0]["solve_ns"] = [1.0, float("nan")]
    with pytest.raises(SystemExit, match="invalid solve_ns sample"):
        solver_suite.check_aa("minimize", bad)
    bad = copy.deepcopy(base)
    bad["replicates"]["A"]["rows"][0]["solve_ns"] = [0.0]
    with pytest.raises(SystemExit, match="invalid solve_ns sample"):
        solver_suite.check_aa("minimize", bad)



def test_aa_gate_refuses_median_ok_with_more_than_five_percent_outside():
    ratios = [1.0] * 18 + [0.85] * 2
    gate = timestats.aa_gate(ratios)
    assert gate["verdict"] == "INCONCLUSIVE"
    assert gate["median_ratio"] == 1.0 and gate["median_in_range"] and not gate["fraction_ok"]
    assert gate["cells_outside"] == 2 and gate["cells"] == 20
    rows_a, rows_b = [], []
    for i, ratio in enumerate(ratios):
        base = {"hostname": "h", "nproc": 16, "mhz": 3000, "slurm_job_id": "7", "id": f"p{i}",
                "method": "BFGS", "arm": "scipy", "nit": 1, "nfev": 2, "njev": 2, "gnorm_inf": 0.0,
                "termination": "ok"}
        rows_a.append(dict(base, solve_ns=[1000.0]))
        rows_b.append(dict(base, solve_ns=[1000.0 * ratio]))
    doc = {"versions": {}, "replicates": {"A": {"rows": rows_a}, "B": {"rows": rows_b}}}
    with pytest.raises(SystemExit, match="minimize A/A solve_ns is INCONCLUSIVE \\(median ratio 1.0000, 2 of 20 cells outside"):
        solver_suite.check_aa("minimize", doc)


def test_replay_sidecar_checks_f_and_gnorm_bit_exact_and_covers_every_bounded_row():
    run = ROOT / "data" / "results" / "evo2-zen5-16c-smt-off" / "cpu" / "minimize" / "20261223_015009"
    doc = json.loads((run / "samples.json").read_text())
    bounded = set(solver_suite.declaration("minimize")["lbfgsb_runs"])
    replay = solver_suite.load_replay_sidecar(run, doc, bounded)
    key = ("bounded_rosenbrock", "L-BFGS-B", "scipy")
    assert replay["projected"][key] == 4.002616460762494e-09
    assert replay["versions"]["scipy"] == "1.16.3" and replay["versions"]["numpy"] == "2.5.5"
    bad = copy.deepcopy(doc)
    for row in bad["replicates"]["B"]["rows"]:
        if (row["id"], row["method"], row["arm"]) == key:
            row["gnorm_inf"] = 4.002527642920518e-09
    with pytest.raises(SystemExit, match="not bit-exact equal to samples.json replicate B"):
        solver_suite.load_replay_sidecar(run, bad, bounded)
    bad = copy.deepcopy(doc)
    for name in ("A", "B"):
        bad["replicates"][name]["rows"] = [r for r in bad["replicates"][name]["rows"] if r["id"] != "start_outside_box"]
    with pytest.raises(SystemExit, match="rows do not match the bounded rows"):
        solver_suite.load_replay_sidecar(run, bad, bounded)


def test_committed_minimize_page_discloses_the_replay_sidecar(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    run = ROOT / "data" / "results" / "evo2-zen5-16c-smt-off" / "cpu" / "minimize" / "20261223_015009"
    page = solver_suite.render(run)[0]
    assert "replay_gnorm_projected.json" in page
    assert "not from Slurm jobs 1528..1532" in page
    assert "scipy 1.16.3" in page and "numpy 2.5.5" in page
    assert "| bounded_rosenbrock | L-BFGS-B | scipy | 19 | 27 / 27 | 4.0e-09 | 4.0e-09 |" in page


def test_page_reports_projected_gradient_and_marks_missing_historical_data(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    commit = "0" * 40
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(
        {"suite_id": "cpu/minimize", "target_profile": "zen3plus-cpu", "timestamp": "t",
         "tenferro_sci_rs": {"commit": commit}, "harness": {"commit": "1" * 40}}))
    def row(id, gnorm_inf, **extra):
        return {"hostname": "h", "nproc": 16, "mhz": 3000, "slurm_job_id": "7", "id": id,
                "method": "L-BFGS-B", "arm": "scipy", "nit": 2, "nfev": 3, "njev": 3,
                "gnorm_inf": gnorm_inf, "termination": "ok", "solve_ns": [4000.0], **extra}
    rows = [row("active_bound_quadratic", 1.5, gnorm_projected_inf=0.0),
            row("inactive_bounds_quadratic", 1.1e-16),
            row("rosen2_a", 3.2e-08)]
    rep = {"rows": rows}
    (tmp_path / "samples.json").write_text(json.dumps({"versions": {}, "replicates": {"A": rep, "B": rep}}))
    page = solver_suite.render(tmp_path)[0]
    assert "| active_bound_quadratic | L-BFGS-B | scipy | 2 | 3 / 3 | 0.0e+00 | 1.5e+00 |" in page
    assert "| inactive_bounds_quadratic | L-BFGS-B | scipy | 2 | 3 / 3 | not recorded | 1.1e-16 |" in page
    assert "| rosen2_a | L-BFGS-B | scipy | 2 | 3 / 3 | 3.2e-08 | 3.2e-08 |" in page


def test_render_refuses_an_inconclusive_run(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    commit = "0" * 40
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(
        {"suite_id": "cpu/minimize", "target_profile": "zen3plus-cpu", "timestamp": "t",
         "tenferro_sci_rs": {"commit": commit}, "harness": {"commit": "1" * 40}}))
    a = {"hostname": "h", "nproc": 16, "mhz": 3000, "slurm_job_id": "7", "id": "p", "method": "BFGS",
         "arm": "scipy", "nit": 2, "nfev": 3, "njev": 3, "gnorm_inf": 0.0, "termination": "ok",
         "solve_ns": [4000.0]}
    b = dict(a, solve_ns=[4160.0])
    (tmp_path / "samples.json").write_text(json.dumps(
        {"versions": {}, "replicates": {"A": {"rows": [a]}, "B": {"rows": [b]}}}))
    with pytest.raises(SystemExit, match="minimize A/A solve_ns is INCONCLUSIVE"):
        solver_suite.render(tmp_path)


def test_interpolate_page_reports_eval_aa(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "RESULT_PAGES", tmp_path / "result")
    commit = "0" * 40
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(
        {"suite_id": "cpu/interpolate", "target_profile": "zen3plus-cpu", "timestamp": "t",
         "tenferro_sci_rs": {"commit": commit}, "harness": {"commit": "1" * 40}}))
    row = {"hostname": "h", "nproc": 16, "mhz": 3000, "slurm_job_id": "7", "id": "c", "arm": "scipy",
           "samples": 11, "terms": 3, "max_error": 1e-12, "fit_ns": [2000.0],
           "eval_ns_per_point": [100.0]}
    rep = {"rows": [row]}
    other = {"rows": [dict(row, fit_ns=[2040.0], eval_ns_per_point=[102.0])]}
    (tmp_path / "samples.json").write_text(json.dumps({"versions": {}, "replicates": {"A": rep, "B": other}}))
    page = solver_suite.render(tmp_path)[0]
    assert "| A/A fit | A/A eval |" in page
    assert "| 1.020 | 1.020 |" in page


def test_dry_timing_clears_isolation_tick_quantization():
    t = solver_suite.DRY_TIMING
    min_arm_s = (t["prime_ms"] + t["reps"] * t["min_rep_ms"]) / 1e3
    tick_s = 1.0 / os.sysconf("SC_CLK_TCK")
    assert 2 * tick_s / min_arm_s < solver_suite.isolation.FOREIGN_MAX_FRAC
