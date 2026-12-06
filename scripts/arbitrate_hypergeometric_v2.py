"""Arbitrate the disagreements of `crosscheck_hypergeometric_v2.py` with a third reference.

The defining series is summed term by term in plain mpmath arithmetic (no mpmath or Arb
hypergeometric code) at 3000 and 6000 bits, which must agree to `2^-2000`: `2F1` by its Gauss
series (`|x| < 1`), `M` by Kummer's series, `U` by DLMF 13.2.42 from two Kummer series and gamma
quotients (non-integer `b`). The sum runs past `n0 = 2 (sum of |parameters| + |x|) + 50`, beyond
which no term ratio changes sign or grows again, and stops where the ratio is at most 0.95 and the
term is below `2^-(prec+20) (1 - ratio) |sum|`, a bound of the geometric tail. It needs working
precision far beyond the result's, so it serves only the listed points.

Reads `<run>/crosscheck.json` and writes `<run>/arbitration.json`: for each disagreement, which
side the series agrees with (Arb to 2^-60 for f64 points and 2^-120 for Df64, mpmath to 2^-100).
A disagreement outside the series' reach (`2F1` with `|x| >= 1`, `U` with an integer `b`) is listed
as `no-series`, to be settled otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import mpmath
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import arbref, fp, meta  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "hypergeometric-v2"
PRECS = (3000, 6000)


def series(num: list, den: list, x, prec: int):
    """`sum_n prod (num_i)_n / prod (den_j)_n x^n / n!` at `prec` bits."""
    mpmath.mp.prec = prec
    n0 = int(2 * (sum(abs(v) for v in num) + sum(abs(v) for v in den) + abs(x))) + 50
    t = mpmath.mpf(1)
    s = mpmath.mpf(1)
    n = 0
    tiny = mpmath.mpf(2) ** (-prec - 20)
    while True:
        r = x / (n + 1)
        for v in num:
            r *= v + n
        for v in den:
            r /= v + n
        t *= r
        s += t
        n += 1
        if t == 0:
            return s
        if n > n0 and abs(r) <= 0.95 and abs(t) <= tiny * abs(s) * (1 - abs(r)):
            return s
        if n > 2_000_000:
            raise RuntimeError("no convergence")


def value(fn: str, args: list, prec: int):
    mpmath.mp.prec = prec
    if fn == "hyp2f1":
        a, b, c, x = args
        if not abs(x) < 1:
            raise ValueError("the Gauss series needs |x| < 1")
        return series([a, b], [c], x, prec)
    if fn == "hyp1f1":
        a, b, x = args
        return series([a], [b], x, prec)
    a, b, x = args
    if b == mpmath.floor(b):
        raise ValueError("13.2.42 needs a non-integer b")
    m1 = series([a], [b], x, prec)
    m2 = series([a - b + 1], [2 - b], x, prec)
    mpmath.mp.prec = prec
    return (mpmath.gamma(1 - b) / mpmath.gamma(a - b + 1) * m1
            + mpmath.gamma(b - 1) / mpmath.gamma(a) * x ** (1 - b) * m2)


def arbitrate(data: Path, f: dict, item: dict) -> dict:
    k = 4 if f["function"] == "hyp2f1" else 3
    typ = f["type"]
    stem = f"{f['set']}/{f['function']}.{f['region']}.{typ}"
    w = np.fromfile(data / "instances" / f"{stem}.bin", "<f8").reshape(-1, k * (1 if typ == "f64" else 2))[item["index"]]
    pairs = [(float(w[j]), 0.0) if typ == "f64" else (float(w[2 * j]), float(w[2 * j + 1])) for j in range(k)]
    dy = [arbref.exact_input(h, lo) for h, lo in pairs]
    vals = []
    for prec in PRECS:
        mpmath.mp.prec = prec
        try:
            vals.append(value(f["function"], [mpmath.ldexp(mpmath.mpf(m), e) for m, e in dy], prec))
        except ValueError as exc:
            return {"function": f["function"], "region": f["region"], "type": typ, "set": f["set"],
                    "index": item["index"], "settled": False, "agrees_with": "no-series", "reason": str(exc)}
    mpmath.mp.prec = PRECS[-1]
    y = vals[1]
    settled = bool(vals[1] == vals[0] or abs((vals[1] - vals[0]) / vals[1]) < mpmath.mpf(2) ** -2000)
    rec = np.load(data / "oracle" / f"{stem}.npy")[item["index"]]
    if np.isfinite(rec["u0"]) and rec["u0"] != 0:
        yo = mpmath.ldexp(mpmath.mpf(rec["u0"]) + mpmath.mpf(rec["u1"]) + mpmath.mpf(rec["u2"]), int(rec["s"]))
        rel_arb = float(abs((y - yo) / y))
    else:
        rv = float(rec["rn"] if typ == "f64" else rec["dd_hi"])
        sign, man, exp, _ = y._mpf_
        ym = -int(man) if sign else int(man)
        yb = fp.binade(ym, int(exp))
        same = (yb > 1100 and abs(rv) == float("inf") and (rv > 0) == (ym > 0)) or (yb < -1200 and rv == 0.0)
        rel_arb = 0.0 if same else 1.0
    mpmath.mp.prec = 600
    rel_mp = float(abs((y - mpmath.mpf(item["mpmath"])) / y)) if "mpmath" in item else float("nan")
    if not settled:
        side = "unsettled"
    elif rel_arb < (2.0**-120 if typ == "df64" else 2.0**-60):
        side = "arb"
    elif rel_mp == rel_mp and rel_mp < 2.0**-100:
        side = "mpmath"
    else:
        side = "neither"
    return {"function": f["function"], "region": f["region"], "type": typ, "set": f["set"], "index": item["index"],
            "settled": settled, "rel_to_arb": rel_arb, "rel_to_mpmath": rel_mp, "agrees_with": side}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--run", type=Path, required=True, help="the cross-check run directory")
    args = ap.parse_args()
    state = meta.git_state()
    if state["dirty"]:
        raise SystemExit("refusing to arbitrate on a checkout with tracked changes")
    check = json.loads((args.run / "crosscheck.json").read_text())
    points = []
    for f in check["files"]:
        for item in f["listed"]:
            if item["status"] == "disagree":
                points.append(arbitrate(args.data, f, item))
    verdict: dict[str, int] = {}
    for p in points:
        verdict[p["agrees_with"]] = verdict.get(p["agrees_with"], 0) + 1
    out = {
        "campaign": state,
        "crosscheck_sha256": meta.sha256_file(args.run / "crosscheck.json"),
        "mpmath": mpmath.__version__,
        "precisions": list(PRECS),
        "verdict": verdict,
        "points": points,
    }
    (args.run / "arbitration.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"arbitration of {len(points)} disagreements: {verdict}")


if __name__ == "__main__":
    main()
