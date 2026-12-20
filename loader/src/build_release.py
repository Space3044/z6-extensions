#!/usr/bin/env python3
"""Clean whole-firmware build: stock Z6 C 3.80 EG -> EG162080.BIN.

Replaces the historical per-batch scripts (build_font_ext.py,
build_hud_api_v2.py, ...), which copied the font tail out of a
previous release EG and diffed against the previous batch.
This builds everything from source + user-supplied stock EGs:

  1. build_loader.py: loader + host APIs into the stock EG
     caves -> loader-eg.bin + loader-manifest.json
     (base resident_id).
  2. build_font_tail.make_tail(): extended Simplified font
     tail (needs a stock Z30 C 1.20 EG for 12 glyphs).
  3. Redirect font-table literals, recompute resident_id as
     crc32(base resident inputs + literals + tail), append
     tail at the old CRC16 slot, fresh big-endian CRC16.
  4. OFL notice copied, release-manifest.json written.

Feature packages are NOT built here -- none of the nine current
ones (SLOW/SOUND/GRID/JOY/PIXEL/AF/REMOTE/LAMP/DEMO, the
packages/common/cli.py KINDS list).  This script produces only
the host firmware above; the packages live with the packages
source and must be packed/restamped at the release resident
this prints (old packages are rejected S=05).  --no-font skips
step 2-3's tail (base EG is the release, base resident) -- Chinese labels
using 扩/展/肩/倒/摇/杆 etc. will show boxes; for bring-up only.

No firmware is bundled.  Inputs are the user's own extracted
EGs; the output EG is a modified stock firmware and must not
be redistributed.
"""
import argparse
import binascii
import hashlib
import json
import os
import shutil
import struct
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC))
import z6_paths  # noqa: E402

EG_BASE = 0x10020000
FONT_TABLE_LITERAL = 0x103FCA94
RESIDENT_WORD = 0x1002F7F0
# Base resident CRC inputs, exactly build_loader.py's list
# (A cave with resident word zeroed, loader hook, B/C/D/E/F
# caves, G cave, input hook, HUD hooks, lamp hook).  Asserted to
# reproduce the manifest base resident before the tail is
# folded in; if build_loader's caves/hooks move, this list
# must move with them and the assert will say so.
RESIDENT_PARTS = [
    (0x1002D884, 0x10030000),   # A cave
    (0x101120F0, 0x101120F4),   # loader hook
    (0x10D30840, 0x10D32C00),   # B cave menu/toplcd/tab icon
    (0x10D49704, 0x10D4A000),   # C cave sound/slow apex
    (0x1115B632, 0x1115BF28),   # D cave slow main table/frags
    (0x111F9896, 0x111FA18C),   # E cave pair table/HUD frag
    (0x111E24B6, 0x111E2DB0),   # F cave HUD host
    (0x11210C76, 0x11211570),   # G cave lamp host
    (0x101B63E6, 0x101B63E6 + 18),  # input hook
    (0x102F435A, 0x102F435A + 4),   # HUD commit hook
    (0x102973BE, 0x102973BE + 4),   # HUD traverse hook
    (0x101E5352, 0x101E5352 + 4),   # access-lamp light-on hook
    (0x10194902, 0x10194902 + 4),  # grid xmp crd closing hook
    (0x111CB0D6, 0x111CB9D0),  # H cave wide-af host
    (0x10073b82, 0x10073b82 + 4),  # wide-af hook
    (0x10073e1a, 0x10073e1a + 4),  # wide-af hook
    (0x100b9162, 0x100b9162 + 4),  # wide-af hook
    (0x100bb492, 0x100bb492 + 4),  # wide-af hook
    (0x100bb560, 0x100bb560 + 4),  # wide-af hook
    (0x1016a3b6, 0x1016a3b6 + 12),  # wide-af hook
    (0x1016a606, 0x1016a606 + 12),  # wide-af hook
    (0x1016b7dc, 0x1016b7dc + 14),  # wide-af hook
    (0x1016e59c, 0x1016e59c + 10),  # wide-af hook
    (0x10368880, 0x10368880 + 10),  # wide-af hook
    (0x10368358, 0x10368358 + 10),  # wide-af hook
    (0x104394e0, 0x104394e0 + 10),  # wide-af hook
    (0x101140fc, 0x101140fc + 16),  # wide-af pdaf hook
    (0x101854da, 0x101854da + 12),  # wide-af desc hook
    (0x100e8496, 0x100e8496 + 4),  # wide-af engset hook
    (0x100e8b52, 0x100e8b52 + 4),  # wide-af engmsg hook
]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stock-eg", help="stock Z6 C 3.80 EG "
                    "(or $Z6_STOCK_EG)")
    ap.add_argument("--z30-firmware", "--z30-eg", dest="z30_eg",
                    help="stock Z_30_0120.bin (or byte-exact EG) "
                    "for 12 font glyphs (or $Z30_STOCK_EG)")
    ap.add_argument("--out-dir", help="output dir "
                    "(or $Z6_BUILD_DIR, default loader/build)")
    ap.add_argument("--no-font", action="store_true",
                    help="skip extended font tail")
    ap.add_argument("--skip-loader", action="store_true",
                    help="reuse loader-eg.bin already in out-dir")
    args = ap.parse_args(argv)
    out = z6_paths.build_dir(args.out_dir)
    stock = z6_paths.stock_eg(args.stock_eg)

    if not args.skip_loader:
        import build_loader
        build_loader.main(["--stock-eg", str(stock),
                           "--out-dir", str(out)])
    base = bytearray((out / "loader-eg.bin").read_bytes())
    manifest = json.loads((out / "loader-manifest.json").read_text())
    assert sha256(bytes(base)) == manifest["sha256"]
    base_resident = manifest["resident_id"]
    assert binascii.crc_hqx(bytes(base), 0) == 0

    parts = []
    for lo, hi in RESIDENT_PARTS:
        part = bytearray(base[lo - EG_BASE:hi - EG_BASE])
        if lo <= RESIDENT_WORD < hi:
            part[RESIDENT_WORD - lo:RESIDENT_WORD - lo + 4] = b"\0" * 4
        parts.append(bytes(part))
    assert binascii.crc32(b"".join(parts)) & 0xFFFFFFFF == \
        base_resident, "RESIDENT_PARTS out of sync with build_loader"

    info = {}
    if args.no_font:
        resident, output = base_resident, bytearray(base)
    else:
        z30 = args.z30_eg or os.environ.get("Z30_STOCK_EG")
        if not z30:
            raise SystemExit(
                "stock Z30 C 1.20 EG required for the font tail: "
                "pass --z30-firmware PATH or set Z30_STOCK_EG "
                "(or --no-font)")
        import build_font_tail
        sys.path.insert(0, str(SRC.parent / "third_party"))
        import z30_container
        tail, literals, info = build_font_tail.make_tail(
            bytes(base),
            z30_container.load_z30_eg(Path(z30).read_bytes()))
        resident = binascii.crc32(b"".join(parts) + literals
                                  + tail) & 0xFFFFFFFF
        assert resident != base_resident
        base[FONT_TABLE_LITERAL - EG_BASE:
             FONT_TABLE_LITERAL - EG_BASE + 8] = literals
        base[RESIDENT_WORD - EG_BASE:
             RESIDENT_WORD - EG_BASE + 4] = \
            struct.pack("<I", resident)
        output = bytearray(base[:-2] + tail)
        output += struct.pack(">H",
                              binascii.crc_hqx(bytes(output), 0))
        assert binascii.crc_hqx(bytes(output), 0) == 0

    # Alias windows stay zero in the final image too (font
    # literals/tail must not claim shadow-RAM backing; the
    # full ledger assert is in build_loader).
    import diag_layout
    import input_host
    for _alias, _size in (
            (diag_layout.STABLE_ALIAS,
             diag_layout.STABLE_ALIAS_SIZE),
            (diag_layout.TRIG_ALIAS,
             diag_layout.TRIG_ALIAS_END
             - diag_layout.TRIG_ALIAS_EG),
            (input_host.TABLE,
             input_host.END - input_host.TABLE_EG)):
        _lo = diag_layout.alias_eg(_alias) - EG_BASE
        assert not any(output[_lo:_lo + _size]), \
            f"alias window {_alias:#x} nonzero in release EG"
    (out / "EG162080.BIN").write_bytes(bytes(output))
    if not args.no_font:
        shutil.copyfile(SRC.parent / "third_party/OFL-Noto-CJK.txt",
                        out / "OFL-Noto-CJK.txt")
    summary = {
        "eg": "EG162080.BIN", "eg_size": len(output),
        "eg_sha256": sha256(bytes(output)),
        "loader_eg_sha256": manifest["sha256"],
        "base_resident_id": hex(base_resident),
        "resident_id": hex(resident),
        "font": info or None,
        "note": "feature packages must be packed/restamped at "
                "resident_id; old packages are rejected S=05",
    }
    (out / "release-manifest.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
