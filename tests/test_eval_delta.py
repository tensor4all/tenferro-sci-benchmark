"""scripts/eval_delta.py: which points of a changed input reuse an earlier output."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import eval_delta  # noqa: E402


def test_plan_reuses_unchanged_and_moved_points(tmp_path):
    old = np.array([1.0, 0.0, 2.0, 0.0, 3.0, 0.0, 2.0, 0.0])  # df64 pairs; (2, 0) twice
    new = np.array([1.0, 0.0, 2.0, 2.0**-1074, 3.0, 0.0, 9.0, 0.0, 2.0, 0.0])
    po, pn = tmp_path / "o.bin", tmp_path / "n.bin"
    old.tofile(po)
    new.tofile(pn)
    rn, ro, ev, count = eval_delta.plan(pn, po, 2)
    assert count == 5
    assert rn.tolist() == [0, 2, 4] and ro.tolist() == [0, 2, 1]  # same index where unchanged, else the first equal
    assert ev.tolist() == [1, 3]


def test_plan_f64_and_signed_zero(tmp_path):
    old = np.array([0.0, -0.0, 1.5])
    new = np.array([-0.0, 0.0, 1.5, 7.0])
    po, pn = tmp_path / "o.bin", tmp_path / "n.bin"
    old.tofile(po)
    new.tofile(pn)
    rn, ro, ev, _ = eval_delta.plan(pn, po, 1)
    assert rn.tolist() == [0, 1, 2] and ro.tolist() == [1, 0, 2] and ev.tolist() == [3]
