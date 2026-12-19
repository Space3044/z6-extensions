"""SLOW.PATCH -- extended long exposure + control-panel countdown.

The tiers themselves (60-900 s in ten steps, every dial/Apex/
EXIF table and the clamp hook) are statically built into the
firmware by the loader's slow-tier host, because stock caches
the descriptors at boot; this package holds only the two menu
switches and the countdown.  Scheme B (2026-12-19, owner
approved): one main row 长曝光 / Long exposure (order 380,
blank value -- two independent switches have no honest single
state) opening subpage group 2 with 扩展曝光 / Extended long
exposure and 肩屏倒计时 / Control panel countdown, independent
switches, both persisted on the card in ``Z6\\SLOW.CFG``.
Defaults with no config: extended exposure OFF, countdown ON.
Module absent or switch off is stock behaviour (30 s cap).

The countdown owns the top LCD through the firmware host during
long exposures (>= 10 s stock tiers included), driven by the
host's exposure events and a stock timer; see the state comment
in ``_slow_fns``.  Tiers are fixed -- there is no configurable
tier list, by design.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "common"))
from package_common import (CLOCK_NOW, F_CLOSE, F_OPEN, F_READ, F_WRITE,
                            _label_table_asm, build_tail,
                            check_labels, desc_helpers, pack)  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "loader" / "src"))
from meta_section import PKG_SLOW  # noqa: E402

CONFIG = dict(
    file="SLOW.PATCH", version=8,
    pkg=PKG_SLOW, name="SLOW", order_key=380, summary_prio=100,
    label=("长曝光", "Long exposure"), flags=0x203,  # group 2
    magic_ok=0x5A365338,    # 'Z6S8'
    magic_full=0x5A365346,  # 'Z6SF'
    magic_bad=0x5A365342)   # 'Z6SB'
LABELS = {"ext": ("扩展曝光", "Extended long exposure"),
          "cd": ("肩屏倒计时", "Control panel countdown")}
STATE_SIZE = 240
LABEL_TABLES = 3            # main + extended + countdown

SLOW_SECS = (60, 90, 120, 180, 240, 300, 480, 600, 720, 900)
# Tv24 grid (loader slow_tier_host); tier 1..10 =
# 60..900", display indices 67..76 in tier order.  Tiers are
# fixed in firmware (slow_tier_host TIERS); these constants are
# only the countdown tables below -- nothing is registered.
SLOW_TV24 = (-144, -156, -168, -180, -192, -200, -216, -224, -232, -240)
SLOW_DISP0 = 67                 # display index of tier 1 (60")
# Nominal exposure ms per ext档.  Firmware apex->us/ns hooks return
# nominal seconds while current_tier is 1..10 (WL-style), so real
# exposure is nominal and the countdown runs at wall-clock rate
# to zero with the shutter.  (APEX-exact totals made displayed
# seconds stretch by nominal/exact -- e.g. 120/120.82 -- and felt
# slow on camera.)
SLOW_TOTAL_MS = tuple(sec * 1000 for sec in SLOW_SECS)
# Stock long档 for the >=10 s countdown: Tv24 -80 (10") .. -120
# (30") in -4 steps (1/6-stop grid; 1/3-stop档 are every other
# entry: 10/13/15/20/25/30).  Nominal = stock display seconds
# (15" is Tv -96 = 16.0 s exact, 30" is -120 = 32.0 s exact);
# total = APEX-exact ms, display ratio-scaled to nominal.
STOCK_TV24 = tuple(range(-80, -121, -4))
STOCK_SECS = (10, 11, 13, 14, 15, 18, 20, 23, 25, 28, 30)
STOCK_TOTAL_MS = tuple(round(1000 * 2 ** (-tv / 24))
                       for tv in STOCK_TV24)
GETINFO = 0x10164BFA            # GetInfoData(DSID) -> value
TIMER_ID = 0x0D
TIMER_START = 0x10408ED8
TIMER_STOP = 0x10408F12
TIMER_SLOT_CB = 0xC200D7F0 + TIMER_ID * 0x18 + 0x10

def _slow_fns(man):
    slow_current = int(man["slow_shutter"]["current_tier"], 16)
    slow_get_enabled = int(man["slow_shutter"]["get_enabled"], 16)
    slow_set_enabled = int(man["slow_shutter"]["set_enabled"], 16)
    top = man["toplcd"]
    tl_acquire = int(top["acquire"], 16)
    tl_release = int(top["release"], 16)
    tl_set = int(top["set_digits"], 16)
    tl_refresh = int(top["refresh"], 16)
    tl_exp_reg = int(top["exp_register"], 16)

    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    slow_cfg_path = (b"A:\\Z6\\SLOW.CFG\0").ljust(16, b"\0")
    totals = ", ".join(str(t) for t in SLOW_TOTAL_MS)
    secs = ", ".join(str(t) for t in SLOW_SECS)
    stock_totals = ", ".join(str(t) for t in STOCK_TOTAL_MS)
    stock_secs = ", ".join(str(t) for t in STOCK_SECS)
    # State: +0xc tier mirror, +0x10 action count, +0x14 enabled
    # mirror.  Fields beyond the menu desc (+0x40..+0x5f):
    # +0x60 exp_registered, +0x64 phase (0 idle/1 run/2 end),
    # +0x68 start_ms, +0x6c total_ms, +0x70 nominal_s,
    # +0x78 acquired, +0x7c last packed display,
    # +0x80 last_disp_ms, +0xa8 desired/persisted
    # ext intent (SLOW.CFG byte4; +0x14 is the host actual
    # enabled mirror and may differ while OFF defers),
    # +0xac countdown desired/persisted (byte5), +0xb0
    # countdown sub desc (32B), +0xd0 extended sub desc
    # (32B; state size 240).
    # Owner token for the toplcd host is the state pointer.
    fns = f"""
value_fn:
    @ parent row: blank value (NULL) by design, but STILL the
    @ lazy toplcd exposure-callback registration point --
    @ the audit trap of the scheme-B merge: if only the
    @ subpage rows called ensure_registered, a boot that
    @ never opens the subpage would lose the countdown
    @ callback entirely.  Main-menu render calls this.
    push.w {{r4, lr}}
    mov r4, r0
    bl ensure_registered
    movs r0, #0
    pop.w {{r4, pc}}
action_fn:
    @ subpage entry normally intercepts; fallback is a no-op
    @ (never toggle a switch the user did not point at)
    movs r0, #0
    bx lr
ext_value_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl ensure_registered
    bl sync_tier
    bl sync_enabled
    adr.w r1, onoff_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
summary_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl ensure_registered
    bl sync_tier
    cmp r0, #0
    beq.w summary_switch
    adr.w r1, val_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
summary_switch:
    bl sync_enabled
    adr.w r1, onoff_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
ext_action_fn:
    @ toggle via host set_enabled, persist the desired state to
    @ SLOW.CFG, then read both mirrors back (OFF from an ext
    @ tier completes async in the host reset sequence, so
    @ enabled may briefly still read ON; value_fn re-syncs on
    @ every draw and self-heals.  The config records intent,
    @ so powering off during the defer still boots OFF).
    push.w {{r4, lr}}
    mov r4, r0
    bl ensure_registered
    bl sync_enabled
    eor.w r0, r0, #1
    str r0, [r4, #0x14]
    str r0, [r4, #0xa8]
{call('r3', slow_set_enabled)}    bl slow_config_write
    bl sync_enabled
    bl sync_tier
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
{call('r3', tl_refresh)}    movs r0, #0
    pop.w {{r4, pc}}
cd_value_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl ensure_registered
    ldr r0, [r4, #0xac]
    and.w r0, r0, #1
    adr.w r1, onoff_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
cd_action_fn:
    @ toggle countdown only; persist both switches.
    push.w {{r4, lr}}
    mov r4, r0
    bl ensure_registered
    ldr r0, [r4, #0xac]
    eor.w r0, r0, #1
    and.w r0, r0, #1
    str r0, [r4, #0xac]
    bl slow_config_write
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
{call('r3', tl_refresh)}    movs r0, #0
    pop.w {{r4, pc}}
sync_tier:
    @ tier mirror +0xc = host current_tier (0 = stock,
    @ 1..10 = 60..900"); out-of-range reads back as 0.
    push.w {{lr}}
{call('r3', slow_current)}    cmp r0, #10
    bls.w sync_ok
    movs r0, #0
sync_ok:
    str r0, [r4, #0xc]
    pop.w {{pc}}
sync_enabled:
    push.w {{lr}}
{call('r3', slow_get_enabled)}    cmp r0, #1
    bls.w sync_en_ok
    movs r0, #1
sync_en_ok:
    str r0, [r4, #0x14]
    pop.w {{pc}}
slow_crc16:
    @ r0 = ptr, r1 = len -> r0 = CRC-16/XMODEM (SOUND/GRID
    @ convention); preserves r4 (package state).
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
slow_crc_byte:
    cmp r5, #0
    beq.w slow_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
slow_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w slow_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
slow_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w slow_crc_bit
    b.w slow_crc_byte
slow_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
slow_config_read:
    @ -> r0 = desired ext 0/1 (stored +0xa8); countdown
    @ desired stored +0xac.  A:\\Z6\\SLOW.CFG 8B: new magic
    @ 'Z6S2' byte4 ext, byte5 countdown, CRC16 BE over
    @ first 6B.  Old magic 'Z6SL' migrates: byte4 -> ext,
    @ countdown ON (byte5 was reserved/ignored).
    @ Missing/short/bad magic/bad CRC/byte > 1 default
    @ ext OFF + countdown ON (no config created/rewritten).
    @ Preserves r4.  INIT context only.
    push.w {{r5, r6, r7, lr}}
    sub sp, #32
    movs r0, #1
    str r0, [r4, #0xac]
    adr.w r0, slow_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w slow_cfg_default
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w slow_cfg_default
    ldr r0, [sp, #16]
    cmp r0, #8
    bne.w slow_cfg_default
    ldr r7, [sp]
    movw r1, #0x365a
    movt r1, #0x3253
    cmp r7, r1
    beq.w slow_cfg_new
    movt r1, #0x4c53
    cmp r7, r1
    bne.w slow_cfg_default
    movs r7, #0
    b.w slow_cfg_bytes
slow_cfg_new:
    movs r7, #1
slow_cfg_bytes:
    ldrb r6, [sp, #4]
    cmp r6, #1
    bhi.w slow_cfg_default
    cmp r7, #0
    beq.w slow_cfg_crc
    ldrb r0, [sp, #5]
    cmp r0, #1
    bhi.w slow_cfg_default
slow_cfg_crc:
    mov r0, sp
    movs r1, #6
    bl slow_crc16
    ldrb r1, [sp, #6]
    lsl r1, r1, #8
    ldrb r2, [sp, #7]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w slow_cfg_default
    cmp r7, #0
    beq.w slow_cfg_ext
    ldrb r0, [sp, #5]
    str r0, [r4, #0xac]
slow_cfg_ext:
    mov r0, r6
    b.w slow_cfg_done
slow_cfg_default:
    movs r0, #1
    str r0, [r4, #0xac]
    movs r0, #0
slow_cfg_done:
    str r0, [r4, #0xa8]
    add sp, #32
    pop.w {{r5, r6, r7, pc}}
slow_config_write:
    @ Persist +0xa8 ext / +0xac countdown to SLOW.CFG
    @ (new 'Z6S2' magic, byte4 ext, byte5 countdown).
    @ Menu-action context.  Write failure is silent like
    @ SOUND/GRID: the
    @ switch still applies this boot, next boot falls back
    @ to the previous config or default ext OFF/cd ON.
    @ Preserves r4.
    push.w {{r5, r6, lr}}
    sub sp, #32
    movw r0, #0x365a
    movt r0, #0x3253
    str r0, [sp]
    ldr r0, [r4, #0xa8]
    and.w r0, r0, #1
    strb r0, [sp, #4]
    ldr r0, [r4, #0xac]
    and.w r0, r0, #1
    strb r0, [sp, #5]
    mov r0, sp
    movs r1, #6
    bl slow_crc16
    lsr r1, r0, #8
    strb r1, [sp, #6]
    strb r0, [sp, #7]
    adr.w r0, slow_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w slow_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}slow_cfgw_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
ensure_registered:
    push.w {{lr}}
    ldr r0, [r4, #0x60]
    cmp r0, #0
    bne.w er_done
    adr.w r0, exp_cb
    adds r0, #1
    mov r1, r4
{call('r3', tl_exp_reg)}    cmp r0, #3
    beq.w er_done
    movs r0, #1
    str r0, [r4, #0x60]
er_done:
    pop.w {{pc}}
now_ms:
    push.w {{lr}}
    sub sp, #8
    mov r0, sp
{call('r3', CLOCK_NOW)}    ldr r0, [sp, #4]
    add sp, #8
    pop.w {{pc}}
arm_timer:
    push.w {{lr}}
    movs r0, #{TIMER_ID}
    adr.w r2, timer_cb
    adds r2, #1
{call('r3', TIMER_START)}    pop.w {{pc}}
restore_now:
    push.w {{lr}}
    ldr r0, [r4, #0x78]
    cmp r0, #0
    beq.w rn_phase
    movs r0, #0
    str r0, [r4, #0x78]
    mov r0, r4
{call('r3', tl_release)}rn_phase:
    movs r0, #0
    str r0, [r4, #0x64]
    pop.w {{pc}}
exp_cb:
    push.w {{r4, r5, lr}}
    mov r4, r0
    mov r5, r1
    cmp r5, #6
    beq.w exp_start
    cmp r5, #7
    beq.w exp_end
    cmp r5, #15
    beq.w exp_safety
    cmp r5, #16
    beq.w exp_safety
    pop.w {{r4, r5, pc}}
exp_start:
    ldr r0, [r4, #0x64]
    cmp r0, #0
    bne.w exp_done
    @ countdown switch OFF = no countdown (ext unaffected).
    @ Ext tier first: ext enabled and current_tier 1..10
    @ (its DSID Tv24 is below -120, must not fall into
    @ exp_stock); ext OFF falls through to stock countdown.
    ldr r0, [r4, #0xac]
    cmp r0, #0
    beq.w exp_done
{call('r3', slow_get_enabled)}    cmp r0, #0
    beq.w exp_stock
{call('r3', slow_current)}    cmp r0, #1
    blo.w exp_stock
    cmp r0, #10
    bhi.w exp_stock
    subs r0, #1
    adr.w r1, total_table
    ldr r1, [r1, r0, lsl #2]
    str r1, [r4, #0x6c]
    adr.w r1, secs_table
    ldr r1, [r1, r0, lsl #2]
    str r1, [r4, #0x70]
    b.w exp_arm
exp_stock:
    @ stock tier >= 10 s: DSID 0x20d==0 (not Bulb/Time) and
    @ DSID 0x204 Tv24 in [-120, -80]; index = (-80 - Tv24) / 4
    movw r0, #0x20d
{call('r3', GETINFO)}    cmp r0, #0
    bne.w exp_done
    movw r0, #0x204
{call('r3', GETINFO)}    sxth r0, r0
    cmn r0, #80
    bgt.w exp_done
    cmn r0, #120
    blt.w exp_done
    adds r0, #80
    rsbs r0, r0, #0
    lsrs r0, r0, #2
    adr.w r1, stock_total_table
    ldr r1, [r1, r0, lsl #2]
    str r1, [r4, #0x6c]
    adr.w r1, stock_secs_table
    ldr r1, [r1, r0, lsl #2]
    str r1, [r4, #0x70]
exp_arm:
    bl now_ms
    str r0, [r4, #0x68]
    movs r0, #0
    str r0, [r4, #0x78]
    str r0, [r4, #0x7c]
    movs r0, #1
    str r0, [r4, #0x64]
    movs r1, #10
    bl arm_timer
    cmp r0, #0
    bne.w exp_done
    movs r0, #0
    str r0, [r4, #0x64]
    b.w exp_done
exp_end:
    ldr r0, [r4, #0x64]
    cmp r0, #0
    beq.w exp_done
    movs r0, #2
    str r0, [r4, #0x64]
    movw r0, #0x{(TIMER_SLOT_CB) & 0xFFFF:04x}
    movt r0, #0x{(TIMER_SLOT_CB) >> 16:04x}
    ldr r0, [r0]
    adr.w r1, timer_cb
    adds r1, #1
    cmp r0, r1
    bne.w exp_end_arm
    movs r0, #{TIMER_ID}
{call('r3', TIMER_STOP)}exp_end_arm:
    movs r1, #10
    bl arm_timer
    cmp r0, #0
    bne.w exp_done
    bl restore_now
    b.w exp_done
exp_safety:
    @ Safety events 15/16: restore/release unconditionally
    @ and immediately, never via the tick timer and with no
    @ phase/elapsed gate: on the shutdown state-apply path
    @ the timer service may already be stopped, and a held
    @ toplcd owner kept the shoulder display lit after
    @ power-off (2026-12-14).  A mid-exposure safety event
    @ therefore ends the countdown early (shoulder display
    @ back to the tier display, exposure itself unaffected); a late
    @ tick then aborts on NOT_OWNER instead of reviving it.
    @ restore_now is idempotent (no owner / phase 0 = no-op).
    bl restore_now
    b.w exp_done
exp_done:
    pop.w {{r4, r5, pc}}
timer_cb:
    push.w {{r4, r5, r6, r7, lr}}
    adr.w r4, state
    ldr r0, [r4, #0x64]
    cmp r0, #0
    beq.w tick_done
    cmp r0, #2
    beq.w tick_restore
    bl now_ms
    ldr r1, [r4, #0x68]
    subs r0, r0, r1
    ldr r1, [r4, #0x6c]
    cmp r0, r1
    bhs.w tick_restore
    subs r5, r1, r0
    ldr r0, [r4, #0x70]
    movw r1, #1000
    mul r1, r0, r1
    umull r0, r6, r5, r1
    mov r1, r6
    ldr r2, [r4, #0x6c]
    bl div64_32
    mov r5, r0
    str r5, [r4, #0x80]
    ldr r0, [r4, #0x78]
    cmp r0, #0
    bne.w tick_format
    mov r0, r4
{call('r3', tl_acquire)}    cmp r0, #0
    bne.w tick_abort
    movs r0, #1
    str r0, [r4, #0x78]
tick_format:
    bl format_disp
    @ WL cadence: 100 ms poll always, act only when the
    @ displayed value changes (state +0x7c = last packed);
    @ set_digits notifies the stock display manager, which
    @ coalesces -- no per-tick EXMCU direct send (queue flood
    @ froze the real countdown, 2026-12-14).
    ldr r2, [r4, #0x7c]
    cmp r0, r2
    beq.w tick_arm
    str r0, [r4, #0x7c]
    mov r2, r1
    mov r1, r0
    mov r0, r4
{call('r3', tl_set)}    cmp r0, #0
    bne.w tick_abort
tick_arm:
    movs r1, #100
    bl arm_timer
    cmp r0, #0
    bne.w tick_done
tick_restore:
    bl restore_now
    b.w tick_done
tick_abort:
    movs r0, #0
    str r0, [r4, #0x78]
    str r0, [r4, #0x64]
tick_done:
    pop.w {{r4, r5, r6, r7, pc}}
div64_32:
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
format_disp:
    push.w {{r4, r5, r6, lr}}
    movw r0, #10000
    cmp r5, r0
    bhs.w fmt_int
    movs r0, #100
    .byte 181, 251, 240, 246  @ udiv r6, r5, r0 (keystone lacks udiv)
    movs r0, #10
    .byte 182, 251, 240, 241  @ udiv r1, r6, r0 (keystone lacks udiv)
    mls r2, r1, r0, r6
    .byte 177, 251, 240, 243  @ udiv r3, r1, r0 (keystone lacks udiv)
    mls r1, r3, r0, r1
    cmp r3, #0
    bne.w fmt_tenths_pack
    movs r3, #0xff
fmt_tenths_pack:
    @ companion dot is fixed between d1/d2 (stock 2.5" =
    @ ff 02 05 0b dot=1): integer part ends at d1, tenths
    @ at d2, quote at d3.  9.9" = ff 09 09 0b, 10.0" =
    @ 01 00 00 0b.  (Old ff/r3/r1/r2 put the dot far left
    @ of the digits -- garbled on the real shoulder LCD.)
    mov r0, r3
    orr.w r0, r0, r1, lsl #8
    orr.w r0, r0, r2, lsl #16
    movs r2, #11
    orr.w r0, r0, r2, lsl #24
    movs r1, #1
    pop.w {{r4, r5, r6, pc}}
fmt_int:
    movw r0, #999
    add r6, r5, r0
    movw r0, #1000
    .byte 182, 251, 240, 246  @ udiv r6, r6, r0 (keystone lacks udiv)
    movs r0, #10
    .byte 182, 251, 240, 241  @ udiv r1, r6, r0 (keystone lacks udiv)
    mls r2, r1, r0, r6
    .byte 177, 251, 240, 243  @ udiv r3, r1, r0 (keystone lacks udiv)
    mls r1, r3, r0, r1
    cmp r3, #0
    bne.w fmt_int_pack
    movs r3, #0xff
fmt_int_pack:
    mov r0, r3
    orr.w r0, r0, r1, lsl #8
    orr.w r0, r0, r2, lsl #16
    movs r2, #11
    orr.w r0, r0, r2, lsl #24
    movs r1, #0
    pop.w {{r4, r5, r6, pc}}
    .balign 4
    .hword 0xdeff
    .hword 0xdeff
total_table:
    .word {totals}
secs_table:
    .word {secs}
stock_total_table:
    .word {stock_totals}
stock_secs_table:
    .word {stock_secs}
val_strs:
"""
    strs = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                    for t in ("OFF",) + tuple(f'{n}"'
                                              for n in SLOW_SECS))
    onoff = b"".join((t.encode() + b"\0").ljust(8, b"\0")
                      for t in ("OFF", "ON"))
    assert len(SLOW_TV24) == len(SLOW_SECS) == 10
    fns = fns.split("val_strs:")[0] + "val_strs:\n    .byte " + \
        ", ".join(str(b) for b in strs) + \
        "\nonoff_strs:\n    .byte " + \
        ", ".join(str(b) for b in onoff) + \
        "\n    .balign 4\nslow_cfg_path:\n    .byte " + \
        ", ".join(str(b) for b in slow_cfg_path) + \
        "\n" + _label_table_asm("cd_label_str",
                                LABELS["cd"]) + \
        _label_table_asm("ext_label_str",
                           LABELS["ext"]) + "\n"
    return fns


def _enable_asm(man):
    slow_get_enabled = int(man["slow_shutter"]["get_enabled"], 16)
    slow_set_enabled = int(man["slow_shutter"]["set_enabled"], 16)
    # INIT (after menu_register success, init_ok): read
    # SLOW.CFG (missing/corrupt = ext OFF, cd ON) and apply via
    # set_enabled(desired) before any dial use -- tiers
    # are fixed firmware, host builds the 122 list lazily
    # on first ON and fail-closed; OFF at boot is a host
    # no-op (get_enabled already 0, stable word untouched,
    # stock getter).  The enabled mirror (+0x14) is the
    # get_enabled readback, so a failed build leaves the
    # row OFF while +0xa8 keeps the persisted intent.
    def call3(addr):
        return (f"    movw r3, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt r3, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx r3\n")

    # group 2 subpage (freed by GRID's scheme-B merge):
    # 扩展曝光 then 肩屏倒计时, effect-image order.  Config
    # format unchanged (Z6S2), so existing SLOW.CFG reads
    # exactly as before.
    sub_desc, _choice = desc_helpers(
        int(man["menu_host"]["register_sub"], 16))
    cd_row_asm = (
        sub_desc(0xD0, 100, "ext_label_str", "ext_value_fn",
                 "ext_action_fn", flags=0x200)
        + sub_desc(0xB0, 200, "cd_label_str", "cd_value_fn",
                   "cd_action_fn", flags=0x200))
    enable_asm = (cd_row_asm
                  + "    bl slow_config_read\n"
                  + call3(slow_set_enabled)
                  + call3(slow_get_enabled)
                  + "    str r0, [r4, #0x14]\n")
    return enable_asm


def pack_package(man, resident_id):
    check_labels(CONFIG, LABELS.values())
    tail, relocs, init_off = build_tail(
        CONFIG, man, _slow_fns(man), _enable_asm(man),
        STATE_SIZE, LABEL_TABLES)
    return pack(CONFIG, tail, relocs, init_off, resident_id)
