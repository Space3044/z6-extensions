#!/bin/sh
# Loader-only Unicorn tests.  Needs $Z6_STOCK_EG and a build dir
# ($Z6_BUILD_DIR, default ../build) containing loader-eg.bin +
# loader-manifest.json (src/build_loader.py or build_release.py).
# Packs the sample fixtures into that dir first.
# Package-dependent tests (multi/HUD/GRID/SOUND/top-LCD/PIXEL)
# live with the packages source.  Unicorn passing is NOT
# real-camera evidence.
set -eu
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
"$PY" ../src/pack_patch.py >/dev/null
for t in audit_hooks test_loader_unicorn \
         test_slow_unicorn test_tab_icon_unicorn \
         test_focal_rt_unicorn test_menu_groups_unicorn \
         test_menu_subrows_unicorn \
         test_menu_nested_unicorn test_lamp_unicorn test_wide_af_unicorn test_boot_wait_unicorn test_scan_unicorn; do
    echo "== $t"
    "$PY" "$t.py"
done
echo "ALL LOADER TESTS PASS"
