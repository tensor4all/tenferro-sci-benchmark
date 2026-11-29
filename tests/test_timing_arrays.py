"""The timed arrays of protocol §6 (benchlib/regimes.py, inputs/gen_timing_arrays.py): the band
rule, the draws (determinism, subset of R with the right indices, band membership) and the
expected hash of a cell."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "inputs"))

import gen_timing_arrays  # noqa: E402

from benchlib import regimes  # noqa: E402

T = ROOT / "inputs" / "data" / "T"
MAN = ROOT / "inputs" / "timing-arrays.json"


def entry(function, typ, value, mirror=False, orders=None, kind="branch"):
    e = {"function": function, "type": typ, "value": float(value).hex(), "mirror": mirror, "kind": kind,
         "file": "f.rs", "line": 1, "expr": "x < c"}
    if orders is not None:
        e["orders"] = orders
    return e


# --- band rule ---------------------------------------------------------------------------------


def test_mirrored_signed_function_bands_on_abs_x():
    es = [entry("j0", "f64", 5.0, True), entry("j0", "f64", 10.0, True), entry("j0", "df64", 2.0, True)]
    b = regimes.bands_for(es, "j0", None, "f64")
    assert b.key == "abs" and b.cuts == [5.0, 10.0]
    x = np.array([-7.0, 7.0, -1.0, 11.0, -11.0])
    assert list(b.assign(x)) == [1, 1, 0, 2, 2]


def test_unmirrored_cut_gives_signed_bands_with_both_mirror_cuts():
    es = [entry("exprel", "f64", 1e-40, True), entry("exprel", "f64", 700.0)]
    b = regimes.bands_for(es, "exprel", None, "f64")
    assert b.key == "signed" and b.cuts == [-1e-40, 1e-40, 700.0]
    assert list(b.assign(np.array([-1.0, -1e-41, 1e-41, 5.0, 800.0]))) == [0, 1, 1, 2, 3]


def test_sign_split_for_expi_only():
    es = [entry("expi", "f64", -1.0), entry("expi", "f64", 40.0), entry("exprel", "f64", 40.0)]
    assert regimes.bands_for(es, "expi", None, "f64").cuts == [-1.0, 0.0, 40.0]
    assert regimes.bands_for(es, "exprel", None, "f64").cuts == [40.0]


def test_orders_and_type_select_entries():
    es = [entry("kn", "f64", 2.0, orders=[0, 1]), entry("kn", "f64", 3.0), entry("kn", "df64", 4.0)]
    assert regimes.bands_for(es, "kn", 0, "f64").cuts == [2.0, 3.0]
    assert regimes.bands_for(es, "kn", 5, "f64").cuts == [3.0]
    assert regimes.bands_for(es, "kn", 5, "df64").cuts == [4.0]


def test_df64_bands_use_the_high_word():
    es = [entry("k0", "df64", 1.0)]
    b = regimes.bands_for(es, "k0", None, "df64")
    raw = np.array([0.5, 1e-17, 2.0, -1e-16])
    assert list(b.assign(regimes.hi_words(raw, "df64"))) == [0, 1]


# --- draws -------------------------------------------------------------------------------------


def test_large_band_draws_without_replacement():
    pop = np.arange(10, 20000, 3)
    idx = regimes.sample_indices(pop, regimes.rng_for("t"))
    assert len(idx) == 4096 and len(np.unique(idx)) == 4096 and np.isin(idx, pop).all()


def test_small_band_uses_every_point_equally():
    pop = np.array([3, 8, 100, 7000, 9001])
    idx = regimes.sample_indices(pop, regimes.rng_for("t"))
    counts = np.array([np.sum(idx == p) for p in pop])
    assert len(idx) == 4096 and counts.sum() == 4096
    assert set(counts) <= {4096 // 5, 4096 // 5 + 1} and np.sum(counts == 4096 // 5 + 1) == 4096 % 5


def test_single_point_band():
    idx = regimes.sample_indices(np.array([42]), regimes.rng_for("t"))
    assert len(idx) == 4096 and set(idx) == {42}


def test_draws_are_deterministic_and_keyed():
    pop = np.arange(50000)
    a = regimes.sample_indices(pop, regimes.rng_for("T/x/b1"))
    b = regimes.sample_indices(pop, regimes.rng_for("T/x/b1"))
    c = regimes.sample_indices(pop, regimes.rng_for("T/x/b2"))
    assert np.array_equal(a, b) and not np.array_equal(a, c)


def synthetic_raw(typ):
    rng = np.random.default_rng(1)
    x = np.ldexp(rng.random(100_000) + 1.0, rng.integers(-60, 60, 100_000)) * rng.choice([-1.0, 1.0], 100_000)
    if typ == "f64":
        return x
    lo = x * 2.0 ** -60 * rng.random(100_000)
    return np.column_stack([x, lo]).reshape(-1)


@pytest.mark.parametrize("typ", ["f64", "df64"])
def test_arrays_are_in_their_band_and_mixed_spans_r(typ):
    es = [entry("expi", typ, -1.0), entry("expi", typ, 40.0), entry("expi", typ, 1e-9)]
    raw = synthetic_raw(typ)
    b = regimes.bands_for(es, "expi", None, typ)
    arrs = regimes.arrays_for(b, raw, "expi.syn")
    h = regimes.hi_words(raw, typ)
    for a in arrs[:-1]:
        x = h[a.indices]
        lo = -np.inf if a.lo is None else a.lo
        hi = np.inf if a.hi is None else a.hi
        assert np.all((x >= lo) & (x < hi)), a.regime
        assert a.r_points == int(np.sum((h >= lo) & (h < hi)))
    assert arrs[-1].regime == "mixed" and len(np.unique(arrs[-1].indices)) == 4096
    assert np.ptp(arrs[-1].indices) > 90_000
    again = regimes.arrays_for(b, raw, "expi.syn")
    assert all(np.array_equal(p.indices, q.indices) for p, q in zip(arrs, again))


def test_expected_hash_is_the_eval_layout_at_the_indices():
    out = np.arange(20, dtype=np.float64) * 0.5  # 10 df64 outputs
    idx = np.array([3, 0, 3, 9])
    words = np.array([out[6], out[7], out[0], out[1], out[6], out[7], out[18], out[19]])
    assert regimes.expected_sha256(out, "df64", idx) == hashlib.sha256(words.astype("<f8").tobytes()).hexdigest()
    assert regimes.expected_sha256(out, "f64", idx) == hashlib.sha256(out[idx].astype("<f8").tobytes()).hexdigest()


# --- the generated arrays (skipped without inputs/data) -----------------------------------------

needs_data = pytest.mark.skipif(not (T.exists() and MAN.exists()), reason="inputs/data/T not generated")


@needs_data
@pytest.mark.parametrize("st", ["j0.f64", "expi.df64", "kn.n1000.f64", "yn.n200.df64", "lambertw0.f64", "shi.df64"])
def test_generated_arrays_are_r_at_their_indices_and_in_band(st):
    man = {s["stem"]: s for s in json.loads(MAN.read_text())["stems"]}[st]
    typ = man["type"]
    raw = np.fromfile(ROOT / "inputs" / "data" / "R" / f"{st}.bin", dtype="<f8")
    h = regimes.hi_words(raw, typ)
    key = np.abs(h) if man["key"] == "abs" else h
    for r in man["regimes"]:
        b = (T / st / f"{r['regime']}.bin").read_bytes()
        i = (T / st / f"{r['regime']}.idx").read_bytes()
        assert hashlib.sha256(b).hexdigest() == r["bin_sha256"]
        assert hashlib.sha256(i).hexdigest() == r["idx_sha256"]
        idx = np.frombuffer(i, dtype="<u4").astype(np.int64)
        arr = np.frombuffer(b, dtype="<f8")
        assert len(idx) == regimes.ARRAY_POINTS == r["points"]
        assert np.array_equal(arr.view(np.uint64), regimes.gather(raw, typ, idx).view(np.uint64))
        if r["regime"] != "mixed":
            lo = -np.inf if r["lo"] is None else float.fromhex(r["lo"])
            hi = np.inf if r["hi"] is None else float.fromhex(r["hi"])
            assert np.all((key[idx] >= lo) & (key[idx] < hi))
            assert r["r_points"] == int(np.sum((key >= lo) & (key < hi)))
            assert r["distinct"] == min(r["r_points"], regimes.ARRAY_POINTS) == len(np.unique(idx))


@needs_data
def test_manifest_regenerates():
    doc = yaml.safe_load((ROOT / "inputs" / "switch_points.yaml").read_text())
    man = {s["stem"]: s for s in json.loads(MAN.read_text())["stems"]}
    for st, (f, n, typ) in {"y1.f64": ("y1", None, "f64"), "expn.n51.df64": ("expn", 51, "df64")}.items():
        raw = np.fromfile(ROOT / "inputs" / "data" / "R" / f"{st}.bin", dtype="<f8")
        assert gen_timing_arrays.build(doc["entries"], f, n, typ, raw, None) == man[st]
