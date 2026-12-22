#!/usr/bin/env bash
# Builds the Rust arm of the minimize and interpolate suites against extern/tenferro-sci-rs, a clean
# checkout of tenferro-sci-rs at exactly pins/tenferro-sci-rs.rev (scripts/setup_extern_deps.sh).
#
#   src/solvers/build.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/../.." && pwd)"
TENFERRO_SCI_RS_UPDATE=1 "$ROOT/scripts/setup_extern_deps.sh"
cargo build --release --locked --manifest-path "$DIR/Cargo.toml" --target-dir "$DIR/target"
