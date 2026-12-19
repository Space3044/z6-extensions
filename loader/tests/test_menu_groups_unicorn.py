#!/usr/bin/env python3
"""Unicorn test of the menu host subpage groups (menu_host).

Runs the real register / register_sub / sub_group_load code from
loader-eg.bin.  Covers: the malloc request is the full block
size, all 8 groups register (group 7 included -- the top group
is the one a flag-clobbering limit load would reject, see the
2026-12-16 note in menu_host), group 8 is ERR_BAD_DESC, the
8-row cap is per group, counts/descs land in their own group
slots without touching neighbouring groups or running past
the block, sub_group_load loads each entry's group (count,
sub meta, descs) and clamps an out-of-range entry group to 0.

Unicorn passing is NOT real-camera evidence: it proves the
host table logic, not stock rendering of the subpage.
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
import menu_host as mh  # noqa: E402

from unicorn import (Uc, UC_ARCH_ARM, UC_HOOK_CODE,  # noqa: E402
                     UC_MODE_THUMB)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_SP)

EG = (BUILD / "loader-eg.bin").read_bytes()
EG_BASE = 0x10020000
STACK, SENTINEL, RAM = 0x50000000, 0x70000000, 0xC1800000
HEAP = 0x20000000
PAGE0 = 0xC18335A4          # own page record; +0x24 state stash
MALLOC = 0x10164A44         # stock malloc, mocked below
BLOCK = HEAP + 0x10000
CANARY = 0xA5


class Harness:
    def __init__(self):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc = self.uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(EG_BASE, EG)
        uc.mem_map(RAM, 0x100000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)
        uc.mem_map(HEAP, 0x40000)
        # canary around the block: registration must stay inside
        uc.mem_write(BLOCK - 64, bytes([CANARY]) * 64)
        uc.mem_write(BLOCK + mh.HOST_STATE_SIZE, bytes([CANARY]) * 64)
        self.malloc_sizes = []
        self.heap = HEAP
        uc.hook_add(UC_HOOK_CODE, self._hook)

    def _hook(self, uc, addr, size, _):
        if addr == MALLOC:
            self.malloc_sizes.append(uc.reg_read(UC_ARM_REG_R0))
            uc.reg_write(UC_ARM_REG_R0, BLOCK)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def call(self, addr, r0=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.reg_write(UC_ARM_REG_R0, r0)
        uc.emu_start(addr | 1, SENTINEL, count=200000)
        return uc.reg_read(UC_ARM_REG_R0)

    def desc(self, order, flags, label):
        ptr = self.heap
        self.heap += 64
        self.uc.mem_write(ptr, struct.pack(
            "<IHHIIIIII", (1 << 16) | 32, order, flags, label,
            0, 0, 0, 0, 0))
        return ptr

    def word(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(BLOCK + off, 4))[0]


def main():
    assert mh.MAX_SUB_GROUPS == 8
    assert mh.GROUP_CNT_OFF + 8 * 4 == mh.HOST_STATE_SIZE == 14080
    h = Harness()
    label = HEAP + 0x8000
    h.uc.mem_write(label, "x\0".encode("utf-16-le"))

    # one entry row per group (8 of the 10 main rows), plus an
    # out-of-range entry: main registration does not validate
    # the group byte, sub_group_load clamps it (checked below)
    for g in range(8):
        assert h.call(mh.MENU_REGISTER,
                      h.desc(100 + g * 10, 1 | (g << 8), label)) == 0
    assert h.malloc_sizes == [mh.HOST_STATE_SIZE], h.malloc_sizes
    assert h.call(mh.MENU_REGISTER,
                  h.desc(900, 1 | (9 << 8), label)) == 0

    # group g gets g % 5 + 1 rows, registered out of order
    counts = [g % 5 + 1 for g in range(8)]
    for g in range(8):
        for i in reversed(range(counts[g])):
            assert h.call(mh.MENU_REGISTER_SUB,
                          h.desc(100 * (i + 1), (g << 8) | 2,
                                 label)) == 0, (g, i)
    # top group is valid, one past it is not
    assert h.call(mh.MENU_REGISTER_SUB,
                  h.desc(100, 8 << 8, label)) == mh.ERR_BAD_DESC
    assert h.call(mh.MENU_REGISTER_SUB,
                  h.desc(100, 0xFF00, label)) == mh.ERR_BAD_DESC
    # 8-row cap is per group (5 until 2026-12-18): fill group 4
    # to the full stride, the 9th is ERR_FULL, group 5 still takes
    # rows.  The last group-4 row inserts at the front, so the
    # shift loop moves a desc into the stride's last 32 B.
    assert counts[4] == 5 and mh.MAX_SUB_ROWS == 8
    for order in (600, 700, 1):
        assert h.call(mh.MENU_REGISTER_SUB,
                      h.desc(order, 4 << 8, label)) == 0
    counts[4] = 8
    assert h.call(mh.MENU_REGISTER_SUB,
                  h.desc(999, 4 << 8, label)) == mh.ERR_FULL
    assert h.call(mh.MENU_REGISTER_SUB,
                  h.desc(999, 5 << 8, label)) == 0
    counts[5] += 1

    assert h.word(4) == 9                       # main rows
    assert h.word(mh.ST_SUB_N) == sum(counts)   # total until entry
    assert [h.word(mh.GROUP_CNT_OFF + g * 4)
            for g in range(8)] == counts
    for g in range(8):
        base = mh.GROUP_DESC_OFF + g * mh.GROUP_STRIDE
        orders = [struct.unpack("<H", h.uc.mem_read(
            BLOCK + base + i * 32 + 4, 2))[0]
            for i in range(counts[g])]
        assert orders == sorted(orders), (g, orders)
        flags = [struct.unpack("<H", h.uc.mem_read(
            BLOCK + base + i * 32 + 6, 2))[0]
            for i in range(counts[g])]
        assert all(f >> 8 == g for f in flags), (g, flags)
        # unused stride tail stays zero (no neighbour bleed)
        tail = h.uc.mem_read(BLOCK + base + counts[g] * 32,
                             mh.GROUP_STRIDE - counts[g] * 32)
        assert bytes(tail) == bytes(len(tail)), g

    # sub_group_load per entry, then the clamped entry 8
    for entry in list(range(8)) + [8, 7, 0]:
        g = entry if entry < 8 else 0
        h.uc.reg_write(UC_ARM_REG_R4, BLOCK)
        h.uc.reg_write(UC_ARM_REG_R5, entry)
        h.call(mh.SUB_GROUP_LOAD)
        assert h.word(mh.ST_SUB_N) == counts[g], entry
        assert h.word(mh.SUB_META_OFF + 20) == \
            counts[g] | (counts[g] << 16), entry
        # the whole stride is copied, so a short group also
        # clears the previous group's descs past its count
        loaded = h.uc.mem_read(BLOCK + mh.SUB_DESC_OFF,
                               mh.GROUP_STRIDE)
        src = h.uc.mem_read(
            BLOCK + mh.GROUP_DESC_OFF + g * mh.GROUP_STRIDE,
            mh.GROUP_STRIDE)
        assert bytes(loaded) == bytes(src), entry

    assert bytes(h.uc.mem_read(BLOCK - 64, 64)) == bytes([CANARY]) * 64
    assert bytes(h.uc.mem_read(BLOCK + mh.HOST_STATE_SIZE, 64)) == \
        bytes([CANARY]) * 64
    print("menu groups ok (8 groups, block 14080B)")
    print("ALL MENU GROUP UNICORN TESTS PASS")


if __name__ == "__main__":
    main()
