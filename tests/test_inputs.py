"""The input generators of inputs/gen_inputs.py (docs/protocol.md §4), on small counts, and
the generated files against inputs/manifest.json when they exist."""

import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest
from flint import arb, ctx

from benchlib import fp, meta
from benchlib.functions import FUNCS

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("gen_inputs", ROOT / "inputs" / "gen_inputs.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(gen, "R_COUNT", 1 << 14)


def test_r_is_log_uniform_over_the_whole_range(small):
    x = gen.r_f64("j0", None)
    assert np.all(np.isfinite(x)) and np.all(x != 0)
    e = np.log2(np.abs(x))
    assert e.min() < -1060 and e.max() > 1015
    hist, _ = np.histogram(e, bins=8, range=(-1074, 1024))
    assert np.all(np.abs(hist / hist.mean() - 1) < 0.1), hist
    assert 0.45 < (x < 0).mean() < 0.55  # j0 is real on x < 0: the sign is drawn


def test_r_sign_only_where_the_domain_allows(small):
    for name, f in FUNCS.items():
        if f.has_order or name.startswith("lambertw"):
            continue
        x = gen.r_f64(name, None)
        assert (x < 0).any() == f.signed_r, name


def test_r_is_deterministic(small):
    assert np.array_equal(gen.r_f64("kn", 5), gen.r_f64("kn", 5))
    assert not np.array_equal(gen.r_f64("kn", 5), gen.r_f64("kn", 10))


def test_r_lambertw(small):
    wm = gen.r_f64("lambertwm1", None)
    assert np.all(wm > gen.INV_E_F64) and np.all(wm < 0)
    ctx.prec = 128
    d = np.array([float((arb(v) + 1 / arb.const_e()).mid()) for v in wm[:2000]])
    assert d.min() < 1e-15 and d.max() > 0.1  # log-spaced in the distance to -1/e
    w0 = gen.r_f64("lambertw0", None)
    assert 0.45 < (w0 < 0).mean() < 0.55 and w0.max() > 1e300


def test_r_df64_pairs(small):
    hi = gen.r_f64("j0", None)
    pair = gen.r_df64("j0", None, hi).reshape(-1, 2)
    s, lo = pair[:, 0], pair[:, 1]
    assert np.all(s + lo == s)  # normalized
    assert np.all(np.abs(s - hi) <= gen.ulp_above(hi))  # renormalization moves hi by <= 1 ulp
    # lo spans [-ulp/2, ulp/2] (relative to hi) where the low word is representable
    normal = np.abs(hi) > 2.0**-960
    r = (lo[normal] + (s[normal] - hi[normal])) / gen.ulp_above(hi[normal])
    assert r.min() < -0.45 and r.max() > 0.45 and np.all(np.abs(r) <= 0.5)


def test_b_contains_every_switch_triple_and_the_low_word_pairs():
    switches = gen.load_switch_points()
    for typ in ("f64", "df64"):
        pts = gen.boundary_points("j0", None, typ, switches, {})
        have = set(pts.order)
        for sw in switches:
            if sw["function"] != "j0":
                continue
            t = float.fromhex(sw["value"])
            for v in (t, -t):
                for y in (fp.next_down(v), v, fp.next_up(v)):
                    assert (fp.bits(y), 0) in have
                if typ == "df64":
                    d = fp.ulp_of_float(v) / 8
                    assert (fp.bits(v), fp.bits(d)) in have and (fp.bits(v), fp.bits(-d)) in have
        for v in (0.0, -0.0, math.inf, -math.inf, fp.MIN_SUBNORMAL, fp.MIN_NORMAL, fp.MAX):
            assert (fp.bits(v), 0) in have


def test_b_expn_half_order_and_branch_point():
    pts = gen.boundary_points("expn", 51, "f64", [], {})
    assert (fp.bits(25.5), 0) in set(pts.order)
    pts = gen.boundary_points("lambertw0", None, "df64", [], {})
    tags = pts.tag_list()
    assert any(t.startswith("-1/e:dd") for t in tags)
    each = [t for tag in tags for t in tag.split("|")]
    assert sum(t.startswith("-1/e-2^-") for t in each) == 57  # k = 56..112, merged where equal


def test_bessel_zeros_change_sign():
    zs = gen.bessel_zeros("y1", 5)
    ctx.prec = 256
    for z in zs:
        a, b = arb(fp.next_down(z["f64"])).bessel_y(1), arb(fp.next_up(z["f64"])).bessel_y(1)
        assert (a > 0) != (b > 0)
        # the double-double is within 2^-100 relative of a zero: J changes sign across it
        hi, lo = z["dd"]
        eps = arb(z["f64"]) * arb(2) ** -100
        c = (arb(hi) + arb(lo) - eps).bessel_y(1)
        d = (arb(hi) + arb(lo) + eps).bessel_y(1)
        assert (c > 0) != (d > 0)
    assert abs(zs[0]["f64"] - 2.1971413260310170351) < 1e-15


def test_overflow_threshold_is_where_rounding_overflows():
    x = gen.find_crossing("i0", None, gen.T_OVF, 1.0, 1000.0)
    ctx.prec = 256
    below = arb(fp.next_down(x)).bessel_i(0)
    at = arb(x).bessel_i(0)
    bound = arb(2) ** 1024 - arb(2) ** 970
    assert below < bound <= at


MANIFEST = ROOT / "inputs" / "manifest.json"


@pytest.mark.skipif(not (ROOT / "inputs" / "data").exists(), reason="inputs not generated")
def test_generated_files_match_the_manifest():
    m = json.loads(MANIFEST.read_text())
    assert m["measured_pin"] == meta.measured_pin()
    for f in m["files"]:
        p = ROOT / f["path"]
        assert p.stat().st_size == f["bytes"], p
        if f["set"] == "B" or f["function"] == "j0":  # hashing all of R takes a minute
            assert meta.sha256_file(p) == f["sha256"], p
