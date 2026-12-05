#!/usr/bin/env bash
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=hypergeometric
export LIBRARY="hypergeometric"
export VERSION=0.1.5
export LICENCE="MIT OR Apache-2.0"
export LIB_CRATES="hypergeometric"
exec "$ARM_DIR/../../harness/scripts/build-arm.sh"
