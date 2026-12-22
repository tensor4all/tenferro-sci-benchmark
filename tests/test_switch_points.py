"""data/instances/switch_points.yaml against the pinned tenferro-sci-rs source: every file:line holds the
comparison the entry names, and every value is the f64 of its literal. The source is read with
`git show <pin>:<file>` from the checkout in $SPECIALS_CHECKOUT (default: extern/tenferro-sci-rs,
made by scripts/setup_extern_deps.sh), so the working tree's state does not matter."""

import math
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from benchlib import layout

ROOT = Path(__file__).resolve().parents[1]
DOC = yaml.safe_load((layout.SWITCH_POINTS).read_text())
PIN = (ROOT / "pins" / "tenferro-sci-rs.rev").read_text().strip()
CHECKOUT = Path(
    os.environ.get(
        "SPECIALS_CHECKOUT",
        str(layout.TENFERRO_SCI_RS),
    )
)
# The commit the switch points (and the input sets made from them) were transcribed at. When the pin
# has moved past it without a new transcription, the source lines are checked at this commit where the
# checkout has it, and test_pin_matches is an expected failure. gen_inputs.py keeps refusing them.
TRANSCRIBED = DOC["pinned_commit"]
# b26ba74 was a local integration commit that is not on GitHub.
NOT_REDERIVED = "b26ba7468d08fc84fbd57dc21106cfa7c1a983c6"
_cache: dict[str, list[str]] = {}


def source(path: str) -> list[str]:
    if path not in _cache:
        out = subprocess.run(
            ["git", "-C", str(CHECKOUT), "show", f"{TRANSCRIBED}:{path}"],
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


@pytest.mark.xfail(TRANSCRIBED == NOT_REDERIVED and PIN != TRANSCRIBED, strict=True,
                   reason="specials switch points are of b26ba74, not re-derived at the current pin")
def test_pin_matches():
    assert TRANSCRIBED == PIN


def has_transcribed_commit() -> bool:
    return CHECKOUT.exists() and subprocess.run(
        ["git", "-C", str(CHECKOUT), "cat-file", "-e", f"{TRANSCRIBED}^{{commit}}"], capture_output=True).returncode == 0


@pytest.mark.skipif(not has_transcribed_commit(), reason="no checkout with the transcribed commit on this machine")
@pytest.mark.parametrize("entry", DOC["entries"], ids=lambda e: f"{e['function']}:{e['file'].rsplit('/', 1)[-1]}:{e['line']}")
def test_entry_is_at_its_source_line(entry):
    line = source(entry["file"])[entry["line"] - 1]
    assert code_of(entry["expr"]) in line, (entry["expr"], line)


LITERAL_NAMES = {
    "f64::EPSILON = 2^-52": 2.0**-52,
    "TWO_POW_50 = 2^50": 2.0**50,
    "2^-1021": 2.0**-1021,
    "2^-1000": 2.0**-1000,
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


def test_derived_f64_values_recompute():
    """The binary64 derived points of version 2 (scripts/derive_switch_points.py) equal the YAML.
    The Arb ones (kn rescaling) are not recomputed here (bisection with Arb at K_1000)."""
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import derive_switch_points as d

    def values(fn, file_suffix, line, orders=None):
        return [
            float.fromhex(e["value"])
            for e in DOC["entries"]
            if e["function"] == fn and e["file"].endswith(file_suffix) and e["line"] == line
            and (orders is None or e.get("orders") == orders)
        ]

    assert values("y1", "xsf/j1.rs", 143) == [d.y1_inv_overflow()]
    fix = d.lambertw_branch_fix()
    assert values("lambertw0", "xsf/lambertw.rs", 56) == [fix["lambertw0"]]
    assert values("lambertwm1", "xsf/lambertw.rs", 56) == [fix["lambertwm1"]]
    for n, line in ((2, 100), (3, 100), (5, 107), (10, 107), (20, 107), (31, 107)):
        assert values("kn", "xsf/kn.rs", line, [n]) == [d.kn_series_guard(n)], n
        x = d.kn_series_guard(n)
        assert d.kn_series_guard_fires(n, x) and not d.kn_series_guard_fires(n, math.nextafter(x, 3.0))


def test_derived_version3_values_recompute():
    """The derived points of version 3 (d34c317): the two-half exponentials recomputed by Arb
    bisection and checked against this host's C library (Rust's exp_m1 and cosh call it); the Y_n
    step-overflow points checked at the value (overflows) and at its next_up (does not); the kn
    quarter path unreachable at every campaign order."""
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import derive_switch_points as d
    from benchlib import fp
    from benchlib.functions import ORDERS

    def entries(fn, typ, file_suffix):
        return [e for e in DOC["entries"] if e["function"] == fn and e["type"] == typ and e["file"].endswith(file_suffix)
                and e["kind"] == "derived"]

    v = d.exprel_expm1_overflow()
    assert [float.fromhex(e["value"]) for e in entries("exprel", "f64", "xsf/log_exp.rs")] == [v]
    assert math.isfinite(math.expm1(v)) and d._overflows(math.expm1, fp.next_up(v))
    v = d.shichi_cosh_overflow()
    for fn in ("shi", "chi"):
        assert [float.fromhex(e["value"]) for e in entries(fn, "f64", "xsf/shichi.rs")] == [v]
    assert math.isfinite(math.cosh(v)) and d._overflows(math.cosh, fp.next_up(v))
    for typ, suffix in (("f64", "xsf/yn.rs"), ("df64", "generic/bessel.rs")):
        es = [e for e in entries("yn", typ, suffix) if "is_finite" in e["expr"] or "is_infinite" in e["expr"]]
        assert sorted(e["orders"][0] for e in es) == [n for n in ORDERS if n >= 2]
        for e in es:
            n, x = e["orders"][0], float.fromhex(e["value"])
            assert d.yn_step_overflows(n, typ, x) and not d.yn_step_overflows(n, typ, fp.next_up(x)), (typ, n)
    for n in ORDERS:
        if n >= 2:
            assert d.kn_unscale_quarter(n) == [], n


def test_version3_df64_ln_half_entries():
    es = [e for e in DOC["entries"] if e.get("via") == "ln_half" and e["type"] == "df64"]
    assert sorted(e["function"] for e in es) == sorted(["y0", "y1", "yn", "k0", "k0e", "k1", "k1e", "kn"])
    for e in es:
        assert e["expr"].startswith("h + h == x") and e["compare"] == "full" and e["value"] == "0x1.0000000000000p-1021"
