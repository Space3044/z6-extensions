#!/usr/bin/env python3
"""Audio host in loader EG C cave (consumer rewrite 2026-12-14,
short-exposure retention fix same day).

Model: own consumer task on the stock task API, flag+wake like
WL #52/#47 (mechanism borrowed, implementation own loader API,
no WL core).  Producers (exposure hook, trigger, stop, item
callback, watchdog) only set a pending bit, dmb, and signal
0x10170d38(client, 1); the consumer task drains pending and
runs the whole stock beep open there.  The exposure hook does
zero sync RPC and arms no timer.  No invented delay/retry/
grace/polling anywhere.

Short-exposure retention (the 1/13-and-faster silence): the
consumer may first run inside the readout period, where the
open is discarded once -- stock-idle busy yield (err5) or an
ev14/17/1a/15 rejection (err1-4).  au_play_once therefore
returns a distinguishable result (0 played / 1 busy-yield /
2 ev-fail / 3 can-play-fail).  For an exposure P_PLAY request
(not preview) the consumer then RETAINS the same request:
F_RETAINED set + P_PLAY pending bit re-set, and the drain
exits WITHOUT self-signalling (no timer, no retry loop, no
poll).  The retained request is re-driven wake-only by stock
state events that already reach this host: exposure event 7
(any duration; wake-only if retained, so a long exposure
whose start was retained sounds once, not twice, while a
long exposure whose start already played still queues the
end sound as before; short with nothing retained queues
nothing), safety 15, safety 16 (toplcd dispatch already
forwards 15/16 to sound_exp_event; 16 was previously
ignored here, now wake-only if retained, F_EXP untouched),
and item_cb DONE (P_DONE signal; the consumer snapshot then
also takes the retained P_PLAY).  A fresh exp6 while
retained coalesces into the same single pending bit (one
play).  Preview busy/ev failure keeps the old discard
semantics.  STOP/disable (au_stop producer + consumer STOP
dispatch) and a successful stage-swap clear the retained
flag+pending bit, so no late play follows them.  Burst
truncate/replay semantics are unchanged; a burst replay
(F_REPLAY intent) that fails busy/ev in settle is retained
the same way, a preview-after replay failure is discarded.
Residual, by design: if ev15 is accepted but playback is
swallowed downstream, trig increments and no retention can
see it (trig+=N silent pattern); consumer priority vs the
readout tasks remains unproven on camera.

Pending atomicity: producer OR and consumer snapshot-clear
(and retained-bit clear) are ldrex/strex loops, closing the
lost-wake window between snapshot and clear.  A producer
that sets a bit while the consumer runs signals as before;
the event bit latches and the trampoline re-runs the
callback, which is also how bits arriving during a retained
attempt (drain exits) are taken next.

Consumer creation: lazy at first sound_stage (loader INIT or
menu task context), idempotent.  Client struct 0x60 B malloc,
descriptor template copied 0x1c B from RAM 0xc18fe314 to
client+0x40, name "Z6SOUND" at client+0x50 (= desc+0x10),
[client+0x5c] = -1 -- exactly the loader register_client
shape.  Registration replicates the loader-proven
task_register call sequence (event create 0x10171008, task
create 0x10170bf6 with entry 0x10170cec, task start
0x10170d32, same cleanup calls), inlined into
au_ensure_consumer because the client is freshly zeroed
there (its registration-state field is 0 by construction);
the stock convenience entry 0x10170d0a is still not called.
Callback au_consumer|1, mask 1; client pointer is published
to the state block only after registration succeeds, so no
producer can signal a half-initialised client.  Creation
failure: stage returns ERR_SVC, err_step 9, sound stays
disabled; the next user-driven stage retries ensure (no
timer, no queue).

Playback (consumer only, payload byte-identical to the proven
sequence): stock-idle check (beep bytes 0xc188d2f4..f6 all
zero, else busy-yield), item copy at 0xc21a5014
{1,0,...,1@+0x18,0x12@+0x1c,item_cb@+0x20}, byte0=2 and
counters +4/+8/+0xc zeroed, ev14 {0x01010502,bytes,0},
ev17 {2,1,0x12,0,0,0,0,0}, ev1a {buf,bytes,1,0,0,0},
byte1=1, ev15 {2,0x1006ba89} STARTS playback, byte0=1.
ev16 (0x1006bcb6) is STOP only: burst/preview truncate,
explicit stop, and open-failure cleanup when the server
state byte 0xc1815a28 is non-zero.  Open success never sends
ev16.  The ev16 ctx is a real-shape static msg
{+0x14=&wrapper,+0x18=&one}, wrapper{+0=&item_copy}
(ctx=0 is dereferenced by the completion handler).

Pending bits (state S_PENDING): P_PLAY 1 (exposure),
P_PREVIEW 2 (trigger preview), P_STOP 4, P_DONE 8 (item_cb),
P_WD 16 (watchdog).  Consumer drain priority: STOP (clears
replay/preview intent and any retained request, wins over
PLAY in the same snapshot) > DONE/WD settle > PLAY/PREVIEW.
Playing + new PLAY/PREVIEW = ev16 truncate + replay intent;
settle on completion evidence (item_cb DONEFLAG / beep bytes
all zero / byte0==2 and byte1==0 / server state 0) then
replays once.  Requests merge deterministically, they do
not queue (same-snapshot PLAY+PREVIEW plays once; a further
shot while STOPPING only refreshes the intent).

Watchdog: single-purpose timer id 0x0e, armed once only
after a successful ev15, duration bytes/192 + 600 ms
(48 kHz stereo s16 = 192 B/ms; 600 ms completion margin).
Callback only sets P_WD + signals.  WD settle with no
completion evidence force-releases (wd++, err_step 7, ev16,
bytes cleared, replay/preview intent dropped -- never stack
an open on a wedged channel).  WD in idle is swallowed, so
the timer is never stopped or reused for anything else.
Arm failure (id held by stock) degrades to item_cb + the
settle check at the next PLAY; playback is not blocked.
The watchdog is never armed for a retained request.

Channel release: REMOVED 2026-12-15 (power-pop re-audit).
The f4775486 settle-time ev16 release was a no-op on
camera: stock self-releases via the beep service chain
(srv=0 at settle), and waiting in STOPPING for an ack
that never comes only exposes the watchdog preempt path.
Settle is back to the pre-fix form (completion evidence
-> idle/fin/swap/replay, no ev16).  The power-pop diag
counters that followed (ev14/ev16 sends, item_cb acks,
settle srv distribution) are removed in the clean release;
only the core au_diag counters below remain.  No delay/
retry anywhere.

Exposure events (toplcd dispatch, EXP_EVENT = BASE+16):
6 = record start_ms, set F_EXP, ev6++, queue P_PLAY if
enabled/staged/consumer exists -- UNLESS F_CBSTART is set,
meaning the common-callback trigger (sound_trig_host.py,
all three sequence variants) already queued this shot's
start sound via exp_event(6) and stamped start_ms; the
genuine ev6 (long variant only) then does nothing here
(SLOW countdown dispatch is separate and unaffected).
F_CBSTART is set by the trigger wrapper after its
exp_event(6), cleared by ev7/stage/stop and by the wrapper
before the next callback shot.  Original text follows:
6 = record start_ms, set F_EXP, ev6++, queue P_PLAY if
enabled/staged/consumer exists (coalesces with a retained
request); 7 = wake-only if retained (clear F_EXP, no second
queue), else if F_EXP and duration >= 1000 ms queue P_PLAY
again (long exposure sounds at start AND end, WL behaviour),
clear F_EXP; 15 = clear F_EXP + wake-only if retained;
16 = wake-only if retained only.  No silent-shooting gate
(WL has none).  Enabled = sounds on shutter, OFF = silent.
AF/stock beeps: channel held only during playback
(~0.4 s typical); a stock beep in progress makes a preview
yield and an exposure request retain (above), our playback
blocks stock beeps only for its duration, OFF holds nothing.

Diagnostics semantics change (no package change, SOUND.LOG
labels unchanged, incl. cons=): diag idx7 packed counter is
no longer consumer-created count; it is the consumer-run
count mod 256, incremented once per consumer drain entry
(callback invocation with state, including an empty-pending
latched re-run).  Creation success therefore leaves cons
unchanged (0 until the first wake); creation failure is
still stage ERR_SVC + err_step 9.  busy counts only the
first busy yield per request and err_step keeps the first
failure's step: retained re-attempts (F_RETAINED set at
attempt start) neither increment busy nor overwrite err.

Placement: C cave BASE 0x10d497fa..END 0x10d4a000, code
<= END-4 (literal pool + ctx data included).  Entries:
STAGE+0 TRIGGER+4 STOP+8 STATE_Q+12 EXP_EVENT+16
(0x10d4980a, toplcd asserts) ITEM_CB+20 DIAG+24.  State:
72 B in the menu host block at +8200 (STATE_OFF below;
8200..8271, after the sound diag spare words at 8160..8199
and before the HUD host state at 8272 -- the block layout is
defined once in diag_layout.py, and the coordinator sizes
the block).  NOT the old +0x10c0: 4288..4544 is now the menu
host's current-subpage descriptor copy, so writing audio
state there would corrupt live menu descriptors.  Field
offsets (the S_* constants below): magic +0, buf +4,
bytes +8, hstate +12, flags +16, err +20, trig +24,
done +28, busy +32, trunc +36, wd +40, pending +44,
pbuf +48, pbytes +52, client +56, start_ms +64, tail
magic +68 (+60 unused).  PCM buffers host-owned malloc
(2 x 0x40000 max: active + pending swap while playing/stopping), D-cache
cleaned after every write; the package decodes into its
own buffer and stage copies.

API (AAPCS, Thumb, loader-manifest.json "sound"):
  sound_stage(pcm, bytes)  48 kHz stereo s16, 4<=bytes<=
                           0x40000, 4-aligned.  Ensures the
                           consumer, copies PCM (pending
                           buffer + swap at settle if playing/
                           stopping), clears any retained
                           request, enables.  Touches no
                           stock audio.  0 OK (staged only,
                           not played) / 2 BAD / 3 STATE (no
                           menu block) / 5 SVC (consumer
                           create err_step 9, or PCM malloc
                           err_step 6).  Never BUSY.
  sound_trigger(flags)     bit0 = preview, else play request.
                           ASYNC ACCEPT: 0 OK means queued to
                           the consumer (pending+signal), not
                           yet played; the consumer may still
                           yield to a stock beep (preview:
                           busy++, dropped; play: retained
                           for the next state event) or
                           truncate+replay.  1 BUSY (disabled /
                           nothing staged / no consumer, not
                           queued) / 3 STATE.
  sound_stop()             ASYNC: clears enabled + intent +
                           retained request immediately (no
                           new shot can queue, no late retained
                           play), queues P_STOP; a sounding
                           playback is ev16-truncated by the
                           consumer.  0 OK / 3 STATE.
  sound_state()            hstate | err_step<<8 | flags<<16,
                           0xff if no state yet.  flags low
                           byte in bits 16..23, cons counter
                           byte in bits 24..31.
  sound_exp_event(event)   internal, see above.
  sound_diag(idx)          0 trig (ev15 starts) 1 fin
                           (settled completions) 2 busy
                           (first stock yield per request +
                           trigger rejects) 3 trunc (ev16
                           truncate for replay/preview) 4 wd
                           (watchdog forced releases) 5 replay
                           (actual replays after truncate)
                           6 ev6 (exposure starts seen)
                           7 cons (consumer-run count mod
                           256; see semantics change above).
                           idx 5..7 are packed bytes in flags
                           bits 8/16/24.
hstate: 0 idle, 2 playing, 3 stopping, 4 error (1 was the
deleted armed state; error is a diag marker, next PLAY is
handled as idle).  err_step: 1 ev14, 2 ev17, 3 ev1a, 4 ev15,
5 stock busy, 6 malloc, 7 watchdog recovery, 9 consumer
create.  (8 retired with the synchronous trigger.)
"""
import struct  # noqa: F401  (kept: build tooling imports)

BASE = 0x10D497FA               # C cave after apex (2026-12-14)
END = 0x10D4A000                # C cave end
STAGE = BASE
TRIGGER = BASE + 4
STOP = BASE + 8
STATE_Q = BASE + 12
EXP_EVENT = BASE + 16           # 0x10d4980a, toplcd asserts
ITEM_CB = BASE + 20
DIAG = BASE + 24

OWN_PAGE_OBJ = 0xC18335A4
HOST_MAGIC = 0x5A364853         # 'Z6HS'
OWN_META_OFF = 0x9C0
STATE_OFF = 8200                # menu block tail after slow list/spare
STATE_SIZE = 72
STATE_MAGIC = 0x5A364155        # 'Z6AU'
# state offsets
S_MAGIC, S_BUF, S_BYTES, S_HSTATE = 0, 4, 8, 12
S_FLAGS, S_ERR, S_TRIG, S_DONE = 16, 20, 24, 28
S_BUSY, S_TRUNC, S_WD, S_PENDING = 32, 36, 40, 44
S_PBUF, S_PBYTES, S_CLIENT = 48, 52, 56
S_START_MS, S_TAIL = 64, 68
# legacy aliases (coordinator migrates build/tests; values now
# hold trunc / pending / client respectively)
S_GATE, S_TICKS, S_OPEN = S_TRUNC, S_PENDING, S_CLIENT
# flags low byte; bits 8/16/24 are diag counters 5/6/7
# (byte offsets S_FLAGS+1/+2/+3, incremented as bytes so
# wrap is mod 256 and neighbours cannot carry)
F_ENABLED, F_RETAINED, F_DONEFLAG = 1, 2, 8
F_CBSTART = 16  # common-callback start already queued
F_PREVIEW_AFTER, F_EXP, F_REPLAY = 32, 64, 128
F_STOP = 4                      # legacy, unused (STOP is pending)
F_REARM = F_REPLAY              # legacy alias, now replay intent
# pending request bits
P_PLAY, P_PREVIEW, P_STOP, P_DONE, P_WD = 1, 2, 4, 8, 16
CLOCK_NOW = 0x101F6EB2          # writes 8B ts, ms at +4 (slow pkg)
LONG_EXP_MS = 1000              # >=1s: sound at start AND end (WL)
HS_IDLE, HS_PLAYING, HS_STOPPING, HS_ERROR = 0, 2, 3, 4
HS_OPENED = 1                   # legacy, deleted armed state
HS_FLUSH = HS_STOPPING          # legacy alias
ERR_OK, ERR_BUSY, ERR_BAD, ERR_STATE, ERR_GATE, ERR_SVC = \
    0, 1, 2, 3, 4, 5

BEEP_STATE = 0xC188D2F4         # client state bytes + counters
SRV_STATE = 0xC1815A28          # SoundEv0 server state byte
                                # (0 idle, 1 configured, 2 playing,
                                # 3 stopping; table 0x10637984)
ITEM_COPY = 0xC21A5014          # stock item copy (progress/close)
EV14 = 0x1006B5A4               # sync wrapper event 0x43140014
EV17 = 0x1006B3FC               # 0x43140017
EV1A = 0x1006B7EE               # 0x4314001a
EV15 = 0x1006B5EC               # 0x43140015, starts playback
STOCK_TRIGGER = 0x1006BCB6      # async ev16 STOP (ctx in r0)
PROGRESS_CB = 0x1006BA89        # stock progress callback A
MALLOC = 0x10164A44             # (size, 0), as loader w_malloc
DCACHE_CLEAN = 0x101EBD3C       # (addr, len)
TIMER_START = 0x10408ED8        # (id, ms, cb|1)
TIMER_ID = 0x0E                 # watchdog only
MAX_PCM = 0x40000
FORMAT_WORD = 0x01010502        # WL-proven ev14 payload word
# stock task API (loader task_register replication)
TASK_DESC_TEMPLATE = 0xC18FE314  # RAM descriptor, copy 0x1c B
TASK_EVENT_CREATE = 0x10171008  # (client+0x20, desc+0x10 name)
TASK_CREATE = 0x10170BF6        # (client, entry|1, descriptor)
TASK_ENTRY = 0x10170CEC         # trampoline: wait, cb(bits), r4=client
TASK_START = 0x10170D32         # (client) -> 0, loader w_task_start
TASK_SIGNAL = 0x10170D38        # (client, bits) event set
TASK_DELETE = 0x10036048        # cleanup, loader task_register
TASK_EVENT_DELETE = 0x10052F20  # cleanup, loader task_register
CLIENT_SIZE = 0x60
WD_MARGIN_MS = 600              # watchdog = bytes/192 + this


def _lit(reg, label):
    # 32-bit constants via the literal pool at the cave tail
    # (after the ctx data): ldr.w literal is 4 B vs movw+movt
    # 8 B per site, pool word shared across sites.
    return f"    ldr {reg}, {label}\n"


def _call(label):
    return _lit('r3', label) + "    blx r3\n"


def _asm_full():
    return f"""
    b.w au_stage
    b.w au_trigger
    b.w au_stop
    b.w au_state_q
    b.w au_exp_event
    b.w au_item_cb
    b.w au_diag

au_block:
    push {{r4, lr}}
{_lit('r4', 'lit_own_page')}    ldr r0, [r4, #0x28]
    subw r0, r0, #{OWN_META_OFF}
    bl ab_check
    cbnz r0, ab_done
    ldr r0, [r4, #0x24]
    bl ab_check
ab_done:
    pop {{r4, pc}}
ab_check:
    @ r0 = candidate block or 0; clobbers r1, r2
    lsrs r1, r0, #28
    cmp r1, #0xc
    bne ab_bad
    ldr r1, [r0]
{_lit('r2', 'lit_host_magic')}    cmp r1, r2
    beq ab_ok
ab_bad:
    movs r0, #0
ab_ok:
    bx lr

au_state_get:
    push {{lr}}
    bl au_block
    cbz r0, asg_bad
    movw r1, #{STATE_OFF}
    adds r0, r0, r1
    ldr r1, [r0]
{_lit('r2', 'lit_state_magic')}    cmp r1, r2
    bne asg_bad
    ldr r1, [r0, #{S_TAIL}]
    cmp r1, r2
    bne asg_bad
    pop {{pc}}
asg_bad:
    movs r0, #0
    pop {{pc}}

au_state_ensure:
    push {{r4, lr}}
    bl au_state_get
    cbnz r0, ase_done
    bl au_block
    cbz r0, ase_done
    movw r1, #{STATE_OFF}
    adds r4, r0, r1
    mov r0, r4
    movs r1, #{STATE_SIZE}
    bl au_zero_words
{_lit('r1', 'lit_state_magic')}    str r1, [r4]
    str r1, [r4, #{S_TAIL}]
    mov r0, r4
ase_done:
    pop {{r4, pc}}

au_zero_words:
    @ r0 = dst, r1 = bytes (multiple of 4, > 0); clobbers r0-r2
    movs r2, #0
azw_loop:
    subs r1, #4
    str r2, [r0, r1]
    bne azw_loop
    bx lr

au_stock_idle:
    @ r0 = 1 iff beep bytes zero (stock/WL open precondition)
{_lit('r1', 'lit_beep')}    ldrh r0, [r1]
    ldrb r2, [r1, #2]
    orrs r0, r0, r2
    subs r0, #1
    lsrs r0, #31
    bx lr

au_can_play:
    @ r4 = state -> r0 = 1 iff enabled, staged, consumer up.
    @ Clobbers r0.
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #1
    bcc acp_no
    ldr r0, [r4, #{S_BUF}]
    cbz r0, acp_no
    ldr r0, [r4, #{S_CLIENT}]
    cbz r0, acp_no
    movs r0, #1
    bx lr
acp_no:
    movs r0, #0
    bx lr

au_pending_or:
    @ r4 = state, r0 = pending bit(s); atomic OR, dmb.
    @ Preserves r0, clobbers r1, r2.  No signal here.
    ldrex r1, [r4, #{S_PENDING}]
    orrs r1, r1, r0
    strex r2, r1, [r4, #{S_PENDING}]
    cmp r2, #0
    bne au_pending_or
    dmb sy
    bx lr

au_signal_pending:
    @ r4 = state, r0 = pending bit (0 = wake-only).  The whole
    @ producer act: pending |= bit; dmb; signal(client, 1).
    @ No RPC, no timer.  Client must exist (callers check);
    @ bits merge, the consumer drain is authoritative.
    push {{lr}}
    bl au_pending_or
    ldr r0, [r4, #{S_CLIENT}]
    movs r1, #1
{_call('lit_signal')}    pop {{pc}}

au_bic_flags:
    @ r4 = state, r0 = low-byte flag mask; byte RMW so the
    @ packed diag counters in flags bytes 1..3 are untouched.
    @ Preserves r0, clobbers r1.
    ldrb r1, [r4, #{S_FLAGS}]
    bics r1, r1, r0
    strb r1, [r4, #{S_FLAGS}]
    bx lr

au_orr_flags:
    @ r4 = state, r0 = low-byte flag mask.  Preserves r0,
    @ clobbers r1.
    ldrb r1, [r4, #{S_FLAGS}]
    orrs r1, r1, r0
    strb r1, [r4, #{S_FLAGS}]
    bx lr

au_clear_beep:
    @ clobbers r0, r1
{_lit('r1', 'lit_beep')}    movs r0, #0
    strh r0, [r1]
    strb r0, [r1, #2]
    bx lr

au_set_intent:
    @ r4 = state, r5 = P_PLAY/P_PREVIEW kind bits.
    @ Clobbers r0, r1.
    movs r0, #0
    tst.w r5, #{P_PLAY}
    beq asi_preview
    movs r0, #{F_REPLAY}
asi_preview:
    tst.w r5, #{P_PREVIEW}
    beq au_orr_flags
    adds r0, #{F_PREVIEW_AFTER}
    b au_orr_flags

au_swap_pending:
    @ r4 = state; pending PCM (staged while playing) becomes
    @ active.  Clobbers r0-r2.
    ldr r0, [r4, #{S_PBYTES}]
    cbz r0, asp2_done
    ldr r1, [r4, #{S_PBUF}]
    ldr r2, [r4, #{S_BUF}]
    str r1, [r4, #{S_BUF}]
    str r2, [r4, #{S_PBUF}]
    str r0, [r4, #{S_BYTES}]
    movs r0, #0
    str r0, [r4, #{S_PBYTES}]
asp2_done:
    bx lr

au_copy_clean:
    @ r0 = dst, r1 = src, r2 = bytes (4-aligned, > 0);
    @ copy + dcache clean
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    mov r6, r2
acc_loop:
    subs r6, #4
    ldr r0, [r5, r6]
    str r0, [r4, r6]
    bne acc_loop
    mov r0, r4
    mov r1, r2
{_call('lit_dcache')}    pop {{r4, r5, r6, pc}}

au_stop_stock:
    @ ev16 STOP, consumer only, real-shape static ctx (never 0:
    @ completion handler dereferences it).  r4 = state.
    push {{lr}}
    adr.w r0, au_ctx_msg
{_call('lit_stock_trig')}    pop {{pc}}

au_retain_play:
    @ r4 = state.  Retain the exposure request: F_RETAINED +
    @ P_PLAY pending bit re-set, WITHOUT signalling.  The
    @ next stock state event (7/15/16/DONE, or a fresh exp6)
    @ re-drives it.  Returns r0 = 1 (the pending bit itself),
    @ which the consumer reads as "exit drain, do not loop
    @ onto the retained bit in this invocation".
    ldrb r0, [r4, #{S_FLAGS}]
    orr r0, r0, #{F_RETAINED}
    strb r0, [r4, #{S_FLAGS}]
    movs r0, #{P_PLAY}
    b au_pending_or

au_clear_retained:
    @ r4 = state.  Drop a retained request (STOP/disable/
    @ stage-swap): flag + pending P_PLAY bit, atomically.
    @ Flag-gated so a fresh, not-yet-attempted P_PLAY pending
    @ bit is left for the STOP dispatch / consumer to take.
    push {{lr}}
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #2
    bcc acr_done
    movs r0, #{F_RETAINED}
    bl au_bic_flags
    movs r2, #{P_PLAY}
acr_loop:
    ldrex r0, [r4, #{S_PENDING}]
    bics r0, r0, r2
    strex r1, r0, [r4, #{S_PENDING}]
    cmp r1, #0
    bne acr_loop
    dmb sy
acr_done:
    pop {{pc}}

au_wake_retained:
    @ r4 = state -> r0 = 1 iff a retained request exists and
    @ the consumer was signalled (wake-only: no new pending
    @ bit, the retained P_PLAY is already pending or in the
    @ running consumer's snapshot -- signalling in the latter
    @ case latches a re-run after it re-retains).  No RPC.
    push {{lr}}
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #2
    bcc awr_no
    ldr r0, [r4, #{S_CLIENT}]
    cbz r0, awr_no
    movs r0, #0
    bl au_signal_pending
    movs r0, #1
    pop {{pc}}
awr_no:
    movs r0, #0
    pop {{pc}}

au_ensure_consumer:
    @ r4 = state -> r0 = 0 consumer ready / 1 failed (err 9).
    @ Lazy, idempotent; loader register_client shape with the
    @ loader task_register call sequence inlined (fresh client
    @ is zeroed, so its registration state is 0 by construction;
    @ same calls, same cleanup, client published only on success).
    push {{r4, r5, r6, lr}}
    ldr r0, [r4, #{S_CLIENT}]
    cmp r0, #0
    bne aec_ok
    movs r0, #{CLIENT_SIZE}
    movs r1, #0
{_call('lit_malloc')}    cmp r0, #0
    beq aec_fail
    mov r5, r0
    mov r0, r5
    movs r1, #{CLIENT_SIZE}
    bl au_zero_words
    add.w r0, r5, #0x40
{_lit('r1', 'lit_desc_template')}    movs r2, #0x1c
    bl au_copy_clean
{_lit('r0', 'lit_name1')}    str r0, [r5, #0x50]
{_lit('r0', 'lit_name2')}    str r0, [r5, #0x54]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{_call('lit_event_create')}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble aec_reg_fail
    adr.w r0, au_consumer
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{_lit('r1', 'lit_task_entry')}    add.w r2, r5, #0x40
{_call('lit_task_create')}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble aec_cleanup2
    cmp r6, #0
    bne aec_cleanup1
    mov r0, r5
{_call('lit_task_start')}    cmp r0, #0
    bne aec_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #{S_CLIENT}]
    dmb sy
    movs r0, #0
    str r0, [r4, #{S_ERR}]
aec_ok:
    movs r0, #0
    pop {{r4, r5, r6, pc}}
aec_cleanup1:
    ldr r0, [r5]
{_call('lit_task_delete')}    cmp r0, #0
    bne aec_reg_fail
    movs r0, #0
    str r0, [r5]
aec_cleanup2:
    ldr r0, [r5, #0x20]
{_call('lit_event_delete')}    cmp r0, #0
    bne aec_reg_fail
    movs r0, #0
    str r0, [r5, #0x20]
aec_reg_fail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
aec_fail:
    movs r0, #9
    str r0, [r4, #{S_ERR}]
    movs r0, #1
    pop {{r4, r5, r6, pc}}

au_play_once:
    @ r4 = state, consumer only.  Full open ev14/17/1a/15,
    @ payload byte-identical to the proven sequence; ev15
    @ starts, success never sends ev16.
    @ -> r0 0 played / 1 busy-yield / 2 ev-fail / 3 can-play-fail.
    @ F_RETAINED is left for the caller on busy/ev failure
    @ (retain vs preview-discard); it is cleared here on
    @ success and on can-play failure.  busy/err are written
    @ only when F_RETAINED was clear at attempt start (first
    @ failure per request; retained re-attempts keep both).
    push {{r4, r5, r6, r7, lr}}
    movs r7, #0
    bl au_can_play
    cbz r0, apo_can_no
    bl au_stock_idle
    cbnz r0, apo_open
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #2
    bcs apo_busy
    movs r0, #5
    str r0, [r4, #{S_ERR}]
    ldr r0, [r4, #{S_BUSY}]
    adds r0, #1
    str r0, [r4, #{S_BUSY}]
apo_busy:
    movs r0, #1
    pop {{r4, r5, r6, r7, pc}}
apo_can_no:
    movs r0, #{F_RETAINED}
    bl au_bic_flags
    movs r0, #3
    pop {{r4, r5, r6, r7, pc}}
apo_open:
    sub sp, #0x20
    mov r0, sp
    movs r1, #0x20
    bl au_zero_words
    @ r5 = ITEM_COPY, loaded from the ctx wrapper word that
    @ already holds that constant (no extra pool word)
{_lit('r5', 'au_ctx_wrapper')}    mov r0, r5
    movs r1, #0x24
    bl au_zero_words
    movw r6, #0
    movt r6, #0x1006
    movs r0, #1
    str r0, [r5]
    str r0, [r5, #0x18]
    movs r0, #0x12
    strb r0, [r5, #0x1c]
    adr.w r0, au_item_cb
    adds r0, #1
    str r0, [r5, #0x20]
    movs r0, #{F_DONEFLAG}
    bl au_bic_flags
{_lit('r5', 'lit_beep')}    movs r0, #2
    strb r0, [r5]
    movs r0, #0
    str r0, [r5, #4]
    str r0, [r5, #8]
    str r0, [r5, #0xc]
    @ ev14 payload {{format, bytes, 0}} (sp+8 already zero)
{_lit('r0', 'lit_format')}    str r0, [sp]
    ldr r0, [r4, #{S_BYTES}]
    str r0, [sp, #4]
    movw r3, #0xb5a5
    bl au_ev
    bne apo_fail
    @ ev17 payload {{2, 1, 0x12, 0...}}
    movs r0, #2
    str r0, [sp]
    movs r0, #1
    str r0, [sp, #4]
    movs r0, #0x12
    str r0, [sp, #8]
    movw r3, #0xb3fd
    bl au_ev
    bne apo_fail
    @ ev1a payload {{buf, bytes, 1, 0, 0, 0}} (sp+0xc.. zero)
    ldr r0, [r4, #{S_BUF}]
    str r0, [sp]
    ldr r0, [r4, #{S_BYTES}]
    str r0, [sp, #4]
    movs r0, #1
    str r0, [sp, #8]
    movw r3, #0xb7ef
    bl au_ev
    bne apo_fail
    @ ev15 payload {{2, progress_cb}}: starts playback
    movs r0, #1
    strb r0, [r5, #1]
    movs r0, #2
    str r0, [sp]
    movw r0, #0xba89
    orrs r0, r0, r6
    str r0, [sp, #4]
    movw r3, #0xb5ed
    bl au_ev
    bne apo_fail
    movs r0, #1
    strb r0, [r5]
    movs r0, #{HS_PLAYING}
    str r0, [r4, #{S_HSTATE}]
    ldr r0, [r4, #{S_TRIG}]
    adds r0, #1
    str r0, [r4, #{S_TRIG}]
    movs r0, #0
    str r0, [r4, #{S_ERR}]
    movs r0, #{F_RETAINED}
    bl au_bic_flags
    @ watchdog, single-purpose: armed once only here, after
    @ ev15 success, bytes/192 + 600 ms.  Failure ignored (id
    @ held by stock).  Never armed for a retained request.
    ldr r1, [r4, #{S_BYTES}]
    lsrs r1, r1, #4
    movw r0, #21846
    mul r1, r0, r1
    lsrs r1, r1, #18
    add.w r1, r1, #{WD_MARGIN_MS}
    movs r0, #{TIMER_ID}
    adr.w r2, au_wd_cb
    adds r2, #1
{_call('lit_timer')}    add sp, #0x20
    movs r0, #0
    pop {{r4, r5, r6, r7, pc}}
apo_fail:
    @ r7 = ev step 1..4; keep first failure's err_step
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #2
    bcs apo_fail_cleanup
    str r7, [r4, #{S_ERR}]
apo_fail_cleanup:
    bl au_clear_beep
    movs r0, #{HS_ERROR}
    str r0, [r4, #{S_HSTATE}]
{_lit('r0', 'lit_srv')}    ldrb r0, [r0]
    cbz r0, apo_fail_done
    bl au_stop_stock
apo_fail_done:
    add sp, #0x20
    movs r0, #2
    pop {{r4, r5, r6, r7, pc}}

au_ev:
    @ r3 = ev wrapper low half, r6 = 0x10060000, payload at
    @ the caller's sp, r7 = step counter (incremented here).
    @ Sync RPC (consumer only); returns with Z iff accepted.
    push {{lr}}
    adds r7, #1
    add.w r0, sp, #4
    movs r1, #0
    orrs r3, r3, r6
    blx r3
    cmp r0, #1
    pop {{pc}}

au_settle:
    @ r4 = state, r0 = 1 if watchdog-triggered.  Consumer only.
    @ -> r0 = 1 iff a burst replay failed busy/ev and was
    @ retained (consumer must exit drain unless STOP is in
    @ the snapshot), else 0.
    push {{r4, r5, lr}}
    mov r5, r0
    ldr r0, [r4, #{S_HSTATE}]
    subs r0, #{HS_PLAYING}
    cmp r0, #1
    bls ase2_check
    movs r0, #{F_DONEFLAG}
    bl au_bic_flags
    b ase2_ret0
ase2_check:
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #4
    bcs ase2_done_ev
    bl au_stock_idle
    cbnz r0, ase2_done_ev
{_lit('r1', 'lit_beep')}    ldrh r0, [r1]
    cmp r0, #2
    beq ase2_done_ev
{_lit('r0', 'lit_srv')}    ldrb r0, [r0]
    cbz r0, ase2_done_ev
    @ no completion evidence yet
    cbz r5, ase2_ret0
    @ watchdog expiry: force-release, drop intent, no replay
    ldr r0, [r4, #{S_WD}]
    adds r0, #1
    str r0, [r4, #{S_WD}]
    movs r0, #7
    str r0, [r4, #{S_ERR}]
    bl au_stop_stock
    bl au_clear_beep
    movs r0, #{F_DONEFLAG | F_CBSTART | F_REPLAY | F_PREVIEW_AFTER}
    bl au_bic_flags
    movs r0, #{HS_IDLE}
    str r0, [r4, #{S_HSTATE}]
    bl au_swap_pending
ase2_ret0:
    movs r0, #0
    pop {{r4, r5, pc}}
ase2_done_ev:
    bl au_clear_beep
    movs r0, #{F_DONEFLAG}
    bl au_bic_flags
    movs r0, #{HS_IDLE}
    str r0, [r4, #{S_HSTATE}]
    ldr r0, [r4, #{S_DONE}]
    adds r0, #1
    str r0, [r4, #{S_DONE}]
    bl au_swap_pending
    ldr r0, [r4, #{S_FLAGS}]
    tst.w r0, #{F_REPLAY | F_PREVIEW_AFTER}
    beq ase2_ret0
    tst.w r0, #{F_ENABLED}
    beq ase2_drop
    mov r5, r0
    tst.w r0, #{F_REPLAY}
    beq ase2_replay
    ldrb r0, [r4, #{S_FLAGS + 1}]
    adds r0, #1
    strb r0, [r4, #{S_FLAGS + 1}]
ase2_replay:
    movs r0, #{F_REPLAY | F_PREVIEW_AFTER}
    bl au_bic_flags
    bl au_play_once
    cmp r0, #1
    blo ase2_ret0
    cmp r0, #3
    beq ase2_ret0
    tst.w r5, #{F_REPLAY}
    beq ase2_discard
    bl au_retain_play
    pop {{r4, r5, pc}}
ase2_discard:
    movs r0, #{F_RETAINED}
    bl au_bic_flags
    b ase2_ret0
ase2_drop:
    movs r0, #{F_REPLAY | F_PREVIEW_AFTER}
    bl au_bic_flags
    b ase2_ret0

au_consumer:
    @ Task callback(bits in r0, ignored; trampoline holds
    @ client in r4, event obj in r5 -- both preserved here).
    @ Drain pending until empty; pending is authoritative.
    @ Retaining an exposure request exits the drain without
    @ self-signalling (see au_retain_play).
    push {{r4, r5, lr}}
    bl au_state_get
    cmp r0, #0
    beq acon_done
    mov r4, r0
    @ diag cons: consumer-run count mod 256, one per drain
    @ entry (NOT consumer creation; see header semantics)
    ldrb r0, [r4, #{S_FLAGS + 3}]
    adds r0, #1
    strb r0, [r4, #{S_FLAGS + 3}]
acon_drain:
    ldrex r5, [r4, #{S_PENDING}]
    cmp r5, #0
    beq acon_done
    movs r0, #0
    strex r1, r0, [r4, #{S_PENDING}]
    cmp r1, #0
    bne acon_drain
    dmb sy
    tst.w r5, #{P_STOP}
    beq acon_settle
    movs r0, #{F_REPLAY | F_PREVIEW_AFTER}
    bl au_bic_flags
acon_settle:
    tst.w r5, #{P_DONE | P_WD}
    beq acon_dispatch
    lsrs r0, r5, #4
    ands r0, r0, #1
acon_do_settle:
    bl au_settle
    cbz r0, acon_dispatch
    tst.w r5, #{P_STOP}
    beq acon_done
acon_dispatch:
    tst.w r5, #{P_STOP}
    beq acon_play
    @ STOP: retained request dropped, sounding playback cut.
    @ Enabled was already cleared by the producer, so settle
    @ cannot replay after this.
    bl au_clear_retained
    ldr r0, [r4, #{S_HSTATE}]
    cmp r0, #{HS_PLAYING}
    bne acon_stop_idle
    bl au_stop_stock
    movs r0, #{HS_STOPPING}
    b acon_stop_store
acon_stop_idle:
    cmp r0, #{HS_STOPPING}
    beq acon_drain
    movs r0, #{HS_IDLE}
acon_stop_store:
    str r0, [r4, #{S_HSTATE}]
    b acon_drain
acon_play:
    tst.w r5, #{P_PLAY | P_PREVIEW}
    beq acon_drain
    movs r0, #0
    bl au_settle
    cbnz r0, acon_done
    ldr r0, [r4, #{S_HSTATE}]
    cmp r0, #{HS_PLAYING}
    beq acon_truncate
    cmp r0, #{HS_STOPPING}
    beq acon_intent
    bl au_play_once
    cmp r0, #1
    blo acon_drain
    cmp r0, #3
    beq acon_drain
    tst.w r5, #{P_PLAY}
    beq acon_discard
    bl au_retain_play
    b acon_done
acon_discard:
    @ preview-only busy/ev failure: discard, as before
    movs r0, #{F_RETAINED}
    bl au_bic_flags
    b acon_drain
acon_truncate:
    @ burst / preview move: ev16 truncate, replay at settle
    bl au_set_intent
    ldr r0, [r4, #{S_TRUNC}]
    adds r0, #1
    str r0, [r4, #{S_TRUNC}]
    bl au_stop_stock
    movs r0, #{HS_STOPPING}
    str r0, [r4, #{S_HSTATE}]
    b acon_drain
acon_intent:
    bl au_set_intent
    b acon_drain
acon_done:
    pop {{r4, r5, pc}}

au_stage:
    push {{r4, r5, r6, r7, lr}}
    mov r5, r0
    mov r6, r1
    cmp r5, #0
    beq ast_bad
    cmp r6, #4
    blo ast_bad
    subs r0, r6, #1
    lsrs r0, r0, #18
    cbnz r0, ast_bad
    orrs r0, r5, r6
    tst.w r0, #3
    bne ast_bad
    bl au_state_ensure
    cbz r0, ast_state_err
    mov r4, r0
    bl au_ensure_consumer
    cbnz r0, ast_svc
    @ playing/stopping: pending buffer, swap at settle;
    @ idle/error: active buffer.  No stock audio at stage.
    @ Field+4 is the matching byte count (S_BYTES/S_PBYTES).
    ldr r0, [r4, #{S_HSTATE}]
    subs r0, #{HS_PLAYING}
    cmp r0, #1
    movs r7, #{S_PBUF}
    bls ast_buf
    movs r7, #{S_BUF}
ast_buf:
    ldr r0, [r4, r7]
    cbnz r0, ast_copy
    movs r0, #1
    lsls r0, r0, #18
    movs r1, #0
{_call('lit_malloc')}    cmp r0, #0
    beq ast_malloc
    str r0, [r4, r7]
ast_copy:
    mov r1, r5
    mov r2, r6
    bl au_copy_clean
    adds r7, #4
    str r6, [r4, r7]
    cmp r7, #{S_BYTES}
    bne ast_staged
    movs r0, #{HS_IDLE}
    str r0, [r4, #{S_PBYTES}]
    str r0, [r4, #{S_HSTATE}]
    movs r0, #{F_DONEFLAG | F_CBSTART | F_REPLAY | F_PREVIEW_AFTER}
    bl au_bic_flags
ast_staged:
    @ stage-swap: a retained request for the old sound must
    @ not play the new one late
    bl au_clear_retained
    movs r0, #{F_ENABLED}
    bl au_orr_flags
    movs r0, #{ERR_OK}
    pop {{r4, r5, r6, r7, pc}}
ast_malloc:
    movs r0, #6
    str r0, [r4, #{S_ERR}]
ast_svc:
    movs r0, #{ERR_SVC}
    pop {{r4, r5, r6, r7, pc}}
ast_bad:
    movs r0, #{ERR_BAD}
    pop {{r4, r5, r6, r7, pc}}
ast_state_err:
    movs r0, #{ERR_STATE}
    pop {{r4, r5, r6, r7, pc}}

au_trigger:
    @ Async accept: queue pending + signal, return.  Preview
    @ and shutter play take the same consumer path; only the
    @ consumer's busy/ev handling differs (preview discards,
    @ play retains).
    push {{r4, r5, lr}}
    mov r5, r0
    bl au_state_get
    cbz r0, atr_state_err
    mov r4, r0
    bl au_can_play
    cbz r0, atr_busy
    ands r0, r5, #1
    adds r0, #1
    bl au_signal_pending
    movs r0, #{ERR_OK}
    pop {{r4, r5, pc}}
atr_busy:
    @ core busy counter (au_diag idx 2); spare qreject gone
    ldr r0, [r4, #{S_BUSY}]
    adds r0, #1
    str r0, [r4, #{S_BUSY}]
    movs r0, #{ERR_BUSY}
    pop {{r4, r5, pc}}
atr_state_err:
    movs r0, #{ERR_STATE}
    pop {{r4, r5, pc}}

au_stop:
    @ Async: enabled/intent/retained cleared here (nothing new
    @ can queue, no late retained play), consumer truncates a
    @ sounding playback.
    push {{r4, lr}}
    bl au_state_get
    cbz r0, astop_state_err
    mov r4, r0
    movs r0, #{F_ENABLED | F_CBSTART | F_REPLAY | F_PREVIEW_AFTER}
    bl au_bic_flags
    bl au_clear_retained
    movs r0, #0
    str r0, [r4, #{S_PBYTES}]
    ldr r0, [r4, #{S_CLIENT}]
    cbz r0, astop_done
    movs r0, #{P_STOP}
    bl au_signal_pending
astop_done:
    movs r0, #{ERR_OK}
    pop {{r4, pc}}
astop_state_err:
    movs r0, #{ERR_STATE}
    pop {{r4, pc}}

au_state_q:
    push {{r4, lr}}
    bl au_state_get
    cbz r0, asq_none
    mov r4, r0
    ldr r0, [r4, #{S_HSTATE}]
    ldr r1, [r4, #{S_ERR}]
    orr.w r0, r0, r1, lsl #8
    ldr r1, [r4, #{S_FLAGS}]
    orr.w r0, r0, r1, lsl #16
    pop {{r4, pc}}
asq_none:
    movs r0, #0xff
    pop {{r4, pc}}

au_diag:
    @ diag(idx): 0 trig 1 fin 2 busy 3 trunc 4 wd (words at
    @ S_TRIG..S_WD) 5 replay 6 ev6 7 cons = consumer-run
    @ count mod 256 (packed bytes at S_FLAGS+1/+2/+3).
    push {{r4, r5, lr}}
    mov r5, r0
    bl au_state_get
    cbz r0, adiag_zero
    mov r4, r0
    cmp r5, #4
    bhi adiag_packed
    lsls r5, r5, #2
    adds r5, #{S_TRIG}
    ldr r0, [r4, r5]
    pop {{r4, r5, pc}}
adiag_packed:
    cmp r5, #7
    bhi adiag_zero
    adds r5, #{S_FLAGS + 1 - 5}
    ldrb r0, [r4, r5]
    pop {{r4, r5, pc}}
adiag_zero:
    movs r0, #0
    pop {{r4, r5, pc}}

au_now_ms:
    push {{lr}}
    sub sp, #8
    mov r0, sp
{_call('lit_clock')}    ldr r0, [sp, #4]
    add sp, #8
    pop {{pc}}

au_exp_event:
    @ Sequencer hook: pending bit + dmb + signal only (plus
    @ start_ms/F_EXP bookkeeping, and wake-only signals for a
    @ retained request).  Zero RPC, zero timer.
    push {{r4, r5, lr}}
    mov r5, r0
    bl au_state_get
    cbz r0, aee_done
    mov r4, r0
    cmp r5, #6
    beq aee_start
    cmp r5, #7
    beq aee_end
    cmp r5, #15
    beq aee_safety
    cmp r5, #16
    bne aee_done
    @ safety 16: wake-only if retained, nothing else (toplcd
    @ dispatch forwards 16 here; F_EXP is not touched)
    bl au_wake_retained
    b aee_done
aee_safety:
    @ safety 15: clear exposure latch, wake-only if retained.
    @ No release: the channel is held only while playing.
    movs r0, #{F_EXP}
    bl au_bic_flags
    bl au_wake_retained
    b aee_done
aee_end:
    @ retained start request: wake-only, never queue a second
    @ sound for the same exposure (long or short)
    bl au_wake_retained
    cbnz r0, aee_clear_exp
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #7
    bcc aee_done
    movs r0, #{F_EXP | F_CBSTART}
    bl au_bic_flags
    bl au_now_ms
    ldr r1, [r4, #{S_START_MS}]
    subs r0, r0, r1
    cmp.w r0, #{LONG_EXP_MS}
    blo aee_done
    b aee_queue
aee_clear_exp:
    movs r0, #{F_EXP | F_CBSTART}
    bl au_bic_flags
    b aee_done
aee_start:
    @ F_CBSTART: callback trigger already queued this start
    ldrb r0, [r4, #{S_FLAGS}]
    lsrs r0, r0, #5
    bcs aee_done
    ldrb r0, [r4, #{S_FLAGS + 2}]
    adds r0, #1
    strb r0, [r4, #{S_FLAGS + 2}]
    bl au_now_ms
    str r0, [r4, #{S_START_MS}]
    movs r0, #{F_EXP}
    bl au_orr_flags
aee_queue:
    @ queue P_PLAY only if enabled, staged, consumer exists;
    @ coalesces with a retained P_PLAY bit into one play
    bl au_can_play
    cbz r0, aee_done
    movs r0, #{P_PLAY}
    bl au_signal_pending
aee_done:
    pop {{r4, r5, pc}}

au_item_cb:
    @ Stock close notification: DONEFLAG + P_DONE + signal
    @ only; the consumer settles (no RPC in this context) and
    @ the same snapshot takes any retained P_PLAY (re-drive).
    push {{r4, lr}}
    bl au_state_get
    cbz r0, aic_ret
    mov r4, r0
    movs r0, #{F_DONEFLAG}
    bl au_orr_flags
    pop {{r4, lr}}
    movs r0, #{P_DONE}
    b au_queue_bit
aic_ret:
    movs r0, #1
    pop {{r4, pc}}

au_wd_cb:
    @ Watchdog expiry: P_WD + signal only; consumer settles
    @ or force-releases.  Armed only after ev15 success.
    movs r0, #{P_WD}
    b au_queue_bit

au_queue_bit:
    @ r0 = pending bit; queue if state + consumer exist.
    push {{r4, r5, lr}}
    mov r5, r0
    bl au_state_get
    cmp r0, #0
    beq aqb_done
    mov r4, r0
    ldr r0, [r4, #{S_CLIENT}]
    cbz r0, aqb_done
    mov r0, r5
    bl au_signal_pending
aqb_done:
    movs r0, #1
    pop {{r4, r5, pc}}
@__CTX_DATA__
    .balign 4
au_ctx_msg:
    .word 0, 0, 0, 0, 0, au_ctx_wrapper, au_ctx_one, 0
au_ctx_wrapper:
    .word {ITEM_COPY:#x}, 0, 0, 0
au_ctx_one:
    .word 1
lit_own_page:
    .word {OWN_PAGE_OBJ:#x}
lit_host_magic:
    .word {HOST_MAGIC:#x}
lit_state_magic:
    .word {STATE_MAGIC:#x}
lit_beep:
    .word {BEEP_STATE:#x}
lit_srv:
    .word {SRV_STATE:#x}
lit_format:
    .word {FORMAT_WORD:#x}
lit_signal:
    .word {TASK_SIGNAL | 1:#x}
lit_timer:
    .word {TIMER_START | 1:#x}
lit_dcache:
    .word {DCACHE_CLEAN | 1:#x}
lit_stock_trig:
    .word {STOCK_TRIGGER | 1:#x}
lit_malloc:
    .word {MALLOC | 1:#x}
lit_clock:
    .word {CLOCK_NOW | 1:#x}
lit_desc_template:
    .word {TASK_DESC_TEMPLATE:#x}
lit_name1:
    .word 0x4f53365a
lit_name2:
    .word 0x00444e55
lit_event_create:
    .word {TASK_EVENT_CREATE | 1:#x}
lit_task_entry:
    .word {TASK_ENTRY | 1:#x}
lit_task_create:
    .word {TASK_CREATE | 1:#x}
lit_task_start:
    .word {TASK_START | 1:#x}
lit_task_delete:
    .word {TASK_DELETE | 1:#x}
lit_event_delete:
    .word {TASK_EVENT_DELETE | 1:#x}
"""


def assemble_host(ks):
    # Entry branches are b.w (fixed 4 B slots); internal
    # branches are auto-width to fit the cave.  check_host_
    # branches verifies every direct branch/bl target lands
    # exactly on a label (capstone), which catches any
    # keystone short-branch relaxation mis-encode.  No bl
    # leaves the host any more (diag fragments retired).
    assert EXP_EVENT == 0x10D4980A, hex(EXP_EVENT)
    code, _ = ks.asm(_asm_full(), addr=BASE)
    code = bytes(code)
    # apex pass tail lives at END-16 (diag_layout)
    assert len(code) <= END - 16 - BASE, len(code)
    return code


def check_host_branches(code):
    """Direct b/bl targets inside host (capstone-verified).

    Disassembly stops at the static ctx data tail (marker in
    the asm); ctx/literal-pool data words are not instructions.
    """
    import re
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    asm = _asm_full()
    prefix, suffix = asm.split("@__CTX_DATA__")
    # stub labels for the ctx/literal-pool data tail so the
    # code prefix assembles (ldr literal / adr targets)
    for lab in re.findall(r"^([A-Za-z_]\w*):", suffix, re.M):
        prefix += f"\n{lab}:\n"
    head, _ = ks.asm(prefix, addr=BASE)
    assert len(head) < len(code), (len(head), len(code))
    labels = re.findall(r"^([A-Za-z_]\w*):", asm, re.M)
    tagged, _ = ks.asm(asm + "\n.word " + ",".join(labels) + "\n",
                       addr=BASE)
    tagged = bytes(tagged)
    assert tagged[:len(code)] == code, \
        "label tagging changed code"
    tail = tagged[len(tagged) - 4 * len(labels):]
    label_addrs = set(struct.unpack(f"<{len(labels)}I", tail))
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code[:len(head)], BASE):
        mn = insn.mnemonic
        if mn in ("bl", "cbz", "cbnz") or \
                (mn.startswith("b") and
                 mn not in ("blx", "bx", "bic", "bics") and
                 insn.op_str.startswith("#")):
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert tgt in label_addrs, \
                f"sound host {mn} {insn.address:#x}->{tgt:#x} " \
                "not on a label"


def label_addrs(ks):
    """Internal label addresses (trigger wrapper bl au_block)."""
    import re
    asm = _asm_full()
    labels = re.findall(r"^([A-Za-z_]\w*):", asm, re.M)
    tagged, _ = ks.asm(asm + "\n.word " + ",".join(labels) + "\n",
                       addr=BASE)
    tagged = bytes(tagged)
    code = assemble_host(ks)
    assert tagged[:len(code)] == code
    tail = tagged[len(tagged) - 4 * len(labels):]
    return dict(zip(labels,
                    struct.unpack(f"<{len(labels)}I", tail)))
