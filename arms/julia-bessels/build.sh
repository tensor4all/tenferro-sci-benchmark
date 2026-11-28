#!/usr/bin/env bash
# Builds the `julia-bessels` arm: `ai-run build --mem 4G -- arms/julia-bessels/build.sh`. Installs exactly
# arms/julia-bessels/Manifest.toml into the project-local depot arms/_deps/julia-depot (gitignored), writes
# build-info.json, precompiles the arm package with the run flags and writes bin/julia-bessels
# (arms/julia-harness/scripts/common.sh).
set -euo pipefail
ARM=julia-bessels
MODULE=ArmBessels
LIB_PACKAGES=Bessels
LIBRARY="Bessels.jl (JuliaMath)"
LICENCE="MIT (Bessels.jl LICENSE)"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="Bessels $(sed -n 's/^Bessels = "=\(.*\)"/\1/p' arms/$ARM/Project.toml)"
build_julia_arm
