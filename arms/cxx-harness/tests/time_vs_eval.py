"""Checks, on real arms, that the timed loops compute what `eval` computes: for every entry an arm
lists, the first --points points of its set-R input files (every order) go through `eval` and
through `time` in both modes (one repetition, 5 ms priming, 1 ms per repetition), and the
`outputs_sha256` of `time` must equal the SHA-256 of `eval`'s output. Prints only counts and the
cells that differ; the timing fields are discarded (this is not a measurement).

    ai-run build --mem 3G -- uv run --python 3.12 python -I arms/cxx-harness/tests/time_vs_eval.py \\
        --arms glibc,xsf --points 4096

`--modes throughput` limits the modes (the SciPy arm has no latency mode). The script calls each
arm's `bin/<arm>`, so it also runs the Julia arms and the SciPy arm. `--drop-status` leaves out
the points whose `eval` status is 1 before timing (a Julia call that throws ends `time`, as the
harnesses do not catch in the timed loops): the cell is then `eval` and `time` on the rest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from benchlib.functions import FUNCS, ORDERS, stem  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", required=True)
    ap.add_argument("--points", type=int, default=4096)
    ap.add_argument("--orders", default=",".join(map(str, ORDERS)))
    ap.add_argument("--modes", default="throughput,latency")
    ap.add_argument("--drop-status", action="store_true")
    args = ap.parse_args()
    orders = [int(n) for n in args.orders.split(",")]
    equal, differ, failed, dropped = 0, [], [], 0
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for arm in args.arms.split(","):
            exe = ROOT / "arms" / arm / "bin" / arm
            listed = [json.loads(l) for l in subprocess.run([str(exe), "list"], capture_output=True, text=True, check=True).stdout.splitlines()]
            for e in listed:
                f, ty = e["function"], e["type"]
                w = 2 if ty == "df64" else 1
                for n in (orders if FUNCS[f].has_order else [None]):
                    src = ROOT / "inputs" / "data" / "R" / f"{stem(f, n, ty)}.bin"
                    inp, out = td / "in.bin", td / "out.bin"
                    inp.write_bytes(src.read_bytes()[: args.points * 8 * w])
                    o = ["--order", str(n)] if n is not None else []
                    r = subprocess.run([str(exe), "eval", "--function", f, "--type", ty, "--input", str(inp), "--output", str(out), *o], capture_output=True, text=True)
                    if r.returncode:
                        failed.append((arm, f, ty, n, "eval", r.stderr.strip()[:200]))
                        continue
                    st = out.with_name(out.name + ".status")
                    if args.drop_status and st.exists() and any(st.read_bytes()):
                        keep = [i for i, b in enumerate(st.read_bytes()) if b == 0]
                        b = inp.read_bytes()
                        inp.write_bytes(b"".join(b[i * 8 * w:(i + 1) * 8 * w] for i in keep))
                        dropped += len(st.read_bytes()) - len(keep)
                        st.unlink()
                        r = subprocess.run([str(exe), "eval", "--function", f, "--type", ty, "--input", str(inp), "--output", str(out), *o], capture_output=True, text=True)
                        if r.returncode or (st.exists() and any(st.read_bytes())):
                            failed.append((arm, f, ty, n, "eval after drop", r.stderr.strip()[:200]))
                            continue
                    h = hashlib.sha256(out.read_bytes()).hexdigest()
                    for mode in args.modes.split(","):
                        r = subprocess.run([str(exe), "time", "--function", f, "--type", ty, "--input", str(inp), *o, "--mode", mode,
                                            "--prime-ms", "5", "--reps", "1", "--min-rep-ms", "1"], capture_output=True, text=True)
                        if r.returncode:
                            failed.append((arm, f, ty, n, mode, r.stderr.strip()[:200]))
                            continue
                        if json.loads(r.stdout)["outputs_sha256"] == h:
                            equal += 1
                        else:
                            differ.append((arm, f, ty, n, mode))
    print(f"{equal} cells equal bit for bit, {len(differ)} differ, {len(failed)} failed"
          + (f"; {dropped} points with status 1 left out" if args.drop_status else ""))
    for d in differ:
        print("DIFFER", *d)
    for d in failed:
        print("FAILED", *d)
    return 1 if differ or failed else 0


if __name__ == "__main__":
    sys.exit(main())
