#!/usr/bin/env python3
"""Menu-block tail layout: single definition (clean release).

Layout addresses are unchanged from the diagnostic batches;
only the slow-shutter diagnostic writers are gone.  Block is
malloc'd + zeroed whole by menu_register
(menu_host.HOST_STATE_SIZE == BLOCK_SIZE here).  Tail:

  8136/8140   nested subpage title/row (menu_host)
  8144        access-lamp flag word (lamp_host; 0 = stock)
  8148/8152   wide-af handler table ptr / enable magic (8156 spare zero)
  8160..8199  sound diag spare, 10 x u32 (below)
  8200..8271  sound state 72B (sound_host STATE_OFF)
  8272..9215  HUD host state 944B (hud_host.py Z7II arch
              2026-12-17: publish/owner/rendered + two
              publish buffers + render buffer + cloned
              widget; former slow snapshots + DSID trace
              + spare zero, no other firmware writer)
  9216..9251  sound power-pop diag (below)
  9256..9415  spare zero (former lv frame host state; the
              host moved into the AF package 2026-12-20)
  9428..9439  spare zero (former getter counters / cap
              magic slot; no firmware writer remains)
  9440        TAIL_END (legacy tail end)
  9440..12000 own-page event tables 10 x 256B (MAX_ROWS=10,
              2026-12-15; menu_host OWN_EVENTS_OFF)
  12000..14048 subpage group descs 8 x 256B (GROUP_DESC_OFF;
              4 groups until 2026-12-18)
  14048..14080 group counts 8 x u32 (GROUP_CNT_OFF)
  14080       BLOCK_SIZE

Constants marked RETIRED below have no firmware writer and
their storage stays zero; they are kept only because
build_loader manifest code / tests still reference them.
Remove them once those references are cleaned up.  Slow
diag constants with no remaining reference outside this
file and the slow hosts were removed outright.

DSID 0x204 descriptor mechanism (2026-12-14): the EG
statically patches the descriptor deps/source pointers to
cave tables (slow_tier_host SRC_ENTRIES/DEPS_LIST, in the
former 119-item main-table cave).  The 119-item main
table itself is restored 2026-12-15 in the D cave
(slow_tier_host MAIN_TAB, language-text padding gap).
The DSID object caches the source header at boot, so the
tables must be ROM at boot -- they are.  Runtime
descriptor writes remain ineffective and unused.
"""

BLOCK_SIZE = 14080
TAIL_END = 9440  # legacy tail end; events/groups appended after

# sound diag spare words 8160..8199
DIAG_OFF = 8160
DIAG_D6 = DIAG_OFF + 0        # tl_exp_dispatch arrivals, event 6
DIAG_D7 = DIAG_OFF + 4        # event 7
DIAG_D15 = DIAG_OFF + 8       # event 15
DIAG_D16 = DIAG_OFF + 12      # event 16
DIAG_ENTRY = DIAG_OFF + 16    # sound_exp_event entries (block ok)
DIAG_STATEFAIL = DIAG_OFF + 20  # entry but sound state invalid
DIAG_QREJECT = DIAG_OFF + 24  # trigger queue rejects (busy)
DIAG_RETAIN = DIAG_OFF + 28   # retained-request sets
DIAG_WAKE = DIAG_OFF + 32     # retained wake signals sent
DIAG_RESET = DIAG_OFF + 36    # sound state (re)initialisations
DIAG_NAMES = ("d6", "d7", "d15", "d16", "entry", "statefail",
              "qreject", "retain", "wake", "reset")
assert DIAG_OFF == 8160 and DIAG_RESET + 4 == 8200

SOUND_STATE_OFF = 8200
# RETIRED slow diag offsets (spare zero, no writer; kept
# for build_loader manifest / test references only):
EXP_DIAG_OFF = 8272           # former exp snapshot area
EXP_1308_LO = 8388            # former DSID 0x1308 snapshot
EXP_11A3 = 8396               # former DSID 0x11a3 snapshot
TRACE_OFF = 8352              # former DSID trace header
TRACE_SEQ = TRACE_OFF         # former trace sequence word
TRACE_RING_OFF = 8448         # former trace ring
TRACE_RING_ENTRIES = 64       # former trace ring size
CAP_HDR_OFF = 8272            # former cap-copy header slot
GETTER122_OFF = 9428          # former getter 122 counter
GETTER112_OFF = 9432          # former getter 112 counter
CAP_MAGIC_OFF = 9436          # former cap-copy magic slot
assert SOUND_STATE_OFF + 72 == CAP_HDR_OFF
assert CAP_MAGIC_OFF + 4 == TAIL_END
assert BLOCK_SIZE >= TAIL_END
# Power-pop diagnostic counters (2026-12-15 re-audit): in
# the spare zero area after the former trace ring.  Written
# by sound_host (state+1016), read by SOUND.LOG dump.
# Words: ev14, ev15, ev16, ack (item_cb), wd (watchdog-
# triggered settles), settle srv distribution 0/1/2/3+.
POP_DIAG_OFF = 9216
POP_EV14, POP_EV15, POP_EV16, POP_ACK, POP_WD = 0, 4, 8, 12, 16
POP_SETTLE_SRV = 20          # + srv*4, srv capped at 3
assert POP_DIAG_OFF + POP_SETTLE_SRV + 16 <= GETTER122_OFF

# Stable enabled word + cached block pointer in shadow-RAM
# alias of the retired cap-headers cave area (EG VA
# 0x1002f4c0, stock zero; A-cave section PA 0xcc400000+,
# identity RW alias 0xcc42f4c0 per pagetable-and-edits.md
# 1.3).  Words: +0 magic 0x5a36<<16 | enabled, +4 menu
# block pointer cache, +8 spare zero (former trace miss
# count), +12 spare zero, +16 EXIF pair buffer (8B),
# +24..+63 spare zero (former cap/preset/clamp diag).
# Default zero = module absent / never enabled = cap enum
# stock.  set_enabled/disable_refresh are the only writers
# of +0/+4; cap wrapper reads +0 (no page-meta derivation
# at cap time, WL core-switch parity).
# Shadow-RAM alias class (pagetable-and-edits.md 1.3): the
# first 7 MiB of EG VA (0x10000000..0x10700000) is backed by
# PA 0xcc400000+, which is also identity-mapped privileged
# RW -- so an alias address and its EG VA are THE SAME
# physical bytes.  No code/data may ever be placed in the EG
# image inside an alias runtime window: the 2026-12-19 slow-
# shutter freeze was exactly that (pixel v18, 2026-12-16, put
# the 60B event-bus wrapper at EG 0x1002f4c0, on top of this
# stable window; switch off never wrote it, switch on wrote
# magic|enabled + block pointer over the wrapper head, and
# the next input event executed garbage -- freeze + shutter
# protection, independent of mode/tier; the EXIF pair buffer
# at +16 was inside the wrapper body too).  build_loader
# keeps the alias ledger (ALIAS_WINDOWS) and fails the build
# if any window, converted to EG VA, overlaps any placed
# chunk / static patch / other window or is nonzero in the
# stock or built image.
SHADOW_VA_BASE = 0x10000000
SHADOW_VA_END = 0x10700000     # first 7 MiB only
SHADOW_ALIAS_BASE = 0xCC400000


def alias_eg(alias):
    """EG VA backing a shadow-RAM alias address."""
    eg = alias - SHADOW_ALIAS_BASE + SHADOW_VA_BASE
    assert SHADOW_VA_BASE <= eg < SHADOW_VA_END, hex(alias)
    return eg


STABLE_ALIAS = 0xCC42F4C0
STABLE_ALIAS_EG = 0x1002F4C0   # EG VA, stays zero in image
STABLE_ALIAS_SIZE = 64
assert alias_eg(STABLE_ALIAS) == STABLE_ALIAS_EG
STABLE_MAGIC = 0x5A360000
# RETIRED alias diag offsets (spare zero, no writer; kept
# for build_loader manifest / test references only):
CAP_ALIAS_REJECT_STICKY = 12
CAP_ALIAS_OFF = 24
CAP_ALIAS_CALLS = CAP_ALIAS_OFF + 0
CAP_ALIAS_PASSED = CAP_ALIAS_OFF + 4
CAP_ALIAS_REJECT = CAP_ALIAS_OFF + 8
CAP_ALIAS_CTX_A4 = CAP_ALIAS_OFF + 12
CAP_ALIAS_CTX_B8 = CAP_ALIAS_OFF + 16
CAP_ALIAS_R0 = CAP_ALIAS_OFF + 20
CAP_ALIAS_R3 = CAP_ALIAS_OFF + 24
PRESET_ALIAS_COUNT = CAP_ALIAS_OFF + 28
CAP_ALIAS_R8 = CAP_ALIAS_OFF + 32
CLAMP_ALIAS_COUNT = CAP_ALIAS_OFF + 36
assert CLAMP_ALIAS_COUNT + 4 <= 64   # alias window is 64B
# Shutter-sound trigger diag in alias RAM (2026-12-15 trigger
# batch): the 26B stock-zero padding between the clamp stub
# (EG 0x1002f44c+10) and EXT_TAB (0x1002f470); its identity
# RW alias is 0xcc42f456.  EG bytes there stay zero (the
# alias IS the EG section backing, so no code/data may be
# placed there in the image); counters are written only at
# runtime, independent of menu-block derivation, so a
# derivation failure in sequencer context cannot hide a
# callback hit.  u16 counters (per boot, wrap mod 65536):
# +0/+2/+4 common-callback hits per exposure-sequence
# variant (0 default/short 0x1017b19a, 1 long 0x1017b382,
# 2 special 0x1017b91c), +6 dispatcher 0x1017be70 entries,
# +8 trigger queued (can-play at callback, P_PLAY queued),
# +10 consumer play (ev15 accepted, au_play_once success);
# u32 snapshots at trigger: +12 [ctx+0x70], +16 [ctx+0x74]
# (ctx = 0xc18fa844, the dispatcher variant selectors).
# SOUND.LOG fields cb0/cb1/cb2/be70/cbq/cbplay/ctx70/ctx74.
TRIG_ALIAS = 0xCC42F456
TRIG_ALIAS_EG = 0x1002F456      # EG VA, stays zero in image
TRIG_ALIAS_END = 0x1002F470     # EXT_TAB
TRIG_CB0, TRIG_CB1, TRIG_CB2 = 0, 2, 4
TRIG_BE70, TRIG_QUEUED, TRIG_PLAY = 6, 8, 10
TRIG_CTX70, TRIG_CTX74 = 12, 16
assert TRIG_CTX74 + 4 <= TRIG_ALIAS_END - TRIG_ALIAS_EG
# Trigger wrapper code in the D-cave tail after the clamp
# fragment (0x1115bc44+212 = 0x1115bd18 .. D_CAVE_END).
TRIG_FRAG = 0x1115BD18
TRIG_FRAG_END = 0x1115BF28

# Fragment addresses (diag_host.py; defined here so host
# modules can bl them without circular imports).
DISPATCH_FRAG = 0x10D321EE
ENTRY_FRAG = 0x10D32328
CAP_BUILD_FRAG = 0x10D32366
# Former retired cap-build area, reused 2026-12-14 for the
# slow dial DSID-batch shoulder-notify wrap (slow_dial_host
# BATCH_WRAP, <=0x10d32400).  Cap-copy code stays deleted;
# only the zero area is recycled.
BATCH_WRAP_FRAG = CAP_BUILD_FRAG
CAP_PUBLISH_FRAG = 0x10D327AE
# Former retired cap-publish area: clean-release exp-event
# stub (slow_tier_host assemble_exp_stub, a single b.w to
# sound_exp_event; the diag dispatch fragment still calls
# here, so the stub preserves that route with no snapshot
# code).  Rest of the area to EXP_SNAPSHOT_END stays zero.
# Display wrappers end before it (asserted in
# assemble_display).  Rerouting diag dispatch straight to
# sound_exp_event would let this stub be deleted.
EXP_SNAPSHOT_FRAG = CAP_PUBLISH_FRAG
EXP_SNAPSHOT_END = 0x10D32850
# RETIRED trace fragment boundaries (zero gaps, no code;
# kept for build_loader placement/assert references only.
# The gaps themselves must stay zero in the image):
TRACE_FRAG_E = 0x10D3279A       # display-wrap padding gap
TRACE_FRAG_G = 0x10D497A2       # apex tail gap
TRACE_SCAN = 0x10D32850       # former EXIF tables area;
                                # stable_write follows it
# Functional fragments (slow_tier_host assemble_fragments):
STABLE_WRITE = 0x10D328D4       # ..0x10d328f0
STABLE_WRITE_END = 0x10D328F0
TIER_OF_TV = 0x1002F498         # shared tier lookup, EXT_TAB
                                # packed 40B frees f498..f4c0;
                                # code is 28B, tail stays zero
QREJECT_FRAG = 0x10D497C8
RETAIN_FRAG = 0x10D497E0
# Apex us/ns shared pass tail (2026-12-15): cross-multiply
# nominal lookup outgrew the apex chunk; the pass landing
# selector (cmp ip kind, b.w stock entry+6) lives in the
# sound-host tail gap 0x10d49ff0..0x10d49ffc (stock zero,
# before the C-cave last word at 0x10d49ffc; build asserts
# stock-zero and no overlap with the sound chunk).
APEX_PASS_TAIL = 0x10D49FF0
APEX_PASS_TAIL_END = 0x10D49FFC
CAP_HEADERS_FRAG = 0x1002F4C0   # A gap after EXT_TAB (64B)
# Retired fragment ranges: the cap-headers gap IS the stable
# alias window's EG backing (STABLE_ALIAS_EG, 64B) -- image
# bytes stay zero, runtime-only.  The v18 event-bus wrapper
# sat here 2026-12-16..19 and froze the camera when extended
# exposure was switched on (see STABLE_ALIAS above); it now
# lives in the B cave (input_host.EVENT_WRAP).  build_loader
# asserts this range zero via the alias ledger.
RETIRED_RANGES = (
    (CAP_HEADERS_FRAG, 0x1002F500),
)
