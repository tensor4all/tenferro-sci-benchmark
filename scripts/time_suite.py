"""The timing suite of docs/protocol.md §6: plan the cells, run them chunk by chunk on one
isolated CPU (docs/timing-policy.md), check every timed output against `eval` bit for bit.

Subcommands (from the repository root; every Python call is `uv run --python 3.12 python -I`):

    # 1. plan (reads the eval outputs: heavy I/O, no timing). The run directory is new:
    #    data/results/<profile>/cpu/timing/<UTC YYYYMMDD_HHMMSS> (scripts/new_run.py prints one)
    uv run --python 3.12 python -I scripts/time_suite.py plan --run <timing run> \
        --eval-run data/results/<profile>/cpu/accuracy/<timestamp> [--cost-from DIR]
    # 2. the commands of a suite (A or B), one per chunk still without a valid attempt, each pinned
    #    to the isolated CPU N (or wrapped in an external isolation gate: --wrap, --gate)
    uv run --python 3.12 python -I scripts/time_suite.py commands --run <timing run> --suite A --cpu N
    # 3. what each printed command runs: one chunk, pinned to one CPU
    taskset -c N uv run --python 3.12 python -I scripts/time_suite.py run --run <timing run> --suite A --chunk 7 --attempt 1
    # 4. progress
    uv run --python 3.12 python -I scripts/time_suite.py status --run <timing run>
    # dry run (no measurement; tiny settings, several workers; numbers are a cost estimate only)
    uv run --python 3.12 python -I scripts/time_suite.py run \
        --run <scratch-run> --suite DRY --chunk all --dry --workers 6 \
        --prime-ms 20 --reps 3 --min-rep-ms 10

**Cells.** A cell is (arm, function, order, type, regime, mode). The regimes and their arrays are
`data/instances/timing-arrays.json` (scripts/gen_timing_arrays.py, rule in scripts/benchlib/regimes.py). Every arm
that has an `eval` output on R for the (function, order, type) in the eval run gets every regime,
in both modes, except SciPy (throughput only: §6 times it as one ufunc call per array).
`--orders`, `--latency mixed` and `--min-band-points` select a smaller cell list (an open
decision of workstream H, see docs/worklogs/2026-11-29-workstream-h-timing-infrastructure.md).

**Check.** The expected hash of a cell is the SHA-256 of the eval run's output on R at the
array's R indices (`benchlib.regimes.expected_sha256`), recorded in the plan with the output file
it came from (its real path behind the eval run's links), that file's SHA-256, the manifest that
recorded it and the binary SHA-256 that manifest gives for the arm. A cell whose
`outputs_sha256` differs is kept in the raw data and marked `discarded` (§6).

**Exceptions** (each decided here, listed in the plan):

* `DROP_STATUS`: arms whose timed loop cannot pass an input with an out-of-band error. Julia
  throws (`DomainError`, `AmosException`) and the timed loops do not catch (workstream D), and
  a Rust entry without `status` that has status-1 points in `eval` panicked there (`panic =
  "abort"`). For these, the inputs of the array whose `eval` status is 1 are left out (the cell's
  array is the shared one minus those, written to `<run>/arrays/<arm>/`, with its own indices and
  expected hash); a cell with no input left is not timed. GSL `kn`/`yn` are treated the same way:
  their status-1 values are uninitialised memory that changes from run to run (workstream C,
  decision 12), so no hash over them is reproducible.
* `NONREPRODUCIBLE`: `scirs2-special` `spence` keeps a global cache keyed by x rounded to three
  decimals (workstream B), and Boost.Math's Lambert W on `float128` and `cpp_double_double` fixes
  its Halley stopping tolerance in a function-local `static` from the first input of the process
  (`lambert_w.hpp:132`), so their outputs depend on the evaluation history. These cells are run
  and kept; a cell whose hash still matches counts, one that differs is marked `known` and
  discarded like any differing cell, with this reason.
* An (arm, function, order, type) without an eval output on R (mpfr106 `yn` n = 500, 1000;
  boost-cpp_double_double `expn` n >= 2: skipped in the eval runs as infeasible) cannot be
  checked, so it is not timed; the plan lists it.

**Chunks.** The cells are ordered deterministically: by function (the order of
`benchlib.functions.FUNCS`), order, type, regime and mode, and within that group by arm, with the
arm list rotated by one position per group, so that consecutive cells are different arms on the
same array and no arm sits at a fixed place in the suite. The list is then cut into chunks of about
`--chunk-minutes` of estimated wall time; each chunk is one process pinned to the isolated CPU, so
the machine can be used between chunks. The estimate per cell is the arm's process start
plus the priming (whole passes until `prime_ms`) plus `reps` repetitions of whole passes reaching
`min_rep_ms`, with the pass time from a dry run (`--cost-from`) or a default per arm.

**Commit.** The plan records its campaign commit (clean). A formal `run` needs a clean checkout
whose measured code (`CODE_PATHS`: this script, scripts/benchlib, the arrays and inputs manifests,
the arms' sources, pins) is the same as at that commit, so committing the worklog or finished chunks in between does
not invalidate the plan; the binaries and arrays are also checked by SHA-256 against the plan.

**Isolation.** A formal `run` refuses to start unless its affinity mask holds exactly one CPU
(`os.sched_getaffinity`), and, without an external gate, unless that CPU, its SMT siblings and the
rest of the machine are quiet (benchlib/isolation.py). It records in `chunk.json` the CPU, its
siblings and its own isolation self-check over the chunk (quiet window before and after; foreign
time on the CPU, sibling and other CPUs during the chunk), with the verdict CLEAN or CONTAMINATED.
A host with an external isolation gate names it (`--isolation-gate NAME` or $TIMING_ISOLATION_GATE)
and passes the path the gate writes its report to (`--isolation-report`); that report's verdict
is then the one that counts (docs/timing-policy.md).

**Attempts.** Each run of a chunk is an attempt (`<run>/suite-<S>/chunk-<KKK>/attempt-<N>/`, one
JSON per cell and `chunk.json`); a gate's report goes to `<run>/suite-<S>/reports/`. An attempt is
never overwritten. scripts/analyze_timing.py uses, per chunk, the latest attempt that is complete
(every cell present, `chunk.json` complete) and whose isolation verdict is CLEAN (the gate's report
CLEAN, for this very chunk and attempt, exit 0; or, without a gate, the self-check CLEAN); a
CONTAMINATED chunk is simply run again (a new attempt) and the suite stays valid; only an
INCONCLUSIVE A/A reruns a whole suite.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import isolation, layout, meta, regimes, runrecord  # noqa: E402
from benchlib.functions import FUNCS, ORDERS  # noqa: E402

FORMAL = {"prime_ms": 500.0, "reps": 15, "min_rep_ms": 200.0}
ARRAYS_MANIFEST = layout.TIMING_ARRAYS_MANIFEST

JULIA_ARMS = ("julia-specialfunctions", "julia-bessels", "julia-lambertw")
DROP_STATUS = {arm: "a library error is an exception, which ends `time` (Julia timed loops do not catch; workstream D)"
               for arm in JULIA_ARMS}
GSL_UNINIT = ("status-1 inputs on GSL's small-x overflow path (n >= 2, x <= 5, -n ln(x/2) + ln((n-1)!) > "
              "GSL_LOG_DBL_MAX - 3: specfunc/bessel_Kn.c:54, bessel_Yn.c:51), whose value is uninitialised memory "
              "that changes between runs (workstream C, decision 12)")
DROP_STATUS_FUNCS = {("gsl", "kn"): GSL_UNINIT, ("gsl", "yn"): GSL_UNINIT}
GSL_LOG_DBL_MAX = 7.0978271289338397e02
RUST_PANIC_REASON = "status-1 points of a non-status Rust entry are panics, which abort `time` (panic = \"abort\")"
BOOST_LAMBERTW = ("Boost.Math lambert_w.hpp:132 `static const T max_diff = root_epsilon<T>() * fabs(w_est)`: the Halley "
                  "stopping tolerance is fixed by the first input the process evaluates, so outputs depend on the "
                  "evaluation history (multiprecision types; found by the workstream H dry run)")
NONREPRODUCIBLE = {
    ("scirs2-special", "spence"): "global cache keyed by x rounded to 3 decimals: outputs depend on the evaluation history (workstream B)",
    **{(arm, f): BOOST_LAMBERTW for arm in ("boost-float128", "boost-cpp_double_double") for f in ("lambertw0", "lambertwm1")},
}
THROUGHPUT_ONLY = {"scipy": "§6: SciPy is timed as one ufunc call over the array; a latency chain would time Python's dispatch"}
# Process start, seconds, when no dry run is given (measured order of magnitude on this host).
DEFAULT_OVERHEAD = {"scipy": 0.5, **{a: 0.7 for a in JULIA_ARMS}}
DEFAULT_PASS_NS = {"f64": 100.0, "df64": 1000.0}
SLOW_PASS_NS = {"arb106": 50_000.0, "mpfr106": 50_000.0, "boost-cpp_double_double": 5_000.0}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def rel(p: Path) -> str:
    p = Path(p).resolve()
    try:
        return str(p.relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


def absp(s: str) -> Path:
    p = Path(s)
    return p if p.is_absolute() else ROOT / p


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1) + "\n")
    tmp.replace(path)


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def cell_id(arm: str, stem: str, regime: str, mode: str) -> str:
    return f"{arm}.{stem}.{regime}.{mode}"


def stem_parts(st: str) -> tuple[str, int | None, str]:
    m = re.fullmatch(r"([a-z0-9_]+)(?:\.n(\d+))?\.(f64|df64)", st)
    if not m:
        raise ValueError(st)
    return m.group(1), None if m.group(2) is None else int(m.group(2)), m.group(3)


def est_cell_s(pass_ms: float, overhead_s: float, s: dict) -> float:
    """Wall time of one `time` call: start, priming in whole passes until prime_ms, then reps
    repetitions of the whole number of passes that reaches min_rep_ms."""
    pass_ms = max(pass_ms, 1e-6)
    prime = max(1, math.ceil(s["prime_ms"] / pass_ms)) * pass_ms
    rep = max(1, math.ceil(s["min_rep_ms"] / pass_ms)) * pass_ms
    return overhead_s + (prime + s["reps"] * rep) / 1e3


# ---------------------------------------------------------------------------
# eval provenance
# ---------------------------------------------------------------------------


class EvalIndex:
    """Finds, for an eval output file (behind the eval run's links), the manifest that recorded
    it, by SHA-256, and the arm's binary SHA-256 in that manifest."""

    def __init__(self) -> None:
        self._manifests: dict[Path, list[tuple[str, dict]]] = {}

    def _load(self, run_dir: Path) -> list[tuple[str, dict]]:
        if run_dir not in self._manifests:
            self._manifests[run_dir] = [(p.name, json.loads(p.read_text())) for p in sorted(run_dir.glob("manifest*.json"))]
        return self._manifests[run_dir]

    def locate(self, real: Path, arm: str, stem: str, sha: str, binary_sha: str) -> dict:
        """Every manifest of the output's run that recorded this output; the one whose binary is
        the current binary is preferred (identical outputs of several pins are recorded by
        several manifests, for example the f64 `specials` outputs of every pin)."""
        parts = real.parts
        # <run>/<eval-dir>/<arm>/R/<stem>.out
        run_dir = Path(*parts[:-4])
        hits = []
        for name, m in self._load(run_dir):
            for f in m.get("files", []):
                if f.get("arm") == arm and f.get("set") == "R" and f.get("stem") == stem and f.get("output_sha256") == sha:
                    hits.append((name, m.get("arms", {}).get(arm, {}).get("binary_sha256")))
        if not hits:
            return {"run": rel(run_dir), "manifest": None, "binary_sha256": None}
        name, b = next((h for h in hits if h[1] == binary_sha), hits[0])
        return {"run": rel(run_dir), "manifest": name, "binary_sha256": b, "recorded_by": [h[0] for h in hits]}


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------


def arm_list(exe: Path) -> list[dict]:
    out = subprocess.run([str(exe), "list"], capture_output=True, text=True, check=True).stdout
    return [json.loads(l) for l in out.splitlines() if l.strip()]


def drop_reason(arm: str, function: str, entry: dict, harness: str) -> str | None:
    if arm in DROP_STATUS:
        return DROP_STATUS[arm]
    if (arm, function) in DROP_STATUS_FUNCS:
        return DROP_STATUS_FUNCS[(arm, function)]
    if harness == "rust" and not entry.get("status"):
        return RUST_PANIC_REASON
    return None


def gsl_small_x_overflow(n: int | None, x: np.ndarray) -> np.ndarray:
    """Where GSL's bessel_Kn_scaled_small_x / bessel_Yn_small_x return before setting the value:
    n >= 2, x <= 5, ln_pre1 = -n ln(x/2) + ln((n-1)!) > GSL_LOG_DBL_MAX - 3 (1e-6 slack for the
    rounding of C's log and GSL's lnfact)."""
    if n is None or n < 2:
        return np.zeros(x.shape, dtype=bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        ln_pre1 = -n * np.log(0.5 * x) + math.lgamma(n)
    return (x > 0) & (x <= 5.0) & (ln_pre1 > GSL_LOG_DBL_MAX - 3.0 - 1e-6)


def drop_mask(arm: str, function: str, n: int | None, ty: str, st: str, ix: np.ndarray, status: np.ndarray) -> np.ndarray:
    """1 where the array's input is left out for this arm (see DROP_STATUS, DROP_STATUS_FUNCS)."""
    bad = status[ix] != 0
    if (arm, function) in DROP_STATUS_FUNCS:
        x = np.fromfile(layout.INPUT_DATA / "R" / f"{st}.bin", dtype="<f8")
        x = regimes.hi_words(x, ty)[ix]
        bad &= gsl_small_x_overflow(n, x)
    return bad.astype(np.uint8)


def harness_of(arm: str) -> str:
    return layout.harness_of(arm)


def load_costs(cost_dir: Path | None, settings: dict) -> tuple[dict, dict]:
    """Pass time (ms) per cell id and process overhead (s) per arm, from a dry run's cells."""
    if cost_dir is None:
        return {}, {}
    pass_ms, over = {}, {}
    for p in cost_dir.rglob("*.json"):
        if p.name in ("chunk.json",) or "reports" in p.parts:
            continue
        try:
            c = json.loads(p.read_text())
        except ValueError:
            continue
        r = c.get("result")
        if not r or "ns_per_call" not in r:
            continue
        pts = r.get("points") or c["points"]
        pass_ms[c["id"]] = float(np.median(r["ns_per_call"])) * pts / 1e6
        inproc = (r.get("prime_ms_actual", 0.0) + sum(r.get("rep_ms", []))) / 1e3
        over.setdefault(c["arm"], []).append(max(0.0, c["wall_s"] - inproc))
    return pass_ms, {a: float(np.median(v)) for a, v in over.items()}


def order_cells(cells: list[dict]) -> list[dict]:
    fnum = {f: i for i, f in enumerate(FUNCS)}

    def regime_key(r: str) -> tuple:
        return (1, 0) if r == regimes.MIXED else (0, int(r[1:]))

    groups: dict[tuple, list[dict]] = {}
    for c in cells:
        k = (fnum[c["function"]], -1 if c["order"] is None else c["order"], c["type"], regime_key(c["regime"]), c["mode"] != "throughput")
        groups.setdefault(k, []).append(c)
    out = []
    for g, k in enumerate(sorted(groups)):
        cs = sorted(groups[k], key=lambda c: c["arm"])
        r = g % len(cs)
        out += cs[r:] + cs[:r]
    return out


def cut_chunks(cells: list[dict], target_s: float) -> list[dict]:
    chunks, cur, acc = [], [], 0.0
    for c in cells:
        if cur and acc + c["est_s"] > target_s:
            chunks.append((cur, acc))
            cur, acc = [], 0.0
        cur.append(c)
        acc += c["est_s"]
    if cur:
        chunks.append((cur, acc))
    out = []
    for k, (cs, acc) in enumerate(chunks):
        for c in cs:
            c["chunk"] = k
        out.append({"chunk": k, "cells": len(cs), "est_s": round(acc, 1), "arms": sorted({c["arm"] for c in cs})})
    return out


SUITE_FILE = layout.BENCHMARKS / "cpu" / "timing.yaml"


def suite_selection(args) -> dict:
    """The cell list of the suite declaration (benchmarks/cpu/timing.yaml), with any command-line
    override listed (an override makes a plan that is not the declared suite)."""
    import yaml

    path = Path(args.suite_file)
    doc = yaml.safe_load(path.read_text())
    cells, defaults = doc["cells"], doc.get("defaults", {})
    sel = {"file": layout.rel(path), "sha256": meta.sha256_file(path), "orders": [int(n) for n in cells["orders"]],
           "latency": "mixed" if cells.get("latency_regimes") == "mixed" else "all",
           "min_band_points": int(cells.get("min_band_points", 1)), "chunk_minutes": float(defaults.get("chunk_minutes", 15)),
           "arms_not_timed": dict(cells.get("arms_not_timed") or {}), "arms": None, "overrides": {}}
    if not set(sel["orders"]) <= set(ORDERS):
        sys.exit(f"{path}: orders {sorted(set(sel['orders']) - set(ORDERS))} are not campaign orders")
    for opt, key, conv in (("orders", "orders", lambda v: [int(n) for n in v.split(",")]), ("latency", "latency", str),
                           ("min_band_points", "min_band_points", int), ("chunk_minutes", "chunk_minutes", float),
                           ("arms", "arms", lambda v: v.split(","))):
        v = getattr(args, opt, None)
        if v is not None:
            sel[key] = conv(v)
            sel["overrides"][key] = sel[key]
    return sel


def cmd_plan(args) -> int:
    run = absp(args.run)
    eval_run = absp(args.eval_run)
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        sys.exit("refusing to plan on a checkout with uncommitted changes (the plan names the commit)")
    am = json.loads(ARRAYS_MANIFEST.read_text())
    if am["measured_pin"] != meta.measured_pin():
        sys.exit("data/instances/timing-arrays.json is for another pin; regenerate it")
    settings = dict(FORMAL)
    suite = suite_selection(args)
    orders = set(suite["orders"])
    arms_sel = suite["arms"] or sorted(p.name for p in (eval_run / "eval").iterdir()
                                       if p.is_dir() and p.name not in suite["arms_not_timed"])
    pass_costs, overheads = load_costs(absp(args.cost_from) if args.cost_from else None, settings)
    idx = EvalIndex()
    arms: dict[str, dict] = {}
    cells: list[dict] = []
    not_timed: list[dict] = []
    stems = {s["stem"]: s for s in am["stems"]}
    raw_cache: list = [None, None]
    for arm in arms_sel:
        exe = layout.arm_exe(arm)
        listed = arm_list(exe)
        h = harness_of(arm)
        modes = ["throughput"] if arm in THROUGHPUT_ONLY else ["throughput", "latency"]
        arms[arm] = {"binary": rel(exe), "binary_sha256": meta.sha256_file(exe), "harness": h, "modes": modes,
                     "build_info_sha256": meta.sha256_file(layout.arm_build_info(arm))}
        for e in listed:
            f, ty = e["function"], e["type"]
            for n in (ORDERS if FUNCS[f].has_order else (None,)):
                if n is not None and n not in orders:
                    continue
                st = f"{f}.n{n}.{ty}" if n is not None else f"{f}.{ty}"
                out = eval_run / "eval" / arm / "R" / f"{st}.out"
                if not out.exists():
                    not_timed.append({"arm": arm, "stem": st, "reason": f"no eval output on R in {rel(eval_run)} (skipped as infeasible there)"})
                    continue
                real = out.resolve()
                osha = meta.sha256_file(real)
                src = idx.locate(real, arm, st, osha, arms[arm]["binary_sha256"])
                ev = np.fromfile(real, dtype="<f8")
                status = None
                stp = out.with_name(out.name + ".status")
                if stp.exists():
                    status = np.frombuffer(stp.resolve().read_bytes(), dtype=np.uint8)
                dreason = drop_reason(arm, f, e, h)
                for r in stems[st]["regimes"]:
                    if r["r_points"] < suite["min_band_points"] and r["regime"] != regimes.MIXED:
                        continue
                    apath = layout.INPUT_DATA / "T" / st / f"{r['regime']}.bin"
                    ipath = apath.with_suffix(".idx")
                    if sha_bytes(apath.read_bytes()) != r["bin_sha256"] or sha_bytes(ipath.read_bytes()) != r["idx_sha256"]:
                        sys.exit(f"{apath}: differs from data/instances/timing-arrays.json; regenerate the arrays")
                    ix = np.frombuffer(ipath.read_bytes(), dtype="<u4").astype(np.int64)
                    dropped = 0
                    array = rel(apath)
                    keep = None
                    if status is not None and dreason is not None:
                        keep = drop_mask(arm, f, n, ty, st, ix, status) == 0
                    if keep is not None and not keep.all():
                        dropped = int((~keep).sum())
                        ix = ix[keep]
                        if len(ix) == 0:
                            not_timed.append({"arm": arm, "stem": st, "regime": r["regime"],
                                              "reason": f"every input of the array is left out ({dreason})"})
                            continue
                        if raw_cache[0] != st:
                            raw_cache[:] = [st, np.fromfile(layout.INPUT_DATA / "R" / f"{st}.bin", dtype="<f8")]
                        raw = raw_cache[1]
                        vp = run / "arrays" / arm / st / f"{r['regime']}.bin"
                        vp.parent.mkdir(parents=True, exist_ok=True)
                        vp.write_bytes(regimes.gather(raw, ty, ix).astype("<f8").tobytes())
                        vp.with_suffix(".idx").write_bytes(ix.astype("<u4").tobytes())
                        array = rel(vp)
                    exp = regimes.expected_sha256(ev, ty, ix)
                    abytes = absp(array).read_bytes()
                    for mode in modes:
                        if mode == "latency" and suite["latency"] == "mixed" and r["regime"] != regimes.MIXED:
                            continue
                        cid = cell_id(arm, st, r["regime"], mode)
                        pts = len(ix)
                        pms = pass_costs.get(cid)
                        if pms is None:
                            ns = SLOW_PASS_NS.get(arm, DEFAULT_PASS_NS[ty])
                            pms = ns * pts / 1e6
                        ov = overheads.get(arm, DEFAULT_OVERHEAD.get(arm, 0.05))
                        cell = {
                            "id": cid, "arm": arm, "function": f, "order": n, "type": ty, "stem": st,
                            "regime": r["regime"], "label": r["label"], "mode": mode,
                            "array": array, "array_sha256": sha_bytes(abytes), "points": pts,
                            "distinct": int(len(np.unique(ix))), "r_points": r["r_points"],
                            "dropped": dropped, "drop_reason": dreason if dropped else None,
                            "expected_sha256": exp,
                            "eval_output": rel(real), "eval_output_sha256": osha,
                            "eval_source": src,
                            "binary_matches_eval": src["binary_sha256"] == arms[arm]["binary_sha256"] if src["binary_sha256"] else None,
                            "exception": ({"kind": "nonreproducible", "reason": NONREPRODUCIBLE[(arm, f)]}
                                          if (arm, f) in NONREPRODUCIBLE else None),
                            "pass_ms_est": pms, "pass_from_dry_run": cid in pass_costs,
                            "est_s": round(est_cell_s(pms, ov, settings), 3),
                        }
                        cells.append(cell)
    cells = order_cells(cells)
    chunks = cut_chunks(cells, suite["chunk_minutes"] * 60.0)
    total = sum(c["est_s"] for c in cells)
    plan = {
        "kind": "timing plan (docs/protocol.md §6)",
        "protocol_version": meta.PROTOCOL_VERSION,
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "eval_run": rel(eval_run),
        "arrays_manifest_sha256": meta.sha256_file(ARRAYS_MANIFEST),
        "settings": settings,
        "isolation": {"policy": "docs/timing-policy.md", "requirement": "each chunk pinned to one CPU, its SMT siblings idle, "
                      "the machine quiet; an attempt counts only with a CLEAN isolation verdict"},
        "suite_file": suite["file"], "suite_file_sha256": suite["sha256"],
        "selection": {"arms": arms_sel, "orders": sorted(orders), "min_band_points": suite["min_band_points"],
                      "latency": "all regimes" if suite["latency"] == "all" else "mixed regime only",
                      "arms_not_timed": suite["arms_not_timed"], "overrides": suite["overrides"]},
        "cost_from": args.cost_from,
        "chunk_minutes": suite["chunk_minutes"],
        "arms": arms,
        "exceptions": {"drop_status_arms": DROP_STATUS, "drop_status_functions": {f"{a}/{f}": r for (a, f), r in DROP_STATUS_FUNCS.items()},
                       "rust_panics": RUST_PANIC_REASON,
                       "nonreproducible": {f"{a}/{f}": r for (a, f), r in NONREPRODUCIBLE.items()},
                       "throughput_only": THROUGHPUT_ONLY},
        "cells": cells,
        "not_timed": not_timed,
        "chunks": chunks,
        "estimate": {"cells": len(cells), "suite_s": round(total, 1), "suite_h": round(total / 3600, 2),
                     "chunks": len(chunks), "both_suites_h": round(2 * total / 3600, 2),
                     "cells_with_dry_run_cost": sum(1 for c in cells if c["pass_from_dry_run"]),
                     "by_arm_h": {a: round(sum(c["est_s"] for c in cells if c["arm"] == a) / 3600, 3) for a in sorted(arms)},
                     "largest_cells": [{"id": c["id"], "est_s": c["est_s"]} for c in sorted(cells, key=lambda c: -c["est_s"])[:10]],
                     "largest_chunk_s": max((ch["est_s"] for ch in chunks), default=0.0)},
    }
    write_json(run / "plan.json", plan)
    try:
        record = runrecord.base_record(run, kind="timing: formal run (protocol §6): the plan, the attempts, the analysis")
    except SystemExit:
        record = None  # a scratch plan outside data/results (dry runs, tests): no run.yaml
    if record is not None:
        record.update({
            "eval_run": rel(eval_run), "plan": "plan.json", "plan_sha256": meta.sha256_file(run / "plan.json"),
            "estimate": {k: plan["estimate"][k] for k in ("cells", "chunks", "suite_h", "both_suites_h")},
            "isolation": {"policy": "docs/timing-policy.md",
                          "record": "per attempt: suite-<S>/chunk-<KKK>/attempt-<N>/chunk.json `isolation` (the CPU, its SMT "
                                    "siblings, the gate and its report if one was used, the self-check); a gate's report in "
                                    "suite-<S>/reports/chunk-<KKK>.attempt-<N>.json"},
            "attempts": "suite-A/, suite-B/ (committed; never overwritten)",
        })
        runrecord.write_run_yaml(run, record)
    for s in ("A", "B"):
        (run / f"suite-{s}" / "reports").mkdir(parents=True, exist_ok=True)
    e = plan["estimate"]
    print(f"{e['cells']} cells, {len(not_timed)} not timed, {e['chunks']} chunks; estimated {e['suite_h']} h per suite, "
          f"{e['both_suites_h']} h for A + B ({e['cells_with_dry_run_cost']} cells costed from a dry run); wrote {rel(run / 'plan.json')}")
    mism = sorted({c["arm"] for c in plan["cells"] if c["binary_matches_eval"] is False})
    if mism:
        print(f"WARNING: binary differs from the one the eval manifest recorded: {', '.join(mism)}")
    return 0


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


# What a chunk's measurement depends on: later commits that touch none of these (the worklog, the
# committed plan or results of earlier chunks) leave a plan valid.
CODE_PATHS = ("scripts/time_suite.py", "scripts/benchlib", "data/instances/timing-arrays.json", "data/instances/manifest.json",
              "src", "cpp", "scripts/julia", "scripts/scipy_arm", "pins")


def same_code(commit: str) -> bool:
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--quiet", commit, "HEAD", "--", *CODE_PATHS])
    return r.returncode == 0


def time_argv(plan: dict, c: dict, s: dict) -> list[str]:
    exe = absp(plan["arms"][c["arm"]]["binary"])
    a = [str(exe), "time", "--function", c["function"], "--type", c["type"], "--input", str(absp(c["array"]))]
    if c["order"] is not None:
        a += ["--order", str(c["order"])]
    a += ["--mode", c["mode"], "--prime-ms", f"{s['prime_ms']:g}", "--reps", str(s["reps"]), "--min-rep-ms", f"{s['min_rep_ms']:g}"]
    return a


def check(c: dict, result: dict | None) -> str:
    """ok, differs, known (a documented non-reproducible cell) or failed."""
    if result is None or "outputs_sha256" not in result:
        return "failed"
    if result["outputs_sha256"] == c["expected_sha256"]:
        return "ok"
    return "known" if c.get("exception") else "differs"


def run_cell(plan: dict, c: dict, s: dict, out_dir: Path, timeout: float) -> dict:
    argv = time_argv(plan, c, s)
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    t0 = time.monotonic()
    started = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        code, out, err = "timeout", "", f"killed after {timeout} s"
    wall = time.monotonic() - t0
    result = None
    if code == 0:
        try:
            result = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            result = None
    verdict = check(c, result)
    rec = {
        "id": c["id"], "arm": c["arm"], "stem": c["stem"], "regime": c["regime"], "mode": c["mode"],
        "points": c["points"], "argv": [rel(Path(argv[0]))] + argv[1:7] + [c["array"]] + argv[8:],
        "started": started, "wall_s": round(wall, 4), "exit": code, "stderr": err[-2000:] if err else "",
        "result": result, "expected_sha256": c["expected_sha256"], "check": verdict,
        "discarded": verdict != "ok",
        "discard_reason": {"ok": None, "differs": "outputs differ from eval (§6)",
                           "known": (c.get("exception") or {}).get("reason"), "failed": "time did not complete"}[verdict],
    }
    write_json(out_dir / f"{c['id']}.json", rec)
    return rec


def cmd_run(args) -> int:
    run = absp(args.run)
    plan = json.loads((run / "plan.json").read_text())
    s = dict(plan["settings"])
    if args.dry:
        s.update(prime_ms=args.prime_ms, reps=args.reps, min_rep_ms=args.min_rep_ms)
    else:
        if args.resume:
            sys.exit("--resume is for dry runs; a formal chunk is rerun as a new attempt")
        if args.workers != 1:
            sys.exit("a formal run is sequential")
        cpu = isolation.pinned_cpu()
        if cpu is None:
            sys.exit(f"a formal run is pinned to one isolated CPU (affinity {sorted(os.sched_getaffinity(0))}): "
                     "`taskset -c N ...` or an isolation gate (docs/timing-policy.md); use --dry otherwise")
        state = meta.git_state()
        if (state["dirty"] or plan["campaign"]["dirty"] or not same_code(plan["campaign"]["commit"])) and not args.allow_dirty:
            sys.exit("the checkout must be clean, and the measured code (CODE_PATHS) as at the plan's campaign commit")
        gate = args.isolation_gate or os.environ.get(isolation.GATE_ENV) or None
        if gate and args.isolation_report is None:
            sys.exit(f"--isolation-report (where the isolation gate {gate!r} writes its report) is required with a gate")
    for arm, a in plan["arms"].items():
        if meta.sha256_file(absp(a["binary"])) != a["binary_sha256"]:
            sys.exit(f"{arm}: the binary changed since the plan was made")
    if args.chunk == "all":
        if not args.dry:
            sys.exit("--chunk all is for a dry run")
        cells = plan["cells"]
        label = "all"
    else:
        k = int(args.chunk)
        cells = [c for c in plan["cells"] if c["chunk"] == k]
        label = f"{k:03d}"
    if args.only:
        cells = [c for c in cells if re.search(args.only, c["id"])]
    out_dir = run / f"suite-{args.suite}" / f"chunk-{label}" / f"attempt-{args.attempt}"
    if out_dir.exists() and not args.resume:
        sys.exit(f"{rel(out_dir)} exists: an attempt is never overwritten (next attempt: --attempt {args.attempt + 1})")
    done = {p.stem for p in out_dir.glob("*.json") if p.name != "chunk.json"} if args.resume else set()
    todo = [c for c in cells if c["id"] not in done]
    seen = set()
    for c in todo:
        if c["array"] not in seen:
            if sha_bytes(absp(c["array"]).read_bytes()) != c["array_sha256"]:
                sys.exit(f"{c['array']}: differs from the plan")
            seen.add(c["array"])
    iso = None
    if not args.dry:
        sib = isolation.smt_siblings(cpu)
        pre = isolation.quiet_window(cpu, sib, args.quiet_window)
        if not pre["quiet"] and not gate:
            print(f"the machine is not quiet ({'; '.join(pre['reasons'])}); nothing was run", file=sys.stderr)
            return 75
        iso = {"cpu": cpu, "smt_siblings": sorted(sib), "gate": gate,
               "gate_report": rel(absp(args.isolation_report)) if args.isolation_report else None,
               "verdict_from": "gate report" if gate else "self-check", "pre": pre}
    meta_rec = {
        "suite": args.suite, "chunk": label, "attempt": args.attempt, "dry": args.dry, "settings": s,
        "argv": sys.argv, "campaign": meta.git_state(), "plan_sha256": meta.sha256_file(run / "plan.json"),
        "affinity": sorted(os.sched_getaffinity(0)), "isolation": iso, "host": runrecord.host_record(),
        "started": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cells": [c["id"] for c in cells], "status": "running",
    }
    write_json(out_dir / "chunk.json", meta_rec)
    snap0 = isolation.snapshot()
    t0 = time.monotonic()
    timeout = args.cell_timeout
    if args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            recs = list(ex.map(lambda c: run_cell(plan, c, s, out_dir, timeout), todo))
    else:
        recs = [run_cell(plan, c, s, out_dir, timeout) for c in todo]
    counts: dict[str, int] = {}
    for r in recs:
        counts[r["check"]] = counts.get(r["check"], 0) + 1
    snap1 = isolation.snapshot()
    meta_rec.update(status="complete", finished=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                    wall_s=round(time.monotonic() - t0, 1), checks=counts)
    if iso is not None:
        during = isolation.during(snap0, snap1, iso["cpu"], set(iso["smt_siblings"]))
        post = isolation.quiet_window(iso["cpu"], set(iso["smt_siblings"]), args.quiet_window)
        iso["self_check"] = isolation.verdict(iso.pop("pre"), during, post)
    write_json(out_dir / "chunk.json", meta_rec)
    print(f"suite {args.suite} chunk {label} attempt {args.attempt}: {len(recs)} cells, {counts}"
          + (f"; isolation self-check {iso['self_check']['verdict']}" if iso else ""))
    for r in recs:
        if r["check"] in ("differs", "failed"):
            print(f"{r['check'].upper()} {r['id']} exit={r['exit']} {r['stderr'][:200]}")
    return 0


# ---------------------------------------------------------------------------
# commands, status
# ---------------------------------------------------------------------------


def chunk_attempts(run: Path, suite: str, k: int) -> list[int]:
    d = run / f"suite-{suite}" / f"chunk-{k:03d}"
    nums = {int(p.name.split("-")[1]) for p in d.glob("attempt-*")} if d.exists() else set()
    rep = run / f"suite-{suite}" / "reports"
    nums |= {int(m.group(1)) for p in rep.glob(f"chunk-{k:03d}.attempt-*.json") if (m := re.search(r"attempt-(\d+)", p.name))}
    return sorted(nums)


def report_path(run: Path, suite: str, k: int, attempt: int) -> Path:
    return run / f"suite-{suite}" / "reports" / f"chunk-{k:03d}.attempt-{attempt}.json"


def attempt_state(run: Path, plan: dict, suite: str, k: int, attempt: int, require_isolation: bool = True) -> tuple[bool, str]:
    """Whether an attempt counts: complete (`chunk.json` complete, every cell of the chunk present)
    and its isolation verdict CLEAN (benchlib.timestats.isolation_accepts; not required when
    `require_isolation` is off, for tests and dry runs)."""
    from benchlib.timestats import isolation_accepts

    d = run / f"suite-{suite}" / f"chunk-{k:03d}" / f"attempt-{attempt}"
    cj = d / "chunk.json"
    if not cj.exists():
        rp = report_path(run, suite, k, attempt)
        return False, "no attempt directory" + (" (an isolation report only: the gate did not start it)" if rp.exists() else "")
    chunk = json.loads(cj.read_text())
    if chunk.get("status") != "complete":
        return False, "attempt incomplete"
    want = {c["id"] for c in plan["cells"] if c["chunk"] == k}
    have = {p.stem for p in d.glob("*.json") if p.name != "chunk.json"}
    if not want <= have:
        return False, f"{len(want - have)} cells missing"
    ok, why = isolation_accepts(chunk, suite, k, attempt)
    if not ok and require_isolation:
        return False, why
    return True, why if ok else "complete, no CLEAN isolation verdict (not a measurement)"


def valid_attempt(run: Path, plan: dict, suite: str, k: int) -> int | None:
    for a in reversed(chunk_attempts(run, suite, k)):
        if attempt_state(run, plan, suite, k, a)[0]:
            return a
    return None


def cmd_commands(args) -> int:
    """One command per chunk of the suite still without a valid attempt. Generic form: the chunk
    pinned to the isolated CPU with taskset. With --wrap, the command is wrapped in an external
    isolation gate instead: the template's {report}, {suite}, {chunk}, {n} and {attempt} are
    filled in, and the chunk records the gate (--gate) and the report path."""
    run = absp(args.run)
    plan = json.loads((run / "plan.json").read_text())
    if args.wrap is None and args.cpu is None:
        sys.exit("name the isolated CPU (--cpu N), or an isolation gate's wrapper (--wrap TEMPLATE --gate NAME)")
    if args.wrap is not None and not args.gate:
        sys.exit("--wrap needs --gate NAME (recorded with every attempt)")
    n = len(plan["chunks"])
    uv = shutil.which("uv") or "uv"
    py = f"{uv} run --python 3.12 python -I"
    for ch in plan["chunks"]:
        k = ch["chunk"]
        if valid_attempt(run, plan, args.suite, k) is not None:
            continue
        att = (max(chunk_attempts(run, args.suite, k), default=0)) + 1
        rp = rel(report_path(run, args.suite, k, att))
        inner = f"{py} scripts/time_suite.py run --run {rel(run)} --suite {args.suite} --chunk {k} --attempt {att}"
        if args.wrap is None:
            print(f"taskset -c {args.cpu} {inner}")
        else:
            pre = args.wrap.format(report=rp, suite=args.suite, chunk=k, n=n, attempt=att)
            print(f"{pre} {inner} --isolation-gate {shlex.quote(args.gate)} --isolation-report {rp}")
    return 0


def cmd_status(args) -> int:
    run = absp(args.run)
    plan = json.loads((run / "plan.json").read_text())
    for suite in ("A", "B"):
        good, bad = 0, []
        for ch in plan["chunks"]:
            k = ch["chunk"]
            if valid_attempt(run, plan, suite, k) is not None:
                good += 1
            else:
                atts = chunk_attempts(run, suite, k)
                why = attempt_state(run, plan, suite, k, atts[-1])[1] if atts else "not run"
                bad.append(f"{k}: {why}")
        print(f"suite {suite}: {good}/{len(plan['chunks'])} chunks CLEAN")
        for b in bad[: args.limit]:
            print(f"  chunk {b}")
        if len(bad) > args.limit:
            print(f"  ... {len(bad) - args.limit} more")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--run", required=True)
    p.add_argument("--eval-run", required=True)
    p.add_argument("--suite-file", default=str(SUITE_FILE), help="the suite declaration whose cell list the plan follows")
    p.add_argument("--arms", default=None, help="override: comma-separated arms (default: every arm of the eval run the suite times)")
    p.add_argument("--orders", default=None, help="override: comma-separated orders of kn, yn, expn")
    p.add_argument("--latency", choices=("all", "mixed"), default=None, help="override: latency on every regime or on the mixed array only")
    p.add_argument("--min-band-points", type=int, default=None, help="override: leave out bands with fewer R points")
    p.add_argument("--cost-from", default=None, help="a dry run's suite directory: per-cell pass times and per-arm process start")
    p.add_argument("--chunk-minutes", type=float, default=None, help="override")
    p.add_argument("--allow-dirty", action="store_true", help="dry runs and tests only")
    p.set_defaults(fn=cmd_plan)
    r = sub.add_parser("run")
    r.add_argument("--run", required=True)
    r.add_argument("--suite", required=True)
    r.add_argument("--chunk", required=True)
    r.add_argument("--attempt", type=int, default=1)
    r.add_argument("--isolation-gate", default=None, help=f"name of the external isolation gate (or ${isolation.GATE_ENV})")
    r.add_argument("--isolation-report", default=None, help="where the gate writes its report for this attempt")
    r.add_argument("--quiet-window", type=float, default=isolation.QUIET_WINDOW_S, help="seconds of the quiet check before and after")
    r.add_argument("--dry", action="store_true", help="not a measurement: tiny settings, workers allowed")
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--prime-ms", type=float, default=20.0)
    r.add_argument("--reps", type=int, default=3)
    r.add_argument("--min-rep-ms", type=float, default=10.0)
    r.add_argument("--cell-timeout", type=float, default=3600.0)
    r.add_argument("--only", default=None, help="regex on cell ids (testing)")
    r.add_argument("--resume", action="store_true", help="dry runs: continue an interrupted attempt")
    r.add_argument("--allow-dirty", action="store_true", help="tests only")
    r.set_defaults(fn=cmd_run)
    c = sub.add_parser("commands")
    c.add_argument("--run", required=True)
    c.add_argument("--suite", required=True, choices=("A", "B"))
    c.add_argument("--cpu", type=int, default=None, help="the isolated CPU (generic form: taskset -c CPU)")
    c.add_argument("--wrap", default=None, help="an isolation gate's command prefix; {report} {suite} {chunk} {n} {attempt}")
    c.add_argument("--gate", default=None, help="the gate's name, recorded with each attempt")
    c.set_defaults(fn=cmd_commands)
    s = sub.add_parser("status")
    s.add_argument("--run", required=True)
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(fn=cmd_status)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
