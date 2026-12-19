#!/usr/bin/env python3
"""Unicorn unit test of the real loader Thumb code (load_attempt).

EG APIs (file/malloc/cache) are hooked; the patch file is served
from memory; writes to edit target addresses are tracked. Bad CRC
and bad-original packages must produce zero writes to edit targets.
"""
import json
import struct
from pathlib import Path

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE,
                     UC_HOOK_MEM_WRITE)
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_LR,
                               UC_ARM_REG_R0, UC_ARM_REG_R6,
                               UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
# resident is manifest-relative (changes per cave edit)
ATTEMPT = int(MANIFEST["symbols"]["load_attempt"], 16)
# Zebra sites and the record-limit table are static in the EG now
# (not package edits); they are read back separately and must hold
# their patched values in every case, package or not. EDIT_ADDRS
# tracks writes to those static sites: the good package has 0
# edits, so no case may write them at all.
EDIT_ADDRS = [0x10158E7E, 0x10158F32] + \
    [0x11545370 + 4 * i for i in range(24)]
STACK = 0x50000000
HEAP = 0x60000000
CLIENT = 0x61000000
SENTINEL = 0x70000000


def run(patch_bytes):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x10000000, 0x2200000)
    uc.mem_write(0x10020000, EG)
    uc.mem_map(0x0, 0x10000)          # TTBR0 reads 0 in unicorn
    for idx in (0x101, 0x115):        # L1 section descs, RO priv/user
        uc.mem_write(idx * 4, struct.pack("<I", (idx << 20) | 0xC426))
    uc.mem_map(STACK, 0x10000)
    uc.mem_map(HEAP, 0x400000)
    uc.mem_map(CLIENT, 0x10000)
    uc.mem_map(SENTINEL, 0x1000)
    state = {"heap": HEAP, "pos": 0, "log": b"", "fd_kind": {}}
    edit_writes = []

    def ret(val=0):
        uc.reg_write(UC_ARM_REG_R0, val)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    trace = []
    def hook(uc_, address, size, _):
        pc = address & ~1
        trace.append(pc)
        del trace[:-80]
        r = [uc_.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if pc == 0x1027DB32:                      # open
            path = bytes(uc_.mem_read(r[0], 20)).split(b"\0")[0]
            if path.endswith(b"WL.LOG"):
                state["fd_kind"][4] = "log"
                ret(4)
            elif patch_bytes is None:
                ret(-1)
            else:
                state["fd_kind"][3] = "patch"
                state["pos"] = 0
                ret(3)
        elif pc == 0x1027DC06:                    # lseek
            fd, off, whence, out = r
            if whence == 2:
                state["pos"] = len(patch_bytes)
            elif whence == 0:
                state["pos"] = off
            uc_.mem_write(out, struct.pack("<i", state["pos"]))
            ret(1)
        elif pc == 0x1027DBA8:                    # read
            fd, buf, length, out = r
            data = patch_bytes[state["pos"]:state["pos"] + length]
            uc_.mem_write(buf, data)
            state["pos"] += len(data)
            uc_.mem_write(out, struct.pack("<I", len(data)))
            ret(0)
        elif pc == 0x1027DBD8:                    # write
            fd, buf, length, out = r
            state["log"] += bytes(uc_.mem_read(buf, length))
            uc_.mem_write(out, struct.pack("<I", length))
            ret(0)
        elif pc == 0x1027DB5C:                    # close
            ret(0)
        elif pc == 0x10164A44:                    # malloc
            ptr = state["heap"]
            state["heap"] += (r[0] + 0xFFF) & ~0xFFF
            ret(ptr)
        elif pc == 0x10164A56:                    # free
            ret(0)
        elif pc in (0x100398B0, 0x10039890):      # cache helpers (ARM)
            ret(0)
        elif pc == SENTINEL:
            uc_.emu_stop()

    def mem_hook(uc_, access, address, size, value, _):
        for ea in EDIT_ADDRS:
            if ea <= address < ea + 4:
                edit_writes.append((address, size, value))

    uc.hook_add(UC_HOOK_CODE, hook)
    uc.hook_add(UC_HOOK_MEM_WRITE, mem_hook)
    uc.mem_write(CLIENT + 0x5C, struct.pack("<i", -1))  # no multi log fd
    uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
    uc.reg_write(UC_ARM_REG_R6, CLIENT)
    uc.reg_write(UC_ARM_REG_R0, 0)  # path NULL -> default WL.PATCH
    uc.reg_write(UC_ARM_REG_R0 + 1, 0)  # name NULL -> WL.PATCH
    uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
    uc.emu_start(ATTEMPT | 1, SENTINEL, count=2000000)
    zebra = bytes(uc.mem_read(0x10158E7E, 2)) + \
        bytes(uc.mem_read(0x10158F32, 2))
    reclimit = struct.unpack("<I", uc.mem_read(0x11545370, 4))[0]
    l1 = [struct.unpack("<I", uc.mem_read(i * 4, 4))[0]
          for i in (0x101, 0x115)]
    return state["log"].decode(), edit_writes, zebra, reclimit, l1


def repack_resident(data):
    """Bump only the header resident field to the current
    manifest resident so each case exercises its intended
    check (good/badcrc/badorig/badforbidden) regardless of
    the resident the on-disk sample was packed with.  Body
    and its CRC field are untouched, so badcrc stays bad."""
    data = bytearray(data)
    struct.pack_into("<I", data, 8, MANIFEST["resident_id"])
    return bytes(data)


def _stale_resident(data):
    data = bytearray(data)
    struct.pack_into("<I", data, 8, MANIFEST["resident_id"] ^ 1)
    return bytes(data)


def main():
    cases = [
        ("good", repack_resident((BUILD / "WL.PATCH").read_bytes()),
         "S=01", True),
        ("badcrc", repack_resident(
            (BUILD / "WL-badcrc.PATCH").read_bytes()), "S=07", False),
        ("badorig", repack_resident(
            (BUILD / "WL-badorig.PATCH").read_bytes()), "S=09", False),
        ("badforbidden", repack_resident(
            (BUILD / "WL-badforbidden.PATCH").read_bytes()),
         "S=13", False),
        # stale resident (header field flipped) rejected S=05
        ("oldresident", _stale_resident(
            (BUILD / "WL.PATCH").read_bytes()), "S=05", False),
        ("nofile", None, "S=02", False),
    ]
    for name, data, want, applied in cases:
        log, writes, zebra, reclimit, l1 = run(data)
        print(f"{name}: log={log.strip()!r} edit_writes={len(writes)} "
              f"zebra={zebra.hex()} reclimit={reclimit} "
              f"l1={[hex(x) for x in l1]}")
        assert want in log, (name, log)
        assert zebra == bytes.fromhex("00bf00bf"), \
            (name, "static zebra NOP missing", zebra.hex())
        assert reclimit == 1799000, \
            (name, "stock reclimit 1799000 (29:59) missing", reclimit)
        assert writes == [], (name, "static sites written", writes)
        if applied:
            assert "M=5a36494e" in log
            assert "E=0000" in log, (name, log)
            assert "P=53414d50" in log, (name, log)
        assert all((x >> 15) & 1 for x in l1), "APX not restored RO"
    print("UNICORN PASS: good marker (0 edits, META P=SAMP), "
          "badcrc/badorig/badforbidden(S=13)/oldresident(S=05)/"
          "nofile zero writes, zebra static + stock "
          "reclimit 1799000 in all cases, APX restored")


if __name__ == "__main__":
    main()
