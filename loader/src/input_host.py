#!/usr/bin/env python3
"""Input-report host arbitration (2026-12-16, pixel Z7 alignment;
v16 masked publish).

The input-report setter at 0x101B63E6 is firmware-static: an
18B ldr-pc literal jumps to input_publish here.  Stock order
was memcpy(live=0xC1F90DF8, src, 48) then pending/notify;
the consumer task (0x101B62E6) edge-computes from live
(0x101B6118: pressed = curr & (curr ^ prev)) and calls the
registered control-block callback.  v14 publish replayed the
copy, ran handlers to clear the full-press bits
0x50000000 in live, then resumed notify.  That left two
leaks (real camera: ordinary frame + 4 series frames):
(1) a consumer already woken by the half-press report
(pending coalesces in the setter: pending!=0 only ORs
bit0, no new notify) can preempt publish between the copy
and the handler clearing the bits, edge-computing a full
press that was supposedly eaten; (2) a press whose rising
edge arrives while the GUI context is not shooting (menu
exit / image-review transition) is not eaten, yet the old
timer trigger accepted the half bits, so the series still
ran after the stock frame.

v16 publish therefore never lets the full bits reach live
before the eat decision: word0 is stored masked
(src_word0 & ~0x50000000) FIRST, then bytes 4..47 are
copied, then slot 1 (PIXEL) runs with the ORIGINAL word0
in r2.  Slot 1 returns nonzero iff it ate the press; on
zero (no handler, PIXEL absent/disabled, gate miss) publish
restores the original full bits into live before slot 0
(JOY) and before the stock pending/notify resume at
0x101B63F8 (r4 = control block 0xC1815A74), so a not-eaten
press is byte-identical stock behaviour and a consumer
preempting publish can only ever see the masked word0
until the restore decision has been made.  Stack shape
push {r4,lr} matches the overwritten stock code (its
pop {r4,pc} is the resume path); r5 (original word0) is
pushed/popped inside publish.

Handler contract: handler(ctx, live_report_ptr,
orig_word0) -> eaten (slot 1 only; slot 0 return ignored),
AAPCS, callee-saved preserved, may modify the live report
in place, no I/O / allocation / logging (setter task
context; PIXEL additionally reads the monotonic clock to
stamp the press, a plain RAM/clock read).

v17 shutter-event bypass (real camera v16: 4 series frames
+ 1 ordinary, miss=0): masking the report is NOT enough.
The companion-report merge 0x102EA0E6 calls the setter,
then 0x102E9F28(changed, raw) dispatches half/full edges
directly: raw byte0 bit0 (half) -> 0x10205BEA(state),
bit1 (full) -> 0x10205BF8(state), bit5 -> 0x10205C06.
Each publishes a stock callback via 0x1005F7FC(cb, &state,
4): half 0x10204826, full 0x1020484E (down: pair
[obj+0x78] -> 0x10062022; up: pair [obj+0x80] ->
0x1006206E), third 0x1020487A.  The full callback literal
occurs only at 0x10205D60, so 0x10205BF8 is the sole
full-press publisher (the clear path 0x102EA512 also
reaches it via 0x102E9F28 with a zeroed raw report = up).
This is the Z6 analogue of the Z7II shutter-event callback
eating (aa25 up / aa5d down): the firmware hooks
0x10205BF8 (14B whole insns) to shutter_wrap in the D-cave
tail, which asks slot 1 handler(ctx, NULL, state) ->
eaten; eaten = publish nothing, zero/no handler = replay
the stock publish byte-for-byte in effect.  Half press
stays stock (AF/metering).  That NULL is now read as src=0:
the later layers below generalised the second argument to a
small source number (0 publisher, 1 pair dispatch, 2 event
bus, 3 PIXEL's own dispatcher, 4 capture gate), while the
report path passes the live report pointer, and PIXEL tells
the contracts apart by that value (<= 4 vs a pointer), not
by live==NULL alone.  It eats the matching up only if it ate
the down.

v19 dispatcher + capture gate (real camera v18: ordinary
+ 4 again, END sh=000000000500: only src2 up x5, no down
reached publisher/pair/event-bus -- the ordinary shot
bypasses all three).  Z6 equivalents of the Z7/Z7II
input-dispatcher slot swap, EG-verified: struct
S=0xc2376cb4 (sole literal 0x1005f8b0), callback table
S+0xc=0xc2376cc0 (registrar 0x1005f83c, idx<14; idx0
half-down 0x10062a71 event 0x16, idx1 full-down
0x10062a57 event 0x17, idx2 full-up 0x10060a0d event
0x19, idx3 half-up 0x100609d9 event 0x18, registered by
0x10060a38), event task obj S+0x54=0xc2376d08 created
0x1005f7b8 via task_create 0x10170d0a(obj, native
0x1005f757, 0x7fff, arg) which stores entry at obj+0x2c
(strd at 0x10170d20; trampoline 0x10170cec waits flags,
ldr r1,[obj+0x2c], blx r1 with r0=flags).  Slot =
0xc2376d34 = table+0x74 (Z7: table 0xa238c140, slot
0xa238c1b4, same +0x74).  Native 0x1005f756 iterates
flag bits calling table[bit] (bit14 = CapQueue drain
0x1005f78d stored at table[14] by 0x1005f7e0);
*(native-1)=0x41f0e92d.  PIXEL (package code) validates
slot/native-signature/table[0..3] at arm, fail-closed,
and swaps the slot to its own dispatcher: low bits
0..13 singly (full-down/up identified by callback
pointer value, asked src=3, eaten when armed; half and
all other bits forwarded singly to native), high bits
>=14 wholesale to native.  v20 (real camera v19:
ARM abort=15 disp=0 repeatedly, WL S=01): table[0..3]
are edge-registered, not static -- the sole writer is
switch-edge handler 0x10060a38 (literal at 0x10062194),
writing idx0 on half-down, idx1 on full-down with half
down (else deferred to next half-down), idx2 on
full-up, idx3 on half-up with full up (else deferred
after full-up); never cleared, nothing at boot.  A menu
toggle before any shutter press since boot sees zeros,
so PIXEL validation accepts 0-or-expected per entry
(registrar writes before signalling; dispatcher
re-checks table[1]/[2] at call time) and still fails
closed on a nonzero foreign pointer, bad slot or bad
signature, logging dwhy/slot/sig/tab actuals.  Firmware
unchanged.  Downstream backstop: capture
request API 0x101eedb4 hooked (4B push.w) to cap_wrap
in the pair-gap tail, asking handler(ctx, src=4,
state=1); eaten (PIXEL armed/owned, not own-capture)
returns 30 (stock conditions-not-met code), else replay
push.w and resume 0x101eedb8.  No handler = stock.

input_register(slot, fn|1, ctx) -> 0 ok / -1 bad slot or
fn.  Slot 0 = JOY (menu/playback sub-selector remap),
slot 1 = PIXEL (armed full-press eat).  PIXEL runs first
so an eaten full press can never be reintroduced by the
remap.  Registration writes ctx before fn; publish tests
fn first, so a publish racing INIT sees either no handler
or a complete one.  Re-registering a live slot is not
supported (INIT once).

Code lives in the A-cave stock-zero gap
0x1002FD82..0x1002FE14 (146B, below the collect chunk).
The handler table is the shadow-RAM alias of the gap tail:
EG bytes 0x1002FE04..0x1002FE14 stay zero in the image,
runtime table at 0xCC42FE04 (same alias class as
diag_layout.STABLE_ALIAS 0xCC42F4C0).  Zero at boot = no
handlers, valid before packages/menu block exist (the
setter runs from boot).  A 3-word literal pool
(live/table/ctrl) sits after input_call_slot; it is data,
never executed (all paths return/branch before it).
"""

BASE = 0x1002FD82            # A-cave gap start (stock-zero)
END = 0x1002FE14             # collect chunk
TABLE_EG = 0x1002FE04        # EG bytes stay zero (16B, 2 slots)
TABLE = 0xCC42FE04           # shadow-RAM alias of TABLE_EG
REGISTER = BASE              # input_register entry (stable API)
SLOT_JOY = 0
SLOT_PIXEL = 1
FULL_MASK = 0x50000000       # RELEASE_ON + VPOS release

HOOK = 0x101B63E6            # input-report setter entry
HOOK_OLD = bytes.fromhex("014628483022983810b5baf76aed264c2069")
RESUME = 0x101B63F8          # stock pending/notify path
LIVE = 0xC1F90DF8            # live input report (48B)
CTRL = 0xC1815A74            # setter control block (r4 at resume)
MEMCPY = 0x10170EC8
# Full-press event publisher (sole caller chain:
# companion merge 0x102EA0E6 / clear 0x102EA512 ->
# 0x102E9F28 -> here).  Stock: push {r0,lr};
# ldr r0,=0x1020484F; movs r2,#4; mov r1,sp;
# bl 0x1005F7FC; pop {r3,pc}  (14B whole insns).
SHUTTER_HOOK = 0x10205BF8
SHUTTER_HOOK_OLD = bytes.fromhex("01b559480422694659f6fcfd08bd")
SHUTTER_CB = 0x1020484F      # stock full down/up callback
SHUTTER_PUBLISH = 0x1005F7FC  # publish(cb, &state, 4)
# Wrapper in the D-cave tail after the sound-trig wrapper
# (diag_layout.TRIG_FRAG..TRIG_FRAG_END; build asserts the
# trig code ends before it and the tail after stays zero).
SHUTTER_WRAP = 0x1115BEE8
SHUTTER_WRAP_END = 0x1115BF28
# v18 pair-dispatch hooks (4B b.w each, whole insns):
# down push{r4,r5,r6,lr}+movs r6,#0, up ldr r1,[r0,#4]+cbz.
PAIR_DOWN_HOOK = 0x10062022
PAIR_DOWN_OLD = bytes.fromhex("70b50026")
PAIR_DOWN_RESUME = 0x10062026   # mov r4,r0 (push/movs replayed)
PAIR_UP_HOOK = 0x1006206E
PAIR_UP_OLD = bytes.fromhex("416809b1")
PAIR_UP_DIRECT = 0x10061768     # pair[1]!=0 handler
PAIR_UP_PUBLISH = 0x10062076    # pair[1]==0 queue cb path
FULL_PAIR_WORD0 = 0x200
# Pair wrapper + shared ask in B-cave exp-stub tail gap
# (stock-zero, after the 4B exp stub at 0x10d327ae, before
# the event wrapper at 0x10d32850; B cave executes).
PAIR_WRAP = 0x10D327B4
PAIR_WRAP_END = 0x10D32850
ASK = PAIR_WRAP                 # ask(state, src) -> eaten
# v18 event-bus hook (4B b.w, push.w whole insn replayed).
EVENT_HOOK = 0x100629C2
EVENT_OLD = bytes.fromhex("2de9f041")
EVENT_RESUME = 0x100629C6
EVENT_DOWN = 0x17
EVENT_UP = 0x19
# Event wrapper in the B-cave retired EXIF rat/srat tables
# area (0x10d32850..0x10d328d4, 132B stock-zero; the tables
# were replaced by the computed pair buffer in stable-alias
# RAM +16, exif_rat_bytes()/exif_srat_bytes() have no caller
# and the built image was zero there), right after the
# pair/cap wrappers and before stable_write.  It lived at
# A-cave 0x1002f4c0 from v18 (2026-12-16) until 2026-12-19:
# that EG VA is the physical backing of the slow stable-word
# alias window 0xcc42f4c0 (diag_layout.STABLE_ALIAS), so
# switching extended exposure on overwrote the wrapper head
# and the next input event froze the camera.  The wrapper
# moved, not the stable window: the stable address is the
# one slow shutter was camera-proven at (2026-12-15, before
# v18), the A cave has no other 64B free window, and the
# remaining stock-zero runs in the shadow range are unvetted
# record padding; this B-cave gap is vetted cave, executes
# (pair/cap wrappers adjacent, camera-proven), is inside the
# package-EDITS forbidden span, and both branches fit
# (hook 0x100629c2 b.w +13.4MB < 16MB, bl ASK adjacent,
# b.w resume back).  Code is identical but for the two
# branch encodings.  build_loader's alias ledger now fails
# the build on any alias-window / placement overlap.
EVENT_WRAP = 0x10D32850
EVENT_WRAP_END = 0x10D328D4    # diag_layout.STABLE_WRITE
# v19 capture-request gate (4B b.w, push.w replayed).
# Wrapper in the pair-gap tail after pair_code (106B at
# PAIR_WRAP, gap ends PAIR_WRAP_END; build asserts the
# margins).  ask(state=1, src=4) -> eaten = return 30.
CAP_HOOK = 0x101EEDB4
CAP_HOOK_OLD = bytes.fromhex("2de9f04f")
CAP_RESUME = 0x101EEDB8
CAP_WRAP = PAIR_WRAP + 112          # 0x10d32824
CAP_WRAP_END = PAIR_WRAP_END
# v19 input-dispatcher slot (PIXEL swaps it at arm after
# validation; firmware only documents the addresses).
DISP_STRUCT = 0xC2376CB4
DISP_TABLE = DISP_STRUCT + 0xC      # callbacks idx0..13
DISP_TASK = DISP_STRUCT + 0x54      # event task object
DISP_SLOT = DISP_TASK + 0x2C        # = table + 0x74
DISP_NATIVE = 0x1005F757
DISP_NATIVE_SIG = 0x41F0E92D        # word at native-1
DISP_CB_HALF_DOWN = 0x10062A71      # idx0, event 0x16
DISP_CB_FULL_DOWN = 0x10062A57      # idx1, event 0x17
DISP_CB_FULL_UP = 0x10060A0D        # idx2, event 0x19
DISP_CB_HALF_UP = 0x100609D9        # idx3, event 0x18
assert DISP_SLOT - DISP_TABLE == 0x74

assert TABLE - 0xCC400000 == TABLE_EG - 0x10000000
assert BASE < TABLE_EG < END

ASM = f"""
input_register:
    cmp r0, #1
    bhi ir_bad
    lsrs r3, r1, #1
    bcc ir_bad
    ldr r3, ih_lit_table
    lsls r0, r0, #3
    adds r3, r3, r0
    str r2, [r3, #4]
    dmb sy
    str r1, [r3]
    movs r0, #0
    bx lr
ir_bad:
    movs r0, #-1
    bx lr
input_publish:
    push {{r4, lr}}
    push {{r5}}
    ldr r5, [r0]
    bic.w r3, r5, #{FULL_MASK:#x}
    ldr r4, ih_lit_live
    str r3, [r4]
    adds r1, r0, #4
    adds r0, r4, #4
    movs r2, #44
    blx #{MEMCPY:#x}  @ ARM memcpy (stock blx), bytes 4..47
    ldr r4, ih_lit_table
    adds r0, r4, #8
    bl input_call_slot
    cmp r0, #0
    bne ip_eaten
    and.w r2, r5, #{FULL_MASK:#x}
    ldr r0, ih_lit_live
    ldr r1, [r0]
    orrs r1, r2
    str r1, [r0]
ip_eaten:
    mov r0, r4
    bl input_call_slot
    pop {{r5}}
    ldr r4, ih_lit_ctrl
    ldr r0, [r4, #0x10]  @ stock resume input (pending word)
    b.w #{RESUME:#x}
input_call_slot:
    @ tail-call handler (lr = publish return); no handler
    @ returns 0 so publish restores the full bits.
    ldr r3, [r0]
    cmp r3, #0
    beq ics_none
    ldr r0, [r0, #4]
    ldr r1, ih_lit_live
    mov r2, r5
    bx r3
ics_none:
    movs r0, #0
    bx lr
    .balign 4
ih_lit_live:
    .word {LIVE:#x}
ih_lit_table:
    .word {TABLE:#x}
ih_lit_ctrl:
    .word {CTRL:#x}
"""


def assemble(ks):
    """(code, publish_addr); code must end before TABLE_EG.

    The literal pool is at the end; the publish offset is
    the register fragment length (its forward literal load
    replaced by a same-size nop for the measurement)."""
    from build_loader import assemble as _asm
    code = _asm(ks, ASM, BASE)
    assert BASE + len(code) <= TABLE_EG, \
        f"input host too big: {len(code)} > {TABLE_EG - BASE}"
    # Register fragment alone: the forward literal load is
    # replaced by a same-size nop (label is in the pool).
    reg_text = ASM.split("input_publish:")[0].replace(
        "ldr r3, ih_lit_table", "nop")
    reg = _asm(ks, reg_text, BASE)
    publish = BASE + len(reg)
    import struct
    pool = struct.unpack_from("<3I", code, len(code) - 12)
    assert pool == (LIVE, TABLE, CTRL), [hex(p) for p in pool]
    assert (BASE + len(code) - 12) % 4 == 0
    return code, publish


def hook_patch(ks, publish):
    """18B static replacement at HOOK: ldr pc,[pc,#12], 5 nop,
    ABS32 literal publish|1 (same shape JOY EDITS used)."""
    import struct
    repl = bytes.fromhex("dff80cf0") + b"\x00\xbf" * 5 + \
        struct.pack("<I", publish | 1)
    assert len(repl) == len(HOOK_OLD) == 18
    return repl


SHUTTER_ASM = f"""
shutter_wrap:
    push {{r4, lr}}
    mov r4, r0
    movw r3, #{(TABLE + 8) & 0xFFFF:#x}
    movt r3, #{(TABLE + 8) >> 16:#x}
    ldr r0, [r3, #4]
    ldr r3, [r3]
    cbz r3, sw_stock
    movs r1, #0
    mov r2, r4
    blx r3
    cmp r0, #0
    bne.w sw_done
sw_stock:
    sub sp, #4
    str r4, [sp]
    movw r0, #{SHUTTER_CB & 0xFFFF:#x}
    movt r0, #{SHUTTER_CB >> 16:#x}
    mov r1, sp
    movs r2, #4
    movw r3, #{(SHUTTER_PUBLISH | 1) & 0xFFFF:#x}
    movt r3, #{(SHUTTER_PUBLISH | 1) >> 16:#x}
    blx r3
    add sp, #4
sw_done:
    pop {{r4, pc}}
"""


def assemble_shutter(ks):
    """shutter_wrap code for SHUTTER_WRAP (D-cave tail)."""
    from build_loader import assemble as _asm
    code = _asm(ks, SHUTTER_ASM, SHUTTER_WRAP)
    assert SHUTTER_WRAP + len(code) <= SHUTTER_WRAP_END, \
        f"shutter wrap too big: {len(code)}"
    return code


def shutter_hook_patch(ks):
    """14B static replacement at SHUTTER_HOOK: ldr pc,[pc,#6],
    3 nop, ABS32 literal shutter_wrap|1."""
    import struct
    repl = bytes.fromhex("dff806f0") + b"\x00\xbf" * 3 + \
        struct.pack("<I", SHUTTER_WRAP | 1)
    assert len(repl) == len(SHUTTER_HOOK_OLD) == 14
    return repl


def check_shutter_branches(code):
    """Direct branches stay inside the wrapper (blx only)."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, SHUTTER_WRAP):
        if insn.mnemonic.startswith("b") and \
                insn.mnemonic not in ("blx", "bx", "bic",
                                      "bics") and \
                insn.op_str.startswith("#"):
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert SHUTTER_WRAP <= tgt < \
                SHUTTER_WRAP + len(code), \
                f"shutter {insn.mnemonic} {insn.address:#x}" \
                f"->{tgt:#x}"


def check_branches(code, publish):
    from build_loader import check_branches as _cb
    # Exclude the 12B literal pool at the end from the
    # disassembly (data, never executed).
    pool_off = len(code) - 12
    targets = _cb(code[:pool_off], BASE, "input-host",
                  allowed_bl={MEMCPY}, allow_short=True)
    ext = {t for _a, t in targets
           if not BASE <= t < BASE + len(code)}
    # blx immediate (ARM memcpy) is not in check_branches
    # targets; verify it directly by disassembly
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    blx = [int(i.op_str.split("#")[-1], 16)
           for i in md.disasm(code[:pool_off], BASE)
           if i.mnemonic == "blx" and "#" in i.op_str]
    assert blx == [MEMCPY], [hex(t) for t in blx]
    assert ext == {RESUME}, \
        f"input host external targets {sorted(map(hex, ext))}"
    assert BASE < publish < BASE + len(code)


PAIR_ASM = f"""
ask:
    push {{lr}}
    mov r2, r0
    movw r3, #{(TABLE + 8) & 0xFFFF:#x}
    movt r3, #{(TABLE + 8) >> 16:#x}
    ldr r0, [r3, #4]
    ldr r3, [r3]
    cbz r3, ask_no
    blx r3
    pop {{pc}}
ask_no:
    movs r0, #0
    pop {{pc}}
pair_down:
    movs r1, #1
    b pair_common
pair_up:
    movs r1, #0
pair_common:
    push {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    ldr r0, [r0]
    movw r1, #{FULL_PAIR_WORD0:#x}
    cmp r0, r1
    bne.w pair_stock
    mov r0, r5
    movs r1, #1
    bl ask
    cmp r0, #0
    beq.w pair_stock
    mov r0, r5
    pop {{r4, r5, pc}}
pair_stock:
    cmp r5, #0
    beq.w pair_up_stock
    mov r0, r4
    pop {{r4, r5, lr}}
    push {{r4, r5, r6, lr}}
    movs r6, #0
    b.w #{PAIR_DOWN_RESUME:#x}
pair_up_stock:
    mov r0, r4
    pop {{r4, r5, lr}}
    ldr r1, [r0, #4]
    cbz r1, pair_up_pub
    b.w #{PAIR_UP_DIRECT:#x}
pair_up_pub:
    b.w #{PAIR_UP_PUBLISH:#x}
"""

EVENT_ASM = f"""
event_wrap:
    push {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    cmp r0, #{EVENT_DOWN:#x}
    bne ev_upchk
    cbz r5, ev_stock
    ldrh r0, [r5]
    movw r1, #{FULL_PAIR_WORD0:#x}
    cmp r0, r1
    bne ev_stock
    movs r0, #1
    b ev_ask
ev_upchk:
    cmp r0, #{EVENT_UP:#x}
    bne ev_stock
    movs r0, #0
ev_ask:
    movs r1, #2
    bl #{ASK:#x}
    cmp r0, #0
    bne ev_eaten
ev_stock:
    mov r0, r4
    mov r1, r5
    pop {{r4, r5, lr}}
    push.w {{r4, r5, r6, r7, r8, lr}}
    b.w #{EVENT_RESUME:#x}
ev_eaten:
    pop {{r4, r5, pc}}
"""


def assemble_pair(ks):
    """(code, pair_down, pair_up); ask at PAIR_WRAP."""
    from build_loader import assemble as _asm
    code = _asm(ks, PAIR_ASM, PAIR_WRAP)
    assert PAIR_WRAP + len(code) <= PAIR_WRAP_END, \
        f"pair wrap too big: {len(code)}"
    # ask fragment alone (label-free size measure: replace
    # the cbz label target with a same-size nop is not
    # possible; assemble ask text up to pair_down instead)
    ask_text = PAIR_ASM.split("pair_down:")[0]
    ask = _asm(ks, ask_text, PAIR_WRAP)
    down = PAIR_WRAP + len(ask)
    up = down + 4  # movs r1,#1 (2B) + b pair_common (2B)
    assert code[len(ask):len(ask) + 2] != b"\x00\x00"
    return code, down, up


def assemble_event(ks):
    from build_loader import assemble as _asm
    code = _asm(ks, EVENT_ASM, EVENT_WRAP)
    assert EVENT_WRAP + len(code) <= EVENT_WRAP_END, \
        f"event wrap too big: {len(code)}"
    return code


CAP_ASM = f"""
cap_wrap:
    push {{r0, r1, lr}}
    movs r0, #1
    movs r1, #4
    bl #{ASK:#x}
    cmp r0, #0
    bne cap_eaten
    pop {{r0, r1, lr}}
    push.w {{r4, r5, r6, r7, r8, sb, sl, fp, lr}}
    b.w #{CAP_RESUME:#x}
cap_eaten:
    pop {{r0, r1, lr}}
    movs r0, #30
    bx lr
"""


def assemble_cap(ks):
    from build_loader import assemble as _asm
    code = _asm(ks, CAP_ASM, CAP_WRAP)
    assert CAP_WRAP + len(code) <= CAP_WRAP_END, \
        f"cap wrap too big: {len(code)}"
    # replayed push.w must be byte-identical to stock
    assert CAP_HOOK_OLD in code, code.hex()
    return code


def bw_patch(ks, hook, target):
    """4B b.w hook -> target (whole covered insns)."""
    from build_loader import assemble as _asm
    repl = _asm(ks, f"b.w #{target:#x}\n", hook)
    assert len(repl) == 4, repl.hex()
    return repl


def check_wrap_branches(code, base, allowed):
    """Direct branches land in-wrapper or in `allowed`."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, base):
        if insn.mnemonic.startswith("b") and \
                insn.mnemonic not in ("blx", "bx", "bic",
                                      "bics") and \
                "#" in insn.op_str:
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert base <= tgt < base + len(code) \
                or tgt in allowed, \
                f"wrap {insn.mnemonic} {insn.address:#x}" \
                f"->{tgt:#x}"
