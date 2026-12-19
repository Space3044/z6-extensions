"""GRID.PATCH -- aspect-ratio frame and framing grid.

Scheme B (2026-12-19): one main row 画幅与辅助线 / Aspect
ratio and grid (order 390) opening group 1 with 画幅 (21:9,
65:25, 4:3, 2.35:1), 比例, 框外遮挡, 辅助线 (2x2, 3x3, 4x4,
0.618 -- two lines per axis at 0.382/0.618), 线型.  Group 2 is
freed to SLOW.  Parent value by priority: frame on = ratio,
else grid on = pattern, else OFF.  Value column is 80 px =
4 halfwidth chars (annotated effect image), so right-column
values are short forms (21:9 / 2.6 / 4:3 / 2.35, .618) while
choice lists keep the full 65:25 / 2.35:1 / 0.618; the old
ratio+ and type> markers are dropped (they overflowed, and
mask/priority are visible in the subpage).  The firmware holds only four hooks, dispatch and
``grid_set``; the frame/crop/guide logic is here, registered as
a handler table.  No package means the stock path, untouched.

Frame and guides share the stock grid descriptor's one drawing
channel, so the aspect frame has priority: with a frame on,
only frame plus mask show and the guides wait.
Settings persist in ``Z6\\GRID.CFG``; default frame/guides
OFF, ratio 21:9, pattern 3x3.

v4 (2026-12-19; crop mark added in v3, its diagnostic log
removed here after camera verification):
裁切标记 / NEF crop mark, group 1 sixth row (order 350, after
框外遮挡).  Package-only, no new hook: an own worker task
``Z6GRID`` (the repository's first always-on sleep loop) polls
the stock capture-busy bytes and the full shutter press, and
after 1.5 s of stable idle diffs DCIM against the baseline
taken on activation and patches each new NEF's embedded XMP
in place with the Adobe crs: crop.  Logic and contracts in
crop_core.h/.c; this file keeps the menu row, GRID.CFG byte 9,
task creation and the stock-call wrappers.  No card log (same
rule as PIXEL/AF/REMOTE): GRID.LOG is never created, written
or touched and an old one on the card is left alone; apart
from GRID.CFG the only files opened are the NEFs being marked.
Mark defaults ON:
CFG byte 9 is 0 = legacy/unset (ON), 1 = ON, 2 = OFF, so an
old GRID.CFG gains the mark without a menu visit and the row
can still turn it off persistently.
"""
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from package_common import (CLOCK_NOW, F_CLOSE, F_LSEEK, F_MALLOC,
                            F_OPEN, F_READ, F_SCANDIR, F_WRITE,
                            _label_table_asm, _udiv, build_tail,
                            check_labels, desc_helpers, pack)  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "loader" / "src"))
from meta_section import PKG_GRID  # noqa: E402

CONFIG = dict(
    file="GRID.PATCH", version=4,
    pkg=PKG_GRID, name="GRID", order_key=390, summary_prio=0,
    flags=0x103,
    label=("画幅与辅助线", "Aspect ratio and grid"),
    magic_ok=0x5A364734,    # 'Z6G4'
    magic_full=0x5A364746,  # 'Z6GF'
    magic_bad=0x5A364742)   # 'Z6GB'
LABELS = {
    "aspect": ("画幅", "Aspect ratio"),
    "grid": ("辅助线", "Framing grid"),
    "ratio": ("比例", "Ratio"),
    "crop": ("框外遮挡", "Mask outside frame"),
    "type": ("线型", "Grid pattern"),
    "mark": ("裁切标记", "NEF crop mark"),
}
STATE_SIZE = 512
LABEL_TABLES = 7
HERE = Path(__file__).resolve().parent
MARKER = 0x4752504B                     # 'GRPK'
# Stock C 3.80 (contracts: PIXEL pixel_pkg.py, camera-proven
# there): capture idle bytes +1/+8/+0xe, capture-pending byte,
# live input report word0 (full press normal/vertical mask),
# task delay, task creation template/API.
CAP_STATE, CAP_BYTE, SW0 = 0xC18B84E0, 0xC20AA8E3, 0xC1F90DF8
FULL_MASK = 0x54000000
TASK_DELAY = 0x10170CCA
TASK_TEMPLATE, TASK_EVENT_CREATE = 0xC18FE314, 0x10171008
TASK_CREATE, TASK_ENTRY = 0x10170BF6, 0x10170CEC
TASK_START, TASK_SIGNAL = 0x10170D32, 0x10170D38
TASK_DELETE, TASK_EVENT_DELETE = 0x10036048, 0x10052F20
DCACHE_CLEAN = 0x101EBD3C


def _grid_fns(man):
    """GRID.PATCH TAIL functions (menu + config + grid handlers).

    Internal convention: r4 = package state, preserved by every
    grd_* helper.  State: +0x10 actions,
    +0x14 aspect_on, +0x18 ratio idx, +0x1c crop_on, +0x20
    grid_on, +0x24 grid type idx, +0x28 cfg_loaded, +0x2c
    grid_set rc, +0x30 ratio committed, +0x34 type committed.
    Descs: main 画幅
    +0x40 (generic init), main 辅助线 +0x60, aspect subs
    +0x80/+0xa0/+0xc0, grid subs +0xe0/+0x100, choice descs
    +0x120/+0x140, handler table +0x160
    (descs start at +0x40, handler table ends at +0x170).
    Crop mark: +0x170 mark_on, +0x174 unused (v3's diagnostic
    frame-drawn counter, removed in v4; the slot stays so no
    later offset moves), +0x178 worker client,
    +0x17c GrdWs malloc, +0x180 mark desc, +0x1a0 GrdOps
    (11 words); state 512.
    GRID.CFG 12B: 'Z6GR', aspect, ratio, crop, grid, type,
    mark (0 legacy=ON, 1 ON, 2 OFF), CRC16/XMODEM BE over
    first 10B.  Default frame/guides OFF, mark ON,
    ratio 21:9, type 3x3.  Aspect frame has descriptor priority
    over guide lines (one line set only).
    """
    choice_open = int(man["menu_host"]["choice_open"], 16)
    grid_set = int(man["grid"]["grid_set"], 16)

    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    def mov32(reg, val):
        return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{val >> 16:04x}\n")

    def utf16(text):
        return ", ".join(str(b) for b in
                         text.encode("utf-16-le") + b"\0\0")

    # Right-column short forms only, <=4 chars asserted
    # (value column 80 px, halfwidth step 20); index 0 = OFF,
    # 1..4 = ratio/pattern.  Choice lists below keep full names.
    _short = ("OFF", "21:9", "2.6", "4:3", "2.35",
              "2x2", "3x3", "4x4", ".618")
    assert all(len(t) <= 4 for t in _short), _short
    aspect_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                           for t in _short[:5])
    grid_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                         for t in ("OFF",) + _short[5:])
    onoff_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                          for t in ("OFF", "ON"))
    # Choice labels UTF-16 fixed width, marker on committed idx.
    ratio_labels = b"".join(
        (m + t).encode("utf-16-le").ljust(16, b"\0")
        for t in ("21:9", "65:25", "4:3", "2.35:1")
        for m in ("*", " "))
    type_labels = b"".join(
        (m + t).encode("utf-16-le").ljust(16, b"\0")
        for t in ("2×2", "3×3", "4×4", "0.618")
        for m in ("*", " "))
    cfg_path = (b"A:\\Z6\\GRID.CFG\0").ljust(16, b"\0")
    asm = f"""
    b.w grd_code_start
    .balign 4
    .hword 0xdeff
    .hword 0xdeff
grd_aspect_strs:
    .byte {", ".join(str(b) for b in aspect_strs)}
grd_grid_strs:
    .byte {", ".join(str(b) for b in grid_strs)}
grd_onoff_strs:
    .byte {", ".join(str(b) for b in onoff_strs)}
grd_ratio_labels:
    .byte {", ".join(str(b) for b in ratio_labels)}
grd_type_labels:
    .byte {", ".join(str(b) for b in type_labels)}
grd_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
grd_ratio_table:
    .byte 21, 9, 65, 25, 4, 3, 47, 20
    .balign 4
grd_type_table:
    .word 1, 1, 2, 1, 2
    .word 2, 1, 3, 1, 3
    .word 3, 1, 4, 1, 4
    .word 2, 25033, 65536, 15474, 65536
{_label_table_asm("grd_grid_label_str", LABELS["grid"])}{_label_table_asm("grd_aspect_label_str", LABELS["aspect"])}{_label_table_asm("grd_ratio_label_str", LABELS["ratio"])}{_label_table_asm("grd_crop_label_str", LABELS["crop"])}{_label_table_asm("grd_type_label_str", LABELS["type"])}{_label_table_asm("grd_mark_label_str", LABELS["mark"])}
    .balign 4
grd_code_start:
value_fn:
    @ parent value by priority: frame on = ratio short,
    @ else grid on = pattern short, else OFF
    ldr r1, [r0, #0x14]
    cmp r1, #0
    beq.w grd_val_grid
    ldr r1, [r0, #0x18]
    cmp r1, #3
    bls.w grd_val_ratio
    movs r1, #0
grd_val_ratio:
    adds r1, #1
    adr.w r0, grd_aspect_strs
    add.w r0, r0, r1, lsl #3
    bx lr
grd_val_grid:
    ldr r1, [r0, #0x20]
    cmp r1, #0
    beq.w grd_val_off
    ldr r1, [r0, #0x24]
    cmp r1, #3
    bls.w grd_val_type
    movs r1, #1
grd_val_type:
    adds r1, #1
    adr.w r0, grd_grid_strs
    add.w r0, r0, r1, lsl #3
    bx lr
grd_val_off:
    adr.w r0, grd_aspect_strs
    bx lr
summary_fn:
    movs r0, #0
    bx lr
action_fn:
    @ subpage entry normally intercepts; fallback no-op
    movs r0, #0
    bx lr
grd_aspect_switch_value_fn:
    ldr r0, [r0, #0x14]
    cmp r0, #1
    bls.w grd_asw_ok
    movs r0, #0
grd_asw_ok:
    adr.w r1, grd_onoff_strs
    add.w r0, r1, r0, lsl #3
    bx lr
grd_aspect_switch_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl grd_toggle_aspect
    movs r0, #0
    pop.w {{r4, pc}}
grd_ratio_value_fn:
    ldr r0, [r0, #0x18]
    cmp r0, #3
    bls.w grd_rval_ok
    movs r0, #0
grd_rval_ok:
    adds r0, #1
    adr.w r1, grd_aspect_strs
    add.w r0, r1, r0, lsl #3
    bx lr
grd_ratio_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0x120
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
grd_crop_value_fn:
    ldr r0, [r0, #0x1c]
    cmp r0, #1
    bls.w grd_cval_ok
    movs r0, #0
grd_cval_ok:
    adr.w r1, grd_onoff_strs
    add.w r0, r1, r0, lsl #3
    bx lr
grd_crop_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x1c]
    eor.w r0, r0, #1
    str r0, [r4, #0x1c]
    bl grd_changed
    movs r0, #0
    pop.w {{r4, pc}}
grd_mark_value_fn:
    ldr r0, [r0, #0x170]
    cmp r0, #1
    bls.w grd_mval_ok
    movs r0, #0
grd_mval_ok:
    adr.w r1, grd_onoff_strs
    add.w r0, r1, r0, lsl #3
    bx lr
grd_mark_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x170]
    eor.w r0, r0, #1
    str r0, [r4, #0x170]
    bl grd_changed
    bl grd_ensure_worker
    movs r0, #0
    pop.w {{r4, pc}}
grd_grid_switch_value_fn:
    ldr r0, [r0, #0x20]
    cmp r0, #1
    bls.w grd_gsw_ok
    movs r0, #0
grd_gsw_ok:
    adr.w r1, grd_onoff_strs
    add.w r0, r1, r0, lsl #3
    bx lr
grd_grid_switch_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl grd_toggle_grid
    movs r0, #0
    pop.w {{r4, pc}}
grd_type_value_fn:
    ldr r0, [r0, #0x24]
    cmp r0, #3
    bls.w grd_tval_ok
    movs r0, #1
grd_tval_ok:
    adds r0, #1
    adr.w r1, grd_grid_strs
    add.w r0, r1, r0, lsl #3
    bx lr
grd_type_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0x140
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
grd_ratio_count_fn:
    movs r0, #4
    bx lr
grd_ratio_current_fn:
    ldr r0, [r0, #0x30]
    cmp r0, #3
    bls.w grd_rcur_ok
    movs r0, #0
grd_rcur_ok:
    bx lr
grd_ratio_label_fn:
    ldr r2, [r0, #0x30]
    cmp r2, #3
    bls.w grd_rlab_ok
    movs r2, #0
grd_rlab_ok:
    cmp r1, #3
    bls.w grd_rlab_idx
    movs r1, #0
grd_rlab_idx:
    adds r1, r1, r1
    cmp r2, r1, lsr #1
    beq.w grd_rlab_ptr
    adds r1, #1
grd_rlab_ptr:
    adr.w r0, grd_ratio_labels
    add.w r0, r0, r1, lsl #4
    bx lr
grd_ratio_preview_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w grd_rprev_done
    str r1, [r4, #0x18]
    bl grd_apply
grd_rprev_done:
    movs r0, #0
    pop.w {{r4, pc}}
grd_ratio_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w grd_rset_done
    str r1, [r4, #0x18]
    str r1, [r4, #0x30]
    bl grd_changed
grd_rset_done:
    movs r0, #0
    pop.w {{r4, pc}}
grd_type_count_fn:
    movs r0, #4
    bx lr
grd_type_current_fn:
    ldr r0, [r0, #0x34]
    cmp r0, #3
    bls.w grd_tcur_ok
    movs r0, #1
grd_tcur_ok:
    bx lr
grd_type_label_fn:
    ldr r2, [r0, #0x34]
    cmp r2, #3
    bls.w grd_tlab_ok
    movs r2, #1
grd_tlab_ok:
    cmp r1, #3
    bls.w grd_tlab_idx
    movs r1, #0
grd_tlab_idx:
    adds r1, r1, r1
    cmp r2, r1, lsr #1
    beq.w grd_tlab_ptr
    adds r1, #1
grd_tlab_ptr:
    adr.w r0, grd_type_labels
    add.w r0, r0, r1, lsl #4
    bx lr
grd_type_preview_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w grd_tprev_done
    str r1, [r4, #0x24]
    bl grd_apply
grd_tprev_done:
    movs r0, #0
    pop.w {{r4, pc}}
grd_type_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w grd_tset_done
    str r1, [r4, #0x24]
    str r1, [r4, #0x34]
    bl grd_changed
grd_tset_done:
    movs r0, #0
    pop.w {{r4, pc}}
grd_toggle_aspect:
    push.w {{lr}}
    ldr r0, [r4, #0x14]
    eor.w r0, r0, #1
    str r0, [r4, #0x14]
    bl grd_changed
    pop.w {{pc}}
grd_toggle_grid:
    push.w {{lr}}
    ldr r0, [r4, #0x20]
    eor.w r0, r0, #1
    str r0, [r4, #0x20]
    bl grd_changed
    pop.w {{pc}}
grd_changed:
    @ persist + apply + action count (menu change path)
    push.w {{lr}}
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl grd_config_write
    bl grd_apply
    pop.w {{pc}}
grd_apply:
    @ pack cfg, register handler table via firmware grid_set
    push.w {{lr}}
    ldr r0, [r4, #0x14]
    and.w r0, r0, #1
    ldr r1, [r4, #0x18]
    and.w r1, r1, #3
    orr.w r0, r0, r1, lsl #1
    ldr r1, [r4, #0x1c]
    and.w r1, r1, #1
    orr.w r0, r0, r1, lsl #3
    ldr r1, [r4, #0x20]
    and.w r1, r1, #1
    orr.w r0, r0, r1, lsl #4
    ldr r1, [r4, #0x24]
    and.w r1, r1, #3
    orr.w r0, r0, r1, lsl #5
    add.w r1, r4, #0x160
{call('r3', grid_set)}    str r0, [r4, #0x2c]
    pop.w {{pc}}
grd_boot:
    push.w {{lr}}
    movs r0, #0
    str r0, [r4, #0x14]
    str r0, [r4, #0x18]
    str r0, [r4, #0x1c]
    str r0, [r4, #0x20]
    movs r0, #1
    str r0, [r4, #0x24]
    str r0, [r4, #0x170]
    bl grd_config_read
    ldr r0, [r4, #0x18]
    str r0, [r4, #0x30]
    ldr r0, [r4, #0x24]
    str r0, [r4, #0x34]
    add.w r0, r4, #0x160
    adr.w r1, grd_frame_handler
    adds r1, #1
    str r1, [r0]
    adr.w r1, grd_crop_handler
    adds r1, #1
    str r1, [r0, #4]
    str r4, [r0, #8]
    adr.w r1, grd_suppress_handler
    adds r1, #1
    str r1, [r0, #12]
    bl grd_apply
    bl grd_build_ops
    bl grd_ensure_worker
    pop.w {{pc}}
grd_crc16:
    @ r0 = ptr, r1 = len -> r0 = CRC-16/XMODEM
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
grd_crc_byte:
    cmp r5, #0
    beq.w grd_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
grd_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w grd_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
grd_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w grd_crc_bit
    b.w grd_crc_byte
grd_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
grd_config_read:
    push.w {{r5, r6, lr}}
    sub sp, #32
    adr.w r0, grd_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w grd_cfg_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #12
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w grd_cfg_done
    ldr r0, [sp, #16]
    cmp r0, #12
    bne.w grd_cfg_done
    ldr r0, [sp]
{mov32('r1', 0x5247365A)}    cmp r0, r1
    bne.w grd_cfg_done
    mov r0, sp
    movs r1, #10
    bl grd_crc16
    ldrb r1, [sp, #10]
    lsl r1, r1, #8
    ldrb r2, [sp, #11]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w grd_cfg_done
    ldrb r0, [sp, #5]
    cmp r0, #3
    bhi.w grd_cfg_done
    ldrb r0, [sp, #8]
    cmp r0, #3
    bhi.w grd_cfg_done
    ldrb r0, [sp, #4]
    and.w r0, r0, #1
    str r0, [r4, #0x14]
    ldrb r0, [sp, #5]
    str r0, [r4, #0x18]
    ldrb r0, [sp, #6]
    and.w r0, r0, #1
    str r0, [r4, #0x1c]
    ldrb r0, [sp, #7]
    and.w r0, r0, #1
    str r0, [r4, #0x20]
    ldrb r0, [sp, #8]
    str r0, [r4, #0x24]
    ldrb r0, [sp, #9]
    cmp r0, #2
    beq.w grd_cfg_mark_off
    movs r0, #1
    b.w grd_cfg_mark_set
grd_cfg_mark_off:
    movs r0, #0
grd_cfg_mark_set:
    str r0, [r4, #0x170]
    movs r0, #1
    str r0, [r4, #0x28]
grd_cfg_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
grd_config_write:
    push.w {{r5, r6, lr}}
    sub sp, #32
{mov32('r0', 0x5247365A)}    str r0, [sp]
    ldr r0, [r4, #0x14]
    strb r0, [sp, #4]
    ldr r0, [r4, #0x18]
    strb r0, [sp, #5]
    ldr r0, [r4, #0x1c]
    strb r0, [sp, #6]
    ldr r0, [r4, #0x20]
    strb r0, [sp, #7]
    ldr r0, [r4, #0x24]
    strb r0, [sp, #8]
    ldr r0, [r4, #0x170]
    cmp r0, #0
    beq.w grd_cfgw_mark_off
    movs r0, #1
    b.w grd_cfgw_mark_set
grd_cfgw_mark_off:
    movs r0, #2
grd_cfgw_mark_set:
    strb r0, [sp, #9]
    mov r0, sp
    movs r1, #10
    bl grd_crc16
    lsr r1, r0, #8
    strb r1, [sp, #10]
    strb r0, [sp, #11]
    adr.w r0, grd_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w grd_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #12
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}grd_cfgw_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
grd_frame_calc:
    @ r0=w, r1=h, r2=ratio idx -> r0=fw, r1=fh, r2=xoff, r3=yoff
    @ inscribed centred frame, even-aligned size/offset
    push.w {{r5, r6, r7, r8, lr}}
    mov r5, r0
    mov r6, r1
    cmp r2, #3
    bls.w grd_fc_idx
    movs r2, #0
grd_fc_idx:
    adr.w r7, grd_ratio_table
    adds r7, r7, r2, lsl #1
    ldrb r7, [r7]
    adr.w r8, grd_ratio_table
    adds r8, r8, r2, lsl #1
    ldrb r8, [r8, #1]
    mul r0, r5, r8
    mul r1, r6, r7
    cmp r0, r1
    bhi.w grd_fc_h
    mov r0, r5
    mul r1, r5, r8
{_udiv(1, 1, 7)}    b.w grd_fc_even
grd_fc_h:
    mul r0, r6, r7
{_udiv(0, 0, 8)}    mov r1, r6
grd_fc_even:
    bic.w r0, r0, #1
    bic.w r1, r1, #1
    cmp r0, #2
    bhs.w grd_fc_fw_ok
    movs r0, #2
grd_fc_fw_ok:
    cmp r1, #2
    bhs.w grd_fc_fh_ok
    movs r1, #2
grd_fc_fh_ok:
    subs r2, r5, r0
    lsr r2, r2, #1
    bic.w r2, r2, #1
    subs r3, r6, r1
    lsr r3, r3, #1
    bic.w r3, r3, #1
    pop.w {{r5, r6, r7, r8, pc}}
grd_suppress_handler:
    @ ctx, which (0=h,1=v), template -> line count (0 = suppress)
    ldr r3, [r0, #0x14]
    cmp r3, #0
    bne.w grd_sup_zero
    ldr r3, [r0, #0x20]
    cmp r3, #0
    bne.w grd_sup_zero
    movs r3, #12
    mul r3, r3, r1
    adds r3, #0xa
    ldrh r0, [r2, r3]
    bx lr
grd_sup_zero:
    movs r0, #0
    bx lr
grd_frame_handler:
    @ ctx, mode bit (1/2/4), desc 0xc2020f08; locals on stack:
    @ +0 x0, +4 y0, +8 w, +12 h, +16 line width, +20 count
    push.w {{r4, r5, r6, r7, r8, lr}}
    sub sp, #32
    mov r4, r0
    mov r5, r1
    mov r6, r2
    cmp r5, #1
    beq.w grd_fh_gate
    cmp r5, #2
    beq.w grd_fh_gate
    cmp r5, #4
    bne.w grd_fh_done
grd_fh_gate:
{mov32('r0', 0xC2020F08)}    cmp r6, r0
    bne.w grd_fh_done
    ldr r0, [r4, #0x14]
    cmp r0, #0
    bne.w grd_fh_active
    ldr r0, [r4, #0x20]
    cmp r0, #0
    beq.w grd_fh_done
grd_fh_active:
    ldr r0, [r6, #0x20]
{call('r3', 0x1020CDC4)}    str r0, [sp]
    ldr r0, [r6, #0x24]
{call('r3', 0x1020CDC4)}    str r0, [sp, #4]
    ldr r0, [r6, #0x28]
{call('r3', 0x1020CDC4)}    ldr r1, [sp]
    subs r0, r0, r1
    str r0, [sp, #8]
    ldr r0, [r6, #0x2c]
{call('r3', 0x1020CDC4)}    ldr r1, [sp, #4]
    subs r0, r0, r1
    str r0, [sp, #12]
    ldr r0, [sp, #8]
    cmp r0, #16
    blo.w grd_fh_done
    movw r1, #4096
    cmp r0, r1
    bhi.w grd_fh_done
    ldr r0, [sp, #12]
    cmp r0, #16
    blo.w grd_fh_done
    movw r1, #4096
    cmp r0, r1
    bhi.w grd_fh_done
    ldrh r0, [r6, #0x1a]
    adds r0, #1
    bic.w r0, r0, #1
    cmp r0, #2
    bhs.w grd_fh_lw_lo
    movs r0, #2
grd_fh_lw_lo:
    cmp r0, #16
    bls.w grd_fh_lw_ok
    movs r0, #16
grd_fh_lw_ok:
    str r0, [sp, #16]
    strh r0, [r6, #0x1a]
    @ normalised lw written back to desc+0x1a (reference
    @ Grid.BIN file 0x3dc2); without it mask1 t=1 draws 1px
    @ while steps use lw=2 (left line at edge, tinted)
    ldr r0, [r4, #0x14]
    cmp r0, #0
    bne.w grd_fh_aspect
    b.w grd_fh_grid
grd_fh_aspect:
    ldr r0, [sp, #8]
    ldr r1, [sp, #12]
    ldr r2, [r4, #0x18]
    bl grd_frame_calc
    mov r7, r0
    mov r8, r1
    ldr r0, [sp]
    adds r0, r0, r2
    strh r0, [r6]
    strh r0, [r6, #0xc]
    ldr r1, [sp, #4]
    adds r1, r1, r3
    strh r1, [r6, #2]
    strh r1, [r6, #0xe]
    str r7, [r6, #4]
    str r8, [r6, #0x10]
    ldr r0, [sp, #16]
    subs r1, r8, r0
    strh r1, [r6, #8]
    subs r1, r7, r0
    strh r1, [r6, #0x14]
    movs r0, #2
    strh r0, [r6, #0xa]
    strh r0, [r6, #0x16]
    b.w grd_fh_done
grd_fh_grid:
    ldr r0, [r4, #0x24]
    cmp r0, #3
    bls.w grd_fh_type
    movs r0, #1
grd_fh_type:
    adr.w r7, grd_type_table
    add.w r7, r7, r0, lsl #2
    add.w r7, r7, r0, lsl #4
    ldr r0, [r7]
    str r0, [sp, #20]
    ldr r0, [sp, #12]
    ldr r1, [r7, #4]
    mul r0, r0, r1
    ldr r1, [r7, #8]
{_udiv(0, 0, 1)}    bic.w r0, r0, #1
    ldr r1, [sp, #4]
    adds r0, r0, r1
    strh r0, [r6, #2]
    ldr r0, [sp, #12]
    ldr r1, [r7, #12]
    mul r0, r0, r1
    ldr r1, [r7, #16]
{_udiv(0, 0, 1)}    bic.w r0, r0, #1
    cmp r0, #4
    bhs.w grd_fh_dy_ok
    movs r0, #4
grd_fh_dy_ok:
    strh r0, [r6, #8]
    ldr r0, [sp, #8]
    ldr r1, [r7, #4]
    mul r0, r0, r1
    ldr r1, [r7, #8]
{_udiv(0, 0, 1)}    bic.w r0, r0, #1
    ldr r1, [sp]
    adds r0, r0, r1
    strh r0, [r6, #0xc]
    ldr r0, [sp, #8]
    ldr r1, [r7, #12]
    mul r0, r0, r1
    ldr r1, [r7, #16]
{_udiv(0, 0, 1)}    bic.w r0, r0, #1
    cmp r0, #4
    bhs.w grd_fh_dx_ok
    movs r0, #4
grd_fh_dx_ok:
    strh r0, [r6, #0x14]
    ldr r0, [sp]
    strh r0, [r6]
    ldr r0, [sp, #4]
    strh r0, [r6, #0xe]
    ldr r0, [sp, #8]
    str r0, [r6, #4]
    ldr r0, [sp, #12]
    str r0, [r6, #0x10]
    ldr r0, [sp, #20]
    strh r0, [r6, #0xa]
    strh r0, [r6, #0x16]
grd_fh_done:
    add sp, #32
    pop.w {{r4, r5, r6, r7, r8, pc}}
grd_crop_handler:
    @ ctx, obj, desc -> stock display-program result; locals:
    @ +0 w, +4 h, +8 stride0, +12 stride1, +16 fw, +20 fh,
    @ +24 xoff, +28 yoff, +32 fb0, +36 fb1, +40 origin_x,
    @ +44 origin_y, +48 stack copy of desc (0x17B), sp size 80.
    @ Reference semantics (Grid.BIN crop handler + stock desc):
    @ all gates pass or stock gets the original desc with zero
    @ fb changes; original desc is never modified.  On success
    @ the copy shrinks w/h AND moves origin by (xoff,yoff) so
    @ the window stays centred, fb sources offset to match.
    @ State gate is [0x20145620] bit0 (reference lsls #31 /
    @ bpl stock), NOT the sign bit.  Any gate failure falls
    @ through to the stock call with the original desc.
    push.w {{r4, r5, r6, r7, r8, lr}}
    sub sp, #80
    mov r4, r0
    mov r5, r1
    mov r6, r2
    ldr r0, [r4, #0x14]
    cmp r0, #0
    beq.w grd_crop_stock
    ldr r0, [r4, #0x1c]
    cmp r0, #0
    beq.w grd_crop_stock
    cmp r5, #0
    beq.w grd_crop_stock
    cmp r6, #0
    beq.w grd_crop_stock
    ldr r0, [r6]
{mov32('r1', 0x03000004)}    cmp r0, r1
    bne.w grd_crop_stock
    ldrb r0, [r6, #4]
    ldrb r1, [r6, #5]
    orr.w r0, r0, r1
    ldrb r1, [r6, #6]
    orr.w r0, r0, r1
    ldrb r1, [r6, #0x14]
    orr.w r0, r0, r1
    ldrb r1, [r6, #0x15]
    orr.w r0, r0, r1
    ldrb r1, [r6, #0x16]
    orr.w r0, r0, r1
    cmp r0, #0
    bne.w grd_crop_stock
{mov32('r0', 0xC180A57C)}    ldr r0, [r0]
    cmp r0, r5
    bne.w grd_crop_stock
    ldr r0, [r5, #4]
    movw r1, #0x4000
    cmp r0, r1
    bne.w grd_crop_stock
{mov32('r0', 0x20145620)}    ldr r0, [r0]
    tst.w r0, #1
    beq.w grd_crop_stock
{mov32('r0', 0x20144260)}    ldr r0, [r0]
{mov32('r1', 0x00030300)}    tst.w r0, r1
    bne.w grd_crop_stock
    ldrh r0, [r6, #8]
    str r0, [sp]
    movw r1, #0x82
    cmp r0, r1
    blo.w grd_crop_stock
    movw r1, #0x1000
    cmp r0, r1
    bhi.w grd_crop_stock
    ldrh r0, [r6, #0xa]
    str r0, [sp, #4]
    movw r1, #0x12
    cmp r0, r1
    blo.w grd_crop_stock
    movw r1, #0x870
    cmp r0, r1
    bhi.w grd_crop_stock
    ldrh r0, [r6, #0x10]
    str r0, [sp, #40]
    ldrh r0, [r6, #0x12]
    str r0, [sp, #44]
    ldr r0, [sp]
    ldr r1, [sp, #4]
    orr.w r0, r0, r1
    ldr r1, [sp, #40]
    orr.w r0, r0, r1
    ldr r1, [sp, #44]
    orr.w r0, r0, r1
    tst.w r0, #1
    bne.w grd_crop_stock
    ldrh r0, [r6, #0xc]
    str r0, [sp, #8]
    ldrh r0, [r6, #0xe]
    str r0, [sp, #12]
    ldr r0, [sp, #8]
    ldr r1, [sp]
    cmp r0, r1
    blo.w grd_crop_stock
    movw r1, #0x4000
    cmp r0, r1
    bhi.w grd_crop_stock
    ldr r0, [sp, #12]
    ldr r1, [sp]
    cmp r0, r1
    blo.w grd_crop_stock
    movw r1, #0x4000
    cmp r0, r1
    bhi.w grd_crop_stock
{mov32('r0', 0x2014532C)}    ldr r0, [r0]
    ldr r1, [sp]
    ldr r2, [sp, #40]
    adds r1, r1, r2
    cmp r1, r0
    bhi.w grd_crop_stock
{mov32('r0', 0x20145328)}    ldr r0, [r0]
    ldr r1, [sp, #4]
    ldr r2, [sp, #44]
    adds r1, r1, r2
    cmp r1, r0
    bhi.w grd_crop_stock
    ldr r0, [sp]
    ldr r1, [sp, #4]
    ldr r2, [r4, #0x18]
    bl grd_frame_calc
    str r0, [sp, #16]
    str r1, [sp, #20]
    str r2, [sp, #24]
    str r3, [sp, #28]
    ldr r0, [sp, #16]
    ldr r1, [sp]
    cmp r0, r1
    bne.w grd_crop_changed
    ldr r0, [sp, #20]
    ldr r1, [sp, #4]
    cmp r0, r1
    beq.w grd_crop_stock
grd_crop_changed:
    add r7, sp, #48
    ldr r0, [r6]
    str r0, [r7]
    ldr r0, [r6, #4]
    str r0, [r7, #4]
    ldr r0, [r6, #8]
    str r0, [r7, #8]
    ldr r0, [r6, #12]
    str r0, [r7, #12]
    ldr r0, [r6, #16]
    str r0, [r7, #16]
    ldrh r0, [r6, #0x14]
    strh r0, [r7, #0x14]
    ldrb r0, [r6, #0x16]
    strb r0, [r7, #0x16]
    ldr r0, [sp, #16]
    strh r0, [r7, #8]
    ldr r0, [sp, #20]
    strh r0, [r7, #0xa]
    ldr r0, [sp, #40]
    ldr r1, [sp, #24]
    adds r0, r0, r1
    strh r0, [r7, #0x10]
    ldr r0, [sp, #44]
    ldr r1, [sp, #28]
    adds r0, r0, r1
    strh r0, [r7, #0x12]
    mov r0, r7
{call('r3', 0x1025A8AC)}    cmp r0, #0
    beq.w grd_crop_stock
    mov r0, r5
    movs r1, #0
    movs r2, #0
{call('r3', 0x102435B8)}    cmp r0, #0
    beq.w grd_crop_stock
    str r0, [sp, #32]
    mov r0, r5
    movs r1, #1
    movs r2, #0
{call('r3', 0x102435B8)}    cmp r0, #0
    beq.w grd_crop_stock
    str r0, [sp, #36]
    ldr r0, [sp, #28]
    ldr r1, [sp, #8]
    mul r0, r0, r1
    ldr r1, [sp, #24]
    adds r3, r0, r1
    ldr r0, [sp, #32]
    adds r3, r3, r0
    mov r0, r5
    movs r1, #0
    movs r2, #0
{call('r12', 0x10243598)}    cmp r0, #0
    bne.w grd_crop_restore
    ldr r0, [sp, #28]
    lsr r0, r0, #1
    ldr r1, [sp, #12]
    mul r0, r0, r1
    ldr r1, [sp, #24]
    adds r3, r0, r1
    ldr r0, [sp, #36]
    adds r3, r3, r0
    mov r0, r5
    movs r1, #1
    movs r2, #0
{call('r12', 0x10243598)}    cmp r0, #0
    bne.w grd_crop_restore
    mov r0, r5
    mov r1, r7
{call('r3', 0x10243606)}    cmp r0, #0
    beq.w grd_crop_ok
grd_crop_restore:
    ldr r3, [sp, #32]
    mov r0, r5
    movs r1, #0
    movs r2, #0
{call('r12', 0x10243598)}    ldr r3, [sp, #36]
    mov r0, r5
    movs r1, #1
    movs r2, #0
{call('r12', 0x10243598)}grd_crop_stock:
    mov r0, r5
    mov r1, r6
{call('r3', 0x10243606)}grd_crop_done:
    add sp, #80
    pop.w {{r4, r5, r6, r7, r8, pc}}
grd_crop_ok:
    @ preserve r0 (stock result 0)
    b.w grd_crop_done
"""
    return asm + _crop_glue(call, mov32)


def _build_blob():
    """crop_core.c -> PIC Thumb blob (REMOTE/AF shape: .text
    only, no undefined symbols; rebuilt every time)."""
    with tempfile.TemporaryDirectory(prefix="grid-") as td:
        td = Path(td)
        ld = td / "blob.ld"
        ld.write_text(
            "SECTIONS { . = 0; .text : { *(.text) *(.text*) "
            "*(.rodata*) } /DISCARD/ : { *(.ARM.exidx) "
            "*(.comment) *(.note*) *(.ARM.attributes) } }\n")
        subprocess.run(
            [os.environ.get("Z6_CLANG", "clang"),
             "-target", "thumbv7em-none-eabi", "-mcpu=cortex-m7",
             "-mthumb", "-Os", "-ffreestanding", "-fno-builtin",
             "-fno-stack-protector", "-fno-jump-tables", "-fPIC",
             "-Wall", "-Wextra", "-Werror",
             "-c", str(HERE / "crop_core.c"), "-o", str(td / "a.o")],
            check=True)
        subprocess.run([os.environ.get("Z6_LD_LLD", "ld.lld"),
                        "-T", str(ld), "-o", str(td / "a.elf"),
                        str(td / "a.o")], check=True, capture_output=True)
        nm = subprocess.run(["nm", str(td / "a.elf")], check=True,
                            capture_output=True, text=True).stdout
        assert not [l for l in nm.splitlines() if " U " in l], nm
        offs = {m.group(2): int(m.group(1), 16) & ~1
                for m in map(lambda l: re.match(r"([0-9a-f]+) T (\w+)", l),
                             nm.splitlines()) if m}
        d = (td / "a.elf").read_bytes()
        e_shoff, = struct.unpack_from("<I", d, 32)
        es, enum, estr = struct.unpack_from("<HHH", d, 46)
        secs = [struct.unpack_from("<IIIIIIIIII", d, e_shoff + i * es)
                for i in range(enum)]
        strtab = secs[estr][4]
        blob, names = None, []
        for sec in secs:
            if sec[1] == 0 or sec[5] == 0:
                continue
            name = d[strtab + sec[0]:
                     d.index(b"\0", strtab + sec[0])].decode()
            if name.startswith((".symtab", ".strtab", ".shstrtab")):
                continue
            names.append(name)
            if name == ".text":
                blob = d[sec[4]:sec[4] + sec[5]]
        assert names == [".text"], f"only .text allowed: {names}"
        fns = ("grd_worker", "grd_scan_cb")
        assert blob and all(f in offs for f in fns), offs
        return blob, {f: offs[f] for f in fns}


def _crop_glue(call, mov32):
    """Crop-mark worker glue: GrdOps wrappers (every stock call behind
    an r4-r11-preserving wrapper, PIXEL ops shape), task
    creation (pix_ensure_worker shape, name Z6GRID, signalled
    once at creation; the C loop never returns), scandir
    callback trampoline, C blob.  Worker creation at INIT has
    REMOTE/AF precedent; a failed creation is retried from the
    mark menu row.  The workspace is malloc'd in the worker,
    never in INIT."""
    blob, offs = _build_blob()
    stubs = ""
    for name in ("grd_worker", "grd_scan_cb"):
        stubs += (f"c_{name}:\n    adr.w r12, grd_blob_lit\n"
                  f"    ldr r12, [r12, #4]\n")
        n = offs[name] + 1
        while n:
            stubs += f"    addw r12, r12, #{min(n, 4095)}\n"
            n -= min(n, 4095)
        stubs += "    bx r12\n"
    ops = ("grd_ops_open_mode", "grd_ops_read", "grd_ops_write",
           "grd_ops_seek", "grd_ops_close", "grd_ops_scandir",
           "grd_ops_delay", "grd_ops_now", "grd_ops_config",
           "grd_ops_busy")
    build_ops = "".join(
        f"    adr.w r0, {name}\n    adds r0, #1\n"
        f"    str r0, [r5, #{4 + 4 * i}]\n"
        for i, name in enumerate(ops))
    wrap = "push.w {r4, r5, r6, r7, r8, r9, r10, r11, lr}"
    unwrap = "pop.w {r4, r5, r6, r7, r8, r9, r10, r11, pc}"
    return f"""
grd_build_ops:
    @ r4 = state; GrdOps at +0x1a0, ctx first
    add.w r5, r4, #0x1a0
    str r4, [r5]
{build_ops}    bx lr
grd_ops_open_mode:
    {wrap}
    sub sp, #4
    mov r0, r1
    cmp r2, #0
    beq.w grd_om_read
    cmp r2, #2
    beq.w grd_om_rw
    movw r1, #0x302
    b.w grd_om_go
grd_om_rw:
    movs r1, #2
    b.w grd_om_go
grd_om_read:
    movs r1, #0
grd_om_go:
    movs r2, #0x20
{call('r3', F_OPEN)}    add sp, #4
    {unwrap}
grd_ops_read:
    {wrap}
    sub sp, #12
    mov r0, r1
    mov r1, r2
    mov r2, r3
    add r3, sp, #4
{call('r12', F_READ)}    cmp r0, #0
    blt.w grd_read_fail
    ldr r0, [sp, #4]
    b.w grd_read_done
grd_read_fail:
    movs r0, #-1
grd_read_done:
    add sp, #12
    {unwrap}
grd_ops_write:
    {wrap}
    sub sp, #12
    mov r0, r1
    mov r1, r2
    mov r2, r3
    add r3, sp, #4
{call('r12', F_WRITE)}    cmp r0, #0
    blt.w grd_write_fail
    ldr r0, [sp, #4]
    b.w grd_write_done
grd_write_fail:
    movs r0, #-1
grd_write_done:
    add sp, #12
    {unwrap}
grd_ops_seek:
    {wrap}
    sub sp, #12
    mov r0, r1
    mov r1, r2
    mov r2, r3
    add r3, sp, #4
{call('r12', F_LSEEK)}    cmp r0, #1
    bne.w grd_seek_fail
    ldr r0, [sp, #4]
    b.w grd_seek_done
grd_seek_fail:
    movs r0, #-1
grd_seek_done:
    add sp, #12
    {unwrap}
grd_ops_close:
    {wrap}
    sub sp, #4
    mov r0, r1
{call('r3', F_CLOSE)}    add sp, #4
    {unwrap}
grd_ops_scandir:
    {wrap}
    sub sp, #4
    mov r0, r1
    mov r1, r2
    adr.w r2, grd_scan_tramp
    adds r2, #1
{call('r3', F_SCANDIR)}    add sp, #4
    {unwrap}
grd_ops_delay:
    {wrap}
    sub sp, #4
    mov r0, r1
{call('r3', TASK_DELAY)}    add sp, #4
    {unwrap}
grd_ops_now:
    {wrap}
    sub sp, #12
    add r0, sp, #4
{call('r3', CLOCK_NOW)}    ldr r0, [sp, #8]
    add sp, #12
    {unwrap}
grd_ops_config:
    @ (ctx=state, out[3]) aspect, ratio, mark
    ldr r2, [r0, #0x14]
    str r2, [r1]
    ldr r2, [r0, #0x18]
    str r2, [r1, #4]
    ldr r2, [r0, #0x170]
    str r2, [r1, #8]
    bx lr
grd_ops_busy:
    @ busy bytes +1/+8/+0xe in bits 0/8/16, bit24 capture
    @ pending byte, bit25 full press (normal/vertical)
{mov32('r1', CAP_STATE)}    ldrb r0, [r1, #1]
    ldrb r2, [r1, #8]
    orr.w r0, r0, r2, lsl #8
    ldrb r2, [r1, #0xe]
    orr.w r0, r0, r2, lsl #16
{mov32('r1', CAP_BYTE)}    ldrb r2, [r1]
    cmp r2, #0
    beq.w grd_busy_sw
    movw r2, #0
    movt r2, #0x0100
    orrs r0, r0, r2
grd_busy_sw:
{mov32('r1', SW0)}    ldr r2, [r1]
{mov32('r1', FULL_MASK)}    tst.w r2, r1
    beq.w grd_busy_done
    movw r2, #0
    movt r2, #0x0200
    orrs r0, r0, r2
grd_busy_done:
    bx lr
grd_scan_tramp:
    @ FILESVC task: r0 = entry -> C grd_scan_cb(ws, entry)
    mov r1, r0
    adr.w r0, grd_state_lit
    ldr r0, [r0, #4]
    ldr r0, [r0, #0x17c]
    cmp r0, #0
    bne.w c_grd_scan_cb
    movs r0, #0
    bx lr
grd_worker_cb:
    @ Task callback: allocate the workspace once, then the C
    @ loop (never returns; sleep-paced, see crop_core.c)
    push.w {{r4, r5, lr}}
    adr.w r4, grd_state_lit
    ldr r4, [r4, #4]
    ldr r5, [r4, #0x17c]
    cmp r5, #0
    bne.w grd_worker_run
    movw r0, #0
    movt r0, #1
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w grd_worker_done
    mov r5, r0
    movw r1, #0
    movt r1, #1
    movs r2, #0
grd_worker_zero:
    subs r1, #4
    str r2, [r5, r1]
    cmp r1, #0
    bne.w grd_worker_zero
    dmb sy
    str r5, [r4, #0x17c]
    dmb sy
grd_worker_run:
    add.w r0, r4, #0x1a0
    mov r1, r5
    bl c_grd_worker
grd_worker_done:
    pop.w {{r4, r5, pc}}
grd_ensure_worker:
    @ pix_ensure_worker shape renamed; client published only
    @ after start, then signalled once.  Preserves r4.
    push.w {{r5, r6, lr}}
    ldr r0, [r4, #0x178]
    cmp r0, #0
    bne.w grd_wok_done
    movs r0, #0x60
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w grd_wok_fail
    mov r5, r0
    movs r1, #0
    movs r2, #0x60
grd_wok_zero:
    subs r2, #4
    str r1, [r5, r2]
    bne.w grd_wok_zero
    add.w r0, r5, #0x40
{mov32('r1', TASK_TEMPLATE)}    movs r2, #0x1c
grd_wok_copy:
    subs r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne.w grd_wok_copy
    movs r1, #0x1c
{call('r3', DCACHE_CLEAN)}    movw r0, #0x365a
    movt r0, #0x5247
    str r0, [r5, #0x50]
    movw r0, #0x4449
    movt r0, #0x0000
    str r0, [r5, #0x54]
    movs r0, #0
    str r0, [r5, #0x58]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{call('r3', TASK_EVENT_CREATE)}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble.w grd_wok_regfail
    adr.w r0, grd_worker_cb
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{mov32('r1', TASK_ENTRY | 1)}    add.w r2, r5, #0x40
{call('r3', TASK_CREATE)}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble.w grd_wok_cleanup2
    cmp r6, #0
    bne.w grd_wok_cleanup1
    mov r0, r5
{call('r3', TASK_START)}    cmp r0, #0
    bne.w grd_wok_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #0x178]
    dmb sy
    mov r0, r5
    movs r1, #1
{call('r3', TASK_SIGNAL)}grd_wok_done:
    pop.w {{r5, r6, pc}}
grd_wok_cleanup1:
    ldr r0, [r5]
{call('r3', TASK_DELETE)}    cmp r0, #0
    bne.w grd_wok_regfail
    movs r0, #0
    str r0, [r5]
grd_wok_cleanup2:
    ldr r0, [r5, #0x20]
{call('r3', TASK_EVENT_DELETE)}    cmp r0, #0
    bne.w grd_wok_regfail
    movs r0, #0
    str r0, [r5, #0x20]
grd_wok_regfail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
grd_wok_fail:
    pop.w {{r5, r6, pc}}
{stubs}grd_code_end:
    .hword 0xde00
    .balign 4
grd_state_lit:
    .word {MARKER}, state
grd_blob_lit:
    .word {MARKER}, grd_blob
grd_blob:
    .byte {", ".join(str(b) for b in blob)}
    .balign 4
"""


def _enable_asm(man):
    """INIT: group 1 six-row subpage (画幅/比例/框外遮挡/
    裁切标记/辅助线/线型) and choice descriptors, then load
    GRID.CFG and register the
    handler table.  Desc at +0x60 (old second main row) is
    retired in place, not reused."""
    sub_desc, choice_desc = desc_helpers(
        int(man["menu_host"]["register_sub"], 16))
    enable_asm = (
        sub_desc(0x80, 100, "grd_aspect_label_str",
                 "grd_aspect_switch_value_fn",
                 "grd_aspect_switch_action_fn", flags=0x100)
        + sub_desc(0xA0, 200, "grd_ratio_label_str",
                   "grd_ratio_value_fn",
                   "grd_ratio_action_fn", flags=0x100)
        + sub_desc(0xC0, 300, "grd_crop_label_str",
                   "grd_crop_value_fn",
                   "grd_crop_action_fn", flags=0x100)
        + sub_desc(0x180, 350, "grd_mark_label_str",
                 "grd_mark_value_fn",
                 "grd_mark_action_fn", flags=0x100)
        + sub_desc(0xE0, 400, "grd_grid_label_str",
                   "grd_grid_switch_value_fn",
                   "grd_grid_switch_action_fn", flags=0x100)
        + sub_desc(0x100, 500, "grd_type_label_str",
                   "grd_type_value_fn",
                   "grd_type_action_fn", flags=0x100)
        + choice_desc(0x120, "grd_ratio_label_str",
                      "grd_ratio_count_fn",
                      "grd_ratio_label_fn",
                      "grd_ratio_current_fn",
                      "grd_ratio_set_fn",
                      "grd_ratio_preview_fn")
        + choice_desc(0x140, "grd_type_label_str",
                      "grd_type_count_fn",
                      "grd_type_label_fn",
                      "grd_type_current_fn",
                      "grd_type_set_fn",
                      "grd_type_preview_fn")
        + "    bl grd_boot\n")
    return enable_asm


def pack_package(man, resident_id):
    check_labels(CONFIG, LABELS.values())
    def extra_relocs(tail):
        pos = [i for i in range(len(tail) - 3)
               if bytes(tail[i:i + 4]) == struct.pack("<I", MARKER)]
        assert len(pos) == 2, pos   # state/blob literals
        return [i + 4 for i in pos]

    tail, relocs, init_off = build_tail(
        CONFIG, man, _grid_fns(man), _enable_asm(man),
        STATE_SIZE, LABEL_TABLES, extra_relocs=extra_relocs)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
