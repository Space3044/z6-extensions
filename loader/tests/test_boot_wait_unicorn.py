#!/usr/bin/env python3
"""Boot wait (loader_callback + ready_check) under Unicorn.

Runs the real built callback at 0x1002E000 and the real
ready_check at 0x1002DE50 from loader-eg.bin; only the stock
task delay, the two stock card queries and multi_run entry are
hooked, and the GUI gate word [0xC181F930] is scripted per
attempt.  Contract (current batch release-f2108f45, 2026-12-19):
no fixed delay,
attempt r7=1..131 with 100 ms between attempts (nominal checks
0..13000 ms, no sleep after the last), attempts 1..50 require
the gate before the card is even polled, from attempt 51
(nominal 5000 ms) only the card decides; states 1 running /
2 loaded / 3 silent timeout / 4 delay aborted; bit0 clear or
a nonzero state makes no calls at all; multi_run is entered
with r6=client and r7=the attempt that loaded (the LOADER
marker S=NN).

Logic only (59 checks in the 2026-12-19 batch run): Unicorn
says nothing about when the gate or the card actually become
ready on the camera, nor about stock services (file service,
shoulder screen) at that earlier moment.  The early path has
one camera sample, 2026-12-19: LOADER S=07 (attempt 7,
nominal about 0.6 s from the callback), the eight packages
then on card and MENUHOST all S=01, DEMO not in that log;
boot edges and NN stability are not itemised.  The emulator
took the attempt-51 fallback (S=33), not this early path.
"""
import json
import struct
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402

BUILD = _zp.build_dir()
EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
CALLBACK = int(MANIFEST["symbols"]["loader_callback"], 16)
assert CALLBACK == 0x1002E000
assert int(MANIFEST["symbols"]["load_attempt"], 16) == 0x1002E062, \
    "callback must stay exactly 98 B"

EG_BASE = 0x10020000
GATE = 0xC181F930
DELAY_PC = 0x10170CCA     # stock task delay (w_delay wrapper)
CARD1_PC = 0x1026677E     # stock drive lookup ("A:")
CARD2_PC = 0x10266750     # stock card status byte query
MULTI_PC = 0x1002F500     # multi_run stub
CLIENT, STACK, SENTINEL = 0x61000000, 0x50000000, 0x70000000
CHECKS = 0


def eq(a, b, what):
    global CHECKS
    CHECKS += 1
    assert a == b, f"{what}: {a!r} != {b!r}"


def run(gate_at=1, card_at=1, card2_bad_until=0, delay_fail_at=None,
        event=1, state=0):
    """gate_at/card_at: first attempt that sees it ready (None =
    never).  The gate word is rewritten inside the delay hook,
    which is the only moment between two attempts."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x10000000, 0x2200000)
    uc.mem_write(EG_BASE, EG)
    uc.mem_map(0xC1800000, 0x100000)
    uc.mem_map(STACK, 0x10000)
    uc.mem_map(CLIENT, 0x10000)
    uc.mem_map(SENTINEL, 0x1000)
    uc.mem_write(CLIENT + 0x38, struct.pack("<I", state))
    log = {"delays": [], "card1": [], "card2": [], "multi": []}

    def set_gate(attempt):
        on = gate_at is not None and attempt >= gate_at
        uc.mem_write(GATE, struct.pack("<I", 0xC3001000 if on else 0))

    set_gate(1)

    def ret(val=0):
        uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def hook(uc_, address, size, _):
        pc = address & ~1
        r7 = uc_.reg_read(UC_ARM_REG_R0 + 7)
        if pc == DELAY_PC:
            log["delays"].append(
                (r7, uc_.reg_read(UC_ARM_REG_R0)))
            if r7 == delay_fail_at:
                ret(0xFFFFFFF0)
            else:
                set_gate(r7 + 1)
                ret(0)
        elif pc == CARD1_PC:
            log["card1"].append(r7)
            ready = card_at is not None and r7 >= card_at
            ret(1 if ready else 2)      # >1 = no such drive yet
        elif pc == CARD2_PC:
            log["card2"].append(r7)
            ret(1 if r7 <= card2_bad_until else 0)
        elif pc == MULTI_PC:
            log["multi"].append(
                (uc_.reg_read(UC_ARM_REG_R0 + 6), r7))
            ret(0)

    uc.hook_add(UC_HOOK_CODE, hook)
    for i in range(13):
        uc.reg_write(UC_ARM_REG_R0 + i, 0x11110000 + i)
    uc.reg_write(UC_ARM_REG_R0, event)
    uc.reg_write(UC_ARM_REG_R0 + 4, CLIENT)
    uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
    uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
    uc.emu_start(CALLBACK | 1, SENTINEL, count=2000000)
    log["state"] = struct.unpack(
        "<I", uc.mem_read(CLIENT + 0x38, 4))[0]
    log["regs"] = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(9)]
    return log


def loaded_at(log, n, what):
    eq(log["multi"], [(CLIENT, n)], f"{what} multi r6/r7")
    eq(log["state"], 2, f"{what} state")
    eq(log["delays"], [(k, 100) for k in range(1, n)],
       f"{what} delays")


# Gate and card both ready at once: attempt 1, no sleep at all.
loaded_at(run(), 1, "immediate")
# Gate opens later; the card is not even polled before it.
log = run(gate_at=7)
loaded_at(log, 7, "gate-at-7")
eq(log["card1"], [7], "gate-at-7 card polls")
# Gate open, card slow.
log = run(card_at=3)
loaded_at(log, 3, "card-at-3")
eq(log["card1"], [1, 2, 3], "card-at-3 polls")
eq(log["card2"], [3], "card-at-3 status only after drive found")
# Drive present but status byte not ready for two attempts.
loaded_at(run(card2_bad_until=2), 3, "card2-bad")
# Last gated attempt.
loaded_at(run(gate_at=50, card_at=50), 50, "attempt-50")
# Gate never opens, card ready throughout: attempt 51 drops the
# gate (nominal 5000 ms, where the old code first checked).
log = run(gate_at=None)
loaded_at(log, 51, "gate-never")
eq(log["card1"], [51], "gate-never card first polled at 51")
# Gate never opens and the card arrives late.
loaded_at(run(gate_at=None, card_at=100), 100, "late-card")
# Very last attempt still loads (nominal 13000 ms).
loaded_at(run(card_at=131), 131, "attempt-131")

# Full timeout, gate open: 131 card polls, 130 x 100 ms, no
# trailing sleep, silent state 3, multi_run never entered.
log = run(card_at=None)
eq(log["state"], 3, "timeout state")
eq(log["multi"], [], "timeout multi")
eq(log["card1"], list(range(1, 132)), "timeout polls")
eq(log["delays"], [(k, 100) for k in range(1, 131)],
   "timeout delays")
# Full timeout, gate never: card polled only from attempt 51.
log = run(gate_at=None, card_at=None)
eq(log["state"], 3, "no-gate timeout state")
eq(log["card1"], list(range(51, 132)), "no-gate timeout polls")
eq(len(log["delays"]), 130, "no-gate timeout delays")

# Stock delay refusing (shutdown) aborts at once, state 4.
log = run(card_at=None, delay_fail_at=5)
eq(log["state"], 4, "abort state")
eq(log["multi"], [], "abort multi")
eq(len(log["delays"]), 5, "abort delays")
eq(log["card1"], [1, 2, 3, 4, 5], "abort polls")
# ... including while still waiting on the gate.
log = run(gate_at=None, delay_fail_at=2)
eq(log["state"], 4, "gate abort state")
eq(log["card1"], [], "gate abort polls")

# Not our event / already run: zero calls, state untouched.
for what, kw in [("bit0-clear", dict(event=0x10)),
                 ("bit0-clear-0", dict(event=0)),
                 ("reentry-1", dict(state=1)),
                 ("reentry-2", dict(state=2)),
                 ("reentry-3", dict(state=3))]:
    log = run(**kw)
    eq((log["delays"], log["card1"], log["card2"], log["multi"]),
       ([], [], [], []), f"{what} zero calls")
    eq(log["state"], kw.get("state", 0), f"{what} state")

# Other event bits do not matter, and the callback leaves
# r4/r5/r8 untouched and restores the caller's r6/r7 (the short
# push/pop is what buys the gate its bytes).
log = run(gate_at=4, event=0x11)
loaded_at(log, 4, "event-bits")
eq(log["regs"][4], CLIENT, "r4 untouched")
eq(log["regs"][5], 0x11110005, "r5 untouched")
eq(log["regs"][8], 0x11110008, "r8 untouched")
eq(log["regs"][6], 0x11110006, "r6 restored")
eq(log["regs"][7], 0x11110007, "r7 restored")

print(f"boot wait: {CHECKS} checks pass")
