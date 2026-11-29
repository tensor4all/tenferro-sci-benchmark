"""Generate the input sets R and B of docs/protocol.md §4 for every canonical function.

Usage (from the repository root; a heavy job: about 1 GB and a minute):

    uv run --python 3.12 python -I scripts/gen_inputs.py

Writes `data/instances/{R,B}/<stem>.bin` (raw little-endian binary64 in the layout of
docs/arm-contract.md: one value per f64 input, `hi, lo` per Df64 input), a tag sidecar
`data/instances/B/<stem>.tags.json` naming where each B point comes from, and the committed manifest
`data/instances/manifest.json` (generator commit, seed, versions, counts, SHA-256 of every file).
`<stem>` is `<function>.<type>` or `<function>.n<order>.<type>` (`benchlib.functions.stem`).

R (random), per file 2^20 points:
  * |x| = 2^u with u uniform on [-1074, 1024) (log-uniform over the finite range, the subnormals
    included): the integer part of u picks the binade, `2^frac(u)` the significand, and
    `ldexp` rounds into the subnormal range. The sign is drawn (probability 1/2) for the functions
    real on x < 0 (`Func.signed_r`), otherwise x > 0.
  * lambertw: x in [-1/e, 0) with log2(x + 1/e) uniform between the smallest distance an f64
    above -1/e has (about 4.3e-17) and log2(1/e); W0 takes half of its points there and half
    log-uniform x > 0 as above, W-1 all of them in [-1/e, 0).
  * Df64 (protocol §4 clarification): the hi words are the f64 file's points, lo is uniform in
    [-ulp(hi)/2, ulp(hi)/2] (53 random bits, scaled exactly), and the pair is renormalized by
    TwoSum. Below |hi| = 2^-968, where that scaling underflows, lo is a uniformly drawn multiple
    of 2^-1074 in the interval, and 0 where the interval holds no other (`r_df64`; corrected in
    workstream F).
B (boundary): see `boundary_points`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import yaml  # noqa: E402
from flint import arb, ctx  # noqa: E402

from benchlib import fp, meta, layout  # noqa: E402
from benchlib.arbref import exact_input  # noqa: E402
from benchlib.functions import EVAL, FUNCS, ORDERS, file_keys, stem  # noqa: E402

SEED = 20261128
R_COUNT = 1 << 20
DATA = layout.INPUT_DATA
SWITCH_YAML = layout.SWITCH_POINTS
NAN = fp.from_bits(0x7FF8000000000000)

INV_E_F64 = -0.36787944117144233  # RN(-1/e), 1.2e-17 below -1/e (outside the real domain)


# ---------------------------------------------------------------------------
# R
# ---------------------------------------------------------------------------


def rng_for(key: str) -> np.random.Generator:
    words = hashlib.sha256(key.encode()).digest()
    ints = [int.from_bytes(words[i : i + 4], "little") for i in range(0, 16, 4)]
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([SEED, *ints])))


def log_uniform_magnitudes(rng: np.random.Generator, count: int) -> np.ndarray:
    """|x| = 2^u, u uniform on [-1074, 1024)."""
    e = rng.integers(-1074, 1024, size=count)
    frac = rng.random(count)
    m = np.exp2(frac)
    m = np.where(m >= 2.0, np.nextafter(2.0, 0.0), m)
    x = np.ldexp(m, e)
    # 2^frac rounded into the subnormal range can round to 0 at the very bottom: keep >= 2^-1074.
    x = np.where(x == 0.0, fp.MIN_SUBNORMAL, x)
    assert np.all(np.isfinite(x)) and np.all(x > 0)
    return x


def branch_point_side(rng: np.random.Generator, count: int) -> np.ndarray:
    """x in [-1/e, 0), log2(x + 1/e) uniform."""
    first = math.nextafter(INV_E_F64, 0.0)  # the first f64 above -1/e
    ctx.prec = 256
    inv_e = 1 / arb.const_e()
    d_min = float((arb(first) + inv_e).mid())
    d_max = float(inv_e.mid())
    t = rng.uniform(math.log2(d_min), math.log2(d_max), size=count)
    d = np.exp2(t)
    # -1/e = INV_E_F64 + c, c = 1.2428753672788363e-17 (positive): x = INV_E_F64 + (c + d).
    c = float((-inv_e - arb(INV_E_F64)).mid())
    x = INV_E_F64 + (c + d)
    x = np.clip(x, first, np.nextafter(0.0, -1.0))
    return x


def r_f64(name: str, order: int | None) -> np.ndarray:
    rng = rng_for(f"R/{stem(name, order, 'f64')}")
    f = FUNCS[name]
    if name == "lambertwm1":
        return branch_point_side(rng, R_COUNT)
    if name == "lambertw0":
        half = R_COUNT // 2
        neg = branch_point_side(rng, half)
        pos = log_uniform_magnitudes(rng, R_COUNT - half)
        x = np.concatenate([neg, pos])
        return x[rng.permutation(R_COUNT)]
    x = log_uniform_magnitudes(rng, R_COUNT)
    if f.signed_r:
        x = np.where(rng.random(R_COUNT) < 0.5, -x, x)
    return x


def ulp_above(x: np.ndarray) -> np.ndarray:
    """Spacing of the binade of |x| (2^-1074 in the subnormal range)."""
    a = np.abs(x)
    _, ex = np.frexp(a)
    u = np.ldexp(1.0, ex - 53)
    return np.where(a < fp.MIN_NORMAL, fp.MIN_SUBNORMAL, u)


TINY_LO_HI = 2.0**-968  # below it, ulp(hi) * 2^-54 is below 2^-1074


def tiny_lo_bound(hi: np.ndarray) -> np.ndarray:
    """For |hi| < 2^-968: M, the number of multiples of 2^-1074 in (0, ulp(hi)/2], as int64.
    M = ulp(hi) / 2^-1073 = 2^(e + 1021) for hi in the binade 2^e, e >= -1021; M = 0 below
    2^-1021, where ulp(hi) = 2^-1074 and the interval [-2^-1075, 2^-1075] holds only 0."""
    u = ulp_above(hi)
    assert np.all(np.abs(hi) < TINY_LO_HI)
    return np.where(u >= 2.0**-1073, np.ldexp(u, 1073), 0.0).astype(np.int64)


def r_df64(name: str, order: int | None, hi: np.ndarray) -> np.ndarray:
    rng = rng_for(f"R/{stem(name, order, 'df64')}")
    # lo uniform in [-ulp(hi)/2, ulp(hi)/2]: a 53-bit signed integer times ulp(hi) * 2^-54.
    k = rng.integers(-(1 << 53), (1 << 53) + 1, size=hi.size).astype(np.float64)
    lo = k * np.ldexp(ulp_above(hi), -54)
    # Correction of workstream F (docs/worklogs/2026-11-29-workstream-f-pin-d34c317-gate.md), to conform to protocol §4: below |hi| = 2^-968
    # the grid step ulp(hi) 2^-54 is below 2^-1074 and the product above underflows to 0. There
    # the representable values of [-ulp(hi)/2, ulp(hi)/2] are the multiples m 2^-1074 with
    # |m| <= M (tiny_lo_bound), and lo is one of them, uniformly: m comes from a second draw of
    # the same generator, after all of k, one integer in [-M, M] per point with M >= 1, in index
    # order (2^-1021 <= |hi| < 2^-968). Where M = 0 (|hi| < 2^-1021) the interval holds only 0,
    # and lo is 0 without a draw. Every point with |hi| >= 2^-968, and every k, is unchanged.
    tiny = np.nonzero(np.abs(hi) < TINY_LO_HI)[0]
    if tiny.size:
        bound = tiny_lo_bound(hi[tiny])
        lo[tiny] = 0.0
        draw = tiny[bound >= 1]
        if draw.size:
            b = bound[bound >= 1]
            m = rng.integers(-b, b, endpoint=True)
            lo[draw] = np.ldexp(m.astype(np.float64), -1074)  # exact: |m| <= 2^52
    s = hi + lo
    bb = s - hi
    err = (hi - (s - bb)) + (lo - bb)
    out = np.empty(2 * hi.size)
    out[0::2], out[1::2] = s, err
    assert np.all(s + err == s)
    assert np.all(np.sign(s) == np.sign(hi))
    return out


# ---------------------------------------------------------------------------
# B
# ---------------------------------------------------------------------------


class Points:
    """An ordered set of inputs with provenance tags (duplicates merge their tags)."""

    def __init__(self) -> None:
        self.order: list[tuple[int, int]] = []
        self.tags: dict[tuple[int, int], list[str]] = {}

    def add(self, hi: float, lo: float, tag: str) -> None:
        if math.isfinite(hi):
            assert fp.is_normalized(hi, lo), (hi, lo, tag)
        key = (fp.bits(hi), fp.bits(lo))
        if key not in self.tags:
            self.order.append(key)
            self.tags[key] = []
        if tag not in self.tags[key]:
            self.tags[key].append(tag)

    def add_neighbours(self, x: float, tag: str, steps=(-2, -1, 0, 1, 2), lo: float = 0.0) -> None:
        for k in steps:
            y = fp.step_ulps(x, k)
            if math.isfinite(y):
                self.add(y, lo, f"{tag}{k:+d}ulp" if k else tag)

    def array(self, typ: str) -> np.ndarray:
        if typ == "f64":
            return np.array([fp.from_bits(h) for h, _ in self.order])
        out = np.empty(2 * len(self.order))
        for i, (h, l) in enumerate(self.order):
            out[2 * i], out[2 * i + 1] = fp.from_bits(h), fp.from_bits(l)
        return out

    def tag_list(self) -> list[str]:
        return ["|".join(self.tags[k]) for k in self.order]


def load_switch_points() -> list[dict]:
    doc = yaml.safe_load(SWITCH_YAML.read_text())
    if doc["pinned_commit"] != meta.measured_pin():
        raise SystemExit("data/instances/switch_points.yaml is not for the pinned tenferro-sci-rs commit")
    return doc["entries"]


def _sign_of(thunk, x: float | tuple[int, int], strict: bool = True) -> int:
    """Sign of an Arb expression, raising the precision until the ball excludes zero; 0 when it
    is still undecided at 4096 bits and `strict` is false."""
    for prec in (128, 256, 512, 1024, 2048, 4096):
        ctx.prec = prec
        y = thunk()
        if y > 0:
            return 1
        if y < 0:
            return -1
    if not strict:
        return 0
    raise RuntimeError(f"sign undecided at {x}")


def _value(name: str, order: int | None, m: int, e: int) -> arb:
    if name == "spence":
        om, oe = fp.dyadic_sub(1, 0, m, e)
        return arb((om, oe)).polylog(2)
    return EVAL[name](arb((m, e)), order)


def _ordinal(x: float) -> int:
    b = fp.bits(x)
    return b if b < (1 << 63) else -(b - (1 << 63))


def _from_ordinal(o: int) -> float:
    return fp.from_bits(o) if o >= 0 else fp.from_bits((-o) | (1 << 63))


def find_crossing(name: str, order: int | None, target: tuple[int, int], a: float, b: float):
    """The first f64 x (going from a to b) with |f(x)| on b's side of the dyadic `target`,
    for |f| monotone on [a, b]; None when there is no crossing."""

    def side(x: float) -> int:
        m, e = fp.to_dyadic(x)
        tm, te = target
        return _sign_of(lambda: abs(_value(name, order, m, e)) - arb((tm, te)), x, strict=False)

    sa, sb = side(a), side(b)
    if sa == sb or sa == 0 or sb == 0:
        return None
    oa, ob = _ordinal(a), _ordinal(b)
    while abs(ob - oa) > 1:
        om = (oa + ob) // 2
        s = side(_from_ordinal(om))
        if s == 0:
            # |f| equals the threshold to beyond 4096 bits (for example exprel(-2^1022) =
            # 2^-1022 (1 - e^(-2^1022))): this input is the crossing.
            return _from_ordinal(om)
        if s == sa:
            oa = om
        else:
            ob = om
    return _from_ordinal(ob)


T_OVF = ((1 << 54) - 1, 970)  # 2^1024 - 2^970: RN overflows at and above it
T_NORMAL = (1, -1022)
T_ZERO = (1, -1075)  # RN gives 0 at and below 2^-1075
T_DD = (1, -969)  # a double-double's lo word is subnormal below 2^-969

# (target, a, b, label): the monotone pieces of |f| on which each threshold is searched.
TINY, BIG = fp.MIN_SUBNORMAL, fp.MAX
SMALL_X = [(T_NORMAL, TINY, 1e-200, "normal"), (T_DD, TINY, 1e-200, "dd-lo-subnormal")]
DECAY = [
    (T_NORMAL, 1.0, BIG, "normal"),
    (T_DD, 1.0, BIG, "dd-lo-subnormal"),
    (T_ZERO, 1.0, BIG, "zero"),
]


def threshold_specs(name: str, order: int | None) -> list[tuple]:
    neg = lambda specs: [(t, -a, -b, lab) for t, a, b, lab in specs]  # noqa: E731
    if name in ("j1", "si", "lambertw0"):
        return SMALL_X + neg(SMALL_X)
    if name in ("i1", "i1e"):
        s = SMALL_X + neg(SMALL_X)
        if name == "i1":
            s += [(T_OVF, 1.0, 1000.0, "overflow"), (T_OVF, -1.0, -1000.0, "overflow")]
        return s
    if name == "i0":
        return [(T_OVF, 1.0, 1000.0, "overflow"), (T_OVF, -1.0, -1000.0, "overflow")]
    if name == "shi":
        return SMALL_X + neg(SMALL_X) + [
            (T_OVF, 1.0, 1000.0, "overflow"),
            (T_OVF, -1.0, -1000.0, "overflow"),
        ]
    if name == "chi":
        return [(T_OVF, 1.0, 1000.0, "overflow"), (T_OVF, -1.0, -1000.0, "overflow")]
    if name in ("y1", "k1", "k1e"):
        s = [(T_OVF, TINY, 0.5, "overflow")]
        return s + (DECAY if name == "k1" else [])
    if name == "k0":
        return DECAY
    if name == "kn":
        return [(T_OVF, TINY, 1.0 + order, "overflow")] + DECAY
    if name == "yn":
        if order == 0:
            return []
        return [(T_OVF, TINY, 0.8 * max(order, 1), "overflow")]
    if name == "exp1":
        return DECAY
    if name == "expn":
        s = list(DECAY)
        if order == 0:
            s.append((T_OVF, TINY, 1.0, "overflow"))
        return s
    if name == "expi":
        return [(T_OVF, 1.0, 1000.0, "overflow")] + neg(DECAY)
    if name == "scaled_exp1":
        return SMALL_X
    if name == "exprel":
        return [
            (T_OVF, 1.0, 1000.0, "overflow"),
            (T_NORMAL, -1.0, -BIG, "normal"),
            (T_DD, -1.0, -BIG, "dd-lo-subnormal"),
        ]
    return []


def bessel_zeros(which: str, count: int = 1000) -> list[dict]:
    """The first `count` positive zeros of J0, J1, Y0 or Y1: an mpmath guess, the f64 bracket
    confirmed by an Arb sign change, the nearest f64 (sign at the bracket's midpoint), and the
    zero to about 2^-110 relative by Arb bisection (for the double-double inputs)."""
    import mpmath

    mpmath.mp.dps = 40
    nu = int(which[1])
    kind = which[0]
    guess = mpmath.besseljzero if kind == "j" else mpmath.besselyzero
    f = (lambda x: x.bessel_j(nu)) if kind == "j" else (lambda x: x.bessel_y(nu))

    def sign_at(m: int, e: int) -> int:
        return _sign_of(lambda: f(arb((m, e))), (m, e))

    out = []
    prev = 0.0
    for k in range(1, count + 1):
        z = float(guess(nu, k))
        s0 = sign_at(*fp.to_dyadic(z))
        up, dn = fp.next_up(z), fp.next_down(z)
        if sign_at(*fp.to_dyadic(up)) != s0:
            a, b = z, up
        elif sign_at(*fp.to_dyadic(dn)) != s0:
            a, b = dn, z
        else:
            raise RuntimeError(f"no sign change next to the guess for zero {k} of {which}: {z!r}")
        am, ae = fp.to_dyadic(a)
        bm, be = fp.to_dyadic(b)
        E = min(ae, be) - 1
        lo_m, hi_m = am << (ae - E), bm << (be - E)
        mid = (lo_m + hi_m) // 2  # exact: E is one below both exponents
        sa = sign_at(lo_m, E)
        nearest = b if sign_at(mid, E) == sa else a
        # Bisection to 2^-112 relative for the nearest double-double.
        lm, hm, ee = lo_m, hi_m, E
        while (hm - lm).bit_length() + ee > fp.binade(lm, ee) - 112:
            lm, hm, ee = lm << 1, hm << 1, ee - 1
            mm = (lm + hm) // 2
            if sign_at(mm, ee) == sa:
                lm = mm
            else:
                hm = mm
        dd = fp.nearest_dd((lm + hm), ee - 1)
        if not (prev < nearest and (k == 1 or 2.5 < nearest - prev < 3.5)):
            raise RuntimeError(f"zero {k} of {which} out of sequence: {prev!r} -> {nearest!r}")
        prev = nearest
        out.append({"k": k, "f64": nearest, "dd": dd})
    return out


def boundary_points(name: str, order: int | None, typ: str, switches, zeros) -> Points:
    """Set B for one file:

    * every switch point of switch_points.yaml for this function (both code paths, the entries
      restricted by `orders` to theirs) at next_down, the point and next_up, mirrored for `|x|`;
      for Df64 also the pairs (t, ±ulp(t)/8) and (t, ±2^-1074), whose lo word alone crosses t
      (both signs where both pairs are normalized), and the pairs (t, lo) of the entry's
      `lo_words` where normalized (version 3: the exactness test of Df64 `ln_half`);
    * for j0, j1, y0, y1 the first 1000 positive zeros, the nearest f64 with ±1 and ±2 ulp, and
      for Df64 also the nearest double-double;
    * for expn, x = n/2 and ±1, ±2 ulp;
    * for lambertw, the f64 nearest -1/e with ±1, ±2 ulp, and for Df64 the double-double
      nearest -1/e, its lo neighbours and the points -1/e ± 2^-k, k = 56..112;
    * the overflow (2^1024 - 2^970), normal (2^-1022), zero (2^-1075) and, for Df64, 2^-969
      thresholds of the result, located by Arb bisection over the f64 inputs, ±1, ±2 ulp;
    * ±0, ±inf, NaN, ±2^-1074, ±2^-1022 and ±MAX.
    """
    pts = Points()
    for sw in switches:
        if sw["function"] != name:
            continue
        if sw.get("orders") is not None and order not in sw["orders"]:
            continue
        t = float.fromhex(sw["value"])
        where = f"switch:{sw['file'].rsplit('/', 1)[-1]}:{sw['line']}"
        for v in ([t, -t] if sw["mirror"] else [t]):
            pts.add_neighbours(v, where, steps=(-1, 0, 1))
            if typ == "df64" and v != 0.0:
                for d in (fp.ulp_of_float(v) / 8, fp.MIN_SUBNORMAL):
                    if d != 0.0 and fp.is_normalized(v, d) and fp.is_normalized(v, -d):
                        pts.add(v, d, f"{where}:lo+")
                        pts.add(v, -d, f"{where}:lo-")
                for w in sw.get("lo_words", []):
                    d = float.fromhex(w)
                    if fp.is_normalized(v, d):
                        pts.add(v, d, f"{where}:lo={w}")
    if name in zeros:
        for z in zeros[name]:
            pts.add_neighbours(z["f64"], f"zero:{name}:{z['k']}")
            if typ == "df64":
                pts.add(*z["dd"], f"zero:{name}:{z['k']}:dd")
    if name == "expn":
        pts.add_neighbours(order / 2.0, "expn:n/2")
    if name in ("lambertw0", "lambertwm1"):
        pts.add_neighbours(INV_E_F64, "-1/e:f64")
        if typ == "df64":
            ctx.prec = 512
            inv_e = -1 / arb.const_e()
            m, e = inv_e.mid().man_exp()
            hi, lo = fp.nearest_dd(int(m), int(e))
            pts.add(hi, lo, "-1/e:dd")
            for k in (1, 2):
                pts.add(hi, fp.step_ulps(lo, k), f"-1/e:dd:lo{k:+d}ulp")
                pts.add(hi, fp.step_ulps(lo, -k), f"-1/e:dd:lo{-k:+d}ulp")
            for k in range(56, 113):
                for sgn in (1, -1):
                    m, e = (inv_e + sgn * arb(2) ** (-k)).mid().man_exp()
                    hi, lo = fp.nearest_dd(int(m), int(e))
                    pts.add(hi, lo, f"-1/e{'+' if sgn > 0 else '-'}2^-{k}:dd")
    targets = threshold_specs(name, order)
    if typ == "f64":
        targets = [t for t in targets if t[0] != T_DD]
    for target, a, b, label in targets:
        x = find_crossing(name, order, target, a, b)
        if x is not None:
            pts.add_neighbours(x, f"threshold:{label}")
    if name == "ci":
        # Ci(x) ~ sin(x)/x: its envelope reaches the subnormal range at x = 2^1022.
        for v in (2.0**1022, -(2.0**1022)):
            pts.add_neighbours(v, "envelope:normal")
    for v, tag in [
        (0.0, "special:+0"),
        (-0.0, "special:-0"),
        (math.inf, "special:+inf"),
        (-math.inf, "special:-inf"),
        (NAN, "special:nan"),
        (fp.MIN_SUBNORMAL, "special:min-subnormal"),
        (-fp.MIN_SUBNORMAL, "special:-min-subnormal"),
        (fp.MIN_NORMAL, "special:min-normal"),
        (-fp.MIN_NORMAL, "special:-min-normal"),
        (fp.MAX, "special:max"),
        (-fp.MAX, "special:-max"),
    ]:
        pts.add(v, 0.0, tag)
    return pts


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------


def write(path: Path, arr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr.astype("<f8").tofile(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sets", default="R,B")
    ap.add_argument("--only", default=None, help="comma-separated function names (testing)")
    ap.add_argument("--zeros", type=int, default=1000, help="Bessel zeros per function")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only")
    ap.add_argument("--no-manifest", action="store_true")
    args = ap.parse_args()

    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing: the campaign checkout has uncommitted changes")
    sets = args.sets.split(",")
    only = set(args.only.split(",")) if args.only else None
    keys = [k for k in file_keys() if only is None or k[0] in only]
    files = []
    t0 = time.time()

    if "R" in sets:
        for name, order in keys:
            x = r_f64(name, order)
            for typ, arr in (("f64", x), ("df64", r_df64(name, order, x))):
                p = DATA / "R" / f"{stem(name, order, typ)}.bin"
                write(p, arr)
                files.append(("R", name, order, typ, p, arr.size // (1 if typ == "f64" else 2)))
        print(f"R done in {time.time() - t0:.1f}s", flush=True)

    switch_counts = {}
    if "B" in sets:
        switches = load_switch_points()
        for sw in switches:
            switch_counts[sw["function"]] = switch_counts.get(sw["function"], 0) + 1
        zeros = {}
        for name in ("j0", "j1", "y0", "y1"):
            if only is None or name in only:
                tz = time.time()
                zeros[name] = bessel_zeros(name, args.zeros)
                print(f"zeros {name}: {len(zeros[name])} in {time.time() - tz:.1f}s", flush=True)
        for name, order in keys:
            for typ in ("f64", "df64"):
                pts = boundary_points(name, order, typ, switches, zeros)
                arr = pts.array(typ)
                p = DATA / "B" / f"{stem(name, order, typ)}.bin"
                write(p, arr)
                tp = p.with_suffix(".tags.json")
                tp.write_text(json.dumps(pts.tag_list()))
                files.append(("B", name, order, typ, p, len(pts.order)))
                files.append(("B-tags", name, order, typ, tp, len(pts.order)))
        print(f"B done in {time.time() - t0:.1f}s", flush=True)

    if args.no_manifest:
        return
    manifest = {
        "protocol_version": meta.PROTOCOL_VERSION,
        "generator": "scripts/gen_inputs.py",
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "seed": SEED,
        "r_count": R_COUNT,
        "orders": list(ORDERS),
        "bessel_zeros": args.zeros,
        "switch_points": {"file": "data/instances/switch_points.yaml", "per_function": switch_counts},
        "versions": meta.versions(),
        "layout": "raw little-endian binary64; f64: one value per input; df64: hi, lo per input",
        "elapsed_s": round(time.time() - t0, 1),
        "files": [
            {
                "set": s,
                "function": n,
                "order": o,
                "type": t,
                "path": str(p.relative_to(ROOT)),
                "count": c,
                "bytes": p.stat().st_size,
                "sha256": meta.sha256_file(p),
            }
            for s, n, o, t, p, c in files
        ],
    }
    out = layout.INPUTS_MANIFEST
    if out.exists():
        # Set W (scripts/gen_w.py) is not written here: keep its entries, each checked against
        # its file, and its section.
        old = json.loads(out.read_text())
        keep = [f for f in old["files"] if f["set"] in ("W", "W-tags")]
        for f in keep:
            if meta.sha256_file(layout.resolve_recorded(f["path"])) != f["sha256"]:
                raise SystemExit(f"{f['path']}: SHA-256 differs from the W entry of {out}")
        manifest["files"] += keep
        if "W" in old:
            manifest["W"] = old["W"]
    out.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"wrote {out} ({len(files)} files)")


if __name__ == "__main__":
    main()
