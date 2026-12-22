#!/usr/bin/env bash
# Builds the Rust arm of the minimize and interpolate suites against a clean checkout of
# tenferro-sci-rs at exactly pins/tenferro-sci-rs-solvers.rev.
#
#   src/solvers/build.sh
#
# extern/tenferro-sci-rs-solvers is cloned if missing (from $TENFERRO_SCI_RS_REPO, default GitHub)
# and only verified if present.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/../.." && pwd)"
PIN="$(tr -d '[:space:]' < "$ROOT/pins/tenferro-sci-rs-solvers.rev")"
SRC="$ROOT/extern/tenferro-sci-rs-solvers"
if [ ! -e "$SRC/.git" ]; then
  git clone --quiet --no-checkout "${TENFERRO_SCI_RS_REPO:-https://github.com/tensor4all/tenferro-sci-rs.git}" "$SRC"
  git -C "$SRC" -c advice.detachedHead=false checkout --quiet --detach "$PIN"
fi
if [ "$(git -C "$SRC" rev-parse HEAD)" != "$PIN" ]; then
  echo "error: $SRC is not at the pin $PIN" >&2
  exit 1
fi
if [ -n "$(git -C "$SRC" status --porcelain --untracked-files=all)" ]; then
  echo "error: $SRC is not clean" >&2
  exit 1
fi
cargo build --release --locked --manifest-path "$DIR/Cargo.toml" --target-dir "$DIR/target"
