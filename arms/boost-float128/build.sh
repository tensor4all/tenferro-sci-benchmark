#!/usr/bin/env bash
# Builds the `boost-float128` arm: `ai-run build --mem 4G -- arms/boost-float128/build.sh` (source arms/boost/main.cpp,
# variant 3; see its header).
set -euo pipefail
ARM=boost-float128
VARIANT=3
EXTRA_CXXFLAGS="-fext-numeric-literals"
EXTRA_LIBS="-lquadmath"
EXTRA_JSON='{"policy": "default except domain/pole/overflow/evaluation/rounding_error = errno_on_error", "evaluation_type": "boost::multiprecision::float128 (__float128, libquadmath)", "df64_input": "(__float128)hi + (__float128)lo (exact when the pair fits in 113 bits)", "df64_output": "hi = RN(y), lo = RN(y - hi)"}'
source "$(dirname "$0")/../boost/build-common.sh"
