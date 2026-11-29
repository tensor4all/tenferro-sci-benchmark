#!/usr/bin/env bash
# Builds the `glibc` arm: `cpp/arms/glibc/build.sh`. The library is the
# system libm; its version and the SHA-256 of the shared object are recorded in build-info.json.
set -euo pipefail
ARM=glibc
LIBRARY="GNU C Library libm (system)"
LIBM="$(gcc -print-file-name=libm.so.6)"
LIBM_REAL="$(readlink -f "$LIBM")"
VERSION="$(ldd --version | awk 'NR==1 {print $NF}')"
LICENCE="LGPL-2.1-or-later"
LANGUAGE="C (called from C++)"
source "$(dirname "$0")/../../harness/scripts/common.sh"
DEPS="[{\"name\": \"libm\", \"version\": \"$VERSION\", \"source\": \"system ($LIBM_REAL)\", \"sha256\": \"$(sha256 "$LIBM_REAL")\", \"licence\": \"$LICENCE\"}]"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/glibc/obj -c cpp/arms/glibc/main.cpp -o cpp/arms/glibc/obj/main.o
rec g++ cpp/arms/glibc/obj/main.o cpp/arms/glibc/obj/harness.o -lm -o cpp/arms/glibc/bin/glibc
write_info
run_recorded
