#!/usr/bin/env python3
"""Unicorn test of SOUND v9's stock interval-timer mute.

Runs the real SOUND.PATCH tail: INIT (no WAVs, no config, so the
package boots OFF), the finalize-time value_fn that signals the
poll task once, and the captured Z6SNDIV callback itself, with
the stock task delay as the only clock.  The one stock interval
struct is plain RAM the scenarios rewrite between polls; the sound host state is a magic-checked
block in the shape sound_host publishes, so the package's own
lookup runs unmodified.

What this proves: the getter normalisation (byte +5 plus first
word), suppression through running and paused states and
restore, the claim rules against a mute that was already there
or that lifts mid-series, no restore against the package switch
or a cleared loaded selection, values above 3 never muting, the
500 ms on-state / 1 s off-state cadence, an off-state claim being
voided rather than restored, and no card file being written at
all.  What it cannot prove: standby, wake and shutdown timing
on a camera -- no simulator result here is camera verification.

Paths: $SOUND_PATCH / $SOUND_MANIFEST override the test-copy
defaults from test_paths.
"""
import json
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import BUILD, PKGS  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE  # noqa
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

MAN = json.loads(Path(os.environ.get("SOUND_MANIFEST")
                      or BUILD / "loader-manifest.json").read_text())
LINK, STATE = 0x20000000, 0x20000100
STACK, HEAP, SENTINEL = 0x50000000, 0x60000000, 0x70000000
F_OPEN, F_CLOSE = 0x1027DB32, 0x1027DB5C
F_READ, F_WRITE = 0x1027DBA8, 0x1027DBD8
MALLOC, CLOCK_NOW, TASK_DELAY = 0x10164A44, 0x101F6EB2, 0x10170CCA
EVENT_CREATE, TASK_CREATE = 0x10171008, 0x10170BF6
TASK_START, TASK_SIGNAL, DCACHE = 0x10170D32, 0x10170D38, 0x101EBD3C
IV = 0xC2376340
BLOCK = 0xC1900000
HOST = BLOCK + 8200
CHECKS = 0


def check(cond, what):
    global CHECKS
    CHECKS += 1
    assert cond, what


def tail_of(path):
    data = Path(path).read_bytes()
    assert data[:4] == b"Z6LP"
    off = 24
    while off + 8 <= len(data):
        stype, _ver, slen = struct.unpack_from("<HHI", data, off)
        if stype == 1:
            return data[off + 8:off + 8 + slen]
        off += 8 + slen
    raise AssertionError("no TAIL")


TAIL = tail_of(os.environ.get("SOUND_PATCH") or PKGS / "SOUND.PATCH")


class Run:
    def __init__(self, host=True, enabled=True, intent=1):
        self.now = 100000
        self.heap = HEAP
        self.signals = []
        self.clients = []
        self.writes = []          # (now, interval byte, bytes)
        self.opens = []
        self.delays = 0
        self.delay_ms = []
        self.script = {}
        self.stop_after = None
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        uc.mem_map(0x10000000, 0x3000000)
        uc.mem_map(0xC1800000, 0xC00000)
        uc.mem_map(LINK, 0x10000)
        uc.mem_write(LINK, TAIL)
        uc.mem_map(STACK, 0x10000)
        uc.mem_map(HEAP, 0x100000)
        uc.mem_map(SENTINEL, 0x1000)
        if host:
            uc.mem_write(0xC18335A4 + 0x28,
                         struct.pack("<I", BLOCK + 0x9C0))
            uc.mem_write(BLOCK, struct.pack("<I", 0x5A364853))
            uc.mem_write(HOST, struct.pack("<I", 0x5A364155))
            uc.mem_write(HOST + 68, struct.pack("<I", 0x5A364155))
            uc.mem_write(HOST + 16, bytes([1 if enabled else 0]))
        uc.hook_add(UC_HOOK_CODE, self.hook)
        self.mocks = self.install()
        assert self.call(LINK) == 1
        check(self.word(STATE) == 0x5A365539, "INIT magic Z6U9")
        self.set(0x28, intent)
        self.set(0x14, 1)   # a sound is loaded

    # -- plumbing
    def word(self, addr):
        return struct.unpack("<I", bytes(self.uc.mem_read(addr, 4)))[0]

    def set(self, off, val):
        self.uc.mem_write(STATE + off, struct.pack("<I", val))

    def state(self, off):
        return self.word(STATE + off)

    def flags(self):
        return bytes(self.uc.mem_read(HOST + 16, 1))[0]

    def set_flags(self, val):
        self.uc.mem_write(HOST + 16, bytes([val]))

    def set_struct(self, base=IV, byte=0, word=0):
        self.uc.mem_write(base, struct.pack("<I", word))
        self.uc.mem_write(base + 5, bytes([byte]))

    def ret(self, val=0):
        self.uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_PC,
                          self.uc.reg_read(UC_ARM_REG_LR))

    def hook(self, uc, addr, size, _data):
        fn = self.mocks.get(addr)
        if fn is not None:
            fn()

    def install(self):
        uc = self.uc
        r = lambda n: uc.reg_read(n)  # noqa: E731

        def fopen():
            path = bytes(uc.mem_read(r(UC_ARM_REG_R0), 24))
            self.opens.append((path.split(b"\0")[0], r(UC_ARM_REG_R1)))
            self.ret(3 if r(UC_ARM_REG_R1) == 0x302 else -1)

        def fwrite():
            n = r(UC_ARM_REG_R2)
            data = bytes(uc.mem_read(r(UC_ARM_REG_R1), n))
            self.writes.append(
                (self.now, bytes(uc.mem_read(IV + 5, 1))[0], data))
            uc.mem_write(r(UC_ARM_REG_R3), struct.pack("<I", n))
            self.ret(0)

        def malloc():
            size = r(UC_ARM_REG_R0)
            ptr = self.heap
            self.heap += (size + 15) & ~15
            uc.mem_write(ptr, bytes(size))
            self.ret(ptr)

        def clock():
            uc.mem_write(r(UC_ARM_REG_R0),
                         struct.pack("<II", 0, self.now))
            self.ret(0)

        def delay():
            self.delay_ms.append(r(UC_ARM_REG_R0))
            self.now += r(UC_ARM_REG_R0)
            self.delays += 1
            fn = self.script.get(self.delays)
            if fn:
                fn(self)
            self.ret(0)
            if self.stop_after and self.delays >= self.stop_after:
                uc.emu_stop()

        def event_create():
            uc.mem_write(r(UC_ARM_REG_R0), struct.pack("<I", 0x1111))
            self.ret(0)

        def task_create():
            client = r(UC_ARM_REG_R0)
            self.clients.append(client)
            uc.mem_write(client, struct.pack("<I", 0x2222))
            self.ret(0)

        def task_signal():
            self.signals.append((r(UC_ARM_REG_R0), r(UC_ARM_REG_R1)))
            self.ret(0)

        mocks = {F_OPEN: fopen, F_WRITE: fwrite,
                 F_CLOSE: lambda: self.ret(0),
                 F_READ: lambda: self.ret(-1),
                 MALLOC: malloc, CLOCK_NOW: clock, TASK_DELAY: delay,
                 EVENT_CREATE: event_create, TASK_CREATE: task_create,
                 TASK_START: lambda: self.ret(0),
                 TASK_SIGNAL: task_signal,
                 DCACHE: lambda: self.ret(0)}
        for addr in (MAN["menu_host"]["register"],
                     MAN["menu_host"]["register_sub"],
                     MAN["menu_host"]["choice_open"],
                     MAN["sound"]["stage"], MAN["sound"]["trigger"],
                     MAN["sound"]["stop"]):
            mocks[int(addr, 16)] = lambda: self.ret(0)
        return mocks

    def call(self, addr, r0=0):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_R0, r0 & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        uc.emu_start(addr | 1, SENTINEL)
        return uc.reg_read(UC_ARM_REG_R0)

    def value_fn(self):
        return self.word(STATE + 0x40 + 12) & ~1

    def run_polls(self, n, script=None):
        self.script = script or {}
        self.stop_after = self.delays + n
        client = self.state(0x150)
        check(client != 0, "interval client published")
        self.call(self.word(client + 0x2C) & ~1)

def test_task_shape():
    r = Run()
    client = r.state(0x150)
    check(client != 0 and r.clients == [client],
          "OFF boot creates only the interval task")
    name = bytes(r.uc.mem_read(client + 0x50, 12))
    check(name == b"Z6SNDIV\0\0\0\0\0", f"task name {name!r}")
    check(r.signals == [], "nothing signalled inside INIT")
    r.call(r.value_fn(), STATE)
    check(r.signals == [(client, 1)], "first value_fn signals once")
    r.call(r.value_fn(), STATE)
    check(r.signals == [(client, 1)], "second value_fn does not")


def test_series():
    r = Run()
    seen = {}

    def at(byte, word=0):
        return lambda run: run.set_struct(IV, byte, word)

    def probe(key):
        def fn(run):
            seen[key] = (run.flags(), run.state(0x158))
        return fn
    # idle, run 1, expose 2, pause 3, resume 1, end
    r.run_polls(30, {3: at(1), 5: probe("run"), 7: at(2),
                     9: probe("exp"), 11: at(3), 13: probe("pause"),
                     15: at(1), 17: probe("resume"), 19: at(0),
                     21: probe("ended")})
    for key in ("run", "exp", "pause", "resume"):
        check(seen[key][0] & 1 == 0, f"{key}: host muted")
        check(seen[key][1] == 1, f"{key}: mute claimed")
    check(seen["ended"][0] & 1 == 1, "restored when the series ends")
    check(seen["ended"][1] == 0, "claim dropped")
    check(set(r.delay_ms) == {500}, f"on-state cadence {r.delay_ms}")
    check(r.writes == [], "no card file written, series or not")
    check(all(f != 0x302 for _p, f in r.opens),
          "nothing opened for writing")


def test_normalisation():
    # (byte, first word, muted) -- stock getter 0x101FD124;
    # 3 is paused only while the first word is zero, values
    # above 3 are not a series.
    for byte, word, muted in ((0, 0, False), (0, 7, True),
                              (1, 0, True), (2, 0, True),
                              (3, 0, True), (3, 7, True),
                              (4, 0, False), (4, 7, False),
                              (0xFF, 0, False)):
        r = Run()
        r.set_struct(IV, byte, word)
        r.run_polls(3)
        check(bool(r.flags() & 1) == (not muted),
              f"byte {byte} word {word}: muted={muted}")
        check(r.state(0x158) == (1 if muted else 0),
              f"byte {byte} word {word}: claim")


def test_claims():
    # PIXEL first: host already off, no claim; PIXEL restores
    # mid-series, the next poll clears and claims; end restores.
    r = Run(enabled=False)
    seen = {}
    r.run_polls(20, {
        2: lambda run: run.set_struct(IV, 1, 0),
        4: lambda run: seen.update(early=run.state(0x158)),
        6: lambda run: run.set_flags(1),
        8: lambda run: seen.update(mid=(run.flags(), run.state(0x158))),
        10: lambda run: run.set_struct(IV, 0, 0)})
    check(seen["early"] == 0, "somebody else's mute is not claimed")
    check(seen["mid"] == (0, 1), "mute lifting mid-series re-cleared")
    check(r.flags() & 1 == 1, "own claim restored at the end")

    # Already off for the whole series: never turned on.
    r = Run(enabled=False)
    r.run_polls(12, {2: lambda run: run.set_struct(IV, 2, 0),
                     6: lambda run: run.set_struct(IV, 0, 0)})
    check(r.flags() & 1 == 0, "no claim, no restore into enabled")

    # Loaded selection cleared (disable / failed load) before the
    # series ends: the leftover claim restores nothing.
    r = Run()
    r.run_polls(12, {2: lambda run: run.set_struct(IV, 1, 0),
                     5: lambda run: run.set(0x14, 0),
                     7: lambda run: run.set_struct(IV, 0, 0)})
    check(r.flags() & 1 == 0, "cleared loaded selection wins")
    check(r.state(0x158) == 0, "claim dropped either way")

    # Queued play and retained latch drop with the clear.
    r = Run()
    r.set_flags(0x13)
    r.uc.mem_write(HOST + 44, struct.pack("<I", 1 | 8))
    r.set_struct(IV, 1, 0)
    r.run_polls(3)
    check(r.flags() == 0, "enabled|retained|cbstart cleared")
    check(r.word(HOST + 44) == 8, "queued play dropped, rest kept")


def test_off_state():
    # Switch off: the interval struct is not acted on at all and
    # the switch alone is re-read once a second.
    r = Run(intent=0)
    r.set_struct(IV, 1, 0)
    r.run_polls(5)
    check(r.flags() & 1 == 1, "off: a running series is not muted")
    check(r.state(0x158) == 0, "off: no claim")
    check(r.delay_ms == [1000] * 5, f"off cadence {r.delay_ms}")

    # Switch turned off while holding a claim: the claim is
    # voided on the spot, never restored -- not when the series
    # ends, and not when the switch comes back on afterwards
    # (the menu re-stages on switch-on; here the host is left as
    # the menu's stop left it, to prove this task does not).
    r = Run()
    seen = {}
    r.run_polls(20, {
        2: lambda run: run.set_struct(IV, 1, 0),
        5: lambda run: seen.update(claimed=run.state(0x158)),
        6: lambda run: run.set(0x28, 0),
        9: lambda run: seen.update(voided=(run.state(0x158),
                                            list(run.delay_ms))),
        10: lambda run: run.set_struct(IV, 0, 0),
        13: lambda run: run.set(0x28, 1)})
    check(seen["claimed"] == 1, "claim held before switch-off")
    check(seen["voided"][0] == 0, "switch-off voids the claim")
    check(1000 in seen["voided"][1], "off-state sleep is 1 s")
    check(r.flags() & 1 == 0, "voided claim is never restored")
    check(r.writes == [], "still no card file")


def test_missing_host():
    r = Run(host=False)
    r.set_struct(IV, 1, 0)
    r.run_polls(8, {4: lambda run: run.set_struct(IV, 0, 0)})
    check(r.state(0x158) == 0, "missing host: no claim, no crash")


if __name__ == "__main__":
    test_task_shape()
    test_series()
    test_normalisation()
    test_claims()
    test_off_state()
    test_missing_host()
    print(f"sound interval: {CHECKS} checks OK")
