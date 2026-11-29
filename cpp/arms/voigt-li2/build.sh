#!/usr/bin/env bash
# Builds the `voigt-li2` arm: `cpp/arms/voigt-li2/build.sh`. Source: the
# GitHub release archive of Expander/polylogarithm v7.0.0 (the tag's source tarball), pinned by
# SHA-256; only src/cpp/Li2.cpp (with its headers) is compiled.
set -euo pipefail
ARM=voigt-li2
URL=https://github.com/Expander/polylogarithm/archive/refs/tags/v7.0.0.tar.gz
SHA=0dad8e0fa4757bf18cf72dbf679182ec4c62d1373e1df140b2a4155051683ad9
LIBRARY="Polylogarithm (Alexander Voigt), polylogarithm::Li2(double)"
VERSION="7.0.0"
LICENCE="MIT"
LANGUAGE="C++"
source "$(dirname "$0")/../../harness/scripts/common.sh"
"$HARNESS/scripts/fetch.sh" url polylogarithm-7.0.0 "$URL" "$SHA"
unpack "$DEPS_DIR/polylogarithm-7.0.0/download/v7.0.0.tar.gz" "$DEPS_DIR/polylogarithm-7.0.0/src"
P="$DEPS_DIR/polylogarithm-7.0.0/src/polylogarithm-7.0.0/src/cpp"
DEPS="[{\"name\": \"polylogarithm\", \"version\": \"7.0.0\", \"source\": \"$URL\", \"sha256\": \"$SHA\", \"licence\": \"MIT\", \"used\": \"src/cpp/Li2.cpp\", \"Li2.cpp_sha256\": \"$(sha256 "$P/Li2.cpp")\"}]"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$P" -c "$P/Li2.cpp" -o cpp/arms/voigt-li2/obj/Li2.o
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/voigt-li2/obj -I"$P" -c cpp/arms/voigt-li2/main.cpp -o cpp/arms/voigt-li2/obj/main.o
rec g++ cpp/arms/voigt-li2/obj/main.o cpp/arms/voigt-li2/obj/harness.o cpp/arms/voigt-li2/obj/Li2.o -o cpp/arms/voigt-li2/bin/voigt-li2
write_info
run_recorded
