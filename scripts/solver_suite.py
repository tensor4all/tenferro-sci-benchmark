"""The `minimize` and `interpolate` suites (benchmarks/cpu/{minimize,interpolate}.yaml).

    uv run --python 3.12 python -I scripts/solver_suite.py smoke <suite>
    uv run --python 3.12 python -I scripts/solver_suite.py cells <suite>
    uv run --python 3.12 python -I scripts/solver_suite.py cell <suite> K --profile P --out DIR   # under taskset -c CPU
    uv run --python 3.12 python -I scripts/solver_suite.py collect <suite> --profile P --out DIR
    uv run --python 3.12 python -I scripts/publish_results.py <suite> --run RUN

`smoke` checks that both arms run: tiny repetitions, printed, nothing written, not a measurement.
`cell` measures one item of the suite (one problem and method, or one AAA case): it refuses a host
that is not the profile's machine (CPU, boost, governor, CPU count), a process not pinned to one CPU
and a CPU that is not quiet; it runs A and B (the A/A replicate) and keeps the cell only when the
isolation self-check of both is CLEAN. `collect` makes a run directory from the cells of a whole
suite. `cell --dry-run` does the same with tiny repetitions and writes a file `collect` refuses.
Build first: src/solvers/build.sh. On evo2 the cells run one per Slurm job (scripts/evo2/)."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

from benchlib import isolation, layout, meta, runrecord, timestats  # noqa: E402

SUITES = ("minimize", "interpolate")
SRC = layout.TENFERRO_SCI_RS
PIN_FILE = layout.PIN_FILE
SYS_CPU = Path("/sys/devices/system/cpu")
MHZ_PERIOD_S = 0.25
BINARY = layout.ROOT / "src" / "solvers" / "target" / "release" / "solvers"
SMOKE_TIMING = {"prime_ms": 1, "reps": 3, "min_rep_ms": 2}
# Dry-run cells still run the 3% /proc/stat isolation self-check (SC_CLK_TCK = 100 -> 10 ms/tick);
# each arm runs ~1.1 s so 1-2 ticks of counter quantization stay well below FOREIGN_MAX_FRAC (0.03).
DRY_TIMING = {"prime_ms": 100, "reps": 5, "min_rep_ms": 200}
# Why a measured revision does not contain tenferro-sci-rs `main`; a page says so under its sha.
NOT_MAIN = {"74958ecdbc8c528b33e0b3f22476fa16cc287850":
            "This revision does not contain tenferro-sci-rs `main` (f324c43bdbfbc03b5b2db1a2f9473eb1596c556e on "
            "2026-12-22): it is the crate-rename (`tsci-*`) commit these suites are pinned to, an ancestor of `main`."}
# The bounded problems of crates/tsci-optimize/tests/lbfgsb_replay.rs.
BOUNDED = {"rosen2": ("rosen2", []), "active_quadratic": ("shifted_square", [2.0, -1.0]),
           "interior_quadratic": ("shifted_square", [0.3, -0.4]),
           "outside_quadratic": ("shifted_square", [0.25, 0.5])}


def declaration(suite: str) -> dict:
    return yaml.safe_load((layout.BENCHMARKS / "cpu" / f"{suite}.yaml").read_text())["defaults"]


def pin() -> str:
    return PIN_FILE.read_text().strip()


def read_csv(path: Path) -> dict[str, dict]:
    csv.field_size_limit(sys.maxsize)
    with path.open() as f:
        rows = csv.DictReader(line for line in f if not line.startswith("#"))
        return {r["id"] + ("" if r.get("snapshot", "fit") == "fit" else "#" + r["snapshot"]): r for r in rows}


def numbers(cell: str) -> list[str]:
    return [] if cell in ("", "none") else cell.split(";")


def minimize_items(decl: dict, data: Path) -> list[dict]:
    problems = read_csv(data / "bfgs" / "problems.csv")
    bfgs, lbfgsb = read_csv(data / "bfgs" / "runs.csv"), read_csv(data / "lbfgsb" / "runs.csv")
    items = []
    for run_id in decl["bfgs_runs"]:
        r = bfgs[run_id]
        p = problems[r["problem"]]
        for method in decl["methods"]:
            items.append({"id": run_id, "method": method, "objective": r["problem"], "A": numbers(p["A"]),
                          "b": numbers(p["b"]), "x0": numbers(r["x0"]), "gtol": float(r["gtol"]),
                          "maxiter": int(r["maxiter"]), "maxfun": int(r["maxiter"]), "bounds": None})
    for run_id in decl["lbfgsb_runs"]:
        r = lbfgsb[run_id]
        options = dict(o.split("=") for o in r["options"].split(";"))
        if float(options["ftol"]) != 0.0 or int(options["maxcor"]) != 10:
            raise SystemExit(f"{run_id}: the arms assume ftol=0 and maxcor=10, the data says {r['options']}")
        name, shift = BOUNDED[r["problem"]]
        bounds = [[None if v.endswith("inf") else float(v) for v in c.split(":")] for c in r["bounds"].split(";")]
        items.append({"id": run_id, "method": "L-BFGS-B", "objective": name, "A": [], "b": shift,
                      "x0": numbers(r["x0"]), "gtol": float(options["gtol"]), "maxiter": 15000,
                      "maxfun": int(options["maxfun"]), "bounds": bounds})
    return items


def midpoints(v: list[str]) -> list[float]:
    x = [float(t) for t in v]
    return [a / 2 + b / 2 for a, b in zip(x, x[1:])]


def interpolate_items(decl: dict, data: Path) -> list[dict]:
    items = []
    for r in read_csv(data / "cases.csv").values():
        x = numbers(r["x_re"])
        if r["snapshot"] != "fit" or r["status"] != "ok" or len(x) < decl["min_samples"]:
            continue
        item = {"id": r["id"], "dtype": r["dtype"], "rtol": None if r["rtol"] == "none" else float(r["rtol"]),
                "max_terms": int(r["max_terms"]), "clean_up": r["clean_up"] == "true",
                "clean_up_tol": float(r["clean_up_tol"])}
        for k in ("x_re", "x_im", "y_re", "y_im"):
            item[k] = numbers(r[k])
        item["z_re"], item["z_im"] = midpoints(item["x_re"]), midpoints(item["x_im"])
        items.append(item)
    return items


def build_input(suite: str, timing: dict) -> dict:
    decl = declaration(suite)
    if suite == "minimize":
        items = minimize_items(decl, SRC / "crates" / "tsci-optimize" / "tests" / "data")
    else:
        items = interpolate_items(decl, SRC / "crates" / "tsci-interpolate" / "tests" / "data" / "aaa")
    return {"timing": timing, "items": items}


def check_checkout() -> None:
    if not (SRC / ".git").exists() or not BINARY.exists():
        raise SystemExit("build first: src/solvers/build.sh")
    head = subprocess.run(["git", "-C", str(SRC), "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True).stdout.strip()
    if head != pin() or meta.git_state(SRC)["dirty"]:
        raise SystemExit(f"{SRC} is not a clean checkout of the pin {pin()}")


def execute(suite: str, data: dict) -> tuple[list[dict], dict]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.json"
        path.write_text(json.dumps(data))
        scipy_arm = layout.ROOT / "scripts" / "scipy_arm"
        commands = ([str(BINARY), suite, str(path)],
                    ["uv", "run", "--quiet", "--project", str(scipy_arm), "python", "-I",
                     str(scipy_arm / "solvers.py"), suite, str(path)])
        rows, versions = [], {}
        for cmd in commands:
            out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
            for line in out.splitlines():
                doc = json.loads(line)
                if "versions" in doc:
                    versions.update(doc["versions"])
                else:
                    rows.append(doc)
    order = {item["id"]: k for k, item in enumerate(data["items"])}
    rows.sort(key=lambda r: (order[r["id"]], r.get("method", ""), r["arm"]))
    return rows, versions


def median(v: list[float]) -> float:
    s = sorted(v)
    return (s[(len(s) - 1) // 2] + s[len(s) // 2]) / 2


AA_METRICS = {"minimize": ("solve_ns",), "interpolate": ("fit_ns", "eval_ns_per_point")}


def _row_key(row: dict) -> tuple:
    return (row["id"], row.get("method"), row["arm"])


def _index_rows(rows: list[dict], name: str) -> dict[tuple, dict]:
    out = {}
    for row in rows:
        key = _row_key(row)
        if key in out:
            raise SystemExit(f"refusing: duplicate replicate {name} row {key}")
        out[key] = row
    return out


def _timing_median(row: dict, metric: str, key: tuple, name: str) -> float:
    samples = row.get(metric)
    if not isinstance(samples, list) or not samples:
        raise SystemExit(f"refusing: replicate {name} row {key} has no {metric}")
    try:
        values = [float(v) for v in samples]
    except (TypeError, ValueError):
        raise SystemExit(f"refusing: replicate {name} row {key} has a non-numeric {metric}")
    if any(not math.isfinite(v) or v <= 0 for v in values):
        raise SystemExit(f"refusing: replicate {name} row {key} has an invalid {metric} sample")
    return median(values)


def check_aa(suite: str, doc: dict) -> dict:
    """Apply protocol §6's A/A gate to every timing metric of a whole suite (fail closed)."""
    if suite not in AA_METRICS:
        raise SystemExit(f"refusing: unknown suite {suite} for the A/A gate")
    a_rows = _index_rows(doc["replicates"]["A"]["rows"], "A")
    b_rows = _index_rows(doc["replicates"]["B"]["rows"], "B")
    if set(a_rows) != set(b_rows):
        missing = sorted(set(a_rows) ^ set(b_rows), key=repr)
        raise SystemExit(f"refusing: A/A rows differ between replicates: {missing[:3]}")
    gates = {}
    for metric in AA_METRICS[suite]:
        ratios = []
        for key in sorted(a_rows, key=repr):
            a, b = a_rows[key], b_rows[key]
            if "error" in a or "error" in b:
                if ("error" in a) != ("error" in b):
                    raise SystemExit(f"refusing: A/A row {key} errored in one replicate only")
                continue
            ratio = timestats.ratio(_timing_median(a, metric, key, "A"), _timing_median(b, metric, key, "B"))
            if not math.isfinite(ratio):
                raise SystemExit(f"refusing: A/A row {key} has a non-finite {metric} ratio")
            ratios.append(ratio)
        gate = timestats.aa_gate(ratios)
        if gate["verdict"] != "PASS":
            detail = (f" (median ratio {gate['median_ratio']:.4f}, {gate['cells_outside']} of {gate['cells']} "
                      f"cells outside [0.90, 1.10])" if "median_ratio" in gate else "")
            raise SystemExit(f"refusing: {suite} A/A {metric} is {gate['verdict']}{detail}; rerun the whole suite")
        gates[metric] = gate
    return gates


REPLAY_SIDECAR = "replay_gnorm_projected.json"


def _bit_equal(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return False
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return False
    return struct.pack(">d", float(a)) == struct.pack(">d", float(b))


def load_replay_sidecar(run_dir: Path, doc: dict, bounded_runs: set[str]) -> dict:
    """Read the replay sidecar of a minimize run and check every row against samples.json.

    Every sidecar row must name a bounded L-BFGS-B row of the committed run, and its `f` and
    `gnorm_inf` must equal that row's committed values bit for bit in both replicates; every
    bounded row of samples.json must have a sidecar row. Any mismatch or missing row refuses."""
    path = Path(run_dir) / REPLAY_SIDECAR
    try:
        side = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise SystemExit(f"refusing: unreadable replay sidecar {layout.rel(path)}: {exc}")
    if not isinstance(side, dict):
        raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} is not a JSON object")
    versions = side.get("versions")
    if (not isinstance(versions, dict) or not versions
            or not all(isinstance(k, str) and isinstance(v, str) and v for k, v in versions.items())):
        raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} has no tool versions")
    side_rows = side.get("rows")
    if not isinstance(side_rows, list) or not side_rows:
        raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} has no rows")
    indexed = {}
    for row in side_rows:
        if not isinstance(row, dict) or not all(k in row for k in ("id", "method", "arm")):
            raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} has a row without id/method/arm")
        key = _row_key(row)
        if key in indexed:
            raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} has duplicate row {key}")
        for field in ("f", "gnorm_inf", "gnorm_projected_inf"):
            value = row.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} row {key} has no numeric {field}")
        indexed[key] = row
    samples = {}
    for name in ("A", "B"):
        for row in doc["replicates"][name]["rows"]:
            samples.setdefault(_row_key(row), []).append((name, row))
    expected = {key for key in samples if key[0] in bounded_runs}
    if set(indexed) != expected:
        missing = sorted(expected - set(indexed), key=repr)
        extra = sorted(set(indexed) - expected, key=repr)
        raise SystemExit(f"refusing: replay sidecar {layout.rel(path)} rows do not match the bounded rows "
                         f"(missing {missing[:3]}, extra {extra[:3]})")
    projected = {}
    for key, srow in indexed.items():
        matches = samples.get(key)
        if not matches:
            raise SystemExit(f"refusing: replay sidecar row {key} has no samples.json row")
        for name, row in matches:
            for field in ("f", "gnorm_inf"):
                if not _bit_equal(srow[field], row.get(field)):
                    raise SystemExit(f"refusing: replay sidecar row {key} {field} {srow[field]!r} is not bit-exact "
                                     f"equal to samples.json replicate {name} {row.get(field)!r}")
        projected[key] = srow["gnorm_projected_inf"]
    return {"path": path, "versions": versions, "projected": projected}


def smoke(suite: str) -> int:
    check_checkout()
    rows, versions = execute(suite, build_input(suite, SMOKE_TIMING))
    print(f"SMOKE, not a measurement. suite cpu/{suite}, tenferro-sci-rs {pin()}, {versions}")
    for r in rows:
        if "error" in r:
            print(f"{r['id']:28} {r.get('method', ''):9} {r['arm']:16} error: {r['error']}")
        elif suite == "minimize":
            print(f"{r['id']:28} {r['method']:9} {r['arm']:16} nit {r['nit']:4} nfev {r['nfev']:4} "
                  f"njev {r['njev']:4} |g|inf {r['gnorm_inf']:.1e} {r['termination']}")
        else:
            print(f"{r['id']:28} {r['arm']:16} samples {r['samples']:4} terms {r['terms']:3} "
                  f"max_error {r['max_error']:.1e}")
    print(f"{len(rows)} rows, {sum('error' in r for r in rows)} errors")
    return 0


def read_sys(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def power_state(sys_cpu: Path = SYS_CPU) -> dict:
    """The boost switch and the governors of all CPUs, as sysfs says."""
    governors = sorted({read_sys(p) for p in sys_cpu.glob("cpu[0-9]*/cpufreq/scaling_governor")})
    boost = {"0": "off", "1": "on"}.get(read_sys(sys_cpu / "cpufreq" / "boost"), "unknown")
    return {"boost": boost, "governors": governors}


def check_host(profile: str) -> int:
    """The pinned CPU of a formal run, or a refusal."""
    info = runrecord.declared_profiles()[runrecord.target_profile(profile)]
    host = runrecord.host_record()["cpu"]
    model = str(info["cpu"]).split(" (")[0]
    if model not in host:
        raise SystemExit(f"refusing: profile {profile} is {model}, this host is {host}")
    need = info.get("requires") or {}
    power = power_state()
    # YAML 1.1 reads a bare `off` as False.
    boost = need.get("boost")
    if boost is not None and power["boost"] != ("off" if boost in (False, "off") else "on"):
        raise SystemExit(f"refusing: boost is {power['boost']}, profile {profile} needs it off")
    if "governor" in need and power["governors"] != [need["governor"]]:
        raise SystemExit(f"refusing: governors are {power['governors']}, profile {profile} needs {need['governor']}")
    if "logical_cpus" in need and os.cpu_count() != need["logical_cpus"]:
        raise SystemExit(f"refusing: {os.cpu_count()} logical CPUs, profile {profile} has {need['logical_cpus']}")
    cpu = isolation.pinned_cpu()
    if cpu is None:
        raise SystemExit("refusing: pin the run to one CPU (taskset -c <cpu>)")
    return cpu


class Clock:
    """The measured CPU's frequency (cpufreq scaling_cur_freq), sampled while a cell runs."""

    def __init__(self, cpu: int):
        self.path = SYS_CPU / f"cpu{cpu}" / "cpufreq" / "scaling_cur_freq"
        self.khz: list[int] = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.poll, daemon=True)

    def poll(self):
        while True:
            value = read_sys(self.path)
            if value:
                self.khz.append(int(value))
            if self.stop.wait(MHZ_PERIOD_S):
                return

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()

    def mhz(self) -> dict:
        if not self.khz:
            raise SystemExit(f"no frequency sample from {self.path}")
        v = [k / 1e3 for k in self.khz]
        return {"median": round(median(v)), "min": round(min(v)), "max": round(max(v)), "samples": len(v)}


def cell_name(item: dict) -> str:
    return item["id"] + (f" {item['method']}" if "method" in item else "")


def cell_path(out: Path, suite: str, index: int, dry: bool) -> Path:
    return out / f"{suite}-{index:03d}{'.dry' if dry else ''}.json"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cell(suite: str, index: int, profile: str, out: Path, dry: bool) -> int:
    job_id = os.environ.get("SLURM_JOB_ID")
    if not dry and not job_id:
        raise SystemExit("refusing: a formal cell requires SLURM_JOB_ID (run it through Slurm)")
    cpu = check_host(profile)
    check_checkout()
    harness = meta.git_state()
    if harness["dirty"]:
        raise SystemExit("refusing: the campaign checkout is dirty")
    path = cell_path(out, suite, index, dry)
    if path.exists():
        raise SystemExit(f"refusing: {path} exists (a measured cell is not overwritten)")
    siblings = isolation.smt_siblings(cpu)
    data = build_input(suite, DRY_TIMING if dry else declaration(suite)["run"])
    total = len(data["items"])
    data["items"] = [data["items"][index]]
    doc = {"suite": suite, "profile": profile, "index": index, "cells": total, "name": cell_name(data["items"][0]),
           "dry_run": dry, "tenferro_sci_rs": pin(), "harness": harness, "binary_sha256": meta.sha256_file(BINARY),
           "hostname": socket.gethostname(), "nproc": os.cpu_count(), "cpu": cpu, "host": runrecord.host_record(),
           "power": power_state(), "slurm_job_id": job_id, "started": now(),
           "replicates": {}}
    for name in ("A", "B"):
        pre = isolation.quiet_window(cpu, siblings)
        if not pre["quiet"]:
            raise SystemExit(f"refusing: not quiet: {'; '.join(pre['reasons'])}")
        a = isolation.snapshot()
        with Clock(cpu) as clock:
            rows, doc["versions"] = execute(suite, data)
        verdict = isolation.verdict(pre, isolation.during(a, isolation.snapshot(), cpu, siblings),
                                    isolation.quiet_window(cpu, siblings))
        if verdict["verdict"] != "CLEAN":
            d = verdict["during"]
            raise SystemExit(
                f"{name} CONTAMINATED, nothing kept: {'; '.join(verdict['reasons'])} "
                f"(wall={d['wall_s']}s cpu={d['cpu_busy_s']}s own={d['own_cpu_s']}s foreign={d['foreign_s']}s)"
            )
        doc["replicates"][name] = {"isolation": verdict, "mhz": clock.mhz(), "rows": rows}
        errors = [r for r in rows if "error" in r]
        if errors:
            print(f"{name}: {len(errors)} arm errors: {errors}", file=sys.stderr)
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"{path} ({doc['name']}, MHz A {doc['replicates']['A']['mhz']['median']}, "
          f"B {doc['replicates']['B']['mhz']['median']})")
    return 0


SAME_IN_EVERY_CELL = ("suite", "profile", "cells", "tenferro_sci_rs", "harness", "binary_sha256", "hostname",
                      "nproc", "cpu", "host", "versions")


def merge(cells: list[dict]) -> dict:
    """The samples.json of a run from one whole suite of clean, formal cells."""
    cells = sorted(cells, key=lambda c: c["index"])
    if not cells or [c["index"] for c in cells] != list(range(cells[0]["cells"])):
        raise SystemExit(f"refusing: cells {[c['index'] for c in cells]} are not the whole suite")
    if any(c["dry_run"] for c in cells):
        raise SystemExit("refusing: a dry-run cell")
    for c in cells:
        for key in ("hostname", "nproc"):
            if not c.get(key):
                raise SystemExit(f"refusing: cell {c['index']} has no {key}")
        if not c.get("slurm_job_id"):
            raise SystemExit(f"refusing: cell {c['index']} has no Slurm job ID")
        for name in ("A", "B"):
            rep = (c.get("replicates") or {}).get(name) or {}
            verdict = (rep.get("isolation") or {}).get("verdict")
            if verdict != "CLEAN":
                raise SystemExit(f"refusing: cell {c['index']} replicate {name} needs a CLEAN isolation verdict "
                                 f"(got {verdict or 'missing'})")
            if not (rep.get("mhz") or {}).get("median"):
                raise SystemExit(f"refusing: cell {c['index']} replicate {name} has no median MHz")
    for key in SAME_IN_EVERY_CELL:
        if any(c[key] != cells[0][key] for c in cells):
            raise SystemExit(f"refusing: the cells differ in {key}")
    doc = {key: cells[0][key] for key in ("hostname", "nproc", "cpu", "versions", "binary_sha256")}
    doc["replicates"] = {}
    for name in ("A", "B"):
        rows = [dict(row, hostname=c["hostname"], nproc=c["nproc"], mhz=c["replicates"][name]["mhz"]["median"],
                     slurm_job_id=c["slurm_job_id"])
                for c in cells for row in c["replicates"][name]["rows"]]
        doc["replicates"][name] = {
            "rows": rows,
            "cells": [{"index": c["index"], "name": c["name"], "slurm_job_id": c["slurm_job_id"],
                       "started": c["started"], "power": c["power"], "mhz": c["replicates"][name]["mhz"],
                       "isolation": c["replicates"][name]["isolation"]} for c in cells]}
    suite = cells[0].get("suite")
    if suite not in AA_METRICS:
        raise SystemExit(f"refusing: cell 0 has no known suite (got {suite!r})")
    check_aa(suite, doc)
    return doc


def collect(suite: str, profile: str, out: Path) -> int:
    cells = [json.loads(p.read_text()) for p in sorted(out.glob(f"{suite}-[0-9][0-9][0-9].json"))]
    doc = merge(cells)
    first = cells[0]
    if first["profile"] != profile or first["tenferro_sci_rs"] != pin():
        raise SystemExit(f"refusing: the cells are of {first['profile']} at {first['tenferro_sci_rs']}")
    started = min(dt.datetime.fromisoformat(c["started"].replace("Z", "+00:00")) for c in cells)
    directory = runrecord.new_run_dir(f"cpu/{suite}", profile, started)
    record = runrecord.base_record(directory, "timing")
    record.update(tenferro_sci_rs={"path": layout.rel(SRC), "commit": pin(), "dirty": False},
                  harness=first["harness"], host=first["host"], records=[{"file": "samples.json"}])
    if (directory / "run.yaml").exists():
        raise SystemExit(f"refusing: {directory} exists")
    runrecord.write_run_yaml(directory, record)
    (directory / "samples.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(layout.rel(directory))
    return 0


def render(run_dir: Path) -> tuple[str, str, Path]:
    """The page and sidecar of a run (scripts/publish_results.py)."""
    run_dir = Path(run_dir).resolve()
    record = yaml.safe_load((run_dir / "run.yaml").read_text())
    doc = json.loads((run_dir / "samples.json").read_text())
    suite, profile = record["suite_id"].split("/")[1], record["target_profile"]
    commit = record["tenferro_sci_rs"]["commit"]
    check_aa(suite, doc)
    bounded_runs = set(declaration("minimize")["lbfgsb_runs"]) if suite == "minimize" else set()
    replay = load_replay_sidecar(run_dir, doc, bounded_runs) if suite == "minimize" and (run_dir / REPLAY_SIDECAR).exists() else None
    b = {(r["id"], r.get("method"), r["arm"]): r for r in doc["replicates"]["B"]["rows"]}
    if suite == "minimize":
        head = ["problem", "method", "arm", "iterations", "evaluations (f / g)", "projected |g|inf",
                "final |g|inf (raw)", "µs/iteration", "A/A", "termination"]
    else:
        head = ["case", "arm", "samples", "terms", "max error", "fit µs", "eval ns/point", "A/A fit", "A/A eval"]
    head = ["tenferro-sci-rs", *head, "host", "nproc", "MHz (A / B)", "Slurm job"]
    why = [NOT_MAIN[commit]] if commit in NOT_MAIN else []
    lines = [f"tenferro-sci-rs `{commit}`", *why, "", f"# `{suite}` on `{profile}`", "",
             f"Generated by `scripts/publish_results.py {suite}` from `{layout.rel(run_dir)}`; do not edit.",
             f"Harness commit `{record['harness']['commit']}`. "
             f"Versions: {', '.join(f'{k} {v}' for k, v in doc['versions'].items() if v)}.",
             "Each cell ran alone in an exclusive Slurm job, pinned to one CPU, boost off, performance governor; "
             "times are medians of replicate A, A/A is replicate B over A."]
    if suite == "minimize":
        lines.append("For the bounded L-BFGS-B rows (SciPy and tsci-optimize) the stopping test is the projected "
                     "gradient norm; `projected |g|inf` is that norm and `final |g|inf (raw)` is the raw gradient "
                     "norm kept alongside (the projected norm equals the raw norm on unbounded rows).")
        if replay is not None:
            versions = ", ".join(f"{k} {v}" for k, v in replay["versions"].items())
            lines.append("The `projected |g|inf` values of the bounded rows come from a deterministic replay of the "
                         f"committed final iterates recorded in `{layout.rel(replay['path'])}` ({versions}), not from "
                         "Slurm jobs 1528..1532; the publisher checks every sidecar row's `f` and `gnorm_inf` bit for bit "
                         "against the committed `samples.json` row.")
    lines.append("")

    def table_head():
        return [f"tenferro-sci-rs `{commit}`", "", "| " + " | ".join(h.replace("|", "\\|") for h in head) + " |", "|---" * len(head) + "|"]

    lines += table_head()
    for r in doc["replicates"]["A"]["rows"]:
        other = b.get((r["id"], r.get("method"), r["arm"]))
        host = [r["hostname"], str(r["nproc"]), f"{r['mhz']} / {other['mhz']}", str(r["slurm_job_id"])]
        width = len(head) - 1 - len(host)
        if "error" in r:
            cells = [r["id"], *([r["method"]] if suite == "minimize" else []), r["arm"], f"error: {r['error']}"]
            cells += ["-"] * (width - len(cells))
        elif suite == "minimize":
            t = median(r["solve_ns"])
            if r["id"] in bounded_runs:
                if replay is not None:
                    projected = f"{replay['projected'][(r['id'], r.get('method'), r['arm'])]:.1e}"
                else:
                    projected = (f"{r['gnorm_projected_inf']:.1e}" if "gnorm_projected_inf" in r
                                 else "not recorded")
            else:
                projected = f"{r['gnorm_inf']:.1e}"
            cells = [r["id"], r["method"], r["arm"], str(r["nit"]), f"{r['nfev']} / {r['njev']}",
                     projected, f"{r['gnorm_inf']:.1e}", f"{t / r['nit'] / 1e3:.3g}" if r["nit"] else "-",
                     f"{median(other['solve_ns']) / t:.3f}",
                     r["termination"]]
        else:
            t = median(r["fit_ns"])
            te = median(r["eval_ns_per_point"])
            cells = [r["id"], r["arm"], str(r["samples"]), str(r["terms"]), f"{r['max_error']:.1e}",
                     f"{t / 1e3:.3g}", f"{te:.3g}",
                     f"{median(other['fit_ns']) / t:.3f}",
                     f"{median(other['eval_ns_per_point']) / te:.3f}"]
        cells = [f"`{commit}`", *cells, *host]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    summary = {"schema_version": 1, "target_profile": profile, "suite_id": record["suite_id"],
               "timestamp": record["timestamp"], "tenferro_sci_rs": commit,
               "source_runs": [{"run": layout.rel(run_dir),
                                "samples_sha256": meta.sha256_file(run_dir / "samples.json")}]}
    out = layout.RESULT_PAGES / profile / "cpu" / f"{suite}.md"
    return "\n".join(lines) + "\n", json.dumps(summary, indent=1) + "\n", out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=("smoke", "cells", "cell", "collect"))
    ap.add_argument("suite", choices=SUITES)
    ap.add_argument("index", nargs="?", type=int)
    ap.add_argument("--profile", default=os.environ.get(runrecord.PROFILE_ENV))
    ap.add_argument("--out", type=Path, help="the directory of the cell files, outside the checkout")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.command == "smoke":
        return smoke(args.suite)
    if args.command == "cells":
        check_checkout()
        for k, item in enumerate(build_input(args.suite, SMOKE_TIMING)["items"]):
            print(k, cell_name(item))
        return 0
    if args.out is None or (args.command == "cell" and args.index is None):
        ap.error("cell <suite> K --profile P --out DIR | collect <suite> --profile P --out DIR")
    if args.command == "cell":
        return cell(args.suite, args.index, args.profile, args.out.resolve(), args.dry_run)
    return collect(args.suite, args.profile, args.out.resolve())


if __name__ == "__main__":
    sys.exit(main())
