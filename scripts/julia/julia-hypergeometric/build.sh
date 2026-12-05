#!/usr/bin/env bash
# Builds the pinned HypergeometricFunctions.jl v2 arm.
set -euo pipefail
ARM=julia-hypergeometric
MODULE=ArmHypergeometric
LIB_PACKAGES=HypergeometricFunctions
LIBRARY="HypergeometricFunctions.jl (JuliaMath)"
LICENCE="MIT"
source "$(dirname "$0")/../julia-harness/scripts/common.sh"
VERSION="HypergeometricFunctions.jl $(sed -n 's/^HypergeometricFunctions = "=\(.*\)"/\1/p' scripts/julia/$ARM/Project.toml)"
build_julia_arm
