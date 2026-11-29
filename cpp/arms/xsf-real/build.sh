#!/usr/bin/env bash
# Builds the `xsf-real` arm: `cpp/arms/xsf-real/build.sh`. xsf is header-only; it is
# fetched as a git checkout at the pinned commit into extern/deps/xsf-31177fd/src (gitignored).
set -euo pipefail
ARM=xsf-real
XSF_COMMIT=31177fd9a458539cf05c04d215341245d0245e53
LIBRARY="scipy/xsf (C++ headers)"
VERSION="$XSF_COMMIT"
LICENCE="BSD-3-Clause (xsf LICENSE; bundled code per LICENSES_bundled.txt)"
LANGUAGE="C++"
source "$(dirname "$0")/../../harness/scripts/common.sh"
"$HARNESS/scripts/fetch.sh" git xsf-31177fd https://github.com/scipy/xsf.git "$XSF_COMMIT"
XSF="$DEPS_DIR/xsf-31177fd/src"
DEPS="[{\"name\": \"xsf\", \"version\": \"$XSF_COMMIT\", \"source\": \"https://github.com/scipy/xsf.git\", \"commit\": \"$(git -C "$XSF" rev-parse HEAD)\", \"licence\": \"BSD-3-Clause\"}]"
EXTRA_JSON='{"scipy_entry_points": "scipy v1.16.3 scipy/special/_special_ufuncs.cpp and xsf_wrappers.cpp", "sf_error": "compiled with -DSP_SPECFUN_ERROR; xsf::set_error records the status (cpp/arms/xsf/sf_error.hpp)"}'
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" -DSP_SPECFUN_ERROR -I"$HARNESS/include" -Icpp/arms/xsf -Icpp/arms/xsf-real/obj -I"$XSF/include" -c cpp/arms/xsf-real/main.cpp -o cpp/arms/xsf-real/obj/main.o
rec g++ cpp/arms/xsf-real/obj/main.o cpp/arms/xsf-real/obj/harness.o -o cpp/arms/xsf-real/bin/xsf-real
write_info
run_recorded
