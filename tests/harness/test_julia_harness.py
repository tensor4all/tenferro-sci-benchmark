"""The Julia harness through its command line, on the toy arm `julia-harness-selftest`: the same
checks as tests/harness/test_cxx_harness.py and src/harness/tests/cli.rs (order, layout, the
status sidecar, the time hash equal to the eval hash in both modes, the latency chain), with a
Julia exception in place of a panic or a C++ exception, plus two Julia-specific checks: nothing is
compiled inside the timed repetitions, and the compiled pass functions contain the opaque
barriers.

Build first (`scripts/julia/julia-harness/build-selftest.sh`), then
`uv run --python 3.12 python -I -m pytest tests/harness/test_julia_harness.py`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXE = Path(os.environ.get("JULIA_HARNESS_SELFTEST", ROOT / "scripts" / "julia" / "julia-harness" / "bin" / "julia-harness-selftest"))

if not EXE.exists():
    pytest.fail(f"{EXE} is not built: run scripts/julia/julia-harness/build-selftest.sh", pytrace=False)

INF = math.inf
NAN = math.nan


def write_f64(p: Path, v) -> None:
    p.write_bytes(struct.pack(f"<{len(v)}d", *v))


def read_f64(p: Path) -> list[float]:
    b = p.read_bytes()
    return list(struct.unpack(f"<{len(b) // 8}d", b))


def bits(x: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def run(*args: str) -> tuple[int, str, str]:
    o = subprocess.run([str(EXE), *args], capture_output=True, text=True)
    return o.returncode, o.stdout, o.stderr


def eval_(d: Path, f: str, ty: str, order: str | None, x) -> Path:
    inp, out = d / f"{f}.{ty}.bin", d / f"{f}.{ty}.out"
    write_f64(inp, x)
    a = ["eval", "--function", f, "--type", ty, "--input", str(inp), "--output", str(out)]
    if order is not None:
        a += ["--order", order]
    c, _, e = run(*a)
    assert c == 0, e
    return out


def time_json(d: Path, f: str, ty: str, order: str | None, mode: str, mask: str | None = None) -> dict:
    inp = d / f"{f}.{ty}.bin"
    a = ["time", "--function", f, "--type", ty, "--input", str(inp), "--mode", mode,
         "--prime-ms", "5", "--reps", "3", "--min-rep-ms", "2"]
    if order is not None:
        a += ["--order", order]
    if mask is not None:
        a += ["--latency-mask-for-test", mask]
    c, o, e = run(*a)
    assert c == 0, e
    assert o.count("\n") == 1
    return json.loads(o)


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


XS = [0.5, -3.0, 0.0, -0.0, 1e300, INF, 2.0]


def test_info_is_one_line_and_list_has_every_entry():
    c, o, _ = run("info")
    assert c == 0
    assert o.count("\n") == 1 and o.endswith("\n")
    assert json.loads(o)["arm"] == "julia-harness-selftest"
    c, o, _ = run("list")
    assert c == 0
    lines = o.splitlines()
    assert len(lines) == 9
    assert lines[0] == '{"function":"sq","type":"f64","derived":false,"order":false,"arity":1,"status":true}'
    assert any('"function":"ddn","type":"df64","derived":true,"order":true' in line for line in lines)
    assert lines[1] == '{"function":"sqrt_status","type":"f64","derived":false,"order":false,"arity":1,"status":true}'
    assert any('"function":"dot2"' in line and '"arity":2' in line for line in lines)


def test_eval_f64_is_in_input_order_one_value_per_input(tmp_path):
    out = eval_(tmp_path, "sq", "f64", None, XS)
    y = read_f64(out)
    assert [bits(v) for v in y] == [bits(x * x + 0.25) for x in XS]
    # Every Julia entry is a status entry (exceptions are out-of-band errors): the sidecar is
    # always written, all zero here.
    assert (tmp_path / "sq.f64.out.status").read_bytes() == bytes(len(XS))


def test_eval_with_order(tmp_path):
    assert read_f64(eval_(tmp_path, "lin", "f64", "3", [1.0, 2.0, -1.0])) == [3.5, 6.5, -2.5]
    inp, outp = tmp_path / "lin.f64.bin", tmp_path / "missing-order.out"
    c, _, e = run("eval", "--function", "lin", "--type", "f64", "--input", str(inp), "--output", str(outp))
    assert c == 2
    assert not outp.exists()
    assert "--order" in e
    c, _, e = run("eval", "--function", "sq", "--type", "f64", "--order", "2", "--input", str(inp), "--output", str(outp))
    assert c == 2 and "takes no --order" in e
    assert not outp.exists()


def test_status_sidecar_one_byte_per_input(tmp_path):
    inp, out = tmp_path / "s.bin", tmp_path / "s.out"
    write_f64(inp, XS)
    c, _, e = run("eval", "--function", "sqrt_status", "--type", "f64", "--input", str(inp), "--output", str(out))
    assert c == 0, e
    assert "1 input(s) threw an exception" in e and "DomainError" in e
    y = read_f64(out)
    assert math.isnan(y[1]), "a call that throws is written as NaN"
    assert y[0] == math.sqrt(0.5)
    assert bits(y[3]) == bits(-0.0)
    assert (tmp_path / "s.out.status").read_bytes() == bytes([0, 1, 0, 0, 0, 0, 0])


def test_df64_layout_hi_then_lo(tmp_path):
    x = [1.0, 1e-20, -2.0, -3e-17, 0.0, -0.0]
    y = read_f64(eval_(tmp_path, "dd", "df64", None, x))
    want = [2.0 * 1.0 + 1.0, 3.0 * 1e-20, 2.0 * -2.0 + 1.0, 3.0 * -3e-17, 1.0, 3.0 * -0.0]
    assert [bits(v) for v in y] == [bits(v) for v in want]
    assert math.copysign(1.0, y[5]) < 0
    assert read_f64(eval_(tmp_path, "ddn", "df64", "2", x)) == [3.0, 1e-20, 0.0, -3e-17, 2.0, -0.0]
    assert (tmp_path / "ddn.df64.out.status").read_bytes() == bytes(3)
    # An odd number of words is a usage error for df64.
    inp, outp = tmp_path / "odd.bin", tmp_path / "odd.out"
    write_f64(inp, [1.0, 2.0, 3.0])
    c, _, e = run("eval", "--function", "dd", "--type", "df64", "--input", str(inp), "--output", str(outp))
    assert c == 2 and "odd number of words" in e


def test_tuple_inputs_preserve_argument_order_and_time_all_points(tmp_path):
    out = eval_(tmp_path, "dot2", "f64", None, [1.0, 10.0, 2.0, 20.0, -3.0, 4.0])
    assert read_f64(out) == [21.0, 42.0, 5.0]
    j = time_json(tmp_path, "dot2", "f64", None, "throughput")
    assert j["points"] == 3 and j["outputs_sha256"] == sha_file(out)

    c, _, e = run("time", "--function", "dot2", "--type", "f64", "--input", str(tmp_path / "dot2.f64.bin"),
                  "--mode", "latency")
    assert c == 2 and "throughput timing only" in e

    bad = tmp_path / "bad-tuple.bin"
    write_f64(bad, [1.0, 2.0, 3.0])
    c, _, e = run("eval", "--function", "dot2", "--type", "f64", "--input", str(bad), "--output", str(tmp_path / "bad.out"))
    assert c == 2 and "whole" in e and "2-argument" in e

    out = eval_(tmp_path, "dd2", "df64", None, [1.0, 0.125, 10.0, 0.25, 2.0, 0.25, 20.0, 0.5])
    assert read_f64(out) == [21.0, 0.625, 42.0, 1.25]


def test_time_hash_equals_eval_hash_in_both_modes(tmp_path):
    xs = [(i - 2048.0) * 0.37 for i in range(4096)]
    xs[5] = NAN
    xs[6] = -INF
    cases = [
        ("sq", "f64", None, xs),
        # sqrt throws for x < 0, and a timed loop does not catch: |x| (NaN stays NaN).
        ("sqrt_status", "f64", None, [abs(x) for x in xs]),
        ("lin", "f64", "7", xs),
        ("dd", "df64", None, [w for x in xs for w in (x, x * 1e-17)]),
        ("ddn", "df64", "3", [w for x in xs for w in (x, x * 1e-17)]),
    ]
    for f, ty, n, x in cases:
        h = sha_file(eval_(tmp_path, f, ty, n, x))
        for mode in ("throughput", "latency"):
            j = time_json(tmp_path, f, ty, n, mode)
            assert j["outputs_sha256"] == h, (f, ty, mode, j)
            assert j["latency_mask_nonzero"] is False
            assert j["calls_per_rep"] == j["passes_per_rep"] * (len(x) // (2 if ty == "df64" else 1))
            assert len(j["ns_per_call"]) == 3 and len(j["rep_ms"]) == 3, "3 repetitions"
            assert j["prime_ms_actual"] >= 5.0, "primed at least --prime-ms"
            assert j["points"] == len(x) // (2 if ty == "df64" else 1)
            assert j["order"] == (int(n) if n else None)
            assert j["status_errors_last_pass"] == 0
            # The package image holds the compiled loops: nothing compiles in the timed region.
            assert j["compile_ns_timed"] == 0, j


def test_latency_chain_is_real_and_the_zero_mask_leaves_outputs_unchanged(tmp_path):
    # With the mask 0 (the default) the hash equals eval's. A nonzero mask must change the
    # outputs: the previous result really feeds the next input.
    xs = [i * 0.001 for i in range(1, 4097)]
    h = sha_file(eval_(tmp_path, "sq", "f64", None, xs))
    assert time_json(tmp_path, "sq", "f64", None, "latency")["outputs_sha256"] == h
    j1 = time_json(tmp_path, "sq", "f64", None, "latency", "0x0000000000000001")
    assert j1["latency_mask_nonzero"] is True
    assert j1["outputs_sha256"] != h, "a nonzero mask must perturb the chain"
    # Throughput ignores the mask.
    assert time_json(tmp_path, "sq", "f64", None, "throughput", "0x1")["outputs_sha256"] == h
    # df64: both words are chained.
    xd = [w for x in xs for w in (x, x * 1e-18)]
    hd = sha_file(eval_(tmp_path, "dd", "df64", None, xd))
    assert time_json(tmp_path, "dd", "df64", None, "latency")["outputs_sha256"] == hd
    assert time_json(tmp_path, "dd", "df64", None, "latency", "0x1")["outputs_sha256"] != hd


def test_unknown_function_is_a_usage_error():
    c, _, e = run("eval", "--function", "nope", "--type", "f64", "--input", "x", "--output", "y")
    assert c == 2
    assert "not provided" in e


def test_an_exception_in_the_library_is_an_error_record_and_eval_goes_on(tmp_path):
    x = [1.0, 13.0, 2.0, 13.0, 13.0, 3.0, 13.0]
    inp, out = tmp_path / "p.bin", tmp_path / "p.out"
    write_f64(inp, x)
    c, _, e = run("eval", "--function", "throw13", "--type", "f64", "--input", str(inp), "--output", str(out))
    assert c == 0, e
    assert "4 input(s) threw an exception" in e and "thirteen" in e
    y = read_f64(out)
    assert len(y) == 7
    assert (y[0], y[2], y[5]) == (2.0, 3.0, 4.0)
    assert all(math.isnan(y[i]) for i in (1, 3, 4, 6))
    assert (tmp_path / "p.out.status").read_bytes() == bytes([0, 1, 0, 1, 1, 0, 1])
    # df64: both words NaN.
    xd = [w for v in (1.0, 13.0, 2.0) for w in (v, 0.5e-16)]
    yd = read_f64(eval_(tmp_path, "throw13", "df64", None, xd))
    assert len(yd) == 6
    assert (yd[0], yd[1], yd[4], yd[5]) == (2.0, 0.5e-16, 3.0, 0.5e-16)
    assert math.isnan(yd[2]) and math.isnan(yd[3])
    assert (tmp_path / "throw13.df64.out.status").read_bytes() == bytes([0, 1, 0])
    # No exception: the sidecar is all zero.
    out2 = eval_(tmp_path, "throw13", "f64", None, [1.0, 2.0])
    assert read_f64(out2) == [2.0, 3.0]
    assert (tmp_path / "throw13.f64.out.status").read_bytes() == bytes(2)
    # In the timed loop an exception is not caught: `time` fails with an error.
    c, _, e = run("time", "--function", "throw13", "--type", "f64", "--input", str(inp), "--mode", "throughput",
                  "--prime-ms", "1", "--reps", "1", "--min-rep-ms", "1")
    assert c == 2 and "thirteen" in e


def test_sha256_of_a_large_and_odd_sized_output(tmp_path):
    for n in (0, 1, 7, 8, 9, 15, 16, 17, 100003):
        x = [i * 0.5 for i in range(n)]
        h = sha_file(eval_(tmp_path, "sq", "f64", None, x))
        assert time_json(tmp_path, "sq", "f64", None, "throughput")["outputs_sha256"] == h, n


def julia_cmd(code: str) -> list[str]:
    """The wrapper's environment and flags with another -e program (for introspection)."""
    w = EXE.read_text()
    exe = re.search(r"^\s*(/\S+/bin/julia) (.*?) --project=", w, re.M)
    depot = re.search(r'JULIA_DEPOT_PATH="\$H/([^:"]+):([^"]+)"', w)
    root = EXE.resolve().parents[4]
    proj = re.search(r'--project="\$H/([^"]+)"', w).group(1)
    env = ["env", f"JULIA_DEPOT_PATH={root / depot.group(1)}:{depot.group(2)}", "JULIA_LOAD_PATH=@:@stdlib",
           "JULIA_PKG_OFFLINE=true", "JULIA_PKG_PRECOMPILE_AUTO=0"]
    return [*env, exe.group(1), *exe.group(2).split(), f"--project={root / proj}", "-e", code]


def test_the_pass_functions_keep_the_barriers_and_the_call():
    # The optimized IR of the timed loops for the `sq` entry: each pass reads the input pointer
    # through the asm barrier; throughput makes the accumulator opaque (the memory-clobber
    # variant); latency makes the mask opaque. Each pass function is a real function (noinline).
    code = """
        using HarnessSelftest, BenchHarness, InteractiveUtils
        f = HarnessSelftest.ARM.entries[1].f
        acc = Ref((0.0, 0.0)); prev = Ref(0.0)
        for (pf, args) in ((BenchHarness.pass_throughput!, (typeof(f), Ptr{Float64}, Ptr{Float64}, Int, typeof(acc))),
                           (BenchHarness.pass_latency!, (typeof(f), Ptr{Float64}, Ptr{Float64}, Int, typeof(prev))))
            println("=== ", pf)
            code_llvm(stdout, pf, args; debuginfo = :none)
        end
    """
    o = subprocess.run(julia_cmd(code), capture_output=True, text=True)
    assert o.returncode == 0, o.stderr
    tp, lat = o.stdout.split("=== ")[1:3]
    assert tp.count('asm sideeffect "", "=r,0"(') == 1, "input pointer barrier"
    assert tp.count('asm sideeffect "", "=r,0,~{memory}"(') == 2, "accumulator barriers (two words)"
    assert lat.count('asm sideeffect "", "=r,0"(') == 2, "input pointer and mask barriers"
    assert "noinline" in tp or "define" in tp
