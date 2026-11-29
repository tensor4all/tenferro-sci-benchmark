#!/usr/bin/env bash
# Builds the toy arm of the Julia harness's tests with the arms' environment and flags
# (scripts/julia/julia-harness/scripts/common.sh): `scripts/julia/julia-harness/build-selftest.sh`, then
# `uv run --python 3.12 python -I -m pytest tests/harness/test_julia_harness.py`.
set -euo pipefail
source "$(dirname "$0")/scripts/common.sh"
julia_instantiate scripts/julia/julia-harness/selftest
julia_precompile scripts/julia/julia-harness/selftest HarnessSelftest
julia_wrapper scripts/julia/julia-harness/bin/julia-harness-selftest scripts/julia/julia-harness/selftest HarnessSelftest
