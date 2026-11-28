#!/usr/bin/env bash
# Builds the `arb106` arm: `ai-run build --mem 6G -- arms/arb106/build.sh`. GMP and MPFR
# (arms/mpfr106/build-lib.sh) and FLINT 3.6.0 (build-lib.sh) are built from their pinned release
# tarballs into arms/_deps on the first run (FLINT took 90 s wall with make -j4 here), then linked
# statically.
set -euo pipefail
ARM=arb106
LIBRARY="Arb (FLINT) at 106-bit precision"
VERSION="FLINT 3.6.0 (MPFR 4.2.2, GMP 6.3.0)"
LICENCE="LGPL-3.0-or-later (FLINT, MPFR); LGPL-3.0-or-later OR GPL-2.0-or-later (GMP)"
LANGUAGE="C (called from C++)"
TOOLS="g++ gcc"
source "$(dirname "$0")/../cxx-harness/scripts/common.sh"
source arms/mpfr106/build-lib.sh
source arms/arb106/build-lib.sh
DEPS="[$FLINT_DEP, $GMP_DEP, $MPFR_DEP]"
EXTRA_JSON='{"working_precision_bits": 106, "df64_input": "the exact ball hi + lo (arf_add at ARF_PREC_EXACT, radius 0)", "df64_output": "midpoint: hi = RN(mid), lo = RN(mid - hi); a non-finite ball is NaN with status 1", "flint_cflags": "FLINT Makefile _CFLAGS = -g -O2 -DNDEBUG (configure adds -g)"}'
F="${FLINT_PREFIX#$ROOT/}"; M="${MPFR_PREFIX#$ROOT/}"; G="${GMP_PREFIX#$ROOT/}"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Iarms/arb106/obj -I"$F/include" -I"$M/include" -I"$G/include" -c arms/arb106/main.cpp -o arms/arb106/obj/main.o
rec g++ arms/arb106/obj/main.o arms/arb106/obj/harness.o "$F/lib/libflint.a" "$M/lib/libmpfr.a" "$G/lib/libgmp.a" -lpthread -lm -o arms/arb106/bin/arb106
write_info
run_recorded
