# Builds GSL 2.8 as a static library into extern/deps/gsl-2.8/prefix (sourced by
# cpp/arms/gsl/build.sh after common.sh). The release tarball is the GNU one, pinned by SHA-256 (its
# GPG signature by Patrick Alken, key DD61 B7FC 0279 0F97 8360 F399 245F B74B AE05 B3E9, was
# checked against the GNU keyring when the pin was taken). GSL's own build system
# (configure; make) is the only thing run from the unpacked tree. A marker records the tarball
# hash and the configure line, so the library is rebuilt when either changes.
GSL_VER=2.8
GSL_URL=https://ftp.gnu.org/gnu/gsl/gsl-2.8.tar.gz
GSL_SHA256=6a99eeed15632c6354895b1dd542ed5a855c0f15d9ad1326c6fe2b2c9e423190
GSL_DIR="$ROOT/$DEPS_DIR/gsl-$GSL_VER"
GSL_PREFIX="$GSL_DIR/prefix"
"$HARNESS/scripts/fetch.sh" url gsl-$GSL_VER "$GSL_URL" "$GSL_SHA256"
GSL_CONFIGURE=(./configure --prefix="$GSL_PREFIX" --disable-shared --enable-static "CC=gcc" "CFLAGS=${CFLAGS_ARM[*]}")
GSL_MAKE=(make -j4)
GSL_STAMP="$GSL_SHA256 $(printf '%q ' "${GSL_CONFIGURE[@]}") $(printf '%q ' "${GSL_MAKE[@]}")"
if [ ! -f "$GSL_PREFIX/.built" ] || [ "$(cat "$GSL_PREFIX/.built")" != "$GSL_STAMP" ]; then
  unpack "$DEPS_DIR/gsl-$GSL_VER/download/gsl-$GSL_VER.tar.gz" "$DEPS_DIR/gsl-$GSL_VER/src"
  rm -rf "$GSL_PREFIX" "$GSL_DIR/build"
  cp -a "$DEPS_DIR/gsl-$GSL_VER/src/gsl-$GSL_VER" "$GSL_DIR/build"
  ( cd "$GSL_DIR/build" && "${GSL_CONFIGURE[@]}" > configure.log 2>&1 && "${GSL_MAKE[@]}" > make.log 2>&1 && make install > install.log 2>&1 )
  echo "$GSL_STAMP" > "$GSL_PREFIX/.built"
fi
GSL_BUILD_REC="$(printf '%q ' "${GSL_CONFIGURE[@]}" | sed "s|$ROOT/||g")&& $(printf '%q ' "${GSL_MAKE[@]}")&& make install"
GSL_DEP="{\"name\": \"gsl\", \"version\": \"$GSL_VER\", \"source\": \"$GSL_URL\", \"sha256\": \"$GSL_SHA256\", \"licence\": \"GPL-3.0-or-later\", \"build\": $(jstr "$GSL_BUILD_REC"), \"libgsl.a_sha256\": \"$(sha256 "$GSL_PREFIX/lib/libgsl.a")\"}"
