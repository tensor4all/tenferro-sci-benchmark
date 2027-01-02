"""The evo2 scripts read host settings from the campaign_toolkit host table."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from campaign_toolkit import hosts

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("bench_host", ROOT / "scripts" / "evo2" / "bench_host.py")
bench_host = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench_host)

HOSTS_YAML = """\
schema_version: 1
default: evo2
hosts:
  evo2:
    ssh_route: evo2
    ssh_route_env: EVO2_SSH
    hostname: EVO-X2
    hardware_profile: evo2-zen5-16c-smt-off
    work_root: $HOME/work
    notes: first bench host
  evo3:
    ssh_route: evo3
    hostname: EVO-X3
    hardware_profile: evo2-zen5-16c-smt-off
    work_root: $HOME/work3
    notes: made-up second host
"""


@pytest.fixture
def table(tmp_path):
    path = tmp_path / "hosts.yaml"
    path.write_text(HOSTS_YAML)
    return path


def test_default_is_evo2(table, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = bench_host.resolve_host_config(hosts_file=table)
    assert cfg["name"] == "evo2"
    assert cfg["hostname"] == "EVO-X2"
    assert cfg["hardware_profile"] == "evo2-zen5-16c-smt-off"
    assert cfg["work_root"] == "$HOME/work"
    assert cfg["work_root_expanded"] == str(tmp_path / "work")
    assert cfg["ssh_route"] == "evo2"


def test_second_host_uses_its_own_entry(table, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = bench_host.resolve_host_config(host_name="evo3", hosts_file=table)
    assert cfg["name"] == "evo3"
    assert cfg["hostname"] == "EVO-X3"
    assert cfg["work_root_expanded"] == str(tmp_path / "work3")
    assert cfg["ssh_route"] == "evo3"


def test_unknown_host_is_refused(table):
    with pytest.raises(hosts.HostError, match="unknown bench host"):
        bench_host.resolve_host_config(host_name="nope", hosts_file=table)


def test_hostname_check_accepts_each_host(table):
    assert bench_host.check_hostname_against_table("evo2", "EVO-X2", hosts_file=table) == "EVO-X2"
    assert bench_host.check_hostname_against_table("evo3", "EVO-X3", hosts_file=table) == "EVO-X3"


def test_hostname_check_refuses_mismatch(table):
    with pytest.raises(hosts.HostError, match="hostname mismatch"):
        bench_host.check_hostname_against_table("evo2", "EVO-X3", hosts_file=table)


def test_cli_lines_and_hostname_check(table, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("BENCH_HOSTS_FILE", str(table))
    assert bench_host.main(["--host", "evo3", "--format", "lines"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:4] == ["evo3", "evo3", "EVO-X3", "evo2-zen5-16c-smt-off"]
    assert bench_host.main(["--host", "evo3", "--check-hostname", "EVO-X3"]) == 0
    assert bench_host.main(["--host", "evo3", "--check-hostname", "EVO-X2"]) == 2
