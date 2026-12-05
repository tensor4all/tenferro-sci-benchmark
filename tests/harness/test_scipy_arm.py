"""The SciPy arm through its command line (scripts/scipy_arm/bin/scipy): list, eval layout and order, the
order argument, the per-element status sidecar, the pair outputs of sici/shichi and the real part
of lambertw, and the time hash equal to the eval hash (throughput; latency is a usage error).
Expected values come from the arm's own interpreter calling scipy.special directly.

Build first (`scripts/scipy_arm/build.sh`), then
`uv run --python 3.12 python -I -m pytest tests/harness/test_scipy_arm.py`.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import subprocess
from pathlib import Path

import pytest

ARM = Path(__file__).resolve().parents[2] / "scripts" / "scipy_arm"
EXE = ARM / "bin" / "scipy"
PY = ARM / ".venv" / "bin" / "python"

if not EXE.exists():
    pytest.fail(f"{EXE} is not built: run scripts/scipy_arm/build.sh", pytrace=False)


def write_f64(p: Path, v) -> None:
    p.write_bytes(struct.pack(f"<{len(v)}d", *v))


def read_f64(p: Path) -> list[float]:
    b = p.read_bytes()
    return list(struct.unpack(f"<{len(b) // 8}d", b))


def bits(x: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def run(*a: str) -> tuple[int, str, str]:
    o = subprocess.run([str(EXE), *a], capture_output=True, text=True)
    return o.returncode, o.stdout, o.stderr


def direct(expr: str, xs) -> list[float]:
    """scipy.special evaluated directly, element by element, in the arm's interpreter."""
    code = ("import sys, json, numpy as np, scipy.special as sc\n"
            "xs = json.loads(sys.stdin.read())\n"
            f"print(json.dumps([float.hex(float({expr})) for x in xs]))\n")
    o = subprocess.run([str(PY), "-I", "-c", code], input=json.dumps(xs), capture_output=True, text=True, check=True)
    return [float.fromhex(h) for h in json.loads(o.stdout)]


def direct_tuple(name: str, rows) -> list[float]:
    code = ("import sys, json, scipy.special as sc\n"
            "rows = json.loads(sys.stdin.read())\n"
            f"print(json.dumps([float.hex(float(sc.{name}(*row))) for row in rows]))\n")
    o = subprocess.run([str(PY), "-I", "-c", code], input=json.dumps(rows), capture_output=True, text=True, check=True)
    return [float.fromhex(h) for h in json.loads(o.stdout)]


def eval_(d: Path, f: str, order: str | None, x) -> Path:
    inp, out = d / f"{f}.bin", d / f"{f}.out"
    write_f64(inp, x)
    a = ["eval", "--function", f, "--type", "f64", "--input", str(inp), "--output", str(out)]
    if order is not None:
        a += ["--order", order]
    c, _, e = run(*a)
    assert c == 0, e
    return out


XS = [0.5, 3.0, 0.0, -0.0, 1e300, math.inf, 2.0, 1e-320]


def test_list():
    c, o, _ = run("list")
    assert c == 0
    rows = [json.loads(l) for l in o.splitlines()]
    assert len(rows) == 28
    assert {r["function"] for r in rows if r["order"]} == {"kn", "yn", "expn"}
    assert all(r["type"] == "f64" and r["status"] and not r["derived"] for r in rows)
    assert {r["function"]: r["arity"] for r in rows}["hyp2f1"] == 4
    assert {r["function"]: r["arity"] for r in rows}["hyp1f1"] == 3
    assert "scaled_exp1" not in {r["function"] for r in rows}
    c, o, _ = run("info")
    assert c == 0 and o.count("\n") == 1 and json.loads(o)["version"] == "1.16.3"


@pytest.mark.parametrize("f,expr", [("j0", "sc.j0(x)"), ("k1e", "sc.k1e(x)"), ("spence", "sc.spence(x)"),
                                    ("si", "sc.sici(x)[0]"), ("ci", "sc.sici(x)[1]"), ("shi", "sc.shichi(x)[0]"),
                                    ("chi", "sc.shichi(x)[1]"), ("lambertw0", "sc.lambertw(x, 0).real"),
                                    ("lambertwm1", "sc.lambertw(x, -1).real")])
def test_eval_is_in_input_order_and_equals_the_direct_call(tmp_path, f, expr):
    xs = XS + [-x for x in XS] + [-0.3, -0.36787944117144233]
    y = read_f64(eval_(tmp_path, f, None, xs))
    want = direct(expr, xs)
    assert len(y) == len(xs)
    assert [bits(v) if not math.isnan(v) else "nan" for v in y] == [bits(v) if not math.isnan(v) else "nan" for v in want]
    assert len((tmp_path / f"{f}.out.status").read_bytes()) == len(xs)


def test_eval_with_order(tmp_path):
    xs = [0.5, 2.0, 30.0, 0.0]
    for f in ("kn", "yn", "expn"):
        y = read_f64(eval_(tmp_path, f, "5", xs))
        assert y == direct(f"sc.{f}(5, x)", xs)
    inp, outp = tmp_path / "kn.bin", tmp_path / "missing.out"
    c, _, e = run("eval", "--function", "kn", "--type", "f64", "--input", str(inp), "--output", str(outp))
    assert c == 2 and "--order" in e and not outp.exists()
    c, _, e = run("eval", "--function", "j0", "--type", "f64", "--order", "2", "--input", str(inp), "--output", str(outp))
    assert c == 2 and "takes no --order" in e and not outp.exists()
    c, _, e = run("eval", "--function", "j0", "--type", "df64", "--input", str(inp), "--output", str(outp))
    assert c == 2 and "not provided" in e


def test_hypergeometric_tuple_layout_accuracy_and_timing(tmp_path):
    cases = {
        "hyp2f1": [(1.0, 1.0, 2.0, 0.25), (0.5, 1.5, 2.5, -0.4)],
        "hyp1f1": [(1.0, 1.0, 0.5), (-0.5, 1.25, 2.0)],
        "hyperu": [(1.0, 1.0, 1.0), (0.5, 0.5, 2.0)],
    }
    for f, rows in cases.items():
        flat = [v for row in rows for v in row]
        out = eval_(tmp_path, f, None, flat)
        actual = read_f64(out)
        expected = direct_tuple(f, rows)
        assert [bits(x) for x in actual] == [bits(x) for x in expected]
        inp = tmp_path / f"{f}.bin"
        c, o, e = run("time", "--function", f, "--type", "f64", "--input", str(inp), "--mode", "throughput",
                      "--prime-ms", "5", "--reps", "3", "--min-rep-ms", "2")
        assert c == 0, e
        j = json.loads(o)
        assert j["points"] == len(rows) and j["outputs_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()

    bad = tmp_path / "bad-tuple.bin"
    write_f64(bad, [1.0, 2.0, 3.0])
    c, _, e = run("eval", "--function", "hyp2f1", "--type", "f64", "--input", str(bad), "--output", str(tmp_path / "bad.out"))
    assert c == 2 and "whole number of 4-argument" in e


def test_status_is_per_element_from_scipy_errstate(tmp_path):
    out = eval_(tmp_path, "k0", None, [-1.0, 0.0, 1e-320, 2.0, 1.0])
    st = (tmp_path / "k0.out.status").read_bytes()
    # k0: domain error (x < 0), singularity (0), overflow (subnormal); ok at 2 and 1.
    assert st == bytes([1, 1, 1, 0, 0])
    y = read_f64(out)
    assert math.isnan(y[0]) and y[1] == math.inf and y[3] == direct("sc.k0(x)", [2.0])[0]


def test_time_hash_equals_eval_hash_and_latency_is_not_applicable(tmp_path):
    xs = [(i - 2048.0) * 0.37 for i in range(4096)]
    xs[5] = math.nan
    xs[6] = -math.inf
    for f, n in (("j0", None), ("kn", "5"), ("si", None), ("ci", None), ("chi", None), ("lambertw0", None),
                 ("lambertwm1", None)):
        out = eval_(tmp_path, f, n, xs)
        h = hashlib.sha256(out.read_bytes()).hexdigest()
        a = ["time", "--function", f, "--type", "f64", "--input", str(tmp_path / f"{f}.bin"), "--mode", "throughput",
             "--prime-ms", "5", "--reps", "3", "--min-rep-ms", "2"] + (["--order", n] if n else [])
        c, o, e = run(*a)
        assert c == 0, e
        j = json.loads(o)
        assert j["outputs_sha256"] == h, f
        assert j["calls_per_rep"] == j["passes_per_rep"] * 4096 and len(j["ns_per_call"]) == 3
        assert j["prime_ms_actual"] >= 5.0
        a[a.index("throughput")] = "latency"
        c, _, e = run(*a)
        assert c == 2 and "not applicable" in e
