#!/usr/bin/env bash
# Builds the `boost-nopromote` arm: `cpp/arms/boost-nopromote/build.sh` (source cpp/arms/boost/main.cpp,
# variant 2; see its header).
set -euo pipefail
ARM=boost-nopromote
VARIANT=2
EXTRA_CXXFLAGS=""
EXTRA_LIBS=""
EXTRA_JSON='{"policy": "default except domain/pole/overflow/evaluation/rounding_error = errno_on_error, promote_double<false>", "promote_double": false, "evaluation_type": "double"}'
source "$(dirname "$0")/../boost/build-common.sh"
