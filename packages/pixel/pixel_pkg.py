"""PIXEL.PATCH -- pixel-shift shooting (像素变化拍摄).

Menu row with sub-page: 开关 / Enable, 张数 / Frames
(4/8/16/32), 延迟 / Delay (3/5/7/10 s), 间隔 / Interval
(0/1/2/5 s), 标定 / Calibration.  Frame count, delay and
interval persist in ``Z6\\PIXEL.CFG``; the switch always boots
OFF.  Turning it ON leaves the menu and arms for 120 s: the
next full press is eaten (no ordinary single shot), the series
runs after the delay once the camera is steady, and the switch
turns itself OFF afterwards.  Pressing again during the delay
cancels; bracketing is refused.  Progress shows on the main
screen through the firmware HUD API; success clears at once,
cancel/failure keep the reason up briefly.

Sensor moves go through stock BodyVR/D2 services (addresses and
contracts in the comments below, verified against stock C 3.80).
Shift amounts are calibrated in camera per frame count -- see
cal_core.c: a few rounds of N+1 frames, the last back at the
origin to measure drift, NEF registration in camera, the table
saved to ``Z6\\PIXELCAL.DAT`` only inside 1/8 px, then read back
for every later series of that count.  32 frames is the
16-position half-pixel grid shot twice for noise, not quarter
pixels.  Calibration frames are not auto-deleted.  Output is
NEF; merging is a computer job, not done in camera.  Each frame
gets MakerNote group/position markers (0x56/0x5e) so a merger
can recognise the group; 8 frames is Nikon's layout (the 4
whole-pixel cells twice, mode 2).  v56: 8/32 marking adds a
second stage for NX Studio, whose repeated-shot noise
reduction looks the model up in an XMP table the Z6 is not
in -- a tag-700-free IFD0 copy appended at EOF and the TIFF
header switched to it only after readback, stock directory
and XMP left in the file (in-camera crop marks in that XMP
no longer apply to 8/32); 4/16 keep the stock directory.
The retired diagonal 8 calibration table is dropped on load
(PIXELCAL.DAT byte6), so 8 shows uncalibrated until it is
recalibrated on the new cells.  v56 was the first test of
that chain and carried a per-file card diagnostic for 8/32
marking only; v57 removes it and changes nothing else
(one version, one binary), so the package writes no card
log and the series trace stays RAM-only.  v52 changes only
the marker's IO chunking (16KB readback pieces, whole-directory
reads; same gates, ranges and two-stage commit -- see
cal_core.c), cutting file-service calls per file, not bytes.
v53 unifies cancel (AF shape, one latched cancel bit, the
existing abort=12 exit -- sensor centred, settings and shutter
sound restored, switch OFF, no half-group marking): after the
trigger's 500 ms shutter-free window any new half/full level
cancels; re-entering the menu (only after the arm has been seen
out of it) or switching to video cancels, playback does not.
The 25 ms poll timer keeps running through the worker series
and only latches; an exposure is never cut (the latch is
honoured as soon as that frame finishes), and calibration
checks the latch between rounds, after analysis and before any
table save.  No new HUD text: the existing canceled banner is
the only prompt.  v54, before v53 ever reached a camera, drops
its armed half-press-and-release cancel at the maintainer's
request (half-press focusing is a habit, not a cancel): before
the first full press the half press is ignored completely --
level, release and repetition, calibration included, and the
input handler never eats half bits, so stock AF keeps working
-- and only a half/full press after that full press and its
500 ms shutter-free window cancels.  v54 rather than a re-cut
v53 because a v53 test binary with the other meaning already
exists (the REMOTE v10 -> v11 shape): one version, one binary.
v55: the DCIM scan callback also rejects names containing
``+ , ; = [ ]`` -- legal FAT short-name characters that the
stock FAT path validator refuses, so a foreign directory with
one of them would otherwise fail the whole scan round on a
FAT32 card (calibration refused, a normal series unmarked;
the photos themselves were never at risk).  Camera-made DCF
names never contain them, so NEF names are skipped the same
way.  Nothing else changes.

The calibration/registration/marker core is freestanding C
(cal_core.c), compiled to a position-independent Thumb blob at
build time by cal_blob_build.py (clang + ld.lld) and embedded
in the TAIL.  Byte-identical rebuilds of PIXEL therefore also
depend on the clang version; see cal_blob_build.py.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from package_common import (CLOCK_NOW, F_CLOSE, F_LSEEK, F_OPEN, F_READ,
                            F_SCANDIR, F_WRITE, _FONT2_EXT,
                            _ascii_asm, _check_hud_widths,
                            _hud_table_asm, _label_table_asm,
                            _udiv, build_tail, check_labels,
                            desc_helpers, pack)  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "loader" / "src"))
from meta_section import PKG_PIX1  # noqa: E402

CONFIG = dict(
    file="PIXEL.PATCH", version=57,
    pkg=PKG_PIX1, name="PIXEL", order_key=150, summary_prio=0,
    label=("像素变化拍摄", "Pixel shift shooting"), flags=0x303,
    magic_ok=0x5A365031,    # 'Z6P1'
    magic_full=0x5A365046,  # 'Z6PF'
    magic_bad=0x5A365042)   # 'Z6PB'
LABELS = {
    "switch": ("开关", "Enable"),
    "frames": ("像素拍摄张数", "Number of shots"),
    "delay": ("延迟时间", "Delay"),
    "cal": ("标定", "Calibration"),
    "interval": ("拍摄间隔", "Interval until next shot"),
}
STATE_SIZE = 3904
LABEL_TABLES = 41           # menu labels + 35 HUD tables

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cal_blob_build import cal_blob  # noqa: E402

# Compiled from cal_core.c at build time (clang + ld.lld); no
# prebuilt blob is checked in.
(CAL_BLOB, CAL_PREPARE_OFF, CAL_RUN_OFF,
 MARK_BASELINE_OFF, MARK_SERIES_OFF) = cal_blob()

# PIXEL BodyVR STEP2 (audit 2026-12-15 against stock EG
# eg1620_038000.bi, base 0x10020000):
# - Send 0x100F2436(req*, cb|1) -> 1 accepted / 0 refused
#   (busy word [0xC18B6168+0x34]=0xC18B619C == 1, getter
#   0x100F3666).  40B req: opcode hword +0, addr +4, len
#   +8, payload* +0x1C, output* +0x24.  It stores cb at
#   slot 0xC18B5EC0 (overwriting any pending callback --
#   admission must require slot == 0) and dispatches:
#   F040 -> read (addr/len/output), F1F1 -> copies the 10
#   payload bytes verbatim to 0xC234551C and protocol-
#   sends cmd 0x80 len 10 (0x100B6082), completion
#   handler 0x100F21AC calls cb(0x042F0021, 0xC23456D8),
#   result[0] = status & 0x7f, then clears the slot.
#   F040 completion 0x100F23CA has the same cb contract.
# - Service state byte 0xC18B6168: every stock BodyVR/D2
#   sender gates on == 1 (getter 0x100F3730); other values
#   are init/off states (8/9/10 seen in stock writers).
# - D2 VR parameters: stock sender 0x101C8100(sel*,
#   flags, cb) gates on state == 1, stores cb at
#   0xC23453E8, copies sel[0]/sel[1] to buffer
#   0xC23455C4+0/+1 and flags to +8, protocol-sends
#   cmd 0x400 len 4.  The buffer therefore holds the last
#   D2 parameters stock sent; snapshot sel0/sel1/flags
#   from there and restore through the same sender.
#   Stock caller 0x101C86E0 sends flags = param[1]|0x80,
#   so restore uses snapshot flags | 0x80.
# - Telemetry window 0x0FE0/42B layout (target i16
#   @0/2/4, state @0x22, measured i16 @0x24/26/28) is
#   borrowed from the Z7 reference; no stock Z6 code
#   reads this window.  Real STEP1 log (menu): st22=00
#   and target/measured differ hugely on axes 1/2 --
#   that is menu telemetry, not shooting.  Real
#   shooting logs (2026-12-16) show st22=01 with
#   |tgt-meas|<=11 while normal VR wanders, so v15
#   uses the Z7II wait_baseline criteria (st22==1,
#   |meas|<=128, |tgt-meas|<=48, 2 consecutive of 24
#   polls 125 ms apart, after settings prep) as the
#   move gate, replacing the STEP2 two-read measured-
#   stable-within-64 gate that aborted=2 on healthy
#   wandering VR.  Move gate = proven admission +
#   baseline + valid D2 snapshot (sel0 1..3).
PIXEL_SEND = 0x100F2436
PIXEL_STATE_BYTE = 0xC18B6168
PIXEL_BUSY = 0xC18B619C
PIXEL_CB_SLOT = 0xC18B5EC0
PIXEL_D2_BUF = 0xC23455C4   # sel0, sel1, ..., flags @+8
PIXEL_D2_SEND = 0x101C8100  # stock (sel*, flags, cb|1)
PIXEL_DELAY = 0x10170CCA    # loader w_delay(ms) entry|1, task sleep
PIXEL_GET = 0x10409234
PIXEL_SET = 0x10409240
PIXEL_RELEASE = 0x101EEDB4
PIXEL_CAP_SLOT = 0xC23766A8
PIXEL_CAP_STATE = 0xC18B84E0
PIXEL_CAP_BYTE = 0xC20AA8E3
# Release callback contract, EG-verified 2026-12-16
# (stock eg1620_038000.bi, base 0x10020000):
# - 0x101EEDB4(req, cb) success path registers cb via
#   0x1005ED7C(0x38, cb): slot table 0xC23765C8, so
#   slot 0x38 = 0xC23766A8 = PIXEL_CAP_SLOT.  Register
#   only stores if slot == 0 and its result is IGNORED
#   by the release API -- admission slot==0 is what
#   guarantees our cb is the one stored.
# - Completion dispatch (0x101EDB62/0x101EDB98/
#   0x101EE0A6/0x101EFF00): getter 0x1005ED9C(0x38)
#   returns+clears the slot, thunk 0x1005EDB4 does
#   cb(0x04100000|0x38, r1=0).  So ev is always
#   0x04100038 and r1 always 0 for this callback.
#   Ev 0x04100034 is a different slot (registered at
#   0x10205C28, dispatched 0x101FC99C/0x1020493A with
#   r1 = struct pointer, never 0): the pre-v12
#   ev34/r1==0 acceptance could never fire.
# - Idle bytes PIXEL_CAP_STATE+1/+8/+0xe: setters
#   0x101EFC3E/+1, 0x101EFBF8/+8, 0x101EFBE0/+0xe.
#   Release start sets +0xe=3, +8=1 (+1=3/5/6 by
#   mode); every completion path zeroes +1/+8/+0xe
#   (and +0xd/+0x18) BEFORE dispatching ev38, so
#   flag+idle+ev38 passes immediately after the cb.
#   A stuck wait therefore means the cb was never
#   dispatched (sequencer/protection) or idle never
#   cleared -- CAPWAIT heartbeat distinguishes them.
# STEP3 arm/trigger (2026-12-15 ret=30 fix): the release
# API 0x101EEDB4 refuses with 30 while the shooting
# sequencer is not ready -- traced in stock EG: helper
# 0x101EE13A(0,0) returns 30 when state word 0xC2376DAC
# bit 0x20 is clear (via 0x10061FAA mask 0x0020), and
# 0x101EDE2E likewise returns 30 as its generic
# conditions-not-met code.  In the menu that bit is
# clear, so firing synchronously from the menu action
# can never capture.  Like the Z7/Z7II reference, menu
# ON only arms; the photographer exits to live view and
# ONE FULL PRESS starts the group (v16 strict: rising
# full press eaten in shooting ctx only; half never
# triggers, gate-miss press is poisoned): after release
# + 500 ms shutter-free the worker WAITs until 7000 ms
# from that full press + admission idle + shooting ctx,
# then fires the series itself.
# Image review (playback root) after the full press must
# NOT reset the trigger -- only re-entering the menu
# root drops back to waiting-for-press (2026-12-16 v6:
# v5 reset on playback, so review ate the trigger, and
# its RAM-only seen bits were flushed only on disarm
# into a truncating log, leaving ARM as the only line).
# Polling is 25 ms on free stock timer id 0x16 (focal-realtime
# scan: free 0x0c/0d/0e/0f/16/1a/1d/1e/26; 0c focal,
# 0d toplcd, 0e sound, 0f slow).  One-shot timer:
# callback re-arms itself; stop only if the slot still
# holds our callback (never stop another owner's).
# Shutter bits: live input report word0 0xC1F90DF8,
# ROM switch table ID_SW0_RELEASE_HALF 0x80000000 /
# RELEASE_ON 0x40000000 (+VPOS 0x20000000/0x10000000).
# GUI context (pix_context): 0 menu root 0x00010002,
# 2 playback root type 3 + phase byte 0xC183DF3C==1
# (image review), 1 shooting (incl. cleared page stack).
# Diagnostics: ARM line carries poll=0; the timer cb
# appends CB (first poll=1), SEEN (new seen bits:
# 1 shooting 2 half 4 full 8 ready 16 playback 32 menu),
# PHASE (every transition), HB (every 100 polls) and
# EXIT lines to the accumulated log buffer and flushes
# the whole buffer on each -- disarm/series append, they
# never truncate it.  ARM alone therefore proves the
# callback never fired into package RAM.
PIXEL_TIMER_START = 0x10408ED8
PIXEL_TIMER_STOP = 0x10408F12
PIXEL_TIMER_SETEXTRA = 0x1040904A  # survive clear-all mark
PIXEL_TIMER_ID = 0x16
PIXEL_TIMER_SLOT = 0xC200D7F0 + PIXEL_TIMER_ID * 0x18
PIXEL_SW0 = 0xC1F90DF8
# Photo/video byte (AF au_auto AU_CTX / REMOTE CTX, same
# stock attribute 0x138D): 0 photo, nonzero video.
PIXEL_VIDEO_BYTE = 0xC24CC980
PIXEL_GUI_ROOT = 0xC181F930
PIXEL_PHASE_BYTE = 0xC183DF3C
PIXEL_READY_WORD = 0xC2376DAC   # bit 0x20 = release-ready
# Sound-host interlock (2026-12-16): custom shutter sound
# ignores the stock silent setting, so PIXEL clears the
# host F_ENABLED bit from arm until series end / disarm
# and restores it after.  State location mirrors
# sound_host au_block/au_state_get exactly (own page obj,
# menu-block magic, state magics).  snd is 3-state:
# 0 no state found, 1 suppressed (was enabled, restore
# after), 2 found but already disabled (never restore
# into enabled); sndf = original host flags byte, why =
# no-state reason (1 candidate ptr out of range, 2 host
# magic mismatch, 3 state magic mismatch, 0 found).
PIXEL_SND_OWN_PAGE = 0xC18335A4
PIXEL_SND_HOST_MAGIC = 0x5A364853
PIXEL_SND_STATE_MAGIC = 0x5A364155
PIXEL_SND_STATE_OFF = 8200
# Worker task (2026-12-16 v9): the series must NOT run in
# the timer callback -- phase3->0 then shutter protection
# on camera, log stopped: pix_timer_cb synchronously ran
# the whole pix_step2 in the UI/timer dispatcher, blocking
# it for seconds while capture waited on the sequencer.
# Pattern copied from the loader's sound_host.py
# au_ensure_consumer: own consumer task on the stock task
# API, created lazily at arm (menu action, never timer
# cb), producer only sets pending + dmb + signal; worker
# drains pending and runs pix_step2 + auto-OFF there.
PIXEL_MALLOC = 0x10164A44        # (size, pool 0)
PIXEL_DCACHE_CLEAN = 0x101EBD3C  # (addr, len)
PIXEL_TASK_DESC_TEMPLATE = 0xC18FE314  # RAM desc, copy 0x1c
PIXEL_TASK_EVENT_CREATE = 0x10171008  # (client+0x20, name)
PIXEL_TASK_CREATE = 0x10170BF6   # (client, entry|1, desc)
PIXEL_TASK_ENTRY = 0x10170CEC    # trampoline wait/cb(bits)
PIXEL_TASK_START = 0x10170D32    # (client) -> 0
PIXEL_TASK_SIGNAL = 0x10170D38   # (client, bits) event set
PIXEL_TASK_DELETE = 0x10036048   # cleanup (sound pattern)
PIXEL_TASK_EVENT_DELETE = 0x10052F20  # cleanup
# Menu exit on ON (2026-12-16 v10): deferred to the first
# timer callback after a successful arm (never in the menu
# action itself): prep(0), then post the task transition
# (0xC182ECC4, 0x10001) once, clear exit_pending, log
# MENUEXIT.  OFF toggle / arm failure clear/never set
# exit_pending, so the menu stays.
PIXEL_MENU_PREP = 0x102752E0    # (0)
PIXEL_MENU_POST = 0x10402598    # (0xC182ECC4, 0x10001)
PIXEL_MENU_EXIT_MSG = 0xC182ECC4
# Input-dispatcher slot swap (v19, input_host.py has the
# full EG derivation): struct 0xc2376cb4, callback table
# +0xc, event task obj +0x54, entry slot obj+0x2c.
PIXEL_DISP_TABLE = 0xC2376CC0
PIXEL_DISP_SLOT = 0xC2376D34    # table + 0x74
PIXEL_DISP_NATIVE = 0x1005F757
PIXEL_DISP_SIG = 0x41F0E92D     # word at native-1
PIXEL_DISP_CBS = (0x10062A71,   # idx0 half-down ev16
                  0x10062A57,   # idx1 full-down ev17
                  0x10060A0D,   # idx2 full-up ev19
                  0x100609D9)   # idx3 half-up ev18


def _pixel_fns(man):
    """PIXEL.PATCH TAIL functions (subpage + STEP2).

    State (ctx, 3904B): +0xc enabled, +0x10 actions,
    +0x14 series, +0x18 cb_flag, +0x1c cb_event,
    +0x20 cb_status, +0x24 running, +0x28 summary flags,
    +0x2c abort code, +0x30 log_len, +0x34 d2_cb_flag,
    +0x38 d2_cb_event, +0x3c d2_armed; desc +0x40,
    req +0x60 (40B), telemetry +0x88 (42B), payload
    +0xb4 (12B), selection +0xc0 (4B), snapshot
    +0xc4/+0xc8/+0xcc, pre_meas +0xd0/+0xd4/+0xd8,
    exchange record +0xdc..+0xfc (pre st/busy/slot,
    send, wait, post st/busy/slot, oc), hold_seen
    +0x100, centre_ack +0x104, restore_sent +0x108,
    arm/trigger +0x1a8 phase (1 press, 2 free-count,
    3 wait shooting+ready), +0x1ac deadline ms, +0x1b0
    shutter-free polls, +0x1b4 ready at press, +0x1b8
    last sw, +0x1bc last ready, +0x1c0 last root,
    +0x1c4 last count, +0x1c8 snd 0/1/2, +0x1cc snd
    state ptr, +0x1d0 seen bits, +0x1d4 poll count,
    +0x1d8 wait polls, +0x1dc ctx 0/1/2, +0x1e0 sndf,
    +0x1e4 snd why, +0x1e8 heartbeat polls, +0x1ec
    running-exit count, +0x1f0 phase0-exit logged,
    +0x1f4 worker client ptr (persists across arms, never
    reset at arm), +0x1f8 worker pending (1 = series
    requested, atomic OR by timer producer, ldrex/strex
    cleared by worker drain), +0x1fc exit_pending (v10:
    set on arm success only, first timer cb posts the
    menu-exit transition once then clears; disarm clears
    it too, so OFF/failure never exit the menu);
    +0x158 press_ms (v16: clock stamped in the input
    handler at the rising eaten full press; WAIT settle
    >=7000 ms from that press), +0x15c full_owned (v14
    input handler latch: armed+shooting rising full
    press eaten, no stock trigger frame; v16 strict --
    the ONLY series trigger), +0x1a4 input bits (bit0
    cancel: second rising full press while owned, or a
    gate-miss press while owned; bit1 prev_full rising-
    edge detection; bit2 poison: rising press while
    enabled but not shooting, cleared on release, that
    press can never trigger; bit3 shutter_eaten v17:
    full-press event down eaten at the publisher hook,
    matching up eaten, cleared on up / arm / disarm /
    back-to-phase-1; v53 cancel bits in the same word:
    bit4 left_menu -- a non-menu context has been seen
    since arm, so only a LATER menu root cancels; bit7
    post_clean -- the trigger's 500 ms shutter-free
    window finished, any new half/full level cancels
    (bits5-6 unused: v53's armed half gesture and its
    prev-half level, removed in v54).  pix_cancel_poll
    writes bit4 and latches bit0, the phase-2 clean
    window writes bit7; arm zeroes the whole word,
    disarm clears bits0-7), +0x200 input register ok
    (v14; arm fails closed abort=15 if 0), +0x204 gate-
    miss count (v16, logged miss= in END/ARM abort),
    +0x208 v18/v19 shutter-layer counters (8 bytes:
    src0/1/2/3 down/up handler calls, logged sh= 16 hex
    digits in END), +0x210 capgate count (v19 foreign
    capture requests refused 30, logged capgate= in
    END), +0x214 own_capture (v19: 1 only around the
    release call in pix_capture), +0x218 disp_ok (v19:
    dispatcher slot validated+swapped, logged disp=;
    persists across arms, never reset at arm),
    +0x21c disp_why (v20 install subreason: 0 ok, 1 slot,
    2 signature, 3..6 table idx0..3, 7 input register;
    logged dwhy=), +0x220/+0x224 slot/signature snapshot,
    +0x228..+0x234 table[0..3] snapshot (v20: actual
    values at the last install attempt, logged
    slot=/sig=/tab= in ARM and ARM-abort lines),
    +0x188 last move exchange outcome (v13: pix_move_to
    records it for the centre timeout delay; was [sp]),
    +0x18c follow raw-data flag (v13: 0 for PF polls,
    1 for MF/CF; v21 MF raw only when snap_frames==4).
    v21 settings: +0x238 frames_idx (0/1/2 = 4/8/16),
    +0x23c delay_idx code (0/1/2/3 = 7/10/3/5 s, CFG
    byte5 = frames_idx | delay_idx<<2 |
    interval_idx<<4, old 0 = 4/7 s / interval 0),
    sub descs +0x240/+0x260/+0x280 (开关/张数/延迟,
    group 3), choice descs +0x2a0 (frames) / +0x2c0
    (delay), arm snapshot +0x2e0 snap_frames count,
    +0x2e4 snap_delay_sec, +0x2e8 snap_pos_off,
    +0x2ec snap_delay_ms, +0x2f0 interval_idx
    (0/1/2/3 = 0/1/2/5 s, v30), +0x2f4
    snap_interval_sec (cal forces 0), +0x2f8 v38
    cal UI code (cal_core.h), +0x2fc toplcd acquired,
    interval sub
    desc +0xf00 (order 350) / choice desc +0xf20
    (v30 state growth 3840 -> 3904).  v27 cal probe: sub desc
    +0x300 (标定, group 3 order 400), +0x320 cal_armed
    (row value; RAM only), +0x324 snap_cal (this series
    is a cal probe), +0x328 cal_status (0 not run /
    1 ok / 2 skip / 3 fail, logged calst= in END),
    +0x32c sub_count, +0x330 sub_total, +0x334
    nef_stored, +0x338 nef_total, +0x33c nef_overflow,
    +0x340 scan_fail bits (1 rc, 2 callback-cap
    truncation, 4 subdir overflow), +0x344 cur_sub
    (0xff = DCIM root), +0x348 callback calls this
    pass, +0x34c scan_mode (0 subdir / 1 NEF), newest
    record +0x350 (40B: name16, sub, attr, date, time,
    size lo/hi), +0x378 newest_valid, +0x37c bad-name
    count, subdir names +0x380 (12 x 16B), NEF records
    +0x440 (64 x 40B), path buffer +0xe40 (64B),
    header buffer +0xe80 (64B; dead since v27, v47
    marker flags live there: +0xe80 baseline ok,
    +0xe84 scan quiet, +0xe88 marking owed at END),
    scratch +0xec0.
    v44 normal-series HUD: +0xed0 last countdown
    published (-1 none, 0 preparing, else seconds),
    +0xed4 settings-prep bracket flag (abort=5 split).
    v45 cal submenu (verified unused before: only +0xec0
    ws / +0xec4 / +0xec8 / +0xecc / +0xed0 / +0xed4 in
    +0xec0..+0xeff, interval descs start +0xf00):
    +0xed8 cached valid_mask&15 | lang<<8 (0 zh-CN /
    1 en, re-read on every open), +0xedc cal count
    override idx (-1 none; set only by
    the cal choice confirm, never frames_idx), choice
    desc +0xee0 (32B, ends +0xeff; 0xed8 is not a Thumb
    modified immediate, 0xee0 is).  Label
    buffers +0x440+idx*64: the NEF-record area, idle-only
    (list opens only when nothing is armed/running; the
    next scan reinitialises the records), four distinct
    buffers because host choice_synth stores all label
    pointers before write_all_slots copies them.
    Log buffer is a tail label after the strings.
    Log helpers preserve r4 (= state) and r5-r9;
    exchange/follow/wait_idle preserve r4-r9.
    """
    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    def mov32(reg, val):
        return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{val >> 16:04x}\n")

    input_register = int(man["symbols"]["input_register"], 16)
    choice_open = int(man["menu_host"]["choice_open"], 16)
    hud_show = int(man["hud"]["show"], 16)
    hud_clear = int(man["hud"]["clear"], 16)
    cfg_path = (b"A:\\Z6\\PIXEL.CFG\0").ljust(16, b"\0")
    # v21 value strings (ASCII, 8B stride): frames by idx,
    # delay by CFG code (0/1/2/3 = 7/10/3/5 s).
    frames_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                           for t in ("4", "8", "16", "32"))
    delay_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                          for t in ("7s", "10s", "3s", "5s"))
    # Choice labels UTF-16 fixed width, marker on the
    # committed value; list order 4/8/16/32 and 3/5/7/10 s.
    # 8B stride: "*32" UTF-16 = 6B + NUL, exactly fits.
    frames_labels = b"".join(
        (m + t).encode("utf-16-le").ljust(8, b"\0")
        for t in ("4", "8", "16", "32") for m in ("*", " "))
    delay_labels = b"".join(
        (m + t).encode("utf-16-le").ljust(12, b"\0")
        for t in ("3s", "5s", "7s", "10s") for m in ("*", " "))
    # v30 interval: idx = list order 0/1/2/5 s directly.
    interval_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                             for t in ("0s", "1s", "2s", "5s"))
    interval_labels = b"".join(
        (m + t).encode("utf-16-le").ljust(12, b"\0")
        for t in ("0s", "1s", "2s", "5s") for m in ("*", " "))
    cal_ui_strs = b"".join(
        (t.encode() + b"\0").ljust(8, b"\0")
        for t in ("R1", "R2", "R3", "R4", "R5", "R6",
                  "A1", "A2", "A3", "A4", "A5", "A6",
                  "DRIFT", "REG", "NOCONV", "SCAN",
                  "ABORT", "SAVE", "OK"))
    # v45 cal-choice label suffixes, order zh cal / zh
    # not / en cal / en not; the label fn prepends the
    # count digits (pix_frames_strs) into a per-row
    # buffer.  Longest row "32 shots: Not calibrated"
    # = 24 units, the English slot limit.
    cal_suffixes = (" 张 已标定", " 张 未标定",
                    " shots: Calibrated",
                    " shots: Not calibrated")
    for _t in cal_suffixes[:2]:
        for _ch in _t:
            assert ord(_ch) in _FONT2_EXT, ("cal glyph", _t)
    for _t in cal_suffixes[2:]:
        assert all(0x20 <= ord(c) < 0x7F for c in _t)
        assert 2 + len(_t) <= 24, _t
    cal_suffix_blob, cal_suffix_offs = b"", []
    for _t in cal_suffixes:
        cal_suffix_offs.append(len(cal_suffix_blob))
        cal_suffix_blob += _t.encode("utf-16-le") + b"\0\0"
    assert max(cal_suffix_offs) < 128
    # v42 HUD calibration texts, Z7II wording ({zh,en}
    # tables; index = prepare 0, shooting 1..6,
    # analysing 7..12, saving 13, saved 14,
    # capture-failed 15, RAW-unreliable 16,
    # not-converged 17, save-failed 18, canceled 19).
    # Denominator 6: our 6-round discipline (Z7II: 4).
    # v44 normal-series texts 20..32 (OUR addition: the
    # Z7II normal series deliberately shows no banner):
    # ready 20, countdown template 21, preparing 22,
    # shooting template 23, complete 24, canceled 25,
    # arm timeout 26, wait timeout 27, not stable 28,
    # bracketing 29, settings 30, failed 31, could-not-
    # start 32.  Variable-size tables + a u16 offset
    # table (v44: the 96B stride did not fit the 64K
    # slot; offsets need no relocs, unlike a pointer
    # table the ABS32 heuristic would miss).  v47 adds
    # 33 writing markers (v49: unused, kept for the
    # indices) / 34 not marked.  Template
    # digits are patched in place before each publish
    # (the HUD host copies the text at publish); a
    # missing tens digit is a space, never a leading
    # zero.  Digit field units, asserted below:
    # countdown zh 0 / en 12, shooting zh 4+9 / en 9+14.
    hud_texts = (
        [("准备自动标定", "Preparing calibration")]
        + [(f"标定 {n}/6 拍摄中", f"Cal. {n}/6 Shooting")
           for n in range(1, 7)]
        + [(f"标定 {n}/6 分析中", f"Cal. {n}/6 Analyzing")
           for n in range(1, 7)]
        + [("正在写入标定记录", "Saving calibration log"),
           ("网格标定已保存", "Grid calibration saved"),
           ("标定拍摄失败", "Calibration capture failed"),
           ("RAW 配准可信度不足", "RAW alignment unreliable"),
           ("多轮标定未通过", "Grid did not converge"),
           ("标定保存失败", "Calibration save failed"),
           ("标定已取消", "Calibration canceled"),
           ("已就绪 按快门开始", "Ready: press shutter"),
           ("00 秒后开始拍摄", "Shooting in 00 s"),
           ("正在准备拍摄", "Preparing"),
           ("拍摄中 00 / 00", "Shooting 00 / 00"),
           ("像素变化拍摄完成", "Pixel shift complete"),
           ("像素变化拍摄已取消", "Pixel shift canceled"),
           ("已超时 请重新开启", "Timed out: re-enable"),
           ("等待超时 未拍摄", "Wait timed out: no shots"),
           ("相机未稳定 请固定相机", "Not stable: secure camera"),
           ("包围曝光开启 未拍摄", "Bracketing is on"),
           ("设置不允许 未拍摄", "Settings prevent it"),
           ("像素变化拍摄失败", "Pixel shift failed"),
           ("无法开始拍摄", "Could not start"),
           ("正在写入标记", "Writing markers"),
           ("未写入标记 照片完好", "Not marked: photos OK")])
    assert len(hud_texts) == 35
    _check_hud_widths(hud_texts)   # v50: auto <= 720, listed
    assert hud_texts[21][0][:2] == "00"
    assert hud_texts[21][1][12:14] == "00"
    assert hud_texts[23][0][4:6] == hud_texts[23][0][9:11] == "00"
    assert hud_texts[23][1][9:11] == hud_texts[23][1][14:16] == "00"
    hud_tables_asm, _offs, _off = "", [], 0
    for _i, _texts in enumerate(hud_texts):
        _t = _hud_table_asm(f"pix_hud_t{_i}", _texts)
        _size = 8 + sum((len(t) + 1) * 2
                        + (-((len(t) + 1) * 2) % 4)
                        for t in _texts)
        # <128 keeps the cn/en words inside the ABS32
        # reloc heuristic window (build_tail)
        assert _size < 128, (_i, _size)
        _offs.append(_off)
        _off += _size
        hud_tables_asm += _t
    assert _off < 65536
    hud_tables_asm += ("    .balign 4\npix_hud_offs:\n"
                       "    .hword "
                       + ", ".join(str(o) for o in _offs)
                       + "\n    .balign 4\n")
    cal_blob_asm = "\n".join(
        "    .byte " + ", ".join(str(b) for b in CAL_BLOB[i:i + 16])
        for i in range(0, len(CAL_BLOB), 16))
    return f"""
value_fn:
    ldr r0, [r0, #0xc]
    cmp r0, #0
    beq.w pix_value_off
    adr.w r0, on_str
    bx lr
pix_value_off:
    adr.w r0, off_str
    bx lr
summary_fn:
    movs r0, #0
    bx lr
off_str:
""" + _ascii_asm("OFF") + "\non_str:\n" + _ascii_asm("ON") + f"""
pix_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
pix_frames_strs:
    .byte {", ".join(str(b) for b in frames_strs)}
pix_delay_strs:
    .byte {", ".join(str(b) for b in delay_strs)}
pix_frames_labels:
    .byte {", ".join(str(b) for b in frames_labels)}
pix_delay_labels:
    .byte {", ".join(str(b) for b in delay_labels)}
pix_interval_strs:
    .byte {", ".join(str(b) for b in interval_strs)}
pix_interval_labels:
    .byte {", ".join(str(b) for b in interval_labels)}
pix_cal_ui_strs:
    .byte {", ".join(str(b) for b in cal_ui_strs)}
pix_frames_count:
    .byte 4, 8, 16, 32
pix_frames_off:
    .byte 0, 8, 24, 56
pix_delay_secs:
    .byte 7, 10, 3, 5
pix_interval_secs:
    .byte 0, 1, 2, 5
pix_cal_suffix_offs:
    .byte {", ".join(str(b) for b in cal_suffix_offs)}
    .balign 4
pix_cal_suffixes:
    .byte {", ".join(str(b) for b in cal_suffix_blob)}
    .balign 4
""" + _label_table_asm("pix_switch_label_str", LABELS["switch"]) + _label_table_asm("pix_frames_label_str", LABELS["frames"]) + _label_table_asm("pix_delay_label_str", LABELS["delay"]) + _label_table_asm("pix_cal_label_str", LABELS["cal"]) + _label_table_asm("pix_interval_label_str", LABELS["interval"]) + f"""
action_fn:
    @ OFF->ON only ARMS (STEP3 ret=30 fix): firing from
    @ the menu is refused by the stock release API, so
    @ the series starts from the timer callback after
    @ exit-to-live-view + one eaten full press (strict)
    @ + release + 500 ms shutter-free + shooting/ready;
    @ the timer cb then only signals the worker task
    @ (created here at arm), which runs the series.
    @ ON->OFF disarms.  Re-entry while
    @ the series runs is ignored.  After a series (or
    @ timeout/cancel) the switch auto-returns to OFF.
    @ v10: INIT forces OFF + CFG 0, so there is no
    @ boot-ON trap and no press-to-arm special case;
    @ OFF->ON arms in RAM only (NO config write -- a
    @ persisted 1 was what kept the row ON across
    @ boots), ON->OFF persists 0 (disarm writes 0 too).
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x24]
    cmp r0, #0
    bne.w pix_action_done
    ldr r0, [r4, #0xc]
    cmp r0, #0
    bne.w pix_action_toggle_off
    movs r0, #1
    str r0, [r4, #0xc]
    movs r0, #0
    str r0, [r4, #0x320]
    str r0, [r4, #0x324]
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    b.w pix_action_arm
pix_action_toggle_off:
    movs r0, #0
    str r0, [r4, #0xc]
    str r0, [r4, #0x320]
    str r0, [r4, #0x324]
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl pix_config_write
    b.w pix_action_off
pix_action_arm:
    ldr r0, [r4, #0x200]
    cmp r0, #0
    beq.w pix_action_reg_fail
    bl pix_disp_install
    cmp r0, #0
    bne.w pix_action_arm_ok
    b.w pix_action_arm_fail
pix_action_reg_fail:
    @ v20: distinguish register failure in the log
    movs r0, #7
    str r0, [r4, #0x21c]
pix_action_arm_fail:
    @ input handler not registered, or dispatcher slot/
    @ native/table validation mismatch (v19): eating
    @ impossible, fail closed (no stock-frame series)
    @ abort=15; ARM-abort log carries disp=.
    movs r0, #15
    bl pix_disarm_log
    b.w pix_action_done
pix_action_arm_ok:
    @ v21: snapshot frames/delay for this series; later
    @ choice sets are ignored while armed/running anyway.
    bl pix_snapshot_settings
    @ arm: phase 1, deadline now+120 s, ensure worker,
    @ start poll timer.  Reset every diagnostic field +
    @ the accumulated log here and nowhere else (worker
    @ client/pending at +0x1f4/+0x1f8 are NOT reset: the
    @ client persists, pending is 0 whenever running is 0):
    @ disarm/series append to the log.
    movs r0, #1
    str r0, [r4, #0x1a8]
    movs r0, #0
    str r0, [r4, #0x1b0]
    str r0, [r4, #0x1b4]
    str r0, [r4, #0x1b8]
    str r0, [r4, #0x1bc]
    str r0, [r4, #0x1c0]
    str r0, [r4, #0x1c4]
    str r0, [r4, #0x1c8]
    str r0, [r4, #0x1cc]
    str r0, [r4, #0x1d0]
    str r0, [r4, #0x1d4]
    str r0, [r4, #0x1d8]
    str r0, [r4, #0x1dc]
    str r0, [r4, #0x1e0]
    str r0, [r4, #0x1e4]
    str r0, [r4, #0x1e8]
    str r0, [r4, #0x1ec]
    str r0, [r4, #0x1f0]
    str r0, [r4, #0x1fc]
    str r0, [r4, #0x158]
    str r0, [r4, #0x15c]
    movs r0, #0
    str r0, [r4, #0x1a4]
    str r0, [r4, #0x204]
    str r0, [r4, #0x208]
    str r0, [r4, #0x20c]
    str r0, [r4, #0x210]
    str r0, [r4, #0x214]
    str r0, [r4, #0x30]
    str r0, [r4, #0x328]
    bl pix_now_ms
    movw r1, #0xd4c0
    movt r1, #0x1
    adds r0, r0, r1
    str r0, [r4, #0x1ac]
    bl pix_sound_suppress
    bl pix_ensure_worker
    cmp r0, #0
    bne.w pix_action_worker_fail
    bl pix_timer_start
    cmp r0, #0
    beq.w pix_action_timer_busy
    @ arm success only: first timer cb exits the menu
    movs r0, #1
    str r0, [r4, #0x1fc]
    bl pix_arm_log
    @ v44: normal arm ready banner, resident (timeout
    @ 0) until the countdown / a result replaces it;
    @ the host hides it in the menu and re-renders it
    @ on the first commit after the menu auto-exit.
    @ Calibration arms publish nothing here (gate in
    @ pix_hud_norm), exactly as before.
    movs r0, #20
    movs r1, #0
    bl pix_hud_norm
    b.w pix_action_done
pix_action_timer_busy:
    @ timer slot busy (not ours): fail closed, back OFF
    movs r0, #9
    bl pix_disarm_log
    b.w pix_action_done
pix_action_worker_fail:
    @ worker creation failed: fail closed, back OFF, no
    @ timer started, sound restored by disarm (abort=14).
    @ Next arm retries creation (client unpublished).
    movs r0, #14
    bl pix_disarm_log
    b.w pix_action_done
pix_action_off:
    ldr r0, [r4, #0x1a8]
    cmp r0, #0
    beq.w pix_action_done
    movs r0, #13
    bl pix_disarm_log
pix_action_done:
    movs r0, #0
    pop.w {{r4, pc}}
pix_cal_value_fn:
    @ v38 cal row value (ASCII slot): while armed/running
    @ R<n> shooting / A<n> analysing round n (ON before
    @ round 1); after the run the result stays until the
    @ next cal arm: OK / DRIFT / REG / NOCONV / SCAN /
    @ ABORT (ui code +0x2f8, cal_core.h).  OFF otherwise.
    ldr r1, [r0, #0x2f8]
    ldr r2, [r0, #0x320]
    cmp r2, #0
    bne.w pix_cal_value_armed
    movw r2, #1000
    cmp r1, r2
    beq.w pix_cal_value_ok
    movw r2, #2001
    cmp r1, r2
    blo.w pix_cal_value_off
    movw r2, #2006
    cmp r1, r2
    bhi.w pix_cal_value_off
    subw r1, r1, #2001
    adr.w r0, pix_cal_ui_strs
    adds r0, #96
    add.w r0, r0, r1, lsl #3
    bx lr
pix_cal_value_ok:
    adr.w r0, pix_cal_ui_strs
    adds r0, #144
    bx lr
pix_cal_value_armed:
    cmp r1, #1
    blo.w pix_cal_value_on
    cmp r1, #6
    bls.w pix_cal_value_round
    cmp r1, #101
    blo.w pix_cal_value_on
    cmp r1, #106
    bhi.w pix_cal_value_on
    subs r1, r1, #101
    adr.w r0, pix_cal_ui_strs
    adds r0, #48
    add.w r0, r0, r1, lsl #3
    bx lr
pix_cal_value_round:
    subs r1, r1, #1
    adr.w r0, pix_cal_ui_strs
    add.w r0, r0, r1, lsl #3
    bx lr
pix_cal_value_on:
    adr.w r0, on_str
    bx lr
pix_cal_value_off:
    adr.w r0, off_str
    bx lr
pix_cal_action_fn:
    @ v45: idle click opens the calibration choice page
    @ (one row per count, calibrated or not); confirm
    @ there arms that count (pix_cal_set_fn).  Busy
    @ semantics exactly as v27-v44: running ignored, a
    @ cal arm click disarms via the switch OFF path (no
    @ list), a normal arm / any active phase ignored --
    @ the table is read ONLY idle, because cal_prepare
    @ rewrites the cal workspace.  The previous result
    @ code (+0x2f8) is NOT cleared on open, only on arm.
    @ Preserves r5/r6 for row_dispatch (cal_prepare
    @ preserves r4-r9, stock getter / choice_open are
    @ callee-saved clean).
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x24]
    cmp r0, #0
    bne.w pix_cal_action_done
    ldr r0, [r4, #0x320]
    cmp r0, #0
    bne.w pix_action_toggle_off
    ldr r0, [r4, #0xc]
    cmp r0, #0
    bne.w pix_cal_action_done
    ldr r0, [r4, #0x1a8]
    cmp r0, #0
    bne.w pix_cal_action_done
    @ re-read PIXELCAL.DAT every open (idx0/count4/
    @ snap_cal0; table_load fills valid_mask for ALL
    @ counts, extension included, bad ext/CRC rejected
    @ there exactly as at arm).  Alloc failure: no list.
    movs r0, #0
    movs r1, #4
    movs r2, #0
    movs r3, #0
    bl pix_cal_prepare
    cmp r0, #0
    beq.w pix_cal_action_done
    ldr r0, [r4, #0xec0]
    ldr r0, [r0, #292]
    and.w r0, r0, #15
    str r0, [r4, #0xed8]
    @ labels do not go through the host language table
    @ (choice labels are raw UTF-16): cache zh-CN iff
    @ getter(0x1100)==26, every other language English,
    @ the host policy.  label_fn then does no I/O.
    movw r0, #0x1100
{call('r3', PIXEL_GET)}    cmp r0, #26
    beq.w pix_cal_open
    ldr r0, [r4, #0xed8]
    add.w r0, r0, #256
    str r0, [r4, #0xed8]
pix_cal_open:
    movs r0, #-1
    str r0, [r4, #0xedc]
    add.w r0, r4, #0xee0
{call('r3', choice_open)}pix_cal_action_done:
    movs r0, #0
    pop.w {{r4, pc}}
pix_cal_label_fn:
    @ r0 = ctx, r1 = idx -> UTF-16 "<n> ..." generated
    @ into THIS row's own 64B idle buffer (+0x440+idx*64,
    @ NEF records; host synth stores every pointer before
    @ writing slots, so one shared buffer would alias all
    @ rows to the last).  Cached mask/lang only, no I/O.
    @ Preserves r4-r7 (synth keeps host state/window in
    @ r4-r7 across the call).
    cmp r1, #3
    bls.w pix_clab_ok
    movs r1, #0
pix_clab_ok:
    push.w {{r4, r5, r6}}
    mov r4, r0
    mov r5, r1
    add.w r6, r4, #0x440
    add r6, r6, r5, lsl #6
    mov r0, r6
    adr.w r2, pix_frames_strs
    add r2, r2, r5, lsl #3
pix_clab_digits:
    ldrb r3, [r2], #1
    cmp r3, #0
    beq.w pix_clab_suffix
    strh r3, [r0], #2
    b.w pix_clab_digits
pix_clab_suffix:
    ldr r2, [r4, #0xed8]
    lsr r1, r2, #7
    movs r3, #1
    lsl r3, r3, r5
    tst r2, r3
    bne.w pix_clab_have
    adds r1, #1
pix_clab_have:
    adr.w r2, pix_cal_suffix_offs
    ldrb r2, [r2, r1]
    adr.w r3, pix_cal_suffixes
    adds r2, r2, r3
pix_clab_copy:
    ldrh r3, [r2], #2
    strh r3, [r0], #2
    cmp r3, #0
    bne.w pix_clab_copy
    mov r0, r6
    pop.w {{r4, r5, r6}}
    bx lr
pix_cal_set_fn:
    @ Host choice_confirm still needs r4 (host state) and
    @ r6 (choice state) for the flip back to the subpage
    @ AFTER set_fn returns (menu_host.py choice_confirm /
    @ choice_flip), and the arm chain was never proven
    @ r6-clean: this wrapper saves r5-r7 around a
    @ callable inner (pix_action_arm exits through
    @ pix_action_done's pop {{r4, pc}}, so the inner keeps
    @ the exact action stack shape).  r4 is saved there.
    push.w {{r5, r6, r7, lr}}
    bl pix_cal_set_inner
    pop.w {{r5, r6, r7, pc}}
pix_cal_set_inner:
    @ Confirm = arm calibration for the picked count,
    @ through the exact switch arm path (dispatcher
    @ validation, worker, 25 ms timer whose first cb
    @ exits the menu).  Busy re-checked: anything armed/
    @ running by confirm time ignores the pick.  The
    @ count goes in the +0xedc override, NEVER
    @ frames_idx -- the finish config write would
    @ otherwise silently change the user's setting.
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w pix_cal_set_done
    push.w {{r1}}
    bl pix_choice_busy
    pop.w {{r1}}
    cmp r0, #0
    bne.w pix_cal_set_done
    str r1, [r4, #0xedc]
    movs r0, #1
    str r0, [r4, #0x320]
    str r0, [r4, #0xc]
    movs r0, #0
    str r0, [r4, #0x2f8]
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    b.w pix_action_arm
pix_cal_set_done:
    movs r0, #0
    pop.w {{r4, pc}}
pix_frames_value_fn:
    ldr r0, [r0, #0x238]
    cmp r0, #3
    bls.w pix_fval_ok
    movs r0, #0
pix_fval_ok:
    adr.w r1, pix_frames_strs
    add.w r0, r1, r0, lsl #3
    bx lr
pix_delay_value_fn:
    ldr r0, [r0, #0x23c]
    and.w r0, r0, #3
    adr.w r1, pix_delay_strs
    add.w r0, r1, r0, lsl #3
    bx lr
pix_frames_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0x2a0
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
pix_delay_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0x2c0
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
pix_interval_value_fn:
    ldr r0, [r0, #0x2f0]
    and.w r0, r0, #3
    adr.w r1, pix_interval_strs
    add.w r0, r1, r0, lsl #3
    bx lr
pix_interval_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0xf20
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
pix_frames_count_fn:
    movs r0, #4
    bx lr
pix_frames_current_fn:
    ldr r0, [r0, #0x238]
    cmp r0, #3
    bls.w pix_fcur_ok
    movs r0, #0
pix_fcur_ok:
    bx lr
pix_frames_label_fn:
    @ r0 = ctx, r1 = idx -> UTF-16, marker on committed
    ldr r2, [r0, #0x238]
    cmp r2, #3
    bls.w pix_flab_ok
    movs r2, #0
pix_flab_ok:
    cmp r1, #3
    bls.w pix_flab_idx
    movs r1, #0
pix_flab_idx:
    adds r1, r1, r1
    cmp r2, r1, lsr #1
    beq.w pix_flab_ptr
    adds r1, #1
pix_flab_ptr:
    adr.w r0, pix_frames_labels
    add.w r0, r0, r1, lsl #3
    bx lr
pix_delay_count_fn:
    movs r0, #4
    bx lr
pix_delay_current_fn:
    @ list idx = code ^ 2 (3/5/7/10 s; code 0 = 7 s)
    ldr r0, [r0, #0x23c]
    and.w r0, r0, #3
    eor.w r0, r0, #2
    bx lr
pix_delay_label_fn:
    ldr r2, [r0, #0x23c]
    and.w r2, r2, #3
    eor.w r2, r2, #2
    cmp r1, #3
    bls.w pix_dlab_idx
    movs r1, #0
pix_dlab_idx:
    adds r1, r1, r1
    cmp r2, r1, lsr #1
    beq.w pix_dlab_ptr
    adds r1, #1
pix_dlab_ptr:
    adr.w r0, pix_delay_labels
    movs r2, #12
    mul r1, r1, r2
    adds r0, r0, r1
    bx lr
pix_interval_count_fn:
    movs r0, #4
    bx lr
pix_interval_current_fn:
    ldr r0, [r0, #0x2f0]
    and.w r0, r0, #3
    bx lr
pix_interval_label_fn:
    ldr r2, [r0, #0x2f0]
    and.w r2, r2, #3
    cmp r1, #3
    bls.w pix_ilab_idx
    movs r1, #0
pix_ilab_idx:
    adds r1, r1, r1
    cmp r2, r1, lsr #1
    beq.w pix_ilab_ptr
    adds r1, #1
pix_ilab_ptr:
    adr.w r0, pix_interval_labels
    movs r2, #12
    mul r1, r1, r2
    adds r0, r0, r1
    bx lr
pix_choice_preview_fn:
    @ no live effect to preview; set on OK only, so the
    @ back-key re-preview of the original is also a no-op.
    movs r0, #0
    bx lr
pix_choice_busy:
    @ r4 = state -> r0 1 if armed/running (choice set
    @ ignored then; the arm snapshot governs the series)
    ldr r0, [r4, #0xc]
    cmp r0, #0
    bne.w pix_busy_yes
    ldr r0, [r4, #0x24]
    cmp r0, #0
    bne.w pix_busy_yes
    ldr r0, [r4, #0x1a8]
    cmp r0, #0
    bne.w pix_busy_yes
    movs r0, #0
    bx lr
pix_busy_yes:
    movs r0, #1
    bx lr
pix_frames_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w pix_fset_done
    push.w {{r1}}
    bl pix_choice_busy
    pop.w {{r1}}
    cmp r0, #0
    bne.w pix_fset_done
    str r1, [r4, #0x238]
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl pix_config_write
pix_fset_done:
    movs r0, #0
    pop.w {{r4, pc}}
pix_delay_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w pix_dset_done
    push.w {{r1}}
    bl pix_choice_busy
    pop.w {{r1}}
    cmp r0, #0
    bne.w pix_dset_done
    eor.w r1, r1, #2
    str r1, [r4, #0x23c]
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl pix_config_write
pix_dset_done:
    movs r0, #0
    pop.w {{r4, pc}}
pix_interval_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #3
    bhi.w pix_iset_done
    push.w {{r1}}
    bl pix_choice_busy
    pop.w {{r1}}
    cmp r0, #0
    bne.w pix_iset_done
    str r1, [r4, #0x2f0]
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    bl pix_config_write
pix_iset_done:
    movs r0, #0
    pop.w {{r4, pc}}
pix_snapshot_settings:
    @ v28 arm snapshot: selected count for both normal
    @ and calibration (cal shoots count+1 per round);
    @ C cal_prepare loads PIXELCAL.DAT and fills ws
    @ cur_pos from the saved table for this count or
    @ defaults.  Alloc failure: normal falls back to
    @ static positions, cal fails closed (frames=0,
    @ worker refuses to shoot).  Preserves r4.
    push.w {{r5, r6, r7, lr}}
    ldr r5, [r4, #0x238]
    @ v45: a calibration arm from the submenu uses the
    @ picked count (+0xedc, -1 = none), not frames_idx;
    @ normal arms and any stale/invalid override keep
    @ the configured count.
    ldr r0, [r4, #0x320]
    cmp r0, #0
    beq.w pix_snap_f_chk
    ldr r0, [r4, #0xedc]
    cmp r0, #3
    bhi.w pix_snap_f_chk
    mov r5, r0
pix_snap_f_chk:
    cmp r5, #3
    bls.w pix_snap_f_ok
    movs r5, #0
pix_snap_f_ok:
    adr.w r0, pix_frames_count
    ldrb r6, [r0, r5]
    adr.w r0, pix_frames_off
    ldrb r7, [r0, r5]
    str r7, [r4, #0x2e8]
    ldr r0, [r4, #0x320]
    cmp r0, #0
    beq.w pix_snap_cal0
    movs r0, #1
pix_snap_cal0:
    str r0, [r4, #0x324]
    ldr r0, [r4, #0x23c]
    and.w r0, r0, #3
    adr.w r1, pix_delay_secs
    ldrb r0, [r1, r0]
    str r0, [r4, #0x2e4]
    movw r1, #1000
    mul r0, r0, r1
    str r0, [r4, #0x2ec]
    @ v30 interval snapshot; calibration forces 0 so
    @ cal round timing is unchanged from v28/v29.
    ldr r0, [r4, #0x324]
    cmp r0, #0
    bne.w pix_snap_int0
    ldr r0, [r4, #0x2f0]
    and.w r0, r0, #3
    adr.w r1, pix_interval_secs
    ldrb r0, [r1, r0]
    b.w pix_snap_int
pix_snap_int0:
    movs r0, #0
pix_snap_int:
    str r0, [r4, #0x2f4]
    mov r0, r5
    mov r1, r6
    mov r2, r7
    ldr r3, [r4, #0x324]
    bl pix_cal_prepare
    cmp r0, #0
    bne.w pix_snap_frames
    ldr r0, [r4, #0x324]
    cmp r0, #0
    beq.w pix_snap_fallback
    movs r0, #3
    str r0, [r4, #0x328]
    movs r0, #0
    b.w pix_snap_frames
pix_snap_fallback:
    mov r0, r6
pix_snap_frames:
    str r0, [r4, #0x2e0]
    pop.w {{r5, r6, r7, pc}}
pix_cb:
    @ BodyVR completion: r0 = event, r1 = result ptr
    @ (result[0] = status).  Runs in the BodyVR task
    @ context: only records into package state + flag.
    push.w {{r4, lr}}
    adr.w r4, pix_cb_state_lit
    ldr r4, [r4, #4]
    str r0, [r4, #0x1c]
    cmp r1, #0
    beq.w pix_cb_flag
    ldrb r0, [r1]
    str r0, [r4, #0x20]
pix_cb_flag:
    dmb sy
    movs r0, #1
    str r0, [r4, #0x18]
    pop.w {{r4, pc}}
pix_d2_cb:
    @ D2 restore completion: r0 = event (stock contract
    @ not fully proven; record only, never dereference).
    @ Late calls after disarm record the event but do
    @ not set the flag.
    push.w {{r4, lr}}
    adr.w r4, pix_cb_state_lit
    ldr r4, [r4, #4]
    str r0, [r4, #0x38]
    ldr r0, [r4, #0x3c]
    cmp r0, #0
    beq.w pix_d2_cb_done
    dmb sy
    movs r0, #1
    str r0, [r4, #0x34]
pix_d2_cb_done:
    pop.w {{r4, pc}}
pix_cap_cb:
    push.w {{r4, lr}}
    adr.w r4, pix_cb_state_lit
    ldr r4, [r4, #4]
    str r0, [r4, #0x11c]
    str r1, [r4, #0x120]
    dmb sy
    movs r0, #1
    str r0, [r4, #0x118]
    movs r0, #0
    pop.w {{r4, pc}}
pix_cb_state_lit:
    .word 0x5049584c, state
pix_input_register:
    @ INIT only: slot 1 handler; reg_ok +0x200 = 1/0.
    push.w {{lr}}
    movs r0, #1
    adr.w r1, pix_input_handler
    adds r1, #1
    mov r2, r4
{call('r3', input_register)}    cmp r0, #0
    bne.w pix_reg_fail
    movs r0, #1
    str r0, [r4, #0x200]
    pop.w {{pc}}
pix_reg_fail:
    movs r0, #0
    str r0, [r4, #0x200]
    pop.w {{pc}}
pix_input_handler:
    @ Host contract r0=ctx(state) r1=live report (word0
    @ full bits already masked out by publish) r2=original
    @ word0 -> r0 eaten (publish restores full bits on 0).
    @ Eat only when enabled AND shooting ctx; half bits
    @ never eaten.  Rising edge (prev_full bit1 at +0x1a4,
    @ tracked in every context so a held press cannot
    @ cancel itself): first eaten press latches full_owned
    @ +0x15c and stamps press_ms +0x158 here (WAIT is
    @ >=7000 ms from the full press itself); a later eaten
    @ press while owned sets cancel bit0.  A rising press
    @ while enabled but NOT shooting (menu-exit/review
    @ transition) is not eaten: poison bit2 marks that
    @ press untriggerable until release, miss count +0x204
    @ increments, and if a series was already owned the
    @ cancel bit is set too (a stock frame just fired;
    @ the four must not follow it).  Held level in
    @ shooting ctx still returns eaten (stops burst /
    @ re-latch), even for a poisoned press that transitioned
    @ into shooting while held -- but it never latches
    @ owned.  Clock read only; no log/IO here.
    @ v17/v18/v19 shutter-event contract: r1 = src (0
    @ publisher 0x10205bf8, 1 pair dispatch, 2 event
    @ bus, 3 own input dispatcher, 4 capture gate;
    @ report r1=live ptr), r2 = state 1/0.
    @ Companion merge dispatches full edges directly,
    @ bypassing the report (v16/v17 ordinary frame + 4).
    @ Down eaten iff enabled + shooting ctx; bit3
    @ shutter_eaten (+0x1a4) remembers it so the matching
    @ up is eaten too (even if auto-OFF meanwhile), an
    @ up whose down was not eaten stays stock.  Order in
    @ the merge is setter first, then shutter dispatch, so
    @ prev_full bit1 is normally already set for the same
    @ press: down then only sets bit3 (no double latch /
    @ cancel / miss).  If prev_full is clear the shutter
    @ event arrived first (report path missed): latch /
    @ cancel / poison+miss exactly like a rising report
    @ press.  No-full report clears bits1-2 only, never
    @ bit3 (the up dispatch follows it in the same merge).
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r2
    cmp r1, #4
    beq.w pix_cap_gate
    cmp r1, #3
    bls.w pix_sh_event
    movs r6, #0
    mov.w r2, #0x50000000
    tst.w r5, r2
    beq.w pix_in_no_full
    ldr r0, [r4, #0x1a4]
    tst.w r0, #2
    bne.w pix_in_gates
    orr.w r0, r0, #2
    str r0, [r4, #0x1a4]
    movs r6, #1
pix_in_gates:
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w pix_in_noeat
    bl pix_context
    cmp r0, #1
    bne.w pix_in_miss
    cmp r6, #0
    beq.w pix_in_eaten
    ldr r0, [r4, #0x15c]
    cmp r0, #0
    bne.w pix_in_cancel
    movs r0, #1
    str r0, [r4, #0x15c]
    bl pix_now_ms
    str r0, [r4, #0x158]
    dmb sy
    b.w pix_in_eaten
pix_in_cancel:
    ldr r0, [r4, #0x1a4]
    orr.w r0, r0, #1
    str r0, [r4, #0x1a4]
    dmb sy
pix_in_eaten:
    movs r0, #1
    pop.w {{r4, r5, r6, pc}}
pix_in_miss:
    cmp r6, #0
    beq.w pix_in_noeat
    ldr r0, [r4, #0x1a4]
    orr.w r0, r0, #4
    ldr r1, [r4, #0x15c]
    cmp r1, #0
    beq.w pix_in_miss_store
    orr.w r0, r0, #1
pix_in_miss_store:
    str r0, [r4, #0x1a4]
    ldr r0, [r4, #0x204]
    adds r0, #1
    str r0, [r4, #0x204]
    dmb sy
    b.w pix_in_noeat
pix_in_no_full:
    ldr r0, [r4, #0x1a4]
    bic.w r0, r0, #6
    str r0, [r4, #0x1a4]
pix_in_noeat:
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
pix_sh_event:
    @ v18/v19 counters +0x208: byte src*2 + (down?0:1),
    @ src0..3 = 8 bytes
    mov r6, r1
    add.w r0, r4, #0x208
    add r1, r6, r6
    cmp r5, #0
    bne.w pix_sh_cnt
    adds r1, #1
pix_sh_cnt:
    ldrb r2, [r0, r1]
    adds r2, #1
    strb r2, [r0, r1]
    cmp r5, #0
    beq.w pix_sh_up
    @ duplicate/alternate dispatch of an already-eaten
    @ down (bit3): eat again at any deeper layer
    ldr r0, [r4, #0x1a4]
    tst.w r0, #8
    bne.w pix_in_eaten
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w pix_in_noeat
    bl pix_context
    cmp r0, #1
    bne.w pix_sh_miss
    ldr r0, [r4, #0x1a4]
    tst.w r0, #2
    bne.w pix_sh_eat_only
    orr.w r0, r0, #10
    str r0, [r4, #0x1a4]
    ldr r0, [r4, #0x15c]
    cmp r0, #0
    bne.w pix_in_cancel
    movs r0, #1
    str r0, [r4, #0x15c]
    bl pix_now_ms
    str r0, [r4, #0x158]
    dmb sy
    b.w pix_in_eaten
pix_sh_eat_only:
    orr.w r0, r0, #8
    str r0, [r4, #0x1a4]
    dmb sy
    b.w pix_in_eaten
pix_sh_miss:
    @ ctx flapped after report latched this press
    @ (owned + prev_full): still ours, eat it; report
    @ already counted miss/cancel if it was a 2nd press
    ldr r0, [r4, #0x15c]
    cmp r0, #0
    beq.w pix_sh_miss2
    ldr r0, [r4, #0x1a4]
    tst.w r0, #2
    bne.w pix_sh_eat_only
pix_sh_miss2:
    ldr r0, [r4, #0x1a4]
    tst.w r0, #2
    bne.w pix_in_noeat
    orr.w r0, r0, #6
    ldr r1, [r4, #0x15c]
    cmp r1, #0
    beq.w pix_sh_miss_store
    orr.w r0, r0, #1
pix_sh_miss_store:
    str r0, [r4, #0x1a4]
    ldr r0, [r4, #0x204]
    adds r0, #1
    str r0, [r4, #0x204]
    dmb sy
    b.w pix_in_noeat
pix_sh_up:
    ldr r0, [r4, #0x1a4]
    tst.w r0, #8
    beq.w pix_in_noeat
    bic.w r0, r0, #14
    str r0, [r4, #0x1a4]
    dmb sy
    b.w pix_in_eaten
pix_cap_gate:
    @ v19 capture-request backstop: firmware cap_wrap
    @ (hook 0x101eedb4) asks src=4 state=1.  Eaten ->
    @ API returns 30.  Gate only while armed/owned and
    @ not our own release call (own_capture +0x214 set
    @ around pix_capture's release call only, so the
    @ own 4 frames pass and foreign requests during
    @ the series wait are refused + counted capgate=).
    ldr r0, [r4, #0x214]
    cmp r0, #0
    bne.w pix_in_noeat
    ldr r0, [r4, #0xc]
    cmp r0, #0
    bne.w pix_cap_gate_hit
    ldr r0, [r4, #0x15c]
    cmp r0, #0
    beq.w pix_in_noeat
pix_cap_gate_hit:
    ldr r0, [r4, #0x210]
    adds r0, #1
    str r0, [r4, #0x210]
    dmb sy
    b.w pix_in_eaten
pix_disp_install:
    @ v19/v20: validate + swap the RAM input-dispatcher
    @ slot.  -> r0 1 ok (installed or already ours) /
    @ 0 mismatch (fail closed, slot untouched, disp_ok
    @ +0x218 = 0).  Preserves r4-r9.  Snapshots the
    @ actual slot/signature/table[0..3] into state
    @ +0x220..+0x234 and the subreason into +0x21c
    @ (0 ok, 1 slot, 2 signature, 3..6 table idx0..3)
    @ for the ARM / ARM-abort log lines.  Checks, in
    @ order: slot holds native 0x1005f757 or our
    @ dispatcher, *(native-1) == 0x41f0e92d, and each
    @ table[0..3] entry is 0 or the exact half-down/
    @ full-down/full-up/half-up callback.  Zero means
    @ "not yet registered": stock writes idx0..3 only
    @ from the switch-edge handler 0x10060a38 on the
    @ matching shutter edge (never at boot, never
    @ cleared), so a menu toggle before any shutter
    @ press since boot legitimately sees zeros (v19
    @ exact-match failed closed there -- real camera
    @ abort=15 disp=0).  The registrar writes the entry
    @ before signalling its bit, and pix_dispatcher
    @ re-checks table[1]/[2] at call time before
    @ eating, so a zero here cannot be called or eaten
    @ under a wrong identity.  Nonzero foreign = bad.
    push.w {{r5, r6, lr}}
{mov32('r5', PIXEL_DISP_SLOT)}    ldr r0, [r5]
    str r0, [r4, #0x220]
{mov32('r6', PIXEL_DISP_NATIVE - 1)}    ldr r0, [r6]
    str r0, [r4, #0x224]
{mov32('r6', PIXEL_DISP_TABLE)}    ldr r0, [r6]
    str r0, [r4, #0x228]
    ldr r0, [r6, #4]
    str r0, [r4, #0x22c]
    ldr r0, [r6, #8]
    str r0, [r4, #0x230]
    ldr r0, [r6, #12]
    str r0, [r4, #0x234]
    ldr r0, [r4, #0x220]
    adr.w r1, pix_dispatcher
    adds r1, #1
    cmp r0, r1
    beq.w pix_disp_sig
{mov32('r1', PIXEL_DISP_NATIVE)}    cmp r0, r1
    beq.w pix_disp_sig
    movs r0, #1
    b.w pix_disp_bad
pix_disp_sig:
    ldr r0, [r4, #0x224]
{mov32('r1', PIXEL_DISP_SIG)}    cmp r0, r1
    beq.w pix_disp_tab0
    movs r0, #2
    b.w pix_disp_bad
pix_disp_tab0:
    ldr r0, [r4, #0x228]
    cmp r0, #0
    beq.w pix_disp_tab1
{mov32('r1', PIXEL_DISP_CBS[0])}    cmp r0, r1
    beq.w pix_disp_tab1
    movs r0, #3
    b.w pix_disp_bad
pix_disp_tab1:
    ldr r0, [r4, #0x22c]
    cmp r0, #0
    beq.w pix_disp_tab2
{mov32('r1', PIXEL_DISP_CBS[1])}    cmp r0, r1
    beq.w pix_disp_tab2
    movs r0, #4
    b.w pix_disp_bad
pix_disp_tab2:
    ldr r0, [r4, #0x230]
    cmp r0, #0
    beq.w pix_disp_tab3
{mov32('r1', PIXEL_DISP_CBS[2])}    cmp r0, r1
    beq.w pix_disp_tab3
    movs r0, #5
    b.w pix_disp_bad
pix_disp_tab3:
    ldr r0, [r4, #0x234]
    cmp r0, #0
    beq.w pix_disp_swap
{mov32('r1', PIXEL_DISP_CBS[3])}    cmp r0, r1
    beq.w pix_disp_swap
    movs r0, #6
    b.w pix_disp_bad
pix_disp_swap:
    adr.w r0, pix_dispatcher
    adds r0, #1
    str r0, [r5]
    dmb sy
    movs r0, #0
    str r0, [r4, #0x21c]
    movs r0, #1
    str r0, [r4, #0x218]
    pop.w {{r5, r6, pc}}
pix_disp_bad:
    @ r0 = subreason (1..6)
    str r0, [r4, #0x21c]
    movs r0, #0
    str r0, [r4, #0x218]
    pop.w {{r5, r6, pc}}
pix_dispatcher:
    @ v19 own input dispatcher (event task entry slot
    @ 0xc2376d34): r0 = edge flag bitmask.  Bits 0..13
    @ singly ascending (native order): full-down (bit1,
    @ table[1]==0x10062a57) / full-up (bit2, table[2]==
    @ 0x10060a0d) asked src=3 and eaten when the handler
    @ eats (armed+shooting down latches full_owned,
    @ paired up eaten via bit3); half edges and every
    @ other bit forwarded singly to native, so native
    @ calls table[bit] exactly as stock.  Bits >=14
    @ wholesale to native (bit14 = CapQueue drain).
    @ Table mismatch at call time forwards (capgate is
    @ the backstop).  Runs in the event task context.
    push.w {{r4, r5, r6, r7, lr}}
    mov r4, r0
    movs r5, #0
    adr.w r6, pix_disp_state_lit
    ldr r6, [r6, #4]
pix_disp_loop:
    cmp r5, #14
    bhs.w pix_disp_high
    movs r0, #1
    lsl r0, r0, r5
    tst.w r4, r0
    beq.w pix_disp_next
    cmp r5, #1
    beq.w pix_disp_full_down
    cmp r5, #2
    beq.w pix_disp_full_up
pix_disp_forward:
    movs r0, #1
    lsl r0, r0, r5
{mov32('r3', PIXEL_DISP_NATIVE)}    blx r3
    b.w pix_disp_next
pix_disp_full_down:
{mov32('r3', PIXEL_DISP_TABLE)}    ldr r0, [r3, #4]
{mov32('r3', PIXEL_DISP_CBS[1])}    cmp r0, r3
    bne.w pix_disp_forward
    movs r7, #1
    b.w pix_disp_ask
pix_disp_full_up:
{mov32('r3', PIXEL_DISP_TABLE)}    ldr r0, [r3, #8]
{mov32('r3', PIXEL_DISP_CBS[2])}    cmp r0, r3
    bne.w pix_disp_forward
    movs r7, #0
pix_disp_ask:
    mov r0, r6
    movs r1, #3
    mov r2, r7
    bl pix_input_handler
    cmp r0, #0
    beq.w pix_disp_forward
pix_disp_next:
    adds r5, #1
    b.w pix_disp_loop
pix_disp_high:
    lsrs r0, r4, #14
    lsls r0, r0, #14
    cmp r0, #0
    beq.w pix_disp_done
{mov32('r3', PIXEL_DISP_NATIVE)}    blx r3
pix_disp_done:
    pop.w {{r4, r5, r6, r7, pc}}
pix_disp_state_lit:
    .word 0x5049584c, state
pix_now_ms:
    push.w {{lr}}
    sub sp, #8
    mov r0, sp
{call('r3', CLOCK_NOW)}    ldr r0, [sp, #4]
    add sp, #8
    pop.w {{pc}}
pix_delay:
    @ r0 = ms; loader-proven task delay (w_delay).
    push.w {{lr}}
{call('r3', PIXEL_DELAY)}    pop.w {{pc}}
pix_crc16:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
pix_crc_byte:
    cmp r5, #0
    beq.w pix_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
pix_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w pix_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
pix_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w pix_crc_bit
    b.w pix_crc_byte
pix_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
pix_config_read:
    @ v21 INIT: frames_idx +0x238 / delay code +0x23c /
    @ interval_idx +0x2f0 (v30) from PIXEL.CFG byte5
    @ (frames | delay<<2 | interval<<4); missing/
    @ short/bad magic/bad CRC/byte4>1/frames>3/byte5
    @ bits6-7 set = defaults 4 frames / 7 s / interval
    @ 0 (idx 0, code 0 -- the old byte5=0, and any
    @ pre-v30 byte5 with interval bits zero, decode
    @ the same).
    @ Switch byte4 is validated but never applied: INIT
    @ forces OFF after this and writes back preserving
    @ byte5.  Preserves r4.
    push.w {{r5, r6, r7, lr}}
    sub sp, #32
    movs r0, #0
    str r0, [r4, #0x238]
    str r0, [r4, #0x23c]
    str r0, [r4, #0x2f0]
    adr.w r0, pix_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w pix_cfg_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w pix_cfg_done
    ldr r0, [sp, #16]
    cmp r0, #8
    bne.w pix_cfg_done
    ldr r0, [sp]
    movw r1, #0x365a
    movt r1, #0x5850
    cmp r0, r1
    bne.w pix_cfg_done
    ldrb r6, [sp, #4]
    cmp r6, #1
    bhi.w pix_cfg_done
    ldrb r7, [sp, #5]
    cmp r7, #0x3f
    bhi.w pix_cfg_done
    and.w r0, r7, #3
    cmp r0, #3
    bhi.w pix_cfg_done
    mov r0, sp
    movs r1, #6
    bl pix_crc16
    ldrb r1, [sp, #6]
    lsl r1, r1, #8
    ldrb r2, [sp, #7]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w pix_cfg_done
    and.w r0, r7, #3
    str r0, [r4, #0x238]
    lsr r0, r7, #2
    and.w r0, r0, #3
    str r0, [r4, #0x23c]
    lsr r0, r7, #4
    and.w r0, r0, #3
    str r0, [r4, #0x2f0]
pix_cfg_done:
    add sp, #32
    pop.w {{r5, r6, r7, pc}}
pix_config_write:
    @ persist switch byte4 + settings byte5 (frames_idx
    @ | delay code<<2 | interval_idx<<4) to PIXEL.CFG;
    @ preserves r4,
    @ failure silent (settings still apply this boot).
    push.w {{r5, r6, lr}}
    sub sp, #32
    movw r0, #0x365a
    movt r0, #0x5850
    str r0, [sp]
    ldr r0, [r4, #0xc]
    and.w r0, r0, #1
    strb r0, [sp, #4]
    ldr r0, [r4, #0x238]
    cmp r0, #3
    bls.w pix_cfgw_frames
    movs r0, #0
pix_cfgw_frames:
    ldr r1, [r4, #0x23c]
    and.w r1, r1, #3
    orr.w r0, r0, r1, lsl #2
    ldr r1, [r4, #0x2f0]
    and.w r1, r1, #3
    orr.w r0, r0, r1, lsl #4
    strb r0, [sp, #5]
    mov r0, sp
    movs r1, #6
    bl pix_crc16
    lsr r1, r0, #8
    strb r1, [sp, #6]
    strb r0, [sp, #7]
    adr.w r0, pix_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w pix_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}pix_cfgw_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
pix_log_putc:
    @ r0 = char; appends if room; preserves r4-r9.
    push.w {{r1, r2, r3, lr}}
    ldr r1, [r4, #0x30]
    movw r2, #24584
    cmp r1, r2
    bhs.w pix_putc_done
    adr.w r2, pix_logbuf_lit
    ldr r2, [r2, #4]
    strb r0, [r2, r1]
    adds r1, #1
    str r1, [r4, #0x30]
pix_putc_done:
    pop.w {{r1, r2, r3, pc}}
pix_logbuf_lit:
    .word 0x5049584c, pix_logbuf
pix_log_puts:
    @ r0 = NUL-terminated string; preserves r4-r9.
    push.w {{r5, lr}}
    mov r5, r0
pix_puts_loop:
    ldrb r0, [r5], #1
    cmp r0, #0
    beq.w pix_puts_done
    bl pix_log_putc
    b.w pix_puts_loop
pix_puts_done:
    pop.w {{r5, pc}}
pix_log_hex:
    @ r0 = value, r1 = nibbles (1..8); preserves r4-r9.
    push.w {{r5, r6, r7, lr}}
    mov r5, r0
    mov r6, r1
pix_hex_loop:
    subs r6, #1
    lsl r7, r6, #2
    lsr r0, r5, r7
    and.w r0, r0, #0xf
    cmp r0, #10
    blo.w pix_hex_digit
    adds r0, #0x57
    b.w pix_hex_put
pix_hex_digit:
    adds r0, #0x30
pix_hex_put:
    bl pix_log_putc
    cmp r6, #0
    bne.w pix_hex_loop
    pop.w {{r5, r6, r7, pc}}
pix_log_dec:
    @ r0 = unsigned value; preserves r4-r9.
    push.w {{r5, r6, lr}}
    sub sp, #16
    mov r5, r0
    mov r6, sp
    cmp r5, #0
    bne.w pix_dec_loop
    movs r0, #0x30
    bl pix_log_putc
    b.w pix_dec_done
pix_dec_loop:
    cmp r5, #0
    beq.w pix_dec_flush
    mov r0, r5
    movs r1, #10
""" + _udiv(2, 0, 1) + f"""    movs r1, #10
    mul r1, r2, r1
    subs r1, r5, r1
    adds r1, #0x30
    strb r1, [r6], #1
    mov r5, r2
    b.w pix_dec_loop
pix_dec_flush:
    cmp r6, sp
    beq.w pix_dec_done
    ldrb r0, [r6, #-1]!
    bl pix_log_putc
    b.w pix_dec_flush
pix_dec_done:
    add sp, #16
    pop.w {{r5, r6, pc}}
pix_log_i16:
    @ r0 = signed value (sxth applied); preserves r4-r9.
    push.w {{lr}}
    sxth r0, r0
    cmp r0, #0
    bge.w pix_i16_pos
    push.w {{r0}}
    movs r0, #0x2d
    bl pix_log_putc
    pop.w {{r0}}
    rsbs r0, r0, #0
pix_i16_pos:
    bl pix_log_dec
    pop.w {{pc}}
pix_snapshot:
    @ -> r0 state byte, r1 busy word, r2 cb slot.
    push.w {{r3, lr}}
{mov32('r3', PIXEL_STATE_BYTE)}    ldrb r0, [r3]
{mov32('r3', PIXEL_BUSY)}    ldr r1, [r3]
{mov32('r3', PIXEL_CB_SLOT)}    ldr r2, [r3]
    pop.w {{r3, pc}}
pix_wait_idle:
    @ r0 = max ms -> r0 = 1 idle (state==1, busy!=1,
    @ slot==0) / 0 not idle within bound.  10 ms steps.
    @ Preserves r4-r9.  Never sends anything.
    push.w {{r5, r6, lr}}
    mov r5, r0
    bl pix_now_ms
    mov r6, r0
pix_idle_loop:
    bl pix_snapshot
    cmp r0, #1
    bne.w pix_idle_wait
    cmp r1, #1
    beq.w pix_idle_wait
    cmp r2, #0
    bne.w pix_idle_wait
    movs r0, #1
    pop.w {{r5, r6, pc}}
pix_idle_wait:
    bl pix_now_ms
    subs r0, r0, r6
    cmp r0, r5
    bhs.w pix_idle_no
    movs r0, #10
    bl pix_delay
    b.w pix_idle_loop
pix_idle_no:
    movs r0, #0
    pop.w {{r5, r6, pc}}
pix_exchange:
    @ r0 = opcode (F040 telemetry / F1F1 position),
    @ r1 = payload ptr (F1F1) or 0 (F040).
    @ -> r0 outcome: 0 callback done, 1 admission reject
    @ (no send), 2 send refused, 3 timeout (callback may
    @ still be pending; caller must wait for idle before
    @ any further send, never overwrite the slot).
    @ Record in state +0xdc..+0xfc.  Preserves r4-r9.
    push.w {{r5, r6, r7, r8, r9, lr}}
    sub sp, #16
    mov r8, r0
    mov r9, r1
    movs r0, #0
    str r0, [r4, #0xec]
    movs r0, #-1
    str r0, [r4, #0xe8]
    bl pix_snapshot
    str r0, [r4, #0xdc]
    str r1, [r4, #0xe0]
    str r2, [r4, #0xe4]
    cmp r0, #1
    bne.w pix_exch_adm
    cmp r1, #1
    beq.w pix_exch_adm
    cmp r2, #0
    bne.w pix_exch_adm
    movs r0, #0
    str r0, [r4, #0x18]
    str r0, [r4, #0x1c]
    str r0, [r4, #0x20]
    cmp r9, #0
    bne.w pix_exch_req
    add.w r5, r4, #0x88
    movs r6, #42
    movs r0, #0xa5
pix_exch_fill:
    strb r0, [r5], #1
    subs r6, #1
    bne.w pix_exch_fill
pix_exch_req:
    add.w r5, r4, #0x60
    movs r6, #40
    movs r0, #0
pix_exch_zero:
    strb r0, [r5], #1
    subs r6, #1
    bne.w pix_exch_zero
    sub.w r5, r5, #40
    strh r8, [r5]
    cmp r9, #0
    beq.w pix_exch_tele
    str r9, [r5, #0x1c]
    b.w pix_exch_send
pix_exch_tele:
    movw r0, #0x0fe0
    strh r0, [r5, #4]
    movs r0, #42
    strh r0, [r5, #8]
    add.w r0, r4, #0x88
    str r0, [r5, #0x24]
pix_exch_send:
    bl pix_now_ms
    str r0, [sp]
    mov r0, r5
    adr.w r1, pix_cb
    adds r1, #1
{call('r3', PIXEL_SEND)}    str r0, [r4, #0xe8]
    cmp r0, #1
    bne.w pix_exch_ref
pix_exch_poll:
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w pix_exch_done
    bl pix_now_ms
    ldr r1, [sp]
    subs r0, r0, r1
    str r0, [r4, #0xec]
    movw r1, #1000
    cmp r0, r1
    bhs.w pix_exch_tout
    movs r0, #5
    bl pix_delay
    b.w pix_exch_poll
pix_exch_done:
    bl pix_now_ms
    ldr r1, [sp]
    subs r0, r0, r1
    str r0, [r4, #0xec]
    movs r7, #0
    b.w pix_exch_post
pix_exch_tout:
    movs r7, #3
    ldr r0, [r4, #0x28]
    movw r1, #0x800
    orr.w r0, r0, r1
    str r0, [r4, #0x28]
    b.w pix_exch_post
pix_exch_ref:
    bl pix_now_ms
    ldr r1, [sp]
    subs r0, r0, r1
    str r0, [r4, #0xec]
    movs r7, #2
    b.w pix_exch_post
pix_exch_adm:
    movs r7, #1
pix_exch_post:
    str r7, [r4, #0xfc]
    bl pix_snapshot
    str r0, [r4, #0xf0]
    str r1, [r4, #0xf4]
    str r2, [r4, #0xf8]
    mov r0, r7
    add sp, #16
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_log_data:
    @ raw 42B + parsed tgt/st22/meas; preserves r4-r9.
    push.w {{r5, r6, lr}}
    adr.w r0, pix_s_data_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    add.w r5, r4, #0x88
    movs r6, #42
pix_data_loop:
    ldrb r0, [r5], #1
    movs r1, #2
    bl pix_log_hex
    subs r6, #1
    bne.w pix_data_loop
    movs r0, #0x0a
    bl pix_log_putc
    adr.w r0, pix_s_tgt_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    add.w r5, r4, #0x88
    ldrsh r0, [r5]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #2]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #4]
    bl pix_log_i16
    adr.w r0, pix_s_st22_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldrb r0, [r5, #0x22]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_meas_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldrsh r0, [r5, #0x24]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #0x26]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #0x28]
    bl pix_log_i16
    movs r0, #0x0a
    bl pix_log_putc
    pop.w {{r5, r6, pc}}
    @ v43: compact-log code pushed pix_s_data/pix_s_tgt
    @ past adr.w range from pix_log_data (keystone wraps
    @ silently; the guard caught it) -- marker literals.
pix_s_data_lit:
    .word 0x5049584c, pix_s_data
pix_s_tgt_lit:
    .word 0x5049584c, pix_s_tgt
    @ v46: the early HUD clear call pushed pix_s_st22
    @ to exactly 4096 from its adr.w in pix_log_data
    @ (guard caught the wrap); st22/meas marker-literal
    @ there too (the later user is still in range).
pix_s_st22_lit:
    .word 0x5049584c, pix_s_st22
pix_s_meas_lit:
    .word 0x5049584c, pix_s_meas
pix_log_exch:
    @ r0 = tag string, r1 = 1 also log telemetry data,
    @ 2 also log payload hex, 0 neither.  Preserves r4-r9.
    @ v43 compact >17 frames (32 normal / 33 cal only;
    @ 16 cal = 17 keeps the full v42 log): a clean move
    @ exchange (payload mode, oc=0, res=0) logs only
    @ "TAG<n>  pay=..."; any failure keeps the full line.
    @ Unicorn measure: full 32-shot series ~27KB vs the
    @ 24584 cap, 33-shot cal round ~36KB with analysis.
    push.w {{r5, r6, lr}}
    mov r6, r1
    bl pix_log_puts
    cmp r6, #2
    bne.w pix_log_exch_full
    ldr r0, [r4, #0x2e0]
    cmp r0, #17
    bls.w pix_log_exch_full
    ldr r0, [r4, #0xfc]
    cmp r0, #0
    bne.w pix_log_exch_full
    ldr r0, [r4, #0x20]
    cmp r0, #0
    beq.w pix_log_exch_pay
pix_log_exch_full:
    adr.w r0, pix_s_pre
    bl pix_log_puts
    ldr r0, [r4, #0xdc]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_busy
    bl pix_log_puts
    ldr r0, [r4, #0xe0]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_slot
    bl pix_log_puts
    ldr r0, [r4, #0xe4]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_send
    bl pix_log_puts
    ldr r0, [r4, #0xe8]
    cmp r0, #0
    blt.w pix_log_send_none
    bl pix_log_dec
    b.w pix_log_send_done
pix_log_send_none:
    movs r0, #0x2d
    bl pix_log_putc
pix_log_send_done:
    adr.w r0, pix_s_wait
    bl pix_log_puts
    ldr r0, [r4, #0xec]
    bl pix_log_dec
    adr.w r0, pix_s_ev
    bl pix_log_puts
    ldr r0, [r4, #0x1c]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_res
    bl pix_log_puts
    ldr r0, [r4, #0x20]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_post
    bl pix_log_puts
    ldr r0, [r4, #0xf0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_busy
    bl pix_log_puts
    ldr r0, [r4, #0xf4]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_slot
    bl pix_log_puts
    ldr r0, [r4, #0xf8]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_oc
    bl pix_log_puts
    ldr r0, [r4, #0xfc]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    cmp r6, #1
    beq.w pix_log_exch_data
    cmp r6, #2
    bne.w pix_log_exch_done
pix_log_exch_pay:
    adr.w r0, pix_s_pay
    bl pix_log_puts
    add.w r5, r4, #0xb4
    movs r6, #10
pix_pay_loop:
    ldrb r0, [r5], #1
    movs r1, #2
    bl pix_log_hex
    subs r6, #1
    bne.w pix_pay_loop
    movs r0, #0x0a
    bl pix_log_putc
    b.w pix_log_exch_done
pix_log_exch_data:
    ldr r0, [r4, #0xe8]
    cmp r0, #1
    bne.w pix_log_exch_done
    bl pix_log_data
pix_log_exch_done:
    bl pix_log_write
    pop.w {{r5, r6, pc}}
pix_log_poll:
    @ r0 = tag, r1 = index, r2 = 1 also raw data.
    @ Compact telemetry poll line.  Preserves r4-r9.
    @ v43 compact >17 frames: clean follow polls (tag
    @ xF = PF/MF/CF, index <2, oc=0, res=0, st22=0x40)
    @ are dropped (flush kept, so card-I/O timing is
    @ the same); HOLD/baseline/restore and every miss,
    @ retry or failure poll still logs in full.
    ldr r3, [r4, #0x2e0]
    cmp r3, #17
    bls.w pix_log_poll_full
    ldrb r3, [r0, #1]
    cmp r3, #0x46
    bne.w pix_log_poll_full
    cmp r1, #2
    bhs.w pix_log_poll_full
    ldr r3, [r4, #0xfc]
    cmp r3, #0
    bne.w pix_log_poll_full
    ldr r3, [r4, #0x20]
    cmp r3, #0
    bne.w pix_log_poll_full
    add.w r3, r4, #0x88
    ldrb r3, [r3, #0x22]
    cmp r3, #0x40
    bne.w pix_log_poll_full
    push.w {{lr}}
    bl pix_log_write
    pop.w {{pc}}
pix_log_poll_full:
    push.w {{r5, r6, lr}}
    mov r6, r2
    mov r5, r1
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_oc
    bl pix_log_puts
    ldr r0, [r4, #0xfc]
    bl pix_log_dec
    adr.w r0, pix_s_res
    bl pix_log_puts
    ldr r0, [r4, #0x20]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_st22
    bl pix_log_puts
    add.w r5, r4, #0x88
    ldrb r0, [r5, #0x22]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_tgt
    bl pix_log_puts
    ldrsh r0, [r5]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #2]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #4]
    bl pix_log_i16
    adr.w r0, pix_s_meas
    bl pix_log_puts
    ldrsh r0, [r5, #0x24]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #0x26]
    bl pix_log_i16
    movs r0, #0x2c
    bl pix_log_putc
    ldrsh r0, [r5, #0x28]
    bl pix_log_i16
    adr.w r0, pix_s_wait
    bl pix_log_puts
    ldr r0, [r4, #0xec]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    cmp r6, #1
    bne.w pix_poll_log_done
    ldr r0, [r4, #0xe8]
    cmp r0, #1
    bne.w pix_poll_log_done
    bl pix_log_data
pix_poll_log_done:
    bl pix_log_write
    pop.w {{r5, r6, pc}}
pix_note_hold:
    @ if last telemetry oc==0 and st22==0x40: hold_seen.
    push.w {{lr}}
    ldr r0, [r4, #0xfc]
    cmp r0, #0
    bne.w pix_note_done
    add.w r0, r4, #0x88
    ldrb r0, [r0, #0x22]
    cmp r0, #0x40
    bne.w pix_note_done
    movs r0, #1
    str r0, [r4, #0x100]
    ldr r0, [r4, #0x28]
    movw r1, #0x400
    orr.w r0, r0, r1
    str r0, [r4, #0x28]
pix_note_done:
    pop.w {{pc}}
pix_follow:
    @ r0 = tag string, r1 = expected target x (i32).
    @ Poll telemetry every 100 ms, max 10; followed =
    @ 2 consecutive (st22==0x40, tgt=(x,0,0),
    @ |tgt-meas|<=24 all axes).  Observation only: the
    @ caller proceeds to centre/restore regardless.
    @ -> r0 followed 0/1.  Preserves r4-r9.
    push.w {{r5, r6, r7, r8, r9, lr}}
    mov r8, r0
    mov r7, r1
    str r2, [r4, #0x10c]
    movs r5, #0
    movs r6, #0
pix_follow_loop:
    cmp r5, #10
    bhs.w pix_follow_no
    movs r0, #100
    bl pix_delay
    movw r0, #0xf040
    movs r1, #0
    bl pix_exchange
    mov r9, r0
    bl pix_note_hold
    mov r0, r8
    mov r1, r5
    cmp r5, #0
    bne.w pix_follow_noraw
    ldr r2, [r4, #0x18c]
    cmp r2, #0
    beq.w pix_follow_noraw
    movs r2, #1
    b.w pix_follow_log
pix_follow_noraw:
    movs r2, #0
pix_follow_log:
    bl pix_log_poll
    cmp r9, #3
    beq.w pix_follow_no
    cmp r9, #0
    bne.w pix_follow_miss
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w pix_follow_miss
    add.w r0, r4, #0x88
    ldrb r1, [r0, #0x22]
    cmp r1, #0x40
    bne.w pix_follow_miss
    ldrsh r1, [r0]
    cmp r1, r7
    bne.w pix_follow_miss
    ldrsh r1, [r0, #2]
    ldr r3, [r4, #0x10c]
    cmp r1, r3
    bne.w pix_follow_miss
    ldrsh r1, [r0, #4]
    cmp r1, r3
    bne.w pix_follow_miss
    movs r2, #0
pix_follow_axis:
    cmp r2, #3
    bhs.w pix_follow_hit
    add.w r0, r4, #0x88
    add.w r0, r0, r2, lsl #1
    ldrsh r1, [r0]
    ldrsh r3, [r0, #0x24]
    subs r1, r1, r3
    cmp r1, #0
    bge.w pix_follow_abs
    rsbs r1, r1, #0
pix_follow_abs:
    cmp r1, #24
    bhi.w pix_follow_miss
    adds r2, #1
    b.w pix_follow_axis
pix_follow_hit:
    adds r6, #1
    cmp r6, #2
    bhs.w pix_follow_yes
    b.w pix_follow_next
pix_follow_miss:
    movs r6, #0
pix_follow_next:
    adds r5, #1
    b.w pix_follow_loop
pix_follow_yes:
    movs r0, #1
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_follow_no:
    movs r0, #0
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_payload:
    @ r0 = x byte; build {{0,x,0,0,0,16,16,0,0,2}} at
    @ state+0xb4.  Preserves r4-r9.
    push.w {{r5, r6, r7, lr}}
    mov r7, r1
    add.w r5, r4, #0xb4
    movs r6, #12
    movs r1, #0
pix_pay_zero:
    strb r1, [r5], #1
    subs r6, #1
    bne.w pix_pay_zero
    add.w r5, r4, #0xb4
    strb r0, [r5, #1]
    strb r7, [r5, #3]
    movs r1, #16
    strb r1, [r5, #5]
    strb r1, [r5, #6]
    movs r1, #2
    strb r1, [r5, #9]
    pop.w {{r5, r6, r7, pc}}
pix_d2_read:
    @ -> r0 sel0, r1 sel1, r2 flags from D2 buffer.
    push.w {{r3, lr}}
{mov32('r3', PIXEL_D2_BUF)}    ldrb r0, [r3]
    ldrb r1, [r3, #1]
    ldrb r2, [r3, #8]
    pop.w {{r3, pc}}
pix_log_d2:
    @ r0 = tag; log snapshot sel/flags.  Preserves r4-r9.
    push.w {{lr}}
    bl pix_log_puts
    adr.w r0, pix_s_sel
    bl pix_log_puts
    ldr r0, [r4, #0xc4]
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x2c
    bl pix_log_putc
    ldr r0, [r4, #0xc8]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_flags
    bl pix_log_puts
    ldr r0, [r4, #0xcc]
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{pc}}
pix_interval_wait:
    @ v30: wait snap_interval_sec (+0x2f4) seconds in
    @ 100 ms polls; -> r0 1 done / 0 cancel (v53: the
    @ full pix_cancel_poll set, not just a second full
    @ press).  Worker context, preserves
    @ r4-r9 (r5 = polls left).
    push.w {{r5, lr}}
    ldr r5, [r4, #0x2f4]
    cmp r5, #0
    beq.w pix_int_done
    movs r0, #10
    mul r5, r5, r0
pix_int_loop:
    bl pix_cancel_poll
    cmp r0, #0
    bne.w pix_int_cancel
    movs r0, #100
    bl pix_delay
    subs r5, #1
    bne.w pix_int_loop
pix_int_done:
    movs r0, #1
    pop.w {{r5, pc}}
pix_int_cancel:
    movs r0, #0
    pop.w {{r5, pc}}
pix_step2:
    @ One STEP2 sequence, WORKER task context only (v9:
    @ never the timer cb).  Every step line is flushed to
    @ PIXEL.LOG as it is logged (header/PRE/D2/INFO/SET/
    @ MOVE/MF/CAP pre+ret+done/CENTRE/RESTORE/RP/FIN/
    @ RSET/END), so a hang/protection leaves the last
    @ completed step on card.  Locals: [sp] move_oc,
    @ [sp+4] attempt i, [sp+8] scratch.
    push.w {{r5, r6, r7, r8, r9, lr}}
    sub sp, #32
    bl pix_sound_suppress
    ldr r0, [r4, #0x14]
    adds r0, #1
    str r0, [r4, #0x14]
    movs r0, #0
    str r0, [r4, #0x28]
    str r0, [r4, #0x2c]
    str r0, [r4, #0x114]
    @ log_len +0x30 NOT reset: ARM/CB/SEEN/PHASE/HB
    @ diagnostics stay ahead of the series log (v6).
    str r0, [r4, #0x34]
    str r0, [r4, #0x38]
    str r0, [r4, #0x3c]
    str r0, [r4, #0x100]
    str r0, [r4, #0x104]
    str r0, [r4, #0x108]
    str r0, [r4, #0x188]
    str r0, [r4, #0xe80]
    str r0, [r4, #0xe88]
    adr.w r0, pix_hdr_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x14]
    bl pix_log_dec
    adr.w r0, pix_hdr2_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x2e0]
    bl pix_log_dec
    adr.w r0, pix_hdr3_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x2e4]
    bl pix_log_dec
    adr.w r0, pix_hdr4_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x2f4]
    bl pix_log_dec
    adr.w r0, pix_hdr5_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    bl pix_log_postab
    adr.w r0, pix_arm_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    bl pix_ready_bit
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    @ --- v13 WAIT: >=7000 ms from press + capture
    @ admission idle + shooting ctx, before PRE /
    @ settings / any move (stock trigger frame write /
    @ review finishes first).  0 timeout abort=6,
    @ 2 new full press abort=12; neither has moved or
    @ changed settings, so both go straight to END
    @ (no centre/restore: no D2 snapshot yet). ---
    bl pix_wait_trigger
    cmp r0, #1
    beq.w pix_pre
    cmp r0, #2
    beq.w pix_abort_wait_touched
    b.w pix_abort_wait
pix_pre:
    @ v47: normal-series marker baseline (quiet DCIM
    @ scan; calibration and alloc-fallback return at
    @ once, scan failure just leaves marking off).
    @ AFTER WAIT on purpose: the scan's capture-idle
    @ wait must not eat WAIT's admission semantics or
    @ stall the countdown while a stock frame writes;
    @ here capture is idle, nothing has moved, and no
    @ series frame can be in the baseline.
    bl pix_mark_baseline_glue
    @ --- v15 settings first (Z7II order: wait_capture
    @ -> settings_prepare -> wait_baseline -> D2
    @ snapshot): settings prep turns VR on if it was
    @ off, so the baseline below always judges
    @ normal-VR telemetry.  Any abort from here goes
    @ to END, which restores settings; nothing has
    @ moved yet, so no centre/restore is owed. ---
    bl pix_settings_prep
    cmp r0, #0
    beq.w pix_abort_settings
    @ --- PRE baseline (Z7II wait_baseline): poll F040
    @ up to 24 reads 125 ms apart; a read matches when
    @ st22==0x01 (normal VR), |meas|<=128 every axis
    @ (near centre) and |tgt-meas|<=48 every axis
    @ (settled); 2 consecutive matches admit.  Real log
    @ 2026-12-16 (eaten press, 7 s idle, no stock
    @ frame): normal VR compensation wanders meas
    @ -283 -> -188 in 100 ms with |tgt-meas|<=11 -- the
    @ old two-read |meas-meas|<=64 gate (sized from
    @ menu jitter <=6) aborted=2 on healthy VR.
    @ Absolute-position constancy is not the criterion;
    @ near-centre + settled, polled until it holds, is.
    @ No centre/hold command is sent first (Z7II does
    @ not either; the first position command is frame0
    @ PREMOVE, whose follow verifies hold).  Exchange /
    @ admission / device-status failure abort=1 at once
    @ (never retry over a pending callback); 24 reads
    @ without 2 consecutive matches abort=2.  PRE0 is
    @ the full exchange+raw line, PRE1.. compact polls.
    movs r5, #0
    movs r6, #0
pix_base_loop:
    movw r0, #0xf040
    movs r1, #0
    bl pix_exchange
    mov r7, r0
    cmp r5, #0
    bne.w pix_base_poll_log
    adr.w r0, pix_s_pre0_lit
    ldr r0, [r0, #4]
    movs r1, #1
    bl pix_log_exch
    b.w pix_base_check
pix_base_poll_log:
    adr.w r0, pix_s_pre1_lit
    ldr r0, [r0, #4]
    mov r1, r5
    movs r2, #0
    bl pix_log_poll
pix_base_check:
    cmp r7, #0
    bne.w pix_abort_pre
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w pix_abort_pre
    movs r9, #1
    add.w r0, r4, #0x88
    ldrb r1, [r0, #0x22]
    cmp r1, #1
    beq.w pix_base_axes
    movs r9, #0
pix_base_axes:
    movs r8, #0
pix_base_axis:
    cmp r8, #3
    bhs.w pix_base_verdict
    add.w r0, r4, #0x88
    add.w r0, r0, r8, lsl #1
    ldrsh r1, [r0]
    ldrsh r2, [r0, #0x24]
    mov r3, r2
    cmp r3, #0
    bge.w pix_base_near
    rsbs r3, r3, #0
pix_base_near:
    cmp r3, #128
    bls.w pix_base_settled
    movs r9, #0
pix_base_settled:
    subs r3, r1, r2
    cmp r3, #0
    bge.w pix_base_settled_abs
    rsbs r3, r3, #0
pix_base_settled_abs:
    cmp r3, #48
    bls.w pix_base_next
    movs r9, #0
pix_base_next:
    adds r8, #1
    b.w pix_base_axis
pix_base_verdict:
    cmp r9, #0
    beq.w pix_base_miss
    adds r6, #1
    cmp r6, #2
    bhs.w pix_base_done
    b.w pix_base_wait
pix_base_miss:
    movs r6, #0
pix_base_wait:
    adds r5, #1
    cmp r5, #24
    bhs.w pix_abort_stab
    movs r0, #125
    bl pix_delay
    b.w pix_base_loop
pix_base_done:
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #1
    str r0, [r4, #0x28]
    @ --- D2 snapshot ---
    bl pix_d2_read
    str r0, [r4, #0xc4]
    str r1, [r4, #0xc8]
    str r2, [r4, #0xcc]
    adr.w r0, pix_s_d2snap_lit
    ldr r0, [r0, #4]
    bl pix_log_d2
    ldr r0, [r4, #0xc4]
    cmp r0, #1
    blo.w pix_abort_snap
    cmp r0, #3
    bhi.w pix_abort_snap
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #2
    str r0, [r4, #0x28]
    movs r0, #0
    str r0, [r4, #0x110]
pix_frame_loop:
    @ v11: gate before the frame0 pre-move only; later
    @ frames are gated pre-capture below.  v53: the
    @ 25 ms timer also latches cancel through the moves,
    @ so a short half tap between gates is not lost.
    ldr r8, [r4, #0x110]
    cmp r8, #0
    bne.w pix_frame_go
    bl pix_frame_gate
    cmp r0, #0
    beq.w pix_abort_touched
pix_frame_go:
    ldr r8, [r4, #0x110]
    ldr r1, [r4, #0x2e0]
    cmp r8, r1
    bhs.w pix_centre
    @ v44: normal series "shooting n / total" for the
    @ frame about to run (cal rounds keep their own
    @ banner: gate inside).  Preserves r4-r9.
    bl pix_hud_frame
    ldr r0, [r4, #0xec0]
    cmp r0, #0
    bne.w pix_frame_pos_ws
    adr.w r0, pix_positions
    ldr r1, [r4, #0x2e8]
    adds r0, r0, r1
pix_frame_pos_ws:
    add.w r0, r0, r8, lsl #1
    ldrb r5, [r0]
    ldrb r6, [r0, #1]
    @ v23 (= v13-v21): pre-position y only, (x, y+36),
    @ y clamped to the payload byte range, approach
    @ from above.  v22's x+18 premove is reverted
    @ (header: real displacement collapsed, RMS
    @ 1.039 vs v21 0.298, telemetry clean).
    @ pix_move_to returns 0 ok / 4 abort-move (END) /
    @ 8 follow-fail (centre) / 99 timeout-or-status
    @ (centre, abort unchanged), same mapping both moves.
    movs r0, #0
    str r0, [r4, #0x18c]
    mov r0, r5
    adds r1, r6, #36
    cmp r1, #255
    bls.w pix_pre_y_ok
    movs r1, #255
pix_pre_y_ok:
    adr.w r2, pix_s_premove_lit
    ldr r2, [r2, #4]
    adr.w r3, pix_s_pf_lit
    ldr r3, [r3, #4]
    bl pix_move_to
    cmp r0, #0
    beq.w pix_frame_target
    cmp r0, #4
    beq.w pix_abort_move
    cmp r0, #8
    beq.w pix_abort_follow
    b.w pix_centre
pix_frame_target:
    @ MF raw data only for 4-frame series (v21 log size)
    movs r0, #0
    ldr r1, [r4, #0x2e0]
    cmp r1, #4
    bne.w pix_frame_raw_set
    movs r0, #1
pix_frame_raw_set:
    str r0, [r4, #0x18c]
    mov r0, r5
    mov r1, r6
    adr.w r2, pix_s_move_lit
    ldr r2, [r2, #4]
    adr.w r3, pix_s_mf_lit
    ldr r3, [r3, #4]
    bl pix_move_to
    cmp r0, #0
    beq.w pix_frame_settle
    cmp r0, #4
    beq.w pix_abort_move
    cmp r0, #8
    beq.w pix_abort_follow
    b.w pix_centre
pix_frame_settle:
    @ 500 ms settle, then hold re-verify (v21 semantics,
    @ restored in v23: st22=0x40 + target match, single
    @ matching read of up to 5) before gate/release.
    @ v37: calibration rounds settle 1000 ms -- v36
    @ telemetry HOLD was clean every frame yet image
    @ drift reached (97,82) Q8 and maxerr 139, i.e.
    @ actuator/scene creep after telemetry settle;
    @ normal series timing unchanged.
    movw r0, #500
    ldr r1, [r4, #0x324]
    cmp r1, #0
    beq.w pix_settle_go
    movw r0, #1000
pix_settle_go:
    bl pix_delay
    mov r0, r5
    mov r1, r6
    bl pix_hold_verify
    cmp r0, #0
    beq.w pix_abort_follow
    bl pix_frame_gate
    cmp r0, #0
    beq.w pix_abort_touched
    bl pix_capture
    cmp r0, #0
    beq.w pix_abort_capture
    ldr r0, [r4, #0x110]
    adds r0, #1
    str r0, [r4, #0x110]
    @ v53: a cancel latched during the exposure is
    @ honoured the moment the frame is done -- no next
    @ move, no settle.  The LAST frame is the one
    @ exception: the group is complete, so it centres
    @ and marks normally instead of being thrown away
    @ (calibration re-checks the latch after the series,
    @ before analysis, so a last-frame cancel there
    @ still stops the calibration).
    ldr r1, [r4, #0x2e0]
    cmp r0, r1
    bhs.w pix_frame_post
    bl pix_cancel_poll
    cmp r0, #0
    bne.w pix_abort_touched
pix_frame_post:
    movw r0, #500
    bl pix_delay
    @ v30 interval: extra wait between frames only
    @ (not after the last), cancel polled every 100 ms.
    ldr r0, [r4, #0x110]
    ldr r1, [r4, #0x2e0]
    cmp r0, r1
    bhs.w pix_frame_loop
    bl pix_interval_wait
    cmp r0, #0
    beq.w pix_abort_touched
    b.w pix_frame_loop
pix_centre:
    @ --- CENTRE x=0, up to 5 attempts ---
    @ v13: defer while capture pending (bounded, DEFER
    @ centre lines; silent when already idle).
    movs r0, #0
    bl pix_cap_defer
    ldr r0, [r4, #0x188]
    cmp r0, #3
    bne.w pix_centre_loop_init
    movw r0, #500
    bl pix_delay
pix_centre_loop_init:
    movs r5, #0
pix_centre_loop:
    cmp r5, #5
    bhs.w pix_restore
    movw r0, #250
    bl pix_wait_idle
    cmp r0, #0
    beq.w pix_centre_notidle
    movs r0, #0
    movs r1, #0
    bl pix_payload
    movw r0, #0xf1f1
    add.w r1, r4, #0xb4
    bl pix_exchange
    mov r6, r0
    adr.w r0, pix_s_centre
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_sp
    movs r1, #2
    bl pix_log_exch
    cmp r6, #1
    beq.w pix_centre_retry
    cmp r6, #2
    beq.w pix_centre_retry
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #32
    str r0, [r4, #0x28]
    cmp r6, #3
    beq.w pix_centre_tout
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w pix_centre_retry
    movs r0, #1
    str r0, [r4, #0x104]
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #64
    str r0, [r4, #0x28]
    b.w pix_centre_follow
pix_centre_notidle:
    adr.w r0, pix_s_centre
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_notidle
    bl pix_log_puts
    bl pix_snapshot
    str r0, [sp, #8]
    str r1, [sp, #12]
    str r2, [sp, #16]
    adr.w r0, pix_s_pre
    bl pix_log_puts
    ldr r0, [sp, #8]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_busy
    bl pix_log_puts
    ldr r0, [sp, #12]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_slot
    bl pix_log_puts
    ldr r0, [sp, #16]
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    b.w pix_centre_retry
pix_centre_tout:
    movw r0, #500
    bl pix_delay
    b.w pix_centre_next
pix_centre_retry:
    movs r0, #200
    bl pix_delay
pix_centre_next:
    adds r5, #1
    b.w pix_centre_loop
pix_centre_follow:
    movs r0, #1
    str r0, [r4, #0x18c]
    adr.w r0, pix_s_cf
    movs r1, #0
    movs r2, #0
    bl pix_follow
    cmp r0, #0
    beq.w pix_restore
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #128
    str r0, [r4, #0x28]
pix_restore:
    @ --- D2 restore via stock sender, up to 3 tries ---
    @ v13: defer while capture pending (bounded, DEFER
    @ restore lines; silent when already idle).
    movs r0, #1
    bl pix_cap_defer
    bl pix_d2_read
    ldr r3, [r4, #0xc4]
    cmp r0, r3
    bne.w pix_d2_changed
    ldr r3, [r4, #0xc8]
    cmp r1, r3
    bne.w pix_d2_changed
    ldr r3, [r4, #0xcc]
    cmp r2, r3
    beq.w pix_restore_loop_init
pix_d2_changed:
    @ stock re-sent meanwhile: restore its latest valid
    @ parameters, else keep the original snapshot.
    cmp r0, #1
    blo.w pix_d2_keep
    cmp r0, #3
    bhi.w pix_d2_keep
    str r0, [r4, #0xc4]
    str r1, [r4, #0xc8]
    str r2, [r4, #0xcc]
pix_d2_keep:
    adr.w r0, pix_s_d2chg
    bl pix_log_d2
pix_restore_loop_init:
    movs r5, #0
pix_restore_loop:
    cmp r5, #3
    bhs.w pix_restore_polls
    movw r0, #1000
    bl pix_wait_idle
    cmp r0, #0
    beq.w pix_restore_notidle
    add.w r0, r4, #0xc0
    ldr r1, [r4, #0xc4]
    strb r1, [r0]
    ldr r1, [r4, #0xc8]
    strb r1, [r0, #1]
    movs r1, #0
    strb r1, [r0, #2]
    strb r1, [r0, #3]
    movs r1, #0
    str r1, [r4, #0x34]
    str r1, [r4, #0x38]
    movs r1, #1
    str r1, [r4, #0x3c]
    add.w r0, r4, #0xc0
    ldr r1, [r4, #0xcc]
    orr.w r1, r1, #0x80
    and.w r1, r1, #0xff
    mov r7, r1
    adr.w r2, pix_d2_cb_lit
    ldr r2, [r2, #4]
    adds r2, #1
{call('r3', PIXEL_D2_SEND)}    mov r6, r0
    adr.w r0, pix_s_restore
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_send
    bl pix_log_puts
    mov r0, r6
    bl pix_log_dec
    adr.w r0, pix_s_flags
    bl pix_log_puts
    mov r0, r7
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    cmp r6, #1
    beq.w pix_restore_sent
    movs r0, #0
    str r0, [r4, #0x3c]
    movs r0, #200
    bl pix_delay
    adds r5, #1
    b.w pix_restore_loop
pix_restore_notidle:
    adr.w r0, pix_s_restore
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_notidle
    bl pix_log_puts
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    movs r0, #200
    bl pix_delay
    adds r5, #1
    b.w pix_restore_loop
pix_restore_sent:
    movs r0, #1
    str r0, [r4, #0x108]
    ldr r0, [r4, #0x28]
    movw r1, #256
    orr.w r0, r0, r1
    str r0, [r4, #0x28]
pix_restore_polls:
    ldr r0, [r4, #0x108]
    cmp r0, #0
    beq.w pix_final
    movs r5, #0
pix_rp_loop:
    cmp r5, #6
    bhs.w pix_final
    movs r0, #100
    bl pix_delay
    movw r0, #0xf040
    movs r1, #0
    bl pix_exchange
    mov r6, r0
    bl pix_note_hold
    adr.w r0, pix_s_rp
    mov r1, r5
    cmp r5, #0
    beq.w pix_rp_raw
    movs r2, #0
    b.w pix_rp_log
pix_rp_raw:
    movs r2, #1
pix_rp_log:
    bl pix_log_poll
    cmp r6, #3
    beq.w pix_final
    ldr r0, [r4, #0x34]
    cmp r0, #0
    bne.w pix_final
    ldr r0, [r4, #0x100]
    cmp r0, #0
    beq.w pix_rp_next
    cmp r6, #0
    bne.w pix_rp_next
    add.w r0, r4, #0x88
    ldrb r0, [r0, #0x22]
    cmp r0, #0x40
    beq.w pix_rp_next
    cmp r0, #0x88
    beq.w pix_rp_next
    b.w pix_final
pix_rp_next:
    adds r5, #1
    b.w pix_rp_loop
pix_final:
    movs r0, #0
    str r0, [r4, #0x3c]
    ldr r0, [r4, #0x34]
    cmp r0, #0
    beq.w pix_final_read
    ldr r0, [r4, #0x28]
    movw r1, #512
    orr.w r0, r0, r1
    str r0, [r4, #0x28]
pix_final_read:
    movw r0, #250
    bl pix_wait_idle
    movw r0, #0xf040
    movs r1, #0
    bl pix_exchange
    adr.w r0, pix_s_fin
    movs r1, #1
    bl pix_log_exch
    b.w pix_end
pix_abort_pre:
    movs r0, #1
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_stab:
    movs r0, #2
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_snap:
    movs r0, #3
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_move:
    movs r0, #4
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_settings:
    movs r0, #5
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_wait:
    movs r0, #6
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_wait_touched:
    movs r0, #12
    str r0, [r4, #0x2c]
    b.w pix_end
pix_abort_capture:
    movs r0, #7
    str r0, [r4, #0x2c]
    b.w pix_centre
pix_abort_follow:
    movs r0, #8
    str r0, [r4, #0x2c]
    b.w pix_centre
pix_abort_touched:
    movs r0, #12
    str r0, [r4, #0x2c]
    b.w pix_centre
pix_end:
    @ enabled off first: input handler stops eating at
    @ once (worker auto-OFF/config write follow).
    @ v27: cal_armed off here too (row auto-OFF);
    @ snap_cal survives for the probe + END cal= field.
    ldr r0, [r4, #0xec4]
    cmp r0, #0
    bne.w pix_end_keep
    movs r0, #0
    str r0, [r4, #0xc]
    str r0, [r4, #0x320]
pix_end_keep:
    @ v46: success clears the HUD HERE, with the switch
    @ OFF above and before restore/log (restore commits
    @ then apply the hide); cancel/failure publish
    @ nothing yet -- their cause banner stays after the
    @ END log below.  Calibration gates out inside.
    bl pix_hud_end_early
    bl pix_settings_restore
    bl pix_sound_restore
    @ v21: reserve room so END is never truncated even
    @ if earlier diagnostics filled the log buffer.
    @ v43: the old reserve (21488) was ABOVE the putc
    @ cap (20488) and never fired.  Cap is now 24584
    @ (v44 buffer trimmed to the 24584 cap itself:
    @ putc never writes at or past it, zero behaviour
    @ change); normal reserve = cap-512.  A
    @ >17-frame calibration round reserves 10240 more
    @ for the analysis that follows END (33x CALREG/
    @ CALMEAS ~8.5KB + scan/history), truncating series
    @ verbosity instead of the calibration verdict.
    @ v47: a series that owes marking (+0xe88, set by
    @ the early HUD pass) reserves 2560 instead, so
    @ END + scan summary + 32 MARK lines + MARKEND
    @ always fit.
    movw r1, #24072
    ldr r0, [r4, #0xe88]
    cmp r0, #0
    beq.w pix_end_res_cal
    movw r1, #22024
    b.w pix_end_res
pix_end_res_cal:
    ldr r0, [r4, #0x324]
    cmp r0, #0
    beq.w pix_end_res
    ldr r0, [r4, #0x2e0]
    cmp r0, #17
    bls.w pix_end_res
    movw r1, #14344
pix_end_res:
    ldr r0, [r4, #0x30]
    cmp r0, r1
    bls.w pix_end_room
    str r1, [r4, #0x30]
    movs r0, #0x0a
    bl pix_log_putc
pix_end_room:
    adr.w r0, pix_s_end
    bl pix_log_puts
    ldr r0, [r4, #0x2c]
    bl pix_log_dec
    adr.w r0, pix_s_flags2
    bl pix_log_puts
    ldr r0, [r4, #0x28]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_hold
    bl pix_log_puts
    ldr r0, [r4, #0x100]
    bl pix_log_dec
    adr.w r0, pix_s_cack
    bl pix_log_puts
    ldr r0, [r4, #0x104]
    bl pix_log_dec
    adr.w r0, pix_s_rsent
    bl pix_log_puts
    ldr r0, [r4, #0x108]
    bl pix_log_dec
    adr.w r0, pix_s_rcb
    bl pix_log_puts
    ldr r0, [r4, #0x34]
    bl pix_log_dec
    adr.w r0, pix_s_d2ev
    bl pix_log_puts
    ldr r0, [r4, #0x38]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_poll_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x1d4]
    bl pix_log_dec
    adr.w r0, pix_s_armseen_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x1d0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_armsnd_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x1c8]
    bl pix_log_dec
    adr.w r0, pix_s_exits_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x1ec]
    bl pix_log_dec
    adr.w r0, pix_s_endsw
    bl pix_log_puts
    ldr r0, [r4, #0x1b8]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_frame
    bl pix_log_puts
    ldr r0, [r4, #0x110]
    bl pix_log_dec
    adr.w r0, pix_s_owned
    bl pix_log_puts
    ldr r0, [r4, #0x15c]
    bl pix_log_dec
    adr.w r0, pix_s_cancel
    bl pix_log_puts
    ldr r0, [r4, #0x1a4]
    and.w r0, r0, #1
    bl pix_log_dec
    adr.w r0, pix_s_miss2
    bl pix_log_puts
    ldr r0, [r4, #0x204]
    bl pix_log_dec
    adr.w r0, pix_s_sh
    bl pix_log_puts
    ldr r0, [r4, #0x208]
    movs r1, #8
    bl pix_log_hex
    ldr r0, [r4, #0x20c]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_capgate
    bl pix_log_puts
    ldr r0, [r4, #0x210]
    bl pix_log_dec
    adr.w r0, pix_s_disp
    bl pix_log_puts
    ldr r0, [r4, #0x218]
    bl pix_log_dec
    adr.w r0, pix_s_cal
    bl pix_log_puts
    ldr r0, [r4, #0x324]
    bl pix_log_dec
    adr.w r0, pix_s_calst
    bl pix_log_puts
    ldr r0, [r4, #0x328]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    @ v47: NEF marker, only when the early pass owed it
    @ (normal success + baseline).  full_owned is still
    @ held here, so the capture gate refuses foreign
    @ shots while files are being rewritten; settings
    @ are already restored (v48: END is RAM-only, no
    @ card log; the scan's capture-idle wait is what
    @ keeps marking off a card that is still writing).
    bl pix_mark_run
    @ v19: owned/own_capture clear only after END log
    @ (capgate armed/owned condition must not outlive
    @ the series and block later stock captures)
    ldr r0, [r4, #0xec4]
    cmp r0, #0
    bne.w pix_end_owned_keep
    movs r0, #0
    str r0, [r4, #0x15c]
pix_end_owned_keep:
    movs r0, #0
    str r0, [r4, #0x214]
    @ v44/v46: normal cancel/failure cause banner
    @ (3000 ms), after the END log; success was already
    @ cleared at pix_end entry and publishes nothing
    @ here; cal series publish nothing here either
    @ (their verdict banner comes from cal_core).
    bl pix_hud_end
    @ running (+0x24) NOT cleared here (v9): the worker
    @ clears it only after auto-OFF + config write, so a
    @ menu action / stale timer cb cannot interleave
    @ with the OFF write (action ignores while running,
    @ timer counts only while running).
    add sp, #32
    pop.w {{r5, r6, r7, r8, r9, pc}}
    @ owned/cancel strings local (adr.w range from pix_end)
pix_s_owned:
""" + _ascii_asm(" owned=") + """
pix_s_cancel:
""" + _ascii_asm(" cancel=") + """
pix_s_miss2:
""" + _ascii_asm(" miss=") + """
pix_s_sh:
""" + _ascii_asm(" sh=") + """
pix_s_capgate:
""" + _ascii_asm(" capgate=") + """
pix_s_disp:
""" + _ascii_asm(" disp=") + """
pix_s_cal:
""" + _ascii_asm(" cal=") + """
pix_s_calst:
""" + _ascii_asm(" calst=") + f"""
pix_s_armseen_lit:
    .word 0x5049584c, pix_s_armseen
pix_s_armsnd_lit:
    .word 0x5049584c, pix_s_armsnd
pix_s_poll_lit:
    .word 0x5049584c, pix_s_poll
pix_s_exits_lit:
    .word 0x5049584c, pix_s_exits
pix_hdr_lit:
    .word 0x5049584c, pix_s_hdr
pix_hdr2_lit:
    .word 0x5049584c, pix_s_hdr2
pix_hdr3_lit:
    .word 0x5049584c, pix_s_hdr3
pix_hdr4_lit:
    .word 0x5049584c, pix_s_hdr4
pix_hdr5_lit:
    .word 0x5049584c, pix_s_hdr5
pix_arm_lit:
    .word 0x5049584c, pix_s_arm
pix_s_pre0_lit:
    .word 0x5049584c, pix_s_pre0
pix_s_pre1_lit:
    .word 0x5049584c, pix_s_pre1
pix_s_d2snap_lit:
    .word 0x5049584c, pix_s_d2snap
pix_s_move_lit:
    .word 0x5049584c, pix_s_move
pix_s_mf_lit:
    .word 0x5049584c, pix_s_mf
pix_s_premove_lit:
    .word 0x5049584c, pix_s_premove
pix_s_pf_lit:
    .word 0x5049584c, pix_s_pf
pix_log_write:
    @ v48: NO series card log (user decision), and v57
    @ removed the marker's test diagnostic too.  This
    @ was the one
    @ place PIXEL.LOG was ever opened (truncate + write
    @ the RAM buffer + close); every flush in this
    @ package and the C core's log_flush land here, so a
    @ bare return removes the file from every path at
    @ once.  Buffer/formatting/+0x30 stay (RAM only, gone
    @ at power-off); old PIXEL.LOG on a card is neither
    @ read, written nor deleted.  Preserves everything
    @ (the old body preserved r4-r9 and no caller used
    @ its r0).
    bx lr
pix_s_hdr:
""" + _ascii_asm("PIXEL3 series=") + """
pix_s_hdr2:
""" + _ascii_asm(" frames=") + """
pix_s_hdr3:
""" + _ascii_asm(" delay=") + """
pix_s_hdr4:
""" + _ascii_asm("s interval=") + """
pix_s_hdr5:
""" + _ascii_asm("s pre=+0,+36 hold=v21 oc:0=ok,1=adm,2=ref,3=tout\n") + """
pix_s_arm:
""" + _ascii_asm("ARM ready=") + """
pix_s_info:
""" + _ascii_asm("INFO area=") + """
pix_s_size:
""" + _ascii_asm(" size=") + """
pix_s_bracket:
""" + _ascii_asm(" bracket=") + """
pix_s_set:
""" + _ascii_asm("SET") + """
pix_s_id:
""" + _ascii_asm(" id=") + """
pix_s_orig:
""" + _ascii_asm(" orig=") + """
pix_s_tgt2:
""" + _ascii_asm(" tgt=") + """
pix_s_ok:
""" + _ascii_asm(" ok=") + """
pix_positions:
    @ 4: 2x2 step (28,29); 8: the same 4 cells twice
    @ (Nikon layout, v56); 16: 4x4 snake.  v26 pooled-fit
    @ intermediate:
    @ x levels 23/28/40, y levels 23/29/44.
    @ v43 32 (off 56): Z7II standard order (capture.c
    @ 80-88), the 16 half-pixel grid twice verbatim,
    @ no column split -- same set as our 16, different
    @ sequence (frame 17 = origin again).
    .byte 0, 0, 28, 0, 28, 29, 0, 29
    .byte 0, 0, 28, 0, 28, 29, 0, 29
    .byte 0, 0, 28, 0, 28, 29, 0, 29
    .byte 0, 0, 23, 0, 28, 0, 40, 0
    .byte 40, 23, 28, 23, 23, 23, 0, 23
    .byte 0, 29, 23, 29, 28, 29, 40, 29
    .byte 40, 44, 28, 44, 23, 44, 0, 44
    .byte 0, 0, 28, 0, 28, 29, 0, 29
    .byte 23, 0, 40, 0, 40, 29, 23, 29
    .byte 23, 23, 40, 23, 40, 44, 23, 44
    .byte 0, 23, 28, 23, 28, 44, 0, 44
    .byte 0, 0, 28, 0, 28, 29, 0, 29
    .byte 23, 0, 40, 0, 40, 29, 23, 29
    .byte 23, 23, 40, 23, 40, 44, 23, 44
    .byte 0, 23, 28, 23, 28, 44, 0, 44
pix_set_table:
    .byte 7, 0, 0, 0, 8, 2, 0, 0, 118, 5, 1, 0, 7, 5, 1, 0, 6, 5, 0, 0, 1, 5, 1, 0, 103, 5, 255, 255, 104, 5, 255, 255, 105, 5, 254, 255, 8, 3, 0, 0
pix_s_pre0:
""" + _ascii_asm("PRE0") + """
pix_s_pre1:
""" + _ascii_asm("PRE") + """
pix_s_d2snap:
""" + _ascii_asm("D2 snap") + """
pix_s_d2chg:
""" + _ascii_asm("D2 changed") + """
pix_d2_cb_lit:
    .word 0x5049584c, pix_d2_cb
pix_s_move:
""" + _ascii_asm("MOVE") + """
pix_s_mf:
""" + _ascii_asm("MF") + """
pix_s_premove:
""" + _ascii_asm("PREMOVE") + """
pix_s_pf:
""" + _ascii_asm("PF") + """
pix_s_centre:
""" + _ascii_asm("CENTRE") + """
pix_s_cf:
""" + _ascii_asm("CF") + """
pix_s_restore:
""" + _ascii_asm("RESTORE") + """
pix_s_rp:
""" + _ascii_asm("RP") + """
pix_s_fin:
""" + _ascii_asm("FIN") + """
pix_s_sp:
""" + _ascii_asm(" ") + """
pix_s_notidle:
""" + _ascii_asm(" notidle") + """
pix_s_pre:
""" + _ascii_asm(" pre st=") + """
pix_s_busy:
""" + _ascii_asm(" busy=") + """
pix_s_slot:
""" + _ascii_asm(" slot=") + """
pix_s_send:
""" + _ascii_asm(" send=") + """
pix_s_wait:
""" + _ascii_asm(" wait=") + """
pix_s_ev:
""" + _ascii_asm(" ev=") + """
pix_s_res:
""" + _ascii_asm(" res=") + """
pix_s_post:
""" + _ascii_asm(" post st=") + """
pix_s_oc:
""" + _ascii_asm(" oc=") + """
pix_s_data:
""" + _ascii_asm(" data=") + """
pix_s_pay:
""" + _ascii_asm(" pay=") + """
pix_s_tgt:
""" + _ascii_asm(" tgt=") + """
pix_s_st22:
""" + _ascii_asm(" st22=") + """
pix_s_meas:
""" + _ascii_asm(" meas=") + """
pix_s_sel:
""" + _ascii_asm(" sel=") + """
pix_s_flags:
""" + _ascii_asm(" flags=") + """
pix_s_end:
""" + _ascii_asm("END abort=") + """
pix_s_flags2:
""" + _ascii_asm(" flags=") + """
pix_s_hold:
""" + _ascii_asm(" hold=") + """
pix_s_cack:
""" + _ascii_asm(" centre_ack=") + """
pix_s_rsent:
""" + _ascii_asm(" restore_sent=") + """
pix_s_rcb:
""" + _ascii_asm(" restore_cb=") + """
pix_s_d2ev:
""" + _ascii_asm(" d2ev=") + """
pix_s_endsw:
""" + _ascii_asm(" sw=") + """
pix_s_frame:
""" + _ascii_asm(" frame=") + f"""
pix_move_to:
    @ v13 one position move + follow (pre-position and
    @ target share it).  r0 = x byte, r1 = y byte,
    @ r2 = move log tag, r3 = follow log tag.
    @ -> r0 0 ok / 4 admission-or-refused (caller END,
    @ abort=4) / 8 follow failed (caller centre,
    @ abort=8) / 99 exchange timeout or device status
    @ (caller centre, abort unchanged: pre-v13 mapping).
    @ Records exchange outcome at +0x188.  Preserves
    @ r4-r9.  Placed after the string block so adr.w
    @ pix_s_sp stays in range.
    push.w {{r5, r6, r7, r8, r9, lr}}
    mov r5, r0
    mov r6, r1
    mov r7, r2
    mov r8, r3
    bl pix_payload
    movw r0, #0xf1f1
    add.w r1, r4, #0xb4
    bl pix_exchange
    mov r9, r0
    str r9, [r4, #0x188]
    mov r0, r7
    bl pix_log_puts
    ldr r0, [r4, #0x110]
    bl pix_log_dec
    adr.w r0, pix_s_sp
    movs r1, #2
    bl pix_log_exch
    cmp r9, #1
    beq.w pix_mv_ret4
    cmp r9, #2
    beq.w pix_mv_ret4
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #4
    str r0, [r4, #0x28]
    cmp r9, #0
    bne.w pix_mv_ret99
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w pix_mv_ret99
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #8
    str r0, [r4, #0x28]
    @ expected tgt = -4*x, -4*y (y/z share the y byte)
    lsl r1, r5, #2
    rsbs r1, r1, #0
    lsl r2, r6, #2
    rsbs r2, r2, #0
    mov r0, r8
    bl pix_follow
    cmp r0, #0
    beq.w pix_mv_ret8
    ldr r0, [r4, #0x28]
    orr.w r0, r0, #16
    str r0, [r4, #0x28]
    movs r0, #0
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_mv_ret4:
    movs r0, #4
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_mv_ret8:
    movs r0, #8
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_mv_ret99:
    movs r0, #99
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_hold_verify:
    @ Hold re-verify after the 500 ms settle:
    @ r0 = x byte, r1 = y byte -> r0 1 held / 0 not.
    @ v21 semantics, restored in v23: up to 5 telemetry
    @ reads (100 ms between retries, none before the
    @ first); ONE matching read admits -- exchange ok,
    @ status 0, st22 == 0x40 and tgt == (-4x,-4y,-4y),
    @ no |tgt-meas| gate (v22's <=20 x2 / up-to-10 and
    @ its SETTLE log flush are reverted; header).  No
    @ log write or flush precedes the first read, so
    @ settle -> HOLD -> capture timing is v21's.
    @ Exchange timeout (oc=3, callback may be pending)
    @ fails at once; centre's idle wait handles the
    @ pending slot, never overwrite it.  A HOLD<n> poll
    @ line per read, each flushed (as v21).
    @ Preserves r4-r9.
    push.w {{r5, r6, r7, r8, lr}}
    sub sp, #8
    lsl r5, r0, #2
    rsbs r5, r5, #0
    str r5, [sp]
    lsl r6, r1, #2
    rsbs r6, r6, #0
    str r6, [sp, #4]
    movs r7, #0
pix_hold_loop:
    cmp r7, #5
    bhs.w pix_hold_no
    movw r0, #0xf040
    movs r1, #0
    bl pix_exchange
    mov r8, r0
    bl pix_note_hold
    adr.w r0, pix_s_holdtag
    mov r1, r7
    movs r2, #0
    bl pix_log_poll
    cmp r8, #3
    beq.w pix_hold_no
    cmp r8, #0
    bne.w pix_hold_retry
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w pix_hold_retry
    add.w r0, r4, #0x88
    ldrb r1, [r0, #0x22]
    cmp r1, #0x40
    bne.w pix_hold_retry
    ldrsh r1, [r0]
    ldr r2, [sp]
    cmp r1, r2
    bne.w pix_hold_retry
    ldrsh r1, [r0, #2]
    ldr r2, [sp, #4]
    cmp r1, r2
    bne.w pix_hold_retry
    ldrsh r1, [r0, #4]
    cmp r1, r2
    bne.w pix_hold_retry
    movs r0, #1
    add sp, #8
    pop.w {{r5, r6, r7, r8, pc}}
pix_hold_retry:
    adds r7, #1
    cmp r7, #5
    bhs.w pix_hold_no
    movs r0, #100
    bl pix_delay
    b.w pix_hold_loop
pix_hold_no:
    movs r0, #0
    add sp, #8
    pop.w {{r5, r6, r7, r8, pc}}
pix_s_holdtag:
""" + _ascii_asm("HOLD") + f"""
pix_cap_pending:
    @ -> r0 1 capture pending (idle byte +1/+8/+0xe
    @ nonzero or CAP_BYTE nonzero) / 0 idle.
    @ Preserves r4-r9.
    push.w {{r3, lr}}
{mov32('r3', PIXEL_CAP_STATE)}    ldrb r0, [r3, #1]
    cmp r0, #0
    bne.w pix_pend_yes
    ldrb r0, [r3, #8]
    cmp r0, #0
    bne.w pix_pend_yes
    ldrb r0, [r3, #0xe]
    cmp r0, #0
    bne.w pix_pend_yes
{mov32('r3', PIXEL_CAP_BYTE)}    ldrb r0, [r3]
    cmp r0, #0
    bne.w pix_pend_yes
    movs r0, #0
    pop.w {{r3, pc}}
pix_pend_yes:
    movs r0, #1
    pop.w {{r3, pc}}
pix_cap_defer:
    @ v13 centre/restore guard (Z7 capture_pending):
    @ r0 = 0 centre / 1 restore.  While capture is
    @ pending, poll 100 ms up to 100 polls (10 s),
    @ DEFER line at start, per second, and on
    @ done/timeout, each flushed; silent if already
    @ idle.  On timeout the caller proceeds anyway
    @ (bounded: never wedge the series; pre-v13
    @ behaviour was proceed immediately).  Preserves
    @ r4-r9.
    push.w {{r5, r6, lr}}
    mov r5, r0
    movs r6, #0
    bl pix_cap_pending
    cmp r0, #0
    beq.w pix_defer_done
    adr.w r0, pix_s_defer_none
    bl pix_defer_log
pix_defer_loop:
    cmp r6, #100
    bhs.w pix_defer_timeout
    movs r0, #100
    bl pix_delay
    adds r6, #1
    bl pix_cap_pending
    cmp r0, #0
    beq.w pix_defer_cleared
    @ log every 10 polls: r6 % 10 == 0 via countdown
    @ check on the low digit is overkill; test r6
    @ against 10,20,...,90 by repeated subtraction.
    mov r1, r6
pix_defer_mod:
    cmp r1, #10
    blo.w pix_defer_mod_done
    subs r1, #10
    b.w pix_defer_mod
pix_defer_mod_done:
    cmp r1, #0
    bne.w pix_defer_loop
    adr.w r0, pix_s_defer_none
    bl pix_defer_log
    b.w pix_defer_loop
pix_defer_cleared:
    adr.w r0, pix_s_defer_done_s
    bl pix_defer_log
    b.w pix_defer_done
pix_defer_timeout:
    adr.w r0, pix_s_defer_tout_s
    bl pix_defer_log
pix_defer_done:
    pop.w {{r5, r6, pc}}
pix_defer_log:
    @ r0 = suffix string; r5 = 0 centre / 1 restore,
    @ r6 = polls waited.  Preserves r4-r9.
    push.w {{r7, lr}}
    mov r7, r0
    adr.w r0, pix_s_defer
    bl pix_log_puts
    cmp r5, #0
    bne.w pix_defer_restore_tag
    adr.w r0, pix_s_defer_centre
    b.w pix_defer_tag
pix_defer_restore_tag:
    adr.w r0, pix_s_defer_restore
pix_defer_tag:
    bl pix_log_puts
    mov r0, r7
    bl pix_log_puts
    adr.w r0, pix_s_defer_ms
    bl pix_log_puts
    movs r0, #100
    mul r0, r6, r0
    bl pix_log_dec
    bl pix_log_capst
    adr.w r0, pix_s_defer_capb
    bl pix_log_puts
{mov32('r3', PIXEL_CAP_BYTE)}    ldrb r0, [r3]
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{r7, pc}}
    @ defer strings local (adr.w range).
pix_s_defer:
""" + _ascii_asm("DEFER ") + """
pix_s_defer_centre:
""" + _ascii_asm("centre") + """
pix_s_defer_restore:
""" + _ascii_asm("restore") + """
pix_s_defer_none:
""" + _ascii_asm("") + """
pix_s_defer_done_s:
""" + _ascii_asm(" done") + """
pix_s_defer_tout_s:
""" + _ascii_asm(" timeout") + """
pix_s_defer_ms:
""" + _ascii_asm(" ms=") + """
pix_s_defer_capb:
""" + _ascii_asm(" capb=") + f"""
pix_timer_start:
    @ -> r0 1 started / 0 slot busy; preserves r4-r9.
    @ 25 ms poll (v6; 100 ms could miss a short full
    @ press entirely, and phase2 then never started).
    @ v7: menu/playback exit clear-alls every timer slot
    @ whose +0x14 survive mark is 0 (GuiMe exit calls
    @ clear-all 0x10408F2C); start clears the mark, so
    @ set it after every successful start/rearm or the
    @ poll chain dies silently at the menu boundary
    @ (real camera: CB poll=1 in menu, then nothing).
    push.w {{r5, lr}}
    movs r0, #0x16
    movs r1, #25
    adr.w r2, pix_timer_cb
    adds r2, #1
{call('r3', PIXEL_TIMER_START)}    cmp r0, #0
    beq.w pix_tstart_done
    movs r0, #0x16
    movs r1, #1
{call('r3', PIXEL_TIMER_SETEXTRA)}    movs r0, #1
pix_tstart_done:
    pop.w {{r5, pc}}
pix_timer_stop_ours:
    @ stop only if slot cb is still ours; preserves r4-r9
    push.w {{r5, lr}}
{mov32('r3', PIXEL_TIMER_SLOT)}    ldr r0, [r3, #0x10]
    adr.w r1, pix_timer_cb
    adds r1, #1
    cmp r0, r1
    bne.w pix_tstop_done
    movs r0, #0x16
{call('r3', PIXEL_TIMER_STOP)}pix_tstop_done:
    pop.w {{r5, pc}}
pix_context:
    @ -> r0 ctx: 0 menu root, 2 playback/image-review
    @ root, 1 shooting.  Stock CLEARS the page stack
    @ when leaving menu / playback, so an empty stack IS
    @ live view (2026-12-16).  Records last root/count/
    @ ctx at +0x1c0/+0x1c4/+0x1dc.  Preserves r4-r9.
    push.w {{r5, lr}}
    movs r0, #0
    str r0, [r4, #0x1c0]
    str r0, [r4, #0x1c4]
{mov32('r3', PIXEL_GUI_ROOT)}    ldr r1, [r3]
    cmp r1, #0
    beq.w pix_ctx_shoot
    ldr r2, [r1, #8]
    str r2, [r4, #0x1c4]
    cmp r2, #0
    beq.w pix_ctx_shoot
    ldr r1, [r1, #0xc]
    cmp r1, #0
    beq.w pix_ctx_shoot
    ldr r1, [r1]
    cmp r1, #0
    beq.w pix_ctx_shoot
    ldr r1, [r1]
    str r1, [r4, #0x1c0]
    movw r2, #2
    movt r2, #1
    cmp r1, r2
    beq.w pix_ctx_menu
    uxth r1, r1
    cmp r1, #3
    bne.w pix_ctx_shoot
{mov32('r3', PIXEL_PHASE_BYTE)}    ldrb r1, [r3]
    cmp r1, #1
    beq.w pix_ctx_play
pix_ctx_shoot:
    movs r0, #1
    b.w pix_ctx_done
pix_ctx_menu:
    movs r0, #0
    b.w pix_ctx_done
pix_ctx_play:
    movs r0, #2
pix_ctx_done:
    str r0, [r4, #0x1dc]
    pop.w {{r5, pc}}
pix_shutter_bits:
    @ -> r0 SW0 shutter bits (half/full, both grips)
    push.w {{r3, lr}}
{mov32('r3', PIXEL_SW0)}    ldr r0, [r3]
    mov.w r1, #0xf0000000
    and.w r0, r0, r1
    pop.w {{r3, pc}}
pix_cancel_poll:
    @ v53 unified cancel, AF shape.  -> r0 1 cancel
    @ latched (input bit0, the existing abort=12 exit)
    @ / 0 keep going.  Preserves r4-r9; no log, no IO,
    @ so the 25 ms timer, the worker waits and the cal
    @ yield can all call it.  Rules, in order:
    @ - menu: a non-menu context first sets left_menu
    @   (bit4); only a menu root seen AFTER that cancels
    @   (arming itself exits the menu, and the exit
    @   transition must never self-cancel).  Playback /
    @   image review (ctx 2) never cancels.
    @ - video: photo/video byte nonzero once out of the
    @   menu cancels (arming from the video menu exits
    @   into video live view and cancels on that poll).
    @ - post_clean (bit7, trigger shutter-free 500 ms
    @   done): any half/full level on the physical input
    @   word (0xC1F90DF8, half 0xA0000000 both grips,
    @   full 0x50000000) is a new press and cancels.
    @   Sampling bound, stated plainly: a tap shorter
    @   than the 25 ms poll can be missed whole; a human
    @   tap is far longer.
    @ - before post_clean the keys are ignored HERE
    @   completely (v54).  Armed: half-press focusing --
    @   level, release, repetition, either grip, in any
    @   context -- neither cancels nor latches anything,
    @   so nothing from it can be carried into the series
    @   (bit7 is the only door to a key cancel, and it is
    @   set only after 20 consecutive shutter-free polls;
    @   a half level inside that window just resets the
    @   count in phase 2).  The input handler never eats
    @   half bits either, so stock AF keeps working, and
    @   it still owns the full edges alone: first full
    @   triggers, a second full while owned cancels, a
    @   gate-miss press is poisoned.  Calibration arms
    @   through the same phases, so it reads the same.
    @ Writes are merges, not the stale word: only bit4
    @ (and bit0 on a latch) is ORed into a fresh load, and
    @ a poll that changed nothing stores nothing -- the
    @ input handler's bits1-3, set from another task
    @ while this poll ran, cannot be written back away.
    @ Failure shape is the old one either way: the latch
    @ only ever routes to centre/restore/OFF, never to a
    @ move or a capture, and an exposure in progress is
    @ never cut (callers honour it between frames).
    push.w {{r5, r6, r7, lr}}
    ldr r7, [r4, #0x1a4]
    tst.w r7, #1
    bne.w pix_cx_yes
    bl pix_context
    mov r5, r0
    bl pix_shutter_bits
    mov r6, r0
    str r6, [r4, #0x1b8]
    ldr r7, [r4, #0x1a4]
    tst.w r7, #1
    bne.w pix_cx_yes
    cmp r5, #0
    bne.w pix_cx_out
    tst.w r7, #16
    bne.w pix_cx_latch
    b.w pix_cx_keys
pix_cx_out:
    orr.w r7, r7, #16
{mov32('r3', PIXEL_VIDEO_BYTE)}    ldrb r0, [r3]
    cmp r0, #0
    bne.w pix_cx_latch
pix_cx_keys:
    tst.w r7, #128
    beq.w pix_cx_keep
    cmp r6, #0
    bne.w pix_cx_latch
    b.w pix_cx_keep
pix_cx_latch:
    and.w r7, r7, #16
    orr.w r7, r7, #1
    ldr r0, [r4, #0x1a4]
    orr.w r0, r0, r7
    str r0, [r4, #0x1a4]
    dmb sy
pix_cx_yes:
    movs r0, #1
    pop.w {{r5, r6, r7, pc}}
pix_cx_keep:
    and.w r7, r7, #16
    ldr r0, [r4, #0x1a4]
    orr.w r1, r0, r7
    cmp r1, r0
    beq.w pix_cx_no
    str r1, [r4, #0x1a4]
pix_cx_no:
    movs r0, #0
    pop.w {{r5, r6, r7, pc}}
pix_frame_gate:
    @ -> r0 1 continue / 0 cancel (abort=12).
    @ v11 (real log): half bit 0x80000000 was seen to
    @ reassert hands-off after MOVE0 on the v10 shutter
    @ layer, so half-only used to continue.  v53 is the
    @ deliberate reversal the unified cancel asks for:
    @ post_clean, any half/full level latches cancel in
    @ pix_cancel_poll and this gate refuses at once.
    @ The v10 observation is exactly what the hands-off
    @ camera test has to clear -- if the current shutter
    @ layer still reasserts half by itself, the series
    @ cancels safely (centre/restore/OFF) instead of
    @ shooting, and half-cancel must not ship.  The
    @ bounded 20x25 ms window / SWGATE line stay only as
    @ the unreachable-while-post_clean safety shape.
    @ Last bits kept at +0x1b8 for END.  Worker context.
    @ Preserves r4-r9.
    push.w {{r5, r6, lr}}
    movs r5, #0
    movs r6, #0
pix_fg_loop:
    bl pix_cancel_poll
    cmp r0, #0
    bne.w pix_fg_no
    bl pix_shutter_bits
    str r0, [r4, #0x1b8]
{mov32('r1', 0x50000000)}    tst.w r0, r1
    bne.w pix_fg_no
    adds r6, #1
    cmp r0, #0
    bne.w pix_fg_half
    adds r5, #1
    cmp r5, #4
    bhs.w pix_fg_ok
    b.w pix_fg_bound
pix_fg_half:
    movs r5, #0
pix_fg_bound:
    cmp r6, #20
    bhs.w pix_fg_half_ok
    movs r0, #25
    bl pix_delay
    b.w pix_fg_loop
pix_fg_half_ok:
    adr.w r0, pix_s_swgate
    bl pix_log_puts
    ldr r0, [r4, #0x110]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
pix_fg_ok:
    movs r0, #1
    pop.w {{r5, r6, pc}}
pix_fg_no:
    bl pix_shutter_bits
    str r0, [r4, #0x1b8]
    movs r0, #0
    pop.w {{r5, r6, pc}}
pix_s_swgate:
""" + _ascii_asm("SWGATE half frame=") + f"""
pix_ready_bit:
    @ -> r0 ready word; bit 0x20 gates the release API
    push.w {{r3, lr}}
{mov32('r3', PIXEL_READY_WORD)}    ldr r0, [r3]
    pop.w {{r3, pc}}
pix_disp_log:
    @ v20: append the last dispatcher-install snapshot
    @ " dwhy=<dec> slot=<hex8> sig=<hex8>
    @ tab=<hex8>,<hex8>,<hex8>,<hex8>" (actual values,
    @ state +0x21c..+0x234).  Preserves r4-r9.
    push.w {{lr}}
    adr.w r0, pix_s_dwhy
    bl pix_log_puts
    ldr r0, [r4, #0x21c]
    bl pix_log_dec
    adr.w r0, pix_s_dslot
    bl pix_log_puts
    ldr r0, [r4, #0x220]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_dsig
    bl pix_log_puts
    ldr r0, [r4, #0x224]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_dtab
    bl pix_log_puts
    ldr r0, [r4, #0x228]
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x2c
    bl pix_log_putc
    ldr r0, [r4, #0x22c]
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x2c
    bl pix_log_putc
    ldr r0, [r4, #0x230]
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x2c
    bl pix_log_putc
    ldr r0, [r4, #0x234]
    movs r1, #8
    bl pix_log_hex
    pop.w {{pc}}
pix_disarm_log:
    @ r0 = abort code (9 timer busy, 10 arm timeout,
    @ 13 menu OFF cancel, 14 worker create/no worker):
    @ disarm, auto-OFF + persist,
    @ APPEND the abort line to the accumulated log and
    @ flush it (v6: never truncate ARM/CB/SEEN/PHASE/HB
    @ diagnostics).  Preserves r4.  Never moves sensor.
    push.w {{r5, r6, r7, r8, lr}}
    mov r5, r0
    ldr r6, [r4, #0x1a8]
    ldr r7, [r4, #0x324]
    @ v44: cal identity before the clear below (snap
    @ OR cal_armed: an arm failure can precede the
    @ snapshot), so a cal disarm never gets a normal
    @ banner.  r7 stays the logged snap_cal.
    ldr r0, [r4, #0x320]
    orr.w r8, r7, r0
    movs r0, #0
    str r0, [r4, #0x320]
    str r0, [r4, #0x324]
    str r0, [r4, #0x1a8]
    str r0, [r4, #0x1b0]
    str r0, [r4, #0x1d8]
    str r0, [r4, #0x1fc]
    str r0, [r4, #0xc]
    str r0, [r4, #0x15c]
    str r0, [r4, #0x214]
    ldr r0, [r4, #0x1a4]
    bic.w r0, r0, #255
    str r0, [r4, #0x1a4]
    bl pix_timer_stop_ours
    bl pix_sound_restore
    bl pix_config_write
    adr.w r0, pix_s_armabort
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_armready
    bl pix_log_puts
    ldr r0, [r4, #0x1bc]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armsw
    bl pix_log_puts
    ldr r0, [r4, #0x1b8]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armroot
    bl pix_log_puts
    ldr r0, [r4, #0x1c0]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armcount
    bl pix_log_puts
    ldr r0, [r4, #0x1c4]
    bl pix_log_dec
    adr.w r0, pix_s_armseen
    bl pix_log_puts
    ldr r0, [r4, #0x1d0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_poll
    bl pix_log_puts
    ldr r0, [r4, #0x1d4]
    bl pix_log_dec
    adr.w r0, pix_s_phase
    bl pix_log_puts
    mov r0, r6
    bl pix_log_dec
    adr.w r0, pix_s_ctx
    bl pix_log_puts
    ldr r0, [r4, #0x1dc]
    bl pix_log_dec
    adr.w r0, pix_s_miss
    bl pix_log_puts
    ldr r0, [r4, #0x204]
    bl pix_log_dec
    adr.w r0, pix_s_disp_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x218]
    bl pix_log_dec
    adr.w r0, pix_s_capgate_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x210]
    bl pix_log_dec
    bl pix_disp_log
    adr.w r0, pix_s_armcal
    bl pix_log_puts
    mov r0, r7
    bl pix_log_dec
    adr.w r0, pix_s_armsnd
    bl pix_log_puts
    ldr r0, [r4, #0x1c8]
    bl pix_log_dec
    adr.w r0, pix_s_sndf
    bl pix_log_puts
    ldr r0, [r4, #0x1e0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_why
    bl pix_log_puts
    ldr r0, [r4, #0x1e4]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    @ v44: arm-side result banner (publish-only, safe
    @ from the timer callback: zero stock GUI calls).
    mov r0, r5
    mov r1, r8
    bl pix_hud_disarm
    pop.w {{r5, r6, r7, r8, pc}}
pix_timer_cb:
    @ One-shot poll (25 ms), re-arms itself while armed.
    @ Z7/Z7II semantics: menu ON arms, exit, ONE FULL
    @ PRESS starts the group.  v16 strict: phase 1
    @ advances only on full_owned (rising full press
    @ eaten in shooting ctx, press_ms stamped in the
    @ handler); half bits / gate-miss presses never do.
    @ Phase 2: count 20 shutter-
    @ free polls (500 ms); playback/image review does
    @ NOT reset, only the menu root returns to phase 1.
    @ Phase 3: bounded wait (200 polls, 5 s) for
    @ shooting ctx, shutter still free; expiry hands
    @ over to the worker WAIT (press+30 s bound) instead
    @ of dropping the owned trigger.  A press during
    @ phase 3 never restarts press_ms: eaten second
    @ press = cancel (checked above), gate-miss press
    @ while owned = cancel (handler), half = wait.
    @ Every transition/new seen bit/heartbeat flushes
    @ the accumulated log; ARM with poll=0 and no CB
    @ line proves this callback never ran.  Arm window
    @ 120 s from menu ON.  v9: the series runs in the
    @ worker task, NEVER here -- phase3 is producer only
    @ (running/pending, dmb, signal, return), and while
    @ running this callback only counts (poll/exits): no
    @ context/seen/heartbeat/log, so it cannot race the
    @ worker's per-step log flushes.
    push.w {{r4, r5, lr}}
    adr.w r4, pix_state_lit
    ldr r4, [r4, #4]
    ldr r0, [r4, #0x1d4]
    adds r0, #1
    str r0, [r4, #0x1d4]
    ldr r0, [r4, #0x24]
    cmp r0, #0
    bne.w pix_tcb_running
    bl pix_context
    mov r5, r0
    bl pix_shutter_bits
    str r0, [r4, #0x1b8]
    bl pix_ready_bit
    str r0, [r4, #0x1bc]
    bl pix_seen_update
    ldr r0, [r4, #0x1d4]
    cmp r0, #1
    bne.w pix_tcb_exitpend
    movs r0, #0
    bl pix_log_event
pix_tcb_exitpend:
    @ v10 deferred menu exit: arm success set
    @ exit_pending; this first callback posts the stock
    @ transition exactly once (prep, post, clear, log).
    @ OFF/failure cleared/never set it: menu stays.
    ldr r0, [r4, #0x1fc]
    cmp r0, #0
    beq.w pix_tcb_checks
    movs r0, #0
{call('r3', PIXEL_MENU_PREP)}{mov32('r0', PIXEL_MENU_EXIT_MSG)}    movw r1, #1
    movt r1, #1
{call('r3', PIXEL_MENU_POST)}    movs r0, #0
    str r0, [r4, #0x1fc]
    movs r0, #4
    bl pix_log_event
pix_tcb_checks:
    ldr r0, [r4, #0x1a8]
    cmp r0, #0
    beq.w pix_tcb_exit0
    @ v53/v54: one cancel set for every armed phase (menu
    @ re-entry, video, post-clean half/full level, plus
    @ the handler's second-full-press bit; half before
    @ the trigger is focusing, never a cancel).
    bl pix_cancel_poll
    cmp r0, #0
    beq.w pix_tcb_deadline
    movs r0, #12
    bl pix_disarm_log
    b.w pix_tcb_done
pix_tcb_deadline:
    bl pix_now_ms
    ldr r1, [r4, #0x1ac]
    subs r0, r1, r0
    cmp r0, #0
    ble.w pix_tcb_timeout
    ldr r0, [r4, #0x1e8]
    adds r0, #1
    str r0, [r4, #0x1e8]
    cmp r0, #100
    blo.w pix_tcb_dispatch
    movs r0, #0
    str r0, [r4, #0x1e8]
    bl pix_log_hb
pix_tcb_dispatch:
    ldr r0, [r4, #0x1a8]
    cmp r0, #1
    beq.w pix_tcb_phase1
    cmp r0, #2
    beq.w pix_tcb_phase2
    cmp r0, #3
    beq.w pix_tcb_phase3
    movs r0, #3
    bl pix_log_event
    b.w pix_tcb_done
pix_tcb_phase1:
    @ v16 strict: ONLY the latched eaten full press
    @ (full_owned) triggers; half/full bits in live never
    @ do (a gate-miss press fired a stock frame and is
    @ poisoned -- it must not start the series).
    cmp r5, #1
    bne.w pix_tcb_rearm
    ldr r0, [r4, #0x15c]
    cmp r0, #0
    beq.w pix_tcb_rearm
pix_tcb_press:
    ldr r0, [r4, #0x1bc]
    str r0, [r4, #0x1b4]
    @ press_ms was stamped in the handler at the full
    @ press; only fall back to this poll if it is zero.
    ldr r0, [r4, #0x158]
    cmp r0, #0
    bne.w pix_tcb_press_have
    bl pix_now_ms
    str r0, [r4, #0x158]
pix_tcb_press_have:
    movs r0, #2
    str r0, [r4, #0x1a8]
    movs r0, #0
    str r0, [r4, #0x1b0]
    str r0, [r4, #0x1d8]
    movs r0, #2
    bl pix_log_event
    b.w pix_tcb_rearm
pix_tcb_phase2:
    cmp r5, #0
    beq.w pix_tcb_back1
    ldr r0, [r4, #0x1b8]
    cmp r0, #0
    bne.w pix_tcb_hold
    ldr r0, [r4, #0x1b0]
    adds r0, #1
    str r0, [r4, #0x1b0]
    cmp r0, #20
    blo.w pix_tcb_rearm
    @ v53: shutter clean for the full 500 ms (20 polls,
    @ any half/full level reset the count above) -- from
    @ here, and only here, a new half/full level cancels.
    ldr r0, [r4, #0x1a4]
    orr.w r0, r0, #128
    str r0, [r4, #0x1a4]
    movs r0, #3
    str r0, [r4, #0x1a8]
    movs r0, #0
    str r0, [r4, #0x1d8]
    movs r0, #2
    bl pix_log_event
    b.w pix_tcb_rearm
pix_tcb_hold:
    movs r0, #0
    str r0, [r4, #0x1b0]
    b.w pix_tcb_rearm
pix_tcb_phase3:
    cmp r5, #0
    beq.w pix_tcb_back1
    ldr r0, [r4, #0x1b8]
    cmp r0, #0
    bne.w pix_tcb_wait
    cmp r5, #1
    bne.w pix_tcb_wait
    @ trigger: shooting + shutter-free.  NOT gated on
    @ ready-word bit 0x20: real log 2026-12-16 shows
    @ that word is 1 while pressed, 0 free, 0x20 never
    @ observed at 25 ms polls, so the old gate could
    @ never fire (phase2/3 cycle, abort=13).
    @ Producer only (v9): worker must already exist
    @ (created at arm; never create here).  PHASE line
    @ is logged/flushed BEFORE pending is set, so a
    @ latched/spurious worker wake cannot start the
    @ series (pending still 0) and race this log write.
pix_tcb_produce:
    ldr r0, [r4, #0x1f4]
    cmp r0, #0
    beq.w pix_tcb_no_worker
    movs r0, #0
    str r0, [r4, #0x1a8]
    ldr r0, [r4, #0x1a4]
    bic.w r0, r0, #1
    str r0, [r4, #0x1a4]
    movs r0, #1
    str r0, [r4, #0x24]
    movs r0, #2
    bl pix_log_event
pix_tcb_pend:
    ldrex r0, [r4, #0x1f8]
    orr.w r0, r0, #1
    strex r1, r0, [r4, #0x1f8]
    cmp r1, #0
    bne.w pix_tcb_pend
    dmb sy
    ldr r0, [r4, #0x1f4]
    movs r1, #1
{call('r3', PIXEL_TASK_SIGNAL)}    @ v53: keep the 25 ms poll alive through the worker
    @ series (running branch below only latches cancel);
    @ the worker stops it before clearing running.  A
    @ failed start is ignored, never a disarm: the
    @ worker's own waits and gates still poll.
    bl pix_timer_start
    b.w pix_tcb_done
pix_tcb_wait:
    ldr r0, [r4, #0x1d8]
    adds r0, #1
    str r0, [r4, #0x1d8]
    cmp r0, #200
    blo.w pix_tcb_rearm
    @ bounded phase3 wait expired: hand over to the
    @ worker anyway; its WAIT bounds ctx/admission to
    @ press+30 s (abort=6), so a long review cannot lose
    @ the owned trigger or restart the 7 s origin.
    b.w pix_tcb_produce
pix_tcb_back1:
    @ menu root only (never playback): back to phase 1,
    @ eaten-press latch cleared (fresh press required).
    @ v53: unreachable in the normal shape (a menu root
    @ after left_menu cancels in pix_tcb_checks first);
    @ kept as the safety shape, and it must drop the
    @ post_clean bit too (mask 239 = bits0-3,5-7, left_menu
    @ kept) or the next half level would cancel a fresh
    @ phase 1 -- focusing must stay free there (v54).
    movs r0, #0
    str r0, [r4, #0x15c]
    ldr r0, [r4, #0x1a4]
    bic.w r0, r0, #239
    str r0, [r4, #0x1a4]
    movs r0, #1
    str r0, [r4, #0x1a8]
    movs r0, #0
    str r0, [r4, #0x1b0]
    str r0, [r4, #0x1d8]
    movs r0, #2
    bl pix_log_event
    b.w pix_tcb_rearm
pix_tcb_exit0:
    @ stale cb after disarm/series: log once, no rearm
    ldr r0, [r4, #0x1f0]
    cmp r0, #0
    bne.w pix_tcb_done
    movs r0, #1
    str r0, [r4, #0x1f0]
    movs r0, #3
    bl pix_log_event
    b.w pix_tcb_done
pix_tcb_running:
    @ cb during series: count + v53 cancel latch only --
    @ no seen/log; appending to the log buffer would race
    @ the worker writer, and pix_cancel_poll writes only
    @ the input bits (plus pix_context's last-root/ctx
    @ words, which the worker only reads for log lines).
    @ This is what catches a short half tap, a menu entry
    @ or a video switch during a move, a settle, an
    @ exposure or cal analysis; the worker honours the
    @ latch between frames / rounds, never mid-exposure.
    @ The count lands in the END line (exits=) if it
    @ arrives before END is composed.  Re-arm failure is
    @ ignored (worker gates still poll), never a disarm.
    ldr r0, [r4, #0x1ec]
    adds r0, #1
    str r0, [r4, #0x1ec]
    bl pix_cancel_poll
    bl pix_timer_start
    b.w pix_tcb_done
pix_tcb_timeout:
    movs r0, #10
    bl pix_disarm_log
    b.w pix_tcb_done
pix_tcb_no_worker:
    @ unreachable if arm ensured the worker; fail closed
    @ rather than signal a null client or create here.
    movs r0, #14
    bl pix_disarm_log
    b.w pix_tcb_done
pix_tcb_rearm:
    bl pix_timer_start
    cmp r0, #0
    bne.w pix_tcb_done
    movs r0, #9
    bl pix_disarm_log
pix_tcb_done:
    pop.w {{r4, r5, pc}}
pix_seen_update:
    @ r5 = ctx; last sw/ready at +0x1b8/+0x1bc.
    @ seen bits +0x1d0: 1 shooting 2 half 4 full
    @ 8 ready 16 playback 32 menu.  New bits append a
    @ SEEN line and flush immediately (v6).
    push.w {{r5, lr}}
    movs r0, #0
    cmp r5, #1
    bne.w pix_seen_play
    orr.w r0, r0, #1
    b.w pix_seen_sw
pix_seen_play:
    cmp r5, #2
    bne.w pix_seen_menu
    orr.w r0, r0, #16
    b.w pix_seen_sw
pix_seen_menu:
    orr.w r0, r0, #32
pix_seen_sw:
    ldr r1, [r4, #0x1b8]
    mov.w r2, #0xa0000000
    tst.w r1, r2
    beq.w pix_seen_full
    orr.w r0, r0, #2
pix_seen_full:
    mov.w r2, #0x50000000
    tst.w r1, r2
    bne.w pix_seen_owned
    ldr r1, [r4, #0x15c]
    cmp r1, #0
    beq.w pix_seen_ready
pix_seen_owned:
    orr.w r0, r0, #4
pix_seen_ready:
    ldr r1, [r4, #0x1bc]
    tst.w r1, #1
    beq.w pix_seen_merge
    orr.w r0, r0, #8
pix_seen_merge:
    ldr r1, [r4, #0x1d0]
    mvn.w r2, r1
    and.w r2, r0, r2
    orr.w r0, r0, r1
    str r0, [r4, #0x1d0]
    cmp r2, #0
    beq.w pix_seen_done
    movs r0, #1
    bl pix_log_event
pix_seen_done:
    pop.w {{r5, pc}}
pix_arm_log:
    @ Append ARM line (poll=0) and flush immediately on
    @ arm: if the timer callback never runs, this stays
    @ the only line.  Log buffer was reset at arm entry.
    @ Preserves r4.
    push.w {{r5, lr}}
    bl pix_context
    bl pix_shutter_bits
    str r0, [r4, #0x1b8]
    bl pix_ready_bit
    str r0, [r4, #0x1bc]
    adr.w r0, pix_s_armon
    bl pix_log_puts
    ldr r0, [r4, #0x1bc]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armsw
    bl pix_log_puts
    ldr r0, [r4, #0x1b8]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armroot
    bl pix_log_puts
    ldr r0, [r4, #0x1c0]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armcount
    bl pix_log_puts
    ldr r0, [r4, #0x1c4]
    bl pix_log_dec
    adr.w r0, pix_s_armsnd
    bl pix_log_puts
    ldr r0, [r4, #0x1c8]
    bl pix_log_dec
    adr.w r0, pix_s_sndf
    bl pix_log_puts
    ldr r0, [r4, #0x1e0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_why
    bl pix_log_puts
    ldr r0, [r4, #0x1e4]
    bl pix_log_dec
    adr.w r0, pix_s_poll
    bl pix_log_puts
    ldr r0, [r4, #0x1d4]
    bl pix_log_dec
    adr.w r0, pix_s_ctx
    bl pix_log_puts
    ldr r0, [r4, #0x1dc]
    bl pix_log_dec
    adr.w r0, pix_s_armseen
    bl pix_log_puts
    ldr r0, [r4, #0x1d0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_disp_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x218]
    bl pix_log_dec
    bl pix_disp_log
    adr.w r0, pix_s_armcal
    bl pix_log_puts
    ldr r0, [r4, #0x324]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{r5, pc}}
pix_log_event:
    @ r0 tag code 0 CB 1 SEEN 2 PHASE 3 EXIT 4 MENUEXIT:
    @ one diagnostic line with poll/phase/ctx/root/
    @ count/sw/ready/seen/snd/sndf/why, flush whole
    @ accumulated log.  Preserves r4-r9.
    push.w {{r5, r6, lr}}
    cmp r0, #1
    beq.w pix_ev_seen
    cmp r0, #2
    beq.w pix_ev_phase
    cmp r0, #3
    beq.w pix_ev_exit
    cmp r0, #4
    beq.w pix_ev_menuexit
    adr.w r0, pix_s_tag_cb
    b.w pix_ev_tag
pix_ev_seen:
    adr.w r0, pix_s_tag_seen
    b.w pix_ev_tag
pix_ev_phase:
    adr.w r0, pix_s_tag_phase
    b.w pix_ev_tag
pix_ev_exit:
    adr.w r0, pix_s_tag_exit
    b.w pix_ev_tag
pix_ev_menuexit:
    adr.w r0, pix_s_tag_menuexit
pix_ev_tag:
    bl pix_log_puts
    adr.w r0, pix_s_poll
    bl pix_log_puts
    ldr r0, [r4, #0x1d4]
    bl pix_log_dec
    adr.w r0, pix_s_phase
    bl pix_log_puts
    ldr r0, [r4, #0x1a8]
    bl pix_log_dec
    adr.w r0, pix_s_ctx
    bl pix_log_puts
    ldr r0, [r4, #0x1dc]
    bl pix_log_dec
    adr.w r0, pix_s_armroot
    bl pix_log_puts
    ldr r0, [r4, #0x1c0]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armcount
    bl pix_log_puts
    ldr r0, [r4, #0x1c4]
    bl pix_log_dec
    adr.w r0, pix_s_armsw
    bl pix_log_puts
    ldr r0, [r4, #0x1b8]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armready
    bl pix_log_puts
    ldr r0, [r4, #0x1bc]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_armseen
    bl pix_log_puts
    ldr r0, [r4, #0x1d0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_armsnd
    bl pix_log_puts
    ldr r0, [r4, #0x1c8]
    bl pix_log_dec
    adr.w r0, pix_s_sndf
    bl pix_log_puts
    ldr r0, [r4, #0x1e0]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_why
    bl pix_log_puts
    ldr r0, [r4, #0x1e4]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{r5, r6, pc}}
pix_log_hb:
    @ Heartbeat every 100 polls (2.5 s): short line,
    @ flushed, so a stuck arm still shows poll progress.
    push.w {{lr}}
    adr.w r0, pix_s_tag_hb
    bl pix_log_puts
    adr.w r0, pix_s_poll
    bl pix_log_puts
    ldr r0, [r4, #0x1d4]
    bl pix_log_dec
    adr.w r0, pix_s_phase
    bl pix_log_puts
    ldr r0, [r4, #0x1a8]
    bl pix_log_dec
    adr.w r0, pix_s_armseen
    bl pix_log_puts
    ldr r0, [r4, #0x1d0]
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{pc}}
pix_snd_check:
    @ r0 candidate block -> r0 block or 0, r1 why
    @ (0 ok, 1 ptr out of range, 2 host magic bad);
    @ clobbers r2
    lsrs r1, r0, #28
    cmp r1, #0xc
    bne.w pix_snd_range
    ldr r1, [r0]
{mov32('r2', PIXEL_SND_HOST_MAGIC)}    cmp r1, r2
    beq.w pix_snd_ok
    movs r1, #2
    movs r0, #0
    bx lr
pix_snd_range:
    movs r1, #1
    movs r0, #0
    bx lr
pix_snd_ok:
    movs r1, #0
    bx lr
pix_sound_state:
    @ -> r0 sound host state ptr or 0; why stored at
    @ +0x1e4 (0 found, 1/2 candidate, 3 state magic).
    @ Mirrors sound_host au_block + au_state_get.
    @ r4 = package state; preserves r4-r9.
    push.w {{r5, r6, lr}}
{mov32('r5', PIXEL_SND_OWN_PAGE)}    ldr r0, [r5, #0x28]
    subw r0, r0, #0x9c0
    bl pix_snd_check
    cmp r0, #0
    bne.w pix_snd_have_block
    mov r6, r1
    ldr r0, [r5, #0x24]
    bl pix_snd_check
    cmp r0, #0
    bne.w pix_snd_have_block
    cmp r6, r1
    bhs.w pix_snd_why_store
    mov r6, r1
pix_snd_why_store:
    str r6, [r4, #0x1e4]
    movs r0, #0
    pop.w {{r5, r6, pc}}
pix_snd_have_block:
    movw r1, #{PIXEL_SND_STATE_OFF}
    adds r0, r0, r1
    ldr r1, [r0]
{mov32('r2', PIXEL_SND_STATE_MAGIC)}    cmp r1, r2
    bne.w pix_snd_state_bad
    ldr r1, [r0, #68]
    cmp r1, r2
    bne.w pix_snd_state_bad
    movs r1, #0
    str r1, [r4, #0x1e4]
    pop.w {{r5, r6, pc}}
pix_snd_state_bad:
    movs r1, #3
    str r1, [r4, #0x1e4]
    movs r0, #0
    pop.w {{r5, r6, pc}}
pix_sound_suppress:
    @ Clear host F_ENABLED|F_RETAINED|F_CBSTART and any
    @ queued P_PLAY.  snd: 1 = was enabled (restore
    @ after), 2 = found already disabled (never enable
    @ on restore), 0 = no state (why says which check
    @ failed).  Called at arm and again at series entry:
    @ if the user re-staged sound during the arm window
    @ (host re-enabled), clear again and snapshot that
    @ latest intent; our own earlier clear must not
    @ downgrade snd 1 -> 2.  sndf = flags before clear.
    @ Preserves r4.
    push.w {{r5, lr}}
    ldr r0, [r4, #0x1cc]
    cmp r0, #0
    bne.w pix_snd_sup_have
    bl pix_sound_state
    cmp r0, #0
    beq.w pix_snd_sup_done
    str r0, [r4, #0x1cc]
pix_snd_sup_have:
    ldrb r1, [r0, #16]
    tst.w r1, #1
    beq.w pix_snd_sup_disabled
    str r1, [r4, #0x1e0]
    movs r2, #1
    str r2, [r4, #0x1c8]
    movs r2, #0
    str r2, [r4, #0x1e4]
    b.w pix_snd_sup_clear
pix_snd_sup_disabled:
    ldr r2, [r4, #0x1c8]
    cmp r2, #0
    bne.w pix_snd_sup_clear
    str r1, [r4, #0x1e0]
    movs r2, #2
    str r2, [r4, #0x1c8]
    movs r2, #0
    str r2, [r4, #0x1e4]
pix_snd_sup_clear:
    bic.w r1, r1, #0x13
    strb r1, [r0, #16]
pix_snd_sup_pend:
    ldrex r1, [r0, #44]
    bic.w r1, r1, #1
    strex r2, r1, [r0, #44]
    cmp r2, #0
    bne.w pix_snd_sup_pend
    dmb sy
pix_snd_sup_done:
    pop.w {{r5, pc}}
pix_sound_restore:
    @ Restore F_ENABLED iff snd == 1 (was enabled at
    @ suppress time).  snd/sndf/why stay for the log;
    @ the next arm resets them.  Preserves r4.
    push.w {{r5, lr}}
    ldr r0, [r4, #0x1cc]
    cmp r0, #0
    beq.w pix_snd_res_done
    ldr r1, [r4, #0x1c8]
    cmp r1, #1
    bne.w pix_snd_res_clear
    ldrb r1, [r0, #16]
    orr.w r1, r1, #1
    strb r1, [r0, #16]
    dmb sy
pix_snd_res_clear:
    movs r0, #0
    str r0, [r4, #0x1cc]
pix_snd_res_done:
    pop.w {{r5, pc}}
pix_s_armabort:
""" + _ascii_asm("PIXEL3 ARM abort=") + """
pix_s_armon:
""" + _ascii_asm("PIXEL3 ARM on ready=") + """
pix_s_armready:
""" + _ascii_asm(" ready=") + """
pix_s_armsw:
""" + _ascii_asm(" sw=") + """
pix_s_armroot:
""" + _ascii_asm(" root=") + """
pix_s_armcount:
""" + _ascii_asm(" count=") + """
pix_s_armsnd:
""" + _ascii_asm(" snd=") + """
pix_s_armseen:
""" + _ascii_asm(" seen=") + """
pix_s_armcal:
""" + _ascii_asm(" cal=") + """
pix_s_sndf:
""" + _ascii_asm(" sndf=") + """
pix_s_why:
""" + _ascii_asm(" why=") + """
pix_s_dwhy:
""" + _ascii_asm(" dwhy=") + """
pix_s_dslot:
""" + _ascii_asm(" slot=") + """
pix_s_dsig:
""" + _ascii_asm(" sig=") + """
pix_s_dtab:
""" + _ascii_asm(" tab=") + """
pix_s_poll:
""" + _ascii_asm(" poll=") + """
pix_s_phase:
""" + _ascii_asm(" phase=") + """
pix_s_ctx:
""" + _ascii_asm(" ctx=") + """
pix_s_miss:
""" + _ascii_asm(" miss=") + """
pix_s_exits:
""" + _ascii_asm(" exits=") + """
pix_s_tag_cb:
""" + _ascii_asm("CB") + """
pix_s_tag_seen:
""" + _ascii_asm("SEEN") + """
pix_s_tag_phase:
""" + _ascii_asm("PHASE") + """
pix_s_tag_exit:
""" + _ascii_asm("EXIT") + """
pix_s_tag_hb:
""" + _ascii_asm("HB") + """
pix_s_tag_menuexit:
""" + _ascii_asm("MENUEXIT") + f"""
pix_s_disp_lit:
    .word 0x5049584c, pix_s_disp
pix_s_capgate_lit:
    .word 0x5049584c, pix_s_capgate
pix_state_lit:
    .word 0x5049584c, state
    .balign 4
pix_get:
    @ r0 id -> r0 value; preserves r4-r9
    push.w {{r5, lr}}
{call('r3', PIXEL_GET)}    pop.w {{r5, pc}}
pix_set_verify:
    @ r0 id r1 target -> r0 ok; preserves r4-r9
    push.w {{r5, r6, r7, lr}}
    mov r5, r0
    mov r6, r1
{call('r3', PIXEL_SET)}    cmp r0, #1
    bne.w pix_sv_no
    movs r7, #0
pix_sv_loop:
    cmp r7, #50
    bhs.w pix_sv_no
    mov r0, r5
    bl pix_get
    cmp r0, r6
    beq.w pix_sv_yes
    movs r0, #20
    bl pix_delay
    adds r7, #1
    b.w pix_sv_loop
pix_sv_yes:
    movs r0, #1
    pop.w {{r5, r6, r7, pc}}
pix_sv_no:
    movs r0, #0
    pop.w {{r5, r6, r7, pc}}
pix_s_set_lit:
    .word 0x5049584c, pix_s_set
pix_s_id_lit:
    .word 0x5049584c, pix_s_id
pix_s_orig_lit:
    .word 0x5049584c, pix_s_orig
pix_s_tgt2_lit:
    .word 0x5049584c, pix_s_tgt2
pix_s_ok_lit:
    .word 0x5049584c, pix_s_ok
pix_log_set:
    @ v22, kept in v23: id/orig/tgt/ok strings via
    @ marker literals (hold-verify growth had pushed
    @ direct adr.w past 4095; keystone wraps silently).
    @ Log addressing only, outside the frame loop.
    @ r0 tag r1 idx r2 id r3 orig, stack target/ok via state scratch 0x128/0x12c
    push.w {{r5, r6, r7, r8, lr}}
    mov r5, r1
    mov r6, r2
    mov r7, r3
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_id_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    mov r0, r6
    movs r1, #4
    bl pix_log_hex
    adr.w r0, pix_s_orig_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    mov r0, r7
    bl pix_log_dec
    adr.w r0, pix_s_tgt2_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x128]
    bl pix_log_dec
    adr.w r0, pix_s_ok_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    ldr r0, [r4, #0x12c]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{r5, r6, r7, r8, pc}}
pix_settings_prep:
    @ -> r0 ok. Admission + bracketing + settings.
    push.w {{r5, r6, r7, r8, r9, lr}}
    movs r0, #0
    str r0, [r4, #0x114]
    str r0, [r4, #0x10c]
    str r0, [r4, #0xed4]
    @ record area/size/bracketing
    movw r0, #0x402
    bl pix_get
    mov r5, r0
    movw r0, #0x502
    bl pix_get
    mov r6, r0
    movw r0, #0x56b
    bl pix_get
    mov r7, r0
    adr.w r0, pix_s_info_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    mov r0, r5
    bl pix_log_dec
    adr.w r0, pix_s_size_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    mov r0, r6
    bl pix_log_dec
    adr.w r0, pix_s_bracket_lit
    ldr r0, [r0, #4]
    bl pix_log_puts
    mov r0, r7
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    cmp r7, #0
    beq.w pix_prep_adm
    @ v44: remember WHY abort=5 (bracketing on) for
    @ the result banner; admission/set failures leave
    @ the flag 0 and read as settings.
    movs r0, #1
    str r0, [r4, #0xed4]
    b.w pix_prep_no
pix_prep_adm:
    bl pix_cap_admission
    cmp r0, #0
    beq.w pix_prep_no
    movs r5, #0
pix_prep_loop:
    cmp r5, #10
    bhs.w pix_prep_yes
    @ via lit: pix_set_table is at the adr.w range
    @ limit from here (v20 code growth wrapped it)
    adr.w r0, pix_set_table_lit
    ldr r0, [r0, #4]
    add.w r0, r0, r5, lsl #2
    ldrh r6, [r0]
    ldrh r7, [r0, #2]
    mov r0, r6
    bl pix_get
    mov r8, r0
    add.w r0, r4, #0x130
    str r8, [r0, r5, lsl #2]
    @ sentinel targets
    movw r0, #0xfffe
    cmp r7, r0
    beq.w pix_prep_vr
    movw r0, #0xffff
    cmp r7, r0
    beq.w pix_prep_guard
    b.w pix_prep_target
pix_prep_vr:
    cmp r8, #0
    bne.w pix_prep_keep
    movs r7, #1
    b.w pix_prep_target
pix_prep_guard:
    cmp r8, #2
    bne.w pix_prep_keep
    movs r7, #1
    b.w pix_prep_target
pix_prep_keep:
    mov r7, r8
pix_prep_target:
    add.w r0, r4, #0x160
    str r7, [r0, r5, lsl #2]
    str r7, [r4, #0x128]
    cmp r8, r7
    beq.w pix_prep_same
    mov r0, r6
    mov r1, r7
    bl pix_set_verify
    mov r9, r0
    cmp r9, #0
    beq.w pix_prep_logfail
    ldr r0, [r4, #0x114]
    movs r1, #1
    lsl r1, r1, r5
    orr.w r0, r0, r1
    str r0, [r4, #0x114]
    b.w pix_prep_log
pix_prep_same:
    movs r9, #1
pix_prep_log:
    str r9, [r4, #0x12c]
    adr.w r0, pix_s_set_lit
    ldr r0, [r0, #4]
    mov r1, r5
    mov r2, r6
    mov r3, r8
    bl pix_log_set
    adds r5, #1
    b.w pix_prep_loop
pix_prep_logfail:
    str r9, [r4, #0x12c]
    adr.w r0, pix_s_set_lit
    ldr r0, [r0, #4]
    mov r1, r5
    mov r2, r6
    mov r3, r8
    bl pix_log_set
pix_prep_no:
    movs r0, #0
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_prep_yes:
    movs r0, #1
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_s_rset:
""" + _ascii_asm("RSET") + f"""
pix_set_table_lit:
    .word 0x5049584c, pix_set_table
pix_s_info_lit:
    .word 0x5049584c, pix_s_info
pix_s_size_lit:
    .word 0x5049584c, pix_s_size
pix_s_bracket_lit:
    .word 0x5049584c, pix_s_bracket
pix_settings_restore:
    push.w {{r5, r6, r7, r8, r9, lr}}
    movs r5, #9
pix_rset_loop:
    ldr r0, [r4, #0x114]
    movs r1, #1
    lsl r1, r1, r5
    tst.w r0, r1
    beq.w pix_rset_next
    adr.w r0, pix_set_table_lit
    ldr r0, [r0, #4]
    add.w r0, r0, r5, lsl #2
    ldrh r6, [r0]
    add.w r0, r4, #0x130
    ldr r7, [r0, r5, lsl #2]
    add.w r0, r4, #0x160
    ldr r8, [r0, r5, lsl #2]
    str r7, [r4, #0x128]
    mov r0, r6
    bl pix_get
    cmp r0, r8
    bne.w pix_rset_skip
    mov r0, r6
    mov r1, r7
    bl pix_set_verify
    mov r9, r0
    b.w pix_rset_log
pix_rset_skip:
    movs r9, #0
pix_rset_log:
    str r9, [r4, #0x12c]
    adr.w r0, pix_s_rset
    mov r1, r5
    mov r2, r6
    mov r3, r8
    bl pix_log_set
    ldr r0, [r4, #0x114]
    movs r1, #1
    lsl r1, r1, r5
    mvn.w r1, r1
    and.w r0, r0, r1
    str r0, [r4, #0x114]
pix_rset_next:
    cmp r5, #0
    beq.w pix_rset_done
    subs r5, #1
    b.w pix_rset_loop
pix_rset_done:
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_cap_admission:
    push.w {{r5, lr}}
{mov32('r3', PIXEL_CAP_SLOT)}    ldr r0, [r3]
    cmp r0, #0
    bne.w pix_adm_no
{mov32('r3', PIXEL_CAP_STATE)}    ldrb r0, [r3, #1]
    cmp r0, #0
    bne.w pix_adm_no
    ldrb r0, [r3, #8]
    cmp r0, #0
    bne.w pix_adm_no
    ldrb r0, [r3, #0xe]
    cmp r0, #0
    bne.w pix_adm_no
{mov32('r3', PIXEL_CAP_BYTE)}    ldrb r0, [r3]
    cmp r0, #1
    beq.w pix_adm_no
    @ no ready-word gate (see phase3): word is 0 with
    @ shutter free; the release API itself decides and
    @ CAP ret is logged either way.
    movs r0, #1
    pop.w {{r5, pc}}
pix_adm_no:
    movs r0, #0
    pop.w {{r5, pc}}
pix_capture:
    @ -> r0 ok; preserves r4-r9 (r7 poll count, r8
    @ polls-in-second, r9 seconds for CAPWAIT, all
    @ saved/restored).  Wait: 400x50 ms (v13 Z7 poll;
    @ same 20 s bound, not Tv+15 s) for cb flag +
    @ idle bytes zero + ev 0x04100038 (EG contract
    @ above; r1 is logged, stock always passes 0).
    push.w {{r5, r6, r7, r8, r9, lr}}
    bl pix_cap_admission
    cmp r0, #0
    beq.w pix_cap_no
    add.w r5, r4, #0x190
    movs r0, #0
    movs r1, #5
pix_cap_zero:
    str r0, [r5], #4
    subs r1, #1
    bne.w pix_cap_zero
    add.w r5, r4, #0x190
    movs r0, #1
    strb r0, [r5, #1]
    str r0, [r5, #0xc]
    str r0, [r5, #0x10]
    movs r0, #0
    str r0, [r4, #0x118]
    str r0, [r4, #0x11c]
    str r0, [r4, #0x120]
    adr.w r0, pix_s_cap
    bl pix_log_puts
    ldr r0, [r4, #0x110]
    bl pix_log_dec
    adr.w r0, pix_s_cappre
    bl pix_log_puts
    bl pix_log_write
    mov r0, r5
    @ cap_cb via marker literal: v13 growth pushed it
    @ out of adr.w range from here (keystone wraps).
    adr.w r1, pix_cap_cb_lit
    ldr r1, [r1, #4]
    adds r1, #1
    @ v19 own_capture: only around our release call, so
    @ the firmware capgate lets the own frames pass
    movs r3, #1
    str r3, [r4, #0x214]
    dmb sy
{call('r3', PIXEL_RELEASE)}    movs r3, #0
    str r3, [r4, #0x214]
    dmb sy
    str r0, [r4, #0x124]
    mov r6, r0
    adr.w r0, pix_s_cap
    bl pix_log_puts
    ldr r0, [r4, #0x110]
    bl pix_log_dec
    adr.w r0, pix_s_ret
    bl pix_log_puts
    mov r0, r6
    bl pix_log_dec
    adr.w r0, pix_s_ready
    bl pix_log_puts
    bl pix_ready_bit
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    cmp r6, #0
    bne.w pix_cap_no
    movs r7, #0
    movs r8, #0
    movs r9, #0
pix_cap_wait:
    @ v53: latch-only during the exposure (50 ms here,
    @ 25 ms timer alongside); the frame always finishes,
    @ the frame loop honours the latch right after.
    bl pix_cancel_poll
    cmp r7, #400
    bhs.w pix_cap_no
    ldr r0, [r4, #0x118]
    cmp r0, #0
    beq.w pix_cap_delay
{mov32('r3', PIXEL_CAP_STATE)}    ldrb r0, [r3, #1]
    cmp r0, #0
    bne.w pix_cap_delay
    ldrb r0, [r3, #8]
    cmp r0, #0
    bne.w pix_cap_delay
    ldrb r0, [r3, #0xe]
    cmp r0, #0
    bne.w pix_cap_delay
    ldr r0, [r4, #0x11c]
    movw r1, #0x38
    movt r1, #0x410
    cmp r0, r1
    bne.w pix_cap_no
pix_cap_yes:
    adr.w r0, pix_s_capdone
    bl pix_log_puts
    ldr r0, [r4, #0x11c]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_capr1
    bl pix_log_puts
    ldr r0, [r4, #0x120]
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    movs r0, #1
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_cap_delay:
    movs r0, #50
    bl pix_delay
    adds r7, #1
    cmp r7, #400
    bhs.w pix_cap_wait
    adds r8, #1
    cmp r8, #20
    bne.w pix_cap_wait
    movs r8, #0
    adds r9, #1
    bl pix_capwait_log
    b.w pix_cap_wait
pix_cap_no:
    adr.w r0, pix_s_capfail
    bl pix_log_puts
    ldr r0, [r4, #0x11c]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_capr1
    bl pix_log_puts
    ldr r0, [r4, #0x120]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_capflag
    bl pix_log_puts
    ldr r0, [r4, #0x118]
    bl pix_log_dec
    bl pix_log_capst
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    movs r0, #0
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_log_capst:
    @ append " st=<+1>,<+8>,<+0xe>" hex bytes;
    @ preserves r4-r9 (log helpers + r3 scratch).
    push.w {{lr}}
    adr.w r0, pix_s_capst
    bl pix_log_puts
{mov32('r3', PIXEL_CAP_STATE)}    ldrb r0, [r3, #1]
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x2c
    bl pix_log_putc
    ldrb r0, [r3, #8]
    movs r1, #2
    bl pix_log_hex
    movs r0, #0x2c
    bl pix_log_putc
    ldrb r0, [r3, #0xe]
    movs r1, #2
    bl pix_log_hex
    pop.w {{pc}}
pix_capwait_log:
    @ v12 per-second heartbeat, flushed immediately:
    @ CAPWAIT frame=<n> t=<s> flag= ev= r1= st=
    @ ready= sw= ; preserves r4-r9.
    push.w {{lr}}
    adr.w r0, pix_s_capwait
    bl pix_log_puts
    ldr r0, [r4, #0x110]
    bl pix_log_dec
    adr.w r0, pix_s_capt
    bl pix_log_puts
    mov r0, r9
    bl pix_log_dec
    adr.w r0, pix_s_cwflag
    bl pix_log_puts
    ldr r0, [r4, #0x118]
    bl pix_log_dec
    adr.w r0, pix_s_capev
    bl pix_log_puts
    ldr r0, [r4, #0x11c]
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_cwr1
    bl pix_log_puts
    ldr r0, [r4, #0x120]
    movs r1, #8
    bl pix_log_hex
    bl pix_log_capst
    adr.w r0, pix_s_capready
    bl pix_log_puts
    bl pix_ready_bit
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_capsw
    bl pix_log_puts
    bl pix_shutter_bits
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{pc}}
    @ heartbeat strings local: cap-block strings are
    @ >4095B from here, adr.w would wrap into code.
pix_s_capwait:
""" + _ascii_asm("CAPWAIT frame=") + """
pix_s_capt:
""" + _ascii_asm(" t=") + """
pix_s_cwflag:
""" + _ascii_asm(" flag=") + """
pix_s_capev:
""" + _ascii_asm(" ev=") + """
pix_s_cwr1:
""" + _ascii_asm(" r1=") + """
pix_s_capst:
""" + _ascii_asm(" st=") + """
pix_s_capready:
""" + _ascii_asm(" ready=") + """
pix_s_capsw:
""" + _ascii_asm(" sw=") + f"""
pix_cap_cb_lit:
    .word 0x5049584c, pix_cap_cb
    @ cap strings local (v13: pix_capture adr.w range).
pix_s_cap:
""" + _ascii_asm("CAP") + """
pix_s_cappre:
""" + _ascii_asm(" pre\n") + """
pix_s_ret:
""" + _ascii_asm(" ret=") + """
pix_s_capdone:
""" + _ascii_asm("CAPDONE ev=") + """
pix_s_capfail:
""" + _ascii_asm("CAPFAIL ev=") + """
pix_s_ready:
""" + _ascii_asm(" ready=") + """
pix_s_capflag:
""" + _ascii_asm(" flag=") + """
pix_s_capr1:
""" + _ascii_asm(" r1=") + f"""
pix_wait_trigger:
    @ Post-trigger settle.  -> r0 1 ready / 0 timeout /
    @ 2 new full press.  Ready = elapsed >= snap delay
    @ ms (+0x2ec, v21; 7000 default) from
    @ press_ms (+0x158, stamped in the input handler at
    @ the eaten full press; v16 strict full_owned
    @ trigger) AND capture admission idle (pix_cap_
    @ admission: cap slot 0, idle bytes 0, CAP_BYTE
    @ != 1) AND shooting context (ctx == 1; image
    @ review ctx=2 / menu ctx=0 keep waiting).  Poll
    @ 100 ms, WAIT line at start + per second + on
    @ done/timeout/touched, each flushed.  Bound
    @ delay+23000 ms from press.  v53: the full
    @ pix_cancel_poll set cancels here too (the delay is
    @ post_clean, so a new half level counts; menu
    @ re-entry and video count, playback keeps waiting).
    @ press_ms == 0 (unreachable via the
    @ timer producer) starts the settle from now.
    @ Worker context; preserves r4-r9.
    push.w {{r5, r6, r7, r8, r9, lr}}
    sub sp, #16
    ldr r5, [r4, #0x158]
    cmp r5, #0
    bne.w pix_wait_have_press
    bl pix_now_ms
    mov r5, r0
    str r5, [r4, #0x158]
pix_wait_have_press:
    ldr r0, [r4, #0x2ec]
    cmp r0, #0
    bne.w pix_wait_delay_ok
    movw r0, #7000
pix_wait_delay_ok:
    str r0, [sp, #4]
    movs r0, #-1
    str r0, [r4, #0xed0]
    movs r6, #0
pix_wait_loop:
    bl pix_now_ms
    subs r7, r0, r5
    bl pix_cap_admission
    mov r8, r0
    bl pix_context
    mov r9, r0
    bl pix_shutter_bits
    str r0, [sp]
    bl pix_cancel_poll
    cmp r0, #0
    bne.w pix_wait_touched
    @ v44: countdown / preparing banner, republished
    @ only when the displayed second changes (the host
    @ also no-ops an identical republish).  Rendering
    @ still waits for a stock commit: on a perfectly
    @ still live view the digit can lag or skip --
    @ accepted, no foreign timer, no commit of ours.
    mov r0, r7
    ldr r1, [sp, #4]
    bl pix_hud_wait
    ldr r1, [sp, #4]
    cmp r7, r1
    blo.w pix_wait_notready
    cmp r8, #1
    bne.w pix_wait_notready
    cmp r9, #1
    bne.w pix_wait_notready
    adr.w r0, pix_s_wtrig_done
    bl pix_wait_log
    movs r0, #1
    add sp, #16
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_wait_touched:
    adr.w r0, pix_s_wtrig_touched
    bl pix_wait_log
    movs r0, #2
    add sp, #16
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_wait_notready:
    ldr r1, [sp, #4]
    movw r2, #23000
    adds r1, r1, r2
    cmp r7, r1
    bhs.w pix_wait_timeout
    cmp r6, #0
    bne.w pix_wait_sleep
    adr.w r0, pix_s_wtrig_none
    bl pix_wait_log
    movs r6, #10
pix_wait_sleep:
    movs r0, #100
    bl pix_delay
    subs r6, #1
    b.w pix_wait_loop
pix_wait_timeout:
    adr.w r0, pix_s_wtrig_tout
    bl pix_wait_log
    movs r0, #0
    add sp, #16
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_wait_log:
    @ r0 = suffix; r7 elapsed ms, r8 adm, r9 ctx,
    @ caller [sp] = shutter bits (here [sp,#8] after
    @ the push).  Preserves r4-r9.
    push.w {{r5, lr}}
    mov r5, r0
    adr.w r0, pix_s_wtrig
    bl pix_log_puts
    mov r0, r5
    bl pix_log_puts
    adr.w r0, pix_s_wtrig_ms
    bl pix_log_puts
    mov r0, r7
    bl pix_log_dec
    adr.w r0, pix_s_wtrig_adm
    bl pix_log_puts
    mov r0, r8
    bl pix_log_dec
    adr.w r0, pix_s_wtrig_ctx
    bl pix_log_puts
    mov r0, r9
    bl pix_log_dec
    bl pix_log_capst
    adr.w r0, pix_s_wtrig_capb
    bl pix_log_puts
{mov32('r3', PIXEL_CAP_BYTE)}    ldrb r0, [r3]
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_wtrig_sw
    bl pix_log_puts
    ldr r0, [sp, #8]
    movs r1, #8
    bl pix_log_hex
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    pop.w {{r5, pc}}
    @ WAIT strings local (adr.w range).
pix_s_wtrig:
""" + _ascii_asm("WAIT") + """
pix_s_wtrig_none:
""" + _ascii_asm("") + """
pix_s_wtrig_done:
""" + _ascii_asm(" done") + """
pix_s_wtrig_tout:
""" + _ascii_asm(" timeout") + """
pix_s_wtrig_touched:
""" + _ascii_asm(" touched") + """
pix_s_wtrig_ms:
""" + _ascii_asm(" ms=") + """
pix_s_wtrig_adm:
""" + _ascii_asm(" adm=") + """
pix_s_wtrig_ctx:
""" + _ascii_asm(" ctx=") + """
pix_s_wtrig_capb:
""" + _ascii_asm(" capb=") + """
pix_s_wtrig_sw:
""" + _ascii_asm(" sw=") + f"""
pix_ensure_worker:
    @ r4 = state -> r0 0 worker ready / 1 creation failed.
    @ Lazy at arm (menu action), idempotent; replicates
    @ sound_host au_ensure_consumer / loader register_client
    @ shape exactly (client 0x60 zeroed, descriptor template
    @ 0x1c copied to client+0x40 + dcache clean, name
    @ "Z6PIXEL" at client+0x50, [client+0x5c] = -1,
    @ event create, cb pix_worker_cb|1 + mask 1, task
    @ create with entry 0x10170cec, task start, same
    @ cleanup calls).  Client published to +0x1f4 only
    @ after registration succeeds, so the timer producer
    @ can never signal a half-initialised client.  Failure
    @ leaves +0x1f4 = 0; the next arm retries (no timer,
    @ no queue).  Preserves r4.
    push.w {{r5, r6, lr}}
    ldr r0, [r4, #0x1f4]
    cmp r0, #0
    bne.w pix_worker_ok
    movs r0, #0x60
    movs r1, #0
{call('r3', PIXEL_MALLOC)}    cmp r0, #0
    beq.w pix_worker_fail
    mov r5, r0
    movs r1, #0
    movs r2, #0x60
pix_worker_zero:
    subs r2, #4
    str r1, [r5, r2]
    bne.w pix_worker_zero
    add.w r0, r5, #0x40
{mov32('r1', PIXEL_TASK_DESC_TEMPLATE)}    movs r2, #0x1c
pix_worker_copy:
    subs r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne.w pix_worker_copy
    movs r1, #0x1c
{call('r3', PIXEL_DCACHE_CLEAN)}    movw r0, #0x365a
    movt r0, #0x4950
    str r0, [r5, #0x50]
    movw r0, #0x4558
    movt r0, #0x004c
    str r0, [r5, #0x54]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{call('r3', PIXEL_TASK_EVENT_CREATE)}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble.w pix_worker_reg_fail
    adr.w r0, pix_worker_cb
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{mov32('r1', PIXEL_TASK_ENTRY | 1)}    add.w r2, r5, #0x40
{call('r3', PIXEL_TASK_CREATE)}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble.w pix_worker_cleanup2
    cmp r6, #0
    bne.w pix_worker_cleanup1
    mov r0, r5
{call('r3', PIXEL_TASK_START)}    cmp r0, #0
    bne.w pix_worker_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #0x1f4]
    dmb sy
pix_worker_ok:
    movs r0, #0
    pop.w {{r5, r6, pc}}
pix_worker_cleanup1:
    ldr r0, [r5]
{call('r3', PIXEL_TASK_DELETE)}    cmp r0, #0
    bne.w pix_worker_reg_fail
    movs r0, #0
    str r0, [r5]
pix_worker_cleanup2:
    ldr r0, [r5, #0x20]
{call('r3', PIXEL_TASK_EVENT_DELETE)}    cmp r0, #0
    bne.w pix_worker_reg_fail
    movs r0, #0
    str r0, [r5, #0x20]
pix_worker_reg_fail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
pix_worker_fail:
    movs r0, #1
    pop.w {{r5, r6, pc}}
pix_worker_cb:
    @ Worker task callback (bits in r0 ignored; trampoline
    @ holds client in r4, event obj in r5 -- preserved).
    @ Drain pending until empty; pending is authoritative
    @ (a signal latched during the series re-runs this and
    @ finds pending 0).  Runs the whole series + auto-OFF
    @ + config write here, then clears running LAST.
    push.w {{r4, r5, lr}}
    adr.w r4, pix_worker_state_lit
    ldr r4, [r4, #4]
pix_worker_drain:
    ldrex r5, [r4, #0x1f8]
    cmp r5, #0
    beq.w pix_worker_done
    movs r0, #0
    strex r1, r0, [r4, #0x1f8]
    cmp r1, #0
    bne.w pix_worker_drain
    dmb sy
    ldr r0, [r4, #0x324]
    cmp r0, #0
    beq.w pix_worker_normal
    ldr r0, [r4, #0xec0]
    cmp r0, #0
    beq.w pix_worker_cal_fail
    bl pix_cal_run_glue
    str r0, [r4, #0x328]
    bl pix_ui_hold
    b.w pix_worker_after
pix_worker_cal_fail:
    movs r0, #3
    str r0, [r4, #0x328]
    movw r0, #2004
    bl pix_ui_show
    bl pix_ui_hold
    b.w pix_worker_after
pix_worker_normal:
    bl pix_step2
pix_worker_after:
    @ v53: stop the series cancel poll before running
    @ clears (a cb already in flight can only latch into
    @ a finished series or log the one stale EXIT).
    bl pix_timer_stop_ours
    movs r0, #0
    str r0, [r4, #0xc]
    str r0, [r4, #0x320]
    str r0, [r4, #0xec4]
    str r0, [r4, #0x15c]
    bl pix_config_write
    dmb sy
    movs r0, #0
    str r0, [r4, #0x24]
    b.w pix_worker_drain
pix_worker_done:
    pop.w {{r4, r5, pc}}
pix_worker_state_lit:
    .word 0x5049584c, state
    .balign 4
pix_cal_fold:
    @ r0 char -> folded uppercase; clobbers r0 only
    cmp r0, #0x61
    blo.w pix_cal_fold_done
    cmp r0, #0x7a
    bhi.w pix_cal_fold_done
    subs r0, #0x20
pix_cal_fold_done:
    bx lr
pix_cal_name_cmp:
    @ r0 = a name, r1 = b name (16B zero-padded) ->
    @ r0 -1/0/1, ASCII case-folded.  Preserves r4-r9.
    push.w {{r5, r6, r7, lr}}
    mov r5, r0
    mov r6, r1
    movs r7, #0
pix_cal_cmp_loop:
    cmp r7, #16
    bhs.w pix_cal_cmp_eq
    ldrb r0, [r5, r7]
    bl pix_cal_fold
    mov r2, r0
    ldrb r0, [r6, r7]
    bl pix_cal_fold
    cmp r2, r0
    blo.w pix_cal_cmp_lt
    bhi.w pix_cal_cmp_gt
    cmp r2, #0
    beq.w pix_cal_cmp_eq
    adds r7, #1
    b.w pix_cal_cmp_loop
pix_cal_cmp_lt:
    movs r0, #-1
    pop.w {{r5, r6, r7, pc}}
pix_cal_cmp_gt:
    movs r0, #1
    pop.w {{r5, r6, r7, pc}}
pix_cal_cmp_eq:
    movs r0, #0
    pop.w {{r5, r6, r7, pc}}
pix_cal_record_copy:
    @ r0 = dst record (40B), r1 = scandir entry,
    @ r2 = sub idx.  Copies name/attr/date/time/size
    @ only.  Date/time/size assembled bytewise (entry
    @ alignment is the FILESVC stack's, not assumed).
    @ Preserves r4-r9.  Callback-safe: no calls except
    @ none at all.
    push.w {{r5, r6, r7, lr}}
    mov r5, r0
    mov r6, r1
    str r2, [r5, #16]
    movs r7, #0
pix_cal_rc_zero:
    cmp r7, #16
    bhs.w pix_cal_rc_name
    movs r0, #0
    strb r0, [r5, r7]
    adds r7, #1
    b.w pix_cal_rc_zero
pix_cal_rc_name:
    movs r7, #0
pix_cal_rc_name_loop:
    cmp r7, #13
    bhs.w pix_cal_rc_fields
    ldrb r0, [r6, r7]
    cmp r0, #0
    beq.w pix_cal_rc_fields
    strb r0, [r5, r7]
    adds r7, #1
    b.w pix_cal_rc_name_loop
pix_cal_rc_fields:
    ldrb r0, [r6, #0x20e]
    str r0, [r5, #20]
    ldrb r0, [r6, #0x210]
    ldrb r1, [r6, #0x211]
    orr.w r0, r0, r1, lsl #8
    str r0, [r5, #24]
    ldrb r0, [r6, #0x212]
    ldrb r1, [r6, #0x213]
    orr.w r0, r0, r1, lsl #8
    str r0, [r5, #28]
    movs r7, #0
pix_cal_rc_size:
    cmp r7, #8
    bhs.w pix_cal_rc_done
    add.w r0, r6, #0x218
    ldrb r0, [r0, r7]
    add.w r1, r5, #32
    strb r0, [r1, r7]
    adds r7, #1
    b.w pix_cal_rc_size
pix_cal_rc_done:
    pop.w {{r5, r6, r7, pc}}
pix_cal_cb:
    @ v27 scandir callback: runs in the FILESVC task.
    @ COPY ONLY: validate + copy entry fields into the
    @ static state buffers, update counts/newest, return
    @ 0 continue / 1 stop (callback-call cap only).  No
    @ FILESVC, log, delay or malloc call in here; the
    @ worker formats the dump after scandir returns.
    @ r0 = entry (shortname +0 [14], attr +0x20e, date
    @ +0x210, time +0x212, size u64 +0x218).
    push.w {{r4, r5, r6, r7, r8, lr}}
    mov r5, r0
    adr.w r4, pix_cal_state_lit
    ldr r4, [r4, #4]
    ldr r0, [r4, #0x348]
    adds r0, #1
    str r0, [r4, #0x348]
    ldr r1, [r4, #0x34c]
    cmp r1, #0
    bne.w pix_cal_cb_nefcap
    movw r1, #4096
    b.w pix_cal_cb_cap
pix_cal_cb_nefcap:
    movw r1, #16384
pix_cal_cb_cap:
    cmp r0, r1
    bls.w pix_cal_cb_validate
    ldr r0, [r4, #0x340]
    orr.w r0, r0, #2
    str r0, [r4, #0x340]
    movs r0, #1
    pop.w {{r4, r5, r6, r7, r8, pc}}
pix_cal_cb_validate:
    @ name: 1..13 printable, no path/wildcard chars
    @ (loader collect_cb validation), plus v55 the six
    @ FAT short-name chars + , ; = [ ] the stock FAT path
    @ validator refuses: a foreign DCIM directory holding
    @ one would fail its scandir path and the whole round.
    @ Bad names only count and skip; DCF names never have
    @ them.
    movs r6, #0
pix_cal_cb_len:
    cmp r6, #13
    bhs.w pix_cal_cb_lenmax
    ldrb r0, [r5, r6]
    cmp r0, #0
    beq.w pix_cal_cb_lendone
    cmp r0, #0x21
    blo.w pix_cal_cb_bad
    cmp r0, #0x7e
    bhi.w pix_cal_cb_bad
    cmp r0, #0x5c
    beq.w pix_cal_cb_bad
    cmp r0, #0x2f
    beq.w pix_cal_cb_bad
    cmp r0, #0x3a
    beq.w pix_cal_cb_bad
    cmp r0, #0x2a
    beq.w pix_cal_cb_bad
    cmp r0, #0x3f
    beq.w pix_cal_cb_bad
    cmp r0, #0x22
    beq.w pix_cal_cb_bad
    cmp r0, #0x3c
    beq.w pix_cal_cb_bad
    cmp r0, #0x3e
    beq.w pix_cal_cb_bad
    cmp r0, #0x7c
    beq.w pix_cal_cb_bad
    cmp r0, #0x2b
    beq.w pix_cal_cb_bad
    cmp r0, #0x2c
    beq.w pix_cal_cb_bad
    cmp r0, #0x3b
    beq.w pix_cal_cb_bad
    cmp r0, #0x3d
    beq.w pix_cal_cb_bad
    cmp r0, #0x5b
    beq.w pix_cal_cb_bad
    cmp r0, #0x5d
    beq.w pix_cal_cb_bad
    adds r6, #1
    b.w pix_cal_cb_len
pix_cal_cb_lenmax:
    ldrb r0, [r5, #13]
    cmp r0, #0
    bne.w pix_cal_cb_bad
pix_cal_cb_lendone:
    cmp r6, #0
    beq.w pix_cal_cb_bad
    ldrb r7, [r5, #0x20e]
    ldr r0, [r4, #0x34c]
    cmp r0, #0
    bne.w pix_cal_cb_nef
    @ subdir mode: directories only, skip . / ..
    tst.w r7, #0x10
    beq.w pix_cal_cb_ret0
    cmp r6, #1
    bne.w pix_cal_cb_dot2
    ldrb r0, [r5]
    cmp r0, #0x2e
    beq.w pix_cal_cb_ret0
pix_cal_cb_dot2:
    cmp r6, #2
    bne.w pix_cal_cb_subdedup
    ldrb r0, [r5]
    cmp r0, #0x2e
    bne.w pix_cal_cb_subdedup
    ldrb r0, [r5, #1]
    cmp r0, #0x2e
    beq.w pix_cal_cb_ret0
pix_cal_cb_subdedup:
    movs r8, #0
pix_cal_cb_subloop:
    ldr r0, [r4, #0x32c]
    cmp r8, r0
    bhs.w pix_cal_cb_subnew
    add.w r1, r4, #0x380
    add.w r1, r1, r8, lsl #4
    mov r0, r5
    bl pix_cal_name_cmp
    cmp r0, #0
    beq.w pix_cal_cb_ret0
    adds r8, #1
    b.w pix_cal_cb_subloop
pix_cal_cb_subnew:
    ldr r0, [r4, #0x330]
    adds r0, #1
    str r0, [r4, #0x330]
    ldr r8, [r4, #0x32c]
    cmp r8, #12
    blo.w pix_cal_cb_subcopy
    @ v29: subdir table full: keep the 12 largest names
    @ (current folder is the highest numbered); replace
    @ the smallest if the new name is larger.
    push.w {{r9}}
    movs r9, #0
    movs r8, #1
pix_cal_cb_submin:
    cmp r8, #12
    bhs.w pix_cal_cb_submin_done
    add.w r0, r4, #0x380
    add.w r0, r0, r8, lsl #4
    add.w r1, r4, #0x380
    add.w r1, r1, r9, lsl #4
    bl pix_cal_name_cmp
    cmp r0, #0
    bge.w pix_cal_cb_submin_next
    mov r9, r8
pix_cal_cb_submin_next:
    adds r8, #1
    b.w pix_cal_cb_submin
pix_cal_cb_submin_done:
    mov r0, r5
    add.w r1, r4, #0x380
    add.w r1, r1, r9, lsl #4
    bl pix_cal_name_cmp
    cmp r0, #0
    ble.w pix_cal_cb_subdrop
    mov r8, r9
    pop.w {{r9}}
    @ v39: replacing a slot must NOT decrement the
    @ count -- subcopy sets count=r8+1 on append only
    @ (r8<count = replace, count unchanged).  The old
    @ decrement+append collapsed the window to
    @ slot+1 entries.
    b.w pix_cal_cb_subcopy
pix_cal_cb_subdrop:
    pop.w {{r9}}
    b.w pix_cal_cb_ret0
pix_cal_cb_subcopy:
    add.w r1, r4, #0x380
    add.w r1, r1, r8, lsl #4
    movs r2, #0
pix_cal_cb_subzero:
    cmp r2, #16
    bhs.w pix_cal_cb_subname
    movs r0, #0
    strb r0, [r1, r2]
    adds r2, #1
    b.w pix_cal_cb_subzero
pix_cal_cb_subname:
    movs r2, #0
pix_cal_cb_subnameloop:
    cmp r2, r6
    bhs.w pix_cal_cb_subdone
    ldrb r0, [r5, r2]
    strb r0, [r1, r2]
    adds r2, #1
    b.w pix_cal_cb_subnameloop
pix_cal_cb_subdone:
    ldr r0, [r4, #0x32c]
    cmp r8, r0
    blo.w pix_cal_cb_ret0
    adds r8, #1
    str r8, [r4, #0x32c]
    b.w pix_cal_cb_ret0
pix_cal_cb_nef:
    @ NEF mode: non-directory, .NEF suffix folded.
    tst.w r7, #0x10
    bne.w pix_cal_cb_ret0
    cmp r6, #5
    blo.w pix_cal_cb_ret0
    subs r0, r6, #4
    ldrb r0, [r5, r0]
    cmp r0, #0x2e
    bne.w pix_cal_cb_ret0
    subs r0, r6, #3
    ldrb r0, [r5, r0]
    bl pix_cal_fold
    cmp r0, #0x4e
    bne.w pix_cal_cb_ret0
    subs r0, r6, #2
    ldrb r0, [r5, r0]
    bl pix_cal_fold
    cmp r0, #0x45
    bne.w pix_cal_cb_ret0
    subs r0, r6, #1
    ldrb r0, [r5, r0]
    bl pix_cal_fold
    cmp r0, #0x46
    bne.w pix_cal_cb_ret0
    @ dedup the 0x27/0x07 passes by (dir, name) among
    @ stored records; an unstored overflow duplicate
    @ counts again in nef_total (newest is idempotent).
    movs r8, #0
pix_cal_cb_nefloop:
    ldr r0, [r4, #0x334]
    cmp r8, r0
    bhs.w pix_cal_cb_nefnew
    add.w r1, r4, #0x440
    movs r2, #40
    mul r2, r8, r2
    adds r1, r1, r2
    ldr r0, [r1, #16]
    ldr r2, [r4, #0x344]
    cmp r0, r2
    bne.w pix_cal_cb_nefnext
    mov r0, r5
    bl pix_cal_name_cmp
    cmp r0, #0
    beq.w pix_cal_cb_ret0
pix_cal_cb_nefnext:
    adds r8, #1
    b.w pix_cal_cb_nefloop
pix_cal_cb_nefnew:
    ldr r0, [r4, #0x338]
    adds r0, #1
    str r0, [r4, #0x338]
    @ newest = max (date, time, name), tracked for
    @ every NEF even past the stored-record cap.
    ldr r0, [r4, #0x378]
    cmp r0, #0
    beq.w pix_cal_cb_newcopy
    ldrb r6, [r5, #0x210]
    ldrb r0, [r5, #0x211]
    orr.w r6, r6, r0, lsl #8
    ldr r0, [r4, #0x368]
    cmp r6, r0
    blo.w pix_cal_cb_store
    bhi.w pix_cal_cb_newcopy
    ldrb r7, [r5, #0x212]
    ldrb r0, [r5, #0x213]
    orr.w r7, r7, r0, lsl #8
    ldr r0, [r4, #0x36c]
    cmp r7, r0
    blo.w pix_cal_cb_store
    bhi.w pix_cal_cb_newcopy
    mov r0, r5
    add.w r1, r4, #0x350
    bl pix_cal_name_cmp
    cmp r0, #0
    ble.w pix_cal_cb_store
pix_cal_cb_newcopy:
    add.w r0, r4, #0x350
    mov r1, r5
    ldr r2, [r4, #0x344]
    bl pix_cal_record_copy
    movs r0, #1
    str r0, [r4, #0x378]
pix_cal_cb_store:
    ldr r8, [r4, #0x334]
    cmp r8, #64
    blo.w pix_cal_cb_storecopy
    ldr r0, [r4, #0x33c]
    adds r0, #1
    str r0, [r4, #0x33c]
    @ v29: record table full: keep newest 64.  Find the
    @ oldest stored record (date, time, name); replace
    @ it iff this entry is newer.  r6=oldest idx,
    @ r7=loop idx (len/attr no longer needed).
    movs r6, #0
    movs r7, #1
pix_cal_cb_oldloop:
    cmp r7, #64
    bhs.w pix_cal_cb_olddone
    add.w r0, r4, #0x440
    movs r1, #40
    mul r1, r7, r1
    adds r0, r0, r1
    add.w r1, r4, #0x440
    movs r2, #40
    mul r2, r6, r2
    adds r1, r1, r2
    ldr r2, [r0, #24]
    ldr r3, [r1, #24]
    cmp r2, r3
    blo.w pix_cal_cb_oldset
    bhi.w pix_cal_cb_oldnext
    ldr r2, [r0, #28]
    ldr r3, [r1, #28]
    cmp r2, r3
    blo.w pix_cal_cb_oldset
    bhi.w pix_cal_cb_oldnext
    bl pix_cal_name_cmp
    cmp r0, #0
    bge.w pix_cal_cb_oldnext
pix_cal_cb_oldset:
    mov r6, r7
pix_cal_cb_oldnext:
    adds r7, #1
    b.w pix_cal_cb_oldloop
pix_cal_cb_olddone:
    add.w r1, r4, #0x440
    movs r2, #40
    mul r2, r6, r2
    adds r1, r1, r2
    ldrb r0, [r5, #0x210]
    ldrb r2, [r5, #0x211]
    orr.w r0, r0, r2, lsl #8
    ldr r2, [r1, #24]
    cmp r0, r2
    blo.w pix_cal_cb_ret0
    bhi.w pix_cal_cb_replace
    ldrb r0, [r5, #0x212]
    ldrb r2, [r5, #0x213]
    orr.w r0, r0, r2, lsl #8
    ldr r2, [r1, #28]
    cmp r0, r2
    blo.w pix_cal_cb_ret0
    bhi.w pix_cal_cb_replace
    mov r0, r5
    bl pix_cal_name_cmp
    cmp r0, #0
    ble.w pix_cal_cb_ret0
pix_cal_cb_replace:
    mov r8, r6
    @ v39: do NOT decrement the stored count here.
    @ storecopy increments only on append (r8==count);
    @ replace (r8<count) keeps count=64.  The old
    @ decrement fell into append's count=r8+1 and
    @ collapsed the window to slot+1 records (real
    @ v38: nef=4/1146, CALNEW n=4, newcount fail).
    b.w pix_cal_cb_storecopy
pix_cal_cb_storecopy:
    add.w r0, r4, #0x440
    movs r2, #40
    mul r2, r8, r2
    adds r0, r0, r2
    mov r1, r5
    ldr r2, [r4, #0x344]
    bl pix_cal_record_copy
    ldr r0, [r4, #0x334]
    cmp r8, r0
    blo.w pix_cal_cb_ret0
    adds r8, #1
    str r8, [r4, #0x334]
    b.w pix_cal_cb_ret0
pix_cal_cb_bad:
    ldr r0, [r4, #0x37c]
    adds r0, #1
    str r0, [r4, #0x37c]
pix_cal_cb_ret0:
    movs r0, #0
    pop.w {{r4, r5, r6, r7, r8, pc}}
pix_cal_state_lit:
    .word 0x5049584c, state
    @ v45: unreferenced v27 cal-probe strings and the
    @ unreachable pix_cal_log_record deleted here and
    @ below (build-time reference audit: every deleted
    @ label had only its definition left; pix_s_cal_r_capp
    @ is still used by pix_cal_scan_all and stays).
pix_s_cal_wait:
""" + _ascii_asm("CALWAIT ms=") + """
pix_s_cal_scan:
""" + _ascii_asm("CALSCAN dir=") + """
pix_s_cal_mask:
""" + _ascii_asm(" mask=") + """
pix_s_cal_rc:
""" + _ascii_asm(" rc=") + """
pix_s_cal_sub:
""" + _ascii_asm(" sub=") + """
pix_s_cal_nefcount:
""" + _ascii_asm(" nef=") + """
pix_s_cal_slash:
""" + _ascii_asm("/") + """
pix_s_cal_sum:
""" + _ascii_asm("CALSUM sub=") + """
pix_s_cal_subtotal:
""" + _ascii_asm(" subtotal=") + """
pix_s_cal_overflow:
""" + _ascii_asm(" overflow=") + """
pix_s_cal_bad:
""" + _ascii_asm(" bad=") + """
pix_s_cal_failbits:
""" + _ascii_asm(" fail=") + """
pix_s_cal_fail:
""" + _ascii_asm("CALFAIL ") + """
pix_s_cal_dcim:
""" + _ascii_asm("DCIM") + """
pix_s_cal_dcim_path:
    .byte 65, 58, 92, 68, 67, 73, 77, 0
pix_s_cal_empty:
""" + _ascii_asm("") + f"""
pix_cal_dir_name:
    @ r0 = sub idx (0xff = DCIM root) -> log the name.
    @ Preserves r4-r9.
    push.w {{r5, lr}}
    mov r5, r0
    cmp r5, #0xff
    beq.w pix_cal_dir_root
    cmp r5, #12
    bhs.w pix_cal_dir_root
    add.w r0, r4, #0x380
    add.w r0, r0, r5, lsl #4
    bl pix_log_puts
    pop.w {{r5, pc}}
pix_cal_dir_root:
    adr.w r0, pix_s_cal_dcim
    bl pix_log_puts
    pop.w {{r5, pc}}
pix_cal_copy_str:
    @ r0 = src NUL string, r8 = dst cursor -> r8 = end.
    @ Sources are validated names / fixed strings only,
    @ so the 64B path buffer cannot overflow (longest
    @ A:\\DCIM\\<13>\\<13> = 35 + NUL).  Clobbers r0, r1.
pix_cal_copy_loop:
    ldrb r1, [r0], #1
    cmp r1, #0
    beq.w pix_cal_copy_done
    strb r1, [r8], #1
    b.w pix_cal_copy_loop
pix_cal_copy_done:
    bx lr
pix_cal_build_path:
    @ r0 = sub idx (0xff root), r1 = name ptr,
    @ r2 = append name 0/1 -> r0 = path buffer
    @ (A:\\DCIM, A:\\DCIM\\<sub>, or ...\\<name>).
    @ Preserves r4-r9.
    push.w {{r5, r6, r7, r8, lr}}
    mov r5, r0
    mov r6, r1
    mov r7, r2
    add.w r8, r4, #0xe40
    adr.w r0, pix_s_cal_dcim_path
    bl pix_cal_copy_str
    cmp r5, #0xff
    beq.w pix_cal_path_name
    cmp r5, #12
    bhs.w pix_cal_path_term
    movs r0, #0x5c
    strb r0, [r8], #1
    add.w r0, r4, #0x380
    add.w r0, r0, r5, lsl #4
    bl pix_cal_copy_str
pix_cal_path_name:
    cmp r7, #0
    beq.w pix_cal_path_term
    movs r0, #0x5c
    strb r0, [r8], #1
    mov r0, r6
    bl pix_cal_copy_str
pix_cal_path_term:
    movs r0, #0
    strb r0, [r8]
    add.w r0, r4, #0xe40
    pop.w {{r5, r6, r7, r8, pc}}
pix_cal_rc_ok:
    @ r0 = scandir rc -> r0 1 iff 0 or 0x80000030
    @ (stock callers treat both as scan complete).
    cmp r0, #0
    beq.w pix_cal_rc_yes
    movw r1, #0x0030
    movt r1, #0x8000
    cmp r0, r1
    beq.w pix_cal_rc_yes
    movs r0, #0
    bx lr
pix_cal_rc_yes:
    movs r0, #1
    bx lr
pix_cal_scan_pass:
    @ r0 = sub idx, r1 = attr mask, r2 = mode
    @ (0 subdir / 1 NEF) -> r0 = scandir rc.  Worker
    @ context only; logs + flushes one CALSCAN line
    @ (v47: +0xe84 quiet skips the line and its card
    @ flush for normal-series marker scans; the summary
    @ and the capture-idle wait are unchanged).
    @ Preserves r4-r9.
    push.w {{r5, r6, r7, r8, lr}}
    mov r5, r0
    mov r6, r1
    mov r7, r2
    str r5, [r4, #0x344]
    str r7, [r4, #0x34c]
    movs r0, #0
    str r0, [r4, #0x348]
    mov r0, r5
    adr.w r1, pix_s_cal_empty
    movs r2, #0
    bl pix_cal_build_path
    mov r1, r6
    adr.w r2, pix_cal_cb
    adds r2, #1
{call('r3', F_SCANDIR)}    mov r8, r0
    ldr r0, [r4, #0xe84]
    cmp r0, #0
    bne.w pix_scan_pass_quiet
    adr.w r0, pix_s_cal_scan
    bl pix_log_puts
    mov r0, r5
    bl pix_cal_dir_name
    adr.w r0, pix_s_cal_mask
    bl pix_log_puts
    mov r0, r6
    movs r1, #2
    bl pix_log_hex
    adr.w r0, pix_s_cal_rc
    bl pix_log_puts
    mov r0, r8
    movs r1, #8
    bl pix_log_hex
    adr.w r0, pix_s_cal_sub
    bl pix_log_puts
    ldr r0, [r4, #0x32c]
    bl pix_log_dec
    adr.w r0, pix_s_cal_nefcount
    bl pix_log_puts
    ldr r0, [r4, #0x334]
    bl pix_log_dec
    adr.w r0, pix_s_cal_slash
    bl pix_log_puts
    ldr r0, [r4, #0x338]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
pix_scan_pass_quiet:
    mov r0, r8
    pop.w {{r5, r6, r7, r8, pc}}
pix_s_cal_r_capp:
""" + _ascii_asm("capp_timeout\n") + f"""
pix_cal_scan_all:
    @ v29: newest-window DCIM scan for C cal_run diff.
    @ r4=state -> r0 0 ok / 1 fail (scan rc, callback
    @ truncation, subdir/NEF overflow: diff would be
    @ unreliable, fail closed).  Preserves r4-r9.
    push.w {{r5, r6, lr}}
    movs r5, #0
pix_scan_capp_loop:
    bl pix_cap_pending
    cmp r0, #0
    beq.w pix_scan_capp_done
    cmp r5, #100
    bhs.w pix_scan_capp_timeout
    movs r0, #100
    bl pix_delay
    adds r5, #1
    b.w pix_scan_capp_loop
pix_scan_capp_timeout:
    adr.w r0, pix_s_cal_fail
    bl pix_log_puts
    adr.w r0, pix_s_cal_r_capp
    bl pix_log_puts
    bl pix_log_write
    movs r0, #1
    pop.w {{r5, r6, pc}}
pix_scan_capp_done:
    cmp r5, #0
    beq.w pix_scan_init
    adr.w r0, pix_s_cal_wait
    bl pix_log_puts
    movs r1, #100
    mul r0, r5, r1
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
pix_scan_init:
    movs r0, #0
    str r0, [r4, #0x32c]
    str r0, [r4, #0x330]
    str r0, [r4, #0x334]
    str r0, [r4, #0x338]
    str r0, [r4, #0x33c]
    str r0, [r4, #0x340]
    str r0, [r4, #0x378]
    str r0, [r4, #0x37c]
    movs r0, #0xff
    movs r1, #0x10
    movs r2, #0
    bl pix_cal_scan_pass
    bl pix_cal_rc_ok
    cmp r0, #0
    beq.w pix_scan_fail
    movs r0, #0xff
    movs r1, #0x27
    movs r2, #1
    bl pix_cal_scan_pass
    bl pix_cal_rc_ok
    cmp r0, #0
    bne.w pix_scan_root2
    ldr r0, [r4, #0x340]
    orr.w r0, r0, #1
    str r0, [r4, #0x340]
pix_scan_root2:
    movs r0, #0xff
    movs r1, #0x07
    movs r2, #1
    bl pix_cal_scan_pass
    bl pix_cal_rc_ok
    cmp r0, #0
    bne.w pix_scan_subs
    ldr r0, [r4, #0x340]
    orr.w r0, r0, #1
    str r0, [r4, #0x340]
pix_scan_subs:
    movs r5, #0
pix_scan_sub_loop:
    ldr r0, [r4, #0x32c]
    cmp r5, r0
    bhs.w pix_scan_summary
    mov r0, r5
    movs r1, #0x27
    movs r2, #1
    bl pix_cal_scan_pass
    bl pix_cal_rc_ok
    cmp r0, #0
    bne.w pix_scan_sub2
    ldr r0, [r4, #0x340]
    orr.w r0, r0, #1
    str r0, [r4, #0x340]
pix_scan_sub2:
    mov r0, r5
    movs r1, #0x07
    movs r2, #1
    bl pix_cal_scan_pass
    bl pix_cal_rc_ok
    cmp r0, #0
    bne.w pix_scan_sub_next
    ldr r0, [r4, #0x340]
    orr.w r0, r0, #1
    str r0, [r4, #0x340]
pix_scan_sub_next:
    adds r5, #1
    b.w pix_scan_sub_loop
pix_scan_summary:
    adr.w r0, pix_s_cal_sum
    bl pix_log_puts
    ldr r0, [r4, #0x32c]
    bl pix_log_dec
    adr.w r0, pix_s_cal_subtotal
    bl pix_log_puts
    ldr r0, [r4, #0x330]
    bl pix_log_dec
    adr.w r0, pix_s_cal_nefcount
    bl pix_log_puts
    ldr r0, [r4, #0x334]
    bl pix_log_dec
    adr.w r0, pix_s_cal_slash
    bl pix_log_puts
    ldr r0, [r4, #0x338]
    bl pix_log_dec
    adr.w r0, pix_s_cal_overflow
    bl pix_log_puts
    ldr r0, [r4, #0x33c]
    bl pix_log_dec
    adr.w r0, pix_s_cal_bad
    bl pix_log_puts
    ldr r0, [r4, #0x37c]
    bl pix_log_dec
    adr.w r0, pix_s_cal_failbits
    bl pix_log_puts
    ldr r0, [r4, #0x340]
    bl pix_log_dec
    movs r0, #0x0a
    bl pix_log_putc
    bl pix_log_write
    @ v29: overflow / total>stored is normal with many
    @ old photos (newest-window scan); only scan rc /
    @ callback truncation fail bits fail the scan.
    ldr r0, [r4, #0x340]
    cmp r0, #0
    bne.w pix_scan_fail
    movs r0, #0
    pop.w {{r5, r6, pc}}
pix_scan_fail:
    movs r0, #1
    pop.w {{r5, r6, pc}}
pix_log_postab:
    @ POSTAB mask=<valid> pos=x,y ... for snap_frames
    @ frames from ws cur_pos, or POSTAB none.  r4=state,
    @ preserves r4-r9.
    push.w {{r5, r6, r7, lr}}
    ldr r5, [r4, #0xec0]
    cmp r5, #0
    beq.w pix_postab_none
    adr.w r0, pix_s_postab
    bl pix_log_puts
    ldr r0, [r5, #292]
    bl pix_log_dec
    adr.w r0, pix_s_postab_pos
    bl pix_log_puts
    movs r6, #0
pix_postab_loop:
    ldr r0, [r4, #0x2e0]
    cmp r6, r0
    bhs.w pix_postab_done
    add.w r7, r5, r6, lsl #1
    ldrb r0, [r7]
    bl pix_log_dec
    movs r0, #0x2c
    bl pix_log_putc
    ldrb r0, [r7, #1]
    bl pix_log_dec
    movs r0, #0x20
    bl pix_log_putc
    adds r6, #1
    b.w pix_postab_loop
pix_postab_done:
    movs r0, #0x0a
    bl pix_log_putc
    pop.w {{r5, r6, r7, pc}}
pix_postab_none:
    adr.w r0, pix_s_postab_none
    bl pix_log_puts
    pop.w {{r5, r6, r7, pc}}
pix_s_postab:
""" + _ascii_asm("POSTAB mask=") + """
pix_s_postab_pos:
""" + _ascii_asm(" pos=") + """
pix_s_postab_none:
""" + _ascii_asm("POSTAB none\n") + f"""
pix_cal_prepare:
    @ r0 idx r1 count r2 pos_off r3 snap_cal, r4=state
    @ -> r0 frames / 0 alloc fail.  Preserves r4-r9.
    @ v43/v47: CalWs 10340B (Thumb sizeof, marker plans
    @ appended) + CalOps 68B at
    @ +12288 in a 16384B malloc (v53 CalOps 72B, the
    @ canceled callback appended at +68); valid_mask +292.
    push.w {{r5, r6, r7, r8, r9, lr}}
    sub sp, #16
    mov r5, r0
    mov r6, r1
    mov r7, r2
    mov r8, r3
    ldr r9, [r4, #0xec0]
    cmp r9, #0
    bne.w pix_prep_have_ws
    movw r0, #16384
    movs r1, #0
{call('r3', PIXEL_MALLOC)}    cmp r0, #0
    beq.w pix_prep_fail
    mov r9, r0
    str r9, [r4, #0xec0]
    movs r0, #0
    str r0, [r4, #0xec4]
    str r0, [r4, #0xec8]
    str r0, [r4, #0xecc]
    mov r0, r9
    movw r1, #16384
    movs r2, #0
pix_prep_zero:
    subs r1, #4
    str r2, [r0, r1]
    cmp r1, #0
    bne.w pix_prep_zero
pix_prep_have_ws:
    add.w r9, r9, #12288
    str r4, [r9]
    adr.w r0, pix_ops_open
    adds r0, #1
    str r0, [r9, #4]
    adr.w r0, pix_ops_read
    adds r0, #1
    str r0, [r9, #8]
    adr.w r0, pix_ops_seek
    adds r0, #1
    str r0, [r9, #12]
    adr.w r0, pix_ops_close
    adds r0, #1
    str r0, [r9, #16]
    adr.w r0, pix_ops_alloc
    adds r0, #1
    str r0, [r9, #20]
    adr.w r0, pix_ops_log
    adds r0, #1
    str r0, [r9, #24]
    adr.w r0, pix_ops_logi
    adds r0, #1
    str r0, [r9, #28]
    adr.w r0, pix_ops_flush
    adds r0, #1
    str r0, [r9, #32]
    adr.w r0, pix_ops_delay
    adds r0, #1
    str r0, [r9, #36]
    adr.w r0, pix_ops_open_mode
    adds r0, #1
    str r0, [r9, #40]
    adr.w r0, pix_ops_write
    adds r0, #1
    str r0, [r9, #44]
    adr.w r0, pix_ops_scan
    adds r0, #1
    str r0, [r9, #48]
    adr.w r0, pix_ops_series
    adds r0, #1
    str r0, [r9, #52]
    adr.w r0, pix_ops_prepare_round
    adds r0, #1
    str r0, [r9, #56]
    adr.w r0, pix_ops_finish
    adds r0, #1
    str r0, [r9, #60]
    adr.w r0, pix_ops_ui
    adds r0, #1
    str r0, [r9, #64]
    adr.w r0, pix_ops_canceled
    adds r0, #1
    str r0, [r9, #68]
    adr.w r0, pix_positions_lit
    ldr r0, [r0, #4]
    adds r0, r0, r7
    str r0, [sp]
    adr.w r0, pix_ideal_table
    cmp r5, #1
    blo.w pix_prep_ideal_done
    adds r0, #40
    cmp r5, #2
    blo.w pix_prep_ideal_done
    adds r0, #72
    cmp r5, #3
    blo.w pix_prep_ideal_done
    adds r0, #136
pix_prep_ideal_done:
    str r0, [sp, #4]
    str r8, [sp, #8]
    mov r0, r9
    ldr r1, [r4, #0xec0]
    mov r2, r5
    mov r3, r6
    adr.w r12, pix_cal_blob_lit
    ldr r12, [r12, #4]
    movw r7, #{CAL_PREPARE_OFF + 1}
    adds r12, r12, r7
    blx r12
    add sp, #16
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_prep_fail:
    movs r0, #0
    add sp, #16
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_cal_run_glue:
    @ r4=state -> r0 cal_status.  Preserves r4-r9.
    push.w {{r5, r6, r7, r8, r9, lr}}
    ldr r0, [r4, #0xec0]
    add.w r0, r0, #12288
    ldr r1, [r4, #0xec0]
    adr.w r12, pix_cal_blob_lit
    ldr r12, [r12, #4]
    movw r2, #{CAL_RUN_OFF + 1}
    adds r12, r12, r2
    blx r12
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_mark_baseline_glue:
    @ v47 r4=state.  Normal series only (snap_cal clear;
    @ calibration rounds reuse pix_step2 and must never
    @ baseline or mark their waste frames), ws required
    @ (alloc fallback shoots unmarked).  Quiet scan;
    @ +0xe80 = baseline ok.  Preserves r4-r9.
    push.w {{r5, r6, r7, r8, r9, lr}}
    ldr r0, [r4, #0x324]
    cmp r0, #0
    bne.w pix_mark_base_done
    ldr r0, [r4, #0xec0]
    cmp r0, #0
    beq.w pix_mark_base_done
    movs r0, #1
    str r0, [r4, #0xe84]
    ldr r0, [r4, #0xec0]
    add.w r0, r0, #12288
    ldr r1, [r4, #0xec0]
    adr.w r12, pix_cal_blob_lit
    ldr r12, [r12, #4]
    movw r2, #{MARK_BASELINE_OFF + 1}
    adds r12, r12, r2
    blx r12
    str r0, [r4, #0xe80]
    movs r0, #0
    str r0, [r4, #0xe84]
pix_mark_base_done:
    pop.w {{r5, r6, r7, r8, r9, pc}}
pix_mark_run:
    @ v47 r4=state; runs only when +0xe88 (early HUD
    @ pass: normal success + baseline).  Success clears
    @ the banner at once (v46 decision: no complete
    @ banner); failure keeps the cause visible 3000 ms.
    @ Preserves r4-r9.
    push.w {{r5, r6, r7, r8, r9, lr}}
    ldr r0, [r4, #0xe88]
    cmp r0, #0
    beq.w pix_mark_run_done
    movs r0, #0
    str r0, [r4, #0xe88]
    movs r0, #1
    str r0, [r4, #0xe84]
    ldr r0, [r4, #0xec0]
    add.w r0, r0, #12288
    ldr r1, [r4, #0xec0]
    ldr r2, [r4, #0x2e0]
    adr.w r12, pix_cal_blob_lit
    ldr r12, [r12, #4]
    movw r3, #{MARK_SERIES_OFF + 1}
    adds r12, r12, r3
    blx r12
    mov r5, r0
    movs r0, #0
    str r0, [r4, #0xe84]
    cmp r5, #0
    beq.w pix_mark_run_fail
    bl pix_hud_clear_call
    b.w pix_mark_run_done
pix_mark_run_fail:
    movs r0, #34
    movw r1, #3000
    bl pix_hud_idx
pix_mark_run_done:
    pop.w {{r5, r6, r7, r8, r9, pc}}
    @ v44: ideal table + blob/positions literals moved
    @ here, next to their only adr.w users above: the
    @ normal-HUD helpers/tables pushed their old home
    @ (after the HUD tables) out of adr.w range and
    @ keystone wraps silently (unicorn caught the
    @ cal-blob call jumping into unmapped memory).
pix_ideal_table:
    .word 0, 0, -256, 0, -256, 256, 0, 256, 0, 0
    .word 0, 0, -256, 0, -256, 256, 0, 256
    .word 0, 0, -256, 0, -256, 256, 0, 256, 0, 0
    .word 0, 0, -128, 0, -256, 0, -384, 0
    .word -384, 128, -256, 128, -128, 128, 0, 128
    .word 0, 256, -128, 256, -256, 256, -384, 256
    .word -384, 384, -256, 384, -128, 384, 0, 384, 0, 0
    @ v43 32 ideal (Z7II order x2 + closing origin)
    .word 0, 0, -256, 0, -256, 256, 0, 256
    .word -128, 0, -384, 0, -384, 256, -128, 256
    .word -128, 128, -384, 128, -384, 384, -128, 384
    .word 0, 128, -256, 128, -256, 384, 0, 384
    .word 0, 0, -256, 0, -256, 256, 0, 256
    .word -128, 0, -384, 0, -384, 256, -128, 256
    .word -128, 128, -384, 128, -384, 384, -128, 384
    .word 0, 128, -256, 128, -256, 384, 0, 384
    .word 0, 0
pix_positions_lit:
    .word 0x5049584c, pix_positions
pix_cal_blob_lit:
    .word 0x5049584c, pix_cal_blob
pix_ops_open:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r0, r1
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_open_mode:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r0, r1
    cmp r2, #0
    beq.w pix_ops_om_read
    cmp r2, #2
    beq.w pix_ops_om_rw
    movw r1, #0x302
    b.w pix_ops_om_go
pix_ops_om_rw:
    @ v47: stock flags=2, read/write an existing file,
    @ no create, no truncate (0x10279b08 decoded
    @ 2026-12-17; protected files are refused by stock)
    movs r1, #2
    b.w pix_ops_om_go
pix_ops_om_read:
    movs r1, #0
pix_ops_om_go:
    movs r2, #0x20
{call('r3', F_OPEN)}    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_read:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    mov r0, r1
    mov r1, r2
    mov r2, r3
    add r3, sp, #4
{call('r12', F_READ)}    cmp r0, #0
    blt.w pix_ops_read_fail
    ldr r0, [sp, #4]
    b.w pix_ops_read_done
pix_ops_read_fail:
    movs r0, #-1
pix_ops_read_done:
    add sp, #12
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_write:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    mov r0, r1
    mov r1, r2
    mov r2, r3
    add r3, sp, #4
{call('r12', F_WRITE)}    cmp r0, #0
    blt.w pix_ops_write_fail
    ldr r0, [sp, #4]
    b.w pix_ops_write_done
pix_ops_write_fail:
    movs r0, #-1
pix_ops_write_done:
    add sp, #12
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_seek:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #12
    mov r0, r1
    mov r1, r2
    mov r2, r3
    add r3, sp, #4
{call('r12', F_LSEEK)}    cmp r0, #1
    bne.w pix_ops_seek_fail
    ldr r0, [sp, #4]
    b.w pix_ops_seek_done
pix_ops_seek_fail:
    movs r0, #-1
pix_ops_seek_done:
    add sp, #12
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_close:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r0, r1
{call('r3', F_CLOSE)}    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_alloc:
    @ arena bump allocator, reset by scan wrapper each
    @ round; 768 KiB malloc once (pool 0).
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    adds r5, r1, #7
    bic.w r5, r5, #7
    ldr r6, [r4, #0xec8]
    cmp r6, #0
    bne.w pix_ops_alloc_have
    movw r0, #0
    movt r0, #12
    movs r1, #0
{call('r3', PIXEL_MALLOC)}    cmp r0, #0
    beq.w pix_ops_alloc_fail
    mov r6, r0
    str r6, [r4, #0xec8]
    movs r0, #0
    str r0, [r4, #0xecc]
pix_ops_alloc_have:
    ldr r7, [r4, #0xecc]
    adds r0, r7, r5
    movw r1, #0
    movt r1, #12
    cmp r0, r1
    bhi.w pix_ops_alloc_fail
    str r0, [r4, #0xecc]
    adds r0, r6, r7
    b.w pix_ops_alloc_done
pix_ops_alloc_fail:
    movs r0, #0
pix_ops_alloc_done:
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_log:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    mov r0, r1
    bl pix_log_puts
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_logi:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    cmp r5, #0
    bge.w pix_ops_logi_pos
    movs r0, #0x2d
    bl pix_log_putc
    rsbs r5, r5, #0
pix_ops_logi_pos:
    mov r0, r5
    bl pix_log_dec
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_flush:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    bl pix_log_write
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_delay:
    @ (ctx, ms) task sleep; v33 yield between patches
    @ during registration compute.  v53: latch cancel
    @ on the way through too (the 25 ms timer is the
    @ other sampler; analysis itself is never cut, the
    @ round boundary in cal_run honours the latch).
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    bl pix_cancel_poll
    mov r0, r5
    bl pix_delay
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_canceled:
    @ (ctx) -> r0 1 cancel latched / 0 (v53 cal_run
    @ round boundaries; polls fresh, so a level still
    @ held at the boundary counts even if every sampler
    @ somehow missed it).
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    bl pix_cancel_poll
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_scan:
    @ (ctx, recs, max, &count, dirs, &ndirs)
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r7, r3
    ldr r8, [sp, #40]
    ldr r9, [sp, #44]
    movs r0, #0
    str r0, [r4, #0xecc]
    bl pix_cal_scan_all
    mov r10, r0
    ldr r0, [r4, #0x334]
    cmp r0, r6
    bls.w pix_ops_scan_cap
    mov r0, r6
pix_ops_scan_cap:
    str r0, [r7]
    movs r1, #40
    mul r1, r0, r1
    add.w r2, r4, #0x440
    mov r3, r5
pix_ops_scan_copy:
    cmp r1, #0
    beq.w pix_ops_scan_dirs
    ldrb r0, [r2], #1
    strb r0, [r3], #1
    subs r1, #1
    b.w pix_ops_scan_copy
pix_ops_scan_dirs:
    ldr r0, [r4, #0x32c]
    str r0, [r9]
    add.w r2, r4, #0x380
    mov r3, r8
    movs r1, #192
pix_ops_scan_dcopy:
    cmp r1, #0
    beq.w pix_ops_scan_done
    ldrb r0, [r2], #1
    strb r0, [r3], #1
    subs r1, #1
    b.w pix_ops_scan_dcopy
pix_ops_scan_done:
    mov r0, r10
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_series:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    bl pix_step2
    ldr r0, [r4, #0x2c]
    lsl r0, r0, #8
    ldr r1, [r4, #0x110]
    and.w r1, r1, #0xff
    orr.w r0, r0, r1
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_prepare_round:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    mov r5, r1
    movs r0, #1
    str r0, [r4, #0xec4]
    str r0, [r4, #0xc]
    str r0, [r4, #0x320]
    str r0, [r4, #0x15c]
    @ v53: the cancel bit is NOT cleared here any more.
    @ It used to be, which swallowed a cancel pressed
    @ during the previous round's analysis; cal_run now
    @ checks the latch before this call, and anything
    @ latched after that check stops the round in WAIT.
    cmp r5, #1
    bls.w pix_ops_pr_done
    bl pix_log_write
    movs r0, #0
    str r0, [r4, #0x30]
    bl pix_now_ms
    str r0, [r4, #0x158]
    movs r0, #0
    str r0, [r4, #0x2ec]
    str r0, [r4, #0x2e4]
pix_ops_pr_done:
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_finish:
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    movs r0, #0
    str r0, [r4, #0xec4]
    str r0, [r4, #0xc]
    str r0, [r4, #0x320]
    str r0, [r4, #0x15c]
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_ops_ui:
    @ (ctx, code) v38 prompt; see pix_ui_show.
    push.w {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, #4
    mov r4, r0
    mov r0, r1
    bl pix_ui_show
    add sp, #4
    pop.w {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
pix_hud_ui:
    @ r4=state r0=code; main-screen HUD via firmware host
    @ publish-only API (v42 Z7II texts).  Fail-soft: any
    @ HUD error only drops the banner.  Preserves r4-r9.
    push.w {{r5, r6, lr}}
    mov r5, r0
    cmp r5, #0
    beq.w pix_hud_clear
    cmp r5, #50
    beq.w pix_hud_prepare
    cmp r5, #6
    bls.w pix_hud_shooting
    cmp r5, #101
    blo.w pix_hud_done
    cmp r5, #106
    bls.w pix_hud_analysing
    movw r0, #1000
    cmp r5, r0
    beq.w pix_hud_saved
    movw r0, #3001
    cmp r5, r0
    beq.w pix_hud_saving
    movw r0, #2001
    cmp r5, r0
    blo.w pix_hud_done
    movw r0, #2006
    cmp r5, r0
    bhi.w pix_hud_done
    movw r0, #2004
    cmp r5, r0
    beq.w pix_hud_capture_fail
    movw r0, #2003
    cmp r5, r0
    beq.w pix_hud_not_converged
    movw r0, #2005
    cmp r5, r0
    beq.w pix_hud_canceled
    movw r0, #2006
    cmp r5, r0
    beq.w pix_hud_save_fail
    movs r6, #16
    b.w pix_hud_final
pix_hud_prepare:
    movs r6, #0
    movs r0, #0
    b.w pix_hud_show
pix_hud_shooting:
    mov r6, r5
    movs r0, #0
    b.w pix_hud_show
pix_hud_analysing:
    subw r6, r5, #94
    movs r0, #0
    b.w pix_hud_show
pix_hud_saving:
    movs r6, #13
    movs r0, #0
    b.w pix_hud_show
pix_hud_saved:
    movs r6, #14
    b.w pix_hud_final
pix_hud_capture_fail:
    movs r6, #15
    b.w pix_hud_final
pix_hud_not_converged:
    movs r6, #17
    b.w pix_hud_final
pix_hud_save_fail:
    movs r6, #18
    b.w pix_hud_final
pix_hud_canceled:
    movs r6, #19
pix_hud_final:
    movw r0, #3000
pix_hud_show:
    @ r6 = table idx, r0 = timeout_ms; HUD API v2 44B desc
    @ on stack, token = state ptr, flags bit1 zh/en table.
    @ PIXEL passes its own position explicitly (has_x|has_y,
    @ anchor centre, x=360 y=70) and no width/height: the
    @ firmware measures the rendered language, so short
    @ texts erase little and long ones always fit.  Reserved
    @ +20..31 written zero, never stack garbage.
    sub sp, #48
    str r0, [sp, #12]
    movw r0, #44
    movt r0, #1
    str r0, [sp]
    str r4, [sp, #4]
    movs r0, #2
    str r0, [sp, #8]
    movs r0, #0
    str r0, [sp, #20]
    str r0, [sp, #24]
    str r0, [sp, #28]
    str r0, [sp, #40]
    movs r0, #3
    str r0, [sp, #32]
    movw r0, #360
    movt r0, #70
    str r0, [sp, #36]
    mov r0, r6
    bl pix_hud_table
    str r0, [sp, #16]
    mov r0, sp
{call('r3', hud_show)}    add sp, #48
    b.w pix_hud_done
pix_hud_clear:
    mov r0, r4
{call('r3', hud_clear)}pix_hud_done:
    pop.w {{r5, r6, pc}}
pix_ui_show:
    @ r4=state r0=code (cal_core.h).  v41: main-screen
    @ HUD only -- no shoulder (top-LCD) codes.  Code
    @ stays stored for the menu row value.
    push.w {{lr}}
    str r0, [r4, #0x2f8]
    bl pix_hud_ui
    pop.w {{pc}}
pix_ui_release:
    @ v41: nothing to release (no shoulder field held).
    bx lr
pix_ui_hold:
    @ v42: final HUD banner self-hides via its 3000 ms
    @ timeout at commit dispatch; worker does not block.
    bx lr
pix_hud_table:
    @ r0 = text idx -> r0 = zh/en table (v44 u16
    @ offsets from pix_hud_t0; clobbers r0-r1 only).
    adr.w r1, pix_hud_offs
    ldrh r0, [r1, r0, lsl #1]
    adr.w r1, pix_hud_t0
    adds r0, r0, r1
    bx lr
pix_hud_cal:
    @ -> r2 nonzero if this arm/series is calibration
    @ (snap_cal OR cal_armed: the normal banners must
    @ never cover a calibration banner, and cal
    @ rounds reuse pix_step2 / pix_wait_trigger).
    ldr r2, [r4, #0x324]
    ldr r3, [r4, #0x320]
    orr.w r2, r2, r3
    bx lr
pix_hud_norm:
    @ r0 = text idx, r1 = timeout ms; normal only.
    ldr r2, [r4, #0x324]
    ldr r3, [r4, #0x320]
    orr.w r2, r2, r3
    cmp r2, #0
    beq.w pix_hud_idx
    bx lr
pix_hud_idx:
    @ thin publish entry: same stack shape as
    @ pix_hud_ui, so pix_hud_show/pix_hud_done are
    @ shared.  Preserves r4-r9.  Publish-only host:
    @ no stock GUI call, no timer, identical text is a
    @ host no-op, same owner replaces.
    push.w {{r5, r6, lr}}
    mov r6, r0
    mov r0, r1
    b.w pix_hud_show
pix_hud_num:
    @ r0 = UTF-16 two-unit field, r1 = 0..99.  A
    @ missing tens digit is a space, not a leading
    @ zero (" 4 / 32", " 3 s...").  Clobbers r0-r3.
    movs r2, #10
{_udiv(3, 1, 2)}    mul r2, r3, r2
    subs r1, r1, r2
    adds r1, #0x30
    strh r1, [r0, #2]
    cmp r3, #0
    bne.w pix_hud_num_tens
    movs r3, #0x20
    b.w pix_hud_num_store
pix_hud_num_tens:
    adds r3, #0x30
pix_hud_num_store:
    strh r3, [r0]
    bx lr
pix_hud_wait:
    @ r0 = elapsed ms from the press, r1 = delay ms
    @ (worker WAIT, 100 ms poll).  Countdown seconds
    @ are ceil(remaining/1000), republished only when
    @ the digit changes; once the delay is spent but
    @ admission/context still block (or the settings /
    @ baseline that follow), "preparing" replaces it
    @ exactly once.  Preserves r4-r9.
    push.w {{r5, r6, lr}}
    bl pix_hud_cal
    cmp r2, #0
    bne.w pix_hud_wait_done
    subs r5, r1, r0
    ble.w pix_hud_wait_prep
    addw r5, r5, #999
    movw r1, #1000
{_udiv(5, 5, 1)}    cmp r5, #99
    bls.w pix_hud_wait_sec
    movs r5, #99
pix_hud_wait_sec:
    ldr r0, [r4, #0xed0]
    cmp r5, r0
    beq.w pix_hud_wait_done
    str r5, [r4, #0xed0]
    movs r0, #21
    bl pix_hud_table
    mov r6, r0
    ldr r0, [r6]
    mov r1, r5
    bl pix_hud_num
    ldr r0, [r6, #4]
    adds r0, #24
    mov r1, r5
    bl pix_hud_num
    movs r0, #21
    movs r1, #0
    bl pix_hud_idx
    b.w pix_hud_wait_done
pix_hud_wait_prep:
    ldr r0, [r4, #0xed0]
    cmp r0, #0
    beq.w pix_hud_wait_done
    movs r0, #0
    str r0, [r4, #0xed0]
    movs r0, #22
    movs r1, #0
    bl pix_hud_idx
pix_hud_wait_done:
    pop.w {{r5, r6, pc}}
pix_hud_frame:
    @ Frame about to run: "shooting n+1 / total",
    @ resident until the next frame or the result
    @ (the interval and centre/restore keep the last
    @ frame number).  Preserves r4-r9.
    push.w {{r5, r6, r7, lr}}
    bl pix_hud_cal
    cmp r2, #0
    bne.w pix_hud_frame_done
    ldr r5, [r4, #0x110]
    adds r5, #1
    ldr r7, [r4, #0x2e0]
    movs r0, #23
    bl pix_hud_table
    mov r6, r0
    ldr r0, [r6]
    adds r0, #8
    mov r1, r5
    bl pix_hud_num
    ldr r0, [r6]
    adds r0, #18
    mov r1, r7
    bl pix_hud_num
    ldr r0, [r6, #4]
    adds r0, #18
    mov r1, r5
    bl pix_hud_num
    ldr r0, [r6, #4]
    adds r0, #28
    mov r1, r7
    bl pix_hud_num
    movs r0, #23
    movs r1, #0
    bl pix_hud_idx
pix_hud_frame_done:
    pop.w {{r5, r6, r7, pc}}
pix_hud_end_early:
    @ v46 early pass (pix_end entry): success only.
    movs r0, #0
    b.w pix_hud_end_common
pix_hud_end:
    @ v46 late pass (after END log): cancel/failure only.
    movs r0, #1
pix_hud_end_common:
    @ r0 = 0 early / 1 late.  Abort table below:
    @ 1 exchange / 3 D2 / 4 move refused / 7 capture /
    @ 8 hold / 9,11 = failed, 2 = not stable,
    @ 5 = settings (bracketing split by +0xed4),
    @ 6 = wait timeout, 10 = arm timeout, 12 =
    @ canceled.  Abort 0 is success ONLY with every
    @ frame shot: the move-99 path (timeout/status)
    @ centres with abort unchanged and frames short,
    @ and must read as failed, never silently cleared.
    @ Success (user, 2026-12-17): hud_clear at once in
    @ the early pass, no complete banner (text 24 now
    @ unused, kept so indices stay put), and the late
    @ pass publishes nothing.  Everything else: the
    @ early pass publishes nothing, the late pass shows
    @ the cause for 3000 ms (a3c3cb55 expiry wake then
    @ hides it even in a static scene).
    push.w {{r5, r6, lr}}
    mov r6, r0
    bl pix_hud_cal
    cmp r2, #0
    bne.w pix_hud_end_done
    ldr r5, [r4, #0x2c]
    cmp r5, #12
    bhi.w pix_hud_end_fail
    adr.w r0, pix_hud_abort_tab
    ldrb r0, [r0, r5]
    cmp r5, #0
    bne.w pix_hud_end_5
    ldr r1, [r4, #0x110]
    ldr r2, [r4, #0x2e0]
    cmp r2, #0
    beq.w pix_hud_end_show
    cmp r1, r2
    blo.w pix_hud_end_show
    cmp r6, #0
    bne.w pix_hud_end_done
    ldr r1, [r4, #0xe80]
    cmp r1, #0
    beq.w pix_hud_end_clear
    @ v47: marking is owed after END (+0xe88; marking
    @ and its log reserve both key on it).  v49 (user):
    @ no "writing markers" banner -- clear at once, the
    @ same path as no-baseline success below, still with
    @ no complete banner.  Marking itself is unchanged
    @ (full_owned held, capture gate refusing shots, now
    @ silently); pix_mark_run success clear is then a
    @ host no-op, failure still shows text 34 for
    @ 3000 ms.  Text 33 stays unused (indices).
    movs r1, #1
    str r1, [r4, #0xe88]
    bl pix_hud_clear_call
    b.w pix_hud_end_done
pix_hud_end_clear:
    bl pix_hud_clear_call
    b.w pix_hud_end_done
pix_hud_end_5:
    cmp r5, #5
    bne.w pix_hud_end_show
    ldr r1, [r4, #0xed4]
    cmp r1, #0
    beq.w pix_hud_end_show
    movs r0, #29
    b.w pix_hud_end_show
pix_hud_end_fail:
    movs r0, #31
pix_hud_end_show:
    cmp r6, #0
    beq.w pix_hud_end_done
    movw r1, #3000
    bl pix_hud_idx
pix_hud_end_done:
    pop.w {{r5, r6, pc}}
pix_hud_abort_tab:
    .byte 31, 31, 28, 31, 31, 30, 27, 31, 31, 31, 26, 31, 25
    .balign 4
pix_hud_disarm:
    @ r0 = arm-side abort, r1 = saved cal identity.
    @ 13 (menu switch OFF) silently clears our banner
    @ -- the user is looking at the menu; 10 = arm
    @ timeout, 12 = canceled, 9 timer busy / 14 worker
    @ / 15 dispatcher = could not start.  A cal disarm
    @ (other than the silent clear) publishes nothing.
    cmp r0, #13
    beq.w pix_hud_disarm_clear
    cmp r1, #0
    bne.w pix_hud_disarm_ret
    cmp r0, #10
    beq.w pix_hud_disarm_timeout
    cmp r0, #12
    beq.w pix_hud_disarm_cancel
    movs r0, #32
    b.w pix_hud_disarm_show
pix_hud_disarm_timeout:
    movs r0, #26
    b.w pix_hud_disarm_show
pix_hud_disarm_cancel:
    movs r0, #25
pix_hud_disarm_show:
    movw r1, #3000
    b.w pix_hud_idx
pix_hud_disarm_clear:
pix_hud_clear_call:
    @ callable clear: pix_hud_clear/done expect the
    @ pix_hud_ui stack shape (r5/r6/lr pushed).
    push.w {{r5, r6, lr}}
    b.w pix_hud_clear
pix_hud_disarm_ret:
    bx lr
""" + hud_tables_asm + f"""
pix_cal_blob:
{cal_blob_asm}
    .balign 4
pix_logbuf:
    .space 24584
"""


def _enable_asm(man):
    """INIT: read PIXEL.CFG settings, force the switch OFF and
    write it back (no boot-ON trap), register the group-3
    sub-page and choice descriptors, register the input handler.
    OFF->ON arms in RAM only; the first timer callback exits
    the menu."""
    sub_desc, choice_desc = desc_helpers(
        int(man["menu_host"]["register_sub"], 16))
    enable_asm = (
        "    bl pix_config_read\n"
        "    movs r0, #0\n"
        "    str r0, [r4, #0xc]\n"
        "    str r0, [r4, #0x320]\n"
        "    str r0, [r4, #0x324]\n"
        "    bl pix_config_write\n"
        + sub_desc(0x240, 100, "pix_switch_label_str",
                   "value_fn", "action_fn", flags=0x300)
        + sub_desc(0x260, 200, "pix_frames_label_str",
                   "pix_frames_value_fn",
                   "pix_frames_action_fn", flags=0x300)
        + sub_desc(0x280, 300, "pix_delay_label_str",
                   "pix_delay_value_fn",
                   "pix_delay_action_fn", flags=0x300)
        + sub_desc(0x300, 400, "pix_cal_label_str",
                   "pix_cal_value_fn",
                   "pix_cal_action_fn", flags=0x300)
        + choice_desc(0x2a0, "pix_frames_label_str",
                      "pix_frames_count_fn",
                      "pix_frames_label_fn",
                      "pix_frames_current_fn",
                      "pix_frames_set_fn",
                      "pix_choice_preview_fn")
        + choice_desc(0x2c0, "pix_delay_label_str",
                      "pix_delay_count_fn",
                      "pix_delay_label_fn",
                      "pix_delay_current_fn",
                      "pix_delay_set_fn",
                      "pix_choice_preview_fn")
        + choice_desc(0xee0, "pix_cal_label_str",
                      "pix_frames_count_fn",
                      "pix_cal_label_fn",
                      "pix_frames_current_fn",
                      "pix_cal_set_fn",
                      "pix_choice_preview_fn")
        + sub_desc(0xf00, 350, "pix_interval_label_str",
                   "pix_interval_value_fn",
                   "pix_interval_action_fn", flags=0x300)
        + choice_desc(0xf20, "pix_interval_label_str",
                      "pix_interval_count_fn",
                      "pix_interval_label_fn",
                      "pix_interval_current_fn",
                      "pix_interval_set_fn",
                      "pix_choice_preview_fn")
        + "    bl pix_input_register\n")
    return enable_asm


def _extra_relocs(tail):
    """Literal pools too far for adr.w are emitted behind the
    0x5049584C marker word; the word after each marker is an
    absolute tail address and needs an ABS32 relocation.  The
    exact count is asserted so a new literal cannot slip by
    unrelocated."""
    _marker = struct.pack("<I", 0x5049584C)
    _pos = [i for i in range(len(tail) - 3)
            if bytes(tail[i:i + 4]) == _marker]
    assert len(_pos) == 42, _pos  # v48 -logbuf/log-path lits; +worker/log-path (v9), +premove/pf/cap-cb (v13), +set-table (v14), +disp/capgate/state lits (v19), +info/size/bracket lits (v20), +hdr3/hdr4/d2-cb lits (v21), +id/orig/tgt2/ok lits (v22 adr.w range, kept v23), +cal state lit (v27 scandir cb), +cb state lit (v27 state growth past adr.w range), +hdr5 lit (v30 interval header), +data/tgt lits (v43 adr.w range), +st22/meas lits (v46 adr.w range)
    return [i + 4 for i in _pos]


def pack_package(man, resident_id):
    check_labels(CONFIG, LABELS.values())
    tail, relocs, init_off = build_tail(
        CONFIG, man, _pixel_fns(man), _enable_asm(man),
        STATE_SIZE, LABEL_TABLES,
        extra_relocs=_extra_relocs)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
