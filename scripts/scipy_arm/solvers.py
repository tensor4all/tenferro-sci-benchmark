"""The SciPy arm (and baryrat, when it imports) of the minimize and interpolate suites.

    uv run --project scripts/scipy_arm python -I scripts/scipy_arm/solvers.py <suite> <input.json>

Reads the input written by scripts/solver_suite.py and prints one JSON row per line, like
src/solvers. The objectives are Python, so a `minimize` time includes the Python callbacks."""

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import scipy
from scipy.interpolate import AAA
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchlib.solver_metrics import projected_gradient_norm_inf  # noqa: E402

try:
    import baryrat
except ImportError:
    baryrat = None


def sample(f, t):
    """ns per call of `f` (protocol §6): time-based priming, then repetitions."""
    end = time.perf_counter() + t["prime_ms"] / 1e3
    while time.perf_counter() < end:
        f()
    out = []
    for _ in range(t["reps"]):
        start, calls = time.perf_counter(), 0
        while calls == 0 or time.perf_counter() - start < t["min_rep_ms"] / 1e3:
            f()
            calls += 1
        out.append((time.perf_counter() - start) * 1e9 / calls)
    return out


def objective(item):
    """x -> (f, gradient), as tsci-optimize's reference tests define them."""
    name = item["objective"]
    a = np.array([float(v) for v in item["A"]])
    b = np.array([float(v) for v in item["b"]])
    if name in ("rosen2", "rosen5"):
        def f(x):
            t, u = x[1:] - x[:-1] ** 2, 1.0 - x[:-1]
            g = np.zeros_like(x)
            g[:-1] += -400.0 * x[:-1] * t - 2.0 * u
            g[1:] += 200.0 * t
            return float(np.sum(100.0 * t * t + u * u)), g
    elif name == "himmelblau":
        def f(x):
            p, q = x[0] ** 2 + x[1] - 11.0, x[0] + x[1] ** 2 - 7.0
            return p * p + q * q, np.array([4 * p * x[0] + 2 * q, 2 * p + 4 * q * x[1]])
    elif name == "beale":
        def f(x):
            v, g0, g1 = 0.0, 0.0, 0.0
            for k, c in enumerate((1.5, 2.25, 2.625), 1):
                r = c - x[0] * (1.0 - x[1] ** k)
                v += r * r
                g0 += 2 * r * -(1.0 - x[1] ** k)
                g1 += 2 * r * (x[0] * k * x[1] ** (k - 1))
            return v, np.array([g0, g1])
    elif name == "powell":
        def f(x):
            v = ((x[0] + 10 * x[1]) ** 2 + 5 * (x[2] - x[3]) ** 2 + (x[1] - 2 * x[2]) ** 4
                 + 10 * (x[0] - x[3]) ** 4)
            g = np.array([2 * (x[0] + 10 * x[1]) + 40 * (x[0] - x[3]) ** 3,
                          20 * (x[0] + 10 * x[1]) + 4 * (x[1] - 2 * x[2]) ** 3,
                          10 * (x[2] - x[3]) - 8 * (x[1] - 2 * x[2]) ** 3,
                          -10 * (x[2] - x[3]) - 40 * (x[0] - x[3]) ** 3])
            return v, g
    elif name == "shifted_square":
        def f(x):
            d = x - b
            return 0.5 * float(d @ d), d
    else:
        m = a.reshape(len(b), len(b))

        def f(x):
            ax = m @ x
            return 0.5 * float(x @ ax) - float(b @ x), ax - b
    return f


def run_minimize(data):
    for item in data["items"]:
        f, method = objective(item), item["method"]
        x0 = np.array([float(v) for v in item["x0"]])
        options = {"gtol": item["gtol"], "maxiter": item["maxiter"]}
        kw = {}
        if method == "L-BFGS-B":
            options.update(ftol=0.0, maxcor=10, maxls=20, maxfun=item["maxfun"])
            kw["bounds"] = item["bounds"]

        def solve():
            return minimize(f, x0, jac=True, method=method, options=options, **kw)

        r = solve()
        v, g = f(r.x)
        row = {"arm": "scipy", "id": item["id"], "method": method, "nit": int(r.nit),
               "nfev": int(r.nfev), "njev": int(r.njev), "f": float(v),
               "gnorm_inf": float(np.max(np.abs(g))), "termination": str(r.message),
               "solve_ns": sample(solve, data["timing"])}
        if item.get("bounds") is not None:
            row["gnorm_projected_inf"] = float(projected_gradient_norm_inf(
                r.x.tolist(), g.tolist(), item["bounds"]))
        print(json.dumps(row))


def vector(item, key):
    re = np.array([float(v) for v in item[key + "_re"]])
    if item["dtype"] != "complex":
        return re
    return re + 1j * np.array([float(v) for v in item[key + "_im"]])


def run_interpolate(data):
    warnings.simplefilter("ignore")  # "failed to converge" and doublet notices of SciPy's AAA
    for item in data["items"]:
        x, y, z = (vector(item, k) for k in "xyz")
        kw = {"rtol": item["rtol"], "max_terms": item["max_terms"]}
        scipy_kw = dict(kw, clean_up=item["clean_up"], clean_up_tol=item["clean_up_tol"])
        arms = [("scipy", lambda: AAA(x, y, **scipy_kw), lambda r: len(r.support_points))]
        if baryrat is not None:
            tol = item["rtol"] if item["rtol"] is not None else 1e-13
            arms.append(("baryrat", lambda: baryrat.aaa(x, y, tol=tol, mmax=item["max_terms"]),
                         lambda r: len(r.nodes)))
        for arm, fit, terms in arms:
            r = fit()
            v = r(x)
            ok = np.isfinite(y)
            print(json.dumps({"arm": arm, "id": item["id"], "samples": len(x), "eval_points": len(z),
                              "terms": terms(r), "max_error": float(np.max(np.abs(v - y)[ok])),
                              "fit_ns": sample(fit, data["timing"]),
                              "eval_ns_per_point": [s / len(z) for s in sample(lambda: r(z), data["timing"])]}))


if __name__ == "__main__":
    data = json.load(open(sys.argv[2]))
    print(json.dumps({"versions": {"scipy": scipy.__version__, "numpy": np.__version__,
                                   "baryrat": getattr(baryrat, "__version__", None) if baryrat else None}}))
    {"minimize": run_minimize, "interpolate": run_interpolate}[sys.argv[1]](data)
