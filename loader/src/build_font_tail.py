#!/usr/bin/env python3
"""Extended Simplified-Chinese font tail for the loader EG.

Extracted 2026-12-18 from the one-off batch script
build_font_ext.py (release-876b8f08); the font
construction and every assertion are unchanged, only the
batch plumbing (previous-release EG, package restamping)
is gone.  build_release.py calls make_tail().

Extended font 2 = stock Z6 font 2 via the vendored WL-Z30
extend_font (third_party/z30_fonts.py, MIT), adding every
GB2312 level-1 hanzi and printable ASCII character the
stock Z6 font lacks, plus the characters in this project's
own Noto table (3012 + 20 + 1 = 3033 glyphs; stock 867
code points -> 3900).  Glyph sources, no stock glyph
replaced:
  * WL-Z30 extra-glyph records (Noto Sans CJK SC / Noto
    Sans Mono CJK SC, SIL OFL 1.1;
    third_party/z30_120_extra_glyphs_font2.json) for 3020
    of them.  Valid for Z6 because all 707 Han glyphs
    Z6/Z30 stock font 2 share are byte-identical and
    advances match (asserted in make_tail).
  * 12 GB2312 level-1 chars Z6 lacks but Z30 stock has
    (超峰干力扰剩识唯映余原占): read at build time from a
    user-supplied stock Z30 C 1.20 firmware
    (--z30-firmware / $Z30_STOCK_EG, Z_30_0120.bin or a
    byte-exact extracted EG; third_party/z30_container.py).  Those 12 stock
    glyph records are NOT bundled, so an exact release
    build needs that EG; nothing else is taken from it.
  * Characters outside all of the above, currently only
    阱 U+9631 (GB2312 level 2, for 陷阱对焦; in neither
    stock Z6/Z30 font 2 nor the WL table): Noto Sans CJK
    SC outlines converted by tools/build_noto_glyphs.py
    with WL's method and placement (SIL OFL 1.1;
    third_party/noto_cjk_sc_extra_glyphs_font2.json,
    records only, no font file).  Font 2 glyphs are
    2048-em outlines, so one record serves the menu and
    every HUD size tier; there is no per-size glyph data.
The 44 Z30 extra records that overlap Z6 stock coverage
are NOT added, so every stock code point keeps its stock
glyph id/record.

Tail layout (appended at EG_BASE+len(base)-2, the old
CRC16 slot): extended font 2 blob, 24-entry pointer-table
copy (only entry 2 differs), size-table copy, each
4-aligned.  The caller redirects the font-table literals
0x103fca94/98, recomputes the resident word over the old
resident inputs + literals + tail, and writes a fresh
big-endian tail CRC16 (crc_hqx residue 0).
"""
import json
import struct
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC.parent / "third_party"))
from z30_fonts import decode_glyph, encode_glyph, extend_font  # noqa: E402

GLYPH_JSON = SRC.parent / "third_party" / \
    "z30_120_extra_glyphs_font2.json"
OWN_GLYPH_JSON = SRC.parent / "third_party" / \
    "noto_cjk_sc_extra_glyphs_font2.json"
EG_BASE = 0x10020000
FONT_TABLE_LITERAL = 0x103FCA94
FONT_TABLE = 0x1090D0C0
FONT_SIZES = 0x1090D120
FONT_COUNT = 24
HANS_FONT = 2
REQUIRED = "扩展肩屏倒计时摇杆陷阱对焦"


def gb2312_level1():
    """3755 level-1 hanzi: rows 0xB0..0xD7, row 0xD7 ends 0xF9
    (same construction as wl-z30 tools/build_cjk_glyphs.py)."""
    return {bytes((lead, trail)).decode("gb2312")
            for lead in range(0xB0, 0xD8)
            for trail in range(0xA1, 0xFA if lead == 0xD7 else 0xFF)}


def parse_font(blob):
    """(mapping {cp: glyph id}, records {cp: raw bytes},
    glyphs {cp: Glyph}) for a mapped hif blob."""
    assert blob[:4] == b"hif\x01" and blob[6] == 6, "not mapped hif"
    sections, _length = struct.unpack_from("<HI", blob, 0x40)
    primary = 0x40 + 6 + 5 * (sections - 1)
    count, = struct.unpack_from("<H", blob, primary)
    entries = list(struct.iter_unpack(
        "<3H", blob[primary + 2:primary + 2 + 6 * count]))
    mapping = {cp: glyph + cp - first
               for first, glyph, run in entries
               for cp in range(first, first + run)}
    index, data = struct.unpack_from("<II", blob, 0x2C)
    ranges, = struct.unpack_from("<H", blob, index)
    cursor, addresses = index + 2, {}
    for _ in range(ranges):
        first, base, span = struct.unpack_from("<HIH", blob, cursor)
        offsets = struct.unpack_from(f"<{span}H", blob, cursor + 8)
        cursor += 8 + 2 * span
        for i, offset in enumerate(offsets):
            if offset or i == 0:
                addresses[first + i] = data + base + offset
    records, glyphs = {}, {}
    for cp, gid in mapping.items():
        if gid in addresses:
            glyph, end = decode_glyph(blob, addresses[gid])
            glyphs[cp] = glyph
            records[cp] = blob[addresses[gid]:end]
            assert encode_glyph(glyph) == records[cp], \
                f"re-encode differs U+{cp:04X}"
    return mapping, records, glyphs


def make_tail(img, z30_eg):
    """(tail bytes, literals 8B, info dict) for base EG
    `img` (bytes, stock length, CRC16 still in place) and
    stock Z30 EG bytes `z30_eg`."""
    img = bytearray(img)

    def words(va, n):
        return struct.unpack_from(f"<{n}I", img, va - EG_BASE)

    assert words(FONT_TABLE_LITERAL, 2) == (FONT_TABLE, FONT_SIZES)
    # The literals are the only references to either table, and the
    # font-2 blob is referenced only from the pointer table.
    for value, hits in ((FONT_TABLE, [FONT_TABLE_LITERAL]),
                        (FONT_SIZES, [FONT_TABLE_LITERAL + 4])):
        needle = struct.pack("<I", value)
        found, i = [], bytes(img).find(needle)
        while i >= 0:
            found.append(EG_BASE + i)
            i = bytes(img).find(needle, i + 1)
        assert found == hits, (hex(value), [hex(h) for h in found])
    pointers = list(words(FONT_TABLE, FONT_COUNT))
    sizes = list(words(FONT_SIZES, FONT_COUNT))
    font2_addr, font2_size = pointers[HANS_FONT], sizes[HANS_FONT]
    needle = struct.pack("<I", font2_addr)
    assert bytes(img).count(needle) == 1
    blob = bytes(img[font2_addr - EG_BASE:
                     font2_addr - EG_BASE + font2_size])
    stock_map, stock_records, _ = parse_font(blob)
    stock_chars = {chr(cp) for cp in stock_map}

    # Z30 stock font 2: placement/metric identity + the 12 glyphs.
    z30_ptrs = struct.unpack_from("<25I", z30_eg, 0x109F62E4 - EG_BASE)
    z30_sizes = struct.unpack_from("<25I", z30_eg, 0x109F6348 - EG_BASE)
    z30_blob = z30_eg[z30_ptrs[2] - EG_BASE:
                      z30_ptrs[2] - EG_BASE + z30_sizes[2]]
    z30_map, z30_records, _ = parse_font(z30_blob)
    assert struct.unpack_from("<3h", blob, 0x18) == \
        struct.unpack_from("<3h", z30_blob, 0x18) == (2048, 1024, 1170)
    common_han = [cp for cp in stock_map
                  if cp in z30_map and 0x4E00 <= cp <= 0x9FFF]
    assert len(common_han) == 707
    assert all(stock_records[cp] == z30_records[cp] for cp in common_han), \
        "Z6/Z30 shared Han glyphs differ; Z30 placement not reusable"

    level1 = gb2312_level1()
    assert len(level1) == 3755
    ascii_printable = {chr(c) for c in range(0x20, 0x7F)}
    extra = json.loads(GLYPH_JSON.read_text(encoding="utf-8"))["fonts"]["2"]
    own = json.loads(
        OWN_GLYPH_JSON.read_text(encoding="utf-8"))["fonts"]["2"]
    # The own table is only for characters no other source
    # has; an overlap would silently shadow one of them.
    assert not set(own) & stock_chars, "own glyph already stock"
    assert not set(own) & set(extra), "own glyph already in WL table"
    assert not {ord(c) for c in own} & set(z30_records), \
        "own glyph already in Z30 stock"
    wanted = (level1 | ascii_printable | set(own)) - stock_chars
    overlap = {c for c in extra if c in stock_chars}
    glyphs, source = {}, {}
    for char in sorted(wanted):
        if char in extra or char in own:
            table = extra if char in extra else own
            raw = bytes.fromhex(table[char])
            glyph, end = decode_glyph(raw)
            assert end == len(raw)
            glyphs[ord(char)] = glyph
            source[char] = ("noto-z30-extra" if char in extra
                            else "noto-own")
        elif ord(char) in z30_records:
            glyph, _ = decode_glyph(z30_records[ord(char)])
            glyphs[ord(char)] = glyph
            source[char] = "z30-stock"
        else:
            raise AssertionError(f"no glyph source for {char!r}")
    from_z30_stock = sorted(c for c, s in source.items()
                            if s == "z30-stock")
    assert len(wanted) == 3033, len(wanted)
    assert sum(c in level1 for c in wanted) == 3012
    assert sum(c in ascii_printable for c in wanted) == 20
    assert sorted(own) == ["阱"], sorted(own)
    assert len(from_z30_stock) == 12, from_z30_stock
    assert len(overlap) == 44
    for char, glyph in ((c, glyphs[ord(c)]) for c in wanted):
        want_flags = 0x92 if char in ascii_printable else 0x12
        assert glyph.flags == want_flags, (char, hex(glyph.flags))
        assert glyph.contours, f"empty outline {char!r}"

    extended = extend_font(blob, glyphs)
    ext_map, ext_records, ext_glyphs = parse_font(extended)
    # Stock coverage/mapping/records preserved byte for byte.
    for cp, gid in stock_map.items():
        assert ext_map[cp] == gid, f"stock mapping moved U+{cp:04X}"
        assert ext_records[cp] == stock_records[cp], \
            f"stock record changed U+{cp:04X}"
    for char in level1 | ascii_printable | set(own):
        assert ord(char) in ext_map, f"still missing {char!r}"
        assert ext_glyphs[ord(char)].contours or char == " "
    for char in REQUIRED:
        assert ord(char) in ext_map and ext_glyphs[ord(char)].contours

    # Tail: extended font, pointer-table copy, size-table copy.
    tail_base = EG_BASE + len(img) - 2
    assert tail_base % 4 == 0
    tail = bytearray()

    def alloc(data):
        address = tail_base + len(tail)
        tail.extend(data)
        tail.extend(bytes((-len(data)) % 4))
        return address

    ext_addr = alloc(extended)
    new_pointers = list(pointers)
    new_sizes = list(sizes)
    new_pointers[HANS_FONT] = ext_addr
    new_sizes[HANS_FONT] = len(extended)
    table_addr = alloc(struct.pack(f"<{FONT_COUNT}I", *new_pointers))
    size_table_addr = alloc(struct.pack(f"<{FONT_COUNT}I", *new_sizes))
    assert len(tail) % 4 == 0


    literals = struct.pack("<2I", table_addr, size_table_addr)
    info = {
        "tail_base": hex(tail_base), "tail_bytes": len(tail),
        "ext_font_addr": hex(ext_addr),
        "ext_font_size": len(extended),
        "stock_font2_size": len(blob),
        "font_table_addr": hex(table_addr),
        "size_table_addr": hex(size_table_addr),
        "stock_codepoints": len(stock_map),
        "extended_codepoints": len(ext_map),
        "added_glyphs": len(glyphs),
        "added_gb2312_level1": sum(c in level1 for c in wanted),
        "added_ascii": sum(c in ascii_printable for c in wanted),
        "added_own_noto": "".join(sorted(own)),
        "from_z30_stock": "".join(from_z30_stock),
        "z30_extra_overlap_excluded": len(overlap),
    }
    return bytes(tail), literals, info
