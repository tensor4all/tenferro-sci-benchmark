#!/usr/bin/env bash
set -euo pipefail

# Prepares the repository-local external checkouts (`extern/`, gitignored).
#
#   ./scripts/setup_extern_deps.sh
#
# extern/tenferro-sci-rs: the measured library, a clean clone of tenferro-sci-rs checked out
# detached at exactly pins/tenferro-sci-rs.rev. src/arms/specials (and tests/mapping-controls) take
# the `tsci-specials` crate (`specials` before tenferro-sci-rs f9c6ad7) from it by a path dependency, and src/arms/specials/build.sh refuses to build
# unless its HEAD is the pin and its tree is clean (untracked files included).
#
#   TENFERRO_SCI_RS_REPO    clone source (default https://github.com/tensor4all/tenferro-sci-rs.git).
#                           A pin that is not on GitHub yet (docs/worklogs: the measured pins were
#                           local commits) needs a local checkout here, e.g. ../tenferro-sci-rs.
#   TENFERRO_SCI_RS_UPDATE  1: fetch and check out the pin in an existing clean checkout.
#                           Default: an existing checkout is reused as it is and only verified.
#
# Third-party sources (Boost, GSL, GMP, MPFR, FLINT, xsf, SPECFUN, the Voigt and Veberic sources, the
# SciPy sdist) are not fetched here: each arm's build.sh fetches what it needs into extern/deps/<name>/
# (cpp/harness/scripts/fetch.sh), each file checked against its pinned SHA-256 or git commit, and
# reuses a verified copy. The Julia arms install their committed Manifest.toml into the depot
# extern/deps/julia-depot. extern/archive/ holds archived arm binaries (earlier pins of `specials`),
# which are records, not dependencies.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
EXTERN_DIR="$PROJECT_DIR/extern"
PIN_FILE="$PROJECT_DIR/pins/tenferro-sci-rs.rev"
PIN="$(tr -d '[:space:]' < "$PIN_FILE")"
REPO="${TENFERRO_SCI_RS_REPO:-https://github.com/tensor4all/tenferro-sci-rs.git}"
UPDATE="${TENFERRO_SCI_RS_UPDATE:-0}"
DEST="$EXTERN_DIR/tenferro-sci-rs"

log() { printf '[setup_extern_deps] %s\n' "$*" >&2; }

require_clean() {
    if [[ -n "$(git -C "$DEST" status --porcelain --untracked-files=all)" ]]; then
        log "extern/tenferro-sci-rs has local changes; the measured checkout must be clean:"
        git -C "$DEST" status --short >&2
        return 1
    fi
}

checkout_pin() {
    if ! git -C "$DEST" rev-parse --verify --quiet "$PIN^{commit}" >/dev/null; then
        git -C "$DEST" fetch --quiet origin "$PIN" 2>/dev/null || git -C "$DEST" fetch --quiet origin
    fi
    git -C "$DEST" rev-parse --verify --quiet "$PIN^{commit}" >/dev/null || {
        log "the pin $PIN is not in $(git -C "$DEST" remote get-url origin); set TENFERRO_SCI_RS_REPO to a checkout that has it"
        return 1
    }
    git -C "$DEST" -c advice.detachedHead=false checkout --quiet --detach "$PIN"
}

mkdir -p "$EXTERN_DIR/deps" "$EXTERN_DIR/archive"
if [[ -e "$DEST/.git" ]]; then
    log "extern/tenferro-sci-rs exists; reusing it"
    if [[ "$UPDATE" == "1" ]]; then
        require_clean
        checkout_pin
    fi
elif [[ -e "$DEST" ]]; then
    log "$DEST exists but is not a git checkout; remove it"
    exit 1
else
    log "cloning $REPO into extern/tenferro-sci-rs"
    git clone --quiet --no-checkout "$REPO" "$DEST"
    checkout_pin
fi

head="$(git -C "$DEST" rev-parse HEAD)"
if [[ "$head" != "$PIN" ]]; then
    log "extern/tenferro-sci-rs is at $head, the pin is $PIN (TENFERRO_SCI_RS_UPDATE=1 checks out the pin)"
    exit 1
fi
require_clean
log "extern/tenferro-sci-rs at the pin $PIN, clean"
