"""The W generator (scripts/gen_w.py): neighbourhood construction, seed choice, deduplication and
determinism, on synthetic data."""

import math
from fractions import Fraction
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_w  # noqa: E402

from benchlib import fp  # noqa: E402
from benchlib.arbref import exact_input  # noqa: E402


def test_f64_neighbourhood_is_plus_minus_2k_steps():
    x = 1.5
    nb = gen_w.neighbours_f64(x)
    assert len(nb) == 2 * (gen_w.KMAX + 1) == 42
    want = []
    for k in range(21):
        for s in (-1, 1):
            want.append(fp.from_bits(fp.bits(x) + s * (1 << k)))
    assert [v for v, _ in nb] == want
    assert nb[0][1] == "-2^0" and nb[-1][1] == "+2^20"
    assert math.nextafter(x, 0) == nb[0][0] and math.nextafter(x, 2) == nb[1][0]


def test_f64_neighbourhood_crosses_binades_and_zero():
    # 1.0: one step down is 1 - 2^-53 (the binade below has half the spacing).
    nb = dict((t, v) for v, t in gen_w.neighbours_f64(1.0))
    assert nb["-2^0"] == 1.0 - 2.0**-53 and nb["+2^0"] == 1.0 + 2.0**-52
    # The smallest subnormal: one step down is +0 (ordinal 0), two steps down -2^-1074.
    nb = dict((t, v) for v, t in gen_w.neighbours_f64(fp.MIN_SUBNORMAL))
    assert nb["-2^0"] == 0.0 and not math.copysign(1, nb["-2^0"]) < 0
    assert nb["-2^1"] == -fp.MIN_SUBNORMAL
    assert nb["+2^3"] == 9 * fp.MIN_SUBNORMAL


def test_f64_neighbourhood_drops_non_finite():
    nb = gen_w.neighbours_f64(fp.MAX)
    assert all(math.isfinite(v) for v, _ in nb)
    assert len(nb) == 21  # every upward step leaves the finite range
    nb = gen_w.neighbours_f64(-fp.MAX)
    assert len(nb) == 21 and all(v > -math.inf for v, _ in nb)


def test_df64_neighbourhood_steps_the_106_bit_unit():
    hi, lo = 1.5, 2.0**-60
    nb = gen_w.neighbours_df64(hi, lo)
    assert len(nb) == 42
    m, e = exact_input(hi, lo)
    for (h, l), t in nb:
        k = int(t.split("^")[1])
        s = 1 if t.startswith("dd+") else -1
        assert fp.is_normalized(h, l)
        hm, he = exact_input(h, l)
        # (h + l) - (hi + lo) == s 2^(k - 105) (hi is in the binade 2^0), exactly
        d = Fraction(hm) * Fraction(2) ** he - Fraction(m) * Fraction(2) ** e
        assert d == s * Fraction(2) ** (k - 105), t


def test_df64_unit_exponent():
    assert gen_w.dd_unit_exp(1.0) == -105
    assert gen_w.dd_unit_exp(1.9) == -105
    assert gen_w.dd_unit_exp(2.0) == -104
    assert gen_w.dd_unit_exp(-0.75) == -106
    assert gen_w.dd_unit_exp(fp.MIN_SUBNORMAL) == -1127


def test_worst_is_deterministic_and_breaks_ties_by_order():
    r = np.array([1.0, 5.0, np.nan, 5.0, 2.0])
    b = np.array([5.0, 7.0])
    got = gen_w.worst([r, b], 4)
    assert got == [(1, 1, 7.0), (0, 1, 5.0), (0, 3, 5.0), (1, 0, 5.0)]
    assert gen_w.worst([r, b], 100) == gen_w.worst([r, b], 100)
    assert len(gen_w.worst([r, b], 100)) == 6  # NaN is never a seed


def test_point_errors_excludes_class_points():
    rec = np.zeros(3, dtype=gen_w.scoring.arbref.RECORD_DTYPE)
    rec["cls"] = gen_w.CLS_FINITE
    rec["flags"] = gen_w.scoring.arbref.FLAG_F64
    rec["rn"] = [1.0, 1.0, 0.0]
    rec["ulp_e"] = -52
    a = np.array([1.0 + 2.0**-52, np.inf, 0.0])
    e = gen_w.point_errors(a, rec, "f64")
    assert e[0] == 1.0 and math.isnan(e[1]) and math.isnan(e[2])


def _seeds():
    return {
        "b-arm": [{"set": "R", "index": 3, "hi": 1.5, "lo": 0.0}],
        "a-arm": [{"set": "B", "index": 0, "hi": 1.5, "lo": 0.0},
                  {"set": "R", "index": 9, "hi": fp.from_bits(fp.bits(1.5) + 1), "lo": 0.0}],
    }


def test_build_file_dedups_across_arms_and_against_r_and_b():
    existing = {fp.bits(fp.from_bits(fp.bits(1.5) + 2))}  # +2 steps from 1.5 is already in R or B
    pts, tags, counts = gen_w.build_file("f64", _seeds(), existing)
    keys = [fp.bits(h) for h, _ in pts]
    assert len(keys) == len(set(keys))
    assert fp.bits(1.5) + 2 not in keys
    # The arms are taken by name: a-arm first, and b-arm's identical seed adds no point.
    assert counts["b-arm"] == {"seeds": 1, "candidates": 42, "new_points": 0}
    assert counts["a-arm"]["candidates"] == 84
    first = tags[0].split("|")
    assert first[0].startswith("W:a-arm:B[0]#0:") and any(t.startswith("W:b-arm:R[3]#0:") for t in first)
    # A seed's own neighbour that is another seed's neighbour carries both tags.
    i = keys.index(fp.bits(1.5) + 1)
    assert len(tags[i].split("|")) >= 2
    assert counts["a-arm"]["new_points"] == len(pts)


def test_build_file_is_deterministic():
    a = gen_w.build_file("f64", _seeds(), set())
    b = gen_w.build_file("f64", dict(reversed(list(_seeds().items()))), set())
    assert a == b
    d1 = gen_w.build_file("df64", {"x": [{"set": "R", "index": 0, "hi": 0.3, "lo": -2.0**-58}]}, set())
    d2 = gen_w.build_file("df64", {"x": [{"set": "R", "index": 0, "hi": 0.3, "lo": -2.0**-58}]}, set())
    assert d1 == d2 and len(d1[0]) == 42


def test_union_keeps_existing_points_first_and_adds_only_new_ones():
    seeds = {"a": [{"set": "R", "index": 0, "hi": 1.5, "lo": 0.0}]}
    first, _, _ = gen_w.build_file("f64", seeds, set())
    old_pts = [(1.0, 0.0), first[0], (2.0, 0.0)]  # one existing point is also a candidate
    old_tags = ["old0", "old1", "old2"]
    rb = {gen_w.key_of(2.0, 0.0, "f64"), gen_w.key_of(first[1][0], 0.0, "f64")}  # now in R or B
    pts, tags, counts, n_new, in_rb = gen_w.union_file("f64", seeds, rb, old_pts, old_tags)
    assert pts[:3] == old_pts and tags[:3] == old_tags
    assert in_rb == 1  # (2.0) kept although it is now in B
    new = pts[3:]
    assert n_new == len(new) == len(first) - 2  # first[0] already in W, first[1] in R/B
    assert len({gen_w.key_of(h, l, "f64") for h, l in pts}) == len(pts)
    assert first[0] not in new and (first[1][0], 0.0) not in new
