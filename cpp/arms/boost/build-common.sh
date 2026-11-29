# Shared by the four Boost arms' build.sh (sourced after ARM and VARIANT are set): fetches the
# Boost 1.92.0 release tarball (SHA-256 as published in boost_1_92_0.tar.bz2.json on
# archives.boost.io), unpacks the headers once, and compiles cpp/arms/boost/main.cpp with
# -DBOOST_ARM_VARIANT=$VARIANT.
BOOST_VER=1.92.0
BOOST_URL=https://archives.boost.io/release/1.92.0/source/boost_1_92_0.tar.bz2
BOOST_SHA256=5c1d40cb8e19adbf740a4ec2da35b3e58f3f5804b1dce44deb53df72193cbc6c
LIBRARY="Boost.Math (header-only), Boost $BOOST_VER"
VERSION="$BOOST_VER"
LICENCE="BSL-1.0"
LANGUAGE="C++"
source "$(dirname "$0")/../../harness/scripts/common.sh"
"$HARNESS/scripts/fetch.sh" url boost-$BOOST_VER "$BOOST_URL" "$BOOST_SHA256"
unpack "$DEPS_DIR/boost-$BOOST_VER/download/boost_1_92_0.tar.bz2" "$DEPS_DIR/boost-$BOOST_VER/src" \
  boost_1_92_0/boost boost_1_92_0/LICENSE_1_0.txt
BOOST_INC="$DEPS_DIR/boost-$BOOST_VER/src/boost_1_92_0"
DEPS="[{\"name\": \"boost\", \"version\": \"$BOOST_VER\", \"source\": \"$BOOST_URL\", \"sha256\": \"$BOOST_SHA256\", \"licence\": \"BSL-1.0\", \"used\": \"headers (boost/math, boost/multiprecision)\"}]"
compile_harness
rec g++ "${CXXFLAGS_ARM[@]}" ${EXTRA_CXXFLAGS:-} -DBOOST_ARM_VARIANT=$VARIANT -I"$HARNESS/include" -I"cpp/arms/$ARM/obj" \
  -isystem "$BOOST_INC" -c cpp/arms/boost/main.cpp -o "cpp/arms/$ARM/obj/main.o"
rec g++ "cpp/arms/$ARM/obj/main.o" "cpp/arms/$ARM/obj/harness.o" ${EXTRA_LIBS:-} -o "cpp/arms/$ARM/bin/$ARM"
write_info
run_recorded
