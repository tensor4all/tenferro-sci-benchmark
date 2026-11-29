#!/usr/bin/env bash
# Builds the `mpfr106` arm: `cpp/arms/mpfr106/build.sh`. GMP 6.3.0 and MPFR
# 4.2.2 are built from their pinned release tarballs into extern/deps (build-lib.sh, with their
# own `make check`) on the first run, then linked statically.
set -euo pipefail
ARM=mpfr106
LIBRARY="GNU MPFR at 106-bit precision (on GMP)"
VERSION="MPFR 4.2.2, GMP 6.3.0"
LICENCE="LGPL-3.0-or-later (MPFR); LGPL-3.0-or-later OR GPL-2.0-or-later (GMP)"
LANGUAGE="C (called from C++)"
TOOLS="g++ gcc"
source "$(dirname "$0")/../../harness/scripts/common.sh"
source cpp/arms/mpfr106/build-lib.sh
DEPS="[$GMP_DEP, $MPFR_DEP]"
EXTRA_JSON='{"working_precision_bits": 106, "df64_input": "hi + lo added exactly (mpfr_add at 2300 bits, then mpfr_prec_round to mpfr_min_prec)", "df64_output": "hi = mpfr_get_d(y, RNDN), lo = mpfr_get_d(y - hi, RNDN) (y - hi exact)"}'
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/mpfr106/obj -I"${MPFR_PREFIX#$ROOT/}/include" -I"${GMP_PREFIX#$ROOT/}/include" -c cpp/arms/mpfr106/main.cpp -o cpp/arms/mpfr106/obj/main.o
rec g++ cpp/arms/mpfr106/obj/main.o cpp/arms/mpfr106/obj/harness.o "${MPFR_PREFIX#$ROOT/}/lib/libmpfr.a" "${GMP_PREFIX#$ROOT/}/lib/libgmp.a" -o cpp/arms/mpfr106/bin/mpfr106
write_info
run_recorded
