#!/usr/bin/env bash
# Build the tenferro-sci-rs#403 probe binaries at base main and at the PR head.
#
# Both checkouts get the same fft_probe.rs; the head build defines
# `--cfg probe_lines`, which enables FftLines in fft_probe.rs.
set -euo pipefail

BASE_SHA=ab01521837b4596138753754346a9243c4f99bd3
HEAD_SHA=3d2b784c5de072d35afb7ce23579501810c3deec
CHECKOUTS=${P414_CHECKOUTS_DIR:?P414_CHECKOUTS_DIR is required}
TARGET_ROOT=${P414_TARGET_ROOT:?P414_TARGET_ROOT is required}
BUILD_DIR=${P414_BUILD_DIR:?P414_BUILD_DIR is required}
SCRIPT_DIR=${P414_SCRIPT_DIR:?P414_SCRIPT_DIR is required}
REPO_URL=${P414_TENFERRO_SCI_RS_URL:-https://github.com/tensor4all/tenferro-sci-rs.git}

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
    +refs/pull/403/head:refs/remotes/origin/pr403
for sha in "$BASE_SHA" "$HEAD_SHA"; do
    git -C "$source" cat-file -e "$sha^{commit}" || {
        git -C "$source" fetch origin "$sha" || true
        git -C "$source" cat-file -e "$sha^{commit}"
    }
done
merge_base=$(git -C "$source" merge-base "$BASE_SHA" "$HEAD_SHA")
[[ "$merge_base" == "$BASE_SHA" ]] || {
    echo "ERROR: base $BASE_SHA is not merge-base with head $HEAD_SHA (got $merge_base)" >&2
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

# Same probe file on both sides: the new fft_probe bench.
for side in base head; do
    cp "$SCRIPT_DIR/fft_probe.rs" \
       "$CHECKOUTS/$side/crates/tenferro-fft/benches/fft_probe.rs"
done

python3 - "$CHECKOUTS" <<'PY'
import pathlib, sys
checkouts = pathlib.Path(sys.argv[1])
for side in ("base", "head"):
    crate = checkouts / side / "crates" / "tenferro-fft"
    cargo = crate / "Cargo.toml"
    toml = cargo.read_text()
    name, path = "fft_probe", "benches/fft_probe.rs"
    block = f'[[bench]]\nname = "{name}"\npath = "{path}"\nharness = false\n'
    if f'name = "{name}"' not in toml:
        if not toml.endswith("\n"):
            toml += "\n"
        toml += "\n" + block
    cargo.write_text(toml)
PY

sha256sum "$CHECKOUTS/base/crates/tenferro-fft/benches/fft_probe.rs" \
          "$CHECKOUTS/head/crates/tenferro-fft/benches/fft_probe.rs" \
          > "$BUILD_DIR/bench-files.sha256"

for side in base head; do
    echo "== build $side $(git -C "$CHECKOUTS/$side" rev-parse HEAD)"
    (
        cd "$CHECKOUTS/$side"
        if [[ "$side" == head ]]; then
            RUSTFLAGS="--cfg probe_lines" \
            CARGO_TARGET_DIR="$TARGET_ROOT/$side" CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-8}" \
                cargo build --release -p tenferro-fft --bench fft_probe \
                --message-format=json-render-diagnostics > "$BUILD_DIR/cargo-$side.jsonl" \
                2> "$BUILD_DIR/cargo-$side.log"
        else
            CARGO_TARGET_DIR="$TARGET_ROOT/$side" CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-8}" \
                cargo build --release -p tenferro-fft --bench fft_probe \
                --message-format=json-render-diagnostics > "$BUILD_DIR/cargo-$side.jsonl" \
                2> "$BUILD_DIR/cargo-$side.log"
        fi
    )
    git -C "$CHECKOUTS/$side" status --porcelain > "$BUILD_DIR/git-status-$side.txt"
    git -C "$CHECKOUTS/$side" rev-parse HEAD > "$BUILD_DIR/rev-$side.txt"
done

python3 - "$BUILD_DIR" "$CHECKOUTS" "$TARGET_ROOT" "$BASE_SHA" "$HEAD_SHA" \
          "$merge_base" "$host" "$nproc_all" "$rustc_v" "$cargo_v" "$started" <<'PY'
import hashlib, json, pathlib, sys
from datetime import datetime, timezone
(build_dir, checkouts, target_root, base_sha, head_sha, merge_base,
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
        if name == "fft_probe" and exe:
            found[name] = exe
    if "fft_probe" not in found:
        raise SystemExit(f"{side}: cargo did not report an executable for fft_probe")
    binaries[side] = {
        "revision": rev,
        "bins": {
            "fft_probe": {
                "path": found["fft_probe"],
                "sha256": sha256(pathlib.Path(found["fft_probe"])),
            }
        },
    }

provenance = {
    "campaign": "p414.1-sci403-3d2b784c",
    "base_sha": base_sha,
    "head_sha": head_sha,
    "merge_base": merge_base,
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
echo "p414.1 build done host=$host"
