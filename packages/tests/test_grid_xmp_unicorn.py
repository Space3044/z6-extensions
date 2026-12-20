#!/usr/bin/env python3
"""Unicorn generation-time GRID XMP: the real stock crd writer.

Runs the stock crd: text writer 0x1019474c in the built
loader-eg.bin -- real header append, real bounded append
0x10194918 (this is what proves its %06u support), real
closing-tag site with the firmware wrapper, real overflow
check afterwards -- with the real GRID.PATCH handler registered
through the real grid_set.  Only the five stock element
sub-writers are stubbed (they need a full capture context and
only add crd elements; one stub can pre-fill the buffer to a
chosen remaining).  Assertions: no package / frame off / mark
off / bad pointer layout / zero rectangle / too little room /
overflow already set all leave the stock text byte for byte;
on = stock + exactly the 372-byte crs Description, XML-legal,
coordinates per rectangle (FX/DX/1:1-shaped/16:9-shaped, all
four ratios), and INIT-time (pre-finalize) registration is
reachable once the block is published.  Unicorn is not camera
evidence: the record timing, JPEG exclusion and packet
assembly stay real-camera test items.
"""
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_grid_unicorn import Run, STATE, cfg_bytes  # noqa: E402
import grid_host  # noqa: E402
import menu_host  # noqa: E402

CRD_WRITER = 0x1019474C
SUB_WRITERS = (0x101949CE, 0x101945C2, 0x101944B8, 0x10194378,
               0x10194954)
CTX = 0xC2000000
REC = 0xC2010000
BUF = REC + 0x1028
BLOCK = 0xC1A00000
PAGE0 = 0xC18335A4


def crs_text(top, left, bottom, right):
    def v(m):
        return f"{m // 1000000}.{m % 1000000:06d}"
    return ('<rdf:Description rdf:about="" '
            'xmlns:crs="http://ns.adobe.com/camera-raw-'
            'settings/1.0/">'
            '<crs:HasCrop>True</crs:HasCrop>'
            f'<crs:CropTop>{v(top)}</crs:CropTop>'
            f'<crs:CropLeft>{v(left)}</crs:CropLeft>'
            f'<crs:CropBottom>{v(bottom)}</crs:CropBottom>'
            f'<crs:CropRight>{v(right)}</crs:CropRight>'
            '<crs:CropAngle>0</crs:CropAngle>'
            '<crs:CropConstrainToWarp>0'
            '</crs:CropConstrainToWarp></rdf:Description>'
            ).encode()


def micro(w, h, ratio):
    num, den = ((21, 9), (65, 25), (4, 3), (47, 20))[ratio]
    if w * den > h * num:
        fw, fh = h * num // den, h
    else:
        fw, fh = w, w * den // num
    fw, fh = max(2, fw & ~1), max(2, fh & ~1)
    x, y = ((w - fw) // 2) & ~1, ((h - fh) // 2) & ~1

    def m(v, t):
        return 0 if v <= 0 else 1000000 if v >= t else \
            (v * 1000000 + t // 2) // t
    return m(x, w), m(y, h), m(x + fw, w), m(y + fh, h)


class Xmp:
    def __init__(self, cfg=None, register=True, pre_finalize=False):
        self.run = Run(cfg=cfg)
        self.run.init()
        run = self.run
        del run.mocks[grid_host.GRID_SET]
        run.uc.mem_write(BLOCK, bytes(menu_host.HOST_STATE_SIZE))
        run.uc.mem_write(BLOCK, struct.pack("<I",
                                            menu_host.STATE_MAGIC))
        if pre_finalize:
            # INIT timing: only +0x24 exists; register, then the
            # block is published before any photo is taken
            run.uc.mem_write(PAGE0 + 0x24, struct.pack("<I", BLOCK))
            run.uc.mem_write(PAGE0 + 0x28, struct.pack("<I", 0))
            if register:
                assert run.call(grid_host.GRID_SET, 0,
                                STATE + 0x160) == 0
            run.uc.mem_write(PAGE0 + 0x28, struct.pack(
                "<I", BLOCK + menu_host.OWN_META_OFF))
        else:
            run.uc.mem_write(PAGE0 + 0x28, struct.pack(
                "<I", BLOCK + menu_host.OWN_META_OFF))
            if register:
                assert run.call(grid_host.GRID_SET, 0,
                                STATE + 0x160) == 0
        self.prefill_remaining = None
        self.force_overflow = False
        for addr in SUB_WRITERS:
            run.mocks[addr] = lambda: run.ret(0)
        run.mocks[SUB_WRITERS[0]] = self._first_sub

    def _first_sub(self):
        run = self.run
        if self.prefill_remaining is not None:
            cursor, remaining, _o = struct.unpack(
                "<III", run.uc.mem_read(CTX + 0x808, 12))
            n = remaining - self.prefill_remaining
            assert n >= 0
            run.uc.mem_write(cursor, b"x" * n)
            run.uc.mem_write(CTX + 0x808, struct.pack(
                "<III", cursor + n, self.prefill_remaining, 0))
        if self.force_overflow:
            run.uc.mem_write(CTX + 0x810, struct.pack("<I", 1))
        run.ret(0)

    def shoot(self, rect=(16, 12, 6064, 4036), e4_delta=0x30,
              cc_delta=0xCB0):
        run = self.run
        run.uc.mem_write(CTX, bytes(0x900))
        run.uc.mem_write(REC, bytes(0x2000))
        run.uc.mem_write(CTX + 0xE8, struct.pack("<I", BUF))
        run.uc.mem_write(CTX + 0xE4, struct.pack("<I", BUF - e4_delta))
        run.uc.mem_write(CTX + 0xCC, struct.pack("<I", BUF - cc_delta))
        run.uc.mem_write(REC + 0x182, struct.pack("<HHHH", *rect))
        run.call(CRD_WRITER, CTX)
        raw = bytes(run.uc.mem_read(BUF, 2048))
        return raw.split(b"\0")[0]


def main():
    on = cfg_bytes(1, 0, 0, 0, 1, mark=1)
    # stock reference: no package registered
    stock = Xmp(cfg=on, register=False).shoot()
    assert stock.startswith(b'<rdf:Description rdf:about="" '
                            b'xmlns:crd='), stock
    assert stock.endswith(b'</rdf:Description>')
    assert b'crs:' not in stock

    # on: stock + 372B crs, XML-legal as an RDF body
    x = Xmp(cfg=on)
    got = x.shoot()
    l, t, r, b = micro(6048, 4024, 0)
    assert (l, t, r, b) == (0, 177932, 1000000, 822068)
    want = crs_text(t, l, b, r)
    assert len(want) == 372
    assert got == stock + want, got[len(stock):]
    ET.fromstring(b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/'
                  b'02/22-rdf-syntax-ns#">' + got + b'</rdf:RDF>')
    # INIT (pre-finalize) registration reaches the hook
    assert Xmp(cfg=on, pre_finalize=True).shoot() == got

    # every refusal is the stock text byte for byte
    assert Xmp(cfg=cfg_bytes(0, 0, 0, 0, 1, mark=1)).shoot() == stock
    assert Xmp(cfg=cfg_bytes(1, 0, 0, 0, 1, mark=2)).shoot() == stock
    assert x.shoot(e4_delta=0x34) == stock
    assert x.shoot(cc_delta=0xCB4) == stock
    assert x.shoot(rect=(0, 0, 0, 0)) == stock
    assert x.shoot(rect=(0, 0, 999, 4024)) == stock
    # too little room: closing tag still lands, no crs, and the
    # stock overflow discard never trips (crd text survives)
    x.prefill_remaining = 390      # 19B closing tag -> 371 left
    got = x.shoot()
    assert b'crs:' not in got and got.endswith(b'</rdf:Description>')
    assert got.startswith(stock[:80])
    x.prefill_remaining = 393      # -> 374 left: exactly enough
    got = x.shoot()
    assert got.endswith(want), got[-80:]
    x.prefill_remaining = None
    # overflow already set: package adds nothing; the stock
    # caller then discards the whole section itself
    x.force_overflow = True
    assert x.shoot() == b""
    x.force_overflow = False

    # rectangles x ratios: coordinates are the rectangle's own
    rects = [(6048, 4024), (3936, 2624), (4016, 4016), (6048, 3400)]
    for ratio in range(4):
        xr = Xmp(cfg=cfg_bytes(1, ratio, 0, 0, 1, mark=1))
        for w, h in rects:
            got = xr.shoot(rect=(8, 6, 8 + w, 6 + h))
            l, t, r, b = micro(w, h, ratio)
            assert got == stock + crs_text(t, l, b, r), (ratio, w, h)
    print("ALL GRID XMP UNICORN TESTS PASS")


if __name__ == "__main__":
    main()
