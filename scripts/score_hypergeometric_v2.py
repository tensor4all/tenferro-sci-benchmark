"""Score a protocol-v2 hypergeometric accuracy run against its Arb oracle."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from benchlib import meta, scoring  # noqa: E402
from benchlib.functions import HYPERGEOMETRIC_FUNCS  # noqa: E402

DATA = ROOT / "data" / "hypergeometric-v2"
ARMS_FILE = ROOT / "benchmarks" / "hypergeometric-v2" / "arms.yaml"


def load_config() -> dict:
    with ARMS_FILE.open() as f:
        return yaml.safe_load(f)


def rows_from_words(words: np.ndarray, typ: str, arity: int) -> np.ndarray:
    width = arity if typ == "f64" else 2 * arity
    if words.size % width:
        raise ValueError(f"{words.size} words is not divisible by point width {width}")
    return words.reshape((-1, width))


def domain_mask(domain: str, rows: np.ndarray, typ: str, arity: int) -> np.ndarray:
    if domain == "all":
        return np.ones(len(rows), dtype=bool)
    x = rows[:, arity - 1] if typ == "f64" else rows[:, 2 * arity - 2] + rows[:, 2 * arity - 1]
    finite = np.isfinite(x)
    if domain == "x_lt_1":
        return finite & (x < 1.0)
    if domain == "abs_x_lt_1":
        return finite & (np.abs(x) < 1.0)
    if domain == "x_gt_0":
        return finite & (x > 0.0)
    raise ValueError(f"unknown domain declaration: {domain}")


def input_hexes(rows: np.ndarray, typ: str, arity: int) -> list[str]:
    if typ == "f64":
        return ["(" + ", ".join(float.hex(float(v)) for v in row) + ")" for row in rows]
    return ["(" + ", ".join(f"({float.hex(float(row[2*j]))}, {float.hex(float(row[2*j+1]))})" for j in range(arity)) + ")"
            for row in rows]


GROSS_RELATIVE = 1e-2
GROSS_DEFINITION = ("points whose oracle value is finite, resolved and a normal f64 (2^-1022 <= |y| <= 1.7e308) "
                    "and where the arm returns NaN, an infinity, or a value with relative error above 1e-2 "
                    "(f64: ulp error * 2^-52; Df64: error in 2^-106 units * 2^-106)")


def gross_count(out_rows: np.ndarray, rec: np.ndarray, typ: str) -> dict:
    """Gross failures (GROSS_DEFINITION): the count reported next to the ulp statistics."""
    rn = rec["rn"]
    with np.errstate(invalid="ignore"):
        ok = (scoring.resolved(rec, typ) & (rec["cls"] == scoring.CLS_FINITE) & np.isfinite(rn)
              & (np.abs(rn) >= 2.0**-1022) & (np.abs(rn) <= 1.7e308))
    if typ == "f64":
        rel = scoring.f64_ulp_error(out_rows, rec) * 2.0**-52
        finite = np.isfinite(out_rows)
    else:
        rel = scoring.dd_rel_error(out_rows[:, 0], out_rows[:, 1], rec) * 2.0**-106
        finite = np.isfinite(out_rows[:, 0])
    rel = np.where(finite, rel, np.inf)
    with np.errstate(invalid="ignore"):
        bad = ok & ((rel > GROSS_RELATIVE) | ~np.isfinite(rel))
    return {"n": int(ok.sum()), "gross": int(bad.sum())}


def score_cell(out_path: Path, input_path: Path, oracle_path: Path, tags_path: Path | None,
               typ: str, function: str, region: str, arm: dict, point_failures: list[dict]) -> dict:
    arity = HYPERGEOMETRIC_FUNCS[function].arity
    raw_words = np.fromfile(input_path, dtype="<f8")
    rows = rows_from_words(raw_words, typ, arity)
    rec = np.load(oracle_path)
    if len(rec) != len(rows):
        return {"error": f"oracle has {len(rec)} rows, inputs have {len(rows)}"}
    domain = arm["domains"].get(function, "all")
    keep = domain_mask(domain, rows, typ, arity)
    if not keep.any():
        return {"provided": 0, "not_provided": int(len(rows)), "domain": domain}
    values = np.fromfile(out_path, dtype="<f8")
    expected = len(rows) if typ == "f64" else 2 * len(rows)
    if values.size != expected:
        return {"error": f"arm output has {values.size} words, expected {expected}"}
    out_rows = values if typ == "f64" else values.reshape((-1, 2))
    tag_values = json.loads(tags_path.read_text()) if tags_path and tags_path.exists() else None
    selected_rec = rec[keep]
    selected_inputs = rows[keep]
    selected_out = out_rows[keep] if typ == "f64" else out_rows[keep]
    hexes = input_hexes(selected_inputs, typ, arity)
    if typ == "f64":
        numeric = scoring.score_f64(selected_out, selected_rec, hexes, condition_aware=False)
        arm_class = scoring.value_class(selected_out)
    else:
        numeric = scoring.score_df64(selected_out[:, 0], selected_out[:, 1], selected_rec, hexes)
        arm_class = scoring.value_class(selected_out[:, 0])
    oracle_class = scoring.oracle_class(selected_rec, typ)
    classified = scoring.class_table(oracle_class, arm_class)
    status_path = out_path.with_name(out_path.name + ".status")
    status_errors = None
    if status_path.exists():
        status = np.fromfile(status_path, dtype=np.uint8)
        status_errors = int((status[keep] != 0).sum()) if len(status) == len(rows) else f"bad sidecar size {len(status)}"
    if tag_values is not None:
        selected_tags = [t for t, ok in zip(tag_values, keep.tolist()) if ok]
        for key in ("ulp", "rel_2^-106", "rel_2^-106_below_2^-969"):
            if key in numeric and numeric[key].get("n"):
                numeric[key]["worst_tag"] = selected_tags[numeric[key]["worst_index"]]
    unresolved = int((~scoring.resolved(selected_rec, typ)).sum())
    gross = gross_count(selected_out, selected_rec, typ)
    return {
        "gross": gross,
        "provided": int(keep.sum()),
        "not_provided": int((~keep).sum()),
        "domain": domain,
        "domain_restricted": domain != "all",
        "unresolved": unresolved,
        "status_errors": status_errors,
        "point_failures": point_failures,
        "classification": classified,
        "numeric": numeric,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=DATA)
    args = ap.parse_args()
    run = args.run.resolve()
    manifest_path = run / "run-manifest.json"
    run_manifest = json.loads(manifest_path.read_text())
    if run_manifest.get("protocol_version") != 2 or run_manifest.get("kind") != "accuracy":
        raise SystemExit("expected a protocol-v2 accuracy run")
    data = args.data.resolve()
    im_path, om_path = data / "instances-manifest.json", data / "oracle-manifest.json"
    im, om = json.loads(im_path.read_text()), json.loads(om_path.read_text())
    if im.get("protocol_version") != 2 or im.get("kind") != "protocol":
        raise SystemExit("expected clean protocol-v2 inputs")
    if om.get("protocol_version") != 2 or om.get("kind") != "protocol":
        raise SystemExit("expected a protocol-v2 Arb oracle")
    if om.get("unresolved") != sum(int(rec.get("unresolved", 0)) for rec in om.get("files", [])):
        raise SystemExit("the Arb manifest's unresolved count does not match its file records")
    if run_manifest["inputs_manifest_sha256"] != meta.sha256_file(data / "instances-manifest.json"):
        raise SystemExit("run input manifest does not match the current protocol-v2 manifest")
    if run_manifest["oracle_manifest_sha256"] != meta.sha256_file(data / "oracle-manifest.json"):
        raise SystemExit("run oracle manifest does not match the current protocol-v2 oracle")
    if om.get("inputs_manifest_sha256") != meta.sha256_file(im_path):
        raise SystemExit("the Arb oracle was generated from a different inputs manifest")
    if run_manifest.get("arms_manifest_sha256") != meta.sha256_file(ARMS_FILE):
        raise SystemExit("run arm declarations do not match the current arms.yaml")
    campaign = run_manifest.get("campaign", {})
    if campaign.get("dirty") or im.get("campaign", {}).get("commit") != campaign.get("commit") or om.get("campaign", {}).get("commit") != campaign.get("commit"):
        raise SystemExit("inputs, oracle and arm run do not name the same clean campaign commit")
    config = load_config()
    arm_config = {a["name"]: a for a in config["arms"]}
    files = {(f["arm"], f["set"], f["function"], f["region"], f["type"]): f for f in run_manifest["files"]}
    inputs = {(f["set"], f["function"], f["region"], f["type"]): f for f in im["files"]}
    oracle = {(f["set"], f["function"], f["region"], f["type"]): f for f in om["files"]}
    results = []
    for arm_name in run_manifest["arms"]:
        arm = arm_config[arm_name]
        for key, inp in inputs.items():
            set_name, function, region, typ = key
            if function not in arm["functions"] or typ not in arm["functions"][function] or set_name not in run_manifest["sets"]:
                continue
            file_record = files.get((arm_name, set_name, function, region, typ))
            if file_record is None:
                continue
            if file_record.get("exit") != 0:
                results.append({"arm": arm_name, "set": set_name, "function": function, "region": region,
                                "type": typ, "provided": 0, "not_provided": int(inp["count"]),
                                "error": f"arm eval failed: {file_record.get('stderr', file_record.get('exit'))}"})
                continue
            eval_path = run / "eval" / arm_name / set_name / Path(inp["path"]).name
            eval_path = eval_path.with_suffix(".out")
            oracle_rec = oracle[key]
            input_path = data / "instances" / inp["path"]
            oracle_path = ROOT / oracle_rec["path"]
            tags_path = data / "instances" / inp["tags_path"] if inp.get("tags_path") else None
            cell = score_cell(eval_path, input_path, oracle_path, tags_path, typ, function, region, arm,
                              file_record.get("point_failures", []))
            results.append({"arm": arm_name, "set": set_name, "function": function, "region": region, "type": typ, **cell})
    out_dir = run / "score"
    out_dir.mkdir(parents=True, exist_ok=True)
    result_doc = {
        "protocol_version": 2,
        "campaign": run_manifest["campaign"],
        "run_manifest_sha256": meta.sha256_file(manifest_path),
        "inputs_manifest_sha256": run_manifest["inputs_manifest_sha256"],
        "oracle_manifest_sha256": run_manifest["oracle_manifest_sha256"],
        "arms_manifest_sha256": run_manifest["arms_manifest_sha256"],
        "gross_definition": GROSS_DEFINITION,
        "results": results,
    }
    (out_dir / "score.json").write_text(json.dumps(result_doc, indent=1) + "\n")
    lines = ["# Hypergeometric accuracy, protocol v2", "", "Generated from `score.json`; f64 error is in ulps and Df64 error is in units of 2^-106.", "",
             "Gross: " + GROSS_DEFINITION + ".", "",
             "| Arm | Function | Set | Region | Type | Provided | Unresolved | Class mismatches | Gross | Max error | p99 | Faithful | CR | Status errors | Isolated point failures |",
             "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in results:
        numeric = row.get("numeric", {})
        metric = numeric.get("ulp") or numeric.get("rel_2^-106") or {}
        gross = row.get("gross")
        lines.append("| {arm} | {function} | {set} | {region} | {type} | {provided} | {unresolved} | {mismatch} | {gross} | {maximum} | {p99} | {faithful} | {cr} | {status} | {point_failures} |".format(
            arm=row["arm"], function=row["function"], set=row["set"], region=row["region"], type=row["type"],
            provided=row.get("provided", 0), unresolved=row.get("unresolved", 0),
            mismatch=row.get("classification", {}).get("mismatch", "—"),
            gross=f"{gross['gross']}/{gross['n']}" if gross else "—",
            maximum=f"{metric['max']:.6g}" if metric.get("n") else "—", p99=f"{metric['p99']:.6g}" if metric.get("n") else "—",
            faithful=f"{metric.get('faithful', math.nan):.4f}" if "faithful" in metric else "—",
            cr=f"{metric.get('correctly_rounded', math.nan):.4f}" if "correctly_rounded" in metric else "—",
            status=row.get("status_errors", "—"), point_failures=len(row.get("point_failures", []))))
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {out_dir / 'score.json'} and {out_dir / 'summary.md'}")


if __name__ == "__main__":
    main()
