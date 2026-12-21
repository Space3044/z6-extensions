#!/usr/bin/env python3
"""Build the Z6 loader base EG (no font tail; build_release.py makes
the flashable release EG).  Nikon Z6 C 3.80 only, original-byte
asserted.  Flashing gate and risks: ../README.md and
../../releases/README.md -- a successful build is not camera
verification.

Base = stock eg1620_038000.bi. Changes vs stock, and only these:
  * A-cave 0x1002d884..0x1002ffff: loader code (registration skeleton
    reimplemented from A-loader-reverse.md at the same addresses the
    matrix harness watches: ready-check 0x1002de50, trampoline
    0x1002df80, callback 0x1002dfbc; loader body from 0x1002e000).
  * One static hook: 0x101120f0 strd -> b.w trampoline (replays strd).
    The sound-open bl at 0x101120e2 stays stock.
  * Static patches (STATIC_PATCHES, original-byte asserted): photo
    zebra, two NOPs at 0x10158e7e / 0x10158f32; focal-length display, 60B trampoline at 0x1002ffa8 (A cave) +
    8B hook at 0x102f8f2c (ldr.w pc,[pc,#0] + literal), copied
    byte-for-byte from the user's earlier combined EG. The trampoline
    overwrites r4 with [0xc24cd140] -- the true focal value (0.1mm,
    EG-external shared RAM; corrected 2026-12-13, see
    focal-realtime-fix.md: it is NOT stock r4=[desc+0xb0], which is
    the PZ position, 0 on ordinary CPU lenses) -- and sets two show
    bytes (+0x31/+0x61) when the entry array pointer is valid and
    the focal value is nonzero. Downstream stock code clamps
    60..40000, /10, formats NNmm. User confirmed 2026-12-13 that
    this exact patch in their combined EG shows the real focal
    value on camera. Baked into the EG per user decisions
    2026-12-13 -- not card modules, no menu switches; patch
    packages must not carry these edits again (original-byte
    validation would reject them, S=09). The trampoline sits inside
    the cave, so resident_id changes and every patch package must
    be repacked against the new manifest.
  * Focal realtime refresh v2 (2026-12-13, focal-realtime.md +
    focal-realtime-fix.md): the info-bar refresh chain is
    event-driven and manual zoom raises no body event, so the
    focal widget only updated on half-press. V1 (single arm hook
    at refresh-A, callback comparing the PZ field [0xc201f634]
    under PZ-detector guards) was falsified on camera: ordinary
    CPU lenses keep the PZ field 0, so the callback never acted.
    V2 = four static pieces in cave 0x1002f000..0x1002f100
    (immediately below slow-shutter code at 0x1002f100): arm
    stubs A/B hooked at BOTH full-refresh entries (0x10326246 /
    0x103264f2, push.w -> b.w stub replaying the push), timer
    callback v2 at 0x1002f040, copy stub at 0x1002f0e0 hooked at
    the stock display-copy site 0x1036ab1a. Timer id 0x0c (full
    start/stop call-site scan: unused in EG), 75 ms self-rearming
    callback; the timer slot active flag is the latch (start
    fails while active, so repeat arming cannot duplicate and
    never stops/hijacks). Callback compares the TRUE focal value
    [0xc24cd140] (same word the display trampoline loads into r4;
    user-verified live on camera) against the display cache
    [0xc201d86c], guards = trampoline's own only (entry array
    valid, focal != 0) else 500 ms idle; unchanged = zero action;
    changed = 0x102f435a mount/commit bracket around cache+
    snapshot update, entry active/show bytes, dsc summary, widget
    0x32 dispatch, redraw post (stock A/B bracket the full update
    with 0x102f435a the same way). Copy stub makes the stock copy
    write true focal into display+0xb0 instead of PZ, keeping the
    cache coherent across stock refreshes. Simulator has no lens
    data; not flashable-claimed.
  * Slow-shutter tier host (rewrite 2026-12-14,
    rewrite-20261214/): WL list-route mechanisms/parameters in
    own host code (slow_tier_host.py), no WL core.  SLOW package
    switch only (ext default OFF, countdown default ON,
    persisted in SLOW.CFG); tiers are fixed
    hard-built firmware (122-item dial list built lazily in
    menu-block RAM by set_enabled(1), getter 122/112,
    boundary clamp + multistep guard, stock stepping writes
    DSID grid Tv -144..-240 naturally, DSID descriptor
    deps/source statically patched to cave tables (119
    pairs ext-first, deps 47), 119-item main table restored
    in the D cave (language-text padding gap 0x1115b632..,
    H17 literals/consumers/counts WL-identical),
    cap wrapper filters ext pairs when off/no-module/ctx,
    derivation clamp hook 0x100dad66 (bound -960 ->
    ext Tv192, D-cave wrapper via A-cave stub),
    Tv->code pair table 119 in the E cave (language-
    text padding gap 0x111f9896.., H21 literals),
    Apex nominal hooks, display 77, handler guard, PTP
    guard, EXIF hooks.  Clean release: no diag counters,
    snapshots, DSID write-trace or alias diag writers.
  * Tail CRC16 (big-endian last 2 bytes) recomputed.
WL three cores are replaced, not coexisting (design.md decision).

Menu host (2026-12-13, multi-package.md): static code in the
stock-zero B cave 0x10d30840..0x10d32c00 (menu_host.py, executes in
place), pre-registered in the loader registry as pkg HOST (page 0,
slots 285-299, IDs 0x2400-0x2409) so retired MENU/WL packages are
rejected S=12.  Packages register rows from INIT via
menu_register(desc); multi_run calls menu_finalize() at the end
(including the INIT-failure stop path, before WL.LOG close), which
fingerprints stock menu structures and builds an 8th tab row
(page 1 tab column, 52 px pitch, icon-set 9) pointing at the own
page + own page in one malloc RAM block iff >=1 row (0 rows =
stock 7 tabs; Setup menu untouched).  WL.LOG ends with a MENUHOST result line.  Edit forbidden
zones include the B cave; resident_id CRC includes the B cave.

Top-LCD host (2026-12-13 + latch rewrite 2026-12-14,
toplcd_host.py at 0x10d31240): single-owner shutter-field API
(acquire/release/set_digits/refresh/exp_register), consumer
hook rebuild+send, build-hook arbitration (owner digits, else
slow current tier), exposure busy pair + safety 15/16 dispatch
(audio first).  Power latch: hidden build / safety-with-hidden
latches, clears owner/dirty, forces one hidden snapshot to the
companion; while latched no host path writes mode=1 or sends
visible frames; only a stock-origin visible build unlatches.
No owner / tier 0 / no registrant = stock behaviour.

Tab chip icon (2026-12-13, tab-icon-resource.md): static block in
the B-cave free tail 0x10d31820.. (tab_icon_host.py) -- icon group
table copy (stock 9 groups verbatim + group 9 = chip IDs
0x1503..0x1507, own row w5=9; stock group 7 stays the Recent
clock), colour-strip table copy (only [7] -> chip strip 0x1508,
factory brown-grey), own 20 B image table, 5 chip PNGs + strip PNG
(64x60 / 3x480 palette, opaque, factory state colours), and a
lookup stub hooked at image_lookup 0x104bfefe serving the new IDs
(everything else stock via the resource global, clamp semantics
kept).  Three literals repointed at the copies (row build
0x10406b28, refresh 0x10407478, strip 0x10405e84).  No package =
8th tab unpublished and copies byte-identical for stock rows, so
stock tabs/Recent are unaffected.  A corrupt own entry (PNG ptr
outside the block / bad length) falls back to the stock clock ID
for that state instead of crashing the PNG decoder.

Input host (2026-12-16, input_host.py): the input-report
setter 0x101b63e6 is firmware-static (was JOY.PATCH EDITS);
input_publish stores live word0 with the full-press bits
masked out first, copies bytes 4..47, runs PIXEL slot 1
(armed full-press eat; original word0 in r2, nonzero return
= eaten) and restores the full bits on a zero return, then
JOY slot 0 (menu/playback sub-selector remap), and resumes
stock pending/edge computation.  No handler = stock.
v17: the companion merge also dispatches full-press edges
directly (0x102ea0e6 -> 0x102e9f28 -> publisher
0x10205bf8, bypassing the report; v16 real camera ordinary
frame + 4, miss=0), so the publisher is hooked to
shutter_wrap (D-cave tail): slot 1 handler(ctx, src=0,
state) -> eaten publishes nothing, else stock publish.
v18 (v17 real camera still ordinary + 4, miss=0): the eat
is repeated at pair dispatch 0x10062022/0x1006206e
(full pair word0==0x200 only, src=1, B-cave wrapper) and
at the event bus 0x100629c2 (event 0x17 id 0x200 down /
0x19 up, src=2, B-cave wrapper since 2026-12-19 -- the
original A-cave slot 0x1002f4c0 was the slow stable-word
alias backing and froze the camera on switch-on; see
input_host.EVENT_WRAP); not eaten = stock replay.
v19 (v18 real camera still ordinary + 4, sh=000000000500:
no down reached any of the three layers): PIXEL swaps the
RAM input-dispatcher slot 0xc2376d34 (event task obj
0xc2376d08 +0x2c, callback table 0xc2376cc0 = slot-0x74,
native 0x1005f757) to its own dispatcher at arm after
signature/table validation, fail-closed (input_host.py);
firmware adds the capture-request backstop gate at
0x101eedb4 (src=4, eaten = return 30, else stock replay).

HUD host (Z7II architecture 2026-12-17, hud_host.py):
main-screen banner API (hud_show/update/clear/version/
state) in the F cave (language-text padding gap
0x111e24b6.., D/E class), state in the menu block retired
diag area.  Producer publish-only (validate/copy to the
inactive buffer, dmb, one atomic publish-word store;
identical republish no-op; zero stock GUI calls, no
timer -- the foreign timer 0x18 render/check chain is
deleted).  Render/update/expire/re-assert run in the
stock GUI path at the mount/commit entry 0x102f435a hook
(dispatch before stock, replay covered ldr/push, re-enter
+4, never call commit ourselves; stock commit paints;
unchanged visible banner re-asserted + re-dirtied every
commit since 2026-12-18 -- stock traverse clears dirty
whether or not pixels landed, see hud_host.py header;
expiry tick compare at dispatch).  Menu hide at the
traverse entry 0x102973be hook, field writes only;
playback shows.  Widget 0x240c slot 264; API v2 geometry
(2026-12-17, hud-api-v2-host.md): no fixed rect -- host
measures the rendered text (ASCII 20 / non-ASCII 38,
sum-2+24), desc size>=44 may give x/y/w(min)/h/anchor,
defaults 360 centre y70 auto h34, clamped 720x480;
+0x10 = union(previous,new) is the only rect stock
erases, +0x58/+0x98 = new rect stock lays text out in
(painter 0x10386f88; erase expansion +0xd2..+0xd8
zeroed),
Z7II fields; clone +0x60 text cache zeroed (template
is the focal widget -- shared cache bled focal text).
2026-12-17 expiry wake: deadline set arms a one-shot
stock timer 0x1a (scan-free; 0x18 is stock) in the
D-cave gap fragment, callback only posts GuiWcEv1
bit2 redraw under a generation guard -- no GUI/commit
call, no periodic chain, producer still publish-only.
No menu block / bad desc / other owner = error, zero
stock writes.  Later rounds (hud_host.py header, in order):
EVF/HDMI surfaces (v3; EVF banner camera-confirmed, HDMI
canvas inferred) and font tiers (v4, hud_version() -> 4;
geom_flags bits10-11, 28/36/44px, ASCII through style 111;
the measure metrics above are the default 36px tier).

Audio host (consumer rewrite 2026-12-14, sound_host.py C cave
0x10d497fa): exposure hook only sets pending bit + signals own
consumer task (stock task API, lazy-created at first stage);
consumer runs full ev14/17/1a/15 open, channel held only during
playback, burst truncate+replay, watchdog single-purpose.
No pre-arm, no delay/retry/grace, no safety disarm.  Stage
copies 48kHz stereo PCM, touches no stock audio at boot.
State in menu block +8200 (72B, sound_host STATE_OFF;
+0x10c0/4288 is the menu host's subpage descriptor copy).

Loader behaviour (multi-package, 2026-12-13, multi-package.md):
callback polls with no fixed delay (current batch
release-f2108f45, 2026-12-19: attempt r7=1..131 every
100 ms, nominal checks 0..13000 ms; attempts 1..50 also
require the stock GUI page-stack word [0xC181F930] != 0,
whose only nonzero writer runs in stock stage-3 GUI init
after the menu page table is registered, and from attempt
51 (nominal 5000 ms) the gate is dropped and only the card
is checked, matching the old 5000+32x250 behaviour from
that point without shrinking its window; the attempt
number is the LOADER marker line's S=NN, hex; one camera
sample 2026-12-19 loaded at S=07, nominal about 0.6 s from
the callback, with the eight packages then on card and
MENUHOST all S=01 -- boot edges such as extended exposure
persisted on, standby wake, no card and NN stability were
not itemised), then discovers
packages by FILESVC op24 scandir (two passes, masks
0x27+0x07, callback in the FILESVC task only copies names),
keeps *.PATCH and *.PAT (case-folded suffix, name <=12;
stock FILESVC delivers only 8.3 short names on FAT12/16/32,
so AF.PATCH enumerates there as AF.PAT, while exFAT gives the
long name; the enumerated name is the one opened, package
identity is META pkg_id plus the four-layer validation, and
"._" AppleDouble sidecars are skipped), sorts by name,
caps at 16 (truncation logged), and loads each in order.
WL.PATCH is an ordinary package name; SLOW.PATCH / DEMO.PATCH
register menu rows with the host (MENU.PATCH is retired). Per package:
four-layer validation (magic/format, body CRC32, resident_id,
per-edit original bytes + structure + edit forbidden zones +
META type=5 pkg_id dedup / dependency / resource-declaration
checks against the registry of already-loaded packages) all
before any write; then guest-side page-table APX clear on edit
sections, applies EDITS, cache-publishes, restores read-only,
calls INITs. A bad package is zero-write and does not block
later packages, EXCEPT page-table assertion (S=0b), readback
(S=0f) and INIT failure (S=0e) stop the run (writes already
happened, no rollback). WL.LOG gets one line per package
(name, S=, E=, T=, B=, M= magic even on INIT failure, P=pkg_id;
P=00000000 = legacy no-META). No packages: one WL.PATCH S=02
line whose M is the stock scan error verbatim when the scan
failed, else 0xCC<enumerated:12 bits><name/suffix rejects:12
bits> (callback entries over both passes, counts clamped at
0xfff; directories, duplicates and the 16-cap count as
enumerated only). No card: silent give-up, as before.
"""
import binascii
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diag_host  # noqa: E402
import diag_layout  # noqa: E402
import grid_host  # noqa: E402
import hud_host  # noqa: E402
import input_host  # noqa: E402
import lamp_host  # noqa: E402
import menu_host  # noqa: E402
import slow_dial_host  # noqa: E402
import slow_tier_host  # noqa: E402
import sound_host  # noqa: E402
import sound_trig_host  # noqa: E402
import tab_icon_host  # noqa: E402
import toplcd_host  # noqa: E402
import wide_af_host  # noqa: E402

# Set by main() from --stock-eg/$Z6_STOCK_EG and
# --out-dir/$Z6_BUILD_DIR (z6_paths.py); no firmware bundled.
STOCK = OUTDIR = OUT_EG = MANIFEST = None
EG_BASE = 0x10020000
CAVE = 0x1002D884
CAVE_END = 0x10030000          # L1 template starts here; never cross
STRINGS = 0x1002F800
RESIDENT_WORD = 0x1002F7F0     # data word, zeroed for resident CRC
HOOK = 0x101120F0
HOOK_OLD = bytes.fromhex("c1e90232")
# Static firmware patches: (addr, expected stock bytes, replacement,
# name). Applied after cave/hook placement, before tail CRC16.
# Original bytes asserted against stock; mismatch fails the build.
# Zebra sites are outside the cave; the focal trampoline is
# inside it, so resident_id (cave+hook CRC) changes with it.
STATIC_PATCHES = [
    (0x10158E7E, bytes.fromhex("0490"), bytes.fromhex("00bf"),
     "zebra gate 1 NOP"),
    (0x10158F32, bytes.fromhex("0120"), bytes.fromhex("00bf"),
     "zebra gate 2 NOP"),
] + [
    # Focal-length display (user's combined EG, byte-for-byte):
    # trampoline in the A cave tail + hook at the focal-update site.
    # r4 := [0xc24cd140] true focal (0.1mm); sets show bytes.
    # User-confirmed working on camera. Cave tail zero (asserted).
    (0x1002FFA8, bytes(60),
     bytes.fromhex(
         "0fb4dff83440246854b1dff828000068020ec12a04d1012180f83110"
         "80f861100fbc3220c5f234f90028dff804f00000358f2f10988482c1"
         "40d14cc2"),
     "focal display trampoline 60B (r4=[0xc24cd140]; show bytes, "
     "user-confirmed on camera)"),
    (0x102F8F2C, bytes.fromhex("3220fcf783f90028"),
     bytes.fromhex("dff800f0a9ff0210"),
     "focal display hook ldr.w pc,[pc,#0] -> 0x1002ffa9"),
]

# Focal realtime refresh v2 static code (see docstring /
# focal-realtime-fix.md). Cave layout 0x1002f000..0x1002f100
# (stock-zero, asserted), immediately below slow-shutter code
# SLOW_CODE=0x1002f100 -- no overlap; focal trampoline stays at
# 0x1002ffa8. V1 compared the PZ field under PZ-detector guards
# and never acted on ordinary lenses (camera-falsified).
FOCAL_RT_ARM_A = 0x1002F000     # 32B, hook at refresh-A entry
FOCAL_RT_ARM_B = 0x1002F020     # 32B, hook at refresh-B entry
FOCAL_RT_CB = 0x1002F040        # callback v2, must end <= copy stub
FOCAL_RT_COPY_STUB = 0x1002F0E0  # 14B, must end <= SLOW_CODE
FOCAL_RT_END = 0x1002F100       # == SLOW_CODE
FOCAL_RT_TIMER_ID = 0x0C
FOCAL_RT_INTERVAL_MS = 75
FOCAL_RT_IDLE_MS = 500
REFRESH_A = 0x10326246
REFRESH_A_OLD = bytes.fromhex("2de9fe4f")   # push.w {r1-r8,sb,sl,fp,lr}
REFRESH_B = 0x103264F2
REFRESH_B_OLD = bytes.fromhex("2de9fc5f")   # push.w {r2-r8,sb,sl,fp,ip,lr}
COPY_SITE = 0x1036AB1A
COPY_SITE_OLD = bytes.fromhex("d8f8e800")   # ldr.w r0,[r8,#0xe8] (PZ)
# EG APIs the focal-rt code may bl to (capstone-asserted in build):
FOCAL_RT_ALLOWED_BL = {
    0x10408ED8,   # timer_start(id, interval_ms, cb|1) -> 1 ok / 0 busy
    0x102F435A,   # info-bar layer mount/commit; stock A/B bracket the
                  # full update with it, returns 0 = skip update
    0x1036B800,   # dsc summary: dsc[0] = any entry active
    0x102F4DF2,   # single-widget dispatch
    0x10409104,   # redraw object getter
    0x1040915C,   # redraw post(obj, 4)
}


def _focal_rt_arm_asm(replay_push, ret):
    # Entered by b.w from a refresh entry (r0 = mode arg). Preserves
    # r0-r3/ip/lr, tries to start the timer (slot active flag is the
    # latch: start returns 0 while a timer is already pending, so
    # repeat entries cannot duplicate it; we never call stop, so we
    # cannot kill a timer we do not own), replays the entry push.w,
    # continues at entry+4. Flags are not live at either entry
    # (bl-called). Dual A+B hooks: half-press updating the focal
    # display only proves one of A(0)/B(0) runs there, and B-only
    # paths (vtable slots 3/4/5) would never arm a single A hook.
    return f"""
    push.w {{r0, r1, r2, r3, ip, lr}}
    movs r0, #{FOCAL_RT_TIMER_ID}
    movs r1, #{FOCAL_RT_INTERVAL_MS}
    movw r2, #{(FOCAL_RT_CB | 1) & 0xFFFF:#x}
    movt r2, #{(FOCAL_RT_CB | 1) >> 16:#x}
    bl #0x10408ed8
    pop.w {{r0, r1, r2, r3, ip, lr}}
    push.w {replay_push}
    b.w #{ret:#x}
"""


FOCAL_RT_ARM_A_ASM = _focal_rt_arm_asm(
    "{r1, r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, lr}", REFRESH_A + 4)
FOCAL_RT_ARM_B_ASM = _focal_rt_arm_asm(
    "{r2, r3, r4, r5, r6, r7, r8, sb, sl, fp, ip, lr}", REFRESH_B + 4)

# Timer callback v2 (one-shot timer; dispatcher stops the slot
# before calling, so the callback re-arms itself at the end; if a
# refresh entry armed first in the meantime, the re-arm start
# simply fails and that chain continues -- still exactly one
# pending timer). Value source [0xc24cd140] = the word the focal
# trampoline loads into r4 (true focal, 0.1mm). Guards are the
# trampoline's own only -- NOT the PZ detector's type/+0x135 show
# rules (v1's fatal guard). Changed value: 0x102f435a bracket
# (return 0 = retry next tick, cache untouched), cache+snapshot
# update, entry bytes, summary, dispatch, bracket, redraw post.
FOCAL_RT_CB_ASM = f"""
focal_rt_cb2:
    push.w {{r4, r5, r6, lr}}
    movw r6, #{FOCAL_RT_IDLE_MS}
    movw r4, #0x8498
    movt r4, #0xc182
    ldr r4, [r4]
    lsrs r0, r4, #24
    cmp r0, #0xc1
    bne.w frt2_rearm
    movw r0, #0xd140
    movt r0, #0xc24c
    ldr r5, [r0]
    cmp r5, #0
    beq.w frt2_rearm
    movs r6, #{FOCAL_RT_INTERVAL_MS}
    movw r0, #0xd86c
    movt r0, #0xc201
    ldr r1, [r0]
    cmp r1, r5
    beq.w frt2_rearm
    bl #0x102f435a
    cmp r0, #0
    beq.w frt2_rearm
    movw r0, #0xd86c
    movt r0, #0xc201
    str r5, [r0]
    movw r0, #0xdba8
    movt r0, #0xc201
    str r5, [r0]
    movs r0, #1
    strb r0, [r4]
    strb r0, [r4, #1]
    strb.w r0, [r4, #0x30]
    strb.w r0, [r4, #0x31]
    strb.w r0, [r4, #0x60]
    strb.w r0, [r4, #0x61]
    movs r0, #0x32
    bl #0x1036b800
    movs r0, #0x32
    bl #0x102f4df2
    bl #0x102f435a
    bl #0x10409104
    movs r1, #4
    bl #0x1040915c
frt2_rearm:
    movs r0, #{FOCAL_RT_TIMER_ID}
    mov r1, r6
    movw r2, #{(FOCAL_RT_CB | 1) & 0xFFFF:#x}
    movt r2, #{(FOCAL_RT_CB | 1) >> 16:#x}
    bl #0x10408ed8
    pop.w {{r4, r5, r6, pc}}
"""

# Copy-site stub: replaces ldr.w r0,[r8,#0xe8] (PZ position) at
# 0x1036ab1a so the stock display-block copy writes the true focal
# value into display+0xb0, keeping the callback cache coherent
# (otherwise every stock copy resets the cache to 0 and the
# callback re-dispatches once after each half-press). Clobbers r0
# only (the replaced instruction's destination); movw/movt/ldr
# (no S)/b.w do not touch flags. Returns to COPY_SITE+4
# (str r0,[r6,#0x20]). Display+0xb0 consumers: focal detector
# (change detection -- true-focal changes SHOULD be detected) and
# the update function's r4 (overwritten by the trampoline).
FOCAL_RT_COPY_STUB_ASM = f"""
    movw r0, #0xd140
    movt r0, #0xc24c
    ldr r0, [r0]
    b.w #{COPY_SITE + 4:#x}
"""

# Slow-shutter tier host (loader rewrite 2026-12-14,
# rewrite-20261214/slow-tier-host-design.md): WL list-route
# mechanisms/parameters implemented in own host code
# (slow_tier_host.py + slow_dial_host.py boundary/multistep), no
# WL core.  Tiers are FIXED hard-built firmware; SLOW package
# only registers the switch row + set_enabled + countdown.
# set_enabled(1) lazily builds the 122-item dial list in
# menu-block RAM (template-validated, fail-closed), getter
# switches 122/112, stock stepping writes DSID ext Tv
# naturally.  DSID descriptor (2026-12-14, WL mechanism):
# EG statically patches descriptor deps/source pointers to
# cave tables (119 pairs ext-first + stock, deps 47) in the
# former main-table cave; the 119-item main table itself
# lives in the D cave (slow_tier_host MAIN_TAB, H17).  The
# DSID object caches
# the source header at boot, so only the static patch takes
# effect (5e9 runtime publish never did; cap-insert alone
# left valid-value/preset/sequencer clamping -120, 60"
# tier exposed/EXIF 30s).  Cap wrapper filters ext source
# pairs when off/no-module/ctx, passes when on.  Apex hooks
# return nominal seconds by pure input lookup, display 77.
# Clean release: diag counters/snapshots/trace removed;
# their RAM/alias areas stay zero.
# Ext default OFF at SLOW INIT (SLOW.CFG persisted,
# countdown default ON); OFF resets
# DSID to -120 before flipping.  No suppress-stepping, no
# display-pointer ext encoding, no async DSID direct write.
SLOW_CODE = slow_tier_host.CODE_BASE
SLOW_EXT_TAB = slow_tier_host.EXT_TAB
SLOW_SRC_ENTRIES = slow_tier_host.SRC_ENTRIES  # 119 pairs
SLOW_AUX = slow_tier_host.AUX_BASE
SLOW_SECS = list(slow_tier_host.SECS)
SLOW_TV24 = list(slow_tier_host.TV24)  # grid -144..-240
C_CAVE_BASE = 0x10D49704
C_CAVE_END = 0x10D4A000
SLOW_APEX_CODE = slow_tier_host.APEX_BASE
SLOW_APEX_US_HOOK = 0x101C486E
SLOW_APEX_NS_HOOK = 0x1011C14A
SLOW_APEX_RAT_HOOK = 0x101C4790
SLOW_CAP_CODE = slow_tier_host.CAP_BASE
SLOW_CAP_HOOK = 0x1015093E      # DSID 0x204 cap loop head
SLOW_CAP_CACHE_HOOK = 0x101508FC  # 0x204 bne->b force rebuild

# Multi-package loader (2026-12-13): driver/META/registry/forbidden
# code lives in the free cave block 0x1002f500..0x1002f7f0 (below
# resident word, above slow data). Fixed entry stubs at its start
# so the main loader body can bl to stable addresses.
MULTI_BASE = 0x1002F500
MULTI_END = RESIDENT_WORD       # 0x1002f7f0
MULTI_RUN = MULTI_BASE          # stub: multi_run
META_CHECK = MULTI_BASE + 4     # stub: meta_check
META_REGISTER = MULTI_BASE + 8  # stub: meta_register
EDIT_FORBIDDEN = MULTI_BASE + 12  # stub: edit_forbidden
COLLECT_CB = MULTI_BASE + 16    # stub: collect_cb (via RAM stub)
MAX_PACKAGES = 16
# Scan fragment (collect callback + S=02 diagnostic) in the H
# cave after the wide-area AF host.  The A-cave collect chunk
# ends exactly at menu_host.F_EXIT and the multi chunk exactly
# at menu_host.F_OPEN2, so the FAT short-name scan cannot grow
# in place; the A chunk keeps the stable stubs, name_cmp and
# fold_char, and the H fragment (already in the resident CRC
# and the package-EDITS forbidden span, stock-zero and
# pointer-audited with the H cave below) holds the callback.
# H is past b.w/bl range of A, so both directions go through
# movw/movt/bx ip tail stubs, as the lamp and wide hosts do.
SCAN_FRAG = 0x111CB4E0         # +0 collect_cb, +4 scan_diag
META_CHUNK = 0x1002DB10        # meta_check, <=0x278 (register chunk)
REG_CHUNK = 0x1002D8B0         # meta_register/edit_forbidden, <=0x204
# Result codes added: 0x10 dup pkg_id, 0x11 dependency missing,
# 0x12 resource conflict, 0x13 edit forbidden zone, 0x14 truncated
# (>16 packages, log-only), 0x15 META malformed.
# Edit forbidden zones: cave + every static patch / hook site.
EDIT_FORBIDDEN_RANGES = [
    (CAVE, CAVE_END),
    (HOOK, SLOW_APEX_NS_HOOK + 4),  # loader hook + slow apex ns hook (merged, table cap)
    (0x10158E7E, 0x10158F34),  # both zebra NOPs (merged, table cap)
    # D cave main table + descriptor + reclimit merged
    # (table cap 22): packages must not edit the D-cave
    # 119 main table / preset frag, the DSID descriptor or
    # stock tables; the merged span covers language tables
    # between them (no package edits there)
    # E cave pair table merged into the D span (table
    # cap 22): E gap + language tables between + D cave
    # main table / preset / clamp frags + descriptor +
    # reclimit; no package edits anywhere in the span.
    # F cave HUD host (2026-12-16) merged by extending the
    # span start to the F gap (same table slot).
    (0x1115B632, 0x11545370 + 24 * 4),  # start lowered 2026-12-20: H cave (wide-af) + the D cave, which the F start had left outside
    # focal hook + both focal-rt arm hooks merged (table cap;
    # grid hooks below needed the slots, 2026-12-14)
    # span extended down to the HUD traverse hook 0x102973be
    # (2026-12-17; also covers HUD commit hook 0x102f435a)
    (hud_host.TRAVERSE_HOOK, 0x1041E734),  # hud hooks + display + focal (merged)
    (SLOW_APEX_RAT_HOOK, SLOW_APEX_US_HOOK + 4),  # apex rat+us merged
    (SLOW_CAP_CACHE_HOOK, SLOW_CAP_HOOK + 4),  # capability enum
    (0x1042AB3A, 0x104394EA),  # dial+consumer+wide-af outline merged
    (0x10073B82, 0x10074210),  # wide-af CV submit pair + preset
    (0x102127DC, 0x102AE2FE),  # power cb + video-diag + EXIF merged
    (0x103314F2, 0x1037B3C0),  # PTP + display + pair lit (merged)
    (0x12013FFE, 0x12014000),
    (menu_host.HOST_BASE, 0x10D4A000),  # B cave hosts + slow apex C cave (merged)
    (toplcd_host.BUILD_HOOK, toplcd_host.BUILD_HOOK + 4),
    # exposure busy pair + common-callback trigger hooks
    # merged into one span (table cap 22; packages never
    # edit sequencer code between them).  The dispatcher
    # entry 0x1017be70 is stock again (be70 counter removed)
    # and outside the span.
    # sender + trigger + input-report setter merged (table
    # cap 22; the setter hook is firmware-static since
    # 2026-12-16, packages register handlers instead of
    # editing it, and never edit sequencer/input code between)
    # span extended to the access-lamp light-on hook
    # (2026-12-19; packages never edit LightComponent code
    # between the input setter and it either)
    (0x1016A3B6, lamp_host.HOOK + 4),  # wide-af AF select/jobs/publish + sender..lamp
    (toplcd_host.SAFETY_HOOK, toplcd_host.SAFETY2_HOOK + 4),  # safety 15+16
    # derivation clamp hook merged into getter span
    (0x100B9162, 0x1012A878),  # wide-af CV window/state + codec/clamp/getter merged
    # Tab chip icon: strip+build+refresh literals merged (table
    # cap 22), image_lookup hook.  B cave range above already
    # covers the icon block itself.
    (0x10405E84, 0x1040747C),
    (tab_icon_host.LOOKUP_HOOK, tab_icon_host.LOOKUP_HOOK + 4),
    # Grid host hooks (2026-12-14): frame descriptor, suppress
    # pair merged, crop display program.
    (grid_host.FRAME_HOOK, grid_host.FRAME_HOOK + 4),
    (grid_host.SUPPRESS_HOOK_H, grid_host.SUPPRESS_HOOK_V + 10),
    (grid_host.CROP_HOOK, grid_host.CROP_HOOK + 4),
]

# Shadow-RAM alias ledger (2026-12-19, after the slow-shutter
# freeze: pixel v18 placed the event-bus wrapper at EG
# 0x1002f4c0, the physical backing of the stable-word alias
# 0xcc42f4c0, so switch-on overwrote live code).  EVERY
# runtime window addressed through the 0xcc4xxxxx identity
# alias must be listed here -- grep 0xCC4 / shadow across
# loader+packages found exactly these three (the 0xcd5f9000
# maps in two package tests are retired video-diag test
# scaffolding with no firmware writer).  (name, alias addr,
# size, writer); the build converts each to its EG VA and
# fails on overlap with any placed chunk, static patch,
# strings/resident word/hook, another window, nonzero stock
# or built bytes, or a window outside the package-EDITS
# forbidden spans.  TRIG has no writer left (clean release)
# but stays reserved: its padding must not be recycled
# without removing it here deliberately.
ALIAS_WINDOWS = (
    ("slow stable word + block ptr + EXIF pair buffer",
     diag_layout.STABLE_ALIAS, diag_layout.STABLE_ALIAS_SIZE,
     "stable_write (+0/+4), EXIF wrappers (+16, 8B)"),
    ("sound trigger diag padding (retired, no writer)",
     diag_layout.TRIG_ALIAS,
     diag_layout.TRIG_ALIAS_END - diag_layout.TRIG_ALIAS_EG,
     "none"),
    ("input handler table (2 slots)",
     input_host.TABLE, input_host.END - input_host.TABLE_EG,
     "input_register"),
)

# ---------------------------------------------------------------- asm --
# All conditional branches explicit .w (Keystone beq-relax fixup bug,
# probe0/VERIFY.md). Build asserts every branch target via capstone.

OSEM_ASM = """
osem_get:
    movw r0, #0x8798
    movt r0, #0xc1f8
    ldr r0, [r0]
    movw r1, #0x0000
    movt r1, #0xc970
    cmp r0, r1
    blo.w osem_fail
    movw r1, #0x3440
    movt r1, #0xcc35
    cmp r0, r1
    bhi.w osem_fail
    tst.w r0, #0x3f
    bne.w osem_fail
    movw r1, #0x5500
    movt r1, #0x0007
    add r0, r1
    ldr r1, [r0]
    movw r2, #0x454f
    movt r2, #0x4d53
    cmp r1, r2
    beq.w osem_ok
    movs r0, #0
osem_ok:
    bx lr
osem_fail:
    movs r0, #0
    bx lr
"""

REGISTER_ASM = """
register_client:
    push.w {r4, r5, r6, r7, r8, lr}
    movs r0, #0x60
    movs r1, #0
    bl w_malloc
    mov r5, r0
    cmp r5, #0
    beq.w reg_done
    mov r0, r5
    movs r1, #0x60
    bl byte_zero
    add.w r0, r5, #0x40
    movw r1, #0xe314
    movt r1, #0xc18f
    movs r2, #0x1c
    bl byte_copy
    add.w r0, r5, #0x50
    movw r1, #0xf804
    movt r1, #0x1002
    movs r2, #8
    bl byte_copy
    movs r0, #-1
    str r0, [r5, #0x5c]
    bl register2_abs
reg_done:
    pop.w {r4, r5, r6, r7, r8, pc}
"""

REGISTER2_ASM = """
register2:
    push {r6, lr}
    mov r0, r5
    add.w r1, r5, #0x40
    movw r2, #0xdfbd
    movt r2, #0x1002
    movs r3, #1
    bl task_register_abs
    cmp r0, #1
    bne.w reg2_fail
    mov r0, r5
    movs r1, #1
    bl w_signal
    cmp r0, #0
    beq.w reg2_done
reg2_fail:
    movs r0, #3
    str r0, [r5, #0x38]
reg2_done:
    pop {r6, pc}
"""

READY_ASM = """
ready_check:
    push {r4, lr}
    movw r0, #0xf800
    movt r0, #0x1002
    bl w_card1
    cmp r0, #1
    bhi.w ready_fail
    bl w_card2
    cmp r0, #0
    bne.w ready_fail
    movs r0, #1
    pop {r4, pc}
ready_fail:
    movs r0, #0
    pop {r4, pc}
"""

TASKREG_ASM = """
task_register:
    push.w {r4, r5, r6, r7, r8, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    mov r8, r3
    ldr r0, [r4, #0x34]
    cmp r0, #2
    beq.w treg_ok
    cmp r0, #0
    bne.w treg_bad
    cmp.w r8, #0
    beq.w treg_fail
    movs r0, #1
    str r0, [r4, #0x34]
    add.w r0, r4, #0x20
    add.w r1, r5, #0x10
    bl w_task_init
    ldr r0, [r4, #0x20]
    cmp r0, #0
    ble.w treg_fail
    str r6, [r4, #0x2c]
    str.w r8, [r4, #0x30]
    mov r0, r4
    movw r1, #0x0ced
    movt r1, #0x1017
    mov r2, r5
    bl w_task_reg
    mov r7, r0
    ldr r0, [r4]
    cmp r0, #0
    ble.w treg_cleanup2
    cmp r7, #0
    bne.w treg_cleanup1
    mov r0, r4
    bl w_task_start
    cmp r0, #0
    bne.w treg_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r4, #0x34]
    dmb sy
treg_ok:
    movs r0, #1
    pop.w {r4, r5, r6, r7, r8, pc}
treg_cleanup1:
    ldr r0, [r4]
    movw r3, #0x6049
    movt r3, #0x1003
    blx r3
    cmp r0, #0
    bne.w treg_fail
    movs r0, #0
    str r0, [r4]
treg_cleanup2:
    ldr r0, [r4, #0x20]
    movw r3, #0x2f21
    movt r3, #0x1005
    blx r3
    cmp r0, #0
    bne.w treg_fail
    movs r0, #0
    str r0, [r4, #0x20]
treg_fail:
    movs r0, #3
    str r0, [r4, #0x34]
    dmb sy
treg_bad:
    movs r0, #0
    pop.w {r4, r5, r6, r7, r8, pc}
"""

TRAMP_ASM = """
trampoline:
    strd r3, r2, [r1, #8]
    push.w {r0, r1, r2, r3, ip, lr}
    mrs r4, apsr
    push {r4, r5}
    bl register_client_abs
    pop {r4, r5}
    msr apsr_nzcvqg, r4
    pop.w {r0, r1, r2, r3, ip, lr}
    pop {r4, pc}
    nop
callback_stub:
    b.w loader_callback
"""

# Loader body. r6 = client struct throughout load_attempt; r4 = locals.
# Boot wait (since release-f2108f45, 2026-12-19;
# supersedes release-64a6374b, whose fixed 5000 ms wait is
# history): no fixed delay.  r7 = attempt 1..131,
# 100 ms stock task delay between attempts (nominal checks
# 0,100,...,13000 ms; the old code checked at 5000..12750 ms and
# gave up at 13000, so coverage does not shrink; no sleep after
# the last attempt).  Attempts 1..50 first require the GUI gate
# [0xC181F930] != 0: that word's literal is unique in the stock
# EG (0x10408ed0), its only nonzero writer 0x10408d82 (allocates
# the page stack; the other writer, teardown 0x10408da8, stores
# 0) has the single direct caller 0x10527816 in stock stage-3
# GUI init 0x105277de, sequentially after 0x1048dcee registers
# the menu page table (slot 2 of [0xC200DD44], i.e.
# [0xC200DD4C] = 0xC18335A4) -- so a nonzero gate implies the
# page table is registered.  The gate lives here, not in
# ready_check: the ready chunk (38 B) ends exactly at the menu
# get_state fragment 0x1002DE76, zero slack.  From attempt 51
# (0x33, nominal 5000 ms) the gate is dropped and only the card
# is checked, as the old code did from that point.  States:
# 1 running, 2 loaded, 3 silent timeout, 4 delay aborted;
# bit0 clear or state nonzero = no calls at all.  r7 survives
# into multi_run (callee-saved; malloc/byte_zero/host_prereg do
# not write it) and becomes the LOADER marker S=NN (hex attempt;
# nominal wait (N-1)*100 ms from the callback, not from the
# power switch).  Camera 2026-12-19, one sample: the maintainer
# confirmed faster boot and broadly normal use at S=07 (attempt
# 7, nominal about 0.6 s), AF/GRID/JOY/LAMP/PIXEL/REMOTE/SLOW/
# SOUND and MENUHOST all S=01, DEMO not in that log; loading
# S=01 is not item-by-item function verification, and extended
# exposure persisted on at boot, REMOTE advertising, standby
# wake, no card, NN stability and function edges are not
# itemised.  The emulator took the attempt-51 fallback (S=33,
# nine packages S=01), which is not the early camera path.
# The callback is exactly 98 B -- load_attempt must stay at
# 0x1002E062 (asserted at build); r4/r5/r8 are untouched, hence
# the short push/pop, and the three unconditional branches are
# short (conditional branches stay .w).
LOADER_ASM = """
loader_callback:
    push {r6, r7, lr}
    mov r6, r4
    tst.w r0, #1
    beq.w cb_done
    ldr r0, [r6, #0x38]
    cmp r0, #0
    bne.w cb_done
    movs r0, #1
    str r0, [r6, #0x38]
    movs r7, #1
cb_retry:
    cmp r7, #0x33
    bhs.w cb_card
    movw r0, #0xf930
    movt r0, #0xc181
    ldr r0, [r0]
    cmp r0, #0
    beq.w cb_wait
cb_card:
    bl ready_check_abs
    cmp r0, #0
    bne.w cb_ready
cb_wait:
    cmp r7, #0x83
    bhs.w cb_timeout
    movs r0, #100
    bl w_delay
    cmp r0, #0
    bne.w cb_abort
    adds r7, #1
    b cb_retry
cb_timeout:
    movs r0, #3
    b cb_store
cb_ready:
    bl #0x1002f500
    movs r0, #2
    b cb_store
cb_abort:
    movs r0, #4
cb_store:
    str r0, [r6, #0x38]
cb_done:
    pop {r6, r7, pc}
load_attempt:
    push.w {r4, r5, r6, r7, r8, sb, sl, fp, lr}
    sub sp, #0x180
    mov r4, sp
    str r0, [r4, #0x34]
    add.w r5, r4, #0x100
    str r1, [r5, #0x10]
    movs r0, #0
    str r0, [r4, #0x00]
    str r0, [r4, #0x08]
    str r0, [r4, #0x10]
    str r0, [r4, #0x14]
    str r0, [r4, #0x18]
    str r0, [r4, #0x1c]
    str r0, [r4, #0x20]
    str r0, [r4, #0x24]
    str r0, [r4, #0x28]
    str r0, [r4, #0x2c]
    str r0, [r4, #0x30]
    str r0, [r4, #0x3c]
    str r0, [r4, #0x40]
    str r0, [r4, #0xa8]
    str r0, [r5, #0x00]
    str r0, [r5, #0x04]
    str r0, [r5, #0x08]
    str r0, [r5, #0x0c]
    str r0, [r5, #0x14]
    str r0, [r5, #0x18]
    str r0, [r5, #0x1c]
    movs r0, #-1
    str r0, [r4, #0x00]
    ldr r0, [r4, #0x34]
    cmp r0, #0
    bne.w la_have_path
    movw r0, #0xf80c
    movt r0, #0x1002
    str r0, [r4, #0x34]
la_have_path:
    ldr r0, [r4, #0x34]
    movs r1, #0
    movs r2, #0x20
    bl w_open
    cmp r0, #0
    blt.w fail_nofile
    str r0, [r4, #0x00]
    movs r1, #0
    movs r2, #2
    add.w r3, r4, #0xa0
    movs r0, #-1
    str r0, [r3]
    ldr r0, [r4, #0x00]
    bl w_lseek
    cmp r0, #1
    bne.w fail_read
    ldr r0, [r4, #0xa0]
    cmp r0, #0x18
    blo.w fail_format
    movw r1, #0x0000
    movt r1, #0x0010
    cmp r0, r1
    bhi.w fail_format
    str r0, [r4, #0x04]
    ldr r0, [r4, #0x00]
    movs r1, #0
    movs r2, #0
    add.w r3, r4, #0xa0
    bl w_lseek
    cmp r0, #1
    bne.w fail_read
    ldr r0, [r4, #0x04]
    movw r1, #0x0020
    movt r1, #0x0001
    add r0, r1
    movs r1, #0
    bl w_malloc
    cmp r0, #0
    beq.w fail_nomem
    str r0, [r4, #0x08]
    movw r1, #0x0020
    movt r1, #0x0001
    add r0, r1
    movw r1, #0x0000
    movt r1, #0xffff
    and r0, r1
    subs r0, #0x20
    str r0, [r4, #0x0c]
    ldr r0, [r4, #0x00]
    ldr r1, [r4, #0x0c]
    ldr r2, [r4, #0x04]
    add.w r3, r4, #0xa0
    bl w_read
    cmp r0, #0
    blt.w fail_read
    ldr r0, [r4, #0xa0]
    ldr r1, [r4, #0x04]
    cmp r0, r1
    bne.w fail_read
    ldr r0, [r4, #0x00]
    bl w_close
    movs r1, #-1
    str r1, [r4, #0x00]
    cmp r0, #0
    blt.w fail_close
    ldr r5, [r4, #0x0c]
    ldr r0, [r5]
    movw r1, #0x365a
    movt r1, #0x504c
    cmp r0, r1
    bne.w fail_format
    ldr r0, [r5, #4]
    cmp r0, #1
    bne.w fail_format
    movw r0, #0xf7f0
    movt r0, #0x1002
    ldr r0, [r0]
    ldr r1, [r5, #8]
    cmp r0, r1
    bne.w fail_resident
    ldr r0, [r5, #12]
    movw r1, #0x0000
    movt r1, #0x2000
    cmp r0, r1
    bne.w fail_format
    ldr r0, [r5, #16]
    tst.w r0, #3
    bne.w fail_format
    add.w r1, r0, #0x18
    ldr r2, [r4, #0x04]
    cmp r1, r2
    bne.w fail_format
    cmp r0, #8
    blo.w fail_format
    add.w r0, r5, #0x18
    ldr r1, [r5, #16]
    bl crc32_calc
    ldr r1, [r5, #20]
    cmp r0, r1
    bne.w fail_crc
    add.w r7, r5, #0x18
    ldr r8, [r5, #16]
    add r8, r7
sec_loop:
    cmp r7, r8
    bhs.w sec_done
    add.w r0, r7, #8
    cmp r0, r8
    bhi.w fail_structure
    ldrh r0, [r7]
    ldrh r1, [r7, #2]
    ldr r2, [r7, #4]
    tst.w r2, #3
    bne.w fail_structure
    add.w r3, r7, #8
    add r3, r2
    cmp r3, r8
    bhi.w fail_structure
    cmp r0, #1
    beq.w sec_tail
    cmp r0, #2
    beq.w sec_relocs
    cmp r0, #3
    beq.w sec_edits
    cmp r0, #4
    beq.w sec_init
    cmp r0, #5
    beq.w sec_meta
    tst.w r1, #1
    bne.w fail_unknown
    b.w sec_next
sec_tail:
    ldr r0, [r4, #0x10]
    cmp r0, #0
    bne.w fail_structure
    add.w r0, r7, #8
    str r0, [r4, #0x10]
    str r2, [r4, #0x14]
    b.w sec_next
sec_relocs:
    cmp r2, #4
    blo.w fail_structure
    ldr r0, [r4, #0x18]
    cmp r0, #0
    bne.w fail_structure
    add.w r0, r7, #8
    str r0, [r4, #0x18]
    ldr r0, [r0]
    str r0, [r4, #0x1c]
    lsl r0, r0, #2
    add.w r0, r0, #4
    cmp r0, r2
    bhi.w fail_structure
    b.w sec_next
sec_edits:
    cmp r2, #4
    blo.w fail_structure
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w fail_structure
    add.w r0, r7, #8
    str r0, [r4, #0x20]
    ldr r0, [r0]
    str r0, [r4, #0x24]
    add.w r0, r4, #0x100
    str r2, [r0, #0x14]
    b.w sec_next
sec_init:
    cmp r2, #4
    blo.w fail_structure
    ldr r0, [r4, #0x28]
    cmp r0, #0
    bne.w fail_structure
    add.w r0, r7, #8
    str r0, [r4, #0x28]
    ldr r0, [r0]
    str r0, [r4, #0x2c]
    lsl r0, r0, #2
    add.w r0, r0, #4
    cmp r0, r2
    bhi.w fail_structure
    b.w sec_next
sec_meta:
    ldr r0, [r4, #0x100]
    cmp r0, #0
    bne.w fail_structure
    add.w r0, r7, #8
    str r0, [r4, #0x100]
    add.w r0, r4, #0x100
    str r2, [r0, #4]
sec_next:
    ldr r2, [r7, #4]
    add.w r7, r7, #8
    add r7, r2
    b.w sec_loop
sec_done:
    cmp r7, r8
    bne.w fail_structure
    ldr r0, [r4, #0x10]
    cmp r0, #0
    beq.w fail_structure
    ldr r0, [r4, #0x14]
    movw r1, #0x0104
    cmp r0, r1
    blo.w fail_structure
    ldr r0, [r4, #0x20]
    cmp r0, #0
    beq.w fail_structure
    ldr r0, [r4, #0x10]
    movw r1, #0xffff
    tst.w r0, r1
    bne.w fail_structure
    bl validate_relocs
    cmp r0, #0
    bne.w fail_structure
    bl validate_edits
    cmp r0, #1
    beq.w fail_orig
    cmp r0, #3
    beq.w fail_forbidden
    cmp r0, #0
    bne.w fail_structure
    bl #0x1002f504
    cmp r0, #1
    beq.w fail_dup
    cmp r0, #2
    beq.w fail_dep
    cmp r0, #3
    beq.w fail_resource
    cmp r0, #0
    bne.w fail_meta
    bl validate_init
    cmp r0, #0
    bne.w fail_structure
    bl check_pagetable
    cmp r0, #0
    bne.w fail_pagetable
    bl apply_relocs
    ldr r0, [r4, #0x10]
    ldr r1, [r4, #0x14]
    bl publish_range
    bl flip_permissions
    bl apply_edits
    mov r8, r0
    bl restore_permissions
    cmp r8, #0
    bne.w fail_readback
    movs r0, #1
    str r0, [r4, #0xa8]
    bl run_inits
    cmp r0, #0
    bne.w fail_init
    bl #0x1002f508
    movs r0, #1
    str r0, [r4, #0x30]
    b.w attempt_log
fail_nofile:
    movs r0, #2
    b.w attempt_fail
fail_read:
    movs r0, #3
    b.w attempt_fail
fail_format:
    movs r0, #4
    b.w attempt_fail
fail_resident:
    movs r0, #5
    b.w attempt_fail
fail_nomem:
    movs r0, #6
    b.w attempt_fail
fail_crc:
    movs r0, #7
    b.w attempt_fail
fail_structure:
    movs r0, #8
    b.w attempt_fail
fail_orig:
    movs r0, #9
    b.w attempt_fail
fail_close:
    movs r0, #0x0a
    b.w attempt_fail
fail_pagetable:
    movs r0, #0x0b
    b.w attempt_fail
fail_unknown:
    movs r0, #0x0d
    b.w attempt_fail
fail_init:
    movs r0, #0x0e
    b.w attempt_fail
fail_readback:
    movs r0, #0x0f
    b.w attempt_fail
fail_dup:
    movs r0, #0x10
    b.w attempt_fail
fail_dep:
    movs r0, #0x11
    b.w attempt_fail
fail_resource:
    movs r0, #0x12
    b.w attempt_fail
fail_forbidden:
    movs r0, #0x13
    b.w attempt_fail
fail_meta:
    movs r0, #0x15
attempt_fail:
    str r0, [r4, #0x30]
    ldr r0, [r4, #0x00]
    cmp r0, #0
    blt.w attempt_free
    bl w_close
attempt_free:
    ldr r0, [r4, #0xa8]
    cmp r0, #0
    bne.w attempt_log
    ldr r0, [r4, #0x08]
    cmp r0, #0
    beq.w attempt_log
    bl w_free
attempt_log:
    bl write_log
    ldr r0, [r6, #0x5c]
    cmp r0, #0
    bge.w attempt_ret
    ldr r0, [r4, #0x30]
    str r0, [r6, #0x3c]
attempt_ret:
    ldr r0, [r4, #0x30]
    add sp, #0x180
    pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}

validate_relocs:
    push.w {r4, r5, r6, r7, r8, lr}
    ldr r7, [r4, #0x18]
    cmp r7, #0
    beq.w vr_ok
    ldr r8, [r4, #0x1c]
    cmp r8, #0x1000
    bhi.w vr_bad
    add.w r7, r7, #4
vr_loop:
    cmp r8, #0
    beq.w vr_ok
    ldr r0, [r7], #4
    lsr r1, r0, #28
    cmp r1, #1
    bhi.w vr_bad
    movw r2, #0xffff
    movt r2, #0x0fff
    and r0, r2
    ldr r2, [r4, #0x14]
    cmp r1, #0
    beq.w vr_abs
    add.w r0, r0, #4
    cmp r0, r2
    bhi.w vr_bad
    b.w vr_next
vr_abs:
    add.w r0, r0, #4
    cmp r0, r2
    bhi.w vr_bad
vr_next:
    subs r8, #1
    b.w vr_loop
vr_ok:
    movs r0, #0
    pop.w {r4, r5, r6, r7, r8, pc}
vr_bad:
    movs r0, #1
    pop.w {r4, r5, r6, r7, r8, pc}

validate_init:
    push.w {r4, r5, r6, r7, r8, lr}
    ldr r7, [r4, #0x28]
    cmp r7, #0
    beq.w vi_ok
    ldr r8, [r4, #0x2c]
    cmp r8, #0x40
    bhi.w vi_bad
    add.w r7, r7, #4
vi_loop:
    cmp r8, #0
    beq.w vi_ok
    ldr r0, [r7], #4
    tst.w r0, #1
    bne.w vi_bad
    ldr r1, [r4, #0x14]
    cmp r0, r1
    bhs.w vi_bad
    subs r8, #1
    b.w vi_loop
vi_ok:
    movs r0, #0
    pop.w {r4, r5, r6, r7, r8, pc}
vi_bad:
    movs r0, #1
    pop.w {r4, r5, r6, r7, r8, pc}

validate_edits:
    push.w {r4, r5, r6, r7, r8, sb, sl, fp, lr}
    ldr r7, [r4, #0x20]
    ldr r8, [r4, #0x24]
    cmp r8, #0x400
    bhi.w ve_bad
    add.w fp, r4, #0x100
    ldr fp, [fp, #0x14]
    add fp, r7
    add.w r7, r7, #4
ve_loop:
    cmp r8, #0
    beq.w ve_ok
    add.w r0, r7, #8
    cmp r0, fp
    bhi.w ve_bad
    ldr r0, [r7]
    ldrh r1, [r7, #4]
    ldrh r2, [r7, #6]
    cmp r1, #0
    beq.w ve_bad
    cmp r1, #0x100
    bhi.w ve_bad
    cmp r2, #0x40
    bhi.w ve_bad
    bl edit_entry_size
    add r0, r7
    cmp r0, fp
    bhi.w ve_bad
    ldr r0, [r7]
    ldrh r1, [r7, #4]
    bl #0x1002f50c
    cmp r0, #0
    bne.w ve_forbidden
    ldr r0, [r7]
    ldrh r1, [r7, #4]
    movw r3, #0x0000
    movt r3, #0x1002
    cmp r0, r3
    blo.w ve_bad
    movw r3, #0x4000
    movt r3, #0x1201
    cmp r0, r3
    bhs.w ve_bad
    add.w r0, r0, r1
    movw r3, #0x4000
    movt r3, #0x1201
    cmp r0, r3
    bhi.w ve_bad
    ldr r0, [r7]
    add.w r1, r7, #8
    ldrh r2, [r7, #4]
    bl byte_cmp
    cmp r0, #0
    bne.w ve_orig
    ldr r0, [r7]
    lsr r0, r0, #20
    bl collect_section
    cmp r0, #0
    bne.w ve_bad
    bl edit_entry_size
    add r7, r0
    subs r8, #1
    b.w ve_loop
ve_ok:
    movs r0, #0
    pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}
ve_orig:
    movs r0, #1
    pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}
ve_forbidden:
    movs r0, #3
    pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}
ve_bad:
    movs r0, #2
    pop.w {r4, r5, r6, r7, r8, sb, sl, fp, pc}

edit_entry_size:
    ldrh r0, [r7, #4]
    ldrh r1, [r7, #6]
    add.w r0, r0, r0
    add.w r0, r0, #11
    movs r2, #3
    bic r0, r2
    lsl r1, r1, #2
    add r0, r1
    bx lr

collect_section:
    push.w {r5, r6, r7, r8, lr}
    mov r5, r0
    ldr r6, [r4, #0x3c]
    movs r7, #0
cs_loop:
    cmp r7, r6
    bhs.w cs_add
    add.w r0, r4, #0x60
    add r0, r7, lsl #3
    ldr r0, [r0]
    cmp r0, r5
    beq.w cs_ok
    adds r7, #1
    b.w cs_loop
cs_add:
    cmp r6, #8
    bhs.w cs_bad
    add.w r0, r4, #0x60
    add r0, r6, lsl #3
    str r5, [r0]
    adds r6, #1
    str r6, [r4, #0x3c]
cs_ok:
    movs r0, #0
    pop.w {r5, r6, r7, r8, pc}
cs_bad:
    movs r0, #1
    pop.w {r5, r6, r7, r8, pc}

check_pagetable:
    push.w {r4, r5, r6, r7, r8, lr}
    mrc p15, #0, r0, c2, c0, #0
    movw r1, #0xc000
    movt r1, #0xffff
    and r0, r1
    str r0, [r4, #0x38]
    ldr r6, [r4, #0x3c]
    movs r7, #0
cp_loop:
    cmp r7, r6
    bhs.w cp_ok
    add.w r0, r4, #0x60
    add r0, r7, lsl #3
    ldr r1, [r0]
    ldr r2, [r4, #0x38]
    add r2, r1, lsl #2
    ldr r3, [r2]
    str r3, [r0, #4]
    and r0, r3, #3
    cmp r0, #2
    bne.w cp_bad
    tst.w r3, #0x8000
    beq.w cp_bad
    lsr r0, r3, #10
    and r0, #3
    cmp r0, #1
    bne.w cp_bad
    adds r7, #1
    b.w cp_loop
cp_ok:
    movs r0, #0
    pop.w {r4, r5, r6, r7, r8, pc}
cp_bad:
    movs r0, #1
    pop.w {r4, r5, r6, r7, r8, pc}

flip_permissions:
    push.w {r4, r5, r6, r7, r8, lr}
    ldr r6, [r4, #0x3c]
    movs r7, #0
fp_loop:
    cmp r7, r6
    bhs.w fp_tlb
    add.w r0, r4, #0x60
    add r0, r7, lsl #3
    ldr r1, [r0]
    ldr r3, [r0, #4]
    movw r2, #0x7fff
    movt r2, #0xffff
    and r3, r2
    ldr r2, [r4, #0x38]
    add r2, r1, lsl #2
    str r3, [r2]
    mov r0, r2
    movs r1, #64
    bl w_clean
    adds r7, #1
    b.w fp_loop
fp_tlb:
    dsb ish
    movs r0, #0
    mcr p15, #0, r0, c8, c3, #0
    dsb ish
    isb sy
    pop.w {r4, r5, r6, r7, r8, pc}

restore_permissions:
    push.w {r4, r5, r6, r7, r8, lr}
    ldr r6, [r4, #0x3c]
    movs r7, #0
rp_loop:
    cmp r7, r6
    bhs.w rp_tlb
    add.w r0, r4, #0x60
    add r0, r7, lsl #3
    ldr r1, [r0]
    ldr r3, [r0, #4]
    ldr r2, [r4, #0x38]
    add r2, r1, lsl #2
    str r3, [r2]
    mov r0, r2
    movs r1, #64
    bl w_clean
    adds r7, #1
    b.w rp_loop
rp_tlb:
    dsb ish
    movs r0, #0
    mcr p15, #0, r0, c8, c3, #0
    dsb ish
    isb sy
    pop.w {r4, r5, r6, r7, r8, pc}

apply_relocs:
    push.w {r4, r5, r6, r7, r8, sb, lr}
    ldr r5, [r4, #0x10]
    movw r0, #0x0000
    movt r0, #0x2000
    subs r0, r5, r0
    str r0, [r4, #0x44]
    ldr r7, [r4, #0x18]
    cmp r7, #0
    beq.w ar_done
    ldr r8, [r4, #0x1c]
    add.w r7, r7, #4
ar_loop:
    cmp r8, #0
    beq.w ar_done
    ldr r0, [r7], #4
    lsr r1, r0, #28
    movw r2, #0xffff
    movt r2, #0x0fff
    and r0, r2
    add r0, r5
    cmp r1, #0
    bne.w ar_movt
    ldr r2, [r0]
    ldr r3, [r4, #0x44]
    add r2, r3
    str r2, [r0]
    b.w ar_next
ar_movt:
    ldrh r2, [r0]
    ldrh r3, [r0, #2]
    and sb, r2, #0xf
    lsl sb, sb, #12
    lsr r1, r2, #10
    and r1, #1
    lsl r1, r1, #11
    orr sb, r1
    lsr r1, r3, #12
    and r1, #7
    lsl r1, r1, #8
    orr sb, r1
    and r1, r3, #0xff
    orr sb, r1
    ldr r1, [r4, #0x44]
    lsr r1, r1, #16
    add sb, r1
    movw r1, #0xffff
    and sb, r1
    movw r1, #0xfbe0
    and r2, r1
    lsr r1, sb, #12
    and r1, #0xf
    orr r2, r1
    lsr r1, sb, #11
    and r1, #1
    lsl r1, r1, #10
    orr r2, r1
    movw r1, #0x8f00
    and r3, r1
    lsr r1, sb, #8
    and r1, #7
    lsl r1, r1, #12
    orr r3, r1
    and r1, sb, #0xff
    orr r3, r1
    strh r2, [r0]
    strh r3, [r0, #2]
ar_next:
    subs r8, #1
    b.w ar_loop
ar_done:
    pop.w {r4, r5, r6, r7, r8, sb, pc}

apply_edits:
    push.w {r4, r5, r6, r7, r8, sb, sl, lr}
    ldr r7, [r4, #0x20]
    ldr r8, [r4, #0x24]
    add.w r7, r7, #4
    movs sb, #0
ae_loop:
    cmp r8, #0
    beq.w ae_done
    ldr r0, [r7]
    ldrh r2, [r7, #4]
    add.w r1, r7, #8
    add r1, r2
    bl byte_copy
    ldrh r2, [r7, #6]
    cmp r2, #0
    beq.w ae_verify
    ldrh r0, [r7, #4]
    add.w r1, r7, #0
    add r1, r0, lsl #1
    add.w r1, r1, #11
    movs r3, #3
    bic r1, r3
    mov sl, r2
ae_reloc:
    cmp sl, #0
    beq.w ae_verify
    ldr r0, [r1], #4
    lsr r2, r0, #28
    movw r3, #0xffff
    movt r3, #0x0fff
    and r0, r3
    ldr r3, [r7]
    add r0, r3
    cmp r2, #0
    bne.w ae_reloc_next
    ldr r2, [r0]
    ldr r3, [r4, #0x44]
    add r2, r3
    str r2, [r0]
ae_reloc_next:
    subs sl, #1
    b.w ae_reloc
ae_verify:
    ldrh r0, [r7, #6]
    cmp r0, #0
    bne.w ae_publish
    ldr r0, [r7]
    ldrh r2, [r7, #4]
    add.w r1, r7, #8
    add r1, r2
    bl byte_cmp
    cmp r0, #0
    beq.w ae_publish
    movs sb, #1
ae_publish:
    ldr r0, [r7]
    ldrh r1, [r7, #4]
    add.w r1, r1, #64
    bl publish_range
    bl edit_entry_size
    add r7, r0
    subs r8, #1
    b.w ae_loop
ae_done:
    mov r0, sb
    pop.w {r4, r5, r6, r7, r8, sb, sl, pc}

publish_range:
    push.w {r4, r5, lr}
    mov r4, r0
    mov r5, r1
    bl w_clean
    dsb sy
    mov r0, r4
    mov r1, r5
    bl w_invali
    dsb sy
    isb sy
    pop.w {r4, r5, pc}

sync_service:
    push.w {lr}
    bl publish_range
    movs r0, #1
    pop.w {pc}

run_inits:
    push.w {r4, r5, r6, r7, r8, lr}
    ldr r7, [r4, #0x28]
    cmp r7, #0
    beq.w ri_ok
    ldr r8, [r4, #0x2c]
    add.w r7, r7, #4
    add.w r0, r4, #0x48
    movs r1, #1
    str r1, [r0]
    movs r1, #24
    str r1, [r0, #4]
    movw r1, #0x0000
    movt r1, #0x0000
    str r1, [r0, #8]
    add.w r1, r6, #0x3c
    str r1, [r0, #12]
    movw r1, #0x4a45
    movt r1, #0x1016
    str r1, [r0, #16]
    movw r1, #0x4a57
    movt r1, #0x1016
    str r1, [r0, #20]
    bl patch_sync_ptr
ri_loop:
    cmp r8, #0
    beq.w ri_marker
    ldr r0, [r7], #4
    ldr r1, [r4, #0x10]
    add r0, r1
    adds r0, #1
    mov r5, r0
    add.w r0, r4, #0x48
    ldr r1, [r4, #0x10]
    ldr r2, [r4, #0x14]
    blx r5
    cmp r0, #1
    bne.w ri_bad
    subs r8, #1
    b.w ri_loop
ri_marker:
    ldr r0, [r4, #0x10]
    ldr r0, [r0, #0x100]
    str r0, [r4, #0x40]
ri_ok:
    movs r0, #0
    pop.w {r4, r5, r6, r7, r8, pc}
ri_bad:
    ldr r0, [r4, #0x10]
    ldr r0, [r0, #0x100]
    str r0, [r4, #0x40]
    movs r0, #1
    pop.w {r4, r5, r6, r7, r8, pc}

patch_sync_ptr:
    push.w {lr}
    movw r1, #0x0000
    movt r1, #0x0000
    add.w r0, r4, #0x48
    str r1, [r0, #8]
    pop.w {pc}

@ log_append(ctx, line, len): append to ctx log buffer
@ (+0xa00, len +0x9c0, cap 0xa00) and flush the WHOLE buffer
@ (open 0x302 truncate / write / close) after every line, so
@ WL.LOG is committed incrementally: a crash/hang in a later
@ package INIT or in menu_finalize still leaves the marker +
@ completed package lines on card (2026-12-13: finalize heap
@ overflow left only the previous boot's log, undiagnosable).
@ ctx=0 (single-package fallback): one-shot open/write/close.
log_append:
    push.w {r4, r5, r6, r7, lr}
    sub sp, #8
    mov r4, r0
    mov r5, r1
    mov r6, r2
    cmp r4, #0
    beq.w la_flush_line
    ldr r7, [r4, #0x9c0]
    add r0, r7, r6
    movw r1, #0xa00
    cmp r0, r1
    bhi.w la_flush_buf
    add.w r0, r4, #0xa00
    add r0, r7
    mov r1, r5
    mov r2, r6
    bl byte_copy
    add r7, r6
    str r7, [r4, #0x9c0]
la_flush_buf:
    add.w r5, r4, #0xa00
    mov r6, r7
la_flush_line:
    movw r0, #0xf81c
    movt r0, #0x1002
    movw r1, #0x0302
    movs r2, #0x20
    bl w_open
    cmp r0, #0
    blt.w la_done
    mov r7, r0
    mov r1, r5
    mov r2, r6
    mov r3, sp
    bl w_write
    mov r0, r7
    bl w_close
la_done:
    add sp, #8
    pop.w {r4, r5, r6, r7, pc}

write_log:
    push.w {r4, r5, r6, r7, r8, lr}
    add.w r5, r4, #0xb0
    mov r7, r5
    add.w r0, r4, #0x100
    ldr r8, [r0, #0x10]
    cmp r8, #0
    bne.w wl_name
    movw r8, #0xf812
    movt r8, #0x1002
wl_name:
    movs r1, #0
wl_name_loop:
    ldrb r2, [r8, r1]
    cmp r2, #0
    beq.w wl_frag_s
    strb r2, [r7], #1
    adds r1, #1
    cmp r1, #12
    blo.w wl_name_loop
wl_frag_s:
    mov r0, r7
    movw r1, #0xf844
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r7, #3
    ldr r1, [r4, #0x30]
    movs r2, #2
    bl hex_write
    add.w r7, r7, #5
    mov r0, r7
    movw r1, #0xf838
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r7, #3
    ldr r1, [r4, #0x24]
    movs r2, #4
    bl hex_write
    add.w r7, r7, #7
    mov r0, r7
    movw r1, #0xf83b
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r7, #3
    ldr r1, [r4, #0x14]
    movs r2, #8
    bl hex_write
    add.w r7, r7, #11
    mov r0, r7
    movw r1, #0xf83e
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r7, #3
    ldr r1, [r4, #0x10]
    movs r2, #8
    bl hex_write
    add.w r7, r7, #11
    mov r0, r7
    movw r1, #0xf841
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r7, #3
    ldr r1, [r4, #0x40]
    movs r2, #8
    bl hex_write
    add.w r7, r7, #11
    mov r0, r7
    movw r1, #0xf847
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r7, #3
    add.w r1, r4, #0x100
    ldr r1, [r1, #8]
    movs r2, #8
    bl hex_write
    add.w r7, r7, #11
    movs r1, #0x0a
    strb r1, [r7], #1
    ldr r0, [r6, #0x58]
    mov r1, r5
    subs r2, r7, r5
    bl log_append
wl_done:
    pop.w {r4, r5, r6, r7, r8, pc}

hex_write:
    push.w {r4, r5, r6, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
hw_loop:
    cmp r6, #0
    beq.w hw_done
    subs r6, #1
    lsl r0, r6, #2
    lsr r0, r5, r0
    and r0, #0xf
    cmp r0, #10
    blo.w hw_digit
    adds r0, #0x57
    b.w hw_store
hw_digit:
    adds r0, #0x30
hw_store:
    strb r0, [r4], #1
    b.w hw_loop
hw_done:
    pop.w {r4, r5, r6, pc}

crc32_calc:
    push.w {r4, r5, r6, r7, lr}
    mov r4, r0
    mov r5, r1
    movs r6, #-1
crc_byte:
    cmp r5, #0
    beq.w crc_done
    ldrb r0, [r4], #1
    eor r6, r0
    movs r7, #8
crc_bit:
    lsr r0, r6, #1
    tst.w r6, #1
    beq.w crc_shift
    movw r1, #0x8320
    movt r1, #0xedb8
    eor r0, r1
crc_shift:
    mov r6, r0
    subs r7, #1
    bne.w crc_bit
    subs r5, #1
    b.w crc_byte
crc_done:
    movs r0, #-1
    eor r0, r6
    pop.w {r4, r5, r6, r7, pc}

byte_zero:
    cmp r1, #0
    beq.w bz_done
    movs r2, #0
bz_loop:
    strb r2, [r0], #1
    subs r1, #1
    bne.w bz_loop
bz_done:
    bx lr

byte_copy:
    cmp r2, #0
    beq.w bc_done
bc_loop:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, #1
    bne.w bc_loop
bc_done:
    bx lr

byte_cmp:
    cmp r2, #0
    beq.w bcmp_eq
bcmp_loop:
    ldrb r3, [r0], #1
    push.w {r4}
    ldrb r4, [r1], #1
    cmp r3, r4
    pop.w {r4}
    bne.w bcmp_ne
    subs r2, #1
    bne.w bcmp_loop
bcmp_eq:
    movs r0, #0
    bx lr
bcmp_ne:
    movs r0, #1
    bx lr


special_line:
    push.w {r4, r5, r6, r7, r8, lr}
    mov r8, r0
    mov r6, r1
    mov r7, r2
    add.w r5, r4, #0x900
    add.w r5, r5, #0x5c
    mov r0, r5
    movs r1, #0
sl_name:
    ldrb r2, [r8, r1]
    cmp r2, #0
    beq.w sl_name_done
    strb r2, [r0], #1
    adds r1, #1
    cmp r1, #12
    blo.w sl_name
sl_name_done:
    mov r8, r0
    mov r0, r8
    movw r1, #0xf844
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r8, #3
    mov r1, r6
    movs r2, #2
    bl hex_write
    add.w r8, r8, #5
    mov r0, r8
    movw r1, #0xf838
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r8, #3
    movs r1, #0
    movs r2, #4
    bl hex_write
    add.w r8, r8, #7
    mov r0, r8
    movw r1, #0xf83b
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r8, #3
    movs r1, #0
    movs r2, #8
    bl hex_write
    add.w r8, r8, #11
    mov r0, r8
    movw r1, #0xf83e
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r8, #3
    movs r1, #0
    movs r2, #8
    bl hex_write
    add.w r8, r8, #11
    mov r0, r8
    movw r1, #0xf841
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r8, #3
    mov r1, r7
    movs r2, #8
    bl hex_write
    add.w r8, r8, #11
    mov r0, r8
    movw r1, #0xf847
    movt r1, #0x1002
    movs r2, #3
    bl byte_copy
    add.w r0, r8, #3
    movs r1, #0
    movs r2, #8
    bl hex_write
    add.w r8, r8, #11
    movs r1, #0x0a
    strb r1, [r8], #1
    mov r0, r4
    mov r1, r5
    subs r2, r8, r5
    bl log_append
sl_done:
    pop.w {r4, r5, r6, r7, r8, pc}

sort_names:
    push.w {r4, r5, r6, r7, r8, lr}
    add.w r0, r4, #0x900
    ldr r5, [r0]
    cmp r5, #2
    blo.w sn_done
    movs r6, #0
sn_outer:
    subs r0, r5, #1
    cmp r6, r0
    bhs.w sn_done
    movs r7, #0
sn_inner:
    subs r0, r5, #1
    subs r0, r0, r6
    cmp r7, r0
    bhs.w sn_inner_done
    add.w r0, r4, #0x800
    add r0, r7, lsl #4
    add.w r1, r0, #16
    bl #0x1002fe18
    cmp r0, #0
    ble.w sn_no_swap
    add.w r0, r4, #0x900
    add.w r0, r0, #0xac
    add.w r1, r4, #0x800
    add r1, r7, lsl #4
    movs r2, #16
    bl byte_copy
    add.w r0, r4, #0x800
    add r0, r7, lsl #4
    add.w r1, r0, #16
    movs r2, #16
    bl byte_copy
    add.w r0, r4, #0x800
    add r0, r7, lsl #4
    add.w r0, r0, #16
    add.w r1, r4, #0x900
    add.w r1, r1, #0xac
    movs r2, #16
    bl byte_copy
sn_no_swap:
    adds r7, #1
    b.w sn_inner
sn_inner_done:
    adds r6, #1
    b.w sn_outer
sn_done:
    pop.w {r4, r5, r6, r7, r8, pc}

w_open:
    push {lr}
    movw ip, #0xdb33
    movt ip, #0x1027
    blx ip
    pop {pc}
w_read:
    movw ip, #0xdba9
    movt ip, #0x1027
    bx ip
w_write:
    push {lr}
    movw ip, #0xdbd9
    movt ip, #0x1027
    blx ip
    pop {pc}
w_close:
    push {lr}
    movw ip, #0xdb5d
    movt ip, #0x1027
    blx ip
    pop {pc}
w_lseek:
    movw ip, #0xdc07
    movt ip, #0x1027
    bx ip
w_scandir:
    push {lr}
    movw ip, #0xde55
    movt ip, #0x1027
    blx ip
    pop {pc}
w_malloc:
    push {lr}
    movw ip, #0x4a45
    movt ip, #0x1016
    blx ip
    pop {pc}
w_free:
    movw ip, #0x4a57
    movt ip, #0x1016
    bx ip
w_delay:
    push {lr}
    movw ip, #0x0ccb
    movt ip, #0x1017
    blx ip
    pop {pc}
w_signal:
    push {lr}
    movw ip, #0x0d39
    movt ip, #0x1017
    blx ip
    pop {pc}
w_task_init:
    push {lr}
    movw ip, #0x1009
    movt ip, #0x1017
    blx ip
    pop {pc}
w_task_reg:
    push {lr}
    movw ip, #0x0bf7
    movt ip, #0x1017
    blx ip
    pop {pc}
w_task_start:
    push {lr}
    movw ip, #0x0d33
    movt ip, #0x1017
    blx ip
    pop {pc}
w_card1:
    push {lr}
    movw ip, #0x677f
    movt ip, #0x1026
    blx ip
    pop {pc}
w_card2:
    push {lr}
    movw ip, #0x6751
    movt ip, #0x1026
    blx ip
    pop {pc}
w_clean:
    push {lr}
    movw ip, #0x98b0
    movt ip, #0x1003
    blx ip
    pop {pc}
w_invali:
    push {lr}
    movw ip, #0x9890
    movt ip, #0x1003
    blx ip
    pop {pc}
osem_get_abs:
    push {lr}
    movw ip, #0xdab5
    movt ip, #0x1002
    blx ip
    pop {pc}
register_client_abs:
    push {lr}
    movw ip, #0xdd89
    movt ip, #0x1002
    blx ip
    nop
    nop
    nop
    nop
    nop
    pop {pc}
register2_abs:
    push {lr}
    movw ip, #0xde15
    movt ip, #0x1002
    blx ip
    pop {pc}
ready_check_abs:
    push {lr}
    movw ip, #0xde51
    movt ip, #0x1002
    blx ip
    pop {pc}
task_register_abs:
    push {lr}
    movw ip, #0xdea1
    movt ip, #0x1002
    blx ip
    pop {pc}

    .word 0x5a365359
    .word loader_callback
    .word load_attempt
    .word crc32_calc
    .word sync_service
    .word publish_range
    .word byte_copy
    .word byte_zero
    .word hex_write
    .word w_open
    .word w_write
    .word w_close
    .word w_malloc
    .word w_scandir
    .word special_line
    .word sort_names
"""

# Multi-package asm generators, inserted into build_loader.py.
# Symbol addresses (loader chunk) substituted at build time.
# Context (malloc 0x1400): registry 0x000..0x800 (16x128),
# names 0x800..0x900 (16x16), count 0x900, truncated 0x904,
# scan_rc 0x908, ok 0x90c, fail 0x910, idx 0x914, client 0x918,
# path 0x91c..0x93c, cb stub 0x93c..0x95c, line buf 0x95c..0x9ac,
# tmp 0x9ac..0x9bc, out scratch 0x9bc, log len 0x9c0,
# scan enumerated 0x9c4, scan name/suffix rejects 0x9c8,
# log buffer 0xa00..0x1400 (whole-buffer flush per line).
# Registry entry 128B: pkg,ver,tail,tail_len,n_res,pad,res[8]x12.
# META payload: pkg,ver,flags,n_deps,n_res,name[16],deps[],res[].

def _multi_asm(sym):
    la = sym["load_attempt"]; pub = sym["publish_range"]
    bc = sym["byte_copy"]; bz = sym["byte_zero"]; hw = sym["hex_write"]
    wo = sym["w_open"]; ww = sym["w_write"]; wc = sym["w_close"]
    wm = sym["w_malloc"]; ws = sym["w_scandir"]
    return f"""
    b.w multi_run
    b.w #0x1002db10
    b.w #0x1002d8b0
    b.w #0x1002d8b4
    b.w #0x1002fe14
    b.w host_prereg
host_prereg:
    mov r1, r0
    movw r0, #0x5354
    movt r0, #0x484f
    str r0, [r1]
    movs r0, #1
    str r0, [r1, #4]
    str r0, [r1, #24]
    movs r0, #3
    str r0, [r1, #16]
    str r0, [r1, #48]
    movs r0, #2
    str r0, [r1, #36]
    movw r0, #277
    str r0, [r1, #40]
    movw r0, #299
    str r0, [r1, #44]
    movw r0, #0x2400
    str r0, [r1, #52]
    movw r0, #0x240b
    str r0, [r1, #56]
    bx lr
multi_run:
    push {{r4, r5, r6, r7, r8, lr}}
    mov r5, r6
    movw r0, #0x1400
    movs r1, #0
    bl #{wm:#x}
    cmp r0, #0
    beq.w mr_fallback
    mov r4, r0
    movw r1, #0x1400
    bl #{bz:#x}
    mov r0, r4
    bl host_prereg
    str r4, [r5, #0x58]
    movs r0, #-1
    str r0, [r5, #0x5c]
    add r0, r4, #0x900
    str r5, [r0, #0x18]
    @ Marker line flushed (open/write/close) before scanning:
    @ proves loader reached multi_run + card writable even if a
    @ package INIT / finalize later hangs or crashes.
    @ S=NN is r7, the callback attempt that loaded (hex;
    @ nominal wait (N-1)*100 ms, N>=0x33 = gate/card not
    @ ready before 5 s).  r7 is first rewritten at mr_scan.
    movw r0, #0xf869
    movt r0, #0x1002
    mov r1, r7
    movw r2, #0xf7f0
    movt r2, #0x1002
    ldr r2, [r2]
    bl #{sym['special_line']:#x}
mr_scan:
    add r7, r4, #0x900
    add r7, r7, #0x3c
    movw r0, #0x4901
    strh r0, [r7]
    movw r0, #0x4b02
    strh r0, [r7, #2]
    movw r0, #0x4718
    strh r0, [r7, #4]
    movw r0, #0xbf00
    strh r0, [r7, #6]
    str r4, [r7, #8]
    movw r0, #{(COLLECT_CB | 1) & 0xFFFF:#x}
    movt r0, #{(COLLECT_CB | 1) >> 16:#x}
    str r0, [r7, #12]
    mov r0, r7
    movs r1, #16
    bl #{pub:#x}
    movs.w r8, #0x27
mr_scan_loop:
    movw r0, #0xf84a
    movt r0, #0x1002
    mov r1, r8
    add r2, r4, #0x900
    add r2, r2, #0x3c
    adds r2, #1
    bl #{ws:#x}
    cmp r0, #0
    beq.w mr_scan_next
    movw r1, #0x30
    movt r1, #0x8000
    cmp r0, r1
    beq.w mr_scan_next
    add r1, r4, #0x900
    str r0, [r1, #8]
    b.w mr_sorted
mr_scan_next:
    cmp.w r8, #0x27
    bne.w mr_sorted
    movs.w r8, #7
    b.w mr_scan_loop
mr_sorted:
    bl #{sym['sort_names']:#x}
    movs r7, #0
mr_loop:
    add r0, r4, #0x900
    ldr r1, [r0]
    cmp r7, r1
    bhs.w mr_done_loop
    str r7, [r0, #0x14]
    add r0, r4, #0x900
    add r0, r0, #0x1c
    movw r1, #0xf850
    movt r1, #0x1002
    movs r2, #6
    bl #{bc:#x}
    add r0, r4, #0x800
    add r0, r0, r7, lsl #4
    mov r8, r0
    movs r2, #0
mr_name_len:
    ldrb.w r1, [r8, r2]
    cmp r1, #0
    beq.w mr_name_copy
    adds r2, #1
    cmp r2, #0xd
    blo.w mr_name_len
mr_name_copy:
    add r0, r4, #0x900
    add r0, r0, #0x22
    mov r1, r8
    bl #{bc:#x}
    movs r1, #0
    strb r1, [r0]
    add r0, r4, #0x900
    add r0, r0, #0x1c
    mov r1, r8
    mov r6, r5
    bl #{la:#x}
    cmp r0, #1
    beq.w mr_ok
    add r1, r4, #0x900
    ldr r2, [r1, #0x10]
    adds r2, #1
    str r2, [r1, #0x10]
    cmp r0, #0x0b
    beq.w mr_stop
    cmp r0, #0x0e
    beq.w mr_stop
    cmp r0, #0x0f
    beq.w mr_stop
    b.w mr_next
mr_ok:
    add r1, r4, #0x900
    ldr r2, [r1, #0xc]
    adds r2, #1
    str r2, [r1, #0xc]
mr_next:
    add r1, r4, #0x900
    ldr r2, [r1, #0xc]
    ldr r3, [r1, #0x10]
    lsl r3, r3, #8
    orr r2, r3
    str r2, [r5, #0x3c]
    adds r7, #1
    b.w mr_loop
mr_stop:
    add r1, r4, #0x900
    ldr r2, [r1, #0xc]
    ldr r3, [r1, #0x10]
    lsl r3, r3, #8
    orr r2, r3
    str r2, [r5, #0x3c]
mr_done_loop:
    add r0, r4, #0x900
    ldr r1, [r0]
    cmp r1, #0
    bne.w mr_trunc_check
    movs r1, #2
    str r1, [r5, #0x3c]
    movw r0, #0xf812
    movt r0, #0x1002
    movs r1, #2
    bl #{SCAN_DIAG:#x}
    bl #{sym['special_line']:#x}
mr_trunc_check:
    add r0, r4, #0x900
    ldr r1, [r0, #4]
    cmp r1, #0
    beq.w mr_finalize
    movw r0, #0xf857
    movt r0, #0x1002
    movs r1, #0x14
    movs r2, #0
    bl #{sym['special_line']:#x}
mr_finalize:
    bl #{menu_host.MENU_FINALIZE:#x}
    cmp r0, #0
    blt.w mr_host_fail
    beq.w mr_host_zero
    movw r2, #0x4830
    movt r2, #0x5a36
    orr r2, r0
    movs r1, #1
    b.w mr_host_log
mr_host_zero:
    movw r2, #0x4830
    movt r2, #0x5a36
    movs r1, #2
    b.w mr_host_log
mr_host_fail:
    movw r2, #0x4845
    movt r2, #0x5a36
    movs r1, #0x0e
mr_host_log:
    movw r0, #0xf860
    movt r0, #0x1002
    bl #{sym['special_line']:#x}
mr_close:
    ldr r0, [r5, #0x5c]
    cmp r0, #0
    blt.w mr_ret
    bl #{wc:#x}
    movs r0, #-1
    str r0, [r5, #0x5c]
mr_ret:
    mov r6, r5
    pop {{r4, r5, r6, r7, r8, pc}}
mr_fallback:
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #0
    movs r1, #0
    mov r6, r5
    bl #{la:#x}
    bl #{menu_host.MENU_FINALIZE:#x}
    pop {{r4, r5, r6, r7, r8, pc}}

"""


COLLECT_CHUNK = 0x1002FE14     # stubs + name_cmp/fold_char, to F_EXIT
NAME_CMP = COLLECT_CHUNK + 4   # stub
FOLD_CHAR = COLLECT_CHUNK + 8  # stub
SCAN_DIAG = COLLECT_CHUNK + 12  # stub: long jump to scan_diag

def _collect_asm(sym):
    return f"""
    b.w collect_long
    b.w name_cmp
    b.w fold_char
    b.w diag_long
collect_long:
    movw ip, #{(SCAN_FRAG | 1) & 0xFFFF:#x}
    movt ip, #{(SCAN_FRAG | 1) >> 16:#x}
    bx ip
diag_long:
    movw ip, #{(SCAN_FRAG + 5) & 0xFFFF:#x}
    movt ip, #{(SCAN_FRAG + 5) >> 16:#x}
    bx ip

name_cmp:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
nc_loop:
    cmp r6, #16
    bhs.w nc_eq
    ldrb r0, [r4, r6]
    bl fold_char
    mov r2, r0
    ldrb r0, [r5, r6]
    bl fold_char
    cmp r2, r0
    blo.w nc_lt
    bhi.w nc_gt
    cmp r2, #0
    beq.w nc_eq
    adds r6, #1
    b.w nc_loop
nc_eq:
    movs r0, #0
    ldm.w sp!, {{r4, r5, r6, pc}}
nc_lt:
    movs r0, #-1
    ldm.w sp!, {{r4, r5, r6, pc}}
nc_gt:
    movs r0, #1
    ldm.w sp!, {{r4, r5, r6, pc}}

fold_char:
    cmp r0, #0x61
    blo.w fc_done
    cmp r0, #0x7a
    bhi.w fc_done
    subs r0, #0x20
fc_done:
    bx lr
"""


def _scan_asm(sym):
    # H-cave scan fragment.  collect_cb(entry, ctx) runs in the
    # FILESVC task and only copies names: non-directory entries
    # whose enumerated name is 5..12 printable chars without a
    # path or wildcard character, does not start "._", and ends
    # case-folded ".PATCH" (exFAT long name) or ".PAT" (the 8.3
    # short name stock FILESVC delivers on FAT12/16/32, where
    # AF.PATCH enumerates as AF.PAT and a short-name collision
    # as a unique AF~1.PAT).  ".PAT" is a prefix of the stored
    # ".PATCH", so one compare loop tries six chars, then four.
    # The name kept is the enumerated one, so multi_run opens
    # exactly what the filesystem delivered; a stray .PAT file
    # on exFAT reaches the same four-layer validation as any
    # .PATCH and is zero-write rejected there.  "._" covers the
    # AppleDouble sidecars a Mac copy leaves (._AF.PATCH already
    # matched the old suffix and wasted one of the 16 slots;
    # on FAT their short names are writer-dependent, so this
    # only removes the certain spelling and validation remains
    # the backstop).  Counters in the context: +0x9c4 every
    # callback entry over both passes, +0x9c8 entries rejected
    # for name shape or suffix (directories, duplicates and
    # the 16-cap are not rejects).  scan_diag(r4=ctx) -> r2 is
    # the S=02 log M field, preserving r0/r1: the stock scan
    # error verbatim when scan_rc is nonzero, else
    # 0xCC000000 | min(enumerated,0xfff)<<12 | min(rejects,0xfff).
    bc = sym["byte_copy"]
    return f"""
    b.w collect_cb
    b.w scan_diag

collect_cb:
    push.w {{r4, r5, r6, r7, r8, lr}}
    mov r7, r0
    mov r8, r1
    ldr r0, [r8, #0x9c4]
    adds r0, #1
    str r0, [r8, #0x9c4]
    ldrb r0, [r7, #0x20e]
    tst.w r0, #0x10
    bne.w cc_ret0
    movs r6, #0
cc_len:
    cmp r6, #13
    bhs.w cc_reject
    ldrb r0, [r7, r6]
    cmp r0, #0
    beq.w cc_len_done
    cmp r0, #0x21
    blo.w cc_reject
    cmp r0, #0x7e
    bhi.w cc_reject
    cmp r0, #0x5c
    beq.w cc_reject
    cmp r0, #0x2f
    beq.w cc_reject
    cmp r0, #0x3a
    beq.w cc_reject
    cmp r0, #0x2a
    beq.w cc_reject
    cmp r0, #0x3f
    beq.w cc_reject
    cmp r0, #0x22
    beq.w cc_reject
    cmp r0, #0x3c
    beq.w cc_reject
    cmp r0, #0x3e
    beq.w cc_reject
    cmp r0, #0x7c
    beq.w cc_reject
    adds r6, #1
    b.w cc_len
cc_len_done:
    @ the loop above already bounds the name at 12 chars
    cmp r6, #5
    blo.w cc_reject
    ldrb r0, [r7]
    cmp r0, #0x2e
    bne.w cc_suffix_len
    ldrb r0, [r7, #1]
    cmp r0, #0x5f
    beq.w cc_reject
cc_suffix_len:
    movs r3, #6
    cmp r6, #7
    bhs.w cc_try
    movs r3, #4
cc_try:
    subs r5, r6, r3
    movs r4, #0
cc_suffix:
    cmp r4, r3
    bhs.w cc_dedup
    add r0, r5, r4
    ldrb r0, [r7, r0]
    bl fold_long
    movw r1, #{(REG_CHUNK + 0x1f4) & 0xFFFF:#x}
    movt r1, #{(REG_CHUNK + 0x1f4) >> 16:#x}
    ldrb r1, [r1, r4]
    cmp r0, r1
    bne.w cc_try_pat
    adds r4, #1
    b.w cc_suffix
cc_try_pat:
    cmp r3, #4
    beq.w cc_reject
    movs r3, #4
    b.w cc_try
cc_dedup:
    add r0, r8, #0x900
    ldr r5, [r0]
    movs r4, #0
cc_dedup_loop:
    cmp r4, r5
    bhs.w cc_add
    add r0, r8, #0x800
    add r0, r4, lsl #4
    mov r1, r7
    bl name_long
    cmp r0, #0
    beq.w cc_ret0
    adds r4, #1
    b.w cc_dedup_loop
cc_add:
    cmp r5, #16
    bhs.w cc_trunc
    add r0, r8, #0x800
    add r0, r5, lsl #4
    mov r1, r7
    mov r2, r6
    bl copy_long
    add r0, r8, #0x900
    adds r5, #1
    str r5, [r0]
    b.w cc_ret0
cc_reject:
    ldr r0, [r8, #0x9c8]
    adds r0, #1
    str r0, [r8, #0x9c8]
cc_ret0:
    movs r0, #0
    pop {{r4, r5, r6, r7, r8, pc}}
cc_trunc:
    add r0, r8, #0x900
    movs r1, #1
    str r1, [r0, #4]
    movs r0, #1
    pop {{r4, r5, r6, r7, r8, pc}}

scan_diag:
    ldr r2, [r4, #0x908]
    cmp r2, #0
    bne.w sd_ret
    movw ip, #0xfff
    ldr r2, [r4, #0x9c4]
    cmp r2, ip
    bls.w sd_enum
    mov r2, ip
sd_enum:
    ldr r3, [r4, #0x9c8]
    cmp r3, ip
    bls.w sd_rej
    mov r3, ip
sd_rej:
    lsl r2, r2, #12
    orr r2, r3
    movw r3, #0
    movt r3, #0xcc00
    orr r2, r3
sd_ret:
    bx lr
fold_long:
    movw ip, #{(FOLD_CHAR | 1) & 0xFFFF:#x}
    movt ip, #{(FOLD_CHAR | 1) >> 16:#x}
    bx ip
name_long:
    movw ip, #{(NAME_CMP | 1) & 0xFFFF:#x}
    movt ip, #{(NAME_CMP | 1) >> 16:#x}
    bx ip
copy_long:
    movw ip, #{(bc | 1) & 0xFFFF:#x}
    movt ip, #{(bc | 1) >> 16:#x}
    bx ip
"""


def _meta_asm(sym):
    bz = sym["byte_zero"]; wm = sym["w_malloc"]
    return f"""
meta_check:
    push.w {{r4, r5, r6, r7, r8, sb, sl, fp, lr}}
    mov sb, r4
    mov sl, r6
    ldr r7, [sb, #0x100]
    cmp r7, #0
    beq.w mc_ok
    add.w r0, sb, #0x100
    ldr r8, [r0, #4]
    cmp r8, #36
    blo.w mc_bad
    ldr r0, [r7, #12]
    cmp r0, #8
    bhi.w mc_bad
    ldr r1, [r7, #16]
    cmp r1, #8
    bhi.w mc_bad
    lsl r0, r0, #2
    add.w r0, r0, #36
    movs r2, #12
    mul r1, r1, r2
    add r0, r1
    cmp r0, r8
    bhi.w mc_bad
    add.w r0, r0, #3
    cmp r8, r0
    bhi.w mc_bad
    ldr r0, [r7]
    cmp r0, #0
    beq.w mc_bad
    ldrb r1, [r7, #20]
    cmp r1, #0
    beq.w mc_bad
    add.w r1, sb, #0x100
    str r0, [r1, #8]
    ldr r0, [r7, #4]
    str r0, [r1, #12]
    ldr fp, [sl, #0x58]
    cmp fp, #0
    bne.w mc_have_reg
    movw r0, #0x800
    movs r1, #0
    bl #{wm:#x}
    cmp r0, #0
    beq.w mc_bad
    mov fp, r0
    movw r1, #0x800
    bl #{bz:#x}
    mov r0, fp
    bl #0x1002f514
    str fp, [sl, #0x58]
mc_have_reg:
    movs r4, #0
mc_dup_loop:
    cmp r4, #16
    bhs.w mc_deps
    add r0, fp, r4, lsl #7
    ldr r0, [r0]
    cmp r0, #0
    beq.w mc_dup_next
    ldr r1, [r7]
    cmp r0, r1
    beq.w mc_dup
mc_dup_next:
    adds r4, #1
    b.w mc_dup_loop
mc_deps:
    ldr r5, [r7, #12]
    movs r4, #0
mc_dep_loop:
    cmp r4, r5
    bhs.w mc_res
    add.w r0, r7, #36
    ldr r6, [r0, r4, lsl #2]
    cmp r6, #0
    beq.w mc_bad
    ldr r0, [r7]
    cmp r6, r0
    beq.w mc_bad
    movs r8, #0
mc_dep_search:
    cmp r8, #16
    bhs.w mc_dep_missing
    add r0, fp, r8, lsl #7
    ldr r0, [r0]
    cmp r0, r6
    beq.w mc_dep_found
    adds r8, #1
    b.w mc_dep_search
mc_dep_found:
    adds r4, #1
    b.w mc_dep_loop
mc_res:
    ldr r5, [r7, #16]
    ldr r0, [r7, #12]
    lsl r0, r0, #2
    add.w r6, r7, #36
    add r6, r0
    movs r4, #0
mc_res_loop:
    cmp r4, r5
    bhs.w mc_ok
    movs r0, #12
    mul r0, r4, r0
    add r8, r6, r0
    ldr r0, [r8]
    cmp r0, #1
    blo.w mc_bad
    cmp r0, #5
    bhi.w mc_bad
    ldr r1, [r8, #4]
    ldr r2, [r8, #8]
    cmp r1, r2
    bhi.w mc_bad
    movs r0, #0
mc_res_own:
    cmp r0, r4
    bhs.w mc_res_reg
    movs r1, #12
    mul r1, r0, r1
    add r1, r6, r1
    bl res_overlap
    cmp r0, #0
    bne.w mc_resource
    adds r0, r0, #0
    mov r0, r3
    adds r0, #1
    b.w mc_res_own
mc_res_reg:
    movs r0, #0
mc_res_reg_loop:
    cmp r0, #16
    bhs.w mc_res_next
    add r1, fp, r0, lsl #7
    ldr r2, [r1]
    cmp r2, #0
    beq.w mc_res_reg_next
    ldr r2, [r1, #16]
    add.w r1, r1, #24
    movs r3, #0
mc_res_reg_inner:
    cmp r3, r2
    bhs.w mc_res_reg_next
    push.w {{r0, r1, r2, r3}}
    movs r0, #12
    mul r0, r3, r0
    add r1, r1, r0
    bl res_overlap
    mov ip, r0
    pop.w {{r0, r1, r2, r3}}
    cmp ip, #0
    bne.w mc_resource
    adds r3, #1
    b.w mc_res_reg_inner
mc_res_reg_next:
    adds r0, #1
    b.w mc_res_reg_loop
mc_res_next:
    adds r4, #1
    b.w mc_res_loop
mc_ok:
    movs r0, #0
    pop.w {{r4, r5, r6, r7, r8, sb, sl, fp, pc}}
mc_dup:
    movs r0, #1
    pop.w {{r4, r5, r6, r7, r8, sb, sl, fp, pc}}
mc_dep_missing:
    movs r0, #2
    pop.w {{r4, r5, r6, r7, r8, sb, sl, fp, pc}}
mc_resource:
    movs r0, #3
    pop.w {{r4, r5, r6, r7, r8, sb, sl, fp, pc}}
mc_bad:
    movs r0, #4
    pop.w {{r4, r5, r6, r7, r8, sb, sl, fp, pc}}

res_overlap:
    push.w {{r4, r5, r6, r7, lr}}
    mov r3, r0
    ldr r4, [r8]
    ldr r5, [r1]
    cmp r4, r5
    bne.w ro_no
    ldr r4, [r8, #4]
    ldr r5, [r1, #8]
    cmp r4, r5
    bhi.w ro_no
    ldr r4, [r1, #4]
    ldr r5, [r8, #8]
    cmp r4, r5
    bhi.w ro_no
    movs r0, #1
    pop.w {{r4, r5, r6, r7, pc}}
ro_no:
    movs r0, #0
    pop.w {{r4, r5, r6, r7, pc}}
"""
# res_overlap: r8 = own res entry, r1 = other res entry, r0 = caller
# loop index preserved in r3 (own-loop) -- caller reads r3 after.
# NOTE reg-inner caller pushes/pops its index instead.


def _reg_asm(sym):
    bc = sym["byte_copy"]
    return f"""
    b.w meta_register
    b.w edit_forbidden
meta_register:
    push.w {{r4, r5, r6, r7, r8, lr}}
    add.w r0, r4, #0x100
    ldr r7, [r0, #8]
    cmp r7, #0
    beq.w mreg_done
    ldr r8, [r6, #0x58]
    cmp r8, #0
    beq.w mreg_done
    movs r5, #0
mreg_loop:
    cmp r5, #16
    bhs.w mreg_done
    add r0, r8, r5, lsl #7
    ldr r1, [r0]
    cmp r1, r7
    beq.w mreg_done
    cmp r1, #0
    beq.w mreg_fill
    adds r5, #1
    b.w mreg_loop
mreg_fill:
    mov r5, r0
    str r7, [r5]
    add.w r0, r4, #0x100
    ldr r1, [r0, #12]
    str r1, [r5, #4]
    ldr r1, [r4, #0x10]
    str r1, [r5, #8]
    ldr r1, [r4, #0x14]
    str r1, [r5, #12]
    ldr r7, [r4, #0x100]
    ldr r1, [r7, #16]
    str r1, [r5, #16]
    movs r0, #0
    str r0, [r5, #20]
    ldr r0, [r7, #12]
    lsl r0, r0, #2
    add.w r1, r7, #36
    add r1, r0
    add.w r0, r5, #24
    ldr r2, [r7, #16]
    movs r3, #12
    mul r2, r2, r3
    bl #{bc:#x}
mreg_done:
    pop.w {{r4, r5, r6, r7, r8, pc}}
    .space 0
edit_forbidden:
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    add r5, r0, r1
    movw r6, #{(REG_CHUNK + 0x140) & 0xFFFF:#x}
    movt r6, #{(REG_CHUNK + 0x140) >> 16:#x}
ef_loop:
    ldr r0, [r6], #4
    cmp r0, #0
    beq.w ef_no
    ldr r1, [r6], #4
    cmp r4, r1
    bhs.w ef_loop
    cmp r0, r5
    bhs.w ef_loop
    movs r0, #1
    pop.w {{r4, r5, r6, pc}}
ef_no:
    movs r0, #0
    pop.w {{r4, r5, r6, pc}}
"""
# Reg chunk starts with two b.w stubs (meta_register at +0,
# edit_forbidden at +4); multi stubs point at those addresses.
# Forbidden table at REG_CHUNK+0x140, ".PATCH" at +0x1f4.


STRINGS_DATA = (
    b"A:\x00\x00"                 # 0xf800
    b"A:\\Z6\\WL.PATCH\x00"       # 0xf804 -> wait, offsets below
)
# Fixed string layout (absolute refs in asm):
#   0xf800 "A:"  0xf810 "A:\Z6\WL.PATCH"  0xf818 "A:\Z6\WL.LOG"
#   0xf820 "WL.PATCH S=" (12) 0xf82c " E=" 0xf82f " T=" 0xf832 " B="
#   0xf835 " M="   name at 0xf810? No: name "Z6LP" copied from 0xf810
#   would be wrong; name lives at 0xf838.
# NOTE asm above references: patch path 0xf810, log path 0xf818 --
# too close. Real layout is built in build() and asm constants are
# patched there; see STRING_ADDRS. (Kept explicit to avoid drift.)


def assemble(ks, text, addr):
    enc, _ = ks.asm(text, addr=addr)
    return bytes(enc)


def check_branches(code, base, label, allowed_bl=(),
                   allow_short=False):
    """Capstone-assert branch targets; conditional branches must
    be .w unless allow_short (rewrite hosts squeezed into cave
    budgets with auto-width branches; then a short conditional /
    cbz is accepted only with an in-chunk target, capstone-
    decoded -- keystone plain conditional auto-widening was
    unicorn-verified in the host smoke tests)."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = True
    targets = []
    for insn in md.disasm(code, base):
        mn = insn.mnemonic
        if mn.startswith("b") and mn not in ("bl", "blx", "bx", "bic", "bfi", "bfc"):
            # conditional / unconditional direct branch
            if mn not in ("b", "b.w") and insn.size != 4:
                _t = int(insn.op_str.split("#")[-1], 16)
                if not (allow_short
                        and base <= _t < base + len(code)):
                    raise AssertionError(
                        f"{label}: short conditional branch at "
                        f"{insn.address:#x} {mn} {insn.op_str} "
                        "(beq-relax hazard)")
            try:
                tgt = int(insn.op_str.split("#")[-1], 16)
            except ValueError:
                continue
            targets.append((insn.address, tgt))
            if not (CAVE <= tgt < CAVE_END or 0x10020000 <= tgt < 0x12014000):
                raise AssertionError(
                    f"{label}: branch {insn.address:#x} -> {tgt:#x} outside EG")
        if mn == "bl":
            tgt = int(insn.op_str.split("#")[-1], 16)
            targets.append((insn.address, tgt))
            if not (CAVE <= tgt < CAVE_END or tgt in allowed_bl
                    or base <= tgt < base + len(code)):
                raise AssertionError(
                    f"{label}: bl {insn.address:#x} -> {tgt:#x} outside cave "
                    "(EG APIs must go through wrappers or the allowlist)")
    return targets


def verify_fragment(code, base, label, bl_want, branch_extra=(),
                    code_len=None):
    """Exact branch-target audit for short-branch fragments
    (keystone label tracking hazard): every direct branch must
    land inside the fragment (or branch_extra), every bl must
    land exactly on an expected entry."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    n = code_len if code_len is not None else len(code)
    for insn in md.disasm(code[:n], base):
        mn = insn.mnemonic
        if mn == "bl":
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert tgt in bl_want \
                or base <= tgt < base + len(code), \
                f"{label}: bl {insn.address:#x} -> {tgt:#x}"
        elif mn.startswith("b") and mn not in ("blx", "bx", "bic",
                                               "bfi", "bfc"):
            try:
                tgt = int(insn.op_str.split("#")[-1], 16)
            except ValueError:
                continue
            assert base <= tgt < base + len(code) \
                or tgt in branch_extra, \
                f"{label}: branch {insn.address:#x} -> {tgt:#x}"


def main(argv=None):
    global STOCK, OUTDIR, OUT_EG, MANIFEST
    import argparse
    import z6_paths
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stock-eg", help="stock C 3.80 EG "
                    "eg1620_038000.bi (or $Z6_STOCK_EG)")
    ap.add_argument("--out-dir", help="build output dir "
                    "(or $Z6_BUILD_DIR, default loader/build)")
    args = ap.parse_args(argv)
    STOCK = z6_paths.stock_eg(args.stock_eg)
    OUTDIR = z6_paths.build_dir(args.out_dir)
    OUT_EG = OUTDIR / "loader-eg.bin"
    MANIFEST = OUTDIR / "loader-manifest.json"
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    stock = bytearray(STOCK.read_bytes())
    assert len(stock) == 33502842
    assert stock[HOOK - EG_BASE:HOOK - EG_BASE + 4] == HOOK_OLD
    assert stock[CAVE - EG_BASE:CAVE_END - EG_BASE] == \
        bytes(CAVE_END - CAVE), "A cave not zero in stock"

    # String layout fixup: asm constants assume
    #   A: =0xf800, name=0xf810?? -> corrected by substitution below.
    loader_asm = LOADER_ASM
    # Diag3: power-pop loader stamp removed (register_client_abs
    # keeps 5 nop where the stamp call was; chunk size/symbols
    # unchanged).
    # patch path / log path / name / log fragments to real addresses:
    #   0xf800 "A:" ; 0xf804 name "Z6LP\0\0\0\0" (8B)
    #   0xf80c "A:\Z6\WL.PATCH\0" (14B) ; 0xf81a pad
    #   0xf81c "A:\Z6\WL.LOG\0" (12B)
    #   0xf828 "WL.PATCH S=" ; 0xf834 " E=" ; 0xf837 " T=" ;
    #   0xf83a " B=" ; 0xf83d " M="
    # asm currently uses f810 patch, f818 log, f820/f82c/f82f/f832/f835
    # fragments, f810 name. Substitute immediates:
    subs = []
    # register chunk name ref is in REGISTER_ASM, handled separately.
    for old, new in subs:
        if old in loader_asm:
            loader_asm = loader_asm.replace(old, new)
    register_asm = REGISTER_ASM.replace(
        "movw r1, #0xf810", "movw r1, #0xf804")

    chunks = [
        (0x1002DAB4, OSEM_ASM, "osem"),
        (0x1002DD88, register_asm, "register"),
        (0x1002DE14, REGISTER2_ASM, "register2"),
        (0x1002DE50, READY_ASM, "ready"),
        (0x1002DEA0, TASKREG_ASM, "taskreg"),
        (0x1002DF80, TRAMP_ASM, "tramp"),
        (0x1002E000, loader_asm, "loader"),
    ]
    # Cross-chunk bl labels (osem_get_abs etc.) live in loader chunk;
    # skeleton chunks bl to them by label name -- keystone needs the
    # label defined. Append stub label definitions via absolute
    # equates: assemble skeleton with wrapper labels appended as
    # .word-free aliases is not possible; instead replace bl <label>
    # in skeleton chunks with bl to the wrapper address once known.
    # Two-pass: first assemble loader to find wrapper offsets via
    # symbol table is not available pre-assembly, so use fixed
    # wrapper trampolines in the gap 0x1002E000-0x40? Simpler:
    # skeleton bl targets are rewritten to absolute addresses of
    # small stubs placed at 0x1002D884 (cave start, 0x230 bytes
    # before osem_get). Each stub: movw/movt ip, wrapper; blx ip; bx lr
    # but wrapper address unknown until loader assembled. Loader
    # assembly does not depend on skeleton, so assemble it first,
    # locate wrappers by scanning for their movw/movt patterns.
    loader_code = assemble(ks, loader_asm, 0x1002E000)
    assert 0x1002E000 + len(loader_code) <= 0x1002F000, \
        f"loader too big: {len(loader_code)} (focal-rt at 0x1002f000)"
    check_branches(loader_code, 0x1002E000, "loader")
    # symbol table at tail: magic + 4 words
    magic = struct.pack("<I", 0x5A365359)
    pos = loader_code.rfind(magic)
    assert pos > 0
    _sym_names = ["loader_callback", "load_attempt", "crc32_calc",
                  "sync_service", "publish_range", "byte_copy",
                  "byte_zero", "hex_write", "w_open", "w_write",
                  "w_close", "w_malloc", "w_scandir",
                  "special_line", "sort_names"]
    syms = struct.unpack_from(f"<{len(_sym_names)}I", loader_code,
                              pos + 4)
    symbols = dict(zip(_sym_names, syms))
    # Boot-wait callback is exactly 98 B: nothing downstream moves.
    assert symbols["loader_callback"] == 0x1002E000, symbols
    assert symbols["load_attempt"] == 0x1002E062, \
        f"loader_callback not 98B: load_attempt " \
        f"{symbols['load_attempt']:#x} != 0x1002e062"
    symbols["multi_run"] = MULTI_RUN
    symbols["meta_check"] = META_CHUNK
    symbols["meta_register"] = REG_CHUNK
    symbols["edit_forbidden"] = REG_CHUNK + 4
    symbols["collect_cb"] = COLLECT_CB
    symbols["menu_register"] = menu_host.MENU_REGISTER
    symbols["menu_register_sub"] = menu_host.MENU_REGISTER_SUB
    symbols["menu_finalize"] = menu_host.MENU_FINALIZE
    symbols["toplcd_acquire"] = toplcd_host.ACQUIRE
    symbols["toplcd_release"] = toplcd_host.RELEASE
    symbols["toplcd_set_digits"] = toplcd_host.SET_DIGITS
    symbols["toplcd_refresh"] = toplcd_host.REFRESH
    symbols["toplcd_exp_register"] = toplcd_host.EXP_REGISTER
    symbols["toplcd_safety2"] = toplcd_host.SAFETY2_WRAP
    # build_list stub (CODE_BASE+0) is firmware-internal,
    # deliberately not exported in symbols/manifest.
    symbols["slow_set_enabled"] = slow_tier_host.SET_ENABLED
    symbols["slow_get_enabled"] = slow_tier_host.GET_ENABLED
    symbols["slow_current_tier"] = slow_tier_host.CURRENT_TIER
    symbols["sound_diag"] = sound_host.DIAG
    symbols["sound_stage"] = sound_host.STAGE
    symbols["sound_trigger"] = sound_host.TRIGGER
    symbols["sound_stop"] = sound_host.STOP
    symbols["sound_state"] = sound_host.STATE_Q
    symbols["sound_exp_event"] = sound_host.EXP_EVENT
    symbols["grid_set"] = grid_host.GRID_SET
    symbols["grid_dispatch"] = grid_host.DISPATCH
    symbols["hud_show"] = hud_host.SHOW
    symbols["hud_update"] = hud_host.UPDATE
    symbols["hud_clear"] = hud_host.CLEAR
    symbols["hud_version"] = hud_host.VERSION
    symbols["hud_state"] = hud_host.STATE_Q
    symbols["hud_commit_wrap"] = hud_host.COMMIT_WRAP
    symbols["hud_traverse_wrap"] = hud_host.TRAVERSE_WRAP
    symbols["lamp_set"] = lamp_host.SET
    symbols["lamp_wrap"] = lamp_host.WRAP
    symbols["wide_af_set"] = wide_af_host.SET
    # Input host (2026-12-16, input_host.py): static setter
    # hook + handler arbitration (JOY slot 0, PIXEL slot 1).
    input_code, input_publish = input_host.assemble(ks)
    input_host.check_branches(input_code, input_publish)
    input_hook_code = input_host.hook_patch(ks, input_publish)
    # v17 shutter-event eat: full-press publisher hook ->
    # shutter_wrap (D-cave tail), slot 1 handler(ctx, NULL,
    # state) decides; eaten publishes nothing.
    shutter_code = input_host.assemble_shutter(ks)
    input_host.check_shutter_branches(shutter_code)
    shutter_hook_code = input_host.shutter_hook_patch(ks)
    # v18 deeper dispatch: pair + event wrappers/hooks.
    pair_code, pair_down, pair_up = \
        input_host.assemble_pair(ks)
    input_host.check_wrap_branches(
        pair_code, input_host.PAIR_WRAP,
        {input_host.PAIR_DOWN_RESUME,
         input_host.PAIR_UP_DIRECT,
         input_host.PAIR_UP_PUBLISH})
    event_code = input_host.assemble_event(ks)
    input_host.check_wrap_branches(
        event_code, input_host.EVENT_WRAP,
        {input_host.EVENT_RESUME, input_host.ASK})
    pair_down_hook = input_host.bw_patch(
        ks, input_host.PAIR_DOWN_HOOK, pair_down)
    pair_up_hook = input_host.bw_patch(
        ks, input_host.PAIR_UP_HOOK, pair_up)
    event_hook = input_host.bw_patch(
        ks, input_host.EVENT_HOOK, input_host.EVENT_WRAP)
    # v19 capture-request backstop gate (pair-gap tail).
    capgate_code = input_host.assemble_cap(ks)
    input_host.check_wrap_branches(
        capgate_code, input_host.CAP_WRAP,
        {input_host.ASK, input_host.CAP_RESUME})
    assert input_host.PAIR_WRAP + len(pair_code) \
        <= input_host.CAP_WRAP, "pair/cap overlap"
    cap_hook = input_host.bw_patch(
        ks, input_host.CAP_HOOK, input_host.CAP_WRAP)
    symbols["input_register"] = input_host.REGISTER
    symbols["input_publish"] = input_publish
    symbols["shutter_wrap"] = input_host.SHUTTER_WRAP
    symbols["pair_down_wrap"] = pair_down
    symbols["pair_up_wrap"] = pair_up
    symbols["event_wrap"] = input_host.EVENT_WRAP
    symbols["cap_wrap"] = input_host.CAP_WRAP
    print(f"input host: {input_host.BASE:#x}.."
          f"{input_host.BASE + len(input_code):#x} "
          f"({len(input_code)}B) register {input_host.REGISTER:#x} "
          f"publish {input_publish:#x} hook {input_host.HOOK:#x} "
          f"shutter_wrap {input_host.SHUTTER_WRAP:#x} "
          f"({len(shutter_code)}B) hook "
          f"{input_host.SHUTTER_HOOK:#x} pair "
          f"{input_host.PAIR_WRAP:#x} ({len(pair_code)}B) "
          f"event {input_host.EVENT_WRAP:#x} "
          f"({len(event_code)}B) cap "
          f"{input_host.CAP_WRAP:#x} ({len(capgate_code)}B)")
    # patch sync_service pointer into run_inits/patch_sync_ptr:
    # both contain movw r1,#0 / movt r1,#0 pairs; replace the pair
    # that follows the info-table sync slot store. Simpler: the
    # placeholder pair appears exactly twice; patch both.
    sync = symbols["sync_service"] | 1
    placeholder = assemble(ks, "movw r1, #0\nmovt r1, #0\n", 0)
    patched = assemble(
        ks, f"movw r1, #{sync & 0xFFFF:#x}\nmovt r1, #{sync >> 16:#x}\n", 0)
    assert len(placeholder) == len(patched) == 8
    count = loader_code.count(placeholder)
    assert count == 2, f"sync placeholder count {count}"
    loader_code = loader_code.replace(placeholder, patched)

    # Find wrapper entry points by their unique movw/movt immediates.
    def find_wrapper(lo, hi):
        pat = assemble(ks, f"movw ip, #{lo:#x}\nmovt ip, #{hi:#x}\n", 0)
        idx = loader_code.find(pat)
        assert idx >= 0, f"wrapper {lo:#x}/{hi:#x} not found"
        return 0x1002E000 + idx - 2  # push {lr} before movw
    wrappers = {
        "w_open": find_wrapper(0xDB33, 0x1027),
        "w_malloc": find_wrapper(0x4A45, 0x1016),
        "w_delay": find_wrapper(0x0CCB, 0x1017),
        "w_signal": find_wrapper(0x0D39, 0x1017),
        "w_task_init": find_wrapper(0x1009, 0x1017),
        "w_task_reg": find_wrapper(0x0BF7, 0x1017),
        "w_task_start": find_wrapper(0x0D33, 0x1017),
        "w_card1": find_wrapper(0x677F, 0x1026),
        "w_card2": find_wrapper(0x6751, 0x1026),
        "osem_get_abs": find_wrapper(0xDAB5, 0x1002),
        "register_client_abs": find_wrapper(0xDD89, 0x1002),
        "register2_abs": find_wrapper(0xDE15, 0x1002),
        "ready_check_abs": find_wrapper(0xDE51, 0x1002),
        "task_register_abs": find_wrapper(0xDEA1, 0x1002),
        "byte_copy": None, "byte_zero": None,
    }
    # byte_copy/byte_zero: locate via symbol-adjacent scan is fragile;
    # instead skeleton chunks get their own tiny copies appended.
    skeleton_extra = """
byte_zero:
    cmp r1, #0
    beq.w bz2_done
    movs r2, #0
bz2_loop:
    strb r2, [r0], #1
    subs r1, #1
    bne.w bz2_loop
bz2_done:
    bx lr
byte_copy:
    cmp r2, #0
    beq.w bc2_done
bc2_loop:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, #1
    bne.w bc2_loop
bc2_done:
    bx lr
"""
    placed = [(CAVE, assemble(ks, skeleton_extra, CAVE), "helpers")]
    for addr, text, label in chunks:
        if label == "loader":
            code = loader_code
        else:
            # rewrite bl <wrapper> to bl <absolute>
            for name, waddr in wrappers.items():
                if waddr is not None:
                    text = text.replace(f"bl {name}\n", f"bl #{waddr:#x}\n")
            text = text.replace("b.w loader_callback",
                                f"b.w #{symbols['loader_callback']:#x}")
            if label == "register":
                bz = assemble(ks, skeleton_extra.split("byte_copy:")[0],
                              CAVE)
                text = text.replace("bl byte_zero", f"bl #{CAVE:#x}")
                text = text.replace(
                    "bl byte_copy", f"bl #{CAVE + len(bz):#x}")
            code = assemble(ks, text, addr)
            check_branches(code, addr, label)
        placed.append((addr, code, label))
    # Multi-package chunks in cave free blocks.
    multi_code = assemble(ks, _multi_asm(symbols), MULTI_BASE)
    assert MULTI_BASE + len(multi_code) <= menu_host.F_OPEN2, \
        f"multi chunk too big: {len(multi_code)} (F_OPEN2 follows)"
    _multi_bl = {menu_host.MENU_FINALIZE, SCAN_DIAG}
    check_branches(multi_code, MULTI_BASE, "multi",
                   allowed_bl=_multi_bl, allow_short=True)
    verify_fragment(multi_code, MULTI_BASE, "multi",
                    _multi_bl | {symbols[k] for k in
                                 ("load_attempt", "publish_range",
                                  "byte_copy", "byte_zero",
                                  "w_malloc", "w_scandir",
                                  "w_close", "special_line",
                                  "sort_names")},
                    branch_extra={META_CHUNK, REG_CHUNK,
                                  REG_CHUNK + 4, COLLECT_CHUNK})
    meta_code = assemble(ks, _meta_asm(symbols), META_CHUNK)
    assert META_CHUNK + len(meta_code) <= 0x1002DD88, \
        f"meta chunk too big: {len(meta_code)}"
    check_branches(meta_code, META_CHUNK, "meta")
    reg_code = assemble(ks, _reg_asm(symbols), REG_CHUNK)
    assert len(reg_code) <= 0x140, \
        f"reg chunk code too big: {len(reg_code)}"
    check_branches(reg_code, REG_CHUNK, "reg")
    reg_full = bytearray(0x204)
    reg_full[:len(reg_code)] = reg_code
    _off = 0x140
    for _lo, _hi in EDIT_FORBIDDEN_RANGES:
        struct.pack_into("<II", reg_full, _off, _lo, _hi)
        _off += 8
    struct.pack_into("<I", reg_full, _off, 0)
    assert _off + 4 <= 0x1F4, "forbidden table overlaps suffix"
    reg_full[0x1F4:0x1FA] = b".PATCH"
    collect_code = assemble(ks, _collect_asm(symbols), COLLECT_CHUNK)
    assert COLLECT_CHUNK + len(collect_code) <= menu_host.F_EXIT, \
        f"collect chunk too big: {len(collect_code)} (F_EXIT follows)"
    check_branches(collect_code, COLLECT_CHUNK, "collect",
                   allow_short=True)
    verify_fragment(collect_code, COLLECT_CHUNK, "collect", set())
    scan_code = assemble(ks, _scan_asm(symbols), SCAN_FRAG)
    assert SCAN_FRAG + len(scan_code) <= wide_af_host.END, \
        f"scan fragment too big: {len(scan_code)}"
    check_branches(scan_code, SCAN_FRAG, "scan", allow_short=True)
    verify_fragment(scan_code, SCAN_FRAG, "scan", set())
    placed.append((COLLECT_CHUNK, collect_code, "collect"))
    placed.append((SCAN_FRAG, scan_code, "scan"))
    placed.append((MULTI_BASE, multi_code, "multi"))
    placed.append((META_CHUNK, meta_code, "meta"))
    placed.append((REG_CHUNK, bytes(reg_full), "reg"))
    placed.sort()
    # The menu get_state fragment at 0x1002DE76 is placed later
    # (menu_host.F_GETSTATE), so the generic overlap check below
    # cannot see it: ready must end at or before it, not merely
    # before taskreg 0x1002DEA0.
    _ready = [c for a, c, l in placed if l == "ready"]
    assert len(_ready) == 1 and 0x1002DE50 + len(_ready[0]) \
        <= menu_host.F_GETSTATE, \
        f"ready chunk crosses menu get_state: {len(_ready[0])}B"
    for (a1, c1, l1), (a2, c2, l2) in zip(placed, placed[1:]):
        assert a1 + len(c1) <= a2, f"chunk overlap {l1} -> {l2}: {a1+len(c1):#x} > {a2:#x}"
    for addr, code, label in placed:
        print(f"{label}: {addr:#x}..{addr+len(code):#x} ({len(code)}B)")

    img = bytearray(stock)
    for addr, code, label in placed:
        img[addr - EG_BASE:addr - EG_BASE + len(code)] = code
    strings = bytearray(0x80)
    def put(off, data):
        strings[off:off + len(data)] = data
    put(0x00, b"A:\x00\x00")
    put(0x04, b"Z6LP\x00\x00\x00\x00")
    put(0x0c, b"A:\\Z6\\WL.PATCH\x00")
    put(0x1c, b"A:\\Z6\\WL.LOG\x00")
    put(0x2c, b"WL.PATCH S=")
    put(0x38, b" E=")
    put(0x3b, b" T=")
    put(0x3e, b" B=")
    put(0x41, b" M=")
    put(0x44, b" S=")
    put(0x47, b" P=")
    put(0x4a, b"A:\\Z6\x00")
    put(0x50, b"A:\\Z6\\\x00")
    put(0x57, b"*TRUNC*\x00")
    put(0x60, b"MENUHOST\x00")
    put(0x69, b"LOADER\x00")
    img[STRINGS - EG_BASE:STRINGS - EG_BASE + len(strings)] = strings

    hook_code = assemble(ks, "b.w #0x1002df80\n", HOOK)
    assert len(hook_code) == 4
    img[HOOK - EG_BASE:HOOK - EG_BASE + 4] = hook_code

    # Focal realtime v2 code: assemble the four pieces at fixed
    # cave addresses 0x1002f000..0x1002f100 (below SLOW_CODE),
    # capstone-assert every branch (conditional .w, bl only to the
    # allowlisted EG APIs incl. 0x102f435a, b.w only back to
    # refresh-A+4 / refresh-B+4 / copy-site+4).
    assert FOCAL_RT_END == SLOW_CODE, "focal-rt cave must end at slow code"
    frt_arm_a = assemble(ks, FOCAL_RT_ARM_A_ASM, FOCAL_RT_ARM_A)
    frt_arm_b = assemble(ks, FOCAL_RT_ARM_B_ASM, FOCAL_RT_ARM_B)
    frt_cb = assemble(ks, FOCAL_RT_CB_ASM, FOCAL_RT_CB)
    frt_copy = assemble(ks, FOCAL_RT_COPY_STUB_ASM, FOCAL_RT_COPY_STUB)
    assert len(frt_arm_a) <= FOCAL_RT_ARM_B - FOCAL_RT_ARM_A, \
        f"focal-rt arm A too big: {len(frt_arm_a)}"
    assert len(frt_arm_b) <= FOCAL_RT_CB - FOCAL_RT_ARM_B, \
        f"focal-rt arm B too big: {len(frt_arm_b)}"
    assert FOCAL_RT_CB + len(frt_cb) <= FOCAL_RT_COPY_STUB, \
        f"focal-rt callback crosses copy stub: {len(frt_cb)}"
    assert FOCAL_RT_COPY_STUB + len(frt_copy) <= FOCAL_RT_END, \
        f"focal-rt copy stub crosses slow code: {len(frt_copy)}"
    for code, base, label, want in [
            (frt_arm_a, FOCAL_RT_ARM_A, "focal-rt-arm-a",
             {0x10408ED8, REFRESH_A + 4}),
            (frt_arm_b, FOCAL_RT_ARM_B, "focal-rt-arm-b",
             {0x10408ED8, REFRESH_B + 4}),
            (frt_copy, FOCAL_RT_COPY_STUB, "focal-rt-copy-stub",
             {COPY_SITE + 4})]:
        targets = check_branches(code, base, label,
                                 allowed_bl=FOCAL_RT_ALLOWED_BL)
        assert {t for _a, t in targets} == want, \
            f"{label}: branch targets {sorted(hex(t) for _a, t in targets)}"
    cb_targets = check_branches(frt_cb, FOCAL_RT_CB, "focal-rt-cb",
                                allowed_bl=FOCAL_RT_ALLOWED_BL)
    assert all(t in FOCAL_RT_ALLOWED_BL
               or FOCAL_RT_CB <= t < FOCAL_RT_CB + len(frt_cb)
               for _a, t in cb_targets), \
        f"focal-rt-cb: stray branch target {cb_targets}"
    frt_code = bytearray(FOCAL_RT_END - FOCAL_RT_ARM_A)
    for addr, code in [(FOCAL_RT_ARM_A, frt_arm_a),
                       (FOCAL_RT_ARM_B, frt_arm_b),
                       (FOCAL_RT_CB, frt_cb),
                       (FOCAL_RT_COPY_STUB, frt_copy)]:
        off = addr - FOCAL_RT_ARM_A
        frt_code[off:off + len(code)] = code
    frt_code = bytes(frt_code)
    frt_hook_a = assemble(ks, f"b.w #{FOCAL_RT_ARM_A:#x}\n", REFRESH_A)
    frt_hook_b = assemble(ks, f"b.w #{FOCAL_RT_ARM_B:#x}\n", REFRESH_B)
    frt_hook_copy = assemble(ks, f"b.w #{FOCAL_RT_COPY_STUB:#x}\n",
                             COPY_SITE)
    assert len(frt_hook_a) == len(frt_hook_b) == len(frt_hook_copy) == 4
    print(f"focal-rt v2: armA {FOCAL_RT_ARM_A:#x} ({len(frt_arm_a)}B) "
          f"armB {FOCAL_RT_ARM_B:#x} ({len(frt_arm_b)}B) "
          f"cb {FOCAL_RT_CB:#x} ({len(frt_cb)}B) "
          f"copy {FOCAL_RT_COPY_STUB:#x} ({len(frt_copy)}B) "
          f"timer id {FOCAL_RT_TIMER_ID:#x} "
          f"{FOCAL_RT_INTERVAL_MS}ms/idle {FOCAL_RT_IDLE_MS}ms")
    static_patches = STATIC_PATCHES + [
        (FOCAL_RT_ARM_A, bytes(0xEE), frt_code[:0xEE],
         "focal realtime v2 armA+armB+callback+copy stub "
         "(cave 0x1002f000..0x1002f0ee)"),
        (REFRESH_A, REFRESH_A_OLD, frt_hook_a,
         "focal realtime arm hook b.w at refresh-A entry "
         "(replays push.w)"),
        (REFRESH_B, REFRESH_B_OLD, frt_hook_b,
         "focal realtime arm hook b.w at refresh-B entry "
         "(replays push.w)"),
        (COPY_SITE, COPY_SITE_OLD, frt_hook_copy,
         "focal realtime copy hook b.w at display-copy site "
         "(true focal instead of PZ)"),
    ]

    # Slow tier host (rewrite 2026-12-14): A code + EXT_TAB +
    # descriptor tables + aux + cap + apex + display 77 +
    # boundary/multistep (dial chunk placed later).
    slow_code = slow_tier_host.assemble_a(ks)
    assert SLOW_CODE + len(slow_code) <= SLOW_EXT_TAB, \
        f"slow tier code too big: {len(slow_code)}"
    check_branches(slow_code, SLOW_CODE, "slow-tier",
                   allowed_bl=slow_tier_host.ALLOWED_BL["a"]
                   | set(slow_tier_host.ENTRY_STUBS),
                   allow_short=True)
    ext_tab = slow_tier_host.ext_tab_bytes()
    # Descriptor tables from stock EG bytes (asserted below):
    # ext pairs first + stock pairs, stock deps + 0x136f.
    _stock_pairs = [struct.unpack_from(
        "<ii", stock,
        slow_tier_host.STOCK_SRC_ENTRIES - EG_BASE + i * 8)
        for i in range(slow_tier_host.STOCK_SRC_COUNT)]
    _stock_deps = list(struct.unpack_from(
        "<46I", stock, slow_tier_host.STOCK_DEPS_LIST - EG_BASE))
    desc_tables = slow_tier_host.descriptor_tables_bytes(
        _stock_pairs, _stock_deps)
    assert SLOW_SRC_ENTRIES + len(desc_tables) == SLOW_AUX
    # Main table 119 in the D cave (2026-12-15): stock 109
    # verbatim + ext 10 appended.  D gap ground truth,
    # asserted from stock EG bytes: whole gap stock-zero
    # (padding after a Japanese-copy language text block,
    # before the next language offset table -- the C-cave
    # padding class), and the only aligned stock word
    # pointing into the gap is the language text-end
    # pointer at gap start itself (descriptor array
    # 0x112c2b8c; the C-cave gap start 0x10d49702 is in
    # the same array and WL used that gap).  Nothing
    # points into the table/frag area.  A mismatch fails
    # the build.
    _d_lo = slow_tier_host.D_CAVE_BASE
    _d_hi = slow_tier_host.D_CAVE_END
    assert not any(stock[_d_lo - EG_BASE:_d_hi - EG_BASE]), \
        "D cave gap not stock-zero"
    _words = struct.unpack(f"<{len(stock) // 4}I",
                           stock[:len(stock) // 4 * 4])
    assert [w for w in _words if _d_lo <= w < _d_hi] == [_d_lo], \
        "aligned stock pointers into D cave gap"
    main_tab = slow_tier_host.main_table_bytes(
        stock[slow_tier_host.STOCK_MAIN_TAB - EG_BASE:
              slow_tier_host.STOCK_MAIN_TAB - EG_BASE
              + 109 * 12])
    preset_frag = slow_tier_host.assemble_preset_frag(ks)
    check_branches(preset_frag, slow_tier_host.PRESET_FRAG,
                   "slow-preset-frag", allow_short=True)
    # E cave pair table (2026-12-15): stock-zero
    # language-text padding gap (Japanese-copy text,
    # descriptor text-end 0x111f9896 in the array at
    # 0x112c2ba0, next language offset table
    # 0x111fa18c -- same class as the D cave).  Aligned
    # stock words pointing into the gap: the text-end
    # word at gap start, plus one word inside PNG/
    # compressed data (0x10594750 -> gap+0x74, IDAT
    # region, not a pointer).  Asserted exact.
    _e_lo = slow_tier_host.E_CAVE_BASE
    _e_hi = slow_tier_host.E_CAVE_END
    assert not any(stock[_e_lo - EG_BASE:_e_hi - EG_BASE]), \
        "E cave gap not stock-zero"
    assert [(EG_BASE + 4 * i, w)
            for i, w in enumerate(_words)
            if _e_lo <= w < _e_hi] == \
        [(0x10594750, 0x111F990A), (0x112C2BA0, _e_lo)], \
        "aligned stock pointers into E cave gap"
    pair_tab = slow_tier_host.pair_table_bytes(
        stock[slow_tier_host.STOCK_PAIR_TAB - EG_BASE:
              slow_tier_host.STOCK_PAIR_TAB - EG_BASE
              + 109 * 8])
    # Derivation clamp wrapper in the D-cave tail after
    # the preset fragment + A-cave stub in the slow-code
    # tail padding (slow A code must end at the stub).
    clamp_frag = slow_tier_host.assemble_clamp_frag(ks)
    check_branches(clamp_frag, slow_tier_host.CLAMP_FRAG,
                   "slow-clamp-frag", allow_short=True)
    assert slow_tier_host.PRESET_FRAG + len(preset_frag) \
        <= slow_tier_host.CLAMP_FRAG, "preset/clamp overlap"
    clamp_stub = slow_tier_host.assemble_clamp_stub(ks)
    assert SLOW_CODE + len(slow_code) \
        <= slow_tier_host.CLAMP_STUB, \
        "slow A code grew into clamp stub padding"
    aux_code = slow_tier_host.assemble_aux(ks)
    assert SLOW_AUX + len(aux_code) <= slow_tier_host.AUX_END
    # Aux +4..+15 is nop.w x3 pad (aff30080, asserted in
    # slow_tier_host.assemble_aux), not .byte zeros, so
    # Keystone PC tracking is exact and absolute branch
    # targets need no +12 rewrite.  External targets are
    # still asserted exactly below.
    _aux_want = {slow_tier_host.GET_ENABLED, 0x10331644,
                 slow_tier_host.APEX_NOMINAL, 0x101C4794}
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    _md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    _aux_ext = {int(i.op_str[1:], 16)
                for i in _md.disasm(aux_code, SLOW_AUX)
                if i.mnemonic in ("b.w", "bl")
                and i.op_str.startswith("#")
                and not SLOW_AUX <= int(i.op_str[1:], 16)
                < SLOW_AUX + len(aux_code)}
    assert _aux_ext == _aux_want, \
        f"aux external branch targets {sorted(map(hex, _aux_ext))}"
    check_branches(aux_code, SLOW_AUX, "slow-aux",
                   allowed_bl=slow_tier_host.ALLOWED_BL["aux"]
                   | {slow_tier_host.AUX_PTP_GUARD,
                      slow_tier_host.AUX_APEX_RAT,
                      slow_tier_host.APEX_NOMINAL},
                   allow_short=True)
    exp_stub_code = slow_tier_host.assemble_exp_stub(ks)
    check_branches(exp_stub_code, diag_layout.EXP_SNAPSHOT_FRAG,
                   "slow-exp-stub",
                   allowed_bl=slow_tier_host.ALLOWED_BL
                   ["exp_stub"], allow_short=True)
    apex_code = slow_tier_host.assemble_apex(ks)
    assert SLOW_APEX_CODE + len(apex_code) \
        <= diag_layout.TRACE_FRAG_G, \
        "slow apex grew into former trace gap (C cave)"
    check_branches(apex_code, SLOW_APEX_CODE, "slow-apex",
                   allowed_bl={slow_tier_host.APEX_US,
                               slow_tier_host.APEX_NS,
                               slow_tier_host.APEX_RAT}
                   | slow_tier_host.ALLOWED_BL["apex"],
                   allow_short=True)
    assert apex_code.count(bytes.fromhex("d0e90010")) == 1, \
        "apex shared pass must replay ldrd r1,r0,[r0] (entry+6)"
    cap_code = slow_tier_host.assemble_cap(ks)
    assert SLOW_CAP_CODE + len(cap_code) <= slow_tier_host.CAP_END, \
        "capability enum code grew into grid suppress tail"
    assert slow_tier_host.CAP_END <= slow_tier_host.DISP_BASE, \
        "cap chunk overlaps slow display block"
    assert diag_layout.CAP_HEADERS_FRAG + 64 <= MULTI_BASE, \
        "retired cap headers range overlaps multi-package chunk"
    # Descriptor ground truth, asserted from stock EG bytes:
    # DSID 0x204 descriptor {dsid, 0, deps, source, compute,
    # cap}, stock source/deps headers.  A mismatch fails the
    # build (STOP, no guessed address).  PATCH_SPECS H18 then
    # statically repoints deps/source at the cave tables.
    _desc = struct.unpack_from(
        "<6I", stock, slow_tier_host.DESC_204 - EG_BASE)
    assert _desc == (0x204, 0, slow_tier_host.STOCK_DEPS_HDR,
                     slow_tier_host.STOCK_SRC_HDR,
                     slow_tier_host.CAP_CALLBACK - 0x3C,
                     slow_tier_host.CAP_CALLBACK), \
        f"DSID 0x204 descriptor mismatch: {_desc}"
    assert struct.unpack_from(
        "<2I", stock, slow_tier_host.STOCK_SRC_HDR - EG_BASE) == \
        (slow_tier_host.STOCK_SRC_COUNT,
         slow_tier_host.STOCK_SRC_ENTRIES), "0x204 source header"
    assert struct.unpack_from(
        "<2I", stock, slow_tier_host.STOCK_DEPS_HDR - EG_BASE) == \
        (46, slow_tier_host.STOCK_DEPS_LIST), "0x204 deps header"
    diag_frags = diag_host.assemble_fragments(ks)
    diag_host.check_fragments(diag_frags)
    assert all(not (lo <= a < hi) for a, _c, _n in diag_frags
               for lo, hi in diag_layout.RETIRED_RANGES), \
        "diag fragment placed in retired cap range"
    check_branches(cap_code, SLOW_CAP_CODE, "slow-cap",
                   allowed_bl=slow_tier_host.ALLOWED_BL["cap"],
                   allow_short=True)
    _disp_off = slow_tier_host.STOCK_DISP_TABLE - EG_BASE
    _stock_ptrs = list(struct.unpack_from("<67I", stock, _disp_off))
    disp_block = slow_tier_host.assemble_display(ks, _stock_ptrs)
    assert len(disp_block) == diag_layout.EXP_SNAPSHOT_FRAG - slow_tier_host.DISP_BASE
    check_branches(disp_block[slow_tier_host.DISP_WRAP
                              - slow_tier_host.DISP_BASE:],
                   slow_tier_host.DISP_WRAP, "slow-display",
                   allowed_bl=slow_tier_host.ALLOWED_BL["display"]
                   | {slow_tier_host.DISP_IDX_R5,
                      slow_tier_host.DISP_IDX_R0,
                      slow_tier_host.DISP_IDX_R4,
                      slow_tier_host.DISP_RANGE_9E94,
                      slow_tier_host.DISP_RANGE_9EBC,
                      slow_tier_host.DISP_RANGE_E546,
                      slow_tier_host.DISP_RANGE_E730},
                   allow_short=True)
    # Functional fragments in reclaimed gaps (stable_write,
    # apex_pass_tail, tier_of_tv); the DSID write-trace
    # fragments that shared these gaps are gone, gaps zero.
    slow_frags = slow_tier_host.assemble_fragments(ks)
    assert set(slow_frags) == {"stable_write", "apex_pass_tail",
                               "tier_of_tv"}, sorted(slow_frags)
    for _name, (_addr, _code) in slow_frags.items():
        check_branches(
            _code, _addr, f"slow-frag-{_name}",
            allowed_bl=slow_tier_host.ALLOWED_BL["fragments"],
            allow_short=True)
    print(f"slow tier: A {SLOW_CODE:#x} ({len(slow_code)}B) "
          f"ext_tab {SLOW_EXT_TAB:#x} desc_tables "
          f"{SLOW_SRC_ENTRIES:#x} ({len(desc_tables)}B) "
          f"aux {SLOW_AUX:#x} ({len(aux_code)}B) "
          f"exp_stub {diag_layout.EXP_SNAPSHOT_FRAG:#x} "
          f"({len(exp_stub_code)}B) cap {SLOW_CAP_CODE:#x} "
          f"({len(cap_code)}B) "
          f"apex {SLOW_APEX_CODE:#x} "
          f"({len(apex_code)}B) disp {slow_tier_host.DISP_BASE:#x} "
          f"({len(disp_block)}B) main_tab "
          f"{slow_tier_host.MAIN_TAB:#x} ({len(main_tab)}B) "
          f"preset_frag {slow_tier_host.PRESET_FRAG:#x} "
          f"({len(preset_frag)}B) clamp_frag "
          f"{slow_tier_host.CLAMP_FRAG:#x} "
          f"({len(clamp_frag)}B) pair_tab "
          f"{slow_tier_host.PAIR_TAB:#x} ({len(pair_tab)}B)")

    def _spec_patch(spec):
        addr, old, new, name = spec
        if isinstance(new, tuple):
            kind, target = new
            new = assemble(ks, f"{kind} #{target:#x}\n", addr)
        assert len(new) == len(old), (name, len(old), len(new))
        return (addr, old, new, name)

    static_patches += [
        (SLOW_CODE, bytes(len(slow_code)), slow_code,
         "slow tier host A code (build_list/enable/getter/sync/"
         "handler/ptp/preset/exif, cave)"),
        (SLOW_EXT_TAB, bytes(len(ext_tab)), ext_tab,
         "slow tier ROM table 10x4B {tv,sec} (cave)"),
        (SLOW_SRC_ENTRIES, bytes(len(desc_tables)), desc_tables,
         "slow DSID 0x204 descriptor tables: source 119 pairs "
         "ext-first + deps 47 (cave, former main-table area)"),
        (SLOW_AUX, bytes(len(aux_code)), aux_code,
         "slow aux: PTP guard + apex rat (A cave)"),
        (slow_tier_host.MAIN_TAB, bytes(len(main_tab)), main_tab,
         "slow main table 119x12B stock109+ext10 (D cave "
         "language-text padding gap)"),
        (slow_tier_host.PRESET_FRAG, bytes(len(preset_frag)),
         preset_frag,
         "slow preset_wrap body RAM-Tv tier + scaled -120 "
         "pair rewrite (D cave)"),
        (slow_tier_host.CLAMP_FRAG, bytes(len(clamp_frag)),
         clamp_frag,
         "slow derivation clamp wrapper bound -960 -> "
         "ext Tv192 (D cave tail)"),
        (slow_tier_host.CLAMP_STUB, bytes(len(clamp_stub)),
         clamp_stub,
         "slow derivation clamp A-cave stub -> D cave "
         "(slow-code tail padding)"),
        (slow_tier_host.PAIR_TAB, bytes(len(pair_tab)),
         pair_tab,
         "slow Tv->code pair table 119x8B stock109+ext10 "
         "(E cave language-text padding gap)"),
        (diag_layout.EXP_SNAPSHOT_FRAG,
         bytes(len(exp_stub_code)), exp_stub_code,
         "slow exp-event stub -> sound_exp_event (B cave)"),
        (SLOW_APEX_CODE, bytes(len(apex_code)), apex_code,
         "slow apex nominal us/ns/rat hooks (C cave)"),
        (SLOW_CAP_CODE, bytes(len(cap_code)), cap_code,
         "slow capability enum ext-filter wrapper "
         "(B cave gap; pass on, skip ext pairs off/ctx)"),
        (slow_tier_host.DISP_BASE,
         bytes(slow_tier_host.DISP_WRAP_END
               - slow_tier_host.DISP_BASE),
         disp_block[:slow_tier_host.DISP_WRAP_END
                    - slow_tier_host.DISP_BASE],
         "slow display table 77 + strings + index/range "
         "wrappers (B cave)"),
    ] + [(addr, bytes(len(code)), code,
          f"slow fragment: {name} (reclaimed gap)")
         for name, (addr, code) in slow_frags.items()
    ] + [(addr, bytes(len(code)), code,
          f"diag fragment: {name} (stock-zero cave gap)")
         for addr, code, name in diag_frags
    ] + [_spec_patch(sp) for sp in slow_tier_host.PATCH_SPECS]

    # Menu host in B cave (menu_host.py): executes in place, state +
    # menu tables in one malloc RAM block at finalize time.
    host_code, host_tail = menu_host.assemble_host(ks)
    host_frags = menu_host.assemble_fragments(
        ks, menu_host.LABEL_ADDRS)
    menu_host.check_host_branches(host_code, host_tail, host_frags)
    symbols["menu_choice_open"] = \
        menu_host.LABEL_ADDRS["menu_choice_open"]
    print(f"menu host: {menu_host.HOST_BASE:#x}.."
          f"{menu_host.HOST_BASE + len(host_code):#x} "
          f"({len(host_code)}B main + {len(host_tail)}B subpage "
          f"tail at {menu_host.SUB_BASE:#x})")
    getter_hook, _ = ks.asm(
        f"b.w #{menu_host.PAGE_GETTER_HOOK:#x}", addr=0x103FF942)
    getter_hook = bytes(getter_hook) + bytes.fromhex("00bf00bf")
    assert len(getter_hook) == 8
    static_patches += [
        (0x103FF942, bytes.fromhex("072802464ff00000"), getter_hook,
         "page getter hook -> host subpage obj for (type 2, id 955), "
         "stock replay otherwise"),
        (menu_host.HOST_BASE, bytes(len(host_code)), host_code,
         "menu host (register/finalize/cb0/binder/row stubs, "
         "B cave stock-zero)"),
        (menu_host.SUB_BASE, bytes(len(host_tail)), host_tail,
         "menu host subpage tail (register_sub/view switch/"
         "fix_events, B cave free tail after sound host)"),
    ] + [
        (addr, bytes(len(code)), code,
         f"menu host cave fragment: {name} (stock-zero)")
        for addr, code, name in host_frags
    ]
    _sgl = [c for a, c, _n in host_frags
            if a == menu_host.SUB_GROUP_LOAD]
    assert len(_sgl) == 1 and menu_host.SUB_GROUP_LOAD \
        + len(_sgl[0]) <= 0x10D328F4, "sub_group_load B cave"
    assert menu_host.HOST_STATE_SIZE >= menu_host.SUB_META_OFF + 24
    assert menu_host.HOST_STATE_SIZE >= menu_host.SUB_OBJ_OFF + 44
    assert menu_host.SUB_DESC_OFF + menu_host.MAX_SUB_ROWS \
        * menu_host.DESC_SIZE <= menu_host.SUB_OBJ_OFF
    assert menu_host.TAB_EVENTS_OFF + 100 * 16 <= menu_host.OWN_META_OFF
    # MAX_ROWS=10 layout (2026-12-15): desc/tab/controls/dispatch/
    # events/geo/groups pairwise disjoint, all inside the block
    _lay = [(64, 64 + 10 * 32), (menu_host.TAB_CONTROLS_OFF,
             menu_host.TAB_EVENTS_OFF + 100 * 16),
            (menu_host.OWN_META_OFF, menu_host.OWN_LAYOUT_OFF + 96),
            (menu_host.OWN_CONTROLS_OFF,
             menu_host.OWN_DISPATCH_OFF + 10 * 4),
            (menu_host.OWN_EVENTS_OFF,
             menu_host.OWN_EVENTS_OFF + 10 * 256),
            (menu_host.GEO_BOX_OFF, menu_host.GEO_VALUE_OFF + 8 * 8),
            (menu_host.GROUP_DESC_OFF,
             menu_host.GROUP_CNT_OFF
             + menu_host.MAX_SUB_GROUPS * 4)]
    for _a, _b in _lay:
        assert _a < _b <= menu_host.HOST_STATE_SIZE, (_a, _b)
    for (_a1, _b1), (_a2, _b2) in zip(sorted(_lay), sorted(_lay)[1:]):
        assert _b1 <= _a2, ((_a1, _b1), (_a2, _b2))
    assert menu_host.GROUP_CNT_OFF + menu_host.MAX_SUB_GROUPS * 4 \
        == menu_host.HOST_STATE_SIZE
    assert menu_host.GROUP_DESC_OFF + menu_host.MAX_SUB_GROUPS \
        * menu_host.GROUP_STRIDE == menu_host.GROUP_CNT_OFF
    assert len(set(menu_host.LABEL_SLOTS + menu_host.VALUE_SLOTS)) == 20
    assert not ({290, 297} & set(menu_host.LABEL_SLOTS
                                 + menu_host.VALUE_SLOTS))
    assert menu_host.HOST_RES[1][1] <= min(
        menu_host.LABEL_SLOTS + menu_host.VALUE_SLOTS)
    assert menu_host.HOST_RES[2][2] >= menu_host.ROW_ID_BASE + 9
    assert toplcd_host.TOP_STATE_OFF + toplcd_host.STATE_SIZE \
        <= menu_host.HOST_STATE_SIZE
    assert toplcd_host.OWN_META_OFF == menu_host.OWN_META_OFF
    assert toplcd_host.HOST_MAGIC == menu_host.STATE_MAGIC
    assert menu_host.HOST_BASE + len(host_code) <= toplcd_host.TOP_BASE, \
        "menu host grew into toplcd host"
    top_code = toplcd_host.assemble_host(ks)
    toplcd_host.check_host_branches(top_code)
    print(f"toplcd host: {toplcd_host.TOP_BASE:#x}.."
          f"{toplcd_host.TOP_BASE + len(top_code):#x} "
          f"({len(top_code)}B of "
          f"{toplcd_host.TOP_END - toplcd_host.TOP_BASE}B B cave tail)")
    static_patches += [
        (toplcd_host.TOP_BASE, bytes(len(top_code)), top_code,
         "toplcd host (acquire/release/set_digits/refresh/"
         "exp_register + build/exp/safety wrappers, B cave)"),
        (toplcd_host.BUILD_HOOK,
         toplcd_host.HOOK_OLD[toplcd_host.BUILD_HOOK],
         assemble(ks, f"b.w #{toplcd_host.BUILD_WRAP:#x}\n",
                  toplcd_host.BUILD_HOOK),
         "toplcd shutter-field build hook 0x1053b092"),
        (toplcd_host.EXP_START_HOOK,
         toplcd_host.HOOK_OLD[toplcd_host.EXP_START_HOOK],
         assemble(ks, f"bl #{toplcd_host.EXP_START_WRAP:#x}\n",
                  toplcd_host.EXP_START_HOOK),
         "toplcd exposure-start hook 0x1017b626 (busy set)"),
        (toplcd_host.EXP_END_HOOK,
         toplcd_host.HOOK_OLD[toplcd_host.EXP_END_HOOK],
         assemble(ks, f"bl #{toplcd_host.EXP_END_WRAP:#x}\n",
                  toplcd_host.EXP_END_HOOK),
         "toplcd exposure-end hook 0x1017b69a (busy clear)"),
        (toplcd_host.SAFETY_HOOK,
         toplcd_host.HOOK_OLD[toplcd_host.SAFETY_HOOK],
         assemble(ks, f"bl #{toplcd_host.SAFETY_WRAP:#x}\n",
                  toplcd_host.SAFETY_HOOK),
         "toplcd safety hook 0x100f50d2 (state apply)"),
        (toplcd_host.SAFETY2_HOOK,
         toplcd_host.HOOK_OLD[toplcd_host.SAFETY2_HOOK],
         assemble(ks, f"bl #{toplcd_host.SAFETY2_WRAP:#x}\n",
                  toplcd_host.SAFETY2_HOOK),
         "toplcd safety2 hook 0x100f511a (state apply field 2)"),
        (toplcd_host.CONSUMER_HOOK,
         toplcd_host.HOOK_OLD[toplcd_host.CONSUMER_HOOK],
         assemble(ks, f"b.w #{toplcd_host.CONSUMER_WRAP:#x}\n",
                  toplcd_host.CONSUMER_HOOK),
         "toplcd display-task consumer hook 0x1042d53a"),
    ]

    # Slow boundary clamp + multistep guard in B cave
    # (slow_dial_host.py): stock stepping itself is NOT hooked
    # (entry restored to stock); H4 boundary cmp + H5 multistep
    # bl + step-fn DSID batch shoulder-notify wrap only.
    assert toplcd_host.TOP_BASE + len(top_code) <= 0x10D3185E, \
        "toplcd host grew into grid dispatch fragment"
    _tl_labels = toplcd_host.label_addrs(ks)
    assert _tl_labels["tl_state_get"] == \
        slow_dial_host.TL_STATE_GET, \
        "toplcd tl_state_get moved; update slow_dial_host"
    assert _tl_labels["tl_flush"] == slow_dial_host.TL_FLUSH, \
        "toplcd tl_flush moved; update slow_dial_host"
    assert _tl_labels["tl_block"] == toplcd_host.BLOCK, \
        "toplcd tl_block moved; grid_set contract"
    dial_code = slow_dial_host.assemble_host(ks)
    assert slow_dial_host.BASE + len(dial_code) \
        <= grid_host.FRAME_STUB, \
        f"slow boundary host too big: {len(dial_code)}"
    check_branches(dial_code, slow_dial_host.BASE, "slow-boundary",
                   allowed_bl=slow_dial_host.ALLOWED_BL
                   | {slow_dial_host.BOUNDARY,
                      slow_dial_host.MULTISTEP},
                   allow_short=True)
    batch_code = slow_dial_host.assemble_batch_wrap(ks)
    assert slow_dial_host.BATCH_WRAP == \
        diag_layout.BATCH_WRAP_FRAG
    check_branches(batch_code, slow_dial_host.BATCH_WRAP,
                   "slow-batch-notify",
                   allowed_bl=slow_dial_host.BATCH_ALLOWED_BL,
                   allow_short=True)
    print(f"slow boundary host: {slow_dial_host.BASE:#x}.."
          f"{slow_dial_host.BASE + len(dial_code):#x} "
          f"({len(dial_code)}B); batch notify wrap "
          f"{slow_dial_host.BATCH_WRAP:#x} ({len(batch_code)}B)")
    static_patches += [
        (slow_dial_host.BASE, bytes(len(dial_code)), dial_code,
         "slow boundary clamp + multistep guard (B cave)"),
        (slow_dial_host.BATCH_WRAP, bytes(len(batch_code)),
         batch_code,
         "slow step DSID batch shoulder-notify wrap (B cave)"),
    ] + [_spec_patch(sp) for sp in slow_dial_host.PATCH_SPECS]

    # Tab chip icon block in B cave free tail (tab_icon_host.py):
    # group/strip table copies + own image table + lookup stub +
    # chip/strip PNGs; hook image_lookup, repoint 3 literals.
    icon_block, icon_info = tab_icon_host.build_block(bytes(stock), ks)
    check_branches(icon_block[tab_icon_host.STUB_OFF:
                              tab_icon_host.STUB_OFF
                              + icon_info["stub_bytes"]],
                   tab_icon_host.STUB, "tab-icon-lookup",
                   allowed_bl=tab_icon_host.ALLOWED_BL)
    print(f"tab icon block: {tab_icon_host.BASE:#x}.."
          f"{icon_info['end']:#x} ({len(icon_block)}B of "
          f"{tab_icon_host.END - tab_icon_host.BASE}B B cave tail, "
          f"PNGs {icon_info['png_bytes']})")
    static_patches += [
        (tab_icon_host.BASE, bytes(len(icon_block)), icon_block,
         "tab chip icon block (group/strip copies, image table, "
         "lookup stub, chip+strip PNGs, B cave tail)"),
        (tab_icon_host.LOOKUP_HOOK, tab_icon_host.LOOKUP_OLD[:4],
         assemble(ks, f"b.w #{tab_icon_host.STUB:#x}\n",
                  tab_icon_host.LOOKUP_HOOK),
         "tab chip icon image_lookup hook 0x104bfefe"),
        (0x10406B28, struct.pack("<I", tab_icon_host.GROUP_TABLE_ROM),
         struct.pack("<I", tab_icon_host.GROUP_COPY),
         "tab icon group table literal (row build) -> copy"),
        (0x10407478, struct.pack("<I", tab_icon_host.GROUP_TABLE_ROM),
         struct.pack("<I", tab_icon_host.GROUP_COPY),
         "tab icon group table literal (refresh) -> copy"),
        (0x10405E84, struct.pack("<I", tab_icon_host.STRIP_TABLE_ROM),
         struct.pack("<I", tab_icon_host.STRIP_COPY),
         "tab icon strip table literal -> copy"),
    ]

    # Audio host C cave (sound_host.py): consumer task, pending
    # flag + signal from exposure hook, full open in consumer,
    # burst truncate+replay, no delay/retry.
    assert icon_info["end"] <= grid_host.CROP_STUB, \
        "tab icon block grew into grid crop stub"
    assert toplcd_host.SOUND_EXP_EVENT == sound_host.EXP_EVENT
    assert slow_tier_host.SOUND_EXP_EVENT == sound_host.EXP_EVENT
    assert toplcd_host.TOP_STATE_OFF + toplcd_host.STATE_SIZE \
        <= menu_host.SUB_DESC_OFF
    # sound state 72B at block+8200, after slow list (ends 8136)
    assert 8136 <= sound_host.STATE_OFF
    assert sound_host.STATE_OFF + sound_host.STATE_SIZE \
        <= menu_host.HOST_STATE_SIZE
    snd_code = sound_host.assemble_host(ks)
    # Sound host lives in the C cave (2026-12-14, after apex +
    # sub_group_load); last word of the cave is reserved.
    assert sound_host.BASE + len(snd_code) <= C_CAVE_END - 4, \
        "sound host grew past C cave"
    sound_host.check_host_branches(snd_code)
    print(f"sound host: {sound_host.BASE:#x}.."
          f"{sound_host.BASE + len(snd_code):#x} "
          f"({len(snd_code)}B of "
          f"{sound_host.END - sound_host.BASE}B B cave tail)")
    static_patches += [
        (sound_host.BASE, bytes(len(snd_code)), snd_code,
         "sound host (stage/trigger/stop/state/exp_event, "
         "consumer task full open, C cave)"),
    ]

    # Shutter-sound common-callback trigger (2026-12-15,
    # sound_trig_host.py): wrapper in the D-cave tail after
    # the clamp fragment; hooks cover blx r2 + ldr r0,ctx
    # (4B whole insns) in all three exposure-sequence
    # variants.  Clean release: dispatcher entry counter
    # (be70) and alias diag counters removed, dispatcher
    # site stock, alias padding stays zero (asserted below).
    trig_code, trig_entries = sound_trig_host.assemble(ks)
    sound_trig_host.check_branches(trig_code)
    assert slow_tier_host.CLAMP_FRAG + len(clamp_frag) \
        <= sound_trig_host.FRAG, "clamp/trig overlap"
    print(f"sound trigger: {sound_trig_host.FRAG:#x}.."
          f"{sound_trig_host.FRAG + len(trig_code):#x} "
          f"({len(trig_code)}B, D cave tail)")
    static_patches += [
        (sound_trig_host.FRAG, bytes(len(trig_code)), trig_code,
         "sound common-callback trigger wrapper (D cave tail)"),
    ] + [
        (site, old,
         assemble(ks, f"bl #{trig_entries[var]:#x}\n", site),
         f"sound trigger hook variant {var} {site:#x} "
         "(blx r2 callback + ldr r0,ctx -> bl wrapper)")
        for site, (var, old) in sorted(sound_trig_host.HOOKS.items())
    ]

    # Grid host (2026-12-14, grid_host.py): hook dispatch + grid_set
    # API in cave gaps; descriptor/crop logic in GRID.PATCH.
    grid_frags = grid_host.assemble_fragments(ks)
    grid_host.check_branches(grid_frags)
    print(f"grid host: {sum(len(c) for _a, c, _n in grid_frags)}B "
          f"in {len(grid_frags)} cave fragments, "
          f"grid_set {grid_host.GRID_SET:#x}")
    static_patches += [
        (addr, bytes(len(code)), code,
         f"grid host fragment: {name} (stock-zero)")
        for addr, code, name in grid_frags
    ]
    grid_hook_patches = grid_host.hook_patches(ks)
    static_patches += grid_hook_patches
    grid_xmp_hook_code = next(
        patch[2] for patch in grid_hook_patches
        if patch[0] == grid_host.XMP_HOOK)

    # HUD host (Z7II arch 2026-12-17, hud_host.py): publish-
    # only producer + commit/traverse dispatch in the F cave
    # (language-text padding gap, D/E class); packages call
    # hud_show/update/clear, no HUD package, no timer.
    _f_lo, _f_hi = hud_host.F_CAVE_BASE, hud_host.F_CAVE_END
    assert not any(stock[_f_lo - EG_BASE:_f_hi - EG_BASE]), \
        "F cave gap not stock-zero"
    assert [(EG_BASE + 4 * i, w)
            for i, w in enumerate(_words)
            if _f_lo <= w < _f_hi] == \
        [(0x10597AE8, 0x111E2907), (0x105A0D18, 0x111E290B),
         (0x112C2A80, _f_hi - 4), (0x112C2B9C, _f_lo)], \
        "aligned stock pointers into F cave gap"
    hud_code = hud_host.assemble(ks)
    hud_host.check_branches(hud_code)
    print(f"hud host: {hud_host.BASE:#x}.."
          f"{hud_host.BASE + len(hud_code):#x} "
          f"({len(hud_code)}B, F cave) show {hud_host.SHOW:#x}")
    hud_hook_patches = hud_host.hook_patches(ks)
    hud_frag = hud_host.assemble_frag(ks)
    hud_host.check_frag_branches(hud_frag)
    assert hud_host.EXPIRE_FRAG_END == input_host.SHUTTER_WRAP
    assert sound_trig_host.FRAG + len(trig_code) \
        <= hud_host.EXPIRE_FRAG, "trig/hud-expire overlap"
    print(f"hud expire frag: {hud_host.EXPIRE_FRAG:#x}.."
          f"{hud_host.EXPIRE_FRAG + len(hud_frag):#x} "
          f"({len(hud_frag)}B, D cave gap)")
    # HUD repair fragment (2026-12-17): attachment recheck +
    # rendered-language identity in the E-cave tail (1335B
    # stock-zero after the pair table; resident + forbidden
    # span already cover the whole E gap).
    hud_repair = hud_host.assemble_repair_frag(ks)
    hud_host.check_repair_branches(hud_repair)
    assert hud_host.REPAIR_FRAG_END == _e_hi
    assert slow_tier_host.PAIR_TAB + len(pair_tab) \
        <= hud_host.REPAIR_FRAG, "pair/hud-repair overlap"
    print(f"hud repair frag: {hud_host.REPAIR_FRAG:#x}.."
          f"{hud_host.REPAIR_FRAG + len(hud_repair):#x} "
          f"({len(hud_repair)}B, E cave tail)")
    static_patches += [
        (hud_host.BASE, bytes(len(hud_code)), hud_code,
         "hud host publish API + commit/traverse dispatch "
         "(F cave language-text padding gap; slot 264)"),
        (hud_host.EXPIRE_FRAG, bytes(len(hud_frag)), hud_frag,
         "hud expiry wake fragment (D-cave gap; one-shot "
         "timer 0x1a, generation-guarded GuiWcEv1 bit2 "
         "post only)"),
        (hud_host.REPAIR_FRAG, bytes(len(hud_repair)), hud_repair,
         "hud repair fragment (E-cave tail; per-render "
         "0x240c find + three-root re-attach, rendered-"
         "language identity S_LANG)"),
    ] + hud_hook_patches

    # G cave: stock-zero language-text padding gap (D/E/F
    # class, identical text tail, descriptor words at gap
    # start and next-table-4 in the same array).  The other
    # aligned words pointing in are two PNG IDAT coincidences,
    # one Wi-Fi blob word and one monotonic u16-pair table
    # word.  Asserted exact.  Already inside the
    # edit-forbidden span; resident gains the whole gap.
    # The live-view grey-frame host lived here until
    # 2026-12-20; it moved into the AF package (its sole
    # consumer, packages/af/af_lv.c.inc, same ABI and
    # validation chain), so the cave before the lamp host
    # is zero again and no lv API remains in firmware.
    _g_lo, _g_hi = 0x11210C76, 0x11211570
    assert not any(stock[_g_lo - EG_BASE:_g_hi - EG_BASE]), \
        "G cave gap not stock-zero"
    assert [(EG_BASE + 4 * i, w)
            for i, w in enumerate(_words)
            if _g_lo <= w < _g_hi] == \
        [(0x105948C8, 0x11211509), (0x105D7B74, 0x11211547),
         (0x112C2A88, _g_hi - 4), (0x112C2BA4, _g_lo),
         (0x11C94A20, 0x11211481), (0x11E42068, 0x112110EF)], \
        "aligned stock pointers into G cave gap"
    # Access-lamp host (2026-12-19, lamp_host.py): one hook on
    # the stock light-on entry 0x101e5352, body in the G-cave
    # tail, long-jump stub in the B-cave
    # event-wrap/stable_write margin (hook site is past b.w
    # range of the G cave).  On/no package/no block = stock
    # replay; off = return 0 (stock always returns 0);
    # firmware-update blink wrapper passed through by LR.
    # The aligned coincidence word 0x11211481 (Wi-Fi blob,
    # asserted in the G-cave pointer list above) lands inside
    # this body, as 0x112110ef already does inside the lv host.
    lamp_code = lamp_host.assemble(ks)
    lamp_stub = lamp_host.assemble_stub(ks)
    lamp_hook_code = lamp_host.hook_patch(ks)
    assert input_host.EVENT_WRAP + len(event_code) <= lamp_host.STUB
    assert lamp_host.STUB + len(lamp_stub) \
        <= input_host.EVENT_WRAP_END, "lamp stub past B margin"
    print(f"lamp host: {lamp_host.BASE:#x}.."
          f"{lamp_host.BASE + len(lamp_code):#x} "
          f"({len(lamp_code)}B, G cave tail) set {lamp_host.SET:#x} "
          f"stub {lamp_host.STUB:#x} hook {lamp_host.HOOK:#x}")
    static_patches += [
        (lamp_host.BASE, bytes(len(lamp_code)), lamp_code,
         "access-lamp host setter + light-on wrapper (G cave "
         "tail; no timer, stock without a consumer)"),
        (lamp_host.STUB, bytes(len(lamp_stub)), lamp_stub,
         "access-lamp long-jump stub (B cave event-wrap margin; "
         "G cave is past b.w range of the hook)"),
        (lamp_host.HOOK, lamp_host.HOOK_OLD, lamp_hook_code,
         "access-lamp light-on hook b.w -> lamp stub (off = "
         "return 0, else replay movs/mov, resume +4; update "
         "blink passed by LR)"),
    ]

    # Wide-area AF (L) host (2026-12-20, wide_af_host.py):
    # sixteen mid-function contact points, one dispatch core,
    # one setter; detection logic in the registering package.
    # Photo only: the video window-size site stays stock bytes
    # (asserted) and the core gates on the photo/video byte.
    # H cave: stock-zero language-text padding gap between D
    # and F (same Japanese text tail, same 2,298B, descriptor
    # words at gap start and gap end-4 in the same arrays as
    # D-G).  The other two aligned words pointing in are PNG
    # IDAT coincidences (0x111cb1c0 lands inside the body, as
    # in the G cave).  Asserted exact.  Resident gains the
    # whole gap plus the sixteen hook windows; the C-cave
    # veneers are inside the C cave already.
    _h_lo, _h_hi = wide_af_host.H_CAVE_BASE, wide_af_host.H_CAVE_END
    assert not any(stock[_h_lo - EG_BASE:_h_hi - EG_BASE]), \
        "H cave gap not stock-zero"
    assert [(EG_BASE + 4 * i, w)
            for i, w in enumerate(_words)
            if _h_lo <= w < _h_hi] == \
        [(0x10AC0598, 0x111CB1C0), (0x10B14694, 0x111CB0D9),
         (0x112C2A7C, _h_hi - 4), (0x112C2B98, _h_lo)], \
        "aligned stock pointers into H cave gap"
    assert bytes(stock[wide_af_host.VIDEO_SITE - EG_BASE:
                       wide_af_host.VIDEO_SITE - EG_BASE + 4]) \
        == wide_af_host.VIDEO_OLD, "video window site stock bytes"
    wide_code, wide_stubs = wide_af_host.assemble(ks)
    assert wide_af_host.BASE + len(wide_code) <= SCAN_FRAG, \
        "wide-af host reaches the H-cave scan fragment"
    wide_veneer_code, wide_veneer_addrs = \
        wide_af_host.veneers(ks, wide_stubs)
    wide_hook_codes = wide_af_host.hook_patches(
        ks, wide_stubs, wide_veneer_addrs)
    print(f"wide-af host: {wide_af_host.BASE:#x}.."
          f"{wide_af_host.BASE + len(wide_code):#x} "
          f"({len(wide_code)}B, H cave, "
          f"{SCAN_FRAG - wide_af_host.BASE - len(wide_code)}B "
          f"before scan, {wide_af_host.END - SCAN_FRAG - len(scan_code)}B "
          f"free after it) set {wide_af_host.SET:#x} veneers "
          f"{wide_af_host.VENEER:#x}+{len(wide_veneer_code)}")
    static_patches += [
        (wide_af_host.BASE, bytes(len(wide_code)), wide_code,
         "wide-area AF (L) host dispatch core + setter + "
         "sixteen stubs with stock replays (H cave language-"
         "text padding gap; photo only, stock without a "
         "consumer)"),
        (wide_af_host.VENEER, bytes(len(wide_veneer_code)),
         wide_veneer_code,
         "wide-area AF (L) CV literal veneers (C cave "
         "fragment; H cave is past b.w range of the CV sites)"),
    ] + [
        (site, wide_af_host.HOOK_OLD[site], wide_hook_codes[site],
         f"wide-area AF (L) {name} hook -> H-cave stub "
         f"(adapter tail jump or stock replay; video, no "
         f"package and switched off are stock)")
        for name, site, _w, _h, _sh in wide_af_host.SITES
    ]

    # Input host (2026-12-16): publish/arbitration code in the
    # A-cave gap below collect, setter hook static (was JOY
    # EDITS).  Table tail EG bytes stay zero (alias RAM).
    static_patches += [
        (input_host.BASE, bytes(len(input_code)), input_code,
         "input host register/publish/call-slot (A cave gap; "
         "handler table alias RAM at gap tail)"),
        (input_host.HOOK, input_host.HOOK_OLD, input_hook_code,
         "input-report setter hook -> input_publish "
         "(handlers may edit live report before stock "
         "pending/edge resume 0x101b63f8)"),
        (input_host.SHUTTER_WRAP, bytes(len(shutter_code)),
         shutter_code,
         "shutter-event eat wrapper (D cave tail; slot 1 "
         "handler(ctx, NULL, state) -> eaten)"),
        (input_host.SHUTTER_HOOK, input_host.SHUTTER_HOOK_OLD,
         shutter_hook_code,
         "full-press publisher hook -> shutter_wrap "
         "(eaten publishes nothing; else stock publish "
         "0x1005f7fc cb 0x1020484f)"),
        (input_host.PAIR_WRAP, bytes(len(pair_code)),
         pair_code,
         "v18 pair-dispatch eat wrapper + ask (B cave "
         "exp-stub tail gap; full pair word0==0x200, "
         "slot 1 handler(ctx, src=1, state))"),
        (input_host.PAIR_DOWN_HOOK,
         input_host.PAIR_DOWN_OLD, pair_down_hook,
         "v18 pair down hook b.w -> pair_down "
         "(replay push/movs, resume 0x10062026)"),
        (input_host.PAIR_UP_HOOK, input_host.PAIR_UP_OLD,
         pair_up_hook,
         "v18 pair up hook b.w -> pair_up "
         "(replay ldr/cbz, direct 0x10061768 or "
         "publish 0x10062076)"),
        (input_host.EVENT_WRAP, bytes(len(event_code)),
         event_code,
         "v18 event-bus eat wrapper (B cave retired EXIF "
         "tables area; event 0x17 id 0x200 / 0x19, "
         "slot 1 handler(ctx, src=2, state))"),
        (input_host.EVENT_HOOK, input_host.EVENT_OLD,
         event_hook,
         "v18 event bus hook b.w -> event_wrap "
         "(replay push.w, resume 0x100629c6)"),
        (input_host.CAP_WRAP, bytes(len(capgate_code)),
         capgate_code,
         "v19 capture-request gate wrapper (B cave "
         "pair-gap tail; slot 1 handler(ctx, src=4, "
         "state=1), eaten = return 30)"),
        (input_host.CAP_HOOK, input_host.CAP_HOOK_OLD,
         cap_hook,
         "v19 capture request hook b.w -> cap_wrap "
         "(replay push.w, resume 0x101eedb8)"),
    ]

    # Video feature dropped by user 2026-12-15: the 60-min
    # record-limit table patch is gone (stock 24 x 1799000 =
    # 29:59 stays byte-identical, asserted below) and the
    # diag4 video-diagnostic hooks/code are removed -- the
    # six hook sites (movie dispatcher entry/exit, CapS
    # poster/drain/join/slot3) keep their stock bytes, the
    # E/D cave tails and B-cave stub slots stay stock-zero
    # (asserted below), and SOUND.LOG no longer exports
    # vd_* fields.  Power-pop diag counters/export are
    # likewise removed in the clean release.
    assert icon_info["end"] <= menu_host.HOST_END, \
        "tab icon block grew past B cave"

    # Static patches: assert stock originals, no overlap with loader
    # chunks / strings / resident word / each other, then write.
    occupied = [(a, a + len(c), l) for a, c, l in placed] + [
        (STRINGS, STRINGS + len(strings), "strings"),
        (RESIDENT_WORD, RESIDENT_WORD + 4, "resident word"),
        (HOOK, HOOK + 4, "loader hook")]
    for addr, expected, replacement, name in static_patches:
        for a1, e1, _r1, n1 in static_patches:
            if (a1, n1) == (addr, name):
                continue
            assert addr + len(replacement) <= a1 or \
                addr >= a1 + len(e1), \
                f"static patch {name} @{addr:#x} overlaps static " \
                f"patch {n1} @{a1:#x}"
        for a1, a2, label in occupied:
            if addr + len(replacement) <= a1 or addr >= a2:
                continue
            # Menu-host fragments sit in zero gaps inside placed
            # loader chunks; allow only if the target is still zero.
            assert not any(img[addr - EG_BASE:
                               addr - EG_BASE + len(replacement)]), \
                f"static patch {name} @{addr:#x} overlaps {label} " \
                f"{a1:#x}..{a2:#x}"
        off = addr - EG_BASE
        assert bytes(stock[off:off + len(expected)]) == expected, \
            f"static patch {name} @{addr:#x}: stock bytes " \
            f"{bytes(stock[off:off + len(expected)]).hex()} != " \
            f"expected {expected.hex()}"
        assert len(expected) == len(replacement)
        img[off:off + len(replacement)] = replacement
        print(f"static patch {name}: {addr:#x} "
              f"{expected.hex()} -> {replacement.hex()}")

    # Alias ledger (ALIAS_WINDOWS above): an alias window and
    # its EG VA are the same physical bytes, so the EG image
    # must claim nothing there.  This is the assert whose
    # absence let the v18 event wrapper sit on the slow
    # stable window for three days -- every other check
    # compared EG VAs with EG VAs, and Unicorn mapped the
    # alias as separate RAM, so all tests were green.
    _claimed = list(occupied) + [
        (a, a + len(r), n) for a, _e, r, n in static_patches]
    _windows = []
    for _name, _alias, _size, _writer in ALIAS_WINDOWS:
        _lo = diag_layout.alias_eg(_alias)
        _hi = _lo + _size
        assert _hi <= diag_layout.SHADOW_VA_END, _name
        for _a1, _a2, _label in _claimed + _windows:
            assert _hi <= _a1 or _lo >= _a2, \
                f"alias window {_name} {_alias:#x} = EG " \
                f"{_lo:#x}..{_hi:#x} overlaps {_label} " \
                f"{_a1:#x}..{_a2:#x}"
        assert not any(stock[_lo - EG_BASE:_hi - EG_BASE]), \
            f"alias window {_name} not stock-zero"
        assert not any(img[_lo - EG_BASE:_hi - EG_BASE]), \
            f"alias window {_name} nonzero in built image"
        assert any(_f1 <= _lo and _hi <= _f2
                   for _f1, _f2 in EDIT_FORBIDDEN_RANGES), \
            f"alias window {_name} outside EDITS forbidden " \
            "spans (a package could patch it)"
        _windows.append((_lo, _hi, f"alias window {_name}"))
        print(f"alias window {_name}: {_alias:#x} = EG "
              f"{_lo:#x}..{_hi:#x} zero, unclaimed "
              f"(writer: {_writer})")
    # Retired cap-headers range == stable alias backing:
    # image bytes zero (ledger above), wrapper elsewhere.
    for lo, hi in diag_layout.RETIRED_RANGES:
        assert (lo, hi) == (diag_layout.STABLE_ALIAS_EG,
                            diag_layout.STABLE_ALIAS_EG
                            + diag_layout.STABLE_ALIAS_SIZE)
        assert not any(img[lo - EG_BASE:hi - EG_BASE]), \
            f"stable alias backing {lo:#x}..{hi:#x} not zero"
    assert bytes(img[input_host.EVENT_WRAP - EG_BASE:
                     input_host.EVENT_WRAP - EG_BASE
                     + len(event_code)]) == event_code, \
        "event wrap byte-exact (B cave)"
    # Lamp stub is the one tenant of the event-wrap margin;
    # everything around it to stable_write stays zero.
    assert bytes(img[lamp_host.STUB - EG_BASE:
                     lamp_host.STUB - EG_BASE
                     + len(lamp_stub)]) == lamp_stub, \
        "lamp stub byte-exact (B cave margin)"
    assert not any(img[input_host.EVENT_WRAP + len(event_code)
                       - EG_BASE:lamp_host.STUB - EG_BASE]), \
        "B cave event wrap/lamp stub margin zero"
    assert not any(img[lamp_host.STUB + len(lamp_stub) - EG_BASE:
                       input_host.EVENT_WRAP_END - EG_BASE]), \
        "B cave lamp stub tail to stable_write zero"
    assert bytes(img[lamp_host.BASE - EG_BASE:
                     lamp_host.BASE - EG_BASE
                     + len(lamp_code)]) == lamp_code, \
        "G-cave lamp host byte-exact"
    assert not any(img[_g_lo - EG_BASE:lamp_host.BASE - EG_BASE]), \
        "G cave before lamp host zero (lv host moved to AF)"
    assert not any(img[lamp_host.BASE + len(lamp_code) - EG_BASE:
                       _g_hi - EG_BASE]), \
        "G cave tail after lamp host zero (last word included)"
    # Extinguish and AF-assist entries stay stock bytes.
    for _a in (lamp_host.EXTINGUISH,) + lamp_host.AF_ASSIST:
        assert bytes(img[_a - EG_BASE:_a - EG_BASE + 8]) == \
            bytes(stock[_a - EG_BASE:_a - EG_BASE + 8]), \
            f"lamp neighbour {_a:#x} stock bytes"
    assert bytes(img[input_host.PAIR_WRAP - EG_BASE:
                     input_host.PAIR_WRAP - EG_BASE
                     + len(pair_code)]) == pair_code, \
        "pair wrap byte-exact"
    assert not any(img[input_host.PAIR_WRAP + len(pair_code)
                       - EG_BASE:
                       input_host.CAP_WRAP - EG_BASE]), \
        "B cave pair/cap margin zero"
    assert bytes(img[input_host.CAP_WRAP - EG_BASE:
                     input_host.CAP_WRAP - EG_BASE
                     + len(capgate_code)]) == capgate_code, \
        "cap wrap byte-exact"
    assert not any(img[input_host.CAP_WRAP + len(capgate_code)
                       - EG_BASE:
                       input_host.PAIR_WRAP_END - EG_BASE]), \
        "B cave cap wrap tail zero"
    # Descriptor statically patched to cave tables, other
    # fields stock; cave tables byte-exact; D-cave main
    # table byte-exact with zero margins inside the gap;
    # stock main table itself unchanged (accessors at
    # table-0x6c/-0x48/-0x24 still read the stock area).
    assert struct.unpack_from(
        "<6I", img, slow_tier_host.DESC_204 - EG_BASE) == \
        (0x204, 0, slow_tier_host.DEPS_HDR,
         slow_tier_host.SRC_HDR, slow_tier_host.CAP_CALLBACK - 0x3C,
         slow_tier_host.CAP_CALLBACK), "descriptor cave pointers"
    assert bytes(img[SLOW_SRC_ENTRIES - EG_BASE:
                     SLOW_SRC_ENTRIES - EG_BASE
                     + len(desc_tables)]) == desc_tables, \
        "descriptor cave tables byte-exact"
    assert bytes(img[slow_tier_host.MAIN_TAB - EG_BASE:
                     slow_tier_host.MAIN_TAB - EG_BASE
                     + len(main_tab)]) == main_tab, \
        "D-cave main table byte-exact"
    assert bytes(img[slow_tier_host.PRESET_FRAG - EG_BASE:
                     slow_tier_host.PRESET_FRAG - EG_BASE
                     + len(preset_frag)]) == preset_frag, \
        "D-cave preset frag byte-exact"
    assert not any(img[_d_lo - EG_BASE:
                       slow_tier_host.MAIN_TAB - EG_BASE]), \
        "D cave head margin zero"
    assert bytes(img[slow_tier_host.CLAMP_FRAG - EG_BASE:
                     slow_tier_host.CLAMP_FRAG - EG_BASE
                     + len(clamp_frag)]) == clamp_frag, \
        "D-cave clamp frag byte-exact"
    assert not any(img[slow_tier_host.PRESET_FRAG
                       + len(preset_frag) - EG_BASE:
                       slow_tier_host.CLAMP_FRAG - EG_BASE]), \
        "D cave preset/clamp margin zero"
    assert bytes(img[sound_trig_host.FRAG - EG_BASE:
                     sound_trig_host.FRAG - EG_BASE
                     + len(trig_code)]) == trig_code, \
        "D-cave trig frag byte-exact"
    assert not any(img[slow_tier_host.CLAMP_FRAG
                       + len(clamp_frag) - EG_BASE:
                       sound_trig_host.FRAG - EG_BASE]), \
        "D cave clamp/trig margin zero"
    assert sound_trig_host.FRAG + len(trig_code) \
        <= input_host.SHUTTER_WRAP, "trig/shutter overlap"
    assert bytes(img[input_host.SHUTTER_WRAP - EG_BASE:
                     input_host.SHUTTER_WRAP - EG_BASE
                     + len(shutter_code)]) == shutter_code, \
        "D-cave shutter wrap byte-exact"
    assert not any(img[sound_trig_host.FRAG + len(trig_code)
                       - EG_BASE:
                       hud_host.EXPIRE_FRAG - EG_BASE]), \
        "D cave trig/hud-expire margin zero"
    assert bytes(img[hud_host.EXPIRE_FRAG - EG_BASE:
                     hud_host.EXPIRE_FRAG - EG_BASE
                     + len(hud_frag)]) == hud_frag, \
        "D-cave hud expiry frag byte-exact"
    assert not any(img[hud_host.EXPIRE_FRAG + len(hud_frag)
                       - EG_BASE:
                       input_host.SHUTTER_WRAP - EG_BASE]), \
        "D cave hud-expire/shutter margin zero"
    assert not any(img[input_host.SHUTTER_WRAP
                       + len(shutter_code) - EG_BASE:
                       _d_hi - EG_BASE]), \
        "D cave tail after shutter wrap zero"
    # Former trigger alias diag padding: EG image bytes
    # stay zero, no runtime writer remains.
    assert not any(img[diag_layout.TRIG_ALIAS_EG - EG_BASE:
                       diag_layout.TRIG_ALIAS_END - EG_BASE]), \
        "former trig alias EG padding zero"
    assert bytes(img[slow_tier_host.PAIR_TAB - EG_BASE:
                     slow_tier_host.PAIR_TAB - EG_BASE
                     + len(pair_tab)]) == pair_tab, \
        "E-cave pair table byte-exact"
    assert not any(img[_e_lo - EG_BASE:
                       slow_tier_host.PAIR_TAB - EG_BASE]), \
        "E cave head margin zero"
    assert not any(img[slow_tier_host.PAIR_TAB
                       + len(pair_tab) - EG_BASE:
                       hud_host.REPAIR_FRAG - EG_BASE]), \
        "E cave pair/hud-repair margin zero"
    assert bytes(img[hud_host.REPAIR_FRAG - EG_BASE:
                     hud_host.REPAIR_FRAG - EG_BASE
                     + len(hud_repair)]) == hud_repair, \
        "E-cave hud repair frag byte-exact"
    assert not any(img[hud_host.REPAIR_FRAG + len(hud_repair)
                       - EG_BASE:_e_hi - EG_BASE]), \
        "E cave tail after hud repair zero"
    assert bytes(img[hud_host.BASE - EG_BASE:
                     hud_host.BASE - EG_BASE
                     + len(hud_code)]) == hud_code, \
        "F-cave hud host byte-exact"
    assert not any(img[_f_lo - EG_BASE:
                       hud_host.BASE - EG_BASE]), \
        "F cave head margin zero"
    assert not any(img[hud_host.BASE + len(hud_code)
                       - EG_BASE:_f_hi - EG_BASE]), \
        "F cave tail after hud host zero"
    # Stock video duration table + diag4 hook sites:
    # byte-identical to stock (29:59, no diagnostic hooks).
    assert bytes(img[0x11545370 - EG_BASE:
                     0x11545370 - EG_BASE + 24 * 4]) == \
        bytes(stock[0x11545370 - EG_BASE:
                    0x11545370 - EG_BASE + 24 * 4]), \
        "record-limit table stock 24x1799000"
    assert all(struct.unpack_from("<I", img,
                                  0x11545370 - EG_BASE + 4 * i)[0]
               == 1799000 for i in range(24)), \
        "record-limit entries all 1799000 (29:59)"
    for _site, _old in ((0x1025FE92, "2de9f04f"),
                        (0x1025FA3C, "bde8f08f"),
                        (0x1013C70E, "f0b593b0"),
                        (0x1013C088, "01688847"),
                        (0x1013D97E, "38b51f4c"),
                        (0x101499C0, "00b58bb0")):
        assert bytes(img[_site - EG_BASE:
                         _site - EG_BASE + 4]) == \
            bytes.fromhex(_old) == \
            bytes(stock[_site - EG_BASE:
                        _site - EG_BASE + 4]), \
            f"diag4 hook site {_site:#x} stock bytes"
    # Menu tail (pg_own language-preview refresh) now ends
    # 20B before HOST_END; former diag4 stub slots at
    # 0x10d32be8 are partly menu code, rest must stay zero.
    assert not any(img[menu_host.SUB_BASE + len(host_tail)
                       - EG_BASE:
                       menu_host.HOST_END - EG_BASE]), \
        "B cave tail after menu host zero (diag4 removed)"
    assert bytes(img[slow_tier_host.STOCK_PAIR_TAB - EG_BASE:
                     slow_tier_host.STOCK_PAIR_TAB - EG_BASE
                     + 109 * 8]) == \
        bytes(stock[slow_tier_host.STOCK_PAIR_TAB - EG_BASE:
                    slow_tier_host.STOCK_PAIR_TAB - EG_BASE
                    + 109 * 8]), \
        "stock pair table byte-identical"
    assert bytes(img[0x11552158 - EG_BASE:
                     0x11552158 - EG_BASE + 109 * 12]) == \
        bytes(stock[0x11552158 - EG_BASE:
                    0x11552158 - EG_BASE + 109 * 12]), \
        "stock main table byte-identical"

    # resident_id: crc32 of A cave (resident word zeroed) + hook +
    # B cave menu-host region (full 9152B) + C cave (slow apex +
    # sub_group_load) + D cave gap (main table + preset/clamp
    # frags) + E cave gap (pair table) + F cave gap (hud host),
    # so any host change or stray cave byte repacks every
    # package; old packages S=05/06 rejected.
    cave = bytearray(img[CAVE - EG_BASE:CAVE_END - EG_BASE])
    cave[RESIDENT_WORD - CAVE:RESIDENT_WORD - CAVE + 4] = b"\0\0\0\0"
    bcave = bytes(img[menu_host.HOST_BASE - EG_BASE:
                      menu_host.HOST_END - EG_BASE])
    ccave = bytes(img[C_CAVE_BASE - EG_BASE:C_CAVE_END - EG_BASE])
    assert ccave[-4:] == struct.pack("<I", 0x4E), "C cave last word"
    dcave = bytes(img[_d_lo - EG_BASE:_d_hi - EG_BASE])
    ecave = bytes(img[_e_lo - EG_BASE:_e_hi - EG_BASE])
    fcave = bytes(img[_f_lo - EG_BASE:_f_hi - EG_BASE])
    gcave = bytes(img[_g_lo - EG_BASE:_g_hi - EG_BASE])
    hcave = bytes(img[_h_lo - EG_BASE:_h_hi - EG_BASE])
    # + input setter + HUD commit/traverse hook bytes
    # (outside the caves): any hook/publish change repacks
    # every package.
    resident = binascii.crc32(
        bytes(cave) + hook_code + bcave + ccave + dcave
        + ecave + fcave + gcave + input_hook_code
        + b"".join(patch[2] for patch in hud_hook_patches)
        + lamp_hook_code + grid_xmp_hook_code + hcave
        + b"".join(wide_hook_codes[site]
                   for _n, site, _w, _h, _s in wide_af_host.SITES)
    ) & 0xFFFFFFFF
    img[RESIDENT_WORD - EG_BASE:RESIDENT_WORD - EG_BASE + 4] = \
        struct.pack("<I", resident)

    # tail CRC16 big-endian over all but last 2 bytes
    crc = binascii.crc_hqx(bytes(img[:-2]), 0)
    img[-2:] = struct.pack(">H", crc)

    OUT_EG.write_bytes(bytes(img))
    diff = [i for i in range(len(img)) if img[i] != stock[i]]
    ranges = []
    for i in diff:
        if ranges and i == ranges[-1][1] + 1:
            ranges[-1][1] = i
        else:
            ranges.append([i, i])
    manifest = {
        "loader_eg": str(OUT_EG),
        "sha256": hashlib.sha256(bytes(img)).hexdigest(),
        "stock_sha256": hashlib.sha256(bytes(stock)).hexdigest(),
        "resident_id": resident,
        "link_base": 0x20000000,
        "symbols": {k: hex(v) for k, v in symbols.items()},
        "chunks": {l: [hex(a), len(c)] for a, c, l in placed},
        "static_patches": [
            {"addr": hex(addr), "expected": expected.hex(),
             "replacement": replacement.hex(), "name": name}
            for addr, expected, replacement, name in static_patches],
        "focal_realtime": {
            "version": 2,
            "arm_stub": hex(FOCAL_RT_ARM_A),
            "arm_bytes": len(frt_arm_a),
            "arm_stub_b": hex(FOCAL_RT_ARM_B),
            "arm_b_bytes": len(frt_arm_b),
            "callback": hex(FOCAL_RT_CB), "callback_bytes": len(frt_cb),
            "copy_stub": hex(FOCAL_RT_COPY_STUB),
            "copy_stub_bytes": len(frt_copy),
            "hook_site": hex(REFRESH_A),
            "hook_site_b": hex(REFRESH_B),
            "copy_site": hex(COPY_SITE),
            "value_source": "0xc24cd140",
            "timer_id": FOCAL_RT_TIMER_ID,
            "interval_ms": FOCAL_RT_INTERVAL_MS,
            "idle_interval_ms": FOCAL_RT_IDLE_MS,
        },
        "slow_shutter": {
            "secs": SLOW_SECS, "tv24": SLOW_TV24,
            "code": hex(SLOW_CODE), "code_bytes": len(slow_code),
            "set_enabled": hex(slow_tier_host.SET_ENABLED),
            "get_enabled": hex(slow_tier_host.GET_ENABLED),
            "current_tier": hex(slow_tier_host.CURRENT_TIER),
            "getter": hex(slow_tier_host.GETTER),
            "ext_tab": hex(SLOW_EXT_TAB),
            "aux_code": hex(SLOW_AUX),
            "aux_code_bytes": len(aux_code),
            "exp_stub": hex(diag_layout.EXP_SNAPSHOT_FRAG),
            "exp_stub_bytes": len(exp_stub_code),
            "apex_code": hex(SLOW_APEX_CODE),
            "apex_code_bytes": len(apex_code),
            "apex_us": hex(slow_tier_host.APEX_US),
            "apex_ns": hex(slow_tier_host.APEX_NS),
            "apex_us_hook": hex(SLOW_APEX_US_HOOK),
            "apex_ns_hook": hex(SLOW_APEX_NS_HOOK),
            "apex_rat": hex(slow_tier_host.APEX_RAT),
            "apex_rat_hook": hex(SLOW_APEX_RAT_HOOK),
            "cap_code": hex(SLOW_CAP_CODE),
            "cap_code_bytes": len(cap_code),
            "cap_hook": hex(SLOW_CAP_HOOK),
            "cap_src_count": 119,
            "cap_descriptor": {
                "desc": hex(slow_tier_host.DESC_204),
                "desc_deps_ptr": hex(slow_tier_host.DESC_DEPS_PTR),
                "desc_src_ptr": hex(slow_tier_host.DESC_SRC_PTR),
                "stock_src_hdr": hex(slow_tier_host.STOCK_SRC_HDR),
                "stock_src_entries":
                    hex(slow_tier_host.STOCK_SRC_ENTRIES),
                "stock_deps_hdr":
                    hex(slow_tier_host.STOCK_DEPS_HDR),
                "src_entries": hex(slow_tier_host.SRC_ENTRIES),
                "src_hdr": hex(slow_tier_host.SRC_HDR),
                "deps_list": hex(slow_tier_host.DEPS_LIST),
                "deps_hdr": hex(slow_tier_host.DEPS_HDR),
                "stable_alias": hex(diag_layout.STABLE_ALIAS),
                "stable_magic": hex(diag_layout.STABLE_MAGIC),
                "note": "descriptor deps/source statically "
                        "patched to cave tables (119 pairs "
                        "ext-first, deps 47); 119 main table "
                        "restored in D cave (H17 literals/"
                        "consumers/counts WL-identical); cap "
                        "wrapper WL gates (r3/ctx+0xa4/"
                        "ctx+0xb8/stable switch, no r8 "
                        "identity gate) + ext truncation "
                        "bypass",
            },
            "diag_fragments": [[hex(a), len(c), n]
                               for a, c, n in diag_frags],
            "main_table": {
                "d_cave_base": hex(slow_tier_host.D_CAVE_BASE),
                "d_cave_end": hex(slow_tier_host.D_CAVE_END),
                "addr": hex(slow_tier_host.MAIN_TAB),
                "entries": slow_tier_host.MAIN_TAB_ENTRIES,
                "bytes": len(main_tab),
                "stock_addr": hex(slow_tier_host.STOCK_MAIN_TAB),
                "preset_frag": hex(slow_tier_host.PRESET_FRAG),
                "preset_frag_bytes": len(preset_frag),
                "note": "stock 109 verbatim + ext 10 appended "
                        "(WL layout) in stock-zero language-"
                        "text padding gap; H17 literals "
                        "0x10331bac/0x10331e74, consumers "
                        "0x103314f2/0x1033166a/0x10331e3a, "
                        "counts 109->119 x7",
            },
            "clamp": {
                "hook": hex(slow_tier_host.CLAMP_HOOK),
                "stub": hex(slow_tier_host.CLAMP_STUB),
                "frag": hex(slow_tier_host.CLAMP_FRAG),
                "frag_bytes": len(clamp_frag),
                "note": "derivation clamp bound -960 -> "
                        "ext Tv192 (obj==3, input == RAM "
                        "Tv<<3, 0x20d==0, ext grid, stable "
                        "switch, WL mode gates); covered "
                        "cmp replayed, resume +4/+6",
            },
            "pair_table": {
                "e_cave_base": hex(slow_tier_host.E_CAVE_BASE),
                "e_cave_end": hex(slow_tier_host.E_CAVE_END),
                "addr": hex(slow_tier_host.PAIR_TAB),
                "entries": slow_tier_host.PAIR_ENTRIES,
                "bytes": len(pair_tab),
                "stock_addr": hex(slow_tier_host.STOCK_PAIR_TAB),
                "ext_codes": list(slow_tier_host.EXT_PAIR_CODES),
                "note": "stock 109 pairs verbatim + ext 10 "
                        "appended (WL layout) in stock-zero "
                        "language-text padding gap; H21 "
                        "literals 0x102fea48/0x1037b3bc",
            },
            "fragments": {n: [hex(a), len(c)]
                          for n, (a, c)
                          in slow_frags.items()},
            "boundary": hex(slow_dial_host.BOUNDARY),
            "multistep": hex(slow_dial_host.MULTISTEP),
            "batch_wrap": hex(slow_dial_host.BATCH_WRAP),
            "batch_hook": hex(slow_dial_host.BATCH_HOOK),
            "display_table": hex(slow_tier_host.DISP_TABLE),
            "selection": "menu ON/OFF switch (ext default OFF, "
                         "countdown default ON at SLOW INIT via "
                         "set_enabled(desired); tiers fixed "
                         "in firmware) + dial steps "
                         "30\" -> 60..900 -> Bulb/Time via host "
                         "122-item list, stock stepping writes "
                         "DSID ext Tv; handler guard swallows "
                         "ordinary 30\" packet while on ext tier",
        },
        "multi_package": {
            "max_packages": MAX_PACKAGES,
            "discovery": "FILESVC op24 scandir masks 0x27+0x07, "
                         "*.PATCH/*.PAT case-folded (FAT 8.3 "
                         "short names), name<=12, ._ skipped, "
                         "sorted; S=02 M=scan error, else "
                         "0xCC|enumerated12<<12|rejects12",
            "result_codes": {
                "0x10": "duplicate pkg_id", "0x11": "dependency missing",
                "0x12": "resource conflict",
                "0x13": "edit forbidden zone",
                "0x14": "truncated >16 packages",
                "0x15": "META malformed"},
            "stop_codes": ["0x0b", "0x0e", "0x0f"],
            "chunks": {"multi": [hex(MULTI_BASE), len(multi_code)],
                       "meta": [hex(META_CHUNK), len(meta_code)],
                       "reg": [hex(REG_CHUNK), len(reg_full)],
                       "collect": [hex(COLLECT_CHUNK), len(collect_code)],
                       "scan": [hex(SCAN_FRAG), len(scan_code)]},
        },
        "menu_host": {
            "base": hex(menu_host.HOST_BASE),
            "end": hex(menu_host.HOST_END),
            "bytes": len(host_code),
            "sub_base": hex(menu_host.SUB_BASE),
            "sub_group_load": hex(menu_host.SUB_GROUP_LOAD),
            "sub_bytes": len(host_tail),
            "register": hex(menu_host.MENU_REGISTER),
            "register_sub": hex(menu_host.MENU_REGISTER_SUB),
            "choice_open": hex(
                menu_host.LABEL_ADDRS["menu_choice_open"]),
            "sub_open": hex(menu_host.MENU_SUB_OPEN),
            "nested_subpage": "menu_sub_open(group, {zh,en} "
                              "title table) from a sub row "
                              "action: in-place flip to a "
                              "registered group, rows toggle "
                              "in place, back returns to the "
                              "parent group; one level, 0 OK "
                              "/ 3 ERR_STATE",
            "choice": {
                "desc": "32B {size|1<<16, title_utf16, count_fn, "
                        "label_fn, current_fn, set_fn, preview_fn, "
                        "ctx}; fns take (ctx[, idx])",
                "max_options": menu_host.CHOICE_MAX,
                "window_rows": 5,
                "semantics": "up/down/dial move with wrap+scroll, "
                             "preview_fn on move, OK set_fn+return, "
                             "left preview_fn(original)+return "
                             "(no change)",
                "fragments": [[hex(a), len(c), n]
                              for a, c, n in host_frags],
            },
            "max_sub_rows": menu_host.MAX_SUB_ROWS,
            "finalize": hex(menu_host.MENU_FINALIZE),
            "row_stub_base": hex(menu_host.ROW_STUB_BASE),
            "max_rows": menu_host.MAX_ROWS,
            "slot_pool": list(menu_host.SLOT_POOL),
            "label_slots": list(menu_host.LABEL_SLOTS),
            "value_slots": list(menu_host.VALUE_SLOTS),
            "title_slot": menu_host.TITLE_SLOT,
            "summary_slot": menu_host.SUMMARY_SLOT,
            "entry_id": hex(menu_host.ENTRY_ID),
            "title_id": hex(menu_host.TITLE_ID),
            "row_id_base": hex(menu_host.ROW_ID_BASE),
            "desc_size": menu_host.DESC_SIZE,
            "desc_version": menu_host.DESC_VERSION,
            "state_size": menu_host.HOST_STATE_SIZE,
            "host_pkg_id": hex(menu_host.HOST_PKG_ID),
            "host_res": [list(r) for r in menu_host.HOST_RES],
            "tab": {"page": 1, "row_index": 7, "dest_page": 0,
                    "icon_index": menu_host.TAB_ICON_INDEX,
                    "row_pitch": menu_host.TAB_ROW_PITCH,
                    "control_id": hex(menu_host.ENTRY_ID)},
            "summary": "summary_fn still invoked at finalize/own "
                       "cb0/row action (SLOW lazy toplcd "
                       "registration depends on it) but the result "
                       "is discarded since 2026-12-15; slot 299 is "
                       "row 5 value, no summary slot",
            "per_screen": 8,
            "max_sub_groups": menu_host.MAX_SUB_GROUPS,
            "log_line": "MENUHOST S=01/02/0e M=5a36483<rows>/5a364845",
        },
        "toplcd": {
            "base": hex(toplcd_host.TOP_BASE),
            "end": hex(toplcd_host.TOP_END),
            "bytes": len(top_code),
            "acquire": hex(toplcd_host.ACQUIRE),
            "release": hex(toplcd_host.RELEASE),
            "set_digits": hex(toplcd_host.SET_DIGITS),
            "refresh": hex(toplcd_host.REFRESH),
            "exp_register": hex(toplcd_host.EXP_REGISTER),
            "safety2_wrap": hex(toplcd_host.SAFETY2_WRAP),
            "safety2_hook": hex(toplcd_host.SAFETY2_HOOK),
            "build_hook": hex(toplcd_host.BUILD_HOOK),
            "exp_start_hook": hex(toplcd_host.EXP_START_HOOK),
            "exp_end_hook": hex(toplcd_host.EXP_END_HOOK),
            "safety_hook": hex(toplcd_host.SAFETY_HOOK),
            "consumer_hook": hex(toplcd_host.CONSUMER_HOOK),
            "state": "menu host block + %#x (spare tail)" % toplcd_host.TOP_STATE_OFF,
            "display_state": hex(toplcd_host.DISPLAY_STATE),
            "send": hex(toplcd_host.EXMCU_SEND),
            "channel": 8, "tag": 4,
            "errors": {"busy": toplcd_host.ERR_BUSY,
                       "bad": toplcd_host.ERR_BAD,
                       "state": toplcd_host.ERR_STATE,
                       "not_owner": toplcd_host.ERR_NOT_OWNER,
                       "bad_digits": toplcd_host.ERR_BAD_DIGITS},
        },
        "tab_icon": {
            "base": hex(icon_info["base"]), "end": hex(icon_info["end"]),
            "bytes": icon_info["bytes"],
            "group_copy": hex(icon_info["group_copy"]),
            "strip_copy": hex(icon_info["strip_copy"]),
            "image_table": hex(icon_info["image_table"]),
            "stub": hex(icon_info["stub"]),
            "stub_bytes": icon_info["stub_bytes"],
            "hook": hex(icon_info["hook"]),
            "literals": icon_info["literals"],
            "chip_ids": icon_info["chip_ids"],
            "strip_id": icon_info["strip_id"],
            "fallback_ids": icon_info["fallback_ids"],
            "png_addrs": icon_info["png_addrs"],
            "png_bytes": icon_info["png_bytes"],
            "state_order": ["tab focus yellow/black",
                            "disabled unselected near-black/dark grey",
                            "disabled previewed olive/black",
                            "current tab brown-grey/white",
                            "normal near-black/grey (x2)",
                            "strip brown-grey 3x480"],
            "fallback": "corrupt own entry (ptr outside block or "
                        "len 0/>0x2000) serves stock clock/strip ID",
        },
        "sound": {
            "base": hex(sound_host.BASE),
            "end": hex(sound_host.END),
            "bytes": len(snd_code),
            "stage": hex(sound_host.STAGE),
            "trigger": hex(sound_host.TRIGGER),
            "stop": hex(sound_host.STOP),
            "state": hex(sound_host.STATE_Q),
            "exp_event": hex(sound_host.EXP_EVENT),
            "item_cb": hex(sound_host.ITEM_CB),
            "diag": hex(sound_host.DIAG),
            "state_off": hex(sound_host.STATE_OFF),
            "state_size": sound_host.STATE_SIZE,
            "max_pcm": sound_host.MAX_PCM,
            "format_word": hex(sound_host.FORMAT_WORD),
            "beep_state": hex(sound_host.BEEP_STATE),
            "item_copy": hex(sound_host.ITEM_COPY),
            "silent_gate": "none (0x057a is release-mode on Z6; WL has no gate)",
            "timer_id": sound_host.TIMER_ID,
            "errors": {"busy": sound_host.ERR_BUSY,
                       "bad": sound_host.ERR_BAD,
                       "state": sound_host.ERR_STATE,
                       "gate": sound_host.ERR_GATE,
                       "svc": sound_host.ERR_SVC},
            "host_states": {"idle": sound_host.HS_IDLE,
                            "playing": sound_host.HS_PLAYING,
                            "stopping": sound_host.HS_STOPPING,
                            "error": sound_host.HS_ERROR},
            "diag_semantics": "0 trig 1 fin 2 busy 3 trunc 4 wd 5 replay "
                    "6 ev6 7 consumer_runs_mod256; trigger async, "
                    "exposure play retained until accepted, "
                    "re-driven by exp7/safety15/16/DONE events",
            "cb_trigger": {
                "kind": "common exposure-sequence callback "
                        "(all 3 variants), stock call preserved",
                "hooks": {hex(site): var for site, (var, _o)
                          in sorted(sound_trig_host.HOOKS.items())},
                "wrapper": hex(sound_trig_host.FRAG),
                "wrapper_bytes": len(trig_code),
                "entries": {str(k): hex(v) for k, v
                            in trig_entries.items()},
                "callback_arg": hex(sound_trig_host.CALLBACK_ARG),
                "ctx": hex(sound_trig_host.CTX),
            },
        },
        "grid": {
            "grid_set": hex(grid_host.GRID_SET),
            "dispatch": hex(grid_host.DISPATCH),
            "suppress": hex(grid_host.SUPPRESS),
            "frame_hook": hex(grid_host.FRAME_HOOK),
            "suppress_hooks": [hex(grid_host.SUPPRESS_HOOK_H),
                               hex(grid_host.SUPPRESS_HOOK_V)],
            "crop_hook": hex(grid_host.CROP_HOOK),
            "xmp_hook": hex(grid_host.XMP_HOOK),
            "xmp_wrap": hex(grid_host.XMP_WRAP),
            "stock_xmp_append": hex(grid_host.STOCK_XMP_APPEND),
            "desc_addr": hex(grid_host.DESC_ADDR),
            "rect_addr": hex(grid_host.RECT_ADDR),
            "cfg_off": menu_host.GRID_CFG_OFF,
            "table_off": menu_host.GRID_TABLE_OFF,
            "handler_table": ["frame_fn(ctx,mode,desc)",
                              "crop_fn(ctx,obj,desc)->int",
                              "ctx",
                              "suppress_fn(ctx,which,template)"
                              "->count",
                              "xmp_fn(ctx,buf,meta_ctx)"],
            "cfg_bits": "bit0 aspect, bits1-2 ratio, bit3 crop, "
                        "bit4 grid, bits5-6 grid type",
            "fragments": [[hex(a), len(c), n]
                          for a, c, n in grid_frags],
        },
        "alias_windows": [
            {"name": n, "alias": hex(a), "eg": hex(
                diag_layout.alias_eg(a)), "size": s,
             "writer": w}
            for n, a, s, w in ALIAS_WINDOWS],
        "input_host": {
            "base": hex(input_host.BASE),
            "bytes": len(input_code),
            "register": hex(input_host.REGISTER),
            "publish": hex(input_publish),
            "hook": hex(input_host.HOOK),
            "resume": hex(input_host.RESUME),
            "live_report": hex(input_host.LIVE),
            "table_alias": hex(input_host.TABLE),
            "table_eg": hex(input_host.TABLE_EG),
            "slots": {"0": "JOY menu/playback remap",
                      "1": "PIXEL armed full-press eat"},
            "contract": "handler(ctx, live_report, "
                        "orig_word0) -> eaten (slot 1); live "
                        "word0 full bits masked before copy, "
                        "restored on zero return; PIXEL first; "
                        "no handler = stock byte-identical",
            "shutter_hook": hex(input_host.SHUTTER_HOOK),
            "shutter_wrap": hex(input_host.SHUTTER_WRAP),
            "shutter_wrap_bytes": len(shutter_code),
            "shutter_cb": hex(input_host.SHUTTER_CB),
            "shutter_contract": "full-press publisher "
                        "0x10205bf8 hooked: slot 1 "
                        "handler(ctx, src=0, state 0/1) -> "
                        "eaten; eaten publishes nothing, "
                        "else stock publish 0x1005f7fc"
                        "(0x1020484f, &state, 4); companion "
                        "merge 0x102ea0e6 -> 0x102e9f28 "
                        "dispatches half/full directly, "
                        "bypassing the input report",
            "pair_down_hook": hex(input_host.PAIR_DOWN_HOOK),
            "pair_up_hook": hex(input_host.PAIR_UP_HOOK),
            "pair_wrap": hex(input_host.PAIR_WRAP),
            "pair_wrap_bytes": len(pair_code),
            "pair_down_wrap": hex(pair_down),
            "pair_up_wrap": hex(pair_up),
            "event_hook": hex(input_host.EVENT_HOOK),
            "event_wrap": hex(input_host.EVENT_WRAP),
            "event_wrap_bytes": len(event_code),
            "deep_contract": "v18: pair dispatch "
                        "0x10062022/0x1006206e full pair "
                        "word0==0x200 -> handler(ctx,src=1,"
                        "state); event bus 0x100629c2 "
                        "event 0x17 id 0x200 / 0x19 -> "
                        "handler(ctx,src=2,state); eaten "
                        "dispatches nothing, else stock "
                        "replay; other pairs/events stock",
            "cap_hook": hex(input_host.CAP_HOOK),
            "cap_wrap": hex(input_host.CAP_WRAP),
            "cap_wrap_bytes": len(capgate_code),
            "disp_table": hex(input_host.DISP_TABLE),
            "disp_task": hex(input_host.DISP_TASK),
            "disp_slot": hex(input_host.DISP_SLOT),
            "disp_native": hex(input_host.DISP_NATIVE),
            "v19_contract": "PIXEL validates slot==native "
                        "0x1005f757, *(native-1)==0x41f0e92d, "
                        "table[0..3]==half-down 0x10062a71 / "
                        "full-down 0x10062a57 / full-up "
                        "0x10060a0d / half-up 0x100609d9 at "
                        "arm, fail-closed, swaps slot "
                        "0xc2376d34 (table+0x74) to own "
                        "dispatcher (low bits singly, "
                        "full pair asked src=3/eaten, half "
                        "forwarded, high bits wholesale to "
                        "native); capture gate 0x101eedb4 "
                        "asks src=4, eaten returns 30",
        },
        "hud": {
            "base": hex(hud_host.BASE),
            "bytes": len(hud_code),
            "show": hex(hud_host.SHOW),
            "update": hex(hud_host.UPDATE),
            "clear": hex(hud_host.CLEAR),
            "version": hex(hud_host.VERSION),
            "state": hex(hud_host.STATE_Q),
            "f_cave_base": hex(hud_host.F_CAVE_BASE),
            "f_cave_end": hex(hud_host.F_CAVE_END),
            "state_off": hud_host.STATE_OFF,
            "state_size": hud_host.STATE_SIZE,
            "commit_hook": hex(hud_host.COMMIT_HOOK),
            "commit_wrap": hex(hud_host.COMMIT_WRAP),
            "traverse_hook": hex(hud_host.TRAVERSE_HOOK),
            "traverse_wrap": hex(hud_host.TRAVERSE_WRAP),
            "desc": "+0 size_version(>=32,v1) +4 token "
                    "+8 flags(bit1 {zh,en} table, bit2 "
                    "ascii, neither=utf16) +12 timeout_ms "
                    "(0 or 500..30000) +16 text +20..31 "
                    "never read; size>=44 adds +32 "
                    "geom_flags(bit0 x bit1 y bit2 w-min "
                    "bit3 h bits8-9 anchor 0c/1l/2r) +36 "
                    "u16 x +38 y +40 w +42 h (defaults "
                    "360c/70/auto/34); host copies text "
                    "(utf16<=32, ascii<=32, auto<=720)",
            "contract": "0 OK / 1 busy-or-not-owner / "
                        "2 bad desc/text / 3 no menu block; "
                        "producer publish-only (dmb + atomic "
                        "publish word, identical republish "
                        "no-op, no timer/GUI calls); render/"
                        "expire/re-assert at commit hook "
                        "0x102f435a dispatch before stock "
                        "(never call commit; unchanged visible "
                        "banner re-asserted/re-dirtied every "
                        "commit, current-rect erase, union "
                        "only on transition; tick expiry); "
                        "menu hide "
                        "field-only at traverse hook "
                        "0x102973be, playback shows; expiry "
                    "one-shot timer 0x1a D-cave frag "
                    "0x1115bd90 posts GuiWcEv1 bit2 under "
                    "generation guard (no GUI/commit "
                    "call); per-full-render 0x240c find "
                    "+ three-root re-attach and rendered-"
                    "language identity (S_LANG, E-cave "
                    "frag 0x111f9c60; dedup bump on lang "
                    "switch); clone +0x60 cache zeroed, "
                    "geometry +0x58/+0x5c; widget "
                        "0x240c slot 264 API v2 auto/param "
                        "geometry (+0x10 union erase, "
                        "+0x58/+0x98 new), +0x18=0 +0x2c=1 "
                        "+0x38=1 "
                        "+0x34=0x1000 +0x3c=2 +0x40=0; zh "
                        "utf16 kind3 style111 font2 after "
                        "slot write, en ascii kind2 style2 "
                        "when plain ascii else utf16 "
                        "kind3 style111 font19",
        },
        "access_lamp": {
            "base": hex(lamp_host.BASE),
            "bytes": len(lamp_code),
            "set": hex(lamp_host.SET),
            "wrap": hex(lamp_host.WRAP),
            "stub": hex(lamp_host.STUB),
            "hook": hex(lamp_host.HOOK),
            "resume": hex(lamp_host.RESUME),
            "update_lr": hex(lamp_host.UPDATE_LR),
            "state_off": lamp_host.STATE_OFF,
            "off_magic": hex(lamp_host.OFF_MAGIC),
            "contract": "lamp_set(on) -> 0 OK / 3 no menu block; "
                        "hook on the stock light-on entry only: "
                        "on/no package/no block replays stock, "
                        "off returns 0 (stock always returns 0) "
                        "so no request queues; firmware-update "
                        "blink passed by LR; extinguish and "
                        "AF-assist entries stock; no timer; "
                        "boot lights as stock until the loader "
                        "has scanned the card",
        },
        "wide_af": {
            "base": hex(wide_af_host.BASE),
            "bytes": len(wide_code),
            "set": hex(wide_af_host.SET),
            "version": 3,
            "h_cave_base": hex(wide_af_host.H_CAVE_BASE),
            "h_cave_end": hex(wide_af_host.H_CAVE_END),
            "veneer": hex(wide_af_host.VENEER),
            "state_off": wide_af_host.STATE_OFF,
            "on_magic": hex(wide_af_host.ON_MAGIC),
            "stubs": {n: hex(a) for n, a in wide_stubs.items()},
            "hooks": {n: hex(a) for n, a, _w, _h, _s
                      in wide_af_host.SITES},
            "table_off": dict(wide_af_host.TABLE_OFF),
            "contract": "wide_af_set(table, on) -> 0 OK / 3 no "
                        "menu block; table = 16 adapter words "
                        "(address|1, 0 = stock) in table_off "
                        "order; adapters never return, enter "
                        "with r0-r11/lr/sp as at the stock site "
                        "(r12 = adapter, flags undefined) and "
                        "resume absolutely; photo only (core "
                        "gates 0xc24cc980, video site unhooked); "
                        "no package/off/bad magic/video = stock "
                        "replay, preview/frame always supply "
                        "the build stack argument (NULL when "
                        "stock); no timer, no lock",
        },
        "video_diag": {
            "removed": "2026-12-15 user dropped 60-min video; "
                       "record-limit table stock 24x1799000 "
                       "(29:59), diag4 hooks/code/vd export "
                       "removed, hook sites stock bytes",
        },
        "diff_bytes_vs_stock": len(diff),
        "diff_ranges_rt": [[hex(s + EG_BASE), hex(e + EG_BASE)]
                           for s, e in ranges],
        "tail_crc16": hex(crc),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print(f"resident_id {resident:#010x}")
    print(f"loader EG sha256 {manifest['sha256']}")
    print(f"diff vs stock {len(diff)}B in {len(ranges)} ranges")
    print(f"wrote {OUT_EG} + {MANIFEST}")


if __name__ == "__main__":
    main()
