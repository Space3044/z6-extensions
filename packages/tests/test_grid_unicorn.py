#!/usr/bin/env python3
"""Unicorn GRID.PATCH + grid host + multi-subpage tests.

Package layer: INIT registration (scheme B: 1 main row, order
390, group 1, 6 sub rows incl. v5 crop mark), GRID.CFG default/restore/bad-CRC/
write, menu value/action/
choice preview+set, frame descriptor math for all ratios/types
(aspect priority, gates, off), suppress counts, crop gates/fb
adjust/validator restore.  v5: no task is created at all (the task mocks stay armed and
must stay unused; the generation-time XMP handler is tested
in test_grid_xmp_unicorn.py), the tail carries
no GRID.LOG path at all, menu changes write only GRID.CFG,
and crop gates are
asserted by behaviour
(stock-original fallback, fb sets, validator calls) alone.
Firmware layer: grid_set storage and
ERR_STATE, dispatch frame/crop/suppress through the real cave
fragments, multi-subpage registration + sub_group_load copies
(synthetic fixture only: groups 0-3 with counts [3, 3, 2, 3],
not the registry ledger).
"""
import binascii
import json
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import BUILD, PKGS  # noqa: E402
import grid_host  # noqa: E402
import menu_host  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE  # noqa
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_SP)

EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
LINK = 0x20000000
STATE = LINK + 0x100
STACK = 0x50000000
HEAP = 0x60000000
SENTINEL = 0x70000000
DESC = grid_host.DESC_ADDR
RECT = grid_host.RECT_ADDR
F_OPEN, F_CLOSE, F_READ, F_WRITE = 0x1027DB32, 0x1027DB5C, \
    0x1027DBA8, 0x1027DBD8
FLOAT2INT = 0x1020CDC4
CDFC = 0x1020CDFC
CROP_GET, CROP_SET = 0x102435B8, 0x10243598
CROP_VALIDATE, CROP_STOCK = 0x1025A8AC, 0x10243606
MALLOC = 0x10164A44
TASK_EVENT_CREATE, TASK_CREATE = 0x10171008, 0x10170BF6
TASK_START, TASK_SIGNAL, DCACHE_CLEAN = 0x10170D32, 0x10170D38, 0x101EBD3C


def tail_of(path):
    data = Path(path).read_bytes()
    assert data[:4] == b"Z6LP"
    off = 24
    while off + 8 <= len(data):
        stype, _ver, slen = struct.unpack_from("<HHI", data, off)
        if stype == 1:
            return data[off + 8:off + 8 + slen]
        off += 8 + slen
    raise AssertionError("no TAIL")


def _grid_patch_path():
    env = os.environ.get("GRID_PATCH")
    if not env:
        return PKGS / "GRID.PATCH"
    path = Path(env)
    if path.exists():
        return path
    return path


GRID_TAIL = tail_of(_grid_patch_path())
RATIOS = [(21, 9), (65, 25), (4, 3), (47, 20)]
# Independent line-position semantics (fractions of the frame
# dimension, both axes); NOT a mirror of the package type table.
TYPE_LINES = [[0.5], [1 / 3, 2 / 3], [0.25, 0.5, 0.75],
              [0.382, 0.618]]


def frame_calc(w, h, idx):
    num, den = RATIOS[idx]
    if w * den > h * num:
        fw, fh = h * num // den, h
    else:
        fw, fh = w, w * den // num
    fw = max(2, fw & ~1)
    fh = max(2, fh & ~1)
    return fw, fh, ((w - fw) // 2) & ~1, ((h - fh) // 2) & ~1


def cfg_bytes(aspect, ratio, crop, grid, gtype, mark=1):
    body = b"Z6GR" + bytes([aspect, ratio, crop, grid, gtype, mark])
    crc = binascii.crc_hqx(body, 0)
    return body + struct.pack(">H", crc)


class Run:
    def __init__(self, cfg=None):
        self.cfg = cfg
        self.main_descs = []
        self.sub_descs = []
        self.grid_sets = []
        self.writes = []
        self.opens = []
        self.choice_descs = []
        self.crop_calls = []
        self.fb = {0: 0xC1900000, 1: 0xC1910000}
        self.fb_sets = []
        self.fb_set_rets = {}
        self.validate_ret = 1
        self.validate_calls = []
        self.stock_rets = []
        self.heap = HEAP
        self.task = {}
        self.mocks = {}
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(0x10020000, EG)
        uc.mem_map(0xC1800000, 0x900000)
        uc.mem_map(0x20140000, 0x10000)
        uc.mem_map(LINK, 0x10000)
        uc.mem_write(LINK, GRID_TAIL)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(HEAP, 0x100000)
        uc.mem_map(SENTINEL, 0x1000)
        uc.hook_add(UC_HOOK_CODE, self.hook)
        self.install_mocks()

    def ret(self, val=0):
        self.uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_PC,
                          self.uc.reg_read(UC_ARM_REG_LR))

    def hook(self, uc, addr, size, _data):
        fn = self.mocks.get(addr)
        if fn is not None:
            fn()

    def install_mocks(self):
        uc = self.uc

        def reg():
            ptr = uc.reg_read(UC_ARM_REG_R0)
            self.main_descs.append(bytes(uc.mem_read(ptr, 32)))
            self.ret(0)

        def reg_sub():
            ptr = uc.reg_read(UC_ARM_REG_R0)
            self.sub_descs.append(bytes(uc.mem_read(ptr, 32)))
            self.ret(0)

        def grid_set():
            self.grid_sets.append((uc.reg_read(UC_ARM_REG_R0),
                                   uc.reg_read(UC_ARM_REG_R1)))
            self.ret(0)

        def fopen():
            path = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 16))
            flags = uc.reg_read(UC_ARM_REG_R1)
            self.opens.append((path.split(b"\0")[0], flags))
            if b"GRID.CFG" in path and flags == 0 and self.cfg is None:
                self.ret(-1)
            else:
                self.ret(3)

        def fread():
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            data = (self.cfg or b"")[:n]
            uc.mem_write(buf, data)
            uc.mem_write(uc.reg_read(UC_ARM_REG_R3),
                         struct.pack("<I", len(data)))
            self.ret(0)

        def fwrite():
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            self.writes.append(bytes(uc.mem_read(buf, n)))
            uc.mem_write(uc.reg_read(UC_ARM_REG_R3),
                         struct.pack("<I", n))
            self.ret(0)

        def float2int():
            bits = uc.reg_read(UC_ARM_REG_R0)
            val = struct.unpack("<f", struct.pack("<I", bits))[0]
            self.ret(int(val))

        def crop_get():
            self.ret(self.fb[uc.reg_read(UC_ARM_REG_R1)])

        def crop_set():
            idx = uc.reg_read(UC_ARM_REG_R1)
            ptr = uc.reg_read(UC_ARM_REG_R3)
            self.fb_sets.append((idx, ptr))
            queue = self.fb_set_rets.get(idx)
            ret = queue.pop(0) if queue else 0
            if ret == 0:
                self.fb[idx] = ptr
            self.ret(ret)

        def crop_validate():
            desc = uc.reg_read(UC_ARM_REG_R0)
            self.validate_calls.append(
                bytes(uc.mem_read(desc, 0x17)))
            self.ret(self.validate_ret)

        def crop_stock():
            desc = uc.reg_read(UC_ARM_REG_R1)
            self.crop_calls.append(
                (uc.reg_read(UC_ARM_REG_R0), desc,
                 bytes(uc.mem_read(desc, 0x17))))
            self.ret(self.stock_rets.pop(0)
                     if self.stock_rets else 0)

        def choice_open():
            ptr = uc.reg_read(UC_ARM_REG_R0)
            self.choice_descs.append(bytes(uc.mem_read(ptr, 32)))
            self.ret(0)

        def malloc():
            size = uc.reg_read(UC_ARM_REG_R0)
            ptr = self.heap
            self.heap += (size + 15) & ~15
            uc.mem_write(ptr, bytes(size))
            self.ret(ptr)

        def event_create():
            uc.mem_write(uc.reg_read(UC_ARM_REG_R0),
                         struct.pack("<I", 0x1111))
            self.ret(0)

        def task_create():
            client = uc.reg_read(UC_ARM_REG_R0)
            self.task["client"] = client
            self.task["entry"] = uc.reg_read(UC_ARM_REG_R1)
            uc.mem_write(client, struct.pack("<I", 0x2222))
            self.ret(0)

        def task_signal():
            self.task["signal"] = (uc.reg_read(UC_ARM_REG_R0),
                                   uc.reg_read(UC_ARM_REG_R1))
            self.ret(0)

        self.mocks = {
            TASK_EVENT_CREATE: event_create,
            TASK_CREATE: task_create,
            TASK_START: lambda: self.ret(0),
            TASK_SIGNAL: task_signal,
            DCACHE_CLEAN: lambda: self.ret(0),
            menu_host.MENU_REGISTER: reg,
            menu_host.MENU_REGISTER_SUB: reg_sub,
            grid_host.GRID_SET: grid_set,
            F_OPEN: fopen, F_READ: fread, F_WRITE: fwrite,
            F_CLOSE: lambda: self.ret(0),
            FLOAT2INT: float2int,
            CROP_GET: crop_get, CROP_SET: crop_set,
            CROP_VALIDATE: crop_validate, CROP_STOCK: crop_stock,
            int(MANIFEST["menu_host"]["choice_open"], 16): choice_open,
            MALLOC: malloc,
        }

    def call(self, addr, r0=0, r1=0, r2=0, r3=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R1, r1 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R2, r2 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R3, r3 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(addr | 1, SENTINEL)
        return uc.reg_read(UC_ARM_REG_R0)

    def init(self):
        assert self.call(LINK) == 1
        magic = struct.unpack_from(
            "<I", bytes(self.uc.mem_read(STATE, 4)))[0]
        assert magic == 0x5A364735, hex(magic)  # 'Z6G5'

    def state_word(self, off):
        return struct.unpack_from(
            "<I", bytes(self.uc.mem_read(STATE + off, 4)))[0]

    def set_state(self, off, val):
        self.uc.mem_write(STATE + off, struct.pack("<I", val))

    def table(self):
        ptr = STATE + 0x160
        return struct.unpack_from(
            "<IIIII", bytes(self.uc.mem_read(ptr, 20)))

    def desc_fields(self):
        raw = bytes(self.uc.mem_read(DESC, 0x20))
        u16 = lambda o: struct.unpack_from("<H", raw, o)[0]  # noqa
        u32 = lambda o: struct.unpack_from("<I", raw, o)[0]  # noqa
        return dict(x0=u16(0), y0=u16(2), w=u32(4), dy=u16(8),
                    ch=u16(0xA), x1=u16(0xC), y1=u16(0xE),
                    h=u32(0x10), dx=u16(0x14), cv=u16(0x16),
                    lw=u16(0x1A))

    def setup_desc(self, x0=10, y0=20, w=1024, h=680, width=1):
        self.uc.mem_write(DESC, bytes(0x20))
        self.uc.mem_write(DESC + 0x1A, struct.pack("<H", width))
        self.uc.mem_write(RECT, struct.pack(
            "<ffff", float(x0), float(y0), float(x0 + w),
            float(y0 + h)))


def desc_info(raw):
    order, flags = struct.unpack_from("<HH", raw, 4)
    label, value, action = struct.unpack_from("<III", raw, 8)
    return order, flags, label, value, action


def read_utf16(run, ptr):
    out = []
    for i in range(32):
        ch = struct.unpack_from(
            "<H", bytes(run.uc.mem_read(ptr + i * 2, 2)))[0]
        if ch == 0:
            break
        out.append(chr(ch))
    return "".join(out)


def read_ascii(run, ptr):
    raw = bytes(run.uc.mem_read(ptr, 16))
    return raw.split(b"\0")[0].decode()


def test_init_default():
    run = Run()
    run.init()
    assert len(run.main_descs) == 1, run.main_descs
    assert len(run.sub_descs) == 6
    mains = [desc_info(d) for d in run.main_descs]
    # scheme B: one parent 画幅与辅助线 (390, group 1)
    assert [(m[0], m[1]) for m in mains] == [(390, 0x103)], mains
    # label = {cn,en} table (flags bit1); check all entries
    def label_table(ptr):
        return [read_utf16(run, struct.unpack(
            "<I", run.uc.mem_read(ptr + 4 * i, 4))[0])
            for i in range(2)]
    assert [label_table(m[2]) for m in mains] == [
        ["画幅与辅助线", "Aspect ratio and grid"]]
    subs = [desc_info(d) for d in run.sub_descs]
    assert [(s[0], s[1]) for s in subs] == [
        (100, 0x102), (200, 0x102), (300, 0x102),
        (350, 0x102), (400, 0x102), (500, 0x102)], subs
    assert [label_table(s[2]) for s in subs] == [
        ["画幅", "Aspect ratio"], ["比例", "Ratio"],
        ["框外遮挡", "Mask outside frame"],
        ["裁切标记", "NEF crop mark"],
        ["辅助线", "Framing grid"], ["线型", "Grid pattern"]]
    # default all OFF, ratio 21:9, type 3x3 -> cfg type bits only
    assert run.state_word(0x14) == 0 and run.state_word(0x20) == 0
    assert run.state_word(0x18) == 0 and run.state_word(0x24) == 1
    assert run.grid_sets[-1][0] == 0x20, run.grid_sets
    assert run.grid_sets[-1][1] == STATE + 0x160
    frame, crop, ctx, suppress, xmp = run.table()
    assert ctx == STATE
    for fn in (frame, crop, suppress, xmp):
        assert LINK <= (fn & ~1) < LINK + len(GRID_TAIL), hex(fn)
    # v5: mark default ON, xmp_fn registered, no task created
    assert run.state_word(0x174) == 1
    assert xmp & 1
    assert run.task == {}, run.task
    print("init default ok")


def test_config_restore_and_bad():
    run = Run(cfg=cfg_bytes(1, 2, 1, 1, 3, mark=0))  # legacy
    run.init()
    assert (run.state_word(0x14), run.state_word(0x18),
            run.state_word(0x1C), run.state_word(0x20),
            run.state_word(0x24)) == (1, 2, 1, 1, 3)
    assert run.state_word(0x28) == 1
    # cfg: aspect1 ratio2<<1 crop1<<3 grid1<<4 type3<<5 = 0x7D
    assert run.grid_sets[-1][0] == 0x7D, hex(run.grid_sets[-1][0])
    bad = bytearray(cfg_bytes(1, 2, 1, 1, 3))
    bad[4] ^= 1
    run2 = Run(cfg=bytes(bad))
    run2.init()
    assert run2.state_word(0x14) == 0 and run2.state_word(0x20) == 0
    assert run2.state_word(0x28) == 0
    assert run.state_word(0x174) == 1     # legacy 0 = mark ON
    run3 = Run(cfg=cfg_bytes(1, 0, 0, 0, 1, mark=2))
    run3.init()
    assert run3.state_word(0x174) == 0    # persisted OFF
    print("config restore/bad ok")


def test_menu_actions():
    run = Run()
    run.init()
    mains = [desc_info(d) for d in run.main_descs]
    subs = [desc_info(d) for d in run.sub_descs]
    # value columns default OFF/OFF
    assert read_ascii(run, run.call(mains[0][3], STATE)) == "OFF"
    cfgw = lambda: [w for w in run.writes if len(w) == 12]  # noqa
    # aspect switch on -> config write + value 21:9
    run.call(subs[0][4], STATE)
    assert run.state_word(0x14) == 1
    assert cfgw()[-1] == cfg_bytes(1, 0, 0, 0, 1), run.writes
    # no card log: no GRID.LOG path anywhere in the tail
    # and the menu writes GRID.CFG only
    assert b"GRID.LOG" not in GRID_TAIL
    assert run.writes[-1] == cfg_bytes(1, 0, 0, 0, 1), run.writes
    assert all(b"GRID.LOG" not in path for path, _f in run.opens), \
        run.opens
    assert all(len(w) == 12 for w in run.writes), run.writes
    assert read_ascii(run, run.call(mains[0][3], STATE)) == "21:9"
    # grid on while frame on -> parent still ratio (priority)
    run.call(subs[4][4], STATE)
    assert read_ascii(run, run.call(mains[0][3], STATE)) == "21:9"
    # mask on -> no + marker (4-char value column)
    run.call(subs[2][4], STATE)
    assert read_ascii(run, run.call(mains[0][3], STATE)) == "21:9"
    # ratio choice: open, preview 4:3 (no write), set 2.35:1
    run.call(subs[1][4], STATE)
    assert len(run.choice_descs) == 1
    _sz, title, count, label, current, setf, preview, _ctx = \
        struct.unpack_from("<IIIIIIII", run.choice_descs[0])
    assert [read_utf16(run, struct.unpack(
        "<I", run.uc.mem_read(title + 4 * i, 4))[0])
        for i in range(2)] == ["比例", "Ratio"]
    assert run.call(count, STATE) == 4
    assert run.call(current, STATE) == 0
    assert read_utf16(run, run.call(label, STATE, 0)) == "*21:9"
    assert read_utf16(run, run.call(label, STATE, 3)) == " 2.35:1"
    writes_before = len(run.writes)
    run.call(preview, STATE, 2)
    assert run.state_word(0x18) == 2
    assert len(run.writes) == writes_before
    run.call(preview, STATE, 0)  # back rollback
    assert run.state_word(0x18) == 0
    run.call(setf, STATE, 3)
    assert run.state_word(0x18) == 3 and run.state_word(0x30) == 3
    assert cfgw()[-1] == cfg_bytes(1, 3, 1, 1, 1)
    # crop mark row: ON -> OFF persists byte9=2, back ON byte9=1
    assert read_ascii(run, run.call(subs[3][3], STATE)) == "ON"
    run.call(subs[3][4], STATE)
    assert run.state_word(0x174) == 0
    assert cfgw()[-1] == cfg_bytes(1, 3, 1, 1, 1, mark=2)
    assert read_ascii(run, run.call(subs[3][3], STATE)) == "OFF"
    run.call(subs[3][4], STATE)
    assert cfgw()[-1] == cfg_bytes(1, 3, 1, 1, 1, mark=1)
    # type choice labels incl phi glyph codepoint
    run.call(subs[5][4], STATE)
    _sz, title, count, label, current, setf, preview, _ctx = \
        struct.unpack_from("<IIIIIIII", run.choice_descs[1])
    assert [read_utf16(run, struct.unpack(
        "<I", run.uc.mem_read(title + 4 * i, 4))[0])
        for i in range(2)] == ["线型", "Grid pattern"]
    labels = [read_utf16(run, run.call(label, STATE, i))
              for i in range(4)]
    assert labels == [" 2×2", "*3×3", " 4×4", " 0.618"], labels
    run.call(setf, STATE, 3)
    assert run.state_word(0x24) == 3
    # frame on wins: 2.35 short; frame off -> pattern .618
    assert read_ascii(run, run.call(mains[0][3], STATE)) == "2.35"
    run.call(subs[0][4], STATE)
    assert read_ascii(run, run.call(mains[0][3], STATE)) == ".618"
    # every right-column short form fits 4 chars
    for idx, want in enumerate(("21:9", "2.6", "4:3", "2.35")):
        run.set_state(0x14, 1); run.set_state(0x18, idx)
        v = read_ascii(run, run.call(mains[0][3], STATE))
        assert v == want and len(v) <= 4, v
        assert read_ascii(run, run.call(subs[1][3], STATE)) == want
    for idx, want in enumerate(("2x2", "3x3", "4x4", ".618")):
        run.set_state(0x14, 0); run.set_state(0x20, 1)
        run.set_state(0x24, idx)
        v = read_ascii(run, run.call(mains[0][3], STATE))
        assert v == want and len(v) <= 4, v
        assert read_ascii(run, run.call(subs[5][3], STATE)) == want
    print("menu actions ok")


def test_frame_descriptor():
    run = Run()
    run.init()
    frame, _crop, ctx, suppress, _xmp = run.table()
    x0, y0, w, h = 10, 20, 1024, 680
    for idx in range(4):
        run.set_state(0x14, 1)
        run.set_state(0x18, idx)
        run.set_state(0x20, 1)  # aspect priority over grid
        run.set_state(0x24, 0)
        run.setup_desc(x0, y0, w, h, width=1)
        run.call(frame, ctx, 1, DESC)
        fw, fh, xoff, yoff = frame_calc(w, h, idx)
        f = run.desc_fields()
        assert f == dict(x0=x0 + xoff, y0=y0 + yoff, w=fw,
                         dy=fh - 2, ch=2, x1=x0 + xoff,
                         y1=y0 + yoff, h=fh, dx=fw - 2, cv=2,
                         lw=2), \
            (idx, f, (fw, fh, xoff, yoff))
    # Hard-coded descriptor fixtures from TYPE_LINES semantics:
    # (ch/cv, first horiz y, dy, first vert x, dx)
    grid_fixtures = [
        (1024, 680, [(1, 360, 340, 522, 512),
                     (2, 246, 226, 350, 340),
                     (3, 190, 170, 266, 256),
                     (2, 278, 160, 400, 240)]),
        (1280, 720, [(1, 380, 360, 650, 640),
                     (2, 260, 240, 436, 426),
                     (3, 200, 180, 330, 320),
                     (2, 294, 170, 498, 302)]),
    ]
    for gw, gh, rows in grid_fixtures:
        for idx, (count, fy, dy, fx, dx) in enumerate(rows):
            run.set_state(0x14, 0)
            run.set_state(0x20, 1)
            run.set_state(0x24, idx)
            run.setup_desc(x0, y0, gw, gh, width=1)
            run.call(frame, ctx, 2, DESC)
            f = run.desc_fields()
            exp = dict(x0=x0, y0=fy, w=gw, dy=dy, ch=count,
                       x1=fx, y1=y0, h=gh, dx=dx, cv=count, lw=2)
            assert f == exp, (gw, gh, idx, f, exp)
            # rendered line positions match the fractions
            lines = TYPE_LINES[idx]
            assert f["ch"] == len(lines) and f["cv"] == len(lines)
            for i, frac in enumerate(lines):
                py = f["y0"] + i * f["dy"]
                px = f["x1"] + i * f["dx"]
                assert abs((py - y0) / gh - frac) <= 4 / gh, \
                    (idx, i, py, frac)
                assert abs((px - x0) / gw - frac) <= 4 / gw, \
                    (idx, i, px, frac)
    # lw writeback: desc+0x1a normalised (even, clamp 2..16)
    # in both frame and guide paths; steps use the same lw
    fw, fh, _xo, _yo = frame_calc(w, h, 0)
    for width, exp_lw in ((0, 2), (1, 2), (2, 2), (3, 4),
                          (15, 16), (16, 16), (20, 16)):
        run.set_state(0x14, 1)
        run.set_state(0x18, 0)
        run.setup_desc(x0, y0, w, h, width=width)
        run.call(frame, ctx, 1, DESC)
        f = run.desc_fields()
        assert f["lw"] == exp_lw, (width, f)
        assert f["dy"] == fh - exp_lw and f["dx"] == fw - exp_lw, \
            (width, f)
        run.set_state(0x14, 0)
        run.set_state(0x20, 1)
        run.set_state(0x24, 1)
        run.setup_desc(x0, y0, w, h, width=width)
        run.call(frame, ctx, 2, DESC)
        assert run.desc_fields()["lw"] == exp_lw, width
    # off: descriptor untouched; bad mode/desc untouched
    run.set_state(0x14, 0)
    run.set_state(0x20, 0)
    run.setup_desc()
    run.uc.mem_write(DESC, b"\xAA" * 0x20)
    run.call(frame, ctx, 1, DESC)
    assert bytes(run.uc.mem_read(DESC, 0x20)) == b"\xAA" * 0x20
    run.set_state(0x14, 1)
    run.call(frame, ctx, 3, DESC)
    assert bytes(run.uc.mem_read(DESC, 0x20)) == b"\xAA" * 0x20
    run.call(frame, ctx, 1, DESC + 0x40)
    assert bytes(run.uc.mem_read(DESC, 0x20)) == b"\xAA" * 0x20
    # suppress: active -> 0, inactive -> template counts
    tmpl = HEAP + 0x8000
    run.uc.mem_write(tmpl, bytes(0x20))
    run.uc.mem_write(tmpl + 0xA, struct.pack("<H", 3))
    run.uc.mem_write(tmpl + 0x16, struct.pack("<H", 5))
    assert run.call(suppress, ctx, 0, tmpl) == 0
    assert run.call(suppress, ctx, 1, tmpl) == 0
    run.set_state(0x14, 0)
    run.set_state(0x20, 1)
    assert run.call(suppress, ctx, 0, tmpl) == 0  # grid still on
    run.set_state(0x20, 0)
    assert run.call(suppress, ctx, 0, tmpl) == 3
    assert run.call(suppress, ctx, 1, tmpl) == 5
    print("frame descriptor ok")


def test_crop():
    run = Run()
    run.init()
    _frame, crop, ctx, _sup, _xmp = run.table()
    obj = HEAP + 0x9000
    desc = HEAP + 0x9100
    fb0, fb1 = 0xC1900000, 0xC1910000

    def setup(aspect=1, crop_on=1, ratio=0, byte_patch=None,
              obj_ok=True, obj4=0x4000, state_bit0=1, bits=0,
              w=1024, h=680, stride0=1024, stride1=1536,
              ox=40, oy=24, bound_x=4096, bound_y=4096,
              fb=(fb0, fb1)):
        run.set_state(0x14, aspect)
        run.set_state(0x1C, crop_on)
        run.set_state(0x18, ratio)
        run.uc.mem_write(obj, bytes(0x20))
        run.uc.mem_write(obj + 4, struct.pack("<I", obj4))
        run.uc.mem_write(0xC180A57C,
                         struct.pack("<I", obj if obj_ok else obj + 4))
        run.uc.mem_write(0x20145620,
                         struct.pack("<I", state_bit0))
        run.uc.mem_write(0x20144260, struct.pack("<I", bits))
        run.uc.mem_write(0x2014532C, struct.pack("<I", bound_x))
        run.uc.mem_write(0x20145328, struct.pack("<I", bound_y))
        raw = bytearray(b"\xA5" * 0x1C)
        raw[0:7] = bytes([4, 0, 0, 3, 0, 0, 0])
        struct.pack_into("<HHHHHH", raw, 8, w, h, stride0,
                         stride1, ox, oy)
        raw[0x14] = raw[0x15] = raw[0x16] = 0
        for off, val in (byte_patch or {}).items():
            raw[off] = val
        run.uc.mem_write(desc, bytes(raw))
        run.fb = {0: fb[0], 1: fb[1]}
        run.fb_sets = []
        run.fb_set_rets = {}
        run.crop_calls = []
        run.validate_calls = []
        run.validate_ret = 1
        run.stock_rets = []
        return bytes(raw)

    def expected_copy(orig, fw, fh, xoff, yoff, ox=40, oy=24):
        exp = bytearray(orig[:0x17])
        struct.pack_into("<HH", exp, 8, fw, fh)
        struct.pack_into("<HH", exp, 0x10, ox + xoff, oy + yoff)
        return bytes(exp)

    def desc_wh_origin(raw):
        return struct.unpack_from("<HH", raw, 8) + \
            struct.unpack_from("<HH", raw, 0x10)

    # --- success: all ratios, sentinel origin (40,24) ---
    for ratio in range(4):
        orig = setup(ratio=ratio)
        run.stock_rets = [0]
        assert run.call(crop, ctx, obj, desc) == 0, ratio
        fw, fh, xoff, yoff = frame_calc(1024, 680, ratio)
        exp = expected_copy(orig, fw, fh, xoff, yoff)
        assert len(run.crop_calls) == 1, run.crop_calls
        sobj, sptr, sdesc = run.crop_calls[0]
        assert sobj == obj and sptr != desc, (ratio, hex(sptr))
        assert sdesc == exp, (ratio, sdesc.hex(), exp.hex())
        assert desc_wh_origin(sdesc) == (fw, fh, 40 + xoff,
                                         24 + yoff), ratio
        # strides unchanged in the copy
        assert struct.unpack_from("<HH", sdesc, 0xC) == \
            (1024, 1536), ratio
        # validator saw the copy, original desc untouched
        assert run.validate_calls == [exp], ratio
        assert bytes(run.uc.mem_read(desc, 0x1C)) == orig, ratio
        assert run.fb_sets == [
            (0, fb0 + yoff * 1024 + xoff),
            (1, fb1 + (yoff // 2) * 1536 + xoff)], \
            (ratio, run.fb_sets)
        # sentinel-pixel rasterisation of the mock display
        # programme: window dest (relative to original origin)
        # must sample the identical source pixel.
        src_dx = (run.fb_sets[0][1] - fb0) % 1024
        src_dy = (run.fb_sets[0][1] - fb0) // 1024
        assert (src_dx, src_dy) == (xoff, yoff), ratio
        for dy in (0, 1, fh // 2, fh - 2, fh - 1):
            for dx in (0, 1, fw // 2, fw - 2, fw - 1):
                dest = (xoff + dx, yoff + dy)
                src = (src_dx + dx, src_dy + dy)
                assert src == dest, (ratio, dest, src)

    # state-word gate is bit0, not sign: 1 and 0xffffffff pass
    # (clean release: no crop counters to check, success is the
    # adjusted copy reaching stock, asserted in the loop above)
    for sentinel in (1, 0xFFFFFFFF):
        setup(state_bit0=sentinel)
        run.stock_rets = [0]
        assert run.call(crop, ctx, obj, desc) == 0, hex(sentinel)
        assert len(run.crop_calls) == 1
        assert run.crop_calls[0][1] != desc, hex(sentinel)

    # --- gate matrix: break each gate singly ---
    gates = [
        ("aspect off", dict(aspect=0)),
        ("crop off", dict(crop_on=0)),
        ("desc byte0", dict(byte_patch={0: 0})),
        ("desc byte1", dict(byte_patch={1: 1})),
        ("desc byte2", dict(byte_patch={2: 1})),
        ("desc byte3", dict(byte_patch={3: 2})),
        ("desc byte4", dict(byte_patch={4: 1})),
        ("desc byte5", dict(byte_patch={5: 1})),
        ("desc byte6", dict(byte_patch={6: 1})),
        ("desc byte14", dict(byte_patch={0x14: 1})),
        ("desc byte15", dict(byte_patch={0x15: 1})),
        ("desc byte16", dict(byte_patch={0x16: 1})),
        ("obj identity", dict(obj_ok=False)),
        ("obj+4", dict(obj4=0x2000)),
        ("state bit0 clear", dict(state_bit0=0)),
        ("state bit0 clear sign set",
         dict(state_bit0=0x80000000)),
        ("state bit0 clear fe", dict(state_bit0=0xFFFFFFFE)),
        ("bits 0x100", dict(bits=0x100)),
        ("bits 0x200", dict(bits=0x200)),
        ("bits 0x10000", dict(bits=0x10000)),
        ("bits 0x20000", dict(bits=0x20000)),
        ("w too small", dict(w=0x80)),
        ("w too big", dict(w=0x1002, stride0=0x1002,
                            stride1=0x1002)),
        ("h too small", dict(h=0x10)),
        ("h too big", dict(h=0x872)),
        ("w odd", dict(w=1023)),
        ("h odd", dict(h=679)),
        ("origin_x odd", dict(ox=41)),
        ("origin_y odd", dict(oy=25)),
        ("stride0 < w", dict(stride0=1022)),
        ("stride0 > 0x4000", dict(stride0=0x4002)),
        ("stride1 < w", dict(stride1=1022)),
        ("stride1 > 0x4000", dict(stride1=0x4002)),
        ("bound_x", dict(bound_x=40 + 1024 - 2)),
        ("bound_y", dict(bound_y=24 + 680 - 2)),
    ]
    for name, kw in gates:
        orig = setup(**kw)
        run.stock_rets = [7]
        assert run.call(crop, ctx, obj, desc) == 7, name
        assert run.crop_calls == [(obj, desc, orig[:0x17])], \
            (name, run.crop_calls)
        assert run.fb_sets == [], (name, run.fb_sets)
        assert run.validate_calls == [], name
        assert bytes(run.uc.mem_read(desc, 0x1C)) == orig, name

    # --- no-change frame -> stock original ---
    orig = setup(ratio=2, w=1024, h=768)  # exact 4:3
    run.stock_rets = [7]
    assert run.call(crop, ctx, obj, desc) == 7
    assert run.crop_calls == [(obj, desc, orig[:0x17])]
    assert run.fb_sets == [] and run.validate_calls == []

    # --- failure recovery ---
    fw, fh, xoff, yoff = frame_calc(1024, 680, 0)
    off0 = fb0 + yoff * 1024 + xoff
    off1 = fb1 + (yoff // 2) * 1536 + xoff
    # validator fail -> stock original, zero fb sets
    orig = setup()
    run.validate_ret = 0
    run.stock_rets = [7]
    assert run.call(crop, ctx, obj, desc) == 7
    assert run.validate_calls == [
        expected_copy(orig, fw, fh, xoff, yoff)]
    assert run.crop_calls == [(obj, desc, orig[:0x17])]
    assert run.fb_sets == []
    # getter zero (either plane) -> stock original, zero fb sets
    for fb in ((0, fb1), (fb0, 0)):
        orig = setup(fb=fb)
        run.stock_rets = [7]
        assert run.call(crop, ctx, obj, desc) == 7, fb
        assert run.crop_calls == [(obj, desc, orig[:0x17])], fb
        assert run.fb_sets == [], fb
    # setter plane0 fail -> restore both, stock original
    orig = setup()
    run.fb_set_rets = {0: [1]}
    run.stock_rets = [7]
    assert run.call(crop, ctx, obj, desc) == 7
    assert run.fb_sets == [(0, off0), (0, fb0), (1, fb1)], \
        run.fb_sets
    assert run.fb == {0: fb0, 1: fb1}
    assert run.crop_calls == [(obj, desc, orig[:0x17])]
    # setter plane1 fail -> restore both, stock original
    orig = setup()
    run.fb_set_rets = {1: [1]}
    run.stock_rets = [7]
    assert run.call(crop, ctx, obj, desc) == 7
    assert run.fb_sets == [(0, off0), (1, off1), (0, fb0),
                           (1, fb1)], run.fb_sets
    assert run.fb == {0: fb0, 1: fb1}
    assert run.crop_calls == [(obj, desc, orig[:0x17])]
    # stock(copy) nonzero -> restore fb, stock original, its rc
    orig = setup()
    run.stock_rets = [9, 7]
    assert run.call(crop, ctx, obj, desc) == 7
    assert run.fb_sets == [(0, off0), (1, off1), (0, fb0),
                           (1, fb1)], run.fb_sets
    assert run.fb == {0: fb0, 1: fb1}
    assert [c[2] for c in run.crop_calls] == [
        expected_copy(orig, fw, fh, xoff, yoff), orig[:0x17]]
    assert run.crop_calls[1][1] == desc

    # --- mask tiling across sizes x ratios ---
    def overlaps(a, b):
        return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                    or a[1] + a[3] <= b[1]
                    or b[1] + b[3] <= a[1])

    for (w, h) in ((1024, 680), (1280, 720), (1280, 960)):
        for ratio in range(4):
            orig = setup(ratio=ratio, w=w, h=h, stride0=w,
                         stride1=w + 512)
            run.stock_rets = [0]
            assert run.call(crop, ctx, obj, desc) == 0, \
                (w, h, ratio)
            fw, fh, xoff, yoff = frame_calc(w, h, ratio)
            assert len(run.crop_calls) == 1
            sdesc = run.crop_calls[0][2]
            sw, sh, sox, soy = desc_wh_origin(sdesc)
            assert (sw, sh) == (fw, fh), (w, h, ratio)
            assert (sox - 40, soy - 24) == (xoff, yoff), \
                (w, h, ratio, sox, soy, xoff, yoff)
            frame = (xoff, yoff, fw, fh)
            masks = [(0, 0, w, yoff),
                     (0, yoff + fh, w, h - yoff - fh),
                     (0, yoff, xoff, fh),
                     (xoff + fw, yoff, w - xoff - fw, fh)]
            rects = [frame] + [m for m in masks
                               if m[2] > 0 and m[3] > 0]
            assert sum(r[2] * r[3] for r in rects) == w * h, \
                (w, h, ratio, rects)
            for i in range(len(rects)):
                assert rects[i][0] % 2 == 0
                assert rects[i][1] % 2 == 0
                for j in range(i + 1, len(rects)):
                    assert not overlaps(rects[i], rects[j]), \
                        (w, h, ratio, rects[i], rects[j])
            assert abs(masks[0][3] - masks[1][3]) <= 2, \
                (w, h, ratio, masks)
            assert abs(masks[2][2] - masks[3][2]) <= 2, \
                (w, h, ratio, masks)
    print("crop ok")


def test_firmware_dispatch():
    run = Run()
    run.init()
    del run.mocks[grid_host.GRID_SET]  # real firmware grid_set
    state = 0xC1A00000  # camera RAM: tl_block checks 0xc nibble
    meta = state + menu_host.OWN_META_OFF
    run.uc.mem_write(state, bytes(menu_host.HOST_STATE_SIZE))
    run.uc.mem_write(state, struct.pack("<I", menu_host.STATE_MAGIC))
    run.uc.mem_write(0xC18335A4 + 0x28, struct.pack("<I", meta))
    table = STATE + 0x160
    assert run.call(grid_host.GRID_SET, 0x55, table) == 0
    cfg = struct.unpack_from("<I", bytes(run.uc.mem_read(
        state + menu_host.GRID_CFG_OFF, 4)))[0]
    tbl = struct.unpack_from("<I", bytes(run.uc.mem_read(
        state + menu_host.GRID_TABLE_OFF, 4)))[0]
    assert (cfg, tbl) == (0x55, table), (cfg, tbl)
    # frame stub -> package handler -> stock copy sentinel hook
    run.set_state(0x14, 1)
    run.set_state(0x18, 0)
    run.setup_desc()
    run.mocks[grid_host.STOCK_FRAME_COPY] = \
        lambda: run.ret(0xF00D)
    assert run.call(grid_host.FRAME_STUB, 1, DESC) == 0xF00D
    fw, fh, xoff, yoff = frame_calc(1024, 680, 0)
    assert run.desc_fields()["w"] == fw
    # suppress wrapper -> handler 0 -> cdfc(1), sb set
    tmpl = HEAP + 0x8000
    run.uc.mem_write(tmpl + 0xA, struct.pack("<H", 3))
    seen = {}

    def cdfc():
        seen["n"] = run.uc.reg_read(UC_ARM_REG_R0)
        run.ret(0x3F800000)
    run.mocks[CDFC] = cdfc
    run.uc.reg_write(UC_ARM_REG_R7, tmpl)
    run.call(grid_host.SUPPRESS, 0, 0)
    assert seen["n"] == 1 and run.uc.reg_read(UC_ARM_REG_R9) == 0
    # no table -> stock count 3 -> cdfc(4), sb=3
    assert run.call(grid_host.GRID_SET, 0, 0) == 0
    run.uc.reg_write(UC_ARM_REG_R7, tmpl)
    run.call(grid_host.SUPPRESS, 0, 0)
    assert seen["n"] == 4 and run.uc.reg_read(UC_ARM_REG_R9) == 3
    # pre-finalize block only (+0x24, INIT timing): grid_set
    # registers through tl_block, dispatch stays published-only
    run.uc.mem_write(0xC18335A4 + 0x28, struct.pack("<I", 0))
    run.uc.mem_write(0xC18335A4 + 0x24, struct.pack("<I", state))
    assert run.call(grid_host.GRID_SET, 0x55, table) == 0
    tbl = struct.unpack_from("<I", bytes(run.uc.mem_read(
        state + menu_host.GRID_TABLE_OFF, 4)))[0]
    assert tbl == table
    assert run.call(grid_host.FRAME_STUB, 1, DESC) == 0xF00D
    # no menu state at all -> grid_set ERR_STATE, frame stock
    run.uc.mem_write(0xC18335A4 + 0x24, struct.pack("<I", 0))
    assert run.call(grid_host.GRID_SET, 1, table) == 3
    assert run.call(grid_host.FRAME_STUB, 1, DESC) == 0xF00D
    print("firmware dispatch ok")


def test_multi_subpage():
    run = Run()
    del run.mocks[menu_host.MENU_REGISTER]
    del run.mocks[menu_host.MENU_REGISTER_SUB]
    run.uc.mem_write(0xC18335A4, bytes(0x2C))  # page0 record zero

    def mkdesc(order, flags, label_ptr):
        ptr = run.heap
        run.heap += 64
        run.uc.mem_write(ptr, struct.pack(
            "<IHHIIIIII", (1 << 16) | 32, order, flags, label_ptr,
            0, 0, 0, 0, 0))
        return ptr

    label = HEAP + 0xB000
    run.uc.mem_write(label, "x\0".encode("utf-16-le"))
    rows = [(300, 1), (400, 0x101), (500, 0x201), (600, 0x301)]
    for order, flags in rows:
        assert run.call(menu_host.MENU_REGISTER,
                        mkdesc(order, flags, label)) == 0
    subs = [(0, 100), (0, 200), (0, 300),
            (1, 100), (1, 200), (1, 300),
            (2, 100), (2, 200),
            (3, 100), (3, 200), (3, 300)]
    for group, order in subs:
        assert run.call(menu_host.MENU_REGISTER_SUB,
                        mkdesc(order, group << 8, label)) == 0, \
            (group, order)
    # 8 groups since 2026-12-18 (AF = 4); only group > 7 is bad.
    # Regression: movs r12,#5 between cmp/bhi used to clobber Z
    # and reject exactly the top group (2026-12-16, then group 3).
    assert run.call(menu_host.MENU_REGISTER_SUB,
                    mkdesc(100, 8 << 8, label)) == 2  # bad group
    state = struct.unpack_from("<I", bytes(run.uc.mem_read(
        0xC18335A4 + 0x24, 4)))[0]
    assert state != 0

    def sword(off):
        return struct.unpack_from("<I", bytes(
            run.uc.mem_read(state + off, 4)))[0]

    assert sword(4) == 4                      # main rows
    assert sword(32) == 11                    # total sub rows
    assert [sword(menu_host.GROUP_CNT_OFF + i * 4)
            for i in range(4)] == [3, 3, 2, 3]
    # sub_group_load per entry idx (sorted main 300/400/500/600;
    # entry 3 = group-3 subpage, count 3, flags 3<<8)
    for entry, count in ((0, 3), (1, 3), (2, 2), (3, 3), (0, 3)):
        run.uc.reg_write(UC_ARM_REG_R4, state)  # r4 = menu state
        run.uc.reg_write(UC_ARM_REG_R5, entry)
        run.call(menu_host.SUB_GROUP_LOAD)
        assert sword(32) == count, (entry, sword(32))
        meta_count = struct.unpack_from("<I", bytes(run.uc.mem_read(
            state + menu_host.SUB_META_OFF + 20, 4)))[0]
        assert meta_count == count | (count << 16)
        first = struct.unpack_from("<HH", bytes(run.uc.mem_read(
            state + menu_host.SUB_DESC_OFF + 4, 4)))
        assert first == (100, entry << 8), (entry, first)
    print("multi subpage ok")


if __name__ == "__main__":
    test_init_default()
    test_config_restore_and_bad()
    test_menu_actions()
    test_frame_descriptor()
    test_crop()
    test_firmware_dispatch()
    test_multi_subpage()
    print("ALL GRID UNICORN TESTS PASS")
