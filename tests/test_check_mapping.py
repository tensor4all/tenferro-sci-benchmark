"""scripts/check_mapping.py: the tiers that separate a wrong convention from an inaccuracy, and
the matching of the explanations file. The end-to-end negative controls (deliberately mis-mapped
adapters in tests/mapping-controls) need the oracle data and are recorded in
result/zen3plus-cpu/cpu/mapping_controls_rust.md."""

import importlib.util
import math
from pathlib import Path

import numpy as np

from benchlib import arbref

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_mapping", ROOT / "scripts" / "check_mapping.py")
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)


def recs(rn, hi=None, lo=None):
    r = np.zeros(len(rn), dtype=arbref.RECORD_DTYPE)
    r["rn"] = rn
    r["dd_hi"] = rn if hi is None else hi
    r["dd_lo"] = 0.0 if lo is None else lo
    return r


def test_tiers_f64():
    rec = recs([1.0, 1.0, 1.0, 1.0, 2.0])
    a = np.array([1.0 + 1e-11, 1.0 + 1e-5, 1.0 + 1e-2, math.nan, -2.0])
    t = cm.tiers(cm.rel_errors(a, rec, "f64"), a, None, "f64")
    assert t.tolist() == [0, 1, 2, 2, 2]  # a sign flip (-2 for 2) is a mapping error
    assert cm.verdict(t[:1]) == "ok" and cm.verdict(t[:2]) == "inaccurate" and cm.verdict(t) == "MAPPING"


def test_status_error_counts_as_wrong():
    rec = recs([1.0, 1.0])
    a = np.array([1.0, 1.0])
    assert cm.tiers(cm.rel_errors(a, rec, "f64"), a, np.array([0, 1], dtype=np.uint8), "f64").tolist() == [0, 2]


def test_tiers_df64_use_both_words():
    rec = recs([1.0, 1.0], hi=[1.0, 1.0], lo=[2.0**-60, 2.0**-60])
    a = np.array([1.0, 2.0**-60, 1.0, 0.0])  # the second drops the low word: 2^-60 relative
    t = cm.tiers(cm.rel_errors(a, rec, "df64"), a[0::2], None, "df64")
    assert t.tolist() == [0, 1]


def test_spence_other_convention_is_a_mapping_error():
    """Li2(x) in place of SciPy's spence(x) = Li2(1 - x), at x = 1/2 +- 1/4 (exact values from
    Li2(1/4), Li2(3/4) with Li2(x) + Li2(1 - x) = pi^2/6 - ln x ln(1 - x))."""
    li2_quarter = 0.26765263908273260  # Li2(1/4)
    li2_three_quarters = math.pi**2 / 6 - math.log(0.25) * math.log(0.75) - li2_quarter
    spence = np.array([li2_three_quarters, li2_quarter])  # spence(1/4), spence(3/4)
    other = np.array([li2_quarter, li2_three_quarters])  # the wrong convention at the same x
    rec = recs(spence)
    assert cm.verdict(cm.tiers(cm.rel_errors(spence, rec, "f64"), spence, None, "f64")) == "ok"
    assert cm.verdict(cm.tiers(cm.rel_errors(other, rec, "f64"), other, None, "f64")) == "MAPPING"


def test_note_matching():
    notes = [
        {"arm": "a", "function": "kn", "orders": [500], "note": "x"},
        {"arm": "a", "function": "y0", "type": "f64", "note": "y"},
    ]
    assert cm.note_for(notes, "a", "kn", "df64", 500)["note"] == "x"
    assert cm.note_for(notes, "a", "kn", "f64", 1000) is None
    assert cm.note_for(notes, "a", "y0", "df64", None) is None
    assert cm.note_for(notes, "b", "y0", "f64", None) is None
    assert cm.note_for(notes, "a", "y0", "f64", None)["note"] == "y"


def test_windows():
    x = np.array([-0.4, -0.2, -0.02, 0.02, 0.1, 31.0, 1500.0])
    assert cm.window("j0", x).tolist() == [True, True, False, False, True, False, False]
    assert cm.window("yn", x, 1000).tolist() == [True, True, False, False, True, True, True]
    assert cm.window("lambertwm1", x).tolist() == [False, True, True, False, False, False, False]
    assert cm.window("lambertw0", x).tolist() == [False, True, False, False, True, False, False]
