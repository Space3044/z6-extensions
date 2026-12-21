#!/usr/bin/env python3
"""Minimal FAT32 image builder + parser, with subdirectories.

1 GiB sparse, 512 B sectors, 8 KiB clusters, 2 FATs, superfloppy
(no MBR), long-file-name entries wherever a name is not plain 8.3.
Host-side only; the FAT32 counterpart of exfat.py for the virtual
card, so the stock filesystem code in the emulator can be run
against the filesystem a camera puts on a card of 32 GB or less.
Stock FILESVC delivers only the 8.3 short name on FAT, so what
matters here is that both names are on the image: AF.PATCH as the
long name, AF.PAT as its short name (truncated, with ~n only on a
collision in the same directory; other writers choose differently,
for example AF~1.PAT, and a leading-dot name such as an
AppleDouble sidecar has no certain short spelling at all).

Paths on the card use '/' (``Z6/PIXEL.PATCH``, any depth); parent
directories are created as needed. Command line, as exfat.py:

  fat32.py build <image> [--dir Z6] <file>... [--dir /] <file>...
  fat32.py build <image> Z6/PIXEL.PATCH=local.patch [--mkdir DCIM]
  fat32.py list <image>
  fat32.py extract <image> Z6/WL.LOG [output | -]

In ``build``, ``--dir`` sets the card directory for the bare files
that follow it (``--dir /`` returns to the root); ``CARD/PATH=LOCAL``
places one file explicitly; ``--mkdir`` adds an empty directory.
``extract`` matches the long or the short name, case-insensitively.
"""
import struct

SECTOR = 512
TOTAL_SECTORS = 1024 * 1024 * 1024 // SECTOR
SPC = 16                                          # 8 KiB clusters
CLUSTER_BYTES = SPC * SECTOR
RESERVED = 32
NFATS = 2
ROOT_CLUSTER = 2
SERIAL = 0x5A365052
ATTR_DIRECTORY = 0x10
ATTR_ARCHIVE = 0x20
ATTR_LONG_NAME = 0x0F
EOC = 0x0FFFFFFF
# 2026-12-12 22:00:00, FAT date and time words
DATE = ((2026 - 1980) << 9) | (12 << 5) | 12
TIME = 22 << 11
_SFN_EXTRA = "$%'-_@~`!(){}^#&"


def _fat_sectors():
    """Smallest FAT that covers the data region it leaves."""
    sectors = 1
    while True:
        clusters = (TOTAL_SECTORS - RESERVED
                    - NFATS * sectors) // SPC
        need = -(-(clusters + 2) * 4 // SECTOR)
        if need <= sectors:
            return sectors
        sectors = need


FAT_SECTORS = _fat_sectors()
DATA_OFFSET = RESERVED + NFATS * FAT_SECTORS      # first data sector
CLUSTER_COUNT = (TOTAL_SECTORS - DATA_OFFSET) // SPC
assert CLUSTER_COUNT >= 65525, "cluster count would read as FAT16"


def _split_path(path):
    parts = [p for p in path.replace("\\", "/").split("/")
             if p not in ("", ".")]
    if not parts or ".." in parts:
        raise ValueError(f"bad card path {path!r}")
    return parts


def _clean(text):
    return "".join(c if c.isascii() and (c.isalnum()
                                         or c in _SFN_EXTRA) else "_"
                   for c in text.upper())


def _short_name(name, taken):
    """(11 raw bytes, needs a long-name entry) for one directory.

    Truncation first (AF.PATCH -> AF.PAT), ~n only when that short
    name is already taken in the directory.
    """
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    stem, ext = _clean(stem), _clean(ext)
    plain = (name == name.upper() and len(stem) <= 8
             and len(ext) <= 3 and _clean(name.replace(".", ""))
             == name.replace(".", ""))
    raw = stem[:8].ljust(8) + ext[:3].ljust(3)
    n = 1
    while raw in taken:
        tail = f"~{n}"
        raw = ((stem[:8 - len(tail)] + tail).ljust(8)
               + ext[:3].ljust(3))
        plain = False
        n += 1
    taken.add(raw)
    return raw.encode("ascii"), not plain


def _short_text(raw):
    stem = raw[:8].decode("ascii", "replace").rstrip()
    ext = raw[8:11].decode("ascii", "replace").rstrip()
    return stem + ("." + ext if ext else "")


def _checksum(raw):
    s = 0
    for b in raw:
        s = (((s & 1) << 7) + (s >> 1) + b) & 0xFF
    return s


def _lfn_entries(name, raw):
    units = [ord(c) for c in name] + [0]
    while len(units) % 13:
        units.append(0xFFFF)
    count = len(units) // 13
    out = []
    for i in range(count, 0, -1):
        part = units[(i - 1) * 13:i * 13]
        e = bytearray(32)
        e[0] = i | (0x40 if i == count else 0)
        e[11] = ATTR_LONG_NAME
        e[13] = _checksum(raw)
        for off, unit in zip(
                (1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30),
                part):
            struct.pack_into("<H", e, off, unit)
        out.append(bytes(e))
    return out


class _Node:
    def __init__(self, name, data=None, is_dir=False):
        self.name, self.data, self.is_dir = name, data, is_dir
        self.children = []
        self.cluster = 0
        self.clusters = []
        self.raw = b""
        self.long = False

    def child(self, name):
        return next((c for c in self.children
                     if c.name.upper() == name.upper()), None)


def _insert(root, path, data):
    parts = _split_path(path)
    node = root
    for part in parts[:-1]:
        nxt = node.child(part)
        if nxt is None:
            nxt = _Node(part, is_dir=True)
            node.children.append(nxt)
        if not nxt.is_dir:
            raise ValueError(f"{part} is a file, not a directory")
        node = nxt
    old = node.child(parts[-1])
    if data is None:                              # directory
        if old is None:
            node.children.append(_Node(parts[-1], is_dir=True))
        elif not old.is_dir:
            raise ValueError(f"{path} is a file, not a directory")
        return
    if old is not None:
        raise ValueError(f"duplicate card path {path}")
    node.children.append(_Node(parts[-1], data))


def _dir_entries(node, parent):
    """32-byte entries; clusters must already be assigned."""
    out = []
    if parent is not None:
        for raw, target in ((b".          ", node),
                            (b"..         ", parent)):
            cluster = 0 if target.cluster == ROOT_CLUSTER \
                else target.cluster
            out.append(_entry(raw, ATTR_DIRECTORY, cluster, 0))
    for c in node.children:
        if c.long:
            out += _lfn_entries(c.name, c.raw)
        out.append(_entry(
            c.raw,
            ATTR_DIRECTORY if c.is_dir else ATTR_ARCHIVE,
            c.cluster, 0 if c.is_dir else len(c.data)))
    return out


def _entry(raw, attr, cluster, size):
    e = bytearray(32)
    e[:11] = raw
    e[11] = attr
    struct.pack_into("<HHH", e, 14, TIME, DATE, DATE)
    struct.pack_into("<H", e, 20, cluster >> 16)
    struct.pack_into("<HHHI", e, 22, TIME, DATE,
                     cluster & 0xFFFF, size)
    return bytes(e)


def _boot_sector():
    b = bytearray(SECTOR)
    b[:3] = b"\xeb\x58\x90"
    b[3:11] = b"Z6FAT32 "
    struct.pack_into("<HBHBHHBHHHII", b, 11, SECTOR, SPC, RESERVED,
                     NFATS, 0, 0, 0xF8, 0, 63, 255, 0, TOTAL_SECTORS)
    struct.pack_into("<IHHIHH", b, 36, FAT_SECTORS, 0, 0,
                     ROOT_CLUSTER, 1, 6)
    b[64] = 0x80
    b[66] = 0x29
    struct.pack_into("<I", b, 67, SERIAL)
    b[71:82] = b"Z6 CARD    "
    b[82:90] = b"FAT32   "
    b[510:512] = b"\x55\xaa"
    return bytes(b)


def _fsinfo():
    b = bytearray(SECTOR)
    struct.pack_into("<I", b, 0, 0x41615252)
    struct.pack_into("<III", b, 484, 0x61417272, 0xFFFFFFFF,
                     0xFFFFFFFF)
    struct.pack_into("<I", b, 508, 0xAA550000)
    return bytes(b)


def build_image(path, files):
    """Write a FAT32 image of [(path-on-card, bytes or None)].

    None, or a trailing '/', is an empty directory.  Returns a
    layout dict whose file rows carry the short name the camera
    will see.  Allocation is depth-first in insertion order, the
    root directory first.
    """
    root = _Node("", is_dir=True)
    root.cluster = ROOT_CLUSTER
    for card, data in files:
        _insert(root, card, None if card.endswith("/") else data)

    nodes = []

    def walk(node, prefix):
        nodes.append((node, prefix))
        taken = set()
        for c in node.children:
            c.raw, c.long = _short_name(c.name, taken)
        for c in node.children:
            if c.is_dir:
                walk(c, prefix + c.name + "/")
            else:
                nodes.append((c, prefix + c.name))

    walk(root, "")
    parents = {id(c): n for n, _ in nodes if n.is_dir
               for c in n.children}

    fat = [0] * (CLUSTER_COUNT + 2)
    fat[0], fat[1] = 0x0FFFFFF8, EOC
    nxt = ROOT_CLUSTER
    for node, _ in nodes:
        size = (len(_dir_entries(node, parents.get(id(node)))) * 32
                if node.is_dir else len(node.data))
        count = max(1, -(-size // CLUSTER_BYTES)) if size or \
            node.is_dir else 0
        node.clusters = list(range(nxt, nxt + count))
        node.cluster = node.clusters[0] if count else 0
        nxt += count
        if nxt - 2 > CLUSTER_COUNT:
            raise ValueError("image full")
        for a, b in zip(node.clusters, node.clusters[1:] + [EOC]):
            fat[a] = b
    # Directory bytes depend on child clusters, so render last;
    # sizes were already fixed by the entry counts above.
    with open(path, "wb") as f:
        f.truncate(TOTAL_SECTORS * SECTOR)
        boot = _boot_sector()
        for sector, data in ((0, boot), (1, _fsinfo()), (6, boot),
                             (7, _fsinfo())):
            f.seek(sector * SECTOR)
            f.write(data)
        fat_bytes = struct.pack(f"<{len(fat)}I", *fat)
        fat_bytes = fat_bytes.ljust(FAT_SECTORS * SECTOR, b"\0")
        for i in range(NFATS):
            f.seek((RESERVED + i * FAT_SECTORS) * SECTOR)
            f.write(fat_bytes)
        for node, _ in nodes:
            if not node.clusters:
                continue
            data = (b"".join(_dir_entries(
                        node, parents.get(id(node))))
                    if node.is_dir else node.data)
            for i, cluster in enumerate(node.clusters):
                chunk = data[i * CLUSTER_BYTES:(i + 1) * CLUSTER_BYTES]
                if chunk.strip(b"\0"):
                    f.seek((DATA_OFFSET
                            + (cluster - 2) * SPC) * SECTOR)
                    f.write(chunk)
    return {
        "directories": [(p.rstrip("/"), n.cluster)
                        for n, p in nodes if n.is_dir and p],
        "files": [(p, len(n.data), n.cluster, _short_text(n.raw))
                  for n, p in nodes if not n.is_dir],
        "allocated_clusters": nxt - ROOT_CLUSTER,
        "cluster_count": CLUSTER_COUNT,
        "fat_sectors": FAT_SECTORS,
    }


# ---------------------------------------------------------------- parser

def parse_image(path):
    """(boot_info, {path-on-card: entry}) for the whole tree.

    Geometry comes from the boot sector, not the constants above.
    Entries carry the long name as the key where there is one, the
    8.3 ``short_name`` stock FILESVC delivers, and file data
    followed through the first FAT, so files the guest wrote or
    extended (logs, configs) come back too.
    """
    with open(path, "rb") as f:
        boot = f.read(SECTOR)
        sector, spc, reserved, nfats = struct.unpack_from(
            "<HBHB", boot, 11)
        total, fat_sectors = struct.unpack_from("<II", boot, 32)
        root_cluster = struct.unpack_from("<I", boot, 44)[0]
        data_offset = reserved + nfats * fat_sectors
        f.seek(reserved * sector)
        fat_raw = f.read(fat_sectors * sector)
        fat = struct.unpack(f"<{len(fat_raw) // 4}I", fat_raw)

        def chain(cluster):
            out, seen = [], set()
            while 2 <= cluster < 0x0FFFFFF8 and cluster not in seen:
                seen.add(cluster)
                out.append(cluster)
                cluster = fat[cluster] & 0x0FFFFFFF \
                    if cluster < len(fat) else EOC
            return out

        def data_of(cluster, size=None):
            out = b""
            for c in chain(cluster):
                f.seek((data_offset + (c - 2) * spc) * sector)
                out += f.read(spc * sector)
            return out if size is None else out[:size]

        def parse_dir(cluster, prefix, seen, out):
            lfn = {}
            raw = data_of(cluster)
            for off in range(0, len(raw) - 31, 32):
                e = raw[off:off + 32]
                if e[0] == 0x00:
                    break
                if e[0] == 0xE5:
                    lfn = {}
                    continue
                if e[11] == ATTR_LONG_NAME:
                    units = [struct.unpack_from("<H", e, o)[0]
                             for o in (1, 3, 5, 7, 9, 14, 16, 18,
                                       20, 22, 24, 28, 30)]
                    lfn[e[0] & 0x1F] = units
                    continue
                name_units = [u for i in sorted(lfn) for u in lfn[i]]
                lfn = {}
                if e[11] & 0x08:                  # volume label
                    continue
                long = ""
                for u in name_units:
                    if u in (0, 0xFFFF):
                        break
                    long += chr(u)
                short = _short_text(e[:11])
                name = long or short
                if name in (".", ".."):
                    continue
                first = (struct.unpack_from("<H", e, 20)[0] << 16
                         | struct.unpack_from("<H", e, 26)[0])
                is_dir = bool(e[11] & ATTR_DIRECTORY)
                size = struct.unpack_from("<I", e, 28)[0]
                out[prefix + name] = {
                    "attributes": e[11], "is_dir": is_dir,
                    "first_cluster": first, "data_length": size,
                    "short_name": short,
                    "data": b"" if is_dir else data_of(first, size)}
                if is_dir and first not in seen:
                    seen.add(first)
                    parse_dir(first, prefix + name + "/", seen, out)

        entries = {}
        parse_dir(root_cluster, "", {root_cluster}, entries)
    return ({"sectors": total, "sectors_per_cluster": spc,
             "fat_sectors": fat_sectors, "fats": nfats,
             "root_cluster": root_cluster,
             "clusters": (total - data_offset) // spc}, entries)


# ------------------------------------------------------------------- CLI

USAGE = """\
usage:
  fat32.py build <image> [--dir Z6] <file>... [--dir /] <file>...
  fat32.py build <image> Z6/PIXEL.PATCH=local.patch [--mkdir DCIM]
  fat32.py list <image>
  fat32.py extract <image> Z6/WL.LOG [output | -]

build: --dir sets the card directory for the bare files that follow it
(--dir / returns to the root); CARD/PATH=LOCAL places one file
explicitly; --mkdir adds an empty directory.
extract: the long or the short name, case-insensitively; output
defaults to the file's name in the current directory, - is stdout."""


def _cmd_build(args):
    import os, sys
    if not args:
        sys.exit(USAGE)
    image, rest = args[0], args[1:]
    prefix, files, i = "", [], 0
    while i < len(rest):
        token = rest[i]
        i += 1
        if token in ("--dir", "--mkdir") or \
                token.startswith(("--dir=", "--mkdir=")):
            option, _, value = token.partition("=")
            if not value:
                if i >= len(rest):
                    sys.exit(f"{option} needs a directory\n{USAGE}")
                value = rest[i]
                i += 1
            if option == "--dir":
                prefix = "" if value.strip("/") in ("", ".") \
                    else "/".join(_split_path(value)) + "/"
            else:
                files.append((value, None))
        elif "=" in token and not os.path.exists(token):
            card, _, local = token.partition("=")
            files.append((card, open(local, "rb").read()))
        else:
            files.append((prefix + os.path.basename(token.rstrip("/")),
                          open(token, "rb").read()))
    info = build_image(image, files)
    for name, cluster in info["directories"]:
        print(f"{name}/  cluster {cluster}")
    for name, size, cluster, short in info["files"]:
        print(f"{name}  {size} bytes  cluster {cluster}  "
              f"short {short}")
    print(f"{image}: {len(info['files'])} files, "
          f"{info['allocated_clusters']} clusters allocated "
          f"of {info['cluster_count']}")


def _cmd_list(args):
    import sys
    if len(args) != 1:
        sys.exit(USAGE)
    _, entries = parse_image(args[0])
    for name, e in entries.items():
        if e["is_dir"]:
            print(f"{name}/  cluster {e['first_cluster']}")
        else:
            print(f"{name}  {e['data_length']} bytes  "
                  f"cluster {e['first_cluster']}  "
                  f"short {e['short_name']}")


def _cmd_extract(args):
    import os, sys
    if len(args) not in (2, 3):
        sys.exit(USAGE)
    _, entries = parse_image(args[0])
    wanted = args[1].strip("/")
    match = None
    for name, e in entries.items():
        short = name.rpartition("/")[0]
        short = (short + "/" if short else "") + e["short_name"]
        if wanted.upper() in (name.upper(), short.upper()):
            match = e
            break
    if match is None:
        sys.exit(f"{wanted} not on {args[0]}; on card: "
                 + (", ".join(entries) or "(empty)"))
    if match["is_dir"]:
        sys.exit(f"{wanted} is a directory")
    output = args[2] if len(args) == 3 else os.path.basename(wanted)
    if output == "-":
        sys.stdout.buffer.write(match["data"])
    else:
        with open(output, "wb") as f:
            f.write(match["data"])
        print(f"{wanted} -> {output} ({len(match['data'])} bytes)")


if __name__ == "__main__":
    import sys
    argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
    elif argv and argv[0] == "build":
        _cmd_build(argv[1:])
    elif argv and argv[0] == "list":
        _cmd_list(argv[1:])
    elif argv and argv[0] == "extract":
        _cmd_extract(argv[1:])
    else:
        sys.exit(USAGE)
