#!/usr/bin/env bash
# Builds the `julia-bessels` arm: `scripts/julia/julia-bessels/build.sh`. Installs exactly
# scripts/julia/julia-bessels/Manifest.toml into the project-local depot extern/deps/julia-depot (gitignored), writes
# build-info.json, precompiles the arm package with the run flags and writes bin/julia-bessels
# (scripts/julia/julia-harness/scripts/common.sh).
set -euo pipefail
ARM=julia-bessels
MODULE=ArmBessels
LIB_PACKAGES=Bessels
LIBRARY="Bessels.jl (JuliaMath)"
LICENCE="MIT (Bessels.jl LICENSE)"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="Bessels $(sed -n 's/^Bessels = "=\(.*\)"/\1/p' scripts/julia/$ARM/Project.toml)"
build_julia_arm
