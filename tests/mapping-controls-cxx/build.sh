#!/usr/bin/env bash
# Builds the C++ negative controls: `ai-run build --mem 3G -- tests/mapping-controls-cxx/build.sh`,
# then `uv run --python 3.12 python -I scripts/check_mapping.py --arm-bin
# tests/mapping-controls-cxx/bin/mapping-controls-cxx --arm-name mapping-controls-cxx --no-notes
# --out docs/mapping-controls-cxx` (every cell must be MAPPING). Uses the xsf checkout of the xsf
# arm (arms/xsf/build.sh fetches it) and the arms' flags.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
arms/cxx-harness/scripts/fetch.sh git xsf-31177fd https://github.com/scipy/xsf.git 31177fd9a458539cf05c04d215341245d0245e53
mkdir -p tests/mapping-controls-cxx/bin
g++ -std=c++17 -O2 -DNDEBUG -Iarms/cxx-harness/include -Iarms/_deps/xsf-31177fd/src/include \
  tests/mapping-controls-cxx/main.cpp arms/cxx-harness/src/harness.cpp -lquadmath \
  -o tests/mapping-controls-cxx/bin/mapping-controls-cxx
echo "built tests/mapping-controls-cxx/bin/mapping-controls-cxx"
