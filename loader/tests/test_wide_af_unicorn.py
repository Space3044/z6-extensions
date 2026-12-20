#!/usr/bin/env python3
"""Wide-area AF (L) host (wide_af_host.py) under Unicorn.

Assembles the real body, veneers and hook windows at their real
addresses, fakes only get_state/tl_block (one test word each),
the three stock callees the replays call, and the package
adapters (a stop address), then drives every site in every
state: no block, switched off, video context with the switch on,
zero table entry, and on with an adapter.  Stock states must
land on the exact stock continuation with the replayed
registers; the adapter state must arrive with r0-r11/lr/sp
bit-identical to the hook site.  Preview/frame stock replays
must supply a NULL build stack argument, dispmode must deliver
cmp r1,#7 flags to the stock bhs, outline must replay into the
stock blx r4.  The setter is driven pre/post finalize.

Logic only: Unicorn proves no detection, no AF behaviour and no
drawing; the H-cave language slot and every stock field remain
camera questions.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import menu_host  # noqa: E402
import toplcd_host  # noqa: E402
import wide_af_host as w  # noqa: E402
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB  # noqa: E402
from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

BLOCK, TABLE, OBJ = 0xC3000000, 0xC3100000, 0xC3200000
STACK, ADAPTER, WORDS = 0xC3300000, 0xC3F00000, 0xC3400000
PUB, BLK, STACKARG = WORDS, WORDS + 4, WORDS + 8
CHECKS = 0


def eq(a, b, what):
    global CHECKS
    CHECKS += 1
    assert a == b, f"{what}: {a!r} != {b!r}"


# stock continuation under the default register set below
# (area 4 everywhere), and the area-6 continuation where the
# window is a comparison
RESUME = {
    "animal": (0x10073B86, 0x10073BA2),
    "submit": (0x10073E1E, None),
    "detwin": (0x100B9166, None),
    "keep": (0x100BB496, 0x100BB4AA),
    "route": (0x100BB50C, 0x100BB564),
    "select": (0x1016A3C2, None),
    "preview": (0x1016A612, None),
    "frame": (0x1016B7EA, None),
    "publish": (0x1016E5A6, 0x1016E5AA),
    "dispmode": (0x1036888A, None),
    "disppos": (0x10368362, 0x10368374),
    "outline": (0x104394EA, None),
    "pdaf": (0x1011410C, None),
    "desc": (0x101854E6, 0x101854E6),
    "engset": (0x100E849A, None),
    "engmsg": (0x100E8B56, None),
}
STOPS = {a for pair in RESUME.values() for a in pair if a} | {ADAPTER}


class Sim:
    def __init__(self):
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0x10000000, 0x02000000)
        uc.mem_map(0xC1000000, 0x02000000)
        uc.mem_map(0xC3000000, 0x01000000)
        ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
        body, stubs = w.assemble(ks)
        ven, va = w.veneers(ks, stubs)
        uc.mem_write(w.BASE, body)
        uc.mem_write(w.VENEER, ven)
        for site, code in w.hook_patches(ks, stubs, va).items():
            uc.mem_write(site, code)

        def asm(addr, text):
            uc.mem_write(addr, bytes(ks.asm(text, addr=addr)[0]))

        def mov(reg, v):
            return (f"movw {reg}, #0x{v & 0xFFFF:04x}\n"
                    f"movt {reg}, #0x{v >> 16:04x}\n")
        asm(menu_host.F_GETSTATE, mov("r0", PUB) + "ldr r0, [r0]\nbx lr\n")
        asm(toplcd_host.BLOCK, mov("r0", BLK) + "ldr r0, [r0]\nbx lr\n")
        asm(w.SUBMIT_CV, "movs r0, #0x2a\nbx lr\n")
        asm(w.DETECTION_WINDOW, "bx lr\n")
        asm(w.PDAF_SETUP, "bx lr\n")
        asm(w.DESC_SUBJECT, "movs r0, #0x33\nbx lr\n")
        asm(w.ENGINE_PREPARE, "movs r0, #0x44\nbx lr\n")
        asm(w.BUILD_AF_TARGETS,
            "ldr r3, [sp]\n" + mov("r12", STACKARG)
            + "str r3, [r12]\nmovs r0, #0x5a\nbx lr\n")
        self.hit = None
        uc.hook_add(UC_HOOK_CODE, self._code)

    def _code(self, uc, addr, size, _):
        if addr in STOPS:
            self.hit = addr
            uc.emu_stop()

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))

    def u32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def state(self, mode, ctx=0, zero_entry=None):
        """none / off / on, plus the photo/video byte."""
        self.w32(PUB, 0 if mode == "none" else BLOCK)
        self.w32(BLK, 0 if mode == "none" else BLOCK)
        self.w32(BLOCK + w.STATE_OFF, TABLE)
        self.w32(BLOCK + w.STATE_OFF + 4,
                 w.ON_MAGIC if mode == "on" else 0)
        for name, off in w.TABLE_OFF.items():
            self.w32(TABLE + off,
                     0 if name == zero_entry else ADAPTER | 1)
        self.uc.mem_write(w.CTX, bytes([ctx]))

    def regs(self, name, area=4):
        r = [0x11110000 + i for i in range(13)]
        r[4], r[5], r[6], r[8] = OBJ, OBJ + 0x1000, OBJ + 0x2000, OBJ + 0x3000
        r[7], r[11] = OBJ + 0x4000, OBJ + 0x5000
        self.uc.mem_write(OBJ + 0x2000 + 0x20, b"\x07")   # select r6+0x20
        self.w32(OBJ + 0x1000, OBJ + 0x6000)               # frame [r5]
        self.w32(OBJ + 0x6C, OBJ + 0x7000)                 # disp packet
        self.uc.mem_write(OBJ + 0x7000 + 0x44, bytes([area]))
        self.uc.mem_write(OBJ + 0x44, bytes([area]))       # dispmode packet
        self.w32(OBJ + 0x3000 + 4, 0x10400001)             # outline vtable
        self.uc.mem_write(OBJ + 333, bytes([area]))          # desc area
        self.w32(OBJ + 376, 0xDEADBEEF)                      # desc subject
        self.w32(OBJ + 0x74, OBJ + 0x8000)                   # engmsg workspace
        self.w32(OBJ + 0x8000 + 0x7C, 0x5EED)                # workspace+0x7c
        if name in ("animal", "route", "publish"):
            r[0] = area
        if name == "keep":
            r[5] = area
        if name == "dispmode":
            r[0] = OBJ
        if name == "disppos":
            r[0] = 0
        if name == "select":
            r[5] = 0
        return r

    def run(self, name, area=4):
        site = dict((n, a) for n, a, *_ in w.SITES)[name]
        r = self.regs(name, area)
        uc = self.uc
        for i, v in enumerate(r):
            uc.reg_write(UC_ARM_REG_R0 + i, v)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, 0x10099999)
        self.hit = None
        uc.emu_start(site | 1, 0, count=10000)
        out = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(13)]
        return r, out, uc.reg_read(UC_ARM_REG_SP), \
            uc.reg_read(UC_ARM_REG_LR)

    def setter(self, table, on):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_R0, table)
        uc.reg_write(UC_ARM_REG_R0 + 1, on)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, ADAPTER | 1)
        self.hit = None
        uc.emu_start(w.SET | 1, 0, count=10000)
        return uc.reg_read(UC_ARM_REG_R0)


def main():
    sim = Sim()
    for name, _a, _win, _h, _s in w.SITES:
        for mode, ctx, zero in (("none", 0, None), ("off", 0, None),
                                ("on", 1, None), ("on", 0, name)):
            sim.state(mode, ctx, zero)
            sim.w32(STACKARG, 0xDEADBEEF)
            _r, out, sp, _lr = sim.run(name)
            what = f"{name} {mode} ctx={ctx} zero={zero}"
            eq(sim.hit, RESUME[name][0], what + " stock continuation")
            if name in ("preview", "frame"):
                eq(sim.u32(STACKARG), 0, what + " NULL stack rectangle")
                eq(out[0], 0x5A, what + " build return")
                eq(sp, STACK, what + " sp net zero")
            if name == "submit":
                eq(out[0], 0x2A, what + " submit return")
            if name == "select":
                eq(out[0], 7, what + " r0=[r6+0x20]")
                eq(out[10], 0xC235318C, what + " sl literal")
                eq(out[11], 1, what + " fp=1")
            if name == "publish":
                eq((out[0], out[1]), (0, 3), what + " area result")
                eq(sim.uc.mem_read(OBJ + 0x1000 + 1, 1), b"\x03",
                   what + " [r5+1]=3")
            if name == "dispmode":
                eq(out[1], 4, what + " r1=area")
                eq(out[4], 0, what + " r4=0")
                eq(sp, STACK - 16, what + " stock push")
                cpsr = sim.uc.reg_read(UC_ARM_REG_CPSR)
                eq(bool(cpsr & (1 << 31)), True,
                   what + " cmp r1,#7 N flag for stock bhs")
                eq(bool(cpsr & (1 << 29)), False,
                   what + " cmp r1,#7 C flag")
            if name == "engset":
                eq(out[0], 0x44, what + " stock prepare ran")
            if name == "engmsg":
                eq(out[1], OBJ + 0x8000, what + " r1=workspace")
                eq(out[6], 0x5EED, what + " r6=[ws+0x7c]")
                eq((out[0], out[2], out[3]),
                   (_r[0], _r[2], _r[3]),
                   what + " message tbb registers untouched")
            if name == "outline":
                eq(out[4], 0x10400001, what + " r4=[r8+4] into blx")
                eq(out[0], OBJ + 0x3000, what + " r0=r8")
                eq(out[1], OBJ + 0x5000, what + " r1=fp")
                eq(out[2], OBJ + 0x4000, what + " r2=r7")
        # area-6 continuation where the window compares
        if RESUME[name][1]:
            sim.state("off")
            sim.run(name, area=6)
            eq(sim.hit, RESUME[name][1], f"{name} area 6 continuation")
        # on: adapter with the hook-site register file
        sim.state("on")
        r, out, sp, lr = sim.run(name)
        eq(sim.hit, ADAPTER, f"{name} adapter reached")
        eq(out[:12], r[:12], f"{name} r0-r11 bit-identical")
        eq(out[12], ADAPTER | 1, f"{name} r12 = adapter")
        eq((sp, lr), (STACK, 0x10099999), f"{name} sp/lr identical")
    # setter
    sim.state("none")
    eq(sim.setter(TABLE, 1), 3, "setter no block")
    sim.state("off")
    sim.w32(BLOCK + w.STATE_OFF, 0)
    eq(sim.setter(TABLE, 1), 0, "setter on")
    eq(sim.u32(BLOCK + w.STATE_OFF), TABLE, "table stored")
    eq(sim.u32(BLOCK + w.STATE_OFF + 4), w.ON_MAGIC, "magic set")
    eq(sim.setter(TABLE, 0), 0, "setter off")
    eq(sim.u32(BLOCK + w.STATE_OFF + 4), 0, "magic cleared")
    eq(sim.setter(0, 1), 0, "setter on with no table")
    eq(sim.u32(BLOCK + w.STATE_OFF + 4), 0, "no table stays stock")
    # placement ledger
    eq(w.VIDEO_SITE, 0x100B759A, "video site unhooked")
    assert not any(a <= w.VIDEO_SITE < a + n
                   for _x, a, n, _h, _s in w.SITES)
    assert w.H_CAVE_BASE >= 0x10700000 and w.VENEER >= 0x10700000, \
        "H cave and veneers outside the shadow alias region"
    print(f"WIDE-AF UNICORN PASS: {CHECKS} checks (16 sites x "
          "no-block/off/video/zero-entry stock, adapter register "
          "file, NULL stack rectangle, dispmode flags, outline "
          "blx, setter)")


if __name__ == "__main__":
    main()
