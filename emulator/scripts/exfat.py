#!/usr/bin/env python3
"""Minimal spec-compliant exFAT image builder + parser, with subdirectories.

240 MiB, 512 B sectors, 32 KiB clusters, 1 FAT, superfloppy (no MBR).
Layout: boot region 24 sectors, FAT at 24 (104 sectors), cluster heap
at sector 128. Clusters: 2=bitmap, 3..=upcase, then root dir, then the
tree depth-first in insertion order.
Host-side only; used to build the virtual card and extract files written by the guest.

Paths on the card use '/' (``Z6/PIXEL.PATCH``, any depth); parent
directories are created as needed. Command line:

  exfat.py build <image> [--dir Z6] <file>... [--dir /] <file>...
  exfat.py build <image> Z6/PIXEL.PATCH=local.patch [--mkdir DCIM]
  exfat.py list <image>
  exfat.py extract <image> Z6/WL.LOG [output | -]
  exfat.py <image> <file> [name-on-card]      (legacy single-file form)

In ``build``, ``--dir`` sets the card directory for the bare files that
follow it (``--dir /`` returns to the root); ``CARD/PATH=LOCAL`` places
one file explicitly; ``--mkdir`` adds an empty directory.
"""
import struct

SECTOR = 512
# 240 MiB: cluster count 7678 -> bitmap 960 bytes. (256 MiB gave 8190
# clusters -> bitmap exactly 1024 bytes = 2 sectors, which trips a Nikon
# FS boundary bug in bitmap scan 0x10264c7c: remainder sb becomes -1 and
# it fetches a bitmap sector past the end, mount fails 0x80000061.)
TOTAL_SECTORS = 240 * 1024 * 1024 // SECTOR      # 491520
SPC_SHIFT = 6                                     # 64 sectors = 32 KiB
SPC = 1 << SPC_SHIFT
CLUSTER_BYTES = SPC * SECTOR
FAT_OFFSET = 24
FAT_LENGTH = 104
HEAP_OFFSET = 128
CLUSTER_COUNT = (TOTAL_SECTORS - HEAP_OFFSET) // SPC
SERIAL = 0x5A365052
ATTR_DIRECTORY = 0x10
ATTR_ARCHIVE = 0x20
# 2026-12-12 22:00:00 exFAT timestamp
TS = ((2026 - 1980) << 25) | (12 << 21) | (12 << 16) | (22 << 11)


def boot_checksum(boot_region_11_sectors: bytes) -> int:
    s = 0
    for i, b in enumerate(boot_region_11_sectors):
        if i in (106, 107, 112):
            continue
        s = (((s << 31) | (s >> 1)) + b) & 0xFFFFFFFF
    return s


def upcase_table() -> bytes:
    """Compressed exFAT upcase table (BMP, python str.upper mappings)."""
    entries = []
    i = 0
    while i < 0x10000:
        ch = chr(i)
        up = ch.upper()
        mapped = ord(up) if len(up) == 1 and ord(up) != i else None
        if mapped is None:
            j = i
            while j < 0x10000:
                c = chr(j); u = c.upper()
                if len(u) == 1 and ord(u) != j:
                    break
                j += 1
            run = j - i
            while run:
                n = min(run, 0xFFFF)
                entries += [0xFFFF, n]
                run -= n
            i = j
        else:
            entries.append(mapped)
            i += 1
    return struct.pack(f'<{len(entries)}H', *entries)


def table_checksum(data: bytes) -> int:
    s = 0
    for b in data:
        s = (((s << 31) | (s >> 1)) + b) & 0xFFFFFFFF
    return s


def name_hash(name: str) -> int:
    s = 0
    for ch in name.upper():
        for b in struct.pack('<H', ord(ch)):
            s = (((s << 15) | (s >> 1)) + b) & 0xFFFF
    return s


def entry_checksum(entries: bytes) -> int:
    s = 0
    for i, b in enumerate(entries):
        if i in (2, 3):
            continue
        s = (((s << 15) | (s >> 1)) + b) & 0xFFFF
    return s


def cluster_offset(cluster: int) -> int:
    return (HEAP_OFFSET + (cluster - 2) * SPC) * SECTOR


# ------------------------------------------------------------------ tree

def _split_path(path):
    """'Z6/PIXEL.PATCH' -> (['Z6', 'PIXEL.PATCH'], False); a trailing
    '/' marks a directory. A leading '/' is allowed and means the root."""
    is_dir = path.endswith('/')
    parts = [p for p in path.strip('/').split('/') if p]
    if not parts:
        raise ValueError(f'empty path on card: {path!r}')
    for part in parts:
        if part in ('.', '..') or len(part) > 255 or \
                any(ord(c) < 0x20 or c in '"*:<>?\\|' for c in part):
            raise ValueError(f'invalid exFAT name {part!r} in {path!r}')
    return parts, is_dir


def _node(name, data):
    # data is None for a directory, bytes for a file
    return {'name': name, 'data': data, 'children': [],
            'first': 0, 'clusters': 0}


def _insert(root, path, data):
    parts, marked_dir = _split_path(path)
    if marked_dir:
        if data:
            raise ValueError(f'{path!r} ends in / but carries file data')
        data = None
    node = root
    for depth, part in enumerate(parts):
        last = depth == len(parts) - 1
        child = next((c for c in node['children']
                      if c['name'].upper() == part.upper()), None)
        if child is None:
            child = _node(part, data if last else None)
            node['children'].append(child)
        elif last:
            if child['data'] is not None or data is not None:
                raise ValueError(f'duplicate or conflicting path: {path!r}')
            # directory named again (e.g. --mkdir after files): keep it
        elif child['data'] is not None:
            raise ValueError(f'{part!r} in {path!r} is a file, not a directory')
        node = child


def _entry_set_size(name):
    return 32 * (2 + (len(name) + 14) // 15)


def _entry_set(node):
    """0x85 file entry + 0xC0 stream extension + 0xC1 name entries."""
    name = node['name']
    is_dir = node['data'] is None
    if is_dir:
        # exFAT: a directory's data length is a multiple of the cluster
        # size, and its valid length equals it (all clusters are valid).
        valid_len = data_len = node['clusters'] * CLUSTER_BYTES
    else:
        valid_len = data_len = len(node['data'])
    name_entries = (len(name) + 14) // 15
    fe = bytearray(32)
    fe[0] = 0x85; fe[1] = 1 + name_entries
    struct.pack_into('<H', fe, 4, ATTR_DIRECTORY if is_dir else ATTR_ARCHIVE)
    struct.pack_into('<I', fe, 8, TS)
    struct.pack_into('<I', fe, 12, TS)
    struct.pack_into('<I', fe, 16, TS)
    se = bytearray(32)
    se[0] = 0xC0; se[1] = 0x03                       # alloc + NoFatChain
    se[3] = len(name)
    struct.pack_into('<H', se, 4, name_hash(name))
    struct.pack_into('<Q', se, 8, valid_len)          # valid data length
    struct.pack_into('<I', se, 20, node['first'])
    struct.pack_into('<Q', se, 24, data_len)          # data length
    entries = bytearray(fe + se)
    for k in range(name_entries):
        ne = bytearray(32); ne[0] = 0xC1; ne[1] = 0
        chunk = name[k * 15:(k + 1) * 15]
        ne[2:2 + len(chunk) * 2] = chunk.encode('utf-16-le')
        entries += ne
    struct.pack_into('<H', entries, 2, entry_checksum(bytes(entries)))
    return bytes(entries)


def _walk(node, prefix=''):
    """(path, node) for every node below ``node``, depth-first."""
    for child in node['children']:
        path = prefix + child['name']
        yield path, child
        if child['data'] is None:
            yield from _walk(child, path + '/')


def build_image(path, files):
    """files: list of (path-on-card, bytes). A path may contain '/'
    (``Z6/PIXEL.PATCH``); parent directories are created as needed.
    ``(path, None)`` or a trailing '/' adds an empty directory.
    Root-only input produces exactly the image the root-only builder did."""
    root = _node('', None)
    for name, data in files:
        _insert(root, name, data)

    img = bytearray(TOTAL_SECTORS * SECTOR)
    upcase = upcase_table()
    bitmap_cluster = 2
    upcase_cluster = 3
    upcase_clusters = (len(upcase) + CLUSTER_BYTES - 1) // CLUSTER_BYTES
    root_cluster = upcase_cluster + upcase_clusters

    # Allocate depth-first: a directory, then its children in order.
    # The root also carries the label/bitmap/upcase entries (3 x 32 B).
    next_cluster = root_cluster

    def allocate(node, extra_entries=0):
        nonlocal next_cluster
        if node['data'] is None:
            size = extra_entries + sum(_entry_set_size(c['name'])
                                       for c in node['children'])
        else:
            size = len(node['data'])
        node['clusters'] = max(1, (size + CLUSTER_BYTES - 1) // CLUSTER_BYTES)
        node['first'] = next_cluster
        next_cluster += node['clusters']
        for child in node['children']:
            allocate(child)

    allocate(root, extra_entries=3 * 32)
    if next_cluster - 2 > CLUSTER_COUNT:
        raise ValueError(f'contents need {next_cluster - 2} clusters, '
                         f'image holds {CLUSTER_COUNT}')
    allocated = next_cluster - 2  # clusters 2..next_cluster-1

    # --- boot sector ---
    bs = bytearray(SECTOR)
    bs[0:3] = b'\xeb\x76\x90'
    bs[3:11] = b'EXFAT   '
    struct.pack_into('<Q', bs, 64, 0)                    # partition offset
    struct.pack_into('<Q', bs, 72, TOTAL_SECTORS)        # volume length
    struct.pack_into('<I', bs, 80, FAT_OFFSET)
    struct.pack_into('<I', bs, 84, FAT_LENGTH)
    struct.pack_into('<I', bs, 88, HEAP_OFFSET)
    struct.pack_into('<I', bs, 92, CLUSTER_COUNT)
    struct.pack_into('<I', bs, 96, root_cluster)
    struct.pack_into('<I', bs, 100, SERIAL)
    struct.pack_into('<H', bs, 104, 0x0100)              # fs revision 1.0
    struct.pack_into('<H', bs, 106, 0)                   # volume flags
    bs[108] = 9                                          # bytes/sector shift
    bs[109] = SPC_SHIFT
    bs[110] = 1                                          # num FATs
    bs[111] = 0x80                                       # drive select
    bs[112] = max(1, allocated * 100 // CLUSTER_COUNT)   # percent in use
    bs[510:512] = b'\x55\xaa'
    # sectors 1-8 extended boot (sig at end), 9 OEM, 10 reserved
    region = bytearray(11 * SECTOR)
    region[0:SECTOR] = bs
    for s in range(1, 9):
        region[s * SECTOR + 510:s * SECTOR + 512] = b'\x55\xaa'
    cks = boot_checksum(bytes(region))
    cks_sector = struct.pack('<I', cks) * (SECTOR // 4)
    img[0:11 * SECTOR] = region
    img[11 * SECTOR:12 * SECTOR] = cks_sector
    img[12 * SECTOR:23 * SECTOR] = region
    img[23 * SECTOR:24 * SECTOR] = cks_sector

    # --- FAT ---
    # Entries say NoFatChain (everything is contiguous), but the chains
    # are written anyway: the stock filesystem may clear the flag when it
    # extends a file or directory, and the root has no entry at all.
    fat = [0] * (FAT_LENGTH * SECTOR // 4)
    fat[0] = 0xFFFFFFF8
    fat[1] = 0xFFFFFFFF
    def chain(first, n):
        for k in range(n):
            fat[first + k] = first + k + 1 if k < n - 1 else 0xFFFFFFFF
    chain(bitmap_cluster, 1)
    chain(upcase_cluster, upcase_clusters)
    chain(root['first'], root['clusters'])
    for _, node in _walk(root):
        chain(node['first'], node['clusters'])
    img[FAT_OFFSET * SECTOR:(FAT_OFFSET + FAT_LENGTH) * SECTOR] = \
        struct.pack(f'<{len(fat)}I', *fat)

    # --- bitmap ---
    bitmap = bytearray(CLUSTER_BYTES)
    for c in range(2, next_cluster):
        bitmap[(c - 2) // 8] |= 1 << ((c - 2) % 8)
    bitmap_len = (CLUSTER_COUNT + 7) // 8
    img[cluster_offset(bitmap_cluster):cluster_offset(bitmap_cluster) + len(bitmap)] = bitmap

    # --- upcase ---
    img[cluster_offset(upcase_cluster):cluster_offset(upcase_cluster) + len(upcase)] = upcase

    # --- root dir head: label, bitmap, upcase ---
    head = bytearray()
    e = bytearray(32); e[0] = 0x83; e[1] = 4
    e[2:10] = 'Z6VCARD'.encode('utf-16-le')[:8]
    head += e
    e = bytearray(32); e[0] = 0x81; e[1] = 0
    struct.pack_into('<I', e, 20, bitmap_cluster)
    struct.pack_into('<Q', e, 24, bitmap_len)
    head += e
    e = bytearray(32); e[0] = 0x82
    # Nikon FS mount (0x10256ebe) checksums only data_length-2 bytes of
    # the upcase table (verified in z6-qemu: computed checksum matched
    # table[:len-2]). Pad the table with 2 zero bytes and declare the
    # padded length, keeping the entry checksum over the real table.
    struct.pack_into('<I', e, 4, table_checksum(upcase))
    struct.pack_into('<I', e, 20, upcase_cluster)
    struct.pack_into('<Q', e, 24, len(upcase) + 2)
    head += e

    # --- directories and file data ---
    def write_dir(node, prefix=b''):
        data = bytearray(prefix)
        for child in node['children']:
            data += _entry_set(child)
        off = cluster_offset(node['first'])
        img[off:off + len(data)] = data   # rest of the clusters stay zero

    write_dir(root, bytes(head))
    for _, node in _walk(root):
        if node['data'] is None:
            write_dir(node)
        else:
            off = cluster_offset(node['first'])
            img[off:off + len(node['data'])] = node['data']

    with open(path, 'wb') as f:  # sparse: skip all-zero 64 KiB chunks
        for off in range(0, len(img), 65536):
            chunk = img[off:off + 65536]
            if any(chunk):
                f.seek(off); f.write(chunk)
        f.truncate(len(img))
    return {'root_cluster': root_cluster, 'upcase_len': len(upcase),
            'upcase_clusters': upcase_clusters, 'bitmap_len': bitmap_len,
            'allocated_clusters': allocated,
            'directories': [(p, n['first']) for p, n in _walk(root)
                            if n['data'] is None],
            'files': [(p, len(n['data']), n['first']) for p, n in _walk(root)
                      if n['data'] is not None]}


# ------------------------------------------------------------------ parse

class _Volume:
    def __init__(self, path):
        with open(path, 'rb') as f:
            self.img = f.read()
        img = self.img
        assert img[3:11] == b'EXFAT   ', img[3:11]
        (self.fat_off, self.fat_len, self.heap, self.ccount,
         self.root_c) = struct.unpack_from('<IIIII', img, 80)
        self.spc = 1 << img[109]
        self.cluster_bytes = self.spc * SECTOR
        self.fat = struct.unpack_from(f'<{self.fat_len * SECTOR // 4}I',
                                      img, self.fat_off * SECTOR)

    def info(self):
        return {'fat_offset': self.fat_off, 'fat_length': self.fat_len,
                'heap_offset': self.heap, 'cluster_count': self.ccount,
                'root_cluster': self.root_c, 'spc': self.spc}

    def _cluster(self, c):
        off = (self.heap + (c - 2) * self.spc) * SECTOR
        return self.img[off:off + self.cluster_bytes]

    def chain_data(self, first, length, no_fat_chain):
        """``length`` bytes from ``first``; length None follows the FAT
        chain to its end (the root directory has no recorded length)."""
        out = bytearray(); c = first; seen = set()
        while 2 <= c < 2 + self.ccount and c not in seen and \
                (length is None or len(out) < length):
            seen.add(c)
            out += self._cluster(c)
            c = c + 1 if no_fat_chain else self.fat[c]
        return bytes(out if length is None else out[:length])

    def parse_dir(self, data):
        """Entry sets in one directory's bytes, in on-card order.
        Deleted entries (type without 0x80) and the label/bitmap/upcase
        entries are skipped; 0x00 ends the directory."""
        entries = []
        i = 0
        while i + 32 <= len(data):
            t = data[i]
            if t == 0:
                break
            if t != 0x85:
                i += 32
                continue
            secondary = data[i + 1]
            attributes = struct.unpack_from('<H', data, i + 4)[0]
            stream = None; name_bytes = b''
            for k in range(secondary):
                e = data[i + 32 * (k + 1):i + 32 * (k + 2)]
                if e[0] == 0xC0:
                    stream = e
                elif e[0] == 0xC1:
                    name_bytes += e[2:32]
                # other secondaries (vendor etc.) carry nothing we need
            if stream is None:
                raise ValueError('file entry without a stream extension')
            flags, name_len = stream[1], stream[3]
            valid_len = struct.unpack_from('<Q', stream, 8)[0]
            first = struct.unpack_from('<I', stream, 20)[0]
            data_len = struct.unpack_from('<Q', stream, 24)[0]
            entries.append({
                'name': name_bytes[:name_len * 2].decode('utf-16-le'),
                'attributes': attributes,
                'is_dir': bool(attributes & ATTR_DIRECTORY),
                'first_cluster': first, 'data_length': data_len,
                'valid_length': valid_len, 'flags': flags})
            i += 32 * (1 + secondary)
        return entries

    def entry_data(self, entry):
        if entry['is_dir'] or not entry['first_cluster']:
            return b''
        return self.chain_data(entry['first_cluster'], entry['data_length'],
                               bool(entry['flags'] & 2))

    def dir_bytes(self, entry):
        # A directory the guest created or extended may follow the FAT
        # instead of NoFatChain; either way its length is cluster-sized.
        length = max(entry['data_length'],
                     self.cluster_bytes if entry['first_cluster'] else 0)
        return self.chain_data(entry['first_cluster'], length,
                               bool(entry['flags'] & 2))


def parse_root(path):
    """(boot_info, {name: entry}) for the root directory only. Each entry
    carries first_cluster/data_length/valid_length/flags/data, plus
    attributes/is_dir; a directory's data is b'' (use parse_image)."""
    vol = _Volume(path)
    files = {}
    for entry in vol.parse_dir(vol.chain_data(vol.root_c, None, False)):
        entry['data'] = vol.entry_data(entry)
        files[entry.pop('name')] = entry
    return vol.info(), files


def parse_image(path):
    """(boot_info, {path-on-card: entry}) for the whole tree, depth-first
    in on-card order, directories included (data b''). File data follows
    NoFatChain or the FAT as the entry says, so files the guest wrote or
    extended (logs, configs) come back too."""
    vol = _Volume(path)
    out = {}

    def recurse(data, prefix, seen):
        for entry in vol.parse_dir(data):
            name = entry.pop('name')
            entry['data'] = vol.entry_data(entry)
            out[prefix + name] = entry
            if entry['is_dir'] and entry['first_cluster'] not in seen:
                seen.add(entry['first_cluster'])
                recurse(vol.dir_bytes(entry), prefix + name + '/', seen)

    recurse(vol.chain_data(vol.root_c, None, False), '', {vol.root_c})
    return vol.info(), out


# ------------------------------------------------------------------ CLI

USAGE = """\
usage:
  exfat.py build <image> [--dir Z6] <file>... [--dir /] <file>...
  exfat.py build <image> Z6/PIXEL.PATCH=local.patch [--mkdir DCIM]
  exfat.py list <image>
  exfat.py extract <image> Z6/WL.LOG [output | -]
  exfat.py <image> <file> [name-on-card]      (legacy single-file form)

build: --dir sets the card directory for the bare files that follow it
(--dir / returns to the root); CARD/PATH=LOCAL places one file
explicitly; --mkdir adds an empty directory.
extract: output defaults to the file's name in the current directory;
- writes to stdout."""


def _cmd_build(args):
    import os, sys
    if not args:
        sys.exit(USAGE)
    image, rest = args[0], args[1:]
    prefix = ''
    files = []
    i = 0
    while i < len(rest):
        token = rest[i]; i += 1
        if token in ('--dir', '--mkdir') or token.startswith(('--dir=', '--mkdir=')):
            option, _, value = token.partition('=')
            if not value:
                if i >= len(rest):
                    sys.exit(f'{option} needs a directory\n{USAGE}')
                value = rest[i]; i += 1
            if option == '--dir':
                prefix = '' if value.strip('/') in ('', '.') \
                    else '/'.join(_split_path(value)[0]) + '/'
            else:
                files.append((value, None))
        elif '=' in token and not os.path.exists(token):
            card, _, local = token.partition('=')
            files.append((card, open(local, 'rb').read()))
        else:
            files.append((prefix + os.path.basename(token.rstrip('/')),
                          open(token, 'rb').read()))
    info = build_image(image, files)
    for name, cluster in info['directories']:
        print(f'{name}/  cluster {cluster}')
    for name, size, cluster in info['files']:
        print(f'{name}  {size} bytes  cluster {cluster}')
    n_dirs = len(info['directories'])
    print(f"{image}: {len(info['files'])} files, {n_dirs} "
          f"{'directory' if n_dirs == 1 else 'directories'}, "
          f"{info['allocated_clusters']} clusters allocated")


def _cmd_list(args):
    import sys
    if len(args) != 1:
        sys.exit(USAGE)
    _, entries = parse_image(args[0])
    for name, e in entries.items():
        if e['is_dir']:
            print(f"{name}/  cluster {e['first_cluster']}")
        else:
            print(f"{name}  {e['data_length']} bytes  "
                  f"cluster {e['first_cluster']}")


def _cmd_extract(args):
    import os, sys
    if len(args) not in (2, 3):
        sys.exit(USAGE)
    _, entries = parse_image(args[0])
    wanted = args[1].strip('/')
    match = next((e for n, e in entries.items()
                  if n.upper() == wanted.upper()), None)
    if match is None:
        sys.exit(f'{wanted} not on {args[0]}; on card: '
                 + (', '.join(entries) or '(empty)'))
    if match['is_dir']:
        sys.exit(f'{wanted} is a directory')
    output = args[2] if len(args) == 3 else os.path.basename(wanted)
    if output == '-':
        sys.stdout.buffer.write(match['data'])
    else:
        with open(output, 'wb') as f:
            f.write(match['data'])
        print(f"{wanted} -> {output} ({len(match['data'])} bytes)")


if __name__ == '__main__':
    import os, sys, hashlib
    argv = sys.argv[1:]
    if argv and argv[0] in ('-h', '--help'):
        print(USAGE)
    elif argv and argv[0] == 'build':
        _cmd_build(argv[1:])
    elif argv and argv[0] == 'list':
        _cmd_list(argv[1:])
    elif argv and argv[0] == 'extract':
        _cmd_extract(argv[1:])
    elif len(argv) >= 2:
        # legacy: exfat.py <image> <file> [name-on-card]
        probe = open(argv[1], 'rb').read()
        name = argv[2] if len(argv) > 2 else os.path.basename(argv[1])
        info = build_image(argv[0], [(name, probe)])
        print(info)
        print('sha256', hashlib.sha256(open(argv[0], 'rb').read()).hexdigest())
        bi, files = parse_root(argv[0])
        print(bi)
        for n, f in files.items():
            print(n, f['first_cluster'], f['data_length'],
                  hashlib.sha256(f['data']).hexdigest())
    else:
        sys.exit(USAGE)
