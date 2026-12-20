#!/bin/sh
# Package Unicorn tests + the C host tests (calibration, AF,
# auto capture, motion difference, shared key simulation).
# Needs $Z6_STOCK_EG and a loader build dir ($Z6_BUILD_DIR,
# default ../../loader/build) containing loader-eg.bin +
# loader-manifest.json.  Test copies of the nine packages are
# built first, stamped at that build's BASE resident (the tests
# run the bare loader-eg.bin, not the font-tail release EG), plus
# badcrc fixtures.  PIXEL/AF/REMOTE/GRID need clang + ld.lld; the C
# host tests need a host cc.  The motion test runs synthetic
# frames only here (real grey frames are not in this repo;
# pass a directory of them to the compiled test to add those).  Unicorn passing is NOT real-camera evidence:
# it models neither sequencer timing, audio, companion-MCU
# power, shutdown sequencing nor stock drawing pixels.
set -eu
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
BUILD=${Z6_BUILD_DIR:-../../loader/build}
PKGS=${Z6_PACKAGE_TEST_DIR:-$BUILD/packages-test}
export Z6_BUILD_DIR="$BUILD" Z6_PACKAGE_TEST_DIR="$PKGS"
RESIDENT=$("$PY" -c 'import json,sys; print(hex(json.load(open(sys.argv[1]))["resident_id"]))' "$BUILD/loader-manifest.json")
"$PY" ../build_packages.py --loader-manifest "$BUILD/loader-manifest.json" \
    --resident "$RESIDENT" --out-dir "$PKGS" --badcrc >/dev/null
for t in test_grid_unicorn test_grid_xmp_unicorn test_sound_unicorn \
         test_sound_interval_unicorn test_toplcd_unicorn \
         test_multi_unicorn test_hud_v2_unicorn test_af_unicorn \
         test_af_menu_integration test_wide_unicorn test_remote_unicorn \
         test_lamp_unicorn test_pixel_unicorn; do
    echo "== $t"
    "$PY" "$t.py"
done
echo "== test_cal_host (C)"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
cc -Wall -O1 -I../pixel -o "$TMP/test_cal_host" \
    test_cal_host.c ../pixel/cal_core.c -lm
"$TMP/test_cal_host"
for t in test_af_host test_auto_host test_motion_host test_wide_host; do
    echo "== $t (C)"
    cc -Wall -Wextra -Werror -O1 -I../af -o "$TMP/$t" "$t.c"
    "$TMP/$t"
done
echo "== test_grid_crop_host (C)"
cc -Wall -Wextra -Werror -O1 -o "$TMP/test_grid_crop_host" \
    test_grid_crop_host.c ../grid/crop_core.c
"$TMP/test_grid_crop_host"
echo "== test_key_sim_host (C)"
cc -Wall -Wextra -Werror -O1 -o "$TMP/test_key_sim_host" \
    test_key_sim_host.c
"$TMP/test_key_sim_host"
echo "ALL PACKAGE TESTS PASS"
