#!/usr/bin/env bash
# Fetches one pinned source for a C/C++/Fortran arm into extern/deps/<name>/ (gitignored).
#
#   fetch.sh url  <name> <url> <sha256> [<url> <sha256> ...]  # files, each checked by SHA-256
#   fetch.sh git  <name> <repo-url> <commit>                    # a git checkout at that commit
#
# Downloads are untrusted data: each <name> gets its own new, empty directory
# (extern/deps/<name>/download for files, extern/deps/<name>/src for a git checkout), nothing in it
# is run here, and an archive is only listed and unpacked (tar/gzip), never executed. A file whose
# SHA-256 is not the pinned one is deleted and the fetch fails. If the directory already holds
# the verified files (or the checkout at the pinned commit), nothing is downloaded again.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
DEPS="$ROOT/extern/deps"
kind="${1:?url|git}"; name="${2:?name}"; shift 2
dir="$DEPS/$name"
case "$kind" in
url)
  mkdir -p "$dir/download"
  while [ $# -gt 0 ]; do
    url="$1"; sum="$2"; shift 2
    f="$dir/download/$(basename "$url")"
    if [ -f "$f" ] && [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$sum" ]; then
      continue
    fi
    rm -f "$f"
    curl -fsSL --retry 3 -o "$f.part" "$url"
    got="$(sha256sum "$f.part" | cut -d' ' -f1)"
    if [ "$got" != "$sum" ]; then
      rm -f "$f.part"
      echo "error: $url has SHA-256 $got, pinned $sum" >&2
      exit 1
    fi
    mv "$f.part" "$f"
  done
  ;;
git)
  url="$1"; commit="$2"
  if [ -d "$dir/src/.git" ] && [ "$(git -C "$dir/src" rev-parse HEAD)" = "$commit" ] \
     && [ -z "$(git -C "$dir/src" status --porcelain)" ]; then
    exit 0
  fi
  rm -rf "$dir/src"
  mkdir -p "$dir"
  git -c advice.detachedHead=false clone -q --no-checkout "$url" "$dir/src"
  git -C "$dir/src" -c advice.detachedHead=false checkout -q "$commit"
  got="$(git -C "$dir/src" rev-parse HEAD)"
  [ "$got" = "$commit" ] || { echo "error: $url checked out $got, pinned $commit" >&2; exit 1; }
  ;;
*) echo "usage: fetch.sh url|git ..." >&2; exit 2 ;;
esac
