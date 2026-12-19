#!/usr/bin/env python3
"""Live-view grey-frame host (2026-12-18, lvframe-api.md).

The recognition engine's grey plane (384x256 stills, 384x216
video, ~30 jobs/s) is only reachable synchronously inside a
recognition job: the job is allocated per frame, and the
frame reference is held only until the job completes.  A
camera probe proved the hook on real hardware (six segments,
30.1-30.2 jobs/s, zero validation or recheck failures, real
images in stills/MF/single-point/portrait/video); this host
turns that proven hook into a package API.  Evidence and the
full contract are in loader-research/lvframe-{A..E,api}.md
(research workspace, not this repository).

Shape, and why:

  * No static firmware hook and no timer.  The seven
    recognition stage tables (ids 0x200..0x206) hold their
    associate-stage function pointer in RAM, the executor
    re-reads it for every job, and nothing in stock rewrites
    the slots.  lv_acquire swaps the seven RAM slots to one
    host entry after validating every stock value plus the
    stock prologue; lv_release restores them.  With no
    consumer the slots are stock and the cost is exactly
    zero.  The hook always tail-calls the stock associate
    function and returns its value unchanged (0 continue /
    2 restart table / other retry stage -- inventing a
    return value is forbidden).
  * Single consumer, fail-closed.  One token owns the
    stream; a second acquire gets ERR_BUSY.  Two buffers
    are supplied by the package (the host allocates
    nothing): the hook copies into the buffer the consumer
    is not holding, so a claimed frame is never overwritten
    and a slow consumer only loses intermediate frames.
  * Copy in the hook, throttled, never a borrowed pointer.
    The grey plane is recycled by stock as soon as the job
    ends, so "copy the latest on request" is not an option:
    outside the job there is no validated frame to copy.
    The consumer picks a point-sample step (1/2/4) and a
    job divider (1..30) at acquire.  Full step 1 is 98 KiB
    per copy; the current sole consumer (AF motion
    differencing) uses step 4 at divider 1, 6144 B per frame
    at about 30/s, for the reasons in af_motion.c.inc.  If a copy
    ever made the job overrun, stock itself drops the next
    frame (the frame owner is exclusive; frames are dropped,
    not queued), so the failure mode is a lower recognition
    rate, not a hang.  The hook does no I/O, no allocation,
    no stock API call except the menu-block derivation, and
    never waits: a contended lock drops the frame.
  * Validation is the probe's chain verbatim, including the
    post-copy recheck (owner, sequence, back-reference, job
    image pointer, reference bit).  A frame that fails any
    check is dropped and counted, never published.
  * Cross-core: the probe measured the hook on MPIDR ...f01
    and its timer/worker on ...f00, with direct grey-plane
    reads correct (bright/dark/real image) and no invalidate.
    This host keeps the probe's maintenance (DCCMVAC clean
    of written slots, barriers) and additionally cleans the
    copied buffer before publishing.  Pure DCIMVAC is never
    used.

Placement: G cave, a stock-zero language-text padding gap of
the D/E/F class (identical 16B text tail before it, language
descriptor text-end word at the gap start and next-table-4
word in the same array; the other aligned words pointing in
are two PNG IDAT coincidences, one Wi-Fi blob word and one
monotonic u16-pair table word -- asserted exact in
build_loader.py).  Already inside the edit-forbidden span.
The last word stays zero (pointed at).  Camera status: AF
motion-difference auto capture has shot real groups, so this
cave and the frame copy path have run on hardware in that
mode; there has been no separate instrumented acceptance,
and per-mode / frame-rate impact is not item-by-item
confirmed.

State: menu-block spare 9256..9415 (after the sound power-pop
diagnostic words, before the retired getter counters; no
other firmware writer).  The block is malloc'd and zeroed by
menu_register, so no menu block means ERR_STATE and stock
behaviour.  Packages must acquire lazily (menu action or
later), never in INIT.

API (AAPCS Thumb, addresses in loader-manifest.json;
0 OK / 1 ERR_BUSY / 2 ERR_BAD / 3 ERR_STATE):

  lv_acquire(cfg)   cfg 32B: size_version (32|1<<16), token,
                    buf0, buf1, cap, step, divider, reserved
  lv_release(token)
  lv_frame(token, out)  claim latest; out 52B (see META)
  lv_frame_done(token)  return the claimed buffer
  lv_stats(token, out)  out 32B counters, lock-free read
  lv_version() -> 1
"""
import menu_host

G_CAVE_BASE = 0x11210C76     # stock-zero language padding gap
G_CAVE_END = 0x11211570      # next language offset table
BASE = 0x11210C80            # code start (10B zero head margin)
END = G_CAVE_END - 4         # last word stays zero (pointed at)
ACQUIRE = BASE
RELEASE = BASE + 4
FRAME = BASE + 8
FRAME_DONE = BASE + 12
STATS = BASE + 16
VERSION = BASE + 20
HOOK = BASE + 24             # RAM-slot entry (all seven slots)

STATE_OFF = 9256             # menu block spare (see docstring)
STATE_SIZE = 160
assert STATE_OFF + STATE_SIZE <= 9428
# state words
(S_TOKEN, S_ACTIVE, S_BUSY, S_BUF0, S_BUF1, S_CAP, S_STEP,
 S_DIV, S_PHASE, S_HELD, S_READY, S_GEN, S_DIMS, S_ENTRIES,
 S_COPIED, S_DROP_BUSY, S_INVALID, S_DROP_OTHER) = \
    range(0, 72, 4)
S_META = 72
META_BYTES = 44              # per buffer, layout below
assert S_META + 2 * META_BYTES == STATE_SIZE
# meta words (stored; lv_frame out = size_version + meta + buf):
# +0 seq, +4 job timestamp (job+0x90, ~33369/frame, unit
# unknown), +8 engine id 0x200..0x206, +12 w|h<<16,
# +16 out_w|out_h<<16, +20 step|display<<8|stride<<16,
# +24 stage flags (job+0x1c), +28 job+0x1b4 (3 = portrait),
# +32 job+0x1bc (2 = video), +36 generation,
# +40 candidate count (job+0x1c0)
CFG_BYTES = 32
OUT_BYTES = 52
STATS_BYTES = 32

SLOTS = (0xC18BA410, 0xC18BA8F8, 0xC18BB74C, 0xC18BB010,
         0xC18BBD28, 0xC18BC94C, 0xC18BC210)
DESCS = (0xC18BA89C, 0xC18BAFB4, 0xC18BBCCC, 0xC18BB6CC,
         0xC18BC1B4, 0xC18BCECC, 0xC18BC8CC)
STOCK_FN = 0x100B9469        # stock associate (Thumb)
STOCK_CODE = 0x100B9468
PROLOGUE = 0x6841B510        # push {r4,lr}; ldr r1,[r0,#4]
OWNER = 0xC2528C58           # recognition frame-reference owner
DISPLAY = 0xC18237E6         # 0 LCD 1 HDMI 2 EVF (HUD account)
_GETSTATE = menu_host.F_GETSTATE


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


def _inc(off):
    return (f"    ldr r0, [r5, #{off}]\n"
            f"    adds r0, #1\n"
            f"    str r0, [r5, #{off}]\n")


_ASM = f"""
    b.w lv_acquire_i
    b.w lv_release_i
    b.w lv_frame_i
    b.w lv_done_i
    b.w lv_stats_i
    b.w lv_version_i
    b.w lv_hook_i

lv_version_i:
    movs r0, #1
    bx lr

@ -> r0 = state or 0 (menu block derivation is three reads
@ and a magic check; safe in the recognition task, the grid
@ hooks call it the same way)
lv_state:
    push {{lr}}
{_mov('r3', _GETSTATE | 1)}    blx r3
    cmp r0, #0
    beq.w lst_done
    movw r1, #{STATE_OFF}
    add r0, r0, r1
lst_done:
    pop {{pc}}

@ r0 = state -> r0 = 0 locked / 1 busy.  Never waits.
lv_trylock:
    ldrex r1, [r0, #{S_BUSY}]
    cmp r1, #0
    bne.w ltl_busy
    movs r2, #1
    strex r1, r2, [r0, #{S_BUSY}]
    cmp r1, #0
    bne.w ltl_busy
    dmb sy
    movs r0, #0
    bx lr
ltl_busy:
    clrex
    movs r0, #1
    bx lr

@ r0 = state
lv_unlock:
    movs r1, #0
    dmb sy
    str r1, [r0, #{S_BUSY}]
    dmb sy
    bx lr

@ r0 = address: clean its cache line (DCCMVAC; never a pure
@ invalidate -- the line may hold another core's dirty words)
lv_clean:
    bic r0, r0, #63
    mcr p15, #0, r0, c7, c10, #1
    bx lr

@ ---- lv_acquire(cfg) ----
lv_acquire_i:
    push.w {{r4, r5, r6, r7, lr}}
    mov r4, r0
    cmp r4, #0
    beq.w aq_bad
    tst.w r4, #3
    bne.w aq_bad
    ldr r0, [r4]
    uxth r1, r0
    cmp r1, #{CFG_BYTES}
    blo.w aq_bad
    lsr.w r0, r0, #16
    cmp r0, #1
    bne.w aq_bad
    ldr r0, [r4, #4]
    cmp r0, #0
    beq.w aq_bad
    ldr r0, [r4, #8]
    cmp r0, #0
    beq.w aq_bad
    tst.w r0, #3
    bne.w aq_bad
    ldr r1, [r4, #12]
    cmp r1, #0
    beq.w aq_bad
    tst.w r1, #3
    bne.w aq_bad
    cmp r0, r1
    beq.w aq_bad
    ldr r0, [r4, #16]
    movw r1, #1024
    cmp r0, r1
    blo.w aq_bad
    movw r1, #0
    movt r1, #0x0010
    cmp r0, r1
    bhi.w aq_bad
    ldr r0, [r4, #20]
    cmp r0, #1
    beq.w aq_step_ok
    cmp r0, #2
    beq.w aq_step_ok
    cmp r0, #4
    bne.w aq_bad
aq_step_ok:
    ldr r0, [r4, #24]
    cmp r0, #1
    blo.w aq_bad
    cmp r0, #30
    bhi.w aq_bad
    bl lv_state
    cmp r0, #0
    beq.w aq_state
    mov r5, r0
    bl lv_trylock
    cmp r0, #0
    bne.w aq_busy
    ldr r0, [r5, #{S_TOKEN}]
    cmp r0, #0
    bne.w aq_busy_locked
{_mov('r0', STOCK_CODE)}    ldr r0, [r0]
{_mov('r1', PROLOGUE)}    cmp r0, r1
    bne.w aq_state_locked
    adr.w r6, lv_slots
    movs r7, #7
aq_slot_check:
    ldr r0, [r6], #4
    ldr r0, [r0]
{_mov('r1', STOCK_FN)}    cmp r0, r1
    bne.w aq_state_locked
    subs r7, #1
    bne.w aq_slot_check
    @ state first, slots last; the lock is held throughout,
    @ so an early hook entry only drops a frame
    ldr r0, [r4, #8]
    str r0, [r5, #{S_BUF0}]
    ldr r0, [r4, #12]
    str r0, [r5, #{S_BUF1}]
    ldr r0, [r4, #16]
    str r0, [r5, #{S_CAP}]
    ldr r0, [r4, #20]
    movs r1, #0
    cmp r0, #2
    bne.w aq_not2
    movs r1, #1
aq_not2:
    cmp r0, #4
    bne.w aq_shift_done
    movs r1, #2
aq_shift_done:
    orr.w r0, r0, r1, lsl #8
    str r0, [r5, #{S_STEP}]
    ldr r0, [r4, #24]
    str r0, [r5, #{S_DIV}]
    subs r0, #1
    str r0, [r5, #{S_PHASE}]
    mvn r0, #0
    str r0, [r5, #{S_HELD}]
    str r0, [r5, #{S_READY}]
    movs r0, #0
    str r0, [r5, #{S_GEN}]
    str r0, [r5, #{S_DIMS}]
    str r0, [r5, #{S_ENTRIES}]
    str r0, [r5, #{S_COPIED}]
    str r0, [r5, #{S_DROP_BUSY}]
    str r0, [r5, #{S_INVALID}]
    str r0, [r5, #{S_DROP_OTHER}]
    ldr r0, [r4, #4]
    str r0, [r5, #{S_TOKEN}]
    movs r0, #1
    str r0, [r5, #{S_ACTIVE}]
    dsb sy
    adr.w r6, lv_slots
    movs r7, #7
aq_install:
    ldr r0, [r6], #4
{_mov('r1', HOOK | 1)}    str r1, [r0]
    bl lv_clean
    subs r7, #1
    bne.w aq_install
    dsb sy
    mov r0, r5
    bl lv_unlock
    movs r0, #0
    pop.w {{r4, r5, r6, r7, pc}}
aq_busy_locked:
    mov r0, r5
    bl lv_unlock
aq_busy:
    movs r0, #1
    pop.w {{r4, r5, r6, r7, pc}}
aq_state_locked:
    mov r0, r5
    bl lv_unlock
aq_state:
    movs r0, #3
    pop.w {{r4, r5, r6, r7, pc}}
aq_bad:
    movs r0, #2
    pop.w {{r4, r5, r6, r7, pc}}

@ ---- lv_release(token) ----
lv_release_i:
    push.w {{r4, r5, r6, r7, lr}}
    mov r4, r0
    bl lv_state
    cmp r0, #0
    beq.w rl_state
    mov r5, r0
    bl lv_trylock
    cmp r0, #0
    bne.w rl_busy
    ldr r0, [r5, #{S_TOKEN}]
    cmp r0, r4
    bne.w rl_busy_locked
    cmp r4, #0
    beq.w rl_busy_locked
    movs r0, #0
    str r0, [r5, #{S_ACTIVE}]
    dsb sy
    adr.w r6, lv_slots
    movs r7, #7
rl_restore:
    ldr r0, [r6], #4
    ldr r1, [r0]
{_mov('r2', HOOK | 1)}    cmp r1, r2
    bne.w rl_next
{_mov('r1', STOCK_FN)}    str r1, [r0]
    bl lv_clean
rl_next:
    subs r7, #1
    bne.w rl_restore
    dsb sy
    movs r0, #0
    str r0, [r5, #{S_TOKEN}]
    mvn r0, #0
    str r0, [r5, #{S_HELD}]
    str r0, [r5, #{S_READY}]
    mov r0, r5
    bl lv_unlock
    movs r0, #0
    pop.w {{r4, r5, r6, r7, pc}}
rl_busy_locked:
    mov r0, r5
    bl lv_unlock
rl_busy:
    movs r0, #1
    pop.w {{r4, r5, r6, r7, pc}}
rl_state:
    movs r0, #3
    pop.w {{r4, r5, r6, r7, pc}}

@ ---- lv_frame(token, out): claim the latest frame ----
lv_frame_i:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r6, r1
    cmp r6, #0
    beq.w fr_bad
    tst.w r6, #3
    bne.w fr_bad
    bl lv_state
    cmp r0, #0
    beq.w fr_state
    mov r5, r0
    bl lv_trylock
    cmp r0, #0
    bne.w fr_busy
    ldr r0, [r5, #{S_TOKEN}]
    cmp r0, r4
    bne.w fr_busy_locked
    cmp r4, #0
    beq.w fr_busy_locked
    ldr r0, [r5, #{S_HELD}]
    cmn r0, #1
    bne.w fr_busy_locked
    ldr r0, [r5, #{S_READY}]
    cmn r0, #1
    beq.w fr_busy_locked
    str r0, [r5, #{S_HELD}]
    mvn r1, #0
    str r1, [r5, #{S_READY}]
    movw r1, #{OUT_BYTES}
    movt r1, #1
    str r1, [r6]
    movs r1, #{META_BYTES}
    mul r1, r0, r1
    add.w r1, r5, r1
    adds r1, #{S_META}
    adds r2, r6, #4
    movs r3, #11
fr_meta:
    ldr r12, [r1], #4
    str r12, [r2], #4
    subs r3, #1
    bne.w fr_meta
    adds r1, r5, #{S_BUF0}
    ldr r0, [r1, r0, lsl #2]
    str r0, [r6, #48]
    mov r0, r5
    bl lv_unlock
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
fr_busy_locked:
    mov r0, r5
    bl lv_unlock
fr_busy:
    movs r0, #1
    pop.w {{r4, r5, r6, pc}}
fr_state:
    movs r0, #3
    pop.w {{r4, r5, r6, pc}}
fr_bad:
    movs r0, #2
    pop.w {{r4, r5, r6, pc}}

@ ---- lv_frame_done(token) ----
lv_done_i:
    push.w {{r4, r5, lr}}
    mov r4, r0
    bl lv_state
    cmp r0, #0
    beq.w dn_state
    mov r5, r0
    bl lv_trylock
    cmp r0, #0
    bne.w dn_busy
    ldr r0, [r5, #{S_TOKEN}]
    cmp r0, r4
    bne.w dn_busy_locked
    cmp r4, #0
    beq.w dn_busy_locked
    mvn r0, #0
    str r0, [r5, #{S_HELD}]
    mov r0, r5
    bl lv_unlock
    movs r0, #0
    pop.w {{r4, r5, pc}}
dn_busy_locked:
    mov r0, r5
    bl lv_unlock
dn_busy:
    movs r0, #1
    pop.w {{r4, r5, pc}}
dn_state:
    movs r0, #3
    pop.w {{r4, r5, pc}}

@ ---- lv_stats(token, out): lock-free counter snapshot ----
lv_stats_i:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r6, r1
    cmp r6, #0
    beq.w st_bad
    tst.w r6, #3
    bne.w st_bad
    bl lv_state
    cmp r0, #0
    beq.w st_state
    mov r5, r0
    ldr r0, [r5, #{S_TOKEN}]
    cmp r0, r4
    bne.w st_busy
    cmp r4, #0
    beq.w st_busy
    movw r0, #{STATS_BYTES}
    movt r0, #1
    str r0, [r6]
    ldr r0, [r5, #{S_ENTRIES}]
    str r0, [r6, #4]
    ldr r0, [r5, #{S_COPIED}]
    str r0, [r6, #8]
    ldr r0, [r5, #{S_DROP_BUSY}]
    str r0, [r6, #12]
    ldr r0, [r5, #{S_INVALID}]
    str r0, [r6, #16]
    ldr r0, [r5, #{S_DROP_OTHER}]
    str r0, [r6, #20]
    ldr r0, [r5, #{S_GEN}]
    str r0, [r6, #24]
    ldr r0, [r5, #{S_ACTIVE}]
    str r0, [r6, #28]
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
st_busy:
    movs r0, #1
    pop.w {{r4, r5, r6, pc}}
st_state:
    movs r0, #3
    pop.w {{r4, r5, r6, pc}}
st_bad:
    movs r0, #2
    pop.w {{r4, r5, r6, pc}}

@ ---- the hook: r0 = job, recognition task, synchronous ----
@ locals: 0 seq, 4 id, 8 fdesc, 12 w, 16 h, 20 stride,
@ 24 out_w, 28 out_h, 32 target, 36 dst, 40 bytes, 44 rowstep
lv_hook_i:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, sp, #48
    mov r4, r0
    bl lv_state
    cmp r0, #0
    beq.w hk_stock
    mov r5, r0
    ldr r0, [r5, #{S_ACTIVE}]
    cmp r0, #0
    beq.w hk_stock
{_inc(S_ENTRIES)}    mov r0, r5
    bl lv_trylock
    cmp r0, #0
    beq.w hk_locked
{_inc(S_DROP_BUSY)}    b.w hk_stock
hk_locked:
    ldr r0, [r5, #{S_ACTIVE}]
    cmp r0, #0
    beq.w hk_unlock
    @ validation chain (probe verbatim).  job fields are
    @ readable; frame only after it equals the owner global;
    @ the grey plane only after back-reference and dims pass
    cmp r4, #0
    beq.w hk_invalid
    tst.w r4, #3
    bne.w hk_invalid
    ldr r0, [r4]
    str r0, [sp]
    ldr r0, [r4, #0x0c]
    adr.w r1, lv_descs
    movs r2, #7
hk_desc:
    ldr r3, [r1], #4
    cmp r0, r3
    beq.w hk_desc_ok
    subs r2, #1
    bne.w hk_desc
    b.w hk_invalid
hk_desc_ok:
    ldr r0, [r0, #4]
    str r0, [sp, #4]
    ldr r0, [r4, #4]
    cmp r0, #0
    bne.w hk_invalid
    ldr r0, [r4, #0x80]
    cmp r0, #0
    bne.w hk_invalid
    ldr r0, [r4, #0x1c]
    tst.w r0, #0x20
    beq.w hk_invalid
    ldr r0, [r4, #0x184]
    cmp r0, #0
    bne.w hk_invalid
    ldr r6, [r4, #0x180]
    cmp r6, #0
    beq.w hk_invalid
    tst.w r6, #3
    bne.w hk_invalid
{_mov('r0', OWNER)}    ldr r0, [r0]
    cmp r0, r6
    bne.w hk_invalid
    ldr r0, [r6, #0x138]
    tst.w r0, #4
    beq.w hk_invalid
    ldr r0, [r6, #8]
    ldr r1, [sp]
    cmp r0, r1
    bne.w hk_invalid
    ldr r0, [r6, #0x74]
    str r0, [sp, #8]
    movw r1, #0
    movt r1, #0x4000
    cmp r0, r1
    blo.w hk_invalid
    tst.w r0, #3
    bne.w hk_invalid
    ldr r7, [r4, #0xdc]
    ldr r0, [r0, #0x44]
    cmp r0, r7
    bne.w hk_invalid
    ldrh r0, [r4, #0xac]
    str r0, [sp, #20]
    ldrh r0, [r4, #0xba]
    str r0, [sp, #12]
    ldrh r0, [r4, #0xbc]
    str r0, [sp, #16]
    ldr r0, [sp, #12]
    cmp r0, #32
    blo.w hk_invalid
    movw r1, #1024
    cmp r0, r1
    bhi.w hk_invalid
    ldr r0, [sp, #16]
    cmp r0, #32
    blo.w hk_invalid
    movw r1, #768
    cmp r0, r1
    bhi.w hk_invalid
    ldr r0, [sp, #20]
    ldr r1, [sp, #12]
    cmp r0, r1
    blo.w hk_invalid
    movw r1, #2048
    cmp r0, r1
    bhi.w hk_invalid
    ldr r1, [sp, #16]
    mul r0, r0, r1
    movw r1, #0
    movt r1, #0x0018
    cmp r0, r1
    bhi.w hk_invalid
    movw r1, #0
    movt r1, #0x4000
    cmp r7, r1
    blo.w hk_invalid
    tst.w r7, #3
    bne.w hk_invalid
    adds r0, r7, r0
    cmp r0, r7
    blo.w hk_invalid
    @ throttle: valid jobs only, first job after acquire copies
    ldr r0, [r5, #{S_PHASE}]
    adds r0, #1
    ldr r1, [r5, #{S_DIV}]
    cmp r0, r1
    bhs.w hk_due
    str r0, [r5, #{S_PHASE}]
    b.w hk_unlock
hk_due:
    movs r0, #0
    str r0, [r5, #{S_PHASE}]
    @ out dims: (n + step - 1) >> shift
    ldr r2, [r5, #{S_STEP}]
    uxtb r3, r2
    lsr.w r2, r2, #8
    ldr r0, [sp, #12]
    add r0, r0, r3
    subs r0, #1
    lsr.w r0, r0, r2
    str r0, [sp, #24]
    ldr r0, [sp, #16]
    add r0, r0, r3
    subs r0, #1
    lsr.w r0, r0, r2
    str r0, [sp, #28]
    ldr r1, [sp, #24]
    mul r0, r0, r1
    str r0, [sp, #40]
    ldr r1, [r5, #{S_CAP}]
    cmp r0, r1
    bhi.w hk_other
    @ target: never the held buffer
    ldr r0, [r5, #{S_HELD}]
    cmp r0, #0
    bne.w hk_t0
    movs r0, #1
    b.w hk_tdone
hk_t0:
    movs r0, #0
hk_tdone:
    str r0, [sp, #32]
    ldr r1, [r5, #{S_READY}]
    cmp r1, r0
    bne.w hk_ready_ok
    mvn r1, #0
    str r1, [r5, #{S_READY}]
hk_ready_ok:
    adds r1, r5, #{S_BUF0}
    ldr r0, [r1, r0, lsl #2]
    str r0, [sp, #36]
    ldr r0, [sp, #20]
    ldr r1, [r5, #{S_STEP}]
    uxtb r1, r1
    mul r0, r0, r1
    str r0, [sp, #44]
    @ copy.  Step 1 with word-aligned rows goes word-wise;
    @ everything else is point sampling, one byte per step
    ldr r0, [r5, #{S_STEP}]
    uxtb r2, r0
    cmp r2, #1
    bne.w hk_bytes
    ldr r0, [sp, #12]
    tst.w r0, #3
    bne.w hk_bytes
    ldr r0, [sp, #20]
    tst.w r0, #3
    bne.w hk_bytes
    ldr r8, [sp, #36]
    mov r9, r7
    ldr r10, [sp, #28]
hk_wrow:
    ldr r11, [sp, #12]
    lsr.w r11, r11, #2
    mov r1, r9
hk_wcol:
    ldr r3, [r1], #4
    str r3, [r8], #4
    subs r11, #1
    bne.w hk_wcol
    ldr r0, [sp, #44]
    add r9, r9, r0
    subs r10, #1
    bne.w hk_wrow
    b.w hk_copied
hk_bytes:
    ldr r8, [sp, #36]
    mov r9, r7
    ldr r10, [sp, #28]
hk_brow:
    ldr r11, [sp, #24]
    mov r1, r9
hk_bcol:
    ldrb r3, [r1]
    strb r3, [r8], #1
    add r1, r1, r2
    subs r11, #1
    bne.w hk_bcol
    ldr r0, [sp, #44]
    add r9, r9, r0
    subs r10, #1
    bne.w hk_brow
hk_copied:
    @ post-copy recheck (probe): owner, sequence,
    @ back-reference, job image pointer, reference bit
{_mov('r0', OWNER)}    ldr r0, [r0]
    cmp r0, r6
    bne.w hk_other
    ldr r0, [r6, #8]
    ldr r1, [sp]
    cmp r0, r1
    bne.w hk_other
    ldr r0, [sp, #8]
    ldr r0, [r0, #0x44]
    cmp r0, r7
    bne.w hk_other
    ldr r0, [r4, #0xdc]
    cmp r0, r7
    bne.w hk_other
    ldr r0, [r6, #0x138]
    tst.w r0, #4
    beq.w hk_other
    @ clean the copied buffer for the consumer core
    ldr r8, [sp, #36]
    bic r8, r8, #63
    ldr r9, [sp, #36]
    ldr r0, [sp, #40]
    add r9, r9, r0
hk_clean:
    mcr p15, #0, r8, c7, c10, #1
    adds r8, #64
    cmp r8, r9
    blo.w hk_clean
    dsb sy
    @ generation: source dims changed since the last publish
    ldr r0, [sp, #12]
    ldr r1, [sp, #16]
    orr.w r0, r0, r1, lsl #16
    ldr r1, [r5, #{S_DIMS}]
    cmp r0, r1
    beq.w hk_gen_ok
    str r0, [r5, #{S_DIMS}]
{_inc(S_GEN)}hk_gen_ok:
    ldr r0, [sp, #32]
    movs r1, #{META_BYTES}
    mul r1, r0, r1
    add.w r1, r5, r1
    adds r8, r1, #{S_META}
    ldr r0, [sp]
    str r0, [r8]
    ldr r0, [r4, #0x90]
    str r0, [r8, #4]
    ldr r0, [sp, #4]
    str r0, [r8, #8]
    ldr r0, [r5, #{S_DIMS}]
    str r0, [r8, #12]
    ldr r0, [sp, #24]
    ldr r1, [sp, #28]
    orr.w r0, r0, r1, lsl #16
    str r0, [r8, #16]
    ldr r0, [r5, #{S_STEP}]
    uxtb r0, r0
{_mov('r1', DISPLAY)}    ldrb r1, [r1]
    orr.w r0, r0, r1, lsl #8
    ldr r1, [sp, #20]
    orr.w r0, r0, r1, lsl #16
    str r0, [r8, #20]
    ldr r0, [r4, #0x1c]
    str r0, [r8, #24]
    ldr r0, [r4, #0x1b4]
    str r0, [r8, #28]
    ldr r0, [r4, #0x1bc]
    str r0, [r8, #32]
    ldr r0, [r5, #{S_GEN}]
    str r0, [r8, #36]
    ldr r0, [r4, #0x1c0]
    str r0, [r8, #40]
    dsb sy
    ldr r0, [sp, #32]
    str r0, [r5, #{S_READY}]
{_inc(S_COPIED)}    b.w hk_unlock
hk_invalid:
{_inc(S_INVALID)}    b.w hk_unlock
hk_other:
{_inc(S_DROP_OTHER)}hk_unlock:
    mov r0, r5
    bl lv_unlock
hk_stock:
    add sp, sp, #48
    mov r0, r4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
{_mov('r3', STOCK_FN)}    bx r3

    .balign 4
lv_slots:
    .word {", ".join(hex(a) for a in SLOTS)}
lv_descs:
    .word {", ".join(hex(a) for a in DESCS)}
"""


def assemble(ks):
    code, _ = ks.asm(_ASM, addr=BASE)
    code = bytes(code)
    assert BASE + len(code) <= END, \
        f"lv host {len(code)}B > budget {END - BASE}B"
    return code


def check_branches(code):
    """Every direct branch lands inside the chunk; stock and
    menu-block calls go through movw/movt/blx (the G cave is
    out of bl range of both).  Data tables at the tail are
    not code: stop at the hook's bx r3."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    n = len(code) - 14 * 4 - 3      # tables + alignment slack
    for insn in md.disasm(code, BASE):
        if insn.address >= BASE + n:
            break
        base = insn.mnemonic.split(".")[0]
        # keystone silently truncates out-of-range cbz/cbnz
        # (measured 2026-12-18); this host uses none
        assert base not in ("cbz", "cbnz"), insn
        assert insn.size == 4 or not base.startswith("b") \
            or base in ("bx", "blx", "bic"), insn
        if (base.startswith("b") or base in ("cbz", "cbnz")) \
                and base not in ("blx", "bx", "bic") \
                and "#" in insn.op_str:
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert BASE <= tgt < BASE + len(code), \
                f"lv host branch {insn.address:#x}->{tgt:#x}"
