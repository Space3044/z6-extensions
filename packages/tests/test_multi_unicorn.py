#!/usr/bin/env python3
"""Unicorn multi-package + menu-host loader tests (guest Thumb).

Calls multi_run with FILESVC hooked: op24 scandir is simulated at
the shell boundary (0x1027de54) with the documented attr-mask
filter semantics, but the collect callback itself executes as
real guest code (RAM stub -> cave collect_cb) per directory
entry, exactly as the FILESVC task would invoke it. Menu RAM
structures are the stock scatter image; slot writers / binder /
refresh / preset / GetInfoData are hooked like
test_level3_unicorn. Cases: no package, MENU only, SLOW only
(dep S=11), MENU+SLOW (+slow cycle to 900 via own_cb0 chain and
handler), MENU+badCRC+SLOW isolation, duplicate MENU (S=10),
legacy WL alone, legacy WL+MENU+SLOW (resource S=12 + dep S=11),
lowercase names + attr=0/archive two-pass dedup + sorting,
>16 truncation (S=14 log), INIT-failure stop (legacy WL renamed
A.PATCH sorts first, MENU INIT already -> S=0e, SLOW not tried),
SLOW INIT fingerprint DEP/ALREADY/BAD via direct TAIL calls,
MENU ALREADY magic via second INIT-state.

Menu-host era (2026-12-13): MENU.PATCH retired (host pre-registers
page0/slots/IDs, old MENU/WL S=12); SLOW/DEMO register rows, host
finalize builds page; MENUHOST log line last.  Top-level tab era
(2026-12-13): finalize appends an 8th tab row (page 1, dest own
page 0, icon-set 7, 52 px pitch) instead of the Setup entry row;
Setup stays stock 36 rows.  Cases below cover
0/1/2 rows, order_key sort, switch summary/override, bad-package
isolation, old MENU S=12, old resident S=05, 6th row ERR_FULL
magic without cascade, INIT-failure stop still finalizes, B-cave
edit forbidden S=13, register API error codes.

Clean release (resident b569d950): mock heap is camera RAM
0xc3xxxxxx (slow/toplcd/sound state derivation rejects other
top nibbles, which left SLOW OFF), menu block is 14080B, SLOW
INIT set_enabled(0) (ext default OFF, countdown ON;
no lazy 122 build until toggled ON) asserted in-block, ext
tier is DSID 0x204 grid state read by current_tier(), and
toggle-OFF on an ext tier defers through the 30ms off_cb
DSID reset.  SLOW v6 persists the switch in SLOW.CFG
(2026-12-15): slow-cfg-off/on/corrupt cases below assert the
real loader+host boot state (enabled/stable/getter count)
and that a menu toggle writes the config a fresh boot reads
back.  Retired MENU/WL/sample packages get an in-memory
resident-header bump so S=12/S=13/truncation coverage remains;
old-resident S=05 is fed as-is.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import BUILD, PKGS  # noqa: E402
import retired_menu_fixture as m  # noqa: E402
import pack_patch as _sample  # noqa: E402  (loader sample)
import menu_host as host  # noqa: E402
import hud_host as hud  # noqa: E402
from meta_section import PKG_DEM2, PKG_HOST, PKG_SLOW  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE  # noqa
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_R6,
                               UC_ARM_REG_SP)

EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
# resident changes with any cave/host edit (DCIM fallback
# 2026-12-16); level3 packages are repacked against it.
MULTI_RUN = int(MANIFEST["symbols"]["multi_run"], 16)
STACK = 0x50000000
# Heap must be camera RAM (top nibble 0xc): slow/toplcd/sound
# state derivation validates the menu block pointer that way
# (slow_state fallback [page0+0x24]); a 0x6xxxxxxx mock heap
# makes the lazy 122 build fail-closed, SLOW stays OFF.
HEAP = 0xC3000000
CLIENT = 0x61000000
ENTRY = 0x62000000
SENTINEL = 0x70000000
SCAN_RET = 0x70001000
RAM_BASE = 0xC1800000
ALL_SLOTS = tuple(range(277, 300))


def pkg(name):
    return (PKGS / name).read_bytes()


def repack_resident(data):
    """Retired/sample packages on disk carry a pre-rewrite
    resident_id (only current packages were rebuilt for
    b569d950).  Bump only the header resident field
    so MENU/WL still exercise host pre-registration S=12, the
    sample still loads for truncation, and badforbidden still
    hits S=13, instead of all collapsing to S=05.  Body/CRC
    untouched.  Old-resident S=05 is covered separately by
    OLD_SLOW below, fed as-is."""
    data = bytearray(data)
    struct.pack_into("<I", data, 8, MANIFEST["resident_id"])
    return bytes(data)


# Retired MENU / combined WL fixtures are regenerated from
# retired_menu_fixture.py against the current manifest (no
# prebuilt binaries in this repository); the loader sample and
# its forbidden-edit variant come from the loader's pack_patch.
_eg = m.EG()
_setup, _template = m.parse_setup(_eg), m.parse_template(_eg)
MENU = m.pack(MANIFEST["resident_id"], _setup, _template,
              variant="menu")[0]  # retired: S=12 vs host
SLOW = pkg("SLOW.PATCH")
SLOW_BAD = pkg("SLOW-badcrc.PATCH")
DEMO = pkg("DEMO.PATCH")
SOUND = pkg("SOUND.PATCH")
JOY = pkg("JOY.PATCH")
PIXEL = pkg("PIXEL.PATCH")
WL = m.pack(MANIFEST["resident_id"], _setup, _template)[0]
SAMP = _sample.pack(MANIFEST["resident_id"])
BADFORBIDDEN_B = _sample.pack(MANIFEST["resident_id"],
                              bad_orig="forbidden_b")
# Old-resident case: the current SLOW body stamped with a
# resident that is not this build's.  The loader rejects on the
# header alone (S=05, zero writes), so no historical binary is
# needed to cover it.
OLD_SLOW = bytearray(SLOW)
struct.pack_into("<I", OLD_SLOW, 8, MANIFEST["resident_id"] ^ 1)
OLD_SLOW = bytes(OLD_SLOW)


class Run:
    """One multi_run over a virtual card: {name: (bytes, attr)}."""

    def __init__(self, files, dir_order=None, lang=26):
        self.lang = lang  # getter 0x10409234(0x1100): 26 CN
        self.tick = 100000  # stock tick 0x104026c0 mock
        self.hud_live = False  # True: commit hook executes
        self.hud_children = {}  # root -> widget (find/attach)
        self.files = files
        self.order = dir_order or list(files)
        self.log = b""
        self.events = []
        self.heap = HEAP
        self.allocs = []      # (ptr, size) for canary checks
        self.fds = {}
        self.next_fd = 3
        self.scan = None
        # DSID state: 0x204 Tv24 at stock 30", 0x20d mode 0.
        # GetInfoData reads it; DSID batch writes update it
        # (slow off_cb reset to -120).  Tests simulate dial
        # ext-tier selection by writing dsid[0x204] directly,
        # as stock stepping does in the rewrite host design.
        self.dsid = {0x204: -120, 0x20D: 0}
        eg = m.EG()
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(m.EG_BASE, EG)
        uc.mem_map(0x0, 0x10000)
        for idx in (0x101, 0x115):
            uc.mem_write(idx * 4, struct.pack("<I", (idx << 20) | 0xC426))
        uc.mem_map(RAM_BASE, 0x900000)
        uc.mem_map(0xCC42F000, 0x1000)  # stable-word alias
        uc.mem_map(0xCD5F9000, 0x10000)  # video diag alias
        uc.mem_map(0xC2900000, 0x100000)  # toplcd attr array
        uc.mem_map(0xC24CC000, 0x1000)  # photo/video byte (PIXEL v53 cancel, AF)
        for i in range(0x22):
            uc.mem_write(0xC29A8554 + i * 4, struct.pack("<i", -1))
        uc.mem_write(0xC29A8554 + 4, struct.pack("<i", 2))  # 30"
        uc.mem_write(RAM_BASE, eg.rom(m.SCATTER_SRC, 0x101400))
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(HEAP, 0x800000)
        uc.mem_map(CLIENT, 0x10000)
        uc.mem_map(ENTRY, 0x1000)
        uc.mem_map(SENTINEL, 0x2000)
        for slot in ALL_SLOTS:
            uc.mem_write(m.SLOT_TABLE + slot * 12 + 4,
                         struct.pack("<I", 0xC201D000 + slot * 0x33))
        uc.mem_write(m.FONT_BYTE_ADDR, bytes([m.FONT_BYTE_STOCK]))
        uc.mem_write(CLIENT + 0x5C, struct.pack("<i", -1))
        self.open_calls = []
        self.scan_calls = []
        uc.hook_add(UC_HOOK_CODE, self.hook)

    def ret(self, val=0):
        self.uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_PC,
                          self.uc.reg_read(UC_ARM_REG_LR))

    def dir_entries(self, dirpath):
        """[(entry_name, attr, size)] for a guest directory.
        Plain file keys live in A:\\Z6; DCIM keys are
        DCIM/<...>/<name>, subdirs implicit (attr 0x10)."""
        out = []
        seen = set()
        for key in self.order:
            if dirpath == "A:\\Z6":
                if "/" in key:
                    continue
                name, attr = key, self.files[key][1]
                size = len(self.files[key][0])
            elif dirpath == "A:\\DCIM":
                if not key.startswith("DCIM/"):
                    continue
                rest = key[5:]
                if "/" in rest:
                    name, attr, size = rest.split("/")[0], 0x10, 0
                else:
                    name, attr = rest, self.files[key][1]
                    size = len(self.files[key][0])
            elif dirpath.startswith("A:\\DCIM\\"):
                sub = dirpath[8:].replace("\\", "/") + "/"
                if not key.startswith("DCIM/" + sub):
                    continue
                rest = key[5 + len(sub):]
                if "/" in rest:
                    continue
                name, attr = rest, self.files[key][1]
                size = len(self.files[key][0])
            else:
                continue
            if name in seen:
                continue
            seen.add(name)
            out.append((name, attr, size))
        return out

    def scandir_entries(self, mask, dirpath):
        out = []
        for name, attr, size in self.dir_entries(dirpath):
            if attr & mask:
                out.append((name, attr, size))
            elif mask & 0x20:
                continue
            elif attr != 0:
                continue
            else:
                out.append((name, attr, size))
        return out

    @staticmethod
    def norm_key(path):
        p = path.replace("\\", "/")
        if p.startswith("A:/Z6/"):
            return p[6:]
        if p.startswith("A:/"):
            return p[3:]
        return p

    def scan_next(self):
        st = self.scan
        if st["i"] >= len(st["names"]):
            self.scan = None
            self.uc.reg_write(UC_ARM_REG_R0, 0x80000030)
            self.uc.reg_write(UC_ARM_REG_PC, st["lr"])
            return
        name, attr, size = st["names"][st["i"]]
        st["i"] += 1
        entry = bytearray(0x220)
        raw = name.encode()
        entry[:len(raw)] = raw
        entry[0x20E] = attr
        struct.pack_into("<Q", entry, 0x218, size)
        self.uc.mem_write(ENTRY, bytes(entry))
        self.uc.reg_write(UC_ARM_REG_R0, ENTRY)
        self.uc.reg_write(UC_ARM_REG_LR, SCAN_RET | 1)
        self.uc.reg_write(UC_ARM_REG_PC, st["cb"])

    HOOK_PCS = None

    def hook(self, uc, address, size, _):
        pc = address & ~1
        if pc not in self.HOOK_PCS:
            return
        r = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if pc == SCAN_RET:
            if r[0] != 0:      # callback stopped the scan
                st, self.scan = self.scan, None
                uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, st["lr"])
            else:
                self.scan_next()
        elif pc == 0x104078CC:  # open_page(type, id) from enter_sub
            self.open_calls.append((r[0], r[1]))
            self.ret(0)
        elif pc == 0x10405274:  # navigate(943) reopen choice flip
            self.open_calls.append(("nav", r[0]))
            self.ret(0)
        elif pc in (0x10407BFA, 0x10407C06):  # stock up/down move
            self.events.append(("stock_move", pc))
            self.ret(0)
        elif pc == 0x1027DE54:  # scandir shell
            path = bytes(uc.mem_read(r[0], 32)).split(b"\0")[0] \
                .decode()
            assert path in ("A:\\Z6", "A:\\DCIM", "A:\\DCIM\\Z6") \
                or path.startswith("A:\\DCIM\\"), path
            self.scan_calls.append((path, r[1] & 0xFF))
            self.scan = {"names": self.scandir_entries(
                             r[1] & 0xFF, path),
                         "i": 0, "cb": r[2],
                         "lr": uc.reg_read(UC_ARM_REG_LR)}
            self.scan_next()
        elif pc == 0x1027DB32:  # open
            path = bytes(uc.mem_read(r[0], 40)).split(b"\0")[0].decode()
            name = self.norm_key(path)
            if path == "A:\\Z6\\WL.LOG" and r[1] != 0:
                self.log = b""
                fd = self.next_fd; self.next_fd += 1
                self.fds[fd] = ("log", 0)
                self.ret(fd)
            elif r[1] != 0:
                # create/truncate write (CFG/LOG, DCIM install
                # copies, log export): real card behaviour
                attr = self.files[name][1] \
                    if name in self.files else 0x20
                self.files[name] = (b"", attr)
                fd = self.next_fd; self.next_fd += 1
                self.fds[fd] = (name, 0)
                self.ret(fd)
            elif name in self.files:
                fd = self.next_fd; self.next_fd += 1
                self.fds[fd] = (name, 0)
                self.ret(fd)
            elif name == "WL.LOG":
                # log export reads back the captured WL.LOG
                self.files[name] = (self.log, 0x20)
                fd = self.next_fd; self.next_fd += 1
                self.fds[fd] = (name, 0)
                self.ret(fd)
            else:
                self.ret(-1)
        elif pc == 0x1027DCB8:  # unlink shell (op15)
            path = bytes(uc.mem_read(r[0], 40)).split(b"\0")[0].decode()
            name = self.norm_key(path)
            if name in self.files:
                del self.files[name]
                self.order = [k for k in self.order if k != name]
                self.ret(0)
            else:
                self.ret(-1)
        elif pc == 0x1027DC06:  # lseek
            fd, off, whence, out = r
            name, _pos = self.fds[fd]
            pos = len(self.files[name][0]) if whence == 2 else off
            self.fds[fd] = (name, pos)
            uc.mem_write(out, struct.pack("<i", pos))
            self.ret(1)
        elif pc == 0x1027DBA8:  # read
            fd, buf, length, out = r
            name, pos = self.fds[fd]
            data = self.files[name][0][pos:pos + length]
            uc.mem_write(buf, data)
            self.fds[fd] = (name, pos + len(data))
            uc.mem_write(out, struct.pack("<I", len(data)))
            self.ret(0)
        elif pc == 0x1027DBD8:  # write
            fd, buf, length, out = r
            name, pos = self.fds[fd]
            data = bytes(uc.mem_read(buf, length))
            if name == "log":
                self.log += data
            else:
                cur, attr = self.files[name]
                cur = bytearray(cur)
                if pos > len(cur):
                    cur += b"\0" * (pos - len(cur))
                cur[pos:pos + len(data)] = data
                self.files[name] = (bytes(cur), attr)
                self.fds[fd] = (name, pos + len(data))
            uc.mem_write(out, struct.pack("<I", length))
            self.ret(0)
        elif pc == 0x1027DB5C:  # close
            self.ret(0)
        elif pc == 0x10164A44:  # malloc: exact size + 64B canary
            # Page-rounded bump hid the 2026-12-13 menu-host heap
            # overflow (4544B block, subpage writes to 4616).
            ptr = self.heap
            uc.mem_write(ptr + r[0], b"\xa5" * 64)
            self.allocs.append((ptr, r[0]))
            self.heap = (ptr + r[0] + 64 + 15) & ~15
            self.ret(ptr)
        elif pc == 0x10164A56:  # free
            self.ret(0)
        elif pc in (0x100398B0, 0x10039890):
            self.ret(0)
        elif pc == m.UTF16_SLOT_WRITER:
            raw = bytes(uc.mem_read(r[0], 64))
            end = raw.find(b"\0\0")
            if end % 2:
                end = raw.find(b"\0\0", end + 1)
            self.events.append(("utf16", raw[:end].decode("utf-16-le"),
                                r[1], r[2]))
            uc.mem_write(m.FONT_BYTE_ADDR, bytes([m.FONT_BYTE_STOCK]))
            self.ret(0)
        elif pc == m.ASCII_SLOT_WRITER:
            raw = bytes(uc.mem_read(r[0], 64)).split(b"\0")[0]
            self.events.append(("ascii", raw.decode(), r[1], r[2]))
            self.ret(0)
        elif pc == m.GET_WIDGET:
            self.events.append(("get_widget", r[0], r[1]))
            self.ret(STACK + 0x2000)
        elif pc == m.BINDER:
            self.events.append(("binder", r[0], r[1]))
            self.ret(1)
        elif pc == m.FIND_WIDGET:
            self.events.append(("find_widget", r[0], r[1]))
            self.ret(STACK + 0x3000)
        elif pc == m.TEXT_CACHE_INVALIDATE:
            self.events.append(("hud_inval", r[0]))
            self.ret(1)
        elif pc == 0x10058FB4:  # EXMCU send (toplcd flush)
            ctx = bytes(uc.mem_read(r[0], 8))
            chan = bytes(uc.mem_read(r[1], 1))[0]
            field = bytes(uc.mem_read(0xC18FB2E2 + 9, 5))
            self.events.append(("toplcd_send", ctx[0], chan,
                                list(field[:4]), field[4]))
            self.ret(1)
        elif pc == 0x103D4374:  # toplcd mgr_send (snapshot)
            field = bytes(uc.mem_read(0xC18FB2E2 + 7, 7))
            self.events.append(("mgr_send", list(field)))
            self.ret(0)
        elif pc == 0x103D427E:  # toplcd event_set(obj, bit)
            self.events.append(("mgr_event", r[0], r[1]))
            self.ret(0)
        elif pc == 0x1015BEB6:  # DSID batch write (ids, vals, n)
            ids = struct.unpack(f"<{r[2]}i", uc.mem_read(r[0], 4 * r[2]))
            vals = struct.unpack(f"<{r[2]}i",
                                  uc.mem_read(r[1], 4 * r[2]))
            self.dsid.update(zip(ids, vals))
            self.events.append(("dsid_batch", r[2]))
            self.events.append(("dsid_write", tuple(zip(ids, vals))))
            self.ret(0)
        elif pc == 0x101E364C:
            apex = struct.unpack("<ii", uc.mem_read(r[0], 8))
            self.events.append(("preset", apex))
            self.ret(0)
        elif pc == 0x10164BFA:  # GetInfoData(DSID)
            self.ret(self.dsid.get(r[0], 0) & 0xFFFFFFFF)
        elif pc == 0x1005F7FC:  # shutter publish(cb,&state,4)
            self.events.append(("shutter_publish", r[0],
                                self.u32(r[1]), r[2]))
            self.ret(0)
        elif pc in (0x10062026, 0x10061768, 0x10062076):
            # v18 pair wrapper stock replay targets
            self.events.append(("pair_stock", pc, r[0]))
            self.ret(0)
        elif pc == 0x100629C6:  # event bus stock resume
            self.events.append(("event_stock", r[0], r[1]))
            self.ret(0)
        elif pc == 0x101EEDB8:  # capture API stock resume
            self.events.append(("cap_stock", r[0], r[1]))
            self.ret(0)
        elif pc == 0x101F6EB2:  # clock_now: 8B ts, ms at +4
            uc.mem_write(r[0], struct.pack("<II", 0, 123456))
            self.ret(0)
        elif pc == 0x10408ED8:  # timer_start; slot semantics
            # for the HUD expiry id (busy -> 0, cb at +0x10),
            # other ids keep the historical always-ok mock
            self.events.append(("timer_start", r[0], r[1], r[2]))
            _slot = 0xC200D7F0 + r[0] * 0x18
            if r[0] == hud.EXPIRE_TIMER_ID and self.u32(_slot):
                self.ret(0)
            else:
                uc.mem_write(_slot, struct.pack("<II", 1, r[1]))
                uc.mem_write(_slot + 0x10,
                             struct.pack("<II", r[2], 0))
                self.ret(1)
        elif pc == 0x10408F12:  # timer_stop: clear active+mark
            self.events.append(("timer_stop", r[0]))
            _slot = 0xC200D7F0 + r[0] * 0x18
            uc.mem_write(_slot, struct.pack("<I", 0))
            uc.mem_write(_slot + 0x14, struct.pack("<I", 0))
            self.ret(0)
        elif pc == 0x1040904A:  # timer_setextra survive mark
            self.events.append(("timer_setextra", r[0], r[1]))
            uc.mem_write(0xC200D7F0 + r[0] * 0x18 + 0x14,
                         struct.pack("<I", r[1]))
            self.ret(0)
        elif pc in (0x101EBD3C, 0x10170D32, 0x10170D38):
            self.ret(0)  # v45 dcache clean / task start
        elif pc in (0x10171008, 0x10170BF6):
            # v45 worker event/task create: publish a handle
            uc.mem_write(r[0], struct.pack("<I", 0x1000))
            self.events.append(("task_api", pc))
            self.ret(0)
        elif pc in (0x102752E0, 0x10402598):
            # v45 stock menu-exit prep/post (PIXEL timer cb)
            self.events.append(("menu_exit", pc, r[0], r[1]))
            self.ret(0)
        elif pc == 0x10297456:  # HUD find child (stateful)
            self.events.append(("hud_find", r[0], r[1]))
            self.ret(self.hud_children.get(r[1], 0)
                     if r[0] == 0x240C else 0)
        elif pc == 0x10297446:  # HUD attach child
            self.events.append(("hud_attach", r[0], r[1]))
            self.hud_children[r[0]] = r[1]; self.ret(1)
        elif pc == 0x103FDFE2:  # HUD visible
            self.events.append(("hud_visible", r[0], r[1])); self.ret(1)
        elif pc == 0x102F435A:  # commit entry (HUD hook site)
            if not self.hud_live:
                self.events.append(("bracket",))
                self.ret(1)
            # hud_live: fall through, wrapper+dispatch run,
            # stock body mocked at re-entry 0x102f435e
        elif pc == 0x102F435E:  # stock commit resume
            self.events.append(("commit_stock",))
            self.ret(1)
        elif pc == 0x102973C2:  # stock traverse resume
            self.events.append(("traverse_stock",))
            self.ret(0)
        elif pc == 0x104026C0:  # stock tick ms
            self.events.append(("tick",))
            self.ret(self.tick)
        elif pc == 0x1036B800:  # dsc summary
            self.events.append(("dsc_summary", r[0]))
            self.ret(0)
        elif pc == 0x10409234:  # language getter veneer
            assert r[0] == 0x1100, r
            self.ret(self.lang)
        elif pc == 0x103FF94C:  # stock page getter body
            self.ret(m.OWN_PAGE_OBJ)
        elif pc == 0x10409104:
            self.ret(0x1234)
        elif pc == 0x1040915C:
            self.events.append(("redraw_post", r[0], r[1]))
            self.ret(0)
        elif pc == m.REFRESH:
            self.events.append(("refresh", r[0]))
            self.ret(0)
        elif pc == (m.CB_STOCK[0] & ~1):
            self.events.append(("cb0_stock", tuple(r)))
            self.ret(0x1234)
        elif pc == SENTINEL:
            uc.emu_stop()

    def check_canaries(self):
        for ptr, size in self.allocs:
            got = bytes(self.uc.mem_read(ptr + size, 64))
            assert got == b"\xa5" * 64, \
                f"heap overflow past malloc({size}) at {ptr:#x}"

    def run(self):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_R6, CLIENT)
        # r7 = the loader_callback attempt that loaded; multi_run
        # must carry it into the LOADER marker S=NN untouched
        # (malloc/byte_zero/host_prereg may not write it).
        uc.reg_write(UC_ARM_REG_R0 + 7, 3)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(MULTI_RUN | 1, SENTINEL, count=30000000)
        self.check_canaries()
        return self.log.decode()

    def call(self, addr, args=()):
        uc = self.uc
        for i, a in enumerate(args):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(addr | 1, SENTINEL, count=2000000)
        self.check_canaries()
        return uc.reg_read(UC_ARM_REG_R0)

    def u32(self, addr):
        return struct.unpack("<I", self.uc.mem_read(addr, 4))[0]

    def own_rows(self):
        meta = self.u32(m.OWN_PAGE_OBJ + 0x28)
        if not meta:
            return 0, None
        return self.u32(meta + 0x14) & 0xFFFF, meta

    def registry_pkgs(self):
        ctx = self.u32(CLIENT + 0x58)
        if not ctx:
            return []
        return [self.u32(ctx + i * 128) for i in range(16)
                if self.u32(ctx + i * 128)]

    def own_controls(self):
        rows, meta = self.own_rows()
        if not meta:
            return []
        controls = self.u32(meta + 0xC)
        return [struct.unpack("<7I", self.uc.mem_read(
            controls + i * 28, 28)) for i in range(rows)]

    def row_handler(self, idx):
        _rows, meta = self.own_rows()
        dispatch = self.u32(meta + 0x10)
        ev = self.u32(dispatch + idx * 4)
        raw = self.uc.mem_read(ev, 16 * 16)
        handlers = {struct.unpack_from("<4I", raw, 16 * i)[1]
                    for i in range(16)
                    if struct.unpack_from("<4I", raw, 16 * i)[0]
                    in m.ENTER_EVENTS}
        assert len(handlers) == 1, handlers
        return handlers.pop()

    def last_slot(self, slot):
        vals = [e[1] for e in self.events
                if e[0] in ("utf16", "ascii") and e[2] == slot]
        return vals[-1] if vals else None

    def setup_rows(self):
        return self.u32(m.SETUP_META + 0x14) & 0xFFFF

    def tab_rows_word(self):
        return self.u32(host.TAB_META + 0x14)


Run.HOOK_PCS = {
    SCAN_RET, SENTINEL, 0x1027DE54, 0x1027DB32, 0x1027DC06,
    0x1027DCB8,
    0x1027DBA8, 0x1027DBD8, 0x1027DB5C, 0x10164A44, 0x10164A56,
    0x100398B0, 0x10039890, m.UTF16_SLOT_WRITER, m.ASCII_SLOT_WRITER,
    m.GET_WIDGET, m.BINDER, m.FIND_WIDGET, m.TEXT_CACHE_INVALIDATE,
    0x101E364C, 0x10164BFA, 0x1015BEB6, 0x10409104, 0x1040915C, m.REFRESH,
    0x10409234,  # language getter
    0x103FF94C,  # stock page getter body (pg_orig fallback)
    0x102F435A, 0x102F435E, 0x102973C2, 0x104026C0,
    0x1036B800, 0x10297456, 0x10297446,
    0x103FDFE2, 0x104ED3B2,  # slow_apply commit bracket + dsc
    0x10408ED8, 0x10408F12, 0x1040904A,  # timer start/stop/setextra
    0x101F6EB2,  # clock_now (PIXEL handler press stamp)
    0x1005F7FC,  # shutter publish (v17 wrapper stock path)
    0x10062026, 0x10061768, 0x10062076,  # pair stock replay
    0x100629C6,  # event bus stock resume
    0x101EEDB8,  # capture API stock resume (v19 gate)
    0x10058FB4,  # EXMCU send (toplcd flush)
    0x103D4374, 0x103D427E,  # toplcd mgr_send / event_set
    m.CB_STOCK[0] & ~1, 0x104078CC, 0x10405274,  # open/navigate
    0x101EBD3C, 0x10170D32, 0x10170D38, 0x10171008, 0x10170BF6,
    0x102752E0, 0x10402598,  # v45 PIXEL worker + menu exit
    0x10407BFA, 0x10407C06}  # stock up/down move handlers



MARKER = ["LOADER", "S=03"]  # r7=3 pinned in Run.run (attempt, hex)


def check(name, files, want_lines, order=None, lang=26):
    want_lines = [MARKER] + list(want_lines)
    run = Run(files, order, lang=lang)
    log = run.run()
    lines = log.strip().split("\n") if log.strip() else []
    print(f"{name}:")
    for line in lines:
        print(f"  {line}")
    assert len(lines) == len(want_lines), (name, lines, want_lines)
    for line, want in zip(lines, want_lines):
        for frag in want:
            assert frag in line, (name, line, frag)
    return run, log


HOST0 = ["MENUHOST", "S=02", "M=5a364830"]
HOST1 = ["MENUHOST", "S=01", "M=5a364831"]
HOST2 = ["MENUHOST", "S=01", "M=5a364832"]
HOST3 = ["MENUHOST", "S=01", "M=5a364833"]
HOST4 = ["MENUHOST", "S=01", "M=5a364834"]
HOST5 = ["MENUHOST", "S=01", "M=5a364835"]
HOST6 = ["MENUHOST", "S=01", "M=5a364836"]


def strip_meta(data):
    import binascii as ba
    body, off = b"", 24
    while off < len(data):
        stype, _f, slen = struct.unpack_from("<HHI", data, off)
        if stype != 5:
            body += data[off:off + 8 + slen]
        off += 8 + slen
    hdr = struct.pack("<4sIIIII", b"Z6LP", 1, MANIFEST["resident_id"],
                      0x20000000, len(body), ba.crc32(body) & 0xFFFFFFFF)
    return hdr + body


def repack_pkg_id(data, pkg_id, name):
    import binascii as ba
    from meta_section import meta_section
    body = strip_meta(data)[24:] + meta_section(pkg_id, 2, name, flags=0)
    hdr = struct.pack("<4sIIIII", b"Z6LP", 1, MANIFEST["resident_id"],
                      0x20000000, len(body), ba.crc32(body) & 0xFFFFFFFF)
    return hdr + body


def _crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 \
                else (crc << 1) & 0xFFFF
    return crc


def slow_cfg(enabled, countdown=1):
    body = b"Z6S2" + bytes([enabled, countdown])
    return body + struct.pack(">H", _crc16(body))


def open_sub(run, idx):
    """Focus items, enter row idx subpage, run sub cb0."""
    run.uc.mem_write(0xC1F9AC44, b"\0")
    assert run.call(run.row_handler(idx)) == 0
    cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10))
    st = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    assert run.call(cb0 & ~1, (st + host.SUB_OBJ_OFF,)) == 1
    return st


def main():
    A = 0x20  # archive attr
    # no package: stock menu, zero entry, host line S=02
    run, _ = check("nopkg", {"WL.LOG": (b"", A), "README.TXT": (b"x", A)},
                   [["WL.PATCH", "S=02"], HOST0])
    assert run.own_rows()[0] == 0 and run.u32(m.OWN_PAGE_OBJ) == 0
    assert all(run.u32(m.OWN_PAGE_OBJ + 4 * i) == 0 for i in range(11))
    assert run.setup_rows() == 36
    assert run.tab_rows_word() == (7 << 16) | 7  # zero rows: 7 tabs
    assert run.u32(host.TAB_META + 4) == 0x1144563C  # stock geometry
    assert run.registry_pkgs() == [PKG_HOST]
    # SLOW only (scheme B): 1 parent row 长曝光 (380, blank
    # value), group 2 subpage; default ext OFF + countdown ON
    run, _ = check("slow-only", {"SLOW.PATCH": (SLOW, A)},
                   [["SLOW.PATCH", "S=01", "M=5a365338", "P=534c4f57"],
                    HOST1])
    assert run.own_rows()[0] == 1 and run.setup_rows() == 36
    # Setup page/meta/cb completely untouched (no entry row)
    assert run.u32(m.SETUP_META + 0xC) == 0x113A620C
    assert run.u32(m.SETUP_META + 0x10) == 0x113E24DC
    assert run.u32(m.SETUP_CB_PTR) == m.CB_TABLE_ROM
    # 8th tab: rows 8/8, geometry 52 px pitch, controls/dispatch
    assert run.tab_rows_word() == (8 << 16) | 8
    tgeo = run.u32(host.TAB_META + 4)
    assert run.u32(tgeo) == 8
    tbox = run.u32(tgeo + 4)
    assert [struct.unpack("<4H", run.uc.mem_read(tbox + 8 * i, 8))
            for i in range(8)] == [(0, 52 * i, 64, 52 * i + 52)
                                   for i in range(8)]
    tlabel = run.u32(tgeo + 8)
    assert run.uc.mem_read(tlabel, 64) == b"\xff" * 64
    assert run.uc.mem_read(run.u32(tgeo + 12), 64) == \
        run.uc.mem_read(tbox, 64)
    tcontrols = run.u32(host.TAB_META + 0xC)
    stock_controls = m.EG().rom(host.TAB_CONTROLS_ROM, 7 * 28)
    assert run.uc.mem_read(tcontrols, 7 * 28) == stock_controls
    row7 = struct.unpack("<7I", run.uc.mem_read(
        tcontrols + 7 * 28, 28))
    assert row7 == (0x314, 0xFFFF, 0x314, 0, 2,
                    host.TAB_ICON_INDEX, host.ENTRY_ID), row7
    tdisp = run.u32(host.TAB_META + 0x10)
    assert [run.u32(tdisp + 4 * i) for i in range(7)] == \
        list(struct.unpack("<7I", m.EG().rom(
            host.TAB_DISPATCH_ROM, 28)))
    assert run.registry_pkgs() == [PKG_HOST, PKG_SLOW]
    # menu finalize with the bigger 14080B host block (slow list
    # at +6184, sound state at +8200); SLOW INIT
    # set_enabled(0) (default OFF): not enabled/built yet
    _blocks = [p for p, sz in run.allocs if sz == 14080]
    assert len(_blocks) == 1, run.allocs
    _blk = _blocks[0]
    assert run.u32(_blk + 6164) == 0       # slow enabled OFF
    assert run.u32(_blk + 6168) != 0x534C  # 122 list not built
    assert run.u32(_blk + 6172) == 0       # not built/registered yet
    assert run.u32(_blk + 6176) == 0       # off_phase idle
    _get_en = int(MANIFEST["slow_shutter"]["get_enabled"], 16)
    assert run.call(_get_en) == 0
    assert run.own_controls() == [
        (291, 0xFFFF, 0xFFFF, 2, host.CONTROL_FLAGS, 294, 0x2402),
    ], run.own_controls()
    _r, meta = run.own_rows()
    geo = run.u32(meta + 4)
    assert run.u32(geo) == 1
    box = struct.unpack("<4H", run.uc.mem_read(run.u32(geo + 4), 8))
    assert box == (72, 62, 702, 110), box
    layout = run.u32(meta + 8)
    assert run.u32(layout + 28) == 0x2401 << 16
    assert run.last_slot(291) == "长曝光"
    assert (run.last_slot(294) or "").strip() == "", run.last_slot(294)
    # AUDIT TRAP: toplcd exposure callback registered from the
    # main-menu render alone, subpage never opened yet
    # (block + TOP_STATE_OFF 0x1080 + ST_EXP_CB 20)
    assert run.u32(_blk + 0x1080 + 20) != 0
    assert run.last_slot(298) == "Z6++"
    assert run.last_slot(299) is None  # summary slot retired
    # tab row-7 event table: My Menu template verbatim except enter
    # handler -> host enter_handler, dest 824 -> 0 (own page)
    ev_tbl = run.u32(tdisp + 7 * 4)
    evs = [struct.unpack_from("<4I", run.uc.mem_read(ev_tbl, 16 * 128),
                              16 * i) for i in range(128)]
    term = [i for i, e in enumerate(evs) if e[0] == 0x2F4][0]
    assert term == 99, term
    enters = [e for e in evs[:term] if e[0] in m.ENTER_EVENTS]
    assert len(enters) == 4 and all(e[3] == 0 for e in enters), enters
    assert all(host.HOST_BASE <= (e[1] & ~1) < host.HOST_END
               for e in enters), enters
    tpl_ptr = struct.unpack("<I", m.EG().rom(
        host.TAB_DISPATCH_ROM + 24, 4))[0]
    tpl = [struct.unpack_from("<4I", m.EG().rom(tpl_ptr, 16 * 100),
                              16 * i) for i in range(100)]
    for i in range(100):
        if tpl[i][0] in m.ENTER_EVENTS:
            assert evs[i][0] == tpl[i][0] and evs[i][2] == tpl[i][2] \
                and evs[i][3] == 0, (i, evs[i], tpl[i])
        else:
            assert evs[i] == tpl[i], (i, evs[i], tpl[i])
    # own event table: template verbatim except enter handler/dest
    _r, _meta = run.own_rows()
    _ev = run.u32(run.u32(_meta + 0x10))
    _tpl = m.parse_template(m.EG())["events"]
    for _i in range(16):
        _e = struct.unpack_from("<4I", run.uc.mem_read(_ev, 256),
                                16 * _i)
        if _tpl[_i][0] in m.ENTER_EVENTS:
            assert _e[0] == _tpl[_i][0] and _e[2] == _tpl[_i][2] \
                and _e[3] == 933 and (_e[1] & ~1) == \
                host.ROW_STUB_BASE, (_i, _e, _tpl[_i])
        elif _tpl[_i][0] in (0x238, 0x239, 0x252, 0x253):
            # up/down: host choice-move wrapper (stock move first,
            # then choice preview), predicate/dest verbatim
            assert _e[0] == _tpl[_i][0] and _e[2] == _tpl[_i][2] \
                and _e[3] == _tpl[_i][3] and \
                host.HOST_BASE <= (_e[1] & ~1) < host.HOST_END, \
                (_i, _e, _tpl[_i])
        else:
            assert _e == _tpl[_i], (_i, _e, _tpl[_i])
    run.uc.mem_write(0xC1F9AC44, b"\0")          # focus = items
    assert run.call(run.row_handler(0)) == 0   # open 长曝光 subpage
    _cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10))
    _st = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    assert run.call(_cb0 & ~1, (_st + host.SUB_OBJ_OFF,)) == 1
    assert run.own_rows()[0] == 2
    assert run.last_slot(291) == "扩展曝光" and run.last_slot(294) == "OFF"
    assert run.last_slot(292) == "肩屏倒计时" and run.last_slot(295) == "ON"
    assert run.last_slot(298) == "长曝光"
    handler = run.row_handler(0)           # 扩展曝光 sub row
    assert run.call(handler) == 0          # OFF -> ON (builds)
    assert run.last_slot(294) == "ON"
    assert run.call(_get_en) == 1
    assert run.u32(_blk + 6168) == 0x534C  # lazy 122 built
    assert run.u32(_blk + 6172) == 1       # slow registered
    assert run.call(handler) == 0          # ON -> OFF
    assert run.last_slot(294) == "OFF" and run.last_slot(299) is None
    assert run.call(handler) == 0          # OFF -> ON again
    assert run.last_slot(294) == "ON" and run.last_slot(299) is None
    # Dial-selected ext tier (rewrite host): stock stepping
    # writes DSID 0x204 ext Tv; current_tier() reads DSID
    # 0x20d==0 + 0x204 on the grid.  Simulate 900" selection;
    # summary_fn still runs (toplcd lazy reg) but its text
    # is discarded; row value stays ON, slot 299 unwritten.
    _cur = int(MANIFEST["slow_shutter"]["current_tier"], 16)
    assert run.call(_cur) == 0
    run.dsid[0x204] = -240                 # 900" grid Tv24
    assert run.call(_cur) == 10
    # own cb0: writes slots + binder, never refresh_now
    run.events.clear()
    own_cb = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10))
    assert run.call(own_cb, (m.OWN_PAGE_OBJ,)) == 1
    assert not [e for e in run.events if e[0] == "refresh"], run.events
    assert ("binder", STACK + 0x2000, 294) in run.events, run.events
    assert run.last_slot(294) == "ON"
    assert run.last_slot(299) is None
    # tab enter handler: writes all slots (summary_fn invoked ->
    # SLOW toplcd lazy registration path preserved without Setup)
    run.events.clear()
    enter_h = enters[0][1]
    assert run.call(enter_h) == 0
    assert run.last_slot(298) == "Z6++"
    assert run.last_slot(299) is None
    # summary_fn already invoked at finalize (toplcd armed);
    # its text is discarded, slot 299 stays unwritten (<6 rows)
    assert run.last_slot(291) == "长曝光"  # tab enter: main view
    assert run.call(run.row_handler(0)) == 0   # back into subpage
    assert run.call(_cb0 & ~1, (_st + host.SUB_OBJ_OFF,)) == 1
    assert run.last_slot(291) == "扩展曝光"
    handler = run.row_handler(0)
    # Toggling OFF while ext=900": host defers the reset to a
    # 30ms timer (off_cb); enabled stays 1 until DSID is back
    # at stock -120, then a re-armed cb disables.  No DSID
    # write synchronously from the menu handler context.
    run.events.clear()
    assert run.call(handler) == 0
    assert run.last_slot(294) == "ON"      # reset pending
    assert run.last_slot(299) is None
    assert run.call(_get_en) == 1
    assert ("dsid_batch", 2) not in run.events
    _tcbs = [e[3] for e in run.events
             if e[0] == "timer_start" and e[1] == 0x0F and e[2] == 30]
    assert _tcbs, run.events
    assert run.call(_tcbs[-1] & ~1) is not None   # off_cb #1
    assert ("dsid_write", ((0x20D, 0), (0x204, -120))) in run.events, \
        run.events
    assert run.dsid[0x204] == -120 and run.call(_cur) == 0
    assert run.call(_get_en) == 1          # not yet disabled
    _tcbs = [e[3] for e in run.events
             if e[0] == "timer_start" and e[1] == 0x0F]
    assert len(_tcbs) >= 2, run.events     # re-armed
    assert run.call(_tcbs[-1] & ~1) is not None   # off_cb #2
    assert run.call(_get_en) == 0
    # redraw after async disable: value OFF
    assert run.call(own_cb, (m.OWN_PAGE_OBJ,)) == 1
    assert run.last_slot(294) == "OFF" and run.last_slot(299) is None
    assert run.call(handler) == 0          # back ON for later cases
    assert run.last_slot(299) is None and run.call(_get_en) == 1
    # register after finalize -> ERR_STATE (3)
    desc = STACK + 0x4000
    run.uc.mem_write(desc, struct.pack(
        "<IHHIIIIII", 32 | (1 << 16), 300, 0, desc + 64, 0, 0, 0, 0, 0))
    run.uc.mem_write(desc + 64, "x\0".encode("utf-16-le"))
    assert run.call(host.MENU_REGISTER, (desc,)) == host.ERR_STATE
    # DEMO only (v4): 1 row cycling HUD stages 1..10
    # then clear, driven against the real firmware producer
    # (publish buffer geometry/timeout asserted per stage;
    # render geometry is test_hud_v2_unicorn.py)
    run, _ = check("demo-only", {"DEMO.PATCH": (DEMO, A)},
                   [["DEMO.PATCH", "S=01", "M=5a364433", "P=44454d32"],
                    HOST1])
    assert run.own_rows()[0] == 1
    assert run.last_slot(291) == "示范" and run.last_slot(294) == "OFF"
    assert run.last_slot(299) is None
    _hs = run.call(host.F_GETSTATE) + hud.STATE_OFF
    # (geom_flags, x|y<<16, w|h<<16, timeout) per stage:
    # 1/2 32B desc all-default, 3 y=380, 4 left x=20,
    # 5 right x=700, 6 min width 400, 7 timeout 3000
    # flags are normalised: px at bits16..23 (36 default,
    # stages 8/9/10 = small 28 / default / large 44)
    _stages = [(f | (px << 16), xy, wh, t) for f, xy, wh, t, px in
               [(0, 0, 0, 0, 36), (0, 0, 0, 0, 36),
                (3, 360 | (380 << 16), 0, 0, 36),
                (3 | (1 << 8), 20 | (380 << 16), 0, 0, 36),
                (3 | (2 << 8), 700 | (380 << 16), 0, 0, 36),
                (7, 360 | (70 << 16), 400, 0, 36),
                (3, 360 | (70 << 16), 0, 3000, 36),
                (3 | (1 << 10), 360 | (380 << 16), 0, 0, 28),
                (3, 360 | (380 << 16), 0, 0, 36),
                (3 | (2 << 10), 360 | (380 << 16), 0, 0, 44)]]
    for _i, _want in enumerate(_stages, 1):
        assert run.call(run.row_handler(0)) == 0
        assert run.last_slot(294) == str(_i), _i
        _pub = run.u32(_hs + hud.S_PUBLISH)
        assert _pub & 1 == 1, _i          # desired
        _buf = _hs + hud.S_BUF0 + ((_pub >> 1) & 1) * 192
        _got = (run.u32(_buf + hud.B_GEOM),
                run.u32(_buf + hud.B_GEOM + 4),
                run.u32(_buf + hud.B_GEOM + 8),
                run.u32(_buf + 4))
        assert _got == _want, (_i, _got, _want)
    assert run.call(run.row_handler(0)) == 0   # 11th: clear
    assert run.last_slot(294) == "OFF" and run.last_slot(299) is None
    assert run.u32(_hs + hud.S_PUBLISH) & 1 == 0
    # HUD host API (firmware, F cave; Z7II architecture
    # 2026-12-17): producer publish-only (no timer, no stock
    # GUI calls), render/expire/re-assert at the commit hook
    # dispatch, menu hide field-only at the traverse hook.
    # DEMO-only boot gives a menu block; drive hud_show/
    # update/clear + commit/traverse entries directly with a
    # synthetic shooting scene.  Stock commit/traverse bodies
    # are mocked at their re-entry points (+4).
    run, _ = check("hud-host", {"DEMO.PATCH": (DEMO, A)},
                   [["DEMO.PATCH", "S=01"], HOST1])
    uc = run.uc
    run.hud_live = True
    assert run.call(hud.VERSION) == 4
    desc = STACK + 0x4000
    txt = STACK + 0x4100
    uc.mem_write(txt, "HUD OK\0".encode())
    def hud_desc(token=0xC2020000, flags=4, timeout=0, text=txt,
                 size_ver=32 | (1 << 16)):
        uc.mem_write(desc, struct.pack(
            "<IIIIIIII", size_ver, token, flags, timeout, text,
            0, 0, 0))
        return desc
    STOCK_GUI = {"hud_visible", "bracket", "hud_inval",
                 "hud_attach", "hud_find", "binder",
                 "utf16", "ascii", "timer_start",
                 "timer_setextra"}
    def hud_stock_since(n):
        return [e for e in run.events[n:] if e[0] in STOCK_GUI]
    def hud_commit():
        return run.call(hud.COMMIT_HOOK)
    def hud_traverse():
        return run.call(hud.TRAVERSE_HOOK)
    _blk = run.call(host.F_GETSTATE)
    _hstate = _blk + hud.STATE_OFF
    _widget = _hstate + hud.S_WIDGET
    # bad desc / bad text / bad timeout: ERR_BAD, zero events
    run.events.clear()
    assert run.call(hud.SHOW, (0,)) == 2
    assert run.call(hud.SHOW, (hud_desc(size_ver=16),)) == 2
    assert run.call(hud.SHOW, (hud_desc(token=0),)) == 2
    assert run.call(hud.SHOW, (hud_desc(flags=6),)) == 2
    assert run.call(hud.SHOW, (hud_desc(timeout=100),)) == 2
    uc.mem_write(txt, b"\x01\x02\0")
    assert run.call(hud.SHOW, (hud_desc(),)) == 2
    uc.mem_write(txt, b"A" * 33 + b"\0")
    assert run.call(hud.SHOW, (hud_desc(),)) == 2
    assert not run.events, run.events
    # valid ASCII show: publish-only, zero stock/timer events,
    # banner appears only at commit dispatch
    uc.mem_write(txt, "HUD OK\0".encode())
    assert run.call(hud.SHOW, (hud_desc(),)) == 0
    assert not run.events, run.events
    _pub = run.u32(_hstate + hud.S_PUBLISH)
    assert _pub & 1 == 1
    # identical republish: no-op, publish word unchanged
    assert run.call(hud.SHOW, (hud_desc(),)) == 0
    assert run.u32(_hstate + hud.S_PUBLISH) == _pub
    assert not run.events, run.events
    # other owner while desired: ERR_BUSY; update non-owner too
    assert run.call(hud.SHOW, (hud_desc(token=0xC2021000),)) == 1
    assert run.call(hud.UPDATE, (0xC2021000, hud_desc())) == 2
    assert run.call(hud.UPDATE, (0xC2021000,
                                 hud_desc(token=0xC2021000))) == 1
    assert run.call(hud.CLEAR, (0xC2021000,)) == 1
    assert not run.events, run.events
    # seed shooting scene (mode 0 = LCD, root children, template;
    # template +0x4c non-traverse so geometry mirror applies)
    uc.mem_write(0xC18237E6, b"\x00")
    roots = (0xC201E6A0, 0xC201E768, 0xC201E830)
    for root in roots:
        uc.mem_write(root + 0x4C, struct.pack("<I", 0x102973BF))
        uc.mem_write(root + 0xA4, struct.pack("<I", 2))
    wid = 0xC20210C8
    dsc32 = run.u32(0x106515C0 + 0x32 * 4)
    arr32 = 0xC2025000
    uc.mem_write(dsc32 + 0x28, b"\x03")
    uc.mem_write(dsc32 + 0x2C, struct.pack("<I", arr32))
    uc.mem_write(arr32 + 0x84, struct.pack("<I", wid))
    uc.mem_write(wid + 4, struct.pack("<I", 2))
    uc.mem_write(wid + 0xC, struct.pack("<I", 2))
    uc.mem_write(wid + 0x4C, struct.pack("<I", 0x11111111))
    # focal template hazards: live text cache + focal rect
    # mirrors must NOT survive the clone
    uc.mem_write(wid + 0x60, struct.pack("<I", 0xC2029999))
    uc.mem_write(wid + 0x58, struct.pack("<II", 0x11110022,
                                         0x33330044))
    # focal paint state that defeats the stock painter's
    # transparent rect clear / shrinks the rect (R/r
    # residue, 0x10386f88): highlight bg, auto-size,
    # border/scroll/insets -- none may survive a render
    _poison = {0x24: 1, 0x90: 1, 0xA0: 0x00050005,
               0xA4: 0x00030003, 0xA8: 0xFFF9FFF9,
               0xAC: 0x1234, 0xB4: 1, 0xBC: 1,
               0xC4: 0x1000, 0xC8: 0x2EB, 0xCC: 1,
               0xEC: 1, 0xF0: 1}
    for _o, _v in _poison.items():
        uc.mem_write(wid + _o, struct.pack("<I", _v))
    # second-erase expansion halfwords (painter
    # 0x1038711c..50: u16 left/top/right/bottom) must be
    # zeroed too, or the erased geometry is the focal
    # widget's, not ours; +0xd0 border bytes and +0xda
    # are neighbours the strh stores must NOT clobber
    _poison_h = {0xD2: 7, 0xD4: 5, 0xD6: 9, 0xD8: 3}
    for _o, _v in _poison_h.items():
        uc.mem_write(wid + _o, struct.pack("<H", _v))
    uc.mem_write(wid + 0xD0, struct.pack("<H", 0xBEEF))
    uc.mem_write(wid + 0xDA, struct.pack("<H", 0xCAFE))
    uc.mem_write(0xC201A164 + 264 * 12,
                 struct.pack("<3I", 0, 0xC2026000, 0))
    # root unloaded: dispatch draws nothing, fail 7, retry at
    # next commit (no timer wait chain any more)
    uc.mem_write(roots[0] + 0xA4, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert run.events[_n:] == [("commit_stock",)], run.events[_n:]
    assert run.last_slot(264) is None
    st = run.call(hud.STATE_Q)
    assert st & 0xFF == 7 and (st >> 8) & 0xFF == 2, hex(st)
    uc.mem_write(roots[0] + 0xA4, struct.pack("<I", 2))
    hud_commit()
    assert run.last_slot(264) == "HUD OK"
    assert len([e for e in run.events
                if e[0] == "hud_attach"]) == 3
    assert not [e for e in run.events
                if e[0] in ("hud_visible", "timer_start",
                            "timer_setextra")]
    # Z7II widget fields: geometry + mirror, centred, flags
    assert run.u32(_widget) == 0x240C
    assert run.u32(_widget + 8) == 264
    assert run.u32(_widget + 0xC) == 2
    # HUD API v2: no fixed rect.  "HUD OK" auto width
    # 6*20+22 = 142, centred x=360 -> 289..431, y 70..104;
    # first render has no previous rect, so erase (+0x10)
    # equals the text rect (+0x98/+0x58)
    assert run.u32(_widget + 0x10) == 289 | (70 << 16)
    assert run.u32(_widget + 0x14) == 431 | (104 << 16)
    assert run.u32(_widget + 0x98) == 289 | (70 << 16)
    assert run.u32(_widget + 0x9C) == 431 | (104 << 16)
    assert run.u32(_widget + 0x58) == 289 | (70 << 16)
    assert run.u32(_widget + 0x5C) == 431 | (104 << 16)
    assert run.u32(_widget + 0x60) == 0  # no focal cache
    for _o in _poison:
        assert run.u32(_widget + _o) == 0, hex(_o)
    for _o in _poison_h:
        assert struct.unpack("<H", uc.mem_read(
            _widget + _o, 2))[0] == 0, hex(_o)
    assert struct.unpack("<H", uc.mem_read(
        _widget + 0xD0, 2))[0] == 0xBEEF
    assert struct.unpack("<H", uc.mem_read(
        _widget + 0xDA, 2))[0] == 0xCAFE
    assert run.u32(_widget + 0x18) == 0
    assert run.u32(_widget + 0x2C) == 1
    assert run.u32(_widget + 0x34) == 0x1000
    assert run.u32(_widget + 0x38) == 1
    assert run.u32(_widget + 0x3C) == 2
    assert run.u32(_widget + 0x40) == 0
    assert run.u32(_widget + 0x28) == 1
    assert run.u32(_widget + 0x44) == 1
    _parent = run.u32(_widget + 0x48)
    assert _parent == roots[0], hex(_parent)
    st = run.call(hud.STATE_Q)
    assert st & 0xFF == 0 and (st >> 8) & 0xFF == 1, hex(st)
    # unchanged + visible + not dirty: NO early-out since
    # 2026-12-18 (stock clears dirty whether or not the
    # pixels landed, so a lost switch paint vanished
    # forever).  Every commit re-asserts geometry, binder
    # + invalidate, widget/root dirty; no slot rewrite
    uc.mem_write(_widget + 0x44, struct.pack("<I", 0))
    uc.mem_write(_parent + 0x44, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert [e[0] for e in run.events[_n:]] == \
        ["binder", "hud_inval", "commit_stock"], run.events[_n:]
    assert run.u32(_widget + 0x44) == 1
    assert run.u32(_parent + 0x44) == 1
    assert run.u32(_widget + 0x10) == 289 | (70 << 16)
    # update same owner with {zh,en} table + timeout: publish
    # only, then commit renders zh UTF-16 style 111 kind 3,
    # Simplified font 2 written after the slot write
    zh, en, table = STACK + 0x4200, STACK + 0x4300, STACK + 0x4400
    uc.mem_write(zh, "网格标定已保存\0".encode("utf-16-le"))
    uc.mem_write(en, "Grid calibration saved\0".encode("utf-16-le"))
    uc.mem_write(table, struct.pack("<II", zh, en))
    _n = len(run.events)
    assert run.call(hud.UPDATE, (0xC2020000, hud_desc(
        flags=2, timeout=3000, text=table))) == 0
    assert len(run.events) == _n, run.events[_n:]
    hud_commit()
    assert run.last_slot(264) == "网格标定已保存"
    assert ("utf16", "网格标定已保存", 264, 111) in run.events
    assert uc.mem_read(m.FONT_BYTE_ADDR, 1)[0] == m.FONT_BYTE_ZH
    assert run.u32(_widget + 0xC) == 3
    assert run.u32(_widget + 0x28) == 1
    # page-stack contexts: playback type-3 must NOT hide
    # (calibration capture/analysis lives there); menu hides
    # field-only at traverse; live view re-renders at commit
    gui, node, leaf = 0xC2027000, 0xC2027100, 0xC2027200
    uc.mem_write(0xC181F930, struct.pack("<I", gui))
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    uc.mem_write(gui + 0xC, struct.pack("<I", node))
    uc.mem_write(node, struct.pack("<I", leaf))
    uc.mem_write(leaf, struct.pack("<I", 0x000C0003))
    uc.mem_write(0xC183DF3C, b"\x01")
    uc.mem_write(_widget + 0x44, struct.pack("<I", 0))
    _n = len(run.events)
    hud_traverse()
    assert run.events[_n:] == [("traverse_stock",)], \
        run.events[_n:]
    assert run.u32(_widget + 0x28) == 1
    uc.mem_write(leaf, struct.pack("<I", 0x00010002))  # menu
    uc.mem_write(_parent + 0x44, struct.pack("<I", 0))
    _n = len(run.events)
    hud_traverse()
    # field hide + expiry timer cancel, no GUI calls
    assert run.events[_n:] == [("timer_stop",
                                hud.EXPIRE_TIMER_ID),
                               ("traverse_stock",)], \
        run.events[_n:]
    assert run.u32(_hstate + hud.S_TIMER_GEN) == 0
    assert run.u32(_widget + 0x28) == 0
    assert run.u32(_widget + 0x44) == 1
    assert run.u32(_parent + 0x44) == 1
    st = run.call(hud.STATE_Q)
    assert (st >> 8) & 0xFF == 2 and (st >> 16) & 0xFF == 1, \
        hex(st)
    # commit dispatch in menu does not render
    _n = len(run.events)
    hud_commit()
    assert not hud_stock_since(_n), run.events[_n:]
    assert run.u32(_widget + 0x28) == 0
    # back to live view: commit re-renders (slot rewrite,
    # font byte still 2), deadline restarts at this render
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert ("utf16", "网格标定已保存", 264, 111) in \
        run.events[_n:]
    assert uc.mem_read(m.FONT_BYTE_ADDR, 1)[0] == m.FONT_BYTE_ZH
    assert run.u32(_widget + 0x28) == 1
    st = run.call(hud.STATE_Q)
    assert (st >> 8) & 0xFF == 1, hex(st)
    # expiry tick compare at dispatch: 2999 ms still shown,
    # 3000 ms hides field-only and clears desired
    run.tick += 2999
    hud_commit()
    assert run.u32(_widget + 0x28) == 1
    run.tick += 1
    _n = len(run.events)
    hud_commit()
    assert not hud_stock_since(_n), run.events[_n:]
    assert run.u32(_widget + 0x28) == 0
    st = run.call(hud.STATE_Q)
    assert (st >> 8) & 0xFF == 0 and (st >> 16) & 0xFF == 0, \
        hex(st)
    _n = len(run.events)
    hud_commit()
    assert run.events[_n:] == [("commit_stock",)], run.events[_n:]
    # identical republish does not extend the deadline
    assert run.call(hud.SHOW, (hud_desc(
        flags=2, timeout=500, text=table),)) == 0
    hud_commit()
    assert run.u32(_widget + 0x28) == 1
    _pub = run.u32(_hstate + hud.S_PUBLISH)
    assert run.call(hud.SHOW, (hud_desc(
        flags=2, timeout=500, text=table),)) == 0
    assert run.u32(_hstate + hud.S_PUBLISH) == _pub
    run.tick += 500
    hud_commit()
    assert run.u32(_widget + 0x28) == 0
    # residue regression: painter-shrunk rect + revived
    # highlight/auto-size before a narrower banner -- the
    # full render restores the whole banner rect and the
    # fresh-object paint state, so stock clears it all
    uc.mem_write(_widget + 0x10, struct.pack(
        "<II", 300 | (70 << 16), 420 | (104 << 16)))
    for _o, _v in _poison.items():
        uc.mem_write(_widget + _o, struct.pack("<I", _v))
    for _o, _v in _poison_h.items():
        uc.mem_write(_widget + _o, struct.pack("<H", _v))
    uc.mem_write(_widget + 0x3C, struct.pack("<I", 0x1000))
    uc.mem_write(_widget + 0x40, struct.pack("<I", 0x2EB))
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    hud_commit()
    # API v2: 网格标定已保存 7 han, auto 7*38+22 = 288,
    # centred 216..504; previous rendered rect was the
    # same, so the erase union is that rect, not the
    # poisoned widget fields
    assert run.u32(_widget + 0x10) == 216 | (70 << 16)
    assert run.u32(_widget + 0x14) == 504 | (104 << 16)
    assert run.u32(_widget + 0x58) == 216 | (70 << 16)
    assert run.u32(_widget + 0x5C) == 504 | (104 << 16)
    assert run.u32(_widget + 0x98) == 216 | (70 << 16)
    assert run.u32(_widget + 0x9C) == 504 | (104 << 16)
    assert run.u32(_widget + 0x3C) == 2
    assert run.u32(_widget + 0x40) == 0
    for _o in _poison:
        assert run.u32(_widget + _o) == 0, hex(_o)
    for _o in _poison_h:
        assert struct.unpack("<H", uc.mem_read(
            _widget + _o, 2))[0] == 0, hex(_o)
    # clear posts the stock redraw event (static scene:
    # no later commit needed); that commit hides; a
    # repeat clear posts nothing
    assert run.u32(_widget + 0x28) == 1
    _n = len(run.events)
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    assert run.events[_n:] == [("redraw_post", 0x1234, 4)], \
        run.events[_n:]
    hud_commit()
    assert run.u32(_widget + 0x28) == 0
    _n = len(run.events)
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    assert len(run.events) == _n, run.events[_n:]
    # EN and TC (27) both render en via ASCII slot, incl the
    # 26-char Z7II "Calibration capture failed"
    uc.mem_write(zh, "标定拍摄失败\0".encode("utf-16-le"))
    uc.mem_write(en, "Calibration capture failed\0"
                 .encode("utf-16-le"))
    for lang in (1, 27):
        run.lang = lang
        assert run.call(hud.SHOW, (hud_desc(
            flags=2, timeout=3000, text=table),)) == 0
        hud_commit()
        assert run.last_slot(264) == \
            "Calibration capture failed", lang
        assert ("ascii", "Calibration capture failed", 264, 111) \
            in run.events
        assert run.u32(_widget + 0xC) == 2
        assert run.call(hud.CLEAR, (0xC2020000,)) == 0
        hud_commit()
    run.lang = 26
    # stock hid the widget: commit re-asserts geometry +
    # binder/invalidate + field+dirty (same one path)
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    hud_commit()
    assert run.u32(_widget + 0x28) == 1
    uc.mem_write(_widget + 0x28, struct.pack("<I", 0))
    uc.mem_write(_widget + 0x44, struct.pack("<I", 0))
    uc.mem_write(_parent + 0x44, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert [e[0] for e in run.events[_n:]] == \
        ["binder", "hud_inval", "commit_stock"], run.events[_n:]
    assert run.u32(_widget + 0x28) == 1
    assert run.u32(_widget + 0x44) == 1
    assert run.u32(_parent + 0x44) == 1
    # dirty widget, unchanged text: binder+invalidate only,
    # no slot rewrite
    _n = len(run.events)
    hud_commit()
    assert not [e for e in run.events[_n:]
                if e[0] in ("utf16", "ascii", "hud_find",
                            "hud_attach")], run.events[_n:]
    assert any(e[0] == "binder" for e in run.events[_n:])
    assert any(e[0] == "hud_inval" for e in run.events[_n:])
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    hud_commit()
    # expiry while menu-hidden: no flash on return to live
    assert run.call(hud.SHOW, (hud_desc(
        flags=2, timeout=500, text=table),)) == 0
    hud_commit()
    assert run.u32(_widget + 0x28) == 1
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    uc.mem_write(leaf, struct.pack("<I", 0x00010002))
    hud_traverse()
    assert run.u32(_widget + 0x28) == 0
    run.tick += 600
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert not hud_stock_since(_n), run.events[_n:]
    assert run.u32(_widget + 0x28) == 0
    st = run.call(hud.STATE_Q)
    assert (st >> 8) & 0xFF == 0 and (st >> 16) & 0xFF == 0, \
        hex(st)
    # clear published while in menu settles at next commit
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    hud_commit()
    assert run.u32(_widget + 0x28) == 1
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    hud_traverse()
    st = run.call(hud.STATE_Q)
    assert (st >> 8) & 0xFF == 2, hex(st)
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    _n = len(run.events)
    hud_commit()
    assert not hud_stock_since(_n), run.events[_n:]
    assert run.u32(_widget + 0x28) == 0
    st = run.call(hud.STATE_Q)
    assert (st >> 8) & 0xFF == 0 and (st >> 16) & 0xFF == 0, \
        hex(st)
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    # --- expiry wake timer (2026-12-17): one-shot 0x1a,
    # callback posts GuiWcEv1 bit2 only, generation guard
    def hud_fire_timer():
        # stock dispatcher stops the slot before blx cb
        uc.mem_write(hud.EXPIRE_SLOT, struct.pack("<I", 0))
        uc.mem_write(hud.EXPIRE_SLOT + 0x14,
                     struct.pack("<I", 0))
        run.call(hud.EXPIRE_CB)
    uc.mem_write(txt, "WAKE ONE\0".encode())
    _n = len(run.events)
    assert run.call(hud.SHOW, (hud_desc(timeout=3000),)) == 0
    assert len(run.events) == _n  # producer: no timer call
    hud_commit()
    assert ("timer_start", hud.EXPIRE_TIMER_ID, 3100,
            hud.EXPIRE_CB | 1) in run.events[_n:], run.events[_n:]
    assert ("timer_setextra", hud.EXPIRE_TIMER_ID, 1) in \
        run.events[_n:]
    assert run.u32(hud.EXPIRE_SLOT) == 1
    assert run.u32(hud.EXPIRE_SLOT + 0x14) == 1
    _gen = run.u32(_hstate + hud.S_TIMER_GEN)
    assert _gen == run.u32(_hstate + hud.S_PUBLISH) != 0
    # early fire (tick skew): no post, re-armed remainder+20
    _n = len(run.events)
    hud_fire_timer()
    assert not [e for e in run.events[_n:]
                if e[0] == "redraw_post"]
    assert ("timer_start", hud.EXPIRE_TIMER_ID, 3020,
            hud.EXPIRE_CB | 1) in run.events[_n:], run.events[_n:]
    assert run.u32(_hstate + hud.S_TIMER_GEN) == _gen
    # due fire: redraw post only (no GUI/commit in cb), then
    # the stock commit it wakes expires the banner
    run.tick += 3100
    _n = len(run.events)
    hud_fire_timer()
    assert [e for e in run.events[_n:] if e[0] != "tick"] == \
        [("redraw_post", 0x1234, 4)], run.events[_n:]
    assert run.u32(_widget + 0x28) == 1  # cb hid nothing
    hud_commit()
    assert run.u32(_widget + 0x28) == 0
    assert run.u32(_hstate + hud.S_TIMER_GEN) == 0
    # newer publish is never cleared/posted by a stale timer
    uc.mem_write(txt, "WAKE TWO\0".encode())
    assert run.call(hud.SHOW, (hud_desc(timeout=500),)) == 0
    hud_commit()
    uc.mem_write(txt, "WAKE THREE\0".encode())
    assert run.call(hud.SHOW, (hud_desc(timeout=3000),)) == 0
    run.tick += 600
    _n = len(run.events)
    hud_fire_timer()  # stale generation
    assert not [e for e in run.events[_n:]
                if e[0] in ("redraw_post", "timer_start")]
    assert run.u32(_widget + 0x28) == 1
    _n = len(run.events)
    hud_commit()  # renders new, re-arms for its generation
    assert run.last_slot(264) == "WAKE THREE"
    assert ("timer_start", hud.EXPIRE_TIMER_ID, 3100,
            hud.EXPIRE_CB | 1) in run.events[_n:]
    assert run.u32(_hstate + hud.S_TIMER_GEN) == \
        run.u32(_hstate + hud.S_PUBLISH)
    # menu hide cancels; return to live re-renders + re-arms
    uc.mem_write(gui + 8, struct.pack("<I", 1))
    uc.mem_write(leaf, struct.pack("<I", 0x00010002))
    _n = len(run.events)
    hud_traverse()
    assert ("timer_stop", hud.EXPIRE_TIMER_ID) in run.events[_n:]
    assert run.u32(hud.EXPIRE_SLOT) == 0
    uc.mem_write(gui + 8, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert run.u32(_widget + 0x28) == 1
    assert ("timer_start", hud.EXPIRE_TIMER_ID, 3100,
            hud.EXPIRE_CB | 1) in run.events[_n:]
    # clear settles at commit and cancels; timeout 0 = no arm
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    _n = len(run.events)
    hud_commit()
    assert ("timer_stop", hud.EXPIRE_TIMER_ID) in run.events[_n:]
    assert run.u32(_widget + 0x28) == 0
    uc.mem_write(txt, "WAKE FOUR\0".encode())
    assert run.call(hud.SHOW, (hud_desc(timeout=0),)) == 0
    _n = len(run.events)
    hud_commit()
    assert not [e for e in run.events[_n:]
                if e[0] == "timer_start"]
    assert run.u32(_hstate + hud.S_TIMER_GEN) == 0
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    hud_commit()
    assert not [e for e in run.events
                if e[0] in ("timer_start", "timer_setextra",
                            "timer_stop")
                and e[1] == 0x18]  # 0x18 is a stock timer
    # --- attachment + language identity (2026-12-17):
    # S_ATTACHED alone was trusted forever and language was
    # outside the rendered identity (English / second
    # banner missing on camera)
    uc.mem_write(zh, "像素变化就绪\0".encode("utf-16-le"))
    uc.mem_write(en, "Pixel shift ready\0".encode("utf-16-le"))
    run.lang = 26
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    hud_commit()
    assert run.last_slot(264) == "像素变化就绪"
    assert run.u32(_hstate + hud.S_LANG) == 2
    assert set(run.hud_children) == set(roots)
    # 1) stock scene rebuild detached the widget (all root
    # child lists cleared, S_ATTACHED still 1): the next
    # full render re-finds the current root and re-attaches
    # all three, slot and visibility restored
    run.hud_children.clear()
    assert run.u32(_hstate + hud.S_ATTACHED) == 1
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    hud_commit()
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    _n = len(run.events)
    hud_commit()
    assert ("hud_find", 0x240C, roots[0]) in run.events[_n:]
    assert sorted(e[1] for e in run.events[_n:]
                  if e[0] == "hud_attach") == sorted(roots)
    assert all(e[2] == _widget for e in run.events[_n:]
               if e[0] == "hud_attach")
    assert set(run.hud_children) == set(roots)
    assert run.last_slot(264) == "像素变化就绪"
    assert run.u32(_widget + 0x28) == 1
    # partial detach (only the current root lost it): the
    # find-dedup re-attaches just that root, no duplicates
    del run.hud_children[roots[0]]
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    hud_commit()
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    _n = len(run.events)
    hud_commit()
    assert [e[1] for e in run.events[_n:]
            if e[0] == "hud_attach"] == [roots[0]]
    assert run.u32(_widget + 0x28) == 1
    # 2) same text, language switched, no republish: commit
    # dispatch treats it as unrendered and rewrites the
    # English ASCII slot (kind 2), not the re-assert
    uc.mem_write(_widget + 0x44, struct.pack("<I", 0))
    run.lang = 1
    _n = len(run.events)
    hud_commit()
    assert ("ascii", "Pixel shift ready", 264, 111) in \
        run.events[_n:], run.events[_n:]
    assert run.u32(_widget + 0xC) == 2
    assert run.u32(_widget + 0x28) == 1
    assert run.u32(_hstate + hud.S_LANG) == 1
    # same language again: per-commit re-assert, no slot
    # rewrite (language read is the only extra stock call)
    uc.mem_write(_widget + 0x44, struct.pack("<I", 0))
    _n = len(run.events)
    hud_commit()
    assert not [e for e in run.events[_n:]
                if e[0] in ("utf16", "ascii", "hud_find",
                            "hud_attach")], run.events[_n:]
    assert any(e[0] == "binder" for e in run.events[_n:])
    assert run.u32(_widget + 0x44) == 1
    # dedup hit with a changed language still bumps the
    # generation (producer), then commit renders zh again
    _pub = run.u32(_hstate + hud.S_PUBLISH)
    run.lang = 26
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    assert run.u32(_hstate + hud.S_PUBLISH) != _pub
    hud_commit()
    assert run.last_slot(264) == "像素变化就绪"
    assert run.u32(_widget + 0xC) == 3
    # identical republish in the SAME language is still a
    # no-op (deadline semantics unchanged)
    _pub = run.u32(_hstate + hud.S_PUBLISH)
    assert run.call(hud.SHOW, (hud_desc(flags=2, text=table),
                               )) == 0
    assert run.u32(_hstate + hud.S_PUBLISH) == _pub
    # 3) visible==1 but stock hid the widget field, plus a
    # language switch: full render (find + English slot
    # write + show), never the field-only re-assert
    assert run.u32(_hstate + hud.S_VISIBLE) == 1
    uc.mem_write(_widget + 0x28, struct.pack("<I", 0))
    uc.mem_write(_widget + 0x44, struct.pack("<I", 0))
    run.lang = 1
    _n = len(run.events)
    hud_commit()
    assert ("hud_find", 0x240C, roots[0]) in run.events[_n:]
    assert ("ascii", "Pixel shift ready", 264, 111) in \
        run.events[_n:], run.events[_n:]
    assert any(e[0] == "binder" for e in run.events[_n:])
    assert run.u32(_widget + 0x28) == 1
    assert run.u32(_hstate + hud.S_LANG) == 1
    run.lang = 26
    assert run.call(hud.CLEAR, (0xC2020000,)) == 0
    hud_commit()
    # no menu block: ERR_STATE / hud_state -1; commit and
    # traverse hooks are no-ops reaching stock resume
    run2 = Run({})
    run2.hud_live = True
    run2.uc.mem_write(desc, struct.pack(
        "<IIIIIIII", 32 | (1 << 16), 0xC2020000, 4, 0, txt,
        0, 0, 0))
    run2.uc.mem_write(txt, "HUD OK\0".encode())
    assert run2.call(hud.SHOW, (desc,)) == 3
    assert run2.call(hud.CLEAR, (0xC2020000,)) == 3
    assert run2.call(hud.STATE_Q) == 0xFFFFFFFF
    assert run2.call(hud.COMMIT_HOOK) == 1
    run2.call(hud.TRAVERSE_HOOK)
    assert run2.events == [("commit_stock",),
                           ("traverse_stock",)], run2.events
    # SLOW+DEMO: registration order DEMO first (name sort), row
    # order by order_key 长曝光(380, one scheme-B row)/示范(600)
    run, _ = check("slow+demo",
                   {"SLOW.PATCH": (SLOW, A), "DEMO.PATCH": (DEMO, A)},
                   [["DEMO.PATCH", "S=01"], ["SLOW.PATCH", "S=01"], HOST2],
                   order=["SLOW.PATCH", "DEMO.PATCH"])
    assert run.own_rows()[0] == 2
    assert [c[0] for c in run.own_controls()] == [291, 292]
    assert [c[5] for c in run.own_controls()] == [294, 295]
    assert [c[6] for c in run.own_controls()] == [0x2402, 0x2403]
    assert run.last_slot(291) == "长曝光"
    assert run.last_slot(292) == "示范"
    assert (run.last_slot(294) or "").strip() == ""
    assert run.call(run.row_handler(1)) == 0  # demo stage 1
    assert run.last_slot(295) == "1"
    open_sub(run, 0)
    assert run.last_slot(294) == "OFF" and run.last_slot(295) == "ON"
    assert run.call(run.row_handler(0)) == 0  # ext -> ON
    assert run.last_slot(294) == "ON"
    assert run.call(run.row_handler(0)) == 0  # ext -> OFF
    assert run.last_slot(294) == "OFF"
    # deleting either leaves one row (slow-only/demo-only above);
    # bad package isolation both ways
    run, _ = check("bad-between",
                   {"DEMO.PATCH": (DEMO, A), "N.PATCH": (SLOW_BAD, A),
                    "SLOW.PATCH": (SLOW, A)},
                   [["DEMO.PATCH", "S=01"], ["N.PATCH", "S=07"],
                    ["SLOW.PATCH", "S=01"], HOST2])
    assert run.own_rows()[0] == 2
    run, _ = check("slow-badcrc+demo",
                   {"SLOW.PATCH": (SLOW_BAD, A), "DEMO.PATCH": (DEMO, A)},
                   [["DEMO.PATCH", "S=01"], ["SLOW.PATCH", "S=07"], HOST1])
    assert run.own_rows()[0] == 1 and run.last_slot(291) == "示范"
    # old MENU / combined WL vs host pre-registration: S=12, SLOW ok
    run, _ = check("old-menu+slow",
                   {"MENU.PATCH": (MENU, A), "SLOW.PATCH": (SLOW, A)},
                   [["MENU.PATCH", "S=12", "P=4d454e55"],
                    ["SLOW.PATCH", "S=01"], HOST1])
    assert run.own_rows()[0] == 1
    run, _ = check("old-wl+slow",
                   {"WL.PATCH": (WL, A), "SLOW.PATCH": (SLOW, A)},
                   [["SLOW.PATCH", "S=01"], ["WL.PATCH", "S=12"], HOST1])
    assert run.own_rows()[0] == 1
    run, _ = check("old-menu-only", {"MENU.PATCH": (MENU, A)},
                   [["MENU.PATCH", "S=12"], HOST0])
    assert run.own_rows()[0] == 0 and run.setup_rows() == 36
    # old resident package: S=05 (loader code; doc table fixed)
    run, _ = check("old-resident-slow", {"SLOW.PATCH": (OLD_SLOW, A)},
                   [["SLOW.PATCH", "S=05"], HOST0])
    assert run.own_rows()[0] == 0
    # duplicate pkg_id S=10, other package unaffected
    run, _ = check("dup-slow",
                   {"SLOW.PATCH": (SLOW, A), "SLOW2.PATCH": (SLOW, A),
                    "DEMO.PATCH": (DEMO, A)},
                   [["DEMO.PATCH", "S=01"], ["SLOW.PATCH", "S=01"],
                    ["SLOW2.PATCH", "S=10"], HOST2])
    assert run.own_rows()[0] == 2
    # 11th row: ERR_FULL magic, INIT success, no cascade,
    # 10 rows built (MAX_ROWS=10, meta total 10 / per-screen 8)
    files = {f"A{i:02d}.PATCH": (repack_pkg_id(DEMO, 0x44450000 + i,
                                               f"DE{i}"), A)
             for i in range(1, 12)}
    run, _ = check("eleven-rows-full", files,
                   [[f"A{i:02d}.PATCH", "S=01"] for i in range(1, 11)] +
                   [["A11.PATCH", "S=01", "M=5a364446"],
                    ["MENUHOST", "S=01", "M=5a36483a"]])
    assert run.own_rows()[0] == 10
    _r, _meta = run.own_rows()
    assert run.u32(_meta + 0x14) == 10 | (8 << 16)  # total/per-screen
    _geo = run.u32(_meta + 4)
    assert run.u32(_geo) == 8                       # geo head count
    _box = run.u32(_geo + 4)
    assert [struct.unpack("<4H", run.uc.mem_read(_box + 8 * i, 8))
            for i in range(8)] == \
        [(72, 62 + 52 * i, 702, 110 + 52 * i) for i in range(8)]
    # layout: title + terminator + terminator (return icon gone)
    _layout = run.u32(_meta + 8)
    _recs = [struct.unpack("<8I", run.uc.mem_read(_layout + 32 * i, 32))
             for i in range(3)]
    assert _recs[0][7] == 0x2401 << 16 and _recs[1] == _recs[2], _recs
    assert all(r[1] != 0xD43 for r in _recs)
    assert [c[0] for c in run.own_controls()] == list(host.LABEL_SLOTS)
    assert [c[5] for c in run.own_controls()] == list(host.VALUE_SLOTS)
    # INIT-failure stop path still finalizes registered rows
    run, _ = check("init-stop-finalize",
                   {"A.PATCH": (SLOW, A), "B.PATCH": (strip_meta(MENU), A),
                    "C.PATCH": (DEMO, A)},
                   [["A.PATCH", "S=01"],
                    ["B.PATCH", "S=0e", "M=5a364d45"], HOST1])
    assert run.own_rows()[0] == 1 and run.last_slot(291) == "长曝光"
    # legacy no-META combined first: finalize fingerprint fails,
    # legacy menu untouched, host log S=0e
    run, _ = check("legacy-nometa-host-fail",
                   {"A.PATCH": (strip_meta(WL), A),
                    "SLOW.PATCH": (SLOW, A)},
                   [["A.PATCH", "S=01", "P=00000000"],
                    ["SLOW.PATCH", "S=01"],
                    ["MENUHOST", "S=0e", "M=5a364845"]])
    assert run.own_rows()[0] == 4  # legacy combined page remains
    # B-cave edit forbidden S=13, SLOW unaffected
    run, _ = check("badforbidden-b+slow",
                   {"B.PATCH": (BADFORBIDDEN_B, A),
                    "SLOW.PATCH": (SLOW, A)},
                   [["B.PATCH", "S=13"], ["SLOW.PATCH", "S=01"], HOST1])
    assert run.own_rows()[0] == 1
    # lowercase + attr 0/archive two-pass
    run, _ = check("lowercase-attr",
                   {"slow.patch": (SLOW, 0), "demo.patch": (DEMO, A),
                    "notes.txt": (b"x", A)},
                   [["demo.patch", "S=01"], ["slow.patch", "S=01"], HOST2])
    assert run.own_rows()[0] == 2
    # >16 truncation + host line last
    files = {f"P{i:02d}.PATCH": (SAMP, A) for i in range(18)}
    run = Run(files)
    log = run.run()
    lines = log.strip().split("\n")
    print("truncation:", lines[0], "...", lines[-2], lines[-1],
          f"({len(lines)} lines)")
    assert lines[0].startswith("LOADER S=03"), lines
    assert lines[1].startswith("P00.PATCH S=01"), lines
    assert sum("S=10" in l for l in lines) == 15, lines
    assert lines[-2].startswith("*TRUNC* S=14"), lines
    assert lines[-1].startswith("MENUHOST S=02"), lines

    # SLOW+SOUND: main 3 rows （肩屏倒计时/扩展曝光/快门声
    # subpage entry), sub 3 rows
    run, _ = check("slow-sound-subpage",
                   {"SLOW.PATCH": (SLOW, A), "SOUND.PATCH": (SOUND, A)},
                   [["SLOW.PATCH", "S=01"], ["SOUND.PATCH", "S=01"],
                    HOST2])
    assert run.own_rows()[0] == 2
    assert run.last_slot(291) == "长曝光"
    assert run.last_slot(292) == "快门声"
    assert (run.last_slot(294) or "").strip() == ""
    assert run.last_slot(295) == "OFF"
    assert run.last_slot(298) == "Z6++"

    def row_events(idx):
        _r, meta = run.own_rows()
        ev = run.u32(run.u32(meta + 0x10) + idx * 4)
        return [struct.unpack_from(
            "<4I", run.uc.mem_read(ev, 256), 16 * i) for i in range(16)]

    # entry row enter dest 933 (handler opens sub page 955),
    # slow row dest 933, back dest 934 in main view
    assert all(e[3] == 933 for e in row_events(1)
               if e[0] in m.ENTER_EVENTS)
    assert all(e[3] == 933 for e in row_events(0)
               if e[0] in m.ENTER_EVENTS)
    assert all(e[3] == 934 for e in row_events(1)
               if e[0] in (0x23A, 0x255, 0x2B0))
    # enter subpage: handler flips view, meta count 3, sub slots
    run.uc.mem_write(0xC1F9AC44, b"\0")          # focus = items
    assert run.call(run.row_handler(1)) == 0
    assert run.own_rows()[0] == 3
    # real open_page runs cb0 on the sub page; simulate it here
    _cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10))
    _state = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    assert run.call(_cb0 & ~1, (_state + host.SUB_OBJ_OFF,)) == 1
    assert run.last_slot(291) == "开关"
    assert run.last_slot(292) == "声音选择"
    assert run.last_slot(293) == "音量"
    # no SHUTTER WAVs on this card: choose shows OFF (6-slot probe)
    assert run.last_slot(294) == "OFF" and run.last_slot(295) == "OFF"
    assert run.last_slot(296) == "100%"
    assert run.last_slot(298) == "快门声"
    assert run.open_calls == [(2, 955)], run.open_calls
    # sub page obj/meta built in host block; getter hook returns it
    state = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    sub_obj = state + host.SUB_OBJ_OFF
    assert run.u32(sub_obj) == (955 << 16) | 2
    assert run.u32(sub_obj + 4) == m.PARENT_OBJ
    assert run.u32(sub_obj + 0x28) == state + host.SUB_META_OFF
    assert run.u32(state + host.SUB_META_OFF + 0x14) == 3 | (3 << 16)
    assert run.call(host.PAGE_GETTER_HOOK, (2, 955)) == sub_obj
    # choice obj/meta still built (id 956) but choice view stays
    # on the current page object; separate page never rendered
    # its own rows in QEMU
    choice_obj = state + host.CHOICE_OBJ_OFF
    assert run.u32(choice_obj) == (956 << 16) | 2
    assert run.u32(choice_obj + 0x28) == state + host.CHOICE_META_OFF
    assert run.u32(choice_obj + 4) == sub_obj  # parent = sub obj
    assert run.call(host.PAGE_GETTER_HOOK, (2, 956)) == choice_obj
    # (2, stock id) orig path jumps into EG getter body: QEMU covers
    assert run.call(host.PAGE_GETTER_HOOK, (7, 955)) == 0
    # cb0 on sub page fixes dests: enter 933, back 933 + back_stub (opens page 0)
    cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10))
    assert run.call(cb0 & ~1, (m.OWN_PAGE_OBJ,)) == 1
    assert all(e[3] == 933 for e in row_events(0)
               if e[0] in m.ENTER_EVENTS)
    backs = [e for e in row_events(0) if e[0] in (0x23A, 0x255, 0x2B0)]
    assert all(e[3] == 934 for e in backs), backs
    assert all(host.SUB_BASE <= (e[1] & ~1) < host.HOST_END
               for e in backs), backs
    # --- choice page: volume row opens 5-option list (window 5)
    def view():
        return run.u32(state + 24)
    def sel_screen(obj=None):
        return struct.unpack(
            "<H", run.uc.mem_read((obj or sub_obj) + 0x16, 2))[0]
    def choice_labels():
        return [run.last_slot(s) for s in host.LABEL_SLOTS[:5]]
    def move_handler(code):
        return [e[1] for e in row_events(0) if e[0] == code][0]
    assert run.call(run.row_handler(2)) == 0   # volume row
    assert run.open_calls[-1] == ("nav", 943), run.open_calls
    assert view() == 2 and run.own_rows()[0] == 5
    assert run.last_slot(298) == "音量"
    # five档 exactly fill the window: all visible on open
    assert choice_labels() == ["  50%", "  75%", "*100%",
                               " 150%", " 200%"], choice_labels()
    assert sel_screen() == 2                   # highlight current
    assert all(e[3] == 933 for e in row_events(0)
               if e[0] in m.ENTER_EVENTS)      # OK stays, flip back
    down = move_handler(0x239)
    up = move_handler(0x238)
    assert host.HOST_BASE <= (down & ~1) < host.HOST_END
    assert run.call(down & ~1) == 0            # -> 150%
    assert sel_screen() == 3 and view() == 2
    assert run.call(down & ~1) == 0            # -> 200%
    assert sel_screen() == 4
    assert choice_labels() == ["  50%", "  75%", "*100%",
                               " 150%", " 200%"], choice_labels()
    assert run.call(down & ~1) == 0            # wrap -> 50%
    assert sel_screen() == 0
    assert choice_labels()[0] == "  50%"
    assert run.call(up & ~1) == 0              # wrap -> 200%
    assert sel_screen() == 4 and choice_labels()[-1] == " 200%"
    # left/back: preview restored to 100%, back on volume row
    backs = [e for e in row_events(0) if e[0] in (0x23A, 0x255, 0x2B0)]
    # dest 934 pre-handler; flip suppress flag makes cb0 during
    # navigate943 rewrite it 933 before framework reads it
    assert all(e[3] == 934 for e in backs), backs
    assert run.call(backs[0][1] & ~1) == 0
    assert view() == 1 and run.own_rows()[0] == 3
    assert sel_screen(sub_obj) == 2            # volume row again
    assert run.call(cb0 & ~1, (sub_obj,)) == 1
    assert run.last_slot(296) == "100%", run.last_slot(296)
    # reopen, move to 150%, OK confirms and persists in value
    assert run.call(run.row_handler(2)) == 0
    assert sel_screen() == 2
    assert run.call(down & ~1) == 0
    assert run.call(run.row_handler(3)) == 0   # confirm row 3 = 150%
    assert view() == 1 and run.own_rows()[0] == 3
    assert run.call(cb0 & ~1, (sub_obj,)) == 1
    assert run.last_slot(296) == "150%", run.last_slot(296)
    # choose row with no WAVs: count 0, stays on subpage
    assert run.call(run.row_handler(1)) == 0
    assert view() == 1 and run.own_rows()[0] == 3
    # switch via sub row 0 handler: no WAVs on card, stays OFF
    assert run.call(run.row_handler(0)) == 0
    assert run.last_slot(294) == "OFF"
    assert run.call(backs[0][1] & ~1) == 0
    assert run.own_rows()[0] == 2
    assert run.call(cb0 & ~1, (m.OWN_PAGE_OBJ,)) == 1
    assert run.last_slot(291) == "长曝光"
    assert run.last_slot(292) == "快门声"
    assert run.last_slot(295) == "OFF"   # entry summary (no WAV)
    assert run.last_slot(298) == "Z6++"
    assert all(e[3] == 933 for e in row_events(1)
               if e[0] in m.ENTER_EVENTS)
    assert all(e[3] == 934 for e in row_events(1)
               if e[0] in (0x23A, 0x255, 0x2B0))
    # tab preview (focus=1) resets a sub view left open
    assert run.call(run.row_handler(1)) == 0
    assert run.own_rows()[0] == 3
    run.uc.mem_write(0xC1F9AC44, b"\1")          # focus = tab column
    assert run.call(cb0 & ~1, (m.OWN_PAGE_OBJ,)) == 1
    assert run.own_rows()[0] == 2
    assert run.last_slot(298) == "Z6++"
    # SLOW.CFG persist (v7, two switches): real loader + host boot state.
    # OFF config: row present, switch OFF, 122 list never built,
    # stable word not magic|1, getter stock 112 (dial stock).
    _get_en = int(MANIFEST["slow_shutter"]["get_enabled"], 16)
    _getter = int(MANIFEST["slow_shutter"]["getter"], 16)
    # Clean release: diag "trace" manifest section removed;
    # stable alias/magic live under cap_descriptor.
    _cap = MANIFEST["slow_shutter"]["cap_descriptor"]
    _stable = int(_cap["stable_alias"], 16)
    _stable_magic = int(_cap["stable_magic"], 16)

    def slow_boot_state(run):
        blocks = [p for p, sz in run.allocs if sz == 14080]
        assert len(blocks) == 1, run.allocs
        blk = blocks[0]
        count_ptr = STACK + 0x6000
        run.uc.mem_write(count_ptr, struct.pack("<I", 0))
        lst = run.call(_getter, (count_ptr,))
        return {
            "enabled_blk": run.u32(blk + 6164),
            "built_magic": run.u32(blk + 6168),
            "get_enabled": run.call(_get_en),
            "stable": run.u32(_stable),
            "getter_count": run.u32(count_ptr),
            "getter_list": lst,
            "blk": blk,
        }

    run, _ = check("slow-cfg-off",
                   {"SLOW.PATCH": (SLOW, A),
                    "SLOW.CFG": (slow_cfg(0), A)},
                   [["SLOW.PATCH", "S=01", "M=5a365338"], HOST1])
    st = slow_boot_state(run)
    assert st["get_enabled"] == 0 and st["enabled_blk"] == 0, st
    assert st["built_magic"] != 0x534C, st  # 122 list not built
    assert st["stable"] != _stable_magic | 1, st
    assert st["getter_count"] == 112, st    # stock dial list
    assert run.last_slot(291) == "长曝光"
    open_sub(run, 0)   # existing Z6S2 config read unchanged
    assert run.last_slot(291) == "扩展曝光"
    assert run.last_slot(294) == "OFF", run.last_slot(294)
    assert run.last_slot(295) == "ON"      # countdown persisted ON
    assert run.files["SLOW.CFG"][0] == slow_cfg(0)
    # toggle ON from persisted OFF: builds, stable on, getter
    # 122, and SLOW.CFG rewritten ON for the next boot
    assert run.call(run.row_handler(0)) == 0  # 扩展曝光 row
    st = slow_boot_state(run)
    assert st["get_enabled"] == 1 and st["enabled_blk"] == 1, st
    assert st["built_magic"] == 0x534C, st
    assert st["stable"] == _stable_magic | 1, st
    assert st["getter_count"] == 122, st
    assert run.files["SLOW.CFG"][0] == slow_cfg(1), \
        run.files["SLOW.CFG"]
    # toggle back OFF (stock tier, immediate): config OFF again
    assert run.call(run.row_handler(0)) == 0
    st = slow_boot_state(run)
    assert st["get_enabled"] == 0, st
    assert st["stable"] == _stable_magic, st
    assert st["getter_count"] == 112, st
    assert run.files["SLOW.CFG"][0] == slow_cfg(0)
    # fresh boot on the written OFF config stays OFF
    run, _ = check("slow-cfg-off-reboot",
                   {"SLOW.PATCH": (SLOW, A),
                    "SLOW.CFG": (run.files["SLOW.CFG"][0], A)},
                   [["SLOW.PATCH", "S=01", "M=5a365338"], HOST1])
    st = slow_boot_state(run)
    assert st["get_enabled"] == 0 and st["getter_count"] == 112, st
    # ON config boots ON with ext list + stable word
    run, _ = check("slow-cfg-on",
                   {"SLOW.PATCH": (SLOW, A),
                    "SLOW.CFG": (slow_cfg(1), A)},
                   [["SLOW.PATCH", "S=01", "M=5a365338"], HOST1])
    st = slow_boot_state(run)
    assert st["get_enabled"] == 1 and st["enabled_blk"] == 1, st
    assert st["stable"] == _stable_magic | 1, st
    assert st["getter_count"] == 122, st
    open_sub(run, 0)
    assert run.last_slot(294) == "ON"
    # corrupt config (bad CRC / short) boots ext OFF + cd ON
    for name, cfg in (("slow-cfg-badcrc",
                       slow_cfg(0)[:7] + b"\xff"),
                      ("slow-cfg-short", slow_cfg(0)[:4])):
        run, _ = check(name,
                       {"SLOW.PATCH": (SLOW, A),
                        "SLOW.CFG": (cfg, A)},
                       [["SLOW.PATCH", "S=01", "M=5a365338"], HOST1])
        st = slow_boot_state(run)
        assert st["get_enabled"] == 0, (name, st)
        assert st["getter_count"] == 112, (name, st)
        open_sub(run, 0)
        assert run.last_slot(294) == "OFF"  # ext default OFF
        assert run.last_slot(295) == "ON"   # countdown default ON
        assert run.files["SLOW.CFG"][0] == cfg  # not rewritten
    # subset without JOY: SLOW+SOUND+GRID = 3 main rows (scheme B)
    GRID = pkg("GRID.PATCH")
    run, _ = check("daily-three-rows",
                   {"SLOW.PATCH": (SLOW, A), "SOUND.PATCH": (SOUND, A),
                    "GRID.PATCH": (GRID, A)},
                   [["GRID.PATCH", "S=01"], ["SLOW.PATCH", "S=01"],
                    ["SOUND.PATCH", "S=01"], HOST3])
    assert run.own_rows()[0] == 3, run.own_rows()
    assert [run.last_slot(s) for s in host.LABEL_SLOTS[:3]] == \
        ["长曝光", "画幅与辅助线", "快门声"], \
        [run.last_slot(s) for s in host.LABEL_SLOTS[:3]]
    # GRID merged subpage in the real host: 6 rows, parent OFF
    assert run.last_slot(295) == "OFF"
    open_sub(run, 1)
    assert [run.last_slot(x) for x in host.LABEL_SLOTS[:6]] == \
        ["画幅", "比例", "框外遮挡", "裁切标记", "辅助线", "线型"]
    assert run.last_slot(295) == "21:9"
    # subset with JOY: 4 main rows in scheme-B purpose order
    # 长曝光(380)/画幅与辅助线(390)/快门声(400)/摇杆操作(500,
    # default ON)
    run, _ = check("daily-four-rows",
                   {"SLOW.PATCH": (SLOW, A), "SOUND.PATCH": (SOUND, A),
                    "GRID.PATCH": (GRID, A), "JOY.PATCH": (JOY, A)},
                   [["GRID.PATCH", "S=01"], ["JOY.PATCH", "S=01",
                     "M=5a364a33", "P=4a4f5931"],
                    ["SLOW.PATCH", "S=01"], ["SOUND.PATCH", "S=01"],
                    HOST4])
    assert run.own_rows()[0] == 4, run.own_rows()
    _r, _meta = run.own_rows()
    assert run.u32(_meta + 0x14) == 4 | (4 << 16)
    assert [run.last_slot(s) for s in host.LABEL_SLOTS[:4]] == \
        ["长曝光", "画幅与辅助线", "快门声", "摇杆操作"], \
        [run.last_slot(s) for s in host.LABEL_SLOTS[:4]]
    assert (run.last_slot(294) or "").strip() == ""  # 长曝光 blank
    assert run.last_slot(295) == "OFF"     # grid parent
    assert run.last_slot(288) == "ON"      # JOY row 3
    assert [c[0] for c in run.own_controls()] == \
        list(host.LABEL_SLOTS[:4])
    assert [c[5] for c in run.own_controls()] == \
        list(host.VALUE_SLOTS[:4])
    assert [c[6] for c in run.own_controls()] == \
        [0x2402 + i for i in range(4)]
    assert run.uc.mem_read(m.FONT_BYTE_ADDR, 1) == b"\x02"  # CN
    # language: only 26=Simplified Chinese is ours (above,
    # font 2); 27=Traditional, 29=Japanese and any other
    # getter value (incl. English) fall back to English
    for _lang, _labels, _sub in (
            (27, ["Long exposure", "Aspect ratio and grid",
                  "Shutter sound", "Sub-selector navigation"],
             ["Shutter sound", "Enable", "Sound selection",
              "Volume"]),
            (29, ["Long exposure", "Aspect ratio and grid",
                  "Shutter sound", "Sub-selector navigation"],
             ["Shutter sound", "Enable", "Sound selection",
              "Volume"]),
            (0, ["Long exposure", "Aspect ratio and grid",
                  "Shutter sound", "Sub-selector navigation"],
             ["Shutter sound", "Enable", "Sound selection",
              "Volume"])):
        run_l, _ = check(f"daily-four-lang{_lang}",
                         {"SLOW.PATCH": (SLOW, A),
                          "SOUND.PATCH": (SOUND, A),
                          "GRID.PATCH": (GRID, A),
                          "JOY.PATCH": (JOY, A)},
                         [["GRID.PATCH", "S=01"],
                          ["JOY.PATCH", "S=01"],
                          ["SLOW.PATCH", "S=01"],
                          ["SOUND.PATCH", "S=01"], HOST4],
                         lang=_lang)
        assert [run_l.last_slot(s)
                for s in host.LABEL_SLOTS[:4]] == _labels, \
            (_lang, [run_l.last_slot(s)
                     for s in host.LABEL_SLOTS[:4]])
        assert run_l.last_slot(288) == "ON"  # JOY row 3
        assert run_l.uc.mem_read(m.FONT_BYTE_ADDR, 1) == b"\x13", \
            _lang
        # subpage title/rows + choice title follow the language
        run_l.uc.mem_write(0xC1F9AC44, b"\0")  # focus = items
        assert run_l.call(run_l.row_handler(2)) == 0  # sound sub
        assert [run_l.last_slot(s) for s in (298, 291, 292, 293)] \
            == _sub, (_lang, [run_l.last_slot(s)
                              for s in (298, 291, 292, 293)])
        assert run_l.call(run_l.row_handler(2)) == 0  # vol choice
        assert run_l.last_slot(298) == _sub[3], _lang

    # Tab-column preview after a language change (2026-12-15):
    # preview open(2,0) has no enter handler, and row widgets
    # cache slot length/font at build (before own_cb0), so the
    # page getter must rewrite slots in the new language before
    # returning the page record.  run is CN here; flip to EN and
    # back through the getter only (no cb0/handler in between).
    run.lang = 0
    assert run.call(host.PAGE_GETTER_HOOK, (2, 0)) == m.OWN_PAGE_OBJ
    assert [run.last_slot(s) for s in host.LABEL_SLOTS[:4]] == \
        ["Long exposure", "Aspect ratio and grid",
         "Shutter sound", "Sub-selector navigation"]
    assert run.uc.mem_read(m.FONT_BYTE_ADDR, 1) == b"\x13"
    # same language: getter must not rewrite slots (unrelated
    # lookups) -- no new utf16 slot events
    _n = len([e for e in run.events if e[0] == "utf16"])
    assert run.call(host.PAGE_GETTER_HOOK, (2, 0)) == m.OWN_PAGE_OBJ
    assert len([e for e in run.events if e[0] == "utf16"]) == _n
    run.lang = 26
    assert run.call(host.PAGE_GETTER_HOOK, (2, 0)) == m.OWN_PAGE_OBJ
    assert [run.last_slot(s) for s in host.LABEL_SLOTS[:4]] == \
        ["长曝光", "画幅与辅助线", "快门声", "摇杆操作"]
    assert run.uc.mem_read(m.FONT_BYTE_ADDR, 1) == b"\x02"

    # JOY publish/handler direct: firmware static hook literal
    # -> input_publish (host arbitration; JOY handler slot 0).
    assert run.u32(0x101B63E6 + 14) == \
        int(MANIFEST["input_host"]["publish"], 16) | 1
    # Stock resume at 0x101B63F8: pending!=0 sets bit0 and pops
    # {r4,pc} (pending==0 would call the wake/notify helper).
    assert bytes(run.uc.mem_read(0x101B63E6, 14)) == \
        bytes.fromhex("dff80cf0") + b"\x00\xbf" * 5, \
        bytes(run.uc.mem_read(0x101B63E6, 18)).hex()
    _publish = run.u32(0x101B63E6 + 14) & ~1
    LIVE = 0xC1F90DF8
    SRC = STACK + 0x5000
    PSTACK = STACK + 0x5100
    PARR = STACK + 0x5200
    ROOT = STACK + 0x5300

    def joy_report(words, root_word=0x00010002,  # (id<<16)|type
                   phase=4, stack=True):
        run.uc.mem_write(SRC, struct.pack("<12I", *words))
        run.uc.mem_write(LIVE, b"\xee" * 48)
        run.uc.mem_write(0xC1815A74 + 0x10, struct.pack("<I", 2))
        run.uc.mem_write(ROOT, struct.pack("<I", root_word))
        run.uc.mem_write(PARR, struct.pack("<I", ROOT))
        run.uc.mem_write(PSTACK + 8, struct.pack("<II", 1, PARR))
        run.uc.mem_write(0xC181F930,
                         struct.pack("<I", PSTACK if stack else 0))
        run.uc.mem_write(0xC183DF3C, bytes([phase]))
        run.uc.reg_write(UC_ARM_REG_R0 + 4, 0x12345678)
        run.call(_publish, (SRC,))
        assert run.uc.reg_read(UC_ARM_REG_R0 + 4) == 0x12345678
        assert run.u32(0xC1815A74 + 0x10) == 3  # pending bit0 set
        return struct.unpack("<12I", run.uc.mem_read(LIVE, 48))

    def W(w0=0, w1=0, w2=0):
        w = [0] * 12          # 48B report, u32 words
        w[0], w[1], w[2] = w0, w1, w2
        return w

    # menu root: sub down -> d-pad down, word2 cleared
    out = joy_report(W(w2=0x10))
    assert out[0] == 0x10 and out[2] == 0, out[:3]
    # centre -> OK; direction+centre both; Fn2 preserved
    out = joy_report(W(w2=0x8000 | 0x4000))
    assert out[1] == 1 and out[2] == 0x4000, out[:3]
    out = joy_report(W(w0=0x80, w1=0x8000, w2=0x20 | 0x8000))
    assert out[0] == 0xA0 and out[1] == 0x8001 and out[2] == 0
    # diagonals cleared, not mapped (WL-Z7 semantics)
    out = joy_report(W(w2=0x0F))
    assert out[0] == 0 and out[2] == 0, out[:3]
    # playback root type 3 + phase 1: translates
    out = joy_report(W(w2=0x40), root_word=0x00090003, phase=1)
    assert out[0] == 0x40 and out[2] == 0, out[:3]
    # playback phase != 1: untouched bytes
    out = joy_report(W(w2=0x40), root_word=0x00090003, phase=2)
    assert out[0] == 0 and out[2] == 0x40, out[:3]
    # shooting root: untouched (AF point move stays stock)
    out = joy_report(W(w2=0x10 | 0x8000), root_word=0x00020001,
                     phase=1)
    assert out[0] == 0 and out[1] == 0 and out[2] == 0x8010, out[:3]
    # i-menu-like root (not menu id, not type 3): untouched
    out = joy_report(W(w2=0x10), root_word=0x00030005, phase=1)
    assert out[2] == 0x10, out[:3]
    # null page stack: untouched, no crash
    out = joy_report(W(w2=0x10), stack=False)
    assert out[2] == 0x10, out[:3]
    # full 48B copy: tail words verbatim
    words = W(w2=0x10)
    words[3:] = list(range(3, 12))
    out = joy_report(words)
    assert list(out[3:]) == list(range(3, 12)), out
    # v16 masked publish, no PIXEL handler (slot 1 empty):
    # full bits masked for arbitration then restored
    # byte-identically before JOY/stock resume
    out = joy_report(W(w0=0xC0000000, w2=0x10))
    assert out[0] == 0xC0000010 and out[2] == 0, out[:3]
    out = joy_report(W(w0=0xC0000000), stack=False)
    assert out[0] == 0xC0000000, out[:3]

    # toggle JOY OFF via its row (row 3): value OFF, JOY.CFG
    assert run.call(run.row_handler(3)) == 0
    assert run.last_slot(288) == "OFF"
    _cfg = run.files["JOY.CFG"][0]
    assert _cfg[:4] == b"Z6JY" and _cfg[4] == 0, _cfg
    out = joy_report(W(w2=0x10 | 0x8000))
    assert out[0] == 0 and out[1] == 0 and out[2] == 0x8010, out[:3]
    # toggle back ON: cfg ON, translation resumes
    assert run.call(run.row_handler(3)) == 0
    assert run.last_slot(288) == "ON"
    assert run.files["JOY.CFG"][0][4] == 1
    out = joy_report(W(w2=0x10))
    assert out[0] == 0x10 and out[2] == 0, out[:3]

    # JOY.CFG persistence: OFF config boots OFF; corrupt -> ON
    def joy_cfg(enabled):
        body = b"Z6JY" + bytes([enabled, 0])
        crc = 0
        for b in body:
            crc ^= b << 8
            for _ in range(8):
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF \
                    if crc & 0x8000 else (crc << 1) & 0xFFFF
        return body + struct.pack(">H", crc)

    run, _ = check("joy-cfg-off",
                   {"JOY.PATCH": (JOY, A),
                    "JOY.CFG": (joy_cfg(0), A)},
                   [["JOY.PATCH", "S=01", "M=5a364a33"], HOST1])
    assert run.last_slot(291) == "摇杆操作"
    assert run.last_slot(294) == "OFF"
    run, _ = check("joy-cfg-corrupt",
                   {"JOY.PATCH": (JOY, A),
                    "JOY.CFG": (joy_cfg(0)[:7] + b"\xff", A)},
                   [["JOY.PATCH", "S=01", "M=5a364a33"], HOST1])
    assert run.last_slot(294) == "ON"      # default ON
    # duplicate JOY: S=10 duplicate pkg_id (no EDITS since
    # host arbitration), first instance unaffected
    run, _ = check("dup-joy",
                   {"JOY.PATCH": (JOY, A), "JOY2.PATCH": (JOY, A)},
                   [["JOY.PATCH", "S=01"], ["JOY2.PATCH", "S=10"],
                    HOST1])
    assert run.own_rows()[0] == 1
    # DCIM reverted (2026-12-16 z7align): picture-folder
    # packages are ignored again, Z6 dir only
    run, _ = check("dcim-ignored",
                   {"DCIM/100NZ6_1/SLOW.PATCH": (SLOW, A)},
                   [["WL.PATCH", "S=02"], HOST0])
    assert "DCIM/100NZ6_1/SLOW.PATCH" in run.files
    assert "SLOW.PATCH" not in run.files
    # PIXEL+JOY coexistence: both register input handlers
    # (slots 1/0), menu remap works, armed+shooting full
    # press eaten through firmware publish, JOY untouched
    run, _ = check("pixel-joy",
                   {"JOY.PATCH": (JOY, A),
                    "PIXEL.PATCH": (PIXEL, A)},
                   [["JOY.PATCH", "S=01"],
                    ["PIXEL.PATCH", "S=01"], HOST2])
    assert run.u32(0xCC42FE04) & 1      # JOY handler slot 0
    assert run.u32(0xCC42FE0C) & 1      # PIXEL handler slot 1
    # PIXEL group-3 subpage really registered in the host
    # (开关/张数/延迟/间隔/标定, orders 100/200/300/350/400,
    # flags 0x302; v27 cal row, v30 interval row).
    # Regression 2026-12-16: movs r12,#5 between cmp/bhi in
    # mr_sub_params clobbered Z and rejected exactly group 3,
    # so v21 S=01 hid an empty subpage.
    _mstate = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    assert run.u32(_mstate + host.GROUP_CNT_OFF + 3 * 4) == 5
    for _i, _order in enumerate((100, 200, 300, 350, 400)):
        _d = (_mstate + host.GROUP_DESC_OFF
              + 3 * host.GROUP_STRIDE + _i * 32)
        assert struct.unpack(
            "<HH", run.uc.mem_read(_d + 4, 4)) == (_order, 0x302)
    _publish = int(MANIFEST["input_host"]["publish"], 16)
    LIVE = 0xC1F90DF8
    SRC = STACK + 0x5000
    PSTACK = STACK + 0x5100
    PARR = STACK + 0x5200
    ROOT = STACK + 0x5300

    def report(words, root_word=0x00010002, phase=4,
               stack=True):
        run.uc.mem_write(SRC, struct.pack("<12I", *words))
        run.uc.mem_write(LIVE, b"\xee" * 48)
        run.uc.mem_write(0xC1815A74 + 0x10,
                         struct.pack("<I", 2))
        run.uc.mem_write(ROOT, struct.pack("<I", root_word))
        run.uc.mem_write(PARR, struct.pack("<I", ROOT))
        run.uc.mem_write(PSTACK + 8,
                         struct.pack("<II", 1, PARR))
        run.uc.mem_write(0xC181F930, struct.pack(
            "<I", PSTACK if stack else 0))
        run.uc.mem_write(0xC183DF3C, bytes([phase]))
        run.call(_publish, (SRC,))
        return struct.unpack("<12I", run.uc.mem_read(LIVE, 48))

    def W(w0=0, w1=0, w2=0):
        w = [0] * 12
        w[0], w[1], w[2] = w0, w1, w2
        return w

    out = report(W(w2=0x10))             # menu: JOY remaps
    assert out[0] == 0x10 and out[2] == 0, out[:3]
    # arm PIXEL state directly (arm logic is pixel-test
    # covered; here only arbitration): ctx from slot 1,
    # enabled +0xc = 1
    _pctx = run.u32(0xCC42FE10)
    assert _pctx
    # PIXEL registered but disabled: publish restores full
    out = report(W(w0=0xC0000000), stack=False)
    assert out[0] == 0xC0000000, out[:3]
    out = report(W(w0=0), stack=False)      # release edge
    run.uc.mem_write(_pctx + 0xC, struct.pack("<I", 1))
    # shooting ctx (cleared stack): full eaten, half kept;
    # JOY cannot reintroduce eaten bits
    out = report(W(w0=0xC0000000, w2=0x10), stack=False)
    assert out[0] == 0x80000000 and out[2] == 0x10, out[:3]
    assert run.u32(_pctx + 0x15C) == 1      # full_owned
    assert run.u32(_pctx + 0x158) == 123456  # press_ms stamp
    out = report(W(w0=0), stack=False)      # release edge
    # menu ctx full press not eaten: restored before JOY,
    # JOY remap still applies, gate miss counted
    _miss0 = run.u32(_pctx + 0x204)
    out = report(W(w0=0xC0000000, w2=0x10))
    assert out[0] == 0xC0000010 and out[2] == 0, out[:3]
    assert run.u32(_pctx + 0x204) == _miss0 + 1
    # v17 shutter-event eat through real firmware wrapper:
    # hook literal -> shutter_wrap; disabled/menu publish
    # stock cb, armed+shooting down/up publish nothing
    assert bytes(run.uc.mem_read(0x10205BF8, 10)) == \
        bytes.fromhex("dff806f0") + b"\x00\xbf" * 3
    _wrap = run.u32(0x10205BF8 + 10) & ~1
    assert _wrap == int(MANIFEST["input_host"]
                        ["shutter_wrap"], 16)
    def shutter(state):
        n0 = len([e for e in run.events
                  if e[0] == "shutter_publish"])
        run.call(_wrap, (state,))
        return [e for e in run.events
                if e[0] == "shutter_publish"][n0:]
    # PIXEL still enabled + owned from above, menu ctx
    # gate-miss 2nd press: v18 safety net eats down/up
    # (report already counted miss+cancel; no stock frame)
    assert shutter(1) == []
    assert shutter(0) == []
    out = report(W(w0=0), stack=False)      # release edge
    out = report(W(w0=0xC0000000), stack=False)
    assert out[0] == 0x80000000, out[:3]    # report eaten
    assert shutter(1) == []                 # down eaten
    assert run.u32(_pctx + 0x1A4) & 8       # shutter_eaten
    out = report(W(w0=0), stack=False)      # release edge
    assert shutter(0) == []                 # up eaten
    assert run.u32(_pctx + 0x1A4) & 8 == 0
    # v18 pair/event wrappers through real firmware hooks:
    # armed+shooting full pair/event eaten, other pair/event
    # stock replay, up eaten only while bit3 set
    _pair_full = STACK + 0x6000
    _pair_other = STACK + 0x6010
    run.uc.mem_write(_pair_full, struct.pack("<II", 0x200, 1))
    run.uc.mem_write(_pair_other, struct.pack("<II", 0x100, 1))
    def _evts(name):
        return [e for e in run.events if e[0] == name]
    def pair(addr, pairptr):
        n0 = len(_evts("pair_stock"))
        ret = run.call(addr, (pairptr,))
        return ret, _evts("pair_stock")[n0:]
    def event(ev, payload):
        n0 = len(_evts("event_stock"))
        ret = run.call(0x100629C2, (ev, payload))
        return ret, _evts("event_stock")[n0:]
    out = report(W(w0=0xC0000000), stack=False)  # press held
    assert pair(0x10062022, _pair_full) == (1, [])  # eaten
    assert pair(0x10062022, _pair_other) == \
        (0, [("pair_stock", 0x10062026, _pair_other)])
    _idbuf = STACK + 0x6020
    run.uc.mem_write(_idbuf, struct.pack("<I", 0x200))
    assert event(0x17, _idbuf)[1] == []             # eaten
    run.uc.mem_write(_idbuf, struct.pack("<I", 0x100))
    assert event(0x17, _idbuf)[1] == \
        [("event_stock", 0x17, _idbuf)]             # other id
    assert event(0x16, _idbuf)[1] == \
        [("event_stock", 0x16, _idbuf)]             # half stock
    out = report(W(w0=0), stack=False)
    assert pair(0x1006206E, _pair_full) == (0, [])  # up eaten
    assert event(0x19, 0)[1] == \
        [("event_stock", 0x19, 0)]                  # bit3 clear
    assert pair(0x1006206E, _pair_other) == \
        (0, [("pair_stock", 0x10061768, _pair_other)])
    run.uc.mem_write(_pair_other + 4, struct.pack("<I", 0))
    assert pair(0x1006206E, _pair_other) == \
        (0, [("pair_stock", 0x10062076, _pair_other)])
    run.uc.mem_write(_pctx + 0xC, struct.pack("<I", 0))
    # disabled: full pair/event stock replay
    assert pair(0x10062022, _pair_full) == \
        (0, [("pair_stock", 0x10062026, _pair_full)])
    run.uc.mem_write(_idbuf, struct.pack("<I", 0x200))
    assert event(0x17, _idbuf)[1] == \
        [("event_stock", 0x17, _idbuf)]
    assert shutter(1) == [("shutter_publish", 0x1020484F,
                           1, 4)]           # disabled stock
    assert shutter(0) == [("shutter_publish", 0x1020484F,
                           0, 4)]
    # v19 capture gate through real firmware hook: armed
    # foreign request refused 30 (no stock resume, capgate
    # counted), own_capture passes with args preserved,
    # disabled+unowned stock
    def capreq():
        n0 = len(_evts("cap_stock"))
        ret = run.call(0x101EEDB4, (0x11111111, 0x22222223))
        return ret, _evts("cap_stock")[n0:]
    run.uc.mem_write(_pctx + 0xC, struct.pack("<I", 1))
    run.uc.mem_write(_pctx + 0x214, struct.pack("<I", 0))
    _cg0 = run.u32(_pctx + 0x210)
    assert capreq() == (30, [])
    assert run.u32(_pctx + 0x210) == _cg0 + 1
    run.uc.mem_write(_pctx + 0x214, struct.pack("<I", 1))
    assert capreq() == (0, [("cap_stock", 0x11111111,
                             0x22222223)])
    assert run.u32(_pctx + 0x210) == _cg0 + 1
    run.uc.mem_write(_pctx + 0x214, struct.pack("<I", 0))
    run.uc.mem_write(_pctx + 0xC, struct.pack("<I", 0))
    run.uc.mem_write(_pctx + 0x15C, struct.pack("<I", 0))
    assert capreq() == (0, [("cap_stock", 0x11111111,
                             0x22222223)])
    assert run.u32(_pctx + 0x210) == _cg0 + 1
    # v45 PIXEL calibration submenu through the REAL host:
    # subpage cal row opens the choice page (184B table,
    # mask=9 labels, title, highlight configured 4), left
    # returns unchanged, reopen + confirm the 32 row arms
    # 33 frames with the setting at 4, the host flips back
    # to the subpage (set_fn r4/r6 contract), and the first
    # 25 ms timer cb posts the stock menu exit + rearms.
    _v1 = bytearray(112)
    _v1[:4] = b"Z6PC"; _v1[4] = 1; _v1[5] = 1
    _v1[8:16] = bytes((0, 0, 28, 0, 28, 26, 0, 26))
    _v1[110:112] = _crc16(_v1[:110]).to_bytes(2, "big")
    _dat = bytearray(_v1) + bytearray(72)
    _dat[112:116] = b"Z6P2"; _dat[116] = 8
    _dat[118:182] = bytes([0, 0] + [28, 29] * 31)
    _dat[182:184] = _crc16(_dat[112:182]).to_bytes(2, "big")
    _cfg = b"Z6PX" + bytes([0, 8])
    _cfg += _crc16(_cfg).to_bytes(2, "big")
    run, _ = check("pixel-calmenu",
                   {"PIXEL.PATCH": (PIXEL, A),
                    "PIXELCAL.DAT": (bytes(_dat), A),
                    "PIXEL.CFG": (_cfg, A)},
                   [["PIXEL.PATCH", "S=01"], HOST1])
    state = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    sub_obj = state + host.SUB_OBJ_OFF
    run.uc.mem_write(0xC1F9AC44, b"\0")          # focus = items
    assert run.call(run.row_handler(0)) == 0
    cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10))
    assert run.call(cb0 & ~1, (sub_obj,)) == 1
    assert run.u32(state + 24) == 1 and run.own_rows()[0] == 5
    assert [run.last_slot(x) for x in host.LABEL_SLOTS[:5]] == \
        ["开关", "像素拍摄张数", "延迟时间", "拍摄间隔", "标定"]
    # dispatcher fixture (native slot, zero table = no press
    # since boot; signature is the real EG word)
    run.uc.mem_map(0xC2376000, 0x1000)
    run.uc.mem_write(0xC2376D34, struct.pack("<I", 0x1005F757))
    run.uc.mem_write(0xC2376CC0, b"\0" * 16)
    assert run.u32(0x1005F756) == 0x41F0E92D

    def _row_events(idx):
        _r, meta = run.own_rows()
        ev = run.u32(run.u32(meta + 0x10) + idx * 4)
        return [struct.unpack_from(
            "<4I", run.uc.mem_read(ev, 256), 16 * i)
            for i in range(16)]
    assert run.call(run.row_handler(4)) == 0      # 标定 row
    assert run.u32(state + 24) == 2 and run.own_rows()[0] == 4
    assert run.last_slot(298) == "标定"
    assert [run.last_slot(x) for x in host.LABEL_SLOTS[:4]] == \
        ["4 张 已标定", "8 张 未标定", "16 张 未标定",
         "32 张 已标定"]
    assert struct.unpack(
        "<H", run.uc.mem_read(sub_obj + 0x16, 2))[0] == 0
    backs = [e for e in _row_events(0)
             if e[0] in (0x23A, 0x255, 0x2B0)]
    assert run.call(backs[0][1] & ~1) == 0        # left: no change
    assert run.u32(state + 24) == 1 and run.own_rows()[0] == 5
    assert run.call(cb0 & ~1, (sub_obj,)) == 1
    assert run.files["PIXEL.CFG"][0] == _cfg
    assert run.call(run.row_handler(4)) == 0
    assert run.u32(state + 24) == 2
    assert run.call(run.row_handler(3)) == 0      # confirm 32
    # host flipped back to the subpage after the arm
    assert run.u32(state + 24) == 1 and run.own_rows()[0] == 5
    _pctx = run.u32(0xCC42FE10)
    assert run.u32(_pctx + 0x2E0) == 33           # 32 + closing
    assert run.u32(_pctx + 0x238) == 0            # setting still 4
    assert run.u32(_pctx + 0xEDC) == 3
    assert run.u32(_pctx + 0x320) == 1 and run.u32(_pctx + 0x324) == 1
    assert run.u32(_pctx + 0x1FC) == 1            # exit pending
    # v48: no card log (cal identity is +0x320/+0x324
    # above); PIXEL.LOG must not exist at all
    assert "PIXEL.LOG" not in run.files
    _timers = [e for e in run.events if e[0] == "timer_start"]
    assert _timers[-1][1:3] == (0x16, 25), _timers
    run.call(_timers[-1][3] & ~1)                 # first timer cb
    _exits = [e for e in run.events if e[0] == "menu_exit"]
    assert [e[1] for e in _exits] == [0x102752E0, 0x10402598], _exits
    assert _exits[1][2:] == (0xC182ECC4, 0x10001), _exits
    assert run.u32(_pctx + 0x1FC) == 0
    assert "PIXEL.LOG" not in run.files
    assert len([e for e in run.events
                if e[0] == "timer_start"]) == len(_timers) + 1
    # register API direct: bad desc, then finalize zero rows
    run = Run({})
    assert run.call(host.MENU_REGISTER, (0,)) == host.ERR_BAD_DESC
    desc = STACK + 0x4000
    run.uc.mem_write(desc, struct.pack(
        "<IHHIIIIII", 16 | (1 << 16), 1, 0, desc + 64, 0, 0, 0, 0, 0))
    assert run.call(host.MENU_REGISTER, (desc,)) == host.ERR_BAD_DESC
    assert run.call(host.MENU_FINALIZE) == 0
    assert all(run.u32(m.OWN_PAGE_OBJ + 4 * i) == 0 for i in range(11))
    print("MULTI UNICORN PASS: 8th tab + host 0/1/2/5/6/10 rows, "
          "order, summary retired, JOY gate/remap/persist, "
          "isolation, old MENU/WL S=12, old resident S=05, ERR_FULL, "
          "stop-finalize, B-cave S=13, truncation, register API, "
          "DCIM ignored, PIXEL+JOY masked-publish + shutter/pair/event eat + capgate, "
          "subpage view switch, PIXEL cal submenu flip+timer exit, HUD publish-only + commit dispatch/traverse menu-hide/expiry")


if __name__ == "__main__":
    main()
