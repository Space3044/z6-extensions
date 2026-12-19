#!/usr/bin/env python3
"""8th-tab chip icon injection, static in loader EG B cave tail
(2026-12-13, tab-icon-resource.md section 4).

Stock image resources are PNGs in ROM table 0x10d0e30c (20 B/entry,
IDs 0..0x1502); the only reader is image_lookup 0x104bfefe.  This
block, in the B-cave free tail after the slow-dial host, holds:

  group_table_copy  10 groups x 24 B: stock 9 groups verbatim +
                    group 9 = chip IDs (own tab row w5=9; group 7
                    stays the Recent-settings clock group, which the
                    refresh fn rewrites into row 6 -- never touch it)
  strip_table_copy  8 pairs x 8 B: stock verbatim except [7] ->
                    chip strip ID (row-indexed colour strip)
  own_image_table   6 entries x 20 B for new IDs 0x1503..0x1508
  lookup_stub       hooks 0x104bfefe (b.w), replicates stock lookup
                    (clamp first, copy fmt0/fmt1/len/ptr only), own
                    IDs served from own_image_table, everything else
                    from the stock table via the resource global
  fallback IDs      6 x u16 stock clock/strip IDs
  chip PNG x5 + strip PNG (64x60 / 3x480 palette, opaque, baked bg)

Three stock literals are repointed at the copies (row build
0x10406b28, refresh 0x10407478, strip 0x10405e84).  No package =>
8th tab never published and the copies are byte-identical for every
stock row, so stock tabs / Recent settings are unaffected.

Failure fallback (design): the stub validates each own entry before
serving it (PNG pointer inside this block, 0 < len <= 0x2000); a
corrupt entry falls back to the stock clock/strip ID for that state,
so a damaged icon degrades to the borrowed clock instead of feeding
the PNG decoder a wild pointer/length.  Build-time asserts (copy
prefixes byte-identical, PNG signature/IHDR/CRC, cave fit, branch
targets) plus the QEMU matrix guard the stub/tables themselves; the
delivery-level fallback remains the previous firmware.

Glyph: tab-icon-assets chip-alpha-M32-box-64x52.png (solid bbox
32x32, factory glyph width range 32-39), centred in the 64x60 PNG
(y+4) so the stock 60->52 vertical squash lands it centred in the
52 px row at ~32x28 displayed -- factory magnitude, not a size up.
State colours are the factory clock group's extracted values; the
current-tab colour stays factory brown-grey (128,110,93), same as
My Menu/Recent, no new colour introduced.
"""
import binascii
import struct
import zlib
from pathlib import Path

EG_BASE = 0x10020000
BASE = 0x10D31870               # B cave free tail (slow dial +0x40)
END = 0x10D32C00                # B cave end (menu_host.HOST_END)

GROUP_TABLE_ROM = 0x106471B8    # 9 groups x 24 B (6 image IDs each)
STRIP_TABLE_ROM = 0x10647178    # 8 pairs x 8 B (strip_id, 0x12e4)
IMAGE_TABLE_ROM = 0x10D0E30C    # 5379 entries x 20 B, IDs 0..0x1502
LOOKUP_HOOK = 0x104BFEFE
LOOKUP_OLD = bytes.fromhex("70b50c4605460021")  # push/mov/mov/movs
CLAMP = 0x104BFE34              # clamp(id_ptr, kind) stock fn
RESOURCE_GLOBAL = 0xC180F1B0    # +0x28 = stock image table ptr
LITERALS = {                    # stock literal addr -> (stock value, copy)
    0x10406B28: GROUP_TABLE_ROM,   # row build 0x104066be
    0x10407478: GROUP_TABLE_ROM,   # refresh 0x104072ac
    0x10405E84: STRIP_TABLE_ROM,   # strip reader 0x10405a72
}
ALLOWED_BL = {CLAMP}

FIRST_ID = 0x1503               # first free stock image ID
# group 9 entries in stock state order (tab-icon-resource.md 2.2):
# [0] tab focus, [1] disabled unselected, [2] disabled previewed,
# [3] current tab (focus right), [4]/[5] normal unselected.
CHIP_IDS = (0x1503, 0x1504, 0x1505, 0x1506, 0x1507, 0x1507)
STRIP_ID = 0x1508
# Fallback per own-table index: stock clock group 7 + its strip.
FALLBACK_IDS = (0x12BB, 0x12BE, 0x12BF, 0x12BC, 0x12BD, 0x12DB)
# (bg, fg) per own-table index 0..4, factory clock values; index 5
# is the solid strip in the current-tab colour.
STATES = (
    ((252, 215, 35), (20, 20, 20)),      # [0] yellow / black
    ((14, 14, 14), (70, 70, 70)),        # [1] near-black / dark grey
    ((126, 103, 4), (20, 20, 20)),       # [2] olive / black
    ((128, 110, 93), (255, 255, 255)),   # [3] brown-grey / white
    ((14, 14, 14), (160, 160, 160)),     # [4]=[5] near-black / grey
)
STRIP_COLOUR = (128, 110, 93)

GROUP_OFF = 0                   # 10 x 24 = 240 B
STRIP_OFF = 240                 # 8 x 8 = 64 B
IMG_OFF = 304                   # 6 x 20 = 120 B
STUB_OFF = 424
GROUP_COPY = BASE + GROUP_OFF
STRIP_COPY = BASE + STRIP_OFF
IMG_TABLE = BASE + IMG_OFF
STUB = BASE + STUB_OFF

ALPHA_PNG = (Path(__file__).resolve().parent.parent
             / "assets" / "chip-alpha-M32-box-64x52.png")
PNG_W, PNG_H = 64, 60
ALPHA_Y = 4                     # 52-row alpha centred in 60-row PNG
ALPHA_LEVELS = 32               # palette size cap (<=64 per report)


def _png_chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF))


def _write_png(w, h, bit_depth, palette, rows):
    """rows: list of packed scanline bytes (no filter byte)."""
    ihdr = struct.pack(">IIBBBBB", w, h, bit_depth, 3, 0, 0, 0)
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"PLTE", b"".join(bytes(c) for c in palette))
            + _png_chunk(b"IDAT", zlib.compress(raw, 9))
            + _png_chunk(b"IEND", b""))


def parse_png(png):
    """Assert signature/chunk CRCs; return (w, h, bit_depth, colour_type)."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n", "PNG signature"
    pos, ihdr, idat = 8, None, b""
    while pos < len(png):
        ln, tag = struct.unpack(">I", png[pos:pos + 4])[0], png[pos + 4:pos + 8]
        data = png[pos + 8:pos + 8 + ln]
        crc = struct.unpack(">I", png[pos + 8 + ln:pos + 12 + ln])[0]
        assert crc == binascii.crc32(tag + data) & 0xFFFFFFFF, \
            f"PNG chunk {tag} CRC"
        if tag == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", data)
        elif tag == b"IDAT":
            idat += data
        elif tag == b"IEND":
            assert pos + 12 + ln == len(png), "trailing bytes after IEND"
        pos += 12 + ln
    assert ihdr is not None and idat, "PNG missing IHDR/IDAT"
    zlib.decompress(idat)       # IDAT must inflate
    return ihdr[0], ihdr[1], ihdr[2], ihdr[3]


def _read_alpha():
    """Decode the 64x52 8-bit greyscale alpha asset (stdlib only)."""
    png = ALPHA_PNG.read_bytes()
    assert parse_png(png) == (64, 52, 8, 0), "alpha asset format drifted"
    pos, idat = 8, b""
    while pos < len(png):
        ln, tag = struct.unpack(">I", png[pos:pos + 4])[0], png[pos + 4:pos + 8]
        if tag == b"IDAT":
            idat += png[pos + 8:pos + 8 + ln]
        pos += 12 + ln
    raw = zlib.decompress(idat)
    rows, prev, p = [], bytearray(64), 0
    for _y in range(52):
        filt, line = raw[p], bytearray(raw[p + 1:p + 65])
        p += 65
        for x in range(64):     # bpp = 1 unfilter
            a = line[x - 1] if x else 0
            b = prev[x]
            c = prev[x - 1] if x else 0
            if filt == 1:
                line[x] = (line[x] + a) & 0xFF
            elif filt == 2:
                line[x] = (line[x] + b) & 0xFF
            elif filt == 3:
                line[x] = (line[x] + (a + b) // 2) & 0xFF
            elif filt == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 0xFF
            else:
                assert filt == 0, f"alpha PNG filter {filt}"
        rows.append(bytes(line))
        prev = line
    solid = [(x, y) for y, r in enumerate(rows)
             for x, v in enumerate(r) if v >= 128]
    xs = [s[0] for s in solid]
    ys = [s[1] for s in solid]
    assert (min(xs), min(ys), max(xs) + 1, max(ys) + 1) == (16, 10, 48, 42), \
        "chip glyph solid bbox drifted (want 32x32 centred)"
    return rows


def chip_png(bg, fg, alpha_rows):
    """64x60 opaque palette PNG: fg glyph alpha-blended over bg."""
    canvas = [[0] * PNG_W for _ in range(PNG_H)]
    for y, row in enumerate(alpha_rows):
        canvas[ALPHA_Y + y] = list(row)
    levels = sorted({round(v * (ALPHA_LEVELS - 1) / 255)
                     for row in canvas for v in row})
    assert len(levels) <= 64, "palette over 64 colours"
    index = {q: i for i, q in enumerate(levels)}
    palette = []
    for q in levels:
        a = q * 255 / (ALPHA_LEVELS - 1)
        palette.append(tuple(round(bg[c] + (fg[c] - bg[c]) * a / 255)
                             for c in range(3)))
    assert palette[0] == bg and palette[-1] == fg
    rows = [bytes(index[round(v * (ALPHA_LEVELS - 1) / 255)] for v in row)
            for row in canvas]
    png = _write_png(PNG_W, PNG_H, 8, palette, rows)
    assert parse_png(png) == (PNG_W, PNG_H, 8, 3)
    return png


def strip_png():
    """3x480 1-bit palette solid strip, same shape as stock strips."""
    png = _write_png(3, 480, 1, [STRIP_COLOUR, STRIP_COLOUR],
                     [b"\x00"] * 480)
    assert parse_png(png) == (3, 480, 1, 3)
    return png


def _stub_asm(fallback_addr):
    return f"""
    push.w {{r4, r5, lr}}
    mov r4, r1
    mov r5, r0
    movs r1, #0
    bl #{CLAMP:#x}
    ldr r1, [r5]
    movw r3, #{FIRST_ID:#x}
    subs r0, r1, r3
    blo.w stock
    cmp r0, #6
    bhs.w stock
    movw r2, #{IMG_TABLE & 0xFFFF:#x}
    movt r2, #{IMG_TABLE >> 16:#x}
    add.w r1, r0, r0, lsl #2
    add.w r2, r2, r1, lsl #2
    ldr r3, [r2, #16]
    movw r1, #{BASE & 0xFFFF:#x}
    movt r1, #{BASE >> 16:#x}
    cmp r3, r1
    blo.w fallback
    movw r1, #{END & 0xFFFF:#x}
    movt r1, #{END >> 16:#x}
    cmp r3, r1
    bhs.w fallback
    ldr r3, [r2, #4]
    cmp r3, #0
    beq.w fallback
    movw r1, #0x2000
    cmp r3, r1
    bhi.w fallback
    b.w copy
fallback:
    movw r2, #{fallback_addr & 0xFFFF:#x}
    movt r2, #{fallback_addr >> 16:#x}
    ldrh r1, [r2, r0, lsl #1]
    b.w stock_table
stock:
    ldr r1, [r5]
stock_table:
    movw r2, #{RESOURCE_GLOBAL & 0xFFFF:#x}
    movt r2, #{RESOURCE_GLOBAL >> 16:#x}
    ldr r2, [r2, #0x28]
    add.w r1, r1, r1, lsl #2
    add.w r2, r2, r1, lsl #2
copy:
    ldrb r1, [r2]
    strb r1, [r4]
    ldrb r1, [r2, #1]
    strb r1, [r4, #1]
    ldr r1, [r2, #4]
    str r1, [r4, #4]
    ldr r1, [r2, #16]
    str r1, [r4, #16]
    pop.w {{r4, r5, pc}}
"""


def build_block(stock, ks):
    """Assemble the whole B-cave-tail block; stock = stock EG bytes.

    Returns (block_bytes, info).  Every copy/prefix/format claim the
    design rests on is asserted here so a drifted stock table or
    asset fails the build instead of the camera.
    """
    def rom(addr, n):
        return bytes(stock[addr - EG_BASE:addr - EG_BASE + n])

    group_rom = rom(GROUP_TABLE_ROM, 9 * 24)
    strip_rom = rom(STRIP_TABLE_ROM, 8 * 8)
    # Stock anchors: group 7 = clock (Recent), group 8 = all 0x12b0,
    # strip[7] = light grey, first free image ID really is free.
    assert struct.unpack("<6I", group_rom[7 * 24:8 * 24]) == \
        (0x12BB, 0x12BE, 0x12BF, 0x12BC, 0x12BD, 0x12BD)
    assert struct.unpack("<6I", group_rom[8 * 24:9 * 24]) == (0x12B0,) * 6
    assert struct.unpack("<2I", strip_rom[7 * 8:8 * 8]) == (0x12DB, 0x12E4)
    last = rom(IMAGE_TABLE_ROM + 0x1502 * 20, 20)
    assert rom(struct.unpack("<I", last[16:20])[0], 8) == b"\x89PNG\r\n\x1a\n"
    for addr, value in LITERALS.items():
        assert struct.unpack("<I", rom(addr, 4))[0] == value, \
            f"literal {addr:#x} stock value drifted"
    assert rom(LOOKUP_HOOK, len(LOOKUP_OLD)) == LOOKUP_OLD
    assert rom(BASE, END - BASE) == bytes(END - BASE), "B cave tail not zero"

    alpha = _read_alpha()
    pngs = [chip_png(bg, fg, alpha) for bg, fg in STATES] + [strip_png()]
    for png in pngs:
        assert 0 < len(png) <= 0x2000

    # Stub first (its length fixes the fallback table + PNG offsets);
    # fallback address depends only on stub length, so assemble with
    # a placeholder, measure, then assemble for real at same length.
    probe, _ = ks.asm(_stub_asm(BASE), addr=STUB)
    fallback_addr = STUB + len(probe)
    stub, _ = ks.asm(_stub_asm(fallback_addr), addr=STUB)
    stub = bytes(stub)
    assert len(stub) == len(probe), "stub length depends on fallback addr"
    png_base = (fallback_addr + 12 + 3) & ~3

    block = bytearray()
    block += group_rom + struct.pack("<6I", *CHIP_IDS)
    assert block[:9 * 24] == group_rom, "group copy prefix != stock"
    assert len(block) == STRIP_OFF
    strip_copy = bytearray(strip_rom)
    struct.pack_into("<I", strip_copy, 7 * 8, STRIP_ID)
    assert strip_copy[:7 * 8] == strip_rom[:7 * 8], \
        "strip copy prefix != stock"
    assert struct.unpack("<I", strip_copy[7 * 8 + 4:8 * 8])[0] == 0x12E4
    block += strip_copy
    assert len(block) == IMG_OFF

    png_addrs, pos = [], png_base
    for png in pngs:
        png_addrs.append(pos)
        pos += (len(png) + 3) & ~3
    assert pos <= END, f"tab icon block overflows B cave: {pos:#x} > {END:#x}"
    for png, addr in zip(pngs, png_addrs):
        # fmt0/fmt1/pad = 0 (colour PNG, like stock tab icons)
        block += bytes(4) + struct.pack("<III", len(png), 0, 0) \
            + struct.pack("<I", addr)
    assert len(block) == STUB_OFF
    block += stub
    assert BASE + len(block) == fallback_addr
    block += struct.pack("<6H", *FALLBACK_IDS)
    block += bytes(png_base - (BASE + len(block)))
    for png, addr in zip(pngs, png_addrs):
        assert BASE + len(block) == addr
        block += png
        block += bytes(-len(block) % 4)
    assert BASE + len(block) == pos <= END
    info = {
        "base": BASE, "end": BASE + len(block), "bytes": len(block),
        "group_copy": GROUP_COPY, "strip_copy": STRIP_COPY,
        "image_table": IMG_TABLE, "stub": STUB, "stub_bytes": len(stub),
        "fallback_table": fallback_addr,
        "hook": LOOKUP_HOOK, "clamp": CLAMP,
        "literals": {hex(a): hex(GROUP_COPY if v == GROUP_TABLE_ROM
                                 else STRIP_COPY)
                     for a, v in LITERALS.items()},
        "chip_ids": [hex(i) for i in CHIP_IDS], "strip_id": hex(STRIP_ID),
        "fallback_ids": [hex(i) for i in FALLBACK_IDS],
        "png_addrs": [hex(a) for a in png_addrs],
        "png_bytes": [len(p) for p in pngs],
        "pngs": pngs,
    }
    return bytes(block), info
