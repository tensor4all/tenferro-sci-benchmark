#!/usr/bin/env bash
# Builds the `specials` arm from a clean checkout of tenferro-sci-rs at exactly the pin.
#
#   ai-run build --mem 4G -- arms/specials/build.sh
#
# The adapter (src/main.rs) lives in this campaign repository; the library comes from
# arms/specials/src-pin, a local `git clone` of tenferro-sci-rs (default: the sibling checkout
# ../tenferro-sci-rs, override with TENFERRO_SCI_RS_REPO) checked out detached at
# pins/tenferro-sci-rs.rev. A clone, not a worktree, so the measured repository itself is not
# touched. An existing src-pin is verified, never moved: the build refuses if its HEAD is not the
# pin or its tree is not clean (untracked files included).
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$ARM_DIR/../.." && pwd)"
PIN="$(tr -d '[:space:]' < "$ROOT/pins/tenferro-sci-rs.rev")"
SRC="$ARM_DIR/src-pin"
UPSTREAM="${TENFERRO_SCI_RS_REPO:-$(cd "$ROOT/.." && pwd)/tenferro-sci-rs}"

if [ ! -e "$SRC" ]; then
  git clone --quiet --no-checkout "$UPSTREAM" "$SRC"
  git -C "$SRC" -c advice.detachedHead=false checkout --quiet --detach "$PIN"
fi
HEAD="$(git -C "$SRC" rev-parse HEAD)"
if [ "$HEAD" != "$PIN" ]; then
  echo "error: $SRC is at $HEAD, the pin is $PIN; remove it or check out the pin" >&2
  exit 1
fi
if [ -n "$(git -C "$SRC" status --porcelain --untracked-files=all)" ]; then
  echo "error: $SRC is not clean:" >&2
  git -C "$SRC" status --short >&2
  exit 1
fi

# The library's own dependency versions (its Cargo.lock at the pin) must be the ones linked here.
uv run --no-project --python 3.12 python -I - "$SRC/Cargo.lock" "$ARM_DIR/Cargo.lock" <<'PY'
import sys, tomllib
up, here = (tomllib.load(open(p, "rb")) for p in sys.argv[1:3])
def ver(lock, name):
    return sorted((p["version"], p.get("checksum")) for p in lock["package"] if p["name"] == name)
bad = [n for n in ("xprec", "few_special_functions", "num-traits") if ver(up, n) != ver(here, n)]
if bad:
    sys.exit(f"error: Cargo.lock differs from the pinned tenferro-sci-rs Cargo.lock for {bad}")
PY

export ARM=specials
export LIBRARY="specials (tenferro-sci-rs crates/specials)"
export VERSION="$PIN"
export LICENCE="(MIT OR Apache-2.0) AND BSD-3-Clause AND BSL-1.0 AND MIT"
export LIB_CRATES="specials xprec few_special_functions num-traits"
export EXTRA_JSON="{\"measured_pin\": \"$PIN\", \"src_pin\": {\"path\": \"arms/specials/src-pin\", \"commit\": \"$HEAD\", \"clean\": true, \"cloned_from\": \"$UPSTREAM\"}}"
exec "$ARM_DIR/../rust-harness/scripts/build-arm.sh"
