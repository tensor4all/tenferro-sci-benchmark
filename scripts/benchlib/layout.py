"""Where everything lives in the repository (docs/results.md, "Layout"), in one place.

Sources: the Rust harness and arms under `src/`, the C/C++/Fortran harness and arms under `cpp/`,
the Julia harness and arms under `scripts/julia/`, the SciPy arm under `scripts/scipy_arm/`. Every
arm builds into its own directory: `bin/<arm>` and `build-info.json` there (gitignored).
Declarations under `benchmarks/` (suites, profiles, the arms' contracts, the mapping notes).
External checkouts and pinned third-party sources under `extern/` (gitignored).

Recorded files (run manifests, plans, reuse records) keep the paths of the layout they were
written in; `resolve_recorded` maps such a path to where the file is now.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

RUST_ARMS = ("specials", "libm", "puruspe", "lambert_w", "scirs2-special", "russell_lab")
CXX_ARMS = ("xsf", "xsf-real", "boost", "boost-nopromote", "boost-float128", "boost-cpp_double_double",
            "glibc", "libquadmath", "specfun", "voigt-li2", "veberic-lambertw", "gsl", "mpfr106", "arb106")
JULIA_ARMS = ("julia-specialfunctions", "julia-bessels", "julia-lambertw")
PYTHON_ARMS = ("scipy",)
ARMS = RUST_ARMS + CXX_ARMS + JULIA_ARMS + PYTHON_ARMS

BENCHMARKS = ROOT / "benchmarks"
CONTRACTS = BENCHMARKS / "contracts"
MAPPING_NOTES = BENCHMARKS / "mapping-notes.yaml"
EXTERN = ROOT / "extern"
DEPS = EXTERN / "deps"
ARCHIVE = EXTERN / "archive"
TENFERRO_SCI_RS = EXTERN / "tenferro-sci-rs"
PIN_FILE = ROOT / "pins" / "tenferro-sci-rs.rev"

# The input sets: committed manifests next to the generated (gitignored) data, one directory per
# set (R, B, W, T = the timed arrays) and the archived earlier versions (v1-d072559, v2-c6a6284).
INSTANCES = ROOT / "data" / "instances"
INPUT_DATA = INSTANCES
INPUTS_MANIFEST = INSTANCES / "manifest.json"
SWITCH_POINTS = INSTANCES / "switch_points.yaml"
TIMING_ARRAYS_MANIFEST = INSTANCES / "timing-arrays.json"
# The oracle: committed manifest and reports next to the generated (gitignored) records.
ORACLE = ROOT / "data" / "oracle"
ORACLE_DATA = ORACLE
ORACLE_MANIFEST = ORACLE / "manifest.json"
RESULTS = ROOT / "data" / "results"
RESULT_PAGES = ROOT / "result"


def harness_of(arm: str) -> str:
    if arm in RUST_ARMS:
        return "rust"
    if arm in JULIA_ARMS:
        return "julia"
    if arm in PYTHON_ARMS:
        return "python"
    return "cxx"


def arm_dir(arm: str) -> Path:
    """The arm's source directory, which also holds its build products (`bin/`, `build-info.json`)."""
    h = harness_of(arm)
    if h == "rust":
        return ROOT / "src" / "arms" / arm
    if h == "julia":
        return ROOT / "scripts" / "julia" / arm
    if h == "python":
        return ROOT / "scripts" / "scipy_arm"
    return ROOT / "cpp" / "arms" / arm


def arm_exe(arm: str) -> Path:
    return arm_dir(arm) / "bin" / arm


def arm_build_info(arm: str) -> Path:
    return arm_dir(arm) / "build-info.json"


def contract_path(arm: str) -> Path:
    return CONTRACTS / f"{arm}.yaml"


def rel(p: Path | str) -> str:
    """`p` relative to the repository root when it lies inside it, else as given."""
    p = Path(p).resolve()
    try:
        return str(p.relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


# The run directories of the layout before 2026-11-29 (`runs/<id>`), each with `legacy_run_id` in
# its run.yaml.
LEGACY_RUNS = {
    "2026-11-28-eval-b": "data/results/zen3plus-cpu/cpu/accuracy/20261128_082324",
    "2026-11-28-eval-c": "data/results/zen3plus-cpu/cpu/accuracy/20261128_092902",
    "2026-11-28-eval-d": "data/results/zen3plus-cpu/cpu/accuracy/20261128_220204",
    "2026-11-29-eval-e": "data/results/zen3plus-cpu/cpu/accuracy/20261129_051234",
    "2026-11-29-eval-f": "data/results/zen3plus-cpu/cpu/accuracy/20261129_100922",
    "2026-11-29-eval-g": "data/results/zen3plus-cpu/cpu/accuracy/20261129_142308",
    "2026-11-29-time-h-dry": "data/results/zen3plus-cpu/cpu/timing/20261129_152435",
    "2026-11-29-time-h": "data/results/zen3plus-cpu/cpu/timing/20261129_195047",
}

# Recorded path prefixes of the layout before 2026-11-29 (docs/worklogs/2026-11-29-layout-restructure.md)
# and where they are now. Longest prefix first.
_LEGACY_PREFIXES = (
    ("inputs/" "data/", "data/instances/"),
    ("inputs/", "data/instances/"),
    ("oracle/" "data/", "data/oracle/"),
    ("oracle/" "oracle.py", "scripts/oracle.py"),
    ("oracle/", "data/oracle/"),
    ("arms/specials/src-pin", "extern/tenferro-sci-rs"),
    ("arms/_deps/specials-", "extern/archive/specials-"),
    ("arms/_deps/", "extern/deps/"),
    ("arms/rust-harness", "src/harness"),
    ("arms/cxx-harness", "cpp/harness"),
    ("arms/julia-harness", "scripts/julia/julia-harness"),
)


def recorded_key(path: str | Path) -> str:
    """A path recorded in any layout, as the path relative to the root where that file is now
    (a string mapping; nothing is read). Manifests written before and after the restructure name
    the same input file with different strings; their keys are equal."""
    s = str(path)
    if Path(s).is_absolute():
        return s
    if s.startswith("runs/"):
        run, _, rest = s[len("runs/"):].partition("/")
        if run in LEGACY_RUNS:
            return LEGACY_RUNS[run] + ("/" + rest if rest else "")
    for old, new in _LEGACY_PREFIXES:
        if s.startswith(old):
            return new + s[len(old):]
    if s.startswith("arms/"):
        parts = s.split("/")
        if len(parts) > 1 and parts[1] in ARMS:
            return str(arm_dir(parts[1]).relative_to(ROOT).joinpath(*parts[2:]))
    return s


def resolve_recorded(path: str | Path) -> Path:
    """The current location of a path recorded in the layout of the time (absolute paths and paths
    that need no mapping are returned under ROOT as they are)."""
    k = recorded_key(path)
    return Path(k) if Path(k).is_absolute() else ROOT / k


def input_key(set_: str, stem: str) -> str:
    """The key (`recorded_key`) of an input file of the current layout."""
    return str((INPUT_DATA / set_ / f"{stem}.bin").relative_to(ROOT))
