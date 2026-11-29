"""Writes scripts/scipy_arm/build-info.json (called by scripts/scipy_arm/build.sh with the arm's own interpreter,
`scripts/scipy_arm/.venv/bin/python -I`). Records the interpreter, the installed numpy and SciPy with the
exact wheel files and SHA-256 that uv.lock pins for this platform, SciPy's and numpy's own build
configuration (compilers, BLAS), the shared libraries bundled in the wheels with their SHA-256,
the xsf commit SciPy 1.16.3 vendors (checked by build.sh against the sdist), the command line and
the campaign commit. Environment: ROOT, XSF_VENDORED_JSON (the sdist check), CMDLINE.
"""

import hashlib
import json
import os
import platform
import subprocess
import sys
import sysconfig
import tomllib
from importlib import metadata
from pathlib import Path

import numpy as np
import scipy

root = Path(os.environ["ROOT"])
arm = root / "scripts" / "scipy_arm"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*a) -> str:
    return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, check=True).stdout.strip()


lock = tomllib.loads((arm / "uv.lock").read_text())
pkgs = {p["name"]: p for p in lock["package"]}
deps = []
for name in ("numpy", "scipy"):
    dist = metadata.distribution(name)
    tags = [l.split(": ", 1)[1] for l in (dist.read_text("WHEEL") or "").splitlines() if l.startswith("Tag: ")]
    cand = [w for w in pkgs[name]["wheels"] if any(t.replace("_", "") in Path(w["url"]).name.replace("_", "") or
                                                   all(part in Path(w["url"]).name for part in t.split("-"))
                                                   for t in tags)]
    libs = sorted(f for f in dist.files or [] if ".libs/" in str(f) and str(f).endswith(tuple([".so"] + [f".so.{i}" for i in range(10)]) ) or
                  (".libs/" in str(f) and ".so" in str(f)))
    deps.append({
        "name": name,
        "version": dist.version,
        "licence": dist.metadata.get("License-Expression") or "BSD-3-Clause (the wheel's LICENSE.txt; no License-Expression in its metadata)",
        "wheel_tags": tags,
        "wheel": [{"file": Path(w["url"]).name, "url": w["url"], "sha256": w["hash"].split(":", 1)[1]} for w in cand],
        "sdist": {"url": pkgs[name]["sdist"]["url"], "sha256": pkgs[name]["sdist"]["hash"].split(":", 1)[1]},
        "bundled_libraries": [{"file": str(f), "sha256": sha(Path(dist.locate_file(f)))} for f in sorted(set(libs))],
    })

sc_cfg = scipy.show_config(mode="dicts")
np_cfg = np.show_config(mode="dicts")
info = {
    "arm": "scipy",
    "library": "SciPy (scipy.special ufuncs)",
    "version": scipy.__version__,
    "licence": "BSD-3-Clause (SciPy; bundled code per LICENSES_bundled.txt; the wheels bundle libgfortran and libquadmath, GPL-3.0 with the GCC runtime exception, and OpenBLAS, BSD-3-Clause)",
    "language": "Python (ufunc over an array)",
    "compiler": f"CPython {platform.python_version()} ({sys.version.split(chr(10))[0]}); SciPy wheel built with "
                + ", ".join(f"{k} {v.get('name', '')} {v.get('version', '')}".strip() for k, v in sc_cfg["Compilers"].items()),
    "flags": os.environ["CMDLINE"],
    "python": {"version": platform.python_version(), "executable": sys.executable, "implementation": sys.version,
               "platform": sysconfig.get_platform()},
    "deps": deps,
    "scipy_build": {"compilers": sc_cfg["Compilers"], "machine": sc_cfg.get("Machine Information"),
                    "build_dependencies": sc_cfg["Build Dependencies"]},
    "numpy_build": {"blas": np_cfg["Build Dependencies"].get("blas"), "simd": np_cfg.get("SIMD Extensions")},
    "blas": "irrelevant: scipy.special's ufuncs (cephes, AMOS, specfun, xsf) call no BLAS or LAPACK routine; "
            "OPENBLAS_NUM_THREADS=1 is set so that importing numpy/scipy starts no BLAS threads",
    "xsf_vendored": json.loads(os.environ["XSF_VENDORED_JSON"]),
    "env": "OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1, python -I",
    "uv_lock_sha256": sha(arm / "uv.lock"),
    "pyproject_sha256": sha(arm / "pyproject.toml"),
    "arm_py_sha256": sha(arm / "arm.py"),
    "campaign": {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain", "--untracked-files=no"))},
    "harness": "scripts/scipy_arm/arm.py (ufunc over the array; no compiled harness)",
}
(arm / "build-info.json").write_text(json.dumps(info, indent=1) + "\n")
print("wrote scripts/scipy_arm/build-info.json")
