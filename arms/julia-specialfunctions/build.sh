#!/usr/bin/env bash
# Builds the `julia-specialfunctions` arm: `ai-run build --mem 4G -- arms/julia-specialfunctions/build.sh`. Installs exactly
# arms/julia-specialfunctions/Manifest.toml into the project-local depot arms/_deps/julia-depot (gitignored), writes
# build-info.json, precompiles the arm package with the run flags and writes bin/julia-specialfunctions
# (arms/julia-harness/scripts/common.sh).
set -euo pipefail
ARM=julia-specialfunctions
MODULE=ArmSpecialFunctions
LIB_PACKAGES=SpecialFunctions
LIBRARY="SpecialFunctions.jl (JuliaMath)"
LICENCE="MIT (SpecialFunctions.jl LICENSE.md); AMOS via OpenSpecFun_jll (public domain), OpenLibm (BSD-style, MIT, ISC)"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="SpecialFunctions $(sed -n 's/^SpecialFunctions = "=\(.*\)"/\1/p' arms/$ARM/Project.toml)"
build_julia_arm
