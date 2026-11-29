#!/usr/bin/env bash
# Builds the `veberic-lambertw` arm: `cpp/arms/veberic-lambertw/build.sh`.
# Source: a git checkout of DarkoVeberic/LambertW at the pinned commit; LambertW.cc is compiled
# with the arms' flags (the repository's own Makefile also uses -O2).
set -euo pipefail
ARM=veberic-lambertw
COMMIT=c214605a70eba6015f124a86aabf204a612f2ac0
LIBRARY="LambertW (Darko Veberic), utl::LambertW<branch>"
VERSION="$COMMIT"
LICENCE="BSD-2-Clause option of the README's dual GPL-2.0 / BSD-2-Clause licence (file headers: GPL-3.0-or-later)"
LANGUAGE="C++"
source "$(dirname "$0")/../../harness/scripts/common.sh"
"$HARNESS/scripts/fetch.sh" git lambertw-veberic https://github.com/DarkoVeberic/LambertW.git "$COMMIT"
L="$DEPS_DIR/lambertw-veberic/src"
DEPS="[{\"name\": \"LambertW\", \"version\": \"$COMMIT\", \"source\": \"https://github.com/DarkoVeberic/LambertW.git\", \"commit\": \"$(git -C "$L" rev-parse HEAD)\", \"licence\": \"BSD-2-Clause (LICENSE-BSD-2C.txt) or GPL-2.0 (README); file headers GPL-3.0-or-later\", \"used\": \"LambertW.cc, LambertW.h, Horner.h\"}]"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -I"$L" -c "$L/LambertW.cc" -o cpp/arms/veberic-lambertw/obj/LambertW.o
rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -Icpp/arms/veberic-lambertw/obj -I"$L" -c cpp/arms/veberic-lambertw/main.cpp -o cpp/arms/veberic-lambertw/obj/main.o
rec g++ cpp/arms/veberic-lambertw/obj/main.o cpp/arms/veberic-lambertw/obj/harness.o cpp/arms/veberic-lambertw/obj/LambertW.o -o cpp/arms/veberic-lambertw/bin/veberic-lambertw
write_info
run_recorded
