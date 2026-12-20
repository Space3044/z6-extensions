#!/usr/bin/env python3
"""Memory-card access-lamp host (2026-12-19).

The green lamp on the back is not wired to the card controller:
stock funnels every "light it" request through one function,
0x101e5352, which queues a request with the LightComponent and
always returns 0.  The daily path is a reference count (first
storage user lights, last one extinguishes), so nothing
periodically re-lights it; formatting, firmware-update blinking
and factory dumps share the same entry.  The front AF-assist
illuminator uses a different entry pair (0x101e5302/5308) and is
never touched.  Evidence: static disassembly of C 3.80
(access-lamp-switch research, 2026-12-19).  Camera status:
the previous batch release-64a6374b was confirmed
on camera as a whole on 2026-12-19, and the current batch
release-f2108f45 (boot wait only) loaded LAMP at S=01 in one
2026-12-19 camera sample, in both cases without an item-by-item
report; corners such as a burst in the off state, boot and
update blinking are not itemised (root README wording).

Shape: one static hook on the light-on entry, one flag word, one
setter.  No timer, no task, no polling, no own lighting.

  * On (or no package, no config, no menu block, bad magic):
    replay the two covered stock instructions (movs r1,#1;
    mov r2,r0) and resume at stock +4, byte-for-byte stock
    behaviour.
  * Off: return 0, exactly what stock always returns.  The
    request never queues; callers, the storage reference count
    and card writing see nothing.  The extinguish entry
    (0x101e5368) is untouched: in the off state it cancels a
    request that was never queued (inferred harmless from the
    queue shape; a burst in the off state is among the corners
    not itemised on camera), and a lamp already lit when
    switched off stays lit until that write finishes and stock extinguishes it.
  * Firmware update stays visible: the update blink wrapper
    (0x10274e54, BL at 0x10274e84, so LR = 0x10274e89 Thumb) is
    passed through even in the off state.
  * Boot: until loading completes, lights as stock.  The flag
    lives in
    the menu block, which only exists after the loader has
    scanned the card and a package has registered; suppressing
    boot would mean firmware-default off, which would change
    stock behaviour with no package present.

Placement: host body in the G-cave tail
(0x11211440; cave last word stays zero; the lv host that
preceded it moved into the AF package 2026-12-20).
The hook site is 0x102c0ea away, past Thumb b.w range, so a
10-byte long-jump stub sits in the B-cave margin between the
event-bus wrapper and stable_write (0x10d3288c, 72B margin,
asserted zero around it), and the stock resume is likewise a
movw/movt/bx ip.  ip is the only scratch register either jump
clobbers; the covered function takes only r0 and the queue
function does not read r3/ip as input (verified statically).

State: one word at menu block +8144 (spare after the nested
title/row words at 8136/8140, before the sound diag at 8160).
Zero = stock/on; OFF_MAGIC = suppressed; anything else = stock.
Block derivation copies slow/toplcd: page0 meta +0x28 - 2496,
fallback +0x24 (the pre-finalize pointer, so the setter already
works in package INIT right after menu_register), magic checked
either way.  No block = stock in the hook, ERR_STATE in the
setter.

API (AAPCS Thumb, address in loader-manifest.json):
  lamp_set(on) -> 0 OK / 3 ERR_STATE (no menu block)
"""

HOOK = 0x101E5352               # stock access-lamp light-on entry
HOOK_OLD = bytes.fromhex("01210246")   # movs r1,#1; mov r2,r0
RESUME = HOOK + 4               # movs r0,#3; push {r4,lr}; ...
EXTINGUISH = 0x101E5368         # untouched
AF_ASSIST = (0x101E5302, 0x101E5308)   # untouched
UPDATE_LR = 0x10274E89          # BL 0x10274e84 + 4, Thumb bit set
STUB = 0x10D3288C               # B-cave margin, event wrap..stable
STUB_BUDGET = 12
BASE = 0x11211440               # G-cave tail
END = 0x1121156C                # cave end - 4 (last word zero)
SET = BASE
WRAP = BASE + 4
STATE_OFF = 8144
OFF_MAGIC = 0x5A364C00          # 'Z6L\\0' word; 0 = stock/on
BLOCK_MAGIC = 0x5A364853
PAGE0 = 0xC18335A4
assert STATE_OFF + 4 <= 8160    # sound diag starts 8160


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


_ASM = f"""
    b.w lamp_set_i
    b.w lamp_wrap_i

@ -> r0 = menu block or 0; clobbers r1, r2
lamp_block:
{_mov('r1', PAGE0)}    ldr r0, [r1, #0x28]
    cmp r0, #0
    beq.w lb_fallback
    subw r0, r0, #2496
    b.w lb_magic
lb_fallback:
    ldr r0, [r1, #0x24]
    cmp r0, #0
    beq.w lb_done
lb_magic:
    ldr r1, [r0]
{_mov('r2', BLOCK_MAGIC)}    cmp r1, r2
    beq.w lb_done
    movs r0, #0
lb_done:
    bx lr

@ hook wrapper: r0 = stock request pointer, lr = caller
lamp_wrap_i:
    push {{r4, lr}}
    mov r4, r0
{_mov('r1', UPDATE_LR)}    cmp lr, r1
    beq.w lamp_stock
    bl lamp_block
    cmp r0, #0
    beq.w lamp_stock
    movw r1, #{STATE_OFF}
    ldr r0, [r0, r1]
{_mov('r1', OFF_MAGIC)}    cmp r0, r1
    bne.w lamp_stock
    movs r0, #0
    pop {{r4, pc}}
lamp_stock:
    mov r0, r4
    pop {{r4, lr}}
    movs r1, #1
    mov r2, r0
{_mov('ip', RESUME | 1)}    bx ip

@ lamp_set(on): 0 OK / 3 ERR_STATE
lamp_set_i:
    push {{r4, lr}}
    mov r4, r0
    bl lamp_block
    cmp r0, #0
    beq.w ls_err
    movw r1, #{STATE_OFF}
    cmp r4, #0
    bne.w ls_on
{_mov('r2', OFF_MAGIC)}    b.w ls_store
ls_on:
    movs r2, #0
ls_store:
    str r2, [r0, r1]
    dmb sy
    movs r0, #0
    pop {{r4, pc}}
ls_err:
    movs r0, #3
    pop {{r4, pc}}
"""


def assemble(ks):
    code, _ = ks.asm(_ASM, addr=BASE)
    code = bytes(code)
    assert BASE + len(code) <= END, \
        f"lamp host {len(code)}B > budget {END - BASE}B"
    return code


def assemble_stub(ks):
    code, _ = ks.asm(_mov('ip', WRAP | 1) + "    bx ip\n",
                     addr=STUB)
    code = bytes(code)
    assert len(code) <= STUB_BUDGET, len(code)
    return code


def hook_patch(ks):
    code, _ = ks.asm(f"b.w #{STUB:#x}\n", addr=HOOK)
    code = bytes(code)
    assert len(code) == 4, len(code)
    return code
