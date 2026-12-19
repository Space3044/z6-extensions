#!/usr/bin/env python3
"""Unicorn test of the top-LCD host power latch + SLOW countdown.

Runs real code from loader-eg.bin (current resident: toplcd host
in B cave, build / exposure / safety #15 / safety2 #16 / consumer
hook sites) and the real SLOW.PATCH TAIL (menu row + countdown).
Stock services are mocked and recorded:

  * stock shutter-field build body 0x1053b096 -- injectable field
    (mode/type/digits/dot/dirty) the stock build would produce;
  * stock safety state-apply 0x1017aee8, busy-bit set/clear;
  * sound host exp_event 0x10d4980a (records event, no audio);
  * slow current_tier 0x1002f10c (injectable tier 0..10; the
    tier-seconds table lives in the toplcd host), plus the slow
    register/set_enabled/get_enabled entries and menu_register,
    isolated so this file tests toplcd + the SLOW tail only;
  * timer start/stop with stock slot semantics: start on an
    active slot returns 0 and does not overwrite it; the
    dispatcher clears the slot before invoking the callback, so
    the callback can re-arm itself;
  * monotonic clock, GetInfoData (DSID), malloc.

Companion final-SENT-frame model (test-harness-design.md 3.2,
toplcd-latch-design.md 5): EVENT_SET 0x103d427e is notify only --
it records a wakeup and never snapshots or sends a frame.  A
frame reaches the companion MCU only when MGR_SEND 0x103d4374 is
called; the snapshot is DISPLAY_STATE +5..+13 at that instant.
Companion.lit is the last SENT frame, i.e. what the shoulder
display actually shows.  Manager gate words and an EXMCU queue
full / companion power-off drop are injectable.  In particular
the old post-shutdown assertion is inverted: after a hidden
(shutdown) build the hidden frame MUST be SENT -- sending
nothing would leave the last lit countdown frame on the
companion.  Simulator only: real final-frame timing on camera
is not proven here.
"""
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE))
from test_paths import BUILD, PKGS  # noqa: E402
EG = (BUILD / "loader-eg.bin").read_bytes()
MAN = json.loads((BUILD / "loader-manifest.json").read_text())
# resident is manifest-relative (changes per cave edit)
TOP = MAN["toplcd"]
assert "apply_mark" not in TOP, "apply_mark retired"
ACQUIRE = int(TOP["acquire"], 16)
RELEASE = int(TOP["release"], 16)
SET_DIGITS = int(TOP["set_digits"], 16)
REFRESH = int(TOP["refresh"], 16)
EXP_REGISTER = int(TOP["exp_register"], 16)
SAFETY2_WRAP = int(TOP["safety2_wrap"], 16)
BUILD_SITE = int(TOP["build_hook"], 16)
EXP_START_SITE = int(TOP["exp_start_hook"], 16)
EXP_END_SITE = int(TOP["exp_end_hook"], 16)
SAFETY_SITE = int(TOP["safety_hook"], 16)
SAFETY2_SITE = int(TOP["safety2_hook"], 16)
CONSUMER_SITE = int(TOP["consumer_hook"], 16)
CONSUMER_RESUME = 0x1042D542
DISPLAY = int(TOP["display_state"], 16)
assert SAFETY2_WRAP == ACQUIRE + 40
assert SAFETY2_SITE == 0x100F511A
SLOW = MAN["slow_shutter"]
CURRENT_TIER = int(SLOW["current_tier"], 16)
assert CURRENT_TIER == 0x1002F10C
SET_ENABLED = int(SLOW["set_enabled"], 16)
GET_ENABLED = int(SLOW["get_enabled"], 16)
GETTER = int(SLOW["getter"], 16)
MENU_REGISTER = int(MAN["menu_host"]["register"], 16)
MENU_REGISTER_SUB = int(MAN["menu_host"]["register_sub"], 16)

MGR_SEND = 0x103D4374
EVENT_SET = 0x103D427E
MGR_OBJ = 0xC2521A14
MGR_BASE = 0xC18FB0FC
OWN_PAGE = 0xC18335A4
HOST_BLOCK = 0xC4000000           # menu host block (heap)
TOP_STATE = HOST_BLOCK + 0x1080   # toplcd state in spare tail
# toplcd state offsets (toplcd_host.py)
ST_OWNER, ST_VALID_DOT, ST_LAST_CTX = 4, 12, 16
ST_DIRTY, ST_FORCE, ST_LATCH = 44, 48, 56
STOCK_BUILD_BODY = 0x1053B096     # after stock push.w, replayed
STOCK_SAFETY = 0x1017AEE8
SET_BUSY, CLEAR_BUSY = 0x1010EFD4, 0x1010EFE8
SOUND_EXP_EVENT = 0x10D4980A
EXMCU_SEND = 0x10058FB4
MALLOC = 0x10164A44
TIMER_START, TIMER_STOP, CLOCK = 0x10408ED8, 0x10408F12, 0x101F6EB2
TIMER_SLOT = 0xC200D7F0
GETINFO = 0x10164BFA
F_OPEN, F_CLOSE, F_WRITE = 0x1027DB32, 0x1027DB5C, 0x1027DBD8
F_READ = 0x1027DBA8
SLOW_CFG_PATH = "A:\\Z6\\SLOW.CFG"
STACK, SENTINEL, HEAP = 0x50000000, 0x70000000, 0xC4000000
TAIL_BASE = 0x20000000
SECS = [60, 90, 120, 180, 240, 300, 480, 600, 720, 900]
TOTAL_MS = [sec * 1000 for sec in SECS]   # nominal (apex hooks)
STOCK30 = [0xFF, 3, 0, 11]
HIDDEN_DIGITS = [0xFF, 0xFF, 0xFF, 0xFF]

CHECKS = 0


def eq(got, want, what):
    global CHECKS
    CHECKS += 1
    assert got == want, f"{what}: got {got!r} want {want!r}"


def packed(digits):
    return sum(d << (8 * i) for i, d in enumerate(digits))


def secs_digits(sec):
    s = str(sec)
    return [0xFF] * (3 - len(s)) + [int(c) for c in s] + [11]


def parse_field(b):
    return {"adj5": b[0], "adj6": b[1], "mode": b[2], "type": b[3],
            "digits": list(b[4:8]), "dot": b[8]}


class Companion:
    """Companion MCU: lit == last frame actually SENT to it."""

    def __init__(self):
        self.sent = []        # (seq, t_ms, field dict)
        self.dropped = []     # (t_ms, field, reason)
        self.lit = None
        self.powered = True
        self.queue_full = False   # injectable EXMCU queue drop
        self.off_after = None     # len(sent) when power cut

    def send(self, t_ms, field):
        if not self.powered:
            self.dropped.append((t_ms, field, "powered-off"))
            return False
        if self.queue_full:
            self.dropped.append((t_ms, field, "queue-full"))
            return False
        self.sent.append((len(self.sent), t_ms, field))
        self.lit = field
        return True

    def power_off(self):
        self.powered = False
        self.off_after = len(self.sent)


class Harness:
    def __init__(self):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc = self.uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(0x10020000, EG)
        uc.mem_map(0xC1800000, 0x200000)      # page0, mgr, display
        uc.mem_map(0xC2000000, 0x100000)      # timer slots
        uc.mem_map(0xC2400000, 0x100000)      # RAM Tv snapshot
        uc.mem_map(0xCC42F000, 0x1000)       # stable-word alias
        uc.mem_map(HEAP, 0x100000)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(SENTINEL, 0x1000)
        uc.mem_map(TAIL_BASE, 0x10000)
        # menu host block, published meta; +0x24 framework-clobbered
        uc.mem_write(HOST_BLOCK, struct.pack("<I", 0x5A364853))
        uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", 0xC1F9ACDC))
        uc.mem_write(OWN_PAGE + 0x28,
                     struct.pack("<I", HOST_BLOCK + 0x9C0))
        # manager: mode byte 1 (visible ctx), gate words zero
        uc.mem_write(MGR_BASE + 0x1C0, b"\x01")
        uc.mem_write(MGR_BASE + 0xEC, struct.pack("<II", 0, 0))
        self.heap_next = HEAP + 0x2000
        self.companion = Companion()
        self.notifies = []        # EVENT_SET wakeups (never frames)
        self.builds = []          # stock build ctx values
        self.busy = []
        self.safety_calls = []    # stock state-apply args
        self.sound_events = []
        self.files = {}           # path -> bytes (SLOW.CFG/.LOG)
        self._fd_path = {}        # fd -> [path, pos]
        self.tier = 0             # mock current_tier()
        self.tier_calls = 0
        self.enabled = 0          # mock slow switch
        self.set_enabled_calls = []
        self.now = 1_000_000
        self.dsid = {0x204: -120, 0x20D: 0}
        uc.mem_write(0xC24CD9C0, struct.pack("<i", -120))
        uc.mem_write(0xC24CC73C, struct.pack("<ii", 24, -120))
        uc.mem_write(0xC24DDA3C, struct.pack("<i", 5))
        self.timers = {}          # id -> (interval, cb, deadline)
        self.timer_arms = []      # successful (id, interval, cb)
        self.timer_stops = []
        # injectable stock build result (visible 30" by default)
        self.stock = {"mode": 1, "type": 0, "digits": list(STOCK30),
                      "dot": 0, "dirty": 1}
        uc.hook_add(UC_HOOK_CODE, self.hook)

    # -- mocks -----------------------------------------------------
    def hook(self, uc, address, size, _):
        pc = address & ~1
        r = [uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]

        def ret(val=0):
            uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        if pc == MALLOC:
            ptr = self.heap_next
            self.heap_next += (r[0] + 15) & ~15
            ret(ptr)
        elif pc == EXMCU_SEND:
            raise AssertionError("direct EXMCU send must not be used")
        elif pc == EVENT_SET:
            # notify only: wake the display task, snapshot nothing
            assert r[0] == MGR_OBJ and r[1] == 4, (hex(r[0]), r[1])
            self.notifies.append((self.now, r[0], r[1]))
            ret(0)
        elif pc == MGR_SEND:
            # the one place a frame reaches the companion: snapshot
            # DISPLAY_STATE +5..+13 at send time
            field = parse_field(bytes(uc.mem_read(DISPLAY + 5, 9)))
            self.companion.send(self.now, field)
            ret(0)
        elif pc == STOCK_BUILD_BODY:
            # tl_stock_build replayed push.w {r4-r8,sb,sl,fp,ip,lr}
            # (40 B); mock the stock body: write its field, return
            # its dirty flag, unwind that push
            self.builds.append(r[0])
            s = self.stock
            uc.mem_write(DISPLAY + 5, bytes(
                [0, 0, s["mode"], s["type"]] + list(s["digits"])
                + [s["dot"]]))
            uc.reg_write(UC_ARM_REG_SP,
                         uc.reg_read(UC_ARM_REG_SP) + 40)
            ret(s["dirty"])
        elif pc == STOCK_SAFETY:
            self.safety_calls.append(r[0])
            ret(7)
        elif pc in (SET_BUSY, CLEAR_BUSY):
            self.busy.append((pc, r[0]))
            ret(0)
        elif pc == SOUND_EXP_EVENT:
            self.sound_events.append(r[0])
            ret(0)
        elif pc == CURRENT_TIER:
            self.tier_calls += 1
            ret(self.tier)
        elif pc == SET_ENABLED:
            self.set_enabled_calls.append(1 if r[0] else 0)
            self.enabled = 1 if r[0] else 0
            ret(self.enabled)
        elif pc == GET_ENABLED:
            ret(self.enabled)
        elif pc == GETTER:
            if r[0]:
                uc.mem_write(r[0], struct.pack(
                    "<I", 122 if self.enabled else 112))
            ret(HOST_BLOCK + 6184)
        elif pc == F_OPEN:
            # flags 0 = read (missing file fails, no truncate);
            # 0x302 = create/truncate write (SLOW.CFG/.LOG)
            path = bytes(uc.mem_read(r[0], 32)).split(b"\0")[0] \
                .decode()
            if r[1] == 0 and path not in self.files:
                ret(-1)
            else:
                if r[1] != 0:
                    self.files[path] = b""
                self._fd_path[10] = [path, 0]
                ret(10)
        elif pc == F_READ:
            path, pos = self._fd_path[r[0]]
            data = self.files.get(path, b"")[pos:pos + r[2]]
            uc.mem_write(r[1], data)
            self._fd_path[r[0]][1] = pos + len(data)
            if r[3]:
                uc.mem_write(r[3], struct.pack("<I", len(data)))
            ret(0)
        elif pc == F_WRITE:
            path, pos = self._fd_path[r[0]]
            data = bytes(uc.mem_read(r[1], r[2]))
            cur = bytearray(self.files.get(path, b""))
            if pos > len(cur):
                cur += b"\0" * (pos - len(cur))
            cur[pos:pos + len(data)] = data
            self.files[path] = bytes(cur)
            self._fd_path[r[0]][1] = pos + len(data)
            if r[3]:
                uc.mem_write(r[3], struct.pack("<I", r[2]))
            ret(0)
        elif pc == F_CLOSE:
            ret(0)
        elif pc in (MENU_REGISTER, MENU_REGISTER_SUB):
            ret(0)
        elif pc == TIMER_START:
            tid, interval, cb = r[0], r[1], r[2]
            if tid in self.timers:
                ret(0)            # active slot: no overwrite
            else:
                self.timers[tid] = (interval, cb,
                                    self.now + interval)
                self.timer_arms.append((tid, interval, cb))
                slot = TIMER_SLOT + tid * 0x18
                uc.mem_write(slot, struct.pack("<I", 1))
                uc.mem_write(slot + 0x10, struct.pack("<I", cb))
                ret(1)
        elif pc == TIMER_STOP:
            self.timer_stops.append(r[0])
            self.clear_timer(r[0])
            ret(0)
        elif pc == CLOCK:
            uc.mem_write(r[0], struct.pack("<II", 0, self.now))
            ret(0)
        elif pc == GETINFO:
            ret(self.dsid.get(r[0], 0) & 0xFFFFFFFF)
        elif pc in (EXP_START_SITE + 4, EXP_END_SITE + 4,
                    SAFETY_SITE + 4, SAFETY2_SITE + 4):
            uc.reg_write(UC_ARM_REG_PC, SENTINEL | 1)

    # -- helpers ---------------------------------------------------
    def run(self, addr, r0=0, r1=0, r2=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0xF000)
        uc.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R0 + 1, r1 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R0 + 2, r2 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(addr | 1, SENTINEL, count=500000)
        return uc.reg_read(UC_ARM_REG_R0)

    def clear_timer(self, tid):
        self.timers.pop(tid, None)
        slot = TIMER_SLOT + tid * 0x18
        self.uc.mem_write(slot, struct.pack("<I", 0))
        self.uc.mem_write(slot + 0x10, struct.pack("<I", 0))

    def fire_timer(self, tid=0x0D):
        """Dispatcher: clear the slot, then invoke the callback."""
        interval, cb, deadline = self.timers[tid]
        self.clear_timer(tid)
        self.now = max(self.now, deadline)
        return self.run(cb & ~1)

    def set_stock(self, mode, type_, digits, dot=0, dirty=1):
        self.stock = {"mode": mode, "type": type_,
                      "digits": list(digits), "dot": dot,
                      "dirty": dirty}

    def build(self, ctx=1):
        return self.run(BUILD_SITE, ctx)

    def visible_build(self, digits=STOCK30, dot=0, dirty=1):
        self.set_stock(1, 0, digits, dot, dirty)
        return self.build(1)

    def hidden_build(self, dirty=1):
        # stock hides the field; stale digits must not survive
        self.set_stock(0, 0, [1, 2, 3, 11], dot=1, dirty=dirty)
        return self.build(1)

    def icon_build(self, type_=1):
        self.set_stock(3, type_, [0xFF, 0xFF, 0xFF, 0xFF])
        return self.build(1)

    def consumer(self, send_flag=0):
        """Stock display-task dispatch tail frame."""
        sp = STACK + 0xF000
        self.uc.mem_write(sp + 0x18, struct.pack("<I", send_flag))
        self.uc.reg_write(UC_ARM_REG_SP, sp)
        self.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        self.uc.emu_start(CONSUMER_SITE | 1, CONSUMER_RESUME,
                          count=500000)
        return struct.unpack(
            "<I", self.uc.mem_read(sp + 0x18, 4))[0]

    def field(self):
        return parse_field(bytes(self.uc.mem_read(DISPLAY + 5, 9)))

    def state_u32(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(TOP_STATE + off, 4))[0]

    def latched(self):
        return self.state_u32(ST_LATCH) & 1

    def force(self):
        """(pending bit0, spare bits1+ -- clean release:
        no forced-send counter, bits1+ stay zero)"""
        v = self.state_u32(ST_FORCE)
        return v & 1, v >> 1

    def set_gate(self, v0, v1=0):
        self.uc.mem_write(MGR_BASE + 0xEC,
                          struct.pack("<II", v0, v1))

    def sent_count(self):
        return len(self.companion.sent)

    def lit(self):
        return self.companion.lit

    def load_slow(self):
        data = (PKGS / "SLOW.PATCH").read_bytes()
        assert data[:4] == b"Z6LP"
        resident, link, sec_len = struct.unpack_from("<III", data, 8)
        assert resident == MAN["resident_id"], "SLOW resident mismatch"
        assert link == TAIL_BASE
        off, tail = 24, None
        while off < 24 + sec_len:
            stype, _ver, slen = struct.unpack_from("<HHI", data, off)
            if stype == 1:
                tail = data[off + 8:off + 8 + slen]
            off += 8 + slen
        assert tail
        self.uc.mem_write(TAIL_BASE, tail)
        self.slow_state = TAIL_BASE + 0x100
        return self.run(TAIL_BASE)            # INIT

    def slow_u32(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(self.slow_state + off, 4))[0]

    def desc_fn(self, off):
        desc = self.slow_state + 0x40
        return struct.unpack(
            "<I", self.uc.mem_read(desc + off, 4))[0] & ~1

    def ext_fn(self, off):
        desc = self.slow_state + 0xD0   # 扩展曝光 sub desc
        return struct.unpack(
            "<I", self.uc.mem_read(desc + off, 4))[0] & ~1

    def desc2_fn(self, off):
        desc = self.slow_state + 0xB0
        return struct.unpack(
            "<I", self.uc.mem_read(desc + off, 4))[0] & ~1


def eq_lit(h, mode, digits, dot, what):
    lit = h.lit()
    assert lit is not None, f"{what}: companion never sent a frame"
    eq((lit["mode"], lit["digits"], lit["dot"]),
       (mode, digits, dot), what)


def eq_final_hidden(h, what):
    """Final SENT frame hidden; no visible frame after it."""
    eq_lit(h, 0, HIDDEN_DIGITS, 0, what)
    sent = h.companion.sent
    last_hidden = max(i for i, (_s, _t, f) in enumerate(sent)
                      if f["mode"] == 0)
    eq([f["mode"] for _s, _t, f in sent[last_hidden:]],
       [0] * (len(sent) - last_hidden),
       f"{what}: no visible frame after hidden frame")


def prime_slow(h, tier=1):
    """Load SLOW tail, register exp cb, show tier on shoulder.

    Ext defaults OFF with no config (2026-12-15), so seed a
    persisted ext-ON/countdown-ON config for tier cases."""
    h.files[SLOW_CFG_PATH] = slow_cfg(1, 1)
    eq(h.load_slow(), 1, "SLOW INIT")
    eq(h.slow_u32(0), 0x5A365338, "SLOW magic Z6S8")
    eq(h.slow_u32(0x14), 1, "INIT switch ON (persisted config)")
    eq(h.slow_u32(0xA8), 1, "INIT desired ON (persisted config)")
    eq(h.enabled, 1, "mock enabled after INIT")
    value_fn, action_fn = h.desc_fn(12), h.ext_fn(16)  # parent value (lazy reg) + ext sub action
    h.tier = tier
    h.visible_build()
    h.run(value_fn, h.slow_state)         # renders -> registers
    eq(h.slow_u32(0x60), 1, "exp callback registered lazily")
    eq(h.run(REFRESH), 0, "refresh tier display")
    eq(h.consumer(), 1, "consumer sends tier display")
    eq_lit(h, 1, secs_digits(SECS[tier - 1]), 0, "tier lit")
    return value_fn, action_fn


# ------------------------------------------------------------------
def case_no_host_block():
    h = Harness()
    h.uc.mem_write(OWN_PAGE + 0x28, struct.pack("<I", 0))
    h.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", 0))
    eq(h.run(ACQUIRE, 0x1111), 3, "acquire no host block")
    eq(h.run(REFRESH), 3, "refresh no host block")
    eq(h.run(EXP_REGISTER, 0x1000, 0), 3, "exp_register no host")
    # safety2 with no state: stock passthrough, no latch/send
    h.set_stock(0, 0, HIDDEN_DIGITS)
    h.build()                             # hidden, but no state
    eq(h.run(SAFETY2_SITE, 2), 7, "safety2 no-state stock ret")
    eq(h.safety_calls[-1], 2, "safety2 stock arg 2")
    eq(h.sound_events[-1], 16, "safety2 sound event 16")
    eq(h.sent_count(), 0, "no state: nothing sent")
    # pre-publish fallback: host ptr at +0x24 (during finalize)
    h.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", HOST_BLOCK))
    eq(h.run(ACQUIRE, 0x1111), 0, "acquire via +0x24 fallback")
    h.visible_build()
    eq(h.run(RELEASE, 0x1111), 0, "release via fallback")
    eq(h.consumer(), 1, "fallback release frame sent")
    eq_lit(h, 1, STOCK30, 0, "fallback lit stock 30")
    # published: meta at +0x28, +0x24 clobbered by framework
    h.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", 0xC1F9ACDC))
    h.uc.mem_write(OWN_PAGE + 0x28,
                   struct.pack("<I", HOST_BLOCK + 0x9C0))
    eq(h.run(REFRESH), 0, "refresh via published meta")


def case_tier_override():
    h = Harness()
    # tier 0: stock field untouched, legit 25" and 30" alike
    h.tier = 0
    eq(h.visible_build([0xFF, 2, 5, 11]), 1, "stock build dirty")
    eq(h.field()["digits"], [0xFF, 2, 5, 11], "tier0 25 untouched")
    h.visible_build()
    eq(h.field()["digits"], STOCK30, "tier0 30 untouched")
    eq(h.sent_count(), 0, "build alone sends nothing")
    eq(len(h.notifies), 0, "build alone does not notify")
    # tier 1..10: host secs table overrides visible stock field
    for tier, sec in enumerate(SECS, 1):
        h.tier = tier
        h.visible_build()
        eq(h.field()["digits"], secs_digits(sec),
           f"tier{tier} override {sec}")
        eq(h.field()["dot"], 0, f"tier{tier} dot")
        eq(h.field()["mode"], 1, f"tier{tier} mode")
    h.tier = 1
    h.visible_build()
    eq(h.field()["digits"], [0xFF, 6, 0, 11], "tier1 is 60\"")
    # out-of-range tier leaves stock alone
    h.tier = 11
    h.visible_build()
    eq(h.field()["digits"], STOCK30, "tier11 untouched")
    # refresh path: notify only until consumer sends the frame
    h.tier = 10
    eq(h.run(REFRESH), 0, "refresh tier10")
    eq(h.sent_count(), 0, "refresh notify is not a send")
    eq(h.lit(), None, "companion lit nothing before consumer")
    eq(h.consumer(), 1, "consumer sends refresh")
    eq_lit(h, 1, secs_digits(900), 0, "refresh 900 lit")
    h.tier = 0
    eq(h.run(REFRESH), 0, "refresh tier0")
    eq(h.consumer(), 1, "consumer sends stock")
    eq_lit(h, 1, STOCK30, 0, "refresh stock lit")
    # dial-step notify path (batch_wrap flush: dirty+event only,
    # no synchronous rebuild): slow->fast must relight stock,
    # fast->slow must relight ext, via consumer rebuild alone
    def notify():
        h.uc.mem_write(TOP_STATE + ST_DIRTY,
                       struct.pack("<I", 1))
    h.tier = 1
    h.set_stock(1, 0, STOCK30, 0, dirty=1)
    notify()
    eq(h.consumer(), 1, "notify consumer sends ext")
    eq_lit(h, 1, secs_digits(60), 0, "notify 30->60 lit")
    h.tier = 0
    h.set_stock(1, 0, [0xFF, 2, 5, 11], 0, dirty=1)
    notify()
    eq(h.consumer(), 1, "notify consumer sends stock")
    eq_lit(h, 1, [0xFF, 2, 5, 11], 0,
           "notify 60->25 lit (slow->fast stale case)")
    eq(h.state_u32(ST_DIRTY), 0, "notify dirty consumed")


def case_owner_validation_consumer():
    h = Harness()
    h.tier = 10
    h.visible_build()                     # field 900, last_ctx=1
    eq(h.run(ACQUIRE, 0), 2, "acquire token 0 bad")
    eq(h.run(ACQUIRE, 0x1111), 0, "acquire A")
    eq(h.run(ACQUIRE, 0x1111), 0, "re-acquire A idempotent")
    eq(h.run(ACQUIRE, 0x2222), 1, "acquire B busy")
    eq(h.run(SET_DIGITS, 0x2222, packed([9, 0, 0, 11]), 0), 1,
       "set by non-owner")
    bad = [
        ([10, 0, 0, 11], 0), ([0, 10, 0, 11], 0), ([0, 0, 10, 11], 0),
        ([0, 0, 0, 10], 0), ([11, 0, 0, 11], 0), ([0, 11, 0, 11], 0),
        ([0, 0, 11, 11], 0), ([0, 0, 0, 12], 0), ([0, 0, 0, 0xFE], 0),
        ([9, 9, 9, 9], 2),
    ]
    for digits, dot in bad:
        n0, s0 = len(h.notifies), h.sent_count()
        eq(h.run(SET_DIGITS, 0x1111, packed(digits), dot), 2,
           f"bad digits {digits} dot{dot} rejected")
        eq((len(h.notifies), h.sent_count()), (n0, s0),
           "bad digits: no notify, no send")
        eq(h.state_u32(ST_DIRTY), 0, "bad digits: no dirty")
    # valid set: field written + notify, companion NOT yet updated
    eq(h.run(SET_DIGITS, 0x1111, packed([0xFF, 9, 9, 11]), 1), 0,
       "set 9.9")
    eq(h.field()["digits"], [0xFF, 9, 9, 11], "field 9.9 pre-send")
    eq(h.state_u32(ST_DIRTY), 1, "dirty set")
    eq(h.sent_count(), 0, "EVENT_SET notify is not a SENT frame")
    eq(h.lit(), None, "lit unchanged until MGR_SEND")
    eq(h.consumer(), 1, "consumer send flag")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "consumer SENT 9.9")
    eq(h.state_u32(ST_DIRTY), 0, "dirty cleared by consumer")
    eq(struct.unpack("<I", h.uc.mem_read(MGR_BASE, 4))[0], 1,
       "mgr send word set")
    # stock rebuild cannot flush owner away (owner beats tier10)
    h.visible_build()
    eq(h.field()["digits"], [0xFF, 9, 9, 11], "build keeps owner")
    eq(h.field()["mode"], 1, "owner mode constant")
    # clean consumer: no rebuild/send; stock flag still sends a
    # snapshot of the field as it is at MGR_SEND time
    s0 = h.sent_count()
    eq(h.consumer(), 0, "clean consumer no flag")
    eq(h.sent_count(), s0, "clean consumer no send")
    h.uc.mem_write(DISPLAY + 9, bytes([0xFF, 8, 8, 11]))
    eq(h.consumer(send_flag=1), 1, "stock flag passthrough")
    eq_lit(h, 1, [0xFF, 8, 8, 11], 1, "snapshot taken at send time")
    # gate nonzero: dirty held, later dispatch delivers exactly once
    eq(h.run(SET_DIGITS, 0x1111, packed([0xFF, 5, 5, 11]), 1), 0,
       "gate set 5.5")
    h.set_gate(1)
    s0 = h.sent_count()
    eq(h.consumer(), 0, "gated consumer no flag")
    eq(h.sent_count(), s0, "gated consumer no send")
    eq(h.state_u32(ST_DIRTY), 1, "gated dirty held")
    h.set_gate(0, 1)                      # other gate word blocks too
    eq(h.consumer(), 0, "gate word +0xf0 blocks")
    h.set_gate(0)
    eq(h.consumer(), 1, "ungated consumer delivers")
    eq_lit(h, 1, [0xFF, 5, 5, 11], 1, "ungated 5.5 lit")
    # release: non-owner refused, owner restores tier via consumer
    eq(h.run(RELEASE, 0x2222), 1, "release non-owner")
    eq(h.run(RELEASE, 0x1111), 0, "release A")
    eq(h.state_u32(ST_DIRTY), 1, "release dirty")
    eq(h.consumer(), 1, "release consumer send")
    eq_lit(h, 1, secs_digits(900), 0, "release restores tier10")
    eq(h.run(RELEASE, 0x1111), 1, "double release")

    # countdown consumer frames 10.0 .. 0.0, each SENT once
    eq(h.run(ACQUIRE, 0x3333), 0, "countdown acquire")
    for ds in range(100, -1, -1):
        if ds >= 100:
            dig, dot = [0xFF, 1, 0, 11], 0
        else:
            dig, dot = [0xFF, ds // 10, ds % 10, 11], 1
        eq(h.run(SET_DIGITS, 0x3333, packed(dig), dot), 0,
           f"set ds={ds}")
        s0 = h.sent_count()
        eq(h.consumer(), 1, f"consumer flag ds={ds}")
        eq(h.sent_count(), s0 + 1, f"SENT once ds={ds}")
        eq_lit(h, 1, dig, dot, f"lit ds={ds}")
    eq(h.run(RELEASE, 0x3333), 0, "countdown release")


def case_exposure_wrappers():
    h = Harness()
    h.visible_build()
    eq(h.run(REFRESH), 0, "refresh ensures state")
    h.consumer()
    s0 = h.sent_count()
    eq(h.run(EXP_START_SITE, 5), 0, "exp start site ret")
    eq(h.busy[-1], (SET_BUSY, 5), "stock set-busy id passthrough")
    eq(h.run(EXP_END_SITE, 5), 0, "exp end site ret")
    eq(h.busy[-1], (CLEAR_BUSY, 5), "stock clear-busy passthrough")
    eq(h.run(SAFETY_SITE, 0), 7, "safety stock return passthrough")
    eq(h.safety_calls[-1], 0, "safety #15 stock arg 0")
    eq(h.run(SAFETY2_SITE, 2), 7, "safety2 stock return passthrough")
    eq(h.safety_calls[-1], 2, "safety #16 stock arg 2")
    eq(h.sound_events, [6, 7, 15, 16], "sound dispatched each event")
    eq(h.latched(), 0, "visible field: safety does not latch")
    eq(h.sent_count(), s0, "wrappers send nothing themselves")
    # timer slot semantics, direct
    eq(h.run(TIMER_START, 0x0D, 100, 0x20000101), 1, "timer start")
    eq(h.run(TIMER_START, 0x0D, 50, 0x20000201), 0,
       "timer start on active slot refused")
    eq(h.timers[0x0D][1], 0x20000101, "active slot not overwritten")
    eq(h.run(TIMER_STOP, 0x0D), 0, "timer stop")
    eq(h.run(TIMER_START, 0x0D, 50, 0x20000201), 1,
       "timer start after stop")
    h.clear_timer(0x0D)


def case_slow_countdown():
    h = Harness()
    _value, action_fn = prime_slow(h, tier=1)
    # independent switches: ext OFF + countdown ON still
    # counts stock 10-30"; countdown OFF + ext ON no countdown
    cd_action = h.desc2_fn(16)
    h.run(action_fn, h.slow_state)
    eq(h.enabled, 0, "action toggles ext OFF")
    eq(h.slow_u32(0xAC), 1, "countdown still ON")
    h.tier = 0
    h.dsid[0x204] = -120                 # stock 30"
    h.run(EXP_START_SITE, 3)
    eq(h.slow_u32(0x64), 1, "stock countdown ext OFF cd ON")
    eq(h.slow_u32(0x70), 30, "stock nominal 30 ext OFF")
    h.run(EXP_END_SITE, 3)
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "stock countdown restored ext OFF")
    h.consumer()
    h.run(action_fn, h.slow_state)
    eq(h.enabled, 1, "action toggles ext ON")
    h.tier = 1
    h.run(cd_action, h.slow_state)
    eq(h.slow_u32(0xAC), 0, "countdown toggled OFF")
    eq(h.enabled, 1, "ext still ON cd OFF")
    arms0 = len(h.timer_arms)
    h.run(EXP_START_SITE, 3)
    eq(h.slow_u32(0x64), 0, "no countdown cd OFF ext ON")
    eq(len(h.timer_arms), arms0, "no timer cd OFF")
    h.run(cd_action, h.slow_state)
    eq(h.slow_u32(0xAC), 1, "countdown toggled ON")
    # Clean release: no SLOW.LOG diagnostic dump is written
    # (menu toggles / exposure events above must not create it).
    eq("A:\\Z6\\SLOW.LOG" in h.files, False,
       f"no SLOW.LOG in clean release, files={sorted(h.files)}")

    # countdown 60": start, ticks, format, cadence, end restore
    h.now = 2_000_000
    eq(h.run(EXP_START_SITE, 3), 0, "countdown start site")
    eq(h.busy[-1], (SET_BUSY, 3), "start busy id")
    eq(h.slow_u32(0x64), 1, "phase running")
    eq(h.slow_u32(0x6C), TOTAL_MS[0], "total nominal ms 60")
    eq(h.timer_arms[-1][:2], (0x0D, 10), "first tick armed 10ms")
    s0 = h.sent_count()
    h.fire_timer()                        # t+0: acquire + 60"
    eq(h.sent_count(), s0, "tick notify only, no SENT frame yet")
    eq(h.consumer(), 1, "consumer sends countdown start")
    eq_lit(h, 1, secs_digits(60), 0, "countdown 60 lit")
    eq(h.timer_arms[-1][:2], (0x0D, 100), "100ms poll cadence")
    h.now += 30_000
    h.fire_timer()
    eq(h.consumer(), 1, "consumer sends mid countdown")
    eq_lit(h, 1, secs_digits(30), 0, "mid countdown 30 lit")
    h.visible_build()                     # stock rebuild mid-count
    eq(h.field()["digits"], secs_digits(30), "build arbitration")
    h.now = 2_000_000 + 50_100            # 9.9 s remaining
    h.fire_timer()
    eq(h.consumer(), 1, "consumer sends 9.9")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "decimal 9.9 lit")
    eq(h.timer_arms[-1][:2], (0x0D, 100), "100ms cadence <=11s")
    # end event: stop+rearm, tick restores tier display
    h.now += 5_000
    eq(h.run(EXP_END_SITE, 3), 0, "countdown end site")
    eq(h.slow_u32(0x64), 2, "phase end pending")
    eq(h.timer_stops[-1], 0x0D, "own timer stopped at end")
    eq(h.timer_arms[-1][:2], (0x0D, 10), "restore tick armed")
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "phase idle after restore")
    eq(h.consumer(), 1, "consumer sends restore")
    eq_lit(h, 1, secs_digits(60), 0, "restore tier60 lit")

    # timer expiry alone restores (missed end event)
    h.now = 3_000_000
    h.run(EXP_START_SITE, 3)
    h.fire_timer()
    h.consumer()
    h.now += TOTAL_MS[0] + 1
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "expiry restores without end event")
    eq(h.consumer(), 1, "consumer sends expiry restore")
    eq_lit(h, 1, secs_digits(60), 0, "expiry tier60 lit")

    # acquire busy: countdown aborts, tier display remains
    eq(h.run(ACQUIRE, 0x3333), 0, "other owner acquires")
    h.now = 4_000_000
    h.run(EXP_START_SITE, 3)
    eq(h.slow_u32(0x64), 1, "countdown armed despite busy")
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "busy acquire aborts countdown")
    eq(h.run(RELEASE, 0x3333), 0, "other owner releases")
    h.consumer()

    # timer slot occupied at start: arm fails, no countdown
    eq(h.run(TIMER_START, 0x0D, 999, 0x20000901), 1, "slot occupied")
    h.run(EXP_START_SITE, 3)
    eq(h.slow_u32(0x64), 0, "arm fail: phase idle")
    h.clear_timer(0x0D)

    # stock >=10s countdown, tier 0: 10" full notify sequence
    h.tier = 0
    h.dsid[0x204] = -80                   # 10"
    h.dsid[0x20D] = 0
    h.now = 5_000_000
    h.run(EXP_START_SITE, 3)
    eq(h.slow_u32(0x64), 1, "stock 10s countdown running")
    eq(h.slow_u32(0x70), 10, "stock nominal 10")
    h.fire_timer()    # first tick 10 ms in: scaled remaining 9.9
    eq(h.consumer(), 1, "consumer sends stock 10 first tick")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "stock countdown 9.9 lit")
    seq, base = [], h.now
    for k in range(1, 101):
        h.now = base + k * 100
        n0 = len(h.notifies)
        h.fire_timer()
        if len(h.notifies) > n0:
            eq(h.consumer(), 1, f"consumer frame k={k}")
            lit = h.lit()
            seq.append((lit["digits"], lit["dot"]))
    want = []
    for t in range(98, -1, -1):
        want.append(([0xFF, t // 10, t % 10, 11], 1))
    eq(seq, want, "10s countdown SENT sequence 9.8..0.0")
    h.run(EXP_END_SITE, 3)
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "stock countdown restored")
    h.consumer()
    eq_lit(h, 1, STOCK30, 0, "stock restore lit")
    # below 10s / Bulb: no countdown
    for tv, bulb, what in ((-72, 0, "8s"), (-120, 1, "Bulb")):
        h.dsid[0x204], h.dsid[0x20D] = tv, bulb
        arms0 = len(h.timer_arms)
        h.run(EXP_START_SITE, 3)
        eq(h.slow_u32(0x64), 0, f"no countdown {what}")
        eq(len(h.timer_arms), arms0, f"no timer {what}")


def case_idle_ext_shutdown():
    h = Harness()
    h.tier = 4                            # ext 180", no owner
    h.visible_build()
    eq(h.field()["digits"], secs_digits(180), "idle ext 180 field")
    eq(h.run(REFRESH), 0, "refresh ensures state, idle ext")
    eq(h.consumer(), 1, "consumer send of idle ext")
    eq_lit(h, 1, secs_digits(180), 0, "idle ext lit")
    # shutdown: hidden stock build latches and MUST send the
    # hidden frame (inverted old assertion: no-send would leave
    # the 180" frame lit on the companion)
    s0 = h.sent_count()
    eq(h.hidden_build(), 1, "hidden build returns stock dirty")
    eq(h.latched(), 1, "idle ext shutdown latches")
    eq(h.state_u32(ST_OWNER), 0, "latch clears owner")
    eq(h.state_u32(ST_DIRTY), 0, "latch clears dirty")
    eq(h.force(), (0, 0), "forced hidden send, force count zero")
    eq(h.sent_count(), s0 + 1, "hidden frame SENT exactly once")
    eq_final_hidden(h, "idle ext final frame hidden")
    h.companion.power_off()
    eq(h.companion.off_after, h.sent_count(),
       "hidden frame sent before companion power-off")
    # refused while latched: no revive, no notify, no send
    n0 = len(h.notifies)
    eq(h.run(REFRESH), 3, "refresh refused while latched")
    eq(h.run(ACQUIRE, 0x1111), 1, "acquire refused while latched")
    eq(h.run(SET_DIGITS, 0x1111, packed([9, 9, 9, 11]), 0), 1,
       "set_digits refused while latched")
    eq(h.consumer(), 0, "consumer no flag post-shutdown")
    eq(h.sent_count(), s0 + 1, "consumer sends nothing more")
    eq(len(h.notifies), n0, "refused ops do not notify")
    eq_final_hidden(h, "still hidden after revive attempts")
    # repeated hidden build is idempotent
    h.hidden_build()
    eq(h.sent_count(), s0 + 1, "second hidden build: no resend")
    eq(h.force(), (0, 0), "force count still zero")


def case_countdown_early_shutdown():
    h = Harness()
    prime_slow(h, tier=1)
    h.now = 2_000_000
    h.run(EXP_START_SITE, 3)
    h.fire_timer()                        # acquire + 60"
    h.now = 2_000_000 + 50_100            # 9.9 s remaining, early
    h.fire_timer()
    eq(h.consumer(), 1, "consumer sends 9.9")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "countdown lit pre-shutdown")
    eq(h.slow_u32(0x64), 1, "countdown running")
    # power-off early in the countdown: hidden build latches,
    # hidden frame SENT once, owner/dirty cleared
    s0 = h.sent_count()
    h.hidden_build()
    eq(h.latched(), 1, "countdown shutdown latches")
    eq(h.state_u32(ST_OWNER), 0, "latch clears countdown owner")
    eq(h.state_u32(ST_DIRTY), 0, "latch clears dirty")
    eq(h.sent_count(), s0 + 1, "hidden frame SENT once")
    eq_final_hidden(h, "countdown final frame hidden")
    # safety #15 afterwards: SLOW restores unconditionally, but
    # release finds no owner and nothing visible is sent again
    eq(h.run(SAFETY_SITE, 0), 7, "safety after latch stock ret")
    eq(h.slow_u32(0x64), 0, "SLOW phase idle after safety")
    eq(h.slow_u32(0x78), 0, "SLOW acquired cleared")
    eq(h.consumer(), 0, "no consumer frame after safety")
    eq(h.sent_count(), s0 + 1, "no second frame after safety")
    # late tick (timer slot still armed) must not revive
    n0 = len(h.notifies)
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "late tick stays idle")
    eq(len(h.notifies), n0, "late tick does not notify")
    eq(h.sent_count(), s0 + 1, "late tick sends nothing")
    eq(h.run(SET_DIGITS, h.slow_state,
             packed([0xFF, 9, 9, 11]), 1), 1,
       "late set_digits NOT_OWNER")
    eq_final_hidden(h, "hidden after late tick")


def case_latch_revive_attempts():
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(ACQUIRE, 0x4444), 0, "acquire")
    eq(h.run(SET_DIGITS, 0x4444, packed([0xFF, 9, 9, 11]), 1), 0,
       "set 9.9")
    eq(h.consumer(), 1, "consumer sends 9.9")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "9.9 lit")
    h.hidden_build()
    eq(h.latched(), 1, "latched")
    eq_final_hidden(h, "hidden frame sent")
    s0, n0 = h.sent_count(), len(h.notifies)
    # tick/refresh/consumer revive attempts, in turn
    eq(h.run(SET_DIGITS, 0x4444, packed([0xFF, 9, 8, 11]), 1), 1,
       "tick set_digits refused")
    eq(h.run(REFRESH), 3, "refresh refused")
    eq(h.run(ACQUIRE, 0x5555), 1, "acquire refused")
    eq(h.run(RELEASE, 0x4444), 1, "release NOT_OWNER, no rebuild")
    # stale dirty injected: consumer clears it, sends nothing
    h.uc.mem_write(TOP_STATE + ST_DIRTY, struct.pack("<I", 1))
    eq(h.consumer(), 0, "latched consumer no flag")
    eq(h.state_u32(ST_DIRTY), 0, "latched consumer clears dirty")
    eq((h.sent_count(), len(h.notifies)), (s0, n0),
       "revive attempts: no notify, no send")
    eq(h.field()["mode"], 0, "field stays hidden")
    # stock-origin send flag passes through, but its snapshot is
    # the hidden field -- still no visible revive
    eq(h.consumer(send_flag=1), 1, "stock flag passthrough latched")
    eq(h.sent_count(), s0 + 1, "passthrough sends one frame")
    eq_final_hidden(h, "passthrough frame hidden")
    # after companion power-off a further send is dropped, lit
    # remains the hidden frame
    h.companion.power_off()
    eq(h.consumer(send_flag=1), 1, "stock flag after power-off")
    eq(h.companion.dropped[-1][2], "powered-off", "send dropped")
    eq_final_hidden(h, "lit hidden after power-off")


def case_dirty_gate_blocked_route_a():
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(ACQUIRE, 0x4444), 0, "acquire")
    eq(h.run(SET_DIGITS, 0x4444, packed([0xFF, 9, 9, 11]), 1), 0,
       "set 9.9")
    eq(h.consumer(), 1, "consumer sends 9.9")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "9.9 lit")
    # dirty pending, gate blocks the consumer
    eq(h.run(SET_DIGITS, 0x4444, packed([0xFF, 5, 5, 11]), 1), 0,
       "set 5.5")
    h.set_gate(1)
    s0 = h.sent_count()
    eq(h.consumer(), 0, "gated consumer sends nothing")
    eq(h.state_u32(ST_DIRTY), 1, "dirty held behind gate")
    # shutdown hidden build while gated: latch, forced frame
    # pending (route A), no direct send, consumer woken
    n0 = len(h.notifies)
    h.hidden_build()
    eq(h.latched(), 1, "gated shutdown latches")
    eq(h.force(), (1, 0), "forced frame pending behind gate")
    eq(h.sent_count(), s0, "no direct send while gate blocked")
    eq(len(h.notifies), n0 + 1, "latch wakes consumer (notify)")
    eq_lit(h, 1, [0xFF, 9, 9, 11], 1, "still lit until route A")
    eq(h.state_u32(ST_DIRTY), 0, "dirty cleared by latch")
    # late consumer still gated: pending retained, nothing sent
    eq(h.consumer(), 0, "gated latched consumer no flag")
    eq(h.force(), (1, 0), "pending retained while gated")
    eq(h.sent_count(), s0, "still nothing sent")
    # gate opens: route A sends the hidden frame exactly once
    h.set_gate(0)
    eq(h.consumer(), 1, "route A consumer flag")
    eq(h.sent_count(), s0 + 1, "route A hidden frame SENT once")
    eq(h.force(), (0, 0), "force pending cleared, count zero")
    eq_final_hidden(h, "route A final frame hidden")
    eq(h.consumer(), 0, "second consumer no flag")
    eq(h.sent_count(), s0 + 1, "route A not repeated")


def case_queue_full_drop():
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(REFRESH), 0, "refresh ensures state")
    eq(h.consumer(), 1, "consumer send 60")
    eq_lit(h, 1, secs_digits(60), 0, "60 lit")
    # EXMCU queue full: route B hidden send is dropped; the host
    # treats it as sent and does not retry (honest limitation --
    # gate-blocked route A above is the retryable path)
    h.companion.queue_full = True
    s0 = h.sent_count()
    h.hidden_build()
    eq(h.latched(), 1, "queue-full shutdown still latches")
    eq(h.companion.dropped[-1][2], "queue-full", "hidden send dropped")
    eq(h.companion.dropped[-1][1]["mode"], 0,
       "dropped frame was the hidden frame")
    eq(h.sent_count(), s0, "nothing reached companion")
    eq_lit(h, 1, secs_digits(60), 0, "lit unchanged when dropped")
    eq(h.force(), (0, 0), "forced send not pending, count zero")
    h.companion.queue_full = False
    eq(h.consumer(), 0, "no retry after queue drains")
    eq(h.sent_count(), s0, "dropped hidden frame not resent")


def case_safety2_branches():
    # (a) idempotent after a hidden build: zero new sends
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(REFRESH), 0, "(a) refresh ensures state")
    h.consumer()
    h.hidden_build()
    eq(h.latched(), 1, "(a) latched by hidden build")
    s0 = h.sent_count()
    eq(h.run(SAFETY2_SITE, 2), 7, "(a) safety2 stock ret")
    eq(h.safety_calls[-1], 2, "(a) safety2 stock arg")
    eq(h.sound_events[-1], 16, "(a) event 16 dispatched")
    eq(h.sent_count(), s0, "(a) safety2 idempotent, no resend")
    eq(h.force(), (0, 0), "(a) force count zero unchanged")
    eq(h.run(SAFETY_SITE, 0), 7, "(a) safety15 also idempotent")
    eq(h.sent_count(), s0, "(a) safety15 no resend")
    eq_final_hidden(h, "(a) final hidden")

    # (b) T2 alone: field already hidden, no hidden build seen
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(ACQUIRE, 0x4444), 0, "(b) acquire")
    eq(h.run(SET_DIGITS, 0x4444, packed([0xFF, 9, 9, 11]), 1), 0,
       "(b) set 9.9")
    eq(h.consumer(), 1, "(b) consumer sends 9.9")
    h.uc.mem_write(DISPLAY + 7, b"\x00")  # field hidden out of band
    s0 = h.sent_count()
    eq(h.run(SAFETY2_SITE, 2), 7, "(b) safety2 stock ret")
    eq(h.latched(), 1, "(b) T2 safety2 latches")
    eq(h.state_u32(ST_OWNER), 0, "(b) latch clears owner")
    eq(h.sent_count(), s0 + 1, "(b) hidden frame SENT once")
    eq(h.force(), (0, 0), "(b) force pending cleared, count zero")
    eq_final_hidden(h, "(b) final hidden")

    # (c) visible field: #15/#16 do not latch, ext display lives
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(REFRESH), 0, "(c) refresh ensures state")
    eq(h.consumer(), 1, "(c) consumer send 60")
    eq(h.run(SAFETY2_SITE, 2), 7, "(c) safety2 stock ret")
    eq(h.run(SAFETY_SITE, 0), 7, "(c) safety15 stock ret")
    eq(h.latched(), 0, "(c) visible safety does not latch")
    eq(h.force(), (0, 0), "(c) no forced send")
    eq(h.run(REFRESH), 0, "(c) refresh still works")
    eq(h.consumer(), 1, "(c) consumer sends refresh")
    eq_lit(h, 1, secs_digits(60), 0, "(c) ext 60 still lit")

    # (d) mid-exposure #16 via SLOW tail: unconditional release,
    # no phase/elapsed gate, no latch (field visible)
    h = Harness()
    prime_slow(h, tier=1)
    h.now = 2_000_000
    h.run(EXP_START_SITE, 3)
    h.fire_timer()                        # acquire + 60"
    h.consumer()
    eq_lit(h, 1, secs_digits(60), 0, "(d) countdown lit")
    h.now += 1_000                        # elapsed << total
    eq(h.slow_u32(0x64), 1, "(d) phase running pre-safety2")
    eq(h.run(SAFETY2_SITE, 2), 7, "(d) safety2 stock ret")
    eq(h.sound_events[-1], 16, "(d) event 16 dispatched")
    eq(h.slow_u32(0x64), 0, "(d) unconditional restore phase idle")
    eq(h.slow_u32(0x78), 0, "(d) acquired cleared")
    eq(h.state_u32(ST_OWNER), 0, "(d) toplcd owner released")
    eq(h.latched(), 0, "(d) mid-exposure safety2 does not latch")
    eq(h.consumer(), 1, "(d) consumer sends released tier frame")
    eq_lit(h, 1, secs_digits(60), 0, "(d) tier60 lit after release")
    # late tick does not revive the countdown
    n0, s0 = len(h.notifies), h.sent_count()
    h.fire_timer()
    eq(h.slow_u32(0x64), 0, "(d) late tick idle")
    eq((len(h.notifies), h.sent_count()), (n0, s0),
       "(d) late tick no notify/send")


def case_unlatch():
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(REFRESH), 0, "refresh ensures state")
    h.consumer()
    h.hidden_build()
    eq(h.latched(), 1, "latched")
    eq_final_hidden(h, "hidden sent")
    eq(h.run(REFRESH), 3, "host refresh refused while latched")
    # host-built visible field (in_host_build bit8, as set by
    # rebuild_flush/consumer around their build) is re-hidden
    # and does not unlatch -- defense in depth behind the
    # entry refusals above
    latch = h.state_u32(ST_LATCH)
    h.uc.mem_write(TOP_STATE + ST_LATCH,
                   struct.pack("<I", latch | 0x100))
    s0 = h.sent_count()
    eq(h.visible_build(), 0, "host-built visible returns 0")
    eq(h.field()["mode"], 0, "host-built visible re-hidden")
    eq(h.field()["digits"], HIDDEN_DIGITS, "re-hidden digits blank")
    eq(h.latched(), 1, "host build does not unlatch")
    eq(h.sent_count(), s0, "host build sends nothing")
    # caller clears in_host_build on return (rebuild_flush does)
    h.uc.mem_write(TOP_STATE + ST_LATCH,
                   struct.pack("<I", h.state_u32(ST_LATCH) & ~0x100))
    # stock-origin visible build unlatches, ext override resumes
    # in the same build
    eq(h.visible_build(), 1, "stock visible build dirty")
    eq(h.latched(), 0, "stock visible build unlatches")
    eq(h.field()["digits"], secs_digits(60),
       "tier override resumes same build")
    eq(h.run(REFRESH), 0, "refresh works after unlatch")
    eq(h.consumer(), 1, "consumer sends after unlatch")
    eq_lit(h, 1, secs_digits(60), 0, "60 lit after unlatch")
    eq(h.run(ACQUIRE, 0x1111), 0, "acquire works after unlatch")
    eq(h.run(RELEASE, 0x1111), 0, "release after unlatch")
    h.consumer()
    # stock-origin icon build also unlatches (shooting ctx back)
    h.hidden_build()
    eq(h.latched(), 1, "relatched")
    h.icon_build(type_=1)
    eq(h.latched(), 0, "stock icon build unlatches")
    eq(h.field()["mode"], 3, "icon field preserved")


def case_icon_no_latch():
    h = Harness()
    h.tier = 1
    h.visible_build()
    eq(h.run(ACQUIRE, 0x4444), 0, "acquire")
    eq(h.run(SET_DIGITS, 0x4444, packed([0xFF, 9, 9, 11]), 1), 0,
       "set 9.9")
    eq(h.consumer(), 1, "consumer sends 9.9")
    s0 = h.sent_count()
    h.icon_build(type_=1)                 # buLb icon, mode3 type1
    eq(h.latched(), 0, "icon build does not latch")
    eq(h.state_u32(ST_OWNER), 0, "icon clears owner digits")
    eq(h.state_u32(ST_DIRTY), 0, "icon clears dirty")
    eq(h.force(), (0, 0), "icon: no forced send")
    eq(h.sent_count(), s0, "icon build sends nothing itself")
    eq((h.field()["mode"], h.field()["type"]), (3, 1),
       "icon field preserved")
    # visible build afterwards: ext display normal
    h.visible_build()
    eq(h.field()["digits"], secs_digits(60), "ext resumes after icon")
    eq(h.run(REFRESH), 0, "refresh after icon")
    eq(h.consumer(), 1, "consumer sends after icon")
    eq_lit(h, 1, secs_digits(60), 0, "60 lit after icon")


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


def slow_cfg_old(enabled, reserved=0):
    body = b"Z6SL" + bytes([enabled, reserved])
    return body + struct.pack(">H", _crc16(body))


def case_slow_config_persist():
    """SLOW.CFG: missing/corrupt -> ext OFF + countdown ON,
    independent ext/countdown persisted, old Z6SL migrates
    cd ON.

    Package-tail level (mock host switch): INIT must apply the
    config via set_enabled(desired) exactly once, and the menu
    action must write the exact 8B config for the new intent.
    Real host/stable/getter behaviour is covered in
    test_multi_unicorn (slow-cfg-* cases)."""
    def boot(cfg):
        h = Harness()
        if cfg is not None:
            h.files[SLOW_CFG_PATH] = cfg
        eq(h.load_slow(), 1, "SLOW INIT (config case)")
        eq(h.slow_u32(0), 0x5A365338, "SLOW magic Z6S8 (config)")
        return h

    # missing -> ext OFF + countdown ON, config not created
    h = boot(None)
    eq(h.set_enabled_calls, [0], "missing config set_enabled(0)")
    eq((h.enabled, h.slow_u32(0x14), h.slow_u32(0xA8),
        h.slow_u32(0xAC)), (0, 0, 0, 1),
       "missing config ext OFF cd ON")
    eq(SLOW_CFG_PATH in h.files, False,
       "boot does not create SLOW.CFG")
    # persisted OFF -> OFF at INIT, config untouched by boot
    h = boot(slow_cfg(0))
    eq(h.set_enabled_calls, [0], "OFF config set_enabled(0)")
    eq((h.enabled, h.slow_u32(0x14), h.slow_u32(0xA8)), (0, 0, 0),
       "OFF config boots OFF")
    eq(h.files[SLOW_CFG_PATH], slow_cfg(0),
       "boot does not rewrite OFF config")
    # persisted combos + old-format migration (cd defaults ON,
    # old reserved byte ignored)
    for cfg, want_cd in ((slow_cfg(1, 1), 1), (slow_cfg(1, 0), 0),
                         (slow_cfg(0, 1), 1), (slow_cfg(0, 0), 0),
                         (slow_cfg_old(1, reserved=0x5A), 1),
                         (slow_cfg_old(0, reserved=0xFF), 1)):
        h = boot(cfg)
        want = cfg[4]
        eq(h.set_enabled_calls, [want],
           f"config byte4={want} applied at INIT")
        eq((h.enabled, h.slow_u32(0xA8), h.slow_u32(0xAC)),
           (want, want, want_cd),
           f"config ext={want} cd={want_cd} mirrors")
    # corrupt -> ext OFF + cd ON: bad CRC, bad magic, byte
    # out of range
    # (valid CRC), short, empty, SLOW.LOG-shaped text
    bad_crc = bytearray(slow_cfg(0))
    bad_crc[7] ^= 0xFF
    bad_magic_body = b"Z6XX" + bytes([0, 0])
    corrupt = [
        bytes(bad_crc),
        bad_magic_body + struct.pack(">H", _crc16(bad_magic_body)),
        slow_cfg(2),
        slow_cfg(1, 2),
        slow_cfg(0)[:7],
        b"",
        b"Z6SL en=00000000 \n",
    ]
    for cfg in corrupt:
        h = boot(cfg)
        eq(h.set_enabled_calls, [0],
           f"corrupt config {cfg!r} defaults ext OFF")
        eq((h.enabled, h.slow_u32(0xA8), h.slow_u32(0xAC)),
           (0, 0, 1),
           f"corrupt config {cfg!r} desired ext OFF cd ON")
        eq(h.files[SLOW_CFG_PATH], cfg,
           "boot does not rewrite corrupt config")
    # toggle writes intent: default OFF -> ON writes ON
    # config, ON -> OFF writes OFF config; a fresh boot on
    # the written bytes restores the same state (power-cycle
    # round trip)
    h = boot(None)
    action_fn = h.ext_fn(16)
    h.run(action_fn, h.slow_state)
    eq(h.enabled, 1, "toggle ON from default OFF applies")
    eq(h.files[SLOW_CFG_PATH], slow_cfg(1),
       "toggle ON writes ON SLOW.CFG")
    h2 = boot(h.files[SLOW_CFG_PATH])
    eq((h2.enabled, h2.slow_u32(0xA8)), (1, 1),
       "power cycle after ON stays ON")
    action2 = h2.ext_fn(16)
    h2.run(action2, h2.slow_state)
    eq(h2.enabled, 0, "toggle back OFF applies")
    eq(h2.files[SLOW_CFG_PATH], slow_cfg(0),
       "toggle OFF writes OFF SLOW.CFG")
    h3 = boot(h2.files[SLOW_CFG_PATH])
    eq((h3.enabled, h3.slow_u32(0xA8)), (0, 0),
       "power cycle after OFF stays OFF")
    # countdown toggle persists independently of ext
    h3.run(h3.ext_fn(16), h3.slow_state)   # ext back ON
    eq(h3.files[SLOW_CFG_PATH], slow_cfg(1, 1),
       "ext ON writes ext ON cd ON config")
    h3.run(h3.desc2_fn(16), h3.slow_state)
    eq(h3.slow_u32(0xAC), 0, "cd toggle OFF")
    eq(h3.files[SLOW_CFG_PATH], slow_cfg(1, 0),
       "cd OFF writes ext ON cd OFF config")
    h5 = boot(h3.files[SLOW_CFG_PATH])
    eq((h5.enabled, h5.slow_u32(0xAC)), (1, 0),
       "power cycle ext ON cd OFF")
    h5.run(h5.ext_fn(16), h5.slow_state)
    eq(h5.files[SLOW_CFG_PATH], slow_cfg(0, 0),
       "ext toggle preserves cd OFF")
    h6 = boot(h5.files[SLOW_CFG_PATH])
    eq((h6.enabled, h6.slow_u32(0xAC)), (0, 0),
       "power cycle both OFF")
    # deleting the config returns to ext OFF + cd ON
    h4 = boot(None)
    eq((h4.enabled, h4.slow_u32(0xAC)), (0, 1),
       "deleted config defaults ext OFF cd ON")


def main():
    case_slow_config_persist()
    case_no_host_block()
    case_tier_override()
    case_owner_validation_consumer()
    case_exposure_wrappers()
    case_slow_countdown()
    case_idle_ext_shutdown()
    case_countdown_early_shutdown()
    case_latch_revive_attempts()
    case_dirty_gate_blocked_route_a()
    case_queue_full_drop()
    case_safety2_branches()
    case_unlatch()
    case_icon_no_latch()
    print(f"TOPLCD UNICORN PASS ({CHECKS} checks)")


if __name__ == "__main__":
    main()
