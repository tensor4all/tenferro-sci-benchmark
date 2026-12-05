#!/usr/bin/env bash
# Builds the `specials` arm from a clean checkout of tenferro-sci-rs at exactly the pin.
#
#   src/arms/specials/build.sh
#
# The adapter (src/main.rs) lives in this campaign repository; the library comes from
# extern/tenferro-sci-rs, a clean clone of tenferro-sci-rs checked out detached at
# pins/tenferro-sci-rs.rev by scripts/setup_extern_deps.sh (a clone, not a worktree, so the measured
# repository itself is not touched). The checkout is verified, never moved: the build refuses if its
# HEAD is not the pin or its tree is not clean (untracked files included).
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$ARM_DIR/../../.." && pwd)"
PIN="$(tr -d '[:space:]' < "$ROOT/pins/tenferro-sci-rs.rev")"
SRC="$ROOT/extern/tenferro-sci-rs"

if [ ! -e "$SRC/.git" ]; then
  echo "error: $SRC is missing; run scripts/setup_extern_deps.sh" >&2
  exit 1
fi
HEAD="$(git -C "$SRC" rev-parse HEAD)"
if [ "$HEAD" != "$PIN" ]; then
  echo "error: $SRC is at $HEAD, the pin is $PIN; run TENFERRO_SCI_RS_UPDATE=1 scripts/setup_extern_deps.sh" >&2
  exit 1
fi
if [ -n "$(git -C "$SRC" status --porcelain --untracked-files=all)" ]; then
  echo "error: $SRC is not clean:" >&2
  git -C "$SRC" status --short >&2
  exit 1
fi
ORIGIN="$(git -C "$SRC" remote get-url origin 2>/dev/null || echo unknown)"

# The library's own dependency versions (its Cargo.lock at the pin) must be the ones linked here.
uv run --no-project --python 3.12 python -I - "$SRC/Cargo.lock" "$ARM_DIR/Cargo.lock" <<'PY'
import sys, tomllib
up, here = (tomllib.load(open(p, "rb")) for p in sys.argv[1:3])
def ver(lock, name):
    return sorted((p["version"], p.get("checksum")) for p in lock["package"] if p["name"] == name)
bad = [n for n in ("xprec", "few_special_functions", "num-traits", "num-complex", "colmat", "thiserror")
       if ver(up, n) != ver(here, n)]
if bad:
    sys.exit(f"error: Cargo.lock differs from the pinned tenferro-sci-rs Cargo.lock for {bad}")
PY

export ARM=specials
export LIBRARY="specials (tenferro-sci-rs crates/tsci-specials)"
export VERSION="$PIN"
export LICENCE="(MIT OR Apache-2.0) AND BSD-3-Clause AND BSL-1.0 AND MIT"
export LIB_CRATES="tsci-specials xprec few_special_functions num-traits num-complex colmat thiserror"
export EXTRA_JSON="{\"measured_pin\": \"$PIN\", \"tenferro_sci_rs\": {\"path\": \"extern/tenferro-sci-rs\", \"commit\": \"$HEAD\", \"clean\": true, \"origin\": \"$ORIGIN\"}}"
exec "$ARM_DIR/../../harness/scripts/build-arm.sh"
