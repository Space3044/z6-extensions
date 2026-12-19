#!/usr/bin/env python3
"""Unicorn test of the 8th-tab chip icon lookup stub (tab_icon_host).

Runs the real stub + stock clamp from loader-eg.bin against the real
stock image table in the EG image.  Covers: own IDs 0x1503..0x1508
served from the own table, stock IDs (incl. clock group 7 and the
last stock ID 0x1502) served stock, out-of-range IDs (0x1509 falls
through to the stock table exactly like stock lookup would, 0xffff
clamped to 0 by the stock clamp), only the four stock-copied fields
written, and the corrupt-entry fallback to stock clock/strip IDs.
Also asserts the built EG literals / table copies / PNG headers.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
sys.path.insert(0, str(HERE.parent / "src"))
import tab_icon_host as ti  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,  # noqa: E402
                               UC_ARM_REG_R1, UC_ARM_REG_SP)

EG = (BUILD / "loader-eg.bin").read_bytes()
MAN = json.loads((BUILD / "loader-manifest.json").read_text())
# resident is manifest-relative (changes per cave edit)
STOCK = _zp.stock_eg().read_bytes()
EG_BASE = 0x10020000
STACK, SENTINEL, RAM = 0x50000000, 0x70000000, 0xC1800000
ID_ADDR, OUT_ADDR = RAM + 0x1000, RAM + 0x1100
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    assert cond, f"{name}: {detail}"
    print(f"ok {name}")


def eg_word(addr):
    return struct.unpack("<I", EG[addr - EG_BASE:addr - EG_BASE + 4])[0]


def entry_fields(table, idx):
    e = EG[table - EG_BASE + idx * 20:table - EG_BASE + idx * 20 + 20]
    return e[0], e[1], struct.unpack("<I", e[4:8])[0], \
        struct.unpack("<I", e[16:20])[0]


class Harness:
    def __init__(self):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc = self.uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(EG_BASE, EG)
        uc.mem_map(RAM, 0x100000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)
        # resource global: limits 0xffff (stock scatter init),
        # +0x28 = stock image table (as stock init setter stores)
        uc.mem_write(ti.RESOURCE_GLOBAL + 0x14,
                     struct.pack("<II", 0xFFFF, 0xFFFF))
        uc.mem_write(ti.RESOURCE_GLOBAL + 0x28,
                     struct.pack("<I", ti.IMAGE_TABLE_ROM))

    def lookup(self, image_id):
        uc = self.uc
        uc.mem_write(ID_ADDR, struct.pack("<I", image_id))
        uc.mem_write(OUT_ADDR, bytes([0xAA]) * 20)
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.reg_write(UC_ARM_REG_R0, ID_ADDR)
        uc.reg_write(UC_ARM_REG_R1, OUT_ADDR)
        uc.emu_start(ti.STUB | 1, SENTINEL, count=10000)
        out = uc.mem_read(OUT_ADDR, 20)
        got_id = struct.unpack("<I", uc.mem_read(ID_ADDR, 4))[0]
        fields = (out[0], out[1],
                  struct.unpack("<I", out[4:8])[0],
                  struct.unpack("<I", out[16:20])[0])
        untouched = out[2:4] == b"\xaa\xaa" and \
            out[8:16] == b"\xaa" * 8
        return got_id, fields, untouched


def main():
    # --- built-EG static claims ---
    check("manifest icon_index 9",
          MAN["menu_host"]["tab"]["icon_index"] == 9)
    check("literals repointed",
          eg_word(0x10406B28) == ti.GROUP_COPY
          and eg_word(0x10407478) == ti.GROUP_COPY
          and eg_word(0x10405E84) == ti.STRIP_COPY)
    group_copy = EG[ti.GROUP_COPY - EG_BASE:ti.GROUP_COPY - EG_BASE + 240]
    group_rom = STOCK[ti.GROUP_TABLE_ROM - EG_BASE:
                      ti.GROUP_TABLE_ROM - EG_BASE + 216]
    check("group copy first 9 verbatim", group_copy[:216] == group_rom)
    check("group 9 = chip ids",
          struct.unpack("<6I", group_copy[216:]) == ti.CHIP_IDS)
    strip_copy = EG[ti.STRIP_COPY - EG_BASE:ti.STRIP_COPY - EG_BASE + 64]
    strip_rom = STOCK[ti.STRIP_TABLE_ROM - EG_BASE:
                      ti.STRIP_TABLE_ROM - EG_BASE + 64]
    check("strip copy first 7 verbatim, [7] chip",
          strip_copy[:56] == strip_rom[:56]
          and struct.unpack("<2I", strip_copy[56:]) == (ti.STRIP_ID, 0x12E4))
    for i in range(6):
        fmt0, fmt1, ln, ptr = entry_fields(ti.IMG_TABLE, i)
        png = EG[ptr - EG_BASE:ptr - EG_BASE + ln]
        want = (3, 480, 1, 3) if i == 5 else (64, 60, 8, 3)
        check(f"own entry {i} png", (fmt0, fmt1) == (0, 0)
              and ti.parse_png(png) == want
              and ti.BASE <= ptr < ti.END)

    h = Harness()
    # own IDs served from own table, id untouched, 4 fields only
    for i in range(6):
        got_id, fields, untouched = h.lookup(ti.FIRST_ID + i)
        check(f"lookup own {ti.FIRST_ID + i:#x}",
              got_id == ti.FIRST_ID + i
              and fields == entry_fields(ti.IMG_TABLE, i) and untouched,
              f"{got_id:#x} {fields}")
    # stock IDs served stock (clock group, last stock ID, ID 0)
    for image_id in (0x12BB, 0x12BC, 0x12BD, 0x12BE, 0x12BF, 0x12DB,
                     0x1502, 0):
        got_id, fields, untouched = h.lookup(image_id)
        check(f"lookup stock {image_id:#x}",
              got_id == image_id
              and fields == entry_fields(ti.IMAGE_TABLE_ROM, image_id)
              and untouched)
    # 0x1509: past own range -> stock table read, same as stock fn
    got_id, fields, _ = h.lookup(0x1509)
    check("lookup 0x1509 stock fallthrough",
          got_id == 0x1509
          and fields == entry_fields(ti.IMAGE_TABLE_ROM, 0x1509))
    # clamp: id >= 0xffff written back as 0, entry 0 served
    got_id, fields, _ = h.lookup(0xFFFF)
    check("lookup 0xffff clamped to 0",
          got_id == 0 and fields == entry_fields(ti.IMAGE_TABLE_ROM, 0))
    got_id, fields, _ = h.lookup(0x12345678)
    check("lookup huge id clamped to 0",
          got_id == 0 and fields == entry_fields(ti.IMAGE_TABLE_ROM, 0))

    # corrupt own entries fall back to stock clock/strip IDs
    for i, (off, bad) in enumerate(((16, 0xDEADBEEF), (16, ti.END),
                                    (16, ti.BASE - 4), (4, 0),
                                    (4, 0x2001), (16, 0))):
        h2 = Harness()
        h2.uc.mem_write(ti.IMG_TABLE + i * 20 + off,
                        struct.pack("<I", bad))
        got_id, fields, _ = h2.lookup(ti.FIRST_ID + i)
        check(f"fallback idx{i} off{off}={bad:#x}",
              fields == entry_fields(ti.IMAGE_TABLE_ROM,
                                     ti.FALLBACK_IDS[i]),
              f"{fields}")
    # boundary: len exactly 0x2000 and ptr at block start still own
    h3 = Harness()
    h3.uc.mem_write(ti.IMG_TABLE + 4, struct.pack("<I", 0x2000))
    _, fields, _ = h3.lookup(ti.FIRST_ID)
    check("len 0x2000 still own", fields[2] == 0x2000
          and fields[3] == entry_fields(ti.IMG_TABLE, 0)[3])

    print(f"tab icon unicorn: {CHECKS} checks PASS")


if __name__ == "__main__":
    main()
