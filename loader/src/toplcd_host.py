#!/usr/bin/env python3
"""Top-LCD (shoulder display) host static in loader EG B cave.

Lives immediately after the menu host (menu_host.py, unchanged) at
TOP_BASE = HOST_BASE + 0xa00, executes in place.  Gives card modules
a single-owner shutter-field entry on the shoulder display plus
exposure start/end/safety event dispatch, and fixes the slow-shutter
top-LCD readout (stock showed 30" for ext 60..900" because the digit
quad table is indexed by the stock shutter index, not the display
string table; see loader-research/toplcd.md).

Channel (toplcd-reverse.md): EG display manager builds the shutter
field into state struct 0xc18fb2e2 (+7 mode, +8 type, +9..+12 digit
slots d0..d3, +13 decimal point); the EXMCU channel-8 tag-4
serializer 0x10234fe8 expands it into a 112 B snapshot for the
companion MCU.  Digit domain: 0-9, 0xff blank, 11 = '"' in the
rightmost slot only; 10 or a misplaced 11 crashes the companion
renderer (NULL glyph), so every value is validated here before it
can reach the state struct.

Send path (2026-12-14, WL route + consumer): set_digits/
release/refresh save the value, set the host dirty flag and
notify via event_set(0xc2521a14, mask 4).  Mask 4 wakes the
stock display task (consumer 0x1042d3fe), whose bit-2 handler
only applies changed DSIDs -- with no DSID change it neither
rebuilds the shutter field nor sends, which froze the real
10" countdown at 9.9 -> 0.1 (only exposure start/end DSID
traffic carried frames).  WL's missing half is a consumer
hook at the dispatch tail 0x1042d53a (their CDM #11/#10):
when dirty and the manager gate words 0xc18fb1e8/ec are zero,
call the stock build (mode byte [0xc18fb2bc]; our build hook
overrides the digits), clear dirty, and if the build reports
dirty set the consumer send flag [sp+0x18] + 0xc18fb0fc so
the stock tail sends the snapshot.  Direct EXMCU sends per
tick are still avoided (16-node class-1 queue flood).
Arbitration against stock rebuilds is the build-function
hook at 0x1053b092: after the stock build, an active owner's
digits (or, with no owner, the slow ext tier seconds from
slow_current_tier(), 1..10) are written back over a visible
stock shutter field (mode 1/3, type 0), so a stock rebuild/send
can never flush the countdown away.  Worst-case race with a
concurrent stock send is one mixed frame of individually legal
digit values.

Power latch (2026-12-14 rewrite, toplcd-latch-design.md): a
hidden stock build (mode 0, T1) or a safety event arriving
while the field is already hidden (T2) latches the host
(ST_LATCH bit0), clears owner/valid/dirty, writes the hidden
field and forces exactly one hidden snapshot send -- route A
via the consumer tail when in the consumer (bit9), route B by
direct mgr_send 0x103d4374 from build/safety context when the
gate words are zero, otherwise pending in ST_FORCE (bit0)
for the next consumer pass.  While
latched, acquire/set_digits/refresh/flush are refused and the
consumer only clears dirty / sends the forced hidden frame;
only a stock-origin visible/icon build (not a host rebuild,
bit8) unlatches, in the same build that then re-applies the
owner/ext override.  A host-built visible field while latched
is re-hidden.  Icon builds (mode != 0, type != 0) never latch;
they clear dirty and a valid owner's digits.  There is no
apply-mark flag: DSID tier is the truth, so no intermediate
field suppression is needed.

State: 64 B in the menu host block's spare tail (+0x1080, past the
geometry value boxes; host block is 0x1100).  An earlier design
stashed a malloc pointer in page-0 record word +0x0c -- QEMU menu
regression proved the menu framework writes that word (container
pointer) when the own page is shown, clobbering the cell and then
being clobbered back by re-allocation, which broke page re-entry.
The host block is private malloc the framework never touches past
the published meta; it is derived the same way menu callbacks do
(page-0 meta word +0x28 minus OWN_META_OFF, falling back to the
pre-publish host pointer at +0x24 during finalize) and validated
by the host magic on every use.  Consequence: the API needs the
menu host block, i.e. at least one registered menu row and a
finalize that did not fail; otherwise allocating calls return
ERR_STATE and everything degrades to stock.  SLOW registers
lazily from its menu value/action callbacks (the block exists by
then); package INIT must not rely on the API.

API (AAPCS, Thumb, addresses in loader-manifest.json "toplcd"):
  toplcd_acquire(token)            0 OK / 1 ERR_BUSY / 2 ERR_BAD
                                   / 3 ERR_STATE (no menu host block)
  toplcd_release(token)            0 OK / 1 ERR_NOT_OWNER
                                   (rebuilds stock/ext field + flush)
  toplcd_set_digits(token,packed,dot)
                                   0 OK / 1 ERR_NOT_OWNER
                                   / 2 ERR_BAD_DIGITS (rejected whole,
                                   no state change, no flush)
                                   packed = d0 | d1<<8 | d2<<16 | d3<<24
  toplcd_refresh()                 rebuild + override + flush, no owner
                                   needed; 0 OK / 3 ERR_STATE
                                   (also 3 while power-latched;
                                   acquire 1 / set_digits 1 then)
  toplcd_exp_register(cb,ctx)      0 OK / 1 ERR_BUSY / 2 ERR_BAD
                                   / 3 ERR_STATE; cb(ctx,event),
                                   event 6=start 7=end 15/16=safety
Single owner, first come first served; re-acquire by the owner is
idempotent.  Exposure dispatch also calls the audio host
(sound_host.sound_exp_event) first for every event, so the
shutter sound and the SLOW countdown coexist on the single
hook pair; exp_register itself stays single-registrant (SLOW).
Exposure wrappers always call the stock busy-bit /
state-apply functions with the original argument and return the
stock result (0 for the busy pair); the callback runs after the
stock call and must be light (timestamp + timer arm; display work
belongs in a timer callback).
"""
import struct

import diag_layout

TOP_BASE = 0x10D31240           # menu host 0x10d30840 + 0xa00
TOP_END = 0x10D32C00            # B cave end (menu_host.HOST_END)
TOP_LIMIT = 0x10D3185E          # code must end <= here (tab
                                # icon area follows; 1566 B)
ACQUIRE = TOP_BASE
RELEASE = TOP_BASE + 4
SET_DIGITS = TOP_BASE + 8
REFRESH = TOP_BASE + 12
EXP_REGISTER = TOP_BASE + 16
BUILD_WRAP = TOP_BASE + 20
EXP_START_WRAP = TOP_BASE + 24
EXP_END_WRAP = TOP_BASE + 28
SAFETY_WRAP = TOP_BASE + 32
CONSUMER_WRAP = TOP_BASE + 36
SAFETY2_WRAP = TOP_BASE + 40    # safety #16 (was apply_mark)
BLOCK = TOP_BASE + 44           # tl_block: menu block, published
                                # (+0x28) or pre-finalize (+0x24),
                                # magic-checked; grid_set contract

OWN_PAGE_OBJ = 0xC18335A4       # page-0 record (menu_host)
HOST_MAGIC = 0x5A364853         # 'Z6HS' menu host block magic
OWN_META_OFF = 0x9C0            # meta offset in host block
TOP_STATE_OFF = 0x1080          # spare tail: past geometry boxes
                                # (0x1058 + 5*8), block size 0x1100
DISPLAY_STATE = 0xC18FB2E2
STATE_MAGIC = 0x5A36544C        # 'Z6TL'
STATE_SIZE = 64
# state block offsets
ST_MAGIC, ST_OWNER, ST_PACKED, ST_VALID_DOT = 0, 4, 8, 12
ST_LAST_CTX, ST_EXP_CB, ST_EXP_CTX = 16, 20, 24
# +28/+32/+36/+40 spare (were write-only flush/build/ext
# counters, removed in the clean release; layout preserved)
ST_DIRTY = 44
ST_FORCE = 48                   # bit0 hidden frame pending
                                # (bits 1+ spare, stay zero;
                                # +52 spare)
ST_LATCH = 56                   # bit0 power latch, bit8
                                # in_host_build, bit9 in_consumer;
                                # bit0 often tested via lsrs #1
                                # carry (bcs/bcc) and internal
                                # push/pop/b use short encodings
                                # to fit TOP_LIMIT (entry stubs
                                # and conditional branches .w)
ST_TAIL_MAGIC = 60

EXMCU_SEND = 0x10058FB4
# Display-manager event notify: mask 4 (bit 2) wakes the stock
# display task; the consumer hook below supplies the rebuild+
# send the stock bit-2 handler does not do on its own.
MGR_EVENT_OBJ = 0xC2521A14
MGR_EVENT_SET = 0x103D427E      # event_set(obj, bit)
STOCK_BUILD = 0x1053B092
STOCK_BUILD_BODY = STOCK_BUILD + 4   # after push.w, replayed in tramp
STOCK_SET_BUSY = 0x1010EFD4
STOCK_CLEAR_BUSY = 0x1010EFE8
STOCK_SAFETY = 0x1017AEE8
SLOW_CURRENT_TIER = 0x1002F10C  # slow host entry +12: 0..10
BUILD_HOOK = STOCK_BUILD
EXP_START_HOOK = 0x1017B626
EXP_END_HOOK = 0x1017B69A
SAFETY_HOOK = 0x100F50D2        # safety #15, stock r0=0
SAFETY2_HOOK = 0x100F511A       # safety #16, stock r0=2
CONSUMER_HOOK = 0x1042D53A      # display-task dispatch tail:
                                # stock ldr r0,[sp,#0x18]; cbz send
CONSUMER_RESUME = 0x1042D542    # after the stock send call
MGR_SEND = 0x103D4374           # stock snapshot send (tail call)
MGR_BASE = 0xC18FB0FC           # +0 send flag, +0xec/+0xf0 gate
                                # words, +0x1c0 mode byte
HOOK_OLD = {
    BUILD_HOOK: bytes.fromhex("2de9f05f"),      # push.w {r4-r8,sb,sl,fp,ip,lr}
    EXP_START_HOOK: bytes.fromhex("93f7d5fc"),  # bl 0x1010efd4
    EXP_END_HOOK: bytes.fromhex("93f7a5fc"),    # bl 0x1010efe8
    SAFETY_HOOK: bytes.fromhex("85f009ff"),     # bl 0x1017aee8
    SAFETY2_HOOK: bytes.fromhex("85f0e5fe"),    # bl 0x1017aee8
    CONSUMER_HOOK: bytes.fromhex("069808b1"),   # ldr r0,[sp,#0x18]; cbz
}
SOUND_EXP_EVENT = 0x10D4980A    # sound_host.EXP_EVENT (asserted
                                # in build_loader; audio host in
                                # B-cave tail, own state check)
ERR_OK, ERR_BUSY, ERR_BAD, ERR_STATE = 0, 1, 2, 3
ERR_NOT_OWNER, ERR_BAD_DIGITS = 1, 2
SLOW_SECS = (60, 90, 120, 180, 240, 300, 480, 600, 720, 900)


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


def _call(reg, addr):
    return _mov(reg, addr | 1) + f"    blx {reg}\n"


def _packed_secs(sec):
    """exttier digits: decimal seconds right-aligned, d3 = '"'."""
    s = str(sec)
    digits = [0xFF] * (3 - len(s)) + [int(c) for c in s] + [11]
    return sum(d << (8 * i) for i, d in enumerate(digits))


def _asm():
    table = ", ".join(f"0x{_packed_secs(s):08x}" for s in SLOW_SECS)
    return f"""
    b.w tl_acquire
    b.w tl_release
    b.w tl_set_digits
    b.w tl_refresh
    b.w tl_exp_register
    b.w tl_build_wrap
    b.w tl_exp_start
    b.w tl_exp_end
    b.w tl_safety
    b.w tl_consumer
    b.w tl_safety2

tl_block:
    @ derive menu host block or 0 (r0-r3 only, no calls)
{_mov('r3', OWN_PAGE_OBJ)}    ldr r0, [r3, #0x28]
    cmp r0, #0
    beq.w tb_w9
    lsr r1, r0, #28
    cmp r1, #0xc
    bne.w tb_w9
    movw r1, #{OWN_META_OFF}
    subs r0, r0, r1
    ldr r1, [r0]
{_mov('r2', HOST_MAGIC)}    cmp r1, r2
    beq.w tb_done
tb_w9:
    ldr r0, [r3, #0x24]
    cmp r0, #0
    beq.w tb_bad
    lsr r1, r0, #28
    cmp r1, #0xc
    bne.w tb_bad
    ldr r1, [r0]
{_mov('r2', HOST_MAGIC)}    cmp r1, r2
    bne.w tb_bad
tb_done:
    bx lr
tb_bad:
    movs r0, #0
    bx lr

tl_state_get:
    push {{r4, lr}}
    bl tl_block
    cmp r0, #0
    beq.w tsg_bad
    movw r1, #{TOP_STATE_OFF}
    adds r0, r0, r1
    ldr r1, [r0]
{_mov('r2', STATE_MAGIC)}    cmp r1, r2
    bne.w tsg_bad
    ldr r1, [r0, #{ST_TAIL_MAGIC}]
    cmp r1, r2
    bne.w tsg_bad
    pop {{r4, pc}}
tsg_bad:
    movs r0, #0
    pop {{r4, pc}}

tl_state_ensure:
    push {{r4, r5, lr}}
    bl tl_block
    cmp r0, #0
    beq.w tse_done
    movw r1, #{TOP_STATE_OFF}
    adds r4, r0, r1
    ldr r1, [r4]
{_mov('r2', STATE_MAGIC)}    cmp r1, r2
    bne.w tse_init
    ldr r1, [r4, #{ST_TAIL_MAGIC}]
    cmp r1, r2
    beq.w tse_have
tse_init:
    movs r1, #0
    movs r2, #{STATE_SIZE}
tse_zero:
    subs r2, #1
    strb r1, [r4, r2]
    cmp r2, #0
    bne.w tse_zero
{_mov('r1', STATE_MAGIC)}    str r1, [r4]
    str r1, [r4, #{ST_TAIL_MAGIC}]
tse_have:
    mov r0, r4
tse_done:
    pop {{r4, r5, pc}}

tl_validate:
    push {{r4, r5, lr}}
    mov r4, r0
    cmp r1, #1
    bhi.w tv_bad
    movs r5, #0
tv_loop:
    lsr r2, r4, r5
    uxtb r2, r2
    cmp r2, #9
    bls.w tv_next
    cmp r2, #0xff
    beq.w tv_next
    cmp r5, #24
    bne.w tv_bad
    cmp r2, #11
    bne.w tv_bad
tv_next:
    adds r5, #8
    cmp r5, #32
    blo.w tv_loop
    movs r0, #0
    pop {{r4, r5, pc}}
tv_bad:
    movs r0, #1
    pop {{r4, r5, pc}}

tl_disp:
    @ r2 = DISPLAY_STATE (clobbers r2 only)
{_mov('r2', DISPLAY_STATE)}    bx lr

tl_mgr_gates:
    @ r0 = manager gate words OR, r2 = MGR_BASE
{_mov('r2', MGR_BASE)}    ldr r0, [r2, #0xec]
    ldr r1, [r2, #0xf0]
    orrs r0, r0, r1
    bx lr

tl_event4:
    @ event_set(MGR_EVENT_OBJ, 4) tail; result in r0
{_mov('r0', MGR_EVENT_OBJ)}    movs r1, #4
{_mov('r3', MGR_EVENT_SET | 1)}    bx r3

tl_send:
    @ mgr_send() tail (stock snapshot send, no args)
{_mov('r3', MGR_SEND | 1)}    bx r3

tl_write_digits:
    push {{lr}}
    bl tl_disp
    movs r3, #1
    strb r3, [r2, #7]
    movs r3, #0
    strb r3, [r2, #8]
    strb r0, [r2, #9]
    lsr r3, r0, #8
    strb r3, [r2, #10]
    lsr r3, r0, #16
    strb r3, [r2, #11]
    lsr r3, r0, #24
    strb r3, [r2, #12]
    strb r1, [r2, #13]
    pop {{pc}}

tl_write_hidden:
    @ legal hidden shutter field: mode/type/dot 0, slots blank;
    @ other snapshot fields keep their stock contents
    push {{lr}}
    bl tl_disp
    movs r0, #0
    strb r0, [r2, #7]
    strb r0, [r2, #8]
    strb r0, [r2, #13]
    movs r0, #0xff
    strb r0, [r2, #9]
    strb r0, [r2, #10]
    strb r0, [r2, #11]
    strb r0, [r2, #12]
    pop {{pc}}

tl_latch:
    @ r0 = state; idempotent power latch (design 2.2/2.3).
    @ Clears owner/valid/dirty, hides the field, forces one
    @ hidden snapshot: route A (in_consumer: leave ST_FORCE
    @ pending for the consumer tail), route B (gates zero:
    @ direct mgr_send now), else pending + wake consumer.
    push {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #{ST_LATCH}]
    tst r0, #1
    bne.w tla_done
    adds r0, #1
    str r0, [r4, #{ST_LATCH}]
    movs r0, #0
    str r0, [r4, #{ST_OWNER}]
    str r0, [r4, #{ST_VALID_DOT}]
    str r0, [r4, #{ST_DIRTY}]
    dmb sy
    bl tl_write_hidden
    ldr r0, [r4, #{ST_FORCE}]
    orr r0, r0, #1
    str r0, [r4, #{ST_FORCE}]
    ldr r0, [r4, #{ST_LATCH}]
    lsrs r0, r0, #10
    bcs.w tla_done
    bl tl_mgr_gates
    cmp r0, #0
    bne.w tla_wake
    movs r0, #1
    str r0, [r2]
    ldr r0, [r4, #{ST_FORCE}]
    subs r0, #1
    str r0, [r4, #{ST_FORCE}]
    bl tl_send
    b tla_done
tla_wake:
    bl tl_event4
tla_done:
    pop {{r4, pc}}

tl_flush:
    @ latch guard: never dirty/event while power-latched
    ldr r1, [r0, #{ST_LATCH}]
    lsrs r1, r1, #1
    bcc.w tf_go
    bx lr
tf_go:
    @ notify stock display manager (coalesced by event flag);
    @ never direct-send: 10 Hz direct sends fill the 16-node
    @ class-1 EXMCU queue, drops are silent and queued frames
    @ alias one static payload buffer (countdown froze on
    @ camera).  Digits are already in DISPLAY_STATE + host
    @ saved value; the manager rebuild applies our override.
    push {{r4, lr}}
    mov r4, r0
    movs r1, #1
    str r1, [r4, #{ST_DIRTY}]
    dmb sy
    bl tl_event4
tf_done:
    pop {{r4, pc}}

tl_apply_override:
    @ r0 = state or 0; returns 1 if digits written.  Visible
    @ shutter field only (mode 1/3, type 0): owner digits win,
    @ else slow tier seconds.  Hidden field latches (defense;
    @ build_wrap normally intercepts it first).  Icon field
    @ (mode != 0, not visible shutter) never latches: clear
    @ dirty and a valid owner's digits so no consumer rebuild
    @ overwrites the icon.  Latched: write nothing (build_wrap
    @ unlatches stock builds / re-hides host builds first).
    push {{r4, r5, lr}}
    mov r4, r0
    cmp r4, #0
    beq.w tao_classify
    ldr r0, [r4, #{ST_LATCH}]
    lsrs r0, r0, #1
    bcs.w tao_no
tao_classify:
    bl tl_disp
    ldrb r0, [r2, #7]
    cmp r0, #0
    beq.w tao_hidden
    cmp r0, #1
    beq.w tao_mode_ok
    cmp r0, #3
    bne.w tao_icon
tao_mode_ok:
    ldrb r0, [r2, #8]
    cmp r0, #0
    bne.w tao_icon
    cmp r4, #0
    beq.w tao_ext
    ldr r0, [r4, #{ST_OWNER}]
    cmp r0, #0
    beq.w tao_ext
    ldrb r0, [r4, #{ST_VALID_DOT}]
    cmp r0, #0
    beq.w tao_ext
    ldr r0, [r4, #{ST_PACKED}]
    ldrb r1, [r4, #{ST_VALID_DOT + 1}]
    bl tl_write_digits
    movs r0, #1
    pop {{r4, r5, pc}}
tao_hidden:
    cmp r4, #0
    beq.w tao_no
    mov r0, r4
    bl tl_latch
    b tao_no
tao_icon:
    cmp r4, #0
    beq.w tao_no
    movs r0, #0
    str r0, [r4, #{ST_DIRTY}]
    ldrb r0, [r4, #{ST_VALID_DOT}]
    cmp r0, #0
    beq.w tao_no
    movs r0, #0
    str r0, [r4, #{ST_OWNER}]
    str r0, [r4, #{ST_VALID_DOT}]
    b tao_no
tao_ext:
    @ no valid owner: slow tier is the truth (DSID); tier
    @ 1..10 renders its seconds, tier 0 leaves stock alone
    @ (a legit 25"/30" is untouched, no field-shape match)
{_call('r3', SLOW_CURRENT_TIER)}    cmp r0, #10
    bhi.w tao_no
    cmp r0, #0
    beq.w tao_no
    mov r5, r0
    adr.w r0, tl_secs_table
    subs r5, #1
    ldr r0, [r0, r5, lsl #2]
    movs r1, #0
    bl tl_write_digits
tao_yes:
    movs r0, #1
    pop {{r4, r5, pc}}
tao_no:
    movs r0, #0
    pop {{r4, r5, pc}}

tl_rebuild_flush:
    @ host rebuild (release/refresh): in_host_build marks the
    @ build as ours, so a visible result while latched is
    @ re-hidden and never unlatches; flush is latch-guarded.
    push {{r4, lr}}
    mov r4, r0
    cmp r4, #0
    beq.w trf_done
    ldr r0, [r4, #{ST_LATCH}]
    tst r0, #1
    bne.w trf_done
    orr r0, r0, #0x100
    str r0, [r4, #{ST_LATCH}]
    ldr r0, [r4, #{ST_LAST_CTX}]
    cmp r0, #0
    beq.w trf_override
    bl tl_build_wrap
    b trf_clear
trf_override:
    mov r0, r4
    bl tl_apply_override
trf_clear:
    ldr r0, [r4, #{ST_LATCH}]
    bic r0, r0, #0x100
    str r0, [r4, #{ST_LATCH}]
    mov r0, r4
    bl tl_flush
trf_done:
    movs r0, #0
    pop {{r4, pc}}

tl_stock_build:
    push.w {{r4, r5, r6, r7, r8, sb, sl, fp, ip, lr}}
    b.w #{STOCK_BUILD_BODY:#x}

tl_build_wrap:
    @ stock build, then classify (design 2.4/2.5): hidden
    @ (mode 0) latches T1 and returns the stock dirty flag
    @ (stock caller's send, if any, carries the hidden
    @ field); visible/icon while latched unlatches only for
    @ a stock-origin build, a host build is re-hidden and
    @ returns 0; otherwise owner/ext override as usual.
    push {{r4, r5, r6, lr}}
    mov r6, r0
    bl tl_stock_build
    mov r5, r0
    bl tl_state_get
    mov r4, r0
    cmp r0, #0
    beq.w tbw_override
    str r6, [r4, #{ST_LAST_CTX}]
    bl tl_disp
    ldrb r0, [r2, #7]
    cmp r0, #0
    beq.w tbw_hidden
    ldr r0, [r4, #{ST_LATCH}]
    tst r0, #1
    beq.w tbw_override
    tst r0, #0x100
    bne.w tbw_rehide
    subs r0, #1
    str r0, [r4, #{ST_LATCH}]
    b tbw_override
tbw_hidden:
    mov r0, r4
    bl tl_latch
    mov r0, r5
    pop {{r4, r5, r6, pc}}
tbw_rehide:
    bl tl_write_hidden
    movs r0, #0
    pop {{r4, r5, r6, pc}}
tbw_override:
    mov r0, r4
    bl tl_apply_override
    cmp r0, #0
    beq.w tbw_done
    movs r5, #1
tbw_done:
    mov r0, r5
    pop {{r4, r5, r6, pc}}

tl_acquire:
    push {{r4, r5, lr}}
    mov r4, r0
    cmp r4, #0
    beq.w ta_bad
    bl tl_state_ensure
    cmp r0, #0
    beq.w ta_state_err
    mov r5, r0
    ldr r0, [r5, #{ST_LATCH}]
    lsrs r0, r0, #1
    bcs.w ta_busy
    ldr r0, [r5, #{ST_OWNER}]
    cmp r0, #0
    beq.w ta_take
    cmp r0, r4
    beq.w ta_ok
ta_busy:
    movs r0, #{ERR_BUSY}
    pop {{r4, r5, pc}}
ta_take:
    str r4, [r5, #{ST_OWNER}]
    movs r0, #0
    str r0, [r5, #{ST_VALID_DOT}]
ta_ok:
    movs r0, #0
    pop {{r4, r5, pc}}
ta_bad:
    movs r0, #{ERR_BAD}
    pop {{r4, r5, pc}}
ta_state_err:
    movs r0, #{ERR_STATE}
    pop {{r4, r5, pc}}

tl_release:
    push {{r4, r5, lr}}
    mov r4, r0
    bl tl_state_get
    cmp r0, #0
    beq.w tr_not_owner
    mov r5, r0
    ldr r0, [r5, #{ST_OWNER}]
    cmp r0, r4
    bne.w tr_not_owner
    cmp r4, #0
    beq.w tr_not_owner
    movs r0, #0
    str r0, [r5, #{ST_OWNER}]
    str r0, [r5, #{ST_VALID_DOT}]
    mov r0, r5
    bl tl_rebuild_flush
    movs r0, #0
    pop {{r4, r5, pc}}
tr_not_owner:
    movs r0, #{ERR_NOT_OWNER}
    pop {{r4, r5, pc}}

tl_set_digits:
    push {{r4, r5, r6, r7, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl tl_state_get
    cmp r0, #0
    beq.w tsd_not_owner
    mov r7, r0
    ldr r0, [r7, #{ST_LATCH}]
    lsrs r0, r0, #1
    bcs.w tsd_not_owner
    ldr r0, [r7, #{ST_OWNER}]
    cmp r0, r4
    bne.w tsd_not_owner
    cmp r4, #0
    beq.w tsd_not_owner
    mov r0, r5
    mov r1, r6
    bl tl_validate
    cmp r0, #0
    bne.w tsd_bad_digits
    str r5, [r7, #{ST_PACKED}]
    movs r0, #1
    strb r0, [r7, #{ST_VALID_DOT}]
    strb r6, [r7, #{ST_VALID_DOT + 1}]
    mov r0, r5
    mov r1, r6
    bl tl_write_digits
    mov r0, r7
    bl tl_flush
    movs r0, #0
    pop {{r4, r5, r6, r7, pc}}
tsd_not_owner:
    movs r0, #{ERR_NOT_OWNER}
    pop {{r4, r5, r6, r7, pc}}
tsd_bad_digits:
    movs r0, #{ERR_BAD_DIGITS}
    pop {{r4, r5, r6, r7, pc}}

tl_refresh:
    push {{r4, lr}}
    bl tl_state_ensure
    cmp r0, #0
    beq.w trf_state_err
    mov r4, r0
    ldr r0, [r4, #{ST_LATCH}]
    lsrs r0, r0, #1
    bcs.w trf_state_err
    mov r0, r4
    bl tl_rebuild_flush
    movs r0, #0
    pop {{r4, pc}}
trf_state_err:
    movs r0, #{ERR_STATE}
    pop {{r4, pc}}

tl_exp_register:
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    cmp r4, #0
    beq.w ter_bad
    bl tl_state_ensure
    cmp r0, #0
    beq.w ter_state_err
    mov r6, r0
    ldr r0, [r6, #{ST_EXP_CB}]
    cmp r0, #0
    beq.w ter_take
    cmp r0, r4
    bne.w ter_busy
    ldr r0, [r6, #{ST_EXP_CTX}]
    cmp r0, r5
    bne.w ter_busy
    movs r0, #0
    pop {{r4, r5, r6, pc}}
ter_take:
    str r4, [r6, #{ST_EXP_CB}]
    str r5, [r6, #{ST_EXP_CTX}]
    movs r0, #0
    pop {{r4, r5, r6, pc}}
ter_busy:
    movs r0, #{ERR_BUSY}
    pop {{r4, r5, r6, pc}}
ter_bad:
    movs r0, #{ERR_BAD}
    pop {{r4, r5, r6, pc}}
ter_state_err:
    movs r0, #{ERR_STATE}
    pop {{r4, r5, r6, pc}}

tl_exp_dispatch:
    push {{r4, r5, lr}}
    mov r4, r0
    @ audio host first (trigger latency), then the registered
    @ SLOW callback; sound_exp_event is a no-op without state
    mov r0, r4
    bl #{diag_layout.EXP_SNAPSHOT_FRAG:#x}
    bl tl_state_get
    cmp r0, #0
    beq.w ted_done
    ldr r5, [r0, #{ST_EXP_CB}]
    cmp r5, #0
    beq.w ted_done
    ldr r0, [r0, #{ST_EXP_CTX}]
    mov r1, r4
    blx r5
ted_done:
    pop {{r4, r5, pc}}

tl_exp_start:
    push {{lr}}
{_call('r3', STOCK_SET_BUSY)}    movs r0, #6
    b tl_exp_tail
tl_exp_end:
    push {{lr}}
{_call('r3', STOCK_CLEAR_BUSY)}    movs r0, #7
tl_exp_tail:
    bl tl_exp_dispatch
    movs r0, #0
    pop {{pc}}

tl_safety:
    push {{r4, r5, lr}}
    mov r4, r0
    movs r5, #15
    b tls_common
tl_safety2:
    push {{r4, r5, lr}}
    mov r4, r0
    movs r5, #16
tls_common:
    @ stock state-apply first (original r0: 0 for #15, 2 for
    @ #16), then dispatch event 15/16 (audio first inside),
    @ then T2: field already hidden -> latch + forced hidden
    @ frame.  Visible field: no latch (normal exposure end /
    @ mid-exposure safety must not blank the ext readout);
    @ SLOW's unconditional release in the callback may itself
    @ rebuild hidden, which latches via T1 before this check.
    mov r0, r4
{_call('r3', STOCK_SAFETY)}    mov r4, r0
    mov r0, r5
    bl tl_exp_dispatch
    bl tl_state_get
    cmp r0, #0
    beq.w tls_done
    bl tl_disp
    ldrb r1, [r2, #7]
    cmp r1, #0
    bne.w tls_done
    bl tl_latch
tls_done:
    mov r0, r4
    pop {{r4, r5, pc}}

tl_consumer:
    @ entered by b.w from CONSUMER_HOOK, sp/lr are the stock
    @ display-task consumer's; displaced stock tail replayed
    @ at the end, then resume at CONSUMER_RESUME.  Unlatched:
    @ dirty + gates zero -> host rebuild (in_host_build +
    @ in_consumer) and send flag if the build is dirty.
    @ Latched (incl. latch taken during that rebuild): clear
    @ dirty, never rebuild, send the forced hidden frame
    @ once via the stock tail when gates are zero (route A);
    @ gates nonzero keeps ST_FORCE pending for a later pass.
    push {{r4, r5, r6, r7, lr}}
    add r6, sp, #20
    bl tl_state_get
    cmp r0, #0
    beq.w tcon_done
    mov r4, r0
    ldr r0, [r4, #{ST_LATCH}]
    lsrs r0, r0, #1
    bcs.w tcon_latched
    ldr r0, [r4, #{ST_DIRTY}]
    cmp r0, #0
    beq.w tcon_done
    bl tl_mgr_gates
    cmp r0, #0
    bne.w tcon_done
    mov r5, r2
    @ clear dirty BEFORE the build: a notify landing during
    @ the build (dial step) re-dirties + re-events, so the
    @ next consumer pass rebuilds with the new tier instead
    @ of the notify being cleared unseen (lost-notify race;
    @ countdown re-notifies per tick, dial notify is one-shot)
    movs r1, #0
    str r1, [r4, #{ST_DIRTY}]
    ldr r0, [r4, #{ST_LATCH}]
    orr r0, r0, #0x300
    str r0, [r4, #{ST_LATCH}]
    ldrb.w r0, [r5, #0x1c0]
    bl tl_build_wrap
    mov r7, r0
    ldr r0, [r4, #{ST_LATCH}]
    bic r0, r0, #0x300
    str r0, [r4, #{ST_LATCH}]
    lsrs r0, r0, #1
    bcs.w tcon_latched
    cmp r7, #0
    beq.w tcon_done
    movs r0, #1
    str r0, [r6, #0x18]
    str r0, [r5]
    b tcon_done
tcon_latched:
    movs r0, #0
    str r0, [r4, #{ST_DIRTY}]
    ldr r0, [r4, #{ST_FORCE}]
    lsrs r0, r0, #1
    bcc.w tcon_done
    bl tl_mgr_gates
    cmp r0, #0
    bne.w tcon_done
    ldr r0, [r4, #{ST_FORCE}]
    subs r0, #1
    str r0, [r4, #{ST_FORCE}]
    movs r0, #1
    str r0, [r6, #0x18]
    str r0, [r2]
tcon_done:
    pop {{r4, r5, r6, r7, lr}}
    ldr r0, [sp, #0x18]
    cmp r0, #0
    beq.w tcon_resume
    bl tl_send
tcon_resume:
    b.w #{CONSUMER_RESUME:#x}

    .balign 4
tl_secs_table:
    .word {table}
"""


def assemble_host(ks):
    code, _ = ks.asm(_asm(), addr=TOP_BASE)
    code = bytes(code)
    assert TOP_BASE + len(code) <= TOP_LIMIT, len(code)
    return code


def check_host_branches(code):
    """Conditional branches .w; direct b/bl targets inside the host
    or the one stock-build body jump; blx only to stock APIs."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, TOP_BASE):
        mn = insn.mnemonic
        if mn.startswith("b") and mn not in ("bl", "blx", "bx", "bic"):
            if mn not in ("b", "b.w") and insn.size != 4:
                raise AssertionError(
                    f"toplcd host short conditional branch "
                    f"{insn.address:#x} {mn}")
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert TOP_BASE <= tgt < TOP_BASE + len(code) or \
                tgt in (STOCK_BUILD_BODY, CONSUMER_RESUME), \
                f"toplcd host branch {insn.address:#x}->{tgt:#x}"
        if mn == "bl":
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert TOP_BASE <= tgt < TOP_BASE + len(code) or \
                tgt == diag_layout.EXP_SNAPSHOT_FRAG, \
                f"toplcd host bl {insn.address:#x}->{tgt:#x}"


def label_addrs(ks):
    """Internal label addresses (build asserts tl_state_get/tl_flush)."""
    import re
    asm = _asm()
    labels = re.findall(r"^([A-Za-z_]\w*):", asm, re.M)
    tagged, _ = ks.asm(asm + "\n.word " + ",".join(labels) + "\n",
                       addr=TOP_BASE)
    tagged = bytes(tagged)
    code = assemble_host(ks)
    assert tagged[:len(code)] == code
    tail = tagged[len(tagged) - 4 * len(labels):]
    return dict(zip(labels,
                    struct.unpack(f"<{len(labels)}I", tail)))
