#!/usr/bin/env python3
"""Unicorn test of the card-scan callback and the S=02 diagnostic.

The real guest Thumb runs from the loader's collect stub through
the A-cave long jump into the H-cave scan fragment, fed directory
entries exactly as stock FILESVC delivers them: 8.3 short names
on FAT12/16/32 (AF.PAT for AF.PATCH), long names on exFAT.  This
proves the callback's name, counter, dedup and cap semantics
only; what stock FILESVC enumerates and opens on each filesystem
is the emulator virtual-card check (stock filesystem code over a
FAT32 or exFAT image), and neither is real-camera evidence.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,  # noqa: E402
                               UC_ARM_REG_SP)

BUILD = _zp.build_dir()
EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
COLLECT = int(MANIFEST["symbols"]["collect_cb"], 16)
SORT = int(MANIFEST["symbols"]["sort_names"], 16)
CHUNKS = MANIFEST["multi_package"]["chunks"]
SCAN_DIAG = int(CHUNKS["collect"][0], 16) + 12   # A-cave stub
CTX = 0xC3000000
ENTRY = 0xC3100000
STACK = 0x50000000
SENTINEL = 0x70000000

checks = 0


def check(cond, what):
    global checks
    checks += 1
    assert cond, what


class Scan:
    def __init__(self):
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(0x10020000, EG)
        uc.mem_map(CTX, 0x110000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)

    def call(self, addr, regs):
        self.uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        for i, v in regs.items():
            self.uc.reg_write(UC_ARM_REG_R0 + i, v)
        self.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        self.uc.emu_start(addr | 1, SENTINEL)
        return self.uc.reg_read(UC_ARM_REG_R0)

    def feed(self, name, attr=0x20):
        entry = bytearray(0x220)
        raw = name.encode()
        entry[:len(raw)] = raw
        entry[0x20E] = attr
        self.uc.mem_write(ENTRY, bytes(entry))
        return self.call(COLLECT, {0: ENTRY, 1: CTX})

    def word(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(CTX + off, 4))[0]

    def names(self):
        out = []
        for i in range(self.word(0x900)):
            raw = bytes(self.uc.mem_read(CTX + 0x800 + i * 16, 16))
            out.append(raw.split(b"\0")[0].decode())
        return out

    def counters(self):
        return self.word(0x9C4), self.word(0x9C8)

    def diag(self):
        self.call(SCAN_DIAG, {0: 0x12345678, 1: 2, 4: CTX})
        check(self.uc.reg_read(UC_ARM_REG_R0) == 0x12345678
              and self.uc.reg_read(UC_ARM_REG_R0 + 1) == 2,
              "scan_diag preserves the log name and S code")
        return self.uc.reg_read(UC_ARM_REG_R0 + 2)


EIGHT = ["AF", "GRID", "JOY", "LAMP", "PIXEL", "REMOTE",
         "SLOW", "SOUND"]

# FAT32 card as the camera sees it: 8.3 short names, the log and
# configs beside them, a directory.  Both scan passes deliver the
# archive files once; a read-only repeat dedups.
s = Scan()
for stem in reversed(EIGHT):
    check(s.feed(stem + ".PAT") == 0, stem)
for name in ("WL.LOG", "SLOW.CFG", "PIXELCAL.DAT"):
    s.feed(name)
s.feed("DCIM", attr=0x10)
s.feed("AF.PAT", attr=0x21)          # second-pass repeat
check(s.names() == [x + ".PAT" for x in reversed(EIGHT)],
      f"FAT short names kept verbatim: {s.names()}")
check(s.counters() == (13, 3),
      f"enumerated/rejects {s.counters()} (dir and duplicate "
      "enumerated only)")
s.call(SORT, {4: CTX})
check(s.names() == [x + ".PAT" for x in EIGHT],
      f"short names sort as the long ones do: {s.names()}")
check(s.diag() == 0xCC000000 | 13 << 12 | 3, "S=02 M encoding")

# exFAT long names, mixed case, and a stray .PAT: the callback
# keeps the stray, the four-layer validation rejects its content
# zero-write later (loader test), identity never comes from here.
s = Scan()
for name in ("AF.PATCH", "remote.patch", "Pixel.Patch",
             "STRAY.PAT", "A.PAT", "A.PATCH", "LONGNAME.PAT",
             "AF~1.PAT", "PIXEL~1.PAT"):
    check(s.feed(name) == 0, name)
check(len(s.names()) == 9 and s.counters() == (9, 0),
      f"long, stray, one-char, 12-char and collision names: "
      f"{s.names()} {s.counters()}")

# Rejects: AppleDouble in both spellings, bare and near suffixes,
# over-long names, path/wildcard/space characters, empty stem.
s = Scan()
bad = ["._AF.PATCH", "._AF.PAT", "._REMOTE.PAT", ".PAT",
       ".PATCH", "AF.PA", "AF.PATC", "AF.PATCHX", "AF.PATX",
       "AFPATCH", "LONGNAME.PATCH", "TOOLONGNAME.PAT",
       "A/B.PAT", "A\\B.PAT", "A:B.PAT", "A*.PAT", "A?.PAT",
       'A".PAT', "A<.PAT", "A>.PAT", "A|.PAT", "A B.PAT",
       "WL.LOG", ""]
for name in bad:
    check(s.feed(name) == 0, repr(name))
check(s.names() == [] and s.counters() == (len(bad), len(bad)),
      f"all name/suffix rejects: {s.names()} {s.counters()}")
check(s.diag() == 0xCC000000 | len(bad) << 12 | len(bad),
      "S=02 M for a card with nothing collectable")

# Case-insensitive dedup across the two passes; the same stem in
# the other spelling is a different enumerated name, and META
# pkg_id dedup (S=10) is what stops it loading twice.
s = Scan()
s.feed("AF.PAT")
s.feed("af.pat")
s.feed("AF.PATCH")
check(s.names() == ["AF.PAT", "AF.PATCH"]
      and s.counters() == (3, 0), f"dedup: {s.names()}")

# Cap 16: the 17th collectable name truncates (return 1, flag
# set, not a reject), names already kept stay.
s = Scan()
rets = [s.feed(f"P{i:02d}.PAT") for i in range(17)]
check(rets == [0] * 16 + [1] and len(s.names()) == 16
      and s.word(0x904) == 1 and s.counters() == (17, 0),
      f"16-cap: {rets} {s.counters()}")

# Diagnostic edges: a stock scan error is reported verbatim,
# never replaced by counts; counts clamp at 0xfff each.
s = Scan()
s.uc.mem_write(CTX + 0x9C4, struct.pack("<II", 0x12345, 0x1000))
check(s.diag() == 0xCCFFFFFF, "counts clamp, not wrap")
s.uc.mem_write(CTX + 0x908, struct.pack("<I", 0x80000005))
check(s.diag() == 0x80000005, "scan error verbatim")
s = Scan()
check(s.diag() == 0xCC000000, "empty directory")

print(f"scan unicorn: {checks} checks pass "
      f"(collect {COLLECT:#x}, fragment {CHUNKS['scan']})")
