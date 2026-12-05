#!/usr/bin/env bash
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=numra-special
export LIBRARY="numra-special"
export VERSION=0.1.5
export LICENCE="Numra Academic and Research License (Non-Commercial)"
export LIB_CRATES="numra-special numra-core"
exec "$ARM_DIR/../../harness/scripts/build-arm.sh"
