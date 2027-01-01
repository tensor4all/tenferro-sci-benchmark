#!/usr/bin/env python3
"""Paired ABBA runner for the p444.1 tenferro-sci-rs#412 probe.

One pass is one process invocation of the probe binary for one arm, product
and thread count. The arms are:
  before_conj   base binary, einsum_into with lhs conj
  after_conj    head binary, einsum_into with lhs conj
  before_plain  base binary, einsum_into without conj
  after_plain   head binary, einsum_into without conj
  ref_conj      head binary, dot_general_read_into_accum with lhs conj

The outer sequence is symmetric ABCCBA-style over the five arms, mirrored on
even rounds, at least three rounds. Each pass records host, CPU set, observer
CPUs, MHz samples, nproc, thread-limit env vars, Cpus_allowed_list, allocation
counts and job id. Each cell gets at least five separate launches per arm.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shlex
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

THREAD_ENV_VARS = [
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "RAYON_NUM_THREADS",
    "RAYON_RS_NUM_THREADS",
    "BLIS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "TENFERRO_NUM_THREADS",
]

ARMS = {
    "before_conj": ("before", "einsum_conj"),
    "after_conj": ("after", "einsum_conj"),
    "before_plain": ("before", "einsum_plain"),
    "after_plain": ("after", "einsum_plain"),
    "ref_conj": ("after", "dot_conj"),
}


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path: str, default: str = "") -> str:
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return default


def write_text_sync(path: pathlib.Path, text: str) -> None:
    with path.open("w") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())


def parse_cpus(spec: str) -> list[int]:
    cpus: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            cpus.extend(range(int(a), int(b) + 1))
        else:
            cpus.append(int(part))
    if not cpus:
        raise SystemExit(f"empty CPU set {spec!r}")
    return sorted(set(cpus))


def cpus_allowed_list() -> str:
    for line in read_text("/proc/self/status").splitlines():
        if line.startswith("Cpus_allowed_list:"):
            return line.split(":", 1)[1].strip()
    return ""


def thread_env_snapshot() -> dict[str, str]:
    out = {}
    for name in THREAD_ENV_VARS:
        val = os.environ.get(name)
        out[name] = "UNSET" if val is None else f"SET={val}"
    return out


def host_meta(cpu_set: str, observer_spec: str, idle_seconds: float, idle_max_busy: float) -> dict:
    model = ""
    for line in read_text("/proc/cpuinfo").splitlines():
        if line.lower().startswith("model name"):
            model = line.split(":", 1)[1].strip()
            break
    affinity = sorted(os.sched_getaffinity(0))
    return {
        "host": os.uname().nodename,
        "kernel": os.uname().release,
        "cpu_model": model,
        "nproc": len(affinity),
        "nproc_all": os.cpu_count(),
        "cpus_allowed_list_before_pin": cpus_allowed_list(),
        "boost": read_text("/sys/devices/system/cpu/cpufreq/boost", "unreadable"),
        "governor": read_text("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor", "unreadable"),
        "slurm_job_id": os.environ.get("SLURM_JOB_ID") or "rehearsal",
        "slurm_job_name": os.environ.get("SLURM_JOB_NAME"),
        "slurm_partition": os.environ.get("SLURM_JOB_PARTITION"),
        "cpu_set": cpu_set,
        "measured_cpus": parse_cpus(cpu_set),
        "observer_spec": observer_spec,
        "thread_env": thread_env_snapshot(),
        "idle_window_seconds": idle_seconds,
        "idle_max_busy": idle_max_busy,
    }


def check_host_power(meta: dict) -> None:
    if "ryzen ai max+ 395" not in meta["cpu_model"].lower():
        raise SystemExit(f"unexpected host CPU: {meta['cpu_model']!r}")
    if meta["nproc_all"] != 16:
        raise SystemExit(f"unexpected nproc_all {meta['nproc_all']} (expected 16)")
    if meta["boost"] != "0":
        raise SystemExit(f"boost is {meta['boost']!r} (expected 0)")
    if meta["governor"] != "performance":
        raise SystemExit(f"governor is {meta['governor']!r} (expected performance)")
    if meta["slurm_job_id"] == "rehearsal":
        raise SystemExit("not inside a Slurm job")


def pin_observer(observer_spec: str) -> list[int]:
    cpus = parse_cpus(observer_spec)
    allowed = set(os.sched_getaffinity(0))
    chosen = [c for c in cpus if c in allowed]
    if not chosen:
        raise SystemExit(f"observer CPUs {observer_spec} not in allowed set {sorted(allowed)}")
    try:
        os.sched_setaffinity(0, set(chosen))
    except OSError:
        pass
    return sorted(os.sched_getaffinity(0))


def read_cpu_times(cpus: list[int]) -> dict[int, tuple[int, int]]:
    out: dict[int, tuple[int, int]] = {}
    wanted = set(cpus)
    for line in read_text("/proc/stat").splitlines():
        if not line.startswith("cpu") or line.startswith("cpu "):
            continue
        parts = line.split()
        idx = int(parts[0][3:])
        if idx not in wanted:
            continue
        vals = [int(v) for v in parts[1:]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        out[idx] = (sum(vals), idle)
    return out


def idle_busy(cpus: list[int], seconds: float) -> float:
    before = read_cpu_times(cpus)
    time.sleep(seconds)
    after = read_cpu_times(cpus)
    worst = 0.0
    for cpu in cpus:
        if cpu not in before or cpu not in after:
            continue
        dt = after[cpu][0] - before[cpu][0]
        di = after[cpu][1] - before[cpu][1]
        busy = 1.0 - (di / dt if dt > 0 else 1.0)
        worst = max(worst, busy)
    return worst


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


class FreqSampler:
    def __init__(self, cpus: list[int], interval: float = 0.002):
        self.cpus = cpus
        self.interval = interval
        self.stop = threading.Event()
        self.samples: dict[int, list[int]] = {c: [] for c in cpus}
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self.stop.is_set():
            for cpu in self.cpus:
                raw = read_text(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq")
                if raw.isdigit():
                    self.samples[cpu].append(int(raw))
            self.stop.wait(self.interval)

    def start(self) -> None:
        self.thread.start()

    def finish(self) -> dict:
        self.stop.set()
        self.thread.join(timeout=2.0)
        vals = [v for vs in self.samples.values() for v in vs]
        if not vals:
            return {
                "mhz_samples": [],
                "mhz_min": None,
                "mhz_p5": None,
                "mhz_median": None,
                "mhz_p95": None,
                "mhz_mean": None,
                "mhz_max": None,
                "freq_samples": 0,
            }
        mhz = [v / 1000.0 for v in vals]
        return {
            "mhz_samples": [round(v, 1) for v in mhz],
            "mhz_min": round(min(mhz), 1),
            "mhz_p5": round(percentile(mhz, 0.05), 1),
            "mhz_median": round(percentile(mhz, 0.50), 1),
            "mhz_p95": round(percentile(mhz, 0.95), 1),
            "mhz_mean": round(statistics.fmean(mhz), 1),
            "mhz_max": round(max(mhz), 1),
            "freq_samples": len(vals),
        }


def sequence_for(rounds: int) -> list[tuple[str, int]]:
    """Symmetric ABCCBA-style blocks over the five arms, mirrored on even rounds."""
    odd = [
        "before_conj", "after_conj", "before_plain", "after_plain",
        "ref_conj", "ref_conj", "after_plain", "before_plain",
        "after_conj", "before_conj",
    ]
    even = list(reversed(odd))
    seq: list[tuple[str, int]] = []
    for r in range(1, rounds + 1):
        order = odd if r % 2 == 1 else even
        for arm in order:
            seq.append((arm, r))
    return seq


def parse_probe(text: str) -> tuple[dict, dict]:
    counts: list[dict] = []
    times: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        row = json.loads(line)
        if row.get("kind") == "count":
            counts.append(row)
        elif row.get("kind") == "time":
            times.append(row)
    if len(counts) != 1 or len(times) != 1:
        raise SystemExit(
            f"probe: expected one count and one time row, got {len(counts)} and {len(times)}: {text!r}"
        )
    return counts[0], times[0]


def check_count(arm: str, product: str, count: dict) -> None:
    if count.get("max_abs_diff", 1.0) > 1e-6:
        raise SystemExit(f"{arm} {product}: value mismatch {count}")
    allocs = count["allocs"]
    if arm == "before_conj" and allocs < 20:
        raise SystemExit(f"{arm} {product}: expected planning allocations, got {count}")
    if arm == "before_plain" and allocs < 2:
        raise SystemExit(f"{arm} {product}: expected >= 2 allocs, got {count}")
    if arm in ("after_conj", "after_plain") and allocs > 20:
        raise SystemExit(f"{arm} {product}: unexpected allocation count {count}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, required=True)
    ap.add_argument("--cpu-set", required=True)
    ap.add_argument("--observer-cpus", required=True)
    ap.add_argument("--before-bin", required=True)
    ap.add_argument("--after-bin", required=True)
    ap.add_argument("--before-sha", default="")
    ap.add_argument("--after-sha", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--products", default="400x12x4")
    ap.add_argument("--outer-rounds", type=int, default=4)
    ap.add_argument("--iters-small", type=int, default=2000)
    ap.add_argument("--iters-wide", type=int, default=500)
    ap.add_argument("--warmup", type=int, default=100)
    ap.add_argument("--rehearsal", action="store_true")
    args = ap.parse_args()

    if args.outer_rounds < 1:
        raise SystemExit("--outer-rounds must be >= 1")
    idle_seconds = float(os.environ.get("BENCHMARK_IDLE_WINDOW_SECONDS", "3"))
    idle_max_busy = float(os.environ.get("BENCHMARK_IDLE_MAX_BUSY", "0.05"))
    before_bin = pathlib.Path(args.before_bin)
    after_bin = pathlib.Path(args.after_bin)
    for path in (before_bin, after_bin):
        if not path.is_file() or not os.access(path, os.X_OK):
            raise SystemExit(f"missing executable {path}")
    before_sha = sha256(before_bin)
    after_sha = sha256(after_bin)
    if args.before_sha and before_sha != args.before_sha:
        raise SystemExit(f"before binary sha mismatch: {before_sha} != {args.before_sha}")
    if args.after_sha and after_sha != args.after_sha:
        raise SystemExit(f"after binary sha mismatch: {after_sha} != {args.after_sha}")

    measured_cpus = parse_cpus(args.cpu_set)
    meta = host_meta(args.cpu_set, args.observer_cpus, idle_seconds, idle_max_busy)
    if args.rehearsal:
        meta["rehearsal"] = True
    else:
        check_host_power(meta)
    observer_cpus = pin_observer(args.observer_cpus)
    meta["observer_cpus"] = observer_cpus
    meta["observer_cpus_allowed_list"] = cpus_allowed_list()
    meta.update({
        "suite": "einsum_conj",
        "label": args.label,
        "threads": args.threads,
        "products": args.products,
        "outer_rounds": args.outer_rounds,
        "iters_small": args.iters_small,
        "iters_wide": args.iters_wide,
        "warmup": args.warmup,
        "before_sha": before_sha,
        "after_sha": after_sha,
        "script_sha": sha256(pathlib.Path(__file__)),
    })

    out_root = pathlib.Path(args.out_dir)
    cell_dir = out_root / "results" / f"{args.threads}T" / "einsum_conj"
    if args.label:
        cell_dir = cell_dir / args.label
    cell_dir.mkdir(parents=True, exist_ok=True)

    products = [p.strip() for p in args.products.split(",") if p.strip()]
    pass_records: list[dict] = []
    seq = sequence_for(args.outer_rounds)
    for product in products:
        iters = args.iters_small if product == "400x12x4" else args.iters_wide
        product_dir = cell_dir / product
        product_dir.mkdir(parents=True, exist_ok=True)
        for seq_index, (arm, round_no) in enumerate(seq, 1):
            side, mode = ARMS[arm]
            binary = before_bin if side == "before" else after_bin
            binary_sha = before_sha if side == "before" else after_sha
            argv = [
                "taskset", "-c", args.cpu_set, str(binary),
                "--mode", mode, "--product", product,
                "--threads", str(args.threads),
                "--iters", str(iters), "--warmup", str(args.warmup),
            ]
            accepted = False
            last_error = ""
            for attempt in range(1, 4):
                if not args.rehearsal:
                    before_busy = idle_busy(measured_cpus, seconds=idle_seconds)
                    if before_busy > idle_max_busy:
                        last_error = f"pre-window busy {before_busy:.3f} on {args.cpu_set}"
                        time.sleep(30)
                        continue
                else:
                    before_busy = None
                sampler = FreqSampler(measured_cpus)
                sampler.start()
                started = time.time()
                proc = subprocess.run(argv, capture_output=True, text=True)
                elapsed = time.time() - started
                freq = sampler.finish()
                if proc.returncode != 0:
                    last_error = f"exit {proc.returncode}: {proc.stderr.strip()[-600:]}"
                    if attempt < 3:
                        time.sleep(5)
                        continue
                    raise SystemExit(f"einsum_conj {arm} {product} failed: {last_error}")
                if not args.rehearsal:
                    after_busy = idle_busy(measured_cpus, seconds=idle_seconds)
                    if after_busy > idle_max_busy:
                        last_error = f"post-window busy {after_busy:.3f} on {args.cpu_set}"
                        discarded = product_dir / (
                            f"{seq_index:02d}-{arm}-r{round_no}-job{meta['slurm_job_id']}"
                            f"-attempt{attempt}.discarded"
                        )
                        write_text_sync(discarded, json.dumps({
                            "reason": last_error, "argv": argv,
                            "stdout": proc.stdout, "stderr": proc.stderr,
                        }, indent=2) + "\n")
                        time.sleep(30)
                        continue
                else:
                    after_busy = None
                accepted = True
                break
            if not accepted:
                raise SystemExit(f"einsum_conj {arm} {product} r{round_no}: no idle pass: {last_error}")

            count_row, time_row = parse_probe(proc.stdout)
            check_count(arm, product, count_row)
            pass_meta = dict(meta)
            pass_meta.update({
                "arm": arm,
                "side": side,
                "mode": mode,
                "product": product,
                "round": round_no,
                "sequence_index": seq_index,
                "attempt": attempt,
                "argv": argv,
                "command": shlex.join(argv),
                "elapsed_s": round(elapsed, 3),
                "idle_busy_before": None if before_busy is None else round(before_busy, 4),
                "idle_busy_after": None if after_busy is None else round(after_busy, 4),
                "started_utc": datetime.now(timezone.utc).isoformat(),
                "binary": binary.name,
                "binary_sha": binary_sha,
                "probe_cpus_allowed_list": time_row.get("cpus_allowed_list"),
                "probe_nproc_affinity": time_row.get("nproc_affinity"),
                "probe_nproc_all": time_row.get("nproc_all"),
                "probe_thread_env": time_row.get("thread_env"),
                **freq,
            })
            stem = f"{seq_index:02d}-{arm}-r{round_no}-job{meta['slurm_job_id']}"
            write_text_sync(product_dir / f"{stem}.stdout", proc.stdout)
            if proc.stderr.strip():
                write_text_sync(product_dir / f"{stem}.stderr", proc.stderr)
            record = {"meta": pass_meta, "count": count_row, "time": time_row}
            write_text_sync(product_dir / f"{stem}.json", json.dumps(record, indent=2) + "\n")
            pass_records.append({
                "arm": arm, "product": product, "round": round_no,
                "file": str((product_dir / f"{stem}.json").relative_to(out_root)),
            })
            print(
                f"einsum_conj {args.threads}T {product} {arm} r{round_no} "
                f"seq={seq_index}/{len(seq)} median={time_row['median_ns']/1000.0:.3f}us "
                f"allocs={count_row['allocs']} elapsed={elapsed:.2f}s "
                f"mhz={freq['mhz_median']} busy={before_busy}/{after_busy}",
                flush=True,
            )

    summary = {
        "kind": "rehearsal" if args.rehearsal else "cell",
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "meta": meta,
        "passes": pass_records,
        "sequence": [f"{arm}:r{r}" for arm, r in seq],
    }
    name = "rehearsal" if args.rehearsal else "cell"
    write_text_sync(cell_dir / f"{name}.json", json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
