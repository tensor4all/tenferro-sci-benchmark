"""inputs/switch_points.yaml against the pinned tenferro-sci-rs source: every file:line holds the
comparison the entry names, and every value is the f64 of its literal. The source is read with
`git show <pin>:<file>` from the checkout in $SPECIALS_CHECKOUT (default: the integration
worktree), so the working tree's state does not matter."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOC = yaml.safe_load((ROOT / "inputs" / "switch_points.yaml").read_text())
PIN = (ROOT / "pins" / "tenferro-sci-rs.rev").read_text().strip()
CHECKOUT = Path(
    os.environ.get(
        "SPECIALS_CHECKOUT",
        "/root/projects/tensor4all-rust/tenferro-sci-rs/.claude/worktrees/specials-integration",
    )
)
_cache: dict[str, list[str]] = {}


def source(path: str) -> list[str]:
    if path not in _cache:
        out = subprocess.run(
            ["git", "-C", str(CHECKOUT), "show", f"{PIN}:{path}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        _cache[path] = out.splitlines()
    return _cache[path]


def code_of(expr: str) -> str:
    """The source text an entry quotes: its `expr` up to the first explanation."""
    for sep in (" (", " in ", " with ", "n == 1: "):
        if sep == "n == 1: " and expr.startswith(sep):
            expr = expr[len(sep):]
            continue
        if sep in expr:
            expr = expr.split(sep)[0]
    return expr.split(": ")[-1]


def test_pin_matches():
    assert DOC["pinned_commit"] == PIN


@pytest.mark.skipif(not CHECKOUT.exists(), reason="the measured checkout is not on this machine")
@pytest.mark.parametrize("entry", DOC["entries"], ids=lambda e: f"{e['function']}:{e['file'].rsplit('/', 1)[-1]}:{e['line']}")
def test_entry_is_at_its_source_line(entry):
    line = source(entry["file"])[entry["line"] - 1]
    assert code_of(entry["expr"]) in line, (entry["expr"], line)


LITERAL_NAMES = {
    "f64::EPSILON = 2^-52": 2.0**-52,
    "TWO_POW_50 = 2^50": 2.0**50,
}


@pytest.mark.parametrize("entry", DOC["entries"], ids=lambda e: f"{e['function']}:{e['line']}:{e['threshold']}")
def test_value_is_the_literal(entry):
    v = float.fromhex(entry["value"])
    assert repr(v) == entry["decimal"]
    if entry["kind"] in ("derived", "iteration-cap") or entry["threshold"] == "-1/e":
        return
    t = entry["threshold"]
    lit = LITERAL_NAMES.get(t)
    if lit is None:
        lit = float(t.split(" = ")[-1])
    assert abs(v) == abs(lit), (t, v)


def test_counts_per_function():
    """Every canonical function has switch points (the count is recorded in the manifest)."""
    from benchlib.functions import FUNCS

    names = {e["function"] for e in DOC["entries"]}
    assert names == set(FUNCS)
