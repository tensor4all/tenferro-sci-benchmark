#!/usr/bin/env bash
# Builds the `glibc` arm: `ai-run build --mem 2G -- arms/glibc/build.sh`. The library is the
# system libm; its version and the SHA-256 of the shared object are recorded in build-info.json.
set -euo pipefail
ARM=glibc
LIBRARY="GNU C Library libm (system)"
LIBM="$(gcc -print-file-name=libm.so.6)"
LIBM_REAL="$(readlink -f "$LIBM")"
VERSION="$(ldd --version | awk 'NR==1 {print $NF}')"
LICENCE="LGPL-2.1-or-later"
LANGUAGE="C (called from C++)"
source "$(dirname "$0")/../cxx-harness/scripts/common.sh"
DEPS="[{\"name\": \"libm\", \"version\": \"$VERSION\", \"source\": \"system ($LIBM_REAL)\", \"sha256\": \"$(sha256 "$LIBM_REAL")\", \"licence\": \"$LICENCE\"}]"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Iarms/glibc/obj -c arms/glibc/main.cpp -o arms/glibc/obj/main.o
rec g++ arms/glibc/obj/main.o arms/glibc/obj/harness.o -lm -o arms/glibc/bin/glibc
write_info
run_recorded
