"""Cross-check the version-2 Arb oracle against mpmath, an independent implementation.

mpmath is not an oracle (docs/protocol.md §3: it returned a negative `expint(200, 400)` at 300 and
400 bits); its hypergeometric functions are an implementation independent of Arb's, with their own
series, transformations and precision control. Agreement of the two on every resolved point is
evidence that neither is wrong there; every disagreement is listed for investigation and is not
averaged away.

For each finite resolved oracle record (`cls` finite and the flag of the file's type set):

* mpmath evaluates the function on the exact binary inputs (both words for Df64) at 256, 512, ...,
  8192 bits (`mp.prec`) until two consecutive precisions agree to `2^-130` relative; a point where
  they never do is `unsettled` (mpmath, not the oracle, is then in doubt) and is not compared.
* The oracle's value is its 159-bit midpoint `2^s (u0 + u1 + u2)`. For f64 the two agree when
  mpmath's value rounds to the oracle's `rn` and the two differ by at most `2^-10 ulp`; for Df64
  when they differ by at most `2^-120` relative (the oracle's radius is at most `2^-140`).
* Records outside the stored range of the midpoint (binade outside [-1200, 1100]) agree when the
  signs match and mpmath's value is outside that range on the same side.

Writes `crosscheck.json` and `summary.md` under `--run`.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import mpmath  # noqa: E402
import numpy as np  # noqa: E402

from benchlib import arbref, fp, meta  # noqa: E402
from benchlib.functions import CLS_FINITE  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "hypergeometric-v2"
PRECISIONS = (256, 512, 1024, 2048, 4096, 8192)
SETTLE_BITS = 130
F64_ULPS = 2.0**-10
DD_REL = 2.0**-120
RANGE = (-1200, 1100)


class _Timeout(Exception):
    pass


def _alarm(_signum, _frame):
    raise _Timeout()


def _mp_eval(name: str, args: list) -> mpmath.mpf:
    if name == "hyp2f1":
        return mpmath.hyp2f1(*args)
    if name == "hyp1f1":
        return mpmath.hyp1f1(*args)
    if name == "hyperu":
        return mpmath.hyperu(*args)
    raise ValueError(name)


def _mp_value(name: str, dyadics: list[tuple[int, int]]):
    """mpmath's settled value as `(mpf, prec)`, or `(None, reason)`."""
    prev = None
    for prec in PRECISIONS:
        mpmath.mp.prec = prec
        args = [mpmath.ldexp(mpmath.mpf(m), e) for m, e in dyadics]
        try:
            y = _mp_eval(name, args)
        except (ArithmeticError, ValueError, mpmath.libmp.NoConvergence) as err:
            prev = None
            last = f"{type(err).__name__}: {err}"[:200]
            continue
        if isinstance(y, mpmath.mpc):
            if y.imag != 0:
                return None, f"complex value at {prec} bits"
            y = y.real
        if not mpmath.isfinite(y):
            prev = None
            last = f"non-finite at {prec} bits"
            continue
        if prev is not None:
            if y == prev or (y != 0 and abs((y - prev) / y) <= mpmath.mpf(2) ** -SETTLE_BITS):
                return +y, prec
        prev = y
        last = "not settled at 8192 bits"
    return None, last


def _dyadic(y: mpmath.mpf) -> tuple[int, int]:
    sign, man, exp, _bc = y._mpf_
    m = int(man)
    return (-m if sign else m), int(exp)


def _check(name: str, typ: str, words: np.ndarray, arity: int, rec) -> dict:
    """One point: {'status': 'agree' | 'disagree' | 'unsettled', ...}."""
    pairs = [(float(words[j]), 0.0) if typ == "f64" else (float(words[2 * j]), float(words[2 * j + 1])) for j in range(arity)]
    dyadics = [arbref.exact_input(hi, lo) for hi, lo in pairs]
    y, info = _mp_value(name, dyadics)
    if y is None:
        return {"status": "unsettled", "reason": info}
    out = {"mp_prec": info, "oracle_prec": int(rec["prec"])}
    s = int(rec["s"])
    stored = math.isfinite(float(rec["u0"])) and rec["u0"] != 0.0
    if y == 0:
        out.update(status="disagree", detail="mpmath value is zero")
        return out
    ym, ye = _dyadic(y)
    yb = fp.binade(ym, ye)
    if not stored:
        rv = rec["rn"] if typ == "f64" else rec["dd_hi"]
        same_side = (yb > RANGE[1] and abs(rv) == math.inf) or (yb < RANGE[0] and rv == 0.0)
        agree = same_side and math.copysign(1.0, rv) == (1.0 if ym > 0 else -1.0)
        out.update(status="agree" if agree else "disagree", detail=f"outside the stored range: mpmath binade {yb}, oracle {rv!r}")
        return out
    mpmath.mp.prec = 400
    yo = mpmath.ldexp(mpmath.mpf(rec["u0"]) + mpmath.mpf(rec["u1"]) + mpmath.mpf(rec["u2"]), s)
    rel = abs((y - yo) / yo)
    out["rel"] = float(rel)
    if typ == "f64":
        rn = fp.round_dyadic(ym, ye)
        ulp = mpmath.ldexp(1, int(rec["ulp_e"])) if math.isfinite(rec["rn"]) and rec["rn"] != 0.0 else None
        ulps = float(abs(y - yo) / ulp) if ulp is not None else math.nan
        out["ulps"] = ulps
        same = fp.bits(rn) == fp.bits(float(rec["rn"]))
        agree = same and (ulp is None or ulps <= F64_ULPS)
        if not agree:
            out["detail"] = f"mpmath rounds to {rn!r}, oracle {float(rec['rn'])!r}"
    else:
        agree = rel <= DD_REL
    out["status"] = "agree" if agree else "disagree"
    if not agree:
        out["mpmath"] = mpmath.nstr(y, 40)
        out["oracle"] = mpmath.nstr(yo, 40)
    return out


def _work(task):
    name, typ, arity, inp, orc, start, stop, timeout = task
    words = np.fromfile(inp, "<f8")
    k = arity if typ == "f64" else 2 * arity
    rows = words.reshape(-1, k)
    recs = np.load(orc)
    flag = arbref.FLAG_F64 if typ == "f64" else arbref.FLAG_DD
    signal.signal(signal.SIGALRM, _alarm)
    results = []
    for i in range(start, stop):
        rec = recs[i]
        if rec["cls"] != CLS_FINITE:
            results.append((i, {"status": "class"}))
            continue
        if not rec["flags"] & flag:
            results.append((i, {"status": "unresolved"}))
            continue
        t0 = time.perf_counter()
        signal.alarm(int(timeout))
        try:
            r = _check(name, typ, rows[i], arity, rec)
        except _Timeout:
            r = {"status": "unsettled", "reason": f"timeout {timeout} s"}
        finally:
            signal.alarm(0)
        r["t"] = time.perf_counter() - t0
        results.append((i, r))
    return task[:2] + (inp,), results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--run", type=Path, required=True, help="output directory")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--chunk", type=int, default=128)
    ap.add_argument("--point-timeout", type=float, default=60.0)
    ap.add_argument("--allow-dirty", action="store_true", help="testing only; the record is marked smoke")
    ap.add_argument("--only", default="", help="testing only (marks the record smoke): files whose path contains this text, first --chunk rows")
    args = ap.parse_args()
    if args.workers < 1 or args.workers > 6:
        raise SystemExit("workers must be between 1 and the campaign cap of 6")
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing to cross-check on a checkout with tracked changes")
    inputs_path = args.data / "instances-manifest.json"
    oracle_path = args.data / "oracle-manifest.json"
    inputs = json.loads(inputs_path.read_text())
    oracle = json.loads(oracle_path.read_text())
    if oracle["inputs_manifest_sha256"] != meta.sha256_file(inputs_path):
        raise SystemExit("the oracle manifest was not computed from these inputs")
    # The oracle records a path relative to the repository, or absolute outside it: compare resolved.
    out_sha = {str((ROOT / f["path"]).resolve()): f["output_sha256"] for f in oracle["files"]}
    tasks = []
    files = []
    for entry in inputs["files"]:
        inp = args.data / "instances" / entry["path"]
        if meta.sha256_file(inp) != entry["sha256"]:
            raise SystemExit(f"{inp}: SHA-256 does not match the inputs manifest")
        orc = args.data / "oracle" / entry["set"] / f"{entry['function']}.{entry['region']}.{entry['type']}.npy"
        full = orc.resolve()
        rel = str(full.relative_to(ROOT)) if full.is_relative_to(ROOT) else str(full)
        if meta.sha256_file(orc) != out_sha[str(full)]:
            raise SystemExit(f"{orc}: SHA-256 does not match the oracle manifest")
        n = len(np.load(orc))
        if args.only:
            if args.only not in entry["path"]:
                continue
            n = min(n, args.chunk)
        files.append((entry, str(inp), rel, n))
        for s in range(0, n, args.chunk):
            tasks.append((entry["function"], entry["type"], entry["arity"], str(inp), str(orc), s, min(n, s + args.chunk), args.point_timeout))
    t0 = time.perf_counter()
    per_file: dict[str, list] = {}
    with mp.get_context("fork").Pool(args.workers) as pool:
        for (name, typ, inp), results in pool.imap_unordered(_work, tasks):
            per_file.setdefault(inp, []).extend(results)
    report_files = []
    totals: dict[str, int] = {}
    for entry, inp, rel, n in files:
        res = sorted(per_file[inp])
        counts: dict[str, int] = {}
        listed = []
        worst_f64 = 0.0
        worst_rel = 0.0
        for i, r in res:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
            if r["status"] in ("disagree", "unsettled"):
                listed.append({"index": i, **{k: v for k, v in r.items() if k != "status"}, "status": r["status"]})
            if r["status"] == "agree":
                if math.isfinite(r.get("ulps", math.nan)):
                    worst_f64 = max(worst_f64, r["ulps"])
                if "rel" in r and entry["type"] == "df64":
                    worst_rel = max(worst_rel, r["rel"])
        for k, v in counts.items():
            totals[k] = totals.get(k, 0) + v
        report_files.append({
            "set": entry["set"], "function": entry["function"], "region": entry["region"], "type": entry["type"],
            "oracle": rel, "points": n, "counts": counts,
            "worst_agreeing": {"f64_ulps": worst_f64} if entry["type"] == "f64" else {"df64_rel": worst_rel},
            "listed": listed,
        })
    output = {
        "protocol_version": 2,
        "kind": "protocol" if not (args.allow_dirty or args.only) else "smoke",
        "campaign": state,
        "inputs_manifest_sha256": meta.sha256_file(inputs_path),
        "oracle_manifest_sha256": meta.sha256_file(oracle_path),
        "oracle_campaign": oracle["campaign"]["commit"],
        "mpmath": mpmath.__version__,
        "mpmath_backend": mpmath.libmp.BACKEND,
        "precision_schedule": list(PRECISIONS),
        "criteria": {"settle_rel": f"2^-{SETTLE_BITS}", "f64_ulps": F64_ULPS, "df64_rel": DD_REL, "stored_binade_range": list(RANGE)},
        "point_timeout_seconds": args.point_timeout,
        "wall_s": round(time.perf_counter() - t0, 1),
        "totals": totals,
        "files": report_files,
    }
    args.run.mkdir(parents=True, exist_ok=True)
    (args.run / "crosscheck.json").write_text(json.dumps(output, indent=1) + "\n")
    lines = [
        "# Arb oracle cross-checked against mpmath",
        "",
        f"Oracle of campaign `{output['oracle_campaign'][:7]}`; cross-check at `{state['commit'][:7]}`; mpmath {output['mpmath']} ({output['mpmath_backend']}).",
        "",
        "| set | function | region | type | compared | agree | disagree | mpmath unsettled | oracle unresolved | worst agreeing |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for f in report_files:
        c = f["counts"]
        comp = c.get("agree", 0) + c.get("disagree", 0)
        w = f["worst_agreeing"]
        ws = f"{w['f64_ulps']:.2e} ulp" if "f64_ulps" in w else f"{w['df64_rel']:.2e} rel"
        lines.append(f"| {f['set']} | {f['function']} | {f['region']} | {f['type']} | {comp} | {c.get('agree', 0)} | {c.get('disagree', 0)} | {c.get('unsettled', 0)} | {c.get('unresolved', 0)} | {ws} |")
    lines += ["", f"Totals: {json.dumps(totals, sort_keys=True)}.", ""]
    (args.run / "summary.md").write_text("\n".join(lines))
    print(f"cross-check: {json.dumps(totals, sort_keys=True)}; wrote {args.run}")


if __name__ == "__main__":
    main()
