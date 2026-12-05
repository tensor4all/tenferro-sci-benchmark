#!/usr/bin/env bash
# Builds ACM TOMS Algorithm 707 CONHYP from the official Netlib distribution.
set -euo pipefail
ARM=toms707
LIBRARY="ACM TOMS Algorithm 707 CONHYP"
VERSION="TOMS 18(3), 1992, Algorithm 707"
LICENCE="ACM Algorithms Policy (non-commercial use with retained notices and citation)"
LANGUAGE="Fortran 77, called from C++"
TOOLS="g++ gfortran"
source "$(dirname "$0")/../../harness/scripts/common.sh"

URL=https://netlib.org/toms/707.gz
SHA=246a64c3aae233bb87c784ce596156e848bd310823620829b8e69e53e4d99d39
"$HARNESS/scripts/fetch.sh" url toms707 "$URL" "$SHA"
SRC="$DEPS_DIR/toms707/download/707.gz"
RAW=cpp/arms/toms707/obj/707.txt
OUT=cpp/arms/toms707/obj/707-conhyp.f
gzip -dc "$SRC" > "$RAW"
grep -q '^      PROGRAM SAMPLE' "$RAW" || { echo "error: TOMS 707 sample-program marker missing" >&2; exit 1; }
awk 'BEGIN {keep=1} /^      PROGRAM SAMPLE/ {keep=0} keep {print}' "$RAW" > "$OUT"
rm -f "$RAW"
EXTRACTED_SHA="$(sha256 "$OUT")"
DEPS="$(printf '[{"name":"toms707","version":"ACM TOMS Algorithm 707 / Netlib 707.gz","source":"%s","sha256":"%s","licence":"ACM Software Copyright and License Agreement","extracted_sha256":"%s","excluded":"sample program only"}]' "$URL" "$SHA" "$EXTRACTED_SHA")"
EXTRA_JSON='{"entry_point": "CONHYP via T4A_CONHYP_REAL; LNCHF=0, IP=10", "distribution": "source fetched at build time; original copyright and algorithm citation retained"}'

compile_harness
rec gfortran "${FFLAGS_ARM[@]}" -fdefault-real-8 -fdefault-double-8 -std=legacy -ffixed-line-length-none -c "$OUT" -o cpp/arms/toms707/obj/707-conhyp.o
rec gfortran "${FFLAGS_ARM[@]}" -std=legacy -c cpp/arms/toms707/conhyp_real.f -o cpp/arms/toms707/obj/conhyp_real.o
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/toms707/obj -c cpp/arms/toms707/main.cpp -o cpp/arms/toms707/obj/main.o
rec g++ cpp/arms/toms707/obj/main.o cpp/arms/toms707/obj/harness.o cpp/arms/toms707/obj/707-conhyp.o cpp/arms/toms707/obj/conhyp_real.o -lgfortran -o cpp/arms/toms707/bin/toms707
write_info
run_recorded
