#!/usr/bin/env bash
# Builds arms one after another, each with its own build.sh (docs/arm-contract.md, "Building").
#
#   scripts/build_arms.sh                 # every arm of benchmarks/cpu/accuracy.yaml
#   scripts/build_arms.sh specials xsf    # the named arms
#   scripts/build_arms.sh --selftests     # the harnesses' toy arms (tests/harness) and the
#                                         # negative controls (tests/mapping-controls*)
#
# Build from a committed checkout: every build-info.json records the campaign commit and whether
# the checkout was dirty, and scripts/run_eval.py refuses an arm built from a dirty one. The
# `specials` arm needs extern/tenferro-sci-rs at the pin (scripts/setup_extern_deps.sh). Peak
# memory is about 1-2 GB per Rust arm (fat LTO) and up to about 4 GB for arb106 (FLINT).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY=(uv run --python 3.12 python -I)

if [[ "${1:-}" == "--selftests" ]]; then
    cpp/harness/build-selftest.sh
    scripts/julia/julia-harness/build-selftest.sh
    tests/mapping-controls-cxx/build.sh
    tests/mapping-controls-julia/build.sh
    (cd tests/mapping-controls && RUSTFLAGS="" cargo build --release --locked)  # target/release/mapping-controls
    exit 0
fi

if [[ $# -eq 0 ]]; then
    mapfile -t arms < <("${PY[@]}" -c 'import sys, yaml; [print(a["name"]) for a in yaml.safe_load(open(sys.argv[1]))["arms"]]' \
                        benchmarks/cpu/accuracy.yaml)
else
    arms=("$@")
fi
for arm in "${arms[@]}"; do
    dir="$("${PY[@]}" -c 'import sys; sys.path.insert(0, "scripts"); from benchlib import layout; print(layout.rel(layout.arm_dir(sys.argv[1])))' "$arm")"
    echo "[build_arms] $arm ($dir)" >&2
    "$dir/build.sh"
done
