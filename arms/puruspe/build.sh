#!/usr/bin/env bash
# Builds the `puruspe` arm: `ai-run build --mem 4G -- arms/puruspe/build.sh`. The crate version and its
# crates.io checksum are pinned in the committed Cargo.lock (used with --locked) and recorded in
# build-info.json.
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=puruspe
export LIBRARY="puruspe"
export VERSION=0.4.4
export LICENCE="MIT OR Apache-2.0"
export LIB_CRATES="puruspe"
exec "$ARM_DIR/../rust-harness/scripts/build-arm.sh"
