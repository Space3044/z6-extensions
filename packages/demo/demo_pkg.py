"""DEMO.PATCH -- developer template + main-screen HUD demo.

The smallest complete package: one menu row (示范 / Demo) whose
OK press cycles ten HUD banner stages and then clears.  It
exists to exercise the firmware HUD API (defaults, auto width,
anchors, minimum width, timeout, font size) and as the readable starting
point for a new package.  Not needed for shooting; leave it off
the card unless demoing.  Single HUD owner: do not arm PIXEL
while demoing.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from package_common import (_check_hud_widths, _hud_table_asm,
                            build_tail, check_labels, pack)  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "loader" / "src"))
from meta_section import PKG_DEM2  # noqa: E402

CONFIG = dict(
    file="DEMO.PATCH", version=4,
    pkg=PKG_DEM2, name="DEM2", order_key=600, summary_prio=10,
    # 示范, not 演示: 演 has no Simplified (font 2) glyph
    label=("示范", "Demo"), flags=2,
    magic_ok=0x5A364433,    # 'Z6D3'
    magic_full=0x5A364446,  # 'Z6DF'
    magic_bad=0x5A364442)   # 'Z6DB'
STATE_SIZE = 96
LABEL_TABLES = 11           # label + 10 HUD stages


def _demo_fns(man):
    """DEMO.PATCH v4: developer template + HUD demo (host
    hud_version 4: v2 geometry plus v4 font tiers).

    One menu row; OK cycles stage 1..10 then clear (value
    column shows the stage, OFF when cleared).  The host
    hides the banner in the menu, so the drill is: press
    OK, leave the menu to look, come back for the next
    stage.  Stages: 1 default short (32B desc, all
    defaults), 2 default long (auto width), 3 lower y=380,
    4 left anchor x=20, 5 right anchor x=700, 6 explicit
    minimum width 400 at the top, 7 3000 ms timeout,
    8/9/10 the same long text at font size small 28 /
    default 36 / large 44 (geom_flags bits10-11).
    Single HUD owner: do not arm PIXEL while demoing (the
    busy return is ignored, the stage still advances).
    State +0xc = stage, +0x10 = action count.  Entry 24B:
    geom_flags, x|y<<16, w|h<<16, timeout_ms, u16 text
    offset, u16 desc size, pad.
    """
    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    hud_show = int(man["hud"]["show"], 16)
    hud_clear = int(man["hud"]["clear"], 16)
    # (zh, en, size, geom_flags, x, y, w, h, timeout_ms);
    # geom bits: 1 has_x, 2 has_y, 4 has_w, 8 has_h,
    # anchor << 8 (0 centre, 1 left, 2 right),
    # font tier << 10 (0 default 36, 1 small 28, 2 large 44)
    stages = [
        ("示范", "Demo", 32, 0, 0, 0, 0, 0, 0),
        ("主屏提示自动宽度示范长文案",
         "HUD auto width long text demo",
         32, 0, 0, 0, 0, 0, 0),
        ("下方提示", "Lower banner", 44, 3, 360, 380, 0, 0, 0),
        ("左对齐", "Left", 44, 3 | (1 << 8), 20, 380, 0, 0, 0),
        ("右对齐", "Right", 44, 3 | (2 << 8), 700, 380, 0, 0, 0),
        ("宽框", "Wide", 44, 7, 360, 70, 400, 0, 0),
        ("三秒消失", "Gone in 3 s", 44, 3, 360, 70, 0, 0, 3000),
        ("主屏提示字号示范长文案", "HUD font size demo text",
         44, 3 | (1 << 10), 360, 380, 0, 0, 0),
        ("主屏提示字号示范长文案", "HUD font size demo text",
         44, 3, 360, 380, 0, 0, 0),
        ("主屏提示字号示范长文案", "HUD font size demo text",
         44, 3 | (2 << 10), 360, 380, 0, 0, 0),
    ]
    _check_hud_widths([(z, e) for z, e, *_ in stages])
    tables_asm, offs, off = "", [], 0
    for i, (zh, en, *_rest) in enumerate(stages):
        size = 8 + sum((len(t) + 1) * 2
                       + (-((len(t) + 1) * 2) % 4)
                       for t in (zh, en))
        assert size < 128, (i, size)   # ABS32 heuristic window
        offs.append(off)
        off += size
        tables_asm += _hud_table_asm(f"demo_hud_t{i}", (zh, en))
    entries = b"".join(
        struct.pack("<IIIIHHI", flags, x | (y << 16),
                    w | (h << 16), timeout, offs[i], size, 0)
        for i, (_z, _e, size, flags, x, y, w, h, timeout)
        in enumerate(stages))
    assert len(entries) == 10 * 24
    val_strs = b"".join((t.encode() + b"\0").ljust(4, b"\0")
                        for t in ("OFF", "1", "2", "3", "4",
                                  "5", "6", "7", "8", "9",
                                  "10"))
    return f"""
value_fn:
    ldr r0, [r0, #0xc]
    cmp r0, #10
    bls.w demo_value_ok
    movs r0, #0
demo_value_ok:
    adr.w r1, demo_val_strs
    add r0, r1, r0, lsl #2
    bx lr
summary_fn:
    b.w value_fn
action_fn:
    @ r0 = state; stage +0xc cycles 1..10, next press clears
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    ldr r5, [r4, #0xc]
    adds r5, #1
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    cmp r5, #10
    bls.w demo_show
    movs r5, #0
    str r5, [r4, #0xc]
    mov r0, r4
{call('r3', hud_clear)}    b.w demo_done
demo_show:
    str r5, [r4, #0xc]
    subs r5, #1
    adr.w r6, demo_hud_entries
    add r6, r6, r5, lsl #4
    add r6, r6, r5, lsl #3
    sub sp, #48
    ldrh r0, [r6, #18]
    movt r0, #1
    str r0, [sp]
    str r4, [sp, #4]
    movs r0, #2
    str r0, [sp, #8]
    ldr r0, [r6, #12]
    str r0, [sp, #12]
    ldrh r0, [r6, #16]
    adr.w r1, demo_hud_t0
    adds r0, r0, r1
    str r0, [sp, #16]
    movs r0, #0
    str r0, [sp, #20]
    str r0, [sp, #24]
    str r0, [sp, #28]
    ldr r0, [r6]
    str r0, [sp, #32]
    ldr r0, [r6, #4]
    str r0, [sp, #36]
    ldr r0, [r6, #8]
    str r0, [sp, #40]
    mov r0, sp
{call('r3', hud_show)}    add sp, #48
demo_done:
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
demo_val_strs:
    .byte {", ".join(str(b) for b in val_strs)}
    .balign 4
demo_hud_entries:
    .byte {", ".join(str(b) for b in entries)}
    .balign 4
""" + tables_asm


def pack_package(man, resident_id):
    check_labels(CONFIG, ())
    tail, relocs, init_off = build_tail(
        CONFIG, man, _demo_fns(man), "",
        STATE_SIZE, LABEL_TABLES)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
