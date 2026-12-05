"""Arm `scipy`: scipy.special 1.16.3 ufuncs over the whole input array (docs/protocol.md §2, §6:
"Python ufunc over an array; its own table"), with the arm contract's command line
(docs/arm-contract.md). Run by `scripts/scipy_arm/bin/scipy` (written by `scripts/scipy_arm/build.sh`) with the
arm's own pinned environment `scripts/scipy_arm/.venv` (`scripts/scipy_arm/pyproject.toml`, `uv.lock`) and
`python -I`.

| canonical | call (public scipy.special API) | the xsf code it reaches in SciPy 1.16.3 |
| --- | --- | --- |
| `j0 j1 y0 y1` | `j0(x)`, `j1(x)`, `y0(x)`, `y1(x)` | cephes `j0 j1 y0 y1` |
| `i0 i0e i1 i1e` | `i0(x)`, `i0e(x)`, `i1(x)`, `i1e(x)` | cephes |
| `k0 k0e k1 k1e` | `k0(x)`, `k0e(x)`, `k1(x)`, `k1e(x)` | cephes |
| `kn` | `kn(n, x)`, loop `ld->d` | `special_cyl_bessel_k_int`, AMOS `K_v` at `v = n` |
| `yn` | `yn(n, x)`, loop `ld->d` | cephes `yn` |
| `exp1 expi` | `exp1(x)`, `expi(x)`, loop `d->d` | `xsf::exp1`, `xsf::expi` |
| `expn` | `expn(n, x)`, loop `ld->d` | cephes `expn` |
| `si ci` | `sici(x)` (`[0]`, `[1]`) | `xsf::sici` (real); for `x < 0` `ci` is the real part, as documented |
| `shi chi` | `shichi(x)` (`[0]`, `[1]`) | `xsf::shichi` (real); for `x < 0` `chi` is the real part, as documented |
| `spence` | `spence(x)`, loop `d->d` | cephes `spence`, SciPy's convention `Li2(1 - x)`: the canonical one |
| `exprel` | `exprel(x)` | `xsf::exprel` |
| `lambertw0 lambertwm1` | `lambertw(x, k).real`, `k = 0, -1`, default `tol = 1e-8` | the complex `_lambertw` ufunc (`Dld->D`); the real part, as in SciPy's own examples; outside the real domain the real part is finite where the canonical value is NaN |
| `hyp2f1` | `hyp2f1(a, b, c, x)` | public SciPy ufunc |
| `hyp1f1` | `hyp1f1(a, b, x)` | public SciPy ufunc |
| `hyperu` | `hyperu(a, b, x)` | public SciPy ufunc |

Not provided: `scaled_exp1` (only the private `scipy.special._ufuncs._scaled_exp1` exists; it is not
public API) and every Df64 entry (scipy.special has no double-double type). No entry is derived.
The three hypergeometric functions use tuple inputs: each point stores all scalar arguments in
canonical order and the ufunc is called once with one array per argument.

eval: the values come from one ufunc call over the whole input (`out=` a preallocated array; with
`scipy.special.errstate(all="ignore")` and `numpy.errstate(all="ignore")`), written in input
order. Status (the `.status` sidecar, one byte per input): SciPy's documented error mechanism is
`scipy.special.errstate` / `seterr` (categories singular, underflow, overflow, slow, loss,
no_result, domain, arg, other, memory; SciPy also maps the floating-point exception flags raised in
a loop to them). Its `raise` action raises once per call, without saying which element, so status
is taken per element: each input is evaluated again alone, `f(x[i:i+1])`, under
`errstate(all="raise")`, and is 1 when that call raises `SpecialFunctionError`. The value of every
element that does not raise is compared with the array call's bit for bit (NaN payloads aside);
a mismatch is reported on stderr (it would mean that the array and the one-element loop compute
different things).

time (protocol §6, SciPy's own table): throughput only. One pass is one call of the public
function over the whole input array, into a preallocated `out=` array where the ufunc takes one
(sici/shichi into both of their outputs; `lambertw`, a Python wrapper without `out=`, returns a new
complex array each pass). The same rules as the compiled harnesses otherwise: the input is loaded
first, time-based priming in whole passes, `passes_per_rep` from the priming rate, `--reps`
repetitions, `outputs_sha256` of the last pass in the eval layout (for lambertw the real parts,
taken after the clock stops). There is no accumulator: Python does not eliminate or hoist a call,
and each pass's result is kept in the output array. Latency is not applicable: a dependent chain
needs one ufunc call per element, which measures Python's per-call dispatch, not the ufunc loop;
`--mode latency` is a usage error.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import scipy.special as sc

ARM_DIR = Path(__file__).resolve().parent


class UsageError(Exception):
    pass


# name -> (has_order, array function f(x[, n], out) -> array, out_kind)
#   out_kind "out": the ufunc takes out=; "pair0"/"pair1": sici/shichi, two outputs; "new": no out=.
def _entries():
    e = {}
    for name in ("j0", "j1", "y0", "y1", "i0", "i0e", "i1", "i1e", "k0", "k0e", "k1", "k1e", "exp1", "expi",
                 "spence", "exprel"):
        e[name] = (False, getattr(sc, name), "out")
    for name in ("kn", "yn", "expn"):
        e[name] = (True, getattr(sc, name), "out")
    e["si"] = (False, sc.sici, "pair0")
    e["ci"] = (False, sc.sici, "pair1")
    e["shi"] = (False, sc.shichi, "pair0")
    e["chi"] = (False, sc.shichi, "pair1")
    e["lambertw0"] = (False, lambda x: sc.lambertw(x, 0), "complex")
    e["lambertwm1"] = (False, lambda x: sc.lambertw(x, -1), "complex")
    e["hyp2f1"] = (False, sc.hyp2f1, "out")
    e["hyp1f1"] = (False, sc.hyp1f1, "out")
    e["hyperu"] = (False, sc.hyperu, "out")
    return e


ENTRIES = _entries()
ARITIES = {"hyp2f1": 4, "hyp1f1": 3, "hyperu": 3}


def point_args(name: str, words: np.ndarray) -> tuple[np.ndarray, ...]:
    arity = ARITIES.get(name, 1)
    if words.size % arity:
        raise UsageError(f"input does not contain a whole number of {arity}-argument f64 points")
    if arity == 1:
        return (words,)
    matrix = words.reshape((-1, arity))
    return tuple(np.ascontiguousarray(matrix[:, i]) for i in range(arity))


def call_args(name: str, order, xs: tuple[np.ndarray, ...], out=None, out2=None) -> np.ndarray:
    """One call with each scalar argument represented by a contiguous array."""
    has_order, f, kind = ENTRIES[name]
    args = ((order,) if has_order else ()) + xs
    if kind == "out":
        return f(*args, out=out) if out is not None else f(*args)
    if kind in ("pair0", "pair1"):
        if out is not None:
            pair = (out, out2) if kind == "pair0" else (out2, out)
            f(*args, out=pair)
            return out
        return f(*args)[0 if kind == "pair0" else 1]
    return f(*args)  # complex: the caller takes .real


def call(name: str, order, x: np.ndarray, out=None, out2=None) -> np.ndarray:
    """One call of the public function over x; returns the canonical result as float64."""
    return call_args(name, order, (x,), out=out, out2=out2)


def canonical(name: str, y: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(y.real, dtype="<f8") if ENTRIES[name][2] == "complex" else y


def read_input(path: str) -> np.ndarray:
    p = Path(path)
    if not p.is_file():
        raise UsageError(f"{path}: cannot open")
    b = p.read_bytes()
    if len(b) % 8:
        raise UsageError(f"{path}: {len(b)} bytes is not a whole number of f64")
    return np.frombuffer(b, dtype="<f8").copy()


def need_order(name: str, order):
    if ENTRIES[name][0] and order is None:
        raise UsageError("this function needs --order")
    if not ENTRIES[name][0] and order is not None:
        raise UsageError("this function takes no --order")


def do_eval(name: str, order, x: np.ndarray, output: str) -> None:
    xs = point_args(name, x)
    n = xs[0].size
    with sc.errstate(all="ignore"), np.errstate(all="ignore"):
        if ENTRIES[name][2] == "complex":
            y = canonical(name, call_args(name, order, xs))
        else:
            y = np.empty(n, dtype=np.float64)
            call_args(name, order, xs, out=y, out2=np.empty_like(y))
    status = np.zeros(n, dtype=np.uint8)
    mismatch = 0
    first = None
    with sc.errstate(all="raise"), np.errstate(all="ignore"):
        for i in range(n):
            try:
                one = tuple(a[i:i + 1] for a in xs)
                yi = canonical(name, call_args(name, order, one))
            except sc.SpecialFunctionError as err:
                status[i] = 1
                if first is None:
                    first = str(err)
                continue
            a, b = yi.view("<u8")[0], y[i:i + 1].view("<u8")[0]
            if a != b and not (np.isnan(yi[0]) and np.isnan(y[i])):
                mismatch += 1
    Path(output).write_bytes(np.ascontiguousarray(y, dtype="<f8").tobytes())
    Path(output + ".status").write_bytes(status.tobytes())
    if status.any():
        print(f"eval: {int(status.sum())} input(s) raised SpecialFunctionError under errstate(all='raise'), "
              f"status 1. First: {first}", file=sys.stderr)
    if mismatch:
        print(f"eval: WARNING {mismatch} element(s) differ between the array call and the one-element call",
              file=sys.stderr)


def do_time(name: str, order, x: np.ndarray, prime_ms: float, reps: int, min_rep_ms: float) -> dict:
    xs = point_args(name, x)
    n = xs[0].size
    kind = ENTRIES[name][2]
    out = np.zeros(n, dtype=np.float64)
    out2 = np.zeros(n, dtype=np.float64)
    last = [None]

    if kind == "complex":
        def one_pass():
            last[0] = call_args(name, order, xs)
    else:
        def one_pass():
            call_args(name, order, xs, out=out, out2=out2)

    ns, rms = [], []
    with sc.errstate(all="ignore"), np.errstate(all="ignore"):
        t0 = time.perf_counter_ns()
        prime_passes = 0
        while True:
            one_pass()
            prime_passes += 1
            if (time.perf_counter_ns() - t0) * 1e-6 >= prime_ms:
                break
        prime_ms_actual = (time.perf_counter_ns() - t0) * 1e-6
        per_pass_ms = prime_ms_actual / prime_passes
        passes = max(1, int(np.ceil(min_rep_ms / per_pass_ms))) if per_pass_ms > 0 else 1
        for _ in range(reps):
            t = time.perf_counter_ns()
            for _ in range(passes):
                one_pass()
            e = time.perf_counter_ns() - t
            ns.append(e / (passes * max(n, 1)))
            rms.append(e * 1e-6)
    y = canonical(name, last[0]) if kind == "complex" else out
    h = hashlib.sha256(np.ascontiguousarray(y, dtype="<f8").tobytes()).hexdigest()
    return {"function": name, "type": "f64", "order": order, "mode": "throughput", "points": n,
            "ns_per_call": ns, "rep_ms": rms, "calls_per_rep": passes * n, "passes_per_rep": passes,
            "prime_ms_actual": prime_ms_actual, "prime_passes": prime_passes, "latency_mask_nonzero": False,
            "status_errors_last_pass": None, "outputs_sha256": h,
            "note": "Python ufunc over the array, includes dispatch (protocol §6); status not taken in time"}


def parse_args(a: list[str]) -> dict:
    m = {}
    i = 0
    while i < len(a):
        if not a[i].startswith("--"):
            raise UsageError(f"unexpected argument {a[i]}")
        if i + 1 >= len(a):
            raise UsageError(f"{a[i]} needs a value")
        m[a[i][2:]] = a[i + 1]
        i += 2
    return m


def get(m, k):
    if k not in m:
        raise UsageError(f"missing --{k}")
    return m[k]


def num(m, k, conv, default):
    if k not in m:
        return default
    try:
        return conv(m[k])
    except ValueError:
        raise UsageError(f"bad --{k} {m[k]}") from None


def run_command(args: list[str]) -> str:
    if not args:
        raise UsageError("usage: <arm> info|list|eval|time ...")
    cmd, rest = args[0], parse_args(args[1:])
    if cmd == "info":
        info = json.loads((ARM_DIR / "build-info.json").read_text())
        return json.dumps(info) + "\n"
    if cmd == "list":
        return "".join(json.dumps({"function": k, "type": "f64", "derived": False, "order": v[0],
                                   "arity": ARITIES.get(k, 1), "status": True},
                                  separators=(",", ":")) + "\n" for k, v in ENTRIES.items())
    if cmd not in ("eval", "time"):
        raise UsageError(f"unknown command {cmd}")
    name, ty = get(rest, "function"), get(rest, "type")
    if name not in ENTRIES or ty != "f64":
        raise UsageError(f"not provided: {name} {ty}")
    order = num(rest, "order", int, None)
    need_order(name, order)
    x = read_input(get(rest, "input"))
    if cmd == "eval":
        do_eval(name, order, x, get(rest, "output"))
        return ""
    mode = get(rest, "mode")
    if mode == "latency":
        raise UsageError("latency is not applicable to the SciPy arm: a dependent chain needs one ufunc call per "
                         "element, which times Python's per-call dispatch (protocol §6 times SciPy as one ufunc call "
                         "over the array)")
    if mode != "throughput":
        raise UsageError(f"bad --mode {mode}")
    if "latency-mask-for-test" in rest:
        raise UsageError("--latency-mask-for-test: no latency mode")
    r = do_time(name, order, x, num(rest, "prime-ms", float, 500.0), num(rest, "reps", int, 15),
                num(rest, "min-rep-ms", float, 200.0))
    return json.dumps(r, separators=(",", ":")) + "\n"


def main() -> int:
    try:
        sys.stdout.write(run_command(sys.argv[1:]))
        sys.stdout.flush()
        return 0
    except Exception as err:  # noqa: BLE001 - the contract: exit 2 with "error: ..."
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
