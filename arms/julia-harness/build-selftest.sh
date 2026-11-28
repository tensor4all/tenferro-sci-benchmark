#!/usr/bin/env bash
# Builds the toy arm of the Julia harness's tests with the arms' environment and flags
# (arms/julia-harness/scripts/common.sh): `ai-run build --mem 3G -- arms/julia-harness/build-selftest.sh`, then
# `uv run --python 3.12 python -I -m pytest arms/julia-harness/tests`.
set -euo pipefail
source "$(dirname "$0")/scripts/common.sh"
julia_instantiate arms/julia-harness/selftest
julia_precompile arms/julia-harness/selftest HarnessSelftest
julia_wrapper arms/julia-harness/bin/julia-harness-selftest arms/julia-harness/selftest HarnessSelftest
