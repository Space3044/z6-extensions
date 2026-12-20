#!/usr/bin/env python3
"""Discrete-event Unicorn test of the Z6 sound consumer host.

Runs the REAL bytes from loader-eg.bin (current resident, C cave
sound host) plus the real SOUND.PATCH v9 TAIL.  Nothing is spliced
over the EG image: the old harness assembled sound_host.py over
loader-eg.bin and therefore did not test the shipped bytes
(test-harness-design.md section 3.3); that flaw is removed and the
EG sha256 is checked against loader-manifest.json.

Model (sound-consumer-design.md section 10): producers (exposure
hook / trigger / stop / item_cb / watchdog), the consumer task
(captured from client+0x2c at task-create, run manually as a
discrete event when signalled, with an injectable wake delay),
the SoundEv0 server state table (ev14/17/1a/15/16 accept/reject
by server state 0..3, plus an injectable ev-reject window), AUBUFF
playback/stop completion events, and stock timer-slot semantics
(start on a busy slot returns 0 and does not overwrite).  Sync RPC
wrappers inject blocking delay: virtual time advances inside the
guest call, so a consumer open can span the 77 ms (1/13) / 8 ms
(1/125) readout windows while the sequencer hook itself returns
in zero model time with zero RPC and zero timer arms.  The
retention tests additionally model the readout period itself:
beep bytes occupied until a stated time and/or ev rejection
until a stated time, with the consumer first running inside
that window; an exposure request must then be retained (not
discarded, no timer/retry) and complete once on a later stock
state event (exp7 / safety15 / safety16 / item_cb DONE).
diag idx7 (cons) is the consumer-run count mod 256, not a
consumer-created count.  Events that fall due while guest code
is executing are dispatched, in scheduled-time order, when the
outermost guest call returns (Unicorn cannot re-enter); their
log timestamps keep the scheduled times, which is what the
timing assertions use.

Also kept, adapted to async-accept semantics: SOUND package menu /
config / five slots / choice pages / volume, and the WAV decode
matrix.  Preview and shutter play take the same consumer path;
burst/preview while playing truncates (ev16) and replays at
settle.  Actual sound and consumer priority vs readout tasks are
camera-only.

Clean release: no SOUND.LOG dump, no power-pop counters, no
trigger alias-RAM counters / dispatcher (be70) counter, and no
diag spare counters (entry/statefail/qreject/retain/wake/reset).

v7 boot load: INIT creates the package load task (Z6SNDLD) but
neither signals it nor decodes; the finalize-time value_fn call
signals it, and the task is a second discrete-event task here,
distinct from the host consumer (Z6SOUND).  ``init()`` is a
completed boot (INIT + that finalize value_fn + tasks due);
``init_raw()`` plus explicit ``value()``/``pump()`` expose the
not-yet-staged window, stale-worker, lock and buffer-lifetime
paths.  Task priority and real preemption stay camera-only.
The core au_diag counters (idx 0..7: trig/fin/busy/trunc/wd/
replay/ev6/cons) are kept and asserted throughout; the removed
diagnostics are asserted absent (no SOUND.LOG file after menu
operations) rather than merely untested.

v9's Z6SNDIV interval poll task is only recognised here:
creation shape and its one finalize signal are asserted, its
never-returning loop is never scheduled (the GRID worker
precedent) -- the loop itself runs in
test_sound_interval_unicorn.py.  It writes no card file.
"""
import hashlib
import heapq
import json
import math
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE))
from test_paths import BUILD, PKGS  # noqa: E402
EG = (BUILD / "loader-eg.bin").read_bytes()   # shipped bytes, as-is
MAN = json.loads((BUILD / "loader-manifest.json").read_text())
SND = MAN["sound"]
STAGE = int(SND["stage"], 16)
TRIGGER = int(SND["trigger"], 16)
STOP = int(SND["stop"], 16)
STATE_Q = int(SND["state"], 16)
EXP_EVENT = int(SND["exp_event"], 16)
ITEM_CB = int(SND["item_cb"], 16)
DIAG = int(SND["diag"], 16)
TOP_BASE = int(MAN["toplcd"]["base"], 16)
EXP_REGISTER = int(MAN["toplcd"]["exp_register"], 16)
EXP_START_WRAP = TOP_BASE + 24       # tl_exp_start entry slot
CB_TRIG = SND["cb_trigger"]
TRIG_ENTRIES = {int(k): int(v, 16)
                for k, v in CB_TRIG["entries"].items()}
SEQ_CTX = int(CB_TRIG["ctx"], 16)
CB_STUB = 0x1017C200            # stock-callback mock entry
MENU_REGISTER = int(MAN["menu_host"]["register"], 16)
MENU_REGISTER_SUB = int(MAN["menu_host"]["register_sub"], 16)
STATE_OFF = int(SND["state_off"], 16)        # 8200, menu block tail
STATE_SIZE = SND["state_size"]               # 72
BEEP_STATE = 0xC188D2F4
SRV_STATE = 0xC1815A28          # SoundEv0 server state byte
CHAN_OBJ = 0xC1D48FEC           # AUBUFF chan0 obj ptr (diag only)
ITEM_COPY = 0xC21A5014
OWN_PAGE = 0xC18335A4
HOST_BLOCK = 0xC4000000
SND_STATE = HOST_BLOCK + STATE_OFF
TASK_TEMPLATE = 0xC18FE314
EV14, EV17, EV1A, EV15 = 0x1006B5A4, 0x1006B3FC, 0x1006B7EE, 0x1006B5EC
EV16 = 0x1006BCB6               # stock async STOP wrapper
EV_NAMES = {EV14: "ev14", EV17: "ev17", EV1A: "ev1a",
            EV15: "ev15", EV16: "ev16"}
# SoundEv0 server table (design section 2.1): event -> {srv: next}
SERVER_TABLE = {
    EV14: {0: 1},               # configure: idle -> configured
    EV17: {1: 1},               # subchannel table
    EV1A: {1: 1},               # PCM register
    EV15: {1: 2},               # start: configured -> playing
    EV16: {1: 0, 2: 3},         # stop: configured->idle, playing->stopping
}
CLOCK_NOW = 0x101F6EB2
GETINFO = 0x10164BFA  # exp snapshot DSID read (diag dispatch)
MALLOC = 0x10164A44
FREE = 0x10164A56
MEMCPY = 0x1002DFC0             # menu-host fragment in EG (record-only)
DCACHE = 0x101EBD3C
TIMER_START = 0x10408ED8
TIMER_STOP = 0x10408F12
EVENT_CREATE = 0x10171008
TASK_CREATE = 0x10170BF6
TASK_START = 0x10170D32
TASK_SIGNAL = 0x10170D38
TASK_DELETE = 0x10036048
EVENT_DELETE = 0x10052F20
TASK_DELAY = 0x10170CCA
SET_BUSY, CLEAR_BUSY = 0x1010EFD4, 0x1010EFE8
F_OPEN, F_CLOSE, F_READ = 0x1027DB32, 0x1027DB5C, 0x1027DBA8
F_WRITE, F_LSEEK = 0x1027DBD8, 0x1027DC06
STACK, SENTINEL, HEAP = 0x50000000, 0x70000000, 0xC4000000
SCRATCH = HEAP + 0x8000         # direct-stage PCM source
TAIL_BASE = 0x20000000
STATE = TAIL_BASE + 0x100
# pending bits / flags (sound_host.py)
P_PLAY, P_PREVIEW, P_STOP, P_DONE, P_WD = 1, 2, 4, 8, 16
STOP_LATENCY_MS = 10.0          # AUBUFF stop completion (model param)

CHECKS = 0


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(msg)


def tail_of(path):
    data = path.read_bytes()
    # PATCH header carries the resident id it was built for.
    resident = struct.unpack_from("<I", data, 8)[0]
    check(resident == MAN["resident_id"],
          f"patch resident {resident:#x} vs manifest "
          f"{MAN['resident_id']:#x}")
    body = data[24:]
    off = 0
    while off < len(body):
        stype, _flags, slen = struct.unpack_from("<HHI", body, off)
        if stype == 1:
            return body[off + 8:off + 8 + slen]
        off += 8 + slen
    raise AssertionError("no TAIL")


SOUND_TAIL = tail_of(PKGS / "SOUND.PATCH")


def wav(rate=48000, ch=2, bits=16, fmt=1, frames=4800, peak=16000,
        freq=1000, extra=b"", extensible=False, data_override=None):
    bps = {8: 1, 16: 2, 24: 3, 32: 4}[bits]
    raw = bytearray()
    for i in range(frames):
        v = peak * math.sin(2 * math.pi * freq * i / rate)
        for c in range(ch):
            s = v if c == 0 else v * 0.5
            if fmt == 3:
                raw += struct.pack("<f", s / 32768.0)
            elif bits == 8:
                raw.append(max(0, min(255, int(s / 256) + 128)))
            elif bits == 16:
                raw += struct.pack("<h", int(s))
            elif bits == 24:
                raw += int(s * 256).to_bytes(3, "little", signed=True)
            else:
                raw += struct.pack("<i", int(s * 65536))
    if data_override is not None:
        raw = bytearray(data_override)
    block = ch * bps
    fmt_body = struct.pack("<HHIIHH", 0xFFFE if extensible else fmt,
                           ch, rate, rate * block, block, bits)
    if extensible:
        fmt_body += struct.pack("<HIH", 22, bits, 3)
        fmt_body += struct.pack("<H", fmt) + bytes(14)
    body = b"WAVE" + extra
    body += b"fmt " + struct.pack("<I", len(fmt_body)) + fmt_body
    if len(fmt_body) % 2:
        body += b"\0"
    body += b"data" + struct.pack("<I", len(raw)) + bytes(raw)
    if len(raw) % 2:
        body += b"\0"
    return b"RIFF" + struct.pack("<I", len(body)) + body


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 \
                else (crc << 1) & 0xFFFF
    return crc


def config(sel, vol=3, chosen=None):  # vol = legacy idx (0=25%..5=200%)
    if chosen is None:
        chosen = sel if sel else 1
    head = b"Z6SC" + bytes([sel, (vol + 1) | (chosen << 3)])
    return head + struct.pack(">H", crc16(head))


class Harness:
    """Guest (real EG + package TAIL) over a discrete-event model."""

    def __init__(self, files=None, rpc_ms=0.0):
        self.files = dict(files or {})
        self.fds = {}
        self.next_fd = 10
        # --- discrete-event clock ---
        self.now = 10000.0
        self.queue = []             # heap (t, seq, tag, fn)
        self.seq = 0
        self.log = []               # (t, name, detail)
        self.in_guest = 0
        # --- audio server / AUBUFF model ---
        self.rpc_ms = rpc_ms        # scalar or {addr: ms} blocking delay
        self.events = []            # (addr, payload, t_done, accepted)
        self.audible = []           # (t_start, bytes) ev15 accepted
        self.fail_once = set()      # wrapper addrs: reject next call
        self.fail_always = set()
        self.reject_until = {}      # wrapper addr -> reject while now < t
        self.completion_loss = False   # next AUBUFF completion never comes
        self.item_cb_loss = False      # completion evidence, no item_cb
        self.stop_loss = False         # next stop completion never comes
        self.srv_hold_on_done = False  # natural completion leaves srv=2
        self.play_gen = 0
        self.stop_gen = 0
        self.inject_at_rpc = {}     # addr -> fn(h) run inside that RPC
        # --- task API model ---
        self.client = None
        self.consumer_cb = None
        self.consumer_scheduled = False
        self.consumer_running = False
        self.wake_latched = False
        self.consumer_runs = 0
        self.consumer_delay_ms = 0.0  # wake -> consumer run delay
        self.signals = 0
        self.task_calls = []        # (t, name, args...)
        self.event_create_fail = False
        self.task_create_fail = False
        # --- package boot load task (Z6SNDLD, v7) ---
        self.worker_client = None
        self.worker_cb = None
        self.worker_scheduled = False
        self.worker_running = False
        self.worker_latched = False
        self.worker_runs = 0
        self.worker_signals = 0
        self.interval_client = None
        self.interval_signals = 0
        self.worker_delay_ms = 0.0
        self.delays = []            # task-delay ms, in order
        self.delay_hook = None      # fn(h) inside a task delay
        self.file_opens = []        # (path, mode)
        self.freed = []             # (ptr, size)
        self.malloc_fail_size = None  # fail the next malloc of this size
        # --- timer slots (stock semantics: busy start -> 0) ---
        self.timers = {}            # id -> (deadline, cb|None, tag)
        self.timer_arms = []        # (t, id, ms, cb, result)
        # --- misc mocks ---
        self.allocs = []
        self.malloc_fail_next = False
        self.memcpy_calls = 0
        self.dcache_cleans = []
        self.desc = None
        self.descs = []
        self.slow_cb_calls = []
        self.cb_calls = []      # stock callback (r0, r1)
        self.violations = []
        self.heap = HEAP + 0x200000
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        uc.mem_map(0x10000000, 0x2200000)
        uc.mem_write(0x10020000, EG)
        uc.mem_map(0xC1800000, 0x200000)
        uc.mem_map(0xC1D00000, 0x100000)  # AUBUFF chan table
        uc.mem_map(0xC2100000, 0x100000)
        uc.mem_map(0xC2400000, 0x100000)  # RAM Tv snapshot
        uc.mem_map(0xCC42F000, 0x1000)  # stable-word alias
        uc.mem_map(0xCD5F9000, 0x10000)  # video diag alias
        uc.mem_map(HEAP, 0x800000)
        uc.mem_map(STACK - 0x10000, 0x10000)
        uc.mem_map(TAIL_BASE, 0x10000)
        uc.mem_write(TAIL_BASE, SOUND_TAIL)
        uc.mem_write(CHAN_OBJ, struct.pack("<I", 0xC2100000))
        uc.mem_write(HOST_BLOCK, struct.pack("<I", 0x5A364853))
        uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", HOST_BLOCK))
        # descriptor template RAM the consumer creation copies 0x1c B
        uc.mem_write(TASK_TEMPLATE, bytes(range(0x40, 0x40 + 0x1C)))
        for a in (EV14, EV17, EV1A, EV15, EV16, CLOCK_NOW, GETINFO,
                  MALLOC, FREE, DCACHE, TIMER_START, TIMER_STOP,
                  EVENT_CREATE, TASK_CREATE, TASK_START, TASK_SIGNAL,
                  TASK_DELETE, EVENT_DELETE, TASK_DELAY,
                  SET_BUSY, CLEAR_BUSY,
                  MENU_REGISTER, MENU_REGISTER_SUB,
                  F_OPEN, F_CLOSE, F_READ, F_WRITE, F_LSEEK,
                  CB_STUB):
            uc.hook_add(UC_HOOK_CODE, self.hook, begin=a, end=a)
        # memcpy fragment runs as real EG bytes; record only.
        uc.hook_add(UC_HOOK_CODE, self.memcpy_hook,
                    begin=MEMCPY, end=MEMCPY)

    # -- discrete-event core --------------------------------------
    def schedule(self, delay, tag, fn):
        self.seq += 1
        heapq.heappush(self.queue,
                       (self.now + delay, self.seq, tag, fn))

    def advance_to(self, t):
        check(t >= self.now - 1e-9, f"advance backwards {t} < {self.now}")
        while self.queue and self.queue[0][0] <= t:
            when, _seq, tag, fn = heapq.heappop(self.queue)
            self.now = max(self.now, when)
            self.log.append((when, tag, ""))
            fn(when)
        self.now = max(self.now, t)

    def advance(self, dt):
        self.advance_to(self.now + dt)

    def pump(self):
        """Run everything due now (the signalled consumer)."""
        self.advance_to(self.now)

    def srv(self):
        return self.uc.mem_read(SRV_STATE, 1)[0]

    def set_srv(self, v):
        self.uc.mem_write(SRV_STATE, bytes([v]))

    # -- consumer task ---------------------------------------------
    def _signal(self, client, bits):
        if self.interval_client is not None and \
                client == self.interval_client:
            # Never scheduled here: the loop never returns.
            self.interval_signals += 1
            self.task_calls.append((self.now, "interval_signal",
                                    client, bits))
            if bits != 1:
                self.violations.append(
                    f"interval signal bits={bits}")
            return
        if self.worker_client is not None and \
                client == self.worker_client:
            self.worker_signals += 1
            self.task_calls.append((self.now, "worker_signal",
                                    client, bits))
            if bits != 1:
                self.violations.append(f"worker signal bits={bits}")
            if self.worker_running:
                self.worker_latched = True
            elif not self.worker_scheduled:
                self.worker_scheduled = True
                self.schedule(self.worker_delay_ms, "worker",
                              self._run_worker)
            return
        self.signals += 1
        self.task_calls.append((self.now, "signal", client, bits))
        if self.client is None or client != self.client or bits != 1:
            self.violations.append(
                f"signal client={client:#x} bits={bits} "
                f"captured={self.client}")
        if self.consumer_running:
            self.wake_latched = True    # event bit latches (0x21 wait)
        elif not self.consumer_scheduled:
            self.consumer_scheduled = True
            self.schedule(self.consumer_delay_ms, "consumer",
                          self._run_consumer)
        # else: signals coalesce into the already-pending wake

    def _run_consumer(self, _when):
        self.consumer_scheduled = False
        self.consumer_running = True
        self.consumer_runs += 1
        # trampoline contract: callback(bits), r4=client, r5=event obj
        self.call(self.consumer_cb & ~1, 1,
                  r4=self.client, r5=self.client + 0x20)
        self.consumer_running = False
        if self.wake_latched:
            self.wake_latched = False
            self.consumer_scheduled = True
            self.schedule(self.consumer_delay_ms, "consumer",
                          self._run_consumer)

    def _run_worker(self, _when):
        self.worker_scheduled = False
        self.worker_running = True
        self.worker_runs += 1
        self.call(self.worker_cb & ~1, 1,
                  r4=self.worker_client, r5=self.worker_client + 0x20)
        self.worker_running = False
        if self.worker_latched:
            self.worker_latched = False
            self.worker_scheduled = True
            self.schedule(self.worker_delay_ms, "worker",
                          self._run_worker)

    # -- AUBUFF completion events -----------------------------------
    def _aubuff_done(self, gen):
        def fn(_when):
            if gen != self.play_gen or self.srv() != 2:
                self.log.append((self.now, "aubuff_done_stale", gen))
                return
            if not self.srv_hold_on_done:
                self.set_srv(0)                 # ev1c -> idle
            # progress callback final: byte0=2, byte1=0
            self.uc.mem_write(BEEP_STATE, b"\x02\0\0")
            self.log.append((self.now, "aubuff_done", gen))
            if self.item_cb_loss:
                self.item_cb_loss = False
                self.log.append((self.now, "item_cb_lost", gen))
                return
            self._call_item_cb()
        return fn

    def _stop_done(self, gen):
        def fn(_when):
            if gen != self.stop_gen or self.srv() != 3:
                self.log.append((self.now, "stop_done_stale", gen))
                return
            self.set_srv(0)                     # ev1c -> idle
            self.uc.mem_write(BEEP_STATE, b"\0\0\0")
            self.log.append((self.now, "stop_done", gen))
            self._call_item_cb()
        return fn

    def deliver_stop_done(self):
        """Late AUBUFF stop completion after a lost one."""
        self.stop_gen += 1
        self._stop_done(self.stop_gen)(self.now)

    def _call_item_cb(self):
        item_cb = struct.unpack(
            "<I", self.uc.mem_read(ITEM_COPY + 0x20, 4))[0]
        if not (0x10D497FA <= (item_cb & ~1) < 0x10D4A000):
            self.violations.append(f"item_cb {item_cb:#x} not in cave")
            return
        self.call(item_cb & ~1, 0x04180023, 0)

    # -- stock service mocks ----------------------------------------
    def memcpy_hook(self, uc, addr, size, _):
        self.memcpy_calls += 1      # real bytes still execute

    def _rpc_delay(self, addr):
        if isinstance(self.rpc_ms, dict):
            return self.rpc_ms.get(addr, 0.0)
        return self.rpc_ms

    def _server_rpc(self, addr, payload):
        """Sync wrapper: blocks rpc_ms, server table decides."""
        delay = self._rpc_delay(addr)
        self.now += delay           # caller (consumer) blocks here
        srv = self.srv()
        nxt = SERVER_TABLE[addr].get(srv)
        injected = addr in self.fail_always or addr in self.fail_once \
            or self.now < self.reject_until.get(addr, float("-inf"))
        self.fail_once.discard(addr)
        accepted = nxt is not None and not injected
        self.events.append((addr, payload, self.now, accepted))
        self.log.append((self.now, EV_NAMES[addr],
                         f"srv{srv}->{nxt if accepted else srv} "
                         f"{'ok' if accepted else 'REJECT'}"))
        if accepted:
            self.set_srv(nxt)
            if addr == EV15:
                self.play_gen += 1
                nbytes = self.snd_word(8)
                self.audible.append((self.now, nbytes))
                if self.completion_loss:
                    self.completion_loss = False
                    self.log.append((self.now, "completion_lost",
                                     self.play_gen))
                else:
                    self.schedule(nbytes / 192.0, "aubuff_done",
                                  self._aubuff_done(self.play_gen))
            elif addr == EV16 and srv == 2:
                self.uc.mem_write(BEEP_STATE + 1, b"\x02")
                self.stop_gen += 1
                if self.stop_loss:
                    self.stop_loss = False
                    self.log.append((self.now, "stop_done_lost",
                                     self.stop_gen))
                else:
                    self.schedule(STOP_LATENCY_MS, "stop_done",
                                  self._stop_done(self.stop_gen))
            elif addr == EV16 and srv == 1:
                self.uc.mem_write(BEEP_STATE, b"\0\0\0")  # close done
        fn = self.inject_at_rpc.pop(addr, None)
        if fn is not None:
            fn(self)                # producer preempts mid-consumer
        return 1 if accepted else 0

    def hook(self, uc, addr, size, _):
        r = [uc.reg_read(x) for x in
             (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
              UC_ARM_REG_R3)]
        ret = None
        if addr == CB_STUB:
            self.cb_calls.append((r[0], r[1]))
            ret = 0x1234        # stock callback result (ignored)
        elif addr in (EV14, EV17, EV1A, EV15):
            n = {EV14: 3, EV17: 8, EV1A: 6, EV15: 2}[addr]
            payload = struct.unpack(f"<{n}I", uc.mem_read(r[0], 4 * n))
            ret = self._server_rpc(addr, payload)
        elif addr == EV16:
            # ctx must be the real-shape static msg, never 0
            wrapper = struct.unpack(
                "<I", uc.mem_read(r[0] + 0x14, 4))[0] if r[0] else 0
            item = struct.unpack(
                "<I", uc.mem_read(wrapper, 4))[0] if wrapper else 0
            one_ptr = struct.unpack(
                "<I", uc.mem_read(r[0] + 0x18, 4))[0] if r[0] else 0
            one = struct.unpack(
                "<I", uc.mem_read(one_ptr, 4))[0] if one_ptr else 0
            if not (r[0] and item == ITEM_COPY and one == 1):
                self.violations.append(
                    f"ev16 ctx {r[0]:#x} wrapper={wrapper:#x} "
                    f"item={item:#x} one={one}")
            ret = self._server_rpc(addr, (r[0],))
        elif addr == GETINFO:
            ret = -120 if r[0] == 0x204 else 0
        elif addr == CLOCK_NOW:
            uc.mem_write(r[0], struct.pack(
                "<II", 0, int(self.now) & 0xFFFFFFFF))
            ret = 0
        elif addr == MALLOC:
            # stock malloc(size, pool): r1 is the heap pool id
            # (thunk 0x10164a44 indexes the pool table with it).
            # Every caller here is ours and uses pool 0; a
            # former diag dump left caller garbage in r1 and
            # the alloc died on camera while this mock
            # ignored r1 -- keep asserting pool 0 for all.
            if r[1] != 0:
                self.violations.append(
                    f"malloc pool r1={r[1]:#x} size={r[0]:#x}")
            if self.malloc_fail_next or \
                    self.malloc_fail_size == r[0]:
                self.malloc_fail_next = False
                self.malloc_fail_size = None
                ret = 0
            else:
                ret = self.heap
                uc.mem_write(ret + r[0], b"\xa5" * 64)
                self.allocs.append((ret, r[0]))
                self.heap = (ret + r[0] + 64 + 15) & ~15
            self.log.append((self.now, "malloc", (r[0], r[1], ret)))
        elif addr == FREE:
            # stock free(ptr): thunk 0x10164a56 overwrites r1
            # and hardcodes pool 0, so r1 is don't-care there;
            # our sole free caller clears it, assert that.
            if r[1] != 0:
                self.violations.append(
                    f"free r1={r[1]:#x} ptr={r[0]:#x}")
            known = [n for ptr, n in self.allocs if ptr == r[0]]
            if not known or r[0] in [ptr for ptr, _n in self.freed]:
                self.violations.append(
                    f"free unknown/double ptr={r[0]:#x}")
            else:
                self.freed.append((r[0], known[0]))
            ret = 0
            self.log.append((self.now, "free", (r[0], r[1])))
        elif addr == DCACHE:
            self.dcache_cleans.append((r[0], r[1]))
            ret = 0
        elif addr == TIMER_START:
            tid, ms, cb = r[0], r[1], r[2]
            # the ONLY timer arm in the design: watchdog after ev15,
            # duration bytes/192 + 600 (host fixed-point formula)
            want = (((self.snd_word(8) >> 4) * 21846) >> 18) + 600
            if tid != 0x0E or ms != want or \
                    not (0x10D497FA <= (cb & ~1) < 0x10D4A000):
                self.violations.append(
                    f"timer arm id={tid} ms={ms} want wd {want} "
                    f"cb={cb:#x}")
            if tid in self.timers:
                ret = 0             # slot busy: no overwrite (stock)
            else:
                deadline = self.now + ms
                self.timers[tid] = (deadline, cb, "watchdog")
                self.schedule(ms, "timer", self._timer_fire(tid))
                ret = 1
            self.timer_arms.append((self.now, tid, ms, cb, ret))
            self.log.append((self.now, "timer_start",
                             (tid, ms, ret)))
        elif addr == TIMER_STOP:
            self.timers.pop(r[0], None)
            ret = 0
        elif addr == EVENT_CREATE:
            name = self.cstr(r[1])
            self.task_calls.append((self.now, "event_create",
                                    r[0], name))
            if name not in ("Z6SOUND", "Z6SNDLD", "Z6SNDIV"):
                self.violations.append(f"event name {name!r}")
            # host checks handle > 0 signed: keep it small positive
            handle = 0 if self.event_create_fail else \
                (0x1004 if name == "Z6SNDLD" else
                 0x1008 if name == "Z6SNDIV" else 0x1000)
            self.event_create_fail = False
            uc.mem_write(r[0], struct.pack("<I", handle))
            ret = handle
        elif addr == TASK_CREATE:
            client, entry, desc = r[0], r[1], r[2]
            cb = struct.unpack(
                "<I", uc.mem_read(client + 0x2C, 4))[0]
            mask = struct.unpack(
                "<I", uc.mem_read(client + 0x30, 4))[0]
            name = self.cstr(client + 0x50)
            self.task_calls.append((self.now, "task_create", client,
                                    entry, desc, cb, mask, name))
            worker = name == "Z6SNDLD"
            interval = name == "Z6SNDIV"
            cb_ok = (TAIL_BASE <= (cb & ~1) < TAIL_BASE + 0x10000
                     if worker or interval else
                     0x10D497FA <= (cb & ~1) < 0x10D4A000)
            if entry != 0x10170CED or desc != client + 0x40 or \
                    mask != 1 or not (cb & 1) or not cb_ok or \
                    name not in ("Z6SOUND", "Z6SNDLD", "Z6SNDIV"):
                self.violations.append(
                    f"task_create entry={entry:#x} desc={desc:#x} "
                    f"cb={cb:#x} mask={mask} name={name!r}")
            if worker:
                self.worker_client = client
                self.worker_cb = cb
            elif interval:
                self.interval_client = client
            else:
                self.client = client
                self.consumer_cb = cb   # captured from client+0x2c
            uc.mem_write(client, struct.pack(
                "<I", 0x2004 if worker else
                0x2008 if interval else 0x2000))
            ret = 1 if self.task_create_fail else 0
            self.task_create_fail = False
        elif addr == TASK_START:
            self.task_calls.append((self.now, "task_start", r[0]))
            if r[0] not in (self.client, self.worker_client,
                            self.interval_client):
                self.violations.append(f"task_start {r[0]:#x}")
            ret = 0
        elif addr == TASK_SIGNAL:
            self._signal(r[0], r[1])
            ret = 0
        elif addr in (TASK_DELETE, EVENT_DELETE):
            self.task_calls.append((self.now,
                                    "task_delete" if addr == TASK_DELETE
                                    else "event_delete", r[0]))
            ret = 0
        elif addr == TASK_DELAY:
            self.delays.append(r[0])
            self.now += r[0]        # caller sleeps here
            if self.delay_hook is not None:
                self.delay_hook(self)
            ret = 0
        elif addr in (SET_BUSY, CLEAR_BUSY):
            ret = 0
        elif addr in (MENU_REGISTER, MENU_REGISTER_SUB):
            raw = bytes(uc.mem_read(r[0], 32))
            self.descs.append(raw)
            if self.desc is None:
                self.desc = raw
            ret = 0
        elif addr == F_OPEN:
            path = self.cstr(r[0])
            self.file_opens.append((path, r[1]))
            if r[1] == 0x302:                    # write/create
                self.files[path] = bytearray()
                fd = self.next_fd
                self.next_fd += 1
                self.fds[fd] = [path, 0, True]
                ret = fd
            elif path in self.files:
                fd = self.next_fd
                self.next_fd += 1
                self.fds[fd] = [path, 0, False]
                ret = fd
            else:
                ret = -1
        elif addr == F_CLOSE:
            self.fds.pop(r[0], None)
            ret = 0
        elif addr == F_READ:
            path, pos, _w = self.fds[r[0]]
            data = bytes(self.files[path])[pos:pos + r[2]]
            uc.mem_write(r[1], data)
            uc.mem_write(r[3], struct.pack("<I", len(data)))
            self.fds[r[0]][1] = pos + len(data)
            ret = 0
        elif addr == F_WRITE:
            path, pos, _w = self.fds[r[0]]
            data = bytes(uc.mem_read(r[1], r[2]))
            buf = self.files[path]
            buf[pos:pos + len(data)] = data
            uc.mem_write(r[3], struct.pack("<I", len(data)))
            self.fds[r[0]][1] = pos + len(data)
            ret = 0
        elif addr == F_LSEEK:
            path, pos, _w = self.fds[r[0]]
            if r[2] == 2:
                new = len(self.files[path])
            elif r[2] == 0:
                new = r[1]
            else:
                new = pos + r[1]
            self.fds[r[0]][1] = new
            uc.mem_write(r[3], struct.pack("<I", new))
            ret = 1
        if ret is not None:
            uc.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _timer_fire(self, tid):
        def fn(_when):
            slot = self.timers.pop(tid, None)   # clear before cb
            if slot is None:
                return                          # stopped / replaced
            _deadline, cb, tag = slot
            self.log.append((self.now, "timer_fire", (tid, tag)))
            if cb is not None:
                self.call(cb & ~1)
        return fn

    def preoccupy_timer(self, tid, ms):
        """Stock holds the slot: guest start must return 0."""
        self.timers[tid] = (self.now + ms, None, "stock")
        self.schedule(ms, "timer", self._timer_fire(tid))

    def cstr(self, addr):
        out = bytearray()
        while True:
            b = self.uc.mem_read(addr + len(out), 1)[0]
            if b == 0:
                return out.decode()
            out.append(b)

    def call(self, addr, r0=0, r1=0, r2=0, r4=0, r5=0, r3=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_R0, r0)
        uc.reg_write(UC_ARM_REG_R1, r1)
        uc.reg_write(UC_ARM_REG_R2, r2)
        uc.reg_write(UC_ARM_REG_R3, r3)
        uc.reg_write(UC_ARM_REG_R4, r4)
        uc.reg_write(UC_ARM_REG_R5, r5)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        self.in_guest += 1
        try:
            uc.emu_start(addr | 1, SENTINEL, count=200000000)
        finally:
            self.in_guest -= 1
        for ptr, size in self.allocs:
            got = bytes(uc.mem_read(ptr + size, 64))
            assert got == b"\xa5" * 64, \
                f"heap overflow past malloc({size}) at {ptr:#x}"
        assert not self.violations, f"mock violations {self.violations}"
        return uc.reg_read(UC_ARM_REG_R0)

    # -- producer wrappers with zero-RPC accounting ------------------
    def snapshot(self):
        return (len(self.events), len(self.timer_arms),
                self.signals, self.now)

    def producer(self, addr, arg=0):
        """Run a producer entry; return (rc, rpcs, timer_arms,
        signals, dt_ms) it caused.  Producers must do no RPC."""
        ev0, ta0, sig0, t0 = self.snapshot()
        rc = self.call(addr, arg)
        return (rc, len(self.events) - ev0,
                len(self.timer_arms) - ta0, self.signals - sig0,
                self.now - t0)

    def exp(self, event):
        rc, rpcs, arms, sigs, dt = self.producer(EXP_EVENT, event)
        check(rpcs == 0 and arms == 0 and dt == 0,
              f"exp{event} hook rpcs={rpcs} arms={arms} dt={dt}")
        return sigs

    def trig(self, var):
        """Common-callback wrapper entry for variant var with
        garbage r0/r1 (wrapper must set the exact stock args)
        and sentinel callee-saved r4/r5.  Returns signals."""
        ev0, ta0, sig0, t0 = self.snapshot()
        cb0 = len(self.cb_calls)
        rc = self.call(TRIG_ENTRIES[var], 0xDEAD, 0xBEEF,
                       CB_STUB | 1, r4=0x11111111, r5=0x22222222)
        check(rc == SEQ_CTX, f"trig{var} returns ctx {rc:#x}")
        check(self.uc.reg_read(UC_ARM_REG_R4) == 0x11111111
              and self.uc.reg_read(UC_ARM_REG_R5) == 0x22222222,
              f"trig{var} preserves r4/r5")
        check(self.cb_calls[cb0:] == [(0x02010001, 0)],
              f"trig{var} stock callback exact {self.cb_calls[cb0:]}")
        check(len(self.events) == ev0
              and len(self.timer_arms) == ta0 and self.now == t0,
              f"trig{var} zero RPC/timer/time in sequence context")
        return self.signals - sig0

    def trigger(self, flags=0):
        rc, rpcs, arms, sigs, dt = self.producer(TRIGGER, flags)
        check(rpcs == 0 and arms == 0 and dt == 0,
              f"trigger rpcs={rpcs} arms={arms} dt={dt}")
        return rc

    def stop(self):
        rc, rpcs, arms, sigs, dt = self.producer(STOP)
        check(rpcs == 0 and arms == 0 and dt == 0,
              f"stop rpcs={rpcs} arms={arms} dt={dt}")
        return rc

    def stage_direct(self, nbytes, fill=0x11):
        self.uc.mem_write(SCRATCH, bytes([fill]) * nbytes)
        ev0, ta0 = len(self.events), len(self.timer_arms)
        rc = self.call(STAGE, SCRATCH, nbytes)
        check(len(self.events) == ev0 and len(self.timer_arms) == ta0,
              "stage touched stock audio / timer")
        return rc

    # -- state readers ------------------------------------------------
    def snd_word(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(SND_STATE + off, 4))[0]

    def pending(self):
        return self.snd_word(44)

    def retained(self):
        # F_RETAINED flag bit + retained P_PLAY pending bit
        return bool(self.snd_word(16) & 2) and \
            bool(self.pending() & P_PLAY)

    def occupy_beep_until(self, t):
        # Readout-period model: stock beep bytes occupied until
        # absolute model time t, then clear (stock settles).
        self.uc.mem_write(BEEP_STATE, b"\x01\0\0")
        self.schedule(t - self.now, "readout_clear",
                      lambda when: self.uc.mem_write(
                          BEEP_STATE, b"\0\0\0"))

    def host_state(self):
        return self.call(STATE_Q) & 0xFF

    def err_step(self):
        return (self.call(STATE_Q) >> 8) & 0xFF

    def diag(self, idx):
        return self.call(DIAG, idx)

    def ev_addrs(self, since=0):
        return [a for a, _p, _t, _ok in self.events[since:]]

    def finish_sound(self):
        """Advance past playback + watchdog: settle, slot free."""
        dur = self.snd_word(8) / 192.0
        self.advance(dur + 700)
        check(self.host_state() == 0,
              f"idle after finish, state {self.host_state()}")

    # -- package helpers ----------------------------------------------
    def init_raw(self):
        """INIT alone: probe + config + load-task creation."""
        ev0, ta0 = len(self.events), len(self.timer_arms)
        rc = self.call(TAIL_BASE)
        check(len(self.events) == ev0 and len(self.timer_arms) == ta0,
              "INIT touched stock audio / armed a timer")
        return rc

    def init(self):
        """Completed boot: INIT, then menu finalize's value_fn
        call (write_all_slots) and the tasks it made due, so an
        enabled sound is decoded and staged by the load task."""
        rc = self.init_raw()
        self.value()
        self.pump()
        return rc

    def state_word(self, off):
        return struct.unpack(
            "<I", self.uc.mem_read(STATE + off, 4))[0]

    def desc_fields(self, raw=None):
        d = raw if raw is not None else self.desc
        return {
            "size_version": struct.unpack_from("<I", d, 0)[0],
            "order": struct.unpack_from("<H", d, 4)[0],
            "flags": struct.unpack_from("<H", d, 6)[0],
            "label": struct.unpack_from("<I", d, 8)[0],
            "value": struct.unpack_from("<I", d, 12)[0],
            "action": struct.unpack_from("<I", d, 16)[0],
            "summary": struct.unpack_from("<I", d, 20)[0],
            "ctx": struct.unpack_from("<I", d, 24)[0],
        }

    def value(self):
        d = self.desc_fields()
        return self.cstr(self.call(d["value"] & ~1, d["ctx"]))

    def action(self):
        d = self.desc_fields()
        return self.call(d["action"] & ~1, d["ctx"])

    def sub_desc(self, idx):
        check(len(self.descs) == 4, f"descs {len(self.descs)}")
        return self.desc_fields(self.descs[1 + idx])

    def sub_value(self, idx):
        d = self.sub_desc(idx)
        return self.cstr(self.call(d["value"] & ~1, d["ctx"]))

    def sub_action(self, idx):
        d = self.sub_desc(idx)
        return self.call(d["action"] & ~1, d["ctx"])

    def vol_value(self):
        return self.sub_value(2)

    def choice_desc(self, off):
        raw = bytes(self.uc.mem_read(STATE + off, 32))
        f = struct.unpack("<8I", raw)
        return {"size_version": f[0], "title": f[1], "count": f[2],
                "label": f[3], "current": f[4], "set": f[5],
                "preview": f[6], "ctx": f[7]}

    def choice_call(self, off, field, idx=None):
        d = self.choice_desc(off)
        if idx is None:
            return self.call(d[field] & ~1, d["ctx"])
        return self.call(d[field] & ~1, d["ctx"], idx)

    def choice_label(self, off, idx):
        ptr = self.choice_call(off, "label", idx)
        raw = bytes(self.uc.mem_read(ptr, 16))
        return raw.decode("utf-16-le").split("\0")[0]

    def vol_set(self, idx):
        return self.choice_call(0x130, "set", idx)

    def choose_set(self, idx):
        return self.choice_call(0x110, "set", idx)

    def staged_pcm(self):
        buf, nbytes = self.snd_word(4), self.snd_word(8)
        raw = bytes(self.uc.mem_read(buf, nbytes))
        return struct.unpack(f"<{nbytes // 2}h", raw)


def host_harness(nbytes=19200, rpc_ms=0.0):
    """Direct host stage (100 ms sound at 19200 B), no package."""
    h = Harness(rpc_ms=rpc_ms)
    check(h.stage_direct(nbytes) == 0, "direct stage")
    check(h.diag(7) == 0, "cons=0 at stage (run count, not created)")
    check(h.host_state() == 0 and not h.events and not h.timer_arms,
          "stage: idle, no stock audio, no timer")
    return h


def play_and_check(h, via="trigger"):
    ev0 = len(h.events)
    if via == "trigger":
        check(h.trigger(0) == 0, "trigger async-accept")
    else:
        check(h.exp(6) == 1, "exp6 signals consumer once")
    check(len(h.events) == ev0, "producer did no RPC before pump")
    h.pump()
    check(h.ev_addrs(ev0) == [EV14, EV17, EV1A, EV15],
          f"consumer open sequence {h.ev_addrs(ev0)}")
    check(h.host_state() == 2, "playing after consumer open")
    return ev0


# ---------------------------------------------------------------------
def test_red_on_old():
    """Control: old sync-RPC-in-hook vs new consumer, same delay.

    Old model: sequencer hook runs ev14/17/1a/15 synchronously,
    100 ms total injected RPC delay, readout window 77 ms (1/13).
    The audible-by-window assertion MUST fail there; the new
    design (real guest bytes) passes its assertions: hook returns
    in 0 ms, sound still starts (consumer, not sequencer, waits).
    """
    window, total_delay = 77.0, 100.0
    old_hook_block = total_delay
    old_ev15_t = total_delay
    old_audible_by_window = old_ev15_t <= window
    print(f"RED-ON-OLD control: old sync hook block="
          f"{old_hook_block:.0f}ms window={window:.0f}ms "
          f"ev15_t={old_ev15_t:.0f}ms "
          f"audible_by_window={old_audible_by_window} "
          f"(expected FAIL)")
    check(not old_audible_by_window and old_hook_block > window,
          "old design must fail the 77ms audible-start assertion")
    h = host_harness(rpc_ms=total_delay / 4)   # same 100 ms total
    t0 = h.now
    check(h.exp(6) == 1, "new: exp6 signals once")
    check(h.now == t0, "new: hook returned in 0 model ms")
    h.advance(window)                          # readout window passes
    check(h.diag(0) == 1 and len(h.audible) == 1,
          "new: sound started despite 100ms RPC > 77ms window")
    check(abs(h.audible[0][0] - (t0 + total_delay)) < 1e-9,
          f"new: ev15 at +{h.audible[0][0] - t0:.0f}ms (consumer)")
    print(f"NEW design: hook block=0ms ev15_t="
          f"+{h.audible[0][0] - t0:.0f}ms trig={h.diag(0)} "
          f"audible=True (PASS)")
    h.finish_sound()
    print("red-on-old control OK")


def test_short_exposure_rpc_delay():
    # Design 10.2: 30 ms/step (120 ms open) vs 77 ms and 8 ms.
    for window in (77.0, 8.0):
        h = host_harness(rpc_ms=30.0)
        t0 = h.now
        marks = []
        h.schedule(window, "readout",
                   lambda when, m=marks: m.append(when))
        check(h.exp(6) == 1, f"exp6 signal window={window}")
        check(h.now == t0 and not h.events and not h.timer_arms,
              "hook: zero RPC, zero timer, zero model time")
        check(h.pending() == P_PLAY, "pending PLAY queued")
        h.advance(window)
        check(marks == [t0 + window], "readout event dispatched")
        check(h.diag(0) == 1 and h.host_state() == 2,
              f"consumer completed open, window={window}")
        check(abs(h.audible[0][0] - (t0 + 120)) < 1e-9,
              "ev15 after 4x30ms consumer RPC, not swallowed")
        check([a for _t, _i, a, _c, _r in h.timer_arms] == [700],
              "only watchdog arm (100ms sound + 600)")
        h.finish_sound()
        check(h.diag(1) == 1, "fin after completion")
    print("short exposure RPC delay (77/8ms) OK")


def test_boot_first_shot():
    files = {"A:\\Z6\\SOUND.CFG": config(1),
             "A:\\SHUTTER\\1.WAV": wav(frames=4800)}
    h = Harness(files, rpc_ms=30.0)
    check(h.init() == 1, "init")
    check(h.value() == "1" and h.host_state() == 0,
          "boot stage idle")
    check(h.diag(7) == 0, "cons=0 at boot stage (no consumer run yet)")
    check(not h.events and not h.timer_arms and h.signals == 0,
          "boot: no stock audio, no timer, no signal")
    # first shot immediately: no 2.5s wait, no 400/500ms timers
    check(h.exp(6) == 1, "first shot signals")
    h.advance(77)
    check(h.diag(0) == 1 and h.host_state() == 2,
          "first shot after boot sounds")
    check([ms for _t, _i, ms, _c, _r in h.timer_arms] == [700],
          f"timer arms only watchdog: {h.timer_arms}")
    check(all(ms not in (2500, 400, 500)
              for _t, _i, ms, _c, _r in h.timer_arms),
          "no 2.5s/400ms/500ms timer anywhere")
    # consumer creation shape: template copy + name + client fields
    client = h.snd_word(56)
    check(client == h.client and client != 0, "client published")
    desc = bytes(h.uc.mem_read(client + 0x40, 0x1C))
    check(desc[:0x10] == bytes(range(0x40, 0x50)),
          "descriptor template copied")
    check(desc[0x10:0x18] == b"Z6SOUND\0", "client name Z6SOUND")
    check(struct.unpack("<i", h.uc.mem_read(client + 0x5C, 4))[0] == -1,
          "client+0x5c = -1")
    # load task then interval task created in INIT, both
    # signalled at finalize, host consumer created by the load
    # task's stage, then the first shot
    check([c[1] for c in h.task_calls] ==
          ["event_create", "task_create", "task_start",
           "event_create", "task_create", "task_start",
           "interval_signal", "worker_signal",
           "event_create", "task_create",
           "task_start", "signal"],
          f"task API order {h.task_calls}")
    h.finish_sound()
    # bad config -> OFF, no consumer until a stage happens
    h2 = Harness({"A:\\Z6\\SOUND.CFG": b"Z6SC\x01\x00\x00\x00",
                  "A:\\SHUTTER\\1.WAV": wav()})
    h2.init()
    check(h2.value() == "OFF" and h2.diag(7) == 0
          and h2.worker_client is None,
          "bad CRC config OFF, no consumer, no load task")
    print("boot first shot OK")


def test_server_rejection_and_af_yield():
    # readout-window ev14 rejection: exposure request retained
    # (not dropped, no timer/retry), next exp6 coalesces + plays
    h = host_harness(rpc_ms=30.0)
    h.fail_once = {EV14}
    h.exp(6)
    h.advance(77)
    check(h.diag(0) == 0 and h.err_step() == 1
          and h.host_state() == 4, "ev14 reject: err1, error state")
    check(bytes(h.uc.mem_read(BEEP_STATE, 3)) == b"\0\0\0"
          and h.srv() == 0, "beep bytes cleared, server idle")
    check(EV16 not in h.ev_addrs(), "no ev16 cleanup on idle server")
    check(not h.timer_arms, "no retry/watchdog timer on failure")
    check(h.retained(), "ev14 reject: exposure request retained")
    play_and_check(h, via="exp")
    check(not h.retained() and h.diag(0) == 1,
          "retained + fresh exp6 coalesced to one play")
    h.finish_sound()
    # mid-open preview failures: discarded (no retention),
    # ev16 cleanup only because server non-idle
    for fail, step in ((EV17, 2), (EV1A, 3), (EV15, 4)):
        h = host_harness()
        h.fail_once = {fail}
        check(h.trigger(1) == 0, "preview queued")
        h.pump()
        check(h.err_step() == step and h.host_state() == 4,
              f"fail {EV_NAMES[fail]} err_step {step}")
        check(h.ev_addrs()[-1] == EV16 and h.srv() == 0,
              "ev16 cleanup returned server to idle")
        check(bytes(h.uc.mem_read(BEEP_STATE, 3)) == b"\0\0\0",
              "beep cleared on open failure")
        check(not h.retained() and h.pending() == 0,
              "preview ev failure discards, nothing retained")
        play_and_check(h)
        h.finish_sound()
    # server table rejection: server playing (2), ev14 must reject
    h = host_harness()
    h.set_srv(2)
    check(h.trigger(0) == 0, "trigger queued")
    h.pump()
    check(h.events[0][0] == EV14 and not h.events[0][3],
          "ev14 rejected by server table in state 2")
    check(h.err_step() == 1 and h.srv() == 3,
          "cleanup ev16: playing -> stopping")
    check(h.retained(), "play ev14 reject retained")
    h.advance(STOP_LATENCY_MS)
    # stop completion item_cb DONE re-drives the retained play
    check(h.srv() == 2 and h.diag(0) == 1 and h.host_state() == 2
          and not h.retained(),
          "DONE re-drove retained play exactly once")
    h.finish_sound()
    # AF/stock beep in progress: yield, busy++, zero ev calls
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    check(h.trigger(1) == 0, "preview queued while AF beep")
    h.pump()
    check(not h.events and h.diag(2) == 1 and h.err_step() == 5
          and h.host_state() == 0 and not h.retained()
          and h.pending() == 0,
          "AF preview busy yield, no ev, busy++, discarded")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    play_and_check(h)
    # OFF during playback: ev16 once, settle to stock idle
    check(h.stop() == 0, "stop async")
    h.pump()
    check(h.ev_addrs()[-1] == EV16 and h.host_state() == 3,
          "stop truncates via consumer")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 0 and h.srv() == 0
          and bytes(h.uc.mem_read(BEEP_STATE, 3)) == b"\0\0\0",
          "stock idle after OFF settle")
    check(h.trigger(0) == 1, "trigger while OFF = BUSY")
    print("server rejection / AF yield OK")

def test_retained_short_exposure_busy():
    """1/13 readout: consumer runs inside the occupied window.

    Timeline (consumer wake delay 5 ms, beep bytes occupied
    until t0+90): exp6 t0, attempt t0+5 busy-yield -> retained;
    exp7 t0+77 wake-only, attempt t0+82 still occupied ->
    retained again (busy/err not inflated); safety15 t0+100
    wake-only, attempt t0+105 plays exactly once.  Hook does
    zero RPC / zero timer throughout (exp() asserts it).
    """
    # RED-ON-OLD对照: same timeline under the old discard logic
    # (busy yield drops the shot, exp7 short queues nothing,
    # safety15 only clears the latch) must stay silent, busy=1.
    old_pending, old_busy, old_audible = False, 0, 0
    for t, what in ((0, "exp6"), (5, "attempt"), (77, "exp7"),
                    (100, "safety15")):
        if what == "exp6":
            old_pending = True
        elif what == "attempt" and old_pending:
            old_pending = False       # discarded once, no retain
            if t < 90:                # readout occupied
                old_busy += 1
            else:
                old_audible += 1
        # exp7 (77 ms < 1000) and safety15 queue/wake nothing old
    print(f"RED-ON-OLD retained scenario: audible={old_audible} "
          f"busy={old_busy} pending={old_pending} (expected silent)")
    check(old_audible == 0 and old_busy == 1 and not old_pending,
          "old discard logic must be silent on this timeline")

    h = host_harness()
    h.consumer_delay_ms = 5.0
    t0 = h.now
    h.occupy_beep_until(t0 + 90)
    check(h.exp(6) == 1, "exp6 signals consumer once")
    check(h.now == t0 and not h.events and not h.timer_arms
          and h.pending() == P_PLAY, "hook: zero RPC/timer/time")
    h.advance(5)                      # consumer attempt in readout
    check(h.retained() and h.diag(0) == 0 and h.diag(2) == 1
          and h.err_step() == 5 and not h.events
          and not h.timer_arms and h.diag(7) == 1,
          "busy yield retained, busy=1 err5, no ev/timer, cons=1")
    h.advance_to(t0 + 77)             # 1/13 exposure end
    check(h.exp(7) == 1, "exp7 wake-only signal for retained")
    check(h.pending() == P_PLAY and not h.events,
          "exp7 queued nothing new, hook zero RPC")
    h.advance(5)                      # re-attempt, still occupied
    check(h.retained() and h.diag(0) == 0 and h.diag(2) == 1
          and h.err_step() == 5 and h.diag(7) == 2,
          "retained re-attempt: busy/err kept, cons=2, still held")
    h.advance_to(t0 + 100)            # readout settled at +90
    check(h.exp(15) == 1, "safety15 wake-only signal")
    h.advance(5)
    check(h.diag(0) == 1 and len(h.audible) == 1
          and abs(h.audible[0][0] - (t0 + 105)) < 1e-9
          and h.host_state() == 2 and not h.retained()
          and h.pending() == 0 and h.diag(2) == 1
          and h.err_step() == 0,
          "retained request audible exactly once after settle")
    check([ms for _t, _i, ms, _c, _r in h.timer_arms] == [700],
          "only timer arm ever is the post-ev15 watchdog")
    h.finish_sound()
    check(h.diag(1) == 1, "fin after retained play")
    # safety16 is the same wake-only re-drive; with nothing
    # retained it signals nothing and kills nothing
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    h.exp(6)
    h.pump()
    check(h.retained() and h.diag(2) == 1, "retained for ev16")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    check(h.exp(16) == 1, "exp16 wake-only signal for retained")
    h.pump()
    check(h.diag(0) == 1 and h.host_state() == 2
          and not h.retained(), "exp16 re-drove retained play")
    check(h.exp(16) == 0 and h.host_state() == 2,
          "exp16 with nothing retained: no signal, no kill")
    h.finish_sound()
    print("retained short exposure (busy, 7/15/16 wake) OK")


def test_retained_ev_reject():
    # ev14 reject window through readout, then safety16 plays
    h = host_harness()
    h.consumer_delay_ms = 5.0
    t0 = h.now
    h.reject_until = {EV14: t0 + 90}
    h.exp(6)
    h.advance(5)
    check(h.retained() and h.diag(0) == 0 and h.err_step() == 1
          and h.diag(2) == 0 and EV16 not in h.ev_addrs()
          and not h.timer_arms,
          "ev14 reject retained, err1, no ev16/timer")
    h.advance_to(t0 + 77)
    check(h.exp(7) == 1, "exp7 wake-only")
    h.advance(5)
    check(h.retained() and h.diag(0) == 0 and h.err_step() == 1
          and h.ev_addrs() == [EV14, EV14],
          "ev14 re-reject: err_step kept at first failure")
    h.advance_to(t0 + 100)
    check(h.exp(16) == 1, "safety16 wake-only")
    h.advance(5)
    check(h.diag(0) == 1 and len(h.audible) == 1
          and h.err_step() == 0 and not h.retained(),
          "ev-reject retained request plays once after window")
    h.finish_sound()
    # ev15 rejection (accepted open, start rejected): retained,
    # cleanup ev16 already returned the server to idle
    h = host_harness()
    h.fail_once = {EV15}
    check(h.trigger(0) == 0, "play queued")
    h.pump()
    check(h.retained() and h.diag(0) == 0 and h.err_step() == 4
          and h.ev_addrs()[-1] == EV16 and h.srv() == 0,
          "ev15 reject retained err4, server cleaned to idle")
    check(h.exp(15) == 1, "safety15 wake-only")
    h.pump()
    check(h.diag(0) == 1 and h.host_state() == 2
          and not h.retained(), "ev15-retained plays on safety15")
    h.finish_sound()
    print("retained ev-reject OK")


def test_preview_busy_discards_no_late():
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    check(h.trigger(1) == 0, "preview queued while occupied")
    h.pump()
    check(h.diag(2) == 1 and h.err_step() == 5
          and not h.retained() and h.pending() == 0
          and not h.events, "preview busy discards")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    check(h.exp(7) == 0 and h.exp(15) == 0 and h.exp(16) == 0,
          "state events wake nothing after preview discard")
    h.pump()
    check(h.diag(0) == 0 and not h.events, "no late preview play")
    check(h.trigger(1) == 0, "preview again")
    h.pump()
    check(h.diag(0) == 1 and h.host_state() == 2,
          "fresh preview plays")
    h.finish_sound()
    print("preview busy discard OK")


def test_stop_and_stage_clear_retained():
    # STOP clears retained: no late play on any state event
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    h.exp(6)
    h.pump()
    check(h.retained(), "retained before STOP")
    check(h.stop() == 0, "stop async")
    check(not h.retained() and h.pending() == P_STOP,
          "STOP producer cleared retained flag+bit")
    h.pump()
    check(h.host_state() == 0 and h.pending() == 0,
          "consumer STOP settled idle")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    check(h.exp(7) == 0 and h.exp(15) == 0 and h.exp(16) == 0,
          "no wake after STOP cleared retained")
    h.pump()
    check(h.diag(0) == 0 and not h.events, "no late play after STOP")
    # stage-swap clears retained: old request must not play new PCM
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    h.exp(6)
    h.pump()
    check(h.retained(), "retained before stage-swap")
    check(h.stage_direct(38400, fill=0x22) == 0, "stage new sound")
    check(not h.retained() and h.pending() == 0,
          "stage-swap cleared retained")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    check(h.exp(7) == 0 and h.exp(15) == 0 and h.exp(16) == 0,
          "no wake after stage-swap")
    h.pump()
    check(h.diag(0) == 0 and not h.events,
          "no late play of new sound from old request")
    check(h.trigger(1) == 0, "preview new sound")
    h.pump()
    check(h.diag(0) == 1 and h.audible[-1][1] == 38400,
          "fresh preview plays staged sound")
    h.finish_sound()
    print("STOP/stage clear retained OK")


def test_retained_coalesce_and_long_end():
    # retained + second exp6 while still occupied: one request,
    # busy counted once, one play after settle
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    h.exp(6)
    h.pump()
    check(h.retained() and h.diag(2) == 1 and h.diag(6) == 1,
          "first shot retained")
    check(h.exp(6) == 1, "second exp6 signals (coalesce)")
    h.pump()
    check(h.retained() and h.diag(2) == 1 and h.diag(6) == 2
          and h.diag(0) == 0,
          "coalesced re-attempt: busy still 1, no play yet")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    check(h.exp(15) == 1, "safety15 wake")
    h.pump()
    check(h.diag(0) == 1 and len(h.audible) == 1
          and not h.retained(), "coalesced shots play exactly once")
    check(h.exp(7) == 0, "short exp7 after play: no double")
    h.finish_sound()
    # long exposure, start retained: end event re-drives the
    # retained start instead of queueing a second sound
    h = host_harness()
    t0 = h.now
    h.occupy_beep_until(t0 + 90)
    h.exp(6)
    h.pump()
    check(h.retained(), "long-exposure start retained")
    h.advance(1500)
    check(h.exp(7) == 1 and h.pending() == P_PLAY,
          "long exp7 wake-only for retained start, no 2nd queue")
    h.pump()
    check(h.diag(0) == 1 and len(h.audible) == 1
          and not h.retained(),
          "long retained start sounds once at end, not twice")
    h.finish_sound()
    check(h.exp(7) == 0 and h.diag(0) == 1,
          "no further end sound")
    print("retained coalesce / long-end OK")


def test_retained_done_and_midconsumer_injection():
    # item_cb DONE re-drives retained (snapshot DONE|PLAY)
    h = host_harness()
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    h.exp(6)
    h.pump()
    check(h.retained(), "retained before DONE")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    rc, rpcs, arms, sigs, dt = h.producer(ITEM_CB)
    check(rpcs == 0 and arms == 0 and sigs == 1
          and h.pending() == P_DONE | P_PLAY,
          "item_cb DONE queues + signals, zero RPC/timer")
    h.pump()
    check(h.diag(0) == 1 and h.host_state() == 2
          and not h.retained(), "DONE re-drove retained play")
    h.finish_sound()
    # Lost-wake injection: a fresh exp6 producer preempts the
    # consumer mid-ev14 (pending set + signal while running);
    # the attempt then fails and retains, the drain exits, and
    # the latched wake must re-run the consumer and play once.
    # (A true strex-failure injection between ldrex/strex is
    # not supported by this single-thread Unicorn harness; the
    # atomic loops are exercised on every producer/consumer
    # pending update above.)
    h = host_harness()
    h.fail_once = {EV14}

    def inject_play(hh):
        hh.uc.mem_write(SND_STATE + 44, struct.pack(
            "<I", hh.pending() | P_PLAY))
        hh._signal(hh.client, 1)
    h.inject_at_rpc[EV14] = inject_play
    h.exp(6)
    runs = h.consumer_runs
    h.pump()
    check(h.diag(0) == 1 and len(h.audible) == 1
          and h.ev_addrs().count(EV14) == 2
          and h.consumer_runs == runs + 2
          and not h.retained() and h.err_step() == 0,
          "mid-consumer injection + retain: latched wake played once")
    h.finish_sound()
    print("retained DONE / mid-consumer injection OK")


def test_diag_cons_run_count():
    h = host_harness()
    check(h.diag(7) == 0 and h.consumer_runs == 0,
          "cons=0 after stage (creation does not count)")
    check(h.trigger(0) == 0, "play queued")
    h.pump()
    check(h.diag(7) == 1 and h.consumer_runs == 1,
          "cons increments per consumer drain entry")
    check(h.exp(15) == 0 and h.diag(7) == 1,
          "no wake, no cons increment")
    h.finish_sound()                  # item_cb + watchdog wakes
    check(h.diag(7) == h.consumer_runs % 256
          and h.consumer_runs == 3,
          f"cons tracks runs incl DONE/WD: cons={h.diag(7)} "
          f"runs={h.consumer_runs}")
    print("diag cons run-count OK")


def test_retained_burst_replay_and_long_end():
    # Burst replay (F_REPLAY intent) ev-rejected at settle:
    # retained, replay diag counted once, plays on safety15.
    # (Busy cannot bite here: settle clears beep bytes first.)
    h = host_harness(nbytes=76800)          # 400 ms sound
    play_and_check(h)
    h.advance(150)
    h.exp(6)
    h.pump()
    check(h.host_state() == 3 and h.diag(3) == 1,
          "burst truncate, replay intent")
    h.fail_once = {EV14}
    h.advance(STOP_LATENCY_MS)
    check(h.retained() and h.diag(0) == 1 and h.diag(5) == 1
          and h.diag(2) == 0 and h.err_step() == 1,
          "burst replay ev14-reject retained, replay=1 err1")
    check(h.exp(15) == 1, "safety15 wake for retained replay")
    h.pump()
    check(h.diag(0) == 2 and h.diag(5) == 1 and not h.retained()
          and h.host_state() == 2,
          "retained burst replay plays once, replay diag not doubled")
    h.finish_sound()
    # Long exposure end sound busy at exp7: end request retained,
    # safety15 completes the second sound (start already played)
    h = host_harness()
    t0 = h.now
    h.exp(6)
    h.pump()
    check(h.diag(0) == 1, "long start played")
    h.finish_sound()
    h.advance_to(t0 + 1500)
    h.uc.mem_write(BEEP_STATE, b"\x01\0\0")
    check(h.exp(7) == 1 and h.pending() == P_PLAY,
          "long exp7 queues end sound (nothing retained yet)")
    h.pump()
    check(h.retained() and h.diag(0) == 1 and h.diag(2) == 1,
          "long end busy retained")
    h.uc.mem_write(BEEP_STATE, b"\0\0\0")
    check(h.exp(15) == 1, "safety15 wake for retained end")
    h.pump()
    check(h.diag(0) == 2 and len(h.audible) == 2
          and not h.retained(), "long end retained plays second sound")
    h.finish_sound()
    print("retained burst replay / long end OK")



def test_burst_truncate_replay():
    h = host_harness(nbytes=76800)          # 400 ms sound
    play_and_check(h)
    t0 = h.audible[0][0]
    h.advance(150)
    check(h.exp(6) == 1, "second shot signals")
    h.pump()
    check(h.host_state() == 3 and h.diag(3) == 1,
          "burst: stopping, trunc=1")
    check(h.ev_addrs().count(EV16) == 1, "ev16 exactly once")
    h.advance(STOP_LATENCY_MS)              # stop_done -> settle
    check(h.host_state() == 2 and h.diag(0) == 2
          and h.diag(5) == 1 and h.diag(1) == 1,
          "replay after settle: trig2 replay1 fin1")
    check(abs(h.audible[1][0] - (t0 + 160)) < 1e-9,
          "replay starts at stop completion, no software delay")
    # watchdog slot still held by first playback: replay arm fails
    # busy and must not overwrite the original deadline
    check(h.timer_arms[-1][2:] == (1000, h.timer_arms[-1][3], 0),
          f"replay watchdog arm busy-rejected {h.timer_arms}")
    check(h.timers[0x0E][0] == t0 + 1000, "old watchdog deadline kept")
    h.advance(400)                          # replay completes
    check(h.host_state() == 0 and h.diag(1) == 2, "replay fin")
    h.advance(440)                          # old watchdog fires idle
    check(h.diag(4) == 0 and h.host_state() == 0,
          "watchdog in idle swallowed, no forced release")
    # third shot during STOPPING merges into one replay
    h = host_harness(nbytes=76800)
    play_and_check(h)
    h.advance(150)
    h.exp(6)
    h.pump()
    check(h.host_state() == 3, "stopping after burst shot")
    h.advance(5)
    h.exp(6)                                # third shot, stopping
    h.pump()
    check(h.ev_addrs().count(EV16) == 1,
          "shot during STOPPING: no second ev16")
    h.advance(5)                            # stop_done
    check(h.diag(0) == 2 and h.host_state() == 2,
          "merged intent replays exactly once")
    h.finish_sound()
    # preview takes the same truncate path (preview-after intent)
    h = host_harness(nbytes=76800)
    play_and_check(h)
    h.advance(100)
    check(h.trigger(1) == 0, "preview queued while playing")
    h.pump()
    check(h.host_state() == 3 and h.diag(3) == 1,
          "preview truncates like burst")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 2 and h.diag(0) == 2
          and h.diag(5) == 0, "preview replay (replay diag is PLAY)")
    h.finish_sound()
    print("burst truncate+replay OK")



def test_natural_completion_settle_no_release():
    # Re-audit 2026-12-15: f477 settle ev16 release was a
    # no-op (stock self-releases, srv=0 at settle) with a
    # watchdog-preempt hazard; release logic removed, and
    # the power-pop diag counters with it in the clean
    # release.  Natural completion settles straight to
    # idle with no ev16 whether srv is still 2 or already
    # 0; core au_diag fin counts each settle once.
    h = host_harness(nbytes=76800)          # 400 ms sound
    h.srv_hold_on_done = True
    play_and_check(h)
    h.advance(400)                          # aubuff_done, srv=2
    check(h.ev_addrs().count(EV16) == 0,
          "settle sends no ev16 release (removed)")
    check(h.host_state() == 0 and h.diag(1) == 1,
          "idle at settle, fin once")
    # srv already 0 on completion (stock self-release model)
    h = host_harness(nbytes=76800)
    play_and_check(h)
    h.finish_sound()
    check(h.ev_addrs().count(EV16) == 0 and h.host_state() == 0
          and h.srv() == 0 and h.diag(1) == 1,
          "released server: settle is a no-op, no ev16, fin once")
    print("natural completion settle (no release) OK")


def test_completion_loss_watchdog_timer_busy():
    # item_cb/AUBUFF completion lost: watchdog force-releases
    h = host_harness()                      # 100 ms, wd at +700
    h.completion_loss = True
    play_and_check(h)
    t0 = h.audible[0][0]
    h.advance(699)
    check(h.host_state() == 2 and h.diag(1) == 0,
          "still playing before watchdog")
    h.advance(1)                            # wd fires at t0+700
    check(h.now == t0 + 700 and h.diag(4) == 1
          and h.err_step() == 7 and h.host_state() == 0,
          "watchdog forced release at duration+600")
    check(h.ev_addrs()[-1] == EV16 and h.srv() == 3,
          "force release sent ev16")
    h.advance(STOP_LATENCY_MS)
    check(h.srv() == 0, "stop completion after watchdog")
    play_and_check(h)                       # next shot can play
    h.finish_sound()
    # watchdog during STOPPING (stop completion lost): replay dropped
    h = host_harness(nbytes=76800)
    play_and_check(h)
    h.advance(150)
    h.stop_loss = True
    h.exp(6)
    h.pump()
    check(h.host_state() == 3, "stopping, stop completion will be lost")
    h.advance(850)                          # wd at t0+1000
    check(h.diag(4) == 1 and h.host_state() == 0
          and h.diag(0) == 1, "wd in STOPPING: replay dropped")
    h.deliver_stop_done()                   # late completion arrives
    h.pump()
    check(h.srv() == 0 and h.diag(0) == 1, "late done: no replay")
    play_and_check(h)
    h.finish_sound()
    # timer slot busy (stock holds 0x0e): arm returns 0, playback
    # unaffected, completion via item_cb still settles
    h = host_harness()
    h.preoccupy_timer(0x0E, 10000)
    play_and_check(h)
    check(h.timer_arms[-1][4] == 0, "watchdog arm busy -> 0")
    h.advance(150)
    check(h.host_state() == 0 and h.diag(1) == 1,
          "item_cb settle without watchdog")
    # timer busy + item_cb lost: next PLAY settle check recovers
    h = host_harness()
    h.preoccupy_timer(0x0E, 10000)
    h.item_cb_loss = True
    play_and_check(h)
    h.advance(1000)                         # completion evidence only
    check(h.host_state() == 2 and h.diag(1) == 0,
          "no settle without item_cb/watchdog yet")
    play_and_check(h, via="exp")            # settle check + new open
    check(h.diag(1) == 1 and h.diag(0) == 2,
          "next PLAY recovered and replayed")
    h.advance(150)
    check(h.host_state() == 0 and h.diag(1) == 2, "second fin")
    print("completion loss / watchdog / timer busy OK")


def test_long_exposure_and_safety():
    # >=1000 ms: start + end; 999 ms: start only (boundary)
    for dt, want_end in ((999, False), (1000, True), (5000, True)):
        h = host_harness()
        t0 = h.now
        h.exp(6)
        h.pump()
        check(h.diag(0) == 1, "long exp start sounds")
        h.finish_sound()                    # now = t0+800
        h.advance(t0 + dt - h.now)
        sigs = h.exp(7)
        if want_end:
            check(sigs == 1 and h.pending() == P_PLAY,
                  f"exp7 at {dt}ms queues end sound")
            h.pump()
            check(h.diag(0) == 2 and h.host_state() == 2,
                  "long exp end sounds")
            h.finish_sound()
        else:
            check(sigs == 0 and h.pending() == 0,
                  f"exp7 at {dt}ms: no end sound")
            check(h.diag(0) == 1, "short exp single sound")
    # event 15 during playback: no kill, no RPC, clears F_EXP only
    h = host_harness()
    h.exp(6)
    h.pump()
    ev0 = len(h.events)
    check(h.exp(15) == 0 and len(h.events) == ev0
          and h.host_state() == 2, "ev15 while playing: no stop")
    h.finish_sound()
    h.advance(5000)
    check(h.exp(7) == 0 and h.diag(0) == 1,
          "ev15 cleared exposure latch: no late double")
    # ev15 idle: nothing at all (no safety release, no timer)
    check(h.exp(15) == 0 and not h.pending()
          and all(ms == 700 for _t, _i, ms, _c, _r in h.timer_arms),
          "ev15 idle is a no-op")
    print("long exposure / safety OK")


def test_signal_coalescing():
    # PLAY+PREVIEW same snapshot: one consumer run, one sound
    h = host_harness()
    h.exp(6)
    check(h.trigger(1) == 0, "preview queued same snapshot")
    check(h.pending() == P_PLAY | P_PREVIEW, "pending merged")
    runs = h.consumer_runs
    h.pump()
    check(h.consumer_runs == runs + 1 and h.diag(0) == 1,
          "signals coalesced: one drain, one play")
    h.finish_sound()
    # STOP wins over PLAY/PREVIEW in every producer order
    import itertools
    for order in itertools.permutations(("play", "preview", "stop")):
        h = host_harness()
        for what in order:
            if what == "play":
                h.exp(6)
            elif what == "preview":
                h.trigger(1)
            else:
                h.stop()
        h.pump()
        check(h.diag(0) == 0 and not h.events
              and h.host_state() == 0,
              f"STOP wins order={order}")
    # producer preempts mid-consumer (at ev15): drain loop takes it
    h = host_harness(nbytes=76800)

    def inject_play(hh):
        hh.uc.mem_write(SND_STATE + 44, struct.pack(
            "<I", hh.pending() | P_PLAY))
        hh._signal(hh.client, 1)
    h.inject_at_rpc[EV15] = inject_play
    check(h.trigger(0) == 0, "first play queued")
    runs = h.consumer_runs
    h.pump()
    # drain loop took the injected PLAY in the first invocation;
    # the latched event bit then re-runs the callback once with
    # empty pending (trampoline 0x21 wait), which must not play
    check(h.consumer_runs <= runs + 2 and h.pending() == 0,
          "mid-consumer PLAY taken by drain loop, not lost")
    check(h.host_state() == 3 and h.diag(3) == 1,
          "injected PLAY truncated the just-started sound")
    h.advance(STOP_LATENCY_MS)
    check(h.diag(0) == 2 and h.host_state() == 2,
          "injected PLAY replayed at settle, not lost")
    h.finish_sound()
    h.pump()                                # latched wake re-run
    check(h.diag(0) == 2, "latched wake with empty pending: no play")
    # PLAY+STOP injected mid-consumer: STOP wins, no replay
    h = host_harness(nbytes=76800)

    def inject_play_stop(hh):
        hh.uc.mem_write(SND_STATE + 44, struct.pack(
            "<I", hh.pending() | P_PLAY | P_STOP))
        # stop producer also clears enabled
        flags = hh.snd_word(16) & ~1
        hh.uc.mem_write(SND_STATE + 16, struct.pack("<I", flags))
        hh._signal(hh.client, 1)
    h.inject_at_rpc[EV15] = inject_play_stop
    h.trigger(0)
    h.pump()
    check(h.host_state() == 3, "STOP truncated just-started sound")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 0 and h.diag(0) == 1,
          "STOP won: no replay")
    print("signal coalescing OK")


def test_host_edges():
    h = Harness()
    check(h.trigger(1) == 3, "preview no state = ERR_STATE")
    check(h.stop() == 3, "stop no state = ERR_STATE")
    check(h.call(STAGE, 0, 100) == 2, "stage null")
    check(h.call(STAGE, HEAP, 3) == 2, "stage tiny")
    check(h.call(STAGE, HEAP, 0x40004) == 2, "stage oversize")
    check(h.call(STAGE, HEAP + 2, 100) == 2, "stage unaligned")
    check(h.host_state() == 0xFF, "no state after bad stages")
    # consumer creation failure: stage SVC err9, next stage retries
    h.task_create_fail = True
    check(h.stage_direct(19200) == 5 and h.err_step() == 9
          and h.diag(7) == 0, "task create fail: SVC err9")
    check([c[1] for c in h.task_calls][-2:] ==
          ["task_delete", "event_delete"], "create failure cleanup")
    check(h.trigger(0) == 1, "trigger with no consumer = BUSY")
    check(h.stage_direct(19200) == 0 and h.diag(7) == 0,
          "user-driven re-stage creates consumer")
    # event create failure likewise
    h2 = Harness()
    h2.event_create_fail = True
    check(h2.stage_direct(19200) == 5 and h2.err_step() == 9,
          "event create fail: SVC err9")
    check(h2.stage_direct(19200) == 0, "re-stage after event fail")
    # PCM malloc failure while playing (pending buffer): err6
    play_and_check(h)
    h.malloc_fail_next = True
    check(h.stage_direct(38400) == 5 and h.err_step() == 6,
          "pending PCM malloc fail err6")
    h.finish_sound()
    # stage while playing: pending swap, preview plays new PCM
    h = host_harness(nbytes=76800)
    play_and_check(h)
    check(h.stage_direct(38400, fill=0x22) == 0,
          "stage while playing")
    check(h.snd_word(8) == 76800 and h.snd_word(52) == 38400,
          "active kept, pending staged")
    check(h.trigger(1) == 0, "preview new sound")
    h.pump()
    check(h.host_state() == 3, "preview truncates old")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 2 and h.snd_word(8) == 38400
          and h.audible[-1][1] == 38400,
          "settle swapped pending PCM and played it")
    h.finish_sound()
    # diag/state packing after a burst scenario
    h = host_harness(nbytes=76800)
    play_and_check(h)
    h.advance(150)
    h.exp(6)
    h.pump()
    h.advance(STOP_LATENCY_MS)
    h.finish_sound()
    check([h.diag(i) for i in range(7)] == [2, 2, 0, 1, 0, 1, 1]
          and h.diag(7) == h.consumer_runs % 256,
          f"diag trig/fin/busy/trunc/wd/replay/ev6/cons(runs) "
          f"{[h.diag(i) for i in range(8)]} runs={h.consumer_runs}")
    check(h.diag(8) == 0, "diag out of range")
    st = h.call(STATE_Q)
    check(st & 0xFF == 0 and (st >> 16) & 1 == 1,
          "state packing idle+enabled")
    print("host edges OK")


def test_slow_coexist():
    h = host_harness()
    stub = HEAP + 0x1000
    h.uc.mem_write(stub, struct.pack("<H", 0x4770))   # bx lr
    orig_hook = h.hook

    def hook(uc, addr, size, _):
        if addr == stub:
            h.slow_cb_calls.append(uc.reg_read(UC_ARM_REG_R1))
        orig_hook(uc, addr, size, _)
    h.uc.hook_add(UC_HOOK_CODE, hook, begin=stub, end=stub)
    check(h.call(EXP_REGISTER, stub | 1, 0x1234) == 0, "exp register")
    ev0 = len(h.events)
    h.call(EXP_START_WRAP, 0)       # stock busy-set + dispatch
    check(len(h.events) == ev0, "dispatch hook: zero audio RPC")
    check(h.slow_cb_calls == [6], f"slow cb {h.slow_cb_calls}")
    check(h.pending() == P_PLAY, "audio queued by dispatch")
    h.pump()
    check(h.diag(0) == 1 and h.host_state() == 2,
          "consumer sounds after dispatch")
    h.finish_sound()
    print("slow coexist OK")


# ---------------------------------------------------------------------
def test_menu_preview_and_switch():
    files = {"A:\\SHUTTER\\1.WAV": wav(),
             "A:\\SHUTTER\\2.WAV": wav(rate=44100, ch=1, bits=24,
                                       frames=4410),
             "A:\\SHUTTER\\3.WAV": b"not a wav at all........"}
    h = Harness(files)
    check(h.init() == 1, "init")
    check(h.state_word(0) == 0x5A365539, "magic Z6U9")
    d = h.desc_fields()
    check(d["order"] == 400 and d["summary"] == 0, f"desc {d}")  # 快门声 main row
    # label is a {cn,en} pointer table (flags bit1)
    _cn = struct.unpack("<I", h.uc.mem_read(d["label"], 4))[0]
    label = bytes(h.uc.mem_read(_cn, 8))
    check(label.decode("utf-16-le").rstrip("\0") == "快门声",
          f"label {label!r}")
    check(h.value() == "OFF", "default OFF (no config)")
    check(h.diag(7) == 0 and not h.events, "no consumer/sound at boot OFF")
    # cycle to 1: load+stage (consumer created), preview queued
    h.action()
    check(h.value() == "1", "value 1")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(1),
          "config persisted")
    check(h.diag(7) == 0 and not h.events
          and h.pending() == P_PREVIEW,
          "preview async-queued, consumer not yet run")
    check("A:\\Z6\\SOUND.LOG" not in h.files,
          "clean release: cycle writes config only, no SOUND.LOG")
    h.pump()
    check(h.ev_addrs() == [EV14, EV17, EV1A, EV15],
          f"open sequence {h.events}")
    check(h.events[0][1] == (0x01010502, 4800 * 4, 0), "ev14 payload")
    check(h.events[1][1] == (2, 1, 0x12, 0, 0, 0, 0, 0), "ev17 payload")
    check(h.events[2][1][1:] == (4800 * 4, 1, 0, 0, 0), "ev1a payload")
    check(h.events[3][1] == (2, 0x1006BA89), "ev15 progress cb")
    check(EV16 not in h.ev_addrs(), "open success never sends ev16")
    check(h.host_state() == 2, "playing after preview")
    pcm = h.staged_pcm()
    peak = max(abs(x) for x in pcm)
    check(28000 < peak <= 32767, f"normalized peak {peak}")
    # burst while preview sounds: truncate + replay (not ignore)
    h.exp(6)
    h.pump()
    check(h.host_state() == 3 and h.diag(3) == 1, "burst truncates")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 2 and h.diag(0) == 2, "burst replays")
    h.finish_sound()
    check(h.host_state() == 0 and h.diag(1) == 2,
          "idle after completion (no re-arm state)")
    check(h.srv() == 0
          and bytes(h.uc.mem_read(BEEP_STATE, 3)) == b"\0\0\0",
          "channel released between shots")
    # every shot is a full consumer open now
    for _ in range(2):
        ev0 = len(h.events)
        h.exp(6)
        h.pump()
        check(h.ev_addrs(ev0) == [EV14, EV17, EV1A, EV15],
              "shot = full open in consumer")
        h.finish_sound()
    # switch to 2 while playing 1: stage pending, preview truncates,
    # settle swaps and plays 2
    h.exp(6)
    h.pump()
    check(h.host_state() == 2, "playing 1 before switch")
    h.action()
    check(h.value() == "2", "value 2")
    h.pump()
    check(h.host_state() == 3, "switch preview truncates")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 2, "preview of new sound after settle")
    pcm = h.staged_pcm()
    check(abs(len(pcm) // 2 - 4800) <= 2, f"44.1k frames {len(pcm)}")
    check(all(pcm[i] == pcm[i + 1] for i in range(0, len(pcm), 2)),
          "mono duplicated to stereo")
    h.finish_sound()
    # switch to 3 (bad wav): silent off, stop queued, idle
    h.action()
    check(h.value() == "3?", f"bad wav value {h.value()}")
    h.pump()
    check(h.host_state() == 0 and h.srv() == 0, "idle after bad file")
    # cycle to OFF
    h.action()
    check(h.value() == "OFF", "value OFF")
    h.pump()
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(0, 3, 3),
          "config OFF persisted (chosen 3 kept)")
    print("menu/preview/switch/bad-file OK")


def decode_case(name, data, want_frames=None, want_err=False):
    files = {"A:\\Z6\\SOUND.CFG": config(1),
             "A:\\SHUTTER\\1.WAV": data}
    h = Harness(files)
    h.init()
    check(not h.events and not h.timer_arms,
          f"{name}: boot touches no stock audio/timer")
    err = h.state_word(0x18)
    if want_err:
        check(err != 0, f"{name}: expected err, got 0")
        check(h.host_state() in (0, 3, 255),
              f"{name}: host {h.host_state()}")
        print(f"decode {name}: rejected err={err}")
        return
    check(err == 0, f"{name}: err {err}")
    check(h.host_state() == 0 and h.diag(7) == 0,
          f"{name}: staged idle, cons=0 before any wake")
    check(h.trigger(1) == 0, f"{name}: preview queued")
    h.pump()
    check(h.host_state() == 2, f"{name}: preview opened+playing")
    pcm = h.staged_pcm()
    frames = len(pcm) // 2
    if want_frames:
        check(abs(frames - want_frames) <= 2,
              f"{name}: frames {frames} want {want_frames}")
    peak = max(abs(x) for x in pcm)
    check(20000 < peak <= 32767, f"{name}: peak {peak}")
    h.finish_sound()
    print(f"decode {name}: frames={frames} peak={peak}")


def test_decode_matrix():
    decode_case("48k stereo s16", wav(), 4800)
    decode_case("8k mono s16", wav(rate=8000, ch=1, frames=800), 4800)
    decode_case("44.1k mono s24",
                wav(rate=44100, ch=1, bits=24, frames=4410), 4800)
    decode_case("96k stereo s32",
                wav(rate=96000, ch=2, bits=32, frames=9600), 4800)
    decode_case("48k mono float", wav(ch=1, fmt=3, bits=32, frames=4800), 4800)
    decode_case("16k stereo u8",
                wav(rate=16000, ch=2, bits=8, frames=1600), 4800)
    decode_case("extensible", wav(extensible=True), 4800)
    list_chunk = b"LIST" + struct.pack("<I", 4) + b"INFO"
    decode_case("extra LIST chunk", wav(extra=list_chunk), 4800)
    decode_case("4 channels", wav(ch=4, frames=4800), 4800)
    decode_case("long truncated", wav(frames=96000), 65536)
    decode_case("rate 4000", wav(rate=4000, frames=400), want_err=True)
    decode_case("rate 192k", wav(rate=192000, frames=4800),
                want_err=True)
    decode_case("silent", wav(peak=0), want_err=True)
    decode_case("garbage", b"\0" * 100, want_err=True)
    decode_case("empty data", wav(frames=0), want_err=True)
    # quiet source: gain capped at x8, peak 1000 -> ~8000
    h = Harness({"A:\\Z6\\SOUND.CFG": config(1),
                 "A:\\SHUTTER\\1.WAV": wav(peak=1000)})
    h.init()
    peak = max(abs(x) for x in h.staged_pcm())
    check(6000 < peak < 10000, f"gain cap peak {peak}")
    print(f"decode gain-cap: peak={peak}")


def test_volume():
    head = b"Z6SC" + bytes([1, 0])
    old = head + struct.pack(">H", crc16(head))
    h = Harness({"A:\\Z6\\SOUND.CFG": old,
                 "A:\\SHUTTER\\1.WAV": wav(frames=4800)})
    h.init()
    d = h.sub_desc(2)
    check(d["order"] == 300 and d["summary"] == 0, f"vol desc {d}")
    _cn = struct.unpack("<I", h.uc.mem_read(d["label"], 4))[0]
    label = bytes(h.uc.mem_read(_cn, 6))
    check(label.decode("utf-16-le").rstrip("\0") == "音量",
          f"vol label {label!r}")
    check(h.vol_value() == "100%", "old config defaults 100%")
    pcm100 = h.staged_pcm()
    peak100 = max(abs(x) for x in pcm100)
    mid_i = next(i for i, x in enumerate(pcm100)
                 if 2000 < abs(x) < 3500)

    def vol_preview(idx, want):
        ev0 = len(h.events)
        h.vol_set(idx)
        check(h.vol_value() == want, f"vol {want}")
        check(h.pending() == P_PREVIEW, "vol preview queued")
        h.pump()
        check(h.ev_addrs(ev0) == [EV14, EV17, EV1A, EV15],
              "vol change previews via consumer")
        h.finish_sound()

    vol_preview(3, "150%")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(1, 4),
          "vol 150 config persisted")
    peak150 = max(abs(x) for x in h.staged_pcm())
    want150 = 32113 - 84180625 // (peak100 * 3 - 13763)
    check(abs(peak150 - want150) <= 64,
          f"soft peak150 {peak150} want {want150}")
    check(peak100 < peak150 <= 32113, "peak150 limited")
    vol_preview(4, "200%")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(1, 5),
          "vol 200 config persisted")
    pcm200 = h.staged_pcm()
    peak200 = max(abs(x) for x in pcm200)
    want200 = 32113 - 84180625 // (peak100 * 6 - 13763)
    check(abs(peak200 - want200) <= 64,
          f"soft peak200 {peak200} want {want200}")
    check(peak150 < peak200 <= 32113, "peak200 limited monotonic")
    check(abs(pcm200[mid_i] - 6 * pcm100[mid_i]) <= 64,
          f"mid x6 {pcm100[mid_i]} -> {pcm200[mid_i]}")
    vol_preview(0, "50%")           # 200 wraps to 50 (25% removed)
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(1, 1),
          "vol 50 config persisted")
    peak50 = max(abs(x) for x in h.staged_pcm())
    check(abs(peak50 * 2 - peak100) <= 8,
          f"peak scale {peak100} -> {peak50}")
    vol_preview(1, "75%")
    vol_preview(2, "100%")
    # persisted volume restored at boot
    h2 = Harness({"A:\\Z6\\SOUND.CFG": config(1, 1),
                  "A:\\SHUTTER\\1.WAV": wav(frames=4800)})
    h2.init()
    check(h2.vol_value() == "50%", "vol restored 50%")
    peak = max(abs(x) for x in h2.staged_pcm())
    check(abs(peak * 2 - peak100) <= 8, f"restored peak {peak}")
    h4 = Harness({"A:\\Z6\\SOUND.CFG": config(1, 5),
                  "A:\\SHUTTER\\1.WAV": wav(frames=4800)})
    h4.init()
    check(h4.vol_value() == "200%", "vol restored 200%")
    check(max(abs(x) for x in h4.staged_pcm()) <= 32113,
          "restored 200 peak limited")
    h25 = Harness({"A:\\Z6\\SOUND.CFG": config(1, 0),
                   "A:\\SHUTTER\\1.WAV": wav(frames=4800)})
    h25.init()
    check(h25.vol_value() == "50%", "old 25% config maps to 50%")
    # volume change while OFF: persists, no preview, no consumer
    h3 = Harness({"A:\\SHUTTER\\1.WAV": wav(frames=4800)})
    h3.init()
    check(h3.vol_value() == "100%", "no config vol 100%")
    h3.vol_set(3)
    check(h3.vol_value() == "150%" and not h3.events
          and h3.diag(7) == 0, "vol while OFF no preview/consumer")
    check(bytes(h3.files["A:\\Z6\\SOUND.CFG"]) == config(0, 4),
          "vol OFF config persisted")
    print("volume OK")


def test_subpage_rows():
    files = {"A:\\SHUTTER\\1.WAV": wav(frames=4800),
             "A:\\SHUTTER\\2.WAV": wav(frames=4800),
             "A:\\SHUTTER\\3.WAV": b"not a wav at all........"}
    h = Harness(files)
    h.init()
    check(h.desc_fields()["flags"] == 3, "entry subpage+label-table flags")
    labels = []
    for i in range(3):
        sd = h.sub_desc(i)
        row = []
        for j in range(2):  # {cn,en} label table
            _p = struct.unpack(
                "<I", h.uc.mem_read(sd["label"] + 4 * j, 4))[0]
            raw = bytes(h.uc.mem_read(_p, 40))
            row.append(raw.decode("utf-16-le").split("\0")[0])
        labels.append(row)
    check(labels == [["开关", "Enable"],
                     ["声音选择", "Sound selection"],
                     ["音量", "Volume"]],
          f"labels {labels}")
    check([h.sub_desc(i)["order"] for i in range(3)] == [100, 200, 300],
          "sub orders")
    check(h.value() == "OFF" and h.sub_value(0) == "OFF"
          and h.sub_value(1) == "1", "defaults OFF/1")
    h.choose_set(1)                 # choose while OFF: no preview
    check(h.sub_value(1) == "2" and not h.events,
          "choose 2 while OFF")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(0, 3, 2),
          "chosen persisted while OFF")
    h.sub_action(0)                 # switch ON: preview chosen 2
    check(h.sub_value(0) == "ON" and h.value() == "2",
          "switch ON chosen 2")
    h.pump()
    check(h.ev_addrs() == [EV14, EV17, EV1A, EV15],
          "switch ON previews (consumer open)")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(2),
          "config ON 2")
    # choose 3 (bad wav) while preview sounds: stop truncates
    h.choose_set(2)
    check(h.sub_value(1) == "3?" and h.value() == "3?",
          "choose bad 3?")
    h.pump()
    check(h.host_state() == 3, "bad choose stops sounding preview")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 0 and h.srv() == 0, "idle after bad choose")
    h.choose_set(0)                 # wrap to 1: load + preview
    ev0 = len(h.events)
    h.pump()
    check(h.sub_value(1) == "1" and h.value() == "1"
          and h.ev_addrs(ev0) == [EV14, EV17, EV1A, EV15],
          "choose wrap 1 previews")
    h.sub_action(0)                 # switch OFF while playing
    check(h.sub_value(0) == "OFF" and h.value() == "OFF"
          and h.sub_value(1) == "1", "switch OFF keeps chosen")
    h.pump()
    check(h.host_state() == 3, "OFF truncates playback")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 0, "idle after OFF")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(0, 3, 1),
          "config OFF chosen 1")
    h2 = Harness({**files, "A:\\Z6\\SOUND.CFG": config(0, 3, 2)})
    h2.init()
    check(h2.sub_value(0) == "OFF" and h2.sub_value(1) == "2"
          and h2.value() == "OFF" and not h2.events
          and h2.diag(7) == 0, "reboot OFF chosen 2, no consumer")
    head = b"Z6SC" + bytes([2, 2])
    old = head + struct.pack(">H", crc16(head))
    h3 = Harness({**files, "A:\\Z6\\SOUND.CFG": old})
    h3.init()
    check(h3.sub_value(0) == "ON" and h3.sub_value(1) == "2"
          and h3.vol_value() == "50%", "old config reads ON/2/50%")
    print("subpage rows OK")


def test_five_slots_existence():
    files = {"A:\\SHUTTER\\1.WAV": wav(frames=2400),
             "A:\\SHUTTER\\4.WAV": wav(frames=2400),
             "A:\\SHUTTER\\5.WAV": b"not a wav at all........",
             "A:\\SHUTTER\\6.WAV": wav(frames=2400)}
    h = Harness(files)
    h.init()
    check(h.state_word(0x2C) == 0b11001, "exist mask 1,4,5 (6 ignored)")
    check(h.sub_value(1) == "1", "choose default first existing")
    seq = []
    for idx in (1, 2, 0):
        h.choose_set(idx)
        seq.append(h.sub_value(1))
    check(seq == ["4", "5", "1"], f"choose skips missing {seq}")
    check(not h.events, "choose while OFF no preview")
    for want in ("1", "4", "5?", "OFF"):
        h.action()
        check(h.value() == want, f"entry {want}")
        h.pump()
        if want in ("1", "4"):
            check(h.host_state() == 2, f"entry {want} previews")
            h.finish_sound()
        else:
            check(h.host_state() == 0, f"entry {want} idle")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"]) == config(0, 3, 5),
          "config OFF chosen 5 kept")
    h2 = Harness({"A:\\SHUTTER\\2.WAV": wav(frames=2400)})
    h2.init()
    check(h2.sub_value(1) == "2", "only 2 default")
    h2.choose_set(0)
    check(h2.sub_value(1) == "2", "only 2 cycle stays")
    h2.sub_action(0)
    h2.pump()
    check(h2.sub_value(0) == "ON" and h2.value() == "2"
          and h2.host_state() == 2, "only 2 switch ON previews")
    h3 = Harness({})
    h3.init()
    check(h3.state_word(0x2C) == 0, "exist mask empty")
    check(h3.sub_value(1) == "OFF" and h3.value() == "OFF",
          "none choose/entry OFF")
    h3.sub_action(1)
    check(h3.sub_value(1) == "OFF", "none choose stays OFF")
    h3.sub_action(0)
    h3.pump()
    check(h3.sub_value(0) == "OFF" and not h3.events,
          "none switch stays OFF")
    h3.action()
    h3.pump()
    check(h3.value() == "OFF" and not h3.events,
          "none entry stays OFF")
    cfg = config(5)
    h4 = Harness({"A:\\Z6\\SOUND.CFG": cfg,
                  "A:\\SHUTTER\\1.WAV": wav(frames=2400),
                  "A:\\SHUTTER\\3.WAV": wav(frames=2400)})
    h4.init()
    check(h4.sub_value(0) == "ON" and h4.sub_value(1) == "1"
          and h4.value() == "1", "missing chosen falls back to 1")
    check(bytes(h4.files["A:\\Z6\\SOUND.CFG"]) == cfg,
          "boot does not rewrite config")
    h5 = Harness({"A:\\Z6\\SOUND.CFG": config(6),
                  "A:\\SHUTTER\\1.WAV": wav(frames=2400),
                  "A:\\SHUTTER\\6.WAV": wav(frames=2400)})
    h5.init()
    check(h5.value() == "1" and h5.sub_value(1) == "1"
          and h5.state_word(0x2C) == 0b1,
          "legacy slot 6 config falls back to 1")
    print("five slots existence OK")


def test_choice_callbacks():
    files = {f"A:\\SHUTTER\\{n}.WAV": wav(frames=2400)
             for n in (1, 2, 4, 5)}
    h = Harness(files)
    h.init()
    d = h.choice_desc(0x110)
    check(d["size_version"] == 0x10020, f"choice desc {d}")
    check(h.choice_call(0x110, "count") == 4, "choose count 4")
    check(h.choice_call(0x110, "current") == 0, "choose current 0")
    check([h.choice_label(0x110, i) for i in range(4)]
          == ["*1", " 2", " 4", " 5"], "choose labels marker")
    h.choice_call(0x110, "preview", 2)      # preview while OFF
    check(not h.events and h.sub_value(1) == "1",
          "preview OFF silent, chosen kept")
    h.sub_action(0)                         # ON, preview slot1
    h.pump()
    check(h.host_state() == 2, "switch ON preview sounds")
    # list-move preview while sounding: truncate + play moved-to
    # sound, chosen unchanged (same consumer path as burst)
    h.choice_call(0x110, "preview", 3)      # slot5
    check(h.sub_value(1) == "1" and h.state_word(0x24) == 1,
          "preview 5, chosen kept")
    h.pump()
    check(h.host_state() == 3 and h.diag(3) == 1,
          "list-move preview truncates previous")
    h.advance(STOP_LATENCY_MS)
    check(h.host_state() == 2, "moved-to preview sounds after settle")
    h.choice_call(0x110, "preview", 0)      # back to slot1
    h.pump()
    h.advance(STOP_LATENCY_MS)
    check(h.state_word(0xC) == 1 and h.host_state() == 2,
          "back preview restores sel 1")
    h.finish_sound()
    h.choose_set(2)                         # confirm slot4
    h.pump()
    check(h.sub_value(1) == "4"
          and h.choice_call(0x110, "current") == 2
          and h.choice_label(0x110, 2) == "*4"
          and h.choice_label(0x110, 0) == " 1", "set 4 marker")
    h.finish_sound()
    check(h.choice_call(0x130, "count") == 5, "vol count 5")
    check(h.choice_call(0x130, "current") == 2, "vol current 100%")
    check([h.choice_label(0x130, i) for i in range(5)]
          == ["  50%", "  75%", "*100%", " 150%", " 200%"],
          "vol labels marker")
    cfg0 = bytes(h.files["A:\\Z6\\SOUND.CFG"])
    h.choice_call(0x130, "preview", 4)
    h.pump()
    check(h.vol_value() == "200%" and h.host_state() == 2
          and bytes(h.files["A:\\Z6\\SOUND.CFG"]) == cfg0,
          "vol preview temporary, config untouched")
    h.finish_sound()
    h.choice_call(0x130, "preview", 2)
    h.pump()
    check(h.vol_value() == "100%", "vol back preview restores")
    h.finish_sound()
    print("choice callbacks OK")


def test_statefail_retain_wake_and_replay_bit():
    # Clean release: diag spare counters (reset/entry/
    # statefail/qreject/retain/wake) are gone; the same
    # scenarios are asserted by behaviour + core au_diag.
    h = host_harness()
    h.exp(6)
    h.pump()
    check(h.diag(0) == 1 and h.diag(6) == 1,
          "exp6 plays, core ev6 counted once")
    h.finish_sound()
    # corrupt state magic: exp6 queues/plays nothing and
    # core ev6 does not advance
    ev6 = h.diag(6)
    ev0 = len(h.events)
    saved = bytes(h.uc.mem_read(SND_STATE, 4))
    h.uc.mem_write(SND_STATE, b"\0\0\0\0")
    h.exp(6)
    h.pump()
    check(len(h.events) == ev0 and h.pending() == 0,
          "bad state magic: exp6 queued/played nothing")
    h.uc.mem_write(SND_STATE, saved)
    check(h.diag(6) == ev6, "ev6 unchanged on statefail")
    # queue reject: stop (disable) then trigger -> rejected,
    # nothing queued, no late play
    h.stop()
    h.pump()
    check(h.trigger(1) != 0, "trigger rejected when disabled")
    check(h.pending() == 0, "rejected trigger queued nothing")
    h.pump()
    check(h.diag(0) == 1, "no play from rejected trigger")
    # retain/wake: busy-retained start re-driven by exp7
    h = host_harness()
    h.occupy_beep_until(h.now + 77)
    h.exp(6)
    h.pump()
    check(h.retained() and h.diag(2) == 1,
          "busy yield retained, core busy counted once")
    h.advance(77)
    check(h.exp(7) == 1, "exp7 wake-only signal for retained")
    h.pump()
    check(h.diag(0) == 1 and len(h.audible) == 1
          and not h.retained(),
          "retained request plays exactly once after wake")
    h.finish_sound()
    # preview switch while retained: stage clears the
    # retained request (no SOUND.LOG snapshot any more),
    # preview queues; still-occupied beep bytes discard
    # the preview, so nothing plays late either way.
    files = {"A:\\Z6\\SOUND.CFG": config(1),
             "A:\\SHUTTER\\1.WAV": wav(),
             "A:\\SHUTTER\\2.WAV": wav()}
    h = Harness(files)
    check(h.init() == 1, "retained-switch init")
    h.occupy_beep_until(h.now + 77)
    h.exp(6)
    h.pump()
    check(h.retained(), "retained before preview switch")
    h.action()                     # cycle 1->2: stage + preview
    check(h.value() == "2", "cycled to 2")
    check("A:\\Z6\\SOUND.LOG" not in h.files,
          "clean release: no SOUND.LOG on switch")
    check(not h.retained() and h.pending() == P_PREVIEW,
          "stage cleared retained, preview queued")
    h.pump()                       # beep still occupied
    check(h.pending() == 0 and h.diag(0) == 0
          and not h.events,
          "occupied preview discarded, retained not revived")
    h.advance(100)
    h.pump()
    check(h.diag(0) == 0 and not h.events, "no late play")
    # replay bit explicit: EG sound host contains tst.w r5,#128
    # and not the ambiguous lsrs r0,r5,#8
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    tst, _ = ks.asm("tst.w r5, #128", addr=0x10D49800)
    lsrs, _ = ks.asm("lsrs r0, r5, #8", addr=0x10D49800)
    _sb = int(MAN["sound"]["base"], 16) - 0x10020000
    _host = EG[_sb:_sb + MAN["sound"]["bytes"]]
    check(bytes(tst) in _host, "explicit F_REPLAY bit7 tst in host")
    check(bytes(lsrs) not in _host,
          "no lsrs #8 replay test in sound host")
    print("statefail/retain/wake + replay bit OK")


def test_no_sound_log_menu_ops():
    # Clean release: switch/choose/vol/cycle no longer dump
    # SOUND.LOG (no logerr/logn/logw/dseq bookkeeping); the
    # menu behaviour itself is unchanged and asserted here.
    files = {"A:\\Z6\\SOUND.CFG": config(1),
             "A:\\SHUTTER\\1.WAV": wav(),
             "A:\\SHUTTER\\2.WAV": wav()}
    h = Harness(files)
    check(h.init() == 1, "no-log init")
    check("A:\\Z6\\SOUND.LOG" not in h.files, "no log at boot")
    h.call(EXP_START_WRAP, 0)   # full dispatch: shot sounds
    h.pump()
    check(h.diag(0) == 1 and h.diag(6) == 1,
          "dispatch shot played, core trig/ev6 counted")
    h.finish_sound()
    # toggle OFF after the shot
    h.sub_action(0)
    h.pump()
    check(h.value() == "OFF" and h.host_state() == 0,
          "switched OFF, idle")
    check("A:\\Z6\\SOUND.LOG" not in h.files,
          "no SOUND.LOG on switch OFF")
    # choose set while OFF: persists, no preview queued
    h.choose_set(1)
    h.pump()
    check(h.sub_value(1) == "2" and h.pending() == 0
          and h.host_state() == 0,
          "choose while OFF: chosen 2, no preview")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"])
          == config(0, 3, 2), "choose OFF config persisted")
    # vol set while OFF: persists, no preview
    h.vol_set(3)
    h.pump()
    check(h.vol_value() == "150%" and h.pending() == 0,
          "vol while OFF: 150%, no preview")
    check(bytes(h.files["A:\\Z6\\SOUND.CFG"])
          == config(0, 4, 2), "vol OFF config persisted")
    # switch back ON: stage + preview of chosen 2
    h.sub_action(0)
    h.pump()
    check(h.value() == "2" and h.host_state() == 2,
          "preview after switch ON")
    h.finish_sound()
    check("A:\\Z6\\SOUND.LOG" not in h.files,
          "no SOUND.LOG after ON/OFF/choose/vol cycle")
    # main-row cycle to OFF (fallback path)
    h = Harness({"A:\\Z6\\SOUND.CFG": config(1),
                 "A:\\SHUTTER\\1.WAV": wav()})
    check(h.init() == 1, "cycle init")
    h.action()                      # 1 -> OFF
    h.pump()
    check(h.value() == "OFF" and h.host_state() == 0,
          "cycled OFF, idle")
    check("A:\\Z6\\SOUND.LOG" not in h.files,
          "no SOUND.LOG on main-row cycle")
    print("no SOUND.LOG menu ops OK")


def test_common_callback_trigger():
    # 2026-12-15 trigger batch: all three sequence variants
    # call the common callback; wrapper preserves the stock
    # call exactly and queues via exp_event(6).  Hook sites
    # in the shipped EG are bl to the manifest entries (on
    # the pre-trigger EG these bytes are stock blx+ldr, so
    # this test is red there by construction).  Clean
    # release: alias-RAM counters, ctx snapshot and the
    # dispatcher (be70) counter are gone; behaviour is
    # asserted via signals/pending/core au_diag, and trig()
    # still asserts the exact stock callback, ctx return,
    # r4/r5 preservation and zero RPC/timer/time per call.
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for site, var in ((0x1017B362, 0), (0x1017B4F8, 1),
                      (0x1017BA92, 2)):
        insn = next(md.disasm(EG[site - 0x10020000:
                                  site - 0x10020000 + 4], site))
        check(insn.mnemonic == "bl"
              and int(insn.op_str.split("#")[-1], 16)
              == TRIG_ENTRIES[var],
              f"hook {site:#x} bl trig{var} entry")
    # fast/default variant: one callback -> one play, no ev6
    h = host_harness()
    check(h.trig(0) == 1, "trig0 signals consumer once")
    check(h.pending() == P_PLAY, "trig0 pending PLAY")
    h.pump()
    check(h.diag(0) == 1, "trig0 consumer play")
    h.finish_sound()
    # burst: callbacks coalesce before pump, truncate/replay
    # while playing (existing consumer semantics)
    check(h.trig(0) == 1 and h.trig(0) == 1, "burst signals")
    h.pump()
    check(h.diag(0) == 2, "burst coalesced to one play")
    check(h.trig(0) == 1, "burst shot while playing signals")
    h.pump()                       # truncate + replay intent
    h.finish_sound()               # settle -> replay
    check(h.diag(0) == 3, "burst truncate/replay plays again")
    h.finish_sound()
    # long variant: callback start, genuine ev6 suppressed
    # (no second queue/signal/ev6 count), ev7 end sound
    h = host_harness()
    check(h.trig(1) == 1, "trig1 signals")
    h.pump()
    check(h.diag(0) == 1 and h.diag(6) == 1,
          "long start played, ev6 counted once (callback)")
    check(h.exp(6) == 0 and h.pending() == 0
          and h.diag(6) == 1,
          "genuine ev6 suppressed: no queue/signal/count")
    h.finish_sound()
    h.advance(1500)                # total >1s from callback
    check(h.exp(7) == 1, "ev7 end queues")
    check(not (h.snd_word(16) & 16), "F_CBSTART cleared by ev7")
    h.pump()
    check(h.diag(0) == 2, "long end sound plays")
    h.finish_sound()
    # long retained start: ev6 suppressed, ev7 wake-only,
    # exactly one play (no end second sound)
    h = host_harness()
    h.occupy_beep_until(h.now + 77)
    h.trig(1)
    h.pump()
    check(h.retained(), "long callback start retained")
    check(h.exp(6) == 0 and h.retained(),
          "ev6 suppressed while retained")
    h.advance(2000)
    h.exp(7)
    h.pump()
    check(h.diag(0) == 1,
          "retained long start plays once at ev7")
    h.finish_sound()
    # special variant
    h = host_harness()
    check(h.trig(2) == 1, "trig2 signals")
    h.pump()
    check(h.diag(0) == 1, "special variant plays")
    h.finish_sound()
    # disabled / not staged: stock callback still exact
    # (trig() asserts it), nothing queued, no signal
    h = Harness()
    check(h.trig(0) == 0 and h.pending() == 0 and not h.events,
          "no stage: not queued, stock cb called")
    # menu-block derivation failure: stock callback still
    # happens, no queue, no crash
    h = host_harness()
    h.uc.mem_write(OWN_PAGE + 0x24, struct.pack("<I", 0))
    h.uc.mem_write(OWN_PAGE + 0x28, struct.pack("<I", 0))
    check(h.trig(0) == 0 and h.pending() == 0 and not h.events,
          "derivation failure: not queued, stock cb called")
    # package scenario: callback shot, then switch OFF --
    # clean release writes no SOUND.LOG (alias counters and
    # their log export are gone)
    files = {"A:\\Z6\\SOUND.CFG": config(1),
             "A:\\SHUTTER\\1.WAV": wav()}
    h = Harness(files)
    check(h.init() == 1, "trig package init")
    check(h.trig(0) == 1, "package trig0 signals")
    h.pump()
    check(h.diag(0) == 1 and h.host_state() == 2,
          "package callback shot plays")
    h.finish_sound()
    h.sub_action(0)                # OFF
    h.pump()
    check(h.value() == "OFF" and h.host_state() == 0,
          "switched OFF after callback shot")
    check("A:\\Z6\\SOUND.LOG" not in h.files,
          "clean release: no SOUND.LOG after trig + OFF")
    print("common-callback trigger OK")


def test_deferred_boot_load():
    """v7: decode out of INIT/finalize, one lock, no held buffers."""
    data = wav(frames=4800)
    files = {"A:\\Z6\\SOUND.CFG": config(1),
             "A:\\SHUTTER\\1.WAV": data}
    opens = lambda h: [p for p, _m in h.file_opens].count(
        "A:\\SHUTTER\\1.WAV")
    bufs = lambda h: (h.state_word(0x60), h.state_word(0x64))

    # INIT probes and creates the task; it does not read the WAV
    # a second time, decode, stage or signal anything.
    h = Harness(dict(files))
    check(h.init_raw() == 1, "deferred init")
    check(h.worker_client is not None and h.client is None
          and h.worker_signals == 0 and h.signals == 0,
          "INIT: load task created, nothing signalled")
    check(opens(h) == 1 and h.host_state() == 255
          and h.state_word(0x14) == 0 and bufs(h) == (0, 0),
          "INIT: probe only, no decode/stage/buffer")
    check([n for _p, n in h.allocs] == [0x60, 0x60],
          f"INIT allocs are the two task clients only {h.allocs}")
    check(h.interval_client is not None
          and h.interval_signals == 0,
          "INIT: interval task created, not signalled")
    w = h.worker_client
    check(bytes(h.uc.mem_read(w + 0x50, 12)) == b"Z6SNDLD\0\0\0\0\0"
          and struct.unpack("<i", h.uc.mem_read(w + 0x5C, 4))[0] == -1
          and bytes(h.uc.mem_read(w + 0x40, 0x10))
          == bytes(range(0x40, 0x50)),
          "load task name field whole + NUL, template cloned")
    # finalize value_fn dispatches once and returns at once; the
    # factual not-yet-staged window: a shot here is silent.
    check(h.value() == "1" and h.worker_signals == 1
          and opens(h) == 1 and h.host_state() == 255,
          "finalize value_fn signals, does not decode")
    check(h.value() == "1" and h.worker_signals == 1,
          "boot load dispatched exactly once")
    check(h.exp(6) == 0 and h.diag(0) == 0 and not h.events,
          "shot before the background decode stages: silent")
    h.pump()
    check(h.worker_runs == 1 and opens(h) == 2
          and h.state_word(0x14) == 1 and h.host_state() == 0,
          "load task decoded and staged once")
    check(bufs(h) == (0, 0)
          and [n for _p, n in h.freed] == [len(data), 0x40000],
          f"actual-size input + output freed {h.freed}")
    check(0x140000 not in [n for _p, n in h.allocs],
          "small file never allocates the 1.25 MiB cap")
    play_and_check(h, via="exp")
    h.finish_sound()
    check(bufs(h) == (0, 0), "playback holds no package buffer")

    # OFF at boot: no load task, no buffer, stock audio
    # untouched; the interval task exists (sound can be switched
    # on later) and was signalled once at finalize.
    h = Harness({"A:\\SHUTTER\\1.WAV": data})
    h.init()
    check(h.worker_client is None and h.client is None
          and h.interval_client is not None
          and h.interval_signals == 1
          and bufs(h) == (0, 0),
          "OFF boot: interval task only, signalled once")

    # Task creation failure: finalize decodes synchronously (v6).
    h = Harness(dict(files))
    h.event_create_fail = True
    h.init_raw()
    check(h.worker_client is None and h.state_word(0x34) == 0,
          "load task creation failed cleanly")
    check(h.value() == "1" and h.state_word(0x14) == 1
          and h.host_state() == 0 and bufs(h) == (0, 0),
          "no load task: synchronous fallback staged, buffers freed")

    # Stale worker: switched OFF before the task runs, it must
    # neither decode nor re-enable the sound.
    h = Harness(dict(files))
    h.worker_delay_ms = 1000.0
    h.init_raw()
    h.value()
    h.sub_action(0)                     # switch OFF
    check(h.state_word(0xC) == 0, "switched off before worker ran")
    h.advance(1000)
    check(h.worker_runs == 1 and opens(h) == 1
          and h.state_word(0x14) == 0 and h.trigger(0) != 0,
          "stale worker loads nothing, nothing can play")

    # Already loaded from the menu before the task runs: no reload.
    h = Harness(dict(files))
    h.worker_delay_ms = 1000.0
    h.init_raw()
    h.value()
    h.vol_set(2)                        # synchronous menu load
    h.pump()
    n = opens(h)
    h.advance(1000)
    check(opens(h) == n and h.state_word(0x14) == 1,
          "worker skips a sound the menu already loaded")

    # Lock contention: the menu waits the other task out in
    # 10 ms sleeps, then loads normally.  (Pre-set lock; real
    # preemption is camera-only, the wait path is the guest's.)
    h = Harness({"A:\\SHUTTER\\1.WAV": data})
    h.init()
    h.uc.mem_write(STATE + 0x38, struct.pack("<I", 1))
    h.delay_hook = lambda hh: len(hh.delays) >= 3 and \
        hh.uc.mem_write(STATE + 0x38, struct.pack("<I", 0))
    h.action()
    check(h.delays == [10, 10, 10] and h.state_word(0x14) == 1
          and h.state_word(0x38) == 0 and bufs(h) == (0, 0),
          f"lock wait then load {h.delays}")
    h.pump()
    h.finish_sound()

    # Lock timeout: loads nothing, never unlocks the other task.
    h = Harness({"A:\\SHUTTER\\1.WAV": data})
    h.init()
    h.uc.mem_write(STATE + 0x38, struct.pack("<I", 1))
    h.action()
    check(len(h.delays) == 999 and h.state_word(0x14) == 0
          and h.state_word(0x38) == 1 and bufs(h) == (0, 0),
          "lock timeout is bounded and touches no decode state")

    # Failure paths free what they took; an undecodable file
    # shows its slot until the background decode has run.
    h = Harness({"A:\\Z6\\SOUND.CFG": config(1),
                 "A:\\SHUTTER\\1.WAV": b"\0" * 100})
    h.init_raw()
    check(h.value() == "1", "undecodable not known before decode")
    h.pump()
    check(h.value() == "1?" and bufs(h) == (0, 0)
          and [n for _p, n in h.freed] == [100, 0x40000],
          "decode error frees both buffers, row shows 1?")
    for fail_size, want_freed, name in (
            (len(data), [], "input malloc"),
            (0x40000, [len(data)], "output malloc")):
        h = Harness(dict(files))
        h.malloc_fail_size = fail_size
        h.init()
        check(h.state_word(0x18) == 7 and bufs(h) == (0, 0)
              and [n for _p, n in h.freed] == want_freed,
              f"{name} failure: err7, nothing held {h.freed}")

    # Over-cap file: input is the cap, output the stage cap, both
    # freed; the staged sound is the truncated 65536 frames.
    big = wav(frames=400000)
    check(len(big) > 0x140000, "big fixture over the input cap")
    h = Harness({"A:\\Z6\\SOUND.CFG": config(1),
                 "A:\\SHUTTER\\1.WAV": big})
    h.init()
    check(h.state_word(0x18) == 0 and bufs(h) == (0, 0)
          and [n for _p, n in h.freed] == [0x140000, 0x40000]
          and h.snd_word(8) == 0x40000,
          f"over-cap buffers capped and freed {h.freed}")
    # Menu reloads are per-load too: no buffer survives a preview.
    h = Harness(dict(files))
    h.init()
    h.vol_set(3)
    check(bufs(h) == (0, 0)
          and [n for _p, n in h.freed]
          == [len(data), 0x40000] * 2,
          "menu preview reload frees its buffers too")
    print("deferred boot load / lock / buffer lifetime OK")


if __name__ == "__main__":
    check(hashlib.sha256(EG).hexdigest() == MAN["sha256"],
          "loader-eg.bin sha256 matches manifest (no splice)")
    check(MAN["resident_id"] != 0, "resident present")
    check((STAGE, TRIGGER, STOP, STATE_Q, EXP_EVENT, ITEM_CB, DIAG) ==
          (0x10D497FA, 0x10D497FE, 0x10D49802, 0x10D49806,
           0x10D4980A, 0x10D4980E, 0x10D49812), "sound entry slots")
    check(STATE_OFF == 8200 and STATE_SIZE == 72,
          "state 72B at menu block+8200")
    test_red_on_old()
    test_short_exposure_rpc_delay()
    test_boot_first_shot()
    test_deferred_boot_load()
    test_server_rejection_and_af_yield()
    test_retained_short_exposure_busy()
    test_retained_ev_reject()
    test_preview_busy_discards_no_late()
    test_stop_and_stage_clear_retained()
    test_retained_coalesce_and_long_end()
    test_retained_done_and_midconsumer_injection()
    test_diag_cons_run_count()
    test_retained_burst_replay_and_long_end()
    test_burst_truncate_replay()
    test_natural_completion_settle_no_release()
    test_completion_loss_watchdog_timer_busy()
    test_long_exposure_and_safety()
    test_signal_coalescing()
    test_host_edges()
    test_slow_coexist()
    test_menu_preview_and_switch()
    test_decode_matrix()
    test_volume()
    test_subpage_rows()
    test_five_slots_existence()
    test_choice_callbacks()
    test_statefail_retain_wake_and_replay_bit()
    test_no_sound_log_menu_ops()
    test_common_callback_trigger()
    print(f"SOUND UNICORN PASS ({CHECKS} checks)")
