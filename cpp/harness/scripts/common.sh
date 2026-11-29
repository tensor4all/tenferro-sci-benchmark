# Shared steps of the C/C++/Fortran arms' build.sh (sourced, not run). An arm's build.sh sets
# ARM, LIBRARY, VERSION, LICENCE, LANGUAGE, optionally DEPS (JSON list), TOOLS and EXTRA_JSON,
# fetches and builds its pinned sources, then:
#
#   rec <command...>   # records one build command (run later from the repository root)
#   write_info         # writes build-info.json and obj/build-info.inc with the recorded commands
#   run_recorded       # runs the recorded commands, in order, exactly as recorded
#
# Flags follow docs/protocol.md §6: -O2 for x86-64, no -march (CXXFLAGS_ARM below), plus -DNDEBUG,
# the usual release-build define (CMake's Release and SciPy's meson release builds set it; Rust's
# release profile likewise drops debug_assert!). Without it Boost.Math's BOOST_MATH_ASSERT(x >= 0)
# aborts the process at a NaN argument, so `eval` could not run the B sets. Every arm compiles the
# harness sources itself with its own flags, so the timed loops are the same code.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
HARNESS=cpp/harness
DEPS_DIR=extern/deps
CXXFLAGS_ARM=(-std=c++17 -O2 -DNDEBUG)
CFLAGS_ARM=(-O2 -DNDEBUG)
FFLAGS_ARM=(-O2)
COMMANDS_LIST=()
cd "$ROOT"
ARM_DIR="$ROOT/cpp/arms/$ARM"
mkdir -p "$ARM_DIR/obj" "$ARM_DIR/bin"

rec() {
  local q
  q="$(printf '%q ' "$@")"
  COMMANDS_LIST+=("${q% }")
}

write_info() {
  local cmds
  cmds="$(printf '%s\n' "${COMMANDS_LIST[@]}" | uv run --no-project --python 3.12 python -I -c \
    'import json,sys; print(json.dumps([l for l in sys.stdin.read().split("\n") if l]))')"
  COMMANDS="$cmds" ROOT="$ROOT" ARM_DIR="$ARM_DIR" ARM="$ARM" LIBRARY="$LIBRARY" VERSION="$VERSION" \
    LICENCE="$LICENCE" LANGUAGE="$LANGUAGE" DEPS="${DEPS:-[]}" TOOLS="${TOOLS:-g++}" \
    EXTRA_JSON="${EXTRA_JSON:-{\}}" uv run --no-project --python 3.12 python -I "$HARNESS/scripts/write_info.py"
}

run_recorded() {
  local c
  for c in "${COMMANDS_LIST[@]}"; do
    eval "$c"
  done
  echo "built cpp/arms/$ARM/bin/$ARM ($(sha256sum "cpp/arms/$ARM/bin/$ARM" | cut -c1-16)...)"
}

# The harness compile and the final link, shared by every arm: compile_harness, then link_arm
# with the arm's objects and libraries.
compile_harness() {
  rec g++ "${CXXFLAGS_ARM[@]}" -I"$HARNESS/include" -c "$HARNESS/src/harness.cpp" -o "cpp/arms/$ARM/obj/harness.o"
}

sha256() { sha256sum "$1" | cut -d' ' -f1; }

# unpack <archive> <dest> [members...]: unpacks a verified archive once into the new directory
# <dest> (tar; members limit what is extracted). A marker records the archive's SHA-256, so a
# changed archive is unpacked again into a fresh directory.
unpack() {
  local archive="$1" dest="$2"; shift 2
  local sum; sum="$(sha256 "$archive")"
  if [ -f "$dest/.unpacked" ] && [ "$(cat "$dest/.unpacked")" = "$sum" ]; then return 0; fi
  rm -rf "$dest"; mkdir -p "$dest"
  tar -xf "$archive" -C "$dest" --no-same-owner "$@"
  echo "$sum" > "$dest/.unpacked"
}

# jstr <text>: the text as a JSON string literal (for DEPS records).
jstr() { python3 -I -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$1"; }
