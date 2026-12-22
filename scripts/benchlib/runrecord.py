"""Run directories and their `run.yaml` (docs/results.md).

A run lives in `data/results/<target_profile>/<suite_id>/<timestamp>/`, `<timestamp>` being the
UTC start as `YYYYMMDD_HHMMSS`. `run.yaml` says what the run is: the profile and suite, the measured
tenferro-sci-rs commit, the campaign (harness) commit, the host, and which files of the directory
are its records. It is written once, when the run directory is made, and never rewritten.
"""

from __future__ import annotations

import datetime as dt
import os
import platform
import re
from pathlib import Path

import yaml

from benchlib import layout, meta

SCHEMA_VERSION = 1
PROFILE_ENV = "BENCHMARK_TARGET_PROFILE"
SUITES = {"cpu/accuracy": "benchmarks/cpu/accuracy.yaml", "cpu/timing": "benchmarks/cpu/timing.yaml",
          "cpu/minimize": "benchmarks/cpu/minimize.yaml", "cpu/interpolate": "benchmarks/cpu/interpolate.yaml"}
_STAMP = re.compile(r"^\d{8}_\d{6}$")


def target_profile(explicit: str | None = None) -> str:
    """The target profile of a new run: `explicit`, else $BENCHMARK_TARGET_PROFILE. It must be a
    profile of benchmarks/profiles.yaml."""
    name = explicit or os.environ.get(PROFILE_ENV)
    if not name:
        raise SystemExit(f"name the target profile (--profile or ${PROFILE_ENV}); see benchmarks/profiles.yaml")
    known = declared_profiles()
    if name not in known:
        raise SystemExit(f"{name!r} is not a profile of benchmarks/profiles.yaml ({', '.join(sorted(known))})")
    return name


def declared_profiles() -> dict[str, dict]:
    doc = yaml.safe_load((layout.BENCHMARKS / "profiles.yaml").read_text()) or {}
    out = {}
    for role in ("maintained", "optional"):
        for name in doc.get(role) or []:
            out[str(name)] = {"role": role, **((doc.get("profiles") or {}).get(name) or {})}
    return out


def new_run_dir(suite_id: str, profile: str, when: dt.datetime | None = None) -> Path:
    if suite_id not in SUITES:
        raise SystemExit(f"unknown suite {suite_id!r} ({', '.join(SUITES)})")
    when = (when or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
    return layout.RESULTS / profile / suite_id / when.strftime("%Y%m%d_%H%M%S")


def identity(run_dir: Path) -> dict:
    """target_profile, suite_id and timestamp of a run directory, from its path."""
    rel = Path(run_dir).resolve().relative_to(layout.RESULTS.resolve()).parts
    if len(rel) != 4 or not _STAMP.match(rel[3]):
        raise SystemExit(f"{run_dir}: not data/results/<target_profile>/<group>/<suite>/<YYYYMMDD_HHMMSS>")
    stamp = dt.datetime.strptime(rel[3], "%Y%m%d_%H%M%S").replace(tzinfo=dt.timezone.utc)
    return {"target_profile": rel[0], "suite_id": f"{rel[1]}/{rel[2]}", "timestamp": stamp.isoformat().replace("+00:00", "Z")}


def host_record() -> dict:
    """The host as the run sees it: CPU model, platform, logical CPUs, SMT siblings and L3 domains
    (from sysfs where the kernel exposes them)."""
    cpu = ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    sib, l3 = set(), set()
    for d in sorted(Path("/sys/devices/system/cpu").glob("cpu[0-9]*")):
        for f, acc in ((d / "topology" / "thread_siblings_list", sib), (d / "cache" / "index3" / "shared_cpu_list", l3)):
            try:
                acc.add(f.read_text().strip())
            except OSError:
                pass
    l3_size = None
    try:
        l3_size = (Path("/sys/devices/system/cpu/cpu0/cache/index3/size")).read_text().strip()
    except OSError:
        pass
    return {"cpu": cpu, "platform": platform.platform(), "logical_cpus": os.cpu_count(),
            "smt_siblings": sorted(sib, key=lambda s: int(re.split(r"[-,]", s)[0])),
            "l3_domains": sorted(l3), "l3_size": l3_size}


def base_record(run_dir: Path, kind: str, status: str = "result") -> dict:
    """The fields every run.yaml starts with, for a run made now."""
    ident = identity(run_dir)
    pin = meta.measured_pin()
    checkout = layout.TENFERRO_SCI_RS
    dirty = None
    if (checkout / ".git").exists():
        dirty = meta.git_state(checkout)["dirty"]
    return {
        "schema_version": SCHEMA_VERSION,
        **ident,
        "suite_file": SUITES[ident["suite_id"]],
        "protocol_version": meta.PROTOCOL_VERSION,
        "kind": kind,
        "status": status,
        "tenferro_sci_rs": {"path": layout.rel(checkout), "commit": pin, "dirty": dirty},
        "harness": meta.git_state(),
        "host": host_record(),
    }


def write_run_yaml(run_dir: Path, doc: dict) -> Path:
    """Writes run.yaml once; an existing one is left as it is (a run's record is not rewritten)."""
    p = Path(run_dir) / "run.yaml"
    if p.exists():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100))
    return p
