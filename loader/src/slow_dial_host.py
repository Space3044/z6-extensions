#!/usr/bin/env python3
"""Slow-shutter dial boundary + multistep guards (B cave).

Loader rewrite 2026-12-14, design
loader-research/rewrite-20261214/slow-tier-host-design.md §6.3/§6.4.
Replaces the old step-suppression wrapper: the stock step function
0x1012a68c now runs unhooked on the host-built 122-item list
(slow_tier_host), and these two guards only keep one dial event
from crossing more than one extension档:

  boundary (H4, b.w from 0x1012a6cc, stock cmp.w sb,#0):
    entered with r0=new index, r8=old index, r6=list,
    count at [sp,#0x14], sb=first-step flag.  Clamps r0 so an
    event crossing the 30"/900"/Bulb boundaries or moving inside
    the extension zone (indices 3..12) lands at most one档 from
    the old index; replays cmp.w sb,#0 and resumes 0x1012a6d0.
    Only r0 is written (r1/r2 saved); APSR rebuilt by the replay.
    No-op unless count==122 and item 3 (900") is enabled
    (video / enum without ext Tv => stock behaviour).

  multistep (H5, bl from 0x1012a874, stock bl step fn):
    entered with r0=+-1 step, r1=first-step flag, r4=total
    steps, r5=steps done, r6=step direction, r7=video flag.
    Steps once via stock 0x1012a68c, then continues the
    dispatcher loop (resume 0x1012a878) only for a plain
    30"->30" move; entering/leaving the extension zone or
    touching 30" from elsewhere breaks the loop
    (b.w 0x1012a880, dispatcher pop/return) so EV-magnitude /
    fast dialling stops at every extension档.  Video, switch
    off (getter count != 122) and ext-disabled all step plain
    and continue.  Preserves r4/r5/r6/r8; r7 restored.

Chunk: BASE 0x10d32240, stubs +0 boundary / +4 multistep,
total <= 0x120 (frame stub at 0x10d32360).  Tier lookup is a
local copy reading slow_tier_host.EXT_TAB via movw/movt
(cross-cave; never adr.w).

Shoulder notify (2026-12-14): the stock subscriber dedups ext
Tv (clamped to the 30" display index), so dial steps into /
out of / inside the extension zone never rebuild the shoulder
field -- it stays on the old frame until an unrelated trigger.
WL Z6 avoids this with distinct shoulder attr indices 67..76;
our equivalent is an explicit flush-only notify (dirty +
event mask 4, consumer rebuilds in display-task context, the
countdown path) after the step's DSID batch write.  The wrap
point is the batch call inside the stock step fn
(0x1012a744 bl 0x1015beb6): the only point covering all three
step entries (dispatcher loop H5, dispatcher tail b.w for
direction codes 1/3, second caller 0x1013153c) after the new
index/DSID are committed.  Notify only for photo batches
(ids contain 0x204/0x20d; 900"->Bulb is a 0x20d-only batch)
where tier before or after is ext; stock<->stock and video
steps get zero extra events.  batch_wrap lives in the retired
cap-build fragment area 0x10d32366..0x10d32400.  Clean
release: no batch diag recording; r7 is a plain photo-batch
flag and the freed code tail / dial-chunk tail stay zero.
"""
import diag_layout
import slow_tier_host as _st

BASE = 0x10D32240
END = 0x10D32360                # frame stub; total <= 0x120
CODE_END = 0x10D3230C           # chunk limit; tail gap to
                                # ENTRY_FRAG stays zero
BOUNDARY = BASE + 0
MULTISTEP = BASE + 4

STEP_FN = 0x1012A68C
DSID_GET = 0x1015BEBE
DSID_BATCH = 0x1015BEB6
GETTER = _st.GETTER
EXT_TAB = _st.EXT_TAB
CURRENT_TIER = _st.CURRENT_TIER
# toplcd host internals (label addresses; build_loader asserts
# they still match toplcd_host.label_addrs -- toplcd chunk has
# 18B headroom, no room for a public notify stub+body).
TL_STATE_GET = 0x10D312C4
TL_FLUSH = 0x10D31444
BATCH_WRAP = 0x10D32366         # retired cap-build frag area
BATCH_WRAP_END = 0x10D32400

# Hook sites (coordinator patches; stock bytes asserted there).
H4_ADDR = 0x1012A6CC
H4_OLD = bytes.fromhex("b9f1000f")   # cmp.w sb, #0
H5_ADDR = 0x1012A874
H5_OLD = bytes.fromhex("fff70aff")   # bl 0x1012a68c
BATCH_HOOK = 0x1012A744
BATCH_OLD = bytes.fromhex("31f0b7fb")  # bl 0x1015beb6
HOOKS = {H4_ADDR: H4_OLD, H5_ADDR: H5_OLD, BATCH_HOOK: BATCH_OLD}
# (addr, old_bytes, ("b.w"/"bl", target), name)
PATCH_SPECS = [
    (H4_ADDR, H4_OLD, ("b.w", BOUNDARY), "H4 boundary clamp"),
    (H5_ADDR, H5_OLD, ("bl", MULTISTEP), "H5 multistep guard"),
    (BATCH_HOOK, BATCH_OLD, ("bl", BATCH_WRAP),
     "step DSID batch shoulder-notify wrap"),
]

ALLOWED_BL = {STEP_FN, DSID_GET, GETTER, diag_layout.TIER_OF_TV}
BATCH_ALLOWED_BL = {DSID_BATCH, CURRENT_TIER, TL_STATE_GET,
                    TL_FLUSH}


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


_ASM = f"""
    b.w boundary
    b.w multistep
boundary:
    push {{r1, r2}}
    ldr r1, [sp, #0x1c]
    cmp r1, #122
    bne bd_out
    ldr r1, [r6, #0x3c]
    cbz r1, bd_out
    cmp r8, #13
    bhi bd_old_fast
    beq bd_old_30
    cmp r8, #3
    blo bd_old_bulb
    cmp r0, r8
    beq bd_out
    blo bd_slower
    add r0, r8, #1
    b bd_out
bd_slower:
    sub r0, r8, #1
    b bd_out
bd_old_bulb:
    cmp r0, #3
    blo bd_out
    movs r0, #3
    b bd_out
bd_old_30:
    cmp r0, #13
    bhs bd_out
    movs r0, #12
    b bd_out
bd_old_fast:
    cmp r0, #13
    bhi bd_out
    movs r0, #13
bd_out:
    pop {{r1, r2}}
    cmp.w sb, #0
    b.w #0x1012a6d0
multistep:
    cmp r7, #0
    bne ms_plain
    push {{r0, r1, r7, lr}}
    sub sp, #8
    mov r0, sp
    bl #{GETTER:#x}
    ldr r1, [sp]
    cmp r1, #122
    bne ms_plain_pop
    ldr r1, [r0, #0x3c]
    cbz r1, ms_plain_pop
    add sp, #8
    movw r0, #0x204
    bl #{DSID_GET:#x}
    mov r7, r0
    pop {{r0, r1}}
    bl #{STEP_FN:#x}
    sxth r7, r7
    mov r0, r7
    bl ms_tier_of_tv
    cbnz r0, ms_break
    movw r0, #0x204
    bl #{DSID_GET:#x}
    sxth r0, r0
    push {{r0, r1}}
    bl ms_tier_of_tv
    cmp r0, #0
    pop {{r0, r1}}
    bne ms_break
    cmn r0, #120
    bne ms_break
    cmn r7, #120
    bne ms_break
    pop {{r7, lr}}
    b.w #0x1012a878
ms_break:
    pop {{r7, lr}}
    b.w #0x1012a880
ms_plain_pop:
    add sp, #8
    pop {{r0, r1, r7, lr}}
ms_plain:
    bl #{STEP_FN:#x}
    b.w #0x1012a878
ms_tier_of_tv:
    @ r0 = Tv24 -> tier 1..10 or 0 (shared lookup)
    b.w #{diag_layout.TIER_OF_TV:#x}
"""


def assemble_host(ks):
    """Boundary+multistep chunk; len <= END-BASE (0x120)."""
    code, _ = ks.asm(_ASM, addr=BASE)
    code = bytes(code)
    assert BASE + len(code) <= CODE_END, \
        f"slow dial host grew into zero tail gap: {len(code)}"
    return code


# Back-compat name for coordinator integration.
assemble = assemble_host

_BATCH_ASM = f"""
batch_wrap:
    @ r0=ids r1=vals r2=count (stock DSID batch args).
    @ Photo batch + ext tier before/after -> toplcd flush
    @ notify after the stock batch write.  r7 = photo flag
    @ (0/1 only).  Returns the stock batch result; r4-r7
    @ preserved for the step fn.
    push {{r4, r5, r6, r7, lr}}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    mov r6, r2
    movs r7, #0
    mov r3, r7
bw_scan:
    cmp r3, r6
    bhs bw_scanned
    ldr r0, [r4, r3, lsl #2]
    subw r0, r0, #0x204
    cmp r0, #9
    beq bw_photo
    cmp r0, #0
    beq bw_photo
    adds r3, #1
    b bw_scan
bw_photo:
    movs r7, #1
bw_scanned:
    cmp r7, #0
    beq bw_call
    bl #{CURRENT_TIER:#x}
    str r0, [sp]
bw_call:
    mov r0, r4
    mov r1, r5
    mov r2, r6
    bl #{DSID_BATCH:#x}
    mov r4, r0
    cmp r7, #0
    beq bw_done
    bl #{CURRENT_TIER:#x}
    mov r5, r0
    ldr r0, [sp]
    orr r0, r5
    cbz r0, bw_done
    bl #{TL_STATE_GET:#x}
    cmp r0, #0
    beq bw_done
    bl #{TL_FLUSH:#x}
bw_done:
    mov r0, r4
    add sp, #4
    pop {{r4, r5, r6, r7, pc}}
"""


def assemble_batch_wrap(ks):
    """Shoulder-notify batch wrap; retired cap-build area."""
    code, _ = ks.asm(_BATCH_ASM, addr=BATCH_WRAP)
    code = bytes(code)
    assert len(code) <= BATCH_WRAP_END - BATCH_WRAP, \
        f"batch wrap too big: {len(code)}"
    return code
