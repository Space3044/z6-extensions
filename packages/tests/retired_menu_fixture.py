"""Retired pre-menu-host MENU / combined package builder,
kept only as a test fixture.

The firmware menu host replaced these packages; the multi-package
test regenerates them here (against the current loader manifest
and the user's stock EG) to prove old MENU/WL packages hit the
host pre-registration and are rejected S=12, and to exercise the
META-stripped legacy paths.  Nothing here ships on a card.  The
original design notes follow.

Level-3 menu demo patch builder: Setup entry row opens an own page.

Key points of the original design:
  destination >=935 is NOT a page number (935-942 = return N levels in
  navigate 0x10405274; 933 = stay, 934 = return 1).  The own page reuses
  the all-zero page-0 record (RAM 0xc18335a4); destination 0 never occurs
  in stock tables and 0 < 933 takes the open(2,0) path.  Whether page 0
  is a sentinel somewhere is the first simulator verification gate.
  Level-2 foundation kept verbatim in spirit: copy Setup (page 411)
  controls+dispatch into TAIL, append entry row {298,0xffff,0xffff,0,
  0x300d,299,0x2400}, RAM meta rows 36->37 written last, cb0 wrapper
  rewrites slots then tail-calls stock cb0.  Difference: entry-row enter
  events now handler=TAIL enter counter, destination=0 (open own page)
  instead of in-place toggle/dest 933.  Value column still shows the
  switch summary OFF/ON (slot 299).
  Own page (page 0 record, filled by INIT before Setup meta publish):
  word0=2, parent=page1 object 0xc18335d0 (stock sub-page initial
  value), cb table {own_cb0|1,0,0x10407ef1,0,0}, meta borrowed from
  page 488 (flags 0x1002, 3/3 rows) except geometry: own TAIL geometry
  {3,&box,&label,&value} with page-488 rects shifted up 128px so rows
  sit directly under the title (first box y62, like Setup) instead of
  stock 3-row vertical centring (first box y190); layout
  copied from page 488 with title widget ID 0x2404, 3 control rows
  {291..293 labels, type 2, flags 0x300d, w5 294..296, ids
  0x2401..0x2403}, per-row event tables copied from page 488 row 0
  (16 entries) with enter handler/dest replaced: row0 toggle dest 933,
  row1 cycle dest 933, row2 noop 0x10407c15 dest 933.  Left/return
  dest 934 uses the stock history stack (capacity 40); selection on
  return relies on the resident Setup record cursor fields.
  Slots: 298 title+entry label "Z6 自定义" (shared, never co-visible),
  299 entry summary OFF/ON, 291/292/293 row labels 开关/等级/状态
  (UTF-16 style 111 + font byte ->2 after every write), 294 OFF/ON,
  295 LOW/MID/HIGH, 296 READY (ASCII style 2).  All slot writes guard
  buf_ptr non-null (INIT-time text subsystem not up; level-2 hang).
  Title: layout build hard-codes kind 1 (static ID); own_cb0 finds the
  title widget by ID 0x2404 in [page+0xc] via 0x103fdb72 and writes
  [w+8]=298, [w+0xc]=3, text-cache invalidate 0x104ed3b2 (binder-core
  helper; without it the pre-built static title stays drawn), dirty
  [w+0x44]=1 and parent [w+0x48] dirty (per binder core 0x104bf7e2).  Static placeholder title
  ID 0x501 stays if the slot subsystem / widget is not ready.
  Toggle/cycle handlers: change state, rewrite own slots, binder-
  invalidate the row value widget (get_widget [page0+0x24],row,0;
  binder widget,slot), refresh 0x10407fd2(0).  No file I/O.
  INIT validates Setup AND page-0 all-zero AND page-488 template
  before any write; any mismatch -> error magic, zero changes.
  Publish order: page0 cb/meta/parent, page0 word0, Setup cb ptr,
  meta controls, meta dispatch, Setup rows last.
  Package has ZERO edits (loader edit-reloc bug not triggered).
  Bad packages: bad CRC, bad resident_id.

Split packages (2026-12-13, multi-package.md): variant="menu"
builds MENU.PATCH (entry row + own page 3 rows, no slow code,
magic Z6M3 / Z6MA already / Z6ME bad-template, META pkg MENU);
variant="combined" builds the legacy single WL.PATCH (menu+slow,
magic Z6L3/Z6E3, META pkg WL3, superseded by MENU+SLOW but kept
for back-compat; co-placing it with MENU/SLOW is rejected by
META resource conflict, first by name order wins).

Slow row (2026-12-13, slowshutter-900.md): own page row 3
  慢门 OFF/60"/90"/120"/180"/240"/300"/480"/600"/720"/900" cycles
  ext 0..10 by calling firmware slow_set_ext/slow_get_ext in the
  loader cave (addresses from loader-manifest.json; resident_id
  binding guarantees the API matches). Dial selection was falsified
  on camera; dial hook is reset-only. Slot writes re-sync the ext
  mirror from slow_get_ext, so a dial reset shows next render.
  Entry summary slot 299 shows the slow stop while ext>0, else the
  switch OFF/ON. Slow label/value slots 289/288 (285-289 free of
  named w5/immediate refs; 290/297 are named, avoided), ID 0x2405.

All simulator-only, local artifacts.
"""
import binascii
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import BUILD, STOCK_EG  # noqa: E402
from meta_section import (MENU_RES, PKG_MENU, PKG_WL3, WL3_RES,
                          meta_section)  # noqa: E402
if not STOCK_EG:
    raise SystemExit("set Z6_STOCK_EG to the stock C 3.80 EG")
EG_PATH = Path(STOCK_EG)
LINK_BASE = 0x20000000

# ---------------------------------------------------------------- constants
EG_BASE = 0x10020000
SCATTER_SRC = 0x11E94DD4                    # -> RAM 0xC1800000, len 0x101400
SCATTER_RAM = 0xC1800000
PAGE_ARRAY = 0xC18335A4                     # 44B/page, pages 0..932
SETUP_PAGE_ID = 411
SETUP_PAGE_OBJ = PAGE_ARRAY + SETUP_PAGE_ID * 44      # 0xC1837C48
SETUP_CB_PTR = SETUP_PAGE_OBJ + 0x10
SETUP_META = 0xC1874740
SETUP_ROWS = 36
SETUP_PER_SCREEN = 8
CB_TABLE_ROM = 0x106703BC
CB_STOCK = (0x104C4C6B, 0x104C4C89, 0x10407EF1, 0x104C4C8D, 0x104C4CA9)
UTF16_SLOT_WRITER = 0x103FE86C
ASCII_SLOT_WRITER = 0x103FE810
REFRESH = 0x10407FD2
GET_WIDGET = 0x103FFBDC                     # (container, row, 0) -> widget
BINDER = 0x103FDFF8                         # (widget, ref) dirty+invalidate
FIND_WIDGET = 0x103FDB72                    # (id, container) -> widget
TEXT_CACHE_INVALIDATE = 0x104ED3B2  # binder-core helper: kind 1/2/3 ->
                                    # [[w+0x60]+0xd8]=1 text-object dirty
NOOP_HANDLER = 0x10407C15
CB2_STOCK = 0x10407EF1
ENTER_EVENTS = (0x23B, 0x240, 0x254, 0x261)
ENTER_PREDICATE_254 = 0x10407C95
DEST_STAY = 933
DEST_OWN_PAGE = 0
EVENT_TEMPLATE_ROW = 35                     # Firmware version row

# own page / template page 488 (static-design.md section 5.3/7)
OWN_PAGE_ID = 0
OWN_PAGE_OBJ = PAGE_ARRAY                   # 0xC18335A4, all-zero stock
PARENT_OBJ = PAGE_ARRAY + 44                # page 1 object 0xC18335D0
TEMPLATE_PAGE_ID = 488
TEMPLATE_PAGE_OBJ = PAGE_ARRAY + TEMPLATE_PAGE_ID * 44   # 0xC1838984
TEMPLATE_META = 0xC1874E78
TEMPLATE_FLAGS = 0x1002
TEMPLATE_GEOMETRY = 0x1144576C
# geometry struct (meta+0x04): 16B {count, box_ptr, label_ptr,
# value_ptr}; each rect array count x 4xu16 (x1,y1,x2,y2), 8B/row.
# Page 488 rects are vertically centred (first box y190); own geometry
# copies them shifted up so the first row matches Setup (box y62).
OWN_GEO_SHIFT_Y = -128
TEMPLATE_LAYOUT = 0x1139F8CC
TEMPLATE_CONTROLS = 0x113A7904
TEMPLATE_DISPATCH = 0x113E2824
OWN_ROWS = 4
TEMPLATE_ROWS = 3
OWN_ROW_IDS = (0x2401, 0x2402, 0x2403, 0x2405)
TITLE_WIDGET_ID = 0x2404
TITLE_PLACEHOLDER_ID = 0x501                # page 488 layout title ID

LABEL_SLOT = 298
VALUE_SLOT = 299
ROW_LABEL_SLOTS = (291, 292, 293, 289)
ROW_VALUE_SLOTS = (294, 295, 296, 288)
SLOW_SECS = (60, 90, 120, 180, 240, 300, 480, 600, 720, 900)
STYLE_LABEL = 111
STYLE_VALUE = 2
SLOT_TABLE = 0xC201A164
FONT_BYTE_ADDR = 0xC201B664
FONT_BYTE_STOCK = 15
FONT_BYTE_ZH = 2
CONTROL_ID = 0x2400
CONTROL_FLAGS = 0x300D  # bit13 label kind3 UTF16 slot; bit3+bit0 value
                        # kind2 ASCII slot; bit12 setup-like
CONTROL_TYPE = 0
OWN_ROW_TYPE = 2        # as page 488 value rows
LABEL_TEXT = "Z6 自定义"
ROW_LABEL_TEXTS = ("开关", "等级", "状态", "慢门")
LEVEL_TEXTS = ("LOW", "MID", "HIGH")

STATE_OFF = 0x100       # loader reads tail+0x100 as log marker M=
MAGIC_OK = 0x5A364C33   # 'Z6L3' combined
MAGIC_ERR = 0x5A364533   # 'Z6E3' combined
MAGIC_MENU_OK = 0x5A364D33       # 'Z6M3'
MAGIC_MENU_ALREADY = 0x5A364D41  # 'Z6MA'
MAGIC_MENU_ERR = 0x5A364D45      # 'Z6ME' bad template
# state block: +0 magic +4 latch +8 switch +0xc toggle_count +0x10 error
# +0x14 setup meta +0x18 orig controls +0x1c orig dispatch +0x20 orig cb
# +0x24 level +0x28 cycle_count +0x2c enter_count +0x30 own_cb0_count
# +0x34 slow_ext mirror (synced from firmware) +0x38 slow_count
PLACEHOLDERS = {
    "event_tbl": 0x2000F002, "enter": 0x2000F010, "cb0": 0x2000F003,
    "layout": 0x2000F020, "own_controls": 0x2000F021,
    "own_dispatch": 0x2000F022, "own_event0": 0x2000F023,
    "own_event1": 0x2000F024, "own_event2": 0x2000F025,
    "own_event3": 0x2000F02D, "slow": 0x2000F02E,
    "toggle": 0x2000F026, "cycle": 0x2000F027, "own_cb0": 0x2000F028,
    "own_geometry": 0x2000F029, "own_geo_box": 0x2000F02A,
    "own_geo_label": 0x2000F02B, "own_geo_value": 0x2000F02C,
}
MAGIC_CODE_END = 0xC0DEE7D3
MAGIC_CONTROLS = 0xC047B1E5
MAGIC_DISPATCH = 0xD159A7C4
MAGIC_EVENT = 0xE17AB1E5
MAGIC_CB = 0xCB0B1E55
MAGIC_OWN_META = 0x0B1E7A01
MAGIC_OWN_LAYOUT = 0x0B1E7A02
MAGIC_OWN_CONTROLS = 0x0B1E7A03
MAGIC_OWN_DISPATCH = 0x0B1E7A04
MAGIC_OWN_EVENT0 = 0x0B1E7A05
MAGIC_OWN_EVENT1 = 0x0B1E7A06
MAGIC_OWN_EVENT2 = 0x0B1E7A07
MAGIC_OWN_CB = 0x0B1E7A08
MAGIC_OWN_GEOMETRY = 0x0B1E7A09
MAGIC_OWN_GEO_BOX = 0x0B1E7A0A
MAGIC_OWN_GEO_LABEL = 0x0B1E7A0B
MAGIC_OWN_GEO_VALUE = 0x0B1E7A0C
MAGIC_OWN_EVENT3 = 0x0B1E7A0D
MARK_ENTER = 0x4C33
MARK_TOGGLE = 0x4C34
MARK_CYCLE = 0x4C35
MARK_OWN_CB0 = 0x4C36
MARK_SLOW = 0x4C37


# ---------------------------------------------------------------- EG parse
class EG:
    def __init__(self):
        self.data = EG_PATH.read_bytes()

    def rom(self, addr, n):
        return self.data[addr - EG_BASE:addr - EG_BASE + n]

    def u32(self, addr):
        return struct.unpack("<I", self.rom(addr, 4))[0]

    def ram_init(self, ram, n):
        return self.rom(SCATTER_SRC + (ram - SCATTER_RAM), n)

    def ru32(self, ram):
        return struct.unpack("<I", self.ram_init(ram, 4))[0]


def _events(eg, addr, limit=128):
    events = []
    for k in range(limit):
        e = struct.unpack("<4I", eg.rom(addr + 16 * k, 16))
        events.append(e)
        if e[0] == 0x2F4:
            break
    return events


def parse_setup(eg):
    page = struct.unpack("<11I", eg.ram_init(SETUP_PAGE_OBJ, 44))
    assert page[0] == (SETUP_PAGE_ID << 16) | 2, hex(page[0])
    assert page[4] == CB_TABLE_ROM, hex(page[4])
    cb = tuple(eg.u32(CB_TABLE_ROM + 4 * i) for i in range(5))
    assert cb == CB_STOCK, [hex(x) for x in cb]
    meta_addr = page[10]
    assert meta_addr == SETUP_META, hex(meta_addr)
    meta = struct.unpack("<6I", eg.ram_init(meta_addr, 24))
    flags, geom, layout, controls, dispatch, rows = meta
    assert (rows & 0xFFFF, rows >> 16) == (SETUP_ROWS, SETUP_PER_SCREEN)
    ctrl = [struct.unpack("<7I", eg.rom(controls + 28 * r, 28))
            for r in range(SETUP_ROWS)]
    assert all(c[3] == 0 for c in ctrl)
    disp = [eg.u32(dispatch + 4 * r) for r in range(SETUP_ROWS)]
    ev_addr = disp[EVENT_TEMPLATE_ROW]
    events = _events(eg, ev_addr)
    assert events[-1][0] == 0x2F4 and len(events) == 55, len(events)
    enter = [e for e in events if e[0] in ENTER_EVENTS]
    assert len(enter) == len(ENTER_EVENTS), enter
    assert all(e[3] == 653 for e in enter)
    assert all(e[3] != 653 for e in events if e[0] not in ENTER_EVENTS)
    pred254 = [e[2] for e in events if e[0] == 0x254][0]
    assert pred254 == ENTER_PREDICATE_254, hex(pred254)
    return {
        "page": page, "meta": meta, "cb": cb,
        "controls_addr": controls, "dispatch_addr": dispatch,
        "controls": ctrl, "dispatch": disp,
        "event_template_addr": ev_addr, "events": events,
    }


def parse_template(eg):
    """Page 0 all-zero + page 488 template, asserted from EG."""
    page0 = struct.unpack("<11I", eg.ram_init(OWN_PAGE_OBJ, 44))
    assert page0 == (0,) * 11, [hex(x) for x in page0]
    page = struct.unpack("<11I", eg.ram_init(TEMPLATE_PAGE_OBJ, 44))
    assert page[0] == (TEMPLATE_PAGE_ID << 16) | 2, hex(page[0])
    assert page[1] == PARENT_OBJ, hex(page[1])
    assert page[10] == TEMPLATE_META, hex(page[10])
    meta = struct.unpack("<6I", eg.ram_init(TEMPLATE_META, 24))
    assert meta == (TEMPLATE_FLAGS, TEMPLATE_GEOMETRY, TEMPLATE_LAYOUT,
                    TEMPLATE_CONTROLS, TEMPLATE_DISPATCH,
                    (TEMPLATE_ROWS << 16) | TEMPLATE_ROWS), [hex(x) for x in meta]
    geo = struct.unpack("<4I", eg.rom(TEMPLATE_GEOMETRY, 16))
    assert geo[0] == TEMPLATE_ROWS, geo
    geo_rects = {}
    for name, ptr in zip(("box", "label", "value"), geo[1:]):
        geo_rects[name] = [struct.unpack("<4H", eg.rom(ptr + 8 * r, 8))
                           for r in range(TEMPLATE_ROWS)]
    # stock 3-row centring: first box y190, row height 48, pitch 52
    assert geo_rects == {
        "box": [(72, 190, 702, 238), (72, 242, 702, 290),
                (72, 294, 702, 342)],
        "label": [(78, 194, 590, 234), (78, 246, 590, 286),
                  (78, 298, 590, 338)],
        "value": [(596, 194, 672, 234), (596, 246, 672, 286),
                  (596, 298, 672, 338)]}, geo_rects
    layout = [struct.unpack("<8I", eg.rom(TEMPLATE_LAYOUT + 32 * i, 32))
              for i in range(3)]
    assert layout[0] == (TITLE_PLACEHOLDER_ID, 1, 1, 0, 0x0008004E,
                         0x00300272, 1, 0x09AC0000), layout[0]
    assert layout[1] == (0xD43, 4, 0, 0, 0x0004027C, 0x003402CC,
                         0x299, 0x00040000), layout[1]
    assert layout[2] == (0, 0, 0, 0, 0, 0, 1, 1), layout[2]
    ctrl = [struct.unpack("<7I", eg.rom(TEMPLATE_CONTROLS + 28 * r, 28))
            for r in range(TEMPLATE_ROWS)]
    assert all(c[1] == 0xFFFF and c[2] == 0xFFFF and c[3] == 2
               and c[4] == 0x1045 and c[5] == 0 for c in ctrl), ctrl
    disp = [eg.u32(TEMPLATE_DISPATCH + 4 * r)
            for r in range(TEMPLATE_ROWS)]
    row_events = [_events(eg, d, 32) for d in disp]
    for r, events in enumerate(row_events):
        assert len(events) == 16 and events[-1][0] == 0x2F4, (r, events)
        enter = [e for e in events if e[0] in ENTER_EVENTS]
        assert len(enter) == 4, (r, enter)
        assert all(e[1] == NOOP_HANDLER for e in enter), (r, enter)
        assert all(e[3] == 489 + r for e in enter), (r, enter)
        assert all(e[3] in (1, DEST_STAY, 934)
                   for e in events if e[0] not in ENTER_EVENTS), (r, events)
        # rows differ only in enter destination
        stripped = [(e[0], e[1], e[2], 0 if e[0] in ENTER_EVENTS else e[3])
                    for e in events]
        if r == 0:
            base = stripped
        else:
            assert stripped == base, r
    return {"page0": page0, "page": page, "meta": meta, "layout": layout,
            "controls": ctrl, "dispatch": disp, "events": row_events[0],
            "geometry": geo, "geometry_rects": geo_rects}


def own_geometry_rects(template, rows=4):
    """Page-488 rects shifted up OWN_GEO_SHIFT_Y (x/height/pitch kept)."""
    out = {name: [(x1, y1 + OWN_GEO_SHIFT_Y, x2, y2 + OWN_GEO_SHIFT_Y)
                  for x1, y1, x2, y2 in rects]
           for name, rects in template["geometry_rects"].items()}
    assert out["box"][0][1] == 62, out   # Setup first-row box y
    if rows == 4:
        # 4th row (slow): same x/height, pitch 52 below row 2
        for name in out:
            x1, y1, x2, y2 = out[name][-1]
            out[name].append((x1, y1 + 52, x2, y2 + 52))
        assert out["box"][3] == (72, 218, 702, 266), out
    return out


# ---------------------------------------------------------------- TAIL build
def _words_asm(words):
    return "\n".join(f"    .word 0x{w & 0xFFFFFFFF:08x}" for w in words)


def _bytes_asm(data):
    return "\n".join(
        "    .byte " + ", ".join(str(b) for b in data[i:i + 16])
        for i in range(0, len(data), 16))


def _utf16_asm(text):
    data = text.encode("utf-16-le") + b"\0\0"
    if len(data) % 4:
        data += b"\0" * (4 - len(data) % 4)
    return _bytes_asm(data)


def _ascii_asm(text):
    data = text.encode() + b"\0"
    if len(data) % 4:
        data += b"\0" * (4 - len(data) % 4)
    return _bytes_asm(data)


def _movw_movt(reg, val):
    return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
            f"    movt {reg}, #0x{val >> 16:04x}")


def build_tail(setup, template, variant="combined"):
    assert variant in ("combined", "menu"), variant
    own_rows = 3 if variant == "menu" else OWN_ROWS
    row_ids = OWN_ROW_IDS[:own_rows]
    row_label_slots = ROW_LABEL_SLOTS[:own_rows]
    row_value_slots = ROW_VALUE_SLOTS[:own_rows]
    magic_ok = MAGIC_MENU_OK if variant == "menu" else MAGIC_OK
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

    controls_addr = setup["controls_addr"]
    dispatch_addr = setup["dispatch_addr"]
    # firmware slow-shutter API (loader cave); resident_id binding
    # guarantees this package only loads on that firmware
    _slow = json.loads((BUILD / "loader-manifest.json")
                       .read_text())["slow_shutter"]
    # Fixture adaptation: the firmware slow API this retired
    # package was built against (get_ext/set_ext, ext 0..10) no
    # longer exists -- tiers are firmware-static and the host
    # exposes get_enabled/set_enabled.  Point the two calls at
    # the current stubs: the tests only exercise this package's
    # rejection (S=12) and META-stripped legacy load, never its
    # slow row, and get_enabled returning 0/1 is inside the old
    # 0..10 domain the sync code clamps to.
    slow_get_ext = int(_slow["get_enabled"], 16)
    slow_set_ext = int(_slow["set_enabled"], 16)
    assert 0x1002F000 <= slow_get_ext < 0x1002F400, hex(slow_get_ext)
    assert 0x1002F000 <= slow_set_ext < 0x1002F400, hex(slow_set_ext)
    ph = PLACEHOLDERS

    new_row = (LABEL_SLOT, 0xFFFF, 0xFFFF, CONTROL_TYPE,
               CONTROL_FLAGS, VALUE_SLOT, CONTROL_ID)
    controls_words = [0] * (SETUP_ROWS * 7) + list(new_row)
    dispatch_words = [0] * SETUP_ROWS + [ph["event_tbl"]]
    event_words = []
    for ev, handler, pred, dest in setup["events"]:
        if ev in ENTER_EVENTS:
            handler, dest = ph["enter"], DEST_OWN_PAGE
        event_words += [ev, handler, pred, dest]
    cb_words = [ph["cb0"]] + list(setup["cb"][1:])

    own_meta_words = [TEMPLATE_FLAGS, ph["own_geometry"], ph["layout"],
                      ph["own_controls"], ph["own_dispatch"],
                      (own_rows << 16) | own_rows]
    own_rects = own_geometry_rects(template, own_rows)
    own_geometry_words = [own_rows, ph["own_geo_box"],
                          ph["own_geo_label"], ph["own_geo_value"]]

    def rect_words(rects):
        return [w for x1, y1, x2, y2 in rects
                for w in (x1 | y1 << 16, x2 | y2 << 16)]
    own_layout = [list(rec) for rec in template["layout"]]
    own_layout[0][7] = TITLE_WIDGET_ID << 16
    own_layout_words = [w for rec in own_layout for w in rec]
    own_controls_words = []
    for r in range(own_rows):
        own_controls_words += [row_label_slots[r], 0xFFFF, 0xFFFF,
                               OWN_ROW_TYPE, CONTROL_FLAGS,
                               row_value_slots[r], row_ids[r]]
    own_dispatch_words = [ph["own_event0"], ph["own_event1"],
                          ph["own_event2"], ph["own_event3"]][:own_rows]
    own_event_words = []
    enter_handler_ph = (ph["toggle"], ph["cycle"], NOOP_HANDLER,
                        ph["slow"])[:own_rows]
    for r in range(own_rows):
        words = []
        for ev, handler, pred, dest in template["events"]:
            if ev in ENTER_EVENTS:
                handler, dest = enter_handler_ph[r], DEST_STAY
            words += [ev, handler, pred, dest]
        own_event_words.append(words)
    own_cb_words = [ph["own_cb0"], 0, CB2_STOCK, 0, 0]

    def table_addr(reg, off):
        # adr.w range is +-4KiB; tables span more.  Anchor + movw offset
        # (fixed size -> two-pass assembly is stable).
        return (f"    adr.w {reg}, state\n"
                f"    movw r1, #{off}\n"
                f"    add.w {reg}, {reg}, r1")

    slow_handler_asm = f"""slow_handler:
    movw r0, #{MARK_SLOW}
    push.w {{r4, lr}}
    adr.w r4, state
    bl sync_slow
    adds r0, r0, #1
    cmp r0, #11
    bne.w slow_store
    movs r0, #0
slow_store:
    str r0, [r4, #0x34]
    movw r3, #0x{(slow_set_ext | 1) & 0xFFFF:04x}
    movt r3, #0x{(slow_set_ext | 1) >> 16:04x}
    blx r3
    ldr r0, [r4, #0x38]
    adds r0, r0, #1
    str r0, [r4, #0x38]
    bl write_own_slots
    movs r0, #3
    movw r1, #{ROW_VALUE_SLOTS[3]}
    bl binder_invalidate
    bl refresh_now
    movs r0, #0
    pop.w {{r4, pc}}
sync_slow:
    push.w {{r4, lr}}
    adr.w r4, state
    movw r3, #0x{(slow_get_ext | 1) & 0xFFFF:04x}
    movt r3, #0x{(slow_get_ext | 1) >> 16:04x}
    blx r3
    cmp r0, #10
    bls.w sync_slow_ok
    movs r0, #0
sync_slow_ok:
    str r0, [r4, #0x34]
    pop.w {{r4, pc}}
""" if variant == "combined" else f""""""
    write_value_asm = f"""write_value:
    push.w {{r4, lr}}
    bl sync_slow
    cmp r0, #0
    beq.w write_value_switch
    adr.w r1, slow_val_strs
    add.w r0, r1, r0, lsl #3
    movw r1, #{VALUE_SLOT}
    bl write_ascii_slot
    pop.w {{r4, pc}}
write_value_switch:
    movw r1, #{VALUE_SLOT}
    bl write_switch_value
    pop.w {{r4, pc}}
write_slow_value:
    push.w {{lr}}
    bl sync_slow
    adr.w r1, slow_val_strs
    add.w r0, r1, r0, lsl #3
    movw r1, #{ROW_VALUE_SLOTS[3]}
    bl write_ascii_slot
    pop.w {{pc}}
""" if variant == "combined" else f"""write_value:
    push.w {{r4, lr}}
    movw r1, #{VALUE_SLOT}
    bl write_switch_value
    pop.w {{r4, pc}}
"""
    slow_label_asm = f"""    adr.w r0, slow_label_str
    movw r1, #{ROW_LABEL_SLOTS[3]}
    bl write_utf16_slot
""" if variant == "combined" else f""""""
    slow_call_asm = f"""    bl write_slow_value
""" if variant == "combined" else f""""""
    slow_label_str_asm = f"""slow_label_str:
{_utf16_asm(ROW_LABEL_TEXTS[3])}
""" if variant == "combined" else f""""""
    slow_val_strs_asm = f"""slow_val_strs:
{_bytes_asm(b"".join((t.encode() + b"\0").ljust(8, b"\0") for t in ("OFF",) + tuple(f'{n}"' for n in SLOW_SECS)))}
""" if variant == "combined" else f""""""
    own_event3_asm = f"""    .word 0x{MAGIC_OWN_EVENT3:08x}
own_event3:
{_words_asm(own_event_words[3])}
""" if variant == "combined" else f""""""
    init_bad_asm = f"""init_bad:
    movw r0, #0x{MAGIC_ERR & 0xFFFF:04x}
    movt r0, #0x{MAGIC_ERR >> 16:04x}
    str r0, [r4]
    movs r0, #1
    str r0, [r4, #0x10]
    movs r0, #0
    pop.w {{r4, r5, r6, r7, pc}}
""" if variant == "combined" else f"""init_bad:
    movw r7, #0x{OWN_PAGE_OBJ & 0xFFFF:04x}
    movt r7, #0x{OWN_PAGE_OBJ >> 16:04x}
    ldr r0, [r7]
    cmp r0, #2
    beq.w init_already
    movw r7, #0x{SETUP_PAGE_OBJ & 0xFFFF:04x}
    movt r7, #0x{SETUP_PAGE_OBJ >> 16:04x}
    ldr r7, [r7, #0x28]
    movw r1, #0x{SETUP_META & 0xFFFF:04x}
    movt r1, #0x{SETUP_META >> 16:04x}
    cmp r7, r1
    bne.w init_bad_magic
    ldr r0, [r7, #0x14]
    uxth r0, r0
    cmp r0, #37
    beq.w init_already
init_bad_magic:
    movw r0, #0x{MAGIC_MENU_ERR & 0xFFFF:04x}
    movt r0, #0x{MAGIC_MENU_ERR >> 16:04x}
    b.w init_bad_store
init_already:
    movw r0, #0x{MAGIC_MENU_ALREADY & 0xFFFF:04x}
    movt r0, #0x{MAGIC_MENU_ALREADY >> 16:04x}
init_bad_store:
    str r0, [r4]
    movs r0, #1
    str r0, [r4, #0x10]
    movs r0, #0
    pop.w {{r4, r5, r6, r7, pc}}
"""
    def asm_src(off):
        return f"""
    b.w init_entry
    .space {STATE_OFF - 4}
state:
    .space 64
init_entry:
    push.w {{r4, r5, r6, r7, lr}}
    adr.w r4, state
    movw r0, #0x0100
    movt r0, #0x2000
    cmp r0, r4
    bne.w init_bad
    ldr r0, [r4, #4]
    cmp r0, #0
    bne.w init_done
    movw r5, #0x{SETUP_PAGE_OBJ & 0xFFFF:04x}
    movt r5, #0x{SETUP_PAGE_OBJ >> 16:04x}
    ldr r6, [r5, #0x28]
    movw r1, #0x{SETUP_META & 0xFFFF:04x}
    movt r1, #0x{SETUP_META >> 16:04x}
    cmp r6, r1
    bne.w init_bad
    ldr r0, [r5, #0x10]
    movw r1, #0x{CB_TABLE_ROM & 0xFFFF:04x}
    movt r1, #0x{CB_TABLE_ROM >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r6, #0xc]
    movw r1, #0x{controls_addr & 0xFFFF:04x}
    movt r1, #0x{controls_addr >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r6, #0x10]
    movw r1, #0x{dispatch_addr & 0xFFFF:04x}
    movt r1, #0x{dispatch_addr >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r6, #0x14]
    movw r1, #{SETUP_ROWS}
    movt r1, #{SETUP_PER_SCREEN}
    cmp r0, r1
    bne.w init_bad
    movw r7, #0x{OWN_PAGE_OBJ & 0xFFFF:04x}
    movt r7, #0x{OWN_PAGE_OBJ >> 16:04x}
    movs r1, #11
init_page0_loop:
    ldr r0, [r7], #4
    cmp r0, #0
    bne.w init_bad
    subs r1, r1, #1
    bne.w init_page0_loop
    movw r7, #0x{TEMPLATE_PAGE_OBJ & 0xFFFF:04x}
    movt r7, #0x{TEMPLATE_PAGE_OBJ >> 16:04x}
    ldr r0, [r7]
    movw r1, #0x{(TEMPLATE_PAGE_ID << 16 | 2) & 0xFFFF:04x}
    movt r1, #0x{(TEMPLATE_PAGE_ID << 16 | 2) >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r7, [r7, #0x28]
    movw r1, #0x{TEMPLATE_META & 0xFFFF:04x}
    movt r1, #0x{TEMPLATE_META >> 16:04x}
    cmp r7, r1
    bne.w init_bad
    ldr r0, [r7]
    movw r1, #{TEMPLATE_FLAGS}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r7, #4]
    movw r1, #0x{TEMPLATE_GEOMETRY & 0xFFFF:04x}
    movt r1, #0x{TEMPLATE_GEOMETRY >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r7, #8]
    movw r1, #0x{TEMPLATE_LAYOUT & 0xFFFF:04x}
    movt r1, #0x{TEMPLATE_LAYOUT >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r7, #0xc]
    movw r1, #0x{TEMPLATE_CONTROLS & 0xFFFF:04x}
    movt r1, #0x{TEMPLATE_CONTROLS >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r7, #0x10]
    movw r1, #0x{TEMPLATE_DISPATCH & 0xFFFF:04x}
    movt r1, #0x{TEMPLATE_DISPATCH >> 16:04x}
    cmp r0, r1
    bne.w init_bad
    ldr r0, [r7, #0x14]
    movw r1, #{TEMPLATE_ROWS}
    movt r1, #{TEMPLATE_ROWS}
    cmp r0, r1
    bne.w init_bad
    str r6, [r4, #0x14]
    ldr r0, [r6, #0xc]
    str r0, [r4, #0x18]
    ldr r0, [r6, #0x10]
    str r0, [r4, #0x1c]
    ldr r0, [r5, #0x10]
    str r0, [r4, #0x20]
{table_addr("r0", off["controls"])}
    ldr r1, [r6, #0xc]
    movw r2, #{SETUP_ROWS * 28}
    bl memcpy_local
{table_addr("r0", off["dispatch"])}
    ldr r1, [r6, #0x10]
    movw r2, #{SETUP_ROWS * 4}
    bl memcpy_local
    bl write_own_slots
    movw r7, #0x{OWN_PAGE_OBJ & 0xFFFF:04x}
    movt r7, #0x{OWN_PAGE_OBJ >> 16:04x}
{table_addr("r0", off["own_cb"])}
    str r0, [r7, #0x10]
{table_addr("r0", off["own_meta"])}
    str r0, [r7, #0x28]
    movw r0, #0x{PARENT_OBJ & 0xFFFF:04x}
    movt r0, #0x{PARENT_OBJ >> 16:04x}
    str r0, [r7, #4]
    movs r0, #2
    str r0, [r7]
{table_addr("r0", off["cb"])}
    str r0, [r5, #0x10]
{table_addr("r0", off["controls"])}
    str r0, [r6, #0xc]
{table_addr("r0", off["dispatch"])}
    str r0, [r6, #0x10]
    movw r0, #{SETUP_ROWS + 1}
    movt r0, #{SETUP_PER_SCREEN}
    str r0, [r6, #0x14]
    movw r0, #0x{magic_ok & 0xFFFF:04x}
    movt r0, #0x{magic_ok >> 16:04x}
    str r0, [r4]
    movs r0, #1
    str r0, [r4, #4]
init_done:
    movs r0, #1
    pop.w {{r4, r5, r6, r7, pc}}
{init_bad_asm}enter_handler:
    movw r0, #{MARK_ENTER}
    push.w {{r4, lr}}
    adr.w r4, state
    ldr r0, [r4, #0x2c]
    adds r0, r0, #1
    str r0, [r4, #0x2c]
    bl write_own_slots
    movs r0, #0
    pop.w {{r4, pc}}
toggle_handler:
    movw r0, #{MARK_TOGGLE}
    push.w {{r4, lr}}
    adr.w r4, state
    ldr r0, [r4, #8]
    eor.w r0, r0, #1
    str r0, [r4, #8]
    ldr r0, [r4, #0xc]
    adds r0, r0, #1
    str r0, [r4, #0xc]
    bl write_own_slots
    movs r0, #0
    movw r1, #{ROW_VALUE_SLOTS[0]}
    bl binder_invalidate
    bl refresh_now
    movs r0, #0
    pop.w {{r4, pc}}
cycle_handler:
    movw r0, #{MARK_CYCLE}
    push.w {{r4, lr}}
    adr.w r4, state
    ldr r0, [r4, #0x24]
    adds r0, r0, #1
    cmp r0, #3
    bne.w cycle_store
    movs r0, #0
cycle_store:
    str r0, [r4, #0x24]
    ldr r0, [r4, #0x28]
    adds r0, r0, #1
    str r0, [r4, #0x28]
    bl write_own_slots
    movs r0, #1
    movw r1, #{ROW_VALUE_SLOTS[1]}
    bl binder_invalidate
    bl refresh_now
    movs r0, #0
    pop.w {{r4, pc}}
{slow_handler_asm}cb0_wrapper:
    push.w {{r0, r1, r2, r3, r4, lr}}
    bl write_slots
    pop.w {{r0, r1, r2, r3, r4, lr}}
    movw ip, #0x{CB_STOCK[0] & 0xFFFF:04x}
    movt ip, #0x{CB_STOCK[0] >> 16:04x}
    bx ip
own_cb0:
    push.w {{r4, r5, lr}}
    movw r5, #{MARK_OWN_CB0}
    mov r4, r0
    adr.w r5, state
    ldr r0, [r5, #0x30]
    adds r0, r0, #1
    str r0, [r5, #0x30]
    bl write_own_slots
    movw r0, #0x{(SLOT_TABLE + LABEL_SLOT * 12 + 4) & 0xFFFF:04x}
    movt r0, #0x{(SLOT_TABLE + LABEL_SLOT * 12 + 4) >> 16:04x}
    ldr r0, [r0]
    cmp r0, #0
    beq.w own_cb0_done
    cmp r4, #0
    beq.w own_cb0_done
    ldr r1, [r4, #0xc]
    cmp r1, #0
    beq.w own_cb0_done
    movw r0, #{TITLE_WIDGET_ID}
    movw r3, #0x{(FIND_WIDGET | 1) & 0xFFFF:04x}
    movt r3, #0x{(FIND_WIDGET | 1) >> 16:04x}
    blx r3
    cmp r0, #0
    beq.w own_cb0_done
    mov r5, r0
    ldr r0, [r5, #8]
    movw r1, #{LABEL_SLOT}
    cmp r0, r1
    bne.w own_cb0_title
    ldr r0, [r5, #0xc]
    cmp r0, #3
    beq.w own_cb0_done
own_cb0_title:
    movw r0, #{LABEL_SLOT}
    str r0, [r5, #8]
    movs r0, #3
    str r0, [r5, #0xc]
    mov r0, r5
    movw r3, #0x{(TEXT_CACHE_INVALIDATE | 1) & 0xFFFF:04x}
    movt r3, #0x{(TEXT_CACHE_INVALIDATE | 1) >> 16:04x}
    blx r3
    movs r0, #1
    str r0, [r5, #0x44]
    ldr r0, [r5, #0x48]
    cmp r0, #0
    beq.w own_cb0_done
    movs r1, #1
    str r1, [r0, #0x44]
own_cb0_done:
    movs r0, #1
    pop.w {{r4, r5, pc}}
write_slots:
    push.w {{lr}}
    bl write_label
    bl write_value
    pop.w {{pc}}
write_label:
    adr.w r0, label_str
    movw r1, #{LABEL_SLOT}
    b.w write_utf16_slot
{write_value_asm}write_own_slots:
    push.w {{lr}}
    adr.w r0, switch_label_str
    movw r1, #{ROW_LABEL_SLOTS[0]}
    bl write_utf16_slot
    adr.w r0, level_label_str
    movw r1, #{ROW_LABEL_SLOTS[1]}
    bl write_utf16_slot
    adr.w r0, status_label_str
    movw r1, #{ROW_LABEL_SLOTS[2]}
    bl write_utf16_slot
{slow_label_asm}    bl write_label
    movw r1, #{ROW_VALUE_SLOTS[0]}
    bl write_switch_value
    bl write_level_value
    adr.w r0, ready_str
    movw r1, #{ROW_VALUE_SLOTS[2]}
    bl write_ascii_slot
{slow_call_asm}    bl write_value
    pop.w {{pc}}
write_switch_value:
    push.w {{r4, lr}}
    mov r4, r1
    adr.w r0, state
    ldr r0, [r0, #8]
    cmp r0, #0
    beq.w switch_off
    adr.w r0, on_str
    b.w switch_go
switch_off:
    adr.w r0, off_str
switch_go:
    mov r1, r4
    bl write_ascii_slot
    pop.w {{r4, pc}}
write_level_value:
    push.w {{lr}}
    adr.w r0, state
    ldr r0, [r0, #0x24]
    cmp r0, #1
    beq.w level_mid
    cmp r0, #2
    beq.w level_high
    adr.w r0, low_str
    b.w level_go
level_mid:
    adr.w r0, mid_str
    b.w level_go
level_high:
    adr.w r0, high_str
level_go:
    movw r1, #{ROW_VALUE_SLOTS[1]}
    bl write_ascii_slot
    pop.w {{pc}}
write_utf16_slot:
    push.w {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    movw r0, #0x{SLOT_TABLE & 0xFFFF:04x}
    movt r0, #0x{SLOT_TABLE >> 16:04x}
    mov r2, r5
    lsls r2, r2, #2
    add.w r2, r2, r5, lsl #3
    add.w r0, r0, r2
    ldr r0, [r0, #4]
    cmp r0, #0
    beq.w write_utf16_done
    mov r0, r4
    mov r1, r5
    movs r2, #{STYLE_LABEL}
    movw r3, #0x{(UTF16_SLOT_WRITER | 1) & 0xFFFF:04x}
    movt r3, #0x{(UTF16_SLOT_WRITER | 1) >> 16:04x}
    blx r3
    movw r0, #0x{FONT_BYTE_ADDR & 0xFFFF:04x}
    movt r0, #0x{FONT_BYTE_ADDR >> 16:04x}
    movs r1, #{FONT_BYTE_ZH}
    strb r1, [r0]
write_utf16_done:
    pop.w {{r4, r5, pc}}
write_ascii_slot:
    push.w {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    movw r0, #0x{SLOT_TABLE & 0xFFFF:04x}
    movt r0, #0x{SLOT_TABLE >> 16:04x}
    mov r2, r5
    lsls r2, r2, #2
    add.w r2, r2, r5, lsl #3
    add.w r0, r0, r2
    ldr r0, [r0, #4]
    cmp r0, #0
    beq.w write_ascii_done
    mov r0, r4
    mov r1, r5
    movs r2, #{STYLE_VALUE}
    movw r3, #0x{(ASCII_SLOT_WRITER | 1) & 0xFFFF:04x}
    movt r3, #0x{(ASCII_SLOT_WRITER | 1) >> 16:04x}
    blx r3
write_ascii_done:
    pop.w {{r4, r5, pc}}
binder_invalidate:
    push.w {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    movw r0, #0x{OWN_PAGE_OBJ & 0xFFFF:04x}
    movt r0, #0x{OWN_PAGE_OBJ >> 16:04x}
    ldr r0, [r0, #0x24]
    cmp r0, #0
    beq.w binder_done
    mov r1, r4
    movs r2, #0
    movw r3, #0x{(GET_WIDGET | 1) & 0xFFFF:04x}
    movt r3, #0x{(GET_WIDGET | 1) >> 16:04x}
    blx r3
    cmp r0, #0
    beq.w binder_done
    mov r1, r5
    movw r3, #0x{(BINDER | 1) & 0xFFFF:04x}
    movt r3, #0x{(BINDER | 1) >> 16:04x}
    blx r3
binder_done:
    pop.w {{r4, r5, pc}}
refresh_now:
    movs r0, #0
    movw r3, #0x{(REFRESH | 1) & 0xFFFF:04x}
    movt r3, #0x{(REFRESH | 1) >> 16:04x}
    bx r3
memcpy_local:
    cmp r2, #0
    beq.w memcpy_done
memcpy_loop:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, r2, #1
    bne.w memcpy_loop
memcpy_done:
    bx lr
    .word 0x{MAGIC_CODE_END:08x}
label_str:
{_utf16_asm(LABEL_TEXT)}
switch_label_str:
{_utf16_asm(ROW_LABEL_TEXTS[0])}
level_label_str:
{_utf16_asm(ROW_LABEL_TEXTS[1])}
status_label_str:
{_utf16_asm(ROW_LABEL_TEXTS[2])}
{slow_label_str_asm}off_str:
{_ascii_asm("OFF")}
on_str:
{_ascii_asm("ON")}
low_str:
{_ascii_asm(LEVEL_TEXTS[0])}
mid_str:
{_ascii_asm(LEVEL_TEXTS[1])}
high_str:
{_ascii_asm(LEVEL_TEXTS[2])}
ready_str:
{_ascii_asm("READY")}
{slow_val_strs_asm}tables_anchor:
    .balign 4
    .word 0x{MAGIC_CONTROLS:08x}
controls_tbl:
{_words_asm(controls_words)}
    .word 0x{MAGIC_DISPATCH:08x}
dispatch_tbl:
{_words_asm(dispatch_words)}
    .word 0x{MAGIC_EVENT:08x}
event_tbl:
{_words_asm(event_words)}
    .word 0x{MAGIC_CB:08x}
cb_tbl:
{_words_asm(cb_words)}
    .word 0x{MAGIC_OWN_META:08x}
own_meta:
{_words_asm(own_meta_words)}
    .word 0x{MAGIC_OWN_LAYOUT:08x}
own_layout:
{_words_asm(own_layout_words)}
    .word 0x{MAGIC_OWN_CONTROLS:08x}
own_controls:
{_words_asm(own_controls_words)}
    .word 0x{MAGIC_OWN_DISPATCH:08x}
own_dispatch:
{_words_asm(own_dispatch_words)}
    .word 0x{MAGIC_OWN_EVENT0:08x}
own_event0:
{_words_asm(own_event_words[0])}
    .word 0x{MAGIC_OWN_EVENT1:08x}
own_event1:
{_words_asm(own_event_words[1])}
    .word 0x{MAGIC_OWN_EVENT2:08x}
own_event2:
{_words_asm(own_event_words[2])}
{own_event3_asm}    .word 0x{MAGIC_OWN_CB:08x}
own_cb_tbl:
{_words_asm(own_cb_words)}
    .word 0x{MAGIC_OWN_GEOMETRY:08x}
own_geometry:
{_words_asm(own_geometry_words)}
    .word 0x{MAGIC_OWN_GEO_BOX:08x}
own_geo_box:
{_words_asm(rect_words(own_rects["box"]))}
    .word 0x{MAGIC_OWN_GEO_LABEL:08x}
own_geo_label:
{_words_asm(rect_words(own_rects["label"]))}
    .word 0x{MAGIC_OWN_GEO_VALUE:08x}
own_geo_value:
{_words_asm(rect_words(own_rects["value"]))}
"""

    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)

    def assemble(off):
        code, _ = ks.asm(asm_src(off), addr=LINK_BASE)
        tail = bytearray(code)
        while len(tail) % 4:
            tail.append(0)
        return tail

    def find_word(tail, val):
        pat = struct.pack("<I", val)
        offs, s = [], 0
        while True:
            j = bytes(tail).find(pat, s)
            if j < 0:
                return offs
            offs.append(j)
            s = j + 1

    def locate(tail):
        sym = {"state": STATE_OFF, "tail_len": len(tail)}
        for name, magic in [x for x in (
                ("code_end", MAGIC_CODE_END),
                ("controls_tbl", MAGIC_CONTROLS),
                ("dispatch_tbl", MAGIC_DISPATCH),
                ("event_tbl", MAGIC_EVENT), ("cb_tbl", MAGIC_CB),
                ("own_meta", MAGIC_OWN_META),
                ("own_layout", MAGIC_OWN_LAYOUT),
                ("own_controls", MAGIC_OWN_CONTROLS),
                ("own_dispatch", MAGIC_OWN_DISPATCH),
                ("own_event0", MAGIC_OWN_EVENT0),
                ("own_event1", MAGIC_OWN_EVENT1),
                ("own_event2", MAGIC_OWN_EVENT2),
                ("own_event3", MAGIC_OWN_EVENT3),
                ("own_cb_tbl", MAGIC_OWN_CB),
                ("own_geometry", MAGIC_OWN_GEOMETRY),
                ("own_geo_box", MAGIC_OWN_GEO_BOX),
                ("own_geo_label", MAGIC_OWN_GEO_LABEL),
                ("own_geo_value", MAGIC_OWN_GEO_VALUE))
                if variant == "combined" or x[0] != "own_event3"]:
            offs = find_word(tail, magic)
            assert len(offs) == 1, (name, offs)
            sym[name] = offs[0] + 4
        sym["anchor"] = sym["controls_tbl"] - 4
        for name, marker_asm in [x for x in (
                ("enter_handler",
                 f"movw r0, #{MARK_ENTER}\npush.w {{r4, lr}}\n"),
                ("toggle_handler",
                 f"movw r0, #{MARK_TOGGLE}\npush.w {{r4, lr}}\n"),
                ("cycle_handler",
                 f"movw r0, #{MARK_CYCLE}\npush.w {{r4, lr}}\n"),
                ("slow_handler",
                 f"movw r0, #{MARK_SLOW}\npush.w {{r4, lr}}\n"),
                ("own_cb0",
                 f"push.w {{r4, r5, lr}}\nmovw r5, #{MARK_OWN_CB0}\n"),
                ("cb0_wrapper", "push.w {r0, r1, r2, r3, r4, lr}\n"))
                if variant == "combined" or x[0] != "slow_handler"]:
            marker, _ = ks.asm(marker_asm, addr=LINK_BASE)
            assert bytes(tail).count(bytes(marker)) == 1, name
            sym[name] = bytes(tail).find(bytes(marker))
            assert 0 < sym[name] < sym["code_end"], name
        return sym

    # two-pass: table offsets from anchor (movw imm, size-stable)
    off0 = {"controls": 0, "dispatch": 0, "cb": 0,
            "own_meta": 0, "own_cb": 0}
    sym1 = locate(assemble(off0))
    off = {"controls": sym1["controls_tbl"] - STATE_OFF,
           "dispatch": sym1["dispatch_tbl"] - STATE_OFF,
           "cb": sym1["cb_tbl"] - STATE_OFF,
           "own_meta": sym1["own_meta"] - STATE_OFF,
           "own_cb": sym1["own_cb_tbl"] - STATE_OFF}
    assert all(0 <= v < 0x10000 for v in off.values()), off
    tail = assemble(off)
    symbols = locate(tail)
    assert symbols == sym1, (symbols, sym1)

    relocs = []
    # placeholder -> (target symbol, thumb bit, expected count)
    fill = {
        "event_tbl": ("event_tbl", 0, 1),
        "enter": ("enter_handler", 1, len(ENTER_EVENTS)),
        "cb0": ("cb0_wrapper", 1, 1),
        "layout": ("own_layout", 0, 1),
        "own_controls": ("own_controls", 0, 1),
        "own_dispatch": ("own_dispatch", 0, 1),
        "own_event0": ("own_event0", 0, 1),
        "own_event1": ("own_event1", 0, 1),
        "own_event2": ("own_event2", 0, 1),
        "own_event3": ("own_event3", 0, 1),
        "slow": ("slow_handler", 1, len(ENTER_EVENTS)),
        "toggle": ("toggle_handler", 1, len(ENTER_EVENTS)),
        "cycle": ("cycle_handler", 1, len(ENTER_EVENTS)),
        "own_cb0": ("own_cb0", 1, 1),
        "own_geometry": ("own_geometry", 0, 1),
        "own_geo_box": ("own_geo_box", 0, 1),
        "own_geo_label": ("own_geo_label", 0, 1),
        "own_geo_value": ("own_geo_value", 0, 1),
    }
    if variant == "menu":
        fill.pop("own_event3"); fill.pop("slow")
    for name, (target, thumb, count) in fill.items():
        offs = find_word(tail, ph[name])
        assert len(offs) == count, (name, offs)
        for o in offs:
            struct.pack_into("<I", tail, o,
                             LINK_BASE + symbols[target] | thumb)
            relocs.append(o)
    # INIT movt r0,#0x2000 cross-check (MOVT reloc, loader type 1)
    movt, _ = ks.asm("movt r0, #0x2000\n", addr=LINK_BASE)
    movt_offs, s = [], 0
    while True:
        j = bytes(tail).find(bytes(movt), s)
        if j < 0:
            break
        movt_offs.append(j)
        s = j + 1
    assert len(movt_offs) == 1, movt_offs
    relocs.append((1 << 28) | movt_offs[0])

    # capstone branch assertion over the code region only (strings and
    # tables excluded via MAGIC_CODE_END): wide branches, in-TAIL targets.
    md = Cs(CS_ARCH_ARM, KS_MODE_THUMB)
    code_end = LINK_BASE + symbols["code_end"] - 4
    for insn in md.disasm(bytes(tail[:symbols["code_end"] - 4]),
                          LINK_BASE):
        if insn.mnemonic.startswith("b") and insn.mnemonic not in (
                "bl", "blx", "bx", "bic"):
            assert insn.size == 4, \
                f"short branch {insn.address:#x} {insn.mnemonic}"
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert LINK_BASE <= tgt < code_end, \
                f"tail branch -> {tgt:#x} from {insn.address:#x}"
        if insn.mnemonic == "bl":
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert LINK_BASE <= tgt < code_end, \
                f"tail bl -> {tgt:#x} from {insn.address:#x}"
        if insn.mnemonic in ("cbz", "cbnz"):
            raise AssertionError(f"cbz/cbnz in tail at {insn.address:#x}")
    for _k in ("controls_tbl", "dispatch_tbl", "event_tbl", "cb_tbl",
               "own_meta", "own_layout", "own_controls", "own_dispatch",
               "own_event0", "own_event1", "own_event2", "own_event3",
               "own_cb_tbl", "own_geometry", "own_geo_box",
               "own_geo_label", "own_geo_value"):
        if variant == "menu" and _k == "own_event3":
            continue
        assert symbols[_k] % 4 == 0, (_k, hex(symbols[_k]))
    assert len(tail) < 0x10000, len(tail)
    return bytes(tail), sorted(relocs), 0, symbols


def pack(resident_id, setup, template, variant="combined"):
    tail, relocs, init_off, symbols = build_tail(setup, template,
                                                 variant)
    sections = b""

    def section(stype, payload):
        pad = (-len(payload)) % 4
        return struct.pack("<HHI", stype, 1, len(payload) + pad) + \
            payload + b"\0" * pad

    sections += section(1, tail)
    sections += section(2, struct.pack("<I", len(relocs)) +
                        b"".join(struct.pack("<I", r) for r in relocs))
    sections += section(3, struct.pack("<I", 0))   # EDITS: none
    sections += section(4, struct.pack("<II", 1, init_off))
    if variant == "menu":
        sections += meta_section(PKG_MENU, 1, "MENU", res=MENU_RES)
    else:
        sections += meta_section(PKG_WL3, 1, "WL3", res=WL3_RES)
    header = struct.pack("<4sIIIII", b"Z6LP", 1, resident_id,
                         LINK_BASE, len(sections),
                         binascii.crc32(sections) & 0xFFFFFFFF)
    return header + sections, symbols, tail, relocs
