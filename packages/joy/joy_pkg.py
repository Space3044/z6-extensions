"""JOY.PATCH -- sub-selector (joystick) navigation.

One row, 摇杆操作 / Sub-selector navigation (renamed 2026-12-19, scheme B; English unchanged, it names the function), default ON,
persisted in ``Z6\\JOY.CFG``.  INIT registers the handler in
input-host slot 0; it remaps sub-selector reports to D-pad
directions in the main menu and photo playback only, and passes
everything else through untouched.  The report-setter hook is
firmware-static (the loader's input host); this package carries
no EDITS.  Registration failure clears the enabled flag, so
reports pass untouched rather than half-remapped.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from package_common import (F_CLOSE, F_OPEN, F_READ, F_WRITE,
                            _ascii_asm, build_tail,
                            check_labels, pack)  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "loader" / "src"))
from meta_section import PKG_JOY1  # noqa: E402

CONFIG = dict(
    file="JOY.PATCH", version=3,
    pkg=PKG_JOY1, name="JOY", order_key=500, summary_prio=0,  # scheme B
    label=("摇杆操作", "Sub-selector navigation"), flags=2,
    magic_ok=0x5A364A33,    # 'Z6J3'
    magic_full=0x5A364A46,  # 'Z6JF'
    magic_bad=0x5A364A42)   # 'Z6JB'
STATE_SIZE = 96
LABEL_TABLES = 1

# Input-report setter hook site, firmware-static in the loader's
# input host (stock bytes kept here as documentation of what the
# handler replaces); the package itself carries no EDITS.
JOY_HOOK = 0x101B63E6
JOY_HOOK_OLD = bytes.fromhex("014628483022983810b5baf76aed264c2069")
JOY_SWITCH_ON = 0x5A364A01
# 摇/杆 have no stock Simplified glyph; they exist only in the
# extended font 2 of the release firmware, which check_labels
# asserts and the resident header enforces.
assert CONFIG["label"] == ("摇杆操作",
                           "Sub-selector navigation")

def _joy_fns(man):
    """JOY.PATCH TAIL functions (handler + switch row).

    State (ctx): +0xc enabled, +0x10 actions, +0x14 stable
    switch word (JOY_SWITCH_ON when enabled, else 0x5A364A00;
    zero until INIT arms it).  v2 (2026-12-16): the setter
    hook is firmware-static (input_host.py); INIT registers
    joy_handler(ctx, live) in slot 0 and the host publish
    replays the stock copy + arbitration.  Register failure
    clears enabled before joy_arm, so reports pass untouched.
    No EDITS section, no RES_EDIT.
    """
    input_register = int(man["symbols"]["input_register"], 16)
    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    cfg_path = (b"A:\\Z6\\JOY.CFG\0").ljust(16, b"\0")
    return f"""
value_fn:
    ldr r0, [r0, #0xc]
    cmp r0, #0
    beq.w joy_value_off
    adr.w r0, on_str
    bx lr
joy_value_off:
    adr.w r0, off_str
    bx lr
summary_fn:
    movs r0, #0
    bx lr
action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0xc]
    eor.w r0, r0, #1
    str r0, [r4, #0xc]
    bl joy_arm
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl joy_config_write
    movs r0, #0
    pop.w {{r4, pc}}
joy_arm:
    @ switch word = 0x5A364A00 | enabled; preserves r4
    ldr r0, [r4, #0xc]
    and.w r0, r0, #1
    movw r1, #0x4a00
    movt r1, #0x5a36
    orr.w r0, r1, r0
    str r0, [r4, #0x14]
    bx lr
joy_crc16:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
joy_crc_byte:
    cmp r5, #0
    beq.w joy_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
joy_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w joy_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
joy_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w joy_crc_bit
    b.w joy_crc_byte
joy_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
joy_config_read:
    @ -> enabled stored +0xc (default ON); preserves r4
    push.w {{r5, r6, r7, lr}}
    sub sp, #32
    adr.w r0, joy_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w joy_cfg_default
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w joy_cfg_default
    ldr r0, [sp, #16]
    cmp r0, #8
    bne.w joy_cfg_default
    ldr r0, [sp]
    movw r1, #0x365a
    movt r1, #0x594a
    cmp r0, r1
    bne.w joy_cfg_default
    ldrb r6, [sp, #4]
    cmp r6, #1
    bhi.w joy_cfg_default
    mov r0, sp
    movs r1, #6
    bl joy_crc16
    ldrb r1, [sp, #6]
    lsl r1, r1, #8
    ldrb r2, [sp, #7]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w joy_cfg_default
    mov r0, r6
    b.w joy_cfg_done
joy_cfg_default:
    movs r0, #1
joy_cfg_done:
    str r0, [r4, #0xc]
    add sp, #32
    pop.w {{r5, r6, r7, pc}}
joy_config_write:
    @ persist enabled to JOY.CFG; preserves r4, failure silent
    push.w {{r5, r6, lr}}
    sub sp, #32
    movw r0, #0x365a
    movt r0, #0x594a
    str r0, [sp]
    ldr r0, [r4, #0xc]
    and.w r0, r0, #1
    strb r0, [sp, #4]
    movs r0, #0
    strb r0, [sp, #5]
    mov r0, sp
    movs r1, #6
    bl joy_crc16
    lsr r1, r0, #8
    strb r1, [sp, #6]
    strb r0, [sp, #7]
    adr.w r0, joy_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w joy_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}joy_cfgw_done:
    add sp, #32
    pop.w {{r5, r6, pc}}

off_str:
""" + _ascii_asm("OFF") + "\non_str:\n" + _ascii_asm("ON") + f"""
joy_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
joy_register_input:
    @ INIT only; failure clears enabled (fail-closed).
    push.w {{lr}}
    movs r0, #0
    adr.w r1, joy_handler
    adds r1, #1
    mov r2, r4
{call('r3', input_register)}    cmp r0, #0
    beq.w joy_reg_done
    movs r0, #0
    str r0, [r4, #0xc]
joy_reg_done:
    pop.w {{pc}}
joy_handler:
    @ host contract: r0 = ctx (state), r1 = live report
    mov r2, r0
    mov r0, r1
    ldr r1, [r2, #0x14]
    movw r2, #0x4a01
    movt r2, #0x5a36
    cmp r1, r2
    bne.w joy_done
    movw r1, #0xf930
    movt r1, #0xc181
    ldr r1, [r1]
    cmp r1, #0
    beq.w joy_done
    ldr r2, [r1, #8]
    cmp r2, #0
    beq.w joy_done
    ldr r1, [r1, #0xc]
    cmp r1, #0
    beq.w joy_done
    ldr r1, [r1]
    cmp r1, #0
    beq.w joy_done
    ldr r1, [r1]
    movw r2, #2
    movt r2, #1
    cmp r1, r2
    beq.w joy_remap
    uxth r1, r1
    cmp r1, #3
    bne.w joy_done
    movw r1, #0xdf3c
    movt r1, #0xc183
    ldrb r1, [r1]
    cmp r1, #1
    bne.w joy_done
joy_remap:
    ldr r2, [r0, #8]
    and r3, r2, #0xf0
    tst.w r2, #0x8000
    bic r2, r2, #0xff
    bic r2, r2, #0x8000
    str r2, [r0, #8]
    ldr r2, [r0]
    orr.w r2, r2, r3
    str r2, [r0]
    beq.w joy_done
    ldr r2, [r0, #4]
    orr r2, r2, #1
    str r2, [r0, #4]
joy_done:
    bx lr
"""


def _enable_asm(man):
    # INIT (menu register success only): read JOY.CFG
    # (default ON), register the input handler (failure
    # clears enabled), arm the stable switch word.
    enable_asm = ("    bl joy_config_read\n"
                  "    bl joy_register_input\n"
                  "    bl joy_arm\n")
    return enable_asm


def pack_package(man, resident_id):
    check_labels(CONFIG, ())
    tail, relocs, init_off = build_tail(
        CONFIG, man, _joy_fns(man), _enable_asm(man),
        STATE_SIZE, LABEL_TABLES)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
