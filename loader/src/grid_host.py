#!/usr/bin/env python3
"""Grid host static in loader EG caves (2026-12-14, grid-rewrite.md).

Aspect-frame / guide-line support split firmware/package because
the A/B caves have only ~266B of fragmented stock-zero space left
(largest piece 34B) and the descriptor/crop logic alone is
800-1000B: the firmware owns the five stock hook sites, a shared
dispatch and the grid_set API; the heavy logic lives in
GRID.PATCH resident code registered as a handler table (same
pattern as toplcd exposure / sound exp_event callbacks).  No
package (handler table NULL) or no menu state = every hook takes
the stock path (fail-closed).

Hooks (stock EG, verified bytes in HOOK_OLD):
  frame    0x103fe650 jump-table b.w 0x10438596 -> FRAME_STUB;
           handler(ctx, mode_bit, desc) may rewrite the framing
           descriptor at 0xc2020f08, then stock copy runs.
  suppress 0x103794a0 / 0x10379516 builder count sites (10B:
           ldrh count / mov sb|r8 / adds #1 / bl uint->float)
           -> movs r1,#0|1; bl SUPPRESS; nop; nop.  Handler
           (ctx, which, template) returns the line count to use
           (0 suppresses the stock lines); wrapper stores it to
           sb/r8 exactly like stock and tail-calls 0x1020cdfc
           with count+1.  No handler: stock template count.
  crop     0x1023d794 bl 0x10243606 -> bl CROP_STUB; handler
           (ctx, obj, desc) returns the display-program result
           (it calls stock 0x10243606 itself, gated or not).
           No handler: stock call with original args.
  xmp      0x10194902 bl 0x10194918 (stock bounded append, last
           call of the crd: text writer 0x1019474c, closing
           </rdf:Description>) -> bl XMP_WRAP.  The wrapper runs
           the stock append unchanged first (r0 buffer struct,
           r1 closing tag; r4 = metadata context, live across
           the site; the append result is unused -- the caller
           reloads [r4,#0x810] overflow), then, only if menu
           block, handler table and +16 xmp_fn are all present,
           calls xmp_fn(ctx, buf, meta_ctx).  No package = stock
           text byte for byte.  The stock overflow check after
           the site still runs; the package guard (overflow==0,
           remaining>373) keeps it from ever tripping.

Handler table (package RAM, registered via grid_set):
  +0  frame_fn(ctx, mode, desc)
  +4  crop_fn(ctx, obj, desc) -> int
  +8  ctx
  +12 suppress_fn(ctx, which, template) -> count
  +16 xmp_fn(ctx, buf, meta_ctx)  (buf = {cursor, remaining,
      overflow} at meta_ctx+0x808)
Dispatch mode argument is the table offset (0/4/12).

grid_set(cfg, table) -> 0 OK, 3 ERR_STATE (no menu RAM block).
It resolves the block through toplcd tl_block (published +0x28
preferred, pre-finalize +0x24 fallback, magic-checked), so it
is usable from package INIT -- registration no longer waits for
menu_finalize or a menu visit; dispatch and the XMP wrapper
still use published-only get_state (shooting/live view imply a
published block).
cfg packed: bit0 aspect_on, bits1-2 ratio idx, bit3 crop_on,
bit4 grid_on, bits5-6 grid type idx.  cfg/table are stored in
the menu RAM block appended area (menu_host.GRID_CFG_OFF /
GRID_TABLE_OFF); the block is malloc+memset by menu_register, so
absent GRID.PATCH leaves both zero.

Fragments are split across the remaining cave gaps (see
FRAGMENTS budgets); every piece is stock-zero space.  The
dispatch entry is at DISPATCH, grid_set at GRID_SET (package API,
manifest symbol), suppress wrapper at SUPPRESS.
"""
import menu_host
import toplcd_host

GRID_SET = 0x1002FFE4        # A gap 28B: grid_set API
DISPATCH = 0x1002EFDE        # A gap 34B: dispatch entry
SUPPRESS = 0x10D31220        # B gap 32B: suppress wrapper
FRAME_STUB = 0x10D32360      # B old-sound area 8B (2026-12-14)
CROP_STUB = 0x10D321E8       # B gap 8B
XMP_WRAP = 0x10D323C8        # B gap 56B: crd closing-tag wrap

FRAME_HOOK = 0x103FE650
SUPPRESS_HOOK_H = 0x103794A0
SUPPRESS_HOOK_V = 0x10379516
CROP_HOOK = 0x1023D794
XMP_HOOK = 0x10194902
HOOK_OLD = {
    FRAME_HOOK: bytes.fromhex("39f0a1bf"),        # b.w 0x10438596
    SUPPRESS_HOOK_H: bytes.fromhex("78898146401c93f6a9fc"),
    SUPPRESS_HOOK_V: bytes.fromhex("f88a8046401c93f66efc"),
    CROP_HOOK: bytes.fromhex("05f037ff"),         # bl 0x10243606
    XMP_HOOK: bytes.fromhex("00f009f8"),          # bl 0x10194918
}
STOCK_FRAME_COPY = 0x10438596
STOCK_CROP = 0x10243606
STOCK_UINT2FLOAT = 0x1020CDFC
STOCK_XMP_APPEND = 0x10194918  # append(buf, format, ...) bounded
DESC_ADDR = 0xC2020F08       # framing descriptor (task base +8)
RECT_ADDR = 0xC2020F28       # viewfinder rect, 4 floats

_GS = menu_host.F_GETSTATE
_CFG = menu_host.GRID_CFG_OFF
_TABLE = menu_host.GRID_TABLE_OFF

# (addr, budget, name, asm) -- budgets are the stock-zero gaps.
FRAGMENTS = [
    (DISPATCH, 34, "grid dispatch entry", f"""
        push {{r4, r5, r6, lr}}
        mov r4, r0
        mov r5, r1
        mov r6, r2
        bl #{_GS:#x}
        cbz r0, d_stock_link
        movw r2, #{_TABLE}
        ldr r2, [r0, r2]
        cbz r2, d_stock_link
        ldr r3, [r2, r6]
        cbz r3, d_stock_link
        b.w #0x10d3185e
    d_stock_link:
        b.w #0x1002db04
    """),
    (0x10D3185E, 18, "grid dispatch call", """
        ldr r0, [r2, #8]
        mov r1, r4
        mov r2, r5
        blx r3
        b.w #0x1002f7e2
    """),
    (0x1002F7E2, 14, "grid dispatch after", """
        cmp r6, #0
        bne d_done_link
        b.w #0x1002f870
    d_done_link:
        b.w #0x1002f87c
    """),
    (0x1002F870, 16, "grid dispatch frame tail/done", f"""
        mov r0, r4
        mov r1, r5
        pop {{r4, r5, r6, lr}}
        b.w #{STOCK_FRAME_COPY:#x}
        pop {{r4, r5, r6, pc}}
    """),
    (0x1002DB04, 12, "grid dispatch stock select", """
        cmp r6, #0
        bne d_stock2_link
        b.w #0x1002f870
    d_stock2_link:
        b.w #0x1002de44
    """),
    (0x1002DE44, 12, "grid dispatch stock select 2", """
        cmp r6, #4
        bne d_stock3_link
        b.w #0x1002f7f4
    d_stock3_link:
        b.w #0x10d328f4
    """),
    (0x1002F7F4, 12, "grid dispatch crop stock tail", f"""
        mov r0, r4
        mov r1, r5
        pop {{r4, r5, r6, lr}}
        b.w #{STOCK_CROP:#x}
    """),
    (0x10D328F4, 12, "grid dispatch suppress stock count", """
        movs r0, #12
        mul r0, r4
        adds r0, #0xa
        ldrh r0, [r5, r0]
        pop {r4, r5, r6, pc}
    """),
    (SUPPRESS, 32, "grid suppress wrapper", f"""
        push {{r4, lr}}
        mov r4, r1
        mov r0, r1
        mov r1, r7
        movs r2, #12
        bl #{DISPATCH:#x}
        cmp r4, #0
        bne s_setv
        mov sb, r0
        b.w #0x10d32500
    s_setv:
        mov r8, r0
        b.w #0x10d32500
    """),
    (0x10D32500, 10, "grid suppress convert tail", f"""
        adds r0, #1
        pop {{r4, lr}}
        b.w #{STOCK_UINT2FLOAT:#x}
    """),
    (GRID_SET, 28, "grid_set API", f"""
        push {{r4, r5, lr}}
        mov r4, r0
        mov r5, r1
        bl #{toplcd_host.BLOCK:#x}
        cbz r0, gs_err
        movw r2, #{_CFG}
        add r0, r2
        stm r0!, {{r4, r5}}
        movs r0, #0
        pop {{r4, r5, pc}}
    gs_err:
        movs r0, #3
        pop {{r4, r5, pc}}
    """),
    (FRAME_STUB, 8, "grid frame stub", f"""
        movs r2, #0
        b.w #{DISPATCH:#x}
    """),
    (CROP_STUB, 8, "grid crop stub", f"""
        movs r2, #4
        b.w #{DISPATCH:#x}
    """),
    (XMP_WRAP, 56, "grid xmp wrap", f"""
        push {{r4, r5, r6, lr}}
        mov r5, r0
        bl #{STOCK_XMP_APPEND:#x}
        bl #{_GS:#x}
        cbz r0, x_done
        movw r2, #{_TABLE}
        ldr r2, [r0, r2]
        cbz r2, x_done
        ldr r3, [r2, #16]
        cbz r3, x_done
        ldr r0, [r2, #8]
        mov r1, r5
        mov r2, r4
        blx r3
    x_done:
        pop {{r4, r5, r6, pc}}
    """),
]


def assemble_fragments(ks):
    out = []
    for addr, budget, name, asm in FRAGMENTS:
        code, _ = ks.asm(asm, addr=addr)
        code = bytes(code)
        assert len(code) <= budget, (name, len(code), budget)
        out.append((addr, code, name))
    return out


def hook_patches(ks):
    """(addr, expected, replacement, name) for the 5 hook sites."""
    def enc(asm, addr):
        code, _ = ks.asm(asm, addr=addr)
        return bytes(code)

    frame = enc(f"b.w #{FRAME_STUB:#x}\n", FRAME_HOOK)
    assert len(frame) == 4
    crop = enc(f"bl #{CROP_STUB:#x}\n", CROP_HOOK)
    assert len(crop) == 4
    xmp = enc(f"bl #{XMP_WRAP:#x}\n", XMP_HOOK)
    assert len(xmp) == 4
    patches = [
        (FRAME_HOOK, HOOK_OLD[FRAME_HOOK], frame,
         "grid frame hook (descriptor rewrite before stock copy)"),
        (CROP_HOOK, HOOK_OLD[CROP_HOOK], crop,
         "grid crop hook (display program wrapper)"),
        (XMP_HOOK, HOOK_OLD[XMP_HOOK], xmp,
         "grid xmp hook (crd closing append, then xmp_fn)"),
    ]
    for hook, which in ((SUPPRESS_HOOK_H, 0), (SUPPRESS_HOOK_V, 1)):
        code = enc(f"movs r1, #{which}\nbl #{SUPPRESS:#x}\n"
                   "nop\nnop\n", hook)
        assert len(code) == 10, (hook, len(code))
        patches.append(
            (hook, HOOK_OLD[hook], code,
             f"grid suppress hook {'h' if which == 0 else 'v'} "
             "(stock line count)"))
    return patches


def check_branches(fragments):
    """bl/b.w targets inside fragments or the named stock tails."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    ranges = [(a, a + len(c)) for a, c, _n in fragments]
    allowed = {STOCK_FRAME_COPY, STOCK_CROP, STOCK_UINT2FLOAT,
               STOCK_XMP_APPEND, menu_host.F_GETSTATE,
               toplcd_host.BLOCK}
    for code, base in [(c, a) for a, c, _n in fragments]:
        for insn in md.disasm(code, base):
            mn = insn.mnemonic
            if mn in ("bl", "b", "b.w"):
                tgt = int(insn.op_str.split("#")[-1], 16)
                assert tgt in allowed or any(
                    a <= tgt < b for a, b in ranges), \
                    f"grid host branch {insn.address:#x}->{tgt:#x}"
