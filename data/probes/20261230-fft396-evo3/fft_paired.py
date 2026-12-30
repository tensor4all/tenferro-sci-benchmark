#!/usr/bin/env python3
"""Paired before/after runner for the tenferro-sci-rs#396 FFT benches.

Runs the same bench executables built from the base and head revisions in a
mirrored ABBA order, pinned to the measured CPUs, and records one JSON file per
pass with the host, CPU MHz, nproc, governor/boost and parsed rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

HEAD_SHA = "6520d13685561715af6cd42a776a68e33c71f83d"
BASE_SHA = "007a9f120b63b2818297a179ea79026d8cded4f6"

FFT_LINE = re.compile(
    r"^(c64|c32) n=(\d+) threads=(\d+)\s+(.*?)\s+bits=([0-9a-f]{16})$"
)
FFT_PAIR = re.compile(r"(\S+)\s+([0-9.]+)/([0-9.]+)")
STRIDED_LINE = re.compile(
    r"^time (c64|c32) (\d+):(\d+):(\d+) threads=(\d+) ns/element\s+(.*?)\s+hugeKiB=(\d+)$"
)
STRIDED_PAIR = re.compile(r"(\d+): ([0-9.]+)/([0-9.]+)")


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


def host_meta(cpu_set: str) -> dict:
    model = ""
    for line in read_text("/proc/cpuinfo").splitlines():
        if line.lower().startswith("model name"):
            model = line.split(":", 1)[1].strip()
            break
    return {
        "host": os.uname().nodename,
        "kernel": os.uname().release,
        "cpu_model": model,
        "nproc": len(os.sched_getaffinity(0)),
        "nproc_all": os.cpu_count(),
        "boost": read_text("/sys/devices/system/cpu/cpufreq/boost", "unreadable"),
        "governor": read_text("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor", "unreadable"),
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
        "slurm_partition": os.environ.get("SLURM_JOB_PARTITION"),
        "cpu_set": cpu_set,
        "measured_cpus": parse_cpus(cpu_set),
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
    if not meta["slurm_job_id"]:
        raise SystemExit("not inside a Slurm job")


def pin_observer(cpus: list[int]) -> list[int]:
    """Keep the Python observer off the measured CPUs when a free CPU exists."""
    try:
        allowed = set(os.sched_getaffinity(0))
        free = sorted(allowed - set(cpus))
        if free:
            os.sched_setaffinity(0, {free[-1]})
            return sorted(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        pass
    try:
        return sorted(os.sched_getaffinity(0))
    except AttributeError:
        return []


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


def idle_busy(cpus: list[int], seconds: float = 3.0) -> float:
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


class FreqSampler:
    def __init__(self, cpus: list[int], interval: float = 0.05):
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
            return {"mhz_min": None, "mhz_mean": None, "mhz_max": None, "freq_samples": 0}
        mhz = [v / 1000.0 for v in vals]
        return {
            "mhz_min": round(min(mhz), 1),
            "mhz_mean": round(statistics.fmean(mhz), 1),
            "mhz_max": round(max(mhz), 1),
            "freq_samples": len(vals),
        }


def abba_sequence(rounds: int) -> list[tuple[str, int]]:
    seq: list[tuple[str, int]] = []
    r = 1
    while r <= rounds:
        seq.append(("before", r))
        seq.append(("after", r))
        if r + 1 <= rounds:
            seq.append(("after", r + 1))
            seq.append(("before", r + 1))
        r += 2
    return seq


def parse_fft(text: str) -> list[dict]:
    rows: list[dict] = []
    for line in text.splitlines():
        m = FFT_LINE.match(line.strip())
        if not m:
            continue
        dtype, n, threads, middle, bits = m.groups()
        pairs = FFT_PAIR.findall(middle)
        if len(pairs) != 6:
            raise SystemExit(f"fft_cubes: could not parse 6 transforms in line: {line!r}")
        for name, lo, hi in pairs:
            rows.append({
                "dtype": dtype,
                "n": int(n),
                "threads": int(threads),
                "transform": name,
                "min_ns_per_elem": float(lo),
                "median_ns_per_elem": float(hi),
                "bits": bits,
            })
    if not rows:
        raise SystemExit("fft_cubes: no measurement lines in output")
    return rows


def parse_strided(text: str) -> list[dict]:
    rows: list[dict] = []
    for line in text.splitlines():
        m = STRIDED_LINE.match(line.strip())
        if not m:
            continue
        dtype, stride, n, outer, threads, middle, huge = m.groups()
        pairs = STRIDED_PAIR.findall(middle)
        if not pairs:
            raise SystemExit(f"strided_width: could not parse widths in line: {line!r}")
        for width, lo, hi in pairs:
            rows.append({
                "dtype": dtype,
                "shape": f"{stride}:{n}:{outer}",
                "stride": int(stride),
                "n": int(n),
                "outer": int(outer),
                "width": int(width),
                "threads": int(threads),
                "min_ns_per_elem": float(lo),
                "median_ns_per_elem": float(hi),
                "huge_kib": int(huge),
            })
    if not rows:
        raise SystemExit("strided_width: no measurement lines in output")
    return rows


def bench_args(args: argparse.Namespace) -> list[str]:
    if args.suite == "fft_cubes":
        return [
            f"sizes={args.sizes}",
            f"dtypes={args.dtypes}",
            f"threads={args.threads}",
            f"rounds={args.rounds}",
        ]
    shape_args = [f"shapes={args.shapes}"] if args.shapes else [f"sizes={args.sizes}"]
    return [
        *shape_args,
        f"threads={args.threads}",
        f"rounds={args.rounds}",
        f"widths={args.widths}",
        f"axes={args.axes}",
    ]


def parse_bench(text: str, suite: str) -> list[dict]:
    return parse_fft(text) if suite == "fft_cubes" else parse_strided(text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", required=True, choices=["fft_cubes", "strided_width"])
    ap.add_argument("--threads", type=int, required=True)
    ap.add_argument("--cpu-set", required=True)
    ap.add_argument("--before-bin", required=True)
    ap.add_argument("--after-bin", required=True)
    ap.add_argument("--before-sha", default="")
    ap.add_argument("--after-sha", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--page-mode", default="4k", choices=["4k", "2m"])
    ap.add_argument("--sizes", required=True)
    ap.add_argument("--shapes", default="", help="explicit stride:length:outer shapes for strided_width")
    ap.add_argument("--dtypes", default="c64,c32")
    ap.add_argument("--rounds", type=int, required=True)
    ap.add_argument("--widths", default="1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16")
    ap.add_argument("--axes", default="1,2")
    ap.add_argument("--outer-rounds", type=int, default=3)
    ap.add_argument("--rehearsal", action="store_true")
    args = ap.parse_args()

    if args.outer_rounds < 1:
        raise SystemExit("--outer-rounds must be >= 1")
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
    meta = host_meta(args.cpu_set)
    if args.rehearsal:
        meta["rehearsal"] = True
    else:
        check_host_power(meta)
    observer_cpus = pin_observer(measured_cpus) if not args.rehearsal else sorted(os.sched_getaffinity(0))
    meta["observer_cpus"] = observer_cpus
    meta.update({
        "suite": args.suite,
        "threads": args.threads,
        "page_mode": args.page_mode,
        "sizes": args.sizes,
        "shapes": args.shapes if args.suite == "strided_width" else "",
        "dtypes": args.dtypes,
        "rounds": args.rounds,
        "outer_rounds": args.outer_rounds,
        "widths": args.widths if args.suite == "strided_width" else "",
        "axes": args.axes if args.suite == "strided_width" else "",
        "before_sha": before_sha,
        "after_sha": after_sha,
        "script_sha": sha256(pathlib.Path(__file__)),
    })

    out_root = pathlib.Path(args.out_dir)
    cell_dir = out_root / "results" / f"{args.threads}T" / args.suite / args.page_mode
    cell_dir.mkdir(parents=True, exist_ok=True)

    sequence = abba_sequence(args.outer_rounds)
    pass_records: list[dict] = []
    for seq_index, (side, round_no) in enumerate(sequence, 1):
        binary = before_bin if side == "before" else after_bin
        env = dict(os.environ)
        if args.page_mode == "2m":
            env["GLIBC_TUNABLES"] = "glibc.malloc.hugetlb=1"
        else:
            env.pop("GLIBC_TUNABLES", None)
        argv = ["taskset", "-c", args.cpu_set, str(binary), *bench_args(args)]

        accepted = False
        last_error = ""
        for attempt in range(1, 4):
            if not args.rehearsal:
                before_busy = idle_busy(measured_cpus, seconds=3.0)
                if before_busy > 0.05:
                    last_error = f"pre-window busy {before_busy:.3f} on {args.cpu_set}"
                    time.sleep(30)
                    continue
            else:
                before_busy = None
            sampler = FreqSampler(measured_cpus)
            sampler.start()
            started = time.time()
            proc = subprocess.run(argv, env=env, capture_output=True, text=True)
            elapsed = time.time() - started
            freq = sampler.finish()
            if proc.returncode != 0:
                last_error = f"exit {proc.returncode}: {proc.stderr.strip()[-400:]}"
                if attempt < 3:
                    time.sleep(5)
                    continue
                raise SystemExit(f"{args.suite} {side} failed: {last_error}")
            if not args.rehearsal:
                after_busy = idle_busy(measured_cpus, seconds=3.0)
                if after_busy > 0.05:
                    last_error = f"post-window busy {after_busy:.3f} on {args.cpu_set}"
                    discarded = cell_dir / f"{seq_index:02d}-{side}-r{round_no}-job{meta['slurm_job_id']}-attempt{attempt}.discarded"
                    discarded.write_text(json.dumps({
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
            raise SystemExit(f"{args.suite} {side} r{round_no}: no idle pass: {last_error}")

        rows = parse_bench(proc.stdout, args.suite)
        if args.suite == "strided_width":
            wanted = set(args.dtypes.split(","))
            rows = [r for r in rows if r["dtype"] in wanted]
            if not rows:
                raise SystemExit(f"strided_width: no rows for dtypes {args.dtypes}")
        pass_meta = dict(meta)
        pass_meta.update({
            "side": side,
            "round": round_no,
            "sequence_index": seq_index,
            "attempt": attempt,
            "argv": argv,
            "elapsed_s": round(elapsed, 3),
            "idle_busy_before": None if before_busy is None else round(before_busy, 4),
            "idle_busy_after": None if after_busy is None else round(after_busy, 4),
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "binary": str(binary),
            "binary_sha": before_sha if side == "before" else after_sha,
            **freq,
        })
        stem = f"{seq_index:02d}-{side}-r{round_no}-job{meta['slurm_job_id']}"
        (cell_dir / f"{stem}.stdout").write_text(proc.stdout)
        if proc.stderr.strip():
            (cell_dir / f"{stem}.stderr").write_text(proc.stderr)
        record = {"meta": pass_meta, "rows": rows}
        (cell_dir / f"{stem}.json").write_text(json.dumps(record, indent=2) + "\n")
        pass_records.append({"side": side, "round": round_no, "rows": len(rows), "file": str(cell_dir / f"{stem}.json")})
        print(f"{args.suite} {args.threads}T {args.page_mode} {side} r{round_no} "
              f"seq={seq_index}/{len(sequence)} rows={len(rows)} elapsed={elapsed:.2f}s "
              f"mhz={freq['mhz_mean']} busy={before_busy}/{after_busy}", flush=True)

    summary = {
        "kind": "rehearsal" if args.rehearsal else "cell",
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "meta": meta,
        "passes": pass_records,
        "sequence": [f"{side}:r{r}" for side, r in sequence],
    }
    name = "rehearsal" if args.rehearsal else "cell"
    (cell_dir / f"{name}.json").write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
