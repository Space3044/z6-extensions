#!/usr/bin/env python3
"""Unicorn test of the slow-shutter tier host (DSID descriptor).

Design: loader-research/rewrite-20261214/slow-tier-host-design.md
+ static DSID 0x204 descriptor deps/source patch (2026-12-14).

Runs REAL code from loader-eg.bin: host API stubs
(set_enabled/get_enabled/current_tier/getter; build_list is
firmware-internal), capability-enum ext-filter wrapper, boundary/
multistep guards, apex nominal hooks, display index/range
wrappers, handler/PTP/preset/EXIF wrappers -- and, preferred
over a Python matcher model, the STOCK index-sync 0x1012ec70,
matcher 0x1012d464, relative step 0x1012a06e, shutter step fn
0x1012a68c and the DSID 0x204 cap rebuild loop segment
0x10150922..0x101509b2 with our hooks in the image.  Mocked EG
services: DSID get/batch, capability query, step gate,
GetInfoData, timer (stock slot semantics), toplcd refresh,
preset send, EXIF tail, memset.

Cap semantics under test (real descriptor/object-cache model):
descriptor 0x114d3510 {0x204,0,deps,source,compute,cap}
statically patched to cave tables: source {119, entries}
ext {-240..-144,class2} + stock 109 pairs, deps {47} =
stock 46 + 0x136f (WL mechanism; 119 main table in D cave).  The
DSID object caches the source header at boot ([obj+0xc]),
so runtime descriptor writes never change the enum -- only
the static EG patch does.  The stock loop filters pairs
(class == filter or class == 2) into a 109-word enum.  New
wrapper filters the ext source pairs when switch off / no
module / ctx (skip via stock increment, enum == stock
filtered word-for-word), passes them when on (ext + stock,
count <=65), passes other DSIDs' pairs (identity gate).
Red对照: 5e9 wrapper on the stock source skips stock
-120..-88 (count 50 from -80, dial max 10"); previous
insert wrapper (4d4457bf) on the new source leaks ext
into the switch-off enum (no filter); previous EG
descriptor stock
(valid-value/preset/sequencer clamp -120, 60" tier
exposed 30s on camera).

Clean release: slow diagnostic writers are removed --
DSID write-trace funnel hooks are stock, the exp-event
fragment is a bare stub to sound_exp_event, and cap /
getter / handler / apex / preset / clamp / batch record
no counters or snapshots.  Functional assertions are
unchanged; former diag storage (menu-block tail
8136..9440, stable-alias spare words) is asserted zero
as a negative check where the old tests read counters.

DSID model: batch writes validated against the capability
enum (a Tv not in the enum is REJECTED and recorded).  The
harness enum_query is the matcher union (all stock Tv, plus
ext when on) so dial stepping tests cover 1/6-stop stock
steps; exact per-filter enum content is proven at loop level
in test_cap_stock_loop, not by this model.

Proves logic in simulation only; dial feel, sequencer
acceptance and real exposure duration are camera-only.
"""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import diag_layout  # noqa: E402
import input_host  # noqa: E402
import hud_host
import menu_host
import slow_dial_host
import slow_tier_host  # noqa: E402
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB  # noqa: E402

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE,
                     UC_HOOK_MEM_WRITE)
from unicorn.arm_const import (UC_ARM_REG_APSR, UC_ARM_REG_CPSR,
                               UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
EG = (BUILD / "loader-eg.bin").read_bytes()
MANIFEST = json.loads((BUILD / "loader-manifest.json").read_text())
SLOW = MANIFEST["slow_shutter"]
SECS = SLOW["secs"]
TV24 = SLOW["tv24"]
BUILD_LIST = slow_tier_host.BUILD_LIST  # firmware-internal stub
SET_EN = int(SLOW["set_enabled"], 16)
GET_EN = int(SLOW["get_enabled"], 16)
CURRENT_TIER = int(SLOW["current_tier"], 16)
GETTER = int(SLOW["getter"], 16)
EXT_TAB = int(SLOW["ext_tab"], 16)
SRC_ENTRIES = int(SLOW["cap_descriptor"]["src_entries"], 16)
SRC_HDR = int(SLOW["cap_descriptor"]["src_hdr"], 16)
DEPS_LIST = int(SLOW["cap_descriptor"]["deps_list"], 16)
DEPS_HDR = int(SLOW["cap_descriptor"]["deps_hdr"], 16)
APEX_US_HOOK = int(SLOW["apex_us_hook"], 16)
APEX_NS_HOOK = int(SLOW["apex_ns_hook"], 16)
APEX_RAT_HOOK = int(SLOW["apex_rat_hook"], 16)
CAP_CODE = slow_tier_host.CAP_BASE
DESC_SRC_PTR = slow_tier_host.DESC_SRC_PTR
DESC_DEPS_PTR = slow_tier_host.DESC_DEPS_PTR
_KS = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
CAP_CHUNK = slow_tier_host.assemble_cap(_KS)
BOUNDARY = int(SLOW["boundary"], 16)
MULTISTEP = int(SLOW["multistep"], 16)
DISP_TABLE = int(SLOW["display_table"], 16)
# A-cave entry stubs are 4B b.w each in slow_tier_host order;
# display wrappers likewise after the 77-item table + strings.
HANDLER_GUARD = BUILD_LIST + 28
PTP_GUARD = BUILD_LIST + 32
PRESET_WRAP = BUILD_LIST + 36
EXIF_EXP = BUILD_LIST + 40
EXIF_SRAT = BUILD_LIST + 44
DISP_WRAP = DISP_TABLE + 0x170
DISP_IDX_R5, DISP_IDX_R0, DISP_IDX_R4 = (DISP_WRAP, DISP_WRAP + 4,
                                        DISP_WRAP + 8)
DISP_RANGE = [DISP_WRAP + 12, DISP_WRAP + 16, DISP_WRAP + 20,
              DISP_WRAP + 24]

# stock EG addresses (design §2)
EG_BASE = 0x10020000
GETTER_SITE = 0x10090102
STEP_FN = 0x1012A68C
SYNC_FN = 0x1012EC70
GATE_FN = 0x101308C2
DSID_BATCH = 0x1015BEB6
DSID_GET = 0x1015BEBE
CAP_QUERY = 0x1015BEDA
GETINFO = 0x10164BFA
MEMSET = 0x10170F2C
PRESET_SEND = 0x101E364C
EXIF_TAIL = 0x10287EAA
TIMER_START = 0x10408ED8
TOPLCD_REFRESH = 0x10D3124C
EVENT_SET = 0x103D427E          # toplcd flush wakeup (mask 4)
TOP_STATE_OFF = 0x1080          # toplcd state in menu block
TOP_STATE_MAGIC = 0x5A36544C    # 'Z6TL'
TEMPLATE = 0x11EAB6F4            # stock 112-item dial list template
STOCK_LIST = 0xC1816920          # stock runtime dial list (RAM)
INDEX_PHOTO = 0xC1815D9C         # sync/step current index, photo
INDEX_VIDEO = 0xC1815DA0
OWN_PAGE = 0xC18335A4
OWN_META_OFF = 0x9C0
HOST_MAGIC = 0x5A364853
ST_ENABLED, ST_BUILT, ST_REGISTERED, ST_OFF_PHASE, ST_LIST = (
    6164, 6168, 6172, 6176, 6184)
INF = 0x7FFFFFFF
STOCK_TV = list(range(-120, 313, 4))       # 109 items, -120..312
EXT_ASC = sorted(TV24)                     # -240..-144
# 5e9 cap wrapper bytes (166B at CAP_BASE in EG 5e9cc780),
# embedded for the red对照 loop test: skip-first-10 on reject.
OLD_5E9_CAP = bytes.fromhex(
    "0a2e2bd20fb50f46002b1bd12b9b93f8a450002d16d1d3f8b850032d12d1"
    "fcf64fd6002810d0fd6808ebc6031b6844f825300135fd600098294601220"
    "02300f011f807e0012300e002230098f968002200f008f8bde80f401ef48"
    "19a08ebc6051ef44b9a70b504460d4616469c46fcf63bd6b8b141f6c8710"
    "8440168013101604168314441608560c460bcf1010f03d10169013101610"
    "5e0bcf1020f02d141690131416170bd")

# Previous insert wrapper bytes (170B at CAP_BASE in EG
# 4d4457bf): inserts ext Tv at loop head when on.  On the
# new ext-first source it never filters (red对照: ext
# leaks into the switch-off enum).
OLD_INSERT_CAP = bytes.fromhex(
    "76bb0fb50f46002b20d14ef62875c1f24c15a8451ad1fd68c5b9fcf651d6"
    "b8b14ff2b845c1f202050a230022b5f9000044f822000132083d013bf7d1"
    "fa60009811460a22002300f00ff807e0012300e002230098f968002200f0"
    "06f8bde80f4008ebc6051ef4499a70b504460d4616469c46fcf639d6b8b1"
    "41f6c87108440168013101604168314441608560c460bcf1010f03d10169"
    "0131016105e0bcf1020f02d141690131416170bd")

# dec9018d cap wrapper (172B): gates on get_enabled()
# menu-block derivation, replays stock truncation, no ctx
# +0xa4/+0xb8 checks (red对照 for ctx wrapper).
OLD_DEC_CAP = bytes.fromhex(
    "0a2e2ed20fb50f464ff68005c1f20205a8450dd1002b0fd1fcf652d670b1"
    "002e1dd10098f9680a22002300f01ef816e0002e14d101230de0012300e0"
    "0223002e04d10098f968002200f00ff8bde80f401ef4859a0098f9680022"
    "00f006f8bde80f4008ebc6051ef4489a70b504460d4616469c46fcf638d6"
    "b8b141f6c87108440168013101604168314441608560c460bcf1010f03d1"
    "01690131016105e0bcf1020f02d141690131416170bd")

# 12b745ab cap wrapper (182B): reads saved ctx at
# [sp,#0xac], checks ctx+0xa4/+0xb8 (WL-identical slot),
# but keeps the r8 identity gate and menu-block-era diag.
# Baseline for builder2; red contrast only via identity
# mismatch / diag blindness, not the ctx slot.
OLD_PREV_CAP = bytes.fromhex(
    "0a2e32d20fb50f464ff68005c1f20205a84524d1002b2cd12b9d95f8a450"
    "45bb2b9dd5f8b850032d23d14ff2c045ccf642452d6840f20100c5f63620"
    "85421ad10a22002300f01ff8fd6858f8360044f825000135fd60bde80f40"
    "1ef4809a0022012300f010f8bde80f4008ebc6051ef4449a012300e00223"
    "002200f004f8bde80f401ef46c9a002e14d10cb517f065f9bde80c4070b1"
    "41f6c87108440099c160f9688160016801310160416811444160fff797be"
    "7047")

# 973dc6c2 cap wrapper (184B): checks sub-struct fields
# ([sp,#0x94] = loop_sp+0x80) plus an r8 identity gate.
# WRONG slot (WL reads saved ctx [loop_sp+0x98]) and
# ours-only identity gate; red contrast: ctx fields
# correct + sub decoy opposite -> ext filtered; identity
# mismatch -> pairs pass to stock body (truncation not
# bypassed).  New wrapper: ctx gates, no identity gate.
OLD_973_CAP = bytes.fromhex(
    "0a2e33d20fb50f464ff68005c1f20205a84525d1002b2dd1259d5db395f8"
    "a45045bb259dd5f8b850032d23d14ff2c045ccf642452d6840f20100c5f6"
    "362085421ad10a22002300f01ff8fd6858f8360044f825000135fd60bde8"
    "0f401ef47f9a0022012300f010f8bde80f4008ebc6051ef4439a012300e0"
    "0223002200f004f8bde80f401ef46b9a002e14d14ff2c045ccf64245a869"
    "0130a861e8691044e8612b620098e862259828b190f8a4106962d0f8b810"
    "a9627047")

STACK = 0x50000000
SCRATCH = 0x50008000
SENTINEL = 0x70000000
HOST_BLOCK = 0xC4000000

CHECKS = 0


def eq(got, want, what):
    global CHECKS
    CHECKS += 1
    assert got == want, f"{what}: got {got!r} want {want!r}"


def notify_count(calls):
    """Shoulder notify wakeups in a step's calls slice; each
    must follow the DSID batch write (notify-before-write
    would rebuild the stale tier)."""
    names = [c[1] for c in calls]
    n = names.count("toplcd_notify")
    if n:
        assert "dsid_batch" in names, "notify without batch"
        assert names.index("dsid_batch") < \
            names.index("toplcd_notify"), "notify before write"
        for c in calls:
            if c[1] == "toplcd_notify":
                assert c[3] == 4, f"notify mask {c[3]} != 4"
    return n


def ok(cond, what):
    global CHECKS
    CHECKS += 1
    assert cond, what


def eg_bytes(addr, n):
    return EG[addr - EG_BASE:addr - EG_BASE + n]


STOCK_PAIRS = [struct.unpack_from(
    "<ii", eg_bytes(slow_tier_host.STOCK_SRC_ENTRIES, 109 * 8),
    i * 8) for i in range(109)]


def stock_filtered(type_filter=0):
    """Stock loop filter: append iff class == filter or == 2."""
    return [v for v, t in STOCK_PAIRS
            if t == type_filter or t == 2]


class DsidModel:
    """DSID store + capability-enum validation + subscribers.

    enum_query feeds the stock matcher (capability query mock);
    enum_valid validates batch writes.  They are the same list in
    every normal case; the red-on-old control splits them to model
    a stale validation cache.  reject_mode is fixed 'reject'
    (strictest assumption, design §9.1); fail_batch forces every
    batch write to be rejected (OFF-reset failure case).
    """

    def __init__(self):
        self.values = {0x204: -120, 0x20D: 0, 0x20B: -120,
                       0x138D: 0}
        self.enum_query = list(STOCK_TV)
        self.enum_valid = list(STOCK_TV)
        self.enum_dirty = True       # switch state != enum content
        self.pending = {}            # subscriber pending, deduped
        self.shadow = dict(self.values)
        self.rejected = []           # (t_ms, dsid, val, reason)
        self.fail_batch = False

    def rebuild(self, enum_words):
        """enum_words: rebuilt capability enum values."""
        self.enum_query = list(enum_words)
        self.enum_valid = list(self.enum_query)
        self.enum_dirty = False
        return self.enum_query

    def batch_write(self, pairs, t_ms):
        for dsid, val in pairs:
            reason = None
            if self.fail_batch:
                reason = "forced-fail"
            elif dsid == 0x204 and val not in self.enum_valid:
                reason = "tv-not-in-enum"
            elif dsid == 0x20B and val not in STOCK_TV:
                reason = "video-tv-not-in-enum"
            elif dsid == 0x20D and val not in (0, 1, 2, 3):
                reason = "state-not-in-enum"
            if reason:
                self.rejected.append((t_ms, dsid, val, reason))
                continue
            self.values[dsid] = val
            self.pending[dsid] = val   # dedup: last write wins

    def dispatch(self, apex_us):
        """One subscriber dispatch round.

        Returns (preset_tv, cmd9_us) if the Tv actually changed
        vs the shadow, else None (preset callback does not run).
        apex_us(tv) must run the real guest apex hook.
        """
        changed = {k: v for k, v in self.pending.items()
                   if self.shadow.get(k) != v}
        self.pending.clear()
        self.shadow.update(changed)
        if 0x204 in changed:
            tv = changed[0x204]
            return tv, apex_us(tv)
        return None


class Harness:
    def __init__(self, host_block=True):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc = self.uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(EG_BASE, EG)
        uc.mem_map(0x0, 0x10000)
        uc.mem_map(0xC1800000, 0x200000)   # page0, index, stock list
        uc.mem_map(0xC2400000, 0x100000)   # RAM Tv 0xc24cd9c0
        uc.mem_map(HOST_BLOCK, 0x10000)    # menu host block (heap)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)
        uc.mem_map(0xCC42F000, 0x1000)  # stable-word alias RAM
        # SAME physical bytes as EG 0x1002f000.. (shadow-RAM
        # identity alias), not separate RAM: seed from the
        # image and mirror guest writes both ways.  Mapping
        # it separately is why the v18 event wrapper sitting
        # on the stable window (2026-12-16..19 camera freeze
        # on switch-on) passed every test.  Host mem_write
        # bypasses the hook, so tests that poke the alias
        # directly still see alias-side values only.
        uc.mem_write(0xCC42F000, eg_bytes(0x1002F000, 0x1000))
        self._alias_mirror = False

        def _mirror(uc, _access, addr, size, value, _user):
            if self._alias_mirror:
                return
            if 0xCC42F000 <= addr < 0xCC430000:
                other = addr - 0xCC400000 + 0x10000000
            elif 0x1002F000 <= addr < 0x10030000:
                other = addr - 0x10000000 + 0xCC400000
            else:
                return
            self._alias_mirror = True
            try:
                uc.mem_write(other,
                             value.to_bytes(size, "little"))
            finally:
                self._alias_mirror = False
        uc.hook_add(UC_HOOK_MEM_WRITE, _mirror)
        # stock runtime list = template copy, as after boot init
        uc.mem_write(STOCK_LIST, eg_bytes(TEMPLATE, 112 * 16))
        if host_block:
            self.publish_block()
        self.model = DsidModel()
        self.calls = []              # (t_ms, name, args...)
        self.now_ms = 0
        self.gate = 1
        self.enabled = False         # model mirror of the switch
        self.bypass = True           # cap cache-bypass knob
        self.timers = {}             # id -> (deadline_ms, cb)
        self.boundary_stop = False   # intercept boundary resume
        self.cap_intercept = True    # stop at cap landings
        self.clamp_intercept = True  # stop at clamp resumes
        self.landing = None          # last intercepted resume addr
        uc.hook_add(UC_HOOK_CODE, self.hook)

    # -- setup helpers ------------------------------------------------
    def publish_block(self, magic=HOST_MAGIC):
        self.uc.mem_write(HOST_BLOCK, struct.pack("<I", magic))
        # toplcd state ensured (as set_enabled's refresh does on
        # camera) so the dial-step notify flush runs for real
        self.uc.mem_write(HOST_BLOCK + TOP_STATE_OFF, bytes(64))
        self.uc.mem_write(HOST_BLOCK + TOP_STATE_OFF,
                          struct.pack("<I", TOP_STATE_MAGIC))
        self.uc.mem_write(HOST_BLOCK + TOP_STATE_OFF + 60,
                          struct.pack("<I", TOP_STATE_MAGIC))
        self.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", 0))
        self.uc.mem_write(OWN_PAGE + 0x28,
                          struct.pack("<I", HOST_BLOCK + OWN_META_OFF))

    def unpublish_block(self):
        self.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", 0))
        self.uc.mem_write(OWN_PAGE + 0x28, struct.pack("<I", 0))

    def u32(self, addr):
        return struct.unpack("<I", self.uc.mem_read(addr, 4))[0]

    def i32(self, addr):
        return struct.unpack("<i", self.uc.mem_read(addr, 4))[0]

    def state_u32(self, off):
        return self.u32(HOST_BLOCK + off)

    def list_items(self, base, count):
        raw = self.uc.mem_read(base, count * 16)
        return [struct.unpack_from("<iiii", raw, i * 16)
                for i in range(count)]

    # -- mocks ---------------------------------------------------------
    INTERCEPT = frozenset((
        MEMSET, DSID_GET, GETINFO, CAP_QUERY, GATE_FN, DSID_BATCH,
        TIMER_START, TOPLCD_REFRESH, PRESET_SEND, EXIF_TAIL,
        EVENT_SET,
        0x100398B0, 0x10039890,
        0x102AE2D0, 0x102AE300, 0x1042AB3E, 0x10331644, 0x10150942,
        0x101509A6,
        APEX_US_HOOK + 6, APEX_NS_HOOK + 6, 0x101C4794,
        0x1037A8C0, 0x1036A7D2, 0x1041E71E,
        0x102F9EB2, 0x102F9E98, 0x102F9ECC, 0x102F9EC0,
        0x1041E554, 0x1041E584, 0x1041E54A, 0x1041E766, 0x1041E734,
        0x1012A878, 0x1012A880, 0x1012A6D0,
        0x100DAD6A, 0x100DAD6C, 0x100DA7F4,
        slow_tier_host.SOUND_EXP_EVENT))

    def hook(self, uc, address, size, _):
        pc = address & ~1
        if pc not in self.INTERCEPT:
            return
        r = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        sp = uc.reg_read(UC_ARM_REG_SP)

        def ret(val=0):
            uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def stop(name, *args):
            self.calls.append((self.now_ms, name) + args)
            self.landing = pc
            uc.reg_write(UC_ARM_REG_PC, SENTINEL | 1)

        if pc in (0x100398B0, 0x10039890):
            ret(0)               # D-cache clean / I-invalidate
        elif pc == 0x100DA7F4:
            ret(0)               # derivation sub-check: not 1
        elif pc in (0x100DAD6A, 0x100DAD6C) \
                and self.clamp_intercept:
            regs = tuple(uc.reg_read(UC_ARM_REG_R0 + i)
                         for i in range(9))
            stop("clamp_resume", regs, sp,
                 uc.reg_read(UC_ARM_REG_LR))
        elif pc == slow_tier_host.SOUND_EXP_EVENT:
            stop("sound_exp_event", r[0])
        elif pc == MEMSET:
            uc.mem_write(r[0], bytes(r[1] & 0xFFFF))
            ret(0)
        elif pc in (DSID_GET, GETINFO):
            # sync reads state via DSID 0x1319 (mirrors 0x20d)
            dsid = 0x20D if r[0] == 0x1319 else r[0]
            self.calls.append((self.now_ms, "dsid_get", r[0]))
            ret(self.model.values.get(dsid, 0))
        elif pc == CAP_QUERY:
            self.cap_query(r[0], r[1], r[2])
            ret(0)
        elif pc == GATE_FN:
            self.calls.append((self.now_ms, "gate"))
            ret(self.gate)
        elif pc == DSID_BATCH:
            ids = struct.unpack("<%di" % r[2],
                                uc.mem_read(r[0], 4 * r[2]))
            vals = struct.unpack("<%di" % r[2],
                                 uc.mem_read(r[1], 4 * r[2]))
            pairs = tuple(zip(ids, vals))
            self.calls.append((self.now_ms, "dsid_batch", pairs))
            self.model.batch_write(pairs, self.now_ms)
            ret(0)
        elif pc == TIMER_START:
            # stock slot semantics: active slot -> 0, no overwrite
            if r[0] in self.timers:
                self.calls.append((self.now_ms, "timer_start_busy",
                                   r[0], r[1], r[2]))
                ret(0)
            else:
                self.timers[r[0]] = (self.now_ms + r[1], r[2] & ~1)
                self.calls.append((self.now_ms, "timer_start",
                                   r[0], r[1], r[2]))
                ret(1)
        elif pc == TOPLCD_REFRESH:
            self.calls.append((self.now_ms, "toplcd_refresh"))
            ret(0)
        elif pc == EVENT_SET:
            self.calls.append((self.now_ms, "toplcd_notify",
                               r[0], r[1]))
            ret(0)
        elif pc == PRESET_SEND:
            apex = struct.unpack("<ii", uc.mem_read(r[0], 8))
            self.calls.append((self.now_ms, "preset_send", apex))
            ret(0)
        elif pc == EXIF_TAIL:
            rat = struct.unpack("<ii", uc.mem_read(r[2], 8))
            self.calls.append((self.now_ms, "exif", r[0], r[1],
                               rat, r[3]))
            ret(0)
        elif pc in (0x102AE2D0, 0x102AE300):
            # stock EXIF tail after wrapper pass-through
            rat = struct.unpack("<ii", uc.mem_read(r[2], 8))
            stop("exif_stock", rat, r[3], r[0], r[1])
        elif pc == 0x1042AB3E:
            saved = struct.unpack("<IIII",
                                  uc.mem_read(sp + 0x1D8, 16))
            stop("handler_pass", sp, saved)
        elif pc == 0x10331644:
            saved = struct.unpack(
                "<IIIIIIIIII", uc.mem_read(sp, 40))
            stop("ptp_pass", r[0], sp, saved)
        elif pc == 0x10150942 and self.cap_intercept:
            stop("cap_replay", uc.reg_read(UC_ARM_REG_R0 + 5))
        elif pc == 0x101509A6 and self.cap_intercept:
            stop("cap_skip", uc.reg_read(UC_ARM_REG_R0 + 6),
                 uc.reg_read(UC_ARM_REG_R0 + 2))
        elif pc in (APEX_US_HOOK + 6, APEX_NS_HOOK + 6):
            # stock conversion body after replayed push+ldrd:
            # r0/r1 must hold the Apex pair, sp dropped by push.
            saved = struct.unpack("<IIII", uc.mem_read(sp, 16))
            self.calls.append((self.now_ms, "apex_stock", pc,
                               (r[0], r[1]), sp, saved))
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_R0 + 1, 0)
            uc.reg_write(UC_ARM_REG_SP, sp + 16)
            uc.reg_write(UC_ARM_REG_PC, saved[3])
        elif pc == 0x101C4794:  # stock rat body (aux pass)
            saved = struct.unpack("<IIII", uc.mem_read(sp, 16))
            self.calls.append((self.now_ms, "apex_rat_stock",
                               r[0], r[1], r[2], sp, saved))
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_SP, sp + 16)
            uc.reg_write(UC_ARM_REG_PC, saved[3])
        elif pc in (0x1037A8C0, 0x1036A7D2, 0x1041E71E):
            regs = tuple(uc.reg_read(UC_ARM_REG_R0 + i)
                         for i in range(9))
            stop("disp_resume", regs, sp,
                 uc.reg_read(UC_ARM_REG_APSR) & 0xF80F0000,
                 uc.reg_read(UC_ARM_REG_LR))
        elif pc in (0x102F9EB2, 0x102F9E98, 0x102F9ECC, 0x102F9EC0,
                    0x1041E554, 0x1041E584, 0x1041E54A, 0x1041E766,
                    0x1041E734):
            stop("range_landing", r[0])
        elif pc in (0x1012A878, 0x1012A880):
            stop("multistep_continue" if pc == 0x1012A878
                 else "multistep_break")
        elif pc == 0x1012A6D0 and self.boundary_stop:
            regs = tuple(uc.reg_read(UC_ARM_REG_R0 + i)
                         for i in range(10))
            stop("boundary_resume", regs,
                 uc.reg_read(UC_ARM_REG_APSR) & 0xF80F0000)

    def cap_query(self, dsid, buf, size):
        """Capability query mock: fill descriptor {+4 flag byte,
        +8 count, +0xc values ptr} the stock matcher reads.

        DSID 0x204 enum is rebuilt only when the cache bypass
        is on and the switch state changed since the last
        rebuild; otherwise the stale enum is served.  Content
        models the filter wrapper + matcher union: ext prefix
        when on, stock Tv always (exact per-filter content is
        proven in test_cap_stock_loop)."""
        if dsid == 0x204:
            if self.bypass and self.model.enum_dirty:
                words = (EXT_ASC + STOCK_TV if self.enabled
                         else list(STOCK_TV))
                self.model.rebuild(words)
                self.calls.append((self.now_ms, "enum_rebuild",
                                   len(self.model.enum_query)))
            enum = self.model.enum_query
        elif dsid == 0x20B:
            enum = STOCK_TV            # video: no ext values
        elif dsid == 0x20D:
            enum = [0, 1, 2, 3]
        else:
            enum = []
        self.calls.append((self.now_ms, "cap_query", dsid,
                           len(enum)))
        vptr = self.u32(buf + 0xC) or buf + 0x10
        self.uc.mem_write(buf + 4, bytes([0]))
        self.uc.mem_write(buf + 8, struct.pack("<I", len(enum)))
        self.uc.mem_write(buf + 0xC, struct.pack("<I", vptr))
        if enum:
            self.uc.mem_write(
                vptr, struct.pack("<%di" % len(enum), *enum))

    # -- guest execution ------------------------------------------------
    def run(self, addr, r0=0, r1=0, r2=0, r3=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        for i, v in enumerate((r0, r1, r2, r3)):
            uc.reg_write(UC_ARM_REG_R0 + i, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        self.landing = None
        uc.emu_start(addr | 1, SENTINEL, count=2000000)
        return uc.reg_read(UC_ARM_REG_R0)

    def run64(self, addr, r0=0, r1=0):
        self.run(addr, r0, r1)
        return (self.uc.reg_read(UC_ARM_REG_R0)
                | (self.uc.reg_read(UC_ARM_REG_R0 + 1) << 32))

    def names(self, since=0):
        return [c[1] for c in self.calls[since:]]

    # -- host API wrappers (track model mirror) --------------------------
    def build_list(self):
        """Firmware-internal build_list stub (not a package API)."""
        return self.run(BUILD_LIST)

    def set_enabled(self, on):
        ret = self.run(SET_EN, on)
        if bool(ret) != self.enabled:
            self.enabled = bool(ret)
            self.model.enum_dirty = True
        return ret

    def get_enabled(self):
        return self.run(GET_EN)

    def current_tier(self):
        return self.run(CURRENT_TIER)

    def getter(self, count_ptr=SCRATCH + 0x100):
        base = self.run(GETTER_SITE, count_ptr)
        count = self.u32(count_ptr) if count_ptr else None
        return base, count

    def setup_enabled(self):
        """SLOW INIT order: set_enabled(1) only (host lazily
        builds the 122 list, fail-closed)."""
        eq(self.set_enabled(1), 1, "set_enabled(1) at INIT")
        eq(self.getter(), (HOST_BLOCK + ST_LIST, 122),
           "getter 122 after INIT")
        return self

    def run_cap(self, idx, r3=0, count=0,
                entries=None, current=-120,
                ctx_a4=0, ctx_b8=3, ctx_null=False):
        """Run real cap filter wrapper for one loop-head entry.

        Stock frame layout: sub-struct ptr ([ctx+0xac]) at
        loop_sp+0x80, saved ctx at loop_sp+0x98.  The ctx
        fields carry the gate values; the sub-struct
        fields are decoy-opposite (a4=1, b8=0) so a
        wrapper reading the sub-struct slot (973dc6c2)
        rejects while the ctx wrapper passes.  Stops at the
        stock-body resume 0x10150942 (pass) or the stock
        loop increment 0x101509a6 (skip/append ext pair).
        Returns (kind, count, vals), kind = "pass"/"skip".
        """
        if entries is None:
            entries = slow_tier_host.SRC_ENTRIES
        desc, arr = SCRATCH + 0x500, SCRATCH + 0x600
        self.uc.mem_write(desc + 0xC, struct.pack("<I", count))
        self.uc.mem_write(arr, bytes(128))
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        for reg, val in ((0, current), (1, desc), (2, 0xBBBB0002),
                         (3, r3), (4, arr), (6, idx),
                         (8, entries)):
            uc.reg_write(UC_ARM_REG_R0 + reg, val & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        ctx = SCRATCH + 0x300
        sub = SCRATCH + 0x3C0  # past ctx (0xc0), no overlap
        uc.mem_write(ctx, bytes(0xC0))
        uc.mem_write(ctx + 0xA4, bytes([ctx_a4]))
        uc.mem_write(ctx + 0xB8, struct.pack("<I", ctx_b8))
        uc.mem_write(ctx + 0xAC, struct.pack("<I", sub))
        uc.mem_write(sub, bytes(0xC0))
        uc.mem_write(sub + 0xA4, bytes([1]))   # decoy
        uc.mem_write(sub + 0xB8, struct.pack("<I", 0))
        uc.mem_write(STACK + 0xF000 + 0x80,
                     struct.pack("<I", sub))
        uc.mem_write(STACK + 0xF000 + 0x98,
                     struct.pack("<I", 0 if ctx_null else ctx))
        before = len(self.calls)
        uc.emu_start(CAP_CODE | 1, SENTINEL, count=100000)
        cnt = self.u32(desc + 0xC)
        vals = struct.unpack("<16i", uc.mem_read(arr, 64))
        replay = [c for c in self.calls[before:]
                  if c[1] == "cap_replay"]
        skip = [c for c in self.calls[before:]
                if c[1] == "cap_skip"]
        eq(len(replay) + len(skip), 1,
           f"cap idx{idx} exactly one resume (pass or skip)")
        kind = "pass" if replay else "skip"
        if replay:
            eq(replay[0][2], entries + idx * 8,
               f"cap idx{idx} replay r5=r8+idx*8")
        else:
            eq(skip[0][2], idx,
               f"cap idx{idx} skip at stock increment, r6 kept")
        eq(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF,
           current & 0xFFFFFFFF, f"cap idx{idx} r0 preserved")
        eq(uc.reg_read(UC_ARM_REG_R0 + 1), desc,
           f"cap idx{idx} r1 preserved")
        eq(uc.reg_read(UC_ARM_REG_R0 + 2), 0xBBBB0002,
           f"cap idx{idx} r2 exit flag preserved")
        eq(uc.reg_read(UC_ARM_REG_R0 + 3), r3,
           f"cap idx{idx} r3 preserved")
        eq(uc.reg_read(UC_ARM_REG_R0 + 4), arr,
           f"cap idx{idx} r4 preserved")
        eq(uc.reg_read(UC_ARM_REG_R0 + 6), idx,
           f"cap idx{idx} r6 preserved")
        eq(uc.reg_read(UC_ARM_REG_R0 + 8), entries,
           f"cap idx{idx} r8 preserved")
        eq(uc.reg_read(UC_ARM_REG_SP), STACK + 0xF000,
           f"cap idx{idx} sp preserved")
        eq(uc.reg_read(UC_ARM_REG_LR), SENTINEL | 1,
           f"cap idx{idx} lr preserved")
        return kind, cnt, vals

    def stable(self):
        return struct.unpack(
            "<III", self.uc.mem_read(diag_layout.STABLE_ALIAS, 12))

    def diag_spare_zero(self, what):
        """Clean-release negative: former slow diag storage
        stays zero -- menu-block tail 8136..9440 (cap/exp/
        trace/getter/handler/apex/preset snapshots and
        counters; sound state/diag in between is likewise
        unwritten in this slow-only harness) and stable-
        alias spare words +8..+15 / +24..+63 (trace miss,
        sticky reject, cap/preset/clamp counters).  Alias
        +0/+4 (stable word/block ptr) and +16..+23 (EXIF
        pair buffer) are functional and excluded."""
        eq(bytes(self.uc.mem_read(HOST_BLOCK + 8136,
                                  diag_layout.TAIL_END - 8136)),
           bytes(diag_layout.TAIL_END - 8136),
           f"{what}: block diag tail zero")
        eq(bytes(self.uc.mem_read(diag_layout.STABLE_ALIAS + 8, 8)),
           bytes(8), f"{what}: alias spare +8 zero")
        eq(bytes(self.uc.mem_read(diag_layout.STABLE_ALIAS + 24, 40)),
           bytes(40), f"{what}: alias diag counters zero")

    # -- dial / timers / subscribers -------------------------------------
    def step(self, steps, first=1):
        before = len(self.calls)
        self.run(STEP_FN, steps, first)
        return self.calls[before:]

    def multistep_loop(self, direction, total, video=0):
        """Simulate the stock dispatcher loop around the real
        multistep guard: continue/break landings drive iteration."""
        done, first, outcomes = 0, 1, []
        while done < total:
            uc = self.uc
            uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
            for i, v in enumerate((direction, first, 0, 0, total,
                                   done, direction, video)):
                uc.reg_write(UC_ARM_REG_R0 + i, v & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
            self.landing = None
            uc.emu_start(MULTISTEP | 1, SENTINEL, count=2000000)
            outcomes.append(self.landing)
            if self.landing == 0x1012A880:
                break
            eq(self.landing, 0x1012A878, "multistep landing")
            done += 1
            first = 0
        return outcomes

    def advance(self, ms):
        """Advance sim clock, firing due timers (slot cleared
        before its callback, so the callback may re-arm)."""
        target = self.now_ms + ms
        while True:
            due = [(dl, tid) for tid, (dl, _cb)
                   in self.timers.items() if dl <= target]
            if not due:
                break
            dl, tid = min(due)
            self.now_ms = dl
            _dl, cb = self.timers.pop(tid)
            self.calls.append((self.now_ms, "timer_fire", tid))
            self.run(cb)
            # OFF sequence may have flipped the switch in cb
            guest = self.get_enabled()
            if bool(guest) != self.enabled:
                self.enabled = bool(guest)
                self.model.enum_dirty = True
        self.now_ms = target

    def apex_us(self, tv, den=24):
        addr = SCRATCH + 0x200
        self.uc.mem_write(addr, struct.pack("<ii", den, tv))
        return self.run64(APEX_US_HOOK, addr)

    def dispatch(self):
        return self.model.dispatch(self.apex_us)


def expected_list():
    items = [(3, INF, INF, 0), (2, INF, INF, 0), (1, INF, INF, 0)]
    items += [(0, tv, INF, 0) for tv in EXT_ASC]      # idx 3..12
    items += [(0, tv, INF, 0) for tv in STOCK_TV]     # idx 13..121
    return items


def test_static():
    eq(SECS, [60, 90, 120, 180, 240, 300, 480, 600, 720, 900],
       "manifest secs")
    eq(TV24, [-144, -156, -168, -180, -192, -200, -216, -224,
              -232, -240], "manifest grid Tv24")
    ok(MANIFEST["resident_id"] != 0, "resident id present")
    tab = [struct.unpack_from("<hH", eg_bytes(EXT_TAB, 40),
                              i * 4) for i in range(10)]
    eq(tab, [(TV24[i], SECS[i]) for i in range(10)],
       "EXT_TAB contents packed {tv,sec}")
    cap = CAP_CHUNK
    ok(len(cap) <= slow_tier_host.CAP_END - CAP_CODE,
       "cap chunk fits B-cave gap")
    eq(eg_bytes(CAP_CODE, len(cap)), cap,
       "built cap chunk matches slow_tier_host")
    # Descriptor statically patched to cave tables (WL
    # mechanism); compute/cap/dsid stock.  Source: ext
    # {-240..-144,class2} + stock 109 pairs verbatim.
    # Deps: stock 46 + 0x136f.  Main table stock.
    eq(struct.unpack("<6I", eg_bytes(
        slow_tier_host.DESC_204, 24)),
       (0x204, 0, DEPS_HDR, SRC_HDR, 0x101505C7,
        slow_tier_host.CAP_CALLBACK),
       "EG DSID 0x204 descriptor -> cave deps/source")
    eq(struct.unpack("<2I", eg_bytes(SRC_HDR, 8)),
       (119, SRC_ENTRIES), "cave source header {119, entries}")
    eq(struct.unpack("<2I", eg_bytes(DEPS_HDR, 8)),
       (47, DEPS_LIST), "cave deps header {47, list}")
    pairs = [struct.unpack_from("<ii", eg_bytes(SRC_ENTRIES, 952),
                                i * 8) for i in range(119)]
    eq(pairs[:10], [(tv, 2) for tv in EXT_ASC],
       "cave source ext pairs first, class 2")
    eq(pairs[10:], STOCK_PAIRS,
       "cave source stock pairs verbatim")
    stock_deps = list(struct.unpack(
        "<46I", eg_bytes(slow_tier_host.STOCK_DEPS_LIST, 184)))
    eq(list(struct.unpack("<47I", eg_bytes(DEPS_LIST, 188))),
       stock_deps + [0x136F], "cave deps = stock 46 + 0x136f")
    # Main table 119 in the D cave: stock 109 verbatim +
    # ext 10 appended; stock table itself unchanged;
    # H17 literals/consumers/counts WL-identical bytes.
    _stock = open(_zp.stock_eg(),
                  "rb").read()
    eq(eg_bytes(0x11552158, 109 * 12),
       _stock[0x11552158 - EG_BASE:
              0x11552158 - EG_BASE + 109 * 12],
       "stock main table byte-identical")
    _main = eg_bytes(slow_tier_host.MAIN_TAB, 119 * 12)
    eq(_main[:109 * 12],
       _stock[0x11552158 - EG_BASE:
              0x11552158 - EG_BASE + 109 * 12],
       "D-cave main table stock 109 verbatim")
    eq([struct.unpack_from("<III", _main, (109 + i) * 12)
        for i in range(10)],
       [(TV24[i] & 0xFFFF, SECS[i] * 10000,
         (SECS[i] << 16) | 1) for i in range(10)],
       "D-cave main table ext entries appended")
    for _lit in (0x10331BAC, 0x10331E74):
        eq(struct.unpack("<I", eg_bytes(_lit, 4))[0],
           slow_tier_host.MAIN_TAB,
           f"H17 main table literal {_lit:#x} -> D cave")
    for _a, _want in ((0x103314F2, "dff8b81600eb4000"),
                      (0x1033166A, "dff840858146aff30080"),
                      (0x10331E3A, "fff788fa0124")):
        eq(eg_bytes(_a, len(_want) // 2).hex(), _want,
           f"H17 main table consumer {_a:#x} WL bytes")
    for _a in (0x103316A6, 0x103316AA, 0x1033192E,
               0x10331CCA, 0x102FE7E6, 0x102FE7F8,
               0x1037B238):
        eq(eg_bytes(_a, 1), b"\x77",
           f"H17 main table count 119 at {_a:#x}")
    # D gap margins zero; preset frag in EG matches host
    eq(eg_bytes(slow_tier_host.D_CAVE_BASE,
                slow_tier_host.MAIN_TAB
                - slow_tier_host.D_CAVE_BASE),
       bytes(slow_tier_host.MAIN_TAB
             - slow_tier_host.D_CAVE_BASE),
       "D cave head margin zero")
    eq(eg_bytes(slow_tier_host.PRESET_FRAG,
                len(slow_tier_host.assemble_preset_frag(_KS))),
       slow_tier_host.assemble_preset_frag(_KS),
       "preset frag in EG")
    # Derivation clamp hook/stub/frag + pair table (H20/H21)
    _enc, _ = _KS.asm(
        f"b.w #{slow_tier_host.CLAMP_STUB:#x}",
        addr=slow_tier_host.CLAMP_HOOK)
    eq(eg_bytes(slow_tier_host.CLAMP_HOOK, 4), bytes(_enc),
       "clamp hook -> A-cave stub")
    eq(eg_bytes(slow_tier_host.CLAMP_STUB,
                len(slow_tier_host.assemble_clamp_stub(_KS))),
       slow_tier_host.assemble_clamp_stub(_KS),
       "clamp stub in EG")
    eq(eg_bytes(slow_tier_host.CLAMP_FRAG,
                len(slow_tier_host.assemble_clamp_frag(_KS))),
       slow_tier_host.assemble_clamp_frag(_KS),
       "clamp frag in EG")
    # D-cave tail after clamp holds the sound trigger
    # wrapper (2026-12-15); margins around it stay zero
    import sound_trig_host
    _trig, _entries = sound_trig_host.assemble(_KS)
    eq(eg_bytes(sound_trig_host.FRAG, len(_trig)), _trig,
       "trig frag in EG")
    eq(sorted(_entries), [0, 1, 2], "trig entries 0/1/2 (2-tuple)")
    ok(all(sound_trig_host.FRAG <= a
           < sound_trig_host.FRAG + len(_trig)
           for a in _entries.values()),
       "trig entries inside fragment")
    # clean release: dispatcher entry counter hook removed
    # (site stock), trig alias diag area zero in image
    eq(eg_bytes(0x1017BE70, 16),
       _stock[0x1017BE70 - EG_BASE:0x1017BE70 - EG_BASE + 16],
       "trig dispatcher 0x1017be70 stock (no be70 counter)")
    eq(eg_bytes(diag_layout.TRIG_ALIAS_EG,
                diag_layout.TRIG_ALIAS_END
                - diag_layout.TRIG_ALIAS_EG),
       bytes(diag_layout.TRIG_ALIAS_END
             - diag_layout.TRIG_ALIAS_EG),
       "trig alias diag area zero in EG")
    eq(eg_bytes(slow_tier_host.CLAMP_FRAG
                + len(slow_tier_host.assemble_clamp_frag(_KS)),
                sound_trig_host.FRAG
                - slow_tier_host.CLAMP_FRAG
                - len(slow_tier_host.assemble_clamp_frag(_KS))),
       bytes(sound_trig_host.FRAG
             - slow_tier_host.CLAMP_FRAG
             - len(slow_tier_host.assemble_clamp_frag(_KS))),
       "D cave clamp/trig margin zero")
    # v17: D cave tail = zero margin, shutter_wrap, zero
    _shut = input_host.assemble_shutter(_KS)
    _hudfrag = hud_host.assemble_frag(_KS)
    eq(eg_bytes(sound_trig_host.FRAG + len(_trig),
                hud_host.EXPIRE_FRAG
                - sound_trig_host.FRAG - len(_trig)),
       bytes(hud_host.EXPIRE_FRAG
             - sound_trig_host.FRAG - len(_trig)),
       "D cave trig/hud-expire margin zero")
    eq(eg_bytes(hud_host.EXPIRE_FRAG, len(_hudfrag)), _hudfrag,
       "hud expiry frag in EG")
    eq(eg_bytes(hud_host.EXPIRE_FRAG + len(_hudfrag),
                input_host.SHUTTER_WRAP - hud_host.EXPIRE_FRAG
                - len(_hudfrag)),
       bytes(input_host.SHUTTER_WRAP - hud_host.EXPIRE_FRAG
             - len(_hudfrag)),
       "D cave hud-expire/shutter margin zero")
    eq(eg_bytes(input_host.SHUTTER_WRAP, len(_shut)), _shut,
       "shutter_wrap frag in EG")
    eq(eg_bytes(input_host.SHUTTER_WRAP + len(_shut),
                slow_tier_host.D_CAVE_END
                - input_host.SHUTTER_WRAP - len(_shut)),
       bytes(slow_tier_host.D_CAVE_END
             - input_host.SHUTTER_WRAP - len(_shut)),
       "D cave tail after shutter_wrap zero")
    _pair = eg_bytes(slow_tier_host.PAIR_TAB, 119 * 8)
    eq(_pair[:109 * 8],
       _stock[slow_tier_host.STOCK_PAIR_TAB - EG_BASE:
              slow_tier_host.STOCK_PAIR_TAB - EG_BASE
              + 109 * 8],
       "E-cave pair table stock 109 verbatim")
    eq([struct.unpack_from("<ii", _pair, (109 + i) * 8)
        for i in range(10)],
       [(TV24[i], slow_tier_host.EXT_PAIR_CODES[i])
        for i in range(10)],
       "E-cave pair table ext pairs appended")
    eq(eg_bytes(slow_tier_host.STOCK_PAIR_TAB, 109 * 8),
       _stock[slow_tier_host.STOCK_PAIR_TAB - EG_BASE:
              slow_tier_host.STOCK_PAIR_TAB - EG_BASE
              + 109 * 8],
       "stock pair table byte-identical")
    for _lit in (0x102FEA48, 0x1037B3BC):
        eq(struct.unpack("<I", eg_bytes(_lit, 4))[0],
           slow_tier_host.PAIR_TAB,
           f"H21 pair table literal {_lit:#x} -> E cave")
    eq(eg_bytes(slow_tier_host.E_CAVE_BASE,
                slow_tier_host.PAIR_TAB
                - slow_tier_host.E_CAVE_BASE),
       bytes(slow_tier_host.PAIR_TAB
             - slow_tier_host.E_CAVE_BASE),
       "E cave head margin zero")
    # E-cave tail: zero margin, HUD repair frag (2026-12-17
    # attachment/language), zero; record-limit 24x1799000.
    _repair = hud_host.assemble_repair_frag(_KS)
    eq(eg_bytes(slow_tier_host.PAIR_TAB + 119 * 8,
                hud_host.REPAIR_FRAG
                - slow_tier_host.PAIR_TAB - 119 * 8),
       bytes(hud_host.REPAIR_FRAG
             - slow_tier_host.PAIR_TAB - 119 * 8),
       "E cave pair/hud-repair margin zero")
    eq(eg_bytes(hud_host.REPAIR_FRAG, len(_repair)), _repair,
       "hud repair frag in EG")
    eq(eg_bytes(hud_host.REPAIR_FRAG + len(_repair),
                slow_tier_host.E_CAVE_END - hud_host.REPAIR_FRAG
                - len(_repair)),
       bytes(slow_tier_host.E_CAVE_END - hud_host.REPAIR_FRAG
             - len(_repair)),
       "E cave tail after hud repair zero")
    eq([struct.unpack("<I", eg_bytes(0x11545370 + 4 * i, 4))[0]
        for i in range(24)], [1799000] * 24,
       "record-limit table stock 24x1799000 (29:59)")
    for _site, _old in ((0x1025FE92, "2de9f04f"),
                        (0x1025FA3C, "bde8f08f"),
                        (0x1013C70E, "f0b593b0"),
                        (0x1013C088, "01688847"),
                        (0x1013D97E, "38b51f4c"),
                        (0x101499C0, "00b58bb0")):
        eq(eg_bytes(_site, 4), bytes.fromhex(_old),
           f"diag4 hook site {_site:#x} stock bytes")
    ok(all(a in (DESC_SRC_PTR, DESC_DEPS_PTR)
           for a, _o, _v, _n in slow_tier_host.PATCH_SPECS
           if a >= 0x11400000),
       "only descriptor ptr specs in data region")
    ok("register_tiers" not in SLOW,
       "manifest does not export tier registration")
    # Retired cap-headers range == stable alias backing:
    # zero in the image, runtime-only (the v18 event wrapper
    # sat here 2026-12-16..19 and froze the camera when
    # extended exposure was switched on).
    for lo, hi in diag_layout.RETIRED_RANGES:
        eq((lo, hi), (0x1002F4C0, 0x1002F500),
           "retired range is stable alias window")
        eq(eg_bytes(lo, hi - lo), bytes(hi - lo),
           "stable alias backing zero in EG")
    eq(diag_layout.BLOCK_SIZE, 14080,
       "menu block 14080B (MAX_ROWS=10, 8 subpage groups)")
    # Cap chunk: one shared stock-increment resume (ext
    # append bypass + ext filter converge) and one body
    # resume; SRC_ENTRIES literal absent (clean release:
    # no identity gate, no cap diag); sub-struct slot load
    # absent, ctx slot load present; chunk tail zero.
    eq(cap.count(struct.pack("<I", SRC_ENTRIES)), 0,
       "cap SRC_ENTRIES literal absent (no gate, no diag)")
    eq(SLOW["cap_code_bytes"], len(cap), "manifest cap bytes")
    # cap tail gap zero (DCIM reverted 2026-12-16 z7align)
    eq(eg_bytes(CAP_CODE + len(cap),
                slow_tier_host.CAP_END - CAP_CODE - len(cap)),
       bytes(slow_tier_host.CAP_END - CAP_CODE - len(cap)),
       "cap chunk tail zero")
    _sub, _ = _KS.asm("ldr r5, [sp, #0x94]", addr=CAP_CODE)
    eq(bytes(_sub) in cap, False, "cap no sub-struct slot load")
    _ctx, _ = _KS.asm("ldr r5, [sp, #0xac]", addr=CAP_CODE)
    eq(cap.count(bytes(_ctx)), 1, "cap ctx gate slot load x1")
    for target, want in ((0x101509A6, 1), (0x10150942, 1)):
        hits = 0
        for off in range(0, len(cap) - 3, 2):
            enc, _ = _KS.asm(f"b.w #{target:#x}",
                             addr=CAP_CODE + off)
            hits += cap[off:off + 4] == bytes(enc)
        eq(hits, want, f"cap chunk b.w {target:#x} x{want}")
    # apex shared pass replays ldrd r1,r0,[r0] once (boot
    # Err guard); pass tail fragment selects entry+6
    apex = eg_bytes(int(SLOW["apex_code"], 16),
                    SLOW["apex_code_bytes"])
    eq(apex.count(bytes.fromhex("d0e90010")), 1,
       "apex ldrd replay x1 (shared pass)")
    # cache bypass: bne -> b at cap cache check
    eq(eg_bytes(0x101508FC, 2), bytes.fromhex("11e0"),
       "cap cache bypass byte")
    # display table: 67 stock ptrs + ext strings 60".."900"
    ptrs = struct.unpack("<77I", eg_bytes(DISP_TABLE, 308))
    for i, sec in enumerate(SECS):
        s = eg_bytes(ptrs[67 + i], 8).split(b"\0")[0]
        eq(s, f'{sec}"'.encode(), f"display string {sec}")
    # aux + exp stub chunks in EG match host assembly;
    # exp stub is a bare b.w to sound_exp_event, rest of
    # its area zero (no snapshot code/counters)
    _aux = slow_tier_host.assemble_aux(_KS)
    eq(eg_bytes(slow_tier_host.AUX_BASE, len(_aux)), _aux,
       "aux chunk in EG")
    # aux tail gap holds input host (2026-12-16 z7align;
    # DCIM build_path reverted), handler table EG zero
    _bp = slow_tier_host.AUX_BASE + len(_aux)
    eq(_bp, int(MANIFEST["input_host"]["base"], 16),
       "input host in aux tail gap")
    _ib = MANIFEST["input_host"]["bytes"]
    eq(eg_bytes(_bp + _ib, slow_tier_host.AUX_END - _bp - _ib),
       bytes(slow_tier_host.AUX_END - _bp - _ib),
       "input host tail + table EG zero")
    _exp = slow_tier_host.assemble_exp_stub(_KS)
    eq(eg_bytes(diag_layout.EXP_SNAPSHOT_FRAG, len(_exp)), _exp,
       "exp stub fragment in EG")
    eq((int(SLOW["exp_stub"], 16), SLOW["exp_stub_bytes"]),
       (diag_layout.EXP_SNAPSHOT_FRAG, len(_exp)),
       "manifest exp stub addr/bytes")
    # exp stub tail gap: v18 pair-dispatch wrapper at
    # 0x10d327b4 (2B pad after exp stub), tail zero after it
    _et = diag_layout.EXP_SNAPSHOT_FRAG + len(_exp)
    eq(eg_bytes(_et, 2), bytes(2), "exp stub pad zero")
    import input_host as _ih
    _pair, _pd, _pu = _ih.assemble_pair(_KS)
    eq(_ih.PAIR_WRAP, _et + 2, "pair wrap after exp stub")
    eq(eg_bytes(_ih.PAIR_WRAP, len(_pair)), _pair,
       "pair wrap in EG")
    # v19: pair-gap tail holds the capture-gate wrapper
    _cap = _ih.assemble_cap(_KS)
    eq(_ih.CAP_WRAP, _ih.PAIR_WRAP + 112, "cap wrap slot")
    eq(eg_bytes(_ih.PAIR_WRAP + len(_pair),
                _ih.CAP_WRAP - _ih.PAIR_WRAP - len(_pair)),
       bytes(_ih.CAP_WRAP - _ih.PAIR_WRAP - len(_pair)),
       "pair wrap pad zero")
    eq(eg_bytes(_ih.CAP_WRAP, len(_cap)), _cap,
       "cap wrap in EG")
    eq(eg_bytes(_ih.CAP_WRAP + len(_cap),
                _ih.PAIR_WRAP_END - _ih.CAP_WRAP
                - len(_cap)),
       bytes(_ih.PAIR_WRAP_END - _ih.CAP_WRAP
             - len(_cap)),
       "cap wrap tail zero")
    _ev = _ih.assemble_event(_KS)
    eq(eg_bytes(_ih.EVENT_WRAP, len(_ev)), _ev,
       "event wrap in EG (B cave retired EXIF tables)")
    # the one tenant of that margin since 2026-12-19 is the
    # access-lamp long-jump stub; the rest stays zero
    import lamp_host as _lamp
    _stub = _lamp.assemble_stub(_KS)
    eq(eg_bytes(_lamp.STUB, len(_stub)), _stub,
       "lamp stub in event wrap margin")
    eq(eg_bytes(_ih.EVENT_WRAP + len(_ev),
                _lamp.STUB - _ih.EVENT_WRAP - len(_ev)),
       bytes(_lamp.STUB - _ih.EVENT_WRAP - len(_ev)),
       "event wrap/lamp margin zero")
    eq(eg_bytes(_lamp.STUB + len(_stub),
                _ih.EVENT_WRAP_END - _lamp.STUB - len(_stub)),
       bytes(_ih.EVENT_WRAP_END - _lamp.STUB - len(_stub)),
       "lamp stub tail zero")
    # functional fragments in EG + manifest; fragment
    # tails zero (former trace/diag fragments gone)
    _frag_ends = {
        "stable_write": diag_layout.STABLE_WRITE_END,
        "apex_pass_tail": diag_layout.APEX_PASS_TAIL_END,
        "tier_of_tv": diag_layout.CAP_HEADERS_FRAG,
    }
    _frags = slow_tier_host.assemble_fragments(_KS)
    eq(sorted(_frags), sorted(_frag_ends),
       "assemble_fragments: stable_write/apex_pass_tail/"
       "tier_of_tv only")
    for name, (addr, code) in _frags.items():
        eq(eg_bytes(addr, len(code)), code,
           f"fragment {name} in EG")
        eq(SLOW["fragments"][name], [hex(addr), len(code)],
           f"manifest fragment {name}")
        eq(eg_bytes(addr + len(code),
                    _frag_ends[name] - addr - len(code)),
           bytes(_frag_ends[name] - addr - len(code)),
           f"fragment {name} tail zero")
    # retired diag fragments zero-fill in EG (manifest)
    for _addr, _n, _name in SLOW["diag_fragments"]:
        eq(eg_bytes(int(_addr, 16), _n), bytes(_n),
           f"{_name} zero in EG")
    # apex chunk tail: qreject/retain diag gone, the gap now
    # holds the menu nested-back + HUD-style fragment (72 B at
    # menu_host.F_NEST_BACK, pinned there), zeros after it
    _apex = slow_tier_host.assemble_apex(_KS)
    eq(slow_tier_host.APEX_BASE + len(_apex),
       menu_host.F_NEST_BACK, "apex ends at nest-back fragment")
    ok(eg_bytes(menu_host.F_NEST_BACK, 72) != bytes(72),
       "nest-back fragment present in EG")
    eq(eg_bytes(menu_host.F_NEST_BACK + 72,
                slow_tier_host.APEX_END
                - menu_host.F_NEST_BACK - 72),
       bytes(slow_tier_host.APEX_END
             - menu_host.F_NEST_BACK - 72),
       "apex chunk tail zero after nest-back")
    # DSID write-trace funnel hooks removed: both funnel
    # sites byte-identical to stock (push.w replay head)
    for _funnel in (0x101D7FEA, 0x101D7F02):
        eq(eg_bytes(_funnel, 16),
           _stock[_funnel - EG_BASE:_funnel - EG_BASE + 16],
           f"trace funnel {_funnel:#x} stock bytes")
    ok("trace" not in SLOW, "manifest has no trace section")
    eq(SLOW["cap_descriptor"]["stable_alias"],
       hex(diag_layout.STABLE_ALIAS), "manifest stable alias")


def test_build_getter():
    # no host block: build/getter/get_enabled fail closed
    h = Harness(host_block=False)
    eq(h.build_list(), 3, "build_list no block -> ERR_STATE")
    eq(h.get_enabled(), 0, "get_enabled no block")
    eq(h.set_enabled(1), 0, "set_enabled(1) no block stays off")
    eq(h.getter(), (STOCK_LIST, 112), "getter no block -> stock")
    # bad magic
    h.publish_block(magic=0xDEADBEEF)
    eq(h.build_list(), 3, "build_list bad magic -> ERR_STATE")
    eq(h.set_enabled(1), 0, "set_enabled(1) bad magic stays off")
    eq(h.getter(), (STOCK_LIST, 112), "getter bad magic -> stock")
    # template corruption rejects (state0, item3 Tv, last Tv):
    # set_enabled(1) lazy build fails closed, switch stays off
    h.publish_block()
    for addr, what in ((TEMPLATE, "state0"),
                       (TEMPLATE + 3 * 16 + 4, "30s Tv")):
        saved = h.uc.mem_read(addr, 4)
        h.uc.mem_write(addr, struct.pack("<I", 0x12345678))
        eq(h.build_list(), 3, f"build_list corrupt template {what}")
        eq(h.set_enabled(1), 0,
           f"set_enabled(1) corrupt template {what} stays off")
        eq(h.get_enabled(), 0, f"enabled stays 0: {what}")
        eq(h.getter(), (STOCK_LIST, 112),
           f"getter stock after corrupt template {what}")
        h.uc.mem_write(addr, bytes(saved))
    # success: set_enabled(1) builds exact 122-item RAM list
    eq(h.set_enabled(1), 1, "set_enabled(1) builds + on")
    eq(h.state_u32(ST_REGISTERED), 1, "built flag")
    ok(h.state_u32(ST_BUILT) != 0, "built magic set")
    eq(h.list_items(HOST_BLOCK + ST_LIST, 122), expected_list(),
       "122-item list exact (0..2 Bulb/Time, 3..12 ext desc, "
       "13=30s, 121=1/8000, enabled all 0)")
    # descriptor pointers are the static cave pointers;
    # build_list does not touch them (no runtime publish)
    eq(h.u32(DESC_SRC_PTR), SRC_HDR,
       "descriptor source = cave header after build")
    eq(h.u32(DESC_DEPS_PTR), DEPS_HDR,
       "descriptor deps = cave header after build")
    # clean release: former diag snapshot/counter tail
    # (incl. getter counters at 9428/9432) stays zero
    h.diag_spare_zero("build/getter before getter calls")
    eq(h.getter(), (HOST_BLOCK + ST_LIST, 122),
       "getter on -> RAM 122")
    eq(h.run(GETTER_SITE, 0), HOST_BLOCK + ST_LIST,
       "getter count_ptr=0 returns list, writes nothing")
    h.diag_spare_zero("getter 122 (no counter)")
    # off -> stock, on again -> same list (idempotent build)
    eq(h.set_enabled(0), 0, "switch off at 30s immediate")
    eq(h.getter(), (STOCK_LIST, 112), "getter off -> stock")
    eq(h.set_enabled(1), 1, "switch on again")
    eq(h.list_items(HOST_BLOCK + ST_LIST, 122), expected_list(),
       "list exact after off/on cycle")
    eq(h.build_list(), 0, "build_list idempotent")
    # getter register/APSR/lr preservation (r1-r12, APSR NZCVQG)
    for on in (1, 0):
        h.set_enabled(on)
        uc = h.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        uc.reg_write(UC_ARM_REG_R0, SCRATCH + 0x100)
        sent = [0x11110000 + i for i in range(1, 13)]
        for i, v in enumerate(sent, start=1):
            uc.reg_write(UC_ARM_REG_R0 + i, v)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        cpsr = uc.reg_read(UC_ARM_REG_CPSR)
        uc.reg_write(UC_ARM_REG_CPSR,
                     (cpsr & 0x0F0FFFFF) | 0xA8000000 | 0x00050000)
        apsr_before = uc.reg_read(UC_ARM_REG_APSR) & 0xF80F0000
        uc.emu_start(GETTER_SITE | 1, SENTINEL, count=100000)
        eq([uc.reg_read(UC_ARM_REG_R0 + i) for i in range(1, 12)],
           sent[:11], f"getter r1-r11 preserved (on={on})")
        eq(uc.reg_read(UC_ARM_REG_R0 + 12), sent[11],
           f"getter ip preserved (on={on})")
        eq(uc.reg_read(UC_ARM_REG_LR), SENTINEL | 1,
           f"getter lr preserved (on={on})")
        eq(uc.reg_read(UC_ARM_REG_APSR) & 0xF80F0000, apsr_before,
           f"getter APSR preserved (on={on})")
        eq(uc.reg_read(UC_ARM_REG_SP), STACK + 0xF000,
           f"getter sp preserved (on={on})")
    h.diag_spare_zero("getter on/off (no counters)")


def test_cap_and_enum():
    h = Harness().setup_enabled()
    # switch on: wrapper appends ext pair itself (truncation
    # bypass) and resumes at stock increment, count +1
    kind, cnt, vals = h.run_cap(0)
    eq((kind, cnt), ("skip", 1), "cap on idx0 ext appended")
    eq(vals[0], EXT_ASC[0], "cap on appends ext Tv -240")
    eq(h.stable()[0], diag_layout.STABLE_MAGIC | 1,
       "stable word on after set_enabled(1)")
    eq(h.stable()[1], HOST_BLOCK, "stable cached block ptr")
    h.diag_spare_zero("cap on (no cap diag)")
    for idx in (1, 9):
        kind, cnt, vals = h.run_cap(idx, count=idx)
        eq((kind, cnt), ("skip", idx + 1),
           f"cap on idx{idx} ext appended")
        eq(vals[idx], EXT_ASC[idx], f"cap on idx{idx} ext Tv")
    for idx in (10, 50):
        kind, cnt, _ = h.run_cap(idx, count=idx)
        eq((kind, cnt), ("pass", idx),
           f"cap on idx{idx} stock passes, count kept")
    # ctx +0xa4/+0xb8 mismatch filters ext even when on;
    # a later passing rebuild appends again (no sticky
    # reject state -- clean release records nothing)
    kind, cnt, _ = h.run_cap(0, ctx_a4=1)
    eq((kind, cnt), ("skip", 0), "cap ctx +0xa4!=0 filters ext")
    kind, cnt, _ = h.run_cap(0, ctx_b8=2)
    eq((kind, cnt), ("skip", 0), "cap ctx +0xb8!=3 filters ext")
    kind, cnt, _ = h.run_cap(0)
    eq((kind, cnt), ("skip", 1), "cap pass again after rejects")
    h.diag_spare_zero("cap ctx rejects (no diag)")
    # ctx reject (r3!=0): ext pairs filtered, stock pass;
    # null ctx on this path is never dereferenced, no fault
    kind, cnt, _ = h.run_cap(0, r3=7, ctx_null=True)
    eq((kind, cnt), ("skip", 0),
       "cap ctx r3!=0 filters ext pair, null ctx safe")
    kind, _, _ = h.run_cap(9, r3=1)
    eq(kind, "skip", "cap ctx filters last ext pair")
    kind, _, _ = h.run_cap(10, r3=1)
    eq(kind, "pass", "cap ctx passes first stock pair")
    # identity mismatch (copied/relocated entries, WL
    # parity): NO identity gate -- ext pair still appends
    # when ctx/switch gates pass; nothing recorded
    scratch_ent = SCRATCH + 0x810
    h.uc.mem_write(scratch_ent,
                   struct.pack("<ii", EXT_ASC[0], 2))
    kind, cnt, vals = h.run_cap(0, entries=scratch_ent)
    eq((kind, cnt), ("skip", 1),
       "cap identity mismatch still appends ext")
    eq(vals[0], EXT_ASC[0], "cap identity mismatch ext Tv")
    h.diag_spare_zero("cap identity mismatch (no diag)")
    # switch off: ext filtered, stock passes
    eq(h.set_enabled(0), 0, "switch off (not on ext tier)")
    kind, cnt, _ = h.run_cap(0)
    eq((kind, cnt), ("skip", 0), "cap switch off filters ext")
    kind, _, _ = h.run_cap(10)
    eq(kind, "pass", "cap switch off passes stock pair")
    h.diag_spare_zero("cap switch off (no diag)")
    eq(h.stable()[0], diag_layout.STABLE_MAGIC,
       "stable word off after set_enabled(0)")
    # enum model: off = stock, on = ext + stock
    h.step(1)                      # sync query triggers rebuild
    eq(h.model.enum_query, STOCK_TV, "enum off = stock Tv")
    eq(h.getter(), (STOCK_LIST, 112), "getter stock switch off")
    eq(h.set_enabled(1), 1, "switch on again")
    h.step(1)
    eq(h.model.enum_query, EXT_ASC + STOCK_TV,
       "enum on: ext prefix + stock")
    # no module (no host block): ext filtered, no crash
    h2 = Harness(host_block=False)
    kind, cnt, _ = h2.run_cap(0)
    eq((kind, cnt), ("skip", 0), "cap no module filters ext")
    kind, _, _ = h2.run_cap(10)
    eq(kind, "pass", "cap no module passes stock pair")
    h2.diag_spare_zero("cap no module (no diag)")


def test_end_to_end():
    h = Harness().setup_enabled()
    eq(h.getter(), (HOST_BLOCK + ST_LIST, 122), "e2e getter 122")
    eq(h.model.values[0x204], -120, "e2e starts at 30s")
    # slower逐档 30" -> 60..900 -> Bulb -> Time
    for i in range(10):
        calls = h.step(-1)
        eq(notify_count(calls), 1,
           f"shoulder notify once dial slower to {SECS[i]}s")
        eq(h.model.values[0x204], TV24[i],
           f"dial slower to {SECS[i]}s DSID Tv")
        eq(h.model.values[0x20D], 0, f"{SECS[i]}s state normal")
        eq(h.current_tier(), i + 1, f"current_tier {SECS[i]}s")
        eq(h.u32(INDEX_PHOTO), 12 - i, f"index at {SECS[i]}s")
        eq(h.model.rejected, [], f"no rejected write at {SECS[i]}s")
        disp = h.dispatch()
        eq(disp, (TV24[i], SECS[i] * 1000000),
           f"preset/cmd9 nominal {SECS[i]}s")
    # matcher enabled flags after sync: ext items enabled
    items = h.list_items(HOST_BLOCK + ST_LIST, 122)
    eq([it[3] for it in items[3:13]], [1] * 10,
       "matcher enabled ext items")
    eq(items[13][3], 1, "matcher enabled 30s item")
    # 900" slower -> Bulb (state 1, Tv untouched), then Time (2)
    eq(notify_count(h.step(-1)), 1,
       "shoulder notify 900s -> Bulb (0x20d-only batch)")
    eq((h.model.values[0x20D], h.model.values[0x204]), (1, -240),
       "900s slower -> Bulb, Tv stays")
    eq(h.current_tier(), 0, "Bulb current_tier 0")
    eq(h.dispatch(), None, "Bulb: no Tv change, preset not run")
    eq(notify_count(h.step(-1)), 0,
       "no shoulder notify Bulb -> Time (stock handles)")
    eq(h.model.values[0x20D], 2, "Bulb slower -> Time")
    eq(h.dispatch(), None, "Time: preset not run")
    # faster back: Time -> Bulb -> 900..60 -> 30" -> 25"
    eq(notify_count(h.step(1)), 0,
       "no shoulder notify Time -> Bulb (stock handles)")
    eq(h.model.values[0x20D], 1, "Time faster -> Bulb")
    for i in range(9, -1, -1):
        eq(notify_count(h.step(1)), 1,
           f"shoulder notify once dial faster to {SECS[i]}s")
        eq(h.model.values[0x204], TV24[i],
           f"dial faster back to {SECS[i]}s")
        eq(h.model.values[0x20D], 0, f"back {SECS[i]}s normal")
        # Bulb kept Tv=-240, so back to 900s changes only the
        # state DSID: preset does not run (shadow Tv unchanged)
        eq(h.dispatch(),
           None if i == 9 else (TV24[i], SECS[i] * 1000000),
           f"preset/cmd9 back {SECS[i]}s")
    eq(notify_count(h.step(1)), 1,
       "shoulder notify 60s -> 30s (reported stale case)")
    eq(h.model.values[0x204], -120, "60s faster -> 30s")
    eq(h.u32(INDEX_PHOTO), 13, "index back at 30s (13)")
    eq(h.dispatch(), (-120, h.apex_us(-120)),
       "preset 30s (stock apex pass value)")
    eq(notify_count(h.step(1)), 0,
       "no shoulder notify 30s -> 25s (stock handles)")
    eq(h.model.values[0x204], -116, "30s faster -> 25s")
    eq(h.current_tier(), 0, "25s current_tier 0")
    eq(h.model.rejected, [], "e2e zero rejected writes")
    # dial fast end: stock matcher flags up to 288 in the
    # harness default state; stepping faster there stays, and
    # at 312 (1/8000, index 121) stepping faster also stays.
    h.model.values.update({0x204: 288, 0x20D: 0})
    h.step(1)
    eq(h.model.values[0x204], 288, "dial fast end stays 288")
    h.model.values.update({0x204: 312, 0x20D: 0})
    h.run(SYNC_FN, 0, 0)
    eq(h.u32(INDEX_PHOTO), 121, "index at 1/8000 (121)")
    h.step(1)
    eq(h.model.values[0x204], 312, "dial fast end stays 1/8000")
    eq(h.u32(INDEX_PHOTO), 121, "index stays 121 at fast end")
    h.model.values.update({0x204: -120, 0x20D: 0})
    # subsequent-iteration same-state check: 900" -> Bulb blocked
    # when first=0 (stock behaviour, EV loop clamp)
    h.model.values[0x204] = -240
    h.step(-1, first=0)
    eq(h.model.values[0x20D], 0,
       "900s subsequent step does not enter Bulb")
    h.step(-1, first=1)
    eq(h.model.values[0x20D], 1, "900s first step enters Bulb")


def test_boundary_multistep_video_gate():
    h = Harness().setup_enabled()
    h.step(1)                      # sync: enum rebuilt, flags set
    h.model.values[0x204] = -120
    lst = HOST_BLOCK + ST_LIST

    def boundary(old, new, count=122, item3_en=1, sb=1):
        uc = h.uc
        uc.mem_write(lst + 3 * 16 + 12, struct.pack("<I", item3_en))
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        uc.mem_write(STACK + 0xF000 + 0x14,
                     struct.pack("<I", count))
        for reg, val in ((0, new), (1, 0x1111), (2, 0x2222),
                         (6, lst), (8, old), (9, sb)):
            uc.reg_write(UC_ARM_REG_R0 + reg, val)
        h.boundary_stop = True
        before = len(h.calls)
        uc.emu_start(BOUNDARY | 1, SENTINEL, count=100000)
        h.boundary_stop = False
        land = [c for c in h.calls[before:]
                if c[1] == "boundary_resume"]
        eq(len(land), 1, "boundary resumes stock step")
        regs, apsr = land[0][2], land[0][3]
        eq((regs[1], regs[2]), (0x1111, 0x2222),
           "boundary r1/r2 preserved")
        eq(bool(apsr & 0x40000000), sb == 0,
           "boundary replay cmp.w sb,#0 APSR Z")
        return regs[0]

    # four clamp branches
    eq(boundary(20, 10), 13, "clamp old_fast -> stops 30s")
    eq(boundary(20, 14), 14, "clamp old_fast inside stays")
    eq(boundary(13, 5), 12, "clamp old_30 -> stops 60s")
    eq(boundary(13, 14), 14, "clamp old_30 faster stays")
    eq(boundary(8, 3), 7, "clamp old_ext slower one档")
    eq(boundary(8, 12), 9, "clamp old_ext faster one档")
    eq(boundary(8, 8), 8, "clamp old_ext no move")
    eq(boundary(1, 10), 3, "clamp old_bulb -> stops 900s")
    eq(boundary(1, 2), 2, "clamp old_bulb inside stays")
    eq(boundary(0, 5), 3, "clamp old_time -> stops 900s")
    eq(boundary(13, 5, count=112), 5, "boundary no-op count 112")
    eq(boundary(13, 5, item3_en=0), 5,
       "boundary no-op ext disabled (video/enum)")

    # EV magnitude 3 single step event crosses one档 (in situ)
    for start_tv, steps, want_tv, what in (
            (-120, -3, -144, "30s EV3 slower -> 60s only"),
            (-116, -3, -120, "25s EV3 slower -> 30s only"),
            (-168, -3, -180, "120s EV3 slower -> 180s only"),
            (-168, 3, -156, "120s EV3 faster -> 90s only")):
        h.model.values.update({0x204: start_tv, 0x20D: 0})
        h.step(steps)
        eq(h.model.values[0x204], want_tv, what)
    h.model.values.update({0x204: -120, 0x20D: 1})   # Bulb
    h.step(3)
    eq((h.model.values[0x204], h.model.values[0x20D]), (-240, 0),
       "Bulb EV3 faster -> 900s only")

    # multistep guard: ext zone / 30s boundary逐档停靠
    h.model.values.update({0x204: -120, 0x20D: 0})
    eq(h.multistep_loop(-1, 3), [0x1012A880],
       "multistep 30s slower breaks after one档")
    eq(h.model.values[0x204], -144, "multistep landed 60s")
    eq(h.multistep_loop(-1, 3), [0x1012A880],
       "multistep ext slower breaks")
    eq(h.model.values[0x204], -156, "multistep landed 90s")
    eq(h.multistep_loop(1, 3), [0x1012A880],
       "multistep ext faster breaks")
    eq(h.model.values[0x204], -144, "multistep back 60s")
    # NOTE implemented guard continues only on 30"->30"; a plain
    # normal-zone move therefore also breaks after one step
    # (design §10.4 says 普通区连走 -- flagged in report).
    h.model.values.update({0x204: 0, 0x20D: 0})
    eq(h.multistep_loop(1, 3), [0x1012A880],
       "multistep normal zone breaks (implemented semantics)")
    eq(h.model.values[0x204], 4, "multistep normal one step")
    # switch off: plain stepping continues the loop
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.set_enabled(0)
    eq(h.multistep_loop(1, 3),
       [0x1012A878, 0x1012A878, 0x1012A878],
       "multistep switch off continues")
    eq(h.model.values[0x204], -108, "switch off 3 steps to 20s")
    h.set_enabled(1)

    # video: ext items disabled by video enum (flags 0),
    # skipped entirely; cap ctx r3!=0 also rejects insert
    h.model.values.update({0x138D: 1, 0x20B: -120, 0x204: -120,
                           0x20D: 0})
    h.step(-1)
    eq(h.model.values[0x20B], -120, "video slower past 30s: no ext")
    eq(h.model.values[0x204], -120, "video: photo Tv untouched")
    items = h.list_items(lst, 122)
    eq([it[3] for it in items[3:13]], [0] * 10,
       "video matcher disables ext items")
    eq(h.multistep_loop(1, 3, video=1),
       [0x1012A878, 0x1012A878, 0x1012A878],
       "multistep video plain continues")
    eq(h.model.values[0x20B], -108, "video 3 steps faster")
    h.model.values[0x138D] = 0

    # gate closed: sync runs, step does not move/write
    h.model.values.update({0x204: -144, 0x20D: 0})
    h.gate = 0
    before = len(h.calls)
    h.step(-1)
    eq(h.model.values[0x204], -144, "gate closed DSID unchanged")
    ok("gate" in h.names(before), "gate consulted")
    ok("dsid_batch" not in h.names(before),
       "gate closed no DSID write")
    h.gate = 1


def test_subscriber_and_timing():
    # pending dedup + shadow + preset/cmd9 via real apex hook
    h = Harness().setup_enabled()
    h.step(1)                      # capability query rebuilds enum
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.model.shadow.update({0x204: -120, 0x20D: 0})
    h.model.pending.clear()
    h.model.batch_write([(0x204, -144)], h.now_ms)
    h.model.batch_write([(0x204, -156)], h.now_ms)
    eq(h.dispatch(), (-156, 90 * 1000000),
       "pending dedup: preset sees only final 90s, cmd9 nominal")
    eq(h.dispatch(), None, "dispatch with empty pending: no preset")
    # net-zero change: shadow equal -> preset does not run
    h.model.batch_write([(0x204, -144)], h.now_ms)
    h.model.batch_write([(0x204, -156)], h.now_ms)
    eq(h.dispatch(), None,
       "net-zero pending: preset callback skipped (shadow)")
    # fast dial: two steps, one dispatch -> final档 only
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.model.shadow.update({0x204: -120, 0x20D: 0})
    h.model.pending.clear()
    h.step(-1)
    h.step(-1)
    eq(h.dispatch(), (-156, 90 * 1000000),
       "fast dial dedup: cmd9 matches final档")

    # cache timing: query before switch-on (stock enum), then
    # on with bypass off -> stale stock enum (122 list but no
    # ext in enum: matcher skips ext, the failure mode the
    # cache-bypass hook exists to prevent).
    h = Harness()
    h.step(1)                      # query rebuilds: stock enum
    eq(h.model.enum_query, STOCK_TV, "rebuild pre-on stock")
    h.model.values[0x204] = -120
    h.bypass = False
    eq(h.set_enabled(1), 1, "switch on, enum stale (no rebuild)")
    h.enabled = True
    h.model.enum_dirty = True
    h.step(-1)
    eq(h.model.values[0x204], -120,
       "stale enum no bypass: DSID Tv stays -120")
    eq(h.model.values[0x20D], 1,
       "stale enum: dial skips ext to Bulb (failure mode)")
    eq(h.current_tier(), 0, "stale enum: no ext tier")
    h.model.batch_write([(0x204, -144)], h.now_ms)
    eq(h.model.rejected[-1][1:], (0x204, -144, "tv-not-in-enum"),
       "stale enum: ext DSID write rejected + recorded")
    print("red-on-old[stale-enum/no-bypass]: step 30s slower -> "
          "Bulb, DSID Tv=-120, ext write -144 rejected "
          f"({h.model.rejected[-1][3]})")
    # bypass on: next query rebuilds after switch-on -> works
    h.bypass = True
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.step(-1)
    eq(h.model.values[0x204], -144,
       "bypass on: rebuild after switch-on, 60s accepted")
    eq(h.model.enum_query, EXT_ASC + STOCK_TV,
       "bypass rebuild enum has ext")
    # rebuild AFTER switch-on explicitly (query) also works
    h = Harness().setup_enabled()
    h.step(-1)                     # first query rebuilds
    eq(h.model.values[0x204], -144, "rebuild after on: 60s")


def test_red_on_old():
    # control 1: 5e9 wrapper enum (skip-first-10 on reject,
    # no module): count 50 from -80, stock -120..-88 missing.
    # Dial at 30" cannot reach ext; ext write rejected.
    # (Loop-level proof with real 5e9 bytes: test_cap_stock_loop.)
    h = Harness()
    h.model.enum_query = stock_filtered(0)[5:]
    h.model.enum_valid = list(h.model.enum_query)
    h.model.enum_dirty = False
    eq(len(h.model.enum_query), 50, "red-on-5e9 enum count 50")
    eq(h.model.enum_query[0], -80, "red-on-5e9 enum head -80")
    eq([v for v in (-120, -112, -104, -96, -88)
        if v in h.model.enum_query], [],
       "red-on-5e9 enum missing -120..-88")
    h.step(-1)
    eq(h.model.values[0x204], -120,
       "red-on-5e9: DSID stays -120 (dial max 10s fault)")
    eq(h.current_tier(), 0, "red-on-5e9: tier 0")
    h.model.batch_write([(0x204, -144)], h.now_ms)
    eq(len(h.model.rejected), 1,
       "red-on-5e9: ext write rejected")
    print("red-on-5e9[skip-first-10]: enum count50 head=-80 "
          "missing -120..-88, step slower DSID Tv=-120, "
          "ext write rejected")
    # control 2: matcher enum has ext but validation enum stale
    # stock -> real stock step writes ext Tv, batch rejects it,
    # DSID stays -120 while index desyncs to the 60s item.
    h = Harness().setup_enabled()
    h.step(1)                      # rebuild both enums with ext
    h.model.values[0x204] = -120
    h.model.enum_valid = list(STOCK_TV)  # stale validation
    h.step(-1)
    eq(h.model.values[0x204], -120,
       "red-on-old stale-valid: DSID stays -120")
    eq(h.u32(INDEX_PHOTO), 12,
       "red-on-old stale-valid: index desynced to 60s item")
    eq(h.current_tier(), 0, "red-on-old stale-valid: tier 0")
    ok(any(r[1:] == (0x204, -144, "tv-not-in-enum")
           for r in h.model.rejected),
       "red-on-old stale-valid: step write -144 rejected")
    print("red-on-old[stale-validation-enum]: stock step wrote "
          "-144, batch rejected (tv-not-in-enum), DSID Tv=-120, "
          "index=12 desync detected")
    # new design, same sequence: accepted (green counterpart)
    h.model.enum_valid = list(h.model.enum_query)
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.step(-1)
    eq(h.model.values[0x204], -144,
       "green: enum with ext, step write accepted")


def test_off_reset_and_timer():
    h = Harness().setup_enabled()
    h.step(-1)
    h.step(-1)                     # 90s ext tier
    eq(h.current_tier(), 2, "off-reset setup tier 2")
    t0 = h.now_ms
    eq(h.set_enabled(0), 1, "OFF on ext tier defers, returns 1")
    eq(h.get_enabled(), 1, "still enabled during reset")
    eq(h.state_u32(ST_OFF_PHASE), 1, "off_phase armed")
    timers = [c for c in h.calls if c[1] == "timer_start"]
    eq(timers[-1][2:], (0x0F, 30, timers[-1][4]),
       "off timer id 0x0f 30ms")
    h.advance(30)                  # cb writes DSID -120, re-arms
    eq(h.model.values[0x204], -120, "off cb reset DSID to -120")
    eq(h.get_enabled(), 1, "enabled until readback confirmed")
    batches = [c for c in h.calls if c[1] == "dsid_batch"
               and c[0] > t0]
    eq(batches[-1][2], ((0x20D, 0), (0x204, -120)),
       "off cb batch write [state,Tv]=[0,-120]")
    h.advance(30)                  # cb sees tier 0 -> disable
    eq(h.get_enabled(), 0, "OFF completes after readback")
    eq(h.state_u32(ST_OFF_PHASE), 0, "off_phase cleared")
    eq(h.getter(), (STOCK_LIST, 112), "getter 112 after OFF")
    h.run(SYNC_FN, 0, 0)           # sync on stock list
    eq(h.u32(INDEX_PHOTO), 3, "sync index back to 3 (30s stock)")
    # OFF when already off / not on ext: immediate
    eq(h.set_enabled(0), 0, "OFF when off returns 0")
    h.set_enabled(1)
    eq(h.set_enabled(0), 0, "OFF not on ext tier immediate")
    eq(h.get_enabled(), 0, "disabled immediately")

    # DSID write always fails: 10 attempts, stays ON (visible)
    h = Harness().setup_enabled()
    h.step(-1)
    h.model.fail_batch = True
    eq(h.set_enabled(0), 1, "OFF defer (fail case)")
    before = len([c for c in h.calls if c[1] == "dsid_batch"])
    h.advance(30 * 12)
    attempts = len([c for c in h.calls if c[1] == "dsid_batch"]) \
        - before
    eq(attempts, 10, "off reset tries exactly 10 writes")
    eq(h.get_enabled(), 1, "write failure: stays ON after 10")
    eq(h.state_u32(ST_OFF_PHASE), 0, "off_phase reset on giveup")
    eq(h.model.values[0x204], -144, "DSID still ext after giveup")
    eq(len(h.timers), 0, "no timer left armed after giveup")

    # timer mock stock slot semantics
    h = Harness()
    eq(h.run(TIMER_START, 0x0F, 30, GET_EN | 1), 1,
       "timer start free slot -> 1")
    eq(h.run(TIMER_START, 0x0F, 30, CURRENT_TIER | 1), 0,
       "timer start active slot -> 0")
    eq(h.timers[0x0F][1], GET_EN, "active slot cb not overwritten")
    h.advance(30)
    eq(len(h.timers), 0, "slot cleared on expiry")
    eq(h.run(TIMER_START, 0x0F, 30, GET_EN | 1), 1,
       "timer restart after expiry -> 1")


def test_apex():
    h = Harness().setup_enabled()
    out = SCRATCH + 0x300
    for i in range(10):
        eq(h.apex_us(TV24[i]), SECS[i] * 1000000,
           f"apex us {SECS[i]}s nominal")
        addr = SCRATCH + 0x200
        h.uc.mem_write(addr, struct.pack("<ii", 24, TV24[i]))
        eq(h.run64(APEX_NS_HOOK, addr), SECS[i] * 1000000000,
           f"apex ns {SECS[i]}s nominal")
        h.uc.mem_write(addr, struct.pack("<ii", 24, TV24[i]))
        h.uc.mem_write(out, struct.pack("<ii", -1, -1))
        h.run(APEX_RAT_HOOK, addr, out)
        eq(struct.unpack("<ii", h.uc.mem_read(out, 8)),
           (SECS[i] * 10, 10), f"apex rat {SECS[i]}s nominal")
    # scaled Apex pairs (denominator-aware cross-multiply):
    # {192,-1152} is 60" nominal, not stock 64s; every tier
    # at den=192, plus den=48/12 spot checks
    for i in range(10):
        eq(h.apex_us(TV24[i] * 8, den=192), SECS[i] * 1000000,
           f"apex us scaled192 {SECS[i]}s nominal")
    eq(h.apex_us(-288, den=48), 60 * 1000000,
       "apex us scaled48 60s nominal")
    eq(h.apex_us(-72, den=12), 60 * 1000000,
       "apex us scaled12 60s nominal")
    addr = SCRATCH + 0x200
    h.uc.mem_write(addr, struct.pack("<ii", 192, -1152))
    eq(h.run64(APEX_NS_HOOK, addr), 60 * 1000000000,
       "apex ns scaled192 60s nominal")
    h.uc.mem_write(addr, struct.pack("<ii", 192, -1152))
    h.uc.mem_write(out, struct.pack("<ii", -1, -1))
    h.run(APEX_RAT_HOOK, addr, out)
    eq(struct.unpack("<ii", h.uc.mem_read(out, 8)), (600, 10),
       "apex rat scaled192 60s nominal")
    # near-miss scaled pairs pass to stock (exact rational
    # equality only): -1151/192 and -960/192 (32s) are not
    # ext tiers; den=0 passes without fault
    eq(h.apex_us(-1151, den=192), 0,
       "apex scaled near-miss passes to stock")
    eq(h.apex_us(-960, den=192), 0,
       "apex scaled 32s passes to stock")
    eq(h.apex_us(-144, den=0), 0, "apex den=0 passes to stock")
    eq(h.apex_us(-1152, den=192), 60 * 1000000,
       "apex us scaled192 60s again")
    h.diag_spare_zero("apex nominal lookups (no diag)")
    # pure-input lookup: switch off / Bulb state still nominal
    h.set_enabled(0)
    eq(h.apex_us(-240), 900 * 1000000,
       "apex nominal with switch off (pure input)")
    h.model.values[0x20D] = 1
    eq(h.apex_us(-144), 60 * 1000000,
       "apex nominal in Bulb state (pure input)")
    h.model.values[0x20D] = 0
    # pass entry state: replayed push+ldrd, sp-16, saved r4/lr
    saved = (0x11111111, 0x22222222, 0x33333333, SENTINEL | 1)
    for hook, tv in ((APEX_US_HOOK, -120), (APEX_NS_HOOK, -96)):
        addr = SCRATCH + 0x200
        h.uc.mem_write(addr, struct.pack("<ii", 24, tv))
        for i, v in enumerate(saved[:3]):
            h.uc.reg_write(UC_ARM_REG_R0 + 2 + i, v)
        before = len(h.calls)
        eq(h.run64(hook, addr), 0, "apex pass returns stock mock 0")
        stock = [c for c in h.calls[before:]
                 if c[1] == "apex_stock"]
        eq(len(stock), 1, "apex pass lands stock body once")
        eq(stock[0][2], hook + 6, "apex pass landing hook+6")
        eq(stock[0][3], (tv & 0xFFFFFFFF, 24),
           "apex pass r0/r1 = ldrd result (Tv,24)")
        eq(stock[0][4], STACK + 0xF000 - 16, "apex pass sp-16")
        eq(stock[0][5][2:], saved[2:], "apex pass saved r4/lr")
    addr = SCRATCH + 0x200
    h.uc.mem_write(addr, struct.pack("<ii", 24, -120))
    for i, v in enumerate(saved[:3]):
        h.uc.reg_write(UC_ARM_REG_R0 + 2 + i, v)
    before = len(h.calls)
    h.run(APEX_RAT_HOOK, addr, out)
    stock = [c for c in h.calls[before:]
             if c[1] == "apex_rat_stock"]
    eq(len(stock), 1, "apex rat pass lands once")
    eq(stock[0][2:5], (addr, out, 0xC1808004),
       "apex rat pass r0/r1 untouched, r2 stock literal")
    eq(stock[0][5], STACK + 0xF000 - 16, "apex rat pass sp-16")
    eq(stock[0][6][2:], saved[2:], "apex rat pass saved r4/lr")
    eq(h.apex_us(-144), 60 * 1000000, "apex us 60s again")
    h.diag_spare_zero("apex pass + nominal (no diag)")


def test_display():
    h = Harness().setup_enabled()
    struct_addr = SCRATCH + 0x400

    def disp_idx(stub, regs, byte_off, byte_val):
        uc = h.uc
        uc.mem_write(struct_addr, bytes(16))
        uc.mem_write(struct_addr + byte_off,
                     bytes([byte_val & 0xFF]))
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        sent = {i: 0x22220000 + i for i in range(9)}
        sent.update(regs)
        for i, v in sent.items():
            uc.reg_write(UC_ARM_REG_R0 + i, v)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        cpsr = uc.reg_read(UC_ARM_REG_CPSR)
        uc.reg_write(UC_ARM_REG_CPSR,
                     (cpsr & 0x0F0FFFFF) | 0xA8000000 | 0x00050000)
        apsr = uc.reg_read(UC_ARM_REG_APSR) & 0xF80F0000
        before = len(h.calls)
        uc.emu_start(stub | 1, SENTINEL, count=100000)
        land = [c for c in h.calls[before:]
                if c[1] == "disp_resume"]
        eq(len(land), 1, "display index wrapper resumes stock")
        eq(land[0][4], apsr, "display wrapper APSR preserved")
        eq(land[0][3], STACK + 0xF000, "display wrapper sp kept")
        eq(land[0][5], SENTINEL | 1, "display wrapper lr kept")
        return land[0][2], sent

    # ext tier: all three index hooks return 67+tier-1
    for i in range(10):
        h.model.values.update({0x204: TV24[i], 0x20D: 0})
        regs, _ = disp_idx(DISP_IDX_R5, {7: struct_addr}, 3, 2)
        eq(regs[5], 67 + i, f"disp idx r5 {SECS[i]}s")
    h.model.values.update({0x204: -168, 0x20D: 0})
    regs, sent = disp_idx(DISP_IDX_R5, {7: struct_addr}, 3, 2)
    eq(regs[5], 69, "disp idx r5 ext 120s")
    eq([regs[i] for i in (0, 1, 2, 3)],
       [sent[i] for i in (0, 1, 2, 3)], "disp r5 r0-r3 preserved")
    regs, sent = disp_idx(DISP_IDX_R0,
                          {8: struct_addr, 6: 0x66660000}, 0, 2)
    eq(regs[0], 69, "disp idx r0 ext")
    eq(regs[6], 0x66660000, "disp r0 r6 preserved")
    regs, sent = disp_idx(DISP_IDX_R4, {0: struct_addr}, 3, 5)
    eq(regs[4], 69, "disp idx r4 ext")
    eq(regs[0], struct_addr, "disp r4 entry r0 preserved")
    # non-ext / Bulb / switch off: stock byte load replayed
    h.model.values.update({0x204: -120, 0x20D: 0})
    regs, _ = disp_idx(DISP_IDX_R5, {7: struct_addr}, 3, 2)
    eq(regs[5], 2, "disp idx r5 stock 30s")
    regs, _ = disp_idx(DISP_IDX_R0, {8: struct_addr}, 0, 0xFE)
    eq(regs[0], 0xFFFFFFFE, "disp idx r0 stock sxtb(-2)")
    regs, _ = disp_idx(DISP_IDX_R4, {0: struct_addr}, 3, 0xFF)
    eq(regs[4], 0xFFFFFFFF, "disp idx r4 stock ldrsb(-1)")
    h.model.values.update({0x204: -240, 0x20D: 1})
    regs, _ = disp_idx(DISP_IDX_R5, {7: struct_addr}, 3, 1)
    eq(regs[5], 1, "disp idx Bulb stock")
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.set_enabled(0)               # immediate: not on ext tier
    h.model.values[0x204] = -240
    regs, _ = disp_idx(DISP_IDX_R5, {7: struct_addr}, 3, 2)
    eq(regs[5], 2, "disp idx switch off stock")
    h.set_enabled(1)

    # range hooks: boundary values 18/19, 66/67/76/77, -1
    def range_land(stub, reg, val):
        uc = h.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        for i in range(6):
            uc.reg_write(UC_ARM_REG_R0 + i, 0)
        uc.reg_write(UC_ARM_REG_R0 + reg, val & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        before = len(h.calls)
        uc.emu_start(stub | 1, SENTINEL, count=100000)
        land = [c for c in h.calls[before:]
                if c[1] == "range_landing"]
        eq(len(land), 1, "range wrapper lands stock branch")
        return h.landing, land[0][2]

    cases = [
        # cmp r4,#0x12 bls long
        (0, 4, [(18, 0x102F9EB2), (19, 0x102F9E98),
                (66, 0x102F9E98), (67, 0x102F9EB2),
                (76, 0x102F9EB2), (77, 0x102F9E98),
                (-1, 0x102F9E98)]),
        # cmp r1,#0x13 blo long
        (1, 1, [(18, 0x102F9ECC), (19, 0x102F9EC0),
                (66, 0x102F9EC0), (67, 0x102F9ECC),
                (76, 0x102F9ECC), (77, 0x102F9EC0),
                (-1, 0x102F9EC0)]),
        # cmp r4,#0x13 blt long (signed)
        (3, 4, [(18, 0x1041E766), (19, 0x1041E734),
                (66, 0x1041E734), (67, 0x1041E766),
                (76, 0x1041E766), (77, 0x1041E734),
                (-1, 0x1041E766)]),
    ]
    for stub_i, reg, vals in cases:
        for val, want in vals:
            land, _r0 = range_land(DISP_RANGE[stub_i], reg, val)
            eq(land, want,
               f"range hook{stub_i} val {val} landing")
    # adds r0,r4,#1 beq: ext -> mid landing, r0 = val+1 replayed
    for val, want in ((-1, 0x1041E584), (0, 0x1041E54A),
                      (66, 0x1041E54A), (67, 0x1041E554),
                      (76, 0x1041E554), (77, 0x1041E54A)):
        land, r0 = range_land(DISP_RANGE[2], 4, val)
        eq(land, want, f"range e546 val {val} landing")
        eq(r0, (val + 1) & 0xFFFFFFFF, f"range e546 r0 replay {val}")


def test_handler_ptp_preset_exif():
    h = Harness().setup_enabled()
    ev = SCRATCH + 0x400

    def dial_packet(special8=0, specialc=0, tv_byte=0xE2):
        data = bytearray(0x14)
        struct.pack_into("<I", data, 8, special8)
        struct.pack_into("<I", data, 0xC, specialc)
        data[0x10] = tv_byte & 0xFF
        h.uc.mem_write(ev, bytes(data))
        for i, v in ((4, 0x44440000), (5, 0x55550000),
                     (6, 0x66660000)):
            h.uc.reg_write(UC_ARM_REG_R0 + i, v)
        before = len(h.calls)
        ret = h.run(HANDLER_GUARD, ev)
        passes = [c for c in h.calls[before:]
                  if c[1] == "handler_pass"]
        return ret, passes

    # ext tier + ordinary 30" packet: swallowed, DSID kept
    h.model.values.update({0x204: -168, 0x20D: 0})
    ret, passes = dial_packet()
    eq((ret, len(passes)), (0, 0), "handler swallows 30s pkt on ext")
    eq(h.model.values[0x204], -168, "handler swallow keeps DSID")
    # Bulb/Time packets on ext swallowed too (they would write
    # 0x20d, tier reads 0, next 30" packet then clobbers DSID);
    # faster ordinary packet passes with stock entry replay
    for kw, what in (({"special8": 1}, "Bulb packet"),
                     ({"specialc": 1}, "Time packet")):
        ret, passes = dial_packet(**kw)
        eq((ret, len(passes)), (0, 0),
           f"handler swallows {what} on ext")
    _ret, passes = dial_packet(tv_byte=0xE8)
    eq(len(passes), 1, "handler passes 15s packet")
    eq(passes[0][2], STACK + 0xF000 - 0x1D8 - 16,
       "handler pass sp replay 15s")
    eq(passes[0][3], (0x44440000, 0x55550000, 0x66660000,
                      SENTINEL | 1),
       "handler pass saved r4/r5/r6/lr 15s")
    # non-ext: ordinary 30" packet passes; DSID ext alone (no
    # enabled gate) still swallows -- derivation may fail at
    # half-press while DSID ext proves extension active
    h.model.values[0x204] = -120
    _ret, passes = dial_packet()
    eq(len(passes), 1, "handler passes 30s pkt at 30s")
    h.set_enabled(0)               # immediate at 30s
    h.model.values[0x204] = -168
    ret, passes = dial_packet()
    eq((ret, len(passes)), (0, 0),
       "handler swallows 30s pkt DSID ext (no enabled gate)")

    # PTP guard: switch off rejects ext durations only
    for dur, want_pass in ((299999, True), (300000, True),
                           (300001, False),
                           (600000, False), (9000000, False),
                           (9000001, True), (1, True)):
        before = len(h.calls)
        ret = h.run(PTP_GUARD, dur, 0x1111, 0x2222)
        passes = [c for c in h.calls[before:]
                  if c[1] == "ptp_pass"]
        if want_pass:
            eq(len(passes), 1, f"PTP off pass {dur}")
            eq(passes[0][2], dur, f"PTP pass duration {dur}")
            eq(passes[0][3], STACK + 0xF000 - 40,
               f"PTP pass sp replay {dur}")
        else:
            eq((ret, len(passes)), (0x201C, 0),
               f"PTP off reject {dur} -> 0x201c")
    h.set_enabled(1)
    before = len(h.calls)
    h.run(PTP_GUARD, 600000)
    eq(len([c for c in h.calls[before:] if c[1] == "ptp_pass"]), 1,
       "PTP on pass ext duration")

    # preset: tier from RAM Tv 0xc24cd9c0 (not GetInfo);
    # any -120-equivalent pair {den, -5*den} on an ext
    # tier is rewritten to {24, tier Tv}; scaled ext and
    # stock/Bulb pairs untouched.  No entry counter
    # (clean release); sends prove entry.
    apex = SCRATCH + 0x500
    for ram_tv, state, pair, want, what in (
            (-168, 0, (24, -120), (24, -168),
             "preset race replaced"),
            (-168, 0, (24, -96), (24, -96),
             "preset other Tv untouched"),
            (-120, 0, (24, -120), (24, -120),
             "preset non-ext untouched"),
            (-240, 1, (24, -120), (24, -120),
             "preset Bulb untouched"),
            (-144, 0, (192, -960), (24, -144),
             "preset scaled -120 {192,-960} -> ext pair"),
            (-192, 0, (48, -240), (24, -192),
             "preset scaled -120 {48,-240} -> ext pair"),
            (-144, 0, (192, -1152), (192, -1152),
             "preset scaled ext pair untouched"),
            (-120, 0, (24, -120), (24, -120),
             "preset RAM stock tier untouched")):
        # model DSID ext throughout: RAM Tv alone decides
        h.model.values.update({0x204: -144, 0x20D: state})
        h.uc.mem_write(slow_tier_host.RAM_TV,
                       struct.pack("<i", ram_tv))
        h.uc.mem_write(slow_tier_host.RAM_20D,
                       struct.pack("<i", state))
        h.uc.mem_write(apex, struct.pack("<ii", *pair))
        before = len(h.calls)
        h.run(PRESET_WRAP, apex)
        sends = [c for c in h.calls[before:]
                 if c[1] == "preset_send"]
        eq(sends[-1][2], want, what)
    eq(h.apex_us(-1152, den=192), 60 * 1000000,
       "scaled preset pair -> cmd9 nominal 60s via apex")
    # handler swallows (4 above: 30s/Bulb/Time/ext-off)
    # and preset wraps record nothing (clean release)
    h.diag_spare_zero("handler/preset (no counters)")

    # EXIF ten tiers + stock pass
    ctx = SCRATCH + 0x600
    for i in range(10):
        h.model.values.update({0x204: TV24[i], 0x20D: 0})
        before = len(h.calls)
        h.run(EXIF_EXP, ctx, 0x777)
        ex = [c for c in h.calls[before:] if c[1] == "exif"]
        eq(ex[-1][2:], (2, 0x829A, (SECS[i], 1), 0x777),
           f"EXIF ExposureTime {SECS[i]}s")
        before = len(h.calls)
        h.run(EXIF_SRAT, ctx, 0x777)
        ex = [c for c in h.calls[before:] if c[1] == "exif"]
        eq(ex[-1][2:], (2, 0x9204, (TV24[i], 24), 0x777),
           f"EXIF ShutterSpeedValue {SECS[i]}s")
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.uc.mem_write(ctx + 0x168, struct.pack("<II", 30, 1))
    before = len(h.calls)
    h.run(EXIF_EXP, ctx, 0x777)
    stock = [c for c in h.calls[before:] if c[1] == "exif_stock"]
    eq(stock[-1][2:], ((30, 1), 0x777, ctx, 0x777),
       "EXIF stock pass exp")
    h.uc.mem_write(ctx + 0x17C, struct.pack("<ii", -120, 24))
    before = len(h.calls)
    h.run(EXIF_SRAT, ctx, 0x777)
    stock = [c for c in h.calls[before:] if c[1] == "exif_stock"]
    eq(stock[-1][2:], ((-120, 24), 0x777, ctx, 0x777),
       "EXIF stock pass srat")
    # current_tier all states
    for i in range(10):
        h.model.values.update({0x204: TV24[i], 0x20D: 0})
        eq(h.current_tier(), i + 1, f"current_tier {SECS[i]}s")
    h.model.values.update({0x204: -240, 0x20D: 2})
    eq(h.current_tier(), 0, "current_tier Time state 0")
    h.model.values.update({0x204: -116, 0x20D: 0})
    eq(h.current_tier(), 0, "current_tier 25s 0")
    h.diag_spare_zero("handler/ptp/preset/exif (no diag)")



# ------------------------------------------------- cap stock loop
def run_stock_loop(h, r2_flag=0, type_filter=0, r3=0,
                   current=-120, wrapper="new",
                   entries=None, src_hdr=None,
                   ctx_a4=0, ctx_b8=3):
    """Run the REAL DSID 0x204 rebuild loop segment
    0x10150922..0x101509b2 in unicorn.

    Object-cache semantics: arg0 is the DSID object; [arg0+0xc]
    is the boot-cached source header pointer (count read from
    it at loop tail), r8 = cached entries.  The descriptor in
    guest memory is NOT consulted by the loop.  Default
    cached header/entries = cave tables (static descriptor
    patch).  wrapper: "new" = image hook, "stock" = hook
    site restored to stock bytes (pure stock loop), "5e9" /
    "insert" / "dec" / "prev" / "973" = old wrapper
    bytes at CAP_BASE (red contrast).  Stack frame:
    sub-struct ptr at sp+0x80 with decoy-opposite fields
    (a4=1, b8=0), saved arg0 at sp+0x94, saved ctx at
    sp+0x98 carrying the gate fields.
    Returns built enum values.
    """
    uc = h.uc
    try:
        uc.mem_map(0xC2360000, 0x10000)
    except Exception:
        pass
    if src_hdr is None:
        src_hdr = SRC_HDR
    if entries is None:
        entries = SRC_ENTRIES
    arg0 = SCRATCH + 0x480
    if wrapper == "new":
        uc.mem_write(CAP_CODE, CAP_CHUNK)
    elif wrapper == "stock":
        uc.mem_write(0x1015093E, bytes.fromhex("08ebc605"))
    elif wrapper == "5e9":
        uc.mem_write(CAP_CODE, OLD_5E9_CAP)
    elif wrapper == "insert":
        uc.mem_write(CAP_CODE, OLD_INSERT_CAP)
    elif wrapper == "dec":
        uc.mem_write(CAP_CODE, OLD_DEC_CAP)
    elif wrapper == "prev":
        uc.mem_write(CAP_CODE, OLD_PREV_CAP)
    elif wrapper == "973":
        uc.mem_write(CAP_CODE, OLD_973_CAP)
    _cnt, _ent = struct.unpack("<II", uc.mem_read(src_hdr, 8))
    eq(_ent, entries, "cached source header entries ptr")
    ok(_cnt in (109, 119), "cached source header count")
    uc.mem_write(arg0, struct.pack("<I", 0x204))
    uc.mem_write(arg0 + 0xC, struct.pack("<I", src_hdr))
    ram_desc, values = 0xC18B7028, 0xC236BEBC
    uc.mem_write(ram_desc, bytes(0x20))
    uc.mem_write(values, bytes(512))
    sp = STACK + 0xF000
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.mem_write(sp + 0x60, struct.pack("<i", type_filter))
    uc.mem_write(sp + 0x94, struct.pack("<I", arg0))
    ctx = SCRATCH + 0x300
    sub = SCRATCH + 0x3C0  # past ctx (0xc0), no overlap
    uc.mem_write(ctx, bytes(0xC0))
    uc.mem_write(ctx + 0xA4, bytes([ctx_a4]))
    uc.mem_write(ctx + 0xB8, struct.pack("<I", ctx_b8))
    uc.mem_write(ctx + 0xAC, struct.pack("<I", sub))
    uc.mem_write(sub, bytes(0xC0))
    uc.mem_write(sub + 0xA4, bytes([1]))   # decoy
    uc.mem_write(sub + 0xB8, struct.pack("<I", 0))
    uc.mem_write(sp + 0x80, struct.pack("<I", sub))
    uc.mem_write(sp + 0x98, struct.pack("<I", ctx))
    for reg, val in ((0, current), (1, ram_desc), (2, r2_flag),
                     (3, r3), (5, 0xC18B6F28), (6, 0),
                     (8, entries)):
        uc.reg_write(UC_ARM_REG_R0 + reg, val & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
    h.cap_intercept = False
    try:
        uc.emu_start(0x10150922 | 1, 0x101509B2, count=100000)
    finally:
        h.cap_intercept = True
    count = h.u32(ram_desc + 0xC)
    return list(struct.unpack("<%di" % count,
                              uc.mem_read(values, 4 * count)))


def test_cap_stock_loop():
    stock0 = stock_filtered(0)
    eq((len(stock0), stock0[0]), (55, -120),
       "stock filtered filter0: 55 from -120")
    # pure-stock reference enum (hook removed), word-for-word
    href = Harness()
    ref = run_stock_loop(
        href, wrapper="stock",
        src_hdr=slow_tier_host.STOCK_SRC_HDR,
        entries=slow_tier_host.STOCK_SRC_ENTRIES)
    eq(ref, stock0, "pure stock loop enum == filtered model")

    # no module: enum byte-identical to stock filtered
    h = Harness(host_block=False)
    eq(run_stock_loop(h), ref,
       "no-module enum == stock filtered word-for-word")
    # switch off (module present, never enabled): stock
    h = Harness()
    eq(run_stock_loop(h), ref,
       "switch-off enum == stock filtered word-for-word")
    h.diag_spare_zero("cap loop switch off (no diag)")

    # switch on: ext prefix + stock filtered, count 65
    h = Harness().setup_enabled()
    enum = run_stock_loop(h)
    eq(enum, EXT_ASC + stock0,
       "on enum: -240..-144 + stock filtered")
    eq(len(enum), 65, "on enum count 65 (<=65, array 109)")
    h.diag_spare_zero("cap loop on (no diag)")
    # every class filter: ext prefix + that filter's stock
    for filt in (-1, 1, 2):
        enum = run_stock_loop(h, type_filter=filt)
        eq(enum, EXT_ASC + stock_filtered(filt),
           f"on enum filter {filt}: ext + stock filtered")
        ok(len(enum) <= 65, f"on enum filter {filt} count <=65")
    # ctx reject (r3!=0, video ctx): stock word-for-word
    eq(run_stock_loop(h, r3=1), ref,
       "ctx r3!=0 enum == stock filtered word-for-word")
    # identity mismatch: same cave pairs at a scratch
    # address, cached header points there (derivation
    # copy) -> NO identity gate, ext still appends with
    # truncation bypass (r2=1 current ext: full enum)
    scratch_hdr, scratch_ent = SCRATCH + 0x800, SCRATCH + 0x810
    h.uc.mem_write(scratch_hdr,
                   struct.pack("<II", 119, scratch_ent))
    h.uc.mem_write(scratch_ent, eg_bytes(SRC_ENTRIES, 119 * 8))
    eq(run_stock_loop(h, entries=scratch_ent,
                      src_hdr=scratch_hdr, r2_flag=1,
                      current=-144), EXT_ASC + stock0,
       "identity mismatch still inserts ext (WL parity)")
    h.diag_spare_zero("cap loop identity mismatch (no diag)")
    # object cache: mutate descriptor source pointer in guest
    # memory (5e9 publish) -- loop still uses cached header,
    # enum unchanged; descriptor write is ineffective.
    h.uc.mem_write(DESC_SRC_PTR, struct.pack("<I", scratch_hdr))
    eq(run_stock_loop(h), EXT_ASC + stock0,
       "descriptor publish ineffective (object cache)")
    h.uc.mem_write(DESC_SRC_PTR, struct.pack("<I", SRC_HDR))
    # exit-at-current (r2=1): stock truncates at current;
    # insert prefix preserved, stock part identical to stock
    eq(run_stock_loop(href, r2_flag=1, wrapper="stock",
                      src_hdr=slow_tier_host.STOCK_SRC_HDR,
                      entries=slow_tier_host.STOCK_SRC_ENTRIES),
       [-120], "stock r2=1 current -120: enum [-120]")
    eq(run_stock_loop(h, r2_flag=1), EXT_ASC + [-120],
       "on r2=1 current -120: ext + [-120]")
    # r2=1 current ext: ctx wrapper appends ext pairs
    # bypassing stock truncation, full enum survives
    eq(run_stock_loop(h, r2_flag=1, current=-240),
       EXT_ASC + stock0,
       "on r2=1 current -240: ext bypass, full enum 65")
    eq(run_stock_loop(h, r2_flag=1, current=-144),
       EXT_ASC + stock0,
       "on r2=1 current -144: ext bypass, full enum 65")
    # ctx mismatch: stock enum even when on
    eq(run_stock_loop(h, ctx_a4=1), ref,
       "on ctx +0xa4!=0 enum == stock filtered")
    eq(run_stock_loop(h, ctx_b8=0), ref,
       "on ctx +0xb8!=3 enum == stock filtered")
    h.diag_spare_zero("cap loop ctx mismatch (no diag)")
    # page meta clobbered: stable word keeps ext in enum
    h.unpublish_block()
    eq(run_stock_loop(h), EXT_ASC + stock0,
       "on page-meta clobbered enum ext+stock (stable)")
    h.publish_block()
    # switch off + current ext + r2=1: ext filtered, no
    # early exit, stock enum complete (clamp to stock)
    h_off = Harness()
    eq(run_stock_loop(h_off, r2_flag=1, current=-240), ref,
       "off r2=1 current -240: ext filtered, stock enum")
    # matcher + step tie-in with the real loop enum (filter0):
    # sync at 30", step slower to 60", faster back to 30"
    h.model.enum_query = EXT_ASC + stock0
    h.model.enum_valid = list(h.model.enum_query)
    h.model.enum_dirty = False
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.run(SYNC_FN, 0, 0)
    eq(h.u32(INDEX_PHOTO), 13, "index at 30s before step")
    items = h.list_items(HOST_BLOCK + ST_LIST, 122)
    eq([it[3] for it in items[3:13]], [1] * 10,
       "matcher enables ext items (loop enum)")
    eq(items[13][3], 1, "matcher enables 30s item")
    h.step(-1)
    eq(h.model.values[0x204], -144, "step 13->12 DSID -144")
    eq(h.u32(INDEX_PHOTO), 12, "index at 60s after step")
    h.step(1)
    eq(h.model.values[0x204], -120, "step 12->13 back to 30s")
    eq(h.model.rejected, [], "no rejected DSID write in loop test")

    # red对照 1: 5e9 wrapper on the STOCK source, switch
    # off / no module: first 10 stock pairs skipped ->
    # count 50 from -80, -120..-88 gone (dial max 10")
    for what, hh in (("switch off", Harness()),
                     ("no module", Harness(host_block=False))):
        enum = run_stock_loop(
            hh, wrapper="5e9",
            src_hdr=slow_tier_host.STOCK_SRC_HDR,
            entries=slow_tier_host.STOCK_SRC_ENTRIES)
        eq(len(enum), 50, f"red-on-5e9 {what} enum count 50")
        eq(enum[0], -80, f"red-on-5e9 {what} enum head -80")
        eq([v for v in (-120, -112, -104, -96, -88)
            if v in enum], [],
           f"red-on-5e9 {what} missing -120..-88")
        ok(enum != ref, f"red-on-5e9 {what} enum != stock")
    # red对照 2: previous insert wrapper (4d4457bf) on the
    # NEW ext-first source: identity gate (r8 == stock
    # entries) blocks insertion, but it also never filters
    # -- switch off, ext pairs leak into the enum
    h_ins = Harness()
    enum = run_stock_loop(h_ins, wrapper="insert")
    eq(enum, EXT_ASC + stock0,
       "red-on-insert off: ext leaks into enum")
    ok(enum != ref, "red-on-insert off enum != stock")
    # red对照 3: dec9018d wrapper -- ctx mismatch leaks
    # ext, ext current truncates, page-meta failure drops
    # ext (get_enabled derivation at cap time)
    h_dec = Harness().setup_enabled()
    eq(run_stock_loop(h_dec, wrapper="dec", ctx_b8=0),
       EXT_ASC + stock0,
       "red-on-dec ctx mismatch: ext leaks (no ctx check)")
    eq(run_stock_loop(h_dec, wrapper="dec", r2_flag=1,
                      current=-240), [-240],
       "red-on-dec current -240: enum truncates [-240]")
    h_dec.unpublish_block()
    eq(run_stock_loop(h_dec, wrapper="dec"), ref,
       "red-on-dec page-meta clobbered: ext dropped")
    h_dec.publish_block()
    # red contrast 4: 973dc6c2 wrapper reads sub-struct
    # slot ([sp,#0x94]) -- decoy sub fields reject, enum
    # stock min -120; new wrapper reads saved ctx
    # ([sp,#0xac], WL slot) and passes ext.  Same frame.
    h_973 = Harness().setup_enabled()
    eq(run_stock_loop(h_973, wrapper="973"), ref,
       "red-on-973 sub-slot: ext rejected, enum stock")
    # red contrast 5: identity mismatch + r2 truncation:
    # 973 identity gate passes pairs to stock body, exit-
    # at-current truncates enum at -144; new wrapper has
    # no identity gate, appends ext bypassing truncation
    scratch_hdr, scratch_ent = SCRATCH + 0x800, SCRATCH + 0x810
    h_973.uc.mem_write(scratch_hdr,
                       struct.pack("<II", 119, scratch_ent))
    h_973.uc.mem_write(scratch_ent,
                       eg_bytes(SRC_ENTRIES, 119 * 8))
    eq(run_stock_loop(h_973, wrapper="973",
                      entries=scratch_ent, src_hdr=scratch_hdr,
                      r2_flag=1, current=-144),
       EXT_ASC, "red-on-973 identity: enum truncates at -144")
    # fresh harness: unicorn JIT caches cap bytes per uc
    h_new = Harness().setup_enabled()
    eq(run_stock_loop(h_new, wrapper="new"),
       EXT_ASC + stock0,
       "green-on-new ctx-slot: ext + stock filtered")
    h_new.uc.mem_write(scratch_hdr,
                       struct.pack("<II", 119, scratch_ent))
    h_new.uc.mem_write(scratch_ent,
                       eg_bytes(SRC_ENTRIES, 119 * 8))
    eq(run_stock_loop(h_new, wrapper="new",
                      entries=scratch_ent, src_hdr=scratch_hdr,
                      r2_flag=1, current=-144),
       EXT_ASC + stock0,
       "green-on-new identity mismatch: full enum 65")
    print("red-on-973[973dc6c2]: sub-struct slot rejects "
          "ext (enum stock, min -120) and identity gate "
          "truncates mismatch enum at -144; new ctx-slot "
          "no-identity wrapper passes ext10 + stock55 = 65")
    print("red-on-dec[dec9018d]: ctx leak + truncation + "
          "derivation drop; new ctx wrapper fixes all "
          "three in loop test")
    print("red-on-5e9[skip-first-10/stock-source]: off/no-"
          "module enum count50 head=-80 missing -120..-88; "
          "red-on-insert[new-source]: off enum ext+stock "
          "count65 (ext leak, no filter); new filter "
          "wrapper off/no-module enum == stock filtered 55 "
          "from -120, on = ext10 + stock55 = 65")


def test_init_order():
    # block unpublished: +0x24 fallback path (pre-finalize)
    h = Harness(host_block=False)
    h.uc.mem_write(HOST_BLOCK, struct.pack("<I", HOST_MAGIC))
    h.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", HOST_BLOCK))
    h.uc.mem_write(OWN_PAGE + 0x28, struct.pack("<I", 0))
    eq(h.set_enabled(1), 1, "INIT set_enabled(1) pre-finalize")
    eq(h.getter(), (HOST_BLOCK + ST_LIST, 122),
       "getter 122 pre-finalize")
    kind, cnt, _vals = h.run_cap(0)
    eq((kind, cnt), ("skip", 1), "cap ext append pre-finalize")
    h.diag_spare_zero("cap pre-finalize (no diag)")
    # finalize: own-page meta published (+0x28 - 0x9c0 = block)
    h.uc.mem_write(OWN_PAGE + 0x28,
                   struct.pack("<I", HOST_BLOCK + OWN_META_OFF))
    eq(h.get_enabled(), 1, "enabled survives finalize")
    eq(h.getter(), (HOST_BLOCK + ST_LIST, 122),
       "getter 122 after finalize")
    kind, _cnt, _vals = h.run_cap(0)
    eq(kind, "skip", "cap ext append after finalize")
    # page meta clobbered: stable word still gates cap on
    h.unpublish_block()
    kind, cnt, _vals = h.run_cap(0)
    eq((kind, cnt), ("skip", 1),
       "cap ext append with page meta clobbered (stable)")
    h.publish_block()
    h.step(-1)
    eq(h.model.values[0x204], -144,
       "dial step to 60s after finalize")
    # no block at all: cap filter path must not crash
    h2 = Harness(host_block=False)
    kind, cnt, _vals = h2.run_cap(0)
    eq((kind, cnt), ("skip", 0),
       "cap no block: ext filtered, no crash")
    h2.diag_spare_zero("cap no block (no diag)")


def test_clean_release_no_diag():
    """Exp stub + batch_wrap/handler/preset functional
    paths formerly covered via diag records (snapshot /
    trace ring / counters), now asserted directly with
    the former diag storage staying zero."""
    # exp stub: every event tail-calls sound_exp_event
    # unchanged, no snapshot/seq written, block or not
    h = Harness().setup_enabled()
    for ev in (6, 7, 6, 15):
        before = len(h.calls)
        h.run(diag_layout.EXP_SNAPSHOT_FRAG, ev)
        eq([c[1:] for c in h.calls[before:]
            if c[1] == "sound_exp_event"],
           [("sound_exp_event", ev)],
           f"exp stub tail-calls sound ev{ev}")
    h.diag_spare_zero("exp stub events (no snapshot)")
    h2 = Harness(host_block=False)
    before = len(h2.calls)
    h2.run(diag_layout.EXP_SNAPSHOT_FRAG, 6)
    eq([c[2] for c in h2.calls[before:]
        if c[1] == "sound_exp_event"], [6],
       "no block exp stub passes to sound")
    h2.diag_spare_zero("exp stub no block (no snapshot)")

    # handler: 30" packet swallowed on ext, faster packet
    # passes to stock handler entry; nothing recorded
    pkt = SCRATCH + 0x980
    h.model.values.update({0x204: -144, 0x20D: 0})
    h.uc.mem_write(pkt, struct.pack("<5i", 0, 0, 0, 0, -30))
    before = len(h.calls)
    eq(h.run(HANDLER_GUARD, pkt), 0, "handler swallows 30s pkt")
    eq(len([c for c in h.calls[before:]
            if c[1] == "handler_pass"]), 0,
       "handler swallow: no stock pass")
    h.uc.mem_write(pkt, struct.pack("<5i", 0, 0, 0, 0, -20))
    before = len(h.calls)
    h.run(HANDLER_GUARD, pkt)
    eq(len([c for c in h.calls[before:]
            if c[1] == "handler_pass"]), 1,
       "handler passes faster packet")
    h.diag_spare_zero("handler swallow/pass (no counters)")

    # batch_wrap: photo batch into ext tier writes DSID
    # then shoulder-notifies once; stock->stock and
    # non-photo batches write without notify; no record
    ids, vals = SCRATCH + 0x900, SCRATCH + 0x940
    h.model.enum_query = EXT_ASC + STOCK_TV
    h.model.enum_valid = list(h.model.enum_query)
    h.model.enum_dirty = False
    h.model.values.update({0x204: -120, 0x20D: 0})
    h.uc.mem_write(ids, struct.pack("<2i", 0x204, 0x20D))
    h.uc.mem_write(vals, struct.pack("<2i", -144, 0))
    before = len(h.calls)
    eq(h.run(slow_dial_host.BATCH_WRAP, ids, vals, 2), 0,
       "batch_wrap returns stock batch result")
    calls = h.calls[before:]
    eq([c[2] for c in calls if c[1] == "dsid_batch"],
       [((0x204, -144), (0x20D, 0))],
       "batch_wrap writes photo batch")
    eq(h.model.values[0x204], -144, "batch_wrap DSID -144")
    eq(notify_count(calls), 1,
       "batch_wrap shoulder notify into ext tier")
    h.uc.mem_write(vals, struct.pack("<2i", -120, 0))
    h.model.values[0x204] = -120
    before = len(h.calls)
    h.run(slow_dial_host.BATCH_WRAP, ids, vals, 2)
    eq(notify_count(h.calls[before:]), 0,
       "batch_wrap stock->stock: no notify")
    h.uc.mem_write(ids, struct.pack("<i", 0x111))
    h.uc.mem_write(vals, struct.pack("<i", 7))
    before = len(h.calls)
    h.run(slow_dial_host.BATCH_WRAP, ids, vals, 1)
    calls = h.calls[before:]
    eq([c[2] for c in calls if c[1] == "dsid_batch"],
       [((0x111, 7),)], "batch_wrap non-photo batch writes")
    eq(notify_count(calls), 0,
       "batch_wrap non-photo: no notify")
    h.diag_spare_zero("batch_wrap (no diag record)")

    # preset with page meta clobbered: RAM-Tv tier still
    # rewrites the -120 pair and sends; nothing recorded
    apex = SCRATCH + 0x9C0
    h.uc.mem_write(apex, struct.pack("<ii", 24, -120))
    h.model.values.update({0x204: -144, 0x20D: 0})
    h.uc.mem_write(slow_tier_host.RAM_TV,
                   struct.pack("<i", -144))
    h.uc.mem_write(slow_tier_host.RAM_20D,
                   struct.pack("<i", 0))
    h.unpublish_block()
    before = len(h.calls)
    h.run(PRESET_WRAP, apex)
    h.publish_block()
    sends = [c for c in h.calls[before:]
             if c[1] == "preset_send"]
    eq(sends[-1][2], (24, -144),
       "preset meta clobbered sends ext pair")
    h.diag_spare_zero("preset meta clobbered (no record)")

    # stable word zeroed (module state lost): re-enable
    # restores it; spare alias words stay zero
    h.unpublish_block()
    h.uc.mem_write(diag_layout.STABLE_ALIAS, bytes(12))
    h.publish_block()
    eq(h.set_enabled(1), 1, "re-enable restores stable word")
    eq(h.stable()[0], diag_layout.STABLE_MAGIC | 1,
       "stable word restored")
    eq(h.stable()[1], HOST_BLOCK, "stable block ptr restored")
    h.diag_spare_zero("stable restore (no diag)")


def test_clamp_and_pair():
    """Derivation clamp hook + Tv->code pair table.

    Hook level: real EG code at CLAMP_HOOK with the stock
    fn frame regs (r4 result, r5 bound, r6 obj, r7 input);
    stops at the +4/+6 resumes.  Fn level: stock
    0x100dad28(obj, -1152) with the sub-check mocked to
    0, bound [obj+0x2a0] = -960 -- hit returns -1152 and
    tail-writes {192,-1152}; switch off returns -960 /
    {192,-960} (the 793bb35f camera symptom, red/green).
    Pair level: stock linear search 0x10303478 over the
    E-cave copy finds ext Tv -> code; over the stock
    table at count 119 it does not (overread, red)."""
    h = Harness().setup_enabled()
    obj = SCRATCH + 0x400

    def setup(tv=-144, bound=-960, obj0=3, inp=None,
              stable=diag_layout.STABLE_MAGIC | 1,
              mode_word=3, mode_b1=0, mode_b2=0, ram20d=0):
        h.uc.mem_write(obj, bytes([obj0]) + bytes(0x4A0))
        h.uc.mem_write(slow_tier_host.RAM_TV,
                       struct.pack("<i", tv))
        h.uc.mem_write(slow_tier_host.RAM_20D,
                       struct.pack("<i", ram20d))
        h.uc.mem_write(diag_layout.STABLE_ALIAS,
                       struct.pack("<I", stable))
        h.uc.mem_write(slow_tier_host.CLAMP_MODE_WORD,
                       struct.pack("<i", mode_word))
        h.uc.mem_write(slow_tier_host.CLAMP_MODE_BYTE1,
                       bytes([mode_b1]))
        h.uc.mem_write(slow_tier_host.CLAMP_MODE_BYTE2,
                       bytes([mode_b2]))
        return (tv << 3) if inp is None else inp

    def run_hook(inp, bound=-960):
        uc = h.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        for i, v in enumerate((0x11111111, 0x22222222,
                               0x33333333, 0x44444444)):
            uc.reg_write(UC_ARM_REG_R0 + i, v)
        uc.reg_write(UC_ARM_REG_R0 + 4, inp & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R0 + 5, bound & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R0 + 6, obj)
        uc.reg_write(UC_ARM_REG_R0 + 7, inp & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R0 + 8, 0x55555555)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        h.landing = None
        n0 = len(h.calls)
        uc.emu_start(slow_tier_host.CLAMP_HOOK | 1,
                     SENTINEL, count=100000)
        stops = [c for c in h.calls[n0:]
                 if c[1] == "clamp_resume"]
        eq(len(stops), 1, "clamp resume x1")
        _t, _n, regs, sp, lr = stops[0]
        eq(sp, STACK + 0xF000, "clamp sp balanced")
        eq(lr, SENTINEL | 1, "clamp lr preserved")
        eq(regs[4], inp & 0xFFFFFFFF, "clamp r4 preserved")
        eq(regs[6], obj, "clamp r6 preserved")
        eq(regs[7], inp & 0xFFFFFFFF, "clamp r7 preserved")
        eq(regs[8], 0x55555555, "clamp r8 preserved")
        r5 = regs[5] - (1 << 32) if regs[5] >> 31 else regs[5]
        return h.landing, r5

    # hit: every ext tier loosens bound -960 to Tv192
    for tv in TV24:
        inp = setup(tv=tv)
        landing, r5 = run_hook(inp)
        eq((landing, r5), (0x100DAD6C, inp),
           f"clamp hit tv {tv}")
    h.diag_spare_zero("clamp hits (no counter)")
    # misses: bound/input/obj/switch/mode/20d/stock Tv
    for kw, what in (
            (dict(bound=-961), "bound -961"),
            (dict(bound=-959), "bound -959"),
            (dict(obj0=2), "obj != 3"),
            (dict(inp=-1152 + 8), "input != RAM Tv<<3"),
            (dict(tv=-120), "stock Tv -120"),
            (dict(stable=diag_layout.STABLE_MAGIC),
             "switch off"),
            (dict(stable=0), "no module"),
            (dict(ram20d=1), "0x20d != 0"),
            (dict(mode_word=2), "mode word != 3"),
            (dict(mode_b1=1), "mode byte1 != 0"),
            (dict(mode_b2=1), "mode byte2 != 0")):
        bound = kw.pop("bound", -960)
        inp = setup(**kw)
        landing, r5 = run_hook(inp, bound=bound)
        eq(r5, bound, f"clamp miss {what}: bound kept")
        eq(landing, 0x100DAD6A if inp < bound
           else 0x100DAD6C, f"clamp miss {what}: resume")
    h.diag_spare_zero("clamp misses (no counter)")

    # fn level: stock derivation fn, bound -960 at +0x2a0
    def run_fn(stable):
        setup(tv=-144, stable=stable)
        h.uc.mem_write(obj + 0x298,
                       struct.pack("<i", -1152))
        h.uc.mem_write(obj + 0x2A0,
                       struct.pack("<i", -960))
        h.uc.mem_write(obj + 0x48C, struct.pack("<i", 0))
        h.uc.mem_write(0xC1881384, bytes(8))
        h.clamp_intercept = False
        try:
            ret = h.run(0x100DAD28, obj, -1152)
        finally:
            h.clamp_intercept = True
        ret -= (1 << 32) if ret >> 31 else 0
        glob = struct.unpack(
            "<hxxi", bytes(h.uc.mem_read(0xC1881384, 8)))
        return ret, glob

    eq(run_fn(diag_layout.STABLE_MAGIC | 1),
       (-1152, (192, -1152)),
       "derivation fn hit: -1152, global {192,-1152}")
    eq(run_fn(diag_layout.STABLE_MAGIC),
       (-960, (192, -960)),
       "derivation fn switch off: -960, global {192,-960}")

    # pair lookup: stock linear search over E-cave copy
    out = SCRATCH + 0x800
    for i, tv in enumerate(TV24):
        h.uc.mem_write(out, struct.pack("<i", 0x7FFFFFFF))
        eq(h.run(0x10303478, slow_tier_host.PAIR_TAB, 119,
                 tv, out), 1, f"pair lookup hit tv {tv}")
        eq(h.i32(out), slow_tier_host.EXT_PAIR_CODES[i],
           f"pair lookup code tv {tv}")
    for tv, code in ((-120, 2), (312, 66)):
        eq(h.run(0x10303478, slow_tier_host.PAIR_TAB, 119,
                 tv, out), 1, f"pair lookup stock tv {tv}")
        eq(h.i32(out), code, f"pair lookup stock code {tv}")
    eq(h.run(0x10303478, slow_tier_host.STOCK_PAIR_TAB,
             119, -144, out), 0,
       "pair lookup stock table count119 misses ext (red)")


def test_alias_ledger_and_event_wrap():
    """2026-12-19 freeze regression.  Pixel v18 put the 60B
    event-bus wrapper at EG 0x1002f4c0 -- the physical
    backing of the stable alias window 0xcc42f4c0 -- so
    switching extended exposure on (any mode, any tier)
    overwrote the wrapper head with magic|enabled + block
    pointer, the EXIF pair buffer landed in its body, and
    the next input event executed garbage.  The wrapper now
    lives in the B cave; build_loader's alias ledger fails
    the build on any such overlap.  Here: ledger vs manifest
    and image, then with the alias mapped as the SAME bytes
    as the EG backing (Harness mirror) switch slow on, run
    the EXIF wrapper on an ext tier, and prove the event
    wrapper is byte-identical and still eats through a
    slot-1 handler.  Simulation only; the camera test is
    switch-on + dial + exposure."""
    want = [(diag_layout.STABLE_ALIAS,
             diag_layout.STABLE_ALIAS_SIZE),
            (diag_layout.TRIG_ALIAS,
             diag_layout.TRIG_ALIAS_END
             - diag_layout.TRIG_ALIAS_EG),
            (input_host.TABLE,
             input_host.END - input_host.TABLE_EG)]
    got = [(int(w["alias"], 16), w["size"])
           for w in MANIFEST["alias_windows"]]
    eq(got, want, "manifest alias ledger = stable/trig/table")
    wins = []
    for w in MANIFEST["alias_windows"]:
        lo = int(w["eg"], 16)
        eq(lo, diag_layout.alias_eg(int(w["alias"], 16)),
           f"alias {w['name']} EG conversion")
        eq(eg_bytes(lo, w["size"]), bytes(w["size"]),
           f"alias {w['name']} zero in EG")
        wins.append((lo, lo + w["size"], w["name"]))
    ev = input_host.assemble_event(_KS)
    claimed = [(input_host.EVENT_WRAP,
                input_host.EVENT_WRAP + len(ev), "event wrap"),
               (input_host.PAIR_WRAP, input_host.PAIR_WRAP_END,
                "pair/cap wraps"),
               (input_host.BASE, input_host.TABLE_EG,
                "input host code"),
               (diag_layout.TIER_OF_TV,
                diag_layout.CAP_HEADERS_FRAG, "tier_of_tv")]
    for lo, hi, name in wins:
        for a1, a2, label in wins + claimed:
            if (a1, a2, label) == (lo, hi, name):
                continue
            ok(hi <= a1 or lo >= a2,
               f"alias {name} disjoint from {label}")
    eq(input_host.EVENT_WRAP, 0x10D32850,
       "event wrap in B cave retired EXIF tables area")
    eq(input_host.EVENT_WRAP_END, diag_layout.STABLE_WRITE,
       "event wrap gap ends at stable_write")
    eq(eg_bytes(input_host.EVENT_HOOK, 4),
       input_host.bw_patch(_KS, input_host.EVENT_HOOK,
                           input_host.EVENT_WRAP),
       "event hook b.w -> B-cave wrapper")

    h = Harness()
    before = bytes(h.uc.mem_read(input_host.EVENT_WRAP, len(ev)))
    eq(before, ev, "event wrapper bytes at boot")
    h.setup_enabled()
    eq(h.stable()[0], diag_layout.STABLE_MAGIC | 1,
       "slow on: stable word written")
    # the alias write IS an EG-backing write (mirror): the
    # old wrapper head at 0x1002f4c0 now holds the magic --
    # exactly the corruption that froze the camera
    eq(h.u32(diag_layout.STABLE_ALIAS_EG),
       diag_layout.STABLE_MAGIC | 1,
       "alias write lands on EG backing 0x1002f4c0")
    h.model.values.update({0x204: TV24[0], 0x20D: 0})
    h.run(EXIF_EXP, SCRATCH + 0x600, 0x777)
    eq(struct.unpack("<II", h.uc.mem_read(
        diag_layout.STABLE_ALIAS_EG + 16, 8)), (SECS[0], 1),
       "EXIF pair buffer on EG backing +16")
    eq(bytes(h.uc.mem_read(input_host.EVENT_WRAP, len(ev))),
       before, "event wrapper unchanged after slow on + EXIF")
    for addr, code, label in (
            (input_host.PAIR_WRAP,
             input_host.assemble_pair(_KS)[0], "pair"),
            (input_host.CAP_WRAP,
             input_host.assemble_cap(_KS), "cap")):
        eq(bytes(h.uc.mem_read(addr, len(code))), code,
           f"{label} wrapper unchanged after slow on")
    # wrapper still alive: slot-1 handler that eats, full
    # down (0x17, id 0x200) and up (0x19) both eaten
    stub = SCRATCH + 0x900
    code, _ = _KS.asm("movs r0, #1\nbx lr\n", addr=stub)
    h.uc.mem_write(stub, bytes(code))
    h.uc.mem_write(input_host.TABLE + 8,
                   struct.pack("<II", stub | 1, 0))
    idbuf = SCRATCH + 0x920
    h.uc.mem_write(idbuf, struct.pack("<I", 0x200))
    eq(h.run(input_host.EVENT_WRAP, 0x17, idbuf), 1,
       "event down eaten after slow on")
    eq(h.run(input_host.EVENT_WRAP, 0x19, 0), 1,
       "event up eaten after slow on")
    h.set_enabled(0)
    eq(bytes(h.uc.mem_read(input_host.EVENT_WRAP, len(ev))),
       before, "event wrapper unchanged after slow off")


def main():
    test_static()
    test_alias_ledger_and_event_wrap()
    test_build_getter()
    test_cap_and_enum()
    test_cap_stock_loop()
    test_init_order()
    test_end_to_end()
    test_boundary_multistep_video_gate()
    test_subscriber_and_timing()
    test_red_on_old()
    test_off_reset_and_timer()
    test_apex()
    test_display()
    test_handler_ptp_preset_exif()
    test_clean_release_no_diag()
    test_clamp_and_pair()
    print(f"slow-shutter tier host unicorn: ALL PASS "
          f"({CHECKS} checks)")


if __name__ == "__main__":
    main()
