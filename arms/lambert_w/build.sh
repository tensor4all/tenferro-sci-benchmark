#!/usr/bin/env bash
# Builds the `lambert_w` arm: `ai-run build --mem 4G -- arms/lambert_w/build.sh`. The crate version and its
# crates.io checksum are pinned in the committed Cargo.lock (used with --locked) and recorded in
# build-info.json.
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=lambert_w
export LIBRARY="lambert_w"
export VERSION=2.1.12
export LICENCE="MIT OR Apache-2.0"
export LIB_CRATES="lambert_w libm"
exec "$ARM_DIR/../rust-harness/scripts/build-arm.sh"
