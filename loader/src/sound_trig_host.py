#!/usr/bin/env python3
"""Shutter-sound trigger: common exposure-sequence callback.

Why (2026-12-15, camera log + static trace): preview and
long exposures sound, fast/2s/burst are silent and the
dispatch counters d6/d7/d15/d16 stay zero there.  The busy
pair ev6/ev7 (0x1017b626/0x1017b69a) exists only in the
long variant 0x1017b382 of the exposure sequence; the
dispatcher 0x1017be70 selects default/short 0x1017b19a
(ctx+0x70/+0x74 both zero), long 0x1017b382 (ctx+0x70
nonzero) or special 0x1017b91c (ctx+0x74 nonzero), ctx =
0xc18fa844.  All three variants call the same callback
slot [0xc18fa7a0+8] with r0=0x02010001, r1=0 (verified in
stock EG bytes; the slot pointer is loaded into r2 and
cbz-skipped when null):

  variant 0 (default)  blx r2 at 0x1017b362, next ldr r0
  variant 1 (long)     blx r2 at 0x1017b4f8, next ldr r0
  variant 2 (special)  blx r2 at 0x1017ba92, next ldr r0

Each next instruction is ldr r0,[pc,#imm] loading the
same ctx 0xc18fa844, followed by subs r0,#0x4c.  The hook
covers blx+ldr (4B, whole instructions) with bl to the
wrapper here (D-cave tail, diag_layout.TRIG_FRAG); the
wrapper returns r0=ctx and resumes at site+4 (the subs),
exactly the stock register state.  It runs only when the
stock code would have called the callback (r2 non-null;
the cbz before each site is untouched).

Wrapper contract (sequencer context, light):
  1. stock callback called exactly: r2(0x02010001, 0).
  2. sound trigger: clear F_CBSTART in the sound state
     (if derivable), call sound_exp_event(6) -- the proven
     producer path (start_ms + F_EXP + pending P_PLAY +
     dmb + signal; zero RPC, zero timer, no delay/retry),
     then set F_CBSTART.  exp_event itself queues only
     when can-play holds (enabled/staged/consumer), so no
     separate can-play check is needed here.
  3. r0 = ctx, pop pc.  Callee-saved r4-r6 preserved (r4 pushed
     untouched, keeping 8B stack alignment); r0-r3/ip/APSR are
     caller-saved at the stock call and flags are dead
     (subs follows).  The three entry stubs keep their
     addresses (variant in r3, now unused) so hook targets
     and the manifest entries are unchanged.

Double-start avoidance: in the long variant the callback
fires before the ev6 busy-set wait.  sound_host aee_start
now skips when F_CBSTART is set (the callback already
queued the start sound and stamped start_ms), so ev6
still dispatches to the SLOW countdown (toplcd dispatch
unchanged) but does not re-queue sound.  F_CBSTART is
cleared by ev7 (both paths), stage and stop; the wrapper
clears it before its own exp_event(6) so burst/fast shots
(each callback, no ev6/ev7) queue every time.  If the
callback slot is null in a long exposure, ev6 remains the
fallback start trigger exactly as before.  ev7 long-
exposure end sound is unchanged (duration from the
callback stamp; >=1s still queues the end sound, a
retained start still wake-only).

Clean release: the alias-RAM diag counters (per-variant
hits, ctx+0x70/+0x74 snapshot, queued/play counts) and the
dispatcher entry counter (be70_wrap at 0x1017be70) are
removed; the dispatcher site stays stock and the alias
area is never written.  The wrapper tail where be70_wrap
lived is zero-fill (fragment only shrinks).

No silent/electronic/mechanical gate is added: the
callback is in the sequence for every variant, so the
trigger follows the user's design (sound in mechanical
too); AF half-press / video / LV behaviour is whatever
the sequence does there and is on the camera retest
matrix.
"""
import diag_layout as dl
import sound_host

FRAG = dl.TRIG_FRAG
FRAG_END = dl.TRIG_FRAG_END
CTX = 0xC18FA844
CALLBACK_ARG = 0x02010001
# hook site -> (variant, stock bytes blx r2; ldr r0,[pc,#imm])
HOOKS = {
    0x1017B362: (0, bytes.fromhex("9047d848")),
    0x1017B4F8: (1, bytes.fromhex("90477348")),
    0x1017BA92: (2, bytes.fromhex("90471a48")),
}


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


def _asm(au_block):
    return f"""
trig0:
    movs r3, #0
    b.w trig_common
trig1:
    movs r3, #1
    b.w trig_common
trig2:
    movs r3, #2
trig_common:
    push {{r4, r5, r6, lr}}
    mov r5, r2
    movs r6, #0
{_mov('r0', CALLBACK_ARG)}    movs r1, #0
    blx r5
    bl #{au_block:#x}
    cbz r0, trig_exp
    movw r1, #{sound_host.STATE_OFF}
    add r6, r0, r1
    ldr r0, [r6]
{_mov('r1', sound_host.STATE_MAGIC)}    cmp r0, r1
    bne.w trig_no_state
    ldr r0, [r6, #{sound_host.S_TAIL}]
    cmp r0, r1
    bne.w trig_no_state
    ldrb r0, [r6, #{sound_host.S_FLAGS}]
    bic r0, r0, #{sound_host.F_CBSTART}
    strb r0, [r6, #{sound_host.S_FLAGS}]
    b.w trig_exp
trig_no_state:
    movs r6, #0
trig_exp:
    movs r0, #6
    bl #{sound_host.EXP_EVENT:#x}
    cbz r6, trig_done
    ldrb r0, [r6, #{sound_host.S_FLAGS}]
    orr r0, r0, #{sound_host.F_CBSTART}
    strb r0, [r6, #{sound_host.S_FLAGS}]
trig_done:
{_mov('r0', CTX)}    pop {{r4, r5, r6, pc}}
"""


def assemble(ks):
    """(code, {variant: entry_addr})."""
    au_block = sound_host.label_addrs(ks)["au_block"]
    code, _ = ks.asm(_asm(au_block), addr=FRAG)
    code = bytes(code)
    assert FRAG + len(code) <= FRAG_END, \
        f"trig frag too big: {len(code)} > {FRAG_END - FRAG}"
    # read the entry labels exactly from a tagged copy
    labels = ("trig0", "trig1", "trig2")
    tagged, _ = ks.asm(
        _asm(au_block) + "\n.word " + ",".join(labels) + "\n",
        addr=FRAG)
    tagged = bytes(tagged)
    assert tagged[:len(code)] == code
    import struct
    vals = struct.unpack_from(f"<{len(labels)}I", tagged,
                              len(tagged) - 4 * len(labels))
    entries = dict(zip((0, 1, 2), vals))
    assert all(FRAG <= a < FRAG + len(code)
               for a in entries.values())
    return code, entries


def check_branches(code):
    """Direct b/bl targets: inside fragment, au_block,
    sound_exp_event (capstone)."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    allowed = {sound_host.EXP_EVENT}
    for insn in md.disasm(code, FRAG):
        mn = insn.mnemonic
        if mn == "bl" or (mn.startswith("b") and mn not in
                          ("blx", "bx", "bic", "bics") and
                          insn.op_str.startswith("#")):
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert FRAG <= tgt < FRAG + len(code) or \
                tgt in allowed or \
                0x10D497FA <= tgt < 0x10D4A000, \
                f"trig {mn} {insn.address:#x}->{tgt:#x}"
