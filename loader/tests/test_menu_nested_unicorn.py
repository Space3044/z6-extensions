#!/usr/bin/env python3
"""Unicorn test: nested subpage + style-111 restore (2026-12-18).

Real menu host code from loader-eg.bin on the subrows harness
(stock slot writers mocked WITH the stock style-record recopy,
so the style assertions are not vacuous).  Covers:

  * menu_sub_open from a sub row: in-place flip to a registered
    group (counts/title/labels/selection), ordinary descriptor
    rows toggling IN PLACE (the whole point vs a choice list),
    back flipping to the parent group with the parent selection
    restored and the framework destination 933 (stay) after the
    handler, plain back then 934; a second nested group with no
    bleed; a choice list opened from a nested row returning to
    the nested page; refusals (main view, already nested, empty
    / out-of-range group, null title) all ERR_STATE with the page
    untouched; view_reset (tab preview focus byte) clearing the
    nest.
  * Style 111, the MF-distance garble fault: a record patched to
    an ASCII banner's {19, 28, ...} is restored to
    {2, 36, 100, 2} (Simplified) / {19, 36, 100, 2} (other) by
    the page getter on (2,0), (2,955) and (2,956) BEFORE it
    returns the page, same language included; an unrelated
    getter call touches nothing; the HUD re-assert leaf rewrites
    the banner's own font+px (ASCII 19/28, zh 2/44, en 19/36).

Unicorn passing is NOT real-camera evidence: it proves the host
tables, counts, slots, destinations and style bytes the stock
framework is handed, not when the framework builds widgets,
label-length caching across a sub->sub flip, touch, or pixels.
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))
import menu_host as mh  # noqa: E402
from test_menu_subrows_unicorn import BLOCK, Harness, MANIFEST  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa: E402
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R4, UC_ARM_REG_SP)

SENTINEL, STACK = 0x70000000, 0x50000000
FOCUS = 0xC1F9AC44


def call2(h, addr, r0=0, r1=0, r4=None):
    h.uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
    h.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
    h.uc.reg_write(UC_ARM_REG_R0, r0)
    h.uc.reg_write(UC_ARM_REG_R1, r1)
    if r4 is not None:
        h.uc.reg_write(UC_ARM_REG_R4, r4)
    h.uc.emu_start((addr & ~1) | 1, SENTINEL, count=4000000)
    return h.uc.reg_read(UC_ARM_REG_R0)


def main():
    h = Harness()

    def _stock_getter(uc, addr, size, _):
        if addr == 0x103FF94C:      # stock page getter body
            uc.reg_write(UC_ARM_REG_R0, mh.OWN_PAGE_OBJ)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    h.uc.hook_add(UC_HOOK_CODE, _stock_getter)
    sub_open = int(MANIFEST["menu_host"]["sub_open"], 16)
    assert sub_open == mh.MENU_SUB_OPEN
    on, off = h.alloc(b"ON\0"), h.alloc(b"OFF\0")
    value_fn = h.code("""
        ldr r1, [r0]
        cmp r1, #0
        beq v_off
        ldr r0, [r0, #8]
        bx lr
    v_off:
        ldr r0, [r0, #12]
        bx lr
    """)
    toggle_fn = h.code("""
        ldr r1, [r0]
        eor r1, r1, #1
        str r1, [r0]
        movs r0, #0
        bx lr
    """)
    # opener ctx = {state, 0, ON, OFF, group, title, sub_open|1}
    opener_fn = h.code("""
        push {lr}
        ldr r3, [r0, #24]
        ldr r1, [r0, #20]
        ldr r0, [r0, #16]
        blx r3
        movs r0, #0
        pop {pc}
    """)
    choice_opener = h.code("""
        ldr r3, [r0, #20]
        ldr r0, [r0, #16]
        bx r3
    """)
    cctx = h.alloc(struct.pack("<IIiiI", 3, 0, -1, -1,
                               h.alloc(struct.pack(
                                   "<3I", *[h.utf16(f"O{i}")
                                            for i in range(3)]))))
    choice_desc = h.alloc(struct.pack(
        "<IIIIIIII", (1 << 16) | 32,
        h.alloc(struct.pack("<II", h.utf16("CT"), h.utf16("CE"))),
        h.code("ldr r0, [r0]\nbx lr\n"),
        h.code("ldr r0, [r0, #16]\nldr r0, [r0, r1, lsl #2]\nbx lr\n"),
        h.code("ldr r0, [r0, #4]\nbx lr\n"),
        h.code("str r1, [r0, #8]\nstr r1, [r0, #4]\nbx lr\n"),
        h.code("str r1, [r0, #12]\nbx lr\n"), cctx))
    choice_open = int(MANIFEST["menu_host"]["choice_open"], 16)

    def ctx(extra=()):
        return h.alloc(struct.pack("<7I", 0, 0, on, off,
                                   *(list(extra) + [0, 0, 0])[:3]))

    def table(zh, en):
        return h.alloc(struct.pack("<II", h.utf16(zh), h.utf16(en)))

    # Synthetic fixture (not the registry ledger): main entry
    # (group 0, 6 rows: rows 2/3 open groups 1/2), group 1 = 2
    # toggles, group 2 = toggle + choice opener.
    # Bilingual entry/nested titles, like the AF package.
    assert h.call(mh.MENU_REGISTER, h.desc(
        100, 1 | 2, table("父页", "Parent"))) == 0
    titles = {1: table("陷阱", "Trap"), 2: table("自动", "Auto")}
    ctxs = {}
    for i in range(6):
        if i in (2, 3):
            g = i - 1
            ctxs[0, i] = ctx((g, titles[g], sub_open | 1))
            action = opener_fn
            label = titles[g]
            flags = 2
        else:
            ctxs[0, i] = ctx()
            action, label, flags = toggle_fn, h.utf16(f"P{i}"), 0
        assert h.call(mh.MENU_REGISTER_SUB, h.desc(
            100 * (i + 1), flags, label, value_fn, action,
            ctxs[0, i])) == 0
    for g in (1, 2):
        for i in range(2):
            if (g, i) == (2, 1):
                ctxs[g, i] = ctx((choice_desc, choice_open | 1))
                action = choice_opener
            else:
                ctxs[g, i] = ctx()
                action = toggle_fn
            assert h.call(mh.MENU_REGISTER_SUB, h.desc(
                100 * (i + 1), g << 8, h.utf16(f"{'AB'[g - 1]}{i}"),
                value_fn, action, ctxs[g, i])) == 0
    assert h.call(mh.MENU_FINALIZE) == 1

    def sel():
        return struct.unpack(
            "<HH", h.uc.mem_read(BLOCK + mh.SUB_OBJ_OFF + 0x16, 4))

    def back():
        ev = h.event(0, 0x23A)
        h.slot_log.clear()
        h.call(ev[1])
        return h.event(0, 0x23A)[3]     # destination after handler

    def style():
        return bytes(h.uc.mem_read(mh.STYLE111, 4))

    # refusals from the main view, page untouched
    assert call2(h, sub_open, 1, titles[1]) == mh.ERR_STATE
    assert h.word(mh.ST_VIEW) == 0 and h.word(mh.NEST_TITLE_OFF) == 0

    h.stub(0)                                     # enter parent
    assert h.word(mh.ST_VIEW) == 1 and h.counts()[2] == 6
    assert h.slots[mh.TITLE_SLOT] == "父页"
    assert call2(h, sub_open, 3, titles[1]) == mh.ERR_STATE  # empty
    assert call2(h, sub_open, 8, titles[1]) == mh.ERR_STATE  # range
    assert call2(h, sub_open, 1, 0) == mh.ERR_STATE          # title
    assert h.counts()[2] == 6 and h.word(mh.NEST_TITLE_OFF) == 0

    # --- nested flip, in-place toggles, back to parent ---
    h.stub(2)
    assert h.word(mh.ST_VIEW) == 1, "nested is still the sub view"
    assert h.counts() == (2 | (2 << 16), 2 | (2 << 16), 2)
    assert h.slots[mh.TITLE_SLOT] == "陷阱"
    assert h.labels(2) == ["A0", "A1"] and h.values(2) == ["OFF"] * 2
    assert sel() == (0, 0) and h.word(mh.NEST_ROW_OFF) == 2
    assert h.opened == [(2, 955)], "in place: no new stock page"
    assert call2(h, sub_open, 2, titles[2]) == mh.ERR_STATE  # 1 level
    h.stub(1)                                     # toggle, STAY
    assert h.counts()[2] == 2 and h.slots[mh.TITLE_SLOT] == "陷阱"
    assert h.values(2) == ["OFF", "ON"], "confirm must not kick out"
    h.stub(1)
    assert h.values(2) == ["OFF", "OFF"] and h.counts()[2] == 2
    h.stub(0)
    assert h.values(2) == ["ON", "OFF"]
    assert back() == 933, "framework must stay on the page"
    assert h.word(mh.ST_VIEW) == 1 and h.counts()[2] == 6
    assert h.slots[mh.TITLE_SLOT] == "父页"
    assert h.labels(6)[2] == "陷阱" and sel() == (2, 0)
    assert h.word(mh.NEST_TITLE_OFF) == 0

    # --- second group, choice from nested, no bleed ---
    h.stub(3)
    assert h.slots[mh.TITLE_SLOT] == "自动"
    assert h.labels(2) == ["B0", "B1"] and h.values(2) == ["OFF"] * 2
    tail = bytes(h.uc.mem_read(BLOCK + mh.SUB_DESC_OFF + 2 * 32, 6 * 32))
    assert tail == bytes(len(tail))
    h.stub(1)                                     # choice list
    assert h.word(mh.ST_VIEW) == 2 and h.slots[mh.TITLE_SLOT] == "CT"
    h.stub(2)                                     # confirm O2
    assert h.word(mh.ST_VIEW) == 1, "choice returns to nested"
    assert h.counts()[2] == 2 and h.slots[mh.TITLE_SLOT] == "自动"
    assert h.labels(2) == ["B0", "B1"]
    assert back() == 933 and h.counts()[2] == 6 and sel() == (3, 0)
    h.stub(2)                                     # state kept
    assert h.values(2) == ["ON", "OFF"]
    assert back() == 933
    assert back() == 934, "plain sub back still leaves the page"
    assert h.word(mh.ST_VIEW) == 0

    # --- view_reset (tab preview) clears the nest ---
    h.stub(0); h.stub(2)
    assert h.word(mh.NEST_TITLE_OFF) != 0
    h.uc.mem_write(FOCUS, b"\x01")                # tab column focus
    h.call(h.word(mh.OWN_CB_OFF), BLOCK + mh.SUB_OBJ_OFF)
    h.uc.mem_write(FOCUS, b"\x00")
    assert h.word(mh.ST_VIEW) == 0 and h.word(mh.NEST_TITLE_OFF) == 0
    h.stub(0)                                     # parent, not nested
    assert h.counts()[2] == 6 and h.slots[mh.TITLE_SLOT] == "父页"
    assert back() == 934

    # --- style 111 restore (the garble fault) ---
    getter = mh.PAGE_GETTER_HOOK
    for page, want_ret in ((0, mh.OWN_PAGE_OBJ), (955, BLOCK + mh.SUB_OBJ_OFF),
                           (956, BLOCK + mh.CHOICE_OBJ_OFF)):
        h.uc.mem_write(mh.STYLE111, bytes([19, 28, 9, 9]))  # ASCII HUD
        ret = call2(h, getter, 2, page)
        assert style() == bytes([2, 36, 100, 2]), (page, style())
        if want_ret is not None:
            assert ret == want_ret, (page, hex(ret))
    h.uc.mem_write(mh.STYLE111, bytes([19, 28, 9, 9]))
    assert call2(h, getter, 7, 0) == 0           # unrelated lookup
    assert style() == bytes([19, 28, 9, 9]), "must not touch"
    h.lang = 1                                    # not Simplified
    h.uc.mem_write(mh.STYLE111, bytes([2, 44, 9, 9]))   # zh large HUD
    call2(h, getter, 2, 955)
    assert style() == bytes([19, 36, 100, 2]), style()
    h.lang = 26
    call2(h, getter, 2, 0)                       # language change path
    assert style() == bytes([2, 36, 100, 2]), style()

    # HUD re-assert leaf: banner font+px win the next commit
    hud = h.alloc(bytes(944))
    for lang, px, font in ((0, 28, 19), (2, 44, 2), (1, 36, 19),
                           (2, 28, 2), (0, 44, 19)):
        h.uc.mem_write(hud + 44, struct.pack("<I", lang))
        h.uc.mem_write(hud + 636, struct.pack("<I", (px << 16) | 3))
        h.uc.mem_write(mh.STYLE111, bytes([2, 36, 100, 2]))
        call2(h, mh.HUD_STYLE, r4=hud)
        assert style() == bytes([font, px, 100, 2]), (lang, px, style())
    # sequence: ASCII banner -> getter (menu) -> re-assert (banner)
    h.uc.mem_write(hud + 44, struct.pack("<I", 0))
    h.uc.mem_write(hud + 636, struct.pack("<I", 28 << 16))
    call2(h, mh.HUD_STYLE, r4=hud)
    assert style()[:2] == bytes([19, 28])
    call2(h, getter, 2, 955)
    assert style() == bytes([2, 36, 100, 2])
    call2(h, mh.HUD_STYLE, r4=hud)
    assert style()[:2] == bytes([19, 28])

    print("menu nested ok (in-place subpage, back 933/934, "
          "style-111 getter restore + HUD self-heal)")
    print("ALL MENU NESTED UNICORN TESTS PASS")


if __name__ == "__main__":
    main()
