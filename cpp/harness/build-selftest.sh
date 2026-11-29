#!/usr/bin/env bash
# Builds the toy arm of the C++ harness's tests with the arms' flags (docs/protocol.md §6: -O2 -DNDEBUG, no
# -march; cpp/harness/scripts/common.sh): `cpp/harness/build-selftest.sh`, then
# `uv run --python 3.12 python -I -m pytest tests/harness/test_cxx_harness.py`.
set -euo pipefail
H="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$H/bin"
g++ -std=c++17 -O2 -DNDEBUG -I"$H/include" "$H/selftest/selftest.cpp" "$H/src/harness.cpp" -o "$H/bin/cxx-harness-selftest"
echo "built $H/bin/cxx-harness-selftest"
