"""The input generators of scripts/gen_inputs.py (docs/protocol.md §4), on small counts, and
the generated files against data/instances/manifest.json when they exist."""

import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest
import yaml
from flint import arb, ctx

from benchlib import fp, meta, layout
from benchlib.functions import FUNCS

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("gen_inputs", ROOT / "scripts" / "gen_inputs.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(gen, "R_COUNT", 1 << 14)


def data_pin() -> str:
    """The commit the committed switch points and input sets are of. It is behind pins/ while they
    are not re-derived (tests/test_switch_points.py records that as an expected failure)."""
    return yaml.safe_load(layout.SWITCH_POINTS.read_text())["pinned_commit"]


@pytest.fixture
def at_data_pin(monkeypatch):
    """gen_inputs refuses switch points of another commit than the pin; these tests read the
    committed ones against their own."""
    monkeypatch.setattr(gen.meta, "measured_pin", data_pin)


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


def _old_r_df64(name, order, hi):
    """The generator before workstream F's correction (lo = k ulp(hi) 2^-54, underflowing to 0
    below 2^-968), for the identity check."""
    rng = gen.rng_for(f"R/{gen.stem(name, order, 'df64')}")
    k = rng.integers(-(1 << 53), (1 << 53) + 1, size=hi.size).astype(np.float64)
    lo = k * np.ldexp(gen.ulp_above(hi), -54)
    s = hi + lo
    bb = s - hi
    return s, (hi - (s - bb)) + (lo - bb)


def _tiny_his(per_binade=3000):
    """hi in binades 2^e from the subnormals (every 7th) and e = -1022 .. -960, both signs, plus
    larger ones, in a fixed shuffled order."""
    rng = np.random.default_rng(7)
    out = []
    for e in list(range(-1074, -1022, 7)) + list(range(-1022, -959)):
        v = np.ldexp(rng.uniform(1.0, 2.0, per_binade), e)
        v = np.where(v == 0.0, fp.MIN_SUBNORMAL, v)
        out.append(np.where(rng.random(per_binade) < 0.5, -v, v))
    out.append(np.ldexp(rng.uniform(1.0, 2.0, per_binade), rng.integers(-960, 1000, per_binade)))
    x = np.concatenate(out)
    return x[rng.permutation(x.size)]


def test_r_df64_low_words_below_2_minus_968():
    """Protocol §4 for tiny hi: lo uniform over the representable values of
    [-ulp(hi)/2, ulp(hi)/2], the multiples m 2^-1074 with |m| <= M = ulp(hi)/2^-1073, and lo = 0
    where M = 0 (|hi| < 2^-1021). Fails if lo underflows to 0 again."""
    hi = _tiny_his()
    pair = gen.r_df64("k0", None, hi).reshape(-1, 2)
    s, lo = pair[:, 0], pair[:, 1]
    assert np.all(s + lo == s)
    a = np.abs(hi)
    u = gen.ulp_above(hi)
    tiny = a < 2.0**-968
    a, u, hi, s = a[tiny], u[tiny], hi[tiny], s[tiny]
    raw = lo[tiny] + (s - hi)  # the drawn lo before TwoSum (exact: multiples of 2^-1074 this small)
    m = np.ldexp(raw, 1074)
    assert np.all(m == np.round(m))
    assert np.all(np.abs(raw) <= u / 2)
    below = a < 2.0**-1021
    assert np.all(raw[below] == 0) and np.all(s[below] == hi[below])
    _, ex = np.frexp(a)
    e = ex - 1
    for b in range(-1021, -968):  # every binade with M >= 1: m uniform on [-M, M]
        mb = m[e == b]
        M = 2 ** (b + 1021)
        assert np.all(np.abs(mb) <= M)
        if M <= 4:
            vals, counts = np.unique(mb, return_counts=True)
            assert list(vals) == list(range(-M, M + 1)), (b, vals)
            assert np.all(np.abs(counts / counts.mean() - 1) < 0.15), (b, counts)
        else:
            r = mb / M
            assert r.min() < -0.9 and r.max() > 0.9 and abs(r.mean()) < 0.06, b
            assert abs(np.mean(np.abs(mb) < M / 2) - (M - 1) / (2 * M + 1)) < 0.05, b
    band = (a >= 2.0**-1021) & (a < 2.0**-968)
    assert np.mean(raw[band] != 0) > 0.95


def test_r_df64_correction_leaves_every_other_point_identical():
    """Every pair with |hi| >= 2^-968 is bit-identical to the generator before the correction,
    and so is every pair with |hi| < 2^-1021 (lo = 0 in both)."""
    hi = _tiny_his()
    pair = gen.r_df64("k0", None, hi).reshape(-1, 2)
    s0, lo0 = _old_r_df64("k0", None, hi)
    big = np.abs(hi) >= 2.0**-968
    assert big.sum() > 1000
    assert np.array_equal(pair[big, 0].view("<u8"), s0[big].view("<u8"))
    assert np.array_equal(pair[big, 1].view("<u8"), lo0[big].view("<u8"))
    assert np.all(lo0[~big] == 0)  # the defect being corrected
    sm = np.abs(hi) < 2.0**-1021
    assert np.array_equal(pair[sm].reshape(-1).view("<u8"), np.stack([s0[sm], lo0[sm]], 1).reshape(-1).view("<u8"))


def test_r_df64_real_file_has_low_words_down_to_2_minus_1021(small):
    hi = gen.r_f64("y0", None)
    pair = gen.r_df64("y0", None, hi).reshape(-1, 2)
    a = np.abs(hi)
    band = (a >= 2.0**-1021) & (a < 2.0**-968)
    assert band.sum() > 200
    assert np.mean(pair[band, 1] != 0) > 0.9
    assert np.all(pair[a < 2.0**-1021, 1] == 0)


def test_b_contains_every_switch_triple_and_the_low_word_pairs(at_data_pin):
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


MANIFEST = layout.INPUTS_MANIFEST


@pytest.mark.skipif(not (layout.INPUT_DATA).exists(), reason="inputs not generated")
def test_generated_files_match_the_manifest():
    m = json.loads(MANIFEST.read_text())
    assert m["measured_pin"] == data_pin()
    for f in m["files"]:
        p = layout.resolve_recorded(f["path"])
        assert p.stat().st_size == f["bytes"], p
        if f["set"] == "B" or f["function"] == "j0":  # hashing all of R takes a minute
            assert meta.sha256_file(p) == f["sha256"], p


def test_b_lo_words_pairs(at_data_pin):
    """Version 3: the Df64 ln_half entry adds (2^-1021, 2^-1074), the normalized pair whose odd
    low word alone makes x/2 inexact; (2^-1021, -2^-1074) is not normalized and is left out."""
    switches = gen.load_switch_points()
    have = set(gen.boundary_points("k0", None, "df64", switches, {}).order)
    t = 2.0**-1021
    assert (fp.bits(t), fp.bits(fp.MIN_SUBNORMAL)) in have
    assert (fp.bits(t), fp.bits(-fp.MIN_SUBNORMAL)) not in have
    assert not fp.is_normalized(t, -fp.MIN_SUBNORMAL)
    f64 = set(gen.boundary_points("k0", None, "f64", switches, {}).order)
    assert all(lo == 0 for _, lo in f64)
