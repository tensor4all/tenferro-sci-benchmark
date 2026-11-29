"""scripts/benchlib/isolation.py: the per-CPU counters, the quiet window and the self-check verdict
of a timed chunk (docs/timing-policy.md), on synthetic /proc/stat snapshots."""

from benchlib import isolation


def snap(ticks, own_s=0.0, mono=0.0):
    """ticks: {cpu: (busy, total)}"""
    return {"ticks": ticks, "own_s": own_s, "mono": mono}


def test_parse_cpulist():
    assert isolation.parse_cpulist("8-9") == {8, 9}
    assert isolation.parse_cpulist("0,2-3,7\n") == {0, 2, 3, 7}


def test_snapshot_reads_proc_stat(tmp_path):
    p = tmp_path / "stat"
    p.write_text("cpu  10 0 10 100 5 0 0 0 0 0\ncpu0 1 0 1 50 2 0 0 0 0 0\ncpu1 9 0 9 50 3 0 1 0 0 0\nintr 1 2\n")
    s = isolation.snapshot(p)
    assert s["ticks"] == {0: (2, 54), 1: (19, 72)}  # busy excludes idle and iowait


def test_quiet_window():
    a = snap({0: (0, 0), 1: (0, 0), 2: (0, 0), 3: (0, 0)}, mono=0.0)
    b = snap({0: (2, 100), 1: (1, 100), 2: (60, 100), 3: (30, 100)}, mono=1.0)
    w = isolation.window(a, b, cpu=0, siblings={1})
    assert w["quiet"] and w["others_busy_cpus"] == 0.9
    b = snap({0: (10, 100), 1: (1, 100), 2: (60, 100), 3: (50, 100)}, mono=1.0)
    w = isolation.window(a, b, cpu=0, siblings={1})
    assert not w["quiet"] and len(w["reasons"]) == 2  # the CPU and the others


def test_self_check_counts_foreign_time_on_the_measured_cpu():
    hz = isolation.os.sysconf("SC_CLK_TCK")
    a = snap({0: (0, 0), 1: (0, 0)}, own_s=0.0, mono=0.0)
    # 100 s of wall time; the CPU was busy 100 s, 99 s of it this process's own: 1 % foreign
    b = snap({0: (100 * hz, 100 * hz), 1: (0, 100 * hz)}, own_s=99.0, mono=100.0)
    d = isolation.during(a, b, cpu=0, siblings={1})
    assert d["foreign_frac"] == 0.01
    quiet = {"quiet": True, "reasons": []}
    assert isolation.verdict(quiet, d, quiet)["verdict"] == "CLEAN"
    b = snap({0: (100 * hz, 100 * hz), 1: (0, 100 * hz)}, own_s=95.0, mono=100.0)  # 5 % foreign
    v = isolation.verdict(quiet, isolation.during(a, b, 0, {1}), quiet)
    assert v["verdict"] == "CONTAMINATED" and "foreign time" in v["reasons"][0]
    b = snap({0: (100 * hz, 100 * hz), 1: (10 * hz, 100 * hz)}, own_s=100.0, mono=100.0)  # the sibling 10 % busy
    v = isolation.verdict(quiet, isolation.during(a, b, 0, {1}), quiet)
    assert v["verdict"] == "CONTAMINATED" and "SMT sibling" in v["reasons"][0]


def test_a_busy_window_before_or_after_contaminates():
    d = {"foreign_frac": 0.0, "siblings_busy": 0.0, "others_busy_cpus": 0.0}
    v = isolation.verdict({"quiet": False, "reasons": ["CPU 8 0.2 busy"]}, d, {"quiet": True, "reasons": []})
    assert v["verdict"] == "CONTAMINATED" and v["reasons"] == ["before: CPU 8 0.2 busy"]
