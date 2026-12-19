#!/usr/bin/env python3
"""Pack the loader test fixtures (sample SAMP package + bad packages).

Format (design.md, after Z30 card.py):
  header 24B: magic 'Z6LP', format=1, resident_id, link_base,
              body_len, body_crc32
  sections: type u16, flags u16 (bit0 REQUIRED), len u32, payload
            1 TAIL / 2 RELOCS / 3 EDITS / 4 INIT
  RELOCS payload: count u32, entries (type<<28)|offset
                  type0 ABS32, type1 MOVT
  EDITS payload: count u32, per edit addr u32, len u16, nreloc u16,
                 expected, replacement, pad4, relocs[nreloc]
  INIT payload: count u32, tail offsets u32

Features in the sample package: none via EDITS (0 edits) -- zebra
is statically baked into the loader EG (video limit
stays stock 29:59; 60-min feature dropped 2026-12-15)
(build_loader.py STATIC_PATCHES, user decisions 2026-12-13). What
remains is the TAIL example whose INIT writes a verifiable marker
via an ABS32-relocated pointer and cross-checks a MOVT-relocated
address, returning 1 only if both agree.

Outputs WL.PATCH, WL-badcrc.PATCH (body byte flipped, CRC stale),
WL-badorig.PATCH (one edit at a non-forbidden site with wrong
expected-original bytes, CRC correct; reject S=09 zero writes),
WL-badforbidden.PATCH (one edit into the cave with correct
expected bytes; edit forbidden-zone check must reject S=13).
All carry META type=5 REQUIRED pkg_id SAMP (meta_section.py).
The sample file name WL.PATCH is historical (an early combined
menu+slow package once used it); identity is pkg_id.  Current
releases ship no WL.PATCH -- features are the eight independent
packages under ../../packages/, and this sample is a test fixture
only, never a card package for users.
"""
import binascii
import hashlib
import json
import struct
from pathlib import Path

from meta_section import PKG_SAMP, meta_section

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE))
import z6_paths  # noqa: E402
BUILD = z6_paths.build_dir()
LINK_BASE = 0x20000000
MARKER_OFF = 0x100
MARKER = 0x5A36494E  # 'Z6IN'

TAIL_ASM = f"""
init_entry:
    push.w {{r4, r5, lr}}
    mov r4, r1
    movw r5, #0x0100
    movt r5, #0x2000
    ldr r0, [r4, #0x104]
    cmp r0, r5
    bne.w init_bad
    movw r0, #0x494e
    movt r0, #0x5a36
    str r0, [r5]
    ldr r0, [r5]
    movw r1, #0x494e
    movt r1, #0x5a36
    cmp r0, r1
    bne.w init_bad
    movs r0, #1
    pop.w {{r4, r5, pc}}
init_bad:
    movs r0, #0
    pop.w {{r4, r5, pc}}
"""


def build_tail():
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    code, _ = ks.asm(TAIL_ASM, addr=LINK_BASE)
    code = bytes(code)
    # capstone branch-target assertion (beq-relax hazard)
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, LINK_BASE):
        if insn.mnemonic.startswith("b") and \
                insn.mnemonic not in ("bl", "blx", "bx", "bic"):
            assert insn.size == 4, f"short branch {insn.address:#x}"
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert LINK_BASE <= tgt < LINK_BASE + len(code), \
                f"tail branch -> {tgt:#x}"
    tail = bytearray(0x108)
    tail[:len(code)] = code
    struct.pack_into("<I", tail, MARKER_OFF, 0)                # marker slot
    struct.pack_into("<I", tail, MARKER_OFF + 4,
                     LINK_BASE + MARKER_OFF)                   # ABS32 ptr
    # relocs: MOVT at the movt r5 instruction, ABS32 at marker ptr.
    # Find movt r5,#0x2000 encoding by assembling it standalone.
    movt, _ = ks.asm("movt r5, #0x2000\n", addr=LINK_BASE)
    movt_off = code.find(bytes(movt))
    assert movt_off >= 0
    relocs = [(1 << 28) | movt_off, (0 << 28) | (MARKER_OFF + 4)]
    return bytes(tail), relocs, 0  # init offset 0


def edits_list(bad_orig=False):
    # Zebra and the record-limit table are statically baked into the
    # loader EG (build_loader.py STATIC_PATCHES); carrying either
    # here would fail original-byte validation (S=09). The good
    # sample therefore has 0 edits, TAIL/INIT marker only.
    if bad_orig == "forbidden_b":
        # Edit into the menu-host B cave with correct expected
        # bytes; forbidden-zone check must reject S=13.
        eg = (BUILD / "loader-eg.bin") \
            .read_bytes()
        cur = eg[0x10D30840 - 0x10020000:0x10D30840 - 0x10020000 + 2]
        return [(0x10D30840, cur, bytes.fromhex("00bf"))]
    if bad_orig == "forbidden":
        # Edit into the loader cave with CORRECT expected bytes
        # (resident word is not used; cave helpers at 0x1002d884
        # are stable within a resident). Forbidden-zone check
        # must reject S=13 before original-byte comparison.
        eg = (BUILD / "loader-eg.bin") \
            .read_bytes()
        cur = eg[0x1002D884 - 0x10020000:0x1002D884 - 0x10020000 + 2]
        return [(0x1002D884, cur, bytes.fromhex("00bf"))]
    if bad_orig:
        # Deliberately wrong expected-original at a non-forbidden
        # site (zebra gate bytes are now a forbidden static site,
        # S=13, so they no longer exercise S=09).
        return [(0x10158E62, bytes.fromhex("0000"),
                 bytes.fromhex("00bf"))]
    return []


def pack(resident_id, bad_orig=False, meta=None):
    tail, relocs, init_off = build_tail()
    sections = b""
    def section(stype, payload):
        pad = (-len(payload)) % 4
        return struct.pack("<HHI", stype, 1, len(payload) + pad) + \
            payload + b"\0" * pad
    sections += section(1, tail)
    sections += section(2, struct.pack("<I", len(relocs)) +
                        b"".join(struct.pack("<I", r) for r in relocs))
    edits = edits_list(bad_orig)
    ep = struct.pack("<I", len(edits))
    for addr, exp, repl in edits:
        entry = struct.pack("<IHH", addr, len(exp), 0) + exp + repl
        entry += b"\0" * ((-len(entry)) % 4)
        ep += entry
    sections += section(3, ep)
    sections += section(4, struct.pack("<II", 1, init_off))
    sections += meta if meta is not None else \
        meta_section(PKG_SAMP, 1, "SAMP")
    header = struct.pack("<4sIIIII", b"Z6LP", 1, resident_id,
                         LINK_BASE, len(sections),
                         binascii.crc32(sections) & 0xFFFFFFFF)
    return header + sections


def main():
    manifest = json.loads((BUILD / "loader-manifest.json").read_text())
    resident = manifest["resident_id"]
    good = pack(resident)
    badcrc = bytearray(good)
    badcrc[40] ^= 0xFF  # inside TAIL body, CRC now stale
    badorig = pack(resident, bad_orig=True)
    badforbidden = pack(resident, bad_orig="forbidden")
    badforbidden_b = pack(resident, bad_orig="forbidden_b")
    for name, data in [("WL.PATCH", good),
                       ("WL-badcrc.PATCH", bytes(badcrc)),
                       ("WL-badorig.PATCH", badorig),
                       ("WL-badforbidden.PATCH", badforbidden),
                   ("WL-badforbidden-b.PATCH", badforbidden_b)]:
        (BUILD / name).write_bytes(data)
        print(f"{name}: {len(data)}B sha256 "
              f"{hashlib.sha256(data).hexdigest()}")
    print(f"resident_id {resident:#010x}, edits {len(edits_list())}, "
          f"marker {MARKER:#010x} at tail+{MARKER_OFF:#x}")


if __name__ == "__main__":
    main()
