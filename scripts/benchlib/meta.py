"""Provenance shared by every generator: versions, the campaign commit, file hashes."""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PROTOCOL_VERSION = 1


def git_state(path: Path = ROOT) -> dict:
    rev = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "-C", str(path), "status", "--porcelain", "--untracked-files=no"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return {"commit": rev, "dirty": bool(dirty)}


def versions() -> dict:
    import flint
    import gmpy2
    import mpmath
    import numpy
    import yaml

    return {
        "python": sys.version.split()[0],
        "python_flint": flint.__version__,
        "flint": getattr(flint, "__FLINT_VERSION__", None),
        "gmpy2": gmpy2.version(),
        "mpfr": gmpy2.mpfr_version(),
        "gmp": gmpy2.mp_version(),
        "numpy": numpy.__version__,
        "mpmath": mpmath.__version__,
        "pyyaml": yaml.__version__,
        "platform": platform.platform(),
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def measured_pin() -> str:
    return (ROOT / "pins" / "tenferro-sci-rs.rev").read_text().strip()
