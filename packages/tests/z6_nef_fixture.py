#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""真 Z6 NEF 布局 fixture（2026-12-17 用户真片 DSC_2401 报告）。

MakerNote 逐项照真片：版本 02 11、75 条目（tag/type/count/offset
全照报告）、长度 174658、原厂 0x51 真值 24 字节（压缩值 10 在
+10）、无 0x93、无 0x56/0x5e、0x11 预览目录在 note+62444、
0x201=62542 相对 note+10 指 JPEG。IFD0 28 条含 tag 700 XMP
(552, 12288B)，EXIF 40 条在 12916，MakerNote 在 13680，都照
真片偏移。数据区是哨兵花纹不是真照片，RAW 只留一截哨兵尾巴
（标记不读 RAW）；本地没有真 NEF，这只能证明标记对已知布局
正确，不许拿它冒充真机证据。
"""
import struct

NOTE_OFF = 13680
NOTE_LEN = 174658
EXIF_OFF = 12916
TAIL = bytes((i * 13 + 7) & 0xFF for i in range(8192))
STOCK_51 = bytes.fromhex(
    "303130303034303000000a0000000b000c00000000000000")
assert len(STOCK_51) == 24
# (tag, type, count, value/offset)，真片报告原样
ENTRIES = [
    (0x0001, 7, 4, 825307696), (0x0004, 2, 8, 914), (0x0005, 2, 13, 922),
    (0x0007, 2, 7, 938), (0x0008, 2, 13, 946), (0x0009, 2, 20, 962),
    (0x000b, 8, 2, 4294967295), (0x000c, 5, 4, 982), (0x000d, 7, 4, 393472),
    (0x000e, 7, 4, 786704), (0x0011, 4, 1, 62434), (0x0017, 7, 4, 393472),
    (0x0018, 7, 4, 393472), (0x0019, 10, 1, 1014), (0x001b, 3, 7, 1022),
    (0x001c, 7, 3, 393472), (0x001d, 2, 8, 1038), (0x001e, 3, 1, 1),
    (0x001f, 7, 9, 1046), (0x0022, 3, 1, 0), (0x0023, 7, 108, 1058),
    (0x0024, 7, 4, 480), (0x0025, 7, 14, 1166), (0x002a, 3, 1, 3),
    (0x002b, 7, 16, 1182), (0x002c, 7, 912, 1198), (0x0034, 3, 1, 16),
    (0x0037, 4, 1, 16857), (0x003b, 5, 4, 2110), (0x003c, 3, 1, 1),
    (0x003d, 3, 4, 2142), (0x003e, 3, 1, 1), (0x003f, 10, 2, 2150),
    (0x0040, 7, 12, 2166), (0x0042, 7, 6, 2178), (0x0043, 7, 12, 2186),
    (0x0044, 3, 1, 0), (0x0045, 3, 4, 2198), (0x0046, 3, 2, 0),
    (0x0047, 7, 12, 2206), (0x004d, 7, 84, 2218), (0x004e, 7, 960, 2302),
    (0x004f, 3, 1, 0), (0x0051, 7, 24, 3262), (0x0052, 7, 752, 3286),
    (0x0053, 7, 176, 4038), (0x0054, 7, 20, 4214), (0x0055, 7, 8, 4234),
    (0x0083, 1, 1, 8), (0x0084, 5, 4, 4242), (0x0087, 1, 1, 0),
    (0x0089, 3, 1, 0), (0x008a, 3, 1, 1), (0x008b, 7, 4, 786748),
    (0x008c, 7, 578, 4274), (0x0091, 7, 53674, 4854), (0x0095, 2, 5, 58530),
    (0x0097, 7, 3316, 58538), (0x0098, 7, 108, 61854), (0x0099, 3, 2, 132385752),
    (0x009e, 3, 10, 61962), (0x00a3, 1, 1, 0), (0x00a4, 7, 4, 808465456),
    (0x00a7, 4, 1, 34103), (0x00a8, 7, 163, 61982), (0x00ab, 2, 16, 62146),
    (0x00b0, 7, 16, 62162), (0x00b1, 3, 1, 4), (0x00b6, 7, 8, 62178),
    (0x00b7, 7, 60, 62186), (0x00b8, 7, 172, 62246), (0x00b9, 7, 4, 65280),
    (0x00bb, 7, 8, 62418), (0x00bf, 3, 1, 1), (0x00c0, 7, 8, 62426),
]
IFD0_TAGS = [0x00FE, 0x0100, 0x0101, 0x0102, 0x0103, 0x0106,
             0x010F, 0x0110, 0x0111, 0x0112, 0x0115, 0x0116,
             0x0117, 0x011A, 0x011B, 0x011C, 0x0128, 0x0131,
             0x0132, 0x013B, 0x014A, 0x0214, 0x02BC, 0x8298,
             0x8769, 0x8825, 0x9003, 0x9216]
EXIF_TAGS = [0x829A, 0x829D, 0x8822, 0x8827, 0x8830, 0x8832,
             0x9003, 0x9004, 0x9010, 0x9011, 0x9012, 0x9204,
             0x9207, 0x9208, 0x9209, 0x920A, 0x927C, 0x9286,
             0x9290, 0x9291, 0x9292, 0xA217, 0xA300, 0xA301,
             0xA302, 0xA401, 0xA402, 0xA403, 0xA405, 0xA406,
             0xA407, 0xA408, 0xA409, 0xA40A, 0xA40C, 0xA431,
             0xA432, 0xA433, 0xA434, 0xA435]
JPEG_LEN = 111000


def _ent(tag, typ, count, value):
    return struct.pack("<HHII", tag, typ, count, value)


def _ifd(entries):
    return (struct.pack("<H", len(entries))
            + b"".join(_ent(*e) for e in entries)
            + struct.pack("<I", 0))


def make_note():
    b = bytearray((i * 7 + 3) & 0xFF for i in range(NOTE_LEN))
    b[:18] = b"Nikon\x00\x02\x11\x00\x00II*\x00\x08\x00\x00\x00"
    b[18:18 + 2 + 75 * 12 + 4] = _ifd(ENTRIES)
    b[10 + 3262:10 + 3262 + 24] = STOCK_51       # 0x51 真值
    e54 = bytearray(20)                            # 0x54 形状照真片
    e54[:4] = b"0100"
    struct.pack_into("<I", e54, 8, 111)
    struct.pack_into("<I", e54, 16, 222)
    b[10 + 4214:10 + 4214 + 20] = e54
    # 预览目录 note+62444；两个 rational 紧跟目录，JPEG 在
    # note+10+62542（真片 0x201 值，坐标系报告已验）
    prev = [(0x0103, 3, 1, 6), (0x011A, 5, 1, 62524),
            (0x011B, 5, 1, 62532), (0x0128, 3, 1, 2),
            (0x0201, 4, 1, 62542), (0x0202, 4, 1, JPEG_LEN),
            (0x0213, 3, 1, 1)]
    b[62444:62444 + 2 + 7 * 12 + 4] = _ifd(prev)
    jpg = 10 + 62542
    b[jpg:jpg + 2] = b"\xff\xd8"
    b[jpg + JPEG_LEN - 2:jpg + JPEG_LEN] = b"\xff\xd9"
    return bytes(b)


def make_nef(odd=False, seed=0):
    """一张真布局 NEF。seed 只改 RAW 哨兵尾巴，让同组每张
    可区分、又不碰任何目录。"""
    b = bytearray(NOTE_OFF + NOTE_LEN)
    b[:8] = b"II*\x00" + struct.pack("<I", 8)
    ifd0 = []
    for t in IFD0_TAGS:
        if t == 0x02BC:
            ifd0.append((t, 1, 12288, 552))        # XMP 照真片
        elif t == 0x8769:
            ifd0.append((t, 4, 1, EXIF_OFF))
        else:
            ifd0.append((t, 4, 1, 0))
    b[8:8 + 2 + 28 * 12 + 4] = _ifd(ifd0)
    xmp = b'<x:xmpmeta>Z6-FIXTURE-XMP</x:xmpmeta>'
    b[552:552 + len(xmp)] = xmp
    exif = [(t, 7, NOTE_LEN, NOTE_OFF) if t == 0x927C
            else (t, 4, 1, 0) for t in EXIF_TAGS]
    b[EXIF_OFF:EXIF_OFF + 2 + 40 * 12 + 4] = _ifd(exif)
    b[NOTE_OFF:] = make_note()
    tail = bytearray(TAIL)
    tail[:4] = struct.pack("<I", 0x5A365241 + seed)
    out = bytes(b) + bytes(tail)
    if (len(out) & 1) != bool(odd):
        out += b"\x00"
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(make_nef())
