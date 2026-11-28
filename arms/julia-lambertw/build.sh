#!/usr/bin/env bash
# Builds the `julia-lambertw` arm: `ai-run build --mem 4G -- arms/julia-lambertw/build.sh`. Installs exactly
# arms/julia-lambertw/Manifest.toml into the project-local depot arms/_deps/julia-depot (gitignored), writes
# build-info.json, precompiles the arm package with the run flags and writes bin/julia-lambertw
# (arms/julia-harness/scripts/common.sh).
set -euo pipefail
ARM=julia-lambertw
MODULE=ArmLambertW
LIB_PACKAGES=LambertW
LIBRARY="LambertW.jl (J. Lapeyre)"
LICENCE="MIT (LambertW.jl LICENSE)"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="LambertW $(sed -n 's/^LambertW = "=\(.*\)"/\1/p' arms/$ARM/Project.toml)"
build_julia_arm
