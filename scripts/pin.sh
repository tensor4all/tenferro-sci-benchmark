#!/usr/bin/env bash
# Write the measured tenferro-sci-rs revision into pins/tenferro-sci-rs.rev.
# The commit is resolved from the checkout, never typed (rules/benchmark/evidence.md).
# Usage: scripts/pin.sh /path/to/tenferro-sci-rs-checkout
set -euo pipefail
checkout=${1:?usage: scripts/pin.sh <tenferro-sci-rs checkout>}
root=$(cd "$(dirname "$0")/.." && pwd)
rev=$(git -C "$checkout" rev-parse HEAD)
if [ -n "$(git -C "$checkout" status --porcelain)" ]; then
  echo "refusing: $checkout has uncommitted changes" >&2
  exit 1
fi
echo "$rev" > "$root/pins/tenferro-sci-rs.rev"
echo "pinned tenferro-sci-rs $rev ($(git -C "$checkout" rev-parse --abbrev-ref HEAD))"
