"""Shared build machinery for the Z6 feature packages.

Every package is one loader ``*.PATCH``: a 24-byte header plus
TAIL / RELOCS / EDITS (empty) / INIT / META sections (format in
``../../loader/AGENTS.md``; META itself comes from the loader's
``meta_section``).  Package code is hand-written Thumb assembly
embedded in Python, assembled with Keystone at ``LINK_BASE`` and
relocated by the loader at load time; host API addresses are read
from the loader build's ``loader-manifest.json`` at build time,
never hard-coded here.

This module holds only what the packages share: stock
file-service addresses, menu/HUD label tables with build-time
glyph and width checks, the common INIT skeleton (register one
menu row, then run the package's own enable code), assembly,
relocation discovery with its assertions, and packing.

Glyph checks read the user's own stock Z6 C 3.80 EG
(``$Z6_STOCK_EG``, set by the CLI from ``--stock-eg``): no
firmware ships in this repository.  Chinese labels are checked
against the *extended* Simplified font 2 of the release
firmware, so packages built here must only ship against that
firmware (the resident fingerprint in the header enforces it);
against a stock-font EG several characters would be boxes.
"""
import binascii
import json
import os
import struct
import sys
from pathlib import Path

COMMON_DIR = Path(__file__).resolve().parent
PACKAGES_DIR = COMMON_DIR.parent
LOADER_SRC = PACKAGES_DIR.parent / "loader" / "src"
sys.path.insert(0, str(LOADER_SRC))
from meta_section import meta_section  # noqa: E402

LINK_BASE = 0x20000000
STATE_OFF = 0x100
CLOCK_NOW = 0x101F6EB2          # writes 8B ts, ms at +4
# FILESVC sync RPC + heap
F_OPEN, F_CLOSE, F_READ = 0x1027DB32, 0x1027DB5C, 0x1027DBA8
F_WRITE, F_LSEEK = 0x1027DBD8, 0x1027DC06
F_SCANDIR = 0x1027DE54  # op24 (path, attr_mask, cb|1)
F_MALLOC = 0x10164A44


def _stock_eg_bytes():
    p = os.environ.get("Z6_STOCK_EG")
    if not p:
        raise SystemExit(
            "stock Z6 C 3.80 EG required for the glyph checks: "
            "pass --stock-eg PATH or set Z6_STOCK_EG "
            "(eg1620_038000.bi extracted from your own "
            "Z_6_0380.bin; no firmware is bundled here)")
    return Path(p).read_bytes()


def _udiv(rd, rn, rm):
    """udiv rd, rn, rm as .byte (keystone lacks udiv)."""
    hw1 = 0xFBB0 | rn
    hw2 = 0xF0F0 | (rd << 8) | rm
    b = hw1.to_bytes(2, "little") + hw2.to_bytes(2, "little")
    return "    .byte " + ", ".join(str(x) for x in b) + \
        f"  @ udiv r{rd}, r{rn}, r{rm}\n"


def _utf16_asm(text):
    data = text.encode("utf-16-le") + b"\0\0"
    data += b"\0" * ((-len(data)) % 4)
    return "    .byte " + ", ".join(str(b) for b in data)


# Language labels: only Simplified Chinese is ours.  Every
# row/subpage/choice-title label is a {zh-CN, en} UTF-16 pointer
# table (desc flags bit1; choice title always a table).  The menu
# host selects by the stock language getter: 26 = Simplified,
# font 2; every other value (Traditional, Japanese, English, ...)
# falls back to English, font 19 (stock Latin).  English is
# printable ASCII only.  Values are ASCII ON/OFF/%/ratio/type in
# every language.  Simplified glyph coverage is asserted below
# against the EXTENDED font 2 (stock EG coverage map, font 2 file
# offset 0x6c7b0f, plus every GB2312 level-1 hanzi, printable
# ASCII char and the loader's own Noto table -- exactly what the
# loader's font tail adds).  Each
# package checks its own labels with check_labels().

def _font_coverage(off):
    import struct as _st
    data = _stock_eg_bytes()
    sec, _ln = _st.unpack_from("<HI", data, off + 0x40)
    cur = off + 0x40 + 6 + 5 * (sec - 1)
    cnt, = _st.unpack_from("<H", data, cur)
    cov = set()
    for first, _g, run in _st.iter_unpack(
            "<3H", data[cur + 2:cur + 2 + cnt * 6]):
        cov.update(range(first, first + run))
    return cov


_FONT2 = _font_coverage(0x6C7B0F)   # Simplified, stock
# Extended Simplified font 2 (the loader's font tail):
# stock code points plus GB2312 level-1
# (rows 0xB0..0xD7, row 0xD7 ends 0xF9 -- same
# construction as loader build_font_tail.py) plus printable
# ASCII plus the loader's own Noto table, read from that
# table itself so the two cannot drift apart (currently
# only 阱 U+9631, GB2312 level 2, for 陷阱对焦).
# 扩/展/肩/倒/摇/杆/阱 are in this set only.
_FONT2_OWN = {ord(c) for c in json.loads(
    (PACKAGES_DIR.parent / "loader" / "third_party"
     / "noto_cjk_sc_extra_glyphs_font2.json")
    .read_text(encoding="utf-8"))["fonts"]["2"]}
_FONT2_EXT = _FONT2 | {
    ord(bytes((lead, trail)).decode("gb2312"))
    for lead in range(0xB0, 0xD8)
    for trail in range(0xA1, 0xFA if lead == 0xD7 else 0xFF)
} | set(range(0x20, 0x7F)) | _FONT2_OWN
assert not {ord(c) for c in "扩展肩倒摇杆阱"} & _FONT2
assert {ord(c) for c in "扩展肩倒摇杆陷阱对焦"} <= _FONT2_EXT


def _check_label(texts):
    cn, en = texts
    for ch in cn:
        assert ord(ch) in _FONT2_EXT, ("cn glyph", cn, ch)
    for ch in en:
        assert 0x20 <= ord(ch) < 0x7F, ("en ascii", en, ch)
    assert len(en) <= 24, ("en slot len", en)



# Title + choice-option UTF-16 texts (style 111): shown in
# CN (font2) and EN (font19) alike, so non-ASCII (x sign)
# must exist in font 2; ASCII is fine in both.  ASCII
# values via the style-2 slot (ON/OFF, %, ratios, <n>?)
# are not style-111 text and are not checked here.
for _text in ("Z6++", "1", "2", "3", "4", "5",
              "50%", "75%", "100%", "150%", "200%",
              "21:9", "65:25", "4:3", "2.35:1",
              "2×2", "3×3", "4×4", "0.618",
              "8", "16", "3s", "5s", "7s", "10s",
              "0s", "1s", "2s", "5s"):
    for _ch in _text:
        assert ord(_ch) in _FONT2, ("option glyph", _text, _ch)


def _label_table_asm(name, texts):
    """name: .word cn,en (ABS32 relocs) + UTF-16 strings."""
    _check_label(texts)
    out = f"    .balign 4\n{name}:\n    .word {name}_cn, {name}_en\n"
    for suffix, text in zip(("cn", "en"), texts):
        out += f"{name}_{suffix}:\n{_utf16_asm(text)}\n"
    return out + "    .balign 4\n"


def check_labels(config, labels=()):
    """Glyph/ASCII/length checks for one package's labels."""
    _check_label(config["label"])
    for texts in labels:
        _check_label(texts)


# HUD geometry (API v2 round, loader hud_host; host is now
# hud_version 4): no fixed firmware rect.  At the default
# 36px tier the host measures the rendered language (ASCII
# unit 20,
# non-ASCII 38, sum - 2 trailing tracking + 24 padding;
# the host's measured metrics), w in the desc is a
# minimum only, and any supplied language whose auto width
# exceeds the 720 screen is rejected whole (ERR_BAD).
# Packages keep a build-time check against that API limit
# so an over-wide text fails here, not on camera.  This
# check does not vary by font tier: large-tier (44px) text
# can pass here and still be rejected by the host.  Digit
# templates keep their length, so template width is final.
HUD_AUTO_WIDTH_MAX = 720


def _hud_text_width(text):
    if not text:
        return 0
    return sum(20 if ord(c) < 0x80 else 38
               for c in text) - 2


def _hud_auto_width(text):
    # host hud_measure: step sum + 22 (= text - 2 + 24)
    return _hud_text_width(text) + 24 if text else 22


def _check_hud_widths(hud_texts):
    """All texts at once, so a failure lists every
    offender instead of dying on the first."""
    bad = [(i, lang, t, _hud_auto_width(t))
           for i, pair in enumerate(hud_texts)
           for lang, t in zip(("zh", "en"), pair)
           if _hud_auto_width(t) > HUD_AUTO_WIDTH_MAX]
    assert not bad, (
        f"HUD auto widths over the {HUD_AUTO_WIDTH_MAX} "
        f"API limit (index, lang, text, auto): {bad}")


def _hud_table_asm(name, texts):
    """HUD {zh,en} table: en may be 32 chars (ASCII slot
    path; Z7II "Calibration capture failed" is 26), zh
    glyph-checked in extended font 2 and <= 24 units."""
    cn, en = texts
    for ch in cn:
        assert ord(ch) in _FONT2_EXT, ("hud cn glyph", cn, ch)
    assert len(cn) <= 24, ("hud cn len", cn)
    for ch in en:
        assert 0x20 <= ord(ch) < 0x7F, ("hud en ascii", en, ch)
    assert len(en) <= 32, ("hud en len", en)
    for _t in texts:
        assert _hud_auto_width(_t) <= HUD_AUTO_WIDTH_MAX, (
            "hud auto width over API limit", _t,
            _hud_auto_width(_t), HUD_AUTO_WIDTH_MAX)
    out = f"    .balign 4\n{name}:\n    .word {name}_cn, {name}_en\n"
    for suffix, text in zip(("cn", "en"), texts):
        out += f"{name}_{suffix}:\n{_utf16_asm(text)}\n"
    return out + "    .balign 4\n"


def _ascii_asm(text):
    data = text.encode() + b"\0"
    data += b"\0" * ((-len(data)) % 4)
    return "    .byte " + ", ".join(str(b) for b in data)


def desc_helpers(register_sub):
    """(sub_desc, choice_desc) assembly emitters bound to the
    menu host's register_sub address.  sub_desc builds and
    registers one 32-byte sub-page row descriptor in state;
    choice_desc builds one 32-byte choice-list descriptor
    (opened later via choice_open).  Both assume r4 = state."""

    def sub_desc(off, order, label, value, action, flags=0):
        return f"""
    add.w r5, r4, #{off:#x}
    movw r0, #32
    movt r0, #1
    str r0, [r5]
    movw r0, #{order}
    strh r0, [r5, #4]
    movw r0, #{flags | 2}
    strh r0, [r5, #6]
    adr.w r0, {label}
    str r0, [r5, #8]
    adr.w r0, {value}
    adds r0, #1
    str r0, [r5, #12]
    adr.w r0, {action}
    adds r0, #1
    str r0, [r5, #16]
    movs r0, #0
    str r0, [r5, #20]
    str r4, [r5, #24]
    str r0, [r5, #28]
    mov r0, r5
    movw r3, #0x{(register_sub | 1) & 0xFFFF:04x}
    movt r3, #0x{(register_sub | 1) >> 16:04x}
    blx r3
"""
    def choice_desc(off, title, count, label, current, setf,
                    preview):
        return f"""
    add.w r5, r4, #{off:#x}
    movw r0, #32
    movt r0, #1
    str r0, [r5]
    adr.w r0, {title}
    str r0, [r5, #4]
    adr.w r0, {count}
    adds r0, #1
    str r0, [r5, #8]
    adr.w r0, {label}
    adds r0, #1
    str r0, [r5, #12]
    adr.w r0, {current}
    adds r0, #1
    str r0, [r5, #16]
    adr.w r0, {setf}
    adds r0, #1
    str r0, [r5, #20]
    adr.w r0, {preview}
    adds r0, #1
    str r0, [r5, #24]
    str r4, [r5, #28]
"""
    return sub_desc, choice_desc


def build_tail(cfg, man, fns, enable_asm, state_size,
               label_tables, extra_relocs=None):
    """Assemble one package TAIL.

    ``fns`` is the package's own Thumb assembly (value_fn,
    action_fn, summary_fn unless cfg["summary"] is False, and
    everything they call); ``enable_asm`` runs in INIT after the
    main menu row registered successfully (sub-pages, config
    read, handler registration).  ``label_tables`` is the exact
    number of {zh,en} pointer tables in the tail -- asserted, so
    a data coincidence can never be silently relocated.
    ``extra_relocs(tail)`` may add package-specific relocations.
    Returns (tail, relocs, init_offset).
    """
    kind = cfg["name"]
    register = int(man["menu_host"]["register"], 16)
    asm = f"""
    b.w init_entry
    .space {STATE_OFF - 4}
state:
    .space {state_size}
init_entry:
    push.w {{r4, r5, lr}}
    adr.w r4, state
    movw r0, #0x0100
    movt r0, #0x2000
    cmp r0, r4
    bne.w init_bad
    ldr r0, [r4, #4]
    cmp r0, #0
    bne.w init_done
    add.w r5, r4, #0x40
    movw r0, #32
    movt r0, #1
    str r0, [r5]
    movw r0, #{cfg["order_key"]}
    strh r0, [r5, #4]
    movw r0, #{cfg.get("flags", 0)}
    strh r0, [r5, #6]
    adr.w r0, label_str
    str r0, [r5, #8]
    adr.w r0, value_fn
    adds r0, #1
    str r0, [r5, #12]
    adr.w r0, action_fn
    adds r0, #1
    str r0, [r5, #16]
{"    movs r0, #0" if not cfg.get("summary", True) else
 "    adr.w r0, summary_fn\n    adds r0, #1"}
    str r0, [r5, #20]
    str r4, [r5, #24]
    movw r0, #{cfg["summary_prio"]}
    str r0, [r5, #28]
    mov r0, r5
    movw r3, #0x{(register | 1) & 0xFFFF:04x}
    movt r3, #0x{(register | 1) >> 16:04x}
    blx r3
    str r0, [r4, #8]
    cmp r0, #0
    beq.w init_ok
    cmp r0, #1
    beq.w init_full
    movw r0, #0x{cfg["magic_bad"] & 0xFFFF:04x}
    movt r0, #0x{cfg["magic_bad"] >> 16:04x}
    b.w init_store
init_full:
    movw r0, #0x{cfg["magic_full"] & 0xFFFF:04x}
    movt r0, #0x{cfg["magic_full"] >> 16:04x}
    b.w init_store
init_ok:
{enable_asm}    movw r0, #0x{cfg["magic_ok"] & 0xFFFF:04x}
    movt r0, #0x{cfg["magic_ok"] >> 16:04x}
init_store:
    str r0, [r4]
    movs r0, #1
    str r0, [r4, #4]
init_done:
    movs r0, #1
    pop.w {{r4, r5, pc}}
init_bad:
    movw r0, #0x{cfg["magic_bad"] & 0xFFFF:04x}
    movt r0, #0x{cfg["magic_bad"] >> 16:04x}
    str r0, [r4]
    movs r0, #0
    pop.w {{r4, r5, pc}}
{_label_table_asm("label_str", cfg["label"])}
{fns}"""
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    code, _ = ks.asm(asm, addr=LINK_BASE)
    tail = bytearray(code)
    while len(tail) % 4:
        tail.append(0)
    movt, _ = ks.asm("movt r0, #0x2000\n", addr=LINK_BASE)
    offs, s = [], 0
    while True:
        j = bytes(tail).find(bytes(movt), s)
        if j < 0:
            break
        offs.append(j)
        s = j + 1
    assert len(offs) == 1, offs
    relocs = [(1 << 28) | offs[0]]
    # label-table pointers (.word cn/en at LINK_BASE+off)
    # need ABS32 (type 0) relocs.  Tables are consecutive
    # word pairs pointing just past themselves; singleton
    # LINK-range words elsewhere are data coincidences
    # (e.g. UTF-16 "* 50%" labels) and must NOT be relocated.
    # 0x5049584C is PIXEL's literal-pool marker word: the
    # word after it is relocated via extra_relocs instead.
    _abs = [i for i in range(0, len(tail) - 3, 4)
            if LINK_BASE < struct.unpack_from("<I", tail, i)[0]
            < LINK_BASE + len(tail)]
    _abs = [i for i in _abs
            if not (i >= 4 and struct.unpack_from(
                "<I", tail, i - 4)[0] == 0x5049584C)
            and (i + 4 in _abs or i - 4 in _abs)
            and i < struct.unpack_from("<I", tail, i)[0] \
            - LINK_BASE < i + 128]
    assert len(_abs) == label_tables * 2, (kind, len(_abs), _abs)
    relocs += _abs
    if extra_relocs is not None:
        relocs += extra_relocs(bytes(tail))
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(bytes(tail), LINK_BASE):
        if insn.mnemonic == "udf":
            break               # data tables follow (SOUND strings)
        if insn.mnemonic.startswith("b") and insn.mnemonic not in (
                "bl", "blx", "bx", "bic", "bic.w", "bics",
                "bfc", "bfi"):  # bics/bfc/bfi are not branches
            assert insn.size == 4, f"short branch {insn.address:#x} {insn.mnemonic} {insn.op_str}"
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert LINK_BASE <= tgt < LINK_BASE + len(tail), hex(tgt)
        if insn.mnemonic in ("cbz", "cbnz"):
            # v32: clang cal blob emits cbz; PC-relative,
            # relocation-safe, target must stay in tail
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert LINK_BASE <= tgt < LINK_BASE + len(tail), hex(tgt)
        if insn.mnemonic == "adr.w":
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert LINK_BASE <= tgt < LINK_BASE + len(tail), \
                f"adr.w out of tail {insn.address:#x}->{tgt:#x}"
    # adr.w range guard (2026-12-15): keystone silently
    # wraps out-of-range adr.w; verify every pc-relative
    # addw/subw in code lands exactly on a label.
    import re as _re
    _labels = _re.findall(r"^([A-Za-z_]\w*):", asm, _re.M)
    _tagged, _ = ks.asm(asm + "\n.word " + ",".join(_labels)
                        + "\n", addr=LINK_BASE)
    _tagged = bytes(_tagged)
    assert _tagged[:len(code)] == bytes(code), kind
    _laddrs = dict(zip(_labels, struct.unpack(
        f"<{len(_labels)}I",
        _tagged[len(_tagged) - 4 * len(_labels):])))
    _data = []
    for _a, _b in (("snd_val_strs", "snd_code_start"),):
        if _a in _laddrs:
            _data.append((_laddrs[_a],
                          _laddrs[_b] if _b else
                          LINK_BASE + len(tail)))
    for insn in md.disasm(bytes(tail), LINK_BASE):
        if any(a <= insn.address < b for a, b in _data):
            continue
        if insn.mnemonic in ("addw", "subw") \
                and "pc" in insn.op_str:
            _imm = int(insn.op_str.split("#")[-1], 16)
            _tgt = ((insn.address + 4) & ~3) + (
                -_imm if insn.mnemonic == "subw" else _imm)
            assert _tgt in _laddrs.values(), (
                kind, hex(insn.address), hex(_tgt))
    return bytes(tail), relocs, 0


def pack(cfg, tail, relocs, init_off, resident_id):
    """Wrap a TAIL in the loader package format (no EDITS: the
    firmware hosts own every hook; packages only register)."""
    sections = b""

    def section(stype, payload):
        pad = (-len(payload)) % 4
        return struct.pack("<HHI", stype, 1, len(payload) + pad) + \
            payload + b"\0" * pad

    sections += section(1, tail)
    sections += section(2, struct.pack("<I", len(relocs)) +
                        b"".join(struct.pack("<I", r) for r in relocs))
    sections += section(3, struct.pack("<I", 0))
    sections += section(4, struct.pack("<II", 1, init_off))
    sections += meta_section(
        cfg["pkg"], cfg["version"], cfg["name"], flags=0,
        res=())
    header = struct.pack("<4sIIIII", b"Z6LP", 1, resident_id,
                         LINK_BASE, len(sections),
                         binascii.crc32(sections) & 0xFFFFFFFF)
    return header + sections, tail
