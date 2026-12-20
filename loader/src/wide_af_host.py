#!/usr/bin/env python3
"""Wide-area AF (L) subject-detection host (2026-12-20).

Mechanism and verified parameters from WonderLantern
wonder-lantern-z7, src/z7_extensions/features/wide_area_af_z7.S
(MIT, Copyright (c) 2026 WonderLantern; licence text in
loader/third_party/LICENSE-wl-z30-MIT.txt, same author/licence),
carried through this project's own loader and package shape: the
firmware owns sixteen mid-function stock contact points, one shared
dispatch core and one setter; every detection decision lives in
the registering package's adapters (AF package, af_wide.c.inc).
No WonderLantern core is transplanted.

Photo only, structurally: the stock video window-size site
(0x100b759a) is deliberately NOT hooked, and the dispatch core
returns "stock" whenever the photo/video context byte
(0xc24cc980, 0 = photo, the same byte the AF/PIXEL/REMOTE
packages gate on) is nonzero.  Video therefore runs stock bytes
at the video site and the stock replay everywhere else.  A future
video phase is a firmware change plus a batch, not a package
update; that is accepted in exchange for zero video surface now.

Why tail-jump adapters and not a C handler: nearly all of the
sites are mid-function with nearly every register live, and the
reference adapters each replay/rewrite and resume at an absolute
stock address without returning.  A single C entry
handler(ctx, site, args) would force the firmware stubs to own
per-site argument blocks, every stock call and every resume
decision -- more new firmware code than the reference adapters
themselves, in the one place that needs a reflash to fix.  Here
the stub only decides, then tail-jumps: the adapter enters with
r0-r11, lr and sp bit-identical to the stock site (r12 = the
adapter address, flags undefined -- the reference adapters write
r12 before reading it and no first instruction eats flags), and
the logic stays in the card package where it can be replaced
without flashing.

Fail-closed, every site: no published menu block, bad block
magic, enable magic absent, no table, zero table entry, or video
context all take the stock replay in the stub, with r12 restored
too (only flags differ; every covered window's first replayed
comparison or the code after it rewrites flags, and dispmode's
replay ends in cmp r1,#7 followed immediately by a flag-neutral
literal jump, so the stock bhs eats exactly that comparison).
Two structural details are load-bearing:

  * preview/frame always supply the build_af_targets stack
    argument -- the L rectangle from the adapter, NULL from the
    stock replay.  Stock build never reads that stack word, but
    the select adapter does, so a switch flip between the job
    site and the select site can never expose a garbage stack
    word.  This is the one non-byte-identical stock path (one
    extra stack word stock ignores, sp net zero).
  * outline's stock replay jumps to the stock blx r4 itself
    (0x104394ea) with r0/r1/r2/r3 and [sp] exactly as stock set
    them; the virtual call really runs, it is never skipped.

BL-shaped sites (submit/detwin) are reached by b.w, so lr is the
outer function's return address; the replay calls the stock
target with blx r12 and resumes absolutely (stock code after
both windows does not read lr).  Conditional windows replay the
stock comparison and take literal jumps to the two stock
continuations.  All resumes are literal ldr.w pc (no register
touched); stock calls are movw/movt r12 + blx (a call may destroy
r12 by contract).

Placement: body in the H cave (0x111cb0d6..0x111cb9d0, the
2,298-byte language-padding gap between D and F, enabled with
the D-G grade pointer audit in build_loader.py; 10-byte head
margin, pointed-at last word stays zero).  H is past b.w range
from the CV and AF clusters, so the seven 4-byte CV/AF-task windows b.w
to 8-byte literal veneers in the C-cave fragment at 0x10d49f9c,
the 10-14-byte AF windows carry an in-place literal jump, and
the three display sites b.w directly.  Window tails are nops.

State: menu block +8148 handler-table pointer, +8152 enable
magic 0x5a365700 (anything else = stock), +8156 stays zero.  The
block is malloc+memset by menu_register, so no package means
zero.  Dispatch accepts only the published block
(menu_host.F_GETSTATE, no lock, no call beyond it -- safe in CV,
AF and display task context, re-entrant, no writable host
state); the setter resolves through toplcd tl_block so package
INIT can register.  Extra stack in a hook: 24-byte stub frame +
8 in the core, popped before the adapter or the replay runs.
Idle cost: about thirty instructions plus two indirect jumps per
site per frame/job, never per pixel, paid also when switched off.

Runtime switching is honest about its race: the frame in flight
when the magic flips may run some sites new and some stock.  Each
site gates independently, select falls back on a NULL rectangle,
detwin on the request's valid byte, display on packet fields and
style, so the worst case is one frame of subject/outline
disagreement that heals next frame.  No lock, no grace delay.

Handler table (package RAM, 16 words, adapter address | 1,
0 = that site stays stock):
  +0 animal  +4 submit  +8 detwin  +12 keep  +16 route
  +20 select +24 preview +28 frame +32 publish
  +36 dispmode +40 disppos +44 outline +48 pdaf +52 desc
  +56 engset +60 engmsg

Engine mode pair (2026-12-20, probe-convicted): the AF task
recomputes the engine mode word (workspace+0x10, 0xC21838D0)
from the descriptor area byte at 0x100E78D4 (wide L = 3, auto
= 4) and every stock "use the subject point" branch honours
only 4, so the pdaf/desc subject block arrived and was never
read for target choice (camera probe: mode 3, target point
the 32767 default, 245/245 lines).  engset covers the engine
prepare call itself (0x100E8496 bl 0x1018D716, the first
consumer; parameter assembly 0x100E82D2 has just rewritten
the word on every path), engmsg the two loads just before the
result message reverse-maps the word back to an area byte
(0x100E8B58).  The adapter writes 4 only for descriptor
area 4 with a subject class the desc site itself filled
(1..2) and restores 3 before the message, so geometry,
display and the message area stay wide L.  Abort paths
between the pair (0x100E84C4 / pipeline nonzero) return
without a message and leave the word at 4 until the next
frame's assembly rewrites it before any consumer; a switch
flip mid-frame can likewise cost one message its area byte,
the same honest one-frame race as every other site.

API (AAPCS Thumb, address in loader-manifest.json):
  wide_af_set(table, on) -> 0 OK / 3 ERR_STATE (no menu block)
  on with a table: clear magic, dmb, store table, dmb, set magic.
  Otherwise only the magic is cleared.  Single registrant, a
  later registration overwrites with no arbitration.
"""
import menu_host
import toplcd_host

H_CAVE_BASE = 0x111CB0D6
H_CAVE_END = 0x111CB9D0
BASE = 0x111CB0E0               # 10B zero head margin, as F/G
END = 0x111CB9CC                # cave end - 4 (last word zero)
SET = BASE
VENEER = 0x10D49F9C             # C-cave fragment, 84B to 0x10d49ff0
VENEER_END = 0x10D49FF0
STATE_OFF = 8148                # table ptr; +4 magic; +8 spare zero
ON_MAGIC = 0x5A365700           # 'Z6W\\0'; anything else = stock
CTX = 0xC24CC980                # u8: 0 photo, nonzero video
assert 8144 + 4 <= STATE_OFF and STATE_OFF + 12 <= 8160

# Stock callees the replays call (adapters call their own list).
SUBMIT_CV = 0x101EB01C
DETECTION_WINDOW = 0x100B9016
BUILD_AF_TARGETS = 0x1016A326
PDAF_SETUP = 0x10113F04
DESC_SUBJECT = 0x10184EFA
ENGINE_PREPARE = 0x1018D716

# name, site, window, stock bytes, shape
#   shape: 'veneer' 4B b.w to a C veneer, 'literal' in-place
#   ldr.w pc + word, 'branch' b.w straight to the H stub.
SITES = [
    ("animal", 0x10073B82, 4, "06280dd0", "veneer"),
    ("submit", 0x10073E1A, 4, "77f1fff8", "veneer"),
    ("detwin", 0x100B9162, 4, "fff758ff", "veneer"),
    ("keep", 0x100BB492, 4, "062d09d0", "veneer"),
    ("route", 0x100BB560, 4, "0628d3d1", "veneer"),
    ("select", 0x1016A3B6, 12, "96f82000dff880a24ff0010b", "literal"),
    ("preview", 0x1016A606, 12, "04f1800000210646fff78afe", "literal"),
    ("frame", 0x1016B7DC, 14, "286842f6701101444046fef79efd", "literal"),
    ("publish", 0x1016E59C, 10, "062804d0032169700020", "literal"),
    ("dispmode", 0x10368880, 10, "70b590f8441000240729", "branch"),
    ("disppos", 0x10368358, 10, "e16e91f84430062b08d0", "branch"),
    ("outline", 0x104394E0, 10, "d8f8044040463a465946", "branch"),
    # 2026-12-20 focus drive: stock forces area 4 to the large-
    # area PDAF path (0x101140fa r7=0; area 6 with a subject
    # keeps r7=1) and clears the AF descriptor subject block
    # unless area 6 (0x101854da).  Adapters restore the stock
    # subject path only for an in-ROI wide-L subject.
    ("pdaf", 0x101140FC, 16, "3246cde900083b4629465046fff7fcfe", "literal"),
    ("desc", 0x101854DA, 12, "94f84d11062916d0c4f87801", "literal"),
    # 2026-12-20 engine mode pair (see header): engset is the
    # engine prepare BL, engmsg the two loads before the result
    # message reads the mode word back.  Both b.w to C veneers
    # (H is out of b.w range from the AF task, C is not).
    ("engset", 0x100E8496, 4, "a5f03ef9", "veneer"),
    ("engmsg", 0x100E8B52, 4, "616fce6f", "veneer"),
]
HOOK_OLD = {a: bytes.fromhex(h) for _n, a, _w, h, _s in SITES}
TABLE_OFF = {n: 4 * i for i, (n, *_r) in enumerate(SITES)}
# The unhooked video window-size site; build asserts stock bytes.
VIDEO_SITE = 0x100B759A
VIDEO_OLD = bytes.fromhex("062901d1")


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


def _call(target):
    return _mov("r12", target | 1) + "    blx r12\n"


def _asm(ks, text, addr):
    code, n = ks.asm(text, addr=addr)
    assert code and n, f"keystone failed at {addr:#x}:\n{text}"
    return bytes(code)


def _jmp(ks, addr, target):
    """ldr.w pc,[pc,#imm] + literal target|1; touches nothing."""
    if addr % 4 == 0:
        imm, pad = 0, b""
    else:                       # PC=addr+4, Align(PC,4)=addr+2
        imm, pad = 4, b"\x00\xbf"
    code = _asm(ks, f"    ldr.w pc, [pc, #{imm}]\n", addr)
    assert len(code) == 4
    return code + pad + (target | 1).to_bytes(4, "little")


def _cond(ks, addr, prefix, cond, yes, no):
    """prefix; b<cond>.w yes-tail; jmp no; yes-tail: jmp yes.

    Keystone mis-encodes absolute conditional targets, so the
    branch goes to a label over nop placeholders that are then
    replaced by the no-jump bytes (same length, asserted).
    """
    plen = len(_asm(ks, prefix, addr))
    no_jmp = _jmp(ks, addr + plen + 4, no)
    head = _asm(ks, prefix + f"    b{cond}.w w_yes\n"
                + "    nop\n" * (len(no_jmp) // 2) + "w_yes:\n", addr)
    assert len(head) == plen + 4 + len(no_jmp)
    return (head[:plen + 4] + no_jmp
            + _jmp(ks, addr + len(head), yes))


def _replay(ks, name, addr):
    """Stock replay for one site, registers already restored."""
    if name == "animal":        # cmp r0,#6; beq animal job
        return _cond(ks, addr, "    cmp r0, #6\n", "eq",
                     0x10073BA2, 0x10073B86)
    if name == "submit":
        c = _asm(ks, _call(SUBMIT_CV), addr)
        return c + _jmp(ks, addr + len(c), 0x10073E1E)
    if name == "detwin":
        c = _asm(ks, _call(DETECTION_WINDOW), addr)
        return c + _jmp(ks, addr + len(c), 0x100B9166)
    if name == "keep":          # cmp r5,#6; beq keep subject
        return _cond(ks, addr, "    cmp r5, #6\n", "eq",
                     0x100BB4AA, 0x100BB496)
    if name == "route":         # cmp r0,#6; bne background
        return _cond(ks, addr, "    cmp r0, #6\n", "ne",
                     0x100BB50C, 0x100BB564)
    if name == "select":
        c = _asm(ks, "    ldrb.w r0, [r6, #0x20]\n"
                 + _mov("r10", 0xC235318C)
                 + "    mov.w r11, #1\n", addr)
        return c + _jmp(ks, addr + len(c), 0x1016A3C2)
    if name == "preview":
        # Stock three + NULL rectangle stack argument (see header).
        c = _asm(ks, "    add.w r0, r4, #0x80\n"
                 "    movs r1, #0\n"
                 "    mov r6, r0\n"
                 "    movs r3, #0\n"
                 "    sub sp, #8\n"
                 "    str r3, [sp]\n"
                 + _call(BUILD_AF_TARGETS)
                 + "    add sp, #8\n", addr)
        return c + _jmp(ks, addr + len(c), 0x1016A612)
    if name == "frame":
        c = _asm(ks, "    ldr r0, [r5]\n"
                 "    movw r1, #0x2970\n"
                 "    add r1, r0\n"
                 "    mov r0, r8\n"
                 "    movs r3, #0\n"
                 "    sub sp, #8\n"
                 "    str r3, [sp]\n"
                 + _call(BUILD_AF_TARGETS)
                 + "    add sp, #8\n", addr)
        return c + _jmp(ks, addr + len(c), 0x1016B7EA)
    if name == "publish":
        # cmp r0,#6; beq publish subject; else area result + resume
        prefix = "    cmp r0, #6\n"
        plen = len(_asm(ks, prefix, addr))
        tail = _asm(ks, "    movs r1, #3\n"
                    "    strb r1, [r5, #1]\n"
                    "    movs r0, #0\n", addr + plen + 4)
        area = tail + _jmp(ks, addr + plen + 4 + len(tail), 0x1016E5A6)
        head = _asm(ks, prefix + "    beq.w w_pub\n"
                    + "    nop\n" * (len(area) // 2) + "w_pub:\n", addr)
        assert len(head) == plen + 4 + len(area)
        return (head[:plen + 4] + area
                + _jmp(ks, addr + len(head), 0x1016E5AA))
    if name == "dispmode":
        # cmp r1,#7 must be the last flag-setting instruction: the
        # literal jump after it is flag-neutral, stock bhs follows.
        c = _asm(ks, "    push {r4, r5, r6, lr}\n"
                 "    ldrb.w r1, [r0, #0x44]\n"
                 "    movs r4, #0\n"
                 "    cmp r1, #7\n", addr)
        return c + _jmp(ks, addr + len(c), 0x1036888A)
    if name == "disppos":
        return _cond(ks, addr,
                     "    ldr r1, [r4, #0x6c]\n"
                     "    ldrb.w r3, [r1, #0x44]\n"
                     "    cmp r3, #6\n", "eq",
                     0x10368374, 0x10368362)
    if name == "outline":
        # The four stock moves, then the stock blx r4 itself.
        c = _asm(ks, "    ldr.w r4, [r8, #4]\n"
                 "    mov r0, r8\n"
                 "    mov r2, r7\n"
                 "    mov r1, r11\n", addr)
        return c + _jmp(ks, addr + len(c), 0x104394EA)
    if name == "pdaf":
        c = _asm(ks, "    mov r2, r6\n"
                 "    strd r0, r8, [sp]\n"
                 "    mov r3, r7\n"
                 "    mov r1, r5\n"
                 "    mov r0, r10\n"
                 + _call(PDAF_SETUP), addr)
        return c + _jmp(ks, addr + len(c), 0x1011410C)
    if name == "desc":
        # cmp area,#6; subject tail calls stock filler, else clear
        prefix = "    ldrb.w r1, [r4, #333]\n    cmp r1, #6\n"
        plen = len(_asm(ks, prefix, addr))
        clear = _asm(ks, "    str.w r0, [r4, #376]\n", addr+plen+4)
        no = clear + _jmp(ks, addr+plen+4+len(clear), 0x101854E6)
        head = _asm(ks, prefix + "    beq.w w_desc\n"
                    + "    nop\n" * (len(no)//2) + "w_desc:\n", addr)
        yes_addr = addr + len(head)
        yes = _asm(ks, "    add.w r1, r4, #376\n    mov r0, r7\n"
                   + _call(DESC_SUBJECT), yes_addr)
        return (head[:plen+4] + no + yes
                + _jmp(ks, yes_addr+len(yes), 0x101854E6))
    if name == "engset":
        c = _asm(ks, _call(ENGINE_PREPARE), addr)
        return c + _jmp(ks, addr + len(c), 0x100E849A)
    if name == "engmsg":
        # The two stock loads; r0=1/r2=4/r3=3 are live for the
        # message tbb after the window and stay untouched.
        c = _asm(ks, "    ldr r1, [r4, #0x74]\n"
                 "    ldr r6, [r1, #0x7c]\n", addr)
        return c + _jmp(ks, addr + len(c), 0x100E8B56)
    raise AssertionError(name)


def _core_asm():
    return f"""
@ r0 = table offset -> r0 = adapter|1 or 0; touches r0-r3, r12
wide_core:
{_mov('r1', CTX)}    ldrb r1, [r1]
    cmp r1, #0
    bne.w wc_none
    push {{r0, lr}}
{_call(menu_host.F_GETSTATE)}    pop {{r3, lr}}
    cmp r0, #0
    beq.w wc_none
    movw r1, #{STATE_OFF}
    add r0, r1
    ldr r1, [r0, #4]
{_mov('r2', ON_MAGIC)}    cmp r1, r2
    bne.w wc_none
    ldr r0, [r0]
    cmp r0, #0
    beq.w wc_none
    ldr r0, [r0, r3]
    bx lr
wc_none:
    movs r0, #0
    bx lr

@ wide_af_set(table, on) -> 0 OK / 3 ERR_STATE
wide_set_i:
    push {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
{_call(toplcd_host.BLOCK)}    cmp r0, #0
    beq.w ws_err
    movw r1, #{STATE_OFF}
    add r0, r1
    movs r1, #0
    str r1, [r0, #4]
    dmb sy
    cmp r5, #0
    beq.w ws_done
    cmp r4, #0
    beq.w ws_done
    str r4, [r0]
    dmb sy
{_mov('r1', ON_MAGIC)}    str r1, [r0, #4]
ws_done:
    dmb sy
    movs r0, #0
    pop {{r4, r5, pc}}
ws_err:
    movs r0, #3
    pop {{r4, r5, pc}}
"""


def assemble(ks):
    """-> (body bytes at BASE, {site name: stub address})."""
    # Entry branch first; core+setter next so stub bl targets are
    # known; the setter label offset is found by assembling the
    # core alone (same text prefix, so the offset is exact).
    core_text = _core_asm()
    core_only = core_text.split("@ wide_af_set")[0]
    core_addr = BASE + 4
    set_i = core_addr + len(_asm(ks, core_only, core_addr))
    body = _asm(ks, f"    b.w #{set_i:#x}\n", BASE)
    assert len(body) == 4
    body += _asm(ks, core_text, core_addr)
    stubs = {}
    for name, _site, _w, _h, _shape in SITES:
        if (BASE + len(body)) % 4:
            body += b"\x00\xbf"
        addr = BASE + len(body)
        stubs[name] = addr
        head = _asm(ks, f"""
    push.w {{r0, r1, r2, r3, r12, lr}}
    movs r0, #{TABLE_OFF[name]}
    bl #{core_addr:#x}
    cmp r0, #0
    beq.w w_stock_{name}
    str r0, [sp, #16]
    pop.w {{r0, r1, r2, r3, r12, lr}}
    bx r12
w_stock_{name}:
    pop.w {{r0, r1, r2, r3, r12, lr}}
""", addr)
        body += head + _replay(ks, name, addr + len(head))
    assert BASE + len(body) <= END, \
        f"wide-af host {len(body)}B > budget {END - BASE}B"
    return body, stubs


def veneers(ks, stubs):
    """8B literal veneer per CV site, C-cave fragment."""
    out, addrs = b"", {}
    for name, _a, _w, _h, shape in SITES:
        if shape != "veneer":
            continue
        addr = VENEER + len(out)
        addrs[name] = addr
        out += _jmp(ks, addr, stubs[name])
        assert len(out) % 8 == 0
    assert VENEER + len(out) <= VENEER_END
    return out, addrs


def hook_patches(ks, stubs, veneer_addrs):
    """-> {site: replacement bytes, exactly the window}."""
    out = {}
    for name, site, window, _h, shape in SITES:
        if shape == "literal":
            code = _jmp(ks, site, stubs[name])
        else:
            target = veneer_addrs[name] if shape == "veneer" \
                else stubs[name]
            code = _asm(ks, f"    b.w #{target:#x}\n", site)
            assert len(code) == 4, (name, len(code))
        assert len(code) <= window, (name, len(code), window)
        code += b"\x00\xbf" * ((window - len(code)) // 2)
        assert len(code) == window, name
        out[site] = code
    return out
