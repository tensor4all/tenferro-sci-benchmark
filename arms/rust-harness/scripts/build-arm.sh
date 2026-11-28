#!/usr/bin/env bash
# Builds one Rust arm (docs/arm-contract.md "Building"). Called by arms/<arm>/build.sh, which
# sets ARM, LIBRARY, VERSION, LICENCE and LIB_CRATES (the registry crates whose version and
# checksum are recorded) and optionally EXTRA_JSON (a JSON object merged into the record).
#
# Run it through the job gate: `ai-run build --mem 4G -- arms/<arm>/build.sh`.
#
# Steps: write arms/<arm>/build-info.json (embedded into the binary, printed by `info`), then
# `cargo build --release --locked` with an empty RUSTFLAGS (no target-cpu; the profile of
# protocol §6 is in the arm's Cargo.toml), then copy the binary to arms/<arm>/bin/<arm>; and the
# panic probe (profile eval-probe, panic = "unwind") to arms/<arm>/bin/<arm>-panic-probe.
set -euo pipefail
: "${ARM:?}" "${LIBRARY:?}" "${VERSION:?}" "${LICENCE:?}" "${LIB_CRATES:?}"
ARM_DIR="${ARM_DIR:?set by arms/<arm>/build.sh}"
ROOT="$(cd "$ARM_DIR/../.." && pwd)"
cd "$ARM_DIR"
[ -f Cargo.lock ] || { echo "error: $ARM_DIR/Cargo.lock missing (it is committed and used with --locked)" >&2; exit 1; }

unset CARGO_ENCODED_RUSTFLAGS
export RUSTFLAGS=""
export CARGO_TARGET_DIR="$ARM_DIR/target"
export CARGO_INCREMENTAL=0
PY=(uv run --no-project --python 3.12 python -I)

ARM="$ARM" LIBRARY="$LIBRARY" VERSION="$VERSION" LICENCE="$LICENCE" LIB_CRATES="$LIB_CRATES" \
EXTRA_JSON="${EXTRA_JSON:-{\}}" ROOT="$ROOT" ARM_DIR="$ARM_DIR" "${PY[@]}" - <<'PY'
import hashlib, json, os, subprocess, tomllib
from pathlib import Path

arm_dir, root = Path(os.environ["ARM_DIR"]), Path(os.environ["ROOT"])
def run(*a, cwd=None):
    return subprocess.run(a, capture_output=True, text=True, check=True, cwd=cwd).stdout.strip()
lock_bytes = (arm_dir / "Cargo.lock").read_bytes()
lock = tomllib.loads(lock_bytes.decode())
pkgs = {p["name"]: p for p in lock["package"]}
crates = []
for name in os.environ["LIB_CRATES"].split():
    p = pkgs[name]
    crates.append({"name": name, "version": p["version"], "source": p.get("source", "path"),
                   "checksum": p.get("checksum")})
manifest = tomllib.loads((arm_dir / "Cargo.toml").read_text())
prof = manifest["profile"]["release"]
rustc = run("rustc", "-vV")
rv = dict(l.split(": ", 1) for l in rustc.splitlines()[1:] if ": " in l)
dirty = bool(run("git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"))
info = {
    "arm": os.environ["ARM"],
    "library": os.environ["LIBRARY"],
    "version": os.environ["VERSION"],
    "licence": os.environ["LICENCE"],
    "language": "Rust",
    "compiler": rustc.splitlines()[0] + f" (LLVM {rv.get('LLVM version')}, host {rv.get('host')})",
    "flags": "cargo build --release --locked; RUSTFLAGS=\"\"; profile.release "
             + ", ".join(f"{k}={json.dumps(v)}" for k, v in sorted(prof.items())),
    "cargo": run("cargo", "--version"),
    "crates": crates,
    "cargo_lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
    "campaign": {"commit": run("git", "-C", str(root), "rev-parse", "HEAD"), "dirty": dirty},
    "harness": "arms/rust-harness",
    "panic_probe": "bin/" + os.environ["ARM"] + "-panic-probe: the same source built with profile "
                   "eval-probe (release, panic=unwind); eval uses it only to list the inputs that panic",
}
info.update(json.loads(os.environ["EXTRA_JSON"]))
new = json.dumps(info, indent=1) + "\n"
p = arm_dir / "build-info.json"
if not p.exists() or p.read_text() != new:  # keep the mtime when unchanged (no needless rebuild)
    p.write_text(new)
PY

cargo build --release --locked
cargo build --profile eval-probe --locked
BIN_NAME="$("${PY[@]}" -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1],"rb"))["bin"][0]["name"])' Cargo.toml)"
mkdir -p bin
cp "$CARGO_TARGET_DIR/release/$BIN_NAME" "bin/$ARM"
cp "$CARGO_TARGET_DIR/eval-probe/$BIN_NAME" "bin/$ARM-panic-probe"
echo "built $ARM_DIR/bin/$ARM ($(sha256sum "bin/$ARM" | cut -c1-16)...)"
