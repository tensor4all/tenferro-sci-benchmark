"""The `minimize` and `interpolate` suites (benchmarks/cpu/{minimize,interpolate}.yaml).

    uv run --python 3.12 python -I scripts/solver_suite.py smoke <suite>
    uv run --python 3.12 python -I scripts/solver_suite.py run <suite> --profile P   # under taskset -c CPU
    uv run --python 3.12 python -I scripts/publish_results.py <suite> --run RUN

`smoke` checks that both arms run: tiny repetitions, printed, nothing written, not a measurement.
`run` is a formal run: it refuses a host that is not the profile's machine, a process not pinned to
one CPU, and a CPU that is not quiet; it runs suite A and suite B (the A/A replicate) and keeps the
run only when the isolation self-check of both is CLEAN. Build first: src/solvers/build.sh."""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

from benchlib import isolation, layout, meta, runrecord  # noqa: E402

SUITES = ("minimize", "interpolate")
SRC = layout.EXTERN / "tenferro-sci-rs-solvers"
PIN_FILE = layout.ROOT / "pins" / "tenferro-sci-rs-solvers.rev"
BINARY = layout.ROOT / "src" / "solvers" / "target" / "release" / "solvers"
SMOKE_TIMING = {"prime_ms": 1, "reps": 3, "min_rep_ms": 2}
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


def check_host(profile: str) -> int:
    """The pinned CPU of a formal run, or a refusal."""
    declared = str(runrecord.declared_profiles()[runrecord.target_profile(profile)]["cpu"])
    host = runrecord.host_record()["cpu"]
    model = declared.split(" (")[0]
    if model not in host:
        raise SystemExit(f"refusing: profile {profile} is {model}, this host is {host}")
    cpu = isolation.pinned_cpu()
    if cpu is None:
        raise SystemExit("refusing: pin the run to one CPU (taskset -c <cpu>)")
    return cpu


def run(suite: str, profile: str) -> int:
    cpu = check_host(profile)
    check_checkout()
    if meta.git_state()["dirty"]:
        raise SystemExit("refusing: the campaign checkout is dirty")
    siblings = isolation.smt_siblings(cpu)
    timing = declaration(suite)["run"]
    data = build_input(suite, timing)
    replicates = {}
    for name in ("A", "B"):
        pre = isolation.quiet_window(cpu, siblings)
        if not pre["quiet"]:
            raise SystemExit(f"refusing: not quiet: {'; '.join(pre['reasons'])}")
        a = isolation.snapshot()
        rows, versions = execute(suite, data)
        verdict = isolation.verdict(pre, isolation.during(a, isolation.snapshot(), cpu, siblings),
                                    isolation.quiet_window(cpu, siblings))
        if verdict["verdict"] != "CLEAN":
            raise SystemExit(f"suite {name} CONTAMINATED, nothing kept: {'; '.join(verdict['reasons'])}")
        replicates[name] = {"isolation": verdict, "rows": rows}
    directory = runrecord.new_run_dir(f"cpu/{suite}", profile)
    record = runrecord.base_record(directory, "timing")
    record["tenferro_sci_rs"] = {"path": layout.rel(SRC), "commit": pin(), "dirty": False}
    record["records"] = [{"file": "samples.json"}]
    runrecord.write_run_yaml(directory, record)
    (directory / "samples.json").write_text(json.dumps(
        {"cpu": cpu, "versions": versions, "binary_sha256": meta.sha256_file(BINARY), "replicates": replicates},
        indent=1) + "\n")
    print(layout.rel(directory))
    return 0


def render(run_dir: Path) -> tuple[str, str, Path]:
    """The page and sidecar of a run (scripts/publish_results.py)."""
    run_dir = Path(run_dir).resolve()
    record = yaml.safe_load((run_dir / "run.yaml").read_text())
    doc = json.loads((run_dir / "samples.json").read_text())
    suite, profile = record["suite_id"].split("/")[1], record["target_profile"]
    commit = record["tenferro_sci_rs"]["commit"]
    b = {(r["id"], r.get("method"), r["arm"]): r for r in doc["replicates"]["B"]["rows"]}
    if suite == "minimize":
        head = ["problem", "method", "arm", "iterations", "evaluations (f / g)", "final |g|inf",
                "µs/iteration", "A/A", "termination"]
    else:
        head = ["case", "arm", "samples", "terms", "max error", "fit µs", "eval ns/point", "A/A fit"]
    lines = [f"# `{suite}` on `{profile}`", "",
             f"Generated by `scripts/publish_results.py {suite}` from `{layout.rel(run_dir)}`; do not edit.",
             f"Versions: {', '.join(f'{k} {v}' for k, v in doc['versions'].items() if v)}.", ""]

    def table_head():
        return [f"tenferro-sci-rs `{commit}`", "", "| " + " | ".join(head) + " |", "|---" * len(head) + "|"]

    lines += table_head()
    for r in doc["replicates"]["A"]["rows"]:
        other = b.get((r["id"], r.get("method"), r["arm"]))
        if "error" in r:
            cells = [r["id"], *([r["method"]] if suite == "minimize" else []), r["arm"], f"error: {r['error']}"]
            cells += ["-"] * (len(head) - len(cells))
        elif suite == "minimize":
            t = median(r["solve_ns"])
            cells = [r["id"], r["method"], r["arm"], str(r["nit"]), f"{r['nfev']} / {r['njev']}",
                     f"{r['gnorm_inf']:.1e}", f"{t / r['nit'] / 1e3:.3g}" if r["nit"] else "-",
                     f"{median(other['solve_ns']) / t:.3f}",
                     r["termination"]]
        else:
            t = median(r["fit_ns"])
            cells = [r["id"], r["arm"], str(r["samples"]), str(r["terms"]), f"{r['max_error']:.1e}",
                     f"{t / 1e3:.3g}", f"{median(r['eval_ns_per_point']):.3g}",
                     f"{median(other['fit_ns']) / t:.3f}"]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    summary = {"schema_version": 1, "target_profile": profile, "suite_id": record["suite_id"],
               "timestamp": record["timestamp"], "tenferro_sci_rs": commit,
               "source_runs": [{"run": layout.rel(run_dir),
                                "samples_sha256": meta.sha256_file(run_dir / "samples.json")}]}
    out = layout.RESULT_PAGES / profile / "cpu" / f"{suite}.md"
    return "\n".join(lines) + "\n", json.dumps(summary, indent=1) + "\n", out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=("smoke", "run"))
    ap.add_argument("suite", choices=SUITES)
    ap.add_argument("--profile", default=os.environ.get(runrecord.PROFILE_ENV))
    args = ap.parse_args()
    return smoke(args.suite) if args.command == "smoke" else run(args.suite, args.profile)


if __name__ == "__main__":
    sys.exit(main())
