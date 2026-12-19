#!/usr/bin/env python3
"""m67 program-watchface container format, only what the builders use.

Magic 5A A5 34 12; 9-digit ID string at offset 40. A resource chain
entry is [u24 content_len][u8 name_len][16 zero bytes][name][content].
The stock program watchface keeps one contiguous chain starting at
lua/main1.lua (parse_chain); table-based packages instead carry ten
(count, offset) class pairs at offset 176, each row 16 bytes
(entries), with chain-format entries at the row offsets (chain).
No checksum field is known in this format; transfer integrity is the
sender's MD5. Nothing here reads or writes files.
"""
import struct

MAGIC = b"\x5a\xa5\x34\x12"
ID_OFF = 40
# The stock built-in Lua program watchface used as the standalone base.
BASE_ID = b"267130009"
BASE_NAME = b"Dark teal"
MAINS = (b"lua/main1.lua", b"lua/main2.lua", b"lua/main3.lua")
U = lambda d, o: struct.unpack_from("<I", d, o)[0]


def parse_chain(data):
    """Find lua/main1.lua entry, walk the contiguous entry chain.
    Returns (entries, chain_end) where entries = [(off,name,content_off,len)]."""
    needle = MAINS[0]
    pos = data.find(needle)
    assert pos > 20, "lua/main1.lua not found in base"
    off = pos - 20
    entries = []
    while off < len(data):
        ln = data[off] | data[off + 1] << 8 | data[off + 2] << 16
        nl = data[off + 3]
        if data[off + 4:off + 20] != b"\0" * 16 or not (1 <= nl <= 64) \
                or ln == 0 or off + 20 + nl + ln > len(data):
            break
        name = data[off + 20:off + 20 + nl]
        if not all(32 <= c < 127 for c in name):
            break
        entries.append((off, name, off + 20 + nl, ln))
        off = off + 20 + nl + ln
    return entries, off


def pad_lua(lua, size):
    assert len(lua) <= size, f"lua {len(lua)} > entry size {size}"
    if len(lua) == size:
        return lua
    pad = b"\n-- PAD (same-length patch filler, do not edit)\n"
    out = bytearray(lua)
    while size - len(out) > len(pad):
        out += pad
    rem = size - len(out)
    if rem >= 4:
        out += b"\n-- " + b"x" * (rem - 4)  # one final comment line
    elif rem:
        out += b" " * rem  # trailing whitespace, always valid Lua
    assert len(out) == size
    return bytes(out)


def chain(d, off, ln):
    s = d[off:off+ln]; cl = s[0] | s[1] << 8 | s[2] << 16; nl = s[3]
    assert s[4:20] == b"\0"*16 and 20+nl+cl == ln
    return s[20:20+nl], s[20+nl:]


def entries(d):
    assert d[:4] == b"\x5a\xa5\x34\x12" and U(d, 16) == 0x800 and d[28] == 1
    pairs = [(U(d, 176+i*8), U(d, 176+i*8+4)) for i in range(10)]
    out = {}
    for cls, (c, off) in enumerate(pairs):
        if not c: continue
        assert off + c*16 <= len(d)
        rows = []
        for j in range(c):
            e = off + j*16
            assert d[e+3] == cls and U(d, e+4) == 0
            do, dl = U(d, e+8), U(d, e+12)
            assert 0 <= do and do+dl <= len(d), (cls, j, do, dl)
            rows.append((d[e], do, dl, e))
        out[cls] = rows
    return pairs, out
