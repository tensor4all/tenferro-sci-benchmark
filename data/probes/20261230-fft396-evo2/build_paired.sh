#!/usr/bin/env bash
# Build the tenferro-fft fft_cubes and strided_width bench executables at both
# revisions of tenferro-sci-rs#396. The head-only bench files are copied into
# the base checkout so the same bench code is timed on both sides.
set -euo pipefail

BASE_SHA=007a9f120b63b2818297a179ea79026d8cded4f6
HEAD_SHA=6520d13685561715af6cd42a776a68e33c71f83d
CHECKOUTS=${P389_CHECKOUTS_DIR:?P389_CHECKOUTS_DIR is required}
TARGET_ROOT=${P389_TARGET_ROOT:?P389_TARGET_ROOT is required}
BUILD_DIR=${P389_BUILD_DIR:?P389_BUILD_DIR is required}
REPO_URL=${P389_TENFERRO_SCI_RS_URL:-https://github.com/tensor4all/tenferro-sci-rs.git}

export PATH="$HOME/.cargo/bin:$PATH"
mkdir -p "$CHECKOUTS" "$TARGET_ROOT" "$BUILD_DIR"

started=$(date -u -Is)
host=$(hostname)
nproc_all=$(nproc --all)
rustc_v=$(rustc -V)
cargo_v=$(cargo --version)

source="$CHECKOUTS/source"
if [[ ! -d "$source/.git" ]]; then
    git clone "$REPO_URL" "$source"
fi
git -C "$source" fetch --prune origin \
    +refs/heads/main:refs/remotes/origin/main \
    +refs/heads/perf/fft-strided-block-394:refs/remotes/origin/perf/fft-strided-block-394
for sha in "$BASE_SHA" "$HEAD_SHA"; do
    git -C "$source" cat-file -e "$sha^{commit}" || {
        git -C "$source" fetch origin "$sha" || true
        git -C "$source" cat-file -e "$sha^{commit}"
    }
done
[[ "$(git -C "$source" merge-base "$BASE_SHA" "$HEAD_SHA")" == "$BASE_SHA" ]] || {
    echo "ERROR: base $BASE_SHA is not merge-base with head $HEAD_SHA" >&2
    exit 2
}

for side in base head; do
    sha=$BASE_SHA
    [[ "$side" == head ]] && sha=$HEAD_SHA
    dest="$CHECKOUTS/$side"
    if [[ ! -d "$dest/.git" ]]; then
        git clone --shared "$source" "$dest"
    fi
    git -C "$dest" checkout --detach --force "$sha"
    git -C "$dest" reset --hard "$sha"
    git -C "$dest" clean -fdx
    [[ "$(git -C "$dest" rev-parse HEAD)" == "$sha" ]] || {
        echo "ERROR: $side checkout is not $sha" >&2
        exit 2
    }
done

# Put the same bench files (and their [[bench]] entries) on the base checkout.
cp "$CHECKOUTS/head/crates/tenferro-fft/benches/fft_cubes.rs" \
   "$CHECKOUTS/base/crates/tenferro-fft/benches/fft_cubes.rs"
cp "$CHECKOUTS/head/crates/tenferro-fft/benches/strided_width.rs" \
   "$CHECKOUTS/base/crates/tenferro-fft/benches/strided_width.rs"
python3 - "$CHECKOUTS/head/crates/tenferro-fft/Cargo.toml" \
          "$CHECKOUTS/base/crates/tenferro-fft/Cargo.toml" <<'PY'
import pathlib, re, sys
head_path, base_path = map(pathlib.Path, sys.argv[1:])
head = head_path.read_text()
base = base_path.read_text()
blocks = []
for name in ("fft_cubes", "strided_width"):
    m = re.search(rf'^\[\[bench\]\]\nname = "{name}"\npath = "[^"]+"\nharness = false\n', head, re.M)
    if not m:
        raise SystemExit(f"head Cargo.toml has no [[bench]] block for {name}")
    blocks.append(m.group(0))
for block in blocks:
    name = re.search(r'name = "([^"]+)"', block).group(1)
    if f'name = "{name}"' in base:
        continue
    if not base.endswith("\n"):
        base += "\n"
    base += "\n" + block
base_path.write_text(base)
PY

sha256sum "$CHECKOUTS/base/crates/tenferro-fft/benches/fft_cubes.rs" \
          "$CHECKOUTS/base/crates/tenferro-fft/benches/strided_width.rs" \
          "$CHECKOUTS/head/crates/tenferro-fft/benches/fft_cubes.rs" \
          "$CHECKOUTS/head/crates/tenferro-fft/benches/strided_width.rs" \
          > "$BUILD_DIR/bench-files.sha256"

for side in base head; do
    echo "== build $side $(git -C "$CHECKOUTS/$side" rev-parse HEAD)"
    (
        cd "$CHECKOUTS/$side"
        CARGO_TARGET_DIR="$TARGET_ROOT/$side" CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-8}" \
            cargo build --release -p tenferro-fft --bench fft_cubes --bench strided_width \
            --message-format=json-render-diagnostics > "$BUILD_DIR/cargo-$side.jsonl" \
            2> "$BUILD_DIR/cargo-$side.log"
    )
    git -C "$CHECKOUTS/$side" status --porcelain > "$BUILD_DIR/git-status-$side.txt"
    git -C "$CHECKOUTS/$side" rev-parse HEAD > "$BUILD_DIR/rev-$side.txt"
done

python3 - "$BUILD_DIR" "$CHECKOUTS" "$TARGET_ROOT" "$BASE_SHA" "$HEAD_SHA" \
          "$host" "$nproc_all" "$rustc_v" "$cargo_v" "$started" <<'PY'
import hashlib, json, pathlib, subprocess, sys
from datetime import datetime, timezone
(build_dir, checkouts, target_root, base_sha, head_sha,
 host, nproc_all, rustc_v, cargo_v, started) = sys.argv[1:]
build_dir = pathlib.Path(build_dir)

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

binaries = {}
for side, rev in (("base", base_sha), ("head", head_sha)):
    found = {}
    for line in (build_dir / f"cargo-{side}.jsonl").read_text().splitlines():
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("reason") != "compiler-artifact":
            continue
        target = msg.get("target") or {}
        name = target.get("name")
        exe = msg.get("executable")
        if name in ("fft_cubes", "strided_width") and exe:
            found[name] = exe
    for name in ("fft_cubes", "strided_width"):
        if name not in found:
            raise SystemExit(f"{side}: cargo did not report an executable for {name}")
    binaries[side] = {
        "revision": rev,
        "bins": {
            name: {"path": found[name], "sha256": sha256(pathlib.Path(found[name]))}
            for name in ("fft_cubes", "strided_width")
        },
    }

provenance = {
    "campaign": "p389.2-tenferro-sci396",
    "base_sha": base_sha,
    "head_sha": head_sha,
    "host": host,
    "nproc_all": int(nproc_all),
    "rustc": rustc_v,
    "cargo": cargo_v,
    "started_utc": started,
    "finished_utc": datetime.now(timezone.utc).isoformat(),
    "checkouts": checkouts,
    "target_root": target_root,
    "binaries": binaries,
}
(build_dir / "binaries.json").write_text(json.dumps(provenance, indent=2) + "\n")
print(json.dumps(binaries, indent=2))
PY
echo "p389.2 build done host=$host"
