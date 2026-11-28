#!/usr/bin/env bash
# Builds the `libm` arm: `ai-run build --mem 4G -- arms/libm/build.sh`. The crate version and its
# crates.io checksum are pinned in the committed Cargo.lock (used with --locked) and recorded in
# build-info.json.
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=libm
export LIBRARY="libm (rust-lang/compiler-builtins; musl/FreeBSD msun port)"
export VERSION=0.2.16
export LICENCE="MIT"
export LIB_CRATES="libm"
exec "$ARM_DIR/../rust-harness/scripts/build-arm.sh"
