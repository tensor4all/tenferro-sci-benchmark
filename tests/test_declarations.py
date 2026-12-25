"""The declarations under benchmarks/ and the run records under data/results/ against the schemas
(schemas/) and against the code: the suites name the canonical functions, orders and arms; every
arm has its source, build script and contract; every run directory is where its run.yaml says."""

import sys
from pathlib import Path

import pytest
import yaml

from benchlib import layout, runrecord, schema
from benchlib.functions import FUNCS, ORDERS

ROOT = layout.ROOT
SUITES = sorted((ROOT / "benchmarks").glob("cpu/*.yaml"))
RUNS = sorted(layout.RESULTS.glob("*/*/*/*/run.yaml"))


def test_schema_validator_reports_what_it_checks():
    s = {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}, "b": {"enum": [1]}},
         "additionalProperties": False}
    assert schema.errors({"a": 1}, s) == []
    assert schema.errors({"a": True}, s) == ["$.a: bool, expected integer"]
    assert schema.errors({"b": 2, "c": 0}, s) == ["$: missing 'a'", "$.b: 2 not in [1]", "$: unexpected 'c'"]


def test_profiles_declare_this_campaigns_profiles():
    doc = yaml.safe_load((ROOT / "benchmarks" / "profiles.yaml").read_text())
    assert doc["maintained"] == ["evo2-zen5-16c-smt-off", "zen3plus-cpu"]
    for name in doc["maintained"] + (doc.get("optional") or []):
        assert name in doc["profiles"], name
    assert runrecord.declared_profiles()["zen3plus-cpu"]["role"] == "maintained"


@pytest.mark.parametrize("path", SUITES, ids=lambda p: str(p.relative_to(ROOT)))
def test_suite_declarations_validate(path):
    doc = yaml.safe_load(path.read_text())
    assert schema.validate(doc, "benchmark-suite") == []
    assert doc["suite_id"] == f"{path.parent.name}/{path.stem}"
    assert runrecord.SUITES[doc["suite_id"]] == str(path.relative_to(ROOT))


def test_accuracy_suite_names_the_canonical_functions_orders_and_arms():
    doc = yaml.safe_load((ROOT / "benchmarks" / "cpu" / "accuracy.yaml").read_text())
    assert doc["functions"] == list(FUNCS)
    assert doc["order_functions"] == [f for f in FUNCS if FUNCS[f].has_order]
    assert doc["orders"] == list(ORDERS)
    assert [a["name"] for a in doc["arms"]] == list(layout.ARMS)
    for a in doc["arms"]:
        assert ROOT / a["source"] == layout.arm_dir(a["name"]), a["name"]
        assert (ROOT / a["source"] / "build.sh").exists(), a["name"]
        assert layout.contract_path(a["name"]).exists(), a["name"]
    for f in doc["not_measured"]:
        assert f["arm"] in layout.ARMS and f["function"] in FUNCS


def test_timing_suite_is_the_decided_cell_list():
    """protocol §6, pre-run note of 2026-11-29: orders {0,1,2,5,10,31,32,100,1000}, latency on the
    mixed array only, mpfr106 and arb106 not timed, small bands kept."""
    cells = yaml.safe_load((ROOT / "benchmarks" / "cpu" / "timing.yaml").read_text())["cells"]
    assert cells["orders"] == [0, 1, 2, 5, 10, 31, 32, 100, 1000]
    assert set(cells["orders"]) <= set(ORDERS)
    assert cells["latency_regimes"] == "mixed"
    assert set(cells["arms_not_timed"]) == {"mpfr106", "arb106"}
    assert cells["min_band_points"] == 1


@pytest.mark.parametrize("path", RUNS, ids=lambda p: str(p.parent.relative_to(layout.RESULTS)))
def test_run_records_validate_and_match_their_directory(path):
    doc = yaml.safe_load(path.read_text())
    assert schema.validate(doc, "benchmark-run") == []
    ident = runrecord.identity(path.parent)
    assert {k: doc[k] for k in ident} == ident
    assert doc["target_profile"] in runrecord.declared_profiles()
    if "legacy_run_id" in doc:
        assert layout.LEGACY_RUNS[doc["legacy_run_id"]] == str(path.parent.relative_to(ROOT))
    for r in doc.get("records") or []:
        assert (path.parent / r["file"]).exists(), r["file"]
    for m in doc.get("manifests") if isinstance(doc.get("manifests"), list) else []:
        assert (path.parent / m["file"]).exists(), m["file"]


def test_every_legacy_run_has_its_record():
    for legacy, new in layout.LEGACY_RUNS.items():
        assert (ROOT / new / "run.yaml").exists(), legacy


def test_no_host_paths_in_declarations():
    for p in SUITES + [ROOT / "benchmarks" / "profiles.yaml"]:
        assert "/root/" not in p.read_text(), p
