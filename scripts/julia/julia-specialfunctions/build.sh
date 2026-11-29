#!/usr/bin/env bash
# Builds the `julia-specialfunctions` arm: `scripts/julia/julia-specialfunctions/build.sh`. Installs exactly
# scripts/julia/julia-specialfunctions/Manifest.toml into the project-local depot extern/deps/julia-depot (gitignored), writes
# build-info.json, precompiles the arm package with the run flags and writes bin/julia-specialfunctions
# (scripts/julia/julia-harness/scripts/common.sh).
set -euo pipefail
ARM=julia-specialfunctions
MODULE=ArmSpecialFunctions
LIB_PACKAGES=SpecialFunctions
LIBRARY="SpecialFunctions.jl (JuliaMath)"
LICENCE="MIT (SpecialFunctions.jl LICENSE.md); AMOS via OpenSpecFun_jll (public domain), OpenLibm (BSD-style, MIT, ISC)"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="SpecialFunctions $(sed -n 's/^SpecialFunctions = "=\(.*\)"/\1/p' scripts/julia/$ARM/Project.toml)"
build_julia_arm
