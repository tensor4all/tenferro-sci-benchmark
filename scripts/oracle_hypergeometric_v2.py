"""Generate the version-2 Arb oracle records for the issue #15 tuple functions.

By default every input file is one task (the mid-size runs). With `--parallel-chunk-rows N` (the full
run) every file is split into N-row ranges that run in parallel; a range taking over
`--file-timeout` seconds is retried in `--chunk-size`-row pieces with `--point-timeout`, which are
halved until the slow point is isolated, as a whole file is in the default mode. Each point's record
depends only on its input, so the two modes give the same values (`t_arb` aside).
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import sys
import time
from multiprocessing.connection import Connection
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


def _nonpos_int(v: arb) -> bool:
    return v <= 0 and v.is_exact() and (v - v.floor()).is_zero()


def _domain_nan(name: str, values: list[arb]) -> bool:
    """Inputs where the real function is undefined or infinite by mathematics (not by precision)."""
    z = values[-1]
    if name == "hyp2f1":
        a, b, c = values[:3]
        if _nonpos_int(c) and not ((_nonpos_int(a) and a >= c) or (_nonpos_int(b) and b >= c)):
            return True
        return z > 1 and not (_nonpos_int(a) or _nonpos_int(b)) or z == 1
    if name == "hyp1f1":
        return _nonpos_int(values[1]) and not (_nonpos_int(values[0]) and values[0] >= values[1])
    return z < 0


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
            if y.is_nan() or not y.is_finite():
                # An Arb NaN or infinite ball is "not enough precision" unless the input is a
                # genuine pole or outside the real domain (_domain_nan): escalate, never classify.
                if _domain_nan(name, values):
                    if y.is_nan():
                        return _class_record(CLS_NAN), (time.perf_counter() - start) * 1e6, None
                    v = float(y)
                    cls = CLS_POS_INF if v > 0 else CLS_NEG_INF if v < 0 else CLS_NAN
                    return _class_record(cls), (time.perf_counter() - start) * 1e6, None
                failure = f"non-finite ball at {prec} bits"
                continue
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
                # Earlier precision attempts may have returned a non-finite ball. Once a later
                # attempt resolves the requested rounding, that transient failure is recovered.
                failure = None
                break
    finally:
        ctx.prec = old
    return rec, (time.perf_counter() - start) * 1e6, failure


def _evaluate_rows(name: str, typ: str, arity: int, rows: np.ndarray, start_index: int = 0) -> tuple[np.ndarray, list[dict]]:
    out = np.zeros(rows.shape[0], dtype=OUT_DTYPE)
    failures: list[dict] = []
    for offset, row in enumerate(rows):
        rec, elapsed, failure = evaluate(name, typ, row, arity)
        for key, value in rec.items():
            out[offset][key] = value
        out[offset]["t_arb"] = elapsed
        if failure is not None:
            failures.append({"index": start_index + offset, "reason": failure})
    return out, failures


def _record_output(task: tuple[str, str, int, str, str, str, str], out: np.ndarray,
                   failures: list[dict], evaluation_mode: str) -> dict:
    name, typ, arity, _input_path, output_path, set_name, region = task
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    np.save(output_path, out)
    try:
        recorded_path = str(Path(output_path).relative_to(ROOT))
    except ValueError:
        recorded_path = str(Path(output_path))
    flag = arbref.FLAG_F64 if typ == "f64" else arbref.FLAG_DD
    return {
        "set": set_name,
        "function": name,
        "region": region,
        "type": typ,
        "count": int(len(out)),
        "unresolved": int(((out["cls"] == CLS_FINITE) & ((out["flags"] & flag) == 0)).sum()),
        "precision_histogram": {str(int(k)): int(v) for k, v in zip(*np.unique(out["prec"][out["cls"] == CLS_FINITE], return_counts=True))},
        "time_s": round(float(out["t_arb"].sum()) / 1e6, 3),
        "output_sha256": meta.sha256_file(Path(output_path)),
        "failures": failures,
        "evaluation_mode": evaluation_mode,
        "path": recorded_path,
    }


def work(task: tuple[str, str, int, str, str, str, str]) -> dict:
    name, typ, arity, input_path, output_path, set_name, region = task
    raw = np.fromfile(input_path, dtype="<f8")
    width = arity if typ == "f64" else 2 * arity
    if raw.size % width:
        raise ValueError(f"{input_path}: {raw.size} words is not divisible by arity width {width}")
    rows = raw.reshape((-1, width))
    out, failures = _evaluate_rows(name, typ, arity, rows)
    return _record_output(task, out, failures, "whole-file")


def _work_child(task: tuple[str, str, int, str, str, str, str], conn: Connection) -> None:
    try:
        conn.send((True, work(task)))
    except BaseException as exc:
        conn.send((False, f"{type(exc).__name__}: {exc}"))
    finally:
        conn.close()


def _chunk_child(task: tuple[str, str, int, str, str, str, str], start: int, stop: int,
                 conn: Connection) -> None:
    name, typ, arity, input_path, _output_path, _set_name, _region = task
    try:
        raw = np.fromfile(input_path, dtype="<f8")
        width = arity if typ == "f64" else 2 * arity
        if raw.size % width:
            raise ValueError(f"{input_path}: invalid row width")
        rows = raw.reshape((-1, width))[start:stop]
        out, failures = _evaluate_rows(name, typ, arity, rows, start)
        conn.send((True, out, failures))
    except BaseException as exc:
        conn.send((False, f"{type(exc).__name__}: {exc}"))
    finally:
        conn.close()


def _mark_unresolved(out: np.ndarray, index: int, elapsed_s: float = 0.0) -> None:
    rec = arbref._empty(CLS_FINITE, 0)
    for key, value in rec.items():
        out[index][key] = value
    out[index]["t_arb"] = elapsed_s * 1e6


def _isolated_work(task: tuple[str, str, int, str, str, str, str], point_timeout_s: float,
                   chunk_size: int) -> dict:
    name, typ, arity, input_path, _output_path, _set_name, _region = task
    raw = np.fromfile(input_path, dtype="<f8")
    width = arity if typ == "f64" else 2 * arity
    if raw.size % width:
        raise ValueError(f"{input_path}: invalid row width")
    rows = raw.reshape((-1, width))
    out = np.zeros(rows.shape[0], dtype=OUT_DTYPE)
    failures: list[dict] = []
    context = mp.get_context("spawn")

    def evaluate_range(start: int, stop: int) -> None:
        recv_conn, send_conn = context.Pipe(duplex=False)
        proc = context.Process(target=_chunk_child, args=(task, start, stop, send_conn))
        proc.start()
        send_conn.close()
        proc.join(point_timeout_s)
        if proc.is_alive():
            proc.terminate()
            proc.join()
            recv_conn.close()
            if stop - start == 1:
                _mark_unresolved(out, start, point_timeout_s)
                failures.append({"index": start, "reason": f"oracle point timed out after {point_timeout_s:g}s"})
                return
            middle = start + (stop - start) // 2
            evaluate_range(start, middle)
            evaluate_range(middle, stop)
            return
        if recv_conn.poll(0.1):
            message = recv_conn.recv()
        else:
            message = (False, f"oracle worker exited with code {proc.exitcode} without a result")
        recv_conn.close()
        if message[0]:
            out[start:stop] = message[1]
            failures.extend(message[2])
            return
        if stop - start == 1:
            _mark_unresolved(out, start)
            failures.append({"index": start, "reason": message[1]})
            return
        middle = start + (stop - start) // 2
        evaluate_range(start, middle)
        evaluate_range(middle, stop)

    started = time.monotonic()
    for start in range(0, len(rows), chunk_size):
        evaluate_range(start, min(start + chunk_size, len(rows)))
    result = _record_output(task, out, sorted(failures, key=lambda x: x["index"]), "recursive-chunks")
    result["isolation_wall_s"] = round(time.monotonic() - started, 3)
    return result


def _parallel_work(tasks: list[tuple[str, str, int, str, str, str, str]], workers: int,
                   file_timeout_s: float, point_timeout_s: float, chunk_size: int) -> list[dict]:
    context = mp.get_context("spawn")
    results: list[dict | None] = [None] * len(tasks)
    pending = iter(range(len(tasks)))
    active: dict[int, tuple[mp.Process, Connection, float]] = {}
    completed = 0

    def start_next() -> bool:
        try:
            index = next(pending)
        except StopIteration:
            return False
        recv_conn, send_conn = context.Pipe(duplex=False)
        proc = context.Process(target=_work_child, args=(tasks[index], send_conn))
        proc.start()
        send_conn.close()
        active[index] = (proc, recv_conn, time.monotonic())
        return True

    while len(active) < min(workers, len(tasks)) and start_next():
        pass
    try:
        while active:
            progressed = False
            for index, (proc, recv_conn, started) in list(active.items()):
                if recv_conn.poll():
                    ok, value = recv_conn.recv()
                    proc.join()
                    recv_conn.close()
                    del active[index]
                    if not ok:
                        raise RuntimeError(f"oracle worker failed for {tasks[index][0]}/{tasks[index][1]}: {value}")
                    results[index] = value
                    completed += 1
                    print(f"oracle files: {completed}/{len(tasks)}", flush=True)
                    start_next()
                    progressed = True
                    continue
                if not proc.is_alive():
                    proc.join()
                    recv_conn.close()
                    del active[index]
                    raise RuntimeError(f"oracle worker exited with code {proc.exitcode} for task {tasks[index][:3]}")
                if time.monotonic() - started > file_timeout_s:
                    proc.terminate()
                    proc.join()
                    recv_conn.close()
                    del active[index]
                    print(f"oracle file exceeded {file_timeout_s:g}s; isolating {tasks[index][0]}/{tasks[index][5]}/{tasks[index][1]}", flush=True)
                    results[index] = _isolated_work(tasks[index], point_timeout_s, chunk_size)
                    completed += 1
                    print(f"oracle files: {completed}/{len(tasks)} (recursive isolation)", flush=True)
                    start_next()
                    progressed = True
            if not progressed:
                time.sleep(0.05)
    except BaseException:
        for proc, recv_conn, _started in active.values():
            if proc.is_alive():
                proc.terminate()
            proc.join()
            recv_conn.close()
        raise
    if any(result is None for result in results):
        raise RuntimeError("oracle worker set completed with missing results")
    return [result for result in results if result is not None]


def _parallel_chunks(tasks: list[tuple[str, str, int, str, str, str, str]], workers: int, chunk_rows: int,
                     chunk_timeout_s: float, point_timeout_s: float, piece_rows: int) -> list[dict]:
    """Every file split into `chunk_rows`-row ranges, all ranges of all files run in parallel."""
    context = mp.get_context("spawn")
    outs: list[np.ndarray] = []
    fails: list[list[dict]] = []
    remaining: list[int] = []
    queue: list[tuple[int, int, int, float, str]] = []  # (file, start, stop, timeout, stage)
    for f, task in enumerate(tasks):
        name, typ, arity, input_path = task[0], task[1], task[2], task[3]
        width = arity if typ == "f64" else 2 * arity
        words = np.fromfile(input_path, dtype="<f8").size
        if words % width:
            raise ValueError(f"{input_path}: invalid row width")
        n = words // width
        outs.append(np.zeros(n, dtype=OUT_DTYPE))
        fails.append([])
        remaining.append(n)
        for start in range(0, n, chunk_rows):
            queue.append((f, start, min(start + chunk_rows, n), chunk_timeout_s, "chunk"))
    queue.reverse()  # pop() from the end: files in order
    results: list[dict | None] = [None] * len(tasks)
    active: dict[int, tuple[tuple[int, int, int, float, str], mp.Process, Connection, float]] = {}
    next_id = 0
    done_files = 0
    started_all = time.monotonic()

    def finish_rows(f: int, rows: int) -> None:
        nonlocal done_files
        remaining[f] -= rows
        if remaining[f] == 0:
            results[f] = _record_output(tasks[f], outs[f], sorted(fails[f], key=lambda x: x["index"]),
                                        "parallel-chunks")
            done_files += 1
            print(f"oracle files: {done_files}/{len(tasks)} ({time.monotonic() - started_all:.0f}s)", flush=True)

    def split(item: tuple[int, int, int, float, str], reason: str, elapsed: float) -> None:
        f, start, stop, _timeout, stage = item
        if stop - start == 1:
            _mark_unresolved(outs[f], start, elapsed)
            fails[f].append({"index": start, "reason": reason})
            finish_rows(f, 1)
            return
        if stage == "chunk":
            pieces = [(f, s, min(s + piece_rows, stop), point_timeout_s, "piece") for s in range(start, stop, piece_rows)]
        else:
            middle = start + (stop - start) // 2
            pieces = [(f, start, middle, point_timeout_s, "piece"), (f, middle, stop, point_timeout_s, "piece")]
        queue.extend(reversed(pieces))

    def start_next() -> bool:
        nonlocal next_id
        if not queue:
            return False
        item = queue.pop()
        f, start, stop, _timeout, _stage = item
        recv_conn, send_conn = context.Pipe(duplex=False)
        proc = context.Process(target=_chunk_child, args=(tasks[f], start, stop, send_conn))
        proc.start()
        send_conn.close()
        active[next_id] = (item, proc, recv_conn, time.monotonic())
        next_id += 1
        return True

    try:
        while queue or active:
            while len(active) < workers and start_next():
                pass
            progressed = False
            for key, (item, proc, recv_conn, started) in list(active.items()):
                f, start, stop, timeout, _stage = item
                if recv_conn.poll():
                    try:
                        message = recv_conn.recv()
                    except EOFError:
                        message = (False, f"oracle worker exited with code {proc.exitcode} without a result")
                    proc.join()
                    recv_conn.close()
                    del active[key]
                    progressed = True
                    if message[0]:
                        outs[f][start:stop] = message[1]
                        fails[f].extend(message[2])
                        finish_rows(f, stop - start)
                    else:
                        split(item, message[1], 0.0)
                    continue
                if not proc.is_alive():
                    proc.join()
                    recv_conn.close()
                    del active[key]
                    progressed = True
                    split(item, f"oracle worker exited with code {proc.exitcode} without a result", 0.0)
                    continue
                if time.monotonic() - started > timeout:
                    proc.terminate()
                    proc.join()
                    recv_conn.close()
                    del active[key]
                    progressed = True
                    if stop - start > 1:
                        print(f"oracle range {tasks[f][0]}/{tasks[f][5]}/{tasks[f][6]}/{tasks[f][1]} [{start}, {stop}) "
                              f"exceeded {timeout:g}s; isolating", flush=True)
                    split(item, f"oracle point timed out after {timeout:g}s", timeout)
            if not progressed:
                time.sleep(0.05)
    except BaseException:
        for _item, proc, recv_conn, _started in active.values():
            if proc.is_alive():
                proc.terminate()
            proc.join()
            recv_conn.close()
        raise
    if any(result is None for result in results):
        raise RuntimeError("oracle chunk set completed with missing results")
    return [result for result in results if result is not None]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--file-timeout", type=float, default=60.0, help="maximum seconds for a whole input file before chunk isolation")
    ap.add_argument("--point-timeout", type=float, default=30.0, help="maximum seconds for an isolated chunk; single slow points are unresolved")
    ap.add_argument("--chunk-size", type=int, default=128, help="initial row count for recursive timeout isolation")
    ap.add_argument("--parallel-chunk-rows", type=int, default=0,
                    help="split every file into ranges of this many rows run in parallel (0: one task per file); "
                         "--file-timeout then applies to each range")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only; the manifest is marked smoke")
    args = ap.parse_args()
    if args.workers < 1 or args.workers > 6:
        raise SystemExit("workers must be between 1 and the campaign cap of 6")
    if args.file_timeout <= 0 or args.point_timeout <= 0 or args.chunk_size <= 0 or args.parallel_chunk_rows < 0:
        raise SystemExit("timeouts and chunk size must be positive")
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
    t0 = time.monotonic()
    if args.parallel_chunk_rows:
        results = _parallel_chunks(tasks, args.workers, args.parallel_chunk_rows, args.file_timeout,
                                   args.point_timeout, args.chunk_size)
    else:
        results = _parallel_work(tasks, args.workers, args.file_timeout, args.point_timeout, args.chunk_size)
    wall_s = time.monotonic() - t0
    output = {
        "protocol_version": 2,
        "kind": "protocol" if inputs["kind"] == "protocol" and not args.allow_dirty else "smoke",
        "campaign": state,
        "inputs_manifest_sha256": meta.sha256_file(inputs_manifest_path),
        "python_flint": meta.versions()["python_flint"],
        "flint": meta.versions()["flint"],
        "precision_schedule": list(PRECISIONS),
        "timeout_policy": {"file_seconds": args.file_timeout, "point_seconds": args.point_timeout,
                           "initial_chunk_rows": args.chunk_size, "slow_point_classification": "finite unresolved",
                           "parallel_chunk_rows": args.parallel_chunk_rows or None},
        "wall_s": round(wall_s, 1),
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
