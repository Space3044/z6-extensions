"""LAMP.PATCH -- memory-card access lamp switch.

One row, 存储卡指示灯 / Memory card access lamp, default ON,
persisted in ``Z6\\LAMP.CFG``.  The English name is the Nikon
Z7/Z6 manual's own term; the manual's full Simplified Chinese
term is 存储卡存取指示灯, shortened here to the six-character
menu name the owner chose.  Traditional Chinese and every other
language get the English row, per the firmware language rule.

The hook itself is firmware-static (the loader's lamp host on
the stock light-on entry); this package carries no EDITS, no
timer, no input slot and no subpage group -- only the switch,
the card config and one lamp_set call per change.  ON is stock
behaviour exactly.  OFF means no new light-on request queues:
the lamp still lights as stock from power-on until this package
has loaded and its INIT has applied the persisted state --
suppression cannot begin earlier, because the flag lives in the
menu block, which only exists once a package has registered.  That interval is not a fixed
number of seconds: the loader waits with no fixed delay, polling
every 100 ms (attempts 1..50 require the stock GUI gate before
the card is even checked, from attempt 51 only the card), so it
lasts however long the interface and the card take to be ready.
A lamp already lit when switched off finishes that write, and
firmware-update blinking still shows.  With the lamp off there
is no visible "still writing" signal, so the card should only be removed after switching the
camera off (stock waits for the buffer before powering down).
Absent package = stock.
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
from meta_section import PKG_LAMP  # noqa: E402

CONFIG = dict(
    file="LAMP.PATCH", version=1,
    pkg=PKG_LAMP, name="LAMP",
    order_key=550,   # scheme B: last daily row, DEMO 600 after
    summary_prio=0,
    label=("存储卡指示灯", "Memory card access lamp"), flags=2,
    magic_ok=0x5A364C31,    # 'Z6L1'
    magic_full=0x5A364C46,  # 'Z6LF'
    magic_bad=0x5A364C42)   # 'Z6LB'
STATE_SIZE = 96
LABEL_TABLES = 1
assert CONFIG["label"] == ("存储卡指示灯",
                           "Memory card access lamp")


def _lamp_fns(man):
    """State (ctx): +0xc enabled (desired), +0x10 actions,
    +0x14 applied (last lamp_set succeeded).  INIT applies the
    persisted state right after menu_register, when the host's
    pre-finalize block pointer already exists; if that ever
    fails, value_fn retries once per menu render until it lands,
    so the row never claims a state the host has not taken for
    longer than one render.  No timer anywhere."""
    lamp_set = int(man["access_lamp"]["set"], 16)

    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    cfg_path = (b"A:\\Z6\\LAMP.CFG\0").ljust(16, b"\0")
    return f"""
value_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x14]
    cmp r0, #0
    bne.w lamp_value
    bl lamp_apply
lamp_value:
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w lamp_value_off
    adr.w r0, on_str
    pop.w {{r4, pc}}
lamp_value_off:
    adr.w r0, off_str
    pop.w {{r4, pc}}
summary_fn:
    movs r0, #0
    bx lr
action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0xc]
    eor.w r0, r0, #1
    str r0, [r4, #0xc]
    bl lamp_apply
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl lamp_config_write
    movs r0, #0
    pop.w {{r4, pc}}
lamp_apply:
    @ lamp_set(enabled); +0x14 = (rc == 0); preserves r4
    push.w {{lr}}
    ldr r0, [r4, #0xc]
    and.w r0, r0, #1
{call('r3', lamp_set)}    cmp r0, #0
    bne.w lamp_apply_no
    movs r0, #1
    b.w lamp_apply_done
lamp_apply_no:
    movs r0, #0
lamp_apply_done:
    str r0, [r4, #0x14]
    pop.w {{pc}}
lamp_crc16:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
lamp_crc_byte:
    cmp r5, #0
    beq.w lamp_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
lamp_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w lamp_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
lamp_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w lamp_crc_bit
    b.w lamp_crc_byte
lamp_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
lamp_config_read:
    @ -> enabled stored +0xc (default ON); preserves r4
    push.w {{r5, r6, r7, lr}}
    sub sp, #32
    adr.w r0, lamp_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w lamp_cfg_default
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w lamp_cfg_default
    ldr r0, [sp, #16]
    cmp r0, #8
    bne.w lamp_cfg_default
    ldr r0, [sp]
    movw r1, #0x365a
    movt r1, #0x414c
    cmp r0, r1
    bne.w lamp_cfg_default
    ldrb r6, [sp, #4]
    cmp r6, #1
    bhi.w lamp_cfg_default
    mov r0, sp
    movs r1, #6
    bl lamp_crc16
    ldrb r1, [sp, #6]
    lsl r1, r1, #8
    ldrb r2, [sp, #7]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w lamp_cfg_default
    mov r0, r6
    b.w lamp_cfg_done
lamp_cfg_default:
    movs r0, #1
lamp_cfg_done:
    str r0, [r4, #0xc]
    add sp, #32
    pop.w {{r5, r6, r7, pc}}
lamp_config_write:
    @ persist enabled to LAMP.CFG; preserves r4, failure silent
    push.w {{r5, r6, lr}}
    sub sp, #32
    movw r0, #0x365a
    movt r0, #0x414c
    str r0, [sp]
    ldr r0, [r4, #0xc]
    and.w r0, r0, #1
    strb r0, [sp, #4]
    movs r0, #0
    strb r0, [sp, #5]
    mov r0, sp
    movs r1, #6
    bl lamp_crc16
    lsr r1, r0, #8
    strb r1, [sp, #6]
    strb r0, [sp, #7]
    adr.w r0, lamp_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w lamp_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}lamp_cfgw_done:
    add sp, #32
    pop.w {{r5, r6, pc}}

lamp_code_end:
    .hword 0xde00   @ build_tail branch check stops here; data follows
    .balign 4
off_str:
""" + _ascii_asm("OFF") + "\non_str:\n" + _ascii_asm("ON") + f"""
lamp_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
"""


def _enable_asm(man):
    # INIT (menu register success only): read LAMP.CFG
    # (default ON) and apply it to the firmware lamp host.
    return ("    bl lamp_config_read\n"
            "    bl lamp_apply\n")


def pack_package(man, resident_id):
    check_labels(CONFIG, ())
    tail, relocs, init_off = build_tail(
        CONFIG, man, _lamp_fns(man), _enable_asm(man),
        STATE_SIZE, LABEL_TABLES)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
