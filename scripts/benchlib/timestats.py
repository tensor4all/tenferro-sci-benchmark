"""Statistics of the timing suite (docs/protocol.md §6): the median ns/call per cell with a 95 %
bootstrap interval over its repetitions, the A/A ratio and gate, and the acceptance of a chunk
attempt from its isolation verdict (docs/timing-policy.md)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

BOOTSTRAP_RESAMPLES = 10_000
AA_MEDIAN_RANGE = (0.97, 1.03)
AA_CELL_RANGE = (0.90, 1.10)
AA_MAX_OUTSIDE = 0.05


def cell_seed(key: str) -> int:
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "little")


def median_ci(samples: list[float], key: str, resamples: int = BOOTSTRAP_RESAMPLES) -> tuple[float, float, float]:
    """Median of `samples` and the 2.5 / 97.5 percentiles of the medians of `resamples`
    resamples with replacement (percentile bootstrap); the stream is seeded from `key`, so the
    interval of a cell is reproducible."""
    x = np.asarray(samples, dtype=np.float64)
    if x.size == 0 or not np.all(np.isfinite(x)):
        raise ValueError("samples must be finite and non-empty")
    rng = np.random.Generator(np.random.PCG64(cell_seed(key)))
    meds = np.median(x[rng.integers(0, x.size, size=(resamples, x.size))], axis=1)
    lo, hi = np.percentile(meds, [2.5, 97.5])
    return float(np.median(x)), float(lo), float(hi)


def aa_gate(ratios: list[float]) -> dict:
    """§6: INCONCLUSIVE when the median A/A ratio is outside [0.97, 1.03] or more than 5 % of the
    cells are outside [0.90, 1.10]; both ranges are closed."""
    r = np.asarray(ratios, dtype=np.float64)
    if r.size == 0:
        return {"verdict": "NO CELLS", "cells": 0}
    med = float(np.median(r))
    outside = int(np.sum((r < AA_CELL_RANGE[0]) | (r > AA_CELL_RANGE[1])))
    frac = outside / r.size
    ok_med = AA_MEDIAN_RANGE[0] <= med <= AA_MEDIAN_RANGE[1]
    ok_frac = frac <= AA_MAX_OUTSIDE
    return {
        "verdict": "PASS" if ok_med and ok_frac else "INCONCLUSIVE",
        "cells": int(r.size),
        "median_ratio": med,
        "cells_outside": outside,
        "fraction_outside": frac,
        "median_in_range": ok_med,
        "fraction_ok": ok_frac,
    }


def gate_report_accepts(report_path: Path, suite: str, chunk: int, attempt: int) -> tuple[bool, str]:
    """An external isolation gate's report (a JSON object) accepts an attempt when its `verdict` is
    CLEAN; when it also records the process's `exit` that must be 0, and when it records the
    command (`cmd`) that must be this very chunk and attempt."""
    if not report_path.exists():
        return False, f"no isolation report ({report_path.name})"
    try:
        rep = json.loads(report_path.read_text())
    except ValueError:
        return False, "unreadable isolation report"
    if not isinstance(rep, dict):
        return False, "unreadable isolation report"
    if "cmd" in rep and f"--suite {suite} --chunk {chunk} --attempt {attempt}" not in str(rep["cmd"]):
        return False, "isolation report is for another command"
    if rep.get("verdict") != "CLEAN":
        return False, f"verdict {rep.get('verdict')}: " + "; ".join(rep.get("reasons", []))
    if "exit" in rep and rep["exit"] != 0:
        return False, f"exit {rep['exit']}"
    return True, "CLEAN (isolation gate)"


def isolation_accepts(chunk: dict, suite: str, k: int, attempt: int) -> tuple[bool, str]:
    """The isolation verdict of a complete attempt (its `chunk.json`): with an external gate, the
    gate's report; without one, the attempt's own self-check (benchlib/isolation.py). Attempts
    recorded before the isolation record existed (2026-11-29) name the gate's report as `report`."""
    from benchlib import layout

    iso = chunk.get("isolation")
    if iso is None and chunk.get("report"):
        iso = {"gate": "external (recorded before the isolation record)", "gate_report": chunk["report"]}
    if not iso:
        return False, "no isolation record"
    if iso.get("gate"):
        if not iso.get("gate_report"):
            return False, "isolation gate without a report path"
        return gate_report_accepts(layout.resolve_recorded(iso["gate_report"]), suite, k, attempt)
    sc = iso.get("self_check") or {}
    if sc.get("verdict") == "CLEAN":
        return True, "CLEAN (self-check)"
    return False, f"self-check {sc.get('verdict')}: " + "; ".join(sc.get("reasons", []))


def ratio(a: float, b: float) -> float:
    return b / a if a > 0 and math.isfinite(a) and math.isfinite(b) else math.nan
