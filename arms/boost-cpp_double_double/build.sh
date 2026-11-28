#!/usr/bin/env bash
# Builds the `boost-cpp_double_double` arm: `ai-run build --mem 4G -- arms/boost-cpp_double_double/build.sh` (source arms/boost/main.cpp,
# variant 4; see its header).
set -euo pipefail
ARM=boost-cpp_double_double
VARIANT=4
EXTRA_CXXFLAGS=""
EXTRA_LIBS=""
EXTRA_JSON='{"policy": "default except domain/pole/overflow/evaluation/rounding_error = errno_on_error", "evaluation_type": "boost::multiprecision::cpp_double_double (cpp_double_fp_backend<double>)", "df64_input": "the pair (hi, lo) as the backend", "df64_output": "the backend pair as is"}'
source "$(dirname "$0")/../boost/build-common.sh"
