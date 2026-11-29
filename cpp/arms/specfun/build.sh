#!/usr/bin/env bash
# Builds the `specfun` arm: `cpp/arms/specfun/build.sh`.
#
# Source: ACM TOMS Algorithm 715 as netlib distributes it, https://netlib.org/toms/715.gz (one
# Fortran 77 file of the SPECFUN packets, their test drivers and MACHAR), pinned by SHA-256.
# The packets used are cut out of it by line range (each range is checked to start with the
# expected SUBROUTINE line, to end before the next unit, and to contain no PROGRAM), and the
# double-precision version is selected as the file's own header instructs ("If a single (double)
# precision version is desired, change all occurrences of CS (CD) in columns 1 and 2 to
# blanks"): `CD` in columns 1-2 becomes two blanks; nothing else is changed. The extracted file
# is cpp/arms/specfun/obj/toms715_dp.f; its SHA-256 is recorded too.
set -euo pipefail
ARM=specfun
URL=https://netlib.org/toms/715.gz
SHA=20b54bd1fc540544045d96c4090dc38dfe909d8c62699824d88c1d07c5652448
LIBRARY="SPECFUN (W. J. Cody), ACM TOMS Algorithm 715"
VERSION="TOMS 715 (netlib 715.gz, SHA-256 $SHA)"
LICENCE="ACM Software Copyright and License Agreement (netlib.org/toms: 'Use of ACM Algorithms is subject to the ACM Software Copyright and License Agreement')"
LANGUAGE="Fortran 77 (gfortran), called from C++ through bind(C) wrappers"
TOOLS="g++ gfortran"
source "$(dirname "$0")/../../harness/scripts/common.sh"
"$HARNESS/scripts/fetch.sh" url toms715 "$URL" "$SHA"
SRC=$DEPS_DIR/toms715/download/715.gz
OUT=cpp/arms/specfun/obj/toms715_dp.f
# unit name, first line, last line (inclusive) in the unpacked 715 file
RANGES=(
  "CALCEI 5543 6057"
  "CALCI0 7669 7939"
  "CALCI1 8324 8597"
  "CALJY0 9287 9726"
  "CALJY1 10055 10470"
  "CALCK0 10471 10753"
  "CALCK1 11022 11296"
)
TMP=cpp/arms/specfun/obj/715.txt
gzip -dc "$SRC" > "$TMP"
: > "$OUT"
for r in "${RANGES[@]}"; do
  set -- $r
  first="$(sed -n "${2}p" "$TMP")"
  case "$first" in "      SUBROUTINE $1(ARG,RESULT,"*) ;; *) echo "error: line $2 is '$first', not SUBROUTINE $1" >&2; exit 1 ;; esac
  next="$(sed -n "$(( $3 + 1 ))p" "$TMP")"
  case "$next" in *SUBROUTINE*|*PROGRAM*) ;; *) echo "error: line $(( $3 + 1 )) ('$next') does not start the next unit" >&2; exit 1 ;; esac
  last="$(sed -n "${3}p" "$TMP")"
  [ "$(echo $last)" = "END" ] || { echo "error: line $3 is '$last', not END" >&2; exit 1; }
  if sed -n "${2},${3}p" "$TMP" | grep -q "^ *PROGRAM"; then echo "error: $1 range holds a PROGRAM" >&2; exit 1; fi
  sed -n "${2},${3}p" "$TMP" | sed 's/^CD/  /' >> "$OUT"
done
rm -f "$TMP"
DEPS="[{\"name\": \"toms715\", \"version\": \"TOMS 715\", \"source\": \"$URL\", \"sha256\": \"$SHA\", \"licence\": \"ACM Software Copyright and License Agreement\", \"extracted\": \"$(printf '%s; ' "${RANGES[@]}")\", \"extracted_sha256\": \"$(sha256 "$OUT")\", \"edit\": \"CD in columns 1-2 -> blanks (the file's documented double-precision selection)\"}]"
compile_harness
rec gfortran "${FFLAGS_ARM[@]}" -std=legacy -c "$OUT" -o cpp/arms/specfun/obj/toms715_dp.o
rec gfortran "${FFLAGS_ARM[@]}" -J cpp/arms/specfun/obj -c cpp/arms/specfun/specfun_c.f90 -o cpp/arms/specfun/obj/specfun_c.o
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/specfun/obj -c cpp/arms/specfun/main.cpp -o cpp/arms/specfun/obj/main.o
rec g++ cpp/arms/specfun/obj/main.o cpp/arms/specfun/obj/harness.o cpp/arms/specfun/obj/specfun_c.o cpp/arms/specfun/obj/toms715_dp.o -lgfortran -o cpp/arms/specfun/bin/specfun
write_info
run_recorded
