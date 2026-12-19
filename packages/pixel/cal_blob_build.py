"""Compile cal_core.c to a position-independent Thumb blob.

``-fPIC`` makes string references PC-relative (R_ARM_REL32
literal pools); linking .text+.rodata at 0 resolves them, so
the blob runs at any address with no relocations and no
undefined symbols.  The blob is built at package-build time --
no prebuilt binary or generated hex is checked in.

Needs ``clang`` and ``ld.lld`` on PATH (override with
``$Z6_CLANG`` / ``$Z6_LD_LLD``), plus ``nm``.  Byte-identical
PIXEL rebuilds depend on the compiler: the current release
batch was verified byte-identical with Ubuntu clang / LLD
23.1.8.  A different clang may legitimately produce different
(but equivalent) code, in which case only the four C-core
packages' SHA-256s (GRID, PIXEL, AF, REMOTE) may change; the
other five stay identical.

The result is cached in a temporary directory keyed by the
source hash, so repeated builds in one session compile once.
"""
import hashlib
import os
import pathlib
import re
import struct
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
_CACHE = None

_LINKER_SCRIPT = (
    "SECTIONS { . = 0; .text : { *(.text) *(.rodata*) } "
    "/DISCARD/ : { *(.ARM.exidx) *(.comment) *(.note*) "
    "*(.ARM.attributes) } }\n")


def cal_blob():
    """(blob, cal_prepare_off, cal_run_off,
    nef_mark_baseline_off, nef_mark_series_off)"""
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    src = HERE / "cal_core.c"
    key = hashlib.sha256(
        src.read_bytes() + (HERE / "cal_core.h").read_bytes()
    ).hexdigest()[:16]
    work = pathlib.Path(tempfile.gettempdir()) / f"z6-cal-{key}"
    work.mkdir(exist_ok=True)
    elf = work / "cal_linked.elf"
    if not elf.exists():
        clang = os.environ.get("Z6_CLANG", "clang")
        ld = os.environ.get("Z6_LD_LLD", "ld.lld")
        try:
            subprocess.run(
                [clang, "-target", "thumbv7em-none-eabi",
                 "-mcpu=cortex-m7", "-mthumb", "-Os",
                 "-ffreestanding", "-fno-builtin",
                 "-fno-stack-protector", "-fno-jump-tables",
                 "-fPIC", "-c", str(src),
                 "-o", str(work / "cal_core.o")], check=True)
        except FileNotFoundError:
            raise SystemExit(
                "PIXEL needs clang (thumbv7em) and ld.lld to "
                "compile cal_core.c; install them or set "
                "Z6_CLANG / Z6_LD_LLD")
        (work / "cal_blob.ld").write_text(_LINKER_SCRIPT)
        subprocess.run([ld, "-T", str(work / "cal_blob.ld"),
                        "-o", str(elf), str(work / "cal_core.o")],
                       check=True, capture_output=True)
    nm = subprocess.run(["nm", str(elf)], capture_output=True,
                        text=True).stdout
    undef = [line for line in nm.splitlines() if " U " in line]
    assert not undef, undef
    offs = {}
    for line in nm.splitlines():
        m = re.match(r"([0-9a-f]+) T (\w+)", line)
        if m:
            offs[m.group(2)] = int(m.group(1), 16) & ~1
    # extract .text section bytes from the linked ELF
    d = elf.read_bytes()
    e_shoff, = struct.unpack_from("<I", d, 32)
    es, enum, estr = struct.unpack_from("<HHH", d, 46)
    secs = [struct.unpack_from("<IIIIIIIIII", d, e_shoff + i * es)
            for i in range(enum)]
    strtab = secs[estr][4]
    blob = None
    for s in secs:
        end = d.index(b"\0", strtab + s[0])
        if d[strtab + s[0]:end] == b".text":
            blob = d[s[4]:s[4] + s[5]]
    assert blob and offs["cal_register"] == 0
    _CACHE = (blob, offs["cal_prepare"], offs["cal_run"],
              offs["nef_mark_baseline"], offs["nef_mark_series"])
    return _CACHE


if __name__ == "__main__":
    blob, prepare, run, base, series = cal_blob()
    print(f"blob {len(blob)}B prepare@{prepare:#x} run@{run:#x} "
          f"mark_baseline@{base:#x} mark_series@{series:#x} "
          f"sha256={hashlib.sha256(blob).hexdigest()}")
