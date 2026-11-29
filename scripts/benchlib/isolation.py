"""CPU isolation of a timed chunk (docs/timing-policy.md, "Isolation").

A formal chunk runs pinned to one CPU (its affinity mask holds exactly one CPU), with that CPU's
SMT siblings idle and the rest of the machine quiet. The repository checks this itself on any
Linux host, from the per-CPU counters of /proc/stat and the topology in sysfs:

* before the chunk and after it, a quiet window (`QUIET_WINDOW_S`): the measured CPU and its
  siblings at most `QUIET_MAX_BUSY` busy, the other CPUs together at most `OTHERS_MAX_BUSY_CPUS`;
* over the chunk itself: the time the measured CPU spent on anything but this process and its
  children (`foreign`) at most `FOREIGN_MAX_FRAC` of the chunk's wall time, the siblings at most
  `SIBLING_MAX_BUSY` busy, the other CPUs together at most `OTHERS_MAX_BUSY_CPUS`.

The result is the self-check verdict, CLEAN or CONTAMINATED with its reasons. A host may run the
chunk under an external isolation gate instead (named with --isolation-gate or $TIMING_ISOLATION_GATE,
whose report lands at --isolation-report); its verdict is then the one that counts, and the
self-check is recorded next to it.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

GATE_ENV = "TIMING_ISOLATION_GATE"
QUIET_WINDOW_S = 2.0
QUIET_MAX_BUSY = 0.05
OTHERS_MAX_BUSY_CPUS = 1.0
FOREIGN_MAX_FRAC = 0.03
SIBLING_MAX_BUSY = 0.03
THRESHOLDS = {"quiet_window_s": QUIET_WINDOW_S, "quiet_max_busy": QUIET_MAX_BUSY,
              "others_max_busy_cpus": OTHERS_MAX_BUSY_CPUS, "foreign_max_frac": FOREIGN_MAX_FRAC,
              "sibling_max_busy": SIBLING_MAX_BUSY}
PROC_STAT = Path("/proc/stat")
SYS_CPU = Path("/sys/devices/system/cpu")


def parse_cpulist(s: str) -> set[int]:
    out: set[int] = set()
    for part in s.strip().split(","):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        out.update(range(int(lo), int(hi or lo) + 1))
    return out


def smt_siblings(cpu: int, sys_cpu: Path = SYS_CPU) -> set[int]:
    """The other hardware threads of `cpu`'s core (empty without SMT or without sysfs)."""
    try:
        return parse_cpulist((sys_cpu / f"cpu{cpu}" / "topology" / "thread_siblings_list").read_text()) - {cpu}
    except OSError:
        return set()


def snapshot(proc_stat: Path = PROC_STAT) -> dict:
    """Per-CPU (busy, total) clock ticks, this process's and its children's CPU seconds, and the
    monotonic time."""
    ticks = {}
    for line in proc_stat.read_text().splitlines():
        if line.startswith("cpu") and line[3:4].isdigit():
            f = line.split()
            v = [int(x) for x in f[1:]]
            idle = v[3] + (v[4] if len(v) > 4 else 0)  # idle + iowait
            ticks[int(f[0][3:])] = (sum(v) - idle, sum(v))
    t = os.times()
    return {"ticks": ticks, "own_s": t.user + t.system + t.children_user + t.children_system, "mono": time.monotonic()}


def busy(a: dict, b: dict, cpus) -> dict[int, float]:
    """Busy fraction of each CPU between two snapshots."""
    out = {}
    for c in cpus:
        if c in a["ticks"] and c in b["ticks"]:
            db, dt = b["ticks"][c][0] - a["ticks"][c][0], b["ticks"][c][1] - a["ticks"][c][1]
            out[c] = db / dt if dt > 0 else 0.0
    return out


def window(a: dict, b: dict, cpu: int, siblings: set[int]) -> dict:
    """The measured CPU, its siblings and the others between two snapshots of an idle wait."""
    allc = set(a["ticks"]) & set(b["ticks"])
    bz = busy(a, b, allc)
    others = sorted(allc - {cpu} - siblings)
    rec = {"cpu_busy": round(bz.get(cpu, 0.0), 4),
           "siblings_busy": round(max((bz[s] for s in siblings if s in bz), default=0.0), 4),
           "others_busy_cpus": round(sum(bz[c] for c in others), 4),
           "seconds": round(b["mono"] - a["mono"], 3)}
    reasons = []
    if rec["cpu_busy"] > QUIET_MAX_BUSY:
        reasons.append(f"CPU {cpu} {rec['cpu_busy']:.3f} busy")
    if rec["siblings_busy"] > QUIET_MAX_BUSY:
        reasons.append(f"SMT sibling {rec['siblings_busy']:.3f} busy")
    if rec["others_busy_cpus"] > OTHERS_MAX_BUSY_CPUS:
        reasons.append(f"other CPUs {rec['others_busy_cpus']:.2f} CPUs busy")
    rec["quiet"] = not reasons
    rec["reasons"] = reasons
    return rec


def quiet_window(cpu: int, siblings: set[int], seconds: float = QUIET_WINDOW_S, proc_stat: Path = PROC_STAT) -> dict:
    a = snapshot(proc_stat)
    time.sleep(seconds)
    return window(a, snapshot(proc_stat), cpu, siblings)


def during(a: dict, b: dict, cpu: int, siblings: set[int]) -> dict:
    """The chunk itself: foreign time on the measured CPU, the siblings, the others."""
    hz = os.sysconf("SC_CLK_TCK")
    wall = max(b["mono"] - a["mono"], 1e-9)
    allc = set(a["ticks"]) & set(b["ticks"])
    cpu_busy_s = (b["ticks"][cpu][0] - a["ticks"][cpu][0]) / hz if cpu in allc else 0.0
    own_s = b["own_s"] - a["own_s"]
    foreign_s = max(0.0, cpu_busy_s - own_s)
    bz = busy(a, b, allc)
    others = sorted(allc - {cpu} - siblings)
    return {"wall_s": round(wall, 3), "cpu_busy_s": round(cpu_busy_s, 3), "own_cpu_s": round(own_s, 3),
            "foreign_s": round(foreign_s, 3), "foreign_frac": round(foreign_s / wall, 5),
            "siblings_busy": round(max((bz[s] for s in siblings if s in bz), default=0.0), 4),
            "others_busy_cpus": round(sum(bz[c] for c in others), 4)}


def verdict(pre: dict, run: dict, post: dict) -> dict:
    reasons = [f"before: {r}" for r in pre.get("reasons", [])] + [f"after: {r}" for r in post.get("reasons", [])]
    if run["foreign_frac"] > FOREIGN_MAX_FRAC:
        reasons.append(f"foreign time on the measured CPU {run['foreign_frac']:.4f} of the chunk")
    if run["siblings_busy"] > SIBLING_MAX_BUSY:
        reasons.append(f"SMT sibling {run['siblings_busy']:.4f} busy during the chunk")
    if run["others_busy_cpus"] > OTHERS_MAX_BUSY_CPUS:
        reasons.append(f"other CPUs {run['others_busy_cpus']:.2f} CPUs busy during the chunk")
    return {"verdict": "CLEAN" if not reasons else "CONTAMINATED", "reasons": reasons,
            "before": pre, "during": run, "after": post, "thresholds": THRESHOLDS}


def pinned_cpu() -> int | None:
    """The CPU this process is pinned to, or None when its affinity mask holds more than one."""
    aff = os.sched_getaffinity(0)
    return next(iter(aff)) if len(aff) == 1 else None
