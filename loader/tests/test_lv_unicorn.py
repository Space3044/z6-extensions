#!/usr/bin/env python3
"""Live-view grey-frame host (lv_host.py) under Unicorn.

Assembles the host chunk at its real G-cave address, mocks
only the menu-block derivation and the stock associate
function, and drives acquire/hook/claim/release with
synthetic recognition jobs at the real slot/descriptor/
owner addresses.  A write hook asserts the host writes
nothing but its state, the consumer buffers, the seven RAM
slots, the caller out structs and the stack.

This proves logic, validation, copying and arbitration
only.  Unicorn does not model the ISP, the recognition
task, caches or timing, and it cannot prove the G cave
executes on the camera; the hook addresses and frame
shape come from the 2026-12-18 real-hardware probe.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import lv_host as lv  # noqa: E402
import menu_host  # noqa: E402
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB  # noqa: E402
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB,  # noqa: E402
                     UC_HOOK_CODE, UC_HOOK_MEM_WRITE)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa: E402
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_SP)

BLOCK = 0xC3000000
BUF0, BUF1 = 0xC3100000, 0xC3120000
CFG, OUT, STACK, RET = 0xC3200000, 0xC3201000, 0xC3300000, 0xC3F00000
JOB, FRAME, FDESC, IMG = 0xC3400000, 0xC3410000, 0xC3411000, 0xC3420000
TOKEN = 0x41460001
CHECKS = 0


def eq(a, b, what):
    global CHECKS
    CHECKS += 1
    assert a == b, f"{what}: {a!r} != {b!r}"


class Sim:
    def __init__(self, block=True, slots_ok=True):
        self.block = BLOCK if block else 0
        self.stock_calls = 0
        self.stock_ret = 7
        self.bad_writes = []
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0x10000000, 0x02000000)
        uc.mem_map(0xC1000000, 0x02000000)
        uc.mem_map(0xC3000000, 0x01000000)
        code = lv.assemble(Ks(KS_ARCH_ARM, KS_MODE_THUMB))
        lv.check_branches(code)
        uc.mem_write(lv.BASE, code)
        for i, (sl, de) in enumerate(zip(lv.SLOTS, lv.DESCS)):
            self.w32(sl, lv.STOCK_FN if (slots_ok or i != 5) else 0xDEAD)
            self.w32(de + 4, 0x200 + i)
        self.w32(lv.STOCK_CODE, lv.PROLOGUE)
        uc.hook_add(UC_HOOK_CODE, self._code)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._write)

    def _code(self, uc, addr, size, data):
        if addr == menu_host.F_GETSTATE:
            uc.reg_write(UC_ARM_REG_R0, self.block)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif addr == lv.STOCK_CODE:
            self.stock_calls += 1
            uc.reg_write(UC_ARM_REG_R0, self.stock_ret)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _write(self, uc, access, addr, size, value, data):
        ok = (BLOCK + lv.STATE_OFF <= addr
              < BLOCK + lv.STATE_OFF + lv.STATE_SIZE
              or BUF0 <= addr < BUF0 + 0x20000
              or BUF1 <= addr < BUF1 + 0x20000
              or OUT <= addr < OUT + 0x100
              or STACK - 0x1000 <= addr < STACK
              or addr in lv.SLOTS)
        if not ok:
            self.bad_writes.append((hex(addr), size, hex(value)))

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def call(self, addr, r0=0, r1=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.reg_write(UC_ARM_REG_R0, r0)
        uc.reg_write(UC_ARM_REG_R1, r1)
        uc.emu_start(addr | 1, RET, count=2000000)
        return uc.reg_read(UC_ARM_REG_R0)

    def acquire(self, step=2, div=2, cap=0x20000, token=TOKEN,
                buf0=BUF0, buf1=BUF1):
        self.uc.mem_write(CFG, struct.pack(
            "<8I", lv.CFG_BYTES | 1 << 16, token, buf0, buf1,
            cap, step, div, 0))
        return self.call(lv.ACQUIRE, CFG)

    def job(self, seq, idx=0, w=384, h=256, stride=384, flags=0x21,
            orient=0, mode=0, cand=0, owner=FRAME, err=0):
        uc = self.uc
        uc.mem_write(JOB, bytes(0x400))
        uc.mem_write(FRAME, bytes(0x200))
        img = bytes((x + 3 * y + 17 * seq) & 0xFF
                    for y in range(h) for x in range(stride))
        uc.mem_write(IMG, img)
        self.w32(JOB, seq)
        self.w32(JOB + 4, err)
        self.w32(JOB + 0x0C, lv.DESCS[idx])
        self.w32(JOB + 0x1C, flags)
        self.w32(JOB + 0x90, seq * 33369)
        uc.mem_write(JOB + 0xAC, struct.pack("<H", stride))
        uc.mem_write(JOB + 0xBA, struct.pack("<HH", w, h))
        self.w32(JOB + 0xDC, IMG)
        self.w32(JOB + 0x180, FRAME)
        self.w32(JOB + 0x1B4, orient)
        self.w32(JOB + 0x1BC, mode)
        self.w32(JOB + 0x1C0, cand)
        self.w32(FRAME + 8, seq)
        self.w32(FRAME + 0x74, FDESC)
        self.w32(FRAME + 0x138, 4)
        self.w32(FDESC + 0x44, IMG)
        self.w32(lv.OWNER, owner)
        return self.call(lv.HOOK, JOB)

    def frame(self, token=TOKEN):
        self.uc.mem_write(OUT, bytes(0x100))
        rc = self.call(lv.FRAME, token, OUT)
        meta = struct.unpack("<13I", self.uc.mem_read(OUT, 52))
        return rc, meta

    def stats(self):
        eq(self.call(lv.STATS, TOKEN, OUT), 0, "stats rc")
        return struct.unpack("<8I", self.uc.mem_read(OUT, 32))


def pixels(sim, buf, seq, w, h, step):
    want = bytes((x * step + 3 * y * step + 17 * seq) & 0xFF
                 for y in range((h + step - 1) // step)
                 for x in range((w + step - 1) // step))
    eq(bytes(sim.uc.mem_read(buf, len(want))), want,
       f"pixels seq={seq} step={step} {w}x{h}")


def main():
    eq(Sim(block=False).acquire(), 3, "no menu block")
    s = Sim(slots_ok=False)
    eq(s.acquire(), 3, "slot not stock")
    eq([s.r32(a) for a in lv.SLOTS],
       [lv.STOCK_FN] * 5 + [0xDEAD, lv.STOCK_FN], "slots untouched")

    s = Sim()
    eq(s.call(lv.VERSION), 1, "version")
    for kw, what in (({"step": 3}, "step 3"), ({"div": 0}, "div 0"),
                     ({"div": 31}, "div 31"), ({"cap": 512}, "cap"),
                     ({"buf1": BUF0}, "same buffer"),
                     ({"token": 0}, "token 0")):
        eq(s.acquire(**kw), 2, f"bad cfg {what}")
    eq(s.acquire(step=2, div=2), 0, "acquire")
    eq([s.r32(a) for a in lv.SLOTS], [lv.HOOK | 1] * 7, "slots hooked")
    eq(s.acquire(token=TOKEN + 1), 1, "second consumer busy")
    eq(s.frame()[0], 1, "no frame yet")

    # divider 2: jobs 1,3,5 copy; stock return passes through
    eq(s.job(1), 7, "stock return passthrough")
    rc, m = s.frame()
    eq(rc, 0, "claim 1")
    eq(m[0], lv.OUT_BYTES | 1 << 16, "out size_version")
    eq(m[1:4], (1, 33369, 0x200), "seq/ts/id")
    eq(m[4], 384 | 256 << 16, "source dims")
    eq(m[5], 192 | 128 << 16, "out dims")
    eq(m[6] & 0xFF, 2, "step")
    eq(m[6] >> 16, 384, "stride")
    eq(m[10], 1, "generation 1")
    eq(m[12], BUF0, "buffer 0")
    pixels(s, BUF0, 1, 384, 256, 2)
    eq(s.frame()[0], 1, "held: no second claim")
    s.job(2)
    s.job(3)
    s.job(4)
    s.job(5, orient=3, cand=2)
    pixels(s, BUF0, 1, 384, 256, 2)          # held, never overwritten
    pixels(s, BUF1, 5, 384, 256, 2)          # latest wins
    eq(s.call(lv.FRAME_DONE, TOKEN), 0, "done")
    rc, m = s.frame()
    eq((rc, m[1], m[8], m[11], m[12]), (0, 5, 3, 2, BUF1),
       "latest seq/orient/candidates/buffer")
    eq(s.call(lv.FRAME_DONE, TOKEN), 0, "done 2")
    eq(s.frame()[0], 1, "nothing new")

    # invalid frames: counted, never published, stock still runs
    n = s.stock_calls
    s.job(6, owner=0xC3500000)
    s.job(7, err=1)
    s.job(8, flags=0x01)                     # bit5 clear
    eq(s.stock_calls, n + 3, "stock runs for invalid jobs")
    eq(s.frame()[0], 1, "invalid not published")

    # video dims bump the generation; ids 0x201..0x206 pass
    s.job(9, h=216, mode=2)                  # phase: skip
    s.job(10, h=216, mode=2)
    rc, m = s.frame()
    eq((rc, m[1], m[4], m[5], m[9], m[10]),
       (0, 10, 384 | 216 << 16, 192 | 108 << 16, 2, 2),
       "video dims/mode/generation")
    s.call(lv.FRAME_DONE, TOKEN)
    seq = 10
    for idx, flags in ((1, 0x3B), (2, 0x34), (3, 0x7B),
                       (4, 0x20), (5, 0x30), (6, 0x79)):
        seq += 1
        s.job(seq, idx=idx, flags=flags)     # skip (divider)
        seq += 1
        s.job(seq, idx=idx, flags=flags)
        rc, m = s.frame()
        eq((rc, m[3]), (0, 0x200 + idx), f"id {0x200 + idx:#x}")
        s.call(lv.FRAME_DONE, TOKEN)

    st = s.stats()
    eq(st[0], lv.STATS_BYTES | 1 << 16, "stats size_version")
    eq(st[4], 3, "invalid count")
    eq(st[7], 1, "active")
    # contended lock: hook drops, claim reports busy, stock runs
    s.w32(BLOCK + lv.STATE_OFF + lv.S_BUSY, 1)
    n = s.stock_calls
    s.job(99)
    eq(s.stock_calls, n + 1, "stock runs when busy")
    eq(s.frame()[0], 1, "claim busy under lock")
    s.w32(BLOCK + lv.STATE_OFF + lv.S_BUSY, 0)
    eq(s.stats()[3], 1, "busy drop counted")

    eq(s.call(lv.RELEASE, TOKEN + 1), 1, "release not owner")
    eq(s.call(lv.RELEASE, TOKEN), 0, "release")
    eq([s.r32(a) for a in lv.SLOTS], [lv.STOCK_FN] * 7, "slots stock")
    n = s.stock_calls
    s.job(100)                               # in-flight entry
    eq(s.stock_calls, n + 1, "inactive hook is stock only")
    eq(s.bad_writes, [], "write audit")

    # step 1 word copy, step 4 sampling, capacity refusal
    s = Sim()
    eq(s.acquire(step=1, div=1), 0, "acquire step1")
    s.job(1)
    rc, m = s.frame()
    eq((rc, m[5]), (0, 384 | 256 << 16), "step1 dims")
    pixels(s, BUF0, 1, 384, 256, 1)
    eq(s.call(lv.RELEASE, TOKEN), 0, "release step1")
    eq(s.acquire(step=4, div=1), 0, "acquire step4")
    s.job(2, stride=400)
    rc, m = s.frame()
    eq((rc, m[5]), (0, 96 | 64 << 16), "step4 dims")
    pixels(s, BUF0, 2, 384, 256, 4)
    eq(s.call(lv.RELEASE, TOKEN), 0, "release step4")
    eq(s.acquire(step=1, div=1, cap=1024), 0, "acquire small cap")
    s.job(3)
    eq(s.frame()[0], 1, "over-capacity frame not published")
    eq(s.stats()[5], 1, "capacity drop counted")
    eq(s.bad_writes, [], "write audit 2")
    print(f"lv host ok ({CHECKS} checks, Unicorn logic only)")


if __name__ == "__main__":
    main()
