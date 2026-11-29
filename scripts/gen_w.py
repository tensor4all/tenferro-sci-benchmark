"""Generate the input set W of docs/protocol.md §4 (worst-case search) from a scored eval run.

Usage (from the repository root, on a committed checkout, after the arms' R and B outputs exist):

    uv run --python 3.12 python -I scripts/gen_w.py \\
        --eval-root data/results/<profile>/cpu/accuracy/<timestamp>/eval

Definition (fixed before the first W generation whose data is kept; docs/worklogs/2026-11-29-workstream-e-pin-c4f6c2e-set-w.md):

* **Cells.** One per (arm, function, order, type) for which the arm has an `eval` output on R or
  B in `--eval-root` (`<arm>/<set>/<stem>.out`).
* **Seeds.** In each cell, the `SEEDS` = 100 points of R ∪ B with the largest error, the metric of
  §5's main column: f64 the ulp error, Df64 the relative error in units of 2^-106 over the points
  with `|y| >= 2^-969` (the separate group below it is not used). A point is eligible where the
  scorer counts it: the oracle resolved and finite, the arm's result finite (class mismatches are
  counted apart and are not seeds). Ties go to R before B and then to the lower index (a stable
  sort), so the choice is deterministic.
* **Neighbourhood** of a seed, `2 * (KMAX + 1)` = 42 candidates, `k = 0..KMAX` (KMAX = 20) and
  `s = -1, +1`:
  * f64: the input `s * 2^k` representable steps away (the ordinal of the IEEE bit pattern, so
    the steps cross binades and zero like `nextafter`); non-finite results are dropped.
  * Df64: `x + s * 2^k * u` rounded to the nearest normalized double-double, with `x = hi + lo`
    exactly and `u = ulp(hi) * 2^-53` (the unit of the 106-bit significand, `2^(e - 105)` for
    `hi` in the binade `2^e`; `ulp(hi)` is `2^-1074` for subnormal `hi`).
* **One round.** The search evaluates the neighbourhood of every seed once (no re-centring on a
  worse neighbour). Budget: at most 100 * 42 = 4200 candidates per cell.
* **Shared set.** A W file (`data/instances/W/<stem>.bin`) is the union over the arms' cells of
  that (function, order, type), in a fixed order (arms by name, seeds by rank, then `k` and `s`),
  without duplicates and without the points already in R or B of that stem. Every arm that
  provides the function is evaluated on the whole file, so one arm's worst neighbourhoods are
  measured for all. The tags (`W/<stem>.tags.json`) name every (arm, seed, step) that produced
  each point.

The run appends the W files to `data/instances/manifest.json` (replacing earlier W entries) with the
definition, the seed run and the counts under `W`, and writes `data/instances/W/seeds.json` (every
seed: arm, set, index, input, error).

`--union` (a further round on new outputs, workstream F) keeps every point of the existing W file
first, in its order and with its tags, and appends only the new candidates: those in neither the
existing W file nor R or B. The definition of a round is unchanged. The manifest's `W` section is
the new round's, with the earlier sections under `previous` and per file `points_existing`,
`points_new` and `existing_in_rb` (existing W points that are now also in R or B, kept so that W
only grows).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from benchlib import fp, meta, scoring, layout  # noqa: E402
from benchlib.arbref import exact_input  # noqa: E402
from benchlib.functions import CLS_FINITE, file_keys, stem  # noqa: E402

SEEDS = 100
KMAX = 20
DATA = layout.INPUT_DATA


# ---------------------------------------------------------------------------
# Neighbourhoods
# ---------------------------------------------------------------------------


def _ordinal(x: float) -> int:
    b = fp.bits(x)
    return b if b < (1 << 63) else -(b - (1 << 63))


def _from_ordinal(o: int) -> float:
    return fp.from_bits(o) if o >= 0 else fp.from_bits((-o) | (1 << 63))


def steps(kmax: int = KMAX) -> list[tuple[int, int]]:
    """(k, s) in the fixed order of every neighbourhood."""
    return [(k, s) for k in range(kmax + 1) for s in (-1, 1)]


def neighbours_f64(x: float, kmax: int = KMAX) -> list[tuple[float, str]]:
    o = _ordinal(x)
    out = []
    for k, s in steps(kmax):
        p = o + s * (1 << k)
        if abs(p) > _ordinal(fp.MAX):
            continue  # beyond the finite range (inf and NaN patterns)
        out.append((_from_ordinal(p), f"{'+' if s > 0 else '-'}2^{k}"))
    return out


def dd_unit_exp(hi: float) -> int:
    """The exponent of u = ulp(hi) * 2^-53."""
    a = abs(hi)
    if a < fp.MIN_NORMAL:
        return -1074 - 53
    _, e = math.frexp(a)  # a in [2^(e-1), 2^e)
    return (e - 1) - 105


def neighbours_df64(hi: float, lo: float, kmax: int = KMAX) -> list[tuple[tuple[float, float], str]]:
    m, e = exact_input(hi, lo)
    ue = dd_unit_exp(hi)
    out = []
    for k, s in steps(kmax):
        # x + s 2^(k + ue), exactly, then the nearest double-double.
        de = k + ue
        if e <= de:
            ym, ye = m + s * (1 << (de - e)), e
        else:
            ym, ye = (m << (e - de)) + s, de
        h, l = fp.nearest_dd(ym, ye)
        if math.isfinite(h):
            out.append(((h, l), f"dd{'+' if s > 0 else '-'}2^{k}"))
    return out


# ---------------------------------------------------------------------------
# Seeds
# ---------------------------------------------------------------------------


def point_errors(a: np.ndarray, rec: np.ndarray, typ: str) -> np.ndarray:
    """Per-point error of §5's main column; NaN where the scorer does not count the point."""
    n = len(rec)
    e = np.full(n, np.nan)
    if typ == "f64":
        ok = scoring.resolved(rec, "f64")
        both = ok & (scoring.oracle_class(rec, "f64") == CLS_FINITE) & (scoring.value_class(a) == CLS_FINITE)
        e[both] = scoring.f64_ulp_error(a[both], rec[both])
    else:
        hi, lo = a[0::2], a[1::2]
        ok = scoring.resolved(rec, "df64")
        both = ok & (scoring.oracle_class(rec, "df64") == CLS_FINITE) & (scoring.value_class(hi) == CLS_FINITE)
        sel = both & ~(rec["s"] < scoring.DD_LOW_SUBNORMAL_S)
        e[sel] = scoring.dd_rel_error(hi[sel], lo[sel], rec[sel])
    return e


def worst(errs: list[np.ndarray], count: int = SEEDS) -> list[tuple[int, int, float]]:
    """The `count` largest errors over the concatenated arrays as (array, index, error): NaN
    never, ties to the earlier array and the lower index."""
    flat = np.concatenate(errs) if errs else np.empty(0)
    src = np.concatenate([np.full(len(x), i) for i, x in enumerate(errs)]) if errs else np.empty(0, int)
    pos = np.concatenate([np.arange(len(x)) for x in errs]) if errs else np.empty(0, int)
    valid = np.nonzero(~np.isnan(flat))[0]
    order = valid[np.argsort(-flat[valid], kind="stable")][:count]
    return [(int(src[i]), int(pos[i]), float(flat[i])) for i in order]


# ---------------------------------------------------------------------------
# One W file
# ---------------------------------------------------------------------------


def key_of(h: float, l: float, typ: str) -> int:
    return fp.bits(h) if typ == "f64" else (fp.bits(h) << 64) | fp.bits(l)


def build_file(typ: str, seeds: dict[str, list[dict]], existing: set[int], kmax: int = KMAX):
    """The W points of one stem: `seeds[arm]` in rank order, each `{set, index, hi, lo}`.
    Returns (points as (hi, lo), tags, per-arm candidate and new-point counts)."""
    order: list[int] = []
    pts: dict[int, tuple[float, float]] = {}
    tags: dict[int, list[str]] = {}
    counts = {}
    for arm in sorted(seeds):
        cand = new = 0
        for rank, sd in enumerate(seeds[arm]):
            if typ == "f64":
                nb = [((x, 0.0), t) for x, t in neighbours_f64(sd["hi"], kmax)]
            else:
                nb = neighbours_df64(sd["hi"], sd["lo"], kmax)
            for (h, l), t in nb:
                cand += 1
                k = key_of(h, l, typ)
                if k in existing:
                    continue
                tag = f"W:{arm}:{sd['set']}[{sd['index']}]#{rank}:{t}"
                if k not in pts:
                    pts[k] = (h, l)
                    order.append(k)
                    tags[k] = []
                    new += 1
                tags[k].append(tag)
        counts[arm] = {"seeds": len(seeds[arm]), "candidates": cand, "new_points": new}
    return [pts[k] for k in order], ["|".join(tags[k]) for k in order], counts


def union_file(typ: str, seeds: dict[str, list[dict]], rb: set[int], old_pts: list, old_tags: list[str],
               kmax: int = KMAX):
    """`build_file` with the points of an existing W file kept first (`--union`): the new points
    are the candidates in neither R, B nor the existing file. Returns (points, tags, counts, the
    number of new points, the number of existing points that are in R or B)."""
    old_keys = {key_of(h, l, typ) for h, l in old_pts}
    in_rb = sum(1 for k in old_keys if k in rb)
    pts, tags, counts = build_file(typ, seeds, rb | old_keys, kmax)
    return old_pts + pts, old_tags + tags, counts, len(pts), in_rb


def existing_keys(st: str, typ: str) -> set[int]:
    out: set[int] = set()
    for set_ in ("R", "B"):
        p = DATA / set_ / f"{st}.bin"
        if not p.exists():
            continue
        a = np.fromfile(p, dtype="<u8")
        if typ == "f64":
            out.update(a.tolist())
        else:
            out.update(((a[0::2].astype(object) << 64) | a[1::2].astype(object)).tolist())
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--eval-root", required=True)
    ap.add_argument("--seeds", type=int, default=SEEDS)
    ap.add_argument("--kmax", type=int, default=KMAX)
    ap.add_argument("--only", default=None, help="comma-separated function names (testing)")
    ap.add_argument("--allow-dirty", action="store_true", help="testing only")
    ap.add_argument("--no-manifest", action="store_true")
    ap.add_argument("--union", action="store_true", help="keep the existing W points and add only new ones")
    args = ap.parse_args()
    state = meta.git_state()
    if state["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing: the campaign checkout has uncommitted changes")
    eval_root = Path(args.eval_root)
    arms = sorted(p.name for p in eval_root.iterdir() if p.is_dir())
    only = set(args.only.split(",")) if args.only else None
    t0 = time.time()
    files, seed_doc, cells = [], [], []
    for name, order in file_keys():
        if only is not None and name not in only:
            continue
        for typ in ("f64", "df64"):
            st = stem(name, order, typ)
            recs, xs = {}, {}
            for set_ in ("R", "B"):
                op = layout.ORACLE_DATA / set_ / f"{st}.npy"
                if op.exists():
                    recs[set_] = np.load(op)
                    xs[set_] = np.fromfile(DATA / set_ / f"{st}.bin", dtype="<f8")
            seeds: dict[str, list[dict]] = {}
            for arm in arms:
                errs, sets_used = [], []
                for set_ in ("R", "B"):
                    out = eval_root / arm / set_ / f"{st}.out"
                    if set_ in recs and out.exists():
                        a = np.fromfile(out, dtype="<f8")
                        errs.append(point_errors(a, recs[set_], typ))
                        sets_used.append(set_)
                if not errs:
                    continue
                chosen = []
                for si, idx, err in worst(errs, args.seeds):
                    set_ = sets_used[si]
                    x = xs[set_]
                    hi, lo = (float(x[idx]), 0.0) if typ == "f64" else (float(x[2 * idx]), float(x[2 * idx + 1]))
                    chosen.append({"set": set_, "index": idx, "hi": hi, "lo": lo, "error": err})
                seeds[arm] = chosen
                for rank, c in enumerate(chosen):
                    seed_doc.append({"stem": st, "arm": arm, "rank": rank, "set": c["set"], "index": c["index"],
                                     "input": [float.hex(c["hi"]), float.hex(c["lo"])] if typ == "df64" else float.hex(c["hi"]),
                                     "error": c["error"]})
            if not seeds:
                continue
            rb = existing_keys(st, typ)
            old_pts, old_tags = [], []
            p = DATA / "W" / f"{st}.bin"
            if args.union and p.exists():
                a = np.fromfile(p, dtype="<f8")
                old_pts = [(float(h), 0.0) for h in a] if typ == "f64" else [(float(h), float(l)) for h, l in zip(a[0::2], a[1::2])]
                old_tags = json.loads(p.with_suffix(".tags.json").read_text())
                assert len(old_tags) == len(old_pts), p
            pts, tags, counts, n_new, in_rb = union_file(typ, seeds, rb, old_pts, old_tags, args.kmax)
            arr = np.array([v for p in pts for v in (p if typ == "df64" else p[:1])], dtype="<f8")
            p.parent.mkdir(parents=True, exist_ok=True)
            arr.tofile(p)
            tp = p.with_suffix(".tags.json")
            tp.write_text(json.dumps(tags))
            files.append(("W", name, order, typ, p, len(pts)))
            files.append(("W-tags", name, order, typ, tp, len(pts)))
            cells.append({"stem": st, "points": len(pts), "arms": counts,
                          **({"points_existing": len(old_pts), "points_new": n_new, "existing_in_rb": in_rb} if args.union else {})})
            print(f"[{time.time() - t0:7.1f}s] W/{st}: {len(pts)} points from {len(seeds)} arms", flush=True)
    (DATA / "W" / "seeds.json").write_text(json.dumps(seed_doc) + "\n")
    if args.no_manifest:
        return
    mpath = layout.INPUTS_MANIFEST
    man = json.loads(mpath.read_text())
    previous = []
    if args.union:
        if "W" in man:
            previous = man["W"].get("previous", []) + [{k: v for k, v in man["W"].items() if k != "previous"}]
        # W files of stems without seeds this round stay as they are.
        done = {c["stem"] for c in cells}
        files += [(f["set"], f["function"], f["order"], f["type"], layout.resolve_recorded(f["path"]), f["count"])
                  for f in man["files"] if f["set"] in ("W", "W-tags")
                  and Path(f["path"]).name.removesuffix(".tags.json").removesuffix(".bin") not in done]
    man["files"] = [f for f in man["files"] if f["set"] not in ("W", "W-tags")] + [
        {"set": s, "function": n, "order": o, "type": t, "path": str(p.relative_to(ROOT)), "count": c,
         "bytes": p.stat().st_size, "sha256": meta.sha256_file(p)}
        for s, n, o, t, p, c in files
    ]
    man["W"] = {
        "generator": "scripts/gen_w.py",
        "union_with_existing": args.union,
        "campaign": state,
        "measured_pin": meta.measured_pin(),
        "eval_root": str(eval_root),
        "arms": arms,
        "seeds_per_cell": args.seeds,
        "kmax": args.kmax,
        "neighbourhood": "f64: s*2^k ordinal steps; df64: x + s*2^k*ulp(hi)*2^-53 to the nearest double-double; k = 0..kmax, s = -1, +1; one round",
        "seed_metric": "f64 ulp error; df64 relative error in 2^-106 over |y| >= 2^-969; eligible where the scorer counts the point",
        "cells": len([a for c in cells for a in c["arms"]]),
        "candidates": sum(a["candidates"] for c in cells for a in c["arms"].values()),
        "points": sum(c["points"] for c in cells),
        "per_file": cells,
        "seeds_file_sha256": meta.sha256_file(DATA / "W" / "seeds.json"),
        "elapsed_s": round(time.time() - t0, 1),
    }
    if args.union:
        man["W"]["points_existing"] = sum(c["points_existing"] for c in cells)
        man["W"]["points_new"] = sum(c["points_new"] for c in cells)
        man["W"]["existing_in_rb"] = sum(c["existing_in_rb"] for c in cells)
        man["W"]["previous"] = previous
    mpath.write_text(json.dumps(man, indent=1) + "\n")
    print(f"wrote {mpath}: {len(files) // 2} W files, {man['W']['points']} points, {man['W']['candidates']} candidates")


if __name__ == "__main__":
    main()
