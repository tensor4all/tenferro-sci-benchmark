#!/usr/bin/env bash
set -euo pipefail
export ARM_DIR="$(cd "$(dirname "$0")" && pwd)"
export ARM=mathru
export LIBRARY="mathru"
export VERSION=0.16.2
export LICENCE="Apache-2.0 OR MIT"
export LIB_CRATES="mathru"
exec "$ARM_DIR/../../harness/scripts/build-arm.sh"
