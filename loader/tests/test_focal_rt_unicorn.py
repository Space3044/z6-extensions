#!/usr/bin/env python3
"""Unicorn unit test of the focal realtime refresh v2 static code.

Runs the real arm stubs A/B (via the refresh-A/B entry hooks), the
real timer callback v2 and the copy stub from loader-eg.bin. EG
APIs are hooked; timer_start is mocked with the stock slot
semantics verified in focal-realtime.md (start returns 0 while the
slot is active, 1 on success; the dispatcher stops the slot before
invoking the callback, so the callback re-arms itself).

V2 (focal-realtime-fix.md): value source is the TRUE focal word
[0xc24cd140] (same word the display trampoline loads into r4);
guards are the trampoline's own only (entry array valid, focal
!= 0). The PZ type byte / +0x135 show rules are NOT guards any
more -- v1 comparing the PZ field [0xc201f634] under those guards
never acted on ordinary CPU lenses (camera-falsified 2026-12-13).

Simulator only: no lens data exists here; focal/display RAM is
seeded by the test. This proves callback logic, not on-camera
redraw behaviour.
"""
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_LR,
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
# resident is manifest-relative (changes per cave edit)
FRT = MANIFEST["focal_realtime"]
ARM_A = int(FRT["arm_stub"], 16)
ARM_B = int(FRT["arm_stub_b"], 16)
CB = int(FRT["callback"], 16)
COPY_STUB = int(FRT["copy_stub"], 16)
HOOK_A = int(FRT["hook_site"], 16)
HOOK_B = int(FRT["hook_site_b"], 16)
COPY_SITE = int(FRT["copy_site"], 16)
TIMER_ID = FRT["timer_id"]
INTERVAL = FRT["interval_ms"]
IDLE = FRT["idle_interval_ms"]
assert FRT["version"] == 2
assert CB + FRT["callback_bytes"] <= COPY_STUB
assert COPY_STUB + FRT["copy_stub_bytes"] <= 0x1002F100  # slow code

TIMER_START = 0x10408ED8
COMMIT = 0x102F435A            # mount/commit bracket (stock A/B)
DSC_SUMMARY = 0x1036B800
DISPATCH = 0x102F4DF2
REDRAW_OBJ = 0x10409104
REDRAW_POST = 0x1040915C
GATE = 0x102F5238              # trampoline gate call

FOCAL_SRC = 0xC24CD140         # true focal value (0.1mm), NOT a flag
ENTRIES_PTR = 0xC1828498       # [ptr] = entry array, top byte 0xc1
ENTRIES = 0xC1829000
TYPE_BYTE = 0xC201D868         # display +0xac (PZ, no longer a guard)
DISPLAY_FOCAL = 0xC201D86C     # display +0xb0 (callback cache)
SNAPSHOT_FOCAL = 0xC201DBA8    # snapshot +0xb0
BYTE_135 = 0xC201D8F1          # display +0x135 (PZ, no longer a guard)
DRIVER_PZ = 0xC201F634         # driver +0xe8 PZ position (v1's mistake)
STACK = 0x50000000
SENTINEL = 0x70000000


class Harness:
    def __init__(self):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc = self.uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(0x10020000, EG)
        uc.mem_map(0xC1828000, 0x4000)
        uc.mem_map(0xC201D000, 0x4000)
        uc.mem_map(0xC24CD000, 0x1000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)
        self.timers = {}       # id -> (interval, cb)
        self.calls = []        # (name, args...)
        self.commit_ret = 1
        uc.hook_add(UC_HOOK_CODE, self.hook)

    def hook(self, uc, address, size, _):
        pc = address & ~1
        r = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]

        def ret(val=0):
            uc.reg_write(UC_ARM_REG_R0, val)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        if pc == TIMER_START:
            tid, interval, cb = r[0], r[1], r[2]
            if tid in self.timers:
                self.calls.append(("timer_start_busy", tid, interval, cb))
                ret(0)
            else:
                self.timers[tid] = (interval, cb)
                self.calls.append(("timer_start", tid, interval, cb))
                ret(1)
        elif pc == COMMIT:
            self.calls.append(("commit435a",))
            ret(self.commit_ret)
        elif pc == DSC_SUMMARY:
            self.calls.append(("dsc_summary", r[0]))
            ret(0)
        elif pc == DISPATCH:
            self.calls.append(("dispatch", r[0]))
            ret(0)
        elif pc == REDRAW_OBJ:
            self.calls.append(("redraw_obj",))
            ret(0xC2000000)
        elif pc == REDRAW_POST:
            self.calls.append(("redraw_post", r[0], r[1]))
            ret(0)
        elif pc == GATE:
            self.calls.append(("gate", r[0]))
            ret(1)
        elif pc == SENTINEL:
            uc.emu_stop()

    def seed(self, focal=700, entries=ENTRIES, type_byte=0, byte135=1,
              driver_pz=0, display=0, snapshot=0):
        # Defaults = ordinary CPU lens values that killed v1:
        # PZ type 0, +0x135=1, PZ driver 0, true focal 700 (70mm).
        uc = self.uc
        uc.mem_write(FOCAL_SRC, struct.pack("<I", focal))
        uc.mem_write(ENTRIES_PTR, struct.pack("<I", entries))
        uc.mem_write(ENTRIES, bytes(0x90))
        uc.mem_write(TYPE_BYTE, bytes([type_byte]))
        uc.mem_write(BYTE_135, bytes([byte135]))
        uc.mem_write(DRIVER_PZ, struct.pack("<I", driver_pz))
        uc.mem_write(DISPLAY_FOCAL, struct.pack("<I", display))
        uc.mem_write(SNAPSHOT_FOCAL, struct.pack("<I", snapshot))

    def run_arm(self, hook, arg=0):
        """Enter a refresh entry at its hook; stop at entry+4."""
        uc = self.uc
        sp0 = STACK + 0x8000
        uc.reg_write(UC_ARM_REG_SP, sp0)
        uc.reg_write(UC_ARM_REG_R0, arg)
        for i, v in enumerate((0x11111111, 0x22222222, 0x33333333), 1):
            uc.reg_write(UC_ARM_REG_R0 + i, v)
        uc.reg_write(UC_ARM_REG_R0 + 12, 0x44444444)   # ip
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(hook | 1, hook + 4, count=10000)
        regs = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        return {
            "r0": regs[0], "r1": regs[1], "r2": regs[2], "r3": regs[3],
            "ip": uc.reg_read(UC_ARM_REG_R0 + 12),
            "lr": uc.reg_read(UC_ARM_REG_LR),
            "sp_delta": sp0 - uc.reg_read(UC_ARM_REG_SP),
        }

    def run_cb(self):
        """Dispatcher semantics: slot stopped before callback runs."""
        self.timers.pop(TIMER_ID, None)
        self.calls = []
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(CB | 1, SENTINEL, count=10000)

    def word(self, addr):
        return struct.unpack("<I", self.uc.mem_read(addr, 4))[0]

    def entry_bytes(self):
        return bytes(self.uc.mem_read(ENTRIES, 0x90))

    def names(self):
        return [c[0] for c in self.calls]


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'} {name} {detail}")
    assert cond, (name, detail)


def main():
    # --- arm A + B, latch --------------------------------------------
    for label, hook in [("A", HOOK_A), ("B", HOOK_B)]:
        h = Harness(); h.seed()
        st = h.run_arm(hook, arg=0)
        check(f"arm {label}: timer started",
              h.timers == {TIMER_ID: (INTERVAL, CB | 1)}, str(h.timers))
        check(f"arm {label}: arg/regs/ip/lr preserved, replay push 12 regs",
              (st["r0"], st["r1"], st["r2"], st["r3"], st["ip"], st["lr"])
              == (0, 0x11111111, 0x22222222, 0x33333333, 0x44444444,
                  SENTINEL | 1) and st["sp_delta"] == 48, str(st))
        st = h.run_arm(hook, arg=2)
        check(f"arm {label} repeat: latch (start busy, still one timer)",
              h.calls[-1][0] == "timer_start_busy"
              and h.timers == {TIMER_ID: (INTERVAL, CB | 1)}
              and st["r0"] == 2, str(h.calls))

    # --- trampoline value source: r4 := [0xc24cd140] ------------------
    h = Harness(); h.seed(focal=700)
    h.uc.reg_write(UC_ARM_REG_R0 + 4, 0)       # r4 = PZ display value
    h.uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
    h.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
    h.uc.emu_start(0x1002FFA8 | 1, 0x102F8F34, count=10000)
    check("trampoline: r4 := [0xc24cd140] = 700 (true focal source)",
          h.uc.reg_read(UC_ARM_REG_R0 + 4) == 700)
    eb = h.entry_bytes()
    check("trampoline: show bytes +0x31/+0x61 set",
          eb[0x31] == 1 and eb[0x61] == 1)

    # --- callback: ordinary-lens values that killed v1 ----------------
    h = Harness(); h.seed()    # type=0, +0x135=1, PZ=0, focal=700
    h.run_cb()
    check("cb changed: commit->summary->dispatch->commit->redraw order",
          h.names() == ["commit435a", "dsc_summary", "dispatch",
                        "commit435a", "redraw_obj", "redraw_post",
                        "timer_start"], str(h.calls))
    check("cb changed: cache+snapshot=700, entry bytes, widget 0x32",
          h.word(DISPLAY_FOCAL) == 700 and h.word(SNAPSHOT_FOCAL) == 700
          and all(h.entry_bytes()[o] == 1
                  for o in (0, 1, 0x30, 0x31, 0x60, 0x61))
          and h.calls[1][1] == 0x32 and h.calls[2][1] == 0x32
          and h.calls[5][1:] == (0xC2000000, 4), str(h.calls))
    check("cb changed: rearm 75ms",
          h.timers == {TIMER_ID: (INTERVAL, CB | 1)}, str(h.timers))

    # --- callback: unchanged = zero action; zoom re-dispatches --------
    h.run_cb()
    check("cb unchanged: zero action, rearm 75ms only",
          h.names() == ["timer_start"]
          and h.timers == {TIMER_ID: (INTERVAL, CB | 1)}, str(h.calls))
    h.uc.mem_write(FOCAL_SRC, struct.pack("<I", 1200))
    h.run_cb()
    check("cb zoom 700->1200: dispatch again, cache=1200",
          "dispatch" in h.names() and h.word(DISPLAY_FOCAL) == 1200,
          str(h.calls))

    # --- PZ type/+0x135 are NOT guards any more -----------------------
    for tb, b in [(0, 0), (0, 2), (1, 1), (3, 7)]:
        h = Harness(); h.seed(focal=240, type_byte=tb, byte135=b)
        h.run_cb()
        check(f"cb type={tb} +0x135={b}: still updates",
              "dispatch" in h.names() and h.word(DISPLAY_FOCAL) == 240,
              str(h.calls))

    # --- idle guards: focal 0 (manual/no lens), entries ptr bad -------
    h = Harness(); h.seed(focal=0, display=700)
    h.run_cb()
    check("cb focal=0: zero action, idle 500ms, cache untouched",
          h.names() == ["timer_start"]
          and h.timers == {TIMER_ID: (IDLE, CB | 1)}
          and h.word(DISPLAY_FOCAL) == 700, str(h.calls))
    h = Harness(); h.seed(entries=0xC2829000)
    h.run_cb()
    check("cb entries ptr bad: zero action, idle 500ms",
          h.names() == ["timer_start"]
          and h.timers == {TIMER_ID: (IDLE, CB | 1)}, str(h.calls))

    # --- commit bracket returns 0: no dispatch, retry next tick -------
    h = Harness(); h.seed(); h.commit_ret = 0
    h.run_cb()
    check("cb commit=0: no dispatch, cache untouched, rearm 75ms",
          h.names() == ["commit435a", "timer_start"]
          and h.word(DISPLAY_FOCAL) == 0
          and h.timers == {TIMER_ID: (INTERVAL, CB | 1)}, str(h.calls))

    # --- copy stub: r0 := [focal], r1-r8 preserved --------------------
    h = Harness(); h.seed(focal=2000)
    for i in range(1, 9):
        h.uc.reg_write(UC_ARM_REG_R0 + i, 0xA0000000 + i)
    h.uc.reg_write(UC_ARM_REG_R0, 0xDEAD)
    h.uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
    h.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
    h.uc.emu_start(COPY_SITE | 1, COPY_SITE + 4, count=10000)
    check("copy stub: r0=[0xc24cd140]=2000, r1-r8 preserved",
          h.uc.reg_read(UC_ARM_REG_R0) == 2000
          and all(h.uc.reg_read(UC_ARM_REG_R0 + i) == 0xA0000000 + i
                  for i in range(1, 9)))

    print("FOCAL-RT V2 UNICORN PASS: dual arm latch, true-focal "
          "callback with commit bracket, PZ guards removed, "
          "unchanged zero-action, idle downgrade, copy stub")


if __name__ == "__main__":
    main()
