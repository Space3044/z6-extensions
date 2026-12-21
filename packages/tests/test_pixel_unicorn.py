#!/usr/bin/env python3
"""PIXEL.PATCH STEP3 unicorn test: menu row, CFG, arm/trigger, sequence.

Menu ON only arms (stock release API returns 30 in the
menu: sequencer ready bit 0xC2376DAC&0x20 clear).  The
mock models that: RELEASE returns 30 while the GUI root
is the menu root or the ready bit is clear.  v9: the
worker task is created lazily at arm (menu action); the
timer callback (25 ms poll) is producer only -- after
live-view one full press (half accepted) + release +
500 ms shutter-free it sets pending, signals the worker
and returns; the series runs in the worker (mock signal
only schedules, pump_worker() runs it, so a synchronous
series in the timer cb would fail the producer test).
Image review (playback root) must not reset the trigger.
v48: there is no PIXEL.LOG any more (user decision),
and v57 removed the 8/32 marker test diagnostic too --
F_OPEN refuses every .LOG path in every scenario, the
RAM trace buffer is read directly as a code-path trace,
and scenario 87 proves an old card PIXEL.LOG is left
byte-identical.  v49: no writing-markers banner --
success clears at series end even when marking is owed
(scenarios 82/87; 84 keeps the 3000 ms not-marked cause),
and every HUD text was build-asserted <= the then
540-wide banner.  v50: HUD API v2 -- the funnel sends a
44B desc, own position x=360/y=70 centre anchor, no
width (firmware measures), reserved zero; the mock below
asserts that desc on every show, behaviour unchanged.
v52: marker IO chunking only (16KB readback, whole-directory
reads); scenarios 82/86 pin the file-service call counts and
the contiguous full readback range, bytes and gates unchanged.
v53 unified cancel (scenarios 88-93, and 26/30/31/32/44
rewritten to the new shape), as narrowed by v54 before v53
reached a camera: half before the first full press is ignored
completely (level, release, repetition, both grips, cal arm
too -- scenario 88/93, and nothing latched is carried into
the series), half into full starts, and only post-500ms-clean
half/full level, menu re-entry after leaving it, and video
latch the one abort=12 cancel bit; playback never does;
exposures finish and the latch lands between frames, cal
analysis latches and the round boundary honours it without
saving.
v55: the DCIM scan callback rejects names holding
+ , ; = [ ] (legal FAT short-name characters the stock FAT
path validator refuses), so a foreign directory cannot fail
the whole scan round on FAT32 -- scenario 94.
v10: INIT forces OFF + CFG 0
(boot CFG 1 no longer traps the row ON), toggling ON
writes no config, arm success defers a one-shot stock
menu-exit post (prep 0x102752E0(0), post
0x10402598(0xC182ECC4, 0x10001)) to the first timer
callback.  v11 shutter gate (real log: half bit
reasserts hands-off after MOVE0): every frame gate
polls 25 ms max 20, 4 consecutive zero continue
early, full bits abort=12 at once, half-only for the
whole window logs SWGATE and continues; END logs
sw=/frame=.  v12 capture wait: EG contract is ev
0x04100038 r1=0 only (ev34 is another slot, r1=struct
ptr); per-second CAPWAIT heartbeat flushed in the
200x100 ms wait, CAPFAIL carries r1/flag/st.  v13
Z7 match: WAIT >=7000 ms from press + capture
admission idle + shooting ctx before PRE/settings/
move (30 s bound abort=6, full press abort=12);
per frame PREMOVE + PF follow, MOVE + MF follow,
500 ms settle, HOLD re-verify, gate, capture at
50 ms poll (400 = 20 s);
centre/restore DEFER while capture pending (idle
bytes/CAP_BYTE, 10 s bound).  v15 baseline: WAIT ->
settings -> wait_baseline poll (24 F040 reads 125 ms
apart, match st22=01 + |meas|<=128 + |tgt-meas|<=48,
2 consecutive; timeout abort=2, exchange failure
abort=1, settings restored on both) -> D2 snapshot.
Real 2026-12-16 abort=2 log replayed as the drift
fixture: meas -283 -> -188 wandering normal VR must
admit once it reaches near-centre+settled twice.
v16 strict eat/trigger (real camera: ordinary frame +
4 series): publish masks live word0 full bits before
the handler (modelled in press_full: live=HALF masked,
orig word0 in r2, publish restores on handler return
0); only a rising eaten full press in shooting ctx
latches full_owned + stamps press_ms in the handler
(WAIT >=7000 ms from the full press); half bits never
trigger; a gate-miss rising press (menu/review) is
poisoned + miss-counted and cannot trigger, and while
owned it cancels.  Positions 24,33 (premove y+36 ->
36/69), header pos=24,33.  v17 shutter-event eat:
the companion merge dispatches full edges directly to
publisher 0x10205bf8 bypassing the report (v16 real:
ordinary + 4, miss=0); firmware shutter_wrap asks the
handler(ctx, NULL, state) -- down eaten iff enabled +
shooting, matching up eaten, gate-miss/disabled stock,
no double latch/cancel/miss in setter-first order,
shutter-first latches/cancels/poisons.  Positions
26,29 (premove 36/65), header pos=26,29.  v19
dispatcher swap + capture gate (v18 real: ordinary + 4,
sh=000000000500, no down reached src0/1/2): arm
validates slot 0xc2376d34 / native 0x1005f757 signature
/ table 0xc2376cc0 registrants and swaps in the own
dispatcher (low bits singly, full pair src=3 eaten,
half forwarded, high bits wholesale); capture gate
src=4 refuses foreign requests while armed/owned
(capgate=), own release passes via own_capture.
v20 (real camera v19 ARM abort=15 disp=0 repeatedly):
table[0..3] are written only by stock switch-edge
handler 0x10060a38 on the matching shutter edge, so
at a menu toggle before any press since boot they are
zero; validation accepts 0-or-expected per entry,
still fails closed on nonzero foreign / bad slot /
bad signature, and ARM/ARM-abort logs carry
dwhy=/slot=/sig=/tab= actual values.
v21 internal menu: main row is subpage group 3
(flags 0x303), sub rows 开关/张数/延迟 with choice
pages frames 4/8/16 and delay 3/5/7/10 s (defaults
4/7 s); CFG byte5 = frames_idx | delay_idx<<2 with
delay code rotated (0/1/2/3 = 7/10/3/5 s) so old
byte5=0 = 4/7 s; INIT reads settings, forces switch
OFF, writes back preserving byte5; arm snapshots
frames/delay, armed/running choice set ignored;
v30 间隔 row (order 350, registered last = sub index
4 so cal keeps index 3) 0/1/2/5 s default 0, CFG
byte5 bits4-5 (pre-v30 CFGs decode interval 0),
extra wait after each non-last frame's capture +
500 ms, cancel polled every 100 ms, calibration
forces interval 0, header interval=<n>s, version 30.
v31 calibration drift gate 48 -> 160 Q8 (real round
drift (18,-102) Q8 was rejected rc=-6 with ex/ey=0):
distinct rc -8 valid<2 / -9 spread / -10 drift /
-11 LK texture, err filled before late failures,
CALDRIFT log line, centre CALMEAS ex/ey = raw drift,
version 31, log cap 20488 (tail <64K loader slot).
v33 cal analysis progress: CALREGSTART f=<n> flushed
before each frame's registration, CALREG flushed
after, delay yield per patch, cheaper LK (fine step2,
6 iters, divergence abort, coarse-far skips fine, one
directed retry seed), row buffer reused; version 33.
v34 cal affine centre fit: patch shifts fit
centre+a*X+b*Y, residual gate 32 Q8 (was raw spread
64), single-patch drop fallback, CALREG fit=<in>,<res>;
version 34.
v38 calibration UI prompts: toplcd shoulder field
1.n shooting / 2.n analysing / 100 saved / 9.x fail
(held 5 s, then release), cal row value R<n>/A<n>
then OK/DRIFT/REG/NOCONV/SCAN/ABORT; version 38.
v39 scan-window count fix: replace-oldest keeps
stored count (was slot+1 collapse, nef=4/1146);
version 39.
v40 calibration HUD: pix_ui_show also calls firmware
hud_show ({zh,en} table, final 5 s timeout); version 40.
v41: shoulder codes removed (main-screen HUD only),
menu renamed 像素变化拍摄 / Pixel shift shooting
(Nikon official term, order 150); version 41.
v44 normal-series HUD (our addition, Z7II normal has
no banner): ready / countdown digit per second /
preparing / shooting n/total / 3000 ms result split by
cause, calibration never covered; version 44.
v43 32 shots: frames idx3 (CFG 2-bit unchanged), Z7II
standard order 16 half-pixel grid twice (not our 16
snake, not quarter-pixel), 33-shot calibration, PIXELCAL
112B v1 + 72B tail extension, compact >17-frame log
(clean PF/MF/move lines; cap 24584, END reserve fixed),
version 43.
v42 HUD Z7II architecture/texts: prepare 50, Cal. n/6
Shooting/Analyzing, saving 3001, results 3000 ms
(Grid calibration saved / capture failed / RAW
alignment unreliable / not converged / save failed /
canceled); version 42.
v35 cal window 192->320 Q8 all frames (real v34 f1
coherent lock 220 Q8 from drift seed, valid=0 rc=-8);
suspect frame err>160 Q8 not adjusted, maxerr still
counts it (no save); version 35.
8 = 2x2 + half-offset, 16 = 4x4 snake; WAIT delay
snapshot, timeout delay+23 s; log buffer 32768.
v22 calibration (REVERTED in v23): premove BOTH axes
(x+18, y+36); HOLD required |tgt-meas|<=20, 2
consecutive of up to 10; SETTLE<n> lines.  Real v22
8-frame run: log clean (HOLD within ~20, CAPDONE x8,
abort=0) but displacement collapsed ~1/4, RMS 1.039
vs v21 0.298 (measure-tool crop change is a confound
handled separately).  v23 restores v21 motion
exactly: premove (x, y+36), HOLD single matching
read (st22=0x40 + target only, no meas gate, up to
5), no SETTLE line/flush before HOLD; header
pre=+0,+36 hold=v21.  Version 23, firmware
unchanged.  v24: half level 13/14 -> 18/20 only
(v23 real RMS 0.274, half frames short ~0.35 px,
full frames exact); version 24, header half=18,20.
v25: x levels 18/26/39 -> 22/31/42 (two v24 runs
x short ~0.25 px at every level, y ok); version 25,
header pos=28,29 half=23,23.  v26 pooled-fit
intermediate x 23/28/40, y 23/29/44; version 26,
header pos=28,29 half=23,23.  v27 stage-1 cal
probe: 4th sub row 标定/Calibration (order 400)
arms like the switch but forces 8 frames (CFG frames
untouched, cal not persisted); after a successful
8-frame series + restore the worker scans A:\\DCIM
subdirs (mask 0x10) and NEF entries root+subdirs
(masks 0x27+0x07 dedup, stored cap 64, newest by
date/time/name tracked past the cap), dumps
CALDIR/CALNEF, opens the newest NEF, lseek size,
reads 64B header (CALNEW/CALOPEN/CALSIZE/CALREAD/
CALHDR/CALMAGIC/CALEND calibration=not_done).
Abort/partial = CALSKIP, scan/open/lseek/magic
failure = CALFAIL, auto OFF + settings restore on
every path.  Scandir mock invokes the callback with
a 0x220 entry exactly like FILESVC (copy-only cb).
Scenario 59 now proves a meas offset
beyond v22's 20 still admits on the first HOLD read.

Mocks menu_register, FILESVC, clock, task delay, BodyVR
send 0x100F2436 and the stock D2 sender 0x101C8100.
Telemetry fixture for the baseline reads is a real
shooting capture (st22=01, tgt=0,-5,4, meas=3,-9,1);
the menu STEP1 capture (st22=00, tgt=-444,-8819,-8814,
meas=-472,-2833,-2475) remains the follow-fail /
restored fixture.  Follow polls return synthetic
hold telemetry (st22=0x40).  Completion is delivered
from the delay mock with stock completion effects
(output filled for F040, status byte, slot/busy cleared,
cb record); callback code itself is unit-tested by
direct call.
"""
import json
import math
import struct
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_SP)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import BUILD  # noqa: E402
import z6_nef_fixture as z6fx  # noqa: E402
from cli import load_package  # noqa: E402

_pixel_pkg = load_package("pixel")

BASE = 0x21000000          # relocated load base (!= LINK_BASE)
STACK = 0x22000000
SENTINEL = 0x23000000
REGISTER = 0x10D30840
REGISTER_SUB = 0x10D32900
CHOICE_OPEN = 0x10D3107E
F_OPEN, F_CLOSE, F_READ, F_WRITE = (0x1027DB32, 0x1027DB5C,
                                    0x1027DBA8, 0x1027DBD8)
F_LSEEK, F_SCANDIR = 0x1027DC06, 0x1027DE54
SCAN_RET = SENTINEL + 0x100  # scandir callback return trap
CLOCK_NOW = 0x101F6EB2
DELAY = 0x10170CCA  # w_delay entry 0x10170CCB with thumb bit
SEND = 0x100F2436
D2_SEND = 0x101C8100
GET, SET, RELEASE = 0x10409234, 0x10409240, 0x101EEDB4
CAP_SLOT, CAP_STATE, CAP_BYTE = 0xC23766A8, 0xC18B84E0, 0xC20AA8E3
TIMER_START, TIMER_STOP = 0x10408ED8, 0x10408F12
TIMER_SETEXTRA = 0x1040904A
TIMER_SLOT = 0xC200D7F0 + 0x16 * 0x18
# worker task API (sound_host au_ensure_consumer pattern)
MALLOC, DCACHE = 0x10164A44, 0x101EBD3C
EVENT_CREATE, TASK_CREATE = 0x10171008, 0x10170BF6
TASK_ENTRY, TASK_START = 0x10170CEC, 0x10170D32
TASK_SIGNAL = 0x10170D38
TASK_DELETE, EVENT_DELETE = 0x10036048, 0x10052F20
MENU_PREP, MENU_POST = 0x102752E0, 0x10402598  # v10 exit
INPUT_REGISTER = 0x1002FD82  # firmware input host (v14)
# v38 toplcd host API (toplcd_host.py, manifest)
TL_ACQUIRE, TL_RELEASE, TL_SET = 0x10D31240, 0x10D31244, 0x10D31248
# v42 HUD publish API (hud_host.py F cave; firmware side is
# covered in test_multi_unicorn, here record PIXEL's calls)
HUD_SHOW, HUD_CLEAR = 0x111E24C0, 0x111E24C8
# v19 input-dispatcher slot/table/native (input_host.py)
DISP_TABLE, DISP_SLOT = 0xC2376CC0, 0xC2376D34
DISP_NATIVE = 0x1005F757
DISP_CBS = (0x10062A71, 0x10062A57, 0x10060A0D, 0x100609D9)
TASK_TEMPLATE = 0xC18FE314
HEAP = 0xC1A00000
SW0 = 0xC1F90DF8
GUI_ROOT_PTR = 0xC181F930
PHASE_BYTE = 0xC183DF3C
READY_WORD = 0xC2376DAC
MENU_ROOT = 0x00010002
HALF, FULL = 0x80000000, 0x40000000
VIDEO_BYTE = 0xC24CC980  # v53: 0 photo / nonzero video (AF AU_CTX)
STATE_BYTE = 0xC18B6168
BUSY = 0xC18B619C
CB_SLOT = 0xC18B5EC0
D2_BUF = 0xC23455C4
RESULT = 0xC23456D8
EVENT = 0x042F0021

# Real STEP1 capture R0 (2026-12-15, series 5).
REAL = bytes.fromhex(
    "44fe8ddd92dd080079e9cfe70000ffffffff000000000000"
    "00000000000000000000000028feeff455f6")
assert len(REAL) == 42


def telemetry(tgt, st22, meas):
    buf = bytearray(42)
    struct.pack_into("<hhh", buf, 0, *tgt)
    buf[0x22] = st22
    struct.pack_into("<hhh", buf, 0x24, *meas)
    return bytes(buf)


HOLD_MOVE = telemetry((-16, 0, 0), 0x40, (-20, 5, -3))
HOLD_CENTRE = telemetry((0, 0, 0), 0x40, (3, -2, 1))
RESTORED = telemetry((-444, -8819, -8814), 0x01,
                     (-472, -2833, -2475))
# v15 baseline fixtures from real shooting logs.
BASELINE = telemetry((0, -5, 4), 0x01, (3, -9, 1))
FAR = telemetry((-95, -279, -182), 0x01, (-106, -283, -185))
# abort=2 log replay: two wandering reads, one match,
# a miss (consecutive count must reset), two matches.
DRIFT_SEQ = [
    FAR,
    telemetry((-62, -184, -119), 0x01, (-62, -188, -121)),
    telemetry((-30, -90, -60), 0x01, (-32, -95, -62)),
    FAR,
    telemetry((-30, -90, -60), 0x01, (-32, -95, -62)),
    telemetry((-20, -60, -40), 0x01, (-22, -64, -42)),
]


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 \
                else (crc << 1) & 0xFFFF
    return crc


def level_px(v, pts):
    # v43 exact sensor model: command levels = 0/.5/1/1.5 px
    if v <= 0:
        return 0.0
    for i in range(1, 4):
        if v <= pts[i]:
            return (0.5 * (i - 1)
                    + 0.5 * (v - pts[i - 1]) / (pts[i] - pts[i - 1]))
    return 1.5 + 0.5 * (v - pts[3]) / (pts[3] - pts[2])


def pixelcal_v1(mask=1, saved4=(0,0,28,0,28,26,0,26), pattern=0):
    # v42 112B file: real-camera 4-shot table
    b = bytearray(112)
    b[:4] = b"Z6PC"; b[4] = 1; b[5] = mask; b[6] = pattern
    b[8:8 + len(saved4)] = bytes(saved4)
    b[110:112] = crc16(b[:110]).to_bytes(2, "big")
    return bytes(b)


def pixelcal_184(mask=1):
    # v43 184B: v1 region + Z6P2 32 table (origin first)
    b = bytearray(pixelcal_v1(mask=mask)) + bytearray(72)
    b[112:116] = b"Z6P2"; b[116] = 8
    b[118:182] = bytes([0, 0] + [28, 29] * 31)
    b[182:184] = crc16(b[112:182]).to_bytes(2, "big")
    return bytes(b)


def cfg(enabled, byte5=0):
    body = b"Z6PX" + bytes([enabled, byte5])
    return body + crc16(body).to_bytes(2, "big")


def build_tail():
    man = json.loads((BUILD / "loader-manifest.json").read_text())
    data, tail = _pixel_pkg.pack_package(man, man["resident_id"])
    assert data[:4] == b"Z6LP"
    resident, link = struct.unpack_from("<II", data, 8)
    assert resident == man["resident_id"] and link == 0x20000000
    off, sections = 24, {}
    while off < len(data):
        stype, _flags, slen = struct.unpack_from("<HHI", data, off)
        sections[stype] = data[off + 8:off + 8 + slen]
        off += 8 + slen
    assert sections[3] == struct.pack("<I", 0), "PIXEL has EDITS"
    meta = sections[5]
    pkg_id, version = struct.unpack_from("<II", meta, 0)
    assert pkg_id == 0x50495831 and version == 57, hex(pkg_id)
    # no card log at all: no .LOG path in the binary
    assert b".LOG" not in data and b"PIXEL.CFG" in data
    tail = bytearray(sections[1])
    # package audit: exactly two F1F1 movw sites (move +
    # centre share the exchange; opcode loaded at 2 sites)
    nrel, = struct.unpack_from("<I", sections[2], 0)
    delta = BASE - link
    for i in range(nrel):
        entry, = struct.unpack_from("<I", sections[2], 4 + 4 * i)
        rtype, roff = entry >> 28, entry & 0x0FFFFFFF
        if rtype == 0:      # ABS32
            val, = struct.unpack_from("<I", tail, roff)
            struct.pack_into("<I", tail, roff, val + delta)
        else:               # MOVT: patch imm16 high half
            hw1, hw2 = struct.unpack_from("<HH", tail, roff)
            imm = ((hw1 & 0x0400) << 1) | ((hw1 & 0xF) << 12) | \
                ((hw2 & 0x7000) >> 4) | (hw2 & 0xFF)
            imm = (imm + (delta >> 16)) & 0xFFFF
            hw1 = (hw1 & ~0x040F) | ((imm >> 1) & 0x0400) | \
                ((imm >> 12) & 0xF)
            hw2 = (hw2 & ~0x70FF) | ((imm << 4) & 0x7000) | \
                (imm & 0xFF)
            struct.pack_into("<HH", tail, roff, hw1, hw2)
    return data, bytes(tail)


class Harness:
    def __init__(self, files=None, send_mode="ok", cb_after=2,
                 state_byte=1, busy=0, slot=0, status=0,
                 move_status=0, d2=(2, 3, 0x03), follow=True,
                 unstable=False, drift=False, d2_cb=True, ready=0,
                 release_mode="ok", timer_busy=False,
                 touch_after_release=False, snd="enabled",
                 worker_fail=None, frame0_clear_after=None,
                 touch_on_move=False, hold_fail=False,
                 hold_meas_seq=None,
                 defer_capbyte=False, input_fail=False,
                 review=1, disp="ok", entry_meta=None,
                 lseek_fail=False, set_fail=False, lang=26):
        _data, tail = build_tail()
        # v48: log buffer is the tail's last 24584B, RAM
        # only; tests read it as a code-path trace, the
        # card never sees it (F_OPEN below refuses .LOG)
        self.logbuf = BASE + len(tail) - 24584
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(BASE, 0x20000)
        self.uc.mem_write(BASE, tail)
        self.uc.mem_map(STACK, 0x10000)
        self.uc.mem_map(SENTINEL, 0x1000)
        self.uc.mem_map(0xC18B5000, 0x4000)
        self.uc.mem_map(0xC2345000, 0x1000)
        self.uc.mem_map(0xC2376000, 0x1000)
        # v19 dispatcher fixture: native signature word,
        # callback table registrants, slot = native.
        # v20: table[0..3] are edge-registered by stock
        # 0x10060a38, never at boot: "zero_table" = no
        # shutter press since boot, "half_only" = half
        # press/release only (idx1/2 still zero).
        self.uc.mem_map(DISP_NATIVE & ~0xFFF, 0x1000)
        self.uc.mem_write(DISP_NATIVE - 1, struct.pack(
            "<I", 0x41F0E92D if disp != "bad_sig" else 0))
        for i, cb in enumerate(DISP_CBS):
            if disp == "zero_table" or \
                    (disp == "half_only" and i in (1, 2)):
                cb = 0
            elif disp == "bad_table" and i == 1:
                cb = 0x10060001
            self.uc.mem_write(DISP_TABLE + 4 * i, struct.pack(
                "<I", cb))
        self.uc.mem_write(DISP_SLOT, struct.pack(
            "<I", DISP_NATIVE if disp != "bad_slot"
            else 0x10060001))
        self.native_calls = []
        self.uc.mem_map(0xC20AA000, 0x1000)
        self.uc.mem_map(0xC181F000, 0x1000)
        self.uc.mem_map(0xC183D000, 0x1000)
        self.uc.mem_map(0xC1F90000, 0x1000)
        self.uc.mem_map(0xC200D000, 0x1000)
        self.uc.mem_map(VIDEO_BYTE & ~0xFFF, 0x1000)
        self.uc.mem_map(TASK_TEMPLATE & ~0xFFF, 0x1000)
        self.uc.mem_write(TASK_TEMPLATE,
                          bytes(range(0x40, 0x40 + 0x1C)))
        self.uc.mem_map(HEAP, 0x100000)
        # sound host state mock: own page -> menu block
        # (magic) -> state at +8200 (magics), flags enabled
        self.uc.mem_map(0xC1833000, 0x1000)
        self.uc.mem_map(0xC1900000, 0x4000)
        self.snd_block = 0xC1900000
        self.snd_state = self.snd_block + 8200
        self.uc.mem_write(0xC18335A4 + 0x28,
                          struct.pack("<I", self.snd_block + 0x9C0))
        self.uc.mem_write(0xC18335A4 + 0x24,
                          struct.pack("<I", 0))
        self.uc.mem_write(self.snd_block,
                          struct.pack("<I", 0x5A364853))
        self.uc.mem_write(self.snd_state,
                          struct.pack("<I", 0x5A364155))
        self.uc.mem_write(self.snd_state + 68,
                          struct.pack("<I", 0x5A364155))
        self.uc.mem_write(self.snd_state + 16, bytes([0x13]))
        self.uc.mem_write(self.snd_state + 44,
                          struct.pack("<I", 1))
        self.snd_mode = snd
        if snd == "disabled":
            self.uc.mem_write(self.snd_state + 16, bytes([0x10]))
        elif snd == "no_ptr":
            self.uc.mem_write(0xC18335A4 + 0x28,
                              struct.pack("<I", 0))
        elif snd == "bad_host_magic":
            self.uc.mem_write(self.snd_block,
                              struct.pack("<I", 0x12345678))
        elif snd == "bad_state_magic":
            self.uc.mem_write(self.snd_state + 68,
                              struct.pack("<I", 0x12345678))
        else:
            assert snd == "enabled", snd
        # GUI root chain: [ptr]->a, [a+8]!=0, [a+0xc]->b,
        # [b]->c, [c]=root id.  Scratch in C1F90 page.
        a, b, c = 0xC1F90100, 0xC1F90200, 0xC1F90300
        self.uc.mem_write(GUI_ROOT_PTR, struct.pack("<I", a))
        self.uc.mem_write(a + 8, struct.pack("<I", 1))
        self.uc.mem_write(a + 0xC, struct.pack("<I", b))
        self.uc.mem_write(b, struct.pack("<I", c))
        self.root_addr = c
        self.set_root(MENU_ROOT)
        self.uc.mem_write(SW0, struct.pack("<I", 0))
        self.uc.mem_write(READY_WORD, struct.pack("<I", ready))
        self.release_mode = release_mode
        self.touch_after_release = touch_after_release
        if timer_busy:
            self.uc.mem_write(TIMER_SLOT, struct.pack("<I", 1))
            self.uc.mem_write(TIMER_SLOT + 0x10,
                              struct.pack("<I", 0x10001001))
        for page in {x & ~0xFFF for x in (REGISTER, REGISTER_SUB, CHOICE_OPEN, F_OPEN, F_LSEEK, F_SCANDIR, CLOCK_NOW, DELAY, SEND, D2_SEND, GET, SET, RELEASE, TIMER_START, TIMER_STOP, TIMER_SETEXTRA, MALLOC, DCACHE, EVENT_CREATE, TASK_CREATE, TASK_START, TASK_SIGNAL, TASK_DELETE, EVENT_DELETE, MENU_PREP, MENU_POST, INPUT_REGISTER, TL_ACQUIRE, HUD_SHOW)}:
            self.uc.mem_map(page, 0x1000)
        self.uc.mem_write(STATE_BYTE, bytes([state_byte]))
        self.uc.mem_write(BUSY, struct.pack("<I", busy))
        self.uc.mem_write(CB_SLOT, struct.pack("<I", slot))
        d2buf = bytearray(16)
        d2buf[0], d2buf[1], d2buf[8] = d2
        self.uc.mem_write(D2_BUF, bytes(d2buf))
        self.files = dict(files or {})
        self.fds = {}
        self.next_fd = 3
        self.now = 100000
        self.desc = None
        self.sub_descs = []
        self.choice_opened = []
        self.send_mode = send_mode
        self.cb_after = cb_after
        self.status = status
        self.move_status = move_status
        self.follow = follow
        self.unstable = unstable
        self.drift = drift
        self.d2_cb = d2_cb
        self.sends = []        # (raw_req, cb, payload_bytes)
        self.d2_sends = []     # (sel0, sel1, flags, cb)
        self.delays = []
        self.pending = None    # (delays_left, cb, out, opcode)
        self.pending_d2 = None
        self.phase = "pre"
        self.pos = (0, 0)
        self.lang = lang
        self.cal_malloc_fail = False   # v45 prepare alloc fail
        self.follow_miss = 0           # v45 dirty-log misses/move
        self.settings = {0x1100:lang,7:1,0x208:1,0x576:0,0x507:0,0x506:1,0x501:0,0x567:2,0x568:2,0x569:0,0x308:review,0x402:0,0x502:0,0x56b:0}
        self.input_fail = input_fail
        self.input_handler = None
        self.input_ctx = None
        self.releases = []
        self.release_cbs = []
        self.pre_count = 0
        self.worker_fail = worker_fail  # consumed once
        self.task_calls = []   # (name, args...)
        self.signals = []      # (client, bits)
        self.worker_client = None
        self.worker_cb = None
        self.worker_scheduled = False
        self.worker_running = False
        self.heap = HEAP
        self.dcache_cleans = []
        self.menu_calls = []   # (prep/post, r0, r1, pending)
        self.frame0_clear_after = frame0_clear_after
        self.touch_on_move = touch_on_move
        self.hold_fail = hold_fail
        self.hold_meas_seq = hold_meas_seq
        self.moved_reads = 0
        self.entry_meta = entry_meta or {}
        self.lseek_fail = lseek_fail
        self.set_fail = set_fail  # v44 settings-prep abort=5
        self.scan_calls = []   # (dirpath, mask)
        self.tl_calls = []     # v38 (acquire/set/release, ...)
        self.hud_calls = []    # v40 (show, zh, en, timeout)
        self.hud_clear_ctx = []  # v46 (switch, END in log)
        self.scan = None
        self.open_calls = []   # (path, flags)
        self.defer_capbyte = defer_capbyte
        self.cal_mallocs = []
        self.make_nefs = False
        self.mark_nefs = False   # v47 real-layout NEFs
        self.mark_cap_stuck = False
        self.nx_fail_file = None  # v56: fail its dir append
        self.mark_no_xmp = False
        self.mark_open_owned = []
        # v52: (op, path, pos, len) for real card NEFs
        # only (calibration nef_shifts fixtures excluded),
        # so marker file-service call counts are pinned
        self.nef_io = []
        self.emu_count = 300000000
        self.cal_drift_q8 = (0, 0)   # v31: total drift/round
        self.cal_drift_cycle = 5     # frames per cal round
        self.cal_level_model = False  # v43 exact levels
        self.nef_shifts = {}
        self.nef_seq = 0
        self.nef_row_cache = {}
        self.restored_reads = 0
        self.defer_polls = None
        self.wait_block_polls = None
        self.interval_cancel_polls = None
        self.delay_hook = None  # v53: fn(ms) on every task delay
        self.release_hook = None  # v53: fn(n) at each capture
        # hook only mock entry addresses (v28 cal LK is
        # tens of millions of instructions; a global code
        # hook makes unicorn crawl)
        for _a in (REGISTER, REGISTER_SUB, CHOICE_OPEN,
                   F_OPEN, F_CLOSE, F_READ, F_WRITE,
                   F_LSEEK, F_SCANDIR, SCAN_RET, CLOCK_NOW,
                   DELAY, SEND, D2_SEND, GET, SET, RELEASE,
                   TIMER_START, TIMER_STOP, TIMER_SETEXTRA,
                   MALLOC, DCACHE, EVENT_CREATE, TASK_CREATE,
                   TASK_START, TASK_SIGNAL, TASK_DELETE,
                   EVENT_DELETE, MENU_PREP, MENU_POST,
                   INPUT_REGISTER, TL_ACQUIRE, TL_RELEASE,
                   TL_SET, HUD_SHOW, HUD_CLEAR,
                   DISP_NATIVE & ~1):
            self.uc.hook_add(UC_HOOK_CODE, self.hook,
                             begin=_a, end=_a + 2)

    def note_nef_io(self, op, path, pos=0, length=0):
        if path.upper().endswith(".NEF") \
                and path not in self.nef_shifts:
            self.nef_io.append((op, path, pos, length))

    def read_str(self, addr):
        out = b""
        while True:
            b = self.uc.mem_read(addr + len(out), 1)
            if b == b"\0":
                return out.decode()
            out += b

    def ret(self, val=0):
        self.uc.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        self.uc.reg_write(UC_ARM_REG_PC,
                          self.uc.reg_read(UC_ARM_REG_LR))

    def call(self, addr, r0=0, r1=0, r2=0):
        self.uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        self.uc.reg_write(UC_ARM_REG_R0, r0)
        self.uc.reg_write(UC_ARM_REG_R1, r1)
        self.uc.reg_write(UC_ARM_REG_R2, r2)
        self.uc.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        self.uc.emu_start(addr | 1, SENTINEL, count=self.emu_count)
        return self.uc.reg_read(UC_ARM_REG_R0)

    def state(self):
        return BASE + 0x100

    def word(self, addr):
        return struct.unpack("<I", self.uc.mem_read(addr, 4))[0]

    def init(self):
        assert self.call(BASE) == 1
        assert self.word(self.state()) == 0x5A365031  # Z6P1
        return self.desc

    def action(self):
        fn = self.word(self.desc + 16)
        ctx = self.word(self.desc + 24)
        return self.call(fn & ~1, ctx)

    def set_root(self, root):
        self.uc.mem_write(self.root_addr, struct.pack("<I", root))

    def set_shutter(self, bits):
        self.uc.mem_write(SW0, struct.pack("<I", bits))

    def press_full(self):
        # v16 firmware publish modelled exactly: live word0
        # stored with full bits masked out (HALF only),
        # handler(ctx, live, orig_word0) returns eaten;
        # publish restores the full bits on a zero return.
        assert self.input_handler, "input handler not registered"
        self.set_shutter(HALF)
        eaten = self.call(self.input_handler & ~1,
                          self.input_ctx, SW0, HALF | FULL)
        if not eaten:
            self.set_shutter(HALF | FULL)
        return self.word(SW0)

    def release_full(self):
        assert self.input_handler
        self.set_shutter(0)
        eaten = self.call(self.input_handler & ~1,
                          self.input_ctx, SW0, 0)
        assert eaten == 0

    def shutter_event(self, state, src=0):
        # v17/v18 shutter contract: handler(ctx, src,
        # state 1 down / 0 up) -> eaten; src 0 publisher,
        # 1 pair dispatch, 2 event bus
        assert self.input_handler
        return self.call(self.input_handler & ~1,
                         self.input_ctx, src, state)

    def dispatch(self, flags):
        # call whatever the event-task slot holds (native
        # mock before arm, own dispatcher after arm)
        slot = self.word(DISP_SLOT)
        assert slot & 1, hex(slot)
        return self.call(slot & ~1, flags)

    def cap_gate(self):
        # firmware cap_wrap asks handler(ctx, src=4, 1)
        return self.call(self.input_handler & ~1,
                         self.input_ctx, 4, 1)

    def timer_cb(self):
        cb = self.word(TIMER_SLOT + 0x10)
        assert cb, "timer not armed"
        # dispatcher stops the one-shot before calling
        self.uc.mem_write(TIMER_SLOT, struct.pack("<I", 0))
        self.uc.mem_write(TIMER_SLOT + 0x10, struct.pack("<I", 0))
        self.now += 25
        return self.call(cb & ~1)

    def raw_cb(self, cb):
        # stale/duplicate timer delivery, slot untouched
        self.now += 25
        return self.call(cb & ~1)

    def set_live(self):
        self.uc.mem_write(0xC1F90100 + 8, struct.pack("<I", 0))

    def set_menu(self):
        self.uc.mem_write(0xC1F90100 + 8, struct.pack("<I", 1))
        self.set_root(MENU_ROOT)
        self.uc.mem_write(PHASE_BYTE, bytes([0]))

    def set_playback(self):
        # image review: playback root type 3, phase byte 1
        self.uc.mem_write(0xC1F90100 + 8, struct.pack("<I", 1))
        self.set_root(0x00010003)
        self.uc.mem_write(PHASE_BYTE, bytes([1]))

    def pump_worker(self):
        # run the signalled worker task (mock signal only
        # schedules; series must not run in the timer cb)
        runs = 0
        while self.worker_scheduled:
            self.worker_scheduled = False
            runs += 1
            assert runs <= 3 and self.worker_cb, runs
            self.worker_running = True
            try:
                self.call(self.worker_cb & ~1, 1)
            finally:
                self.worker_running = False
        return runs

    def drive_series(self):
        # exit menu to live view: stock CLEARS the page
        # stack (count=0) -- regression for 2026-12-16
        # no-trigger bug.  Eaten full press (strict
        # full_owned), release, 20x25 ms shutter-free
        # -> phase 3, next poll shooting+free -> timer
        # producer signals worker; pump runs the series.
        self.set_live()
        assert self.press_full() == HALF  # full eaten (v16)
        assert self.word(self.state() + 0x15C) == 1  # owned
        self.timer_cb()
        self.release_full()
        for _ in range(21):
            self.timer_cb()
        self.pump_worker()

    def run_series(self):
        self.action()
        self.drive_series()

    def value(self):
        fn = self.word(self.desc + 12)
        ctx = self.word(self.desc + 24)
        return self.read_str(self.call(fn & ~1, ctx))

    def sub_value(self, i):
        desc = self.sub_descs[i]
        fn = self.word(desc + 12)
        return self.read_str(self.call(fn & ~1,
                                       self.word(desc + 24)))

    def sub_action(self, i):
        desc = self.sub_descs[i]
        fn = self.word(desc + 16)
        return self.call(fn & ~1, self.word(desc + 24))

    def choice(self, which):
        # which 0 = frames +0x2a0, 1 = delay +0x2c0,
        # 2 = interval +0xf20 (v30), 3 = cal +0xee0 (v45)
        return self.state() + (0x2A0, 0x2C0, 0xF20, 0xEE0)[which]

    def choice_call(self, which, field, idx=None):
        desc = self.choice(which)
        fn = self.word(desc + field)
        ctx = self.word(desc + 28)
        if idx is None:
            return self.call(fn & ~1, ctx)
        return self.call(fn & ~1, ctx, idx)

    def utf16_at(self, addr):
        raw = bytes(self.uc.mem_read(addr, 64))
        end = next(i for i in range(0, 64, 2)
                   if raw[i:i + 2] == b"\0\0")
        return raw[:end].decode("utf-16-le")

    def choice_label(self, which, idx):
        return self.utf16_at(self.choice_call(which, 12, idx))

    def cal_open(self):
        self.sub_action(3)
        assert self.choice_opened[-1:] == [self.choice(3)], \
            self.choice_opened

    def cal_arm(self, idx=None):
        # v45: cal row opens the list; confirm arms idx
        # (default: the configured count, as pre-v45 did)
        self.cal_open()
        if idx is None:
            idx = self.word(self.state() + 0x238)
        return self.choice_call(3, 20, idx)

    def call_regs(self, addr, r0=0, r1=0):
        # call with r4-r7 sentinels; return (r0, [r4..r7])
        sent = [0x11111111, 0x22222222, 0x33333333, 0x44444444]
        for reg, val in zip((UC_ARM_REG_R4, UC_ARM_REG_R5,
                             UC_ARM_REG_R6, UC_ARM_REG_R7), sent):
            self.uc.reg_write(reg, val)
        out = self.call(addr, r0, r1)
        return out, [self.uc.reg_read(r) for r in
                     (UC_ARM_REG_R4, UC_ARM_REG_R5,
                      UC_ARM_REG_R6, UC_ARM_REG_R7)], sent

    def log_bytes(self):
        n = self.word(self.state() + 0x30)
        assert 0 <= n <= 24584, n
        return bytes(self.uc.mem_read(self.logbuf, n))

    def log(self):
        # v48: RAM trace only, never a card file
        return self.log_bytes().decode()

    def opcodes(self):
        return [struct.unpack_from("<H", raw, 0)[0]
                for raw, _cb, _pay in self.sends]

    def telemetry_now(self):
        if self.phase == "pre":
            self.pre_count += 1
            if self.drift:
                return DRIFT_SEQ[min(self.pre_count - 1,
                                     len(DRIFT_SEQ) - 1)]
            if self.unstable:
                return FAR
            return BASELINE
        if not self.follow:
            return REAL
        if self.phase == "restored":
            self.restored_reads += 1
            if self.restored_reads > 2:
                # next cal round baseline: VR normal again
                self.phase = "pre"
                self.pre_count = 0
                return BASELINE
            return RESTORED
        x, y = self.pos
        tgt = (-4*x, -4*y, -4*y)
        self.moved_reads += 1
        if self.moved_reads <= self.follow_miss:
            # v45 dirty log: follow poll miss (st22 lost),
            # then the same move follows normally
            return telemetry(tgt, 0x00,
                             (tgt[0]+2, tgt[1]-1, tgt[2]+1))
        if self.hold_fail and self.moved_reads > 2:
            # follow (2 reads) held, HOLD re-verify reads
            # lose st22: target still matches
            return telemetry(tgt, 0x00,
                             (tgt[0]+2, tgt[1]-1, tgt[2]+1))
        if (self.hold_meas_seq is not None
                and self.moved_reads > 2
                and self.moved_reads - 3
                < len(self.hold_meas_seq)):
            # v23 scenario 59: HOLD read with scripted
            # meas offset (all axes) from tgt; follow
            # reads unaffected.  v21 hold must ignore it.
            off = self.hold_meas_seq[self.moved_reads - 3]
            return telemetry(tgt, 0x40,
                             (tgt[0]+off, tgt[1]+off,
                              tgt[2]+off))
        return telemetry(tgt, 0x40, (tgt[0]+2, tgt[1]-1, tgt[2]+1))

    # v28 virtual synthetic NEF (4000x2000 packed14,
    # same layout as pixel-cal/test_cal_host.c); only
    # green samples carry scene, bands cover C patches.
    NEF_W, NEF_H = 4000, 2000
    NEF_STRIDE = (4000 * 14 + 7) // 8
    NEF_STRIP = 8 + 2 + 3 * 12 + 4 + 8 + 2 + 12 + 4 + 18 + 2 + 2 * 12 + 4 + 16 + 2 + 11 * 12 + 4
    NEF_SIZE = NEF_STRIP + NEF_STRIDE * NEF_H
    def nef_header(self):
        if getattr(self, "_nef_hdr", None):
            return self._nef_hdr
        W,H,STRIDE,strip=self.NEF_W,self.NEF_H,self.NEF_STRIDE,self.NEF_STRIP
        ifd0=8; subarr=ifd0+2+3*12+4; exif=subarr+8
        note=exif+2+12+4; raw=note+18+2+2*12+4+16
        out=bytearray(strip)
        def p16(o,v): struct.pack_into("<H",out,o,v)
        def p32(o,v): struct.pack_into("<I",out,o,v)
        def ent(o,tag,typ,cnt,val):
            p16(o,tag);p16(o+2,typ);p32(o+4,cnt);p32(o+8,val)
        out[0:2]=b"II";p16(2,42);p32(4,ifd0);p16(ifd0,3)
        ent(ifd0+2,0x014A,4,2,subarr);ent(ifd0+14,0x8769,4,1,exif)
        ent(ifd0+26,0x0112,3,1,1);p32(ifd0+38,0)
        p32(subarr,raw);p32(subarr+4,raw)
        p16(exif,1);ent(exif+2,0x927C,7,64,note);p32(exif+14,0)
        out[note:note+18]=b"Nikon\0\x02\x11\x00\x00II*\0\x08\x00\x00\x00"
        p16(note+18,2);ent(note+20,0x0093,3,1,10)
        ent(note+32,0x0045,3,4,18+2+2*12+4-10);p32(note+44,0)
        for i,v in enumerate((8,8,6048,4024)): p16(note+48+2*i,v)
        p16(raw,11)
        for i,(tag,typ,cnt,val) in enumerate([
            (0x00FE,4,1,0),(0x0100,4,1,W),(0x0101,4,1,H),
            (0x0102,3,1,14),(0x0103,3,1,1),(0x0106,3,1,32803),
            (0x0111,4,1,strip),(0x0115,3,1,1),(0x0116,4,1,H),
            (0x0117,4,1,STRIDE*H),(0x828E,1,4,0x02010100)]):
            ent(raw+2+12*i,tag,typ,cnt,val)
        p32(raw+2+132,0)
        self._nef_hdr=bytes(out)
        return self._nef_hdr
    def nef_row(self,dx,dy,y):
        key=(round(dx,4),round(dy,4),y)
        row=self.nef_row_cache.get(key)
        if row is not None:
            return row
        row=bytearray(self.NEF_STRIDE+8)
        if 330 < y < 670 or 1330 < y < 1670:
            # only C patch x-ranges carry scene
            xs = list(range(840 + (y & 1 ^ 1), 1162, 2)) + list(range(2840 + (y & 1 ^ 1), 3162, 2))
            for x in xs:
                sx,sy=x-dx,y-dy
                v=int(7000+1150*math.sin(sx*0.037+sy*0.011)
                      +850*math.sin(sx*0.009-sy*0.057+1.7)
                      +580*math.sin((sx+sy)*0.14+0.6)
                      +360*math.sin(sx*0.31-sy*0.19)
                      +220*math.sin(sx*0.53+sy*0.37+2.9))
                v=max(200,min(16000,v))
                bit=x*14;byte=bit>>3;sh=bit&7
                cur=row[byte]|(row[byte+1]<<8)|(row[byte+2]<<16)
                cur|=v<<sh
                row[byte]=cur&255;row[byte+1]=(cur>>8)&255
                row[byte+2]=(cur>>16)&255
        row=bytes(row[:self.NEF_STRIDE])
        self.nef_row_cache[key]=row
        return row
    def nef_read(self,path,pos,length):
        dx,dy=self.nef_shifts[path]
        end=min(pos+length,self.NEF_SIZE)
        out=bytearray()
        while pos<end:
            if pos<self.NEF_STRIP:
                n=min(end,self.NEF_STRIP)-pos
                out+=self.nef_header()[pos:pos+n];pos+=n
            else:
                off=pos-self.NEF_STRIP
                y,ro=divmod(off,self.NEF_STRIDE)
                n=min(end-pos,self.NEF_STRIDE-ro)
                out+=self.nef_row(dx,dy,y)[ro:ro+n];pos+=n
        return bytes(out)
    def scandir_entries(self, dirpath):
        """[(name, attr, date, time, size)] in file order.

        DCIM subdirs are implicit (attr 0x10); entry_meta
        path -> (attr, date, time, size-or-None) overrides
        file metadata (default archive, date/time 0)."""
        out, seen = [], set()
        for path, data in self.files.items():
            if dirpath == "A:\\DCIM":
                if not path.startswith("A:\\DCIM\\"):
                    continue
                rest = path[8:]
                if "\\" in rest:
                    name = rest.split("\\")[0]
                    meta = self.entry_meta.get(
                        "A:\\DCIM\\" + name, (0x10, 0, 0, 0))
                else:
                    name = rest
                    meta = self.entry_meta.get(
                        path, (0x20, 0, 0, None))
            elif dirpath.startswith("A:\\DCIM\\"):
                prefix = dirpath + "\\"
                if not path.startswith(prefix):
                    continue
                rest = path[len(prefix):]
                if "\\" in rest:
                    continue
                name = rest
                meta = self.entry_meta.get(path, (0x20, 0, 0, None))
            else:
                continue
            if name in seen:
                continue
            seen.add(name)
            attr, date, time_, size = meta
            out.append((name, attr, date, time_,
                        len(data) if size is None else size))
        return out

    def scan_next(self):
        st = self.scan
        if st["i"] >= len(st["entries"]):
            self.scan = None
            self.uc.reg_write(UC_ARM_REG_R0, 0x80000030)
            self.uc.reg_write(UC_ARM_REG_PC, st["lr"])
            return
        name, attr, date, time_, size = st["entries"][st["i"]]
        st["i"] += 1
        entry = bytearray(0x220)
        raw = name.encode()
        entry[:len(raw)] = raw
        entry[0x20E] = attr
        struct.pack_into("<HH", entry, 0x210, date, time_)
        struct.pack_into("<Q", entry, 0x218, size)
        self.uc.mem_write(STACK + 0xF000, bytes(entry))
        self.uc.reg_write(UC_ARM_REG_R0, STACK + 0xF000)
        self.uc.reg_write(UC_ARM_REG_LR, SCAN_RET | 1)
        self.uc.reg_write(UC_ARM_REG_PC, st["cb"])  # keep thumb bit

    def hook(self, uc, addr, size, _ud):
        if addr == REGISTER:
            self.desc = uc.reg_read(UC_ARM_REG_R0)
            self.ret(0)
        elif addr == REGISTER_SUB:
            self.sub_descs.append(uc.reg_read(UC_ARM_REG_R0))
            self.ret(0)
        elif addr == CHOICE_OPEN:
            self.choice_opened.append(
                uc.reg_read(UC_ARM_REG_R0))
            self.ret(0)
        elif addr == (DISP_NATIVE & ~1):
            # native dispatcher mock: record forwarded flags
            self.native_calls.append(uc.reg_read(UC_ARM_REG_R0))
            self.ret(0)
        elif addr in (TL_ACQUIRE, TL_RELEASE, TL_SET):
            name = {TL_ACQUIRE: "acquire", TL_RELEASE: "release",
                    TL_SET: "set"}[addr]
            self.tl_calls.append(
                (name, uc.reg_read(UC_ARM_REG_R0),
                 uc.reg_read(UC_ARM_REG_R1),
                 uc.reg_read(UC_ARM_REG_R2)))
            assert uc.reg_read(UC_ARM_REG_R0) == self.state()
            self.ret(0)
        elif addr in (HUD_SHOW, HUD_CLEAR):
            if addr == HUD_CLEAR:
                self.hud_calls.append(("clear",
                                       uc.reg_read(UC_ARM_REG_R0)))
                self.hud_clear_ctx.append((
                    self.word(self.state() + 0xC),
                    b"END abort=" in self.log_bytes()))
            else:
                desc = uc.reg_read(UC_ARM_REG_R0)
                (_sv, token, flags, timeout, table,
                 _r0, _r1, _r2, _geom, _xy, _wh) = \
                    struct.unpack("<11I", uc.mem_read(desc, 44))
                assert _sv == 44 | (1 << 16) and flags == 2
                # v50 API v2: reserved zero, has_x|has_y
                # centre anchor, x=360 y=70, no w/h
                assert (_r0, _r1, _r2) == (0, 0, 0)
                assert _geom == 3 and _xy == 360 | (70 << 16)
                assert _wh == 0
                assert token == self.state(), hex(token)
                zh_p, en_p = struct.unpack(
                    "<II", uc.mem_read(table, 8))
                def _u16(p):
                    raw = bytes(uc.mem_read(p, 64))
                    end = next(i for i in range(0, 64, 2)
                               if raw[i:i + 2] == b"\0\0")
                    return raw[:end].decode("utf-16-le")
                self.hud_calls.append(
                    ("show", _u16(zh_p), _u16(en_p), timeout))
            self.ret(0)
        elif addr == INPUT_REGISTER:
            slot = uc.reg_read(UC_ARM_REG_R0)
            assert slot == 1, slot
            self.input_handler = uc.reg_read(UC_ARM_REG_R1)
            self.input_ctx = uc.reg_read(UC_ARM_REG_R2)
            assert self.input_handler & 1
            assert self.input_ctx == self.state()
            self.ret(-1 if self.input_fail else 0)
        elif addr == SCAN_RET:
            st, self.scan = self.scan, None
            if uc.reg_read(UC_ARM_REG_R0) != 0:
                # callback stopped the scan: rc 0 (findclose)
                uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, st["lr"])
            else:
                self.scan = st
                self.scan_next()
        elif addr == F_SCANDIR:
            path = self.read_str(uc.reg_read(UC_ARM_REG_R0))
            mask = uc.reg_read(UC_ARM_REG_R1) & 0xFF
            self.scan_calls.append((path, mask))
            if not any(k.startswith(path + "\\")
                       for k in self.files):
                self.ret(-2)
                return
            entries = [e for e in self.scandir_entries(path)
                       if e[1] & mask
                       or (not mask & 0x20 and e[1] == 0)]
            self.scan = {"entries": entries, "i": 0,
                         "cb": uc.reg_read(UC_ARM_REG_R2),
                         "lr": uc.reg_read(UC_ARM_REG_LR)}
            self.scan_next()
        elif addr == F_LSEEK:
            fd, off, whence, out = (
                uc.reg_read(UC_ARM_REG_R0),
                uc.reg_read(UC_ARM_REG_R1),
                uc.reg_read(UC_ARM_REG_R2),
                uc.reg_read(UC_ARM_REG_R3))
            if self.lseek_fail:
                self.ret(0)
                return
            path, _pos = self.fds[fd]
            size = self.NEF_SIZE if path in self.nef_shifts else len(self.files[path])
            pos = size if whence == 2 else off
            self.note_nef_io("seek", path, pos)
            self.fds[fd][1] = pos
            uc.mem_write(out, struct.pack("<i", pos))
            self.ret(1)
        elif addr == F_OPEN:
            path = self.read_str(uc.reg_read(UC_ARM_REG_R0))
            mode = uc.reg_read(UC_ARM_REG_R1)
            # no card log is ever opened, any scenario
            assert not path.upper().endswith(".LOG"), path
            self.open_calls.append((path, mode))
            if mode == 2:
                # v47 stock flags=2: read/write existing
                # only, never create/truncate
                self.mark_open_owned.append(
                    self.word(self.state() + 0x15C))
                if path not in self.files:
                    self.ret(-1)
                    return
            if mode == 0 and path not in self.files:
                self.ret(-1)
                return
            if mode == 0x302:
                self.files[path] = b""
            fd = self.next_fd
            self.next_fd += 1
            self.fds[fd] = [path, 0]
            self.note_nef_io("open", path)
            self.ret(fd)
        elif addr == F_READ:
            fd, buf, length = (uc.reg_read(UC_ARM_REG_R0),
                               uc.reg_read(UC_ARM_REG_R1),
                               uc.reg_read(UC_ARM_REG_R2))
            nptr = uc.reg_read(UC_ARM_REG_R3)
            path, pos = self.fds[fd]
            chunk = self.nef_read(path,pos,length) if path in self.nef_shifts else self.files[path][pos:pos + length]
            self.note_nef_io("read", path, pos, length)
            uc.mem_write(buf, chunk)
            uc.mem_write(nptr, struct.pack("<I", len(chunk)))
            self.fds[fd][1] += len(chunk)
            self.ret(0)
        elif addr == F_WRITE:
            fd, buf, length = (uc.reg_read(UC_ARM_REG_R0),
                               uc.reg_read(UC_ARM_REG_R1),
                               uc.reg_read(UC_ARM_REG_R2))
            nptr = uc.reg_read(UC_ARM_REG_R3)
            path, pos = self.fds[fd]
            if (self.nx_fail_file
                    and path.endswith(self.nx_fail_file)
                    and length == 330):
                self.ret(-1)   # the no-XMP IFD0 copy append
                return
            # v47: writes honour the file position and
            # extend with zeros (stock semantics); the old
            # always-append mock could not test a random
            # write or an 8-byte pointer commit
            data = bytearray(self.files[path])
            if pos > len(data):
                data += bytes(pos - len(data))
            chunk = bytes(uc.mem_read(buf, length))
            data[pos:pos + length] = chunk
            self.note_nef_io("write", path, pos, length)
            self.files[path] = bytes(data)
            self.fds[fd][1] = pos + length
            uc.mem_write(nptr, struct.pack("<I", length))
            self.ret(0)
        elif addr == F_CLOSE:
            _closed = self.fds.pop(uc.reg_read(UC_ARM_REG_R0),
                                   None)
            if _closed:
                self.note_nef_io("close", _closed[0])
            self.ret(0)
        elif addr == CLOCK_NOW:
            ptr = uc.reg_read(UC_ARM_REG_R0)
            uc.mem_write(ptr, struct.pack("<II", 0, self.now))
            self.ret(0)
        elif addr == DELAY:
            ms = uc.reg_read(UC_ARM_REG_R0)
            self.delays.append(ms)
            self.now += ms
            self.ret(0)
            if self.pending is not None:
                left, cb, out, opcode = self.pending
                left -= 1
                if left <= 0:
                    self.pending = None
                    self.deliver(cb, out, opcode)
                else:
                    self.pending = (left, cb, out, opcode)
            if (self.frame0_clear_after is not None
                    and ms == 25 and self.worker_running):
                self.frame0_clear_after -= 1
                if self.frame0_clear_after <= 0:
                    self.frame0_clear_after = None
                    self.set_shutter(0)
            if (self.wait_block_polls is not None
                    and ms == 100 and self.worker_running
                    and not self.sends):
                self.wait_block_polls -= 1
                if self.wait_block_polls <= 0:
                    self.wait_block_polls = None
                    uc.mem_write(CAP_STATE + 1, bytes([0]))
                    uc.mem_write(CAP_STATE + 8, bytes([0]))
                    uc.mem_write(CAP_STATE + 0xE, bytes([0]))
                    self.set_live()
            if (self.interval_cancel_polls is not None
                    and ms == 100 and self.worker_running
                    and len(self.releases) >= 1):
                self.interval_cancel_polls -= 1
                if self.interval_cancel_polls <= 0:
                    self.interval_cancel_polls = None
                    st = self.state()
                    bits = self.word(st + 0x1A4) | 1
                    uc.mem_write(st + 0x1A4,
                                 struct.pack("<I", bits))
            if self.defer_polls is not None and ms == 100:
                self.defer_polls -= 1
                if self.defer_polls <= 0:
                    self.defer_polls = None
                    uc.mem_write(CAP_BYTE, bytes([0]))
            if self.delay_hook is not None:
                self.delay_hook(ms)
            if self.pending_d2 is not None:
                left, cb = self.pending_d2
                left -= 1
                if left <= 0:
                    self.pending_d2 = None
                    self.deliver_d2(cb)
                else:
                    self.pending_d2 = (left, cb)
        elif addr == GET:
            self.ret(self.settings.get(uc.reg_read(UC_ARM_REG_R0), 0))
        elif addr == SET:
            if self.set_fail:
                self.ret(0)
                return
            self.settings[uc.reg_read(UC_ARM_REG_R0)] = uc.reg_read(UC_ARM_REG_R1)
            self.ret(1)
        elif addr == RELEASE:
            req = uc.reg_read(UC_ARM_REG_R0)
            self.releases.append(bytes(uc.mem_read(req, 20)))
            self.release_cbs.append(uc.reg_read(UC_ARM_REG_R1))
            # stock ret=30: menu context (real log: ready word 1 pressed / 0 free, 0x20 never seen)
            if (self.release_mode == "ret30"
                    or (self.word(self.root_addr) == MENU_ROOT
                        and self.word(0xC1F90100 + 8) != 0)
):
                self.ret(30)
                return
            state = self.state()
            if self.release_mode == "never":
                # v11 real shape: ret=0, cb never
                # dispatched, stock busy bytes stay set
                # (+1=3 mode, +8=1, +0xe=3 at release)
                uc.mem_write(CAP_STATE + 1, bytes([3]))
                uc.mem_write(CAP_STATE + 8, bytes([1]))
                uc.mem_write(CAP_STATE + 0xE, bytes([3]))
                self.ret(0)
                return
            if self.release_mode == "ev34":
                # not a stock delivery to this cb (other
                # slot, r1=ptr): must fail, never accept
                uc.mem_write(state + 0x11C,
                             struct.pack("<I", 0x04100034))
                uc.mem_write(state + 0x120,
                             struct.pack("<I", 0xC18B84E0))
                uc.mem_write(state + 0x118, struct.pack("<I", 1))
                self.ret(0)
                return
            if self.defer_capbyte and len(self.releases) == 4:
                uc.mem_write(CAP_BYTE, bytes([1]))
                self.defer_polls = 5
            uc.mem_write(state + 0x11C, struct.pack("<I", 0x04100038))
            uc.mem_write(state + 0x120, struct.pack("<I", 0))
            uc.mem_write(state + 0x118, struct.pack("<I", 1))
            if self.make_nefs:
                self.nef_seq += 1
                pth = f"A:\\DCIM\\100NZ6_1\\DSC_{self.nef_seq:04d}.NEF"
                x, y = self.pos
                self.files[pth] = b"NEF"
                _fi = (self.nef_seq - 1) % self.cal_drift_cycle
                _fr = _fi / (self.cal_drift_cycle - 1)
                self.nef_shifts[pth] = (
                    (-level_px(x, (0, 23, 28, 40)),
                     level_px(y, (0, 23, 29, 44)))
                    if self.cal_level_model else
                    (-x / 26.0 + self.cal_drift_q8[0] / 256.0 * _fr,
                     y / 31.0 + self.cal_drift_q8[1] / 256.0 * _fr))
                self.entry_meta[pth] = (0x20, 0x5D90, 0x6000 + self.nef_seq * 0x20, self.NEF_SIZE)
            if self.mark_nefs:
                self.nef_seq += 1
                pth = (f"A:\\DCIM\\101NCZ_6\\"
                       f"DSC_{2400 + self.nef_seq:04d}.NEF")
                _nef = z6fx.make_nef(seed=self.nef_seq)
                if self.mark_no_xmp:
                    _b = bytearray(_nef)
                    for _i in range(28):
                        if struct.unpack_from(
                                "<H", _b, 10 + _i * 12)[0] == 700:
                            struct.pack_into(
                                "<H", _b, 10 + _i * 12, 0x02BD)
                    _nef = bytes(_b)
                self.files[pth] = _nef
                self.entry_meta[pth] = (
                    0x20, 0x5D90, 0x6000 + self.nef_seq * 0x20,
                    None)
                if (self.mark_cap_stuck
                        and len(self.releases)
                        == self.word(state + 0x2E0)):
                    uc.mem_write(CAP_BYTE, bytes([1]))
            if self.touch_after_release:
                self.set_shutter(HALF | FULL)
            if self.release_hook is not None:
                self.release_hook(len(self.releases))
            self.ret(0)
        elif addr == TIMER_START:
            tid, ms, cb = (uc.reg_read(UC_ARM_REG_R0),
                           uc.reg_read(UC_ARM_REG_R1),
                           uc.reg_read(UC_ARM_REG_R2))
            assert tid == 0x16 and ms == 25 and cb & 1
            if self.word(TIMER_SLOT):
                self.ret(0)
                return
            uc.mem_write(TIMER_SLOT, struct.pack("<I", 1))
            uc.mem_write(TIMER_SLOT + 0x10, struct.pack("<I", cb))
            uc.mem_write(TIMER_SLOT + 0x14, struct.pack("<I", 0))
            self.ret(1)
        elif addr == TIMER_SETEXTRA:
            # stock: if slot active, +0x14 = value (survive
            # menu/playback-exit clear-all)
            assert uc.reg_read(UC_ARM_REG_R0) == 0x16
            if self.word(TIMER_SLOT):
                uc.mem_write(TIMER_SLOT + 0x14, struct.pack(
                    "<I", uc.reg_read(UC_ARM_REG_R1)))
            self.ret(0)
        elif addr == TIMER_STOP:
            assert uc.reg_read(UC_ARM_REG_R0) == 0x16
            uc.mem_write(TIMER_SLOT, struct.pack("<I", 0))
            uc.mem_write(TIMER_SLOT + 0x10, struct.pack("<I", 0))
            self.ret(0)
        elif addr == MALLOC:
            size, pool = (uc.reg_read(UC_ARM_REG_R0),
                          uc.reg_read(UC_ARM_REG_R1))
            assert pool == 0 and size in (0x60, 16384, 786432), (size, pool)
            if size == 0x60:
                self.task_calls.append(("malloc", size))
            else:
                self.cal_mallocs.append(size)
            if size == 16384 and self.cal_malloc_fail:
                self.ret(0)
                return
            if size == 0x60 and self.worker_fail == "malloc":
                self.worker_fail = None
                self.ret(0)
                return
            ret = self.heap
            uc.mem_write(ret, b"\xa5" * size)
            self.heap = (ret + size + 64 + 15) & ~15
            self.ret(ret)
        elif addr == DCACHE:
            self.dcache_cleans.append(
                (uc.reg_read(UC_ARM_REG_R0),
                 uc.reg_read(UC_ARM_REG_R1)))
            self.ret(0)
        elif addr == EVENT_CREATE:
            ptr, name_ptr = (uc.reg_read(UC_ARM_REG_R0),
                             uc.reg_read(UC_ARM_REG_R1))
            name = self.read_str(name_ptr)
            self.task_calls.append(("event_create", ptr, name))
            assert name == "Z6PIXEL", name
            handle = 0 if self.worker_fail == "event" else 0x1000
            if self.worker_fail == "event":
                self.worker_fail = None
            uc.mem_write(ptr, struct.pack("<I", handle))
            self.ret(handle)
        elif addr == TASK_CREATE:
            client, entry, desc = (uc.reg_read(UC_ARM_REG_R0),
                                   uc.reg_read(UC_ARM_REG_R1),
                                   uc.reg_read(UC_ARM_REG_R2))
            cb = self.word(client + 0x2C)
            mask = self.word(client + 0x30)
            self.task_calls.append(
                ("task_create", client, entry, desc, cb, mask))
            assert entry == (TASK_ENTRY | 1), hex(entry)
            assert desc == client + 0x40 and mask == 1
            assert cb & 1 and BASE <= (cb & ~1) < BASE + 0x20000
            # descriptor template copy, name at desc+0x10
            tmpl = bytes(range(0x40, 0x40 + 0x1C))
            assert bytes(uc.mem_read(client + 0x40, 0x1C)) == \
                tmpl[:0x10] + b"Z6PIXEL\0" + tmpl[0x18:]
            assert self.word(client + 0x5C) == 0xFFFFFFFF
            self.worker_client = client
            self.worker_cb = cb
            uc.mem_write(client, struct.pack("<I", 0x2000))
            ret = 1 if self.worker_fail == "task" else 0
            if self.worker_fail == "task":
                self.worker_fail = None
            self.ret(ret)
        elif addr == TASK_START:
            client = uc.reg_read(UC_ARM_REG_R0)
            self.task_calls.append(("task_start", client))
            assert client == self.worker_client
            ret = 1 if self.worker_fail == "start" else 0
            if self.worker_fail == "start":
                self.worker_fail = None
            self.ret(ret)
        elif addr == TASK_SIGNAL:
            client, bits = (uc.reg_read(UC_ARM_REG_R0),
                            uc.reg_read(UC_ARM_REG_R1))
            self.task_calls.append(("signal", client, bits))
            self.signals.append((client, bits))
            assert client == self.worker_client and bits == 1
            assert client == self.word(self.state() + 0x1F4)
            # schedule only: worker runs on pump_worker();
            # a new series starts with baseline telemetry
            self.phase = "pre"
            self.pre_count = 0
            self.worker_scheduled = True
            self.ret(0)
        elif addr in (TASK_DELETE, EVENT_DELETE):
            self.task_calls.append(
                ("task_delete" if addr == TASK_DELETE
                 else "event_delete",
                 uc.reg_read(UC_ARM_REG_R0)))
            self.ret(0)
        elif addr == MENU_PREP:
            self.menu_calls.append(
                ("prep", uc.reg_read(UC_ARM_REG_R0), None,
                 self.word(self.state() + 0x1FC)))
            self.ret(0)
        elif addr == MENU_POST:
            self.menu_calls.append(
                ("post", uc.reg_read(UC_ARM_REG_R0),
                 uc.reg_read(UC_ARM_REG_R1),
                 self.word(self.state() + 0x1FC)))
            self.ret(0)
        elif addr == SEND:
            req = uc.reg_read(UC_ARM_REG_R0)
            cb = uc.reg_read(UC_ARM_REG_R1)
            raw = bytes(uc.mem_read(req, 40))
            opcode, = struct.unpack_from("<H", raw, 0)
            pay_ptr, = struct.unpack_from("<I", raw, 0x1C)
            pay = bytes(uc.mem_read(pay_ptr, 10)) if pay_ptr \
                else None
            self.sends.append((raw, cb, pay))
            if self.send_mode == "refuse_all" or \
                    (self.send_mode == "refuse_move"
                     and opcode == 0xF1F1 and pay[1] == 28 and pay[3] == 36):
                self.ret(0)
                return
            uc.mem_write(CB_SLOT, struct.pack("<I", cb))
            uc.mem_write(BUSY, struct.pack("<I", 1))
            out, = struct.unpack_from("<I", raw, 0x24)
            if self.send_mode == "timeout_move" and \
                    opcode == 0xF1F1 and pay[1] == 28 and pay[3] == 36:
                pass            # never deliver
            elif self.send_mode == "timeout_move_late" and \
                    opcode == 0xF1F1 and pay[1] == 28 and pay[3] == 36:
                self.pending = (30, cb, out, opcode)
            else:
                self.pending = (self.cb_after, cb, out, opcode)
            self.ret(1)
        elif addr == D2_SEND:
            sel = uc.reg_read(UC_ARM_REG_R0)
            flags = uc.reg_read(UC_ARM_REG_R1)
            cb = uc.reg_read(UC_ARM_REG_R2)
            sel0, sel1 = uc.mem_read(sel, 2)
            self.d2_sends.append((sel0, sel1, flags, cb))
            if uc.mem_read(STATE_BYTE, 1)[0] != 1:
                self.ret(0)
                return
            # stock sender writes the D2 buffer
            uc.mem_write(D2_BUF, bytes([sel0, sel1]))
            uc.mem_write(D2_BUF + 8, bytes([flags]))
            self.phase = "restored"
            self.restored_reads = 0
            if self.d2_cb:
                self.pending_d2 = (1, cb)
            self.ret(1)

    def deliver(self, cb, out, opcode):
        uc = self.uc
        if opcode == 0xF040:
            uc.mem_write(out, self.telemetry_now())
            status = self.status
        else:
            pay = self.sends[-1][2]
            # phase advances on the acked position command
            # (find by payload of this send: stored order)
            status = self.move_status if pay and pay[1] == 28 and pay[3] == 36 \
                else 0
            if pay:
                if (self.touch_on_move and not self.releases
                        and pay[1] == 0 and pay[3] == 0):
                    self.set_shutter(HALF)
                self.pos = (pay[1], pay[3])
                self.moved_reads = 0
                self.phase = "moved" if self.pos != (0, 0) else "centred"
        uc.mem_write(RESULT, bytes([status]) + b"\0" * 3)
        uc.mem_write(CB_SLOT, struct.pack("<I", 0))
        uc.mem_write(BUSY, struct.pack("<I", 0))
        state = self.state()
        uc.mem_write(state + 0x1C, struct.pack("<I", EVENT))
        uc.mem_write(state + 0x20, struct.pack("<I", status))
        uc.mem_write(state + 0x18, struct.pack("<I", 1))

    def deliver_d2(self, cb):
        state = self.state()
        self.uc.mem_write(state + 0x38,
                          struct.pack("<I", EVENT))
        if self.word(state + 0x3C):
            self.uc.mem_write(state + 0x34,
                              struct.pack("<I", 1))


def check_desc(h):
    desc = h.desc
    size_ver, = struct.unpack("<I", h.uc.mem_read(desc, 4))
    assert size_ver == 32 | (1 << 16), hex(size_ver)
    order, flags = struct.unpack("<HH", h.uc.mem_read(desc + 4, 4))
    assert (order, flags) == (150, 0x303), (order, flags)
    table = h.word(desc + 8)
    cn, en = h.word(table), h.word(table + 4)

    def utf16(addr):
        raw = bytes(h.uc.mem_read(addr, 64))
        end = raw.index(b"\0\0")
        return raw[:end + (end % 2)].decode("utf-16-le")
    assert utf16(cn) == "像素变化拍摄", utf16(cn)
    assert utf16(en) == "Pixel shift shooting", utf16(en)
    summary = h.word(desc + 20)
    assert h.call(summary & ~1, h.word(desc + 24)) == 0
    # v21 group-3 sub rows 开关/张数/延迟 + v27 标定
    # + v30 间隔 (order 350, registered last)
    assert h.sub_descs == [h.state() + o
                           for o in (0x240, 0x260, 0x280,
                                     0x300, 0xF00)], \
        h.sub_descs
    for i, (order, cn_want, en_want) in enumerate((
            (100, "开关", "Enable"), (200, "像素拍摄张数", "Number of shots"),
            (300, "延迟时间", "Delay"),
            (400, "标定", "Calibration"),
            (350, "拍摄间隔", "Interval until next shot"))):
        sd = h.sub_descs[i]
        size_ver, = struct.unpack(
            "<I", h.uc.mem_read(sd, 4))
        assert size_ver == 32 | (1 << 16), hex(size_ver)
        o, f = struct.unpack("<HH", h.uc.mem_read(sd + 4, 4))
        assert (o, f) == (order, 0x302), (i, o, hex(f))
        table = h.word(sd + 8)
        assert utf16(h.word(table)) == cn_want, i
        assert utf16(h.word(table + 4)) == en_want, i
        assert h.word(sd + 24) == h.state()
    for which, cn_want in ((0, "像素拍摄张数"), (1, "延迟时间"),
                           (2, "拍摄间隔"), (3, "标定")):
        cd = h.choice(which)
        size_ver, = struct.unpack(
            "<I", h.uc.mem_read(cd, 4))
        assert size_ver == 32 | (1 << 16), hex(size_ver)
        table = h.word(cd + 4)
        assert utf16(h.word(table)) == cn_want, which
        assert h.word(cd + 28) == h.state()
        for field in (8, 12, 16, 20, 24):
            assert h.word(cd + field) & 1, (which, field)


def check_req_fields(h):
    for raw, cb, pay in h.sends:
        opcode, = struct.unpack_from("<H", raw, 0)
        addr, = struct.unpack_from("<H", raw, 4)
        length, = struct.unpack_from("<H", raw, 8)
        pay_ptr, = struct.unpack_from("<I", raw, 0x1C)
        out, = struct.unpack_from("<I", raw, 0x24)
        assert cb & 1, hex(cb)
        assert raw[2:4] == b"\0\0" and raw[10:0x1C] == b"\0" * 18
        assert raw[0x20:0x24] == b"\0" * 4
        if opcode == 0xF040:
            assert (addr, length, pay_ptr) == (0x0FE0, 42, 0)
            assert out == h.state() + 0x88, hex(out)
            assert pay is None
        else:
            assert opcode == 0xF1F1, hex(opcode)
            assert (addr, length, out) == (0, 0, 0)
            assert pay_ptr == h.state() + 0xB4, hex(pay_ptr)
            _pos = [(0,0),(28,0),(28,29),(0,29),(23,23),(40,23),(40,44),(23,44)] + [(x,y) for y in (0,23,29,44) for x in (0,23,28,40)]
            assert pay in [bytes([0,x,0,y,0,16,16,0,0,2]) for x,y in _pos + [(x,y+36) for x,y in _pos]], pay


def main():
    # 1. happy path: pre x2, move, follow, centre, follow,
    #    restore, final -- exact order and fields
    h = Harness()
    h.init()
    check_desc(h)
    assert h.value() == "OFF" and not h.sends
    assert [h.sub_value(i) for i in range(3)] == \
        ["OFF", "4", "7s"]
    # v10 INIT forces OFF and writes CFG 0
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    # worker not created at INIT
    assert not h.task_calls
    assert h.word(h.state() + 0x1F4) == 0
    assert "A:\\Z6\\PIXEL.LOG" not in h.files
    # menu ON only arms: no sends/releases while in menu,
    # even with a half-press (ret=30 context)
    h.action()
    assert h.value() == "ON"
    # v10 toggling ON writes NO config (persisted 1 was
    # the boot-ON trap); menu exit deferred, not posted
    # in the action itself
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    assert h.word(h.state() + 0x1FC) == 1  # exit_pending
    assert h.menu_calls == []
    assert not h.sends and not h.releases
    # worker created lazily at arm, before any timer cb
    assert [c[0] for c in h.task_calls] == \
        ["malloc", "event_create", "task_create", "task_start"]
    assert h.word(h.state() + 0x1F4) == h.worker_client
    assert h.dcache_cleans == [(h.worker_client + 0x40, 0x1C)]
    assert not h.signals
    # arm log written immediately; shutter sound suppressed
    assert "PIXEL3 ARM on" in h.log() and "snd=1" in h.log()
    assert "sndf=13" in h.log() and "why=0" in h.log()
    assert "poll=0" in h.log() and "ctx=0" in h.log()
    assert "CB " not in h.log()  # callback not run yet
    assert h.uc.mem_read(h.snd_state + 16, 1)[0] & 1 == 0
    assert h.word(h.snd_state + 44) & 1 == 0
    h.set_shutter(HALF)
    h.timer_cb()
    # first timer cb posts the menu exit exactly once:
    # prep(0) then post(msg, 0x10001), pending still set
    # at post time, cleared after, MENUEXIT logged
    assert h.menu_calls == [("prep", 0, None, 1),
                            ("post", 0xC182ECC4, 0x10001, 1)], \
        h.menu_calls
    assert h.word(h.state() + 0x1FC) == 0
    assert "MENUEXIT poll=1" in h.log()
    h.timer_cb()
    assert len(h.menu_calls) == 2      # never twice
    assert not h.sends and not h.releases
    h.set_shutter(0)
    h.drive_series()
    # auto-OFF after the series; sound re-enabled
    assert h.uc.mem_read(h.snd_state + 16, 1)[0] & 1 == 1
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    check_req_fields(h)
    # per frame: PREMOVE+PFx2, MOVE+MFx2, HOLDx1 (v21
    # single matching read, restored v23); then
    # CENTRE+CFx2, RP, FIN
    assert h.opcodes() == [0xF040, 0xF040] + \
        ([0xF1F1, 0xF040, 0xF040] * 2 + [0xF040]) * 4 + \
        [0xF1F1, 0xF040, 0xF040] + [0xF040, 0xF040], h.opcodes()
    assert len(h.releases) == 4
    assert all(r == bytes([0,1,0,0,0,0,0,0,0,0,0,0,1,0,0,0,1,0,0,0]) for r in h.releases)
    pays = [pay for _r, _c, pay in h.sends if pay]
    assert pays == [bytes([0,x,0,y,0,16,16,0,0,2]) for x,y in
                    [(0,36),(0,0),(28,36),(28,0),(28,65),
                     (28,29),(0,65),(0,29),(0,0)]], pays
    assert len(h.d2_sends) == 1
    sel0, sel1, flags, d2cb = h.d2_sends[0]
    assert (sel0, sel1, flags) == (2, 3, 0x83), h.d2_sends
    assert d2cb & 1
    log = h.log()
    print(log)
    # accumulated diagnostics precede the series log,
    # flushed on transitions, never truncated (v6)
    assert log.startswith("PIXEL3 ARM on"), log
    assert "CB poll=" in log and "SEEN poll=" in log
    assert "PHASE" in log and "phase=2" in log
    assert "phase=3" in log and "phase=0" in log
    assert log.index("PIXEL3 ARM on") < \
        log.index("PIXEL3 series=1 frames=4 delay=7s interval=0s")
    assert "ARM ready=00000000" in log
    assert "CAP0 ret=0 ready=00000000" in log
    assert "tgt=0,-5,4 st22=01 meas=3,-9,1" in log
    assert "data=" + BASELINE.hex() in log
    # v15 order: WAIT -> INFO/SET -> PRE0/PRE1 -> D2
    assert log.index("SET9") < log.index("PRE0")
    assert log.index("PRE1") < log.index("D2 snap")
    assert "PRE2" not in log
    assert "D2 snap sel=02,03 flags=03" in log
    assert "\nMOVE1" in log and "pay=001c0000001010000002" in log
    # v13 WAIT: 7 s from press, before PRE/settings/move
    waits = [ln for ln in log.splitlines()
             if ln.startswith("WAIT")]
    assert waits[0].startswith("WAIT ms="), waits
    assert " adm=1 ctx=1 " in waits[0], waits[0]
    assert waits[-1].startswith("WAIT done ms="), waits[-1]
    done_ms = int(waits[-1].split("ms=")[1].split()[0])
    assert 7000 <= done_ms < 8000, done_ms
    assert log.index("WAIT ms=") < log.index("PRE0")
    assert log.index("WAIT done") < log.index("INFO area=")
    assert "DEFER" not in log
    # v23 (=v21) pre-position (x,y+36) + follow, hold x1
    assert "PREMOVE0" in log and "pay=00000024001010000002" in log
    assert "PREMOVE2" in log and "pay=001c0041001010000002" in log
    assert "pre=+0,+36 hold=v21" in log, log
    assert "POSTAB mask=0 pos=0,0 28,0 28,29 0,29" in log, log
    assert "PF0 oc=0" in log and "st22=40 tgt=0,-144,-144" in log
    assert "PF0 oc=0 res=00 st22=40 tgt=-112,-260,-260" in log
    assert log.count("HOLD0 oc=0") == 4, log
    assert "HOLD1" not in log, log
    assert "SETTLE" not in log, log
    assert "MF0 oc=0" in log and "st22=40 tgt=-112,-116,-116" in log
    assert log.count("CAPDONE") == 4 and "SET2 id=0576" in log and "RSET2" in log
    assert "CENTRE0" in log and "pay=00000000001010000002" in log
    assert "CF0 oc=0" in log
    assert "RESTORE0 send=1 flags=83" in log
    assert "RP0 oc=0" in log and "FIN pre st=01" in log
    assert "END abort=0 flags=000007ff hold=1 centre_ack=1 " \
           "restore_sent=1 restore_cb=1" in log, log
    assert "exits=0" in log and "snd=1" in log
    assert "sw=00000000 frame=4 owned=1 cancel=0 miss=0" in log, log
    # v14 image review 0x0308: On -> Off in prep, restored
    assert "SET9 id=0308 orig=1 tgt=0 ok=1" in log, log
    assert "RSET9 id=0308 orig=0 tgt=1 ok=1" in log, log
    assert h.settings[0x308] == 1
    assert h.signals == [(h.worker_client, 1)]
    assert sum(log.count(f"CAP{i} pre\n") for i in range(4)) == 4
    # v48: nothing is flushed to the card any more; the
    # steps still run in exactly this order (RAM trace)
    _steps = ["PIXEL3 series=1", "WAIT ms=", "WAIT done",
              "INFO area=", "SET0", "SET9", "PRE0", "PRE1",
              "D2 snap", "PREMOVE0", "PF0", "\nMOVE0", "MF0",
              "HOLD0", "CAP0 pre", "CAP0 ret=0", "CAPDONE",
              "MOVE1", "CENTRE0", "RESTORE0", "RP0", "FIN",
              "RSET9", "RSET8", "RSET7", "END abort=0"]
    _at = [log.index(x) for x in _steps]
    assert _at == sorted(_at), list(zip(_steps, _at))
    assert not [c for c in h.open_calls
                if c[0].upper().endswith(".LOG")]
    # second arm+series: series 2, D2 buffer now holds
    # restored flags 0x83, snapshot picks that up
    h.run_series()
    assert "series=2" in h.log()
    assert "D2 snap sel=02,03 flags=83" in h.log()
    # worker creation is idempotent across arms
    assert [c[0] for c in h.task_calls].count("event_create") == 1
    assert len(h.signals) == 2
    # second arm posts the menu exit once again (per arm)
    assert [c[0] for c in h.menu_calls] == \
        ["prep", "post", "prep", "post"], h.menu_calls

    # 2. CFG 1 at boot (v10): INIT forces OFF + CFG 0,
    #    does not move/arm, no menu exit pending
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(1)})
    h.init()
    assert h.value() == "OFF" and not h.sends and not h.d2_sends
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    assert h.word(h.state() + 0x1FC) == 0 and h.menu_calls == []
    assert "A:\\Z6\\PIXEL.LOG" not in h.files
    bad = bytearray(cfg(1)); bad[7] ^= 0xFF
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": bytes(bad)})
    h.init()
    assert h.value() == "OFF" and not h.sends
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 3. admission rejects: no send at all, abort=1
    for kw, frag in [(dict(state_byte=0), "pre st=00"),
                     (dict(busy=1), "busy=00000001"),
                     (dict(slot=0x10001001), "slot=10001001")]:
        h = Harness(**kw)
        h.init(); h.run_series()
        assert not h.sends and not h.d2_sends, kw
        log = h.log()
        assert "PRE0" in log and "oc=1" in log and frag in log
        assert "END abort=1" in log and "PREMOVE" not in log
        # v15: settings prep ran first, END restored them
        assert "SET9 id=0308" in log and "RSET9" in log
        assert h.settings[0x308] == 1

    # 4. baseline: res nonzero abort=1 at once; VR never
    #    near centre = 24 polls then abort=2, no move,
    #    settings restored either way
    h = Harness(status=0x7F)
    h.init(); h.run_series()
    assert h.opcodes() == [0xF040] and "END abort=1" in h.log()
    assert "RSET9" in h.log() and h.settings[0x308] == 1
    h = Harness(unstable=True)
    h.init(); h.run_series()
    assert h.opcodes() == [0xF040] * 24, h.opcodes()
    log = h.log()
    assert "PRE23 oc=0" in log and "meas=-106,-283,-185" in log
    assert "END abort=2" in log and not h.d2_sends
    assert "PREMOVE" not in log and not h.releases
    assert "RSET9" in log and h.settings[0x308] == 1
    assert h.delays.count(125) == 23, h.delays
    assert len(log) < 8000, len(log)

    # 4b. v15 drift replay (real abort=2 log head): the
    #     wandering reads that killed v14 now poll until
    #     near-centre+settled twice consecutively (a miss
    #     in between resets the count), series completes
    h = Harness(drift=True)
    h.init(); h.run_series()
    log = h.log()
    assert "PRE1 oc=0 res=00 st22=01 tgt=-62,-184,-119 " \
           "meas=-62,-188,-121" in log, log
    assert "PRE5 oc=0" in log and "PRE6" not in log
    assert log.index("PRE5") < log.index("D2 snap")
    assert h.delays.count(125) == 5, h.delays
    assert len(h.releases) == 4 and "END abort=0" in log, log
    assert len(log) < 8000, len(log)

    # 5. D2 snapshot invalid (sel0=0 / sel0=9): abort=3
    for d2 in [(0, 0, 0), (9, 3, 0x83)]:
        h = Harness(d2=d2)
        h.init(); h.run_series()
        assert h.opcodes() == [0xF040, 0xF040], d2
        assert "END abort=3" in h.log() and not h.d2_sends
        assert "RSET9" in h.log() and h.settings[0x308] == 1

    # 6. move refused: abort=4, no centre, no restore
    #    (the refused send is PREMOVE1 (28,36))
    h = Harness(send_mode="refuse_move")
    h.init(); h.run_series()
    assert h.opcodes() == [0xF040, 0xF040, 0xF1F1, 0xF040,
                           0xF040, 0xF1F1, 0xF040, 0xF040,
                           0xF040, 0xF1F1], h.opcodes()
    log = h.log()
    assert "PREMOVE1" in log and "oc=2" in log
    assert "END abort=4" in log and "CENTRE" not in log
    assert not h.d2_sends

    # 7. move acked with device status != 0: centre and
    #    restore still attempted, no follow polls
    h = Harness(move_status=0x55)
    h.init(); h.run_series()
    # frame0 pre+target, PREMOVE1 status, centre
    assert h.opcodes().count(0xF1F1) == 4, h.opcodes()
    assert len(h.releases) == 1
    assert len(h.d2_sends) == 1
    assert "END abort=0" in h.log()

    # 8. follow never matches (st22 stays 00, real data):
    #    10+10 polls, centre+restore still happen
    h = Harness(follow=False)
    h.init(); h.run_series()
    ops = h.opcodes()
    assert ops.count(0xF1F1) == 2 and len(h.d2_sends) == 1
    log = h.log()
    assert "PF9 oc=0" in log and "CF9 oc=0" in log
    assert "MF" not in log and "HOLD" not in log
    assert "hold=0" in log and "END abort=8" in log

    # 9. move timeout, callback never lands: centre and
    #    restore attempted via bounded idle waits, never
    #    overwriting the pending slot; final read admits
    #    fail.  Only the move F1F1 is ever sent.
    h = Harness(send_mode="timeout_move")
    h.init(); h.run_series()
    assert h.opcodes() == [0xF040, 0xF040, 0xF1F1, 0xF040,
                           0xF040, 0xF1F1, 0xF040, 0xF040,
                           0xF040, 0xF1F1], h.opcodes()
    assert not h.d2_sends
    log = h.log()
    assert "MOVE" in log and "oc=3" in log
    assert log.count("notidle") == 5 + 3, log
    assert "FIN" in log and "oc=1" in log
    assert "END abort=0" in log and "centre_ack=0" in log
    # slot still holds our move callback, untouched
    _raw, cb, _pay = h.sends[-1]
    assert h.word(CB_SLOT) == cb

    # 10. move timeout but callback lands late: centre is
    #     then sent and acked, restore follows
    h = Harness(send_mode="timeout_move_late")
    h.init(); h.run_series()
    pays = [pay for _r, _c, pay in h.sends if pay]
    assert pays[2][1] == 28 and pays[-1][1] == 0, pays
    assert len(h.d2_sends) == 1
    log = h.log()
    assert "centre_ack=1" in log and "END abort=0" in log

    # 11. restore callback never arrives: bounded polls,
    #     sequence still completes with final read
    h = Harness(d2_cb=False)
    h.init(); h.run_series()
    log = h.log()
    assert "RP5 oc=0" in log or "restore_cb=0" in log
    assert "restore_sent=1" in log and "FIN" in log

    # 12. callback code itself: records event/status/flag;
    #     D2 cb only sets flag while armed
    h = Harness()
    h.init(); h.run_series()
    _raw, cb, _pay = h.sends[0]
    state = h.state()
    h.uc.mem_write(state + 0x18, struct.pack("<I", 0))
    h.uc.mem_write(RESULT, bytes([0x42]) + b"\0" * 3)
    h.call(cb & ~1, EVENT, RESULT)
    assert h.word(state + 0x18) == 1
    assert h.word(state + 0x1C) == EVENT
    assert h.word(state + 0x20) == 0x42
    h.uc.mem_write(state + 0x18, struct.pack("<I", 0))
    h.call(cb & ~1, EVENT, 0)
    assert h.word(state + 0x18) == 1
    # v13: release cb pointer must be the real pix_cap_cb
    # (adr.w wrap regression: mock never calls it, so
    # assert + direct-call it here)
    assert len(h.release_cbs) == 4
    assert len(set(h.release_cbs)) == 1, h.release_cbs
    capcb = h.release_cbs[0]
    assert capcb & 1 and BASE <= (capcb & ~1) < BASE + 0x20000
    h.uc.mem_write(state + 0x118, struct.pack("<I", 0))
    h.call(capcb & ~1, 0x04100038, 0)
    assert h.word(state + 0x118) == 1
    assert h.word(state + 0x11C) == 0x04100038
    assert h.word(state + 0x120) == 0
    _s0, _s1, _f, d2cb = h.d2_sends[0]
    h.uc.mem_write(state + 0x34, struct.pack("<I", 0))
    h.uc.mem_write(state + 0x3C, struct.pack("<I", 0))
    h.call(d2cb & ~1, 0x1234)
    assert h.word(state + 0x38) == 0x1234
    assert h.word(state + 0x34) == 0     # disarmed: no flag
    h.uc.mem_write(state + 0x3C, struct.pack("<I", 1))
    h.call(d2cb & ~1, 0x5678)
    assert h.word(state + 0x34) == 1

    # 13. stock ret=30 at capture (ready lost / menu):
    #     CAP0 ret=30, abort=7, centre+restore still run
    h = Harness(release_mode="ret30")
    h.init(); h.run_series()
    log = h.log()
    assert "CAP0 ret=30" in log and "CAPFAIL" in log, log
    assert "END abort=7" in log and "CENTRE0" in log
    assert len(h.releases) == 1 and len(h.d2_sends) == 1
    assert h.value() == "OFF"

    # 14. real-log fixture 2026-12-16: ready word is 1
    #     while pressed, 0 free, bit 0x20 never observed;
    #     series must fire on shooting+free alone (old
    #     0x20 gate cycled phase2/3 -> abort=13)
    h = Harness(ready=0)
    h.init(); h.action()
    h.set_live()
    h.uc.mem_write(READY_WORD, struct.pack("<I", 1))
    assert h.press_full() == HALF; h.timer_cb()
    assert "phase=2" in h.log()
    h.uc.mem_write(READY_WORD, struct.pack("<I", 0))
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    assert h.value() == "OFF"

    # 15. full-press in live view (natural trigger):
    #     release + 500 ms -> series, auto-OFF
    h = Harness()
    h.init(); h.action()
    h.uc.mem_write(0xC1F90100 + 8, struct.pack("<I", 0))
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4 and h.value() == "OFF"
    assert "END abort=0" in h.log()
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 16. arm timeout (120 s): abort=10, auto-OFF
    h = Harness()
    h.init(); h.action()
    h.now += 121000
    h.timer_cb()
    assert not h.sends and h.value() == "OFF"
    log = h.log()
    assert "PIXEL3 ARM on" in log  # accumulated, not cut
    assert "CB poll=1" in log and "SEEN poll=1" in log
    assert "PIXEL3 ARM abort=10" in log
    assert "root=00010002" in log and "count=1" in log
    assert "seen=20" in log  # menu only (ready word 0)
    assert h.uc.mem_read(h.snd_state + 16, 1)[0] & 1 == 1

    # 17. timer slot busy with another owner: arm fails
    #     closed abort=9, switch back OFF, slot untouched
    h = Harness(timer_busy=True)
    h.init(); h.action()
    assert not h.sends and h.value() == "OFF"
    assert "PIXEL3 ARM abort=9" in h.log()
    assert h.word(TIMER_SLOT + 0x10) == 0x10001001
    assert h.word(TIMER_SLOT + 0x14) == 0  # never mark others'
    # arm failure stays in menu: no exit pending/post
    assert h.word(h.state() + 0x1FC) == 0 and h.menu_calls == []
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 17b. survive mark: set after arm and after cb rearm
    #      (menu-exit clear-all would otherwise wipe slot)
    h = Harness()
    h.init(); h.action()
    assert h.word(TIMER_SLOT + 0x14) == 1
    h.timer_cb()
    assert h.word(TIMER_SLOT + 0x14) == 1

    # 18. menu ON then OFF cancels the arm: abort=13,
    #     timer stopped, no sends
    h = Harness()
    h.init(); h.action(); h.action()
    assert not h.sends and h.value() == "OFF"
    assert "PIXEL3 ARM abort=13" in h.log()
    assert h.word(TIMER_SLOT + 0x10) == 0
    # OFF before first cb cancels the deferred menu exit
    assert h.word(h.state() + 0x1FC) == 0 and h.menu_calls == []
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 19. full press during series: abort=12 after
    #     first frame, centre+restore (v11: half-only
    #     no longer aborts, see 32)
    h = Harness(touch_after_release=True)
    h.init(); h.run_series()
    log = h.log()
    assert len(h.releases) == 1 and "END abort=12" in log, log
    assert "sw=c0000000 frame=1" in log, log
    assert "CENTRE0" in log and len(h.d2_sends) == 1
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 20. boot with CFG 1 (v10): row OFF, CFG rewritten
    #     0, not armed; one press arms ON (no CFG write),
    #     first cb exits menu, series runs, auto-OFF
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(1)})
    h.init()
    assert h.value() == "OFF" and "PIXEL.LOG" not in str(h.files)
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    h.action()
    assert h.value() == "ON" and "PIXEL3 ARM on" in h.log()
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    h.drive_series()
    assert [c[0] for c in h.menu_calls] == ["prep", "post"]
    assert len(h.releases) == 4 and "END abort=0" in h.log()
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)


    # 21. image review after the full press (the v5
    #     killer): playback root during phase 2/3 must
    #     NOT reset to phase 1; series fires once review
    #     exits to live view with ready set
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()  # phase 2
    assert "phase=2" in h.log()
    h.set_shutter(0)
    h.set_playback()                       # image review
    for _ in range(20):
        h.timer_cb()                       # free -> phase 3
    log = h.log()
    assert "phase=3" in log and "ctx=2" in log, log
    assert "phase=1" not in log.split("phase=2", 1)[1], log
    for _ in range(10):
        h.timer_cb()                       # still reviewing
    assert not h.releases and not h.sends
    h.set_live()                           # review exits
    h.timer_cb()                           # producer signals
    h.pump_worker()                        # worker series
    assert len(h.releases) == 4 and h.value() == "OFF"
    log = h.log()
    assert "END abort=0" in log and "seen=17" in log, log
    # seen 17 = shooting|half|full(owned)|playback

    # 22. snd 3-state: found-disabled stays disabled;
    #     no-state subcases distinguishable by why
    h = Harness(snd="disabled")
    h.init(); h.action()
    assert "snd=2" in h.log() and "sndf=10" in h.log()
    assert "why=0" in h.log()
    h.drive_series()
    assert len(h.releases) == 4 and "END abort=0" in h.log()
    assert h.uc.mem_read(h.snd_state + 16, 1)[0] & 1 == 0
    for mode, why in [("no_ptr", 1), ("bad_host_magic", 2),
                      ("bad_state_magic", 3)]:
        h = Harness(snd=mode)
        h.init(); h.action()
        log = h.log()
        assert "snd=0" in log and "sndf=00" in log, (mode, log)
        assert f"why={why}" in log, (mode, log)
        h.action()                         # menu OFF cancel
        log = h.log()
        assert "PIXEL3 ARM on" in log
        assert "PIXEL3 ARM abort=13" in log
        assert f"why={why}" in log.split("abort=13", 1)[1]
        assert h.value() == "OFF" and not h.sends

    # 23. callback never fires vs first callback:
    #     ARM poll=0 alone, then SEEN/CB poll=1 flushed
    h = Harness()
    h.init(); h.action()
    log = h.log()
    assert log.count("\n") == 1 and "poll=0" in log, log
    assert "CB " not in log and "SEEN" not in log
    assert "PHASE" not in log and "HB " not in log
    h.timer_cb()                           # still in menu
    log = h.log()
    assert "SEEN poll=1" in log and "CB poll=1" in log, log
    assert "MENUEXIT poll=1" in log, log
    assert [c[0] for c in h.menu_calls] == ["prep", "post"]
    assert "ctx=0" in log and "root=00010002" in log
    assert "seen=20" in log                # menu only
    assert not h.sends and h.value() == "ON"
    h.timer_cb(); h.timer_cb()
    assert len(h.menu_calls) == 2          # exit post once

    # 24. root stays menu: presses ignored, heartbeat
    #     poll counts flushed, timeout keeps diagnostics
    h = Harness()
    h.init(); h.action()
    h.set_shutter(HALF | FULL)
    for _ in range(250):
        h.timer_cb()
    log = h.log()
    assert "HB poll=100" in log and "HB poll=200" in log, log
    assert [c[0] for c in h.menu_calls] == ["prep", "post"]
    assert "phase=2" not in log and not h.sends
    assert h.value() == "ON"
    h.set_shutter(0)
    h.now += 121000
    h.timer_cb()
    log = h.log()
    assert "PIXEL3 ARM on" in log and "HB poll=200" in log
    assert "PIXEL3 ARM abort=10" in log and h.value() == "OFF"
    assert h.uc.mem_read(h.snd_state + 16, 1)[0] & 1 == 1

    # 25. short tap: full press seen for exactly one
    #     25 ms poll still triggers the group
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4 and "END abort=0" in h.log()
    assert "seen=" in h.log()

    # 26. v53: menu root during phase 2 CANCELS (the arm
    #     was seen out of the menu first); the old return
    #     to phase 1 is gone.  Switch OFF, no frame, and a
    #     fresh arm still works
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(5):
        h.timer_cb()
    h.set_menu(); h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert not h.releases and not h.sends and h.value() == "OFF"
    h.action(); h.drive_series()
    assert len(h.releases) == 4 and "END abort=0" in h.log()

    # 27. stale callback exits are logged/counted, not
    #     silent: phase0 EXIT once; running exit counted
    h = Harness()
    h.init(); h.action()
    cb = h.word(TIMER_SLOT + 0x10)
    assert cb
    h.action()                             # disarm abort=13
    assert "EXIT" not in h.log()
    h.raw_cb(cb)
    assert h.log().count("EXIT poll=") == 1, h.log()
    h.raw_cb(cb)
    assert h.log().count("EXIT poll=") == 1, h.log()
    h = Harness()
    h.init(); h.action()
    cb = h.word(TIMER_SLOT + 0x10)
    state = h.state()
    h.uc.mem_write(state + 0x24, struct.pack("<I", 1))
    before = h.log()
    h.raw_cb(cb)                           # running: count only
    assert h.word(state + 0x1EC) == 1
    assert "EXIT" not in h.log()
    assert h.log() == before

    # 28. producer only: timer cb returns with the series
    #     NOT run (no sends/releases/header), pending +
    #     running set, one signal; stale timer cb while
    #     running counts only and cannot race the log;
    #     worker pump then runs the whole series + OFF
    h = Harness()
    h.init(); h.action()
    cb = h.word(TIMER_SLOT + 0x10)
    assert cb and len(h.task_calls) == 4
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()                       # -> phase 3
    assert not h.signals and not h.sends
    assert len(h.task_calls) == 4          # no creation in timer
    h.timer_cb()                           # phase3 producer
    state = h.state()
    assert not h.sends and not h.releases and not h.d2_sends
    log = h.log()
    assert "phase=0" in log and "PIXEL3 series=" not in log
    assert h.word(state + 0x24) == 1       # running
    assert h.word(state + 0x1F8) == 1      # pending
    assert h.signals == [(h.worker_client, 1)]
    assert h.value() == "ON"               # auto-OFF is worker's
    # ON never persisted (v10): CFG stays 0 through series
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    before = h.log()
    h.raw_cb(cb)                           # stale cb in series
    assert h.word(state + 0x1EC) == 1      # exits counted
    assert h.log() == before
    assert h.word(state + 0x1F8) == 1      # pending untouched
    assert h.pump_worker() == 1
    assert len(h.releases) == 4 and "END abort=0" in h.log()
    assert "exits=1" in h.log()
    assert h.word(state + 0x24) == 0 and h.word(state + 0x1F8) == 0
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    assert h.pump_worker() == 0            # no latched re-run

    # 29. worker creation failure at arm: fail closed
    #     abort=14, OFF, no timer, sound restored; next
    #     arm retries creation and the series runs
    for mode, names in [
            ("malloc", ["malloc"]),
            ("event", ["malloc", "event_create"]),
            ("task", ["malloc", "event_create", "task_create",
                      "task_delete", "event_delete"]),
            ("start", ["malloc", "event_create", "task_create",
                       "task_start", "task_delete",
                       "event_delete"])]:
        h = Harness(worker_fail=mode)
        h.init(); h.action()
        assert h.value() == "OFF", mode
        assert "PIXEL3 ARM abort=14" in h.log(), (mode, h.log())
        assert h.word(TIMER_SLOT + 0x10) == 0, mode
        assert h.word(h.state() + 0x1F4) == 0, mode
        assert not h.sends and not h.releases and not h.signals
        assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0), mode
        # arm failure stays in menu: no exit pending/post
        assert h.word(h.state() + 0x1FC) == 0, mode
        assert h.menu_calls == [], mode
        assert h.uc.mem_read(h.snd_state + 16, 1)[0] & 1 == 1
        assert [c[0] for c in h.task_calls] == names, \
            (mode, h.task_calls)
        h.action()                         # retry: creation ok
        assert h.value() == "ON", mode
        h.drive_series()
        assert len(h.releases) == 4, mode
        assert "END abort=0" in h.log(), mode

    # 30. v53: half level already present when the worker
    #     starts (post_clean) cancels in WAIT at once --
    #     the old transient-touch tolerance is gone
    h = Harness(frame0_clear_after=3)
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()
    h.timer_cb()                           # producer
    assert h.worker_scheduled and not h.sends
    h.set_shutter(HALF)
    h.pump_worker()
    log = h.log()
    assert "WAIT touched" in log, log
    assert not h.releases and not h.sends
    assert "END abort=12" in log and "frame=0" in log, log
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 31. v53: half pressed during the frame0 settle is
    #     refused by the pre-capture gate: no capture,
    #     centre+restore, abort=12, auto-OFF
    h = Harness()
    h.init(); h.action()
    seen500 = []
    def _settle_half(ms):
        if ms == 500 and not seen500:
            seen500.append(ms); h.set_shutter(HALF)
    h.delay_hook = _settle_half
    h.drive_series()
    log = h.log()
    assert seen500 and not h.releases, log
    assert "END abort=12" in log and "frame=0" in log, log
    assert "CENTRE0" in log and len(h.d2_sends) == 1
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 32. exact v10 real-log shape under v53: half bit
    #     reasserts on MOVE0.  It now cancels SAFELY (no
    #     capture, centre+restore, OFF) instead of
    #     shooting -- which is why the hands-off camera
    #     test gates this feature: if the current shutter
    #     layer still does this by itself, half-cancel
    #     must not ship
    h = Harness(touch_on_move=True)
    h.init(); h.run_series()
    log = h.log()
    assert not h.releases and "END abort=12" in log, log
    assert "MOVE0" in log and "CAP0" not in log, log
    assert "CENTRE0" in log and len(h.d2_sends) == 1
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 33. v12 capture never completes (v11 real shape:
    #     CAP0 ret=0, protection, log stopped): wait
    #     flushes CAPWAIT t=1..19 with flag/ev/r1/st/
    #     ready/sw, then CAPFAIL at 200 polls, abort=7,
    #     centre+restore still run, auto-OFF
    h = Harness(release_mode="never")
    h.init(); h.run_series()
    log = h.log()
    assert "CAP0 ret=0" in log, log
    waits = [ln for ln in log.splitlines()
             if ln.startswith("CAPWAIT")]
    assert len(waits) == 19, waits
    assert waits[0] == ("CAPWAIT frame=0 t=1 flag=0 "
                        "ev=00000000 r1=00000000 "
                        "st=03,01,03 ready=00000000 "
                        "sw=00000000"), waits[0]
    assert " t=19 " in waits[-1], waits[-1]
    # v48: heartbeats are RAM-only now, still one per
    # second in order, none of them a card write
    assert log.index("CAPWAIT frame=0 t=1 ") < \
        log.index("CAPWAIT frame=0 t=2 ")
    assert ("CAPFAIL ev=00000000 r1=00000000 flag=0 "
            "st=03,01,03") in log, log
    assert "END abort=7" in log and "CENTRE0" in log
    assert len(h.releases) == 1 and len(h.d2_sends) == 1
    # v13: 50 ms completion poll, same 20 s bound
    assert h.delays.count(50) >= 400, h.delays.count(50)
    # v13: centre + restore defer while capture pending
    # (st=03,01,03 never clears): 10 s bound each, then
    # proceed; DEFER lines flushed before CENTRE/RESTORE
    assert "DEFER centre ms=0 st=03,01,03 capb=00" in log, log
    assert "DEFER centre timeout ms=10000" in log, log
    assert "DEFER restore timeout ms=10000" in log, log
    assert log.index("DEFER centre timeout") < \
        log.index("CENTRE0")
    assert log.index("DEFER restore timeout") < \
        log.index("RESTORE0")
    assert h.value() == "OFF"

    # 34. ev34/r1=ptr is not this callback's contract:
    #     immediate CAPFAIL (no 20 s wait), abort=7
    h = Harness(release_mode="ev34")
    h.init(); h.run_series()
    log = h.log()
    assert ("CAPFAIL ev=04100034 r1=c18b84e0 flag=1 "
            "st=00,00,00") in log, log
    assert "CAPWAIT" not in log and "CAPDONE" not in log
    assert "END abort=7" in log and len(h.releases) == 1
    assert h.value() == "OFF"


    # 35. v13 WAIT admission+ctx gate: capture busy and
    #     image review (ctx=2) past the 7 s settle; WAIT
    #     holds PRE/settings/move until both clear, then
    #     the series runs (stock trigger frame model)
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()
    h.timer_cb()                           # producer
    assert h.worker_scheduled and not h.sends
    h.set_playback()
    h.uc.mem_write(CAP_STATE + 8, bytes([1]))
    h.wait_block_polls = 80                # clears ~8 s in
    h.pump_worker()
    log = h.log()
    assert " adm=0 ctx=2 " in log, log
    waits = [ln for ln in log.splitlines()
             if ln.startswith("WAIT")]
    done_ms = int(waits[-1].split("ms=")[1].split()[0])
    assert waits[-1].startswith("WAIT done"), waits[-1]
    assert done_ms > 8000, done_ms
    assert log.index("WAIT done") < log.index("PRE0")
    assert len(h.releases) == 4 and "END abort=0" in log
    assert h.value() == "OFF"

    # 36. v13 WAIT timeout: capture never idle -> 30 s
    #     bound, abort=6, no PRE/settings/move/capture,
    #     auto-OFF (nothing to centre/restore)
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()
    h.timer_cb()                           # producer
    h.uc.mem_write(CAP_STATE + 8, bytes([1]))
    h.pump_worker()
    log = h.log()
    assert "WAIT timeout ms=" in log, log
    tout_ms = int(log.split("WAIT timeout ms=")[1]
                  .split()[0])
    assert tout_ms >= 30000, tout_ms
    assert "END abort=6" in log and "frame=0" in log, log
    assert not h.sends and not h.releases and not h.d2_sends
    assert "PRE0" not in log and "SET0" not in log
    assert "CENTRE" not in log and "RESTORE" not in log
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)

    # 37. v13 WAIT new full press cancels: abort=12
    #     before any send/settings change (live bits set
    #     directly = a restored gate-miss press in WAIT)
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()
    h.timer_cb()                           # producer
    h.set_shutter(HALF | FULL)
    h.pump_worker()
    log = h.log()
    assert "WAIT touched ms=" in log, log
    assert "sw=c0000000" in log, log
    assert "END abort=12" in log and "frame=0" in log, log
    assert not h.sends and not h.releases
    assert "PRE0" not in log and "SET0" not in log
    assert h.value() == "OFF"

    # 38. HOLD re-verify fails: follow held, then
    #     st22 drops; 5 HOLD reads (v21 bound, restored
    #     v23), abort=8, no capture, centre+restore run
    h = Harness(hold_fail=True)
    h.init(); h.run_series()
    log = h.log()
    assert "PF0 oc=0" in log and "MF1 oc=0" in log, log
    for i in range(5):
        assert f"HOLD{i} oc=0" in log, log
    assert "HOLD4 oc=0 res=00 st22=00" in log, log
    assert "HOLD5" not in log, log
    assert "CAP0" not in log and not h.releases, log
    assert "END abort=8" in log and "frame=0" in log, log
    assert "CENTRE0" in log and len(h.d2_sends) == 1
    assert h.value() == "OFF"

    # 39. v13 DEFER clears: CAP_BYTE nonzero after the
    #     last capture, clears during the centre defer;
    #     centre waits, restore needs no defer, abort=0
    h = Harness(defer_capbyte=True)
    h.init(); h.run_series()
    log = h.log()
    assert "DEFER centre ms=0 st=00,00,00 capb=01" in log, log
    assert "DEFER centre done ms=500" in log, log
    assert "DEFER restore" not in log, log
    assert log.index("DEFER centre done") < \
        log.index("CENTRE0")
    assert len(h.releases) == 4 and "END abort=0" in log
    assert h.value() == "OFF"

    # 40. v14 eat gates: disarmed/menu/playback full press
    #     is NOT eaten and does not latch; armed+shooting
    #     eats + latches; held repeat does not cancel;
    #     release + second rising press cancels (timer
    #     disarm abort=12, no series)
    h = Harness()
    h.init()
    h.set_live()
    assert h.press_full() == HALF | FULL      # disarmed
    assert h.word(h.state() + 0x15C) == 0
    h.release_full()
    h.set_menu()
    h.action()                                # arm (menu)
    assert h.press_full() == HALF | FULL      # menu ctx
    assert h.word(h.state() + 0x15C) == 0
    assert h.word(h.state() + 0x204) == 1    # gate miss
    assert h.word(h.state() + 0x1A4) & 4     # poisoned
    h.release_full()
    assert h.word(h.state() + 0x1A4) & 4 == 0
    h.set_playback()
    assert h.press_full() == HALF | FULL      # playback ctx
    assert h.word(h.state() + 0x15C) == 0
    assert h.word(h.state() + 0x204) == 2
    h.release_full()
    h.set_live()
    assert h.press_full() == HALF             # eaten
    assert h.word(h.state() + 0x15C) == 1    # owned latch
    assert h.press_full() == HALF             # held repeat
    assert h.word(h.state() + 0x1A4) & 1 == 0  # no cancel
    h.release_full()
    assert h.press_full() == HALF             # second press
    assert h.word(h.state() + 0x1A4) & 1 == 1  # cancel set
    h.release_full()
    h.timer_cb()                              # cancel disarm
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert "miss=2" in h.log(), h.log()
    assert h.value() == "OFF" and not h.sends and not h.releases
    assert h.word(h.state() + 0x15C) == 0    # latch cleared

    # 41. v14 input register failure: arm fails closed
    #     abort=15, no worker/timer/series, OFF
    h = Harness(input_fail=True)
    h.init()
    assert h.word(h.state() + 0x200) == 0     # reg_ok = 0
    h.action()
    assert h.value() == "OFF"
    assert "PIXEL3 ARM abort=15" in h.log(), h.log()
    assert not h.task_calls and not h.sends and not h.releases
    assert h.word(TIMER_SLOT + 0x10) == 0
    assert h.menu_calls == []

    # 42. v14 cancel during WAIT via eaten second press:
    #     WAIT touched abort=12, live sw shows half only
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()
    h.timer_cb()                              # producer
    assert h.worker_scheduled and not h.sends
    assert h.press_full() == HALF             # eaten cancel
    h.release_full()
    h.pump_worker()
    log = h.log()
    assert "WAIT touched ms=" in log, log
    assert "sw=80000000" in log, log
    assert "END abort=12" in log and "owned=1 cancel=1" in log
    assert not h.sends and not h.releases
    assert h.value() == "OFF"

    # 43. v14 review already Off: SET9 same-value, no
    #     RSET9, series completes, review stays Off
    h = Harness(review=0)
    h.init(); h.run_series()
    log = h.log()
    assert "SET9 id=0308 orig=0 tgt=0 ok=1" in log, log
    assert "RSET9" not in log, log
    assert h.settings[0x308] == 0
    assert len(h.releases) == 4 and "END abort=0" in log

    # 44. v16 strict trigger: half bits never trigger
    #     (v54: nor cancel -- level and release both leave
    #     the arm standing, scenario 88 in full); gate-miss
    #     press poisoned
    #     (held transition into shooting eats level but
    #     never latches); fresh eaten press then works,
    #     miss=1 in END, press_ms stamped at the press
    h = Harness()
    h.init(); h.action(); h.timer_cb()       # menu exit post
    h.set_live()
    h.set_shutter(HALF)
    for _ in range(5):
        h.timer_cb()
    assert "phase=2" not in h.log(), h.log()
    assert h.word(h.state() + 0x15C) == 0
    assert h.value() == "ON"                 # level alone: no cancel
    h.set_shutter(0)
    for _ in range(5):
        h.timer_cb()
    assert "abort=12" not in h.log(), h.log()   # release: no cancel
    assert h.value() == "ON" and not h.sends
    assert h.word(h.state() + 0x1A4) & 0xE1 == 0  # nothing latched
    h = Harness()
    h.init(); h.action(); h.timer_cb()       # menu exit post
    h.set_menu()
    assert h.press_full() == HALF | FULL      # gate miss
    assert h.word(h.state() + 0x204) == 1
    h.set_live()                              # ctx flips held
    assert h.press_full() == HALF             # level eaten
    assert h.word(h.state() + 0x15C) == 0    # never latches
    h.release_full()
    for _ in range(5):
        h.timer_cb()
    assert "phase=2" not in h.log(), h.log()
    assert not h.sends and not h.releases
    press_now = h.now
    assert h.press_full() == HALF             # fresh eaten
    assert h.word(h.state() + 0x15C) == 1
    assert h.word(h.state() + 0x158) == press_now
    h.timer_cb(); h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4, h.log()
    assert "END abort=0" in h.log() and "owned=1" in h.log()
    assert "miss=1" in h.log(), h.log()
    assert "POSTAB mask=0 pos=0,0 28,0 28,29 0,29" in h.log(), h.log()

    # 45. v16 gate-miss press while owned cancels: stock
    #     frame in review must not be followed by four
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()                          # -> phase 3
    h.set_playback()
    assert h.press_full() == HALF | FULL      # miss + cancel
    assert h.word(h.state() + 0x1A4) & 1 == 1
    assert h.word(h.state() + 0x204) == 1
    h.release_full()
    h.timer_cb()                              # cancel disarm
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert "miss=1" in h.log(), h.log()
    assert not h.sends and not h.releases
    assert h.value() == "OFF"

    # 46. v16 WAIT origin is the full press, not release:
    #     hold 1 s, release, series still waits to
    #     press+7000 (done ms ~7000, not ~8000)
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF
    for _ in range(40):
        h.timer_cb()                          # held 1000 ms
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    log = h.log()
    assert len(h.releases) == 4 and "END abort=0" in log, log
    done_ms = int(log.split("WAIT done ms=")[1].split()[0])
    assert 7000 <= done_ms <= 7200, done_ms

    # 47. v16 phase3 long review: timeout hands over to
    #     worker WAIT instead of dropping the trigger
    h = Harness()
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()                          # -> phase 3
    h.set_playback()
    for _ in range(210):
        h.timer_cb()                          # phase3 timeout
        if h.worker_scheduled:
            break
    assert h.worker_scheduled, h.log()
    h.set_live()
    h.pump_worker()
    assert len(h.releases) == 4, h.log()
    assert "END abort=0" in h.log(), h.log()

    # 48. v17 shutter-event eat, setter-first order (real
    #     merge order): report press latches, shutter down
    #     eaten with no double latch/cancel/miss, matching
    #     up eaten, series runs (no ordinary frame path)
    h = Harness()
    h.init(); h.action(); h.timer_cb()
    h.set_live()
    assert h.press_full() == HALF
    assert h.shutter_event(1) == 1            # down eaten
    assert h.word(h.state() + 0x1A4) & 8      # shutter_eaten
    assert h.word(h.state() + 0x1A4) & 1 == 0  # no cancel
    assert h.word(h.state() + 0x204) == 0     # no miss
    assert h.word(h.state() + 0x15C) == 1
    h.timer_cb(); h.release_full()
    assert h.shutter_event(0) == 1            # up eaten
    assert h.word(h.state() + 0x1A4) & 8 == 0
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4, h.log()
    assert "END abort=0" in h.log() and "miss=0" in h.log()
    assert "POSTAB mask=0 pos=0,0 28,0 28,29 0,29" in h.log(), h.log()
    assert "sh=0000010100000000" in h.log(), h.log()

    # 49. v17 shutter-first (report path missed): down alone
    #     latches owned + stamps, later report level eaten
    #     without cancel, up eaten
    h = Harness()
    h.init(); h.action(); h.timer_cb()
    h.set_live()
    press_now = h.now
    assert h.shutter_event(1) == 1
    assert h.word(h.state() + 0x15C) == 1
    assert h.word(h.state() + 0x158) == press_now
    assert h.press_full() == HALF             # same press
    assert h.word(h.state() + 0x1A4) & 1 == 0
    h.timer_cb(); h.release_full()
    assert h.shutter_event(0) == 1
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4, h.log()
    assert "END abort=0" in h.log() and "miss=0" in h.log()

    # 50. v17 shutter gates: disabled down/up stock; menu
    #     gate-miss down stock with miss counted once (by
    #     the report path), up stock; owned second press
    #     down eaten + cancel, up eaten, abort=12
    h = Harness()
    h.init(); h.set_live()
    assert h.shutter_event(1) == 0            # disabled
    assert h.shutter_event(0) == 0
    h.set_menu(); h.action()
    assert h.press_full() == HALF | FULL      # gate miss
    assert h.shutter_event(1) == 0            # stock frame
    assert h.word(h.state() + 0x204) == 1     # counted once
    h.release_full()
    assert h.shutter_event(0) == 0            # up stock
    h.set_live()
    assert h.press_full() == HALF
    assert h.shutter_event(1) == 1
    h.timer_cb(); h.release_full()
    assert h.shutter_event(0) == 1
    assert h.press_full() == HALF             # second press
    assert h.shutter_event(1) == 1            # eaten, cancel
    assert h.word(h.state() + 0x1A4) & 1 == 1
    h.release_full()
    assert h.shutter_event(0) == 1
    h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert "miss=1" in h.log(), h.log()
    assert not h.sends and not h.releases

    # 51. v18 deeper layers: duplicate down at src1/src2
    #     eaten again, counters per layer, END sh= log;
    #     owned+prev_full down eaten despite ctx flap
    h = Harness()
    h.init(); h.action(); h.timer_cb()
    h.set_live()
    assert h.press_full() == HALF
    assert h.shutter_event(1, src=0) == 1
    assert h.shutter_event(1, src=1) == 1   # duplicate
    assert h.shutter_event(1, src=2) == 1   # duplicate
    assert h.word(h.state() + 0x1A4) & 1 == 0  # no cancel
    h.timer_cb(); h.release_full()
    assert h.shutter_event(0, src=0) == 1   # up eaten
    assert h.shutter_event(0, src=1) == 0   # bit3 cleared
    assert h.shutter_event(0, src=2) == 0
    assert h.word(h.state() + 0x208) == 0x01010101
    assert h.word(h.state() + 0x20C) & 0xFFFF == 0x0101
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4, h.log()
    assert "END abort=0" in h.log() and "miss=0" in h.log()
    assert "sh=0101010100000101" in h.log(), h.log()
    # owned, ctx flaps to menu for 2nd press: report
    # counts miss+cancel, pair-layer down still eaten
    h = Harness()
    h.init(); h.action(); h.timer_cb()
    h.set_live()
    assert h.press_full() == HALF
    assert h.shutter_event(1, src=0) == 1
    h.timer_cb(); h.release_full()
    assert h.shutter_event(0, src=0) == 1
    h.set_menu()
    assert h.press_full() == HALF | FULL    # miss+cancel
    assert h.shutter_event(1, src=1) == 1   # safety net
    assert h.word(h.state() + 0x204) == 1
    assert h.word(h.state() + 0x1A4) & 1 == 1
    h.release_full()
    assert h.shutter_event(0, src=1) == 1
    h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert not h.sends and not h.releases

    # 52. v19 dispatcher swap: arm validates + swaps slot;
    #     full-down/up eaten src=3 (latch, paired up),
    #     half + other low bits forwarded singly, high
    #     bits wholesale; series runs, END sh/capgate/disp
    h = Harness()
    h.init()
    assert h.word(DISP_SLOT) == DISP_NATIVE
    h.action(); h.timer_cb()
    slot = h.word(DISP_SLOT)
    assert slot != DISP_NATIVE and slot & 1, hex(slot)
    assert h.word(h.state() + 0x218) == 1      # disp_ok
    assert "disp=1" in h.log(), h.log()
    assert "dwhy=0 slot=1005f757 sig=41f0e92d " \
        "tab=10062a71,10062a57,10060a0d,100609d9" \
        in h.log(), h.log()
    h.set_live()
    # half-down (bit0) + full-down (bit1) + bit5 + bit14:
    # half/other forwarded singly in order, full eaten,
    # high wholesale; owned latched by dispatcher alone
    h.dispatch(0x1 | 0x2 | 0x20 | 0x4000)
    assert h.native_calls == [0x1, 0x20, 0x4000], \
        h.native_calls
    assert h.word(h.state() + 0x15C) == 1      # owned
    assert h.word(h.state() + 0x1A4) & 8       # eaten bit3
    h.timer_cb()
    # full-up (bit2) eaten, half-up (bit3) forwarded
    h.dispatch(0x4 | 0x8)
    assert h.native_calls == [0x1, 0x20, 0x4000, 0x8], \
        h.native_calls
    assert h.word(h.state() + 0x1A4) & 8 == 0
    # capture gate: foreign refused while armed/owned,
    # own_capture passes, count only on refusals
    assert h.cap_gate() == 1
    assert h.word(h.state() + 0x210) == 1      # capgate
    h.uc.mem_write(h.state() + 0x214,
                   struct.pack("<I", 1))
    assert h.cap_gate() == 0                   # own passes
    h.uc.mem_write(h.state() + 0x214,
                   struct.pack("<I", 0))
    assert h.word(h.state() + 0x210) == 1
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4, h.log()       # own frames
    log = h.log()
    assert "END abort=0" in log and "miss=0" in log, log
    assert "sh=0000000001010000" in log, log   # src3 d/u
    assert "capgate=1" in log and "disp=1" in log, log
    # after END owned cleared: gate open again
    assert h.word(h.state() + 0x15C) == 0
    assert h.cap_gate() == 0
    # disabled dispatcher forwards full pair singly
    h.native_calls.clear()
    h.dispatch(0x2 | 0x4)
    assert h.native_calls == [0x2, 0x4], h.native_calls

    # 53. v19/v20 validation fail-closed: foreign table
    #     pointer / bad slot / bad signature -> arm
    #     abort=15 disp=0, slot untouched, no timer,
    #     switch OFF, dwhy subreason + actuals logged
    for disp, dwhy in (("bad_table", 4), ("bad_slot", 1),
                       ("bad_sig", 2)):
        h = Harness(disp=disp)
        h.init(); h.action()
        assert "PIXEL3 ARM abort=15" in h.log(), (disp, h.log())
        assert "disp=0" in h.log(), (disp, h.log())
        assert f"dwhy={dwhy} slot=" in h.log(), (disp, h.log())
        assert "sig=" in h.log() and "tab=" in h.log(), h.log()
        assert h.word(h.state() + 0x21C) == dwhy
        assert h.word(h.state() + 0x218) == 0
        assert h.value() == "OFF"
        assert not h.sends and not h.releases
        if disp != "bad_slot":
            assert h.word(DISP_SLOT) == DISP_NATIVE
    # bad_table actuals: foreign idx1 in tab= snapshot
    h = Harness(disp="bad_table")
    h.init(); h.action()
    assert "tab=10062a71,10060001,10060a0d,100609d9" \
        in h.log(), h.log()

    # 54. v20 boot-state table: zero_table (no shutter
    #     press since boot -- the v19 real-camera state)
    #     and half_only (idx1/2 zero) must arm, swap the
    #     slot and log tab= actuals; once stock registers
    #     idx1/2 on the full edges (write-then-signal),
    #     the dispatcher eats full-down/up src=3
    for disp, tab in (
            ("zero_table",
             "tab=00000000,00000000,00000000,00000000"),
            ("half_only",
             "tab=10062a71,00000000,00000000,100609d9")):
        h = Harness(disp=disp)
        h.init(); h.action(); h.timer_cb()
        slot = h.word(DISP_SLOT)
        assert slot != DISP_NATIVE and slot & 1, (disp, hex(slot))
        assert h.word(h.state() + 0x218) == 1, disp
        assert h.word(h.state() + 0x21C) == 0, disp
        assert "disp=1" in h.log() and tab in h.log(), \
            (disp, h.log())
        assert h.value() == "ON", disp
        # stock edge handler registers idx1 then signals
        # bit1; idx2 then bit2 (0x10060a38 order)
        h.set_live()
        h.uc.mem_write(DISP_TABLE + 4, struct.pack(
            "<I", DISP_CBS[1]))
        h.dispatch(0x2)
        assert h.native_calls == [], (disp, h.native_calls)
        assert h.word(h.state() + 0x15C) == 1, disp  # owned
        h.timer_cb()
        h.uc.mem_write(DISP_TABLE + 8, struct.pack(
            "<I", DISP_CBS[2]))
        h.dispatch(0x4)
        assert h.native_calls == [], (disp, h.native_calls)
        assert h.word(h.state() + 0x1A4) & 8 == 0, disp


    # 55. v21 menu/CFG: choice pages, set persists byte5,
    #     reboot preserves settings + forces switch OFF,
    #     old byte5=0 = 4/7 s, bad idx/CRC = defaults,
    #     armed choice set ignored (snapshot governs)
    h = Harness()
    h.init(); check_desc(h)
    assert h.choice_call(0, 8) == 4        # frames count
    assert h.choice_call(1, 8) == 4        # delay count
    assert h.choice_call(2, 8) == 4        # interval count
    assert h.choice_call(0, 16) == 0       # current 4
    assert h.choice_call(1, 16) == 2       # current 7 s
    assert h.choice_call(2, 16) == 0       # current 0 s
    assert [h.choice_label(0, i) for i in range(4)] == \
        ["*4", " 8", " 16", " 32"]
    assert [h.choice_label(1, i) for i in range(4)] == \
        [" 3s", " 5s", "*7s", " 10s"]
    assert [h.choice_label(2, i) for i in range(4)] == \
        ["*0s", " 1s", " 2s", " 5s"]
    h.choice_call(0, 24, 2)                # preview: no-op
    h.choice_call(1, 24, 0)
    h.choice_call(2, 24, 3)
    assert [h.sub_value(i) for i in range(3)] == \
        ["OFF", "4", "7s"]
    assert h.sub_value(4) == "0s"
    h.sub_action(1); h.sub_action(2); h.sub_action(4)
    assert h.choice_opened == [h.choice(0), h.choice(1),
                               h.choice(2)]
    h.choice_call(0, 20, 1)                # set 8 frames
    assert h.sub_value(1) == "8"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 1)
    h.choice_call(1, 20, 0)                # set 3 s (code 2)
    assert h.sub_value(2) == "3s"
    assert h.choice_call(1, 16) == 0
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 1 | 8)
    h.choice_call(1, 20, 3)                # set 10 s (code 1)
    h.choice_call(0, 20, 2)                # set 16 frames
    h.choice_call(2, 20, 2)                # set interval 2 s
    assert [h.sub_value(i) for i in range(3)] == \
        ["OFF", "16", "10s"]
    assert h.sub_value(4) == "2s"
    assert h.choice_call(2, 16) == 2
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 2 | 4 | 32)
    h.choice_call(0, 20, 4)                # invalid idx
    h.choice_call(1, 20, 4)
    h.choice_call(2, 20, 4)
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 2 | 4 | 32)
    # reboot: settings kept, switch forced OFF, byte5 kept
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(1, 2 | 4 | 32)})
    h.init()
    assert [h.sub_value(i) for i in range(3)] == \
        ["OFF", "16", "10s"]
    assert h.sub_value(4) == "2s"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 2 | 4 | 32)
    # old CFG byte5=0 (even switch ON) = 4 / 7 s / int 0
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(1, 0)})
    h.init()
    assert [h.sub_value(i) for i in range(3)] == \
        ["OFF", "4", "7s"]
    assert h.sub_value(4) == "0s"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 0)
    # pre-v30 CFG (interval bits zero) decodes int 0;
    # byte5 0x10 = interval idx1 = 1 s (valid in v30)
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 0x10)})
    h.init()
    assert h.sub_value(4) == "1s"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 0x10)
    # bad frames idx / reserved bits6-7 / CRC = defaults
    for bad in (cfg(0, 0x40), cfg(0, 0xC0)):  # v43: 3 = 32
        h = Harness(files={"A:\\Z6\\PIXEL.CFG": bad})
        h.init()
        assert [h.sub_value(i) for i in range(3)] == \
            ["OFF", "4", "7s"], bad.hex()
        assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 0)
    bad = bytearray(cfg(0, 6)); bad[7] ^= 0xFF
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": bytes(bad)})
    h.init()
    assert h.sub_value(1) == "4" and h.sub_value(2) == "7s"
    # armed: snapshot taken, choice set ignored, OFF
    # disarm preserves byte5, set works again after
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 1 | 8)})
    h.init()
    assert h.sub_value(1) == "8" and h.sub_value(2) == "3s"
    h.sub_action(0)                        # switch ON = arm
    assert h.value() == "ON" and h.sub_value(0) == "ON"
    assert h.word(h.state() + 0x2E0) == 8      # snap frames
    assert h.word(h.state() + 0x2E4) == 3      # snap delay s
    assert h.word(h.state() + 0x2EC) == 3000   # snap delay ms
    assert h.word(h.state() + 0x2F4) == 0      # snap interval
    h.choice_call(0, 20, 2)
    h.choice_call(1, 20, 3)
    h.choice_call(2, 20, 3)
    assert h.sub_value(1) == "8" and h.sub_value(2) == "3s"
    assert h.sub_value(4) == "0s"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 1 | 8)
    h.sub_action(0)                        # switch OFF
    assert h.value() == "OFF"
    assert "PIXEL3 ARM abort=13" in h.log(), h.log()
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 1 | 8)
    h.choice_call(0, 20, 0)
    assert h.sub_value(1) == "4"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 0 | 8)

    # 56. v21 8 frames, 3 s delay: Nikon 4 cells twice
    #     (v56; the diagonal half-offset layout is retired),
    #     WAIT from snapshot, MF raw suppressed (>4)
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 1 | 8)})
    h.init(); h.run_series()
    log = h.log()
    assert len(h.releases) == 8, log
    pays = [pay for _r, _c, pay in h.sends if pay]
    pos8 = [(0,0),(28,0),(28,29),(0,29)] * 2
    assert pays == [bytes([0,x,0,y,0,16,16,0,0,2])
                    for x, y in sum(([(x,y+36),(x,y)]
                                     for x,y in pos8), [])
                    + [(0,0)]], pays
    assert "frames=8 delay=3s interval=0s" in log, log
    waits = [ln for ln in log.splitlines()
             if ln.startswith("WAIT")]
    done_ms = int(waits[-1].split("ms=")[1].split()[0])
    assert waits[-1].startswith("WAIT done"), waits[-1]
    assert 3000 <= done_ms < 4000, done_ms
    assert "END abort=0" in log and "frame=8" in log, log
    assert log.count(" data=") == 4, log.count(" data=")
    assert len(log) < 22000, len(log)
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 1 | 8)

    # 57. v21 16 frames, 10 s delay: 4x4 snake, END fits
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 2 | 4)})
    h.init(); h.run_series()
    log = h.log()
    assert len(h.releases) == 16, log
    pays = [pay for _r, _c, pay in h.sends if pay]
    pos16 = [(0,0),(23,0),(28,0),(40,0),
             (40,23),(28,23),(23,23),(0,23),
             (0,29),(23,29),(28,29),(40,29),
             (40,44),(28,44),(23,44),(0,44)]
    assert pays == [bytes([0,x,0,y,0,16,16,0,0,2])
                    for x, y in sum(([(x,y+36),(x,y)]
                                     for x,y in pos16), [])
                    + [(0,0)]], pays
    assert "frames=16 delay=10s" in log, log
    waits = [ln for ln in log.splitlines()
             if ln.startswith("WAIT")]
    done_ms = int(waits[-1].split("ms=")[1].split()[0])
    assert 10000 <= done_ms < 11000, done_ms
    assert "END abort=0" in log and "frame=16" in log, log
    assert log.count("CAPDONE") == 16, log
    assert log.count(" data=") == 4, log.count(" data=")
    assert len(log) < 22000, len(log)
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 2 | 4)

    # 58. v21 WAIT timeout bound = delay + 23 s (3 s here)
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 0 | 8)})
    h.init(); h.action()
    h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):
        h.timer_cb()
    h.timer_cb()
    h.uc.mem_write(CAP_STATE + 8, bytes([1]))
    h.pump_worker()
    log = h.log()
    assert "frames=4 delay=3s" in log, log
    tout_ms = int(log.split("WAIT timeout ms=")[1]
                  .split()[0])
    assert 26000 <= tout_ms < 27000, tout_ms
    assert "END abort=6" in log and "frame=0" in log, log
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 0 | 8)

    # 59. v23 hold = v21: meas offset must NOT gate.
    #     Every frame's first HOLD read carries meas
    #     offset +30 on all axes (beyond v22's <=20);
    #     st22=0x40 + target match alone admits, so
    #     exactly one HOLD read per frame and all 4
    #     captures fire (v22 would have missed/reset).
    h = Harness(hold_meas_seq=[30])
    h.init(); h.run_series()
    log = h.log()
    assert len(h.releases) == 4, log
    assert "END abort=0" in log and "frame=4" in log, log
    assert log.count("HOLD0 oc=0") == 4, log
    assert "HOLD1" not in log, log
    # frame0 target (0,0): HOLD0 meas=30,30,30 admitted
    assert "meas=30,30,30" in log, log
    assert "SETTLE" not in log, log
    assert "pre=+0,+36 hold=v21" in log, log

    # 60. v28 auto calibration happy path: selected
    #     count 4, rounds of 5 (centre last), baseline
    #     diff, NEF registration, table saved, waste
    #     kept, normal series auto-loads table.
    cal_files = {"A:\\Z6\\PIXEL.CFG": cfg(0, 0),
                 "A:\\DCIM\\DSC_0000.NEF": b"old"}
    cal_meta = {"A:\\DCIM\\DSC_0000.NEF":
                (0x20, 0x5D8F, 0x6000, None)}
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init()
    settings0 = dict(h.settings)
    assert [h.sub_value(i) for i in range(5)] == \
        ["OFF", "4", "7s", "OFF", "0s"]
    h.cal_arm()
    assert h.value() == "ON" and h.sub_value(3) == "ON"
    assert h.word(h.state() + 0x320) == 1
    assert h.word(h.state() + 0x324) == 1
    assert h.word(h.state() + 0x2E0) == 5  # count+1
    assert h.word(h.state() + 0x2E8) == 0
    assert "PIXEL3 ARM on" in h.log() and " cal=1" in h.log()
    h.make_nefs = True
    h.emu_count = 900000000  # v32 two-scale registration
    h.drive_series()
    log = h.log()
    # RAM trace resets each cal round and v48 keeps no
    # card copy of earlier rounds; round 1 is proved by
    # the HUD sequence and release count below instead
    assert "CALROUND r=2" in log, log
    assert "CALNEW n=5" in log, log
    assert "CALDRIFT r=2 dxq8=0 dyq8=0" in log, log
    assert "CALMEAS r=2 f=1" in log, log
    assert "CALFIT r=2" in log, log
    assert "CALSAVED count=4 tabmask=1" in log, log
    assert "CALEND status=1" in log, log
    assert len(h.releases) >= 10 and len(h.releases) % 5 == 0, log
    assert h.cal_mallocs[0] == 16384 and 786432 in h.cal_mallocs, h.cal_mallocs
    tab = h.files["A:\\Z6\\PIXELCAL.DAT"]
    assert len(tab) == 112 and tab[:4] == b"Z6PC" and tab[5] == 1, tab
    assert crc16(tab[:110]) == int.from_bytes(tab[110:112], "big")
    saved_pos = [tuple(tab[8 + 2*i:10 + 2*i]) for i in range(4)]
    assert saved_pos[0] == (0, 0), saved_pos
    # waste frames kept (no delete yet)
    assert h.nef_seq == len(h.releases), (h.nef_seq, len(h.releases))
    assert all(f"A:\\DCIM\\100NZ6_1\\DSC_{i:04d}.NEF" in h.files
               for i in range(1, h.nef_seq + 1))
    # v41/v42: result stays on the cal row; NO shoulder
    # codes (main-screen HUD only), no worker hold
    assert h.value() == "OFF" and h.sub_value(3) == "OK"
    # v48: round-1 CALUI code=50 left no card copy; the
    # preparing-calibration HUD below is that same code
    assert "CALUI code=3001" in log, log
    assert "CALUI code=1000" in log, log
    assert h.tl_calls == [], h.tl_calls
    # v42: Z7II HUD sequence, result 3000 ms
    assert h.hud_calls == [
        ("show", "准备自动标定", "Preparing calibration", 0),
        ("show", "标定 1/6 拍摄中", "Cal. 1/6 Shooting", 0),
        ("show", "标定 1/6 分析中", "Cal. 1/6 Analyzing", 0),
        ("show", "准备自动标定", "Preparing calibration", 0),
        ("show", "标定 2/6 拍摄中", "Cal. 2/6 Shooting", 0),
        ("show", "标定 2/6 分析中", "Cal. 2/6 Analyzing", 0),
        ("show", "正在写入标定记录", "Saving calibration log", 0),
        ("show", "网格标定已保存", "Grid calibration saved",
         3000),
    ], h.hud_calls
    assert h.settings == settings0, h.settings
    assert not h.fds, h.fds
    # v47: calibration never marks -- no MARK line in
    # the trace, waste frames byte-identical, no
    # read/write open of any NEF (the open/file checks
    # are the ones that cover every round)
    assert "MARK" not in log
    assert all(v == b"NEF" for k, v in h.files.items()
               if "100NZ6_1" in k)
    assert not [c for c in h.open_calls if c[1] == 2]
    # normal series auto-loads saved table
    h.make_nefs = False
    nrel = len(h.releases)
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    assert len(h.releases) == nrel + 4, log
    expect = "POSTAB mask=1 pos=" + "".join(
        f"{x},{y} " for x, y in saved_pos)
    assert expect in log, (expect, log)

    # 61. v28 cal toggle OFF disarms; cal ignored while
    #     normal armed; switch OFF disarms cal.
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm()
    assert h.sub_value(3) == "ON"
    h.sub_action(3)   # cal-armed click: disarm, no list
    assert h.value() == "OFF" and h.sub_value(3) == "OFF"
    assert "PIXEL3 ARM abort=13" in h.log(), h.log()
    assert not h.releases and not h.scan_calls
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.sub_action(0); h.sub_action(3)
    assert h.sub_value(3) == "OFF"
    assert h.word(h.state() + 0x324) == 0
    assert h.word(h.state() + 0x2E0) == 4
    h.sub_action(0)
    assert h.value() == "OFF"
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm(); h.sub_action(0)
    assert h.value() == "OFF" and h.sub_value(3) == "OFF"
    assert "PIXEL3 ARM abort=13" in h.log(), h.log()

    # 62. v28 cal abort/partial: CALSKIP, no table save.
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta),
                send_mode="refuse_move")
    h.init(); h.cal_arm(); h.make_nefs = True
    h.drive_series()
    log = h.log()
    assert "CALBEGIN count=4" in log, log
    assert "CALSKIP abort=4 frame=1" in log, log
    assert "CALEND status=2" in log, log
    assert "A:\\Z6\\PIXELCAL.DAT" not in h.files
    assert h.value() == "OFF" and h.sub_value(3) == "ABORT"
    assert h.tl_calls == [], h.tl_calls  # v41 no shoulder
    assert h.hud_calls[-1] == (
        "show", "标定已取消", "Calibration canceled",
        3000), h.hud_calls

    # 63. v28 baseline scan failure (no DCIM): no series
    #     shot, CALFAIL, auto OFF, no table.
    h = Harness()
    h.init(); settings0 = dict(h.settings)
    h.cal_arm(); h.drive_series()
    log = h.log()
    assert not h.releases, log
    assert "CALFAIL baseline_scan" in log, log
    assert "CALEND status=3" in log, log
    assert "A:\\Z6\\PIXELCAL.DAT" not in h.files
    assert h.value() == "OFF" and h.sub_value(3) == "SCAN"
    assert h.tl_calls == [], h.tl_calls  # v41 no shoulder
    assert h.hud_calls[-1] == (
        "show", "标定拍摄失败",
        "Calibration capture failed", 3000), h.hud_calls
    assert h.settings == settings0, h.settings

    # 64. v29 many existing photos: 200 old NEFs in 15
    #     subdirs (>64 records, >12 dirs) must not block
    #     calibration; newest-window diff still finds
    #     exactly the new frames and saves the table.
    ov_files = {"A:\\Z6\\PIXEL.CFG": cfg(0, 0)}
    ov_meta = {}
    for d in range(15):
        for i in range(1, 15):
            pth = (f"A:\\DCIM\\{80+d:03d}NZ6_1\\"
                   f"DSC_{i:04d}.NEF")
            ov_files[pth] = b"x"
            ov_meta[pth] = (0x20, 0x5D8F, 0x6000 + i, None)
    h = Harness(files=ov_files, entry_meta=ov_meta)
    h.init(); h.cal_arm(); h.make_nefs = True
    h.emu_count = 900000000  # v32 two-scale registration
    h.drive_series()
    log = h.log()
    assert "CALNEW n=5" in log, log
    assert "CALSAVED count=4" in log, log
    assert "CALEND status=1" in log, log
    assert "A:\\Z6\\PIXELCAL.DAT" in h.files
    assert h.value() == "OFF" and h.sub_value(3) == "OK"

    # 65. v28 bad NEF content: registration fails,
    #     old/no table kept, waste kept, auto OFF.
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm()
    # make_nefs off: releases create no files, diff fails
    h.drive_series()
    log = h.log()
    assert len(h.releases) == 5, log
    assert "CALNEW n=0" in log, log
    assert "CALFAIL newcount" in log, log
    assert "CALEND status=3" in log, log
    assert "A:\\Z6\\PIXELCAL.DAT" not in h.files
    assert h.value() == "OFF" and h.sub_value(3) == "SCAN"
    assert not h.fds, h.fds

    # 66. v30 interval: 2 s extra between frames only.
    # Same deterministic series with interval 0 vs 2 s:
    # exactly 3 intervals x 20 x 100 ms polls more, no
    # wait after the last frame, header logs interval.
    h0 = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 0)})
    h0.init(); h0.run_series()
    assert len(h0.releases) == 4
    assert "interval=0s" in h0.log(), h0.log()
    base100 = h0.delays.count(100)
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 32)})
    h.init()
    assert h.sub_value(4) == "2s"
    h.run_series()
    log = h.log()
    assert len(h.releases) == 4 and "END abort=0" in log, log
    assert "frames=4 delay=7s interval=2s" in log, log
    assert h.delays.count(100) == base100 + 60, \
        (base100, h.delays.count(100))
    assert h.word(h.state() + 0x2F4) == 2
    # 5 s interval, 8 frames: 7 intervals x 50 polls
    h = Harness(files={"A:\\Z6\\PIXEL.CFG":
                       cfg(0, 1 | 8 | 48)})
    h.init(); h.run_series()
    assert len(h.releases) == 8, h.log()
    assert "frames=8 delay=3s interval=5s" in h.log(), h.log()

    # 67. v30 cancel during interval: second full press
    # (cancel bit) aborts within the 100 ms poll, centre
    # + restore run, remaining frames never fire.
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 48)})
    h.init()
    h.interval_cancel_polls = 3
    h.run_series()
    log = h.log()
    assert len(h.releases) == 1, log
    assert "END abort=12" in log and "frame=1" in log, log
    assert "CENTRE0" in log and len(h.d2_sends) == 1, log
    assert h.value() == "OFF"

    # 68. v30 calibration forces interval 0 even when
    # 5 s is configured (cal timing unchanged).
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 48),
                       "A:\\DCIM\\DSC_0000.NEF": b"old"},
                entry_meta=dict(cal_meta))
    h.init()
    assert h.sub_value(4) == "5s"
    h.cal_arm()
    assert h.word(h.state() + 0x2F4) == 0     # snap forced 0
    h.make_nefs = True
    h.emu_count = 900000000  # v32 two-scale registration
    h.drive_series()
    log = h.log()
    assert "interval=0s" in log, log
    assert "CALSAVED count=4" in log, log
    assert "CALEND status=1" in log, log
    assert h.sub_value(4) == "5s"              # setting kept

    # 69. v31 real-log drift replay, v37 discipline:
    # total drift (18,-102) Q8 over each 4-shot round
    # exceeds the 48 Q8 (3/16 px) gate, so all 6 rounds
    # retry rc=-10 without adjusting/saving and the run
    # fails as drift (v31-v36 gate 160 saved here; this
    # scenario was stale after v37).  v41: no shoulder
    # 9.1, cal row DRIFT + HUD failure banner.
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm()
    # drifted frames start farther from the LK initial
    # guess, so more LK iterations run than scenario 60;
    # the whole 2-round cal exceeds the default 300M
    # instruction cap mid-register in round 2.
    h.emu_count = 900000000
    h.cal_drift_q8 = (18, -102)
    h.make_nefs = True
    h.drive_series()
    log = h.log()
    assert "CALFAIL register rc=-10" in log, log
    assert "CALSAVED" not in log, log
    assert "CALEND status=3" in log, log
    assert "CALUI code=2001" in log, log
    assert log.count("CALHIST") == 6, log
    assert "A:\\Z6\\PIXELCAL.DAT" not in h.files
    # drift values logged (LK tolerance, exact-ish)
    import re as _re
    drifts = [(int(a), int(b)) for a, b in
              _re.findall(r"CALDRIFT r=\d+ dxq8=(-?\d+) "
                          r"dyq8=(-?\d+)", log)]
    assert drifts, log
    assert all(abs(dx - 18) <= 14 and abs(dy + 102) <= 14
               for dx, dy in drifts), (drifts, log)
    # centre CALMEAS: meas corrected to 0, ex/ey = drift
    assert "dxq8=0 dyq8=0 exq8=" in log, log
    assert h.value() == "OFF" and h.sub_value(3) == "DRIFT"
    assert h.tl_calls == [], h.tl_calls
    assert h.hud_calls[-1] == (
        "show", "RAW 配准可信度不足",
        "RAW alignment unreliable", 3000), h.hud_calls

    # 70. v39 scan-window count regression (real v38
    # log: drift retries, round 3 CALSUM nef=4/1146,
    # CALNEW n=4 -> newcount): replacing the oldest
    # record in the full 64-record window collapsed
    # the stored count to slot+1.  200 old NEFs in ONE
    # dir with increasing times force replacements at
    # slot 0; the window must stay at 64 records and
    # the baseline diff must find exactly the 5 new
    # frames every round.
    ov_files = {"A:\\Z6\\PIXEL.CFG": cfg(0, 0)}
    ov_meta = {}
    for i in range(1, 201):
        pth = f"A:\\DCIM\\100NZ6_1\\DSC_{1000+i:04d}.NEF"
        ov_files[pth] = b"x"
        ov_meta[pth] = (0x20, 0x5D8F, 0x6000 + i, None)
    h = Harness(files=ov_files, entry_meta=ov_meta)
    h.init(); h.cal_arm(); h.make_nefs = True
    h.emu_count = 900000000
    h.drive_series()
    log = h.log()
    assert "nef=64/" in log, log
    assert "CALNEW n=5" in log, log
    assert "CALFAIL newcount" not in log, log
    assert "CALSAVED count=4" in log, log
    assert "CALEND status=1" in log, log

    # 71. v43 menu/CFG 32: set persists idx3 in the same
    #     2-bit field, reboot keeps it, marker on *32.
    h = Harness()
    h.init()
    h.choice_call(0, 20, 3)
    assert h.sub_value(1) == "32"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 3)
    assert h.choice_call(0, 16) == 3
    assert [h.choice_label(0, i) for i in range(4)] == \
        [" 4", " 8", " 16", "*32"]
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(1, 3)})
    h.init()
    assert h.sub_value(1) == "32" and h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 3)

    # 72. v43 old 112B PIXELCAL: 4 shots still read the
    #     real saved table; 32 shots run defaults (mask=1,
    #     no 32 table), Z7II standard order twice, exact
    #     payloads, compact log fits with END.
    pos32 = [(0,0),(28,0),(28,29),(0,29),(23,0),(40,0),
             (40,29),(23,29),(23,23),(40,23),(40,44),(23,44),
             (0,23),(28,23),(28,44),(0,44)] * 2
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 0),
                       "A:\\Z6\\PIXELCAL.DAT": pixelcal_v1()})
    h.init(); h.run_series()
    log = h.log()
    assert "POSTAB mask=1 pos=0,0 28,0 28,26 0,26 " in log, log
    assert "END abort=0" in log and "frame=4" in log, log
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 3 | 8),
                       "A:\\Z6\\PIXELCAL.DAT": pixelcal_v1()})
    h.init(); h.run_series()
    log = h.log()
    assert len(h.releases) == 32, log
    pays = [pay for _r, _c, pay in h.sends if pay]
    assert pays == [bytes([0,x,0,y,0,16,16,0,0,2])
                    for x, y in sum(([(x,y+36),(x,y)]
                                     for x,y in pos32), [])
                    + [(0,0)]], pays
    assert "frames=32 delay=3s interval=0s" in log, log
    assert ("POSTAB mask=1 pos=" + "".join(
        f"{x},{y} " for x, y in pos32)) in log, log
    assert log.count("CAPDONE") == 32, log
    assert log.count("HOLD0") == 32, log
    assert "PF0" not in log and "MF0" not in log, log
    assert "END abort=0" in log and "frame=32" in log, log
    # full v42-style lines measured ~27KB here; compact
    # log must stay well under the 24584 putc cap
    assert len(log) < 14000, len(log)
    print(f"v43 32 normal log={len(log)}B")
    assert h.value() == "OFF"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 3 | 8)
    assert h.files["A:\\Z6\\PIXELCAL.DAT"] == pixelcal_v1()

    # 73. v43 32 calibration, v45 through the submenu with
    #     the setting left at 4: 33/round over the old 112B
    #     file, exact level model, 2 valid rounds save
    #     184B (v1 byte-exact + Z6P2 extension); the last
    #     round log (series + 33x CALREG/CALMEAS) fits, and
    #     the finish config write still says 4 frames.
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 8),
                       "A:\\Z6\\PIXELCAL.DAT": pixelcal_v1(),
                       "A:\\DCIM\\DSC_0000.NEF": b"old"},
                entry_meta=dict(cal_meta))
    h.init()
    assert h.sub_value(1) == "4"
    h.cal_arm(3)
    assert h.word(h.state() + 0x238) == 0   # frames_idx kept
    assert h.word(h.state() + 0xEDC) == 3   # override
    assert h.word(h.state() + 0x2E0) == 33  # count+1
    assert h.word(h.state() + 0x2E8) == 56  # positions off
    h.make_nefs = True
    h.cal_level_model = True
    h.emu_count = 6000000000
    h.drive_series()
    log = h.log()
    # v48: CALBEGIN was round 1, no card copy; count 32
    # is proved by 33 new frames / 66 releases / tabmask
    assert "CALNEW n=33" in log, log
    assert "CALSAVED count=32 tabmask=9" in log, log
    assert "CALEND status=1" in log, log
    assert "END abort=0" in log and "frame=33" in log, log
    assert log.count("CALMEAS") == 32, log
    assert len(log) < 24584, len(log)
    print(f"v43 33 cal round log={len(log)}B "
          f"releases={len(h.releases)}")
    assert len(h.releases) == 66, log
    tab = h.files["A:\\Z6\\PIXELCAL.DAT"]
    assert len(tab) == 184 and tab[:112] == pixelcal_v1(pattern=2), tab
    assert tab[112:116] == b"Z6P2" and tab[116] == 8, tab
    assert crc16(tab[112:182]) == int.from_bytes(tab[182:184],
                                                 "big")
    assert tab[118:120] == b"\0\0"
    assert h.sub_value(1) == "4"
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 8)
    # reopened list now reads the new table back
    h.set_menu(); h.cal_open()
    assert [h.choice_label(3, i) for i in range(4)] == \
        ["4 张 已标定", "8 张 未标定", "16 张 未标定",
         "32 张 已标定"]
    # normal 32 auto-loads the extension table
    h.make_nefs = False
    nrel = len(h.releases)
    h.choice_call(0, 20, 3); h.action(); h.drive_series()
    log = h.log()
    assert len(h.releases) == nrel + 32, log
    assert ("POSTAB mask=9 pos=" + "".join(
        f"{tab[118+2*i]},{tab[119+2*i]} "
        for i in range(32))) in log, log
    assert "END abort=0" in log, log

    # 74. v44 normal HUD, whole 4-shot series (7 s delay):
    #     ready at arm (resident), one countdown publish
    #     per displayed second (100 ms polls do not spam),
    #     preparing, shooting n / 4, then v46: NO complete
    #     banner -- hud_clear at series end, switch
    #     already OFF and before the END log is written.
    #     Space, never a leading zero, for one digit.
    #     The input handler itself publishes nothing.
    h = Harness()
    h.init(); h.action()
    assert h.hud_calls == [
        ("show", "已就绪 按快门开始", "Ready: press shutter", 0)]
    h.set_live()
    assert h.press_full() == HALF
    assert len(h.hud_calls) == 1  # input handler: no HUD
    h.timer_cb(); h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert h.hud_calls == [
        ("show", "已就绪 按快门开始", "Ready: press shutter", 0),
    ] + [("show", f" {n} 秒后开始拍摄",
          f"Shooting in  {n} s", 0) for n in range(7, 0, -1)
    ] + [("show", "正在准备拍摄", "Preparing", 0),
    ] + [("show", f"拍摄中  {n} /  4",
          f"Shooting  {n} /  4", 0) for n in range(1, 5)
    ] + [("clear", h.state())], h.hud_calls
    assert h.hud_clear_ctx == [(0, False)], h.hud_clear_ctx
    # 10 s delay: two-digit countdown head, then one digit
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 4)})
    h.init(); h.run_series()
    assert [c[1] for c in h.hud_calls[1:11]] == \
        ["10 秒后开始拍摄"] + \
        [f" {n} 秒后开始拍摄" for n in range(9, 0, -1)], \
        h.hud_calls
    assert h.hud_calls[1][2] == "Shooting in 10 s"
    # 32 shots: every frame number, 4/32 and 32/32 exact
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 3 | 8)})
    h.init(); h.run_series()
    frames = [c for c in h.hud_calls if c[0] == "show" and c[1].startswith("拍摄中")]
    assert frames == [
        ("show", f"拍摄中 {n:2d} / 32",
         f"Shooting {n:2d} / 32", 0) for n in range(1, 33)], frames
    assert h.hud_calls[-1] == ("clear", h.state()), h.hud_calls
    assert not any(c[0] == "show" and
                   c[1] == "像素变化拍摄完成"
                   for c in h.hud_calls)

    # 75. v44 result split by cause (cancel/failure still
    #     3000 ms in v46 -- only success clears), and the
    #     move-99 pit: abort=0 with frames short is FAILED,
    #     never silently cleared.
    def hud_last(h, abort=None):
        if abort is not None:
            assert f"END abort={abort}" in h.log(), h.log()
        assert h.hud_calls[-1][0] == "show"
        assert h.hud_calls[-1][3] == 3000, h.hud_calls
        return h.hud_calls[-1][1:3]
    h = Harness(move_status=0x55)
    h.init(); h.run_series()
    assert "frame=1" in h.log()
    assert hud_last(h, 0) == ("像素变化拍摄失败",
                              "Pixel shift failed")
    h = Harness(touch_after_release=True)
    h.init(); h.run_series()
    assert hud_last(h, 12) == ("像素变化拍摄已取消",
                               "Pixel shift canceled")
    h = Harness(unstable=True)
    h.init(); h.run_series()
    assert hud_last(h, 2) == ("相机未稳定 请固定相机",
                              "Not stable: secure camera")
    h = Harness()
    h.init(); h.settings[0x56B] = 1; h.run_series()
    assert hud_last(h, 5) == ("包围曝光开启 未拍摄",
                              "Bracketing is on")
    assert not h.releases
    h = Harness(set_fail=True)
    h.init(); h.run_series()
    assert hud_last(h, 5) == ("设置不允许 未拍摄",
                              "Settings prevent it")
    h = Harness(release_mode="ret30")
    h.init(); h.run_series()
    assert hud_last(h, 7) == ("像素变化拍摄失败",
                              "Pixel shift failed")
    # WAIT timeout (capture never idle, scenario 36 shape):
    # countdown runs out into ONE preparing, then timeout
    h = Harness()
    h.init(); h.action(); h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.uc.mem_write(CAP_STATE + 8, bytes([1]))
    h.pump_worker()
    assert hud_last(h, 6) == ("等待超时 未拍摄",
                              "Wait timed out: no shots")
    assert [c[1] for c in h.hud_calls].count("正在准备拍摄") == 1
    # arm side: 120 s timeout / timer busy / input-register
    # failure / menu OFF silent clear / second-press cancel
    h = Harness()
    h.init(); h.action(); h.now += 121000; h.timer_cb()
    assert "PIXEL3 ARM abort=10" in h.log()
    assert hud_last(h) == ("已超时 请重新开启",
                           "Timed out: re-enable")
    for kw in (dict(timer_busy=True), dict(input_fail=True)):
        h = Harness(**kw)
        h.init(); h.action()
        assert hud_last(h) == ("无法开始拍摄",
                               "Could not start"), kw
    h = Harness()
    h.init(); h.action(); h.action()
    assert "PIXEL3 ARM abort=13" in h.log()
    assert h.hud_calls[-1] == ("clear", h.state()), h.hud_calls
    h = Harness()
    h.init(); h.action(); h.set_live()
    assert h.press_full() == HALF
    h.release_full()
    assert h.press_full() == HALF  # second press = cancel
    h.release_full(); h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert hud_last(h) == ("像素变化拍摄已取消",
                           "Pixel shift canceled")

    # 76. v44 calibration isolation: a cal arm publishes
    #     no ready banner and a cal arm timeout no normal
    #     banner (the in-series gate is proven by the EXACT
    #     cal HUD sequence in scenario 60, whose rounds
    #     reuse pix_wait_trigger/pix_step2).
    h = Harness()
    h.init(); h.cal_arm()
    assert h.hud_calls == [], h.hud_calls
    h.now += 121000; h.timer_cb()
    assert "PIXEL3 ARM abort=10" in h.log(), h.log()
    assert h.hud_calls == [], h.hud_calls


    # 77. v45 cal submenu labels: mask re-read on every
    #     open, exactly what table_load accepts (no file /
    #     old 112B 4-only / 184B mask=9 / bad extension
    #     keeps v1 / bad v1 CRC none), zh-CN vs English vs
    #     Traditional (English), current count highlighted,
    #     four distinct label buffers (host synth stores
    #     all pointers first), previous result code kept,
    #     preview/back change nothing, alloc fail = no list.
    def cal_labels(h):
        ptrs = [h.choice_call(3, 12, i) for i in range(4)]
        assert len(set(ptrs)) == 4, ptrs
        return [h.utf16_at(x) for x in ptrs]
    zh_none = [f"{n} 张 未标定" for n in (4, 8, 16, 32)]
    # v56: a diagonal 8 table (bit set, byte6 = 0) is
    # dropped on load; the same bytes with byte6 = 2 are
    # the two-pass table and stand
    def cal8(pattern):
        b = bytearray(pixelcal_v1(mask=3))
        b[6] = pattern
        b[40:56] = bytes([0, 0, 28, 0, 28, 29, 0, 29] * 2)
        b[110:112] = crc16(b[:110]).to_bytes(2, "big")
        return bytes(b)
    bad_ext = bytearray(pixelcal_184()); bad_ext[120] ^= 1
    bad_v1 = bytearray(pixelcal_v1()); bad_v1[9] ^= 1
    for dat, want in (
            (None, zh_none),
            (pixelcal_v1(),
             ["4 张 已标定"] + zh_none[1:]),
            (pixelcal_184(),
             ["4 张 已标定", "8 张 未标定", "16 张 未标定",
              "32 张 已标定"]),
            (bytes(bad_ext), ["4 张 已标定"] + zh_none[1:]),
            (cal8(0), ["4 张 已标定"] + zh_none[1:]),
            (cal8(2), ["4 张 已标定", "8 张 已标定"]
             + zh_none[2:]),
            (bytes(bad_v1), zh_none)):
        files = {} if dat is None else \
            {"A:\\Z6\\PIXELCAL.DAT": dat}
        h = Harness(files=files)
        h.init()
        h.uc.mem_write(h.state() + 0x2F8,
                       struct.pack("<I", 1000))
        h.cal_open()
        assert cal_labels(h) == want, (dat, cal_labels(h))
        assert h.choice_call(3, 8) == 4
        assert h.word(h.state() + 0x2F8) == 1000  # kept
        assert h.sub_value(3) == "OK"
        assert not h.releases and not h.scan_calls
    for lang in (2, 27):       # English, Traditional -> en
        h = Harness(files={"A:\\Z6\\PIXELCAL.DAT":
                           pixelcal_184()}, lang=lang)
        h.init(); h.cal_open()
        assert cal_labels(h) == [
            "4 shots: Calibrated",
            "8 shots: Not calibrated",
            "16 shots: Not calibrated",
            "32 shots: Calibrated"], lang
        assert all(len(x) <= 24 for x in cal_labels(h))
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 2)})
    h.init(); h.cal_open()
    assert h.choice_call(3, 16) == 2      # highlight 16
    h.choice_call(3, 24, 3)                # preview: no-op
    h.choice_call(3, 24, 2)                # back re-preview
    assert h.word(h.state() + 0x238) == 2
    assert h.word(h.state() + 0xEDC) == 0xFFFFFFFF
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 2)
    assert h.value() == "OFF"
    h = Harness(); h.init(); h.cal_malloc_fail = True
    h.sub_action(3)
    assert h.choice_opened == [] and h.value() == "OFF"

    # 78. v45 busy gates, three states + confirm re-check:
    #     running ignored (row and set), normal-armed row
    #     ignored, cal-armed click disarms without a list,
    #     a pick confirmed after a normal arm is ignored,
    #     invalid idx ignored.
    h = Harness(); h.init()
    h.uc.mem_write(h.state() + 0x24, struct.pack("<I", 1))
    h.sub_action(3)
    assert h.choice_opened == []
    h.choice_call(3, 20, 3)
    assert h.word(h.state() + 0x320) == 0
    h = Harness(); h.init(); h.action()    # normal armed
    h.sub_action(3)
    assert h.choice_opened == []
    assert h.word(h.state() + 0x324) == 0
    assert h.word(h.state() + 0x2E0) == 4
    h = Harness(); h.init(); h.cal_arm(3)
    n_open = len(h.choice_opened)
    h.sub_action(3)                        # disarm, no list
    assert len(h.choice_opened) == n_open
    assert h.value() == "OFF" and h.sub_value(3) == "OFF"
    assert "PIXEL3 ARM abort=13" in h.log(), h.log()
    h = Harness(); h.init(); h.cal_open(); h.action()
    h.choice_call(3, 20, 3)                # busy by confirm
    assert h.word(h.state() + 0x320) == 0
    assert h.word(h.state() + 0x2E0) == 4
    h = Harness(); h.init(); h.cal_open()
    h.choice_call(3, 20, 4)
    assert h.value() == "OFF" and h.word(h.state() + 0x320) == 0

    # 79. v45 register contract + menu-exit timing (PIXEL
    #     side; the real host flip is test_multi_unicorn):
    #     label_fn and the arming set_fn preserve r4-r7
    #     sentinels (host choice_confirm needs r4 host /
    #     r6 choice state for the flip after set_fn), the
    #     32 pick arms 33 with the setting at 4, and the
    #     first 25 ms timer cb posts the stock menu exit
    #     exactly once.
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 8)})
    h.init(); h.cal_open()
    d = h.choice(3)
    out, regs, sent = h.call_regs(h.word(d + 12) & ~1,
                                  h.word(d + 28), 2)
    assert h.utf16_at(out) == "16 张 未标定" and regs == sent
    out, regs, sent = h.call_regs(h.word(d + 20) & ~1,
                                  h.word(d + 28), 3)
    assert regs == sent, regs
    assert h.word(h.state() + 0x2E0) == 33
    assert h.word(h.state() + 0x238) == 0
    assert h.word(h.state() + 0x1FC) == 1  # exit pending
    assert h.menu_calls == []
    h.timer_cb()
    assert [c[0] for c in h.menu_calls] == ["prep", "post"]
    h.timer_cb()
    assert len(h.menu_calls) == 2

    # 80. v45 setting at 4, 32 picked: failure / arm
    #     timeout / second-press cancel all leave the CFG
    #     at 4 (success is scenario 73).
    base45 = {"A:\\Z6\\PIXEL.CFG": cfg(0, 8),
              "A:\\DCIM\\DSC_0000.NEF": b"old"}
    h = Harness(files=dict(base45), entry_meta=dict(cal_meta),
                send_mode="refuse_move")
    h.init(); h.cal_arm(3); h.make_nefs = True
    assert h.word(h.state() + 0x2E0) == 33
    h.drive_series()
    assert "CALSKIP abort=4 frame=1" in h.log(), h.log()
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 8)
    assert h.sub_value(1) == "4"
    h = Harness(files=dict(base45), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm(3); h.now += 121000; h.timer_cb()
    assert "PIXEL3 ARM abort=10" in h.log(), h.log()
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 8)
    h = Harness(files=dict(base45), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm(3); h.set_live()
    assert h.press_full() == HALF; h.release_full()
    assert h.press_full() == HALF; h.release_full()
    h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 8)
    assert h.sub_value(1) == "4" and not h.releases


    # 81. v45 17-frame (16 cal) log size, clean and dirty:
    #     full v42-style lines (compacting is >17 only) and
    #     no analysis reserve at 17, so measure before ever
    #     touching the 24584 cap.  Dirty = the first two
    #     follow polls of EVERY move miss (st22 lost) before
    #     following normally; failure lines are scenario 80.
    #     Both save with the verdict intact; the cap and the
    #     buffer were NOT cut for the submenu (dynamic
    #     labels + dead v27 code paid for it).
    _lens = []
    for _miss in (0, 2):
        h = Harness(files=dict(base45),
                    entry_meta=dict(cal_meta))
        h.init(); h.cal_arm(2)
        assert h.word(h.state() + 0x2E0) == 17
        h.make_nefs = True
        h.cal_level_model = True
        h.follow_miss = _miss
        h.emu_count = 6000000000
        h.drive_series()
        log = h.log()
        assert len(h.releases) == 34, log
        assert "CALNEW n=17" in log and "CALSAVED count=16" in log
        assert "CALEND status=1" in log and log.count("CALMEAS") == 16
        assert len(log) < 24584, len(log)
        assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0, 8)
        _lens.append(len(log))
        print(f"v45 17 cal miss={_miss} log={len(log)}B")
    assert _lens[1] > _lens[0] + 4000, _lens

    # 82-85. v47 in-camera NEF marker.  Real Z6 layout
    #     fixture files (pixel-cal/z6_nef_fixture, from
    #     the DSC_2401 report) appear at each release;
    #     the mock filesystem now honours file position
    #     and stock flags=2.  This proves the code path
    #     and the bytes, not camera card timing.
    def marker_of(data):
        root, = struct.unpack_from("<I", data, 4)
        def find(off, tag):
            n, = struct.unpack_from("<H", data, off)
            for i in range(n):
                t, ty, c, v = struct.unpack_from(
                    "<HHII", data, off + 2 + i * 12)
                if t == tag:
                    return c, v
            return None
        exif = find(root, 0x8769)[1]
        nlen, note = find(exif, 0x927C)
        e56 = find(note + 18, 0x56)
        e5e = find(note + 18, 0x5E)
        e51 = find(note + 18, 0x51)
        stock = data[note + 10 + e51[1]:][:24]
        if e56 is None or e5e is None:
            return None, stock, note, nlen
        b56 = data[note + 10 + e56[1]:][:16]
        b5e = data[note + 10 + e5e[1]:][:28]
        group, frame, flag = struct.unpack_from("<III", b56, 4)
        return ({"group": group, "frame": frame, "flag": flag,
                 "mode": b5e[4], "slot": b5e[5]},
                stock, note, nlen)

    def dir_of(data, off=None):
        if off is None:
            off, = struct.unpack_from("<I", data, 4)
        n, = struct.unpack_from("<H", data, off)
        ents = [data[off + 2 + i * 12:off + 14 + i * 12]
                for i in range(n)]
        nxt, = struct.unpack_from("<I", data, off + 2 + n * 12)
        return off, ents, nxt

    def check_nx_dir(data, orig):
        # v56: header points at the appended copy; entries
        # are the stock ones minus tag 700, verbatim (EXIF
        # pointer included), next verbatim; stock IFD0 and
        # XMP bytes untouched; size = marked + copy
        root, ents, nxt = dir_of(data)
        _r, stock, snxt = dir_of(orig)
        assert root != 8 and root % 2 == 0
        assert ents == [e for e in stock
                        if struct.unpack_from("<H", e)[0] != 700]
        assert nxt == snxt
        assert data[8:8 + 2 + 28 * 12 + 4] == \
            orig[8:8 + 2 + 28 * 12 + 4]
        assert data[552:552 + 64] == orig[552:552 + 64]
        marked = len(orig) + (len(orig) & 1) + z6fx.NOTE_LEN + 68
        assert root == marked + (marked & 1)
        assert len(data) == root + 2 + 27 * 12 + 4
        return root

    def mark_card():
        files, meta = {}, {}
        for i, n in enumerate((2399, 2400)):
            pth = f"A:\\DCIM\\101NCZ_6\\DSC_{n:04d}.NEF"
            files[pth] = z6fx.make_nef(seed=900 + i)
            meta[pth] = (0x20, 0x5D8F, 0x6000 + i * 0x20, None)
        return files, meta

    def check_mark_io(h, count):
        # v52 IO shape, pinned on the real-layout fixture
        # (note 174658B, IFD0 28 / EXIF 40 entries, even
        # file size, card service returning full reads):
        # per file 3 open + 3 close + 26 seek + 41 read +
        # 12 write = 85 calls, against 226 seek + 241 read
        # (485 total) when the readback went 1KB at a time
        # and directories 12B an entry.  Open/close/write
        # counts and every byte range are unchanged; the
        # only extra bytes are directory entries after the
        # match (+312B/file).  These are call counts in the
        # mock, not camera timing.
        from collections import Counter
        ops = Counter(op for op, _p, _pos, _n in h.nef_io)
        assert ops == {"open": 3 * count, "close": 3 * count,
                       "seek": 26 * count, "read": 41 * count,
                       "write": 12 * count}, (count, ops)
        lens = Counter(n for op, _p, _pos, n in h.nef_io
                       if op == "read")
        assert max(lens) == 16384 and 1024 not in lens \
            and 12 not in lens, lens
        # both directories whole: 28*12 and 40*12, once a file
        assert lens[336] == count and lens[480] == count, lens
        assert sum(n for op, _p, _pos, n in h.nef_io
                   if op == "write") == count * (174726 + 8)
        # readback still covers the whole appended note,
        # contiguous, in 16KB pieces (11 reads a file)
        start = len(z6fx.make_nef(seed=1))
        for i in range(1, count + 1):
            pth = f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"
            iv = sorted((pos, n) for op, p, pos, n in h.nef_io
                        if op == "read" and p == pth
                        and pos >= start)
            assert len(iv) == 11 and iv[0][0] == start, iv
            assert all(iv[j][0] + iv[j][1] == iv[j + 1][0]
                       for j in range(10)), iv
            assert iv[-1][0] + iv[-1][1] == start + 174726, iv

    # 82. normal 4: baseline, shoot, mark, v49 instant
    #     clear with no writing/complete banner
    files, meta = mark_card()
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    assert "END abort=0" in log and "MARKBASE n=2" in log, log
    assert "MARK count=4 mode=1" in log, log
    assert "MARKEND ok count=4" in log, log
    assert "CALSCAN" not in log, log   # quiet marker scans
    ms = []
    for i in range(1, 5):
        data = h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"]
        m, stock, note, nlen = marker_of(data)
        assert stock == z6fx.STOCK_51 and nlen == z6fx.NOTE_LEN + 68
        assert note == len(z6fx.make_nef(seed=i))
        ms.append(m)
    assert [(m["mode"], m["frame"], m["slot"]) for m in ms] == \
        [(1, i, i) for i in range(1, 5)], ms
    assert len({m["group"] for m in ms}) == 1
    assert ms[0]["group"] == ((101 * 10000 + 2401) << 5) | 2
    assert marker_of(h.files[
        "A:\\DCIM\\101NCZ_6\\DSC_2400.NEF"])[0] is None
    # NEFs opened read/write only, never truncated, and
    # full_owned was held for every such open
    assert h.mark_open_owned and all(h.mark_open_owned), \
        h.mark_open_owned
    assert not [c for c in h.open_calls
                if c[0].endswith(".NEF") and c[1] == 0x302]
    # v49: NO writing-markers banner anywhere; success
    # clears at pix_end entry (before END, switch already
    # OFF -- the no-baseline path) even though marking is
    # still owed and does run (MARKEND above), and
    # pix_mark_run's success clear after END is the second,
    # a host no-op (repeat clear posts nothing)
    assert not [c for c in h.hud_calls if c[0] == "show"
                and c[1] == "正在写入标记"], h.hud_calls
    assert h.hud_calls[-2] == ("clear", h.state()) \
        and h.hud_calls[-1] == ("clear", h.state()), \
        h.hud_calls
    assert h.hud_clear_ctx == [(0, False), (0, True)], \
        h.hud_clear_ctx
    assert "A:\\Z6\\PIXEL.LOG" not in h.files
    assert not [f for f in h.files if f.upper().endswith(".LOG")]
    assert dir_of(h.files[
        "A:\\DCIM\\101NCZ_6\\DSC_2401.NEF"])[0] == 8
    assert not [c for c in h.hud_calls
                if len(c) > 1 and isinstance(c[1], str)
                and "完成" in c[1]]
    assert h.word(h.state() + 0x15C) == 0 and not h.fds
    check_mark_io(h, 4)

    # 83. Nikon 8 (v56): 4 cells twice, mode 2, frame
    #     1..8, slot 1..4 then 17..20; every file switched
    #     to the no-XMP IFD0 copy, no card log
    files, meta = mark_card()
    files["A:\\Z6\\PIXEL.CFG"] = cfg(0, 1)   # count 8
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True
    assert h.sub_value(1) == "8"
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    assert "MARKEND ok count=8" in log, log
    assert log.count("NXDIR f=") == 8, log
    ms = []
    for i in range(1, 9):
        data = h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"]
        check_nx_dir(data, z6fx.make_nef(seed=i))
        ms.append(marker_of(data)[0])
    assert [(m["mode"], m["frame"], m["slot"]) for m in ms] == \
        [(2, i, i if i <= 4 else i + 12) for i in range(1, 9)], ms
    assert "MARK count=8 mode=2" in log, log
    assert log.count("NXDIR f=") == 8 \
        and log.count("why=0 state=1") == 8, log
    assert not [f for f in h.files if f.upper().endswith(".LOG")]
    assert not [c for c in h.open_calls
                if c[0].upper().endswith(".LOG")]
    # whole chain: the camera-written files (switched
    # directory and all) group cleanly in the PC tool
    import tempfile
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                           / "tools" / "pixel-merge-pc"))
    import z6_groups
    with tempfile.TemporaryDirectory() as _td:
        for i in range(1, 9):
            (Path(_td) / f"DSC_{2400+i:04d}.NEF").write_bytes(
                h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"])
        _scan = z6_groups.scan_folder(_td)
        assert len(_scan["marked"]) == 1 and not _scan["bad"], _scan
        _g = _scan["marked"][0]
        assert _g["complete"] and _g["mode"] == 2 \
            and _g["order"] == "nikon-frame" \
            and _g["frames"] == list(range(1, 9)), _g

    # 84. card still writing at END (capture byte stuck):
    #     the scan's own 10 s bound fails, whole group
    #     unmarked and byte-identical, cause banner
    files, meta = mark_card()
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True; h.mark_cap_stuck = True
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    assert "MARKFAIL scan" in log and "MARKEND" not in log, log
    assert all(h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"]
               == z6fx.make_nef(seed=i) for i in range(1, 5))
    assert h.hud_calls[-1] == (
        "show", "未写入标记 照片完好",
        "Not marked: photos OK", 3000), h.hud_calls
    # v49: no writing-markers banner; the series-end
    # clear came first (before END), then marking failed
    # and the 3000 ms cause is shown after that clear
    # (host re-claims: desired bit 0), expiry takes it down
    assert not [c for c in h.hud_calls if c[0] == "show"
                and c[1] == "正在写入标记"], h.hud_calls
    assert h.hud_calls[-2] == ("clear", h.state()), \
        h.hud_calls
    assert h.hud_clear_ctx == [(0, False)]
    assert not [c for c in h.open_calls if c[1] == 2]

    # 85. cancel never marks, baseline or not
    files, meta = mark_card()
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True; h.touch_after_release = True
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    assert "MARKBASE" in log and "MARKEND" not in log, log
    assert "MARKFAIL" not in log, log
    assert not [c for c in h.open_calls if c[1] == 2]
    assert h.files["A:\\DCIM\\101NCZ_6\\DSC_2401.NEF"] == \
        z6fx.make_nef(seed=1)

    # 86. 16 snake and 32 two-pass whole runs: frame
    #     conversion and the END log reserve (32 MARK
    #     lines must fit the 24584B buffer)
    for code, count, mode, frames in (
            (2, 16, 3, [1, 5, 2, 6, 10, 14, 9, 13,
                        4, 8, 3, 7, 11, 15, 12, 16]),
            (3, 32, 4, list(range(1, 33)))):
        files, meta = mark_card()
        files["A:\\Z6\\PIXEL.CFG"] = cfg(0, code)
        h = Harness(files=files, entry_meta=meta)
        h.init(); h.mark_nefs = True
        h.set_menu(); h.action(); h.drive_series()
        log = h.log()
        assert f"MARKEND ok count={count}" in log, log
        assert log.count(" ok\n") == count, log
        assert len(log) < 24584, len(log)
        ms = []
        for i in range(1, count + 1):
            data = h.files[
                f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"]
            if count == 32:
                check_nx_dir(data, z6fx.make_nef(seed=i))
            else:
                assert dir_of(data)[0] == 8   # 16: XMP stays
            ms.append(marker_of(data)[0])
        assert [(m["mode"], m["frame"], m["slot"])
                for m in ms] == [(mode, f, f) for f in frames], ms
        if count == 16:
            check_mark_io(h, count)
        else:
            assert log.count("NXDIR f=") == 32 \
                and log.count("why=0 state=1") == 32, log
        assert not [f for f in h.files
                    if f.upper().endswith(".LOG")]

    # 87. v48 no card log: an old PIXEL.LOG already on
    #     the card is left byte-identical (never opened,
    #     truncated or deleted) through a marked series
    #     and a cancel; CFG still written, marking still
    #     lands, v49 banner sequence.  Every other
    #     scenario is covered by the F_OPEN .LOG refusal.
    old_log = b"PIXEL3 old diagnostic\n" * 40
    files, meta = mark_card()
    files["A:\\Z6\\PIXEL.LOG"] = old_log
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True
    assert h.files["A:\\Z6\\PIXEL.LOG"] == old_log
    h.set_menu(); h.action(); h.drive_series()
    assert "MARKEND ok count=4" in h.log(), h.log()
    assert h.files["A:\\Z6\\PIXEL.LOG"] == old_log
    assert h.files["A:\\Z6\\PIXEL.CFG"] == cfg(0)
    assert not [c for c in h.open_calls
                if c[0].upper().endswith(".LOG")]
    assert not [c for c in h.hud_calls if c[0] == "show"
                and c[1] == "正在写入标记"], h.hud_calls
    assert h.hud_calls[-2][0] == "clear"
    assert h.hud_calls[-1][0] == "clear"
    files, meta = mark_card()
    files["A:\\Z6\\PIXEL.LOG"] = old_log
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True; h.touch_after_release = True
    h.set_menu(); h.action(); h.drive_series()
    assert h.files["A:\\Z6\\PIXEL.LOG"] == old_log
    assert not [c for c in h.open_calls
                if c[0].upper().endswith(".LOG")]

    # 88. v54 half press, the maintainer's focusing habit:
    #     before the first full press it is ignored completely
    #     (repeated press/release, both grips -- no cancel, no
    #     trigger, no bit latched to carry into the series,
    #     which then shoots whole); half held into full starts
    #     normally; a press begun in playback and held into
    #     live view is nothing either; half inside the 500 ms
    #     clean window only resets that count; and the first
    #     half AFTER the window cancels on the spot (the
    #     worker-side shapes are scenarios 30/31/91/92)
    h = Harness()
    h.init(); h.action(); h.timer_cb()
    h.set_live()
    for bits in (HALF, HALF, 0x20000000, HALF | 0x20000000):
        h.set_shutter(bits)
        for _ in range(8):
            h.timer_cb()
        assert h.value() == "ON" and not h.releases, h.log()
        h.set_shutter(0)
        for _ in range(4):
            h.timer_cb()
        assert h.value() == "ON", h.log()
    assert "abort=12" not in h.log() and "phase=2" not in h.log()
    assert h.word(h.state() + 0x15C) == 0
    assert h.word(h.state() + 0x1A4) & 0xE1 == 0  # no latch at all
    h.drive_series()                         # nothing carried in
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    h = Harness()                            # half into full
    h.init(); h.action(); h.timer_cb()
    h.set_live(); h.set_shutter(HALF)
    for _ in range(8):
        h.timer_cb()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    h = Harness()                            # begun in playback
    h.init(); h.action(); h.timer_cb()
    h.set_live(); h.timer_cb()
    h.set_playback(); h.set_shutter(HALF)
    for _ in range(4):
        h.timer_cb()
    h.set_live()
    for _ in range(4):
        h.timer_cb()
    h.set_shutter(0)
    for _ in range(4):
        h.timer_cb()
    assert h.value() == "ON", h.log()
    h.drive_series()
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    h = Harness()                            # half held post-trigger
    h.init(); h.action(); h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full(); h.set_shutter(HALF)
    for _ in range(40):
        h.timer_cb()
    assert h.value() == "ON" and not h.worker_scheduled, h.log()
    h.set_shutter(0)
    for _ in range(21):
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    h = Harness()                            # half inside the window
    h.init(); h.action(); h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(10):                      # 250 ms clean
        h.timer_cb()
    h.set_shutter(HALF)                      # tap before 500 ms
    for _ in range(4):
        h.timer_cb()
    assert h.value() == "ON" and "abort=12" not in h.log(), h.log()
    h.set_shutter(0)
    for _ in range(19):                      # count was reset: not yet
        h.timer_cb()
    assert not h.worker_scheduled, h.log()
    assert h.word(h.state() + 0x1A4) & 0x80 == 0
    for _ in range(2):                       # 20th clean poll + producer
        h.timer_cb()
    h.pump_worker()
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    h = Harness()                            # first half after it
    h.init(); h.action(); h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(20):                      # -> phase 3, post_clean
        h.timer_cb()
    assert h.word(h.state() + 0x1A4) & 0x80
    h.set_shutter(HALF); h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert h.value() == "OFF" and not h.sends and not h.releases
    assert not h.worker_scheduled
    assert h.hud_calls[-1][1:3] == ("像素变化拍摄已取消",
                                    "Pixel shift canceled")

    # 89. v53 menu / video / playback while armed: the arm
    #     menu itself never cancels, playback never does, a
    #     later menu root does; video cancels once out of
    #     the menu (including arming from the video menu)
    h = Harness()
    h.init(); h.action()
    for _ in range(3):
        h.timer_cb()                         # still in the arm menu
    assert h.value() == "ON", h.log()
    h.set_live(); h.timer_cb()
    h.set_playback()
    for _ in range(5):
        h.timer_cb()
    h.set_live(); h.timer_cb()
    assert h.value() == "ON", h.log()
    h.set_menu(); h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert h.value() == "OFF" and not h.sends
    h = Harness()
    h.init(); h.action(); h.set_live(); h.timer_cb()
    h.uc.mem_write(VIDEO_BYTE, bytes([1])); h.timer_cb()
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert h.value() == "OFF" and not h.sends
    h = Harness()
    h.init(); h.uc.mem_write(VIDEO_BYTE, bytes([1]))
    h.action(); h.timer_cb()                 # video menu: no cancel yet
    assert h.value() == "ON", h.log()
    h.set_live(); h.timer_cb()               # out into video live view
    assert "PIXEL3 ARM abort=12" in h.log(), h.log()
    assert h.value() == "OFF"

    # 90. v53 delay period: menu re-entry and video cancel
    #     in WAIT before any move (half is scenario 30,
    #     playback keeping the wait is scenario 35)
    for setup in ("menu", "video"):
        h = Harness()
        h.init(); h.action(); h.set_live()
        assert h.press_full() == HALF; h.timer_cb()
        h.release_full()
        for _ in range(21):
            h.timer_cb()
        assert h.worker_scheduled
        if setup == "menu":
            h.set_menu()
        else:
            h.uc.mem_write(VIDEO_BYTE, bytes([1]))
        h.pump_worker()
        assert "WAIT touched" in h.log(), (setup, h.log())
        assert "END abort=12" in h.log() and not h.releases
        assert not h.sends and h.value() == "OFF", setup

    # 91. v53 exposures: half during a frame only latches,
    #     that frame finishes and the series stops at once
    #     (no next move); half during the LAST frame keeps
    #     the complete group; a brief tap sampled only by
    #     the running 25 ms timer stays latched after the
    #     shutter is clean again
    h = Harness()
    h.init()
    h.release_hook = lambda n: h.set_shutter(HALF) if n == 1 else None
    h.run_series()
    log = h.log()
    assert len(h.releases) == 1 and "END abort=12" in log, log
    assert "frame=1" in log and "CENTRE0" in log, log
    assert "CAP1" not in log, log
    assert h.value() == "OFF"
    h = Harness()
    h.init()
    h.release_hook = lambda n: h.set_shutter(HALF) if n == 4 else None
    h.run_series()
    assert len(h.releases) == 4 and "END abort=0" in h.log(), h.log()
    h = Harness()
    h.init(); h.action(); h.set_live()
    assert h.press_full() == HALF; h.timer_cb()
    h.release_full()
    for _ in range(21):
        h.timer_cb()
    assert h.worker_scheduled                # running, timer kept
    assert h.word(TIMER_SLOT + 0x10), "series poll not armed"
    h.set_shutter(HALF); h.timer_cb()        # timer latches it
    h.set_shutter(0)                         # tap already over
    h.pump_worker()
    assert "END abort=12" in h.log() and not h.releases, h.log()
    assert h.word(TIMER_SLOT + 0x10) == 0    # worker stopped the poll

    # 92. v53 half level during the frame interval cancels
    #     on the 100 ms poll (full-press bit is scenario 67)
    h = Harness(files={"A:\\Z6\\PIXEL.CFG": cfg(0, 48)})
    h.init()
    h.delay_hook = lambda ms: (h.set_shutter(HALF)
                               if ms == 100 and h.releases else None)
    h.run_series()
    log = h.log()
    assert len(h.releases) == 1, log
    assert "END abort=12" in log and "frame=1" in log, log
    assert "CENTRE0" in log and h.value() == "OFF", log

    # 93. v53/v54 calibration cancel: half before the first
    #     full press is focusing and ignored; half during
    #     the round's
    #     last exposure stops before analysis; half during
    #     the SECOND round's analysis (the round that would
    #     save) is latched by the analysis yield and honoured
    #     before the save gate -- no table written, old state
    #     kept, canceled prompt, waste frames kept
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm(); h.make_nefs = True
    h.emu_count = 900000000
    h.set_live()                             # v54: cal arm, half is AF
    for _ in range(2):
        h.set_shutter(HALF)
        for _ in range(6):
            h.timer_cb()
        h.set_shutter(0)
        for _ in range(4):
            h.timer_cb()
    assert "abort=12" not in h.log(), h.log()
    assert h.word(h.state() + 0x1A4) & 0xE1 == 0
    h.release_hook = lambda n: h.set_shutter(HALF) if n == 5 else None
    h.drive_series()
    log = h.log()
    assert len(h.releases) == 5, log
    assert "CALCANCEL r=1" in log and "CALEND status=2" in log, log
    assert "CALNEW" not in log and "CALSAVED" not in log, log
    assert "A:\\Z6\\PIXELCAL.DAT" not in h.files
    assert h.value() == "OFF"
    h = Harness(files=dict(cal_files), entry_meta=dict(cal_meta))
    h.init(); h.cal_arm(); h.make_nefs = True
    h.emu_count = 900000000
    h.delay_hook = lambda ms: (h.set_shutter(HALF) if ms == 2
                               and len(h.releases) >= 10 else None)
    h.drive_series()
    log = h.log()
    assert len(h.releases) == 10, log
    assert "CALCANCEL r=2" in log and "CALEND status=2" in log, log
    assert "CALSAVED" not in log, log
    assert "A:\\Z6\\PIXELCAL.DAT" not in h.files
    assert "CALUI code=2005" in log, log
    assert h.value() == "OFF"
    assert h.nef_seq == 10                   # waste kept

    # 94. v55 FAT path-validator characters: a foreign
    #     DCIM directory whose short name holds one of
    #     + , ; = [ ] is skipped in the callback (never
    #     handed to scandir, where stock FAT would refuse
    #     the path and fail the whole round), bad-named
    #     NEFs are not records, and the ordinary card
    #     still baselines, shoots and marks.  A valid
    #     foreign directory (tilde short name) is scanned
    #     as before.  The mock does not model the stock
    #     validator; what is pinned is that no bad name
    #     ever reaches a scan or a record.
    files, meta = mark_card()
    bad_dirs = []
    for c in "+,;=[]":
        d = f"A:\\DCIM\\A{c}B"
        bad_dirs.append(d)
        files[d + "\\DSC_9999.NEF"] = b"x"
        meta[d + "\\DSC_9999.NEF"] = (0x20, 0x5D8F, 0x7000, None)
        pth = f"A:\\DCIM\\101NCZ_6\\X{c}Y.NEF"
        files[pth] = b"x"
        meta[pth] = (0x20, 0x5D8F, 0x7000, None)
    files["A:\\DCIM\\2026-T~1\\NOTE.TXT"] = b"x"
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    scanned = {p for p, _m in h.scan_calls}
    assert not scanned & set(bad_dirs), h.scan_calls
    assert "A:\\DCIM\\2026-T~1" in scanned, h.scan_calls
    assert "END abort=0" in log and "MARKBASE n=2" in log, log
    assert "MARKEND ok count=4" in log, log
    assert all(marker_of(h.files[
        f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"])[0]
        is not None for i in range(1, 5))
    assert h.value() == "OFF" and not h.fds

    # 95. v56 directory stage failure mid-group: the
    #     append of frame 5's no-XMP copy is refused by
    #     the card.  Frames 1-4 were already switched and
    #     must be restored; the whole group stays marked
    #     (mode 2) on the stock directory, no photo is
    #     half-switched, and the banner reports it (the
    #     RAM trace says which file and why; no card log).
    files, meta = mark_card()
    files["A:\\Z6\\PIXEL.CFG"] = cfg(0, 1)
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True
    h.nx_fail_file = "DSC_2405.NEF"
    h.set_menu(); h.action(); h.drive_series()
    log = h.log()
    assert "NXFAIL f=4 why=15 restored=4/4" in log \
        and "MARKEND" not in log, log
    for i in range(1, 9):
        data = h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"]
        assert dir_of(data)[0] == 8, i       # stock directory
        m = marker_of(data)[0]
        assert (m["mode"], m["frame"]) == (2, i), m
    assert "NXDIR f=4 why=15" in log, log
    # frames 1-4 keep the orphan copy tail, 5-8 never got
    # one; every header is back on the stock directory
    # (asserted above), and nothing was logged to the card
    _sizes = [len(h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"])
              for i in range(1, 9)]
    assert min(_sizes[:4]) > max(_sizes[4:]), _sizes
    assert not [f for f in h.files if f.upper().endswith(".LOG")]
    assert h.hud_calls[-1] == (
        "show", "未写入标记 照片完好",
        "Not marked: photos OK", 3000), h.hud_calls
    assert h.value() == "OFF" and not h.fds

    # 96. v56 no tag 700 at all: nothing to copy, the
    #     group still marks and counts as done (state=2)
    files, meta = mark_card()
    files["A:\\Z6\\PIXEL.CFG"] = cfg(0, 1)
    h = Harness(files=files, entry_meta=meta)
    h.init(); h.mark_nefs = True; h.mark_no_xmp = True
    h.set_menu(); h.action(); h.drive_series()
    assert "MARKEND ok count=8" in h.log(), h.log()
    for i in range(1, 9):
        data = h.files[f"A:\\DCIM\\101NCZ_6\\DSC_{2400+i:04d}.NEF"]
        assert dir_of(data)[0] == 8
        assert marker_of(data)[0]["mode"] == 2
    assert h.log().count("why=0 state=2") == 8, h.log()
    assert not [f for f in h.files if f.upper().endswith(".LOG")]

    print("PIXEL UNICORN PASS")


if __name__ == "__main__":
    main()
