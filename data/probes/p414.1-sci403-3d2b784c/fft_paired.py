#!/usr/bin/env python3
"""Paired ABBA runner for the p414.1 tenferro-sci-rs#403 probe.

Suites:
  lines      the custom fft_probe (27^3 / 132^3 sphere boxes, full vs selected
             and base-full vs head-full); each pass is one side, with the
             buffer placement offset taken from the per-round list.
  fft_cubes  the existing tenferro-fft fft_cubes bench (base vs head), with a
             per-round heap placement pad passed to the patched bench copy.

One pass is one process invocation; the outer sequence alternates the arms
ABBA (>= 3 rounds) and records host, CPU set, observer CPUs, MHz, nproc,
placement and job id per pass. Rows inherit the pass meta in summarize.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

FFT_LINE = re.compile(
    r"^(c64|c32) n=(\d+) threads=(\d+)\s+(.*?)\s+bits=([0-9a-f]{16})$"
)
FFT_PAIR = re.compile(r"(\S+)\s+([0-9.]+)/([0-9.]+)")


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


def cpu_spec(cpus: list[int]) -> str:
    return ",".join(str(c) for c in cpus)


def host_meta(cpu_set: str, observer_spec: str) -> dict:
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
        "observer_spec": observer_spec,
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


def parse_lines(text: str) -> list[dict]:
    rows: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        rows.append(json.loads(line))
    if not rows:
        raise SystemExit("lines: no JSON measurement lines in output")
    return rows


def placement_for(args: argparse.Namespace, round_no: int) -> int:
    values = [int(x) for x in args.placement_list.split(",") if x.strip()]
    if not values:
        raise SystemExit("empty --placement-list")
    return values[(round_no - 1) % len(values)]


def bench_args(args: argparse.Namespace, side: str, placement: int) -> list[str]:
    if args.suite == "lines":
        return [
            f"--side={side}",
            f"--threads={args.threads}",
            f"--offset={placement}",
            f"--boxes={args.boxes}",
            f"--dtypes={args.dtypes}",
            f"--bands={args.bands}",
            f"--warmup={args.warmup}",
            f"--iters27={args.iters27}",
            f"--iters132={args.iters132}",
        ]
    return [
        f"sizes={args.sizes}",
        f"dtypes={args.dtypes}",
        f"threads={args.threads}",
        f"rounds={args.rounds}",
        f"pad={placement}",
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", required=True, choices=["lines", "fft_cubes"])
    ap.add_argument("--threads", type=int, required=True)
    ap.add_argument("--cpu-set", required=True)
    ap.add_argument("--observer-cpus", required=True)
    ap.add_argument("--before-bin", required=True)
    ap.add_argument("--after-bin", required=True)
    ap.add_argument("--before-sha", default="")
    ap.add_argument("--after-sha", default="")
    ap.add_argument("--before-side", default="full")
    ap.add_argument("--after-side", default="full")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--page-mode", default="4k", choices=["4k", "2m"])
    ap.add_argument("--label", default="")
    ap.add_argument("--placement-list", required=True)
    ap.add_argument("--outer-rounds", type=int, default=4)
    ap.add_argument("--rehearsal", action="store_true")
    # lines suite options
    ap.add_argument("--boxes", default="27,132")
    ap.add_argument("--dtypes", default="c64,c32")
    ap.add_argument("--bands", default="1,4,16")
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--iters27", type=int, default=50)
    ap.add_argument("--iters132", type=int, default=5)
    # fft_cubes suite options
    ap.add_argument("--sizes", default="24,128,192,200,256")
    ap.add_argument("--rounds", type=int, default=5)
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
    meta = host_meta(args.cpu_set, args.observer_cpus)
    if args.rehearsal:
        meta["rehearsal"] = True
    else:
        check_host_power(meta)
    observer_cpus = pin_observer(args.observer_cpus)
    meta["observer_cpus"] = observer_cpus
    meta.update({
        "suite": args.suite,
        "label": args.label,
        "threads": args.threads,
        "page_mode": args.page_mode,
        "placement_list": args.placement_list,
        "boxes": args.boxes if args.suite == "lines" else "",
        "bands": args.bands if args.suite == "lines" else "",
        "sizes": args.sizes if args.suite == "fft_cubes" else "",
        "dtypes": args.dtypes,
        "rounds": args.rounds if args.suite == "fft_cubes" else "",
        "warmup": args.warmup if args.suite == "lines" else "",
        "iters27": args.iters27 if args.suite == "lines" else "",
        "iters132": args.iters132 if args.suite == "lines" else "",
        "outer_rounds": args.outer_rounds,
        "before_sha": before_sha,
        "after_sha": after_sha,
        "before_side": args.before_side,
        "after_side": args.after_side,
        "script_sha": sha256(pathlib.Path(__file__)),
    })

    out_root = pathlib.Path(args.out_dir)
    cell_dir = out_root / "results" / f"{args.threads}T" / args.suite / args.page_mode
    if args.label:
        cell_dir = cell_dir / args.label
    cell_dir.mkdir(parents=True, exist_ok=True)

    sequence = abba_sequence(args.outer_rounds)
    pass_records: list[dict] = []
    for seq_index, (arm, round_no) in enumerate(sequence, 1):
        binary = before_bin if arm == "before" else after_bin
        side = args.before_side if arm == "before" else args.after_side
        placement = placement_for(args, round_no)
        env = dict(os.environ)
        if args.page_mode == "2m":
            env["GLIBC_TUNABLES"] = "glibc.malloc.hugetlb=1"
        else:
            env.pop("GLIBC_TUNABLES", None)
        argv = ["taskset", "-c", args.cpu_set, str(binary), *bench_args(args, side, placement)]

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
                last_error = f"exit {proc.returncode}: {proc.stderr.strip()[-600:]}"
                if attempt < 3:
                    time.sleep(5)
                    continue
                raise SystemExit(f"{args.suite} {arm} failed: {last_error}")
            if not args.rehearsal:
                after_busy = idle_busy(measured_cpus, seconds=3.0)
                if after_busy > 0.05:
                    last_error = f"post-window busy {after_busy:.3f} on {args.cpu_set}"
                    discarded = cell_dir / f"{seq_index:02d}-{arm}-r{round_no}-job{meta['slurm_job_id']}-attempt{attempt}.discarded"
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
            raise SystemExit(f"{args.suite} {arm} r{round_no}: no idle pass: {last_error}")

        rows = parse_lines(proc.stdout) if args.suite == "lines" else parse_fft(proc.stdout)
        pass_meta = dict(meta)
        pass_meta.update({
            "arm": arm,
            "side": side,
            "round": round_no,
            "sequence_index": seq_index,
            "attempt": attempt,
            "placement": placement,
            "placement_kind": "offset_elems" if args.suite == "lines" else "pad_bytes",
            "argv": argv,
            "elapsed_s": round(elapsed, 3),
            "idle_busy_before": None if before_busy is None else round(before_busy, 4),
            "idle_busy_after": None if after_busy is None else round(after_busy, 4),
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "binary": str(binary),
            "binary_sha": before_sha if arm == "before" else after_sha,
            **freq,
        })
        stem = f"{seq_index:02d}-{arm}-{side}-r{round_no}-p{placement}-job{meta['slurm_job_id']}"
        (cell_dir / f"{stem}.stdout").write_text(proc.stdout)
        if proc.stderr.strip():
            (cell_dir / f"{stem}.stderr").write_text(proc.stderr)
        record = {"meta": pass_meta, "rows": rows}
        (cell_dir / f"{stem}.json").write_text(json.dumps(record, indent=2) + "\n")
        pass_records.append({"arm": arm, "side": side, "round": round_no,
                             "placement": placement, "rows": len(rows),
                             "file": str(cell_dir / f"{stem}.json")})
        print(f"{args.suite} {args.threads}T {args.page_mode} {arm}/{side} r{round_no} "
              f"placement={placement} seq={seq_index}/{len(sequence)} rows={len(rows)} "
              f"elapsed={elapsed:.2f}s mhz={freq['mhz_mean']} busy={before_busy}/{after_busy}",
              flush=True)

    summary = {
        "kind": "rehearsal" if args.rehearsal else "cell",
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "meta": meta,
        "passes": pass_records,
        "sequence": [f"{arm}:{args.before_side if arm == 'before' else args.after_side}:r{r}" for arm, r in sequence],
    }
    name = "rehearsal" if args.rehearsal else "cell"
    (cell_dir / f"{name}.json").write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
