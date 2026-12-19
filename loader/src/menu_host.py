#!/usr/bin/env python3
"""Menu host static in loader EG B cave (2026-12-13, multi-package.md).

Replaces the independent MENU.PATCH: the host lives in the stock-zero
B cave 0x10d30840..0x10d32c00 and executes in place (never copied to
RAM).  Packages register one menu row each from INIT via
menu_register(desc); the loader calls menu_finalize() at the end of
multi_run (including the stop path) which fingerprints the stock
menu structures and, iff >=1 row registered, builds an 8th tab row
(page 1 tab column -> own page 0) + own page tables in one malloc
RAM block and publishes them.  Zero rows = stock menu (7 tabs),
page 0 untouched.  The Setup-menu entry row is gone (2026-12-13
top-level tab direction); summary_fn is still invoked by
write_all_slots (its return value is discarded since 2026-12-15:
slot 299 is row 5's value slot, summary is no longer written to
any slot) because SLOW's summary_fn lazily registers its toplcd
exposure callback -- finalize-time write_all_slots is what arms
the shoulder countdown even if the user never opens the menu.

Subpage (2026-12-13): a main row with flags bit0 is a subpage
entry; menu_register_sub(desc) registers rows of the (single)
subpage.  Multi-subpage (2026-12-14, GRID): desc flags high byte
is the subpage group (0=legacy sound, 1=aspect, 2=grid,
3=pixel shift; entry flags = 1|(group<<8), sub desc flags =
group<<8, group>7 is ERR_BAD_DESC).  Groups are a host-owned
RAM table only -- every group shares the one subpage object
(page 955), the own page 0 record, and the same slot/row-ID
pool, so no stock page ID, widget, or cave byte is consumed
per group.  Raised 4 -> 8 on 2026-12-18 (all four were in
use): +260 B of malloc RAM per group (256 desc stride + 4
count), block 13040 -> 14080, code size unchanged (two cmp
immediates and the movw layout immediates).  Group numbers
are a static, project-wide allocation, not arbitrated at
runtime: two packages registering the same group merge
their rows into one subpage (8-row cap applies to the sum),
so a new package must take a group no shipped package uses.
Each group has its own
8-desc array at GROUP_DESC_OFF (stride 256 = 8x32 exactly,
block tail since 2026-12-15) + count at GROUP_CNT_OFF;
entering an entry copies its whole group stride into the
SUB_DESC_OFF array and sets
ST_SUB_N/sub-meta to the group count (sub_group_load helper in the
C cave after the slow apex code, moved 2026-12-14 when the sound
host grew over its old B-cave gap), so all view code is unchanged.
ST_SUB_N is the total registered sub rows until first entry, then
the current group count.  Grid host state (cfg/table) is appended
after the group counts (GRID_CFG_OFF/GRID_TABLE_OFF, grid_host.py).
Entering the entry row flips the own page to the sub
view (same page 0 record, meta/geometry counts and event
destinations rewritten by the host, title = entry label);
left/return events in the sub view flip back to the main view.
Label-length fix (2026-12-13): row widgets cache the bound
slot's text length at creation and binder rebind of the same
slot does not recompute it, so enter_sub/back_stub call
write_all_slots BEFORE open_page/return lets the framework
(re)create widgets -- otherwise first subpage entry truncates
labels to the previous view's lengths (声音选择->声音选, 音量
blank) and returning draws a trailing box after 快门声.
Tab-column preview (focus byte = 1) and tab enter reset to the
main view.  Preview has no enter handler, so the first preview
after a language change built widgets from the previous
language's slots (EN labels truncated to the Chinese lengths
Ext/Contr/Shu with CJK-font spacing; CN labels all tofu boxes
at the English lengths/font) and own_cb0's later write_all_slots
+ binder could not repair the cached length/font.  Fix
(2026-12-15): page_getter_hook intercepts open(2,0) -- the
getter runs before the framework builds row widgets -- and,
only when the language index changed since the last
write_all_slots, view_reset + write_all_slots first, mirroring
enter_handler.  Entry action_fn is not called.  Sub rows use the
same slot pool / row IDs by index; built rows are always 10.
Subpage code lives in the B-cave free tail at SUB_BASE (main
host chunk has no room left); both chunks assemble as one asm
with padding between, branches are relative.

Descriptor (32 B, copied by host, AAPCS callbacks):
  +0  u32 size_version   low16 = desc size (>=32), high16 = 1
  +4  u16 order_key      sort key, stable for equal keys
  +6  u16 flags          bit0 = subpage entry (main rows only)
  +8  const u16 *label_utf16
  +12 const char *(*value_fn)(void *ctx)    ASCII, NULL -> blank
  +16 int (*action_fn)(void *ctx)           enter-key action
  +20 const char *(*summary_fn)(void *ctx)  NULL = abstain
  +24 void *ctx
  +28 u32 summary_prio   highest non-NULL summary wins slot 299
menu_register returns 0 OK, 1 ERR_FULL (>MAX_ROWS), 2 ERR_BAD_DESC,
3 ERR_STATE (already finalized / bad state / malloc failed).  It only
registers; nothing is published until menu_finalize().

State pointer: before finalize it is stashed in page-0 record word
+0x24 (stock zero, host-owned resource; finalize fingerprint checks
the other 10 words are zero and clears the cell on 0-row/failure).
After publish, callbacks derive the RAM block from page0 meta ptr
minus OWN_META_OFF.  Registering after finalize returns ERR_STATE
(finalized flag / magic check).

Slots: rows use label/value pairs LABEL_SLOTS/VALUE_SLOTS (claim
277-299; 290/297 stock-named, never written), title 298.
IDs: entry 0x2400, title 0x2401, rows 0x2402+idx.  MAX_ROWS=10
(2026-12-15): meta total=n, per_screen=min(n,8), geometry arrays
hold the 8 screen rows (framework indexes row % per_screen, stock
page build creates widgets for all total rows and the container
holds 140 rows, so own_cb0 binders every row).  Sub rows
5 -> 8 (2026-12-18): nothing in the stock framework capped
them at 5 -- controls/dispatch/events/row stubs/slots are
built for 10 rows, geometry holds the 8 screen rows (last
box y426..474 of the 480 screen, stock pages run total 36 /
per_screen 8 the same way), and the group stride 256 is
exactly 8 descs.  The real caps were host RAM and one
immediate: the current-group copy at 4352 had only 192 B
before the subpage object at 4544 (6 descs; 7 would have
overwritten the object, 8 the sub meta too), registration
compared against 5, and sub_group_load copied 160 B.  The
64 B between the top-LCD state (4224..4288) and the old copy
was unowned (the +0x10c0 audio state in old docstrings moved
to 8200 long ago; no code references it), so SUB_DESC_OFF
moves 4352 -> 4288 and the copy is the full 256 B stride:
4288..4544, touching both neighbours exactly, block size
and every other offset unchanged, and a short group now
clears the previous group's descs instead of leaving them
past the count.  8 is also the clean ceiling: at <=8 the
sub meta writes that store n|n<<16 (sub_group_load,
view_reset, choice flip) already equal total=n,
per_screen=min(n,8), every row is on one screen (no sub
scrolling, selection restore first_visible=0 stays valid),
and 9+ would need a wider stride, a relocated copy, and
per_screen capping in those three writes.  The choice view
is deliberately untouched: its 5-row window over up to 32
options is its own synth array (4704..4864) and scroll
logic, not the sub cap; opening it from an 8-row subpage
raises the counts to the window and the flip restores 8.  The layout return icon (type4 id 0xd43) is
overwritten with the terminator record: no top-right icon in any
view, back is left/MENU (event dest 934 / back_stub).

Nested subpage + style-111 restore (2026-12-18, focus
extensions trap/auto submenus + MF-distance garble fault).
menu_sub_open(group, title_table), called from a sub row
action, swaps the CURRENT subpage in place to another
registered group -- the choice view's proven in-place flip
(counts + fix_events + write_all_slots + selection + notify
943), but the rows stay ordinary descriptors, so switches
and values toggle in place and the user stays on the page
(a choice list would kick them back on every confirm, which
the user had already rejected).  One level only: state
+8136 holds the {zh,en} title table (nonzero = nested;
write_all_slots titles from it instead of the main entry)
and +8140 the parent row (state+52, the row that opened
it).  Back in the nested view reloads the parent group
(sub_group_load from ST_ENTRY -- the parent group number
never needed storing), restores the parent selection, and
keeps the framework on the page with the choice stay flag
(choice state +28 set before fix_events so the back
destination the framework reads after the handler is 933,
cleared after the notify; the next cb0 rewrites 934).
view_reset clears the nest, so tab enter / preview /
language change always land on the main view, and nested
is unreachable in view 0 (plain back only runs when not
nested, choice flips return to the view they opened from
-- a choice opened from a nested row therefore also
works).  Groups are the same static allocation: a nested
group must be one no main entry uses (AF: 4 parent, 5/6
nested).  Code lives in four proven-executable cave gaps
(retired diag dispatch 0x10d321f0, slow-dial tail
0x10d3230c, slow cap margin 0x10d32498, apex tail +
retired qreject/retain 0x10d49798); the menu main chunk
grows by zero bytes (the title call is retargeted) and the
tail by 20 of its last 20 bytes (exactly full).  Camera
status: nested pages have been used successfully with AF
v16; touch/dial details in the nested view were not
separately confirmed (docs/API-EXAMPLES.md), and the
label-length cache across the flip and MENU re-entry while
nested stay unitemised.

Style 111 is ONE global runtime record (0xC201B664) shared
by the menu labels and every HUD banner: the slot writers
recopy the stock record, then the writer patches font/px.
An ASCII banner (MF distance digits: font 19, 28px) left
it patched, nothing restored it, and returning to the own
page by a path that builds widgets before any slot rewrite
(preview / last page, same language) cached font 19 into
the Chinese row widgets -- whole page tofu, value column
(style 2) fine.  Contract now: the page getter restores
{zh 2 / other 19, 36, 100, 2} before returning the own
page (2,0) or the sub/choice objects (955/956), i.e.
before the framework can build widgets on ANY entry path;
and the HUD re-assert rewrites its own font+px every
commit (hud_style leaf here, called from hud_host's
re-assert), so a getter call during shooting can at most
affect the banner until the next commit, never stick.
Slot text was never wrong, so no slot rewrite or view flip
is needed and unrelated getter calls stay harmless.

Heap size (2026-12-13 boot fix): mr_common mallocs/memsets the
full HOST_STATE_SIZE (4672).  The subpage build writes the sub
obj at +4544 (44 B) and sub meta at +4592 (24 B, ends 4616);
allocating only 4544 (SUB_OBJ_OFF mistaken for the total) made
finalize write 72 B past the block and corrupt the heap
(real-camera boot lag / no menu).  assemble_host asserts the
layout fits and the asm really requests HOST_STATE_SIZE.
"""
# NOTE 2026-12-13: this file was reconstructed from the
# compiled module after an accidental truncation; the asm
# text below is the exact host_asm()/tail_asm() output of
# the lost source (constants baked in).  Assembly output
# verified byte-identical against the pre-truncation pyc.
import struct  # noqa: F401  (kept from original)

import diag_layout

ASCII_SLOT_WRITER = 272623632
BACK_CODES = (570, 597, 688)
BACK_HANDLER_STOCK = 272661653
BINDER = 272621560
CB2_STOCK = 272662257
CONTROL_FLAGS = 12301
DESC_OFF = 64
DESC_SIZE = 32
DESC_VERSION = 1
ENTER_EVENTS = (571, 576, 596, 609)
ENTRY_ID = 9216
ERR_BAD_DESC = 2
ERR_FULL = 1
ERR_OK = 0
ERR_STATE = 3
FIND_WIDGET = 272620402
FLAG_SUBPAGE = 1
FOCUS_ADDR = 3254365252
FONT_BYTE_ADDR = 3254892132
GEO_BOX_OFF = 4936
GEO_LABEL_OFF = 5000
GEO_VALUE_OFF = 5064
GET_WIDGET = 272628700
HOST_BASE = 282265664
HOST_END = 282274816
HOST_PKG_ID = 1213158228  # 'HOST'
HOST_RES = [(1, 0, 0), (2, 277, 299), (3, 0x2400, 0x240B)]
HOST_STATE_SIZE = diag_layout.BLOCK_SIZE  # 14080, tail below
# Multi-subpage groups + grid host state.  2026-12-15 MAX_ROWS=10
# layout: main desc 64..384 (10x32), tab block shifted +160
# (384..2448, own meta 2496 unchanged), own controls 2616..2896,
# dispatch 2896..2936, own events appended at block tail
# 9440..12000, group desc/counts 12000..14080 (8 groups since
# 2026-12-18); geometry arrays in
# the former choice dead zone 4936/5000/5064 (8 entries each).
# Everything at 4224..9440 (toplcd/slow/sound/diag/grid cfg)
# keeps its offset.  Slow-tier host state
# appended at +6164 (enabled/built/registered/off_phase) with
# the 122x16B RAM dial list at +6184..8136, cap diag
# 8136..8159, sound diag spare 8160..8199, sound state
# 8200..8271, then the literal DSID 0x204 cap source copy +
# deps copy + getter counters (diag_layout.py, single
# definition; block malloc'd and zeroed whole, so every
# counter starts at 0).
GROUP_DESC_OFF = 12000     # 8 groups x 8 descs, stride 256
GROUP_STRIDE = 256         # 8x32 exactly; lsl #8 in the asm
MAX_SUB_GROUPS = 8
GROUP_CNT_OFF = GROUP_DESC_OFF + MAX_SUB_GROUPS * GROUP_STRIDE
# 14048; 8 x u32 group row counts, block tail
assert GROUP_CNT_OFF + MAX_SUB_GROUPS * 4 == HOST_STATE_SIZE
GRID_CFG_OFF = 6156        # grid_host packed config (0 = inactive)
GRID_TABLE_OFF = 6160      # grid_host handler table ptr (0 = none)
SUB_GROUP_LOAD = 0x10D32400  # B old-sound area (2026-12-14)
                            # (70B; next B patch at +72, B gap 0x10d328ac was
                            # overrun by the 1792B sound host)
LABEL_SLOTS = (291, 292, 293, 289, 287, 285, 284, 283, 282, 281)
MALLOC = 269896260
MAX_ROWS = 10
MAX_SUB_ROWS = 8
MENU_FINALIZE = 282265668
MENU_REGISTER = 282265664
MENU_REGISTER_SUB = 282274048
NOOP_HANDLER = 272661525
OWN_CB_OFF = 4064
OWN_CONTROLS_OFF = 2616
OWN_DISPATCH_OFF = 2896
OWN_EVENTS_OFF = 9440
OWN_GEO_OFF = 4088
OWN_LAYOUT_OFF = 2520
OWN_META_OFF = 2496
OWN_PAGE_OBJ = 3246601636
PARENT_OBJ = 3246601680
REFRESH = 272662482
ROW_ID_BASE = 9218
ROW_STUB_BASE = 282265672
SLOT_POOL = (277, 278, 279, 280, 281, 282, 283, 284, 285, 286,
             287, 288, 289, 291, 292, 293, 294, 295, 296, 299)
SLOT_TABLE = 3254886756
STATE_MAGIC = 1513506899
ST_BUILT = 40
ST_ENTER_CNT = 16
ST_ENTRY = 36
ST_FINAL = 8
ST_MAGIC = 0
ST_N = 4
ST_OWN_CB0_CNT = 20
ST_RESULT = 12
ST_SUB_N = 32
ST_TAB_META = 28
ST_VIEW = 24
SUB_BASE = 282274048
SUB_DESC_OFF = 4288        # 8 descs 4288..4544 (was 4352, 5 rows;
                           # top-LCD state ends 4288, sub obj 4544)
SUB_OBJ_OFF = 4544
SUB_META_OFF = 4592
SUB_PAGE_ID = 955
CHOICE_OBJ_OFF = 4864
CHOICE_META_OFF = 4912
CHOICE_PAGE_ID = 956
CHOICE_CONTROLS_OFF = 4992
CHOICE_LAYOUT_OFF = 5136
CHOICE_GEO_OFF = 5232
PAGE_GETTER_HOOK = 282274056  # SUB_BASE + 8
# Sub-row ceiling invariants (2026-12-18, see docstring): the
# group stride and the current-group copy each hold exactly
# MAX_SUB_ROWS descs, and every sub row fits one screen, so
# the n|n<<16 sub meta writes need no per_screen cap.
assert GROUP_STRIDE == MAX_SUB_ROWS * DESC_SIZE
assert SUB_DESC_OFF + MAX_SUB_ROWS * DESC_SIZE == SUB_OBJ_OFF
assert MAX_SUB_ROWS <= 8 <= MAX_ROWS
SUMMARY_SLOT = None  # retired 2026-12-15: summary_fn called,
# return discarded; slot 299 is row 5 value
TAB_CB_TABLE_ROM = 275178400
TAB_CONTROLS_OFF = 384
TAB_CONTROLS_ROM = 288153756
TAB_DISPATCH_OFF = 608
TAB_DISPATCH_ROM = 288176396
TAB_EVENTS_MAX = 128
TAB_EVENTS_OFF = 848
TAB_GEO_BOX_OFF = 656
TAB_GEO_LABEL_OFF = 720
TAB_GEO_OFF = 640
TAB_GEO_VALUE_OFF = 784
TAB_ICON_INDEX = 9
TAB_LABEL_ID = 788
TAB_META = 3246856432
TAB_PAGE_OBJ = 3246601680
TAB_ROWS = 7
TAB_ROW_PITCH = 52
TAIL_LABELS = ('menu_register_sub', 'view_reset', 'view_sync', 'enter_sub', 'fix_events', 'write_summary_tail', 'title_fix_tail', 'build_sub')
TEMPLATE_CONTROLS = 289044740
TEMPLATE_DISPATCH = 289286180
TEMPLATE_FLAGS = 4098
TEMPLATE_GEOMETRY = 289691500
TEMPLATE_LAYOUT = 289011916
TEMPLATE_META = 3246870136
TEMPLATE_PAGE_OBJ = 3246623108
TEXT_CACHE_INVALIDATE = 273601458
TITLE_ID = 9217
TITLE_SLOT = 298
UTF16_SLOT_WRITER = 272623724
VALUE_SLOTS = (294, 295, 296, 288, 286, 299, 280, 279, 278, 277)


def _mov(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}\n")


def _call(reg, addr):
    return _mov(reg, addr | 1) + f"    blx {reg}\n"


def _host_asm_baked():
    return '\n    b.w menu_register\n    b.w menu_finalize\n    movs r0, #0\n    b.w row_dispatch\n    .hword 0\n    movs r0, #1\n    b.w row_dispatch\n    .hword 0\n    movs r0, #2\n    b.w row_dispatch\n    .hword 0\n    movs r0, #3\n    b.w row_dispatch\n    .hword 0\n    movs r0, #4\n    b.w row_dispatch\n    .hword 0\n\nmenu_register:\n    movs r9, #0\n    b.w mr_common\nmr_common:\n    push.w {r4, r5, r6, r7, r8, r9, r10, r11, lr}\n    mov r5, r0\n    cmp r5, #0\n    beq.w mr_bad_desc\n    ldr r0, [r5]\n    uxth r1, r0\n    cmp r1, #32\n    blo.w mr_bad_desc\n    lsr r0, r0, #16\n    cmp r0, #1\n    bne.w mr_bad_desc\n    ldr r0, [r5, #8]\n    cmp r0, #0\n    beq.w mr_bad_desc\n    movw r7, #0x35a4\n    movt r7, #0xc183\n    ldr r4, [r7, #0x24]\n    cmp r4, #0\n    bne.w mr_have_state\n    movw r0, #4672\n    movs r1, #0\n    movw r3, #0x4a45\n    movt r3, #0x1016\n    blx r3\n    cmp r0, #0\n    beq.w mr_err_state\n    mov r4, r0\n    movw r1, #4672\n    bl memset_zero\n    movw r0, #0x4853\n    movt r0, #0x5a36\n    str r0, [r4]\n    str r4, [r7, #0x24]\nmr_have_state:\n    ldr r0, [r4]\n    movw r1, #0x4853\n    movt r1, #0x5a36\n    cmp r0, r1\n    bne.w mr_err_state\n    ldr r0, [r4, #8]\n    cmp r0, #0\n    bne.w mr_err_state\n    cmp r9, #0\n    bne.w mr_sub_params\n    movw r10, #64\n    movs r11, #4\n    b.w mr_params_done\nmr_sub_params:\n    movw r10, #4352\n    movs r11, #32\nmr_params_done:\n    add r0, r4, r11\n    ldr r6, [r0]\n    cmp r6, #5\n    bhs.w mr_full\n    ldrh r8, [r5, #4]\n    movs r7, #0\nmr_find_pos:\n    cmp r7, r6\n    bhs.w mr_shift\n    add r0, r4, r10\n    add r0, r0, r7, lsl #5\n    ldrh r0, [r0, #4]\n    cmp r0, r8\n    bhi.w mr_shift\n    adds r7, #1\n    b.w mr_find_pos\nmr_shift:\n    mov r0, r6\nmr_shift_loop:\n    cmp r0, r7\n    bls.w mr_copy_desc\n    subs r0, #1\n    add r1, r4, r10\n    add r1, r1, r0, lsl #5\n    add.w r2, r1, #32\n    movs r3, #8\nmr_shift_word:\n    ldr r12, [r1], #4\n    str r12, [r2], #4\n    subs r3, #1\n    bne.w mr_shift_word\n    b.w mr_shift_loop\nmr_copy_desc:\n    add r0, r4, r10\n    add r0, r0, r7, lsl #5\n    mov r1, r5\n    movs r2, #32\n    bl memcpy_h\n    adds r6, #1\n    add r0, r4, r11\n    str r6, [r0]\n    movs r0, #0\n    pop.w {r4, r5, r6, r7, r8, r9, r10, r11, pc}\nmr_full:\n    movs r0, #1\n    pop.w {r4, r5, r6, r7, r8, r9, r10, r11, pc}\nmr_bad_desc:\n    movs r0, #2\n    pop.w {r4, r5, r6, r7, r8, r9, r10, r11, pc}\nmr_err_state:\n    movs r0, #3\n    pop.w {r4, r5, r6, r7, r8, r9, r10, r11, pc}\n\nmenu_finalize:\n    push.w {r4, r5, r6, r7, r8, lr}\n    movw r7, #0x35a4\n    movt r7, #0xc183\n    ldr r4, [r7, #0x24]\n    cmp r4, #0\n    beq.w mf_zero\n    ldr r0, [r4]\n    movw r1, #0x4853\n    movt r1, #0x5a36\n    cmp r0, r1\n    bne.w mf_fail_keep\n    ldr r0, [r4, #8]\n    cmp r0, #0\n    beq.w mf_not_final\n    ldr r0, [r4, #12]\n    pop.w {r4, r5, r6, r7, r8, pc}\nmf_not_final:\n    ldr r8, [r4, #4]\n    cmp r8, #0\n    beq.w mf_clear_zero\n    cmp r8, #5\n    bhi.w mf_fail\n    bl mf_fingerprint\n    cmp r0, #0\n    bne.w mf_fail\n    bl mf_build\n    bl write_all_slots\n    bl mf_publish\n    movs r0, #1\n    str r0, [r4, #8]\n    str r8, [r4, #12]\n    mov r0, r8\n    pop.w {r4, r5, r6, r7, r8, pc}\nmf_clear_zero:\n    movs r0, #0\n    str r0, [r7, #0x24]\nmf_zero:\n    movs r0, #0\n    pop.w {r4, r5, r6, r7, r8, pc}\nmf_fail:\n    movs r0, #0\n    str r0, [r7, #0x24]\n    movs r0, #2\n    str r0, [r4, #8]\n    movs r0, #-1\n    str r0, [r4, #12]\n    pop.w {r4, r5, r6, r7, r8, pc}\nmf_fail_keep:\n    movs r0, #-1\n    pop.w {r4, r5, r6, r7, r8, pc}\n\nmf_fingerprint:\n    push.w {r5, r6, r7, lr}\n    movw r5, #0x35d0\n    movt r5, #0xc183\n    ldr r6, [r5, #0x28]\n    movw r0, #0x18f0\n    movt r0, #0xc187\n    cmp r6, r0\n    bne.w mff_bad\n    ldr r0, [r6, #0xc]\n    movw r1, #0xe09c\n    movt r1, #0x112c\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r0, [r6, #0x10]\n    movw r1, #0x390c\n    movt r1, #0x112d\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r0, [r6, #0x14]\n    movs r1, #7\n    orr.w r1, r1, r1, lsl #16\n    cmp r0, r1\n    bne.w mff_bad\n    movw r7, #0x35a4\n    movt r7, #0xc183\n    movs r1, #0\nmff_page0:\n    cmp r1, #11\n    bhs.w mff_template\n    cmp r1, #9\n    beq.w mff_page0_next\n    ldr r0, [r7, r1, lsl #2]\n    cmp r0, #0\n    bne.w mff_bad\nmff_page0_next:\n    adds r1, #1\n    b.w mff_page0\nmff_template:\n    movw r7, #0x8984\n    movt r7, #0xc183\n    ldr r0, [r7]\n    movw r1, #0x0002\n    movt r1, #0x01e8\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r7, [r7, #0x28]\n    movw r0, #0x4e78\n    movt r0, #0xc187\n    cmp r7, r0\n    bne.w mff_bad\n    ldr r0, [r7]\n    movw r1, #4098\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r0, [r7, #8]\n    movw r1, #0xf8cc\n    movt r1, #0x1139\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r0, [r7, #0x10]\n    movw r1, #0x2824\n    movt r1, #0x113e\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r0, [r7, #0x14]\n    movw r1, #3\n    movt r1, #3\n    cmp r0, r1\n    bne.w mff_bad\n    ldr r0, [r6, #0x10]\n    ldr r0, [r0, #24]\n    movs r1, #128\n    movw r2, #824\n    bl check_events\n    cmp r0, #0\n    bne.w mff_bad\n    movw r0, #0x2824\n    movt r0, #0x113e\n    ldr r0, [r0]\n    movs r1, #16\n    movw r2, #489\n    bl check_events\n    cmp r0, #0\n    bne.w mff_bad\n    movs r0, #0\n    pop.w {r5, r6, r7, pc}\nmff_bad:\n    movs r0, #1\n    pop.w {r5, r6, r7, pc}\n\ncheck_events:\n    push.w {r4, r5, r6, r7, r8, lr}\n    mov r5, r0\n    mov r6, r1\n    mov r7, r2\n    movs r8, #0\n    movs r4, #0\nce_loop:\n    cmp r4, r6\n    bhs.w ce_bad\n    add r0, r5, r4, lsl #4\n    ldr r0, [r0]\n    movw r1, #0x2f4\n    cmp r0, r1\n    beq.w ce_term\n    bl is_enter\n    cmp r0, #0\n    beq.w ce_next\n    adds r8, #1\n    add r0, r5, r4, lsl #4\n    ldr r0, [r0, #12]\n    cmp r0, r7\n    bne.w ce_bad\nce_next:\n    adds r4, #1\n    b.w ce_loop\nce_term:\n    cmp r8, #4\n    bne.w ce_bad\n    movs r0, #0\n    pop.w {r4, r5, r6, r7, r8, pc}\nce_bad:\n    movs r0, #1\n    pop.w {r4, r5, r6, r7, r8, pc}\n\nis_enter:\n    movw r1, #0x23b\n    cmp r0, r1\n    beq.w ie_yes\n    movw r1, #0x240\n    cmp r0, r1\n    beq.w ie_yes\n    movw r1, #0x254\n    cmp r0, r1\n    beq.w ie_yes\n    movw r1, #0x261\n    cmp r0, r1\n    beq.w ie_yes\n    movs r0, #0\n    bx lr\nie_yes:\n    movs r0, #1\n    bx lr\n\nmf_build:\n    push.w {r5, r6, r7, lr}\n    movw r5, #0x35d0\n    movt r5, #0xc183\n    ldr r6, [r5, #0x28]\n    str r6, [r4, #28]\n    addw r0, r4, #224\n    ldr r1, [r6, #0xc]\n    movs r2, #196\n    bl memcpy_h\n    addw r7, r4, #420\n    mov r0, r7\n    ldr r1, [r6, #0xc]\n    add.w r1, r1, #168\n    movs r2, #28\n    bl memcpy_h\n    movw r1, #0xffff\n    str r1, [r7, #4]\n    movs r1, #9\n    str r1, [r7, #20]\n    movw r1, #9216\n    str r1, [r7, #24]\n    addw r0, r4, #448\n    ldr r1, [r6, #0x10]\n    movs r2, #28\n    bl memcpy_h\n    addw r0, r4, #476\n    addw r1, r4, #688\n    str r1, [r0]\n    ldr r0, [r6, #0x10]\n    ldr r1, [r0, #24]\n    addw r0, r4, #688\n    movs r2, #0\nmfb_tab_events:\n    cmp r2, #128\n    bhs.w mfb_tab_geo\n    add r3, r1, r2, lsl #4\n    push.w {r0, r1, r2}\n    add r0, r0, r2, lsl #4\n    mov r1, r3\n    movs r2, #16\n    bl memcpy_h\n    pop.w {r0, r1, r2}\n    add r3, r0, r2, lsl #4\n    ldr r12, [r3]\n    movw r0, #0x2f4\n    cmp r12, r0\n    beq.w mfb_tab_geo\n    mov r0, r12\n    push.w {r1, r2, r3}\n    bl is_enter\n    pop.w {r1, r2, r3}\n    cmp r0, #0\n    beq.w mfb_tab_ev_next\n    adr.w r0, enter_handler\n    adds r0, #1\n    str r0, [r3, #4]\n    movs r0, #0\n    str r0, [r3, #12]\nmfb_tab_ev_next:\n    addw r0, r4, #688\n    adds r2, #1\n    b.w mfb_tab_events\nmfb_tab_geo:\n    addw r0, r4, #480\n    movs r1, #8\n    str r1, [r0]\n    addw r1, r4, #496\n    str r1, [r0, #4]\n    addw r1, r4, #560\n    str r1, [r0, #8]\n    addw r1, r4, #624\n    str r1, [r0, #12]\n    movs r5, #0\nmfb_tab_geo_loop:\n    cmp r5, #8\n    bhs.w mfb_own_meta\n    movs r0, #52\n    mul r0, r5, r0\n    addw r1, r4, #496\n    add r1, r1, r5, lsl #3\n    movs r2, #0\n    strh r2, [r1]\n    strh r0, [r1, #2]\n    movs r2, #64\n    strh r2, [r1, #4]\n    add.w r2, r0, #52\n    strh r2, [r1, #6]\n    addw r1, r4, #560\n    add r1, r1, r5, lsl #3\n    movw r2, #0xffff\n    movt r2, #0xffff\n    str r2, [r1]\n    str r2, [r1, #4]\n    adds r5, #1\n    b.w mfb_tab_geo_loop\nmfb_own_meta:\n    ldr r1, [r4, #4]\n    ldr r2, [r4, #32]\n    cmp r1, r2\n    bhs.w mfb_built_ok\n    mov r1, r2\nmfb_built_ok:\n    str r1, [r4, #40]\n    addw r0, r4, #624\n    addw r1, r4, #496\n    movs r2, #64\n    bl memcpy_h\n    addw r0, r4, #2496\n    movw r1, #4098\n    str r1, [r0]\n    addw r1, r4, #4088\n    str r1, [r0, #4]\n    addw r1, r4, #2520\n    str r1, [r0, #8]\n    addw r1, r4, #2616\n    str r1, [r0, #12]\n    addw r1, r4, #2760\n    str r1, [r0, #16]\n    ldr r1, [r4, #4]\n    mov r2, r1\n    lsl r2, r2, #16\n    orr r1, r2\n    str r1, [r0, #20]\n    addw r0, r4, #2520\n    movw r1, #0xf8cc\n    movt r1, #0x1139\n    movs r2, #96\n    bl memcpy_h\n    addw r0, r4, #2520\n    movw r1, #0\n    movt r1, #9217\n    str r1, [r0, #28]\n    addw r0, r4, #4064\n    adr.w r1, own_cb0\n    adds r1, #1\n    str r1, [r0]\n    movs r1, #0\n    str r1, [r0, #4]\n    movw r1, #0x7ef1\n    movt r1, #0x1040\n    str r1, [r0, #8]\n    movs r1, #0\n    str r1, [r0, #12]\n    str r1, [r0, #16]\n    addw r0, r4, #4088\n    ldr r1, [r4, #4]\n    str r1, [r0]\n    addw r1, r4, #4088\n    add.w r1, r1, #16\n    str r1, [r0, #4]\n    addw r1, r4, #4088\n    add.w r1, r1, #56\n    str r1, [r0, #8]\n    addw r1, r4, #4088\n    add.w r1, r1, #96\n    str r1, [r0, #12]\n    movs r5, #0\nmfb_row_loop:\n    ldr r0, [r4, #40]\n    cmp r5, r0\n    bhs.w mfb_done\n    adr.w r6, slot_table\n    add r0, r6, r5, lsl #1\n    ldrh r6, [r0]\n    addw r0, r4, #2616\n    movs r1, #28\n    mul r1, r5, r1\n    add r0, r0, r1\n    str r6, [r0]\n    movw r1, #0xffff\n    str r1, [r0, #4]\n    str r1, [r0, #8]\n    movs r1, #2\n    str r1, [r0, #12]\n    movw r1, #12301\n    str r1, [r0, #16]\n    adr.w r6, slot_table\n    add.w r6, r6, #10\n    add r1, r6, r5, lsl #1\n    ldrh r1, [r1]\n    str r1, [r0, #20]\n    movw r1, #9218\n    add r1, r1, r5\n    str r1, [r0, #24]\n    addw r0, r4, #2760\n    addw r1, r4, #2784\n    add r1, r1, r5, lsl #8\n    str r1, [r0, r5, lsl #2]\n    movw r1, #0x2824\n    movt r1, #0x113e\n    ldr r1, [r1]\n    addw r0, r4, #2784\n    add r0, r0, r5, lsl #8\n    push.w {r0}\n    movw r2, #256\n    bl memcpy_h\n    pop.w {r0}\n    movs r6, #0\nmfb_ev_loop:\n    cmp r6, #16\n    bhs.w mfb_geo\n    add r7, r0, r6, lsl #4\n    ldr r1, [r7]\n    push.w {r6, r7}\n    mov r0, r1\n    bl is_enter\n    pop.w {r6, r7}\n    cmp r0, #0\n    beq.w mfb_ev_next\n    movw r1, #2121\n    movt r1, #4307\n    add r1, r1, r5, lsl #3\n    str r1, [r7, #4]\n    movw r1, #933\n    str r1, [r7, #12]\nmfb_ev_next:\n    addw r0, r4, #2784\n    add r0, r0, r5, lsl #8\n    adds r6, #1\n    b.w mfb_ev_loop\nmfb_geo:\n    movs r0, #52\n    mul r0, r5, r0\n    adds r0, #62\n    addw r1, r4, #4088\n    add.w r1, r1, #16\n    add r1, r1, r5, lsl #3\n    movs r2, #72\n    strh r2, [r1]\n    strh r0, [r1, #2]\n    movw r2, #702\n    strh r2, [r1, #4]\n    add.w r2, r0, #48\n    strh r2, [r1, #6]\n    addw r1, r4, #4088\n    add.w r1, r1, #56\n    add r1, r1, r5, lsl #3\n    movs r2, #78\n    strh r2, [r1]\n    add.w r2, r0, #4\n    strh r2, [r1, #2]\n    movw r2, #612\n    strh r2, [r1, #4]\n    add.w r2, r0, #44\n    strh r2, [r1, #6]\n    addw r1, r4, #4088\n    add.w r1, r1, #96\n    add r1, r1, r5, lsl #3\n    movw r2, #622\n    strh r2, [r1]\n    mov r2, r0\n    strh r2, [r1, #2]\n    movw r2, #702\n    strh r2, [r1, #4]\n    add.w r2, r0, #48\n    strh r2, [r1, #6]\n    adds r5, #1\n    b.w mfb_row_loop\nmfb_done:\n    bl fix_events\n    pop.w {r5, r6, r7, pc}\n\nmf_publish:\n    push.w {r5, r6, r7, lr}\n    movw r7, #0x35a4\n    movt r7, #0xc183\n    addw r0, r4, #4064\n    str r0, [r7, #0x10]\n    addw r0, r4, #2496\n    str r0, [r7, #0x28]\n    movw r0, #0x35d0\n    movt r0, #0xc183\n    str r0, [r7, #4]\n    movs r0, #2\n    str r0, [r7]\n    movw r5, #0x35d0\n    movt r5, #0xc183\n    ldr r6, [r5, #0x28]\n    addw r0, r4, #480\n    str r0, [r6, #4]\n    addw r0, r4, #224\n    str r0, [r6, #0xc]\n    addw r0, r4, #448\n    str r0, [r6, #0x10]\n    movs r0, #8\n    orr.w r0, r0, r0, lsl #16\n    str r0, [r6, #0x14]\n    bl build_sub\n    pop.w {r5, r6, r7, pc}\n\nget_state:\n    movw r0, #0x35a4\n    movt r0, #0xc183\n    ldr r0, [r0, #0x28]\n    cmp r0, #0\n    beq.w gs_none\n    subw r0, r0, #2496\n    ldr r1, [r0]\n    movw r2, #0x4853\n    movt r2, #0x5a36\n    cmp r1, r2\n    bne.w gs_none\n    bx lr\ngs_none:\n    movs r0, #0\n    bx lr\n\nenter_handler:\n    push.w {r4, lr}\n    bl get_state\n    cmp r0, #0\n    beq.w eh_done\n    mov r4, r0\n    ldr r0, [r4, #16]\n    adds r0, #1\n    str r0, [r4, #16]\n    bl view_reset\n    bl write_all_slots\neh_done:\n    movs r0, #0\n    pop.w {r4, pc}\n\nown_cb0:\n    push.w {r4, r5, r6, lr}\n    mov r6, r0\n    bl get_state\n    cmp r0, #0\n    beq.w ocb_done\n    mov r4, r0\n    str r6, [r4, #44]\n    bl view_sync\n    bl write_all_slots\n    bl title_fix\n    movs r5, #0\nocb_binder_loop:\n    bl view_count\n    cmp r5, r0\n    bhs.w ocb_done\n    mov r0, r5\n    bl binder_row\n    adds r5, #1\n    b.w ocb_binder_loop\nocb_done:\n    movs r0, #1\n    pop.w {r4, r5, r6, pc}\n\ntitle_fix:\n    b.w title_fix_tail\nrow_dispatch:\n    push.w {r4, r5, r6, lr}\n    mov r5, r0\n    bl get_state\n    cmp r0, #0\n    beq.w rd_done\n    mov r4, r0\n    bl view_count\n    cmp r5, r0\n    bhs.w rd_done\n    ldr r0, [r4, #24]\n    cmp r0, #0\n    bne.w rd_sub_desc\n    add.w r6, r4, #64\n    b.w rd_desc_done\nrd_sub_desc:\n    movw r6, #4352\n    add r6, r4, r6\nrd_desc_done:\n    add r6, r6, r5, lsl #5\n    ldr r0, [r4, #24]\n    cmp r0, #0\n    bne.w rd_action\n    ldrh r0, [r6, #6]\n    tst.w r0, #1\n    beq.w rd_action\n    ldr r0, [r4, #32]\n    cmp r0, #0\n    beq.w rd_action\n    bl enter_sub\n    b.w rd_done\nrd_action:\n    ldr r3, [r6, #16]\n    cmp r3, #0\n    beq.w rd_refresh\n    ldr r0, [r6, #24]\n    blx r3\nrd_refresh:\n    bl write_all_slots\n    mov r0, r5\n    bl binder_row\n    movs r0, #0\n    movw r3, #0x7fd3\n    movt r3, #0x1040\n    blx r3\nrd_done:\n    movs r0, #0\n    pop.w {r4, r5, r6, pc}\n\nwrite_all_slots:\n    push.w {r5, r6, r7, r8, lr}\n    ldr r0, [r4, #24]\n    cmp r0, #0\n    bne.w was_sub\n    adr.w r0, title_str\n    movw r7, #64\n    ldr r8, [r4, #4]\n    b.w was_title\nwas_sub:\n    ldr r1, [r4, #36]\n    add.w r0, r4, #64\n    add r0, r0, r1, lsl #5\n    ldr r0, [r0, #8]\n    movw r7, #4352\n    ldr r8, [r4, #32]\nwas_title:\n    movw r1, #298\n    bl write_utf16_slot\n    movs r5, #0\nwas_loop:\n    cmp r5, r8\n    bhs.w was_summary\n    add r6, r4, r7\n    add r6, r6, r5, lsl #5\n    ldr r0, [r6, #8]\n    adr.w r1, slot_table\n    add r1, r1, r5, lsl #1\n    ldrh r1, [r1]\n    bl write_utf16_slot\n    ldr r3, [r6, #12]\n    cmp r3, #0\n    beq.w was_blank\n    ldr r0, [r6, #24]\n    blx r3\n    cmp r0, #0\n    bne.w was_value\nwas_blank:\n    adr.w r0, blank_str\nwas_value:\n    adr.w r1, slot_table\n    add.w r1, r1, #10\n    add r1, r1, r5, lsl #1\n    ldrh r1, [r1]\n    bl write_ascii_slot\n    adds r5, #1\n    b.w was_loop\nwas_summary:\n    bl write_summary\n    pop.w {r5, r6, r7, r8, pc}\n\nwrite_summary:\n    b.w write_summary_tail\nwrite_utf16_slot:\n    push.w {r4, r5, lr}\n    mov r4, r0\n    mov r5, r1\n    movw r0, #0xa164\n    movt r0, #0xc201\n    mov r2, r5\n    lsls r2, r2, #2\n    add.w r2, r2, r5, lsl #3\n    add.w r0, r0, r2\n    ldr r0, [r0, #4]\n    cmp r0, #0\n    beq.w wu_done\n    mov r0, r4\n    mov r1, r5\n    movs r2, #111\n    movw r3, #0xe86d\n    movt r3, #0x103f\n    blx r3\n    movw r0, #0xb664\n    movt r0, #0xc201\n    movs r1, #2\n    strb r1, [r0]\nwu_done:\n    pop.w {r4, r5, pc}\n\nwrite_ascii_slot:\n    push.w {r4, r5, lr}\n    mov r4, r0\n    mov r5, r1\n    movw r0, #0xa164\n    movt r0, #0xc201\n    mov r2, r5\n    lsls r2, r2, #2\n    add.w r2, r2, r5, lsl #3\n    add.w r0, r0, r2\n    ldr r0, [r0, #4]\n    cmp r0, #0\n    beq.w wa_done\n    mov r0, r4\n    mov r1, r5\n    movs r2, #2\n    movw r3, #0xe811\n    movt r3, #0x103f\n    blx r3\nwa_done:\n    pop.w {r4, r5, pc}\n\nbinder_row:\n    push.w {r5, r6, lr}\n    mov r5, r0\n    ldr r0, [r4, #44]\n    cmp r0, #0\n    beq.w br_done\n    ldr r0, [r0, #0x24]\n    cmp r0, #0\n    beq.w br_done\n    mov r1, r5\n    movs r2, #0\n    movw r3, #0xfbdd\n    movt r3, #0x103f\n    blx r3\n    cmp r0, #0\n    beq.w br_label\n    adr.w r1, slot_table\n    add.w r1, r1, #10\n    add r1, r1, r5, lsl #1\n    ldrh r1, [r1]\n    movw r3, #0xdff9\n    movt r3, #0x103f\n    blx r3\nbr_label:\n    ldr r0, [r4, #44]\n    ldr r1, [r0, #0xc]\n    cmp r1, #0\n    beq.w br_done\n    movw r0, #9218\n    add r0, r0, r5\n    movw r3, #0xdb73\n    movt r3, #0x103f\n    blx r3\n    cmp r0, #0\n    beq.w br_done\n    mov r6, r0\n    adr.w r1, slot_table\n    add r1, r1, r5, lsl #1\n    ldrh r1, [r1]\n    movw r3, #0xdff9\n    movt r3, #0x103f\n    blx r3\n    mov r0, r6\n    movw r3, #0xd3b3\n    movt r3, #0x104e\n    blx r3\n    movs r0, #1\n    str r0, [r6, #0x44]\n    ldr r0, [r6, #0x48]\n    cmp r0, #0\n    beq.w br_done\n    movs r1, #1\n    str r1, [r0, #0x44]\nbr_done:\n    pop.w {r5, r6, pc}\n\nmemcpy_h:\n    cmp r2, #0\n    beq.w mcp_done\nmcp_loop:\n    ldrb r3, [r1], #1\n    strb r3, [r0], #1\n    subs r2, #1\n    bne.w mcp_loop\nmcp_done:\n    bx lr\n\nmemset_zero:\n    cmp r1, #0\n    beq.w msz_done\n    movs r2, #0\nmsz_loop:\n    strb r2, [r0], #1\n    subs r1, #1\n    bne.w msz_loop\nmsz_done:\n    bx lr\n\nview_count:\n    ldr r0, [r4, #24]\n    cmp r0, #0\n    bne.w vc_sub\n    ldr r0, [r4, #4]\n    bx lr\nvc_sub:\n    ldr r0, [r4, #32]\n    bx lr\nset_counts:\n    addw r1, r4, #2496\n    mov r2, r0\n    lsl r2, r2, #16\n    orr r2, r2, r0\n    str r2, [r1, #20]\n    addw r1, r4, #4088\n    str r0, [r1]\n    bx lr\n\n    .balign 4\nslot_table:\n    .hword 291, 292, 293, 289, 287, 294, 295, 296, 288, 286\ntitle_str:\n    .byte 90, 0, 54, 0, 43, 0, 43, 0, 0, 0\nempty_str:\n    .byte 0\nblank_str:\n    .byte 32, 0\n    .balign 4\n'


TAIL_LABELS = ("menu_register_sub", "view_reset",
               "view_sync", "enter_sub", "fix_events",
               "write_summary_tail", "title_fix_tail", "build_sub")


def _tail_asm_baked():
    return '\nmenu_register_sub:\n    movs r9, #1\n    b.w mr_common\n    .hword 0\npage_getter_hook:\n    cmp r0, #2\n    bne.w pg_orig\n    movw r2, #955\n    cmp r1, r2\n    bne.w pg_orig\n    movw r2, #0x35a4\n    movt r2, #0xc183\n    ldr r2, [r2, #0x28]\n    cmp r2, #0\n    beq.w pg_orig\n    subw r2, r2, #2496\n    ldr r0, [r2, #32]\n    cmp r0, #0\n    beq.w pg_orig\n    movw r0, #4544\n    add r0, r2, r0\n    bx lr\npg_orig:\n    cmp r0, #7\n    bhs.w pg_ret\n    mov r2, r0\n    movs r0, #0\n    movw r3, #0xf94d\n    movt r3, #0x103f\n    bx r3\npg_ret:\n    movs r0, #0\n    bx lr\nbuild_sub:\n    push.w {r5, r6, lr}\n    ldr r0, [r4, #32]\n    cmp r0, #0\n    beq.w bs2_done\n    addw r5, r4, #2496\n    movw r6, #4592\n    add r6, r4, r6\n    ldm r5!, {r0, r1, r2, r3}\n    stm r6!, {r0, r1, r2, r3}\n    ldm r5!, {r0, r1}\n    stm r6!, {r0, r1}\n    ldr r0, [r4, #32]\n    orr.w r0, r0, r0, lsl #16\n    str r0, [r6, #-4]\n    movw r6, #4544\n    add r6, r4, r6\n    movs r0, #0\n    movs r1, #0\n    stm r6!, {r0, r1}\n    stm r6!, {r0, r1}\n    stm r6!, {r0, r1}\n    stm r6!, {r0, r1}\n    stm r6!, {r0, r1}\n    stm r6!, {r0}\n    subw r6, r6, #44\n    movw r0, #2\n    movt r0, #955\n    str r0, [r6]\n    movw r0, #0x35d0\n    movt r0, #0xc183\n    str r0, [r6, #4]\n    addw r0, r4, #4064\n    str r0, [r6, #0x10]\n    movw r0, #4592\n    add r0, r4, r0\n    str r0, [r6, #0x28]\nbs2_done:\n    pop.w {r5, r6, pc}\nview_reset:\n    push.w {lr}\n    ldr r0, [r4, #24]\n    cmp r0, #0\n    beq.w vr_done\n    movs r0, #0\n    str r0, [r4, #24]\n    ldr r0, [r4, #4]\n    bl set_counts\n    bl fix_events\nvr_done:\n    pop.w {pc}\nview_sync:\n    push.w {lr}\n    movw r0, #0xac44\n    movt r0, #0xc1f9\n    ldrb r0, [r0]\n    cmp r0, #1\n    beq.w vs_reset\n    bl fix_events\n    pop.w {pc}\nvs_reset:\n    bl view_reset\n    pop.w {pc}\nenter_sub:\n    push.w {lr}\n    movs r0, #1\n    str r0, [r4, #24]\n    str r5, [r4, #36]\n    ldr r0, [r4, #32]\n    bl set_counts\n    bl fix_events\n    bl write_all_slots\n    movs r0, #2\n    movw r1, #955\n    movw r3, #0x78cd\n    movt r3, #0x1040\n    blx r3\n    pop.w {pc}\nback_stub:\n    push.w {r4, lr}\n    bl get_state\n    cmp r0, #0\n    beq.w bs_done\n    mov r4, r0\n    movs r0, #0\n    str r0, [r4, #24]\n    ldr r0, [r4, #4]\n    bl set_counts\n    bl fix_events\n    bl write_all_slots\nbs_done:\n    movs r0, #0\n    pop.w {r4, pc}\nfix_events:\n    push.w {r5, r6, r7, r8, lr}\n    movs r5, #0\nfe_row:\n    ldr r0, [r4, #40]\n    cmp r5, r0\n    bhs.w fe_done\n    addw r6, r4, #2784\n    add r6, r6, r5, lsl #8\n    movs r7, #0\nfe_ev:\n    cmp r7, #16\n    bhs.w fe_next_row\n    add r8, r6, r7, lsl #4\n    ldr r0, [r8]\n    bl is_enter\n    cmp r0, #0\n    bne.w fe_enter\n    ldr r0, [r8]\n    movw r1, #0x23a\n    cmp r0, r1\n    beq.w fe_back\n    movw r1, #0x255\n    cmp r0, r1\n    beq.w fe_back\n    movw r1, #0x2b0\n    cmp r0, r1\n    beq.w fe_back\n    b.w fe_next_ev\nfe_enter:\n    movw r1, #2121\n    movt r1, #4307\n    add r1, r1, r5, lsl #3\n    str r1, [r8, #4]\n    movw r1, #933\n    str r1, [r8, #12]\n    b.w fe_next_ev\nfe_back:\n    ldr r0, [r4, #24]\n    cmp r0, #0\n    bne.w fe_back_sub\n    movw r1, #934\n    str r1, [r8, #12]\n    ldr r0, [r8]\n    movw r1, #0x2b0\n    cmp r0, r1\n    beq.w fe_back_zero\n    movw r1, #0x7c13\n    movt r1, #0x1040\n    str r1, [r8, #4]\n    b.w fe_next_ev\nfe_back_zero:\n    movs r1, #0\n    str r1, [r8, #4]\n    b.w fe_next_ev\nfe_back_sub:\n    movw r1, #934\n    str r1, [r8, #12]\n    adr.w r1, back_stub\n    adds r1, #1\n    str r1, [r8, #4]\nfe_next_ev:\n    adds r7, #1\n    b.w fe_ev\nfe_next_row:\n    adds r5, #1\n    b.w fe_row\nfe_done:\n    pop.w {r5, r6, r7, r8, pc}\nwrite_summary_tail:\n    push.w {r5, r6, r7, r8, lr}\n    movs r7, #0\n    movs r8, #0\n    movs r5, #0\nws_loop:\n    ldr r0, [r4, #4]\n    cmp r5, r0\n    bhs.w ws_write\n    add.w r6, r4, #64\n    add r6, r6, r5, lsl #5\n    ldr r3, [r6, #20]\n    cmp r3, #0\n    beq.w ws_next\n    ldr r0, [r6, #24]\n    blx r3\n    cmp r0, #0\n    beq.w ws_next\n    cmp r7, #0\n    beq.w ws_take\n    ldr r1, [r6, #28]\n    cmp r1, r8\n    bls.w ws_next\nws_take:\n    mov r7, r0\n    ldr r8, [r6, #28]\nws_next:\n    adds r5, #1\n    b.w ws_loop\nws_write:\n    mov r0, r7\n    cmp r0, #0\n    bne.w ws_have\n    adr.w r0, empty_str_tail\nws_have:\n    movw r1, #299\n    bl write_ascii_slot\n    pop.w {r5, r6, r7, r8, pc}\n\n\ntitle_fix_tail:\n    push.w {r5, lr}\n    movw r0, #0xaf60\n    movt r0, #0xc201\n    ldr r0, [r0]\n    cmp r0, #0\n    beq.w tf_done\n    cmp r6, #0\n    beq.w tf_done\n    ldr r1, [r6, #0xc]\n    cmp r1, #0\n    beq.w tf_done\n    movw r0, #9217\n    movw r3, #0xdb73\n    movt r3, #0x103f\n    blx r3\n    cmp r0, #0\n    beq.w tf_done\n    mov r5, r0\n    ldr r0, [r5, #8]\n    movw r1, #298\n    cmp r0, r1\n    bne.w tf_write\n    ldr r0, [r5, #0xc]\n    cmp r0, #3\n    beq.w tf_done\ntf_write:\n    movw r0, #298\n    str r0, [r5, #8]\n    movs r0, #3\n    str r0, [r5, #0xc]\n    mov r0, r5\n    movw r3, #0xd3b3\n    movt r3, #0x104e\n    blx r3\n    movs r0, #1\n    str r0, [r5, #0x44]\n    ldr r0, [r5, #0x48]\n    cmp r0, #0\n    beq.w tf_done\n    movs r1, #1\n    str r1, [r0, #0x44]\ntf_done:\n    pop.w {r5, pc}\n\n\nempty_str_tail:\n    .byte 0\n    .balign 4\n'

def assemble_host(ks):
    """Return (main_code, tail_code); LABEL_ADDRS filled for fragments.

    Main and tail are assembled separately (keystone mis-encodes
    absolute branches after a large .space pad), with stubs for the
    other chunk's labels; cross-chunk bl/b.w/adr references to those
    stubs are then re-encoded to the real label addresses.
    """
    import re
    assert HOST_STATE_SIZE >= CHOICE_SYNTH_OFF + 5 * DESC_SIZE
    # slow-tier tail: state words at +6164, 122x16B list at +6184
    assert HOST_STATE_SIZE >= 8200 + 72
    main_asm, tail_asm_ = host_asm(), tail_asm()
    assert f"movw r0, #{HOST_STATE_SIZE}" in main_asm, "malloc size"
    assert f"movw r1, #{HOST_STATE_SIZE}" in main_asm, "memset size"
    LABEL_ADDRS.clear()
    LABEL_ADDRS.update(_label_addrs(ks, main_asm, tail_asm_))
    main_labels = re.findall(r"(?m)^(\w+):", main_asm)
    tail_labels = re.findall(r"(?m)^(\w+):", tail_asm_)

    def build(asm, base, ext_labels):
        stubs = "".join(f"{n}:\n    bx lr\n" for n in ext_labels)
        code, _ = ks.asm(asm + stubs, addr=base)
        code = bytearray(bytes(code)[:len(bytes(code))
                                      - 2 * len(ext_labels)])
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        stub_base = base + len(code)
        # Keystone mis-encodes absolute bl/b.w by +4 once the chunk
        # grows past ~2.5KB (2026-12-14 multi-subpage growth hit
        # it: fragment stubs landed 4B into the fragment, skipping
        # its push).  Re-encode every external absolute branch to
        # the target written in the asm source, in order.
        intended = [(m.group(1), int(m.group(2), 16))
                    for m in re.finditer(
                        r"(?m)^\s+(bl|b\.w)\s+#0x([0-9a-fA-F]+)", asm)]
        for insn in md.disasm(bytes(code), base):
            tgt = None
            if insn.mnemonic in ("bl", "b.w"):
                tgt = int(insn.op_str.split("#")[-1], 16)
                if not (base <= tgt < stub_base) and not (
                        stub_base <= tgt
                        < stub_base + 2 * len(ext_labels)):
                    mn, want = intended.pop(0)
                    assert mn == insn.mnemonic, (insn.address, mn)
                    enc, _ = ks.asm(f"{mn} #{want:#x}",
                                    addr=insn.address)
                    code[insn.address - base:
                         insn.address - base + 4] = bytes(enc)
                elif stub_base <= tgt < stub_base + 2 * len(ext_labels):
                    lab = ext_labels[(tgt - stub_base) // 2]
                    enc, _ = ks.asm(
                        f"{insn.mnemonic} #{LABEL_ADDRS[lab]:#x}",
                        addr=insn.address)
                    code[insn.address - base:
                         insn.address - base + 4] = bytes(enc)
            elif insn.mnemonic in ("subw", "addw") \
                    and ", pc, #" in insn.op_str:
                imm = int(insn.op_str.split("#")[-1], 16)
                pc = (insn.address + 4) & ~3
                tgt = pc - imm if insn.mnemonic == "subw" \
                    else pc + imm
                if stub_base <= tgt < stub_base + 2 * len(ext_labels):
                    lab = ext_labels[(tgt - stub_base) // 2]
                    reg = insn.op_str.split(",")[0]
                    enc, _ = ks.asm(
                        f"adr.w {reg}, #{LABEL_ADDRS[lab]:#x}",
                        addr=insn.address)
                    assert len(bytes(enc)) == 4
                    code[insn.address - base:
                         insn.address - base + 4] = bytes(enc)
        assert not intended, intended
        return bytes(code)

    main = build(main_asm, HOST_BASE, tail_labels)
    assert len(main) <= SUB_BASE - HOST_BASE, len(main)
    tail = build(tail_asm_, SUB_BASE, main_labels)
    assert len(tail) <= HOST_END - SUB_BASE, len(tail)
    return main, tail

def check_host_branches(main, tail):
    """Conditional branches .w; direct b/bl targets in either chunk."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    ranges = [(HOST_BASE, HOST_BASE + len(main)),
              (SUB_BASE, SUB_BASE + len(tail))]
    for code, base in ((main, HOST_BASE), (tail, SUB_BASE)):
        for insn in md.disasm(code, base):
            mn = insn.mnemonic
            if mn.startswith("b") and mn not in ("bl", "blx", "bx",
                                                 "bic"):
                if mn not in ("b", "b.w") and insn.size != 4:
                    raise AssertionError(
                        f"menu host short conditional branch "
                        f"{insn.address:#x} {mn}")
                tgt = int(insn.op_str.split("#")[-1], 16)
                assert any(a <= tgt < b for a, b in ranges) or \
                    tgt in (0x103FF94C, 0x1002E000), \
                    f"menu host branch {insn.address:#x}->{tgt:#x}"
            if mn == "bl":
                tgt = int(insn.op_str.split("#")[-1], 16)
                assert any(a <= tgt < b for a, b in ranges), \
                    f"menu host bl {insn.address:#x}->{tgt:#x}"


# --- Choice selection page (view 2) -------------------------------------
# Reusable list page: a package row action calls menu_choice_open(desc)
# with a persistent 32B descriptor {size|ver<<16, title_utf16, count_fn,
# label_fn, current_fn, set_fn, preview_fn, ctx}; count/label/current/
# set/preview take (ctx[, idx]). The host shows a 5-row window over up
# to 32 options on the subpage object, up/down (and dial) move with
# wrap + window scroll, preview_fn runs on every move, OK confirms via
# set_fn and returns, left returns after preview_fn(original) so a
# temporary preview is rolled back. Switch rows stay in-place toggles.
# Code lives in the menu main chunk plus stock-zero A-cave fragments;
# several stock host helpers were relocated into fragments to make room
# (binder/utf16/ascii/summary/get_state/enter/memcpy/memset/view_count).
CHOICE_OFF = 4672          # desc,n,idx,window,retview,orig,cnt,ret_row
CHOICE_SYNTH_OFF = 4704    # 5 synthesized 32B row descriptors
CHOICE_MAX = 32
F_BINDER = 0x1002EF2A      # 214B: binder_row + set_sel + counts
F_UTF = 0x1002D96C         # 132B: write_utf16_slot + write_ascii_slot
F_SUMMARY = 0x1002DD1C     # 108B: write_summary_tail
F_OPEN2 = 0x1002F790       # 96B: choice_open tail (co_cnt..)
F_MISC = 0x1002DFA4        # 92B: synth/callback-branch/memcpy/memset/view
# NOTE: 0x1002dfbc is the loader callback entry (registered as
# 0x1002dfbd); stock-zero sled there fell through to the loader body
# at 0x1002e000.  The fragment therefore puts choice_synth (24B)
# first and an explicit b.w 0x1002e000 at 0x1002dfbc, then
# memcpy/memset/view_count after it.  Do not reorder.
F_FLIP = 0x1002DDD6        # 62B: choice exit flip
F_EXIT = 0x1002FF70        # 56B: choice_confirm + choice_back
F_GETSTATE = 0x1002DE76    # 42B: get_state
F_ENTER = 0x1002DF58       # 40B: enter_handler
F_SETSEL = 0x1002FFE4      # 28B: choice_set_sel
FRAG_RANGES = [(F_BINDER, 214), (F_UTF, 132), (F_SUMMARY, 108),
               (F_OPEN2, 96), (F_MISC, 92), (F_FLIP, 62),
               (F_EXIT, 56), (F_GETSTATE, 42), (F_ENTER, 40),
               (SUB_GROUP_LOAD, 72),  # slow ext-filter wrapper at +72
               (0x10D321F0, 80), (0x10D3230C, 84),
               (0x10D32498, 104), (0x10D49798, 98)]
CHOICE_COUNTS = F_BINDER + 120
# Language (2026-12-15, policy revised same day): desc flags
# bit1 = label is a {zh-CN, en} UTF-16 pointer table; choice
# title is always such a table.  Only Simplified Chinese is
# ours: write_all_slots refreshes the cached index at
# state+60 via getter 0x10409234(0x1100) (26=CN -> 0, every
# other value incl. 27 Traditional and 29 Japanese -> 1 EN)
# and sets the style-111 font byte at the end (CN=2
# Simplified, EN=19 stock Latin (font 0 was the TC
# CJK wide Latin -- english-menu-audit-20261215.md);
# write_utf16_slot leaves 2 during writes).
# lang_refresh lives in the summary fragment margin;
# lang_select_desc/table are in the main chunk (binder
# fragment margin is the grid dispatch entry, not free).
LANG_REFRESH = F_SUMMARY + 76
ST_LANG = 60
CHOICE_SET_SEL = F_BINDER + 142
# Nested subpage + style-111 restore (2026-12-18, docstring).
# Gaps, all stock-zero in proven-executable caves, neighbours
# asserted by their owners: retired diag dispatch (grid crop
# stub ends 0x10d321f0, slow dial at 0x10d32240), slow-dial
# tail (CODE_END 0x10d3230c, grid frame stub 0x10d32360),
# slow cap margin (cap code ends 0x10d32498 = CAP_END now,
# grid suppress tail 0x10d32500), C apex tail + retired
# qreject/retain diag (apex ends 0x10d49798, sound host
# 0x10d497fa; diag_host no longer zero-fills them).
F_STYLE = 0x10D321F0       # 80B: style/title/clear leaves
F_NEST_SHOW = 0x10D3230C   # 84B: in-place flip tail
F_SUB_OPEN = 0x10D32498    # 104B: menu_sub_open API
F_NEST_BACK = 0x10D49798   # 98B: nested back + HUD style
NEST_TITLE_OFF = 8136      # {zh,en} title table, 0 = not nested
NEST_ROW_OFF = 8140        # parent row to reselect on back
STYLE111 = 0xC201B664      # global runtime style record
# Leaf offsets inside F_STYLE / F_NEST_BACK, pinned by
# assemble_fragments size asserts on each leaf.
STYLE_WRITE = F_STYLE
PG_STYLE = F_STYLE + 30
NEST_TITLE = F_STYLE + 44
NEST_CLEAR = F_STYLE + 62
HUD_STYLE = F_NEST_BACK + 38
GROUP_LOAD = SUB_GROUP_LOAD + 18   # r6 = group entry
MENU_SUB_OPEN = F_SUB_OPEN
CHOICE_SYNTH = F_MISC
F_MEMCPY = F_MISC + 28     # after synth (24B) + callback branch (4B)
F_MEMSET = F_MISC + 46     # memcpy 18B (short branches)
F_VIEW_COUNT = F_MISC + 62  # memset 16B (short branches)
CHOICE_CONFIRM = F_EXIT
CHOICE_BACK = F_EXIT + 28
LABEL_ADDRS = {}

_CHOICE_MAIN_ASM = f"""
menu_choice_open:
    push {{r4, r5, r6, r7, lr}}
    mov r5, r0
    cbz r5, co_bad_t
    ldr r0, [r5]
    uxth r1, r0
    cmp r1, #32
    blo co_bad_t
    lsr r0, r0, #16
    cmp r0, #1
    bne co_bad_t
    movs r1, #4
co_chk:
    ldr r0, [r5, r1]
    cbz r0, co_bad_t
    adds r1, #4
    cmp r1, #24
    blo co_chk
    bl #{F_GETSTATE:#x}
    cbz r0, co_state_t
    mov r4, r0
    ldr r0, [r4, #8]
    cmp r0, #1
    bne co_state_t
    ldr r0, [r4, #24]
    cmp r0, #2
    bhs co_state_t
    ldr r0, [r5, #28]
    ldr r3, [r5, #8]
    blx r3
    mov r6, r0
    cmp r6, #1
    blo co_empty_t
    cmp r6, #32
    bhi co_empty_t
    ldr r0, [r5, #28]
    ldr r3, [r5, #16]
    blx r3
    mov r7, r0
    cmp r7, r6
    blo co_idx2
    subs r7, r6, #1
co_idx2:
    movw r1, #4672
    add r1, r4, r1
    str r5, [r1]
    str r6, [r1, #4]
    str r7, [r1, #8]
    str r7, [r1, #20]
    ldr r0, [r4, #24]
    str r0, [r1, #16]
    mov r0, r6
    cmp r0, #5
    blo co_open2
    movs r0, #5
co_open2:
    b.w #{F_OPEN2:#x}
co_bad_t:
    b.w #{F_OPEN2 + 64:#x}
co_state_t:
    b.w #{F_OPEN2 + 68:#x}
co_empty_t:
    b.w #{F_OPEN2 + 72:#x}
choice_move_up:
    movs r12, #0
    b.w choice_move
choice_move_down:
    movs r12, #1
choice_move:
    push {{r4, r5, r6, r7, lr}}
    adds r7, r12, r12
    subs r7, #1
    cmp r7, #0
    blt cm_up
    movw r12, #0x7c07
    b cm_stock
cm_up:
    movw r12, #0x7bfb
cm_stock:
    movt r12, #0x1040
    blx r12
    bl #{F_GETSTATE:#x}
    cbz r0, cm_done
    mov r4, r0
    ldr r0, [r4, #24]
    cmp r0, #2
    bne cm_done
    movw r6, #4672
    add r6, r4, r6
    ldr r5, [r6, #8]
    adds r5, r5, r7
    ldr r0, [r6, #4]
    cmp r5, #0
    bge cm_w1
    subs r5, r0, #1
    b cm_w2
cm_w1:
    cmp r5, r0
    blo cm_w2
    movs r5, #0
cm_w2:
    str r5, [r6, #8]
    ldr r1, [r6, #12]
    ldr r2, [r6, #24]
    mov r3, r1
    cmp r5, r1
    bge cm_s1
    mov r3, r5
    b cm_s2
cm_s1:
    add r0, r1, r2
    cmp r5, r0
    blo cm_s2
    subs r3, r5, r2
    adds r3, #1
cm_s2:
    cmp r3, r1
    beq cm_preview
    str r3, [r6, #12]
    bl #{CHOICE_SYNTH:#x}
    bl write_all_slots
cm_preview:
    bl #{CHOICE_SET_SEL:#x}
    movw r0, #943
    movw r3, #0x5275
    movt r3, #0x1040
    blx r3
    ldr r1, [r6]
    ldr r3, [r1, #24]
    cbz r3, cm_done
    ldr r0, [r1, #28]
    ldr r1, [r6, #8]
    blx r3
cm_done:
    movs r0, #0
    pop {{r4, r5, r6, r7, pc}}
choice_synth_loop:
    movs r5, #0
cs_loop:
    ldr r0, [r6, #24]
    cmp r5, r0
    bhs cs_done
    ldr r7, [r6]
    ldr r0, [r7, #28]
    ldr r1, [r6, #12]
    adds r1, r1, r5
    ldr r3, [r7, #12]
    blx r3
    addw r1, r6, #32
    add r1, r1, r5, lsl #5
    str r0, [r1, #8]
    adds r5, #1
    b cs_loop
cs_done:
    pop {{r5, r6, r7, pc}}
"""

def _body(asm, a, b):
    i = asm.index("\n" + a + ":") + 1
    j = asm.index("\n" + b + ":") + 1
    return asm[i:j]

def _rep(asm, old, new):
    assert asm.count(old) == 1, old[:60]
    return asm.replace(old, new)

def host_asm():
    asm = _host_asm_baked()
    asm = _rep(asm, "    movs r5, #0\nmfb_row_loop:\n",
               "    adr.w r0, choice_move_up\n    adds r0, #1\n"
               "    str r0, [r4, #48]\n"
               "    movs r5, #0\nmfb_row_loop:\n")
    asm = _rep(asm, "movw r0, #4672", f"movw r0, #{HOST_STATE_SIZE}")
    asm = _rep(asm, "movw r1, #4672", f"movw r1, #{HOST_STATE_SIZE}")
    # 8 sub rows (2026-12-18): current-group copy moved to
    # SUB_DESC_OFF (4288); the other baked 4352s are the sub
    # registration params and write_all_slots, replaced below.
    asm = _rep(asm, "rd_sub_desc:\n    movw r6, #4352\n",
               f"rd_sub_desc:\n    movw r6, #{SUB_DESC_OFF}\n")
    # Multi-subpage: sub registration targets the desc flags group
    # array/count; ST_SUB_N counts total sub rows (entry dispatch
    # nonzero check) until sub_group_load sets the group count.
    # r12 sub-row limit is set BEFORE the group cmp: movs clobbers
    # Z, and between cmp/bhi it rejected exactly the top group
    # (cmp leaves C=1, movs #5 then cleared Z, bhi taken) -- PIXEL
    # v21's group-3 sub rows never registered (2026-12-16 fix).
    # Keep the limit load above the cmp at any group count.
    asm = _rep(asm, "mr_sub_params:\n    movw r10, #4352\n"
               "    movs r11, #32\n",
               "mr_sub_params:\n"
               "    ldrh r10, [r5, #6]\n"
               "    lsr r10, r10, #8\n"
               f"    movs r12, #{MAX_SUB_ROWS}\n"
               f"    cmp r10, #{MAX_SUB_GROUPS - 1}\n"
               "    bhi.w mr_bad_desc\n"
               f"    movw r11, #{GROUP_CNT_OFF}\n"
               "    add r11, r11, r10, lsl #2\n"
               "    lsl r10, r10, #8\n"
               f"    movw r0, #{GROUP_DESC_OFF}\n"
               "    add r10, r0\n")
    asm = _rep(asm, "    adds r6, #1\n    add r0, r4, r11\n"
               "    str r6, [r0]\n    movs r0, #0\n",
               "    adds r6, #1\n    add r0, r4, r11\n"
               "    str r6, [r0]\n"
               "    cmp r9, #0\n"
               "    beq.w mr_done\n"
               "    ldr r0, [r4, #32]\n"
               "    adds r0, #1\n"
               "    str r0, [r4, #32]\n"
               "mr_done:\n    movs r0, #0\n")
    # built rows always 10 (MAX_ROWS) so every main row and the
    # choice window have controls/dispatch/events; geo arrays
    # hold only the 8 screen rows (row loop skips geo past 7)
    asm = _rep(asm, "mfb_done:\n    bl fix_events\n",
               "mfb_done:\n    adr.w r0, slot_table\n"
               "    str r0, [r4, #56]\n"
               "    ldr r0, [r4, #4]\n"
               "    bl set_counts\n    bl fix_events\n")
    asm = _rep(asm, "mfb_own_meta:\n    ldr r1, [r4, #4]\n"
               "    ldr r2, [r4, #32]\n    cmp r1, r2\n"
               "    bhs.w mfb_built_ok\n    mov r1, r2\n",
               "mfb_own_meta:\n    movs r1, #10\n")
    asm = _rep(asm, "    bl view_sync\n    bl write_all_slots\n"
               "    bl title_fix\n",
               "    bl view_sync\n"
               "    ldr r0, [r4, #24]\n"
               "    cmp r0, #2\n    bne ocb_no_sel\n"
               f"    bl #{CHOICE_SET_SEL:#x}\n"
               "ocb_no_sel:\n    bl write_all_slots\n"
               "    bl title_fix\n")

    asm = _rep(asm, "    cmp r5, r0\n    bhs.w rd_done\n"
               "    ldr r0, [r4, #24]\n    cmp r0, #0\n"
               "    bne.w rd_sub_desc\n",
               "    cmp r5, r0\n    bhs.w rd_done\n"
               "    ldr r0, [r4, #24]\n    cmp r0, #2\n"
               "    bne rd_not_choice\n"
               f"    bl #{CHOICE_CONFIRM:#x}\n"
               "    movw r0, #943\n    movw r3, #0x5275\n"
               "    movt r3, #0x1040\n    blx r3\n"
               "    movw r0, #4672\n    add r0, r4, r0\n"
               "    movs r1, #0\n    str r1, [r0, #28]\n"
               "    b rd_done\nrd_not_choice:\n"
               "    str r5, [r4, #52]\n"
               "    cmp r0, #0\n    bne rd_sub_desc\n")
    asm = _rep(asm, "write_all_slots:\n"
               "    push.w {r5, r6, r7, r8, lr}\n"
               "    ldr r0, [r4, #24]\n    cmp r0, #0\n"
               "    bne.w was_sub\n",
               "write_all_slots:\n"
               "    push.w {r5, r6, r7, r8, lr}\n"
               f"    bl #{LANG_REFRESH:#x}\n"
               "    ldr r0, [r4, #24]\n    cmp r0, #2\n"
               "    beq.w was_choice\n    cmp r0, #0\n"
               "    bne.w was_sub\n")
    asm = _rep(asm, "    add r0, r0, r1, lsl #5\n"
               "    ldr r0, [r0, #8]\n    movw r7, #4352\n",
               "    add r0, r0, r1, lsl #5\n"
               # nested subpage titles from its own {zh,en}
               # table, else the main entry label (F_STYLE
               # leaf; zero main-chunk growth)
               f"    bl #{NEST_TITLE:#x}\n"
               f"    movw r7, #{SUB_DESC_OFF}\n")
    asm = _rep(asm, "    ldr r8, [r4, #32]\nwas_title:\n",
               "    ldr r8, [r4, #32]\n    b.w was_title\n"
               "was_choice:\n    movw r1, #4672\n"
               "    add r1, r4, r1\n    ldr r0, [r1]\n"
               "    ldr r0, [r0, #4]\n"
               "    bl lang_select_table\n"
               "    movw r7, #4704\n"
               "    ldr r8, [r1, #24]\n    b.w was_title\nwas_title:\n")
    asm = _rep(asm, "    add r6, r6, r5, lsl #5\n"
               "    ldr r0, [r6, #8]\n"
               "    adr.w r1, slot_table\n",
               "    add r6, r6, r5, lsl #5\n"
               "    mov r0, r6\n"
               "    bl lang_select_desc\n"
               "    adr.w r1, slot_table\n")
    asm = _rep(asm, "was_summary:\n    bl write_summary\n"
               "    pop.w {r5, r6, r7, r8, pc}\n",
               "was_summary:\n    bl write_summary\n"
               "    ldr r0, [r4, #60]\n"
               "    cbz r0, was_font_done\n"
               "    movw r0, #0xb664\n"
               "    movt r0, #0xc201\n"
               "    movs r1, #19\n"
               "    strb r1, [r0]\n"
               "was_font_done:\n"
               "    pop.w {r5, r6, r7, r8, pc}\n")
    # --- MAX_ROWS=10 layout (2026-12-15, joystick-menu-host.md) ---
    import re as _re
    # entry stubs: 10 x 4B (movs idx; b row_dispatch, ~1.8KB <
    # short-branch range; check_host_branches verifies target)
    _stubs_old = "".join(
        f"    movs r0, #{i}\n    b.w row_dispatch\n    .hword 0\n"
        for i in range(5))
    asm = _rep(asm, _stubs_old, "".join(
        f"    movs r0, #{i}\n    b row_dispatch\n"
        for i in range(10)))
    # register/finalize limits: main 10, sub 8 (r12 set in params)
    asm = _rep(asm, "    movw r10, #64\n    movs r11, #4\n",
               "    movw r10, #64\n    movs r11, #4\n"
               "    movs r12, #10\n")
    asm = _rep(asm, "    cmp r6, #5\n    bhs.w mr_full\n",
               "    cmp r6, r12\n    bhs.w mr_full\n")
    asm = _rep(asm, "    cmp r8, #5\n    bhi.w mf_fail\n",
               "    cmp r8, #10\n    bhi.w mf_fail\n")
    # tab block +160 (main desc grew 160B); single-pass so a
    # shifted value is never re-shifted
    _tab = {224: 384, 420: 580, 448: 608, 476: 636, 480: 640,
            496: 656, 560: 720, 624: 784, 688: 848}
    asm = _re.sub(r"addw (r\d+), r4, #(224|420|448|476|480|496|560|624|688)\b",
                  lambda m: f"addw {m.group(1)}, r4, "
                            f"#{_tab[int(m.group(2))]}", asm)
    # own dispatch 2760 -> 2896 (controls now 10x28)
    assert asm.count("addw r1, r4, #2760") == 1
    assert asm.count("addw r0, r4, #2760") == 1
    asm = asm.replace("#2760", "#2896")
    # own events -> block tail 9440 (addw cannot encode it)
    asm = _rep(asm, "    addw r1, r4, #2784\n"
               "    add r1, r1, r5, lsl #8\n",
               f"    movw r1, #{OWN_EVENTS_OFF}\n"
               "    add r1, r4\n    add r1, r1, r5, lsl #8\n")
    assert asm.count("    addw r0, r4, #2784\n"
                     "    add r0, r0, r5, lsl #8\n") == 2
    asm = asm.replace("    addw r0, r4, #2784\n"
                      "    add r0, r0, r5, lsl #8\n",
                      f"    movw r0, #{OWN_EVENTS_OFF}\n"
                      "    add r0, r4\n"
                      "    add r0, r0, r5, lsl #8\n")
    # geometry arrays -> dead zone 4936/5000/5064 (ptr writes in
    # mf_build, then the three row-loop rect writes)
    for _off, _dst in ((16, GEO_BOX_OFF), (56, GEO_LABEL_OFF),
                       (96, GEO_VALUE_OFF)):
        # mf_build geo ptr write + row-loop rect write
        _old = ("    addw r1, r4, #4088\n"
                f"    add.w r1, r1, #{_off}\n")
        assert asm.count(_old) == 2, (_off, asm.count(_old))
        asm = asm.replace(_old, f"    movw r1, #{_dst}\n"
                          "    add r1, r4\n")
    # row loop builds geo only for the 8 screen rows
    asm = _rep(asm, "mfb_geo:\n    movs r0, #52\n",
               "mfb_geo:\n    cmp r5, #8\n    bhs mfb_row_next\n"
               "    movs r0, #52\n")
    asm = _rep(asm, "    adds r5, #1\n    b.w mfb_row_loop\n",
               "mfb_row_next:\n    adds r5, #1\n"
               "    b.w mfb_row_loop\n")
    # meta/geo counts: written once by set_counts at mfb_done
    asm = _rep(asm, "    ldr r1, [r4, #4]\n    mov r2, r1\n"
               "    lsl r2, r2, #16\n    orr r1, r2\n"
               "    str r1, [r0, #20]\n", "")
    asm = _rep(asm, "    addw r0, r4, #4088\n"
               "    ldr r1, [r4, #4]\n    str r1, [r0]\n",
               "    addw r0, r4, #4088\n")
    # set_counts: total=n, per_screen=min(n,8) in meta + geo head
    asm = _rep(asm, "set_counts:\n    addw r1, r4, #2496\n"
               "    mov r2, r0\n    lsl r2, r2, #16\n"
               "    orr r2, r2, r0\n    str r2, [r1, #20]\n"
               "    addw r1, r4, #4088\n    str r0, [r1]\n"
               "    bx lr\n",
               "set_counts:\n    addw r1, r4, #2496\n"
               "    mov r2, r0\n    cmp r2, #8\n"
               "    bls sc_per\n    movs r2, #8\n"
               "sc_per:\n    lsl r2, r2, #16\n"
               "    orr r2, r2, r0\n    str r2, [r1, #20]\n"
               "    addw r1, r4, #4088\n    lsr r0, r2, #16\n"
               "    str r0, [r1]\n    bx lr\n")
    # return icon: overwrite layout record 2 (0xd43) with the
    # terminator record (layout+64 -> layout+32)
    asm = _rep(asm, "    movw r1, #0\n    movt r1, #9217\n"
               "    str r1, [r0, #28]\n",
               "    movw r1, #0\n    movt r1, #9217\n"
               "    str r1, [r0, #28]\n"
               "    addw r0, r0, #32\n    addw r1, r0, #32\n"
               "    movs r2, #32\n    bl memcpy_h\n")
    # slot table 10 label + 10 value; value offset +10 -> +20
    asm = _rep(asm, "    .hword 291, 292, 293, 289, 287, "
               "294, 295, 296, 288, 286\n",
               "    .hword " + ", ".join(
                   str(x) for x in LABEL_SLOTS + VALUE_SLOTS) + "\n")
    assert asm.count("add.w r6, r6, #10") == 1
    asm = asm.replace("add.w r6, r6, #10", "add.w r6, r6, #20")
    # was_value + binder_row (main copy stubbed out below; the
    # fragment copy is patched in _frag_asm)
    assert asm.count("add.w r1, r1, #10") == 2
    asm = asm.replace("add.w r1, r1, #10", "add.w r1, r1, #20")
    # row handler address: stub stride 8 -> 4
    asm = _rep(asm, "    movt r1, #4307\n"
               "    add r1, r1, r5, lsl #3\n",
               "    movt r1, #4307\n"
               "    add r1, r1, r5, lsl #2\n")
    # short push/pop reclaim: any push.w/pop.w whose register
    # list fits r0-r7+lr/pc encodes in 2B instead of 4B (same
    # stack layout).  Fragment-relocated bodies are unaffected
    # (their main copies are stubbed out below; _frag_asm reads
    # the baked text and keeps its hardcoded fragment offsets).
    def _short_pp(m):
        regs = m.group(2)
        if _re.search(r"\br(?:[89]|1[0-2])\b", regs):
            return m.group(0)
        return f"{m.group(1)} {{{regs}}}"
    asm = _re.sub(r"\b(push|pop)\.w \{([^}]+)\}", _short_pp, asm)
    # relocate helpers into A-cave fragments (stub = b.w fragment)
    for a, b, addr in (("get_state", "enter_handler", F_GETSTATE),
                       ("enter_handler", "own_cb0", F_ENTER),
                       ("write_utf16_slot", "write_ascii_slot", F_UTF),
                       ("write_ascii_slot", "binder_row", F_UTF + 68),
                       ("binder_row", "memcpy_h", F_BINDER),
                       ("memcpy_h", "memset_zero", F_MEMCPY),
                       ("memset_zero", "view_count", F_MEMSET),
                       ("view_count", "set_counts", F_VIEW_COUNT)):
        asm = _rep(asm, _body(asm, a, b),
                   f"{a}:\n    b.w #{addr:#x}\n")
    asm = _rep(asm, "\n    .balign 4\nslot_table:\n",
               _CHOICE_MAIN_ASM + """
lang_select_desc:
    ldrh r1, [r0, #6]
    ldr r0, [r0, #8]
    tst r1, #2
    beq lsd_done
    ldr r1, [r4, #60]
    ldr r0, [r0, r1, lsl #2]
lsd_done:
    bx lr
lang_select_table:
    ldr r2, [r4, #60]
    ldr r0, [r0, r2, lsl #2]
    bx lr
""" + "\n    .balign 4\nslot_table:\n")
    # short branches in row_dispatch/own_cb0 area (main slot)
    for a in ("rd_done", "rd_sub_desc", "rd_desc_done", "rd_action",
              "rd_refresh", "ocb_done", "ocb_binder_loop"):
        asm = asm.replace(f".w {a}\n", f" {a}\n")
    for p in ("was_", "mr_", "mf_", "wu_", "wa_", "mff_",
              "ce_", "ie_", "mfb_"):
        asm = asm.replace(f".w {p}", f" {p}")
    return asm

def tail_asm():
    asm = _tail_asm_baked()
    # Choice page uses fabricated id 956 with its OWN page object
    # (+4864) and meta (+4912), parent = sub object: open_page
    # (2,955) from the subpage itself pops back to page 0, 956
    # pointing at the same object does too, and 956 with parent
    # = tab page or page 0 stays on the subpage (QEMU-verified).
    # Parent = sub makes 956 the active page.
    # Own page is open(2,0): the getter runs before the
    # framework builds row widgets, enter_handler only runs on
    # tab enter.  First tab-column preview after a language
    # change therefore built widgets from the old language's
    # slots (cached length/font; cb0+binder cannot repair it).
    # On (2,0) with a changed language index, reset to the main
    # view and rewrite slots before returning the page record,
    # mirroring enter_handler.  Same language = stock path only
    # (getter is also called for unrelated lookups; never flip
    # the view or rewrite slots then).  lang_refresh updates
    # state+60 before write_all_slots, so a nested getter(2,0)
    # during the rewrite sees no change and cannot recurse.
    asm = _rep(asm, _body(asm, "page_getter_hook", "build_sub"),
               "page_getter_hook:\n"
               "    cmp r0, #2\n    bne pg_orig\n"
               "    cbz r1, pg_own\n"
               "    movw r2, #955\n    subs r2, r1, r2\n"
               "    cmp r2, #1\n    bhi pg_orig\n"
               "    movw r3, #0x35a4\n    movt r3, #0xc183\n"
               "    ldr r3, [r3, #0x28]\n"
               "    cbz r3, pg_orig\n    subw r3, r3, #2496\n"
               # style-111 restore before the framework can
               # build sub/choice widgets (docstring); the
               # leaf preserves r2/r3.  The getter was a leaf,
               # so lr is saved around the call (the 4B came
               # from a short bhs below + movs in build_sub).
               "    push {lr}\n"
               f"    bl #{PG_STYLE:#x}\n"
               "    pop {lr}\n"
               "    movw r0, #4544\n"
               "    add.w r0, r0, r2, lsl #8\n"
               "    add.w r0, r0, r2, lsl #6\n"
               "    add r0, r3, r0\n    bx lr\n"
               "pg_orig:\n    cmp r0, #7\n    bhs pg_ret\n"
               "    mov r2, r0\n    movs r0, #0\n"
               "    movw r3, #0xf94d\n    movt r3, #0x103f\n"
               "    bx r3\npg_ret:\n    movs r0, #0\n    bx lr\n"
               "pg_own:\n    push {r4, r5, lr}\n"
               f"    bl #{F_GETSTATE:#x}\n"
               "    cbz r0, pg_own_ret\n"
               "    mov r4, r0\n    ldr r5, [r4, #60]\n"
               f"    bl #{LANG_REFRESH:#x}\n"
               # restore style 111 even when the language is
               # unchanged -- a HUD banner may have patched
               # font/px since the slots were written, and
               # widgets built next cache what they read.
               # style_write preserves r0 (the language).
               f"    bl #{STYLE_WRITE:#x}\n"
               "    cmp r0, r5\n    beq pg_own_ret\n"
               "    bl view_reset\n"
               "    bl write_all_slots\n"
               "pg_own_ret:\n    pop {r4, r5, lr}\n"
               "    movs r0, #2\n    movs r1, #0\n"
               "    b pg_orig\n")
    # build_sub builds sub (955) and choice (956) obj/meta pairs,
    # unconditionally (choice may open from a main row with no
    # sub rows registered).
    asm = _rep(asm, _body(asm, "build_sub", "view_reset"),
               "build_sub:\n"
               "    push.w {r5, r6, r7, r8, lr}\n"
               "    movw r7, #4544\n    movs r8, #0\n"
               "bs_loop:\n"
               "    addw r5, r4, #2496\n"
               "    add r6, r4, r7\n    addw r6, r6, #48\n"
               "    ldm r5!, {r0, r1, r2, r3}\n"
               "    stm r6!, {r0, r1, r2, r3}\n"
               "    ldm r5!, {r0, r1}\n    stm r6!, {r0, r1}\n"
               "    ldr r0, [r4, #32]\n"
               "    orr.w r0, r0, r0, lsl #16\n"
               "    str r0, [r6, #-4]\n"
               "    add r6, r4, r7\n    mov r0, r6\n"
               "    movs r1, #44\n"
               f"    bl #{F_MEMSET:#x}\n"
               "    movs r0, #2\n    movw r1, #955\n"
               "    add r1, r8\n"
               "    orr.w r0, r0, r1, lsl #16\n"
               "    str r0, [r6]\n"
               "    cmp r8, #0\n    beq bs_parent_tab\n"
               "    movw r0, #4544\n    add r0, r4, r0\n"
               "    b bs_parent_done\n"
               "bs_parent_tab:\n"
               "    movw r0, #0x35d0\n    movt r0, #0xc183\n"
               "bs_parent_done:\n"
               "    str r0, [r6, #4]\n"
               "    addw r0, r4, #4064\n    str r0, [r6, #0x10]\n"
               "    add r0, r4, r7\n    addw r0, r0, #48\n"
               "    str r0, [r6, #0x28]\n"
               "    cmp r8, #0\n    bne bs2_done\n"
               "    movs r8, #1\n    movw r7, #4864\n"
               "    b bs_loop\n"
               "bs2_done:\n    pop.w {r5, r6, r7, r8, pc}\n")
    asm = _rep(asm, _body(asm, "write_summary_tail", "title_fix_tail"),
               f"write_summary_tail:\n    b.w #{F_SUMMARY:#x}\n")
    asm = _rep(asm, "    mov r4, r0\n    movs r0, #0\n"
               "    str r0, [r4, #24]\n    ldr r0, [r4, #4]\n"
               "    bl set_counts\n    bl fix_events\n"
               "    bl write_all_slots\nbs_done:\n",
               "    mov r4, r0\n    ldr r0, [r4, #24]\n"
               "    cmp r0, #2\n    bne bs_not_choice\n"
               f"    bl #{CHOICE_BACK:#x}\n"
               "    movw r0, #943\n    movw r3, #0x5275\n"
               "    movt r3, #0x1040\n    blx r3\n"
               "    movw r0, #4672\n    add r0, r4, r0\n"
               "    movs r1, #0\n    str r1, [r0, #28]\n"
               "    b bs_done\n"
               # nested subpage: flip back to the parent group
               # in place (stay flag makes the destination the
               # framework reads after us 933); 0 = not nested
               "bs_not_choice:\n"
               f"    bl #{F_NEST_BACK:#x}\n"
               "    cbnz r0, bs_done\n"
               "    movs r0, #0\n"
               "    str r0, [r4, #24]\n    ldr r0, [r4, #4]\n"
               "    bl set_counts\n    bl fix_events\n"
               "    bl write_all_slots\nbs_done:\n")
    asm = _rep(asm, "    movw r1, #0x2b0\n"
               "    cmp r0, r1\n    beq.w fe_back\n"
               "    b.w fe_next_ev\n",
               "    movw r1, #0x2b0\n"
               "    cmp r0, r1\n    beq.w fe_back\n"
               "    ldr r0, [r8]\n"
               "    subw r0, r0, #0x238\n    bic r0, r0, #1\n"
               "    cmp r0, #0\n    beq.w fe_move\n"
               "    cmp r0, #0x1a\n    bne.w fe_next_ev\n"
               "fe_move:\n    ldr r0, [r8]\n"
               "    ldr r1, [r4, #48]\n    tst r0, #1\n"
               "    beq.w fe_move_store\n    adds r1, #8\n"
               "fe_move_store:\n    str r1, [r8, #4]\n"
               "    b.w fe_next_ev\n")
    # back dest: sub/choice views stay (933); back_stub itself
    # navigates 934 from sub view / flips+refreshes from choice.
    # (Framework reads dest after the handler, so fix_events
    # during the handler must not change it to 934.)
    asm = _rep(asm, "fe_back_sub:\n    movw r1, #934\n"
               "    str r1, [r8, #12]\n",
               "fe_back_sub:\n    movw r1, #4672\n"
               "    add r1, r4, r1\n    ldr r1, [r1, #28]\n"
               "    cbz r1, fe_back_934\n    movw r1, #933\n"
               "    b fe_back_dest\nfe_back_934:\n"
               "    movw r1, #934\nfe_back_dest:\n"
               "    str r1, [r8, #12]\n")
    # view_reset also restores sub meta count (choice view had
    # raised it to the window size on the subpage object)
    asm = _rep(asm, "view_reset:\n    push.w {lr}\n"
               "    ldr r0, [r4, #24]\n    cmp r0, #0\n"
               "    beq.w vr_done\n    movs r0, #0\n"
               "    str r0, [r4, #24]\n    ldr r0, [r4, #4]\n",
               "view_reset:\n    push.w {lr}\n"
               "    ldr r0, [r4, #24]\n"
               "    cbz r0, vr_done\n    movs r0, #0\n"
               "    str r0, [r4, #24]\n"
               f"    bl #{NEST_CLEAR:#x}\n"
               "    ldr r0, [r4, #32]\n"
               "    orr.w r0, r0, r0, lsl #16\n"
               "    movw r1, #4592\n    add r1, r4, r1\n"
               "    str r0, [r1, #20]\n    ldr r0, [r4, #4]\n")
    # Multi-subpage: load the entry row's group descs/count first.
    asm = _rep(asm, "enter_sub:\n    push.w {lr}\n"
               "    movs r0, #1\n    str r0, [r4, #24]\n"
               "    str r5, [r4, #36]\n    ldr r0, [r4, #32]\n",
               "enter_sub:\n    push.w {lr}\n"
               "    movs r0, #1\n    str r0, [r4, #24]\n"
               "    str r5, [r4, #36]\n"
               f"    bl #{SUB_GROUP_LOAD:#x}\n"
               "    ldr r0, [r4, #32]\n")
    asm = asm.replace("beq.w fe_back", "beq fe_back")
    asm = asm.replace("bne.w fe_next_ev", "bne fe_next_ev")
    asm = asm.replace("beq.w fe_move\n", "beq fe_move\n")
    asm = asm.replace("beq.w fe_move_store", "beq fe_move_store")
    asm = asm.replace("bne.w bs_not_choice", "bne bs_not_choice")
    for p in ("fe_", "bs_", "vr_", "vs_"):
        asm = asm.replace(f".w {p}", f" {p}")
    # MAX_ROWS=10: own events at block tail, row stub stride 4
    asm = _rep(asm, "    addw r6, r4, #2784\n"
               "    add r6, r6, r5, lsl #8\n",
               f"    movw r6, #{OWN_EVENTS_OFF}\n"
               "    add r6, r4\n    add r6, r6, r5, lsl #8\n")
    asm = _rep(asm, "    movt r1, #4307\n"
               "    add r1, r1, r5, lsl #3\n",
               "    movt r1, #4307\n"
               "    add r1, r1, r5, lsl #2\n")
    # tail space reclaim for pg_own (24B free before): view_sync
    # tail-calls view_reset/fix_events (both preserve r4 and
    # return to view_sync caller), cbz in title_fix.
    asm = _rep(asm, _body(asm, "view_sync", "enter_sub"),
               "view_sync:\n"
               "    movw r0, #0xac44\n"
               "    movt r0, #0xc1f9\n"
               "    ldrb r0, [r0]\n"
               "    cmp r0, #1\n"
               "    beq view_reset\n"
               "    b fix_events\n")
    asm = _rep(asm, "    ldr r0, [r0]\n    cmp r0, #0\n"
               "    beq.w tf_done\n    cmp r6, #0\n"
               "    beq.w tf_done\n    ldr r1, [r6, #0xc]\n"
               "    cmp r1, #0\n    beq.w tf_done\n",
               "    ldr r0, [r0]\n    cbz r0, tf_done\n"
               "    cbz r6, tf_done\n"
               "    ldr r1, [r6, #0xc]\n"
               "    cbz r1, tf_done\n")
    asm = _rep(asm, "    cmp r0, #0\n    beq.w tf_done\n"
               "    mov r5, r0\n",
               "    cbz r0, tf_done\n    mov r5, r0\n")
    asm = _rep(asm, "    ldr r0, [r5, #0x48]\n"
               "    cmp r0, #0\n    beq.w tf_done\n",
               "    ldr r0, [r5, #0x48]\n"
               "    cbz r0, tf_done\n")
    # short push/pop reclaim (r0-r7+lr/pc lists only)
    import re as _re

    def _short_pp(m):
        if _re.search(r"\br(?:[89]|1[0-2])\b", m.group(2)):
            return m.group(0)
        return f"{m.group(1)} {{{m.group(2)}}}"
    asm = _re.sub(r"\b(push|pop)\.w \{([^}]+)\}", _short_pp, asm)
    return asm

# F_STYLE leaves; offsets pinned above (STYLE_WRITE 30B,
# PG_STYLE 14B, NEST_TITLE 18B, NEST_CLEAR 10B = 72 of 80).
# style_write: r0 = language index (0 Simplified / 1 other),
# preserves r0, clobbers r1/r2.  pg_style: getter 955/956
# wrapper (r3 = state, preserves r2/r3/r4).  nest_title:
# r0 = main entry desc, r4 = state.  nest_clear: r4 = state.
_STYLE_ASM = """
style_write:
    movw r1, #0xb664
    movt r1, #0xc201
    movs r2, #2
    cbz r0, sw_font
    movs r2, #19
sw_font:
    strb r2, [r1]
    movs r2, #36
    strb r2, [r1, #1]
    movs r2, #100
    strb r2, [r1, #2]
    movs r2, #2
    strb r2, [r1, #3]
    bx lr
pg_style:
    push {r2, r3, r4, lr}
    mov r4, r3
    bl #""" + f"{LANG_REFRESH:#x}" + """
    bl style_write
    pop {r2, r3, r4, pc}
nest_title:
    movw r1, #8136
    ldr r1, [r4, r1]
    cbz r1, nt_desc
    mov r0, r1
    b.w #%(lang_select_table)#x
nt_desc:
    b.w #%(lang_select_desc)#x
nest_clear:
    movw r0, #8136
    movs r1, #0
    str r1, [r4, r0]
    bx lr
"""


def _frag_asm(label_addrs):
    m = _host_asm_baked()
    t = _tail_asm_baked()
    binder = _body(m, "binder_row", "memcpy_h").replace(
        "adr.w r1, slot_table", "ldr r1, [r4, #56]")
    # slot table is 10 label + 10 value hwords (MAX_ROWS=10)
    assert binder.count("add.w r1, r1, #10") == 1
    binder = binder.replace("add.w r1, r1, #10",
                            "add.w r1, r1, #20")
    assert "adr" not in binder
    binder = binder.replace("beq.w", "beq")
    binder = binder.replace("push.w {r5, r6, lr}",
                            "push.w {r5, r6, r7, lr}")
    binder = binder.replace("pop.w {r5, r6, pc}",
                            "pop.w {r5, r6, r7, pc}")
    binder = binder.replace(
        "movw r3, #0xdff9\n    movt r3, #0x103f\n    blx r3",
        "movw r3, #0xdff9\n    movt r3, #0x103f\n"
        "    mov r7, r3\n    blx r3", 1)
    binder = binder.replace(
        "movw r3, #0xdff9\n    movt r3, #0x103f\n    blx r3",
        "mov r3, r7\n    blx r3", 1)
    binder = binder.replace("cmp r0, #0\n    beq br_label",
                            "cbz r0, br_label")
    binder = binder.replace("cmp r1, #0\n    beq br_done",
                            "cbz r1, br_done")
    binder = binder.replace(
        "ldr r0, [r6, #0x48]\n    cmp r0, #0\n    beq br_done",
        "ldr r0, [r6, #0x48]\n    cbz r0, br_done")
    binder = binder.replace(
        "ldr r0, [r4, #44]\n    cmp r0, #0\n    beq br_done",
        "ldr r0, [r4, #44]\n    cbz r0, br_done", 1)
    binder = binder.replace(
        "ldr r0, [r0, #0x24]\n    cmp r0, #0\n    beq br_done",
        "ldr r0, [r0, #0x24]\n    cbz r0, br_done", 1)
    binder = binder.replace(
        "movw r0, #9218\n    add r0, r0, r5",
        "movw r0, #9218\n    add r0, r5")
    binder = binder.replace("cmp r0, #0\n    beq br_done\n    mov r6, r0",
                            "cbz r0, br_done\n    mov r6, r0")
    summary = _body(t, "write_summary_tail", "title_fix_tail")
    # 2026-12-15: summary_fn still invoked (SLOW lazy toplcd
    # registration side effect) but the result is discarded --
    # slot 299 is row 5's value slot now, nothing displays a
    # summary.  Cut the slot write at ws_write.
    _cut = summary.index("ws_write:\n")
    summary = summary[:_cut] + \
        "ws_write:\n    pop.w {r5, r6, r7, r8, pc}\n"
    # short push/pop (r5-r8+lr/pc do not fit short encoding;
    # the loop branches are .w in the baked tail) -- instead
    # shrink by dropping the summary prio compare: result is
    # discarded, only the summary_fn calls matter.  Keep the
    # loop as-is and append lang_refresh in the margin; the
    # assemble_fragments limit assert checks the total.
    summary += """
lang_refresh:
    push {lr}
    movw r0, #0x1100
    movw r3, #0x9235
    movt r3, #0x1040
    blx r3
    subs r0, r0, #26
    cmp r0, #0
    beq lr_store
    movs r0, #1
lr_store:
    str r0, [r4, #60]
    pop {pc}
"""
    enter = _body(m, "enter_handler", "own_cb0")
    enter = enter.replace("bl get_state", f"bl #{F_GETSTATE:#x}")
    enter = enter.replace("bl view_reset",
                          f"bl #{label_addrs['view_reset']:#x}")
    enter = enter.replace("bl write_all_slots",
                          f"bl #{label_addrs['write_all_slots']:#x}")
    # Initial window centred on current idx (clamped to
    # [0, n-cnt]) so options past the 5-row window (e.g. volume
    # 200% at idx5, current 100% idx3) are visible on open --
    # top-aligned window hid 200% with no scroll hint (real cam).
    open2 = f"""
    str r0, [r1, #24]
    subs r2, r7, #2
    cmp r2, #0
    bge co_w1
    movs r2, #0
co_w1:
    subs r3, r6, r0
    cmp r2, r3
    ble co_win
    mov r2, r3
co_win:
    str r2, [r1, #12]
    bl #{CHOICE_SYNTH:#x}
    movs r0, #2
    str r0, [r4, #24]
    movw r1, #4672
    add r1, r4, r1
    ldr r0, [r1, #24]
    bl #{CHOICE_COUNTS:#x}
    bl #{label_addrs['fix_events']:#x}
    bl #{label_addrs['write_all_slots']:#x}
    bl #{CHOICE_SET_SEL:#x}
    movw r0, #943
    movw r3, #0x5275
    movt r3, #0x1040
    blx r3
    movs r0, #0
    pop {{r4, r5, r6, r7, pc}}
co_bad:
    movs r0, #2
    pop {{r4, r5, r6, r7, pc}}
co_state:
    movs r0, #3
    pop {{r4, r5, r6, r7, pc}}
co_empty:
    movs r0, #1
    pop {{r4, r5, r6, r7, pc}}
"""
    flip = f"""
choice_flip:
    ldr r0, [r6, #16]
    str r0, [r4, #24]
    ldr r0, [r4, #32]
    orr.w r0, r0, r0, lsl #16
    movw r1, #4592
    add r1, r4, r1
    str r0, [r1, #20]
    bl #{F_VIEW_COUNT:#x}
    bl #{label_addrs['set_counts']:#x}
    bl #{label_addrs['write_all_slots']:#x}
    ldr r0, [r4, #24]
    cmp r0, #1
    bne ce_done
    movw r1, #4544
    add r1, r4, r1
    ldr r0, [r4, #52]
    strh r0, [r1, #0x16]
    movs r0, #0
    strh r0, [r1, #0x18]
ce_done:
    movs r0, #1
    str r0, [r6, #28]
    pop {{r6, pc}}
"""
    exit_ = f"""
choice_confirm:
    push {{r6, lr}}
    movw r6, #4672
    add r6, r4, r6
    ldr r0, [r6, #12]
    adds r0, r0, r5
    str r0, [r6, #8]
    ldr r1, [r6]
    ldr r3, [r1, #20]
    ldr r0, [r1, #28]
    ldr r1, [r6, #8]
    blx r3
    b.w #{F_FLIP:#x}
choice_back:
    push {{r6, lr}}
    movw r6, #4672
    add r6, r4, r6
    ldr r1, [r6]
    ldr r3, [r1, #24]
    cbz r3, cb_flip
    ldr r0, [r1, #28]
    ldr r1, [r6, #20]
    blx r3
cb_flip:
    b.w #{F_FLIP:#x}
"""
    # Layout (see F_MISC note): choice_synth 24B at F_MISC, then the
    # loader-callback branch at 0x1002dfbc, then memcpy/memset with
    # short branches (18B/16B) and view_count (26B).
    misc = (f"""
choice_synth:
    push {{r5, r6, r7, lr}}
    movw r6, #4672
    add r6, r4, r6
    addw r0, r6, #32
    movw r1, #160
    bl #{F_MEMSET:#x}
    b.w #{label_addrs['choice_synth_loop']:#x}
    b.w #0x1002e000
"""
            + _body(m, "memcpy_h", "memset_zero").replace(
                "beq.w mcp_done", "beq mcp_done").replace(
                "bne.w mcp_loop", "bne mcp_loop")
            + _body(m, "memset_zero", "view_count").replace(
                "beq.w msz_done", "beq msz_done").replace(
                "bne.w msz_loop", "bne msz_loop")
            + """
view_count:
    ldr r0, [r4, #24]
    cmp r0, #2
    beq vc_choice
    cmp r0, #0
    bne vc_sub
    ldr r0, [r4, #4]
    bx lr
vc_sub:
    ldr r0, [r4, #32]
    bx lr
vc_choice:
    movw r0, #4696
    ldr r0, [r4, r0]
    bx lr
""")
    # Choice view stays on the current page object (subpage 955
    # or own page 0): a separate choice page object (956) never
    # rendered its own row widgets in QEMU (only the subpage's
    # 3 rows under the choice title, whatever parent/meta copies
    # were tried).  choice_counts raises own+sub meta counts to
    # the window size; flip/view_reset restore them.  Enter/back
    # destinations stay (933) in choice view.
    helpers = f"""
choice_counts:
    push {{r5, lr}}
    mov r5, r0
    bl #{label_addrs['set_counts']:#x}
    orr.w r0, r5, r5, lsl #16
    movw r1, #4592
    add r1, r4, r1
    str r0, [r1, #20]
    pop {{r5, pc}}
choice_set_sel:
    movw r1, #4672
    add r1, r4, r1
    ldr r0, [r1, #8]
    ldr r2, [r1, #12]
    subs r3, r0, r2
    movw r1, #4544
    add r1, r4, r1
    strh r3, [r1, #0x16]
    movs r0, #0
    strh r0, [r1, #0x18]
    movw r1, #0x35a4
    movt r1, #0xc183
    strh r3, [r1, #0x16]
    strh r0, [r1, #0x18]
    bx lr
"""
    return [
        (F_BINDER, binder + helpers, "menu binder+choice helpers"),
        (F_UTF, _body(m, "write_utf16_slot", "write_ascii_slot")
         + _body(m, "write_ascii_slot", "binder_row"),
         "menu utf16/ascii slot writers"),
        (F_SUMMARY, summary, "menu summary writer"),
        (F_OPEN2, open2, "menu choice_open tail"),
        (F_MISC, misc, "menu memcpy/memset/view_count/choice_synth"),
        (F_FLIP, flip, "menu choice exit flip"),
        (F_EXIT, exit_, "menu choice confirm/back"),
        (F_GETSTATE, _body(m, "get_state", "enter_handler"),
         "menu get_state"),
        (F_ENTER, enter, "menu enter_handler"),
        (SUB_GROUP_LOAD, f"""
sub_group_load:
    add r6, r4, #64
    add r6, r6, r5, lsl #5
    ldrh r6, [r6, #6]
    lsrs r6, r6, #8
    cmp r6, #{MAX_SUB_GROUPS - 1}
    bls sgl_ok
    movs r6, #0
sgl_ok:
    push {{lr}}
    movw r0, #{GROUP_CNT_OFF}
    add r0, r0, r6, lsl #2
    ldr r1, [r4, r0]
    str r1, [r4, #32]
    orr.w r0, r1, r1, lsl #16
    movw r1, #4592
    add r1, r4, r1
    str r0, [r1, #20]
    lsls r6, r6, #8
    movw r1, #{GROUP_DESC_OFF}
    add r1, r1, r6
    add r1, r4, r1
    movw r0, #{SUB_DESC_OFF}
    add r0, r4, r0
    movw r2, #{GROUP_STRIDE}
    bl #{F_MEMCPY:#x}
    pop {{pc}}
""", "menu sub_group_load (multi-subpage; GROUP_LOAD at"
         " +18 takes the group in r6, clobbers r6 -- its only"
         " callers are enter_sub / nested back / sub_open,"
         " none of which keep r6)"),
        (F_STYLE, _STYLE_ASM % label_addrs,
         "menu style-111 restore + nested title/clear leaves"),
        (F_NEST_SHOW, f"""
nest_show:
    push {{r5, lr}}
    mov r5, r0
    movw r0, #{CHOICE_OFF + 28}
    movs r1, #1
    str r1, [r4, r0]
    ldr r0, [r4, #32]
    bl #{label_addrs['set_counts']:#x}
    bl #{label_addrs['fix_events']:#x}
    bl #{label_addrs['write_all_slots']:#x}
    movw r1, #{SUB_OBJ_OFF}
    add r1, r4
    strh r5, [r1, #0x16]
    movs r0, #0
    strh r0, [r1, #0x18]
    movw r1, #0x35a4
    movt r1, #0xc183
    strh r5, [r1, #0x16]
    strh r0, [r1, #0x18]
    movw r0, #943
    movw r3, #0x5275
    movt r3, #0x1040
    blx r3
    movw r0, #{CHOICE_OFF + 28}
    movs r1, #0
    str r1, [r4, r0]
    pop {{r5, pc}}
""", "menu nested subpage in-place flip (r4 state, r0 ="
         " row to select; choice stay flag set before"
         " fix_events, cleared after the 943 notify)"),
        (F_SUB_OPEN, f"""
menu_sub_open:
    push {{r4, r5, r6, lr}}
    mov r6, r0
    mov r5, r1
    bl #{F_GETSTATE:#x}
    cbz r0, mso_err
    mov r4, r0
    ldr r0, [r4, #8]
    cmp r0, #1
    bne mso_err
    ldr r0, [r4, #24]
    cmp r0, #1
    bne mso_err
    cbz r5, mso_err
    cmp r6, #{MAX_SUB_GROUPS - 1}
    bhi mso_err
    movw r0, #{NEST_TITLE_OFF}
    ldr r1, [r4, r0]
    cbnz r1, mso_err
    movw r0, #{GROUP_CNT_OFF}
    add r0, r0, r6, lsl #2
    ldr r0, [r4, r0]
    cbz r0, mso_err
    cmp r0, #{MAX_SUB_ROWS}
    bhi mso_err
    movw r0, #{NEST_TITLE_OFF}
    str r5, [r4, r0]
    ldr r1, [r4, #52]
    adds r0, #4
    str r1, [r4, r0]
    bl #{GROUP_LOAD:#x}
    movs r0, #0
    bl #{F_NEST_SHOW:#x}
    movs r0, #0
    pop {{r4, r5, r6, pc}}
mso_err:
    movs r0, #3
    pop {{r4, r5, r6, pc}}
""", "menu_sub_open(group, title_table) -> 0 / 3 ERR_STATE"
         " (sub view only, one level, registered group)"),
        (F_NEST_BACK, f"""
nest_back:
    push {{r5, r7, lr}}
    movw r0, #{NEST_TITLE_OFF}
    ldr r1, [r4, r0]
    cbz r1, nb_no
    movs r1, #0
    str r1, [r4, r0]
    adds r0, #4
    ldr r7, [r4, r0]
    ldr r5, [r4, #36]
    bl #{SUB_GROUP_LOAD:#x}
    mov r0, r7
    bl #{F_NEST_SHOW:#x}
    movs r0, #1
    pop {{r5, r7, pc}}
nb_no:
    movs r0, #0
    pop {{r5, r7, pc}}
hud_style:
    movw r1, #0xb664
    movt r1, #0xc201
    ldr r0, [r4, #44]
    movs r2, #19
    cmp r0, #2
    bne hs_font
    movs r2, #2
hs_font:
    strb r2, [r1]
    addw r0, r4, #636
    ldr r0, [r0]
    lsr r0, r0, #16
    strb r0, [r1, #1]
    bx lr
""", "menu nested back (parent row in r7: group load"
         " clobbers r6) + HUD style leaf (r4 ="
         " HUD state there: S_LANG +44, render geom +636;"
         " font 2 iff zh else 19 -- movs BEFORE the cmp,"
         " it clobbers flags -- px from geom bits16-23)"),
    ]

def assemble_fragments(ks, label_addrs):
    out = []
    for addr, asm, name in _frag_asm(label_addrs):
        code, _ = ks.asm(asm, addr=addr)
        code = bytes(code)
        limit = dict(FRAG_RANGES)[addr]
        assert len(code) <= limit, (name, len(code), limit)
        # language helper offsets are hardcoded (LANG_*)
        if addr == F_BINDER:
            assert len(code) == 180, len(code)
        if addr == F_SUMMARY:
            assert len(code) == 104, len(code)
        if addr == F_STYLE:
            # leaf offsets STYLE_WRITE/PG_STYLE/NEST_TITLE/
            # NEST_CLEAR are hardcoded; total pins the last
            assert len(code) == 72, len(code)
        if addr == F_NEST_BACK:
            assert len(code) == 72, len(code)  # HUD_STYLE +38
        if addr == SUB_GROUP_LOAD:
            assert len(code) == 70, len(code)  # GROUP_LOAD +18
        out.append((addr, code, name))
    return out

def _label_addrs(ks, main, tail):
    import re
    addrs = {}
    all_labels = list(dict.fromkeys(
        re.findall(r"(?m)^(\w+):", main)
        + re.findall(r"(?m)^(\w+):", tail)))
    for asm, base in ((main, HOST_BASE), (tail, SUB_BASE)):
        labels = re.findall(r"(?m)^(\w+):", asm)
        for lab in labels:
            i = asm.index("\n" + lab + ":") + 1 \
                if ("\n" + lab + ":") in asm else 0
            defined = set(re.findall(r"(?m)^(\w+):", asm[:i]))
            stubs = "".join(f"{n}:\n    bx lr\n"
                            for n in all_labels if n not in defined)
            code, _ = ks.asm(asm[:i] + stubs, addr=base)
            addrs[lab] = base + len(bytes(code)) \
                - 2 * len([n for n in all_labels
                           if n not in defined])
    return addrs

def check_host_branches(main, tail, fragments=()):
    """Direct b/bl targets in host chunks/fragments; short conditional
    branches allowed only when the target is inside those ranges
    (capstone-verified, no keystone relaxation risk)."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    ranges = [(HOST_BASE, HOST_BASE + len(main)),
              (SUB_BASE, SUB_BASE + len(tail))] + \
        [(a, a + len(c)) for a, c, _n in fragments]
    chunks = [(main, HOST_BASE), (tail, SUB_BASE)] + \
        [(c, a) for a, c, _n in fragments]
    for code, base in chunks:
        for insn in md.disasm(code, base):
            mn = insn.mnemonic
            if mn.startswith("b") and mn not in ("bl", "blx", "bx",
                                                 "bic"):
                tgt = int(insn.op_str.split("#")[-1], 16)
                assert any(a <= tgt < b for a, b in ranges) or \
                    tgt in (0x103FF94C, 0x1002E000), \
                    f"menu host branch {insn.address:#x}->{tgt:#x}"
            if mn == "bl":
                tgt = int(insn.op_str.split("#")[-1], 16)
                assert any(a <= tgt < b for a, b in ranges), \
                    f"menu host bl {insn.address:#x}->{tgt:#x}"
