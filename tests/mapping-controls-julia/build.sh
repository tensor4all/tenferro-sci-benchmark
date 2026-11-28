#!/usr/bin/env bash
# Builds the Julia negative controls: `ai-run build --mem 4G -- tests/mapping-controls-julia/build.sh`, then
# `uv run --python 3.12 python -I scripts/check_mapping.py --arm-bin
# tests/mapping-controls-julia/bin/mapping-controls-julia --arm-name mapping-controls-julia --no-notes
# --out docs/mapping-controls-julia` (every cell must be MAPPING). The Julia arms' environment and flags.
set -euo pipefail
source "$(dirname "$0")/../../arms/julia-harness/scripts/common.sh"
julia_instantiate tests/mapping-controls-julia
julia_precompile tests/mapping-controls-julia MappingControlsJulia
julia_wrapper tests/mapping-controls-julia/bin/mapping-controls-julia tests/mapping-controls-julia MappingControlsJulia
