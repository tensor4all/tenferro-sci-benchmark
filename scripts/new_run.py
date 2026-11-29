"""Print the directory of a new run: data/results/<target_profile>/<suite_id>/<UTC YYYYMMDD_HHMMSS>.

    uv run --python 3.12 python -I scripts/new_run.py --suite cpu/accuracy [--profile zen3plus-cpu]

The profile is --profile or $BENCHMARK_TARGET_PROFILE and must be declared in
benchmarks/profiles.yaml. Nothing is created; run_eval.py and time_suite.py plan write the
directory and its run.yaml.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import layout, runrecord  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--suite", required=True, choices=sorted(runrecord.SUITES))
    ap.add_argument("--profile", default=None)
    args = ap.parse_args()
    d = runrecord.new_run_dir(args.suite, runrecord.target_profile(args.profile))
    if d.exists():
        sys.exit(f"{layout.rel(d)} exists")
    print(layout.rel(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
