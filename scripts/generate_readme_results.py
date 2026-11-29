"""Generate the README "Latest results" table from the published pages under ``result/``.

    uv run --python 3.12 python -I scripts/generate_readme_results.py
    uv run --python 3.12 python -I scripts/generate_readme_results.py --check

The table is the link index of the maintained reports, as in tenferro-benchmark: one row per
``result/<profile>/cpu/<page>.md`` of the ``maintained`` profiles in ``benchmarks/profiles.yaml``.
It carries no measurements, so the report file stays the only place a number is published.

Rows are ordered by what a page measures, read from the suite declaration next to it
(``benchmarks/cpu/<page>.yaml``): the accuracy suite first, then the timing suite
(``regime: throughput``), then the diagnostic and investigation reports, which have no suite
declaration (the before/after comparison of the pins, the §7 gate, the mapping checks, ...).

Only the lines between ``<!-- results:begin -->`` and ``<!-- results:end -->`` are generated;
the rest of the README is written by hand. ``--check`` prints the difference and exits 1 when
the section is stale (tests/test_readme_results.py runs it).
"""

from __future__ import annotations

import argparse
import difflib
import pathlib
import sys
from typing import Iterable

import yaml

BEGIN = "<!-- results:begin -->"
END = "<!-- results:end -->"
PROFILES_FILE = pathlib.Path("benchmarks/profiles.yaml")
RESULT_DIR = pathlib.Path("result")
DEVICES = ("cpu",)
REGIME_ORDER = ("accuracy", "throughput", "latency")
DIAGNOSTIC = len(REGIME_ORDER)
KIND = {0: "accuracy", 1: "timing", 2: "timing (latency)", DIAGNOSTIC: "diagnostic"}
ROOT = pathlib.Path(__file__).resolve().parents[1]


class ReadmeError(RuntimeError):
    """The README or the profiles file cannot be generated from."""


def published_profiles(root: pathlib.Path = ROOT) -> list[str]:
    path = pathlib.Path(root) / PROFILES_FILE
    if not path.is_file():
        raise ReadmeError(f"{path}: no profile declaration")
    maintained = [str(n) for n in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("maintained") or []]
    if not maintained:
        raise ReadmeError(f"{path}: declares no maintained profiles")
    return maintained


def regime_rank(root: pathlib.Path, device: str, page: str) -> int:
    path = pathlib.Path(root) / "benchmarks" / device / f"{page}.yaml"
    if not path.is_file():
        return DIAGNOSTIC
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return DIAGNOSTIC
    regime = doc.get("regime") or (doc.get("defaults") or {}).get("regime")
    return REGIME_ORDER.index(regime) if regime in REGIME_ORDER else 1


def published_pages(root: pathlib.Path = ROOT) -> list[tuple[str, str, int, pathlib.Path]]:
    """[(profile, suite id, rank, page)] in profile, rank, then page order."""
    root = pathlib.Path(root)
    pages = []
    for profile in published_profiles(root):
        for device in DEVICES:
            d = root / RESULT_DIR / profile / device
            if not d.is_dir():
                continue
            ranked = sorted((regime_rank(root, device, p.stem), p.stem, p) for p in d.glob("*.md"))
            pages += [(profile, f"{device}/{stem}", rank, p) for rank, stem, p in ranked]
    return pages


def render_table(pages: Iterable[tuple[str, str, int, pathlib.Path]], root: pathlib.Path = ROOT) -> str:
    lines = ["| Target profile | Suite | Kind | Report |", "|---|---|---|---|"]
    n = 0
    for profile, suite_id, rank, page in pages:
        rel = page.resolve().relative_to(pathlib.Path(root).resolve()).as_posix()
        lines.append(f"| `{profile}` | `{suite_id}` | {KIND[rank]} | [{rel}]({rel}) |")
        n += 1
    if not n:
        lines.append("| - | - | - | No published pages under `result/` yet. |")
    return "\n".join(lines)


def generated_section(root: pathlib.Path = ROOT) -> str:
    return f"{BEGIN}\n{render_table(published_pages(root), root)}\n{END}"


def replace_section(text: str, section: str, *, source: str = "README.md") -> str:
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ReadmeError(f"{source}: expected one {BEGIN} and one {END}")
    head, _, rest = text.partition(BEGIN)
    _, _, tail = rest.partition(END)
    return f"{head}{section}{tail}"


def update(root: pathlib.Path = ROOT) -> int:
    path = pathlib.Path(root) / "README.md"
    path.write_text(replace_section(path.read_text(encoding="utf-8"), generated_section(root), source=str(path)), encoding="utf-8")
    print(f"wrote {path} ({len(published_pages(root))} pages)")
    return 0


def check(root: pathlib.Path = ROOT, stream=sys.stdout) -> int:
    path = pathlib.Path(root) / "README.md"
    current = path.read_text(encoding="utf-8")
    wanted = replace_section(current, generated_section(root), source=str(path))
    if current == wanted:
        print("README results table is up to date", file=stream)
        return 0
    stream.writelines(difflib.unified_diff(current.splitlines(True), wanted.splitlines(True), "README.md", "generated"))
    print("README results table is stale: run scripts/generate_readme_results.py", file=stream)
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    try:
        return check() if args.check else update()
    except ReadmeError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
