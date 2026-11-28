"""Writes arms/<arm>/build-info.json and arms/<arm>/obj/build-info.inc (the same JSON as a C++
raw string literal, embedded into the arm and printed by `info`). Called by
arms/cxx-harness/scripts/common.sh (`write_info`) with the record in environment variables:

ARM, LIBRARY, VERSION, LICENCE, LANGUAGE; COMMANDS (JSON list of the exact build commands, run
from the repository root); DEPS (JSON list of the pinned sources); TOOLS (space-separated
compiler executables whose `--version` is recorded); EXTRA_JSON (an object merged in).
"""

import json
import os
import subprocess
from pathlib import Path

root = Path(os.environ["ROOT"])
arm_dir = Path(os.environ["ARM_DIR"])


def run(*a):
    return subprocess.run(a, capture_output=True, text=True, check=True).stdout.strip()


commands = json.loads(os.environ["COMMANDS"])
dirty = bool(run("git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"))
tools = os.environ.get("TOOLS", "g++").split()
info = {
    "arm": os.environ["ARM"],
    "library": os.environ["LIBRARY"],
    "version": os.environ["VERSION"],
    "licence": os.environ["LICENCE"],
    "language": os.environ["LANGUAGE"],
    "compiler": "; ".join(run(t, "--version").splitlines()[0] for t in tools),
    "flags": " && ".join(commands),
    "commands": commands,
    "deps": json.loads(os.environ.get("DEPS", "[]")),
    "glibc": run("ldd", "--version").splitlines()[0],
    "campaign": {"commit": run("git", "-C", str(root), "rev-parse", "HEAD"), "dirty": dirty},
    "harness": "arms/cxx-harness",
}
info.update(json.loads(os.environ.get("EXTRA_JSON") or "{}"))
text = json.dumps(info, indent=1) + "\n"
(arm_dir / "build-info.json").write_text(text)
assert ")BUILDINFO\"" not in text
(arm_dir / "obj").mkdir(exist_ok=True)
(arm_dir / "obj" / "build-info.inc").write_text('R"BUILDINFO(' + text + ')BUILDINFO"\n')
