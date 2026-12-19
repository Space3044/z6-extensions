#!/usr/bin/env python3
"""Convert extra Simplified-Chinese glyphs from Noto Sans CJK SC.

  python3 tools/build_noto_glyphs.py \
      --z30-firmware /path/Z_30_0120.bin \
      --noto /path/NotoSansCJKsc-Regular.otf --write
  # or a .ttc collection: --noto NotoSansCJK-Regular.ttc
  #                        --font-number <SC face index>

The vendored WL-Z30 extra glyphs
(third_party/z30_120_extra_glyphs_font2.json) cover GB2312
level 1 plus the ASCII and label characters WL needed.  A
character outside that set -- 阱 U+9631, GB2312 level 2, in
neither stock Z6/Z30 font 2 nor the WL table -- is converted
here by exactly WL's method (wl-z30 tools/build_cjk_glyphs.py,
third_party/z30_font_source.py): Noto Sans CJK SC Regular
outlines (SIL OFL 1.1, third_party/OFL-Noto-CJK.txt), the
per-axis affine placement least-squares fitted on the bounds
of the full-width Han glyphs stock Z30 font 2 and Noto share,
cubic to quadratic curves, stock metrics (flags 0x12, header
advance 2048, vertical bearings).  Before writing, a fixed
set of WL table glyphs is regenerated and must come out
byte-identical, so a wrong font, face or placement fails
here instead of shipping a misplaced glyph.

Output is third_party/noto_cjk_sc_extra_glyphs_font2.json,
converted glyph records only; the Noto font file itself is
never bundled.  The firmware build reads that JSON and needs
neither this tool nor fontTools.  To add a character, extend
CHARS, rerun with --write, and update the exact counts
asserted in src/build_font_tail.py.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

LOADER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LOADER / "src"))
sys.path.insert(0, str(LOADER / "third_party"))
import build_font_tail  # noqa: E402
import z30_container  # noqa: E402
from z30_font_source import FULL_WIDTH, OutlineSource, fit_placement  # noqa: E402
from z30_fonts import encode_glyph  # noqa: E402

CHARS = "阱"
# WL-table glyphs regenerated as the placement/font guard.
REPRO_CHECK = "陷扩展肩倒摇杆"
OUTPUT = LOADER / "third_party" / "noto_cjk_sc_extra_glyphs_font2.json"
WL_JSON = LOADER / "third_party" / "z30_120_extra_glyphs_font2.json"
EG_BASE = 0x10020000


def z30_stock_font2(firmware):
    """{char: Glyph} of stock Z30 C 1.20 font 2 (Simplified)."""
    eg = z30_container.load_z30_eg(Path(firmware).read_bytes())
    pointers = struct.unpack_from("<25I", eg, 0x109F62E4 - EG_BASE)
    sizes = struct.unpack_from("<25I", eg, 0x109F6348 - EG_BASE)
    blob = eg[pointers[2] - EG_BASE:pointers[2] - EG_BASE + sizes[2]]
    _mapping, _records, glyphs = build_font_tail.parse_font(blob)
    return {chr(cp): glyph for cp, glyph in glyphs.items()}


def generate(firmware, noto, font_number):
    stock = z30_stock_font2(firmware)
    source = OutlineSource(noto, font_number)
    # WL's fit set, verbatim: full-width Han glyphs of stock
    # Z30 font 2 ('一'..'鿿', flags 0x12).
    placement = fit_placement(source, {
        char: glyph for char, glyph in stock.items()
        if "一" <= char <= "鿿" and glyph.flags == FULL_WIDTH})
    wl = json.loads(WL_JSON.read_text(encoding="utf-8"))["fonts"]["2"]
    for char in REPRO_CHECK:
        mine = encode_glyph(source.glyph(char, placement,
                                         FULL_WIDTH)).hex()
        if mine != wl[char]:
            raise SystemExit(
                f"regenerated {char!r} differs from the vendored "
                "WL table: wrong Noto font/face or placement; "
                "nothing written")
    glyphs = {}
    for char in CHARS:
        if char in stock or char in wl:
            raise SystemExit(
                f"{char!r} is already in stock Z30 font 2 or the "
                "WL table; it does not belong in CHARS")
        glyphs[char] = encode_glyph(
            source.glyph(char, placement, FULL_WIDTH)).hex()
    name = source.font["name"]
    return {
        "source": "Noto Sans CJK SC Regular (SIL OFL 1.1), "
                  "outlines converted for the stock Simplified "
                  "UI font 2; see OFL-Noto-CJK.txt",
        "note": "characters outside GB2312 level 1, stock "
                "Z6/Z30 font 2 and the vendored WL-Z30 extra "
                "table, converted by tools/build_noto_glyphs.py "
                "with WL's method and placement; converted "
                "glyph records only, no font file",
        "font": f"{name.getDebugName(1)}; {name.getDebugName(5)}",
        "placement": {"x_scale": placement.x_scale,
                      "y_scale": placement.y_scale,
                      "dx": placement.dx, "dy": placement.dy},
        "fonts": {"2": glyphs},
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0])
    ap.add_argument("--z30-firmware", required=True,
                    help="stock Z_30_0120.bin (or byte-exact EG); "
                         "the placement is fitted on its font 2")
    ap.add_argument("--noto", required=True,
                    help="Noto Sans CJK SC Regular .otf, or a "
                         ".ttc collection with --font-number")
    ap.add_argument("--font-number", type=int,
                    help="face index inside a .ttc collection")
    action = ap.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true")
    action.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    data = generate(args.z30_firmware, args.noto, args.font_number)
    text = json.dumps(data, ensure_ascii=False, indent=1,
                      sort_keys=True) + "\n"
    if args.write:
        OUTPUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"{OUTPUT.name}: {len(data['fonts']['2'])} glyph(s) "
              f"{''.join(data['fonts']['2'])}")
    elif OUTPUT.read_text(encoding="utf-8") != text:
        sys.exit(f"{OUTPUT.name} differs from the generated glyphs")
    else:
        print(f"{OUTPUT.name} matches")


if __name__ == "__main__":
    main()
