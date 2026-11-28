#!/usr/bin/env bash
# Builds the `boost` arm: `ai-run build --mem 4G -- arms/boost/build.sh` (source arms/boost/main.cpp,
# variant 1; see its header).
set -euo pipefail
ARM=boost
VARIANT=1
EXTRA_CXXFLAGS=""
EXTRA_LIBS=""
EXTRA_JSON='{"policy": "default except domain/pole/overflow/evaluation/rounding_error = errno_on_error", "promote_double": true, "evaluation_type": "double promoted to long double (x87, 64-bit significand)"}'
source "$(dirname "$0")/../boost/build-common.sh"
