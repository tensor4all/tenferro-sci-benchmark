# Builds GMP 6.3.0 and MPFR 4.2.2 as static libraries into extern/deps/<lib>/prefix (sourced
# after common.sh by cpp/arms/mpfr106/build.sh and cpp/arms/arb106/build.sh). Both tarballs are the
# official releases pinned by SHA-256 (their GPG signatures, by Niels Moller for GMP and Vincent
# Lefevre for MPFR, were checked against the GNU keyring when the pins were taken). Only each
# library's own build system (configure; make; make check; make install) runs in the unpacked
# trees. GMP is configured for the generic x86-64 host (--host=x86_64-pc-linux-gnu), so neither
# its C flags nor its assembly are specific to this CPU (no -march, protocol §6); CFLAGS are the
# arms' -O2 -DNDEBUG. A marker per library records the tarball hash and the commands.
GMP_VER=6.3.0
GMP_URL=https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz
GMP_SHA256=a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898
MPFR_VER=4.2.2
MPFR_URL=https://www.mpfr.org/mpfr-4.2.2/mpfr-4.2.2.tar.xz
MPFR_SHA256=b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01
GMP_PREFIX="$ROOT/$DEPS_DIR/gmp-$GMP_VER/prefix"
MPFR_PREFIX="$ROOT/$DEPS_DIR/mpfr-$MPFR_VER/prefix"
"$HARNESS/scripts/fetch.sh" url gmp-$GMP_VER "$GMP_URL" "$GMP_SHA256"
"$HARNESS/scripts/fetch.sh" url mpfr-$MPFR_VER "$MPFR_URL" "$MPFR_SHA256"

# build_lib <name> <dir> <archive> <prefix> <sha256> <configure args...>
build_lib() {
  local name="$1" dir="$2" archive="$3" prefix="$4" sum="$5"; shift 5
  local cfg=(./configure --prefix="$prefix" --disable-shared --enable-static "$@")
  local stamp; stamp="$sum $(printf '%q ' "${cfg[@]}") make -j4; make check -j4; make install"
  if [ -f "$prefix/.built" ] && [ "$(cat "$prefix/.built")" = "$stamp" ]; then
    BUILD_REC="$(printf '%q ' "${cfg[@]}" | sed "s|$ROOT/||g")&& make -j4 && make check -j4 && make install"
    return 0
  fi
  unpack "$DEPS_DIR/$dir/download/$archive" "$DEPS_DIR/$dir/src"
  rm -rf "$prefix" "$ROOT/$DEPS_DIR/$dir/build"
  cp -a "$DEPS_DIR/$dir/src/${archive%.tar.*}" "$ROOT/$DEPS_DIR/$dir/build"
  ( cd "$ROOT/$DEPS_DIR/$dir/build" && "${cfg[@]}" > configure.log 2>&1 && make -j4 > make.log 2>&1 \
      && make check -j4 > check.log 2>&1 && make install > install.log 2>&1 ) \
    || { echo "error: building $name failed; see $DEPS_DIR/$dir/build/*.log" >&2; exit 1; }
  grep -E "^# (TOTAL|PASS|FAIL|SKIP|XFAIL|ERROR):" "$ROOT/$DEPS_DIR/$dir/build/check.log" > "$prefix/check-summary.txt" || true
  echo "$stamp" > "$prefix/.built"
  BUILD_REC="$(printf '%q ' "${cfg[@]}" | sed "s|$ROOT/||g")&& make -j4 && make check -j4 && make install"
}

build_lib gmp gmp-$GMP_VER gmp-$GMP_VER.tar.xz "$GMP_PREFIX" "$GMP_SHA256" \
  --host=x86_64-pc-linux-gnu "CFLAGS=${CFLAGS_ARM[*]}"
GMP_DEP="{\"name\": \"gmp\", \"version\": \"$GMP_VER\", \"source\": \"$GMP_URL\", \"sha256\": \"$GMP_SHA256\", \"licence\": \"LGPL-3.0-or-later OR GPL-2.0-or-later\", \"build\": $(jstr "$BUILD_REC"), \"check\": $(jstr "$(tr '\n' ' ' < "$GMP_PREFIX/check-summary.txt")"), \"libgmp.a_sha256\": \"$(sha256 "$GMP_PREFIX/lib/libgmp.a")\"}"
build_lib mpfr mpfr-$MPFR_VER mpfr-$MPFR_VER.tar.xz "$MPFR_PREFIX" "$MPFR_SHA256" \
  --with-gmp="$GMP_PREFIX" "CFLAGS=${CFLAGS_ARM[*]}"
MPFR_DEP="{\"name\": \"mpfr\", \"version\": \"$MPFR_VER\", \"source\": \"$MPFR_URL\", \"sha256\": \"$MPFR_SHA256\", \"licence\": \"LGPL-3.0-or-later\", \"build\": $(jstr "$BUILD_REC"), \"check\": $(jstr "$(tr '\n' ' ' < "$MPFR_PREFIX/check-summary.txt")"), \"libmpfr.a_sha256\": \"$(sha256 "$MPFR_PREFIX/lib/libmpfr.a")\"}"
