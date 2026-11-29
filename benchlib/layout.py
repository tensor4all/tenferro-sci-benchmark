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

ROOT = Path(__file__).resolve().parents[1]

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

INSTANCES = ROOT / "inputs"
INPUT_DATA = INSTANCES / "data"
INPUTS_MANIFEST = INSTANCES / "manifest.json"
SWITCH_POINTS = INSTANCES / "switch_points.yaml"
TIMING_ARRAYS_MANIFEST = INSTANCES / "timing-arrays.json"
ORACLE = ROOT / "oracle"
ORACLE_DATA = ORACLE / "data"
ORACLE_MANIFEST = ORACLE / "manifest.json"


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


# Recorded path prefixes of the layout before 2026-11-29 (docs/worklogs/2026-11-29-layout-restructure.md)
# and where they are now. Longest prefix first.
_LEGACY_PREFIXES = (
    ("arms/specials/src-pin", "extern/tenferro-sci-rs"),
    ("arms/_deps/specials-", "extern/archive/specials-"),
    ("arms/_deps/", "extern/deps/"),
    ("arms/rust-harness", "src/harness"),
    ("arms/cxx-harness", "cpp/harness"),
    ("arms/julia-harness", "scripts/julia/julia-harness"),
)


def resolve_recorded(path: str | Path) -> Path:
    """The current location of a path recorded in the layout of the time (absolute paths and paths
    that need no mapping are returned under ROOT as they are)."""
    s = str(path)
    if Path(s).is_absolute():
        return Path(s)
    for old, new in _LEGACY_PREFIXES:
        if s.startswith(old):
            return ROOT / (new + s[len(old):])
    if s.startswith("arms/"):
        parts = s.split("/")
        arm = parts[1]
        if arm in ARMS:
            return arm_dir(arm).joinpath(*parts[2:])
    return ROOT / s
