"""Metrics shared by the solver arms (scripts/scipy_arm/solvers.py) and the suite tests."""

from __future__ import annotations


def projected_gradient_norm_inf(x: list[float], g: list[float], bounds=None) -> float:
    """The infinity norm of L-BFGS-B's projected gradient at `x` (None endpoints are unbounded).

    As in the solvers' stopping tests (tsci-optimize's lbfgsb and SciPy 1.16.3), a positive
    component is clipped by the distance to the lower bound, a negative component by the distance
    to the upper bound, and a fixed coordinate (lower == upper) is zero.
    """
    if len(x) != len(g):
        raise ValueError("x and g must have the same length")
    if bounds is None:
        return max((abs(v) for v in g), default=0.0)
    if len(bounds) != len(x):
        raise ValueError("x and bounds must have the same length")
    norm = 0.0
    for xi, gi, (lo, hi) in zip(x, g, bounds):
        if lo is not None and hi is not None and lo == hi:
            projected = 0.0
        elif gi > 0.0:
            projected = min(gi, xi - lo) if lo is not None else gi
        elif gi < 0.0:
            projected = max(gi, xi - hi) if hi is not None else gi
        else:
            projected = 0.0
        norm = max(norm, abs(projected))
    return norm
