#!/usr/bin/env bash
# Builds the `julia-lambertw` arm: `scripts/julia/julia-lambertw/build.sh`. Installs exactly
# scripts/julia/julia-lambertw/Manifest.toml into the project-local depot extern/deps/julia-depot (gitignored), writes
# build-info.json, precompiles the arm package with the run flags and writes bin/julia-lambertw
# (scripts/julia/julia-harness/scripts/common.sh).
set -euo pipefail
ARM=julia-lambertw
MODULE=ArmLambertW
LIB_PACKAGES=LambertW
LIBRARY="LambertW.jl (J. Lapeyre)"
LICENCE="MIT (LambertW.jl LICENSE)"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="LambertW $(sed -n 's/^LambertW = "=\(.*\)"/\1/p' scripts/julia/$ARM/Project.toml)"
build_julia_arm
