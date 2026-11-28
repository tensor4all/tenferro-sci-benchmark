#!/usr/bin/env bash
# Builds the `scirs2-special` arm: `ai-run build --mem 4G -- arms/scirs2-special/build.sh`. The crate version and its
# crates.io checksum are pinned in the committed Cargo.lock (used with --locked) and recorded in
# build-info.json.
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=scirs2-special
export LIBRARY="scirs2-special (SciRS2)"
export VERSION=0.6.5
export LICENCE="Apache-2.0"
export LIB_CRATES="scirs2-special scirs2-core"
exec "$ARM_DIR/../rust-harness/scripts/build-arm.sh"
