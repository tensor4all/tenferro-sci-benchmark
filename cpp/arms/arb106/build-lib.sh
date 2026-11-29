# Builds FLINT 3.6.0 (which contains Arb since FLINT 3.0) as a static library into
# extern/deps/flint-3.6.0/prefix, on GMP and MPFR from cpp/arms/mpfr106/build-lib.sh (sourced first).
# The tarball is the GitHub release asset of flintlib/flint v3.6.0, pinned by SHA-256 (FLINT
# publishes no signature). Configured for the generic x86-64 host with the arms' CFLAGS: with
# CFLAGS set, FLINT's configure adds no -march and disables its AVX2 paths
# (configure.ac: "We cannot be sure that AVX2 and AVX512 are enabled"). FLINT's test suite is not
# run here (it takes hours); the oracle's python-flint 0.9.0 wheel carries the same FLINT 3.6.0.
FLINT_VER=3.6.0
FLINT_URL=https://github.com/flintlib/flint/releases/download/v3.6.0/flint-3.6.0.tar.gz
FLINT_SHA256=b95e2c7792f5eea4a1c8d2d42c4098434756832e57a094b295eb5dfdc9b4c36b
FLINT_PREFIX="$ROOT/$DEPS_DIR/flint-$FLINT_VER/prefix"
"$HARNESS/scripts/fetch.sh" url flint-$FLINT_VER "$FLINT_URL" "$FLINT_SHA256"
FLINT_CFG=(./configure --prefix="$FLINT_PREFIX" --disable-shared --enable-static --host=x86_64-pc-linux-gnu
  --with-gmp="$GMP_PREFIX" --with-mpfr="$MPFR_PREFIX" "CFLAGS=${CFLAGS_ARM[*]}")
FLINT_STAMP="$FLINT_SHA256 $(printf '%q ' "${FLINT_CFG[@]}") make -j4; make install"
if [ ! -f "$FLINT_PREFIX/.built" ] || [ "$(cat "$FLINT_PREFIX/.built")" != "$FLINT_STAMP" ]; then
  unpack "$DEPS_DIR/flint-$FLINT_VER/download/flint-$FLINT_VER.tar.gz" "$DEPS_DIR/flint-$FLINT_VER/src"
  rm -rf "$FLINT_PREFIX" "$ROOT/$DEPS_DIR/flint-$FLINT_VER/build"
  cp -a "$DEPS_DIR/flint-$FLINT_VER/src/flint-$FLINT_VER" "$ROOT/$DEPS_DIR/flint-$FLINT_VER/build"
  ( cd "$ROOT/$DEPS_DIR/flint-$FLINT_VER/build" && "${FLINT_CFG[@]}" > configure.log 2>&1 \
      && make -j4 > make.log 2>&1 && make install > install.log 2>&1 ) \
    || { echo "error: building FLINT failed; see $DEPS_DIR/flint-$FLINT_VER/build/*.log" >&2; exit 1; }
  echo "$FLINT_STAMP" > "$FLINT_PREFIX/.built"
fi
FLINT_REC="$(printf '%q ' "${FLINT_CFG[@]}" | sed "s|$ROOT/||g")&& make -j4 && make install"
FLINT_DEP="{\"name\": \"flint\", \"version\": \"$FLINT_VER\", \"source\": \"$FLINT_URL\", \"sha256\": \"$FLINT_SHA256\", \"licence\": \"LGPL-3.0-or-later\", \"build\": $(jstr "$FLINT_REC"), \"libflint.a_sha256\": \"$(sha256 "$FLINT_PREFIX/lib/libflint.a")\"}"
