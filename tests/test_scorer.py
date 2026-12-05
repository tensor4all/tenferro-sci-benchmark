"""The scorer (docs/protocol.md §5) on synthetic oracle records whose exact values are known,
so every expected error is exact: normal and subnormal results, a value just below a power of
two (where the ulp of the exact value's binade differs from that of its rounding), ±0, ±inf,
NaN, unresolved points, the condition-aware column, the Df64 units and the 2^-969 group."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from benchlib import arbref, fp, scoring
from benchlib.functions import CLS_FINITE, CLS_NAN, CLS_POS_INF, CLS_ZERO

ROOT = Path(__file__).resolve().parents[1]
SUB = fp.MIN_SUBNORMAL


def rec_exact(m: int, e: int, kappa: float = math.nan, flags=arbref.FLAG_F64 | arbref.FLAG_DD):
    """An oracle record for the exact value m * 2^e (a zero-radius ball)."""
    r = arbref._empty(CLS_FINITE, 0)
    ends = ((m, e), (m, e), (m, e))
    arbref._fill(r, ends, fp.round_dyadic(m, e))
    r["flags"] = flags
    r["kappa"] = kappa
    return r


def rec_class(cls: int):
    return arbref._empty(cls, arbref.FLAG_F64 | arbref.FLAG_DD | arbref.FLAG_SPECIAL)


def table(recs) -> np.ndarray:
    out = np.zeros(len(recs), dtype=arbref.RECORD_DTYPE)
    for i, r in enumerate(recs):
        for k, v in r.items():
            out[i][k] = v
    return out


def ulp_errors(arm_values, rec_dicts):
    rec = table(rec_dicts)
    a = np.array(arm_values, dtype=np.float64)
    return scoring.f64_ulp_error(a, rec)


# y = 1 + 2^-54: RN(y) = 1, ulp(y) = 2^-52, y is 0.25 ulp above 1.
ONE_PLUS_QUARTER = ((1 << 54) + 1, -54)
# y = 1 - 2^-60: binade -1, ulp(y) = 2^-53, RN(y) = 1, y is 2^-7 ulp below 1.
ONE_MINUS_TINY = ((1 << 60) - 1, -60)
# y = 2.3125 * 2^-1074 (subnormal): RN(y) = 2 * 2^-1074, 0.3125 ulp above it.
SUBNORMAL = (37, -1078)


@pytest.mark.parametrize(
    "y,arm,expected",
    [
        (ONE_PLUS_QUARTER, 1.0, 0.25),
        (ONE_PLUS_QUARTER, 1.0 + 2.0**-52, 0.75),
        (ONE_PLUS_QUARTER, 1.0 - 2.0**-53, 0.75),  # one step below 1 is half an ulp(y) away
        (ONE_PLUS_QUARTER, 1.0 + 3 * 2.0**-52, 2.75),
        (ONE_MINUS_TINY, 1.0, 2.0**-7),
        # The neighbour below 1 is RD(y): faithful but not correctly rounded, error 1 - 2^-7.
        # With the ulp of RN(y)'s binade (2^-52) it would read 0.496 and pass as correctly rounded.
        (ONE_MINUS_TINY, 1.0 - 2.0**-53, 1.0 - 2.0**-7),
        (SUBNORMAL, 2 * SUB, 0.3125),
        (SUBNORMAL, 3 * SUB, 0.6875),
        (SUBNORMAL, SUB, 1.3125),
        # the subnormal ulp is 2^-1074 whatever the binade: 2^-1070 is 16 subnormal ulps
        ((1, -1070), 2.0**-1070 + 2 * SUB, 2.0),
        ((3, -1), -0.5, 2.0 * 2**52),  # sign error: |-0.5 - 1.5| / 2^-52
    ],
)
def test_ulp_error_is_exact(y, arm, expected):
    err = ulp_errors([arm], [rec_exact(*y)])
    assert err[0] == expected


def test_largest_binade():
    """y = MAX + ulp(MAX)/8 rounds to MAX; its ulp is 2^971."""
    y = ((1 << 56) - 7, 968)  # (2^56 - 8 + 1) 2^968 = MAX + 2^968
    r = rec_exact(*y)
    assert r["rn"] == fp.MAX and r["ulp_e"] == 971
    assert ulp_errors([fp.MAX], [r])[0] == 0.125
    assert ulp_errors([fp.next_down(fp.MAX)], [r])[0] == 1.125


def test_summary_statistics_and_fractions():
    err = np.arange(1000, dtype=np.float64) / 1000.0  # 0, 0.001, ..., 0.999
    s = scoring.summary(err, [str(i) for i in range(1000)])
    assert s["max"] == 0.999
    assert s["p99"] == 0.990  # method="higher": an attained value
    assert s["p99.9"] == 0.999
    assert s["mean"] == pytest.approx(0.4995)
    assert s["correctly_rounded"] == 0.501  # err <= 0.5: 0.000 ... 0.500
    assert s["faithful"] == 1.0
    assert s["worst_input"] == "999"


def score_f64(arm, recs, hexes=None, ca=False):
    rec = table(recs)
    a = np.array(arm, dtype=np.float64)
    return scoring.score_f64(a, rec, hexes or [str(i) for i in range(len(a))], ca)


def test_classification_never_enters_the_ulp_statistics():
    recs = [
        rec_exact(*ONE_PLUS_QUARTER),  # finite, scored
        rec_exact(1, -1076),  # rounds to +0 (underflow)
        rec_exact(1, -1076),
        rec_exact(1, -1076),
        rec_class(CLS_ZERO),  # unsigned limit 0, e.g. J0(+inf)
        rec_class(CLS_ZERO),
        rec_class(CLS_NAN),
        rec_class(CLS_NAN),
        rec_exact((1 << 54) - 1, 970),  # 2^1024 - 2^970: rounds to +inf (overflow)
        rec_exact(*ONE_PLUS_QUARTER),  # finite oracle, arm inf
    ]
    arm = [1.0, 0.0, -0.0, SUB, -0.0, 0.0, math.nan, 0.0, math.inf, math.inf]
    r = score_f64(arm, recs)
    assert r["ulp"]["n"] == 1 and r["ulp"]["max"] == 0.25
    c = r["classification"]
    assert c["classified"] == 9
    # mismatches: +0 -> -0, +0 -> finite (2^-1074), nan -> +0, finite -> +inf
    assert c["mismatch"] == 4
    assert c["pairs"]["+0 -> +0"] == 1
    assert c["pairs"]["+0 -> -0 (mismatch)"] == 1
    assert c["pairs"]["+0 -> finite (mismatch)"] == 1
    assert c["pairs"]["0 -> -0"] == 1 and c["pairs"]["0 -> +0"] == 1
    assert c["pairs"]["nan -> nan"] == 1
    assert c["pairs"]["nan -> +0 (mismatch)"] == 1
    assert c["pairs"]["+inf -> +inf"] == 1
    assert c["pairs"]["finite -> +inf (mismatch)"] == 1


def test_unresolved_points_are_excluded_and_counted():
    recs = [rec_exact(*ONE_PLUS_QUARTER), rec_exact(*ONE_PLUS_QUARTER, flags=arbref.FLAG_DD)]
    r = score_f64([1.0, 5.0], recs)
    assert r["unresolved_excluded"] == 1
    assert r["ulp"]["n"] == 1 and r["ulp"]["max"] == 0.25
    assert r["classification"]["classified"] == 0


def test_condition_aware_column():
    recs = [rec_exact(*ONE_PLUS_QUARTER, kappa=10.0), rec_exact(*ONE_PLUS_QUARTER, kappa=0.5)]
    r = score_f64([1.0 + 3 * 2.0**-52, 1.0 + 3 * 2.0**-52], recs, ca=True)
    assert r["ulp"]["max"] == 2.75
    assert r["ulp_condition_aware"]["max"] == 2.75  # kappa = 0.5: divided by max(1, kappa) = 1
    assert sorted([2.75 / 10, 2.75]) == sorted(
        scoring.f64_ulp_error(np.array([1.0 + 3 * 2.0**-52] * 2), table(recs))
        / np.maximum(1.0, np.array([10.0, 0.5]))
    )


def test_df64_relative_error_in_units_of_2_minus_106():
    y = ((1 << 60) + 1, -60)  # 1 + 2^-60
    recs = [rec_exact(*y)] * 3
    hi = np.array([1.0, 1.0, 1.0])
    lo = np.array([2.0**-60, 2.0**-60 + 3 * 2.0**-106, 2.0**-60 - 2.0**-100])
    rec = table(recs)
    err = scoring.dd_rel_error(hi, lo, rec)
    assert err[0] == 0.0
    assert err[1] == pytest.approx(3.0, rel=1e-15)
    assert err[2] == pytest.approx(64.0, rel=1e-15)


def test_df64_output_far_above_the_oracle_is_an_infinite_error():
    # The words of the output, scaled by the oracle's binade (2^-1000 here), overflow: the error is
    # infinite, not the NaN of inf - inf (which the summaries would drop).
    y = (1, -1000)  # 2^-1000
    rec = table([rec_exact(*y)] * 2)
    err = scoring.dd_rel_error(np.array([1e300, 2.0**-1000]), np.array([0.0, 0.0]), rec)
    assert err[0] == math.inf
    assert err[1] == 0.0


def test_df64_results_below_2_minus_969_are_a_separate_group():
    big = ((1 << 60) + 1, -60)
    tiny = ((1 << 60) + 1, -1060)  # (1 + 2^-60) 2^-1000
    recs = [rec_exact(*big), rec_exact(*tiny)]
    rec = table(recs)
    hi = np.array([1.0, 2.0**-1000])
    lo = np.array([2.0**-60, 0.0])  # the tiny result drops its low part: 2^-60 relative
    r = scoring.score_df64(hi, lo, rec, ["a", "b"])
    assert r["rel_2^-106"]["n"] == 1 and r["rel_2^-106"]["max"] == 0.0
    low = r["rel_2^-106_below_2^-969"]
    assert low["n"] == 1 and low["max"] == pytest.approx(2.0**46, rel=1e-12)
    assert low["worst_input"] == "b"


def test_contract_rules():
    hi = np.array([math.inf, -math.inf, math.nan, -1.0, 0.0])
    ac = scoring.value_class(np.array([math.nan, math.nan, math.nan, math.nan, math.inf]))
    rules = [
        {"input": "+inf", "expected": "nan"},
        {"input": "-inf", "expected": "+inf"},
        {"input": "negative", "expected": "nan"},
        {"input": "+0", "expected": "+inf"},
    ]
    r = scoring.contract_mismatch(rules, hi, ac)
    assert r["checked"] == 4 and r["mismatch"] == 1
    assert r["details"] == [{"input": "-inf", "expected": "+inf", "mismatch": 1}]


def test_contract_value_type_and_order_rules():
    """Hex-float inputs and values, and rules limited to a type or to orders (arms/<arm>/contract.yaml)."""
    rn = float.fromhex("-0x1.78b56362cef38p-2")  # RN(-1/e)
    hi = np.array([rn, rn.__class__(0.0), -0.0, 1.0])
    a = np.array([-1.0, 0.0, -0.0, 2.0])
    ac = scoring.value_class(a)
    rules = [
        {"input": "-0x1.78b56362cef38p-2", "expected": "-0x1p+0", "type": "f64"},
        {"input": "+0", "expected": "-0x0p+0"},  # exact -0: the arm gives +0, a mismatch
        {"input": "-0", "expected": "-0"},
        {"input": "+0", "expected": "+inf", "orders": [0, 1]},
        {"input": "-0x1.78b56362cef38p-2", "expected": "nan", "type": "df64"},
    ]
    r = scoring.contract_mismatch(rules, hi, ac, a, "f64", 5)
    assert r["rules"] == 3 and r["checked"] == 3 and r["mismatch"] == 1
    assert r["details"] == [{"input": "+0", "expected": "-0x0p+0", "mismatch": 1}]
    r = scoring.contract_mismatch(rules, hi, ac, a, "f64", 1)
    assert r["rules"] == 4 and r["mismatch"] == 2
    r = scoring.contract_mismatch(rules, hi, ac, a, "df64", 5)
    assert r["rules"] == 3 and r["mismatch"] == 2  # -1 is not NaN
    # A wrong value (not just a wrong class) is caught.
    r = scoring.contract_mismatch(rules[:1], hi, ac, np.array([-0.5, 0.0, -0.0, 2.0]), "f64", None)
    assert r["mismatch"] == 1
    # A value rule without the values is an error, not a silent pass.
    with pytest.raises(ValueError):
        scoring.contract_mismatch(rules[:1], hi, ac)


def test_score_cli_end_to_end(tmp_path):
    """score.py on a tiny run: one arm with outputs, one without the function."""
    oracle, inputs, ev = tmp_path / "oracle", tmp_path / "inputs", tmp_path / "eval"
    for d in (oracle / "R", inputs / "R", ev / "armA" / "R", ev / "armB" / "R"):
        d.mkdir(parents=True)
    out = np.zeros(3, dtype=arbref.RECORD_DTYPE)
    for i, r in enumerate([rec_exact(*ONE_PLUS_QUARTER), rec_exact(*SUBNORMAL), rec_class(CLS_POS_INF)]):
        for k, v in r.items():
            out[i][k] = v
    np.save(oracle / "R" / "j0.f64.npy", out)
    np.array([1.0, 2.0, 0.0]).astype("<f8").tofile(inputs / "R" / "j0.f64.bin")
    np.array([1.0 + 2.0**-52, 3 * SUB, math.inf]).astype("<f8").tofile(ev / "armA" / "R" / "j0.f64.out")
    (tmp_path / "contracts").mkdir(parents=True)
    (tmp_path / "contracts" / "armA.yaml").write_text(
        '- {function: j0, input: "+0", expected: "0x1p+0", source: test}\n'
        '- {function: j0, input: "+0", expected: "+inf", type: df64, source: test}\n'
    )
    res = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "score.py"),
            "--eval-root", str(ev),
            "--out", str(tmp_path / "score"),
            "--oracle", str(oracle),
            "--inputs", str(inputs),
            "--contracts-dir", str(tmp_path / "contracts"),
            "--sets", "R",
            "--only", "j0",
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    doc = json.loads((tmp_path / "score" / "score.json").read_text())
    cell = doc["results"]["R"]["j0.f64"]
    assert cell["armB"] == "not provided"
    assert cell["armA"]["ulp"]["n"] == 2
    assert cell["armA"]["ulp"]["max"] == 0.75
    assert cell["armA"]["ulp"]["worst_input"] == float.hex(1.0)
    assert cell["armA"]["classification"]["mismatch"] == 0
    # J0(+0) = 1 is armA's documented value; it returns +inf there.
    assert cell["armA"]["contract"]["rules"] == 1
    assert cell["armA"]["contract"]["mismatch"] == 1
    assert cell["armA"]["contract"]["details"] == [{"input": "+0", "expected": "0x1p+0", "mismatch": 1}]
    md = (tmp_path / "score" / "tables.md").read_text()
    assert "| armB | not provided |" in md
    assert "## j0, f64, set R" in md


@pytest.mark.parametrize("e,low", [(-969, False), (-970, True), (-968, False)])
def test_df64_group_boundary_is_2_minus_969(e, low):
    """|y| in [2^-969, 2^-968) is in the main group, [2^-970, 2^-969) below it."""
    rec = table([rec_exact((1 << 60) + 1, e - 60)])
    r = scoring.score_df64(np.array([2.0**e]), np.array([0.0]), rec, ["x"])
    assert r["rel_2^-106_below_2^-969"]["n"] == (1 if low else 0)
    assert r["rel_2^-106"]["n"] == (0 if low else 1)
