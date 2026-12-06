"""Generate the fixed v2 R and B inputs declared in docs/protocol-hypergeometric-v2.md.

`--profile midsize` (the default) writes the mid-size sets to `data/hypergeometric-v2`; `--profile
full` writes the full run's to `data/hypergeometric-v2-full`. The full R draws its points from
streams of its own (keys prefixed `full/`), so it shares no random point with the mid-size R on
which the fixes of tenferro-sci-rs#15 were made. B is the same in both profiles.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import fp, meta  # noqa: E402
from benchlib.functions import HYPERGEOMETRIC_FUNCS  # noqa: E402

SEED = 20261205
POINTS_PER_REGION = 4096
# profile: (R rows per region, prefix of the R streams' keys, data directory)
PROFILES = {
    "midsize": (POINTS_PER_REGION, "", ROOT / "data" / "hypergeometric-v2"),
    "full": (1 << 18, "full/", ROOT / "data" / "hypergeometric-v2-full"),
}
DEFAULT_OUT = PROFILES["midsize"][2] / "instances"


def rng_for(key: str) -> np.random.Generator:
    words = hashlib.sha256(key.encode()).digest()
    seed = [int.from_bytes(words[i : i + 4], "little") for i in range(0, 16, 4)]
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([SEED, *seed])))


def signed_log(rng: np.random.Generator, n: int, low: float = 1e-3, high: float = 1e3) -> np.ndarray:
    magnitude = np.exp(rng.uniform(math.log(low), math.log(high), size=n))
    sign = np.where(rng.integers(0, 2, size=n) == 0, -1.0, 1.0)
    return magnitude * sign


def random_rows(name: str, region: str, n: int, prefix: str = "") -> np.ndarray:
    rng = rng_for(f"{prefix}R/{name}/{region}")
    fn = HYPERGEOMETRIC_FUNCS[name]
    rows = np.empty((n, fn.arity), dtype=np.float64)
    for j in range(fn.arity - 1):
        values = signed_log(rng, n)
        # The denominator parameters must not land on a pole by finite-grid accident.
        denominator = (name == "hyp2f1" and j == 2) or (name == "hyp1f1" and j == 1)
        if denominator:
            while True:
                poles = (values <= 0.0) & (values == np.floor(values))
                if not poles.any():
                    break
                values[poles] = signed_log(rng, int(poles.sum()))
        rows[:, j] = values
    if name == "hyp2f1":
        if region == "abs-x-lt-0.5":
            x = rng.uniform(-0.5, 0.5, size=n)
        elif region == "0.5-x-0.9":
            x = rng.uniform(0.5, 0.9, size=n)
        elif region == "0.9-x-lt-1":
            gap = np.exp(rng.uniform(math.log(1e-15), math.log(0.1), size=n))
            x = 1.0 - gap
        elif region == "minus-1-x-minus-0.5":
            x = rng.uniform(-1.0, -0.5, size=n)
        else:
            x = -np.exp(rng.uniform(0.0, math.log(1e3), size=n))
        rows[:, 3] = x
    elif name == "hyp1f1":
        if region == "x-minus-large":
            x = -np.exp(rng.uniform(math.log(10.0), math.log(1e3), size=n))
        elif region == "x-minus-mid":
            x = -np.exp(rng.uniform(0.0, math.log(10.0), size=n))
        elif region == "x-near-zero":
            x = rng.uniform(-1.0, 1.0, size=n)
        elif region == "x-plus-mid":
            x = np.exp(rng.uniform(0.0, math.log(10.0), size=n))
        else:
            x = np.exp(rng.uniform(math.log(10.0), math.log(1e3), size=n))
        rows[:, 2] = x
    else:
        bounds = {
            "x-1e-6-1e-3": (1e-6, 1e-3),
            "x-1e-3-1e-1": (1e-3, 1e-1),
            "x-1e-1-10": (1e-1, 10.0),
            "x-10-40": (10.0, 40.0),
            "x-40-1e3": (40.0, 1e3),
        }
        lo, hi = bounds[region]
        rows[:, 2] = np.exp(rng.uniform(math.log(lo), math.log(hi), size=n))
    if not np.all(np.isfinite(rows)):
        raise AssertionError(f"non-finite R input in {name}/{region}")
    return rows


def _switch_values(name: str) -> dict[int, tuple[float, ...]]:
    """The numeric routing thresholds in the pinned `specials` implementation, by argument.

    Read from tenferro-sci-rs 3d9c7cb: `hyp2f1` f64 leaves xsf's kernel above `max(|a|, |b|, |c|) =
    20` (`LARGE_PARAMETER`), for `0.9 < x < 1` and for `a, b < -5` with `x < 0`; `generic` treats
    parameters up to 40 as small in the integer-`c-a-b` case and runs the contiguous relation for
    `a < -1`; `hyp1f1` integrates its equation from `x >= 10` and caps `|a|` at `2^22` for the
    recurrence. The thresholds of earlier pins are kept where they are still in the source.
    """
    if name == "hyp2f1":
        return {
            0: (-40.0, -20.0, -5.0, -1.0, 0.0, 20.0, 40.0),
            1: (-40.0, -20.0, -5.0, -1.0, 0.0, 20.0, 40.0),
            2: (-40.0, -20.0, -5.0, -1.0, 0.0, 20.0, 40.0),
            3: (-1.0, -0.5, -1e-3, 0.0, 1e-3, 0.5, 0.9, 0.92, 0.99, 1.0),
        }
    if name == "hyp1f1":
        return {
            0: (-1e150, -4194304.0, -5.0, -1e-8, 0.0, 1e-8, 4194304.0, 1e150),
            1: (-1e150, -5.0, -1e-8, 0.0, 1e-8, 1e150),
            2: (-1e150, -30.0, -20.0, -1e-3, 0.0, 1e-3, 10.0, 20.0, 30.0, 1e150),
        }
    return {
        0: (-1e150, -5.0, -1e-3, -1e-8, 0.0, 1e-8, 1e-3, 10.0, 50.0, 1e150),
        1: tuple(
            float(k) + delta
            for k in range(-5, 6)
            for delta in (-2e-2, -2e-4, 0.0, 2e-4, 2e-2)
        ),
        2: (-1.0, 0.0, 1e-3, 1.0, 40.0, 80.0, 160.0, 320.0, 640.0, 1280.0, 2560.0, 5120.0),
    }


def boundary_rows(name: str) -> tuple[np.ndarray, list[str]]:
    arity = HYPERGEOMETRIC_FUNCS[name].arity
    baseline = {"hyp2f1": [0.25, 0.75, 2.5, 0.5], "hyp1f1": [0.25, 2.5, 0.5], "hyperu": [0.25, 1.5, 1.0]}[name]
    rows: list[list[float]] = []
    tags: list[str] = []

    def add(values, tag: str) -> None:
        rows.append([float(v) for v in values])
        tags.append(tag)

    for arg, thresholds in _switch_values(name).items():
        for t in thresholds:
            for step, label in ((-1, "down"), (0, "at"), (1, "up")):
                v = list(baseline)
                v[arg] = fp.step_ulps(float(t), step)
                add(v, f"switch:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{t.hex()}:{label}")
    # Integer and near-integer relations that select terminating, pole and continuation formulas.
    epsilons = (0.0, 1e-17, 1e-12, 1e-8, 1e-4, 1e-3, 1e-2, 0.05, 0.1)
    if name == "hyp2f1":
        for integer in (-2.0, -1.0, 0.0, 1.0, 2.0):
            for delta in epsilons:
                for sign in (-1.0, 1.0):
                    a, b = 0.75, 1.25
                    c_center = a + b + integer
                    c = c_center + sign * delta
                    if delta and c == c_center:
                        c = math.nextafter(c_center, math.inf if sign > 0 else -math.inf)
                    v = [a, b, c, 0.95]
                    add(v, f"relation:c-a-b:{integer:g}:{sign * delta:g}:actual={(c-a-b-integer):.17g}")
                    b_center = a + integer
                    b = b_center + sign * delta
                    if delta and b == b_center:
                        b = math.nextafter(b_center, math.inf if sign > 0 else -math.inf)
                    v = [a, b, 2.5, -0.75]
                    add(v, f"relation:b-a:{integer:g}:{sign * delta:g}:actual={(b-a-integer):.17g}")
        for arg in (0, 1, 2):
            for integer in (-5.0, -2.0, -1.0, 0.0):
                v = list(baseline)
                v[arg] = integer
                add(v, f"integer:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{integer:g}")
    elif name == "hyp1f1":
        for arg in (0, 1):
            for integer in (-5.0, -2.0, -1.0, 0.0, 1.0, 2.0):
                for delta in epsilons:
                    for sign in (-1.0, 1.0):
                        v = list(baseline)
                        v[arg] = integer + sign * delta
                        add(v, f"integer-neighbour:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{integer:g}:{sign * delta:g}")
        # The f64 route changes when a < 0 (x >= 0) or b - a < 0 (x < 0).
        for delta in (0.0, 1e-17, 1e-12, 1e-8, 1e-4, 1e-3):
            for sign in (-1.0, 1.0):
                a = sign * delta
                if delta and a == 0.0:
                    a = math.nextafter(0.0, math.inf if sign > 0 else -math.inf)
                add([a, 2.5, 0.5], f"route:a-sign:{sign * delta:g}:actual={a:.17g}")
                b_center = 0.25
                b = b_center + sign * delta
                if delta and b == b_center:
                    b = math.nextafter(b_center, math.inf if sign > 0 else -math.inf)
                add([0.25, b, -0.5], f"route:b-minus-a-sign:{sign * delta:g}:actual={(b-b_center):.17g}")
    else:
        for arg in (0, 1):
            for integer in (-5.0, -2.0, -1.0, 0.0, 1.0, 2.0):
                for delta in epsilons:
                    for sign in (-1.0, 1.0):
                        v = list(baseline)
                        v[arg] = integer + sign * delta
                        add(v, f"integer-neighbour:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{integer:g}:{sign * delta:g}")
        # hyperu's kernel changes at |a| = 1e-8 and at b-distance <= 2e-2 from an integer.
        for center in range(-5, 6):
            for delta in (-2e-2, -2e-4, 0.0, 2e-4, 2e-2):
                b = center + delta
                add([0.25, b, 1.0], f"route:b-near-integer:{center}:{delta:+g}")

    # Branches selected by predicates over more than one argument need points on both
    # sides of the conjunction. One-variable threshold rows above keep the other
    # arguments at ordinary values and would otherwise miss these code paths.
    if name == "hyp2f1":
        # f64 routes to the adaptive kernel only when x is near 1 and c-a-b is
        # near an integer, or when both upper parameters are below -5 and x < 0.
        for x in (0.99, math.nextafter(0.99, math.inf), 0.995):
            for delta in (0.05, 0.05 - 1e-12, 0.05 + 1e-12, 1e-3, 1e-17):
                for sign in (-1.0, 1.0):
                    a, b = 0.25, 0.75
                    c = 1.0 + sign * delta
                    add([a, b, c, x], f"route:f64:c-a-b-near-integer:x={x.hex()}:delta={sign * delta:+.17g}:actual={(c-a-b):+.17g}")
        for arg in (0, 1):
            for side in (-1, 0, 1):
                v = [-6.5, -6.5, 40.5, -1.25]
                v[arg] = fp.step_ulps(-5.0, side)
                add(v, f"route:f64:negative-parameter:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{side:+d}")
            for integer in (-6.0, -5.0, -4.0):
                for side in (-1, 1):
                    v = [-6.5, -6.5, 40.5, -1.25]
                    v[arg] = math.nextafter(integer, math.inf if side > 0 else -math.inf)
                    add(v, f"route:f64:noninteger-near-negative-integer:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{integer:g}:{side:+d}")
        # A nonpositive c is a pole unless a or b terminates the series first.
        for c, terminating in ((-2.0, -1.0), (-2.0, -3.0)):
            add([terminating, 0.75, c, 0.5], f"pole-interaction:c={c:g}:a={terminating:g}")
            add([0.75, terminating, c, 0.5], f"pole-interaction:c={c:g}:b={terminating:g}")
        # The Df64 continuation on x < -1 is sensitive to b-a near integers.
        for integer in (-2.0, -1.0, 0.0, 1.0, 2.0):
            for delta in epsilons:
                for sign in (-1.0, 1.0):
                    a = 0.75
                    b = a + integer + sign * delta
                    if delta and b == a + integer:
                        b = math.nextafter(a + integer, math.inf if sign > 0 else -math.inf)
                    add([a, b, 2.5, -1.25], f"relation:x-lt-minus-1:b-a:{integer:g}:{sign * delta:g}:actual={(b-a-integer):.17g}")
    elif name == "hyp1f1":
        # A nonpositive b is a pole unless a's terminating series ends first.
        for a in (-1.0, -3.0):
            add([a, -2.0, 0.5], f"pole-interaction:b=-2:a={a:g}")
    else:
        # The f64 route contains the conjunction a >= 10 && x >= 1.
        for a in (math.nextafter(10.0, -math.inf), 10.0, math.nextafter(10.0, math.inf)):
            for x in (math.nextafter(1.0, -math.inf), 1.0, math.nextafter(1.0, math.inf)):
                add([a, 1.5, x], f"route:f64:a-ge-10-and-x-ge-1:a={a.hex()}:x={x.hex()}")
        # The polynomial route also triggers when a-b+1 is a nonpositive integer.
        for degree in range(0, 6):
            center = 0.5 - degree
            for side in (-1, 0, 1):
                a = fp.step_ulps(center, side)
                add([a, 1.5, 0.5], f"route:polynomial:a-b+1=-{degree}:side={side:+d}:actual={(a-1.5+1.0):+.17g}")

    # Mathematical landmarks, signed zero, non-finite arguments, and large magnitudes.
    xarg = arity - 1
    for x, tag in ((-1.0, "x:-1"), (0.5, "x:0.5"), (0.0, "x:+0"), (-0.0, "x:-0"),
                   (1.0, "x:1"), (1e300, "x:large+"), (-1e300, "x:large-"),
                   (math.inf, "x:+inf"), (-math.inf, "x:-inf"), (math.nan, "x:nan")):
        v = list(baseline)
        v[xarg] = x
        add(v, tag)
    for arg in range(arity - 1):
        for x, tag in ((0.0, "+0"), (-0.0, "-0"), (math.inf, "+inf"), (-math.inf, "-inf"), (math.nan, "nan")):
            v = list(baseline)
            v[arg] = x
            add(v, f"parameter:{HYPERGEOMETRIC_FUNCS[name].arguments[arg]}:{tag}")

    # Deduplicate the f64 points by exact bit patterns while merging provenance tags.
    by_bits: dict[tuple[int, ...], tuple[list[float], list[str]]] = {}
    for row, tag in zip(rows, tags):
        key = tuple(fp.bits(x) for x in row)
        if key not in by_bits:
            by_bits[key] = (row, [])
        if tag not in by_bits[key][1]:
            by_bits[key][1].append(tag)
    out_rows, out_tags = [], []
    for row, row_tags in by_bits.values():
        out_rows.append(row)
        out_tags.append("|".join(row_tags))
    return np.asarray(out_rows, dtype=np.float64).reshape((-1, arity)), out_tags


def _as_df64(rows: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    out = np.empty((rows.shape[0], rows.shape[1], 2), dtype=np.float64)
    for j in range(rows.shape[1]):
        hi = rows[:, j].copy()
        lo = np.zeros_like(hi)
        finite = np.isfinite(hi)
        if finite.any():
            step = np.fromiter((fp.ulp_of_float(float(v)) for v in hi[finite]), dtype=np.float64, count=int(finite.sum()))
            lo[finite] = rng.uniform(-0.5, 0.5, size=int(finite.sum())) * step
            for idx in np.nonzero(finite)[0]:
                hi[idx], lo[idx] = fp.renormalize(float(hi[idx]), float(lo[idx]))
        out[:, j, 0], out[:, j, 1] = hi, lo
    return out.reshape((rows.shape[0], -1))


def low_word_crossings(name: str) -> tuple[np.ndarray, list[str]]:
    """Df64 points whose low word moves the exact argument to either side of a switch."""
    fn = HYPERGEOMETRIC_FUNCS[name]
    baseline = {"hyp2f1": [0.25, 0.75, 2.5, 0.5], "hyp1f1": [0.25, 2.5, 0.5], "hyperu": [0.25, 1.5, 1.0]}[name]
    rows, tags = [], []
    for arg, thresholds in _switch_values(name).items():
        for t in thresholds:
            if not math.isfinite(t) or t == 0.0:
                continue
            for sign in (-1.0, 1.0):
                pairs = []
                for j, v in enumerate(baseline):
                    hi = float(t) if j == arg else float(v)
                    lo = sign * fp.ulp_of_float(hi) * 0.25 if j == arg else 0.0
                    pairs.extend(fp.renormalize(hi, lo))
                rows.append(pairs)
                tags.append(f"df64-low-word:{fn.arguments[arg]}:{t.hex()}:{'below' if sign < 0 else 'above'}")
    if name == "hyp2f1":
        # Cross the integer-distance decisions using only the low word of c or b.
        for integer in (-2.0, -1.0, 0.0, 1.0, 2.0):
            for arg, base in ((2, 2.0 + integer), (1, 0.75 + integer)):
                if base == 0.0:
                    continue
                for sign in (-1.0, 1.0):
                    v = [0.75, 1.25, 2.0 + integer, 0.95] if arg == 2 else [0.75, 0.75 + integer, 2.5, -0.75]
                    pairs = []
                    for j, value in enumerate(v):
                        hi = float(value)
                        lo = sign * fp.ulp_of_float(base) * 0.25 if j == arg else 0.0
                        pairs.extend(fp.renormalize(hi, lo))
                    rows.append(pairs)
                    relation = "c-a-b" if arg == 2 else "b-a"
                    tags.append(f"df64-low-word:relation:{relation}:{integer:g}:{'below' if sign < 0 else 'above'}")
        # Cross the f64 route's joint x >= 0.99 and dist(c-a-b, Z) < 0.05 boundary.
        for arg, v in ((2, [0.25, 0.75, 1.05, 0.995]), (3, [0.25, 0.75, 1.025, 0.99])):
            for sign in (-1.0, 1.0):
                pairs = []
                for j, value in enumerate(v):
                    hi = float(value)
                    lo = sign * fp.ulp_of_float(hi) * 0.25 if j == arg else 0.0
                    pairs.extend(fp.renormalize(hi, lo))
                rows.append(pairs)
                tags.append(f"df64-low-word:route:f64-c-a-b-x:{'below' if sign < 0 else 'above'}")
        # Cross b-a at an integer while x is in the x < -1 continuation.
        for integer in (-2.0, -1.0, 0.0, 1.0, 2.0):
            for sign in (-1.0, 1.0):
                v = [0.75, 0.75 + integer, 2.5, -1.25]
                pairs = []
                for j, value in enumerate(v):
                    hi = float(value)
                    lo = sign * fp.ulp_of_float(hi) * 0.25 if j == 1 else 0.0
                    pairs.extend(fp.renormalize(hi, lo))
                rows.append(pairs)
                tags.append(f"df64-low-word:relation:x-lt-minus-1:b-a:{integer:g}:{'below' if sign < 0 else 'above'}")
    elif name == "hyp1f1":
        # A low word in b crosses b-a=0 (x < 0). Zero itself has no nonzero normalized low word.
        a = 0.25
        for sign in (-1.0, 1.0):
            v = [a, a, -0.5]
            pairs = []
            for j, value in enumerate(v):
                hi = float(value)
                lo = sign * fp.ulp_of_float(hi) * 0.25 if j == 1 else 0.0
                pairs.extend(fp.renormalize(hi, lo))
            rows.append(pairs)
            tags.append(f"df64-low-word:route:b-a:{'below' if sign < 0 else 'above'}")
    else:
        # Cross exact-integer b classification without changing its high word.
        for integer in range(-5, 6):
            if integer == 0:
                continue
            for sign in (-1.0, 1.0):
                v = [0.25, float(integer), 1.0]
                pairs = []
                for j, value in enumerate(v):
                    hi = float(value)
                    lo = sign * fp.ulp_of_float(hi) * 0.25 if j == 1 else 0.0
                    pairs.extend(fp.renormalize(hi, lo))
                rows.append(pairs)
                tags.append(f"df64-low-word:route:b-integer:{integer}:{'below' if sign < 0 else 'above'}")
        for degree in range(0, 6):
            for sign in (-1.0, 1.0):
                v = [0.5 - degree, 1.5, 1.0]
                pairs = []
                for j, value in enumerate(v):
                    hi = float(value)
                    lo = sign * fp.ulp_of_float(hi) * 0.25 if j == 0 else 0.0
                    pairs.extend(fp.renormalize(hi, lo))
                rows.append(pairs)
                tags.append(f"df64-low-word:route:a-b+1=-{degree}:{'below' if sign < 0 else 'above'}")
    return np.asarray(rows, dtype=np.float64).reshape((-1, 2 * fn.arity)), tags


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="midsize")
    ap.add_argument("--out", type=Path, default=None, help="default: the profile's data directory / instances")
    ap.add_argument("--count", type=int, default=None, help="R rows per region; a count other than the profile's is a smoke run")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only; the manifest is marked smoke")
    args = ap.parse_args()
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing to generate on a checkout with tracked changes")
    profile_count, prefix, profile_dir = PROFILES[args.profile]
    if args.out is None:
        args.out = profile_dir / "instances"
    if args.count is None:
        args.count = profile_count
    if args.count < 1:
        raise SystemExit("--count must be positive")
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "protocol_version": 2,
        "campaign": state,
        "seed": SEED,
        "profile": args.profile,
        "random_stream_prefix": prefix,
        "points_per_region": args.count,
        "kind": "protocol" if args.count == profile_count and not args.allow_dirty else "smoke",
        "files": [],
    }
    for name, fn in HYPERGEOMETRIC_FUNCS.items():
        for region in fn.regions:
            base = random_rows(name, region, args.count, prefix)
            for typ in ("f64", "df64"):
                rows = base if typ == "f64" else _as_df64(base, rng_for(f"{prefix}Df64/{name}/{region}"))
                path = args.out / "R" / f"{name}.{region}.{typ}.bin"
                path.parent.mkdir(parents=True, exist_ok=True)
                payload = np.asarray(rows, dtype="<f8").tobytes(order="C")
                path.write_bytes(payload)
                manifest["files"].append({
                    "set": "R", "function": name, "region": region, "type": typ,
                    "arity": fn.arity, "count": int(args.count), "path": str(path.relative_to(args.out)),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                })
        base, tags = boundary_rows(name)
        for typ in ("f64", "df64"):
            if typ == "f64":
                rows = base
            else:
                rows = _as_df64(base, rng_for(f"B/{name}/df64"))
                low_rows, low_tags = low_word_crossings(name)
                rows = np.concatenate([rows, low_rows], axis=0)
                tags = tags + low_tags
            path = args.out / "B" / f"{name}.B.{typ}.bin"
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = np.asarray(rows, dtype="<f8").tobytes(order="C")
            path.write_bytes(payload)
            tag_path = path.with_suffix(".tags.json")
            tag_path.write_text(json.dumps(tags, indent=1) + "\n")
            manifest["files"].append({
                "set": "B", "function": name, "region": "B", "type": typ,
                "arity": fn.arity, "count": int(len(rows)), "path": str(path.relative_to(args.out)),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "tags_path": str(tag_path.relative_to(args.out)),
                "tags_sha256": meta.sha256_file(tag_path),
            })
    manifest_path = args.out.parent / "instances-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"wrote {len(manifest['files'])} input files to {args.out}; manifest {manifest_path}")


if __name__ == "__main__":
    main()
