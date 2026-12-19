#!/usr/bin/env python3
"""Access-lamp host (lamp_host.py) under Unicorn.

Assembles the real hook, stub and host body at their real
addresses, replaces only the stock resume point with a return
(so the replayed registers can be read back), and drives every
state: no block, bad magic, on, off, garbage flag, the
firmware-update return address, and the setter before and after
menu finalize.  A write hook asserts nothing is written but the
one state word and the stack.

Logic only: Unicorn cannot prove the lamp, the LightComponent
queue, or that cancelling a never-queued request is harmless on
the camera; those corners remain not itemised on camera.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import lamp_host as lamp  # noqa: E402
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB  # noqa: E402
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB,  # noqa: E402
                     UC_HOOK_MEM_WRITE)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,  # noqa
                               UC_ARM_REG_SP)

BLOCK = 0xC3000000
STACK, RET, REQ = 0xC3300000, 0xC3F00000, 0xC3200000
CHECKS = 0


def eq(a, b, what):
    global CHECKS
    CHECKS += 1
    assert a == b, f"{what}: {a!r} != {b!r}"


class Sim:
    def __init__(self):
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0x10000000, 0x02000000)
        uc.mem_map(0xC1000000, 0x02000000)
        uc.mem_map(0xC3000000, 0x01000000)
        ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
        uc.mem_write(lamp.BASE, lamp.assemble(ks))
        uc.mem_write(lamp.STUB, lamp.assemble_stub(ks))
        uc.mem_write(lamp.HOOK, lamp.hook_patch(ks))
        # stock resume (movs r0,#3; ...) -> return, so the test
        # reads the replayed r0/r1/r2 instead of queueing
        uc.mem_write(lamp.RESUME, bytes.fromhex("7047"))  # bx lr
        self.bad = []
        uc.hook_add(UC_HOOK_MEM_WRITE, self._write)

    def _write(self, uc, access, addr, size, value, _):
        if not (STACK - 0x1000 <= addr < STACK
                or addr == BLOCK + lamp.STATE_OFF):
            self.bad.append((hex(addr), size, hex(value)))

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack("<I", v))

    def u32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def block(self, mode="post", magic=lamp.BLOCK_MAGIC, flag=0):
        self.w32(lamp.PAGE0 + 0x24, 0)
        self.w32(lamp.PAGE0 + 0x28, 0)
        if mode == "pre":
            self.w32(lamp.PAGE0 + 0x24, BLOCK)
        elif mode == "post":
            self.w32(lamp.PAGE0 + 0x24, BLOCK)
            self.w32(lamp.PAGE0 + 0x28, BLOCK + 2496)
        self.w32(BLOCK, magic)
        self.w32(BLOCK + lamp.STATE_OFF, flag)

    def call(self, addr, r0=REQ, lr=RET | 1):
        uc = self.uc
        for i in range(13):
            uc.reg_write(UC_ARM_REG_R0 + i, 0x11110000 + i)
        uc.reg_write(UC_ARM_REG_R0, r0)
        uc.reg_write(UC_ARM_REG_R0 + 4, 0x44444444)   # callee-saved
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, lr)
        uc.emu_start(addr | 1, RET, count=10000)
        return [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(6)]

    def call_update(self):
        """Hook with the firmware-update LR: the stock resume
        returns to that LR, so stop there instead."""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_R0, REQ)
        uc.reg_write(UC_ARM_REG_R0 + 4, 0x44444444)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, lamp.UPDATE_LR)
        uc.emu_start(lamp.HOOK | 1, lamp.UPDATE_LR & ~1, count=10000)
        return [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(6)]


def stock_regs(sim, what):
    r = sim.call(lamp.HOOK)
    eq(r[:3], [REQ, 1, REQ], what + ": stock replay r0/r1/r2")
    eq(r[4], 0x44444444, what + ": r4 preserved")


def main():
    sim = Sim()
    sim.block(mode="none")
    stock_regs(sim, "no block")
    eq(sim.call(lamp.SET, r0=0)[0], 3, "setter no block ERR_STATE")
    sim.block(magic=0xDEADBEEF, flag=lamp.OFF_MAGIC)
    stock_regs(sim, "bad block magic")
    eq(sim.call(lamp.SET, r0=0)[0], 3, "setter bad magic")
    sim.block(flag=0)
    stock_regs(sim, "on (zero flag)")
    sim.block(flag=0x12345678)
    stock_regs(sim, "garbage flag is stock")
    # setter pre-finalize (package INIT: only +0x24 exists)
    sim.block(mode="pre")
    eq(sim.call(lamp.SET, r0=0)[0], 0, "setter off pre-finalize")
    eq(sim.u32(BLOCK + lamp.STATE_OFF), lamp.OFF_MAGIC, "off word")
    r = sim.call(lamp.HOOK)
    eq(r[0], 0, "off returns 0, request never queues")
    eq(r[4], 0x44444444, "off r4 preserved")
    # firmware-update blink passes even when off
    r = sim.call_update()
    eq(r[:3], [REQ, 1, REQ], "update LR stock replay while off")
    # post-finalize derivation, back on
    sim.block(mode="post", flag=lamp.OFF_MAGIC)
    eq(sim.call(lamp.HOOK)[0], 0, "off post-finalize")
    eq(sim.call(lamp.SET, r0=1)[0], 0, "setter on")
    eq(sim.u32(BLOCK + lamp.STATE_OFF), 0, "on word zero")
    stock_regs(sim, "on again")
    eq(sim.call(lamp.SET, r0=7)[0], 0, "any nonzero is on")
    eq(sim.u32(BLOCK + lamp.STATE_OFF), 0, "nonzero on word")
    eq(sim.bad, [], "writes: state word + stack only")
    # placement ledger, restated where a reader will see it
    eq(lamp.RESUME, lamp.HOOK + 4, "resume +4")
    eq(lamp.UPDATE_LR & 1, 1, "update LR Thumb bit")
    print(f"LAMP UNICORN PASS: {CHECKS} checks (stock on/no-block/"
          "bad-magic/garbage, off returns 0, update blink by LR, "
          "setter pre/post finalize, write ledger)")


if __name__ == "__main__":
    main()
