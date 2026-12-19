#!/usr/bin/env python3
"""Unicorn test of 8-row subpages (menu_host, 2026-12-18).

Runs the real register / finalize / row-stub dispatch /
sub_group_load / choice code from loader-eg.bin against the
stock ROM menu templates in the same image, with only the
stock slot writers, language getter, open_page, refresh and
move handlers mocked (and recorded).  Covers: finalize with
10 main rows (total 10 / per_screen 8, geometry row 7 at
y426..474, row 7/9 controls and event stubs), a 7-row and an
8-row subpage entered through their entry stubs (counts in
own+sub meta and the geometry head, every label/value slot,
no ninth row written), in-place toggles on rows 5/6/7 that
stay on the subpage with ON in the value slot, the 9th sub
row refused ERR_FULL, a 5-row choice window opened from the
8-row subpage (scroll with wrap, confirm and preview-rollback
both restoring 8 rows and the selection), a 3-row group after
the 8-row one with no descriptor or count bleed, re-entry
keeping state, and the top-LCD state / subpage object /
block canaries untouched by the 256 B group copy.

Unicorn passing is NOT real-camera evidence: it proves the
host tables, counts and slots the stock framework is handed,
not stock rendering, touch, or dial behaviour on hardware.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
import menu_host as mh  # noqa: E402

from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB  # noqa: E402
from unicorn import (Uc, UC_ARCH_ARM, UC_HOOK_CODE,  # noqa: E402
                     UC_MODE_THUMB)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_SP)

EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
EG_BASE = 0x10020000
STACK, SENTINEL, RAM, HEAP = 0x50000000, 0x70000000, 0xC1800000, 0x20000000
BLOCK = HEAP + 0x10000
CANARY = 0xA5
TOPLCD_OFF, TOPLCD_SIZE = 4224, 64   # toplcd_host state, copy neighbour
# stock entry points the host calls (even addresses; Thumb bit set
# in the host's blx registers)
MALLOC, LANG_GETTER = 0x10164A44, 0x10409234
UTF16_WRITER, ASCII_WRITER = 0x103FE86C, 0x103FE810
OPEN_PAGE, REFRESH, NOTIFY = 0x104078CC, 0x10407FD2, 0x10405274
MOVE_UP, MOVE_DOWN = 0x10407BFA, 0x10407C06
SLOT_TABLE = 0xC201A164              # 12 B per slot, +4 = text ptr


class Harness:
    def __init__(self):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc = self.uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(EG_BASE, EG)
        uc.mem_map(RAM, 0x900000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)
        uc.mem_map(HEAP, 0x40000)
        uc.mem_write(BLOCK - 64, bytes([CANARY]) * 64)
        uc.mem_write(BLOCK + mh.HOST_STATE_SIZE, bytes([CANARY]) * 64)
        for slot in range(270, 305):
            uc.mem_write(SLOT_TABLE + slot * 12 + 4,
                         struct.pack("<I", HEAP))
        self.heap = HEAP
        self.slots = {}              # slot -> last text written
        self.slot_log = []           # (slot, text) since last clear
        self.opened, self.refreshes = [], 0
        self.lang = 26
        self._stock_ram()
        uc.hook_add(UC_HOOK_CODE, self._hook)

    def _stock_ram(self):
        """RAM half of the finalize fingerprint; the controls /
        dispatch / layout / event tables it points at are the
        real stock ROM tables inside loader-eg.bin."""
        w = lambda a, v: self.uc.mem_write(a, struct.pack("<I", v))
        w(0xC18335D0 + 0x28, 0xC18718F0)          # tab obj -> meta
        w(0xC18718F0 + 0x0C, 0x112CE09C)          # tab controls ROM
        w(0xC18718F0 + 0x10, 0x112D390C)          # tab dispatch ROM
        w(0xC18718F0 + 0x14, 7 | (7 << 16))
        w(0xC1838984, 0x01E80002)                 # template page obj
        w(0xC1838984 + 0x28, 0xC1874E78)          # template meta
        w(0xC1874E78, 4098)
        w(0xC1874E78 + 0x08, 0x1139F8CC)          # layout ROM
        w(0xC1874E78 + 0x10, 0x113E2824)          # dispatch ROM
        w(0xC1874E78 + 0x14, 3 | (3 << 16))

    def _text(self, ptr, utf16):
        raw = bytes(self.uc.mem_read(ptr, 128))
        if utf16:
            end = next(i for i in range(0, 128, 2)
                       if raw[i:i + 2] == b"\0\0")
            return raw[:end].decode("utf-16-le")
        return raw[:raw.index(0)].decode()

    def _hook(self, uc, addr, size, _):
        ret = None
        if addr == MALLOC:
            assert uc.reg_read(UC_ARM_REG_R0) == mh.HOST_STATE_SIZE
            ret = BLOCK
        elif addr == LANG_GETTER:
            ret = self.lang                       # 26 = Simplified
        elif addr in (UTF16_WRITER, ASCII_WRITER):
            slot = uc.reg_read(UC_ARM_REG_R1)
            text = self._text(uc.reg_read(UC_ARM_REG_R0),
                              addr == UTF16_WRITER)
            self.slots[slot] = text
            self.slot_log.append((slot, text))
            # stock writers recopy the style record into the
            # global runtime table (0x103fe810/86c); style 111
            # stock bytes are font 15 / 36px / scale 100 /
            # tracking 2 -- the nested/style test relies on it
            from unicorn.arm_const import UC_ARM_REG_R2
            if uc.reg_read(UC_ARM_REG_R2) == 111:
                uc.mem_write(mh.STYLE111, bytes([15, 36, 100, 2]))
            ret = 0
        elif addr == OPEN_PAGE:
            self.opened.append((uc.reg_read(UC_ARM_REG_R0),
                                uc.reg_read(UC_ARM_REG_R1)))
            ret = 0
        elif addr == REFRESH:
            self.refreshes += 1
            ret = 0
        elif addr in (NOTIFY, MOVE_UP, MOVE_DOWN):
            ret = 0
        if ret is not None:
            uc.reg_write(UC_ARM_REG_R0, ret)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def call(self, addr, r0=0):
        self.uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        self.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        self.uc.reg_write(UC_ARM_REG_R0, r0)
        self.uc.emu_start(addr | 1, SENTINEL, count=4000000)
        return self.uc.reg_read(UC_ARM_REG_R0)

    def alloc(self, data):
        ptr, self.heap = self.heap, self.heap + ((len(data) + 15) & ~15)
        self.uc.mem_write(ptr, data)
        return ptr

    def utf16(self, text):
        return self.alloc(text.encode("utf-16-le") + b"\0\0")

    def code(self, asm):
        ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
        enc, _ = ks.asm(asm, addr=self.heap)
        return self.alloc(bytes(enc)) | 1

    def desc(self, order, flags, label, value=0, action=0, ctx=0):
        return self.alloc(struct.pack(
            "<IHHIIIIII", (1 << 16) | 32, order, flags, label,
            value, action, 0, ctx, 0))

    def word(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(BLOCK + off, 4))[0]

    def stub(self, row):
        self.slot_log.clear()
        return self.call(mh.ROW_STUB_BASE + row * 4)

    def event(self, row, code):
        base = BLOCK + mh.OWN_EVENTS_OFF + row * 256
        for i in range(16):
            ev = struct.unpack("<IIII",
                               self.uc.mem_read(base + i * 16, 16))
            if ev[0] == code:
                return ev
        raise AssertionError(f"row {row} has no event {code:#x}")

    def counts(self):
        return (self.word(mh.OWN_META_OFF + 20),
                self.word(mh.SUB_META_OFF + 20),
                self.word(mh.OWN_GEO_OFF))

    def labels(self, n):
        return [self.slots[mh.LABEL_SLOTS[i]] for i in range(n)]

    def values(self, n):
        return [self.slots[mh.VALUE_SLOTS[i]] for i in range(n)]


def main():
    assert mh.MAX_SUB_ROWS == 8
    assert mh.SUB_DESC_OFF == TOPLCD_OFF + TOPLCD_SIZE
    assert mh.SUB_DESC_OFF + 8 * 32 == mh.SUB_OBJ_OFF
    h = Harness()
    on, off = h.alloc(b"ON\0"), h.alloc(b"OFF\0")
    # package-side callbacks: ctx = {state, actions, ON, OFF, ...}
    value_fn = h.code("""
        ldr r1, [r0]
        cmp r1, #0
        beq v_off
        ldr r0, [r0, #8]
        bx lr
    v_off:
        ldr r0, [r0, #12]
        bx lr
    """)
    toggle_fn = h.code("""
        ldr r1, [r0]
        eor r1, r1, #1
        str r1, [r0]
        ldr r1, [r0, #4]
        adds r1, #1
        str r1, [r0, #4]
        movs r0, #0
        bx lr
    """)
    opener_fn = h.code("""
        ldr r3, [r0, #20]
        ldr r0, [r0, #16]
        bx r3
    """)
    # choice ctx = {n, current, set_rec, preview_rec, labels}
    choice_labels = h.alloc(struct.pack(
        "<12I", *[h.utf16(f"O{i}") for i in range(12)]))
    cctx = h.alloc(struct.pack("<IIiiI", 12, 10, -1, -1,
                               choice_labels))
    title_table = h.alloc(struct.pack("<II", h.utf16("CT"),
                                      h.utf16("CE")))
    choice_desc = h.alloc(struct.pack(
        "<IIIIIIII", (1 << 16) | 32, title_table,
        h.code("ldr r0, [r0]\nbx lr\n"),
        h.code("ldr r0, [r0, #16]\nldr r0, [r0, r1, lsl #2]\nbx lr\n"),
        h.code("ldr r0, [r0, #4]\nbx lr\n"),
        h.code("str r1, [r0, #8]\nstr r1, [r0, #4]\nbx lr\n"),
        h.code("str r1, [r0, #12]\nbx lr\n"), cctx))
    choice_open = int(MANIFEST["menu_host"]["choice_open"], 16)

    def row_ctx(extra=(0, 0)):
        return h.alloc(struct.pack("<IIIIII", 0, 0, on, off, *extra))

    # 10 main rows: entries for groups 0/1/2, then 7 fillers
    for g in range(3):
        assert h.call(mh.MENU_REGISTER, h.desc(
            100 * (g + 1), 1 | (g << 8), h.utf16(f"E{g}"))) == 0
    for i in range(3, 10):
        assert h.call(mh.MENU_REGISTER, h.desc(
            100 * (i + 1), 0, h.utf16(f"M{i}"))) == 0
    assert h.call(mh.MENU_REGISTER, h.desc(
        9999, 0, h.utf16("X"))) == mh.ERR_FULL

    # group 0: 7 toggles; group 1: 8 rows (row 6 opens a choice
    # list, the rest toggle), registered back to front so every
    # registration shifts descriptors up the stride; group 2: 3
    ctxs = {}
    plan = {0: 7, 1: 8, 2: 3}
    for g, n in plan.items():
        rows = list(range(n))
        for i in (reversed(rows) if g == 1 else rows):
            extra = (choice_desc, choice_open | 1) \
                if (g, i) == (1, 6) else (0, 0)
            ctxs[g, i] = row_ctx(extra)
            action = opener_fn if extra[0] else toggle_fn
            assert h.call(mh.MENU_REGISTER_SUB, h.desc(
                100 * (i + 1), g << 8, h.utf16(f"{'ABC'[g]}{i}"),
                value_fn, action, ctxs[g, i])) == 0, (g, i)
    assert h.call(mh.MENU_REGISTER_SUB, h.desc(
        9999, 1 << 8, h.utf16("B8"))) == mh.ERR_FULL
    assert h.call(mh.MENU_REGISTER_SUB, h.desc(
        100, 8 << 8, h.utf16("X"))) == mh.ERR_BAD_DESC

    assert h.call(mh.MENU_FINALIZE) == 10
    assert h.word(mh.ST_FINAL) == 1 and h.word(mh.ST_BUILT) == 10
    own, _sub, geo = h.counts()
    assert (own, geo) == (10 | (8 << 16), 8)     # main still scrolls
    assert h.labels(10) == ["E0", "E1", "E2"] + \
        [f"M{i}" for i in range(3, 10)]
    # geometry: 8 screen rows, last box exactly inside 480
    rect = lambda i: struct.unpack(  # noqa: E731
        "<HHHH", h.uc.mem_read(BLOCK + mh.GEO_BOX_OFF + i * 8, 8))
    assert rect(0) == (72, 62, 702, 110)
    assert rect(7) == (72, 426, 702, 474)
    for row in (7, 9):                            # controls + stub
        ctl = mh.OWN_CONTROLS_OFF + row * 28
        assert h.word(ctl) == mh.LABEL_SLOTS[row]
        assert h.word(ctl + 20) == mh.VALUE_SLOTS[row]
        assert h.word(ctl + 24) == mh.ROW_ID_BASE + row
        ev = h.event(row, 571)                    # an enter code
        assert ev[1] == (mh.ROW_STUB_BASE | 1) + row * 4
    assert h.word(mh.SUB_OBJ_OFF) == 2 | (955 << 16)
    sub_obj = bytes(h.uc.mem_read(BLOCK + mh.SUB_OBJ_OFF, 44))
    h.uc.mem_write(BLOCK + TOPLCD_OFF, bytes([CANARY]) * TOPLCD_SIZE)

    def back():
        handler = h.event(0, 0x23A)[1]            # left key, host-set
        h.slot_log.clear()
        h.call(handler)

    # --- 7-row subpage ---
    h.stub(0)
    assert h.opened == [(2, 955)]
    assert h.word(mh.ST_VIEW) == 1 and h.word(mh.ST_SUB_N) == 7
    assert h.counts() == (7 | (7 << 16), 7 | (7 << 16), 7)
    assert h.slots[mh.TITLE_SLOT] == "E0"
    assert h.labels(7) == [f"A{i}" for i in range(7)]
    assert h.values(7) == ["OFF"] * 7
    written = {slot for slot, _ in h.slot_log}
    assert mh.LABEL_SLOTS[7] not in written       # no eighth row
    refreshes = h.refreshes
    h.stub(6)                                     # toggle last row
    assert h.word(mh.ST_VIEW) == 1                # stayed on the page
    assert h.opened == [(2, 955)] and h.refreshes > refreshes
    assert struct.unpack("<II", h.uc.mem_read(ctxs[0, 6], 8)) == (1, 1)
    assert h.values(7)[6] == "ON"
    h.call(h.word(mh.OWN_CB_OFF), BLOCK + mh.SUB_OBJ_OFF)  # cb0 pass
    assert h.word(mh.ST_VIEW) == 1 and h.values(7)[6] == "ON"
    back()
    assert h.word(mh.ST_VIEW) == 0
    assert h.counts()[0] == 10 | (8 << 16) and h.counts()[2] == 8
    assert h.slots[mh.TITLE_SLOT] == "Z6++"

    # --- 8-row subpage ---
    h.stub(1)
    assert h.word(mh.ST_VIEW) == 1 and h.word(mh.ST_SUB_N) == 8
    assert h.counts() == (8 | (8 << 16), 8 | (8 << 16), 8)
    assert h.slots[mh.TITLE_SLOT] == "E1"
    assert h.labels(8) == [f"B{i}" for i in range(8)]
    assert h.values(8) == ["OFF"] * 8
    assert bytes(h.uc.mem_read(BLOCK + TOPLCD_OFF, TOPLCD_SIZE)) == \
        bytes([CANARY]) * TOPLCD_SIZE             # copy stayed in box
    assert bytes(h.uc.mem_read(BLOCK + mh.SUB_OBJ_OFF, 44)) == sub_obj
    for row in (7, 5):                            # rows past the old cap
        opened = list(h.opened)
        h.stub(row)
        assert h.word(mh.ST_VIEW) == 1 and h.opened == opened
        assert h.values(8)[row] == "ON", row

    # --- choice window from the 8-row subpage, unchanged ---
    h.stub(6)
    assert h.word(mh.ST_VIEW) == 2
    assert h.counts() == (5 | (5 << 16), 5 | (5 << 16), 5)
    assert h.slots[mh.TITLE_SLOT] == "CT"
    assert h.labels(5) == [f"O{i}" for i in range(7, 12)]
    down = h.event(0, 0x239)[1]
    h.call(down)                                  # 10 -> 11
    h.call(down)                                  # wraps, window scrolls
    assert h.labels(5) == [f"O{i}" for i in range(5)]
    assert struct.unpack("<i", h.uc.mem_read(cctx + 12, 4))[0] == 0
    h.stub(2)                                     # OK on O2
    assert struct.unpack("<i", h.uc.mem_read(cctx + 8, 4))[0] == 2
    assert h.word(mh.ST_VIEW) == 1
    assert h.counts() == (8 | (8 << 16), 8 | (8 << 16), 8)
    assert h.labels(8) == [f"B{i}" for i in range(8)]
    sel, first = struct.unpack(
        "<HH", h.uc.mem_read(BLOCK + mh.SUB_OBJ_OFF + 0x16, 4))
    assert (sel, first) == (6, 0)                 # selection restored
    h.stub(6)                                     # again, then left
    h.call(h.event(0, 0x239)[1])                  # preview 3
    assert struct.unpack("<i", h.uc.mem_read(cctx + 12, 4))[0] == 3
    back()                                        # rollback to 2
    assert struct.unpack("<i", h.uc.mem_read(cctx + 12, 4))[0] == 2
    assert h.word(mh.ST_VIEW) == 1 and h.counts()[2] == 8
    back()
    assert h.word(mh.ST_VIEW) == 0

    # --- short old-style group after the 8-row one: no bleed ---
    h.stub(2)
    assert h.counts() == (3 | (3 << 16), 3 | (3 << 16), 3)
    assert h.labels(3) == ["C0", "C1", "C2"]
    tail = bytes(h.uc.mem_read(BLOCK + mh.SUB_DESC_OFF + 3 * 32,
                               5 * 32))
    assert tail == bytes(len(tail))               # B descs cleared
    h.stub(2)
    assert h.word(mh.ST_VIEW) == 1 and h.values(3)[2] == "ON"
    back()
    h.stub(1)                                     # state kept per row
    assert h.counts()[2] == 8
    assert h.values(8)[7] == "ON" and h.values(8)[0] == "OFF"
    back()

    assert bytes(h.uc.mem_read(BLOCK - 64, 64)) == bytes([CANARY]) * 64
    assert bytes(h.uc.mem_read(BLOCK + mh.HOST_STATE_SIZE, 64)) == \
        bytes([CANARY]) * 64
    assert bytes(h.uc.mem_read(BLOCK + TOPLCD_OFF, TOPLCD_SIZE)) == \
        bytes([CANARY]) * TOPLCD_SIZE
    print("menu subrows ok (7/8-row subpages, choice window kept)")
    print("ALL MENU SUBROW UNICORN TESTS PASS")


if __name__ == "__main__":
    main()
