#!/usr/bin/env bash
# Builds the `libquadmath` arm: `cpp/arms/libquadmath/build.sh`. The library
# is GCC's libquadmath (system GCC); the shared object's path and SHA-256 are recorded.
set -euo pipefail
ARM=libquadmath
LIBRARY="GCC libquadmath (system GCC)"
LIBQ="$(readlink -f "$(gcc -print-file-name=libquadmath.so)")"
VERSION="gcc $(gcc -dumpfullversion) ($(basename "$LIBQ"))"
LICENCE="LGPL-2.1-or-later"
LANGUAGE="C (called from C++)"
source "$(dirname "$0")/../../harness/scripts/common.sh"
DEPS="[{\"name\": \"libquadmath\", \"version\": \"$VERSION\", \"source\": \"system ($LIBQ)\", \"sha256\": \"$(sha256 "$LIBQ")\", \"licence\": \"$LICENCE\"}]"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/libquadmath/obj -c cpp/arms/libquadmath/main.cpp -o cpp/arms/libquadmath/obj/main.o
rec g++ cpp/arms/libquadmath/obj/main.o cpp/arms/libquadmath/obj/harness.o -lquadmath -o cpp/arms/libquadmath/bin/libquadmath
write_info
run_recorded
