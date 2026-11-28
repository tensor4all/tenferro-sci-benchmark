#!/usr/bin/env bash
# Builds the `gsl` arm: `ai-run build --mem 4G -- arms/gsl/build.sh`. GSL 2.8 is built from the
# pinned GNU release tarball into arms/_deps/gsl-2.8/prefix (static, build-lib.sh) on the first
# run, then linked statically into this executable alone.
set -euo pipefail
ARM=gsl
LIBRARY="GNU Scientific Library"
VERSION="2.8"
LICENCE="GPL-3.0-or-later"
LANGUAGE="C (called from C++)"
TOOLS="g++ gcc"
source "$(dirname "$0")/../cxx-harness/scripts/common.sh"
source arms/gsl/build-lib.sh
DEPS="[$GSL_DEP]"
P="$DEPS_DIR/gsl-$GSL_VER/prefix"
EXTRA_JSON='{"error_handling": "plain gsl_sf_* forms; gsl_set_error_handler records the error (status 1) instead of aborting"}'
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Iarms/gsl/obj -I"$P/include" -c arms/gsl/main.cpp -o arms/gsl/obj/main.o
rec g++ arms/gsl/obj/main.o arms/gsl/obj/harness.o "$P/lib/libgsl.a" "$P/lib/libgslcblas.a" -lm -o arms/gsl/bin/gsl
write_info
run_recorded
