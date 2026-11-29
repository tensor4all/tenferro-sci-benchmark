#!/usr/bin/env bash
# Builds the `russell_lab` arm: `src/arms/russell_lab/build.sh`. The crate version and its
# crates.io checksum are pinned in the committed Cargo.lock (used with --locked) and recorded in
# build-info.json.
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=russell_lab
export LIBRARY="russell_lab (Russell)"
export VERSION=5.6.0
export LICENCE="MIT"
export LIB_CRATES="russell_lab"
exec "$ARM_DIR/../../harness/scripts/build-arm.sh"
