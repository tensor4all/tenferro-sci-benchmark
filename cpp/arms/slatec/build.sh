#!/usr/bin/env bash
# Builds Netlib SLATEC DCHU and its Netlib-resolved dependency set as a standalone arm.
set -euo pipefail
ARM=slatec
LIBRARY="SLATEC FNLIB DCHU"
VERSION="SLATEC 4.1 DCHU dependency bundle"
LICENCE="public domain (SLATEC)"
LANGUAGE="Fortran 77, called from C++"
TOOLS="g++ gfortran"
source "$(dirname "$0")/../../harness/scripts/common.sh"

URL='https://netlib.org/cgi-bin/netlibfiles.pl?filename=%2Fslatec%2Ffnlib%2Fdchu.f'
SHA=b08d570284512369a5b54c0e8f54246c43514c89a2d8f736458bda26dfd69fc0
PKG="$DEPS_DIR/slatec-dchu/download/dchu-dependencies.txt"
mkdir -p "$(dirname "$PKG")"
if [ ! -f "$PKG" ] || [ "$(sha256 "$PKG")" != "$SHA" ]; then
  curl -fsSL -X POST -d 'format=txt&filename=slatec/fnlib/dchu.f' "$URL" -o "$PKG"
fi
[ "$(sha256 "$PKG")" = "$SHA" ] || { echo "error: SLATEC dependency package hash mismatch" >&2; exit 1; }
SOURCE=cpp/arms/slatec/obj/dchu-dependencies.f
cp "$PKG" "$SOURCE"
DEPS="$(printf '[{"name":"slatec-dchu","version":"SLATEC FNLIB DCHU plus Netlib dependencies","source":"%s (POST format=txt)","sha256":"%s","licence":"public domain","local_support":["D1MACH IEEE constants","XERMSG status recorder","XGETF/XSETF/XERCLR state support"]}]' "$URL" "$SHA")"
EXTRA_JSON='{"error_handling": "Netlib XERMSG replaced by a status-recording stub with XGETF/XSETF/XERCLR state support; D1MACH uses IEEE binary64 intrinsics"}'

compile_harness
rec gfortran "${FFLAGS_ARM[@]}" -std=legacy -ffixed-line-length-none -c "$SOURCE" -o cpp/arms/slatec/obj/dchu-dependencies.o
rec gfortran "${FFLAGS_ARM[@]}" -std=legacy -c cpp/arms/slatec/d1mach.f -o cpp/arms/slatec/obj/d1mach.o
rec gfortran "${FFLAGS_ARM[@]}" -std=legacy -c cpp/arms/slatec/xermsg.f -o cpp/arms/slatec/obj/xermsg.o
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/slatec/obj -c cpp/arms/slatec/main.cpp -o cpp/arms/slatec/obj/main.o
rec g++ cpp/arms/slatec/obj/main.o cpp/arms/slatec/obj/harness.o cpp/arms/slatec/obj/dchu-dependencies.o cpp/arms/slatec/obj/d1mach.o cpp/arms/slatec/obj/xermsg.o -lgfortran -o cpp/arms/slatec/bin/slatec
write_info
run_recorded
