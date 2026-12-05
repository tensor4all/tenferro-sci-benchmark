"""Generate the version-2 Arb oracle records for the issue #15 tuple functions."""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
from flint import arb, ctx  # noqa: E402

from benchlib import arbref, fp, meta  # noqa: E402
from benchlib.functions import CLS_FINITE, CLS_NAN, CLS_NEG_INF, CLS_POS_INF, CLS_POS_ZERO, CLS_ZERO  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "hypergeometric-v2"
PRECISIONS = arbref.PRECISIONS
OUT_DTYPE = np.dtype(arbref.RECORD_DTYPE.descr + [("t_arb", "<f4")])


def _eval(name: str, values: list[arb]) -> arb:
    z = values[-1]
    p = values[:-1]
    if name == "hyp2f1":
        return z.hypgeom_2f1(*p)
    if name == "hyp1f1":
        return z.hypgeom_1f1(*p)
    if name == "hyperu":
        return z.hypgeom_u(*p)
    raise ValueError(f"unknown hypergeometric function {name}")


def _exact_values(words: np.ndarray, typ: str, arity: int) -> list[arb] | None:
    result = []
    for j in range(arity):
        hi = float(words[j]) if typ == "f64" else float(words[2 * j])
        lo = 0.0 if typ == "f64" else float(words[2 * j + 1])
        if not (math.isfinite(hi) and math.isfinite(lo)):
            return None
        if typ == "df64" and not fp.is_normalized(hi, lo):
            raise ValueError(f"non-normalized Df64 input argument {j}: {hi.hex()}, {lo.hex()}")
        m, e = arbref.exact_input(hi, lo)
        result.append(arbref._arb_exact(m, e))
    return result


def _class_record(cls: int) -> dict:
    return arbref._empty(cls, arbref.FLAG_F64 | arbref.FLAG_DD | arbref.FLAG_SPECIAL)


def _finite_special(value: float) -> dict:
    """Store a finite special value with the same resolved fields as an Arb result."""
    old = ctx.prec
    try:
        ctx.prec = 128
        y = arb(value)
        ends = arbref._ball_ends(y)
        if ends is None:
            raise ArithmeticError(f"expected finite special value, got {value!r}")
        rec = arbref._empty(CLS_FINITE, arbref.FLAG_SPECIAL | arbref.FLAG_F64 | arbref.FLAG_DD)
        arbref._fill(rec, ends, fp.round_dyadic(*ends[0]))
        return rec
    finally:
        ctx.prec = old


def evaluate(name: str, typ: str, row: np.ndarray, arity: int) -> tuple[dict, float, str | None]:
    start = time.perf_counter()
    words = row if typ == "f64" else row
    input_words = [
        (float(words[j]), 0.0) if typ == "f64" else (float(words[2 * j]), float(words[2 * j + 1]))
        for j in range(arity)
    ]
    if any(math.isnan(hi) or math.isnan(lo) for hi, lo in input_words):
        return _class_record(CLS_NAN), (time.perf_counter() - start) * 1e6, None
    parameter_words = input_words[:-1]
    x_hi, x_lo = input_words[-1]
    if any(not (math.isfinite(hi) and math.isfinite(lo)) for hi, lo in parameter_words):
        return _class_record(CLS_NAN), (time.perf_counter() - start) * 1e6, None
    if math.isinf(x_hi) or math.isinf(x_lo):
        x_negative = math.copysign(1.0, x_hi) < 0.0
        params = [hi + lo for hi, lo in parameter_words]
        if name == "hyp2f1":
            cls = CLS_ZERO if x_negative and params[0] > 0.0 and params[1] > 0.0 else CLS_NAN
        elif name == "hyp1f1":
            a, b = params
            if a == 0.0:
                return _finite_special(1.0), (time.perf_counter() - start) * 1e6, None
            elif a > 0.0 and (b > a if x_negative else b > 0.0):
                cls = CLS_POS_ZERO if x_negative else CLS_POS_INF
            else:
                cls = CLS_NAN
        else:
            cls = CLS_POS_ZERO if not x_negative and params[0] > 0.0 else CLS_NAN
        return _class_record(cls), (time.perf_counter() - start) * 1e6, None
    values = _exact_values(words, typ, arity)
    if values is None:
        return _class_record(CLS_NAN), (time.perf_counter() - start) * 1e6, None
    # U(a,b,0) is singular for this B-set baseline. The Arb implementation does not accept a
    # ball centred at zero for every parameter relation; record the real limiting class directly.
    if name == "hyperu" and values[-1].is_zero():
        a, b = values[0], values[1]
        if a.is_zero():
            return _finite_special(1.0), (time.perf_counter() - start) * 1e6, None
        if b >= 1:
            return _class_record(CLS_POS_INF), (time.perf_counter() - start) * 1e6, None
    want = arbref.FLAG_F64 if typ == "f64" else arbref.FLAG_DD
    rec = arbref._empty(CLS_FINITE, 0)
    old = ctx.prec
    failure = None
    try:
        for prec in PRECISIONS:
            ctx.prec = prec
            try:
                y = _eval(name, values)
            except (ArithmeticError, ValueError, ZeroDivisionError) as err:
                failure = f"{type(err).__name__}: {err}"
                continue
            rec["prec"] = prec
            if y.is_nan():
                return _class_record(CLS_NAN), (time.perf_counter() - start) * 1e6, None
            if not y.is_finite():
                v = float(y)
                cls = CLS_POS_INF if v > 0 else CLS_NEG_INF if v < 0 else CLS_NAN
                return _class_record(cls), (time.perf_counter() - start) * 1e6, None
            if y.is_exact() and y.is_zero():
                return arbref._empty(CLS_ZERO, arbref.FLAG_F64 | arbref.FLAG_DD), (time.perf_counter() - start) * 1e6, None
            ends = arbref._ball_ends(y)
            if ends is None:
                continue
            ok64, rn = arbref._f64_check(ends)
            okdd = arbref._dd_check(ends)
            rec["flags"] = (arbref.FLAG_F64 if ok64 else 0) | (arbref.FLAG_DD if okdd else 0)
            if ok64 or okdd:
                arbref._fill(rec, ends, rn if ok64 else fp.round_dyadic(*ends[0]))
            if rec["flags"] & want:
                break
    finally:
        ctx.prec = old
    return rec, (time.perf_counter() - start) * 1e6, failure


def work(task: tuple[str, str, int, str, str, str, str]) -> dict:
    name, typ, arity, input_path, output_path, set_name, region = task
    raw = np.fromfile(input_path, dtype="<f8")
    width = arity if typ == "f64" else 2 * arity
    if raw.size % width:
        raise ValueError(f"{input_path}: {raw.size} words is not divisible by arity width {width}")
    rows = raw.reshape((-1, width))
    out = np.zeros(rows.shape[0], dtype=OUT_DTYPE)
    failures: list[dict] = []
    for i, row in enumerate(rows):
        rec, elapsed, failure = evaluate(name, typ, row, arity)
        for key, value in rec.items():
            out[i][key] = value
        out[i]["t_arb"] = elapsed
        if failure is not None:
            failures.append({"index": i, "reason": failure})
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    np.save(output_path, out)
    try:
        recorded_path = str(Path(output_path).relative_to(ROOT))
    except ValueError:
        recorded_path = str(Path(output_path))
    return {
        "set": set_name, "function": name, "region": region, "type": typ, "count": int(len(out)),
        "unresolved": int(((out["cls"] == CLS_FINITE) & ((out["flags"] & (arbref.FLAG_F64 if typ == "f64" else arbref.FLAG_DD)) == 0)).sum()),
        "precision_histogram": {str(int(k)): int(v) for k, v in zip(*np.unique(out["prec"][out["cls"] == CLS_FINITE], return_counts=True))},
        "time_s": round(float(out["t_arb"].sum()) / 1e6, 3),
        "output_sha256": meta.sha256_file(Path(output_path)),
        "failures": failures,
        "path": recorded_path,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--allow-dirty", action="store_true", help="testing only; the manifest is marked smoke")
    args = ap.parse_args()
    if args.workers < 1 or args.workers > 6:
        raise SystemExit("workers must be between 1 and the campaign cap of 6")
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing to compute an oracle on a checkout with tracked changes")
    inputs_manifest_path = args.data / "instances-manifest.json"
    inputs = json.loads(inputs_manifest_path.read_text())
    if inputs["protocol_version"] != 2:
        raise SystemExit("expected hypergeometric protocol version 2 inputs")
    tasks = []
    for entry in inputs["files"]:
        inp = args.data / "instances" / entry["path"]
        if meta.sha256_file(inp) != entry["sha256"]:
            raise SystemExit(f"{inp}: SHA-256 does not match the inputs manifest")
        out = args.data / "oracle" / entry["set"] / f"{entry['function']}.{entry['region']}.{entry['type']}.npy"
        tasks.append((entry["function"], entry["type"], entry["arity"], str(inp), str(out), entry["set"], entry["region"]))
    if args.workers == 1:
        results = [work(t) for t in tasks]
    else:
        with mp.get_context("spawn").Pool(args.workers) as pool:
            results = pool.map(work, tasks)
    output = {
        "protocol_version": 2,
        "kind": "protocol" if inputs["kind"] == "protocol" and not args.allow_dirty else "smoke",
        "campaign": state,
        "inputs_manifest_sha256": meta.sha256_file(inputs_manifest_path),
        "python_flint": meta.versions()["python_flint"],
        "flint": meta.versions()["flint"],
        "precision_schedule": list(PRECISIONS),
        "files": results,
        "unresolved": sum(r["unresolved"] for r in results),
        "failures": sum(len(r["failures"]) for r in results),
    }
    report_path = args.data / "oracle-manifest.json"
    report_path.write_text(json.dumps(output, indent=1) + "\n")
    print(f"wrote {len(results)} oracle files ({output['unresolved']} unresolved) to {args.data / 'oracle'}")
    if output["failures"]:
        print(f"oracle evaluation exceptions: {output['failures']} points; see {report_path}")


if __name__ == "__main__":
    main()
