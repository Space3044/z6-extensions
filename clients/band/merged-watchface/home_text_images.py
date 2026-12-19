#!/usr/bin/env python3
"""Static home-page text as LVGL .bin images (cf=10 INDEXED_8BIT).

Why images at all: this host's lvgl.Font ignores its arguments --
any name, any size, a bogus name, BUILTIN_FONT.DEFAULT and
MONTSERRAT_14 all return the identical userdata pointer (== in Lua).
So no Lua font name can give Chinese here; the default font has none,
hence boxes. The native Z6CAM module is unaffected (it calls the
firmware font entry directly, not Lua).

Format: LVGL bin header 4B LE bitfield cf:5|rsv:3|rsv2:2|w:11|h:11,
then for cf=10 a 256x4 BGRA palette + 1 index byte/pixel. Each string
is one colour, so palette[i] = that colour with alpha=i and the index
plane is just the antialiased alpha -- lossless. check_num0() can
assert the header layout against a stock true-color image the builder
supplies (cf=5, 44x86); it proves the header, not the indexed body,
which is stock LVGL.

The font is the builder's own local input: no font ships in this
repository. Any font covering the strings below works; widths follow
the font, and the layout centres subtitles by their real width.
"""
import math
import os
import struct

from PIL import Image, ImageDraw, ImageFont

HEIGHT = {28: 32, 22: 25, 18: 22}
# name, text, size, RGB -- the 11 static Chinese strings on the home page.
# (Loader page is all English; version/'>' stay ASCII labels.)
TEXTS = [
    ("hz_title",   "米环管理",              28, 0xF2F2F2),
    ("hz_z6",      "尼康 Z6",               28, 0xF2F2F2),
    ("hz_z6sub",   "遥控快门 · 位置 · 时间", 18, 0x8A8F94),
    ("hz_apps",    "快应用",                22, 0xF2F2F2),
    ("hz_apps_s",  "应用管理",              18, 0x777C82),
    ("hz_stor",    "存储",                  22, 0xF2F2F2),
    ("hz_stor_s",  "空间用量",              18, 0x777C82),
    ("hz_clean",   "清理",                  22, 0xF2F2F2),
    ("hz_clean_s", "大文件",                18, 0x777C82),
    ("hz_reb",     "重新绑定",              22, 0xA98F8A),
    ("hz_reb_s",   "危险操作",              18, 0x777C82),
]


def _header(cf, w, h):
    assert 0 < w < 2048 and 0 < h < 2048
    return struct.pack("<I", cf | (w << 10) | (h << 21))


def check_num0(path):
    d = open(path, "rb").read()
    v = struct.unpack("<I", d[:4])[0]
    cf, w, h = v & 31, (v >> 10) & 2047, (v >> 21) & 2047
    assert (cf, w, h) == (5, 44, 86) and (v >> 5) & 31 == 0, (cf, w, h)
    assert len(d) == 4 + w * h * 4 and _header(cf, w, h) == d[:4]
    return f"num0.bin cf={cf} {w}x{h} len={len(d)}=4+w*h*4 header-layout OK"


def make(font_path):
    """Return [(name, bin_bytes, w, h, text)], cmap-audited."""
    from fontTools.ttLib import TTFont
    cmap = TTFont(font_path).getBestCmap()
    out = []
    for name, text, size, rgb in TEXTS:
        missing = [c for c in text if ord(c) not in cmap]
        assert not missing, (name, missing)
        font = ImageFont.truetype(font_path, size)
        probe = ImageDraw.Draw(Image.new("L", (8, 8)))
        w = math.ceil(probe.textlength(text, font=font))
        h = HEIGHT[size]
        # Vertical: align on a fixed reference glyph so rows don't jitter.
        _, top, _, bot = probe.textbbox((0, 0), "米环", font=font)
        y = (h - (bot - top)) // 2 - top
        alpha = Image.new("L", (w, h), 0)
        ImageDraw.Draw(alpha).text((0, y), text, font=font, fill=255)
        assert alpha.getextrema()[1] > 200, name   # actually drew glyphs
        r, g, b = (rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255
        palette = b"".join(bytes((b, g, r, i)) for i in range(256))
        data = _header(10, w, h) + palette + alpha.tobytes()
        assert len(data) == 4 + 1024 + w * h
        out.append((name, data, w, h, text))
    return out



if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        sys.exit("usage: home_text_images.py FONT.ttf [stock-num0.bin]")
    if len(sys.argv) > 2:
        print(check_num0(sys.argv[2]))
    for name, data, w, h, text in make(sys.argv[1]):
        print(f"{name}.bin {w}x{h} {len(data)}B {text!r}")
