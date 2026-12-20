"""SOUND.PATCH -- custom shutter sound from card WAV files.

No audio is embedded in the package.  Up to five user-supplied
files ``SHUTTER\\1.WAV`` .. ``5.WAV`` at the card root are probed
at boot; the chosen one is decoded tolerantly in camera (RIFF
chunk walk, PCM u8/s16/s24/s32 or float32, mono/stereo with
extra channels ignored, 8-96 kHz, WAVE_FORMAT_EXTENSIBLE),
peak-normalized, resampled to 48 kHz stereo and staged with the
firmware audio host.  A bad or missing WAV behaves as silent
OFF.  Only slots 1-5 are ever read.

Boot timing (v7): INIT only probes the five slots, reads the
config and, when a sound is enabled, creates the package's own
event-woken load task (``Z6SNDLD``, the PIXEL/REMOTE worker
shape; no timer slot, no sleep loop).  The first ``value_fn``
call -- menu finalize's ``write_all_slots``, the same guaranteed
post-INIT call SLOW's lazy registration relies on -- signals
that task and returns the row text at once, so reading and
decoding the WAV no longer sits inside INIT/finalize and the
extensions are ready without waiting for it.  The task decodes
once and returns; later loads (menu switch / selection / volume
previews) stay synchronous in the menu task, serialised against
the boot load by one lock so the shared decode state, staging
and switching OFF can never interleave.  If task creation fails,
that first ``value_fn`` decodes synchronously, as v6 did in INIT.
Factual window, not a designed silence: a shot fired after
finalize but before the background decode has staged the sound
has nothing staged and is silent.  That window is the decode
itself (card read of at most 1.25 MiB plus the resample of at
most 65536 output frames; a typical ~0.4 s 48 kHz file is far
under both caps) and it replaces, it does not add to, the time
v6 spent decoding before the menu was ready at all.  No delay,
grace or retry is invented around it.  Decode buffers are
transient: the input buffer is the file's actual capped size,
the output buffer is the 0x40000 stage cap, and both are freed
on every path (stage copies the PCM into host-owned memory), so
the package holds no audio buffer between loads.

Menu: 快门声 / Shutter sound with sub-page 开关 / Enable,
声音选择 / Sound selection and 音量 / Volume (50/75/100/150/
200 %); list pages preview on move, OK confirms, left rolls
back.  Settings persist in ``Z6\\SOUND.CFG``; default OFF.
Stock prompt beeps (AF etc.) are NOT gated while enabled: the
host holds the single audio channel only for the duration of
its own playback (~0.4 s typical), so a stock beep is blocked
only then -- there is no resident suppression and no designed
silent period at boot (only the factual not-yet-staged window
above), and OFF holds nothing (loader/src/
sound_host.py).  Long exposures (>= 1 s) sound at start and
end.  The
trigger itself is firmware-side (a passive tap on the stock
callback common to all three exposure routes), so fast and long
exposures both sound, with no added delay or retry.

Interval timer (v9): the firmware trigger deliberately checks
no silent/electronic/mechanical gate and no shooting source,
and the switch lives in the extensions menu, which cannot be
opened while the stock interval timer runs, so a long interval
series would sound on every shot with no way to mute it short
of ending the series.  A second package task (``Z6SNDIV``,
created at INIT whether sound is on or off, signalled once
from the first finalize ``value_fn`` so nothing runs inside
INIT or races the remaining package loads) mutes the custom
shutter sound for the duration of a stock interval series.
While the package switch is on it sleep-polls the stock
interval state every 500 ms and, while a series is running or
paused, clears the sound host's enabled bit (the PIXEL
suppress shape: staged PCM untouched, retained/queued play
dropped); when the series ends it restores the bit.  An
immediate start fires its first shot after a fixed 3 s stock
delay, so the 500 ms poll sees the series about 2.5 s or more
before that shot; even a poll delayed a full off-state sleep
(see below) lands well inside the 3 s.  While the package
switch is off the task reads nothing but the switch itself,
once a second: no interval state, no host lookup, and any
mute claim it was holding is voided on the spot, never
restored -- switching off hands the host to the menu's own
stop, and switching back on re-stages through the menu, after
which the next poll judges the interval state afresh.  The
stock state is read, never called and never written: the one
struct ``0xC2376340`` (C 3.80), normalised exactly as the
stock getter at ``0x101FD124`` does (byte +5, plus the first
word -- 0 idle, 1/2 running, 3 paused only while the first
word is zero, a nonzero first word turning 0 or 3 into 1; the
boolean twin is ``0x101FEEF6``).  Values above 3 are not a
series and never mute (fail to stock behaviour).  Ownership,
so PIXEL needs no change: this task claims the mute only when
a poll actually finds the host enabled and clears it, it
re-clears on any later poll that finds it enabled again, and
it restores only its own claim, only while the package switch
is still on and a sound is still loaded (a disable or a failed
load clears the loaded selection, so a claim left over from
before one can never re-enable a stopped host).  PIXEL armed
first therefore leaves nothing to claim until PIXEL restores
mid-series, which the next poll clears and claims; this task
first leaves PIXEL "already disabled", and a series ending
inside PIXEL's arm window restores a bit PIXEL's series entry
clears and re-snapshots itself.  A sound already playing is
not cut, and a shot fired within one poll of the state
changing can still sound -- both are stated limits, not
hidden.  The task writes no card file and holds no buffer.

Example recordings and their licences: see ATTRIBUTION.md and
make_shutter_wavs.py in this directory.  This is an independent
rewrite; no third-party sound implementation is used.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from package_common import (F_CLOSE, F_LSEEK, F_MALLOC, F_OPEN, F_READ,
                            F_WRITE, _label_table_asm, _udiv,
                            build_tail, check_labels,
                            desc_helpers, pack)  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "loader" / "src"))
from meta_section import PKG_SOUN  # noqa: E402

CONFIG = dict(
    file="SOUND.PATCH", version=9,
    pkg=PKG_SOUN, name="SOUND", order_key=400, summary_prio=0,
    flags=3, summary=False,  # no summary_fn: row shows selection
    label=("快门声", "Shutter sound"),
    magic_ok=0x5A365539,    # 'Z6U9'
    magic_full=0x5A365546,  # 'Z6UF'
    magic_bad=0x5A365542)   # 'Z6UB'
LABELS = {
    "switch": ("开关", "Enable"),
    "choose": ("声音选择", "Sound selection"),
    "vol": ("音量", "Volume"),
}
STATE_SIZE = 348
LABEL_TABLES = 4

# Stock heap / task API, C 3.80 (loader w_free / w_delay and the
# register_client shape PIXEL, AF and REMOTE already copy; the
# descriptor template is cloned whole, stack and priority are
# not touched).  F_MALLOC is in package_common.
F_FREE = 0x10164A56             # free(ptr), pool 0 hardcoded
TASK_DELAY = 0x10170CCA         # w_delay(ms), task sleep
TASK_TEMPLATE, TASK_EVENT_CREATE = 0xC18FE314, 0x10171008
TASK_CREATE, TASK_ENTRY = 0x10170BF6, 0x10170CEC
TASK_START, TASK_SIGNAL = 0x10170D32, 0x10170D38
TASK_DELETE, TASK_EVENT_DELETE = 0x10036048, 0x10052F20
DCACHE_CLEAN = 0x101EBD3C

# Stock interval timer, C 3.80 (read-only, the one struct; see
# the module docstring for the getter and the normalisation).
IV_STRUCT = 0xC2376340
IV_POLL_MS = 500         # switch on: interval poll cadence
IV_OFF_MS = 1000         # switch off: re-read the switch only
# Sound-host state location, mirroring sound_host au_block /
# au_state_get exactly (the same interlock PIXEL already uses;
# the host API has a state query but no enabled-bit setter).
IV_OWN_PAGE = 0xC18335A4
IV_HOST_MAGIC = 0x5A364853
IV_STATE_MAGIC = 0x5A364155
IV_STATE_OFF = 8200
MARKER = 0x534E4449      # 'SNDI', state literal relocation marker


def _sound_fns(man):
    """SOUND.PATCH TAIL functions (menu row + config + WAV decode).

    Internal convention: r4 = package state, preserved by every
    snd_* helper.  State fields beyond the menu desc (+0x40):
    +0xc selection, +0x10 actions, +0x14 loaded_sel, +0x18 err,
    +0x20 volume idx 0..4 (50/75/100/150/200%),
    +0x24 chosen sound 1..5 (0 = none exist), +0x28 enabled 0/1,
    +0x2c exist mask (bit n-1 = SHUTTER\\<n>.WAV present at boot)
    (selection +0xc is kept synced: enabled ? chosen : 0),
    +0x1c boot load dispatched/tried, +0x30 committed volume,
    +0x34 load-task client (0 = none/creation failed),
    +0x38 load lock, +0x3c load-task pending bit,
    +0x60 in_buf, +0x64 out_buf (both transient, 0 between loads),
    +0x68 in_len, +0x6c format, +0x70 channels used, +0x74 rate,
    +0x78 bits, +0x7c data_off, +0x80 data_len, +0x84 frames_in,
    +0x88 frames_out, +0x8c peak, +0x90 gain_q16, +0x94 step_q16,
    +0x9c fd, +0xa0 frac, +0xa8 stride,
    +0xac bytes/sample; choice descs +0x110/+0x130
    Interval task +0x150 client, +0x154 signalled once,
    +0x158 mute claim (state size 348).  Err: 1 open, 2 read,
    3 riff, 4 fmt,
    5 rate/bits, 6 data, 7 malloc, 8 stage, 10 silent.
    """
    snd = man["sound"]
    choice_open = int(man["menu_host"]["choice_open"], 16)
    stage = int(snd["stage"], 16)
    trigger = int(snd["trigger"], 16)
    stop = int(snd["stop"], 16)

    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    def mov32(reg, val):
        return (f"    movw {reg}, #0x{val & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{val >> 16:04x}\n")

    strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                    for t in ("OFF", "1", "2", "3", "4", "5",
                              "OFF", "1?", "2?", "3?", "4?", "5?"))
    paths = b"".join(
        (f"A:\\SHUTTER\\{n}.WAV".encode() + b"\0").ljust(32, b"\0")
        for n in (1, 2, 3, 4, 5))
    cfg_path = (b"A:\\Z6\\SOUND.CFG\0").ljust(16, b"\0")
    vol_strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                         for t in ("50%", "75%", "100%", "150%", "200%"))
    # Choice-page labels (UTF-16, fixed width so scroll rebinds keep
    # the cached widget length): "*n"/" n" per slot, "* 50%"/"  50%"
    # per volume step; marker = current value.
    choose_labels = b"".join(
        (m + str(n)).encode("utf-16-le").ljust(8, b"\0")
        for n in (1, 2, 3, 4, 5) for m in ("*", " "))
    vol_labels = b"".join(
        (m + t.rjust(4)).encode("utf-16-le").ljust(12, b"\0")
        for t in ("50%", "75%", "100%", "150%", "200%")
        for m in ("*", " "))
    return f"""
    b.w snd_code_start
    .balign 4
    .hword 0xdeff
    .hword 0xdeff
snd_val_strs:
    .byte {", ".join(str(b) for b in strs)}
snd_wav_paths:
    .byte {", ".join(str(b) for b in paths)}
snd_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
snd_vol_strs:
    .byte {", ".join(str(b) for b in vol_strs)}
choose_labels:
    .byte {", ".join(str(b) for b in choose_labels)}
vol_labels:
    .byte {", ".join(str(b) for b in vol_labels)}
{_label_table_asm("vol_label_str", LABELS["vol"])}{_label_table_asm("switch_label_str", LABELS["switch"])}{_label_table_asm("choose_label_str", LABELS["choose"])}
snd_on_str:
    .byte {", ".join(str(b) for b in b"ON\0\0\0\0\0\0")}
    .balign 2
snd_code_start:
value_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl iv_start_once
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w val_str
    ldr r1, [r4, #0x14]
    cmp r1, r0
    beq.w val_str
    ldr r1, [r4, #0x1c]
    cmp r1, #0
    bne.w val_str
    movs r1, #1
    str r1, [r4, #0x1c]
    @ First call is menu finalize's write_all_slots: hand the
    @ boot decode to the load task and return the row text now.
    @ No task (creation failed at INIT) = decode here, as v6.
    ldr r0, [r4, #0x34]
    cmp r0, #0
    beq.w val_sync
    bl snd_worker_signal
    b.w val_str
val_sync:
    bl snd_load_stage
val_str:
    ldr r0, [r4, #0xc]
    cmp r0, #5
    bls.w val_sel_ok
    movs r0, #0
val_sel_ok:
    ldr r1, [r4, #0x18]
    cmp r1, #0
    beq.w val_idx
    cmp r0, #0
    beq.w val_idx
    adds r0, #6
val_idx:
    adr.w r1, snd_val_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
summary_fn:
    movs r0, #0
    bx lr
vol_value_fn:
    ldr r0, [r0, #0x20]
    cmp r0, #4
    bls.w vol_idx_ok
    movs r0, #2
vol_idx_ok:
    adr.w r1, snd_vol_strs
    add.w r0, r1, r0, lsl #3
    bx lr
vol_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0x130
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
vol_count_fn:
    movs r0, #5
    bx lr
vol_current_fn:
    ldr r0, [r0, #0x20]
    cmp r0, #4
    bls.w vol_cur_ok
    movs r0, #2
vol_cur_ok:
    bx lr
vol_label_fn:
    @ r0 = ctx, r1 = idx -> UTF-16 label, marker on committed
    @ step (+0x30; +0x20 is the temporary preview step)
    ldr r2, [r0, #0x30]
    cmp r2, #4
    bls.w vol_lab_ok
    movs r2, #2
vol_lab_ok:
    cmp r1, #4
    bls.w vol_lab_idx
    movs r1, #0
vol_lab_idx:
    adds r1, r1, r1
    cmp r2, r1, lsr #1
    beq.w vol_lab_ptr
    adds r1, #1
vol_lab_ptr:
    adr.w r0, vol_labels
    movs r2, #12
    mul r1, r1, r2
    adds r0, r0, r1
    bx lr
vol_preview_fn:
    @ temporary step for move preview; back re-previews original,
    @ confirm persists.  No config write here.
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #4
    bhi.w vol_prev_done
    str r1, [r4, #0x20]
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w vol_prev_done
    bl snd_load_stage
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w vol_prev_done
    bl snd_preview
vol_prev_done:
    movs r0, #0
    pop.w {{r4, pc}}
vol_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    cmp r1, #4
    bhi.w vol_set_done
    str r1, [r4, #0x20]
    str r1, [r4, #0x30]
    bl snd_config_write
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w vol_set_done
    bl snd_load_stage
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w vol_set_done
    bl snd_preview
vol_set_done:
    movs r0, #0
    pop.w {{r4, pc}}
snd_preview:
    @ trigger(1) only.
    push.w {{lr}}
    movs r0, #1
{call('r3', trigger)}    pop.w {{pc}}
snd_exists:
    @ r0 = slot 1..5 -> r0 = 1 if file existed at boot probe
    cmp r0, #1
    blo.w exists_no
    cmp r0, #5
    bhi.w exists_no
    ldr r1, [r4, #0x2c]
    subs r0, #1
    movs r2, #1
    lsl r2, r2, r0
    ands r1, r1, r2
    cmp r1, #0
    beq.w exists_no
    movs r0, #1
    bx lr
exists_no:
    movs r0, #0
    bx lr
snd_first_exist:
    @ -> r0 = lowest existing slot, 0 if none
    movs r0, #1
first_loop:
    cmp r0, #5
    bhi.w first_none
    ldr r1, [r4, #0x2c]
    subs r3, r0, #1
    movs r2, #1
    lsl r2, r2, r3
    ands r1, r1, r2
    cmp r1, #0
    bne.w first_done
    adds r0, #1
    b.w first_loop
first_none:
    movs r0, #0
first_done:
    bx lr
snd_probe:
    @ boot-only existence probe of SHUTTER\\1..5.WAV -> mask +0x2c
    push.w {{r5, lr}}
    movs r0, #0
    str r0, [r4, #0x2c]
    movs r5, #1
probe_loop:
    cmp r5, #5
    bhi.w probe_done
    subs r0, r5, #1
    adr.w r1, snd_wav_paths
    add.w r0, r1, r0, lsl #5
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w probe_next
{call('r3', F_CLOSE)}    ldr r0, [r4, #0x2c]
    subs r1, r5, #1
    movs r2, #1
    lsl r2, r2, r1
    orrs r0, r0, r2
    str r0, [r4, #0x2c]
probe_next:
    adds r5, #1
    b.w probe_loop
probe_done:
    pop.w {{r5, pc}}
snd_sync_sel:
    @ chosen must exist (else first existing / 0); selection =
    @ enabled && chosen ? chosen : 0; no files forces enabled off
    push.w {{lr}}
    ldr r0, [r4, #0x24]
    bl snd_exists
    cmp r0, #0
    bne.w sync_chosen_ok
    bl snd_first_exist
    str r0, [r4, #0x24]
sync_chosen_ok:
    ldr r0, [r4, #0x28]
    cmp r0, #0
    beq.w sync_off
    ldr r0, [r4, #0x24]
    cmp r0, #0
    bne.w sync_store
    str r0, [r4, #0x28]
sync_off:
    movs r0, #0
sync_store:
    str r0, [r4, #0xc]
    pop.w {{pc}}
switch_value_fn:
    ldr r0, [r0, #0x28]
    cmp r0, #0
    beq.w switch_off_str
    adr.w r0, snd_on_str
    bx lr
switch_off_str:
    adr.w r0, snd_val_strs
    bx lr
switch_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x28]
    eor.w r0, r0, #1
    str r0, [r4, #0x28]
    bl snd_sync_sel
    ldr r1, [r4, #0x10]
    adds r1, #1
    str r1, [r4, #0x10]
    movs r1, #1
    str r1, [r4, #0x1c]
    bl snd_config_write
    ldr r0, [r4, #0x28]
    cmp r0, #0
    beq.w switch_off
    bl snd_load_stage
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w switch_done
    bl snd_preview
    b.w switch_done
switch_off:
    bl snd_disable
switch_done:
    movs r0, #0
    pop.w {{r4, pc}}
choose_value_fn:
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0x24]
    bl snd_exists
    cmp r0, #0
    bne.w choose_have
    bl snd_first_exist
    b.w choose_disp
choose_have:
    ldr r0, [r4, #0x24]
choose_disp:
    cmp r0, #0
    beq.w choose_str
    ldr r1, [r4, #0x18]
    cmp r1, #0
    beq.w choose_str
    ldr r1, [r4, #0x28]
    cmp r1, #0
    beq.w choose_str
    ldr r1, [r4, #0xc]
    cmp r1, r0
    bne.w choose_str
    adds r0, #6
choose_str:
    adr.w r1, snd_val_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
choose_action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    add.w r0, r4, #0x110
{call('r3', choice_open)}    movs r0, #0
    pop.w {{r4, pc}}
snd_nth_exist:
    @ r1 = idx -> r0 = (idx+1)-th existing slot, 0 if none
    push.w {{r5, r6, r7, lr}}
    mov r7, r1
    movs r5, #1
    movs r6, #0
nth_loop:
    cmp r5, #5
    bhi.w nth_none
    mov r0, r5
    bl snd_exists
    cmp r0, #0
    beq.w nth_next
    cmp r6, r7
    beq.w nth_found
    adds r6, #1
nth_next:
    adds r5, #1
    b.w nth_loop
nth_found:
    mov r0, r5
    pop.w {{r5, r6, r7, pc}}
nth_none:
    movs r0, #0
    pop.w {{r5, r6, r7, pc}}
choose_count_fn:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    movs r5, #1
    movs r6, #0
cnt_loop:
    cmp r5, #5
    bhi.w cnt_done
    mov r0, r5
    bl snd_exists
    adds r6, r6, r0
    adds r5, #1
    b.w cnt_loop
cnt_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
choose_current_fn:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    movs r5, #1
    movs r6, #0
cur_loop:
    cmp r5, #5
    bhi.w cur_none
    mov r0, r5
    bl snd_exists
    cmp r0, #0
    beq.w cur_next
    ldr r0, [r4, #0x24]
    cmp r0, r5
    beq.w cur_found
    adds r6, #1
cur_next:
    adds r5, #1
    b.w cur_loop
cur_found:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
cur_none:
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
choose_label_fn:
    push.w {{r4, r5, lr}}
    mov r4, r0
    bl snd_nth_exist
    cmp r0, #0
    bne.w lab_slot
    movs r0, #1
lab_slot:
    subs r5, r0, #1
    adds r5, r5, r5
    ldr r0, [r4, #0x24]
    subs r0, #1
    cmp r0, r5, lsr #1
    beq.w lab_ptr
    adds r5, #1
lab_ptr:
    adr.w r0, choose_labels
    add.w r0, r0, r5, lsl #3
    pop.w {{r4, r5, pc}}
choose_preview_fn:
    @ temporary selection for move preview (chosen untouched);
    @ back re-previews the original, confirm persists.
    push.w {{r4, lr}}
    mov r4, r0
    bl snd_nth_exist
    cmp r0, #0
    beq.w prev_done
    ldr r1, [r4, #0x28]
    cmp r1, #0
    beq.w prev_done
    str r0, [r4, #0xc]
    bl snd_load_stage
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w prev_done
    bl snd_preview
prev_done:
    movs r0, #0
    pop.w {{r4, pc}}
choose_set_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl snd_nth_exist
    cmp r0, #0
    beq.w set_done
    str r0, [r4, #0x24]
    bl snd_sync_sel
    ldr r1, [r4, #0x10]
    adds r1, #1
    str r1, [r4, #0x10]
    movs r1, #1
    str r1, [r4, #0x1c]
    bl snd_config_write
    ldr r0, [r4, #0x28]
    cmp r0, #0
    beq.w set_done
    bl snd_load_stage
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w set_done
    bl snd_preview
set_done:
    movs r0, #0
    pop.w {{r4, pc}}
action_fn:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    ldr r5, [r4, #0xc]
    movs r6, #6
act_loop:
    adds r5, #1
    cmp r5, #5
    bls.w act_check
    movs r5, #0
    b.w act_found
act_check:
    mov r0, r5
    bl snd_exists
    cmp r0, #0
    bne.w act_found
    subs r6, #1
    bne.w act_loop
    movs r5, #0
act_found:
    cmp r5, #0
    beq.w act_sync_off
    movs r1, #1
    str r1, [r4, #0x28]
    str r5, [r4, #0x24]
    b.w act_synced
act_sync_off:
    movs r1, #0
    str r1, [r4, #0x28]
act_synced:
    bl snd_sync_sel
    ldr r1, [r4, #0x10]
    adds r1, #1
    str r1, [r4, #0x10]
    movs r1, #1
    str r1, [r4, #0x1c]
    bl snd_config_write
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w act_off
    bl snd_load_stage
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w act_done
    bl snd_preview
    b.w act_done
act_off:
    bl snd_disable
act_done:
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
snd_boot:
    push.w {{lr}}
    bl snd_probe
    bl snd_config_read
    bl snd_sync_sel
    ldr r0, [r4, #0x20]
    str r0, [r4, #0x30]
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w boot_interval
    @ Enabled: create the load task only.  Nothing is signalled
    @ here, so no card read or decode runs inside INIT or races
    @ the remaining package loads; value_fn at menu finalize
    @ dispatches it.  OFF creates no load task.
    bl snd_ensure_worker
boot_interval:
    @ Interval poll task last, on or off (sound can be switched
    @ on later), so the boot sequence above is untouched;
    @ created only, signalled from the first value_fn.
    @ Creation failure leaves the client 0 and the package
    @ as before this feature: no interval mute, the rest
    @ unchanged.
    bl iv_ensure_worker
boot_done:
    pop.w {{pc}}
snd_lock:
    @ -> r0 0 acquired / 1 timed out (1000 x 10 ms; a decode is
    @ a <=1.25 MiB read plus <=65536 output frames, orders of
    @ magnitude under that).  One lock for every decode/stage
    @ and for switching OFF, so the boot task and the menu task
    @ can never share the decode state or stage after a stop.
    @ Contention is the menu waiting out the boot decode it
    @ would otherwise have waited for in INIT.  Preserves r4.
    push.w {{r5, lr}}
    movw r5, #1000
lock_try:
    ldrex r0, [r4, #0x38]
    cmp r0, #0
    bne.w lock_busy
    movs r0, #1
    strex r1, r0, [r4, #0x38]
    cmp r1, #0
    bne.w lock_try
    dmb sy
    movs r0, #0
    pop.w {{r5, pc}}
lock_busy:
    clrex
    subs r5, #1
    beq.w lock_timeout
    movs r0, #10
{call('r3', TASK_DELAY)}    b.w lock_try
lock_timeout:
    movs r0, #1
    pop.w {{r5, pc}}
snd_unlock:
    dmb sy
    movs r0, #0
    str r0, [r4, #0x38]
    dmb sy
    bx lr
snd_disable:
    @ Switch OFF under the load lock: if the boot task is mid
    @ decode this waits it out, so its stage can never land
    @ after the stop and re-enable a sound just switched off.
    @ A lock timeout still stops (never unlocks another task).
    push.w {{r5, lr}}
    bl snd_lock
    mov r5, r0
    movs r0, #0
    str r0, [r4, #0x14]
    str r0, [r4, #0x18]
{call('r3', stop)}    cmp r5, #0
    bne.w dis_done
    bl snd_unlock
dis_done:
    pop.w {{r5, pc}}
snd_load_stage:
    @ Locked decode+stage; a lock timeout loads nothing rather
    @ than touch decode state another task owns.
    push.w {{lr}}
    bl snd_lock
    cmp r0, #0
    bne.w ls_wrap_done
    bl snd_load_inner
    bl snd_unlock
ls_wrap_done:
    pop.w {{pc}}
snd_worker_signal:
    @ Pending bit first, then the event (REMOTE rm_signal shape);
    @ caller has checked the client exists.
    push.w {{lr}}
snd_sig_pend:
    ldrex r0, [r4, #0x3c]
    orr.w r0, r0, #1
    strex r1, r0, [r4, #0x3c]
    cmp r1, #0
    bne.w snd_sig_pend
    dmb sy
    ldr r0, [r4, #0x34]
    movs r1, #1
{call('r3', TASK_SIGNAL)}    pop.w {{pc}}
snd_worker_cb:
    @ Load task callback (bits in r0 ignored; the trampoline
    @ holds the client in r4 -- preserved).  Event-woken, one
    @ boot decode, returns: no sleep loop, no polling.  The
    @ selection is re-read here, so a sound switched off or
    @ already loaded from the menu before this task ran is not
    @ loaded again.
    push.w {{r4, r5, lr}}
    adr.w r4, state
snd_worker_drain:
    ldrex r5, [r4, #0x3c]
    cmp r5, #0
    beq.w snd_worker_done
    movs r0, #0
    strex r1, r0, [r4, #0x3c]
    cmp r1, #0
    bne.w snd_worker_drain
    dmb sy
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w snd_worker_drain
    ldr r1, [r4, #0x14]
    cmp r1, r0
    beq.w snd_worker_drain
    bl snd_load_stage
    b.w snd_worker_drain
snd_worker_done:
    clrex
    pop.w {{r4, r5, pc}}
snd_ensure_worker:
    @ PIXEL/REMOTE task creation, renamed: client 0x60 zeroed,
    @ descriptor template 0x1c copied to client+0x40 + dcache
    @ clean, name "Z6SNDLD" written over the whole name field
    @ and NUL-terminated, [client+0x5c] = -1, event create, cb
    @ snd_worker_cb|1 + mask 1, task create with the stock
    @ trampoline entry, task start, same cleanup calls.  The
    @ client is published to +0x34 only after registration
    @ succeeds; any failure leaves it 0 and value_fn decodes
    @ synchronously instead.  Idempotent; preserves r4.  The
    @ template is the loader task's own descriptor, so this
    @ task has the stack that already ran this decode in INIT
    @ and the loader's priority: signalling it from finalize
    @ is not expected to preempt the loader, it runs when the
    @ loader blocks or finishes (scheduling itself is
    @ camera-only; either order is correct, stage accepts the
    @ pre-finalize block).
    push.w {{r5, r6, lr}}
    ldr r0, [r4, #0x34]
    cmp r0, #0
    bne.w snd_wok_done
    movs r0, #0x60
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w snd_wok_fail
    mov r5, r0
    movs r1, #0
    movs r2, #0x60
snd_wok_zero:
    subs r2, #4
    str r1, [r5, r2]
    bne.w snd_wok_zero
    add.w r0, r5, #0x40
{mov32('r1', TASK_TEMPLATE)}    movs r2, #0x1c
snd_wok_copy:
    subs r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne.w snd_wok_copy
    movs r1, #0x1c
{call('r3', DCACHE_CLEAN)}    movw r0, #0x365a
    movt r0, #0x4e53
    str r0, [r5, #0x50]
    movw r0, #0x4c44
    movt r0, #0x0044
    str r0, [r5, #0x54]
    movs r0, #0
    str r0, [r5, #0x58]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{call('r3', TASK_EVENT_CREATE)}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble.w snd_wok_regfail
    adr.w r0, snd_worker_cb
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{mov32('r1', TASK_ENTRY | 1)}    add.w r2, r5, #0x40
{call('r3', TASK_CREATE)}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble.w snd_wok_cleanup2
    cmp r6, #0
    bne.w snd_wok_cleanup1
    mov r0, r5
{call('r3', TASK_START)}    cmp r0, #0
    bne.w snd_wok_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #0x34]
    dmb sy
snd_wok_done:
    pop.w {{r5, r6, pc}}
snd_wok_cleanup1:
    ldr r0, [r5]
{call('r3', TASK_DELETE)}    cmp r0, #0
    bne.w snd_wok_regfail
    movs r0, #0
    str r0, [r5]
snd_wok_cleanup2:
    ldr r0, [r5, #0x20]
{call('r3', TASK_EVENT_DELETE)}    cmp r0, #0
    bne.w snd_wok_regfail
    movs r0, #0
    str r0, [r5, #0x20]
snd_wok_regfail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
snd_wok_fail:
    pop.w {{r5, r6, pc}}
snd_stop_host:
    @ bad/missing file = silent off: release any armed old sound
    push.w {{lr}}
{call('r3', stop)}    pop.w {{pc}}
snd_crc16:
    @ r0 = ptr, r1 = len -> r0 = CRC-16/XMODEM
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
crc_byte:
    cmp r5, #0
    beq.w crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w crc_next
    movw r0, #0x1021
    eors r6, r6, r0
crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w crc_bit
    b.w crc_byte
crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
snd_config_read:
    push.w {{r5, r6, lr}}
    sub sp, #32
    adr.w r0, snd_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w cfg_default
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w cfg_default
    ldr r0, [sp, #16]
    cmp r0, #8
    bne.w cfg_default
    ldr r0, [sp]
{mov32('r1', 0x4353365A)}    cmp r0, r1
    bne.w cfg_default
    ldrb r6, [sp, #4]
    cmp r6, #6
    bhi.w cfg_default
    mov r0, sp
    movs r1, #6
    bl snd_crc16
    ldrb r1, [sp, #6]
    lsl r1, r1, #8
    ldrb r2, [sp, #7]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w cfg_default
    str r6, [r4, #0xc]
    cmp r6, #0
    beq.w cfg_disabled
    movs r0, #1
    str r0, [r4, #0x28]
    str r6, [r4, #0x24]
    b.w cfg_vol
cfg_disabled:
    movs r0, #0
    str r0, [r4, #0x28]
    movs r0, #1
    str r0, [r4, #0x24]
cfg_vol:
    ldrb r6, [sp, #5]
    lsr r0, r6, #3
    cmp r0, #1
    blo.w cfg_vol_parse
    cmp r0, #6
    bhi.w cfg_vol_parse
    ldr r1, [r4, #0xc]
    cmp r1, #0
    bne.w cfg_vol_parse
    str r0, [r4, #0x24]
cfg_vol_parse:
    @ legacy encoding vol_legacy+1 (1=25% .. 6=200%); 25% removed,
    @ map 1->idx0 (50%), 2->0, 3->1, 4->2, 5->3, 6->4
    and.w r6, r6, #7
    cmp r6, #1
    blo.w cfg_vol_default
    cmp r6, #6
    bhi.w cfg_vol_default
    cmp r6, #1
    bne.w cfg_vol_map
    movs r6, #2
cfg_vol_map:
    subs r6, #2
    str r6, [r4, #0x20]
    b.w cfg_read_done
cfg_vol_default:
    movs r0, #2
    str r0, [r4, #0x20]
cfg_read_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
cfg_default:
    movs r0, #0
    str r0, [r4, #0xc]
    str r0, [r4, #0x28]
    movs r0, #1
    str r0, [r4, #0x24]
    movs r0, #2
    str r0, [r4, #0x20]
    add sp, #32
    pop.w {{r5, r6, pc}}
snd_config_write:
    push.w {{r5, r6, lr}}
    sub sp, #32
{mov32('r0', 0x4353365A)}    str r0, [sp]
    ldr r0, [r4, #0xc]
    strb r0, [sp, #4]
    ldr r0, [r4, #0x20]
    cmp r0, #4
    bls.w cfgw_vol_ok
    movs r0, #2
cfgw_vol_ok:
    adds r0, #2
    ldr r1, [r4, #0x24]
    cmp r1, #5
    bls.w cfgw_chosen_ok
    movs r1, #0
cfgw_chosen_ok:
    orr.w r0, r0, r1, lsl #3
    strb r0, [sp, #5]
    mov r0, sp
    movs r1, #6
    bl snd_crc16
    lsr r1, r0, #8
    strb r1, [sp, #6]
    strb r0, [sp, #7]
    adr.w r0, snd_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}cfgw_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
snd_free_bufs:
    @ Both decode buffers back to the heap, pointers cleared
    @ first; called on every load exit.  Stage has already
    @ copied the PCM into host-owned memory, so nothing here
    @ is referenced by playback.  Preserves r4.
    push.w {{lr}}
    ldr r0, [r4, #0x60]
    cmp r0, #0
    beq.w fb_out
    movs r1, #0
    str r1, [r4, #0x60]
{call('r3', F_FREE)}fb_out:
    ldr r0, [r4, #0x64]
    cmp r0, #0
    beq.w fb_done
    movs r1, #0
    str r1, [r4, #0x64]
{call('r3', F_FREE)}fb_done:
    pop.w {{pc}}
snd_load_inner:
    @ Load lock held.  Buffers are per-load: input sized to the
    @ file's actual capped length (the 1.25 MiB cap only when
    @ the file is that large or its size cannot be read), output
    @ the 0x40000 stage cap, both freed at ls_done whatever
    @ happened.  v6 kept 0x140000 + 0x40000 for the whole boot.
    push.w {{r5, r6, r7, r8, lr}}
    sub sp, #16
    ldr r0, [r4, #0xc]
    cmp r0, #1
    blo.w ls_done
    cmp r0, #5
    bhi.w ls_done
    ldr r0, [r4, #0xc]
    subs r0, #1
    adr.w r1, snd_wav_paths
    add.w r0, r1, r0, lsl #5
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w ls_open_err
    str r0, [r4, #0x9c]
    movw r6, #0
    movt r6, #0x14
    movs r1, #0
    movs r2, #2
    mov r3, sp
{call('r12', F_LSEEK)}    cmp r0, #1
    bne.w ls_size_cap
    ldr r0, [sp]
    cmp r0, #0
    beq.w ls_read_err_close
    cmp r0, r6
    bhs.w ls_size_cap
    mov r6, r0
ls_size_cap:
    mov r0, r6
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w ls_malloc_close
    str r0, [r4, #0x60]
    ldr r0, [r4, #0x9c]
    movs r1, #0
    movs r2, #0
    mov r3, sp
{call('r12', F_LSEEK)}    movs r5, #0
ls_read_loop:
    cmp r5, r6
    bhs.w ls_read_done
    subs r2, r6, r5
    movw r0, #0x4000
    cmp r2, r0
    bls.w ls_chunk_ok
    mov r2, r0
ls_chunk_ok:
    ldr r0, [r4, #0x9c]
    ldr r1, [r4, #0x60]
    adds r1, r1, r5
    add r3, sp, #4
{call('r12', F_READ)}    cmp r0, #0
    blt.w ls_read_break
    ldr r0, [sp, #4]
    cmp r0, #0
    beq.w ls_read_break
    adds r5, r5, r0
    b.w ls_read_loop
ls_read_break:
    cmp r5, #0
    beq.w ls_read_err_close
ls_read_done:
    ldr r0, [r4, #0x9c]
{call('r3', F_CLOSE)}    str r5, [r4, #0x68]
    movw r0, #0
    movt r0, #4
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w ls_malloc
    str r0, [r4, #0x64]
    bl snd_decode
    cmp r0, #0
    beq.w ls_decode_err
    lsl r1, r0, #2
    ldr r0, [r4, #0x64]
{call('r3', stage)}    cmp r0, #1
    bls.w ls_stage_ok
    movs r0, #8
    str r0, [r4, #0x18]
    movs r0, #0
    str r0, [r4, #0x14]
    b.w ls_done
ls_stage_ok:
    movs r0, #0
    str r0, [r4, #0x18]
    ldr r0, [r4, #0xc]
    str r0, [r4, #0x14]
    b.w ls_done
ls_decode_err:
    movs r0, #0
    str r0, [r4, #0x14]
    bl snd_stop_host
    b.w ls_done
ls_read_err_close:
    ldr r0, [r4, #0x9c]
{call('r3', F_CLOSE)}    movs r0, #2
    b.w ls_err
ls_open_err:
    movs r0, #1
    b.w ls_err
ls_malloc_close:
    ldr r0, [r4, #0x9c]
{call('r3', F_CLOSE)}ls_malloc:
    movs r0, #7
ls_err:
    str r0, [r4, #0x18]
    movs r0, #0
    str r0, [r4, #0x14]
    bl snd_stop_host
ls_done:
    bl snd_free_bufs
    add sp, #16
    pop.w {{r5, r6, r7, r8, pc}}
snd_div64_32:
    @ r0:r1 = dividend lo:hi, r2 = divisor -> r0 = quotient
    push.w {{r4, r5, lr}}
    movs r3, #0
    movs r5, #64
div_loop:
    lsls r0, r0, #1
    adcs r1, r1, r1
    adcs r3, r3, r3
    cmp r3, r2
    blo.w div_next
    subs r3, r3, r2
    adds r0, #1
div_next:
    subs r5, #1
    bne.w div_loop
    pop.w {{r4, r5, pc}}
snd_sample:
    @ r0 = frame idx (clamped), r1 = channel -> r0 = s16 sample
    push.w {{r5, lr}}
    cmp r0, #0
    bge.w smp_hi
    movs r0, #0
smp_hi:
    ldr r2, [r4, #0x84]
    subs r2, #1
    cmp r0, r2
    bls.w smp_ptr
    mov r0, r2
smp_ptr:
    ldr r2, [r4, #0xa8]
    mul r0, r0, r2
    ldr r2, [r4, #0xac]
    mul r1, r1, r2
    adds r0, r0, r1
    ldr r2, [r4, #0x60]
    adds r0, r0, r2
    ldr r2, [r4, #0x7c]
    adds r5, r0, r2
    ldr r0, [r4, #0x6c]
    cmp r0, #3
    beq.w smp_float
    ldr r0, [r4, #0x78]
    cmp r0, #8
    beq.w smp_u8
    cmp r0, #16
    beq.w smp_s16
    cmp r0, #24
    beq.w smp_s24
    ldr r0, [r5]
    asr r0, r0, #16
    pop.w {{r5, pc}}
smp_u8:
    ldrb r0, [r5]
    subs r0, #128
    lsl r0, r0, #8
    pop.w {{r5, pc}}
smp_s16:
    ldrsh r0, [r5]
    pop.w {{r5, pc}}
smp_s24:
    ldrb r0, [r5]
    ldrb r1, [r5, #1]
    orr.w r0, r0, r1, lsl #8
    ldrsb r1, [r5, #2]
    orr.w r0, r0, r1, lsl #16
    asr r0, r0, #8
    pop.w {{r5, pc}}
smp_float:
    ldr r0, [r5]
    lsr r1, r0, #23
    and.w r1, r1, #0xff
    cmp r1, #255
    bhs.w smp_fclamp
    cmp r1, #0
    beq.w smp_fzero
{mov32('r2', 0x7FFFFF)}    and r2, r0, r2
    orr.w r2, r2, #0x800000
    subs r1, #135
    cmp r1, #0
    bge.w smp_fshl
    rsb r1, r1, #0
    cmp r1, #24
    bhi.w smp_fzero
    lsr r2, r2, r1
    b.w smp_fsign
smp_fshl:
    cmp r1, #8
    bhi.w smp_fclamp
    lsl r2, r2, r1
    movw r1, #32767
    cmp r2, r1
    bls.w smp_fsign
    mov r2, r1
smp_fsign:
    tst.w r0, #0x80000000
    beq.w smp_fdone
    rsb r2, r2, #0
smp_fdone:
    mov r0, r2
    pop.w {{r5, pc}}
smp_fclamp:
    movw r2, #32767
    b.w smp_fsign
smp_fzero:
    movs r0, #0
    pop.w {{r5, pc}}
snd_cubic:
    @ r0..r3 = p0..p3, frac Q16 at state+0xa0 -> r0 = sample
    push.w {{r5, r6, r7, r8, r9, r10, r11, lr}}
    rsb r5, r0, #0
    adds r5, r5, r1, lsl #1
    adds r5, r5, r1
    subs r5, r5, r2, lsl #1
    subs r5, r5, r2
    adds r5, r5, r3
    lsl r6, r0, #1
    subs r6, r6, r1, lsl #2
    subs r6, r6, r1
    adds r6, r6, r2, lsl #2
    subs r6, r6, r3
    subs r7, r2, r0
    lsl r8, r1, #1
    ldr r9, [r4, #0xa0]
    umull r10, r11, r9, r9
    lsr r10, r10, #16
    orr.w r10, r10, r11, lsl #16
    umull r11, r0, r10, r9
    lsr r11, r11, #16
    orr.w r11, r11, r0, lsl #16
    lsl r2, r8, #16
    asr r3, r8, #16
    smull r0, r1, r7, r9
    adds r2, r2, r0
    adc r3, r3, r1
    smull r0, r1, r6, r10
    adds r2, r2, r0
    adc r3, r3, r1
    smull r0, r1, r5, r11
    adds r2, r2, r0
    adc r3, r3, r1
    lsr r0, r2, #17
    orr.w r0, r0, r3, lsl #15
    pop.w {{r5, r6, r7, r8, r9, r10, r11, pc}}
snd_apply:
    @ r0 = sample, r1 = out idx -> r0 = gained/faded/clamped
    push.w {{r5, lr}}
    ldr r2, [r4, #0x90]
    smull r0, r5, r0, r2
    lsr r0, r0, #16
    orr.w r0, r0, r5, lsl #16
    cmp r1, #8
    bhs.w app_tail
    adds r2, r1, #1
    lsl r2, r2, #13
    b.w app_fade
app_tail:
    ldr r2, [r4, #0x88]
    subs r2, r2, r1
    cmp r2, #240
    bhs.w app_soft
    movw r5, #273
    mul r2, r2, r5
app_fade:
    smull r0, r5, r0, r2
    lsr r0, r0, #16
    orr.w r0, r0, r5, lsl #16
app_soft:
    @ 150/200% only: soft limit T=22938 C=32113,
    @ out = sign*(32113 - 84180625/(a-13763)), a=|in|>T
    ldr r2, [r4, #0x20]
    cmp r2, #3
    blo.w app_clamp
    mov r2, r0
    cmp r2, #0
    bge.w app_soft_abs
    rsb r2, r2, #0
app_soft_abs:
    movw r5, #22938
    cmp r2, r5
    bls.w app_clamp
    movw r5, #13763
    subs r2, r2, r5
    movw r5, #0x7e91
    movt r5, #0x0504
{_udiv(2, 5, 2)}    movw r5, #32113
    subs r2, r5, r2
    cmp r0, #0
    bge.w app_soft_pos
    rsb r2, r2, #0
app_soft_pos:
    mov r0, r2
app_clamp:
    movw r2, #32767
    cmp r0, r2
    ble.w app_lo
    mov r0, r2
app_lo:
    movw r2, #32768
    rsb r2, r2, #0
    cmp r0, r2
    bge.w app_done
    mov r0, r2
app_done:
    pop.w {{r5, pc}}
    @ Volume gain table lives beside the decoder, NOT in the
    @ header strings: adr.w is addw/subw pc,#imm12 (range
    @ 4095) and keystone silently truncates a longer
    @ distance -- keystone silently truncates a longer
    @ distance and the gain read lands in code (peak test
    @ caught this when the tail grew).  Keep every adr.w
    @ target within 4095 B of its use site.
    .balign 2
snd_vol_gain_q8:
    .hword 128, 192, 256, 768, 1536
snd_decode:
    push.w {{r5, r6, r7, r8, r9, r10, r11, lr}}
    movs r0, #0
    str r0, [r4, #0x6c]
    str r0, [r4, #0x80]
    str r0, [r4, #0x8c]
    ldr r5, [r4, #0x60]
    ldr r6, [r4, #0x68]
    cmp r6, #44
    blo.w dec_err3
    ldr r0, [r5]
{mov32('r1', 0x46464952)}    cmp r0, r1
    bne.w dec_err3
    ldr r0, [r5, #8]
{mov32('r1', 0x45564157)}    cmp r0, r1
    bne.w dec_err3
    movs r7, #12
dec_chunk:
    adds r0, r7, #8
    cmp r0, r6
    bhi.w dec_parsed
    ldr r8, [r5, r7]
    adds r0, r7, #4
    ldr r9, [r5, r0]
    adds r10, r7, #8
{mov32('r1', 0x20746D66)}    cmp r8, r1
    beq.w dec_fmt
{mov32('r1', 0x61746164)}    cmp r8, r1
    beq.w dec_data
    b.w dec_next
dec_fmt:
    cmp r9, #16
    blo.w dec_err4
    adds r0, r10, #16
    cmp r0, r6
    bhi.w dec_err4
    ldrh r0, [r5, r10]
    str r0, [r4, #0x6c]
    adds r0, r10, #2
    ldrh r0, [r5, r0]
    str r0, [r4, #0x70]
    adds r0, r10, #4
    ldr r0, [r5, r0]
    str r0, [r4, #0x74]
    adds r0, r10, #12
    ldrh r0, [r5, r0]
    str r0, [r4, #0xa8]
    adds r0, r10, #14
    ldrh r0, [r5, r0]
    str r0, [r4, #0x78]
    ldr r0, [r4, #0x6c]
    movw r1, #0xfffe
    cmp r0, r1
    bne.w dec_next
    cmp r9, #40
    blo.w dec_next
    adds r0, r10, #40
    cmp r0, r6
    bhi.w dec_next
    adds r0, r10, #24
    ldrh r0, [r5, r0]
    str r0, [r4, #0x6c]
    b.w dec_next
dec_data:
    str r10, [r4, #0x7c]
    subs r0, r6, r10
    cmp r9, r0
    bls.w dec_data_len
    mov r9, r0
dec_data_len:
    str r9, [r4, #0x80]
    adds r0, r7, #4
    ldr r9, [r5, r0]
dec_next:
    cmp r9, r6
    bhi.w dec_parsed
    adds r7, r7, #8
    adds r7, r7, r9
    tst.w r9, #1
    beq.w dec_chunk
    adds r7, #1
    b.w dec_chunk
dec_parsed:
    ldr r0, [r4, #0x6c]
    cmp r0, #1
    beq.w dec_fmt_ok
    cmp r0, #3
    bne.w dec_err4
dec_fmt_ok:
    ldr r0, [r4, #0x70]
    cmp r0, #1
    blo.w dec_err5
    ldr r0, [r4, #0x74]
    movw r1, #8000
    cmp r0, r1
    blo.w dec_err5
{mov32('r1', 96000)}    cmp r0, r1
    bhi.w dec_err5
    ldr r0, [r4, #0x80]
    cmp r0, #0
    beq.w dec_err6
    ldr r0, [r4, #0x78]
    ldr r1, [r4, #0x6c]
    cmp r1, #3
    beq.w dec_float_bits
    cmp r0, #8
    beq.w dec_bits_ok
    cmp r0, #16
    beq.w dec_bits_ok
    cmp r0, #24
    beq.w dec_bits_ok
    cmp r0, #32
    bne.w dec_err5
    b.w dec_bits_ok
dec_float_bits:
    cmp r0, #32
    bne.w dec_err5
dec_bits_ok:
    lsr r0, r0, #3
    str r0, [r4, #0xac]
    ldr r1, [r4, #0x70]
    mul r1, r1, r0
    ldr r0, [r4, #0xa8]
    cmp r0, r1
    bhs.w dec_stride_ok
    mov r0, r1
    str r0, [r4, #0xa8]
dec_stride_ok:
    ldr r0, [r4, #0x80]
    ldr r1, [r4, #0xa8]
{_udiv(0, 0, 1)}dec_frames:
    cmp r0, #0
    beq.w dec_err6
    ldr r1, [r4, #0x74]
    lsr r2, r1, #1
    adds r1, r1, r2
    cmp r0, r1
    bls.w dec_frames_ok
    mov r0, r1
dec_frames_ok:
    str r0, [r4, #0x84]
    ldr r0, [r4, #0x70]
    cmp r0, #2
    bls.w dec_ch_ok
    movs r0, #2
    str r0, [r4, #0x70]
dec_ch_ok:
    movs r5, #0
dec_peak:
    ldr r0, [r4, #0x84]
    cmp r5, r0
    bhs.w dec_peak_done
    mov r0, r5
    movs r1, #0
    bl snd_sample
    cmp r0, #0
    bge.w dec_peak_abs
    rsb r0, r0, #0
dec_peak_abs:
    ldr r1, [r4, #0x8c]
    cmp r0, r1
    bls.w dec_peak_ch1
    str r0, [r4, #0x8c]
dec_peak_ch1:
    ldr r0, [r4, #0x70]
    cmp r0, #2
    blo.w dec_peak_next
    mov r0, r5
    movs r1, #1
    bl snd_sample
    cmp r0, #0
    bge.w dec_peak_abs1
    rsb r0, r0, #0
dec_peak_abs1:
    ldr r1, [r4, #0x8c]
    cmp r0, r1
    bls.w dec_peak_next
    str r0, [r4, #0x8c]
dec_peak_next:
    adds r5, #1
    b.w dec_peak
dec_peak_done:
    ldr r1, [r4, #0x8c]
    cmp r1, #0
    beq.w dec_err10
    movw r0, #0
    movt r0, #0x7200
{_udiv(0, 0, 1)}    movw r1, #0
    movt r1, #8
    cmp r0, r1
    bls.w dec_gain_ok
    mov r0, r1
dec_gain_ok:
    ldr r1, [r4, #0x20]
    cmp r1, #4
    bls.w dec_vol_ok
    movs r1, #2
dec_vol_ok:
    adr.w r2, snd_vol_gain_q8
    ldrh r1, [r2, r1, lsl #1]
    mul r0, r0, r1
    lsr r0, r0, #8
    str r0, [r4, #0x90]
    ldr r0, [r4, #0x74]
    lsl r0, r0, #16
    ldr r1, [r4, #0x74]
    lsr r1, r1, #16
    movw r2, #48000
    bl snd_div64_32
    str r0, [r4, #0x94]
    ldr r0, [r4, #0x84]
    movw r2, #48000
    umull r0, r1, r0, r2
    ldr r2, [r4, #0x74]
    bl snd_div64_32
    movw r1, #0
    movt r1, #1
    cmp r0, r1
    bls.w dec_out_ok
    mov r0, r1
dec_out_ok:
    cmp r0, #0
    beq.w dec_err6
    str r0, [r4, #0x88]
    movs r5, #0
    movs r6, #0
    movs r7, #0
    ldr r8, [r4, #0x64]
    ldr r9, [r4, #0x88]
    ldr r10, [r4, #0x94]
dec_loop:
    cmp r5, r9
    bhs.w dec_done
    str r7, [r4, #0xa0]
    subs r0, r6, #1
    movs r1, #0
    bl snd_sample
    mov r11, r0
    mov r0, r6
    movs r1, #0
    bl snd_sample
    push.w {{r0}}
    adds r0, r6, #1
    movs r1, #0
    bl snd_sample
    push.w {{r0}}
    adds r0, r6, #2
    movs r1, #0
    bl snd_sample
    mov r3, r0
    pop.w {{r2}}
    pop.w {{r1}}
    mov r0, r11
    bl snd_cubic
    mov r1, r5
    bl snd_apply
    strh r0, [r8]
    ldr r0, [r4, #0x70]
    cmp r0, #2
    blo.w dec_mono
    subs r0, r6, #1
    movs r1, #1
    bl snd_sample
    mov r11, r0
    mov r0, r6
    movs r1, #1
    bl snd_sample
    push.w {{r0}}
    adds r0, r6, #1
    movs r1, #1
    bl snd_sample
    push.w {{r0}}
    adds r0, r6, #2
    movs r1, #1
    bl snd_sample
    mov r3, r0
    pop.w {{r2}}
    pop.w {{r1}}
    mov r0, r11
    bl snd_cubic
    mov r1, r5
    bl snd_apply
    strh r0, [r8, #2]
    b.w dec_adv
dec_mono:
    ldrh r0, [r8]
    strh r0, [r8, #2]
dec_adv:
    adds r8, #4
    adds r5, #1
    adds r7, r7, r10
    lsr r0, r7, #16
    adds r6, r6, r0
    movw r0, #0xffff
    and r7, r7, r0
    b.w dec_loop
dec_done:
    mov r0, r5
    pop.w {{r5, r6, r7, r8, r9, r10, r11, pc}}
dec_err3:
    movs r0, #3
    b.w dec_err
dec_err4:
    movs r0, #4
    b.w dec_err
dec_err5:
    movs r0, #5
    b.w dec_err
dec_err6:
    movs r0, #6
    b.w dec_err
dec_err10:
    movs r0, #10
dec_err:
    str r0, [r4, #0x18]
    movs r0, #0
    pop.w {{r5, r6, r7, r8, r9, r10, r11, pc}}
    @ ---- interval timer mute (module docstring) ----
    @ Code lives at the tail end: every adr.w target
    @ here is local, and the package state comes through a
    @ relocated literal, so growing this block can never push
    @ an older adr.w out of its 4095 B range.
iv_start_once:
    @ First value_fn (menu finalize) signals the poll task once.
    @ No client (creation failed) = no interval mute, no retry
    @ loop in a menu callback.  Preserves r4.
    push.w {{lr}}
    ldr r0, [r4, #0x154]
    cmp r0, #0
    bne.w iv_start_done
    movs r0, #1
    str r0, [r4, #0x154]
    ldr r0, [r4, #0x150]
    cmp r0, #0
    beq.w iv_start_done
    movs r1, #1
{call('r3', TASK_SIGNAL)}iv_start_done:
    pop.w {{pc}}
iv_read_state:
    @ -> r0 normalised stock interval state, exactly the stock
    @ getter 0x101FD124: byte +5, with a nonzero first word
    @ turning 0 or 3 into 1 (3 is paused only while the first
    @ word is zero); 1, 2 and values above 3 pass through.
    @ Read-only, the one struct; preserves r4.
{mov32('r2', IV_STRUCT)}    ldrb r0, [r2, #5]
    ldr r1, [r2]
    cmp r0, #0
    beq.w iv_norm_word
    cmp r0, #3
    bne.w iv_norm_done
iv_norm_word:
    cmp r1, #0
    beq.w iv_norm_done
    movs r0, #1
iv_norm_done:
    bx lr
iv_snd_check:
    @ r0 candidate block -> r0 block or 0; clobbers r1, r2
    lsrs r1, r0, #28
    cmp r1, #0xc
    bne.w iv_snd_bad
    ldr r1, [r0]
{mov32('r2', IV_HOST_MAGIC)}    cmp r1, r2
    beq.w iv_snd_ok
iv_snd_bad:
    movs r0, #0
iv_snd_ok:
    bx lr
iv_host_state:
    @ -> r0 sound host state or 0 (sound_host au_block +
    @ au_state_get, both magics checked; looked up fresh every
    @ poll, never cached).  Preserves r4.
    push.w {{r5, lr}}
{mov32('r5', IV_OWN_PAGE)}    ldr r0, [r5, #0x28]
    subw r0, r0, #0x9c0
    bl iv_snd_check
    cmp r0, #0
    bne.w iv_have_block
    ldr r0, [r5, #0x24]
    bl iv_snd_check
    cmp r0, #0
    beq.w iv_host_done
iv_have_block:
    movw r1, #{IV_STATE_OFF}
    adds r0, r0, r1
    ldr r1, [r0]
{mov32('r2', IV_STATE_MAGIC)}    cmp r1, r2
    bne.w iv_host_bad
    ldr r1, [r0, #68]
    cmp r1, r2
    beq.w iv_host_done
iv_host_bad:
    movs r0, #0
iv_host_done:
    pop.w {{r5, pc}}
iv_apply:
    @ r0 = normalised interval state; one poll's mute decision.
    @ Writes the host flags byte only on a real transition of
    @ its enabled bit, so a running series is not poked twice
    @ a second and the exposure state machine's own latches
    @ stay its own.  A host state that cannot be found is left
    @ entirely alone, claim included.  Preserves r4.
    push.w {{r5, r6, r7, lr}}
    mov r7, r0
    bl iv_host_state
    cmp r0, #0
    beq.w iv_apply_done
    mov r5, r0
    ldrb r6, [r5, #16]
    cmp r7, #1
    blo.w iv_not_active
    cmp r7, #3
    bhi.w iv_not_active
    @ Running or paused.  Already off is somebody else's mute
    @ (PIXEL): no claim, no write.  If that mute lifts
    @ mid-series a later poll finds the bit on, clears it and
    @ claims it then.
    tst.w r6, #1
    beq.w iv_apply_done
    @ PIXEL's clear: enabled, retained and callback-start, plus
    @ any queued play.  A sound already playing is not cut.
    bic.w r6, r6, #0x13
    strb r6, [r5, #16]
iv_clear_pend:
    ldrex r0, [r5, #44]
    bic.w r0, r0, #1
    strex r1, r0, [r5, #44]
    cmp r1, #0
    bne.w iv_clear_pend
    dmb sy
    movs r0, #1
    str r0, [r4, #0x158]
    b.w iv_apply_done
iv_not_active:
    @ Idle, or a value above 3 (not a series).  Only our own
    @ claim is restored, and the claim is dropped either way.
    ldr r0, [r4, #0x158]
    cmp r0, #0
    beq.w iv_apply_done
    movs r0, #0
    str r0, [r4, #0x158]
    @ The switch is re-read here, not trusted from the loop
    @ top: turned off since this poll began, it wins and
    @ nothing is restored.  A cleared loaded selection (the
    @ menu's disable, or a failed load) likewise wins, so a
    @ claim from before one can never re-enable a stopped
    @ host; and a bit somebody else turned back on is theirs.
    ldr r0, [r4, #0x28]
    cmp r0, #0
    beq.w iv_apply_done
    ldr r0, [r4, #0x14]
    cmp r0, #0
    beq.w iv_apply_done
    tst.w r6, #1
    bne.w iv_apply_done
    orr.w r6, r6, #1
    strb r6, [r5, #16]
    dmb sy
iv_apply_done:
    pop.w {{r5, r6, r7, pc}}
iv_worker_cb:
    @ Signalled once, never returns (GRID Z6GRID shape).  The
    @ switch decides the cadence.  Off: any claim is voided
    @ without a restore (the menu's stop owns the host; a
    @ later switch-on re-stages through the menu and the next
    @ poll starts afresh), the interval struct and the host
    @ are not even read, and the switch alone is re-read after
    @ 1 s.  On: poll the interval state, decide, sleep 500 ms
    @ -- an immediate start's fixed 3 s stock delay before its
    @ first shot leaves about 2.5 s or more of margin, and the
    @ worst first poll after a switch-on is one 1 s off-sleep
    @ away, still inside that delay.
    push.w {{r4, r5, lr}}
    adr.w r4, iv_state_lit
    ldr r4, [r4, #4]
iv_loop:
    ldr r0, [r4, #0x28]
    cmp r0, #0
    bne.w iv_poll
    movs r0, #0
    str r0, [r4, #0x158]
    movw r0, #{IV_OFF_MS}
{call('r3', TASK_DELAY)}    b.w iv_loop
iv_poll:
    bl iv_read_state
    bl iv_apply
    movw r0, #{IV_POLL_MS}
{call('r3', TASK_DELAY)}    b.w iv_loop
iv_ensure_worker:
    @ snd_ensure_worker shape renamed Z6SNDIV, client at +0x150,
    @ callback iv_worker_cb.  Created unsignalled; the first
    @ value_fn signals it.  Idempotent; preserves r4.
    push.w {{r5, r6, lr}}
    ldr r0, [r4, #0x150]
    cmp r0, #0
    bne.w iv_wok_done
    movs r0, #0x60
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w iv_wok_fail
    mov r5, r0
    movs r1, #0
    movs r2, #0x60
iv_wok_zero:
    subs r2, #4
    str r1, [r5, r2]
    bne.w iv_wok_zero
    add.w r0, r5, #0x40
{mov32('r1', TASK_TEMPLATE)}    movs r2, #0x1c
iv_wok_copy:
    subs r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne.w iv_wok_copy
    movs r1, #0x1c
{call('r3', DCACHE_CLEAN)}    movw r0, #0x365a
    movt r0, #0x4e53
    str r0, [r5, #0x50]
    movw r0, #0x4944
    movt r0, #0x0056
    str r0, [r5, #0x54]
    movs r0, #0
    str r0, [r5, #0x58]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{call('r3', TASK_EVENT_CREATE)}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble.w iv_wok_regfail
    adr.w r0, iv_worker_cb
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{mov32('r1', TASK_ENTRY | 1)}    add.w r2, r5, #0x40
{call('r3', TASK_CREATE)}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble.w iv_wok_cleanup2
    cmp r6, #0
    bne.w iv_wok_cleanup1
    mov r0, r5
{call('r3', TASK_START)}    cmp r0, #0
    bne.w iv_wok_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #0x150]
    dmb sy
iv_wok_done:
    pop.w {{r5, r6, pc}}
iv_wok_cleanup1:
    ldr r0, [r5]
{call('r3', TASK_DELETE)}    cmp r0, #0
    bne.w iv_wok_regfail
    movs r0, #0
    str r0, [r5]
iv_wok_cleanup2:
    ldr r0, [r5, #0x20]
{call('r3', TASK_EVENT_DELETE)}    cmp r0, #0
    bne.w iv_wok_regfail
    movs r0, #0
    str r0, [r5, #0x20]
iv_wok_regfail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
iv_wok_fail:
    pop.w {{r5, r6, pc}}
    .balign 4
iv_state_lit:
    .word {MARKER}, state
"""


def _enable_asm(man):
    """INIT: register the three sub-page rows and the two choice
    descriptors, then probe SHUTTER\\1..5.WAV, load config and
    create (not signal) the boot load task when enabled."""
    sub_desc, choice_desc = desc_helpers(
        int(man["menu_host"]["register_sub"], 16))
    enable_asm = (
        sub_desc(0xB0, 100, "switch_label_str",
                 "switch_value_fn", "switch_action_fn")
        + sub_desc(0xD0, 200, "choose_label_str",
                   "choose_value_fn", "choose_action_fn")
        + sub_desc(0xF0, 300, "vol_label_str",
                   "vol_value_fn", "vol_action_fn")
        + choice_desc(0x110, "choose_label_str",
                      "choose_count_fn", "choose_label_fn",
                      "choose_current_fn", "choose_set_fn",
                      "choose_preview_fn")
        + choice_desc(0x130, "vol_label_str",
                      "vol_count_fn", "vol_label_fn",
                      "vol_current_fn", "vol_set_fn",
                      "vol_preview_fn")
        + "    bl snd_boot\n")
    return enable_asm


def pack_package(man, resident_id):
    check_labels(CONFIG, LABELS.values())
    def extra_relocs(tail):
        pos = [i for i in range(len(tail) - 3)
               if bytes(tail[i:i + 4]) == struct.pack("<I", MARKER)]
        assert len(pos) == 1, pos   # interval state literal
        return [i + 4 for i in pos]

    tail, relocs, init_off = build_tail(
        CONFIG, man, _sound_fns(man), _enable_asm(man),
        STATE_SIZE, LABEL_TABLES, extra_relocs=extra_relocs)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
