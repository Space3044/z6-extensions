#!/usr/bin/env python3
"""HUD API v2 geometry tests (2026-12-17, hud-api-v2-host.md).

Isolated on purpose: the current hud_host.py F/D/E code is
assembled and patched into an in-memory copy of loader-eg.bin
(hooks re-applied, cave tails zeroed), so this runs before the
next whole batch rebuilds loader-eg.bin / the manifest / the
packages -- no shared artifact is written and the resident
word stays the on-disk one, so the on-disk DEMO still loads.
When the batch rebuilds, test_multi's HUD geometry assertions
must move to these rects; this file keeps working either way.

What is asserted is field geometry only: +0x10 (the only rect
the stock painter 0x10386f88 erases), +0x58/+0x98 (the rect
it lays text out in).  The simulator does not model stock
pixels, refresh or descenders -- residue on camera is a
camera question.
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_paths  # noqa: E402,F401  (loader src on sys.path)
import hud_host as hud  # noqa: E402
import menu_host as host  # noqa: E402
import test_multi_unicorn as tm  # noqa: E402
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB  # noqa: E402

EG_BASE = tm.m.EG_BASE


def patched_eg():
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    img = bytearray(tm.EG)
    f = hud.assemble(ks)
    hud.check_branches(f)
    e = hud.assemble_repair_frag(ks)
    hud.check_repair_branches(e)
    d = hud.assemble_frag(ks)
    hud.check_frag_branches(d)
    for addr, code, end in ((hud.BASE, f, hud.END),
                            (hud.REPAIR_FRAG, e, hud.REPAIR_FRAG_END),
                            (hud.EXPIRE_FRAG, d, hud.EXPIRE_FRAG_END)):
        img[addr - EG_BASE:end - EG_BASE] = b"\0" * (end - addr)
        img[addr - EG_BASE:addr - EG_BASE + len(code)] = code
    for site, _old, code, _name in hud.hook_patches(ks):
        img[site - EG_BASE:site - EG_BASE + len(code)] = code
    print(f"hud v2: F {len(f)}B (free {hud.END - hud.BASE - len(f)}), "
          f"E {len(e)}B (free "
          f"{hud.REPAIR_FRAG_END - hud.REPAIR_FRAG - len(e)}), "
          f"D {len(d)}B")
    return bytes(img)


def main():
    tm.EG = patched_eg()
    A = 0x20
    run, _ = tm.check("hud-v2", {"DEMO.PATCH": (tm.DEMO, A)},
                      [["DEMO.PATCH", "S=01"], tm.HOST1])
    uc = run.uc
    run.hud_live = True
    assert run.call(hud.VERSION) == 4
    STACK = tm.STACK
    desc, txt = STACK + 0x4000, STACK + 0x4100
    zh, en, table = STACK + 0x4200, STACK + 0x4300, STACK + 0x4400
    TOK = 0xC2020000

    def hud_desc(flags=4, timeout=0, text=txt, geom=None,
                 size=None, garbage=False):
        if size is None:
            size = 44 if geom is not None else 32
        body = bytearray(b"\xa5" * 64 if garbage else b"\0" * 64)
        struct.pack_into("<IIIII", body, 0, size | (1 << 16), TOK,
                         flags, timeout, text)
        if geom is not None:
            gf, x, y, w, h = geom
            struct.pack_into("<IHHHH", body, 32, gf, x, y, w, h)
        uc.mem_write(desc, bytes(body))
        return desc

    def show_ascii(s, **kw):
        uc.mem_write(txt, (s + "\0").encode())
        return run.call(hud.SHOW, (hud_desc(**kw),))

    def commit():
        return run.call(hud.COMMIT_HOOK)

    blk = run.call(host.F_GETSTATE)
    hstate = blk + hud.STATE_OFF
    widget = hstate + hud.S_WIDGET

    def rect(off):
        a, b = run.u32(widget + off), run.u32(widget + off + 4)
        return (a & 0xFFFF, a >> 16, b & 0xFFFF, b >> 16)

    def erase():
        return rect(0x10)

    def text_rect():
        r = rect(0x98)
        assert rect(0x58) == r, (rect(0x58), r)
        return r

    # synthetic shooting scene (same as test_multi HUD case)
    uc.mem_write(0xC18237E6, b"\x00")  # mode 0 = LCD
    roots = (0xC201E6A0, 0xC201E768, 0xC201E830)
    for root in roots:
        uc.mem_write(root + 0x4C, struct.pack("<I", 0x102973BF))
        uc.mem_write(root + 0xA4, struct.pack("<I", 2))
    wid = 0xC20210C8
    dsc32 = run.u32(0x106515C0 + 0x32 * 4)
    arr32 = 0xC2025000
    uc.mem_write(dsc32 + 0x28, b"\x03")
    uc.mem_write(dsc32 + 0x2C, struct.pack("<I", arr32))
    uc.mem_write(arr32 + 0x84, struct.pack("<I", wid))
    uc.mem_write(wid + 4, struct.pack("<I", 2))
    uc.mem_write(wid + 0xC, struct.pack("<I", 2))
    uc.mem_write(wid + 0x4C, struct.pack("<I", 0x11111111))
    uc.mem_write(wid + 0x60, struct.pack("<I", 0xC2029999))
    poison = {0x24: 1, 0x90: 1, 0xA0: 0x00050005, 0xA4: 0x00030003,
              0xA8: 0xFFF9FFF9, 0xAC: 0x1234, 0xB4: 1, 0xBC: 1,
              0xC4: 0x1000, 0xC8: 0x2EB, 0xCC: 1, 0xEC: 1, 0xF0: 1}
    for o, v in poison.items():
        uc.mem_write(wid + o, struct.pack("<I", v))
    for o, v in {0xD2: 7, 0xD4: 5, 0xD6: 9, 0xD8: 3}.items():
        uc.mem_write(wid + o, struct.pack("<H", v))
    uc.mem_write(0xC201A164 + 264 * 12,
                 struct.pack("<3I", 0, 0xC2026000, 0))

    # 1. defaults, size-32 desc with garbage reserved/+32 bytes:
    #    "HUD OK" 6*20-2+24 = 142 wide, centred 360, y 70..104;
    #    first render erases exactly the new rect
    n = len(run.events)
    assert show_ascii("HUD OK", garbage=True) == 0
    assert len(run.events) == n          # producer publish-only
    commit()
    assert text_rect() == (289, 70, 431, 104), text_rect()
    assert erase() == (289, 70, 431, 104)
    for o in poison:
        assert run.u32(widget + o) == 0, hex(o)
    assert run.u32(widget + 0x18) == 0   # stock centred, unchanged

    # 2. short -> long: widest PIXEL text, 26*20-2+24 = 542
    assert show_ascii("Calibration capture failed") == 0
    commit()
    assert text_rect() == (89, 70, 631, 104), text_rect()
    assert erase() == (89, 70, 631, 104)

    # 3. long -> short: text in its own 202 rect, erase still
    #    the whole previous rect (the R/r case, now by design)
    assert show_ascii("Preparing") == 0
    commit()
    assert text_rect() == (259, 70, 461, 104), text_rect()
    assert erase() == (89, 70, 631, 104), erase()

    # 4. union lasts one transition: next same-size banner
    #    erases only its own rect, not the old wide one
    assert show_ascii("Preparedd") == 0
    commit()
    assert text_rect() == (259, 70, 461, 104)
    assert erase() == (259, 70, 461, 104), erase()

    # 5. zh/en table measured in the rendered language;
    #    language switch alone re-renders with union erase
    uc.mem_write(zh, "已就绪 按快门开始\0".encode("utf-16-le"))
    uc.mem_write(en, "Ready: press shutter\0".encode("utf-16-le"))
    uc.mem_write(table, struct.pack("<II", zh, en))
    run.lang = 26
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),)) == 0
    commit()
    # 8 han + space: 8*38+20-2+24 = 346
    assert text_rect() == (187, 70, 533, 104), text_rect()
    run.lang = 1
    uc.mem_write(widget + 0x44, struct.pack("<I", 0))
    commit()                              # no republish
    assert run.last_slot(264) == "Ready: press shutter"
    assert text_rect() == (149, 70, 571, 104), text_rect()  # 422
    assert erase() == (149, 70, 571, 104)
    run.lang = 26
    uc.mem_write(widget + 0x44, struct.pack("<I", 0))
    commit()
    assert text_rect() == (187, 70, 533, 104)
    assert erase() == (149, 70, 571, 104), erase()  # en rect erased

    # 6. explicit position + anchors.  "OK" auto = 62
    L, R = 1 << 8, 2 << 8
    assert show_ascii("OK", geom=(1 | 2 | L, 20, 400, 0, 0)) == 0
    commit()
    assert text_rect() == (20, 400, 82, 434), text_rect()
    # far move: one bounding-union erase (stated cost)
    assert erase() == (20, 70, 533, 434), erase()
    assert show_ascii("OK", geom=(1 | 2 | R, 700, 400, 0, 0)) == 0
    commit()
    assert text_rect() == (638, 400, 700, 434), text_rect()
    assert erase() == (20, 400, 700, 434), erase()
    # centre anchor at an explicit x
    assert show_ascii("OK", geom=(1 | 2, 100, 400, 0, 0)) == 0
    commit()
    assert text_rect() == (69, 400, 131, 434), text_rect()

    # 7. width is a minimum; too-small width expands to auto
    assert show_ascii("OK", geom=(4, 0, 0, 400, 0)) == 0
    commit()
    assert text_rect() == (160, 70, 560, 104), text_rect()
    assert show_ascii("OK", geom=(4, 0, 0, 10, 0)) == 0
    commit()
    assert text_rect() == (329, 70, 391, 104), text_rect()
    assert erase() == (160, 70, 560, 104)

    # 8. height + y
    assert show_ascii("OK", geom=(2 | 8, 0, 100, 0, 60)) == 0
    commit()
    assert text_rect() == (329, 100, 391, 160), text_rect()

    # 9. clamping into 720x480 (shift, never shrink the rect)
    assert show_ascii("OK", geom=(1 | L, 720, 0, 0, 0)) == 0
    commit()
    assert text_rect() == (658, 70, 720, 104), text_rect()
    assert show_ascii("OK", geom=(1 | R, 0, 0, 0, 0)) == 0
    commit()
    assert text_rect() == (0, 70, 62, 104), text_rect()
    assert show_ascii("OK", geom=(2, 0, 479, 0, 0)) == 0
    commit()
    assert text_rect() == (329, 446, 391, 480), text_rect()

    # 10. geometry is part of identity: identical republish is
    #     a no-op, same text at another y publishes and moves
    pub = run.u32(hstate + hud.S_PUBLISH)
    assert show_ascii("OK", geom=(2, 0, 479, 0, 0)) == 0
    assert run.u32(hstate + hud.S_PUBLISH) == pub
    assert show_ascii("OK", geom=(2, 0, 200, 0, 0)) == 0
    assert run.u32(hstate + hud.S_PUBLISH) != pub
    commit()
    assert text_rect() == (329, 200, 391, 234)
    assert erase() == (329, 200, 391, 480), erase()
    # unused geometry fields are normalised away (dedup hit)
    pub = run.u32(hstate + hud.S_PUBLISH)
    assert show_ascii("OK", geom=(2, 999, 200, 555, 99)) == 0
    assert run.u32(hstate + hud.S_PUBLISH) == pub

    # 11. bad geometry / un-fittable text: ERR_BAD, nothing
    #     published (publish word and screen state untouched)
    for geom in ((3 << 8, 0, 0, 0, 0),        # anchor 3
                 (16, 0, 0, 0, 0),            # unknown bit
                 (1 << 20, 0, 0, 0, 0),       # unknown high bit
                 (1, 721, 0, 0, 0), (2, 0, 480, 0, 0),
                 (4, 0, 0, 0, 0), (4, 0, 0, 721, 0),
                 (8, 0, 0, 0, 33), (8, 0, 0, 0, 161)):
        assert show_ascii("OK", geom=geom) == 2, geom
        assert run.u32(hstate + hud.S_PUBLISH) == pub, geom
    uc.mem_write(zh, ("汉" * 19 + "\0").encode("utf-16-le"))
    uc.mem_write(en, "OK\0".encode("utf-16-le"))
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),)) == 2
    uc.mem_write(zh, "好\0".encode("utf-16-le"))
    uc.mem_write(en, ("汉" * 19 + "\0").encode("utf-16-le"))
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),)) == 2
    assert run.u32(hstate + hud.S_PUBLISH) == pub

    # 12. the widest things that DO fit: 18 han (706) and the
    #     API's 32 ASCII (662) -- the old 540 rect residued both
    run.lang = 26
    uc.mem_write(zh, ("汉" * 18 + "\0").encode("utf-16-le"))
    uc.mem_write(en, "OK\0".encode("utf-16-le"))
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),)) == 0
    commit()
    assert text_rect() == (7, 70, 713, 104), text_rect()
    assert show_ascii("A" * 32) == 0
    commit()
    assert text_rect() == (29, 70, 691, 104), text_rect()
    assert erase() == (7, 70, 713, 104)

    # 13. clear hides with the union still in +0x10 (stock
    #     hidden paint erases exactly that); the previous rect
    #     survives clear, so a later show elsewhere still
    #     erases where the text was
    assert show_ascii("Preparing") == 0
    commit()
    assert erase() == (29, 70, 691, 104)
    assert run.call(hud.CLEAR, (TOK,)) == 0
    commit()
    assert run.u32(widget + 0x28) == 0
    assert erase() == (29, 70, 691, 104), erase()
    assert show_ascii("OK", geom=(1 | 2 | L, 20, 400, 0, 0)) == 0
    commit()
    assert text_rect() == (20, 400, 82, 434)
    assert erase() == (20, 70, 461, 434), erase()

    # 14. expiry path unchanged: deadline hides, union kept
    assert show_ascii("Calibration capture failed", timeout=500) == 0
    commit()
    assert run.u32(widget + 0x28) == 1
    wide = erase()
    run.tick += 500
    commit()
    assert run.u32(widget + 0x28) == 0
    assert erase() == wide
    # 15. architecture regression: per-commit re-assert
    #     (2026-12-18, section 17), other owner busy, update, menu
    #     traverse hide + return, detached scene re-attach
    assert show_ascii("REGRESS") == 0
    commit()
    assert run.u32(widget + 0x28) == 1
    uc.mem_write(widget + 0x44, struct.pack("<I", 0))
    parent = run.u32(widget + 0x48)
    uc.mem_write(parent + 0x44, struct.pack("<I", 0))
    n = len(run.events)
    commit()          # clean dirty bit no longer early-outs
    assert [e[0] for e in run.events[n:]] == \
        ["binder", "hud_inval", "commit_stock"], run.events[n:]
    assert run.u32(widget + 0x44) == 1
    assert run.u32(parent + 0x44) == 1
    body = bytearray(64)
    struct.pack_into("<IIIII", body, 0, 32 | (1 << 16), 0xC2021000,
                     4, 0, txt)
    uc.mem_write(desc, bytes(body))
    assert run.call(hud.SHOW, (desc,)) == 1
    uc.mem_write(txt, b"UPDATED\0")
    assert run.call(hud.UPDATE, (TOK, hud_desc())) == 0
    commit()
    assert run.last_slot(264) == "UPDATED"
    gui, node, leaf = 0xC2027000, 0xC2027100, 0xC2027200
    uc.mem_write(0xC181F930, struct.pack("<I", gui))
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    uc.mem_write(gui + 0xC, struct.pack("<I", node))
    uc.mem_write(node, struct.pack("<I", leaf))
    uc.mem_write(leaf, struct.pack("<I", 0x00010002))  # menu
    run.call(hud.TRAVERSE_HOOK)
    assert run.u32(widget + 0x28) == 0
    commit()
    assert run.u32(widget + 0x28) == 0     # no render in menu
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    commit()
    assert run.u32(widget + 0x28) == 1
    assert run.last_slot(264) == "UPDATED"
    run.hud_children.clear()
    assert run.call(hud.CLEAR, (TOK,)) == 0
    commit()
    assert show_ascii("REATTACH") == 0
    n = len(run.events)
    commit()
    assert sorted(e[1] for e in run.events[n:]
                  if e[0] == "hud_attach") == sorted(roots)
    assert run.u32(widget + 0x28) == 1

    # 16. display modes (2026-12-18): the stock refresh loop's
    #     mode byte is 0 LCD 720x480 / 1 HDMI 960x540 (inferred
    #     canvas) / 2 EVF 1280x960.  Package coordinates stay
    #     720x480; anchor/y scale, rect size does not.  Unicorn
    #     proves the state machine and field geometry only --
    #     no stock pixels, no EVF hardware.
    def set_mode(m):
        uc.mem_write(0xC18237E6, bytes([m]))

    def painted():
        # stock traverse painted the dirty widget and cleared it
        uc.mem_write(widget + 0x44, struct.pack("<I", 0))
        for r in roots:
            uc.mem_write(r + 0x44, struct.pack("<I", 0))

    set_mode(0)
    assert show_ascii("EVF TEST") == 0       # 182 wide
    commit(); painted()
    assert text_rect() == (269, 70, 451, 104), text_rect()
    n = len(run.events); commit()            # same mode: re-assert
    assert [e[0] for e in run.events[n:]] == \
        ["binder", "hud_inval", "commit_stock"], run.events[n:]
    assert run.u32(widget + 0x44) == 1; painted()
    # switch to EVF, NO republish: mode is in the rendered
    # identity, so it fully re-renders (slot, parent, dirty),
    # centred 640, y 140, same 182x34 rect, erase = new only
    set_mode(2); n = len(run.events); commit()
    assert any(e[0] == "ascii" for e in run.events[n:]), run.events[n:]
    assert run.u32(widget + 0x48) == roots[2]
    assert run.u32(widget + 0x28) == 1 and run.u32(widget + 0x44) == 1
    assert text_rect() == (549, 140, 731, 174), text_rect()
    assert erase() == (549, 140, 731, 174), erase()
    painted(); n = len(run.events); commit()
    assert [e[0] for e in run.events[n:]] == \
        ["binder", "hud_inval", "commit_stock"], run.events[n:]
    assert run.u32(widget + 0x44) == 1; painted()
    # per-mode previous rect: EVF long -> short erases the EVF
    # long rect; back on LCD the union is the LCD rect only,
    # the 542-wide EVF rect does not leak into the LCD erase
    assert show_ascii("Calibration capture failed") == 0
    commit(); painted()
    assert text_rect() == (369, 140, 911, 174), text_rect()
    assert show_ascii("OK") == 0
    commit(); painted()
    assert text_rect() == (609, 140, 671, 174), text_rect()
    assert erase() == (369, 140, 911, 174), erase()
    set_mode(0); commit(); painted()
    assert text_rect() == (329, 70, 391, 104), text_rect()
    assert erase() == (269, 70, 451, 104), erase()
    # HDMI canvas (inferred 960x540): centre 480, y 79
    set_mode(1); commit(); painted()
    assert run.u32(widget + 0x48) == roots[1]
    assert text_rect() == (449, 79, 511, 113), text_rect()
    assert erase() == (449, 79, 511, 113), erase()
    # clear erases every surface it was painted on, exactly
    # once each (live mask), never on every alternating commit
    assert run.call(hud.CLEAR, (TOK,)) == 0
    commit()                                  # HDMI, same mode
    assert run.u32(widget + 0x28) == 0 and run.u32(widget + 0x44) == 1
    assert erase() == (449, 79, 511, 113), erase()
    painted(); set_mode(2); commit()          # EVF still held it
    assert run.u32(widget + 0x44) == 1
    assert run.u32(widget + 0x48) == roots[2]
    assert erase() == (609, 140, 671, 174), erase()
    painted(); commit()                       # once only
    assert run.u32(widget + 0x44) == 0
    set_mode(0); commit()                     # LCD too
    assert run.u32(widget + 0x44) == 1
    assert erase() == (329, 70, 391, 104), erase()
    painted(); commit()
    assert run.u32(widget + 0x44) == 0
    # a display re-render must not restart the timeout (dual
    # output re-renders every alternating commit)
    assert show_ascii("TIMER", timeout=500) == 0
    commit(); painted()
    assert run.u32(widget + 0x28) == 1
    run.tick += 400; set_mode(2); commit(); painted()
    assert run.u32(widget + 0x28) == 1
    run.tick += 100; set_mode(0); commit()    # original deadline
    assert run.u32(widget + 0x28) == 0
    painted(); set_mode(2); commit()          # EVF copy erased too
    assert run.u32(widget + 0x44) == 1
    painted()
    # EVF anchors/clamp/zh: left x=20 -> 36, y=380 -> 760;
    # x=720 clamps into 1280; zh kind 3 centred 640
    assert show_ascii("OK", geom=(1 | 2 | L, 20, 380, 0, 0)) == 0
    commit(); painted()
    assert text_rect() == (36, 760, 98, 794), text_rect()
    assert show_ascii("OK", geom=(1 | L, 720, 0, 0, 0)) == 0
    commit(); painted()
    assert text_rect() == (1218, 140, 1280, 174), text_rect()
    uc.mem_write(zh, "已就绪 按快门开始\0".encode("utf-16-le"))
    uc.mem_write(en, "Ready: press shutter\0".encode("utf-16-le"))
    uc.mem_write(table, struct.pack("<II", zh, en))
    run.lang = 26
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),)) == 0
    commit(); painted()
    assert run.u32(widget + 0xC) == 3         # kind 3 UTF-16
    assert text_rect() == (467, 140, 813, 174), text_rect()  # 346
    # menu in EVF: traverse hide, no render in menu, return
    # re-renders on the EVF canvas
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    run.call(hud.TRAVERSE_HOOK)
    assert run.u32(widget + 0x28) == 0
    commit()
    assert run.u32(widget + 0x28) == 0
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    commit()
    assert run.u32(widget + 0x28) == 1
    assert text_rect() == (467, 140, 813, 174), text_rect()
    set_mode(0)

    # EVF root not loaded yet at a switch: fail 7, mode NOT
    # recorded, next commit retries and renders (never marks
    # an unpainted surface rendered)
    commit(); painted()                       # LCD again
    uc.mem_write(roots[2] + 0xA4, struct.pack("<I", 0))
    set_mode(2); commit()
    assert run.call(hud.STATE_Q) & 0xFF == 7
    uc.mem_write(roots[2] + 0xA4, struct.pack("<I", 2))
    commit(); painted()
    assert run.u32(widget + 0x28) == 1
    assert text_rect() == (467, 140, 813, 174), text_rect()
    # EVF-only FIRST render: wipe the HUD state and the roots'
    # children, so the clone/template/attach path itself runs
    # with mode 2 current (the viewfinder-only boot shape;
    # stock pixels still a camera question)
    uc.mem_write(hstate, b"\0" * hud.STATE_SIZE)
    run.hud_children.clear()
    uc.mem_write(0xC201A164 + 264 * 12,
                 struct.pack("<3I", 0, 0xC2026000, 0))
    assert show_ascii("EVF TEST") == 0
    n = len(run.events); commit()
    assert sorted(e[1] for e in run.events[n:]
                  if e[0] == "hud_attach") == sorted(roots)
    assert run.u32(widget + 0x48) == roots[2]
    assert text_rect() == (549, 140, 731, 174), text_rect()
    assert erase() == (549, 140, 731, 174)

    # 17. lost-paint fix (2026-12-18 camera fault: LCD ->
    #     EVF none -> LCD none).  painted() here is the
    #     hostile case, not success: stock traverse called
    #     the painter and cleared dirty unconditionally
    #     (0x10297402) while the pixels never reached the
    #     presented surface (switch clear/present, surface
    #     not ready, abort starvation).  Fields clean must
    #     never again mean "on screen": every later commit
    #     re-asserts and re-dirties.  Still field geometry
    #     only -- Unicorn has no surfaces and does NOT prove
    #     the camera paints it.
    painted()                       # EVF paint lost
    # and the switch left stale fields behind: wrong
    # parent, union-sized erase, wrong text rect, hidden
    uc.mem_write(widget + 0x48, struct.pack("<I", roots[0]))
    uc.mem_write(widget + 0x28, struct.pack("<I", 0))
    for off in (0x10, 0x58, 0x98):
        uc.mem_write(widget + off, struct.pack(
            "<II", 0 | (0 << 16), 1280 | (960 << 16)))
    n = len(run.events); commit()
    assert [e[0] for e in run.events[n:]] == \
        ["binder", "hud_inval", "commit_stock"], run.events[n:]
    assert run.u32(widget + 0x48) == roots[2]
    assert run.u32(widget + 0x28) == 1 and run.u32(widget + 0x44) == 1
    assert run.u32(roots[2] + 0x44) == 1
    assert text_rect() == (549, 140, 731, 174), text_rect()
    assert erase() == (549, 140, 731, 174), erase()
    painted(); commit()             # lost again: still repaints
    assert run.u32(widget + 0x44) == 1
    painted()
    # union erases once, on the transition paint only: the
    # per-round re-assert erase is the current rect alone,
    # never the old+new union nibbling icons every commit
    assert show_ascii("Calibration capture failed") == 0
    commit(); painted()
    assert erase() == (369, 140, 911, 174), erase()
    assert show_ascii("OK") == 0
    commit()
    assert erase() == (369, 140, 911, 174), erase()  # transition
    painted(); commit()
    assert run.u32(widget + 0x44) == 1
    assert erase() == (609, 140, 671, 174), erase()  # current only
    assert text_rect() == (609, 140, 671, 174)
    # switch round trip, first paint lost on every surface:
    # the next commit on that surface always repaints
    for m, r, rect_ in ((0, roots[0], (329, 70, 391, 104)),
                        (2, roots[2], (609, 140, 671, 174)),
                        (0, roots[0], (329, 70, 391, 104)),
                        (2, roots[2], (609, 140, 671, 174))):
        painted(); set_mode(m); commit()   # full render, lost
        painted(); n = len(run.events); commit()
        assert run.u32(widget + 0x48) == r, (m, hex(run.u32(widget + 0x48)))
        assert run.u32(widget + 0x28) == 1
        assert run.u32(widget + 0x44) == 1 and run.u32(r + 0x44) == 1
        assert erase() == rect_ and text_rect() == rect_, (m, erase())
        assert not [e for e in run.events[n:]
                    if e[0] in ("ascii", "utf16")], run.events[n:]
    # invisible stays quiet: clear erases each live surface
    # once, then no re-dirty, no stock GUI call, either mode
    assert run.call(hud.CLEAR, (TOK,)) == 0
    commit(); assert run.u32(widget + 0x44) == 1   # EVF erase
    painted(); n = len(run.events); commit()
    assert run.events[n:] == [("commit_stock",)], run.events[n:]
    assert run.u32(widget + 0x44) == 0
    set_mode(0); commit()
    assert run.u32(widget + 0x44) == 1              # LCD erase once
    painted(); n = len(run.events); commit()
    assert run.events[n:] == [("commit_stock",)], run.events[n:]
    assert run.u32(widget + 0x44) == 0
    set_mode(2)
    # re-asserts never touch the deadline: 500 ms from the
    # first render, however many commits in between
    assert show_ascii("TIMER", timeout=500) == 0
    commit(); painted()
    run.tick += 400; commit()
    assert run.u32(widget + 0x28) == 1 and run.u32(widget + 0x44) == 1
    painted(); run.tick += 99; commit()
    assert run.u32(widget + 0x28) == 1
    painted(); run.tick += 1; commit()
    assert run.u32(widget + 0x28) == 0
    painted(); n = len(run.events); commit()
    assert run.events[n:] == [("commit_stock",)], run.events[n:]
    # menu: hidden erase once, then quiet in the menu;
    # leaving full-renders as before
    assert show_ascii("MENU") == 0
    commit(); painted()
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    run.call(hud.TRAVERSE_HOOK)
    assert run.u32(widget + 0x28) == 0
    commit(); painted()             # live-mask erase, once
    n = len(run.events); commit()
    assert run.events[n:] == [("commit_stock",)], run.events[n:]
    assert run.u32(widget + 0x44) == 0
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    commit()
    assert run.u32(widget + 0x28) == 1 and run.u32(widget + 0x44) == 1
    # mode > 2: stock commit paints nothing (0x102f43a6),
    # dispatch dirties nothing; the next real commit does
    painted(); set_mode(7); n = len(run.events); commit()
    assert run.events[n:] == [("commit_stock",)], run.events[n:]
    assert run.u32(widget + 0x44) == 0
    set_mode(2); commit()
    assert run.u32(widget + 0x44) == 1
    set_mode(0)

    # 18. font size tiers (2026-12-18): geom_flags bits10-11
    #     0 default 36 / 1 small 28 / 2 large 44 (stock
    #     font-19 sizes, style 2/3/27; outline glyphs, ASCII
    #     step px/2+2, wide px+2, tracking 2).  Only the
    #     host-owned runtime style-111 record is resized --
    #     ASCII goes through 111 too, never stock style 2.
    set_mode(0); commit(); painted()
    STYLE111 = 0xC201B664
    def style111():
        return bytes(uc.mem_read(STYLE111, 2))
    S1, S2 = 1 << 10, 2 << 10
    # old package (size 32, no geometry) = default 36
    n = len(run.events)
    assert show_ascii("HUD OK", garbage=True) == 0
    commit(); painted()
    assert text_rect() == (289, 70, 431, 104), text_rect()
    assert style111() == bytes([19, 36]), style111()
    assert [e[3] for e in run.events[n:] if e[0] == "ascii"] == [111]
    # same text, small: new publish (size in identity),
    # 6*16+22 = 118 x 26, union erase covers the 36px rect
    pub = run.u32(hstate + hud.S_PUBLISH)
    assert show_ascii("HUD OK", geom=(S1, 0, 0, 0, 0)) == 0
    assert run.u32(hstate + hud.S_PUBLISH) != pub
    commit(); painted()
    assert text_rect() == (301, 70, 419, 96), text_rect()
    assert erase() == (289, 70, 431, 104), erase()
    assert style111() == bytes([19, 28])
    # identical small republish is a no-op
    pub = run.u32(hstate + hud.S_PUBLISH)
    assert show_ascii("HUD OK", geom=(S1, 0, 0, 0, 0)) == 0
    assert run.u32(hstate + hud.S_PUBLISH) == pub
    # large: 6*24+22 = 166 x 42
    assert show_ascii("HUD OK", geom=(S2, 0, 0, 0, 0)) == 0
    commit(); painted()
    assert text_rect() == (277, 70, 443, 112), text_rect()
    assert style111() == bytes([19, 44])
    # zh small: 8 han + space = 8*30+16+22 = 278 x 26,
    # font 2 at 28px; 19 han fits small (592), not default
    run.lang = 26
    uc.mem_write(zh, "已就绪 按快门开始\0".encode("utf-16-le"))
    uc.mem_write(en, "Ready: press shutter\0".encode("utf-16-le"))
    assert run.call(hud.SHOW, (hud_desc(
        flags=2, text=table, geom=(S1, 0, 0, 0, 0)),)) == 0
    commit(); painted()
    assert text_rect() == (221, 70, 499, 96), text_rect()
    assert style111() == bytes([2, 28]), style111()
    uc.mem_write(zh, ("汉" * 19 + "\0").encode("utf-16-le"))
    uc.mem_write(en, "OK\0".encode("utf-16-le"))
    assert run.call(hud.SHOW, (hud_desc(
        flags=2, text=table, geom=(S1, 0, 0, 0, 0)),)) == 0
    commit(); painted()
    assert text_rect() == (64, 70, 656, 96), text_rect()
    # rejects, whole request: tier 3, h under px-2, large
    # text that no longer fits 720
    pub = run.u32(hstate + hud.S_PUBLISH)
    for geom in ((3 << 10, 0, 0, 0, 0), (S1 | 8, 0, 0, 0, 25),
                 (S2 | 8, 0, 0, 0, 41), (1 << 12, 0, 0, 0, 0)):
        assert show_ascii("OK", geom=geom) == 2, geom
    assert show_ascii("A" * 32, geom=(S2, 0, 0, 0, 0)) == 2
    assert run.u32(hstate + hud.S_PUBLISH) == pub
    assert show_ascii("OK", geom=(S1 | 8, 0, 0, 0, 26)) == 0
    commit(); painted()
    # MF distance geometry: small, centred between the stock
    # wid-0x38 flower (234..264) / infinity (456..486) icons,
    # y 374..400 above the bar (402..424); EVF anchor scales
    # (640, 748), rect and 28px style do not -- above the EVF
    # bar (805..833), horizontally between its icons
    assert show_ascii("1.82 m", geom=(1 | 2 | S1, 360, 374, 0, 0)) == 0
    commit(); painted()
    assert text_rect() == (301, 374, 419, 400), text_rect()
    set_mode(2); commit(); painted()
    assert text_rect() == (581, 748, 699, 774), text_rect()
    assert style111() == bytes([19, 28])
    set_mode(0)
    print("HUD V2 UNICORN PASS: auto width zh/en/ascii, defaults, "
          "long<->short union erase, language switch, position/"
          "anchors/min-width/height, clamp, geometry dedup, "
          "bad geometry + un-fittable text rejected, 18 han / "
          "32 ASCII fit, clear/expiry keep union, re-assert/"
          "busy/update/menu-hide/re-attach regression, LCD<->EVF "
          "mode identity/geometry/per-mode erase/live-mask clear, "
          "HDMI canvas, timeout not reset, EVF anchors/zh/menu, "
          "lost-paint per-commit re-assert/current-rect erase/"
          "switch round trip/invisible quiet, size tiers "
          "28/36/44 measure/identity/union/rejects/zh/EVF "
          "(fields only, "
          "not camera pixels)")


if __name__ == "__main__":
    main()
