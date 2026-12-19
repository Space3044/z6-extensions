#!/usr/bin/env python3
"""HUD host API in firmware (Z7II architecture, 2026-12-17).

Rework of the 2026-12-16 timer design after the real-camera
menu shutter-protection incident (batch-20261217-hud-menufix.md;
root cause inferred, not proven: a foreign 250 ms timer chain
calling stock visible/commit while the menu was active).  The
model now mirrors the Z7II pixel-shift calibration HUD
(ref-z7ii-pixel/pixel_shift/calibration_hud.h + capture.c):
the producer only publishes, the stock GUI path renders.

  * Producer hud_show/update/clear: validate + copy the text
    into the inactive of two state buffers, dmb, then ONE
    atomic publish-word store (bit0 desired, bit1 buffer
    index, bits2.. generation).  Identical republish (same
    owner/flags/timeout/text while desired) is a no-op: no
    copy, no generation bump, deadline not refreshed.  Zero
    stock GUI calls, zero timer arm -- timer 0x18 and the
    whole render/check callback chain are deleted.
  * Render/update/expire/re-assert run in the stock GUI
    path: the mount/commit entry 0x102f435a is hooked (4B
    b.w to hud_commit_wrap in the F cave).  The wrapper runs
    hud_dispatch BEFORE the stock body, then replays the
    covered instructions (ldr r0,=0xc18237e6 -- the literal
    the stock ldr pc-relative loads -- and push {r4,lr}) and
    re-enters at entry+4.  We never call commit ourselves;
    the stock commit traverse paints what dispatch set up.
    Dispatch is idempotent (2026-12-18: an unchanged
    visible banner is re-asserted and re-dirtied every
    commit, never early-outed on a clean dirty bit; see
    the EVF switch round at the end of this header).  Expiry is a tick
    compare at dispatch (stock tick 0x104026c0, deadline =
    first-render tick + timeout_ms, signed difference);
    expiry hides by field writes and CAS-clears the desired
    bit iff the publish word is unchanged.  A stock refresh
    that hid the widget is re-asserted by field writes only.
  * Menu hide runs in the traverse entry 0x102973be hook
    (wrapper replays push.w {r3-r8,sb,lr}, re-enters +4):
    if the widget is visible and the page-stack context is
    the menu root, it writes +0x28=0 / +0x44 dirty (widget
    and parent) only -- no stock calls -- and marks the
    banner context-hidden so the next commit dispatch after
    leaving the menu re-renders it.  Playback (type-3) is
    NOT menu context: calibration progress must show there.
  * Consumer copy: dispatch copies the published buffer to
    a render buffer and re-reads the publish word; if a
    producer published again mid-copy it retries (bounded),
    so a torn text is never rendered.

Widget/content mimic Z7II exactly where the Z6 slot
mechanism allows, EXCEPT geometry (fourth round below:
Z7II's 360-wide rect cannot hold our 36px monospace slot
text): geometry (90,70)-(630,104) mirrored at
+0x98/+0x9c, +0x18=0 (centred), +0x2c=1, +0x38=1,
+0x34=0x1000, +0x3c=2 (transparent), +0x40=0, id 0x240c,
text slot 264, cloned from the wid-0x32 entry-2 template
and attached to all three shooting roots (Z6 has three
mode roots; Z7II has one).  Validation vs the Z6 template:
the entry builder writes +0x34=0/+0x38=1/+0x3c=0/
+0x40=0x2ed and the 4-word block +0x34..0x40 is managed
by the stock setter 0x104bf846 as plain values (0x8000 =
keep), no pointer dereference; +0x34=0x1000 is already
real-camera proven in the previous HUD, +0x38=1 matches
the builder.  +0x3c=2/+0x40=0 and +0x2c=1/+0x18=0 are
Z7II values not yet proven on the Z6 painter (visual
risk: text appearance / rectangle clearing, checked on
camera).  The +0x98/+0x9c mirror is skipped if the
template's +0x4c is the traverse function (container),
where +0x9c is the child-list head.  Visible show/hide
are direct +0x28/+0x44 writes, exactly what the stock
visible setter 0x104bf7a2/0x104bf7b6 does (disassembled).

Kept from the proven Z6 mechanism: kind (+0xc) 3 for
UTF-16 slot text / 2 for ASCII, font byte written AFTER
the UTF-16 slot write (the writer recopies the style
record and resets it), zh-CN (lang 26) Simplified font 2,
every other language English font 19.  Since the font-size
round at the end of this header, ASCII also routes through
style 111 (the record this host owns), not stock style 2,
so resizing a banner never resizes stock text.  Language is
read at render time; since 2026-12-17 (below) the rendered
language is part of the rendered identity, so a switch
forces a full slot rewrite at the next commit.

Placement: F cave 0x111e24b6..0x111e2db0 as before; code
at 0x111e24c0, budget to 0x111e2dac.  Hook sites
0x102f435a / 0x102973be are edit-forbidden (merged span);
their bytes are in resident_id.

API (fixed-address 4B stubs at BASE; 0 OK / 1 ERR_BUSY /
2 ERR_BAD / 3 ERR_STATE):

  hud_show(desc)          claim owner + publish show
  hud_update(token, desc) same-owner publish replace
  hud_clear(token)        publish hide
  hud_version()           -> 4 (publish-only; geometry v2,
                            EVF/HDMI v3, font tiers v4 --
                            rounds below, in order)
  hud_state()             -> packed state or -1 (no block)
    byte0 last_err, byte1 visible (0 hidden / 1 shown /
    2 context-hidden), byte2 desired, byte3 generation

desc (32B, host copies the text; caller may reuse/free it):
  +0  u32 size_version  low16=size>=32, high16=1
  +4  u32 token         owner identity (package state ptr)
  +8  u32 flags         bit1 text is {zh-CN, en} UTF-16 ptr
                        table; bit2 text is ASCII; neither =
                        single UTF-16 string for both langs
  +12 u32 timeout_ms    0 = until clear/update, else
                        500..30000 (expiry at dispatch)
  +16 const void *text
  +20..31 reserved (never read)
  +32..43 geometry, only when size >= 44 (API v2, below;
          geom_flags bits10-11 = font tier, v4 round below)

Text limits (whole-request reject, never truncated):
UTF-16 1..32 units + terminator, no control units (the
UTF-16 slot writer itself clamps display at 24 units;
plain-ASCII English goes through the 32-char ASCII slot,
which is how Z7II's 26-char "Calibration capture failed"
fits); ASCII 1..32 printable chars + terminator.

State parasitises the retired diag area of the menu block
(8272..9215, 944B; diag_layout spare, no firmware writer):
publish/owner/rendered/visible/last_err/attached/root/
deadline, two publish buffers + one render buffer
(flags/timeout/zh/en/ascii, 192B stride), cloned widget.

Promptness: rendering is event-driven by stock commits.
During calibration analysis, if the stock GUI does not
commit, a published banner update waits for the next
commit -- it can lag or be coalesced (only the latest
publish is ever rendered).  This is the Z7II trade-off
accepted here; the timer chain that forced updates is
exactly what was deleted.

2026-12-17 camera fixes (focal bleed + banner never
expiring when static):

  * Clone cache pointer: the wid-0x32 template IS the
    focal-length widget.  The 0x11c clone kept +0x60
    (text layout/cache object) pointing at the focal
    widget's cache, and the stock painter 0x1048a298
    draws a valid cache as-is -- whichever widget painted
    first, the other showed its text (plus dangling /
    double-free hazard).  The clone now zeroes +0x60
    before attach (binder/invalidate are null-safe, the
    painter lazily allocates; stock text init 0x1048a0e0
    is NEVER called on the clone -- it would free the
    focal cache) and mirrors geometry at +0x58/+0x5c as
    well as +0x98/+0x9c.
  * Expiry wake: expiry was only evaluated at commit
    dispatch, so a static scene / playback with no commit
    never cleared the banner.  Setting a deadline now
    also arms a ONE-SHOT stock timer (timeout+100 ms,
    survive mark) whose callback only posts the stock
    redraw event (0x10409104 + 0x1040915c(obj,4) =
    GuiWcEv1 bit2; stock precedents 0x103264ce coalesce
    and 0x1037018e 50 ms do exactly this) -- no GUI call,
    no commit call, no periodic chain.  The active window
    loop waits on GuiWcEv1 with the nearest-timer timeout
    (0x10408ffa), dispatches timers (0x10408f68), then
    bit2 -> page event 5 plus the unconditional event
    0xb, so the stock refresh/commit runs dispatch and
    the existing tick expiry hides the banner.  A
    generation word (the publish word armed for) guards
    the callback: newer publish / clear / menu-hidden /
    already-expired = no post, a new banner is never
    cleared; render stops our old timer first (slot-cb
    checked), menu hide / hide / expiry cancel it, and an
    early fire (tick skew) re-arms for the remainder.
    Producer stays publish-only (no timer call there);
    publish-time posting is deliberately NOT done.
    Timer id 0x1a, not the old HUD 0x18: the full stock
    scan shows 0x18 is stock (0x10403892, 50 ms deferred
    GuiWcEv1 0x20000 post, four window callers) -- a 3.1 s
    occupation would drop those posts.  0x1a is in the
    scan's free set and unused by our hosts/packages.
  * Placement: the F cave had 6B left.  The deadline
    block moved out of dispatch and the whole expiry
    fragment (set/cancel/callback) lives in the D-cave
    gap 0x1115bd90.. (354B between the sound trigger and
    shutter wrap, code-proven cave, resident + edit-
    forbidden as before); the F cave only gains the clone
    fix and 4B bl calls.  No feature cut.

2026-12-17 camera fixes, second round (English / second
banner not showing; PIXEL texts and the ASCII kind-2 path
audited innocent):

  * Attachment never rechecked: S_ATTACHED stayed 1
    forever, so a stock language/scene rebuild that
    cleared a root child list left every later render
    writing the slot of a widget no root paints, until
    reboot.  Every full render now re-finds 0x240c under
    the current root (stock find 0x10297456) and, if
    missing, re-attaches the three roots with the clone
    path's find-dedup.  The commit early-out still does
    no find (no stock GUI call per commit); a detached
    widget is repaired at the next full render, which a
    language switch / new publish / menu return all force.
  * Language outside the identity: identical republish
    was a no-op and hd_shooting early-out/re-assert/rebind
    never rewrote the slot, so the old language (or a
    hidden widget) survived a switch.  S_LANG (+44)
    records what the slot was written in (0 ASCII-flags /
    1 non-zh / 2 zh, recorded past every failure check);
    dispatch treats a changed language as unrendered
    (full write, before re-assert), and a dedup hit with
    a changed language still bumps the generation.  The
    producer's only stock call is that property read on a
    dedup hit with S_LANG nonzero -- no GUI, no timer.
  * Placement: F cave had 6B, D fragment 10B.  The repair
    fragment (224B) lives in the E-cave tail
    0x111f9c60.. (1335B stock-zero after the 119 pair
    table; same language-padding class, already inside
    resident_id and the edit-forbidden span, EG section
    executable like D/F).  F only gains three 4B bl calls
    and loses the inlined language test / parent stores
    (2276B, 8B free).  No 250 ms timer, English stays
    ASCII kind 2, no text change.

2026-12-17 camera fixes, third round (R/r residue + clear
wake; batch-20261217-hud-residue-clear.md):

  * Residue: English "Ready: press shutter" left its R
    and r around every narrower banner.  Stock text paint
    0x10386f88 (ctor 0x103873a2) clears the old +0x10
    rect only when 0x104ed3f0(+0x3c, bg desc) == 0 --
    true for our transparent +0x3c=2/+0x40=0 ONLY if
    +0x90 is 0 (else the bg desc comes from inherited
    +0xc4/+0xc8) -- and +0xb4 auto-size shrinks +0x10 to
    the measured text, so a narrower banner fills/clears
    a narrower rect.  Z7II starts from a FRESH zeroed
    pool object; we clone the live focal widget and kept
    its paint state (+0x24/+0x90/+0xa0..+0xac/+0xb4/
    +0xbc/+0xc4/+0xc8/+0xcc/+0xec/+0xf0).  Every full
    render now resets those to the fresh-object values
    and re-asserts the full banner rect at +0x10/+0x58
    (+0x98 unless container) and +0x3c=2/+0x40=0, so
    the stock painter clears the whole banner every
    paint.  Which inherited field(s) were live on camera
    is not statically provable; the reset covers all of
    them.  No delay, no timer, no text change.
  * Clear wake: hud_clear was publish-only, so a static
    scene with no stock commit kept the banner on screen
    (the expiry timer deliberately does not post for a
    cleared generation).  A clear that actually drops
    the desired bit now posts the same stock redraw
    event as the expiry callback (GuiWcEv1 bit2, RTOS
    flag set, no GUI call); dispatch at that commit
    hides field-only.  Show/update stay publish-only.

2026-12-17 camera fixes, fourth round (R/r STILL there on
d1815641; hud-residue-rootcause2.md + hud-english-width.md):

  * The text was wider than the box, not un-erased inside
    it.  English ASCII slot style 2 = font 19, 36px,
    tracking 2, monospace half-width: every character
    steps 20 UI units, a string is 20n-2 wide (font table
    read + QEMU stock-painter calibration).  "Ready: press
    shutter" = 398 in a 360 rect; stock text paint does
    not clip, centred overflow expands the text rect
    symmetrically (0x1048aca6), so it landed 161..559 with
    the whole R and r OUTSIDE 180..540, while both stock
    erases only ever clear the widget rect.  The third-
    round reset was working -- the inside was clean --
    its premise (text fits) was wrong.  16 of 24 English
    text groups overflowed; widest "Calibration capture
    failed" 518, widest zh 398 (38/han + 20/ASCII - 2).
  * Rect widened to (90,70)-(630,104), 540 wide, centre
    still x=360, in BOTH writers (clone init and the
    per-render reset).  540, not 560 (80..640): 518 leaves
    11/side (anti-aliasing is 1-2), and the transparent
    erase is the cost -- in the QEMU stock shooting frame
    the RAW label ink starts at x~621 and runs to y~75, so
    630 nibbles about half as much of its bottom edge as
    640 would (the no-card icon, x~90..125 to y~77, is
    reached by either; touch/i icons start at y~128, well
    below).  Any symmetric rect covering 518 touches
    those bottom edges, so the camera gate must look at
    both sides; dynamic width is the fallback only if the
    camera shows icons eaten and not coming back.  The
    reset stays, and now also zeroes the second erase's
    expansion halfwords +0xd2/+0xd4/+0xd6/+0xd8 (u16
    left/top/right/bottom, painter 0x1038711c..50;
    +0xd0/+0xd1 border bytes and +0xda on are NOT touched)
    so the erased geometry is exactly the rect.  Vertical
    is unmeasured (36px text in a 34-high rect, p/g
    descenders): camera gate, not claimed fixed.
  * Text width is now a build assert where the texts live
    (make_menu_host_patches.py: every PIXEL HUD text, zh
    and en, <= 540, offenders listed).  The API still
    accepts 32 ASCII chars (638) from a hypothetical
    future package -- that package would residue; the
    assert covers the only HUD producer that exists.

2026-12-17 API v2 (user: no PIXEL-sized constant in firmware;
loader-research/hud-api-v2-host.md).  The fixed 540 rect is
gone from the render path.  hud_version() -> 3.

  * desc size >= 44 adds geometry at +32 (size 32 = all
    defaults, +20..31 still never read -- PIXEL's stack desc
    leaves them uninitialised): +32 u32 geom_flags (bit0
    has_x, bit1 has_y, bit2 has_w, bit3 has_h, bits8-9
    anchor 0 centre / 1 left / 2 right, rest must be 0),
    +36 u16 x, +38 u16 y, +40 u16 w, +42 u16 h.  Defaults
    x=360 centre, y=70, w=auto, h=34.  Anchor is geometry
    we compute (which edge/centre of the rect sits at x);
    stock +0x18 stays 0, so text is centred in the rect --
    unproven stock align values are not invented.
  * The host measures the text itself, in the language
    actually rendered: ASCII unit 20, non-ASCII 38
    (font-table advances + tracking, hud-english-width.md),
    auto rect width = sum - 2 + 24 padding.  A requested
    width is a minimum: effective = max(w, auto), so text
    can never overflow the erased rect again.  Producer
    rejects (ERR_BAD, whole request) unknown geom bits,
    anchor 3, x>720, y>479, w 0 or >720, h outside
    34..160, and any supplied language whose auto width
    exceeds 720 (e.g. 19 han); the rect is then shifted
    (clamped) into 720x480 at render.  Geometry is part
    of the publish buffer (+180, 12B) and of the identical-
    republish compare.
  * Erase != text rect, stock painter 0x10386f88
    disassembled: with +0xb4=0/+0xec=0/+0xa4 rect zero/
    transparent, both erases (0x10387056, 0x1038716a) use
    +0x10 (+0xd2.. expansion zeroed), while the text rect
    is taken from +0x98 at 0x10387312 (right/bottom
    clamped to the surface); hidden paint erases +0x10
    and draws nothing.  +0x58 is read only on the +0xb4
    auto-size path we keep off.  So every full render sets
    +0x10 = bounding union of the previous rendered rect
    (state +48, kept across hide/clear) and the new rect,
    +0x58/+0x98 = the new rect, and stores the new rect.
    One stock commit erases old+new and paints the new
    text centred in its own rect: long->short, short->long,
    language switch and moves leave no residue of ours,
    with no timer, no second commit, no GUI call added.
    Cost, stated: a far move erases the bounding rectangle
    once, so stock info between the two places waits for
    its own dirty repaint; same-row width changes (the
    normal case) erase only the wider rect.  Vertical is
    still unmeasured: h may not go below the proven 34.
  * Placement: producer geometry/validate/dedup and render
    geometry live in the E-cave fragment (was 390B of
    1324); the F cave loses its inlined dedup compare and
    gains one bl, so it shrinks.  Clone init still writes
    (90,70)-(630,104) but it is no longer load-bearing:
    ensure_attached overwrites every rect on the same
    render before anything paints.

2026-12-18 EVF/HDMI round (loader-research/evf-hud-B-
firmware.md, stock EG static proof; not camera-verified at
the time -- the EVF banner was later confirmed on camera,
while the HDMI canvas (inferred) and the EVF Chinese layer
stay unverified; see docs/API-EXAMPLES.md).
The three "mode roots" are the three display outputs:
the stock refresh loop sets [0xc18237e6] 0 LCD / 1 HDMI /
2 EVF per commit, roots 0xc201e6a0/e768/e830 carry channel
1/2/4 at +0xc0, and stock itself hangs ONE render object in
every root it has a rect for -- so no new hook, widget, slot
or style.  Shooting-info GUI canvases: LCD 720x480, EVF
1280x960 (layer-size function 0x103fd01e), HDMI 960x540
(strong inference from the 387 entry rects, unverified);
stock keeps same-pixel controls re-laid-out, not scaled.
Three host-side fixes, package contract unchanged (packages
still give 720x480 coordinates, hud_version still 3):

  * Display mode joins the rendered identity (like S_LANG):
    the first surface painted consumed the dirty bit, so a
    switch used to early-out and the banner never appeared
    on the new surface.  A mode change fully re-renders
    (parent, geometry, slot, dirty); root-unloaded fail 7
    records nothing, so the next commit retries.
  * Anchor x / y scale by canvas (rounded; LCD exact
    identity, default EVF centre 640, y 140 -- clear of the
    stock top row), rect width/height unscaled, clamp per
    canvas, 36px style unchanged (stock EVF large text is
    38px; one size keeps measure/erase maths shared).
    Chinese kind 3 on the EVF shooting layer is same-path
    statically, camera gate pending.
  * Previous rect per mode (3x8B) + a live-surface mask
    (S_DISP, the old write-only root word; buffers moved
    64 -> 72, widget 648, 12B state spare): erase unions
    never cross surfaces, and clear/expiry erase each
    surface the banner was painted on exactly once.
    Same-display hide keeps +0x10, so LCD union behaviour
    is byte-for-byte the old semantics.  A same-publish
    display re-render does not restart the timeout (dual
    output alternates every refresh).  Known narrow corner,
    deliberately not special-cased: EVF+HDMI subset refresh
    temporarily runs mode 0 with root 0 re-pointed to HDMI
    (0x102f81ec); dispatch then renders LCD geometry there,
    as stock's own subset controls do.

  Placement: F was 98B free, E 42B.  E branches/push/pop
  are now relaxed (internal labels only, no absolute bl in
  the fragment) and F push/pop relaxed, but F BRANCHES STAY
  .w: keystone relaxation of narrow branches mis-encodes
  absolute `bl #addr` targets in the same assembly (observed
  EXPIRE_CANCEL off by 4; check_branches catches it).  Do
  not strip .w from F branches.  D fragment untouched.

2026-12-18 EVF switch fix (camera: LCD banner -> EVF none
-> LCD none, fdbd0bf9; evf-hud-fault-A-stock-switch.md +
evf-hud-fault-B-host-audit.md; not camera-verified when
written, EVF banner later confirmed as above).
Stock switch does not tear the scene down, detach the
widget or skip commit: eye-sensor switching runs a GUI
migration outside commit (0x103e98d4: layer clear, root
channel re-point, dirty-all, direct traverse), then
flush/present, then the event-driven shooting refresh.
The structural fault was ours: identity/mode were recorded
BEFORE painting and stock traverse clears the dirty bit
unconditionally after calling the painter (0x10297402,
whatever surface the pixels reached), so one lost first
paint (cleared/overwritten after, surface not ready or
clamped, or starved behind a traverse abort) consumed
dirty + identity together and every later commit
early-outed forever -- on both displays.  Stock controls
survive because every refresh re-evaluates and re-dirties
them; the banner now does the equivalent, with no delay,
retry timer, switch hook or second widget:

  * Desired + shooting context + unchanged identity/mode:
    EVERY commit dispatch re-asserts the current root as
    parent, this mode's stored rect at +0x10/+0x58/+0x98,
    binder + cache invalidate (the old dirty-only path),
    visible + widget/root dirty.  The stock traverse
    repaints it that round, whatever happened to the last
    paint.  Mode/text/language changes still full-render
    first, so geometry is applied before any re-assert.
    Mode > 2 paints nothing stock-side either (commit
    returns at 0x102f43a6), so dispatch leaves it alone.
  * Erase cost is bounded by construction: the union rect
    lives in +0x10 only for the full-render paint that
    changed text/geometry/mode; a re-assert first rewrites
    +0x10 to the current rect alone, so the per-round
    erase is the banner box itself, never the old+new
    union nibbling side icons every commit.  Trade-off,
    stated: if that one transition paint itself was lost
    while the old pixels survived on the presented surface
    (not the switch-clear shape), old residue outside the
    new rect can wait for the next full render.  Per-round
    cost is one small rect erase + text layout, 2-4 commits
    per event-driven refresh, the same erase-then-paint
    stock text does; flicker/icon nibbling are camera-gate
    items, not claimed away.
  * The shared +0x60 text cache is NOT zeroed per round:
    the painter lazily allocates it, so dropping the
    pointer every commit would leak pool objects, and no
    evidence names a polluted field.  The stock invalidate
    already called here (0x1048a38e: cache+0xd8=1,
    +0xdc=0) forces layout rebuild on the next paint,
    which is the evidenced safe equivalent.  Inherited
    fields the painter itself resolves and writes back
    (+0x34/+0x38 etc.) are likewise left alone; the
    fresh-object reset stays where it was, full render.
  * Invisible stays quiet: clear/expiry/menu paths are
    untouched (live mask erases each surface once, menu
    hide + return full-render, timeout not reset by a
    switch or by re-asserts -- re-assert touches no
    deadline), and a hidden banner is never re-dirtied.
  * Placement: the early-out/re-assert/rebind trio
    collapses to one path, so F shrinks; the geometry
    re-assert leaf lives in the E fragment behind a sixth
    stub (existing stub addresses unchanged).
    check_branches now also checks F conditional branches
    (the blind spot the fault audit found).

2026-12-18 font size tiers.  hud_version() -> 4; descriptor
version and size unchanged.  Evidence: the stock style table
(ROM 0x11eb6380, 112 x 16B, {font, px, tracking, scale, ...})
holds font 19 at 28px/tracking 2 (style 3), 36/2 (style 2,
our default) and 44/0 (style 27); the slot writers
0x103fe810/86c copy a style record to the GLOBAL runtime
table 0xc201af74+style*16 (bytes 2/3 swapped: +1 px, +2
scale, +3 tracking) and the painter 0x10489f56 reads px
from there.  Glyphs are quadratic outlines in 2048 units/em
(font 2 included, extended glyphs too), advances ASCII
1024 / wide 2048, so every size is real outline scaling,
not a bitmap tier.  Because the runtime table is global,
resizing stock style 2 would resize stock text: the HUD
therefore routes ASCII through style 111 as well (the
record this host and the menu host already own) and writes
font + px after every slot write, tracking 2 and scale 100
at every tier.  CORRECTED same day, camera fault: "the menu
rewrites its slots on entry" was false for preview / last-
page entry in the same language, which builds widgets from
the existing slots -- an ASCII distance banner (font 19,
28px) left the shared record patched and the Chinese menu
came up tofu.  The menu page getter now restores the menu
record before returning any own page, and the banner
re-assert rewrites its own font+px every commit
(menu_host.py docstring has the contract).

  * geom_flags bits10-11: 0 default 36 / 1 small 28 / 2
    large 44 / 3 ERR_BAD.  Size-32 and old size-44
    descriptors (bits 0) are byte-for-byte the old
    behaviour.  The producer normalises px into the
    published flags bits16..23, so measure, geometry,
    render and the identical-republish compare read one
    word: a size-only change publishes and full-renders,
    and the union erase covers the old rect.
  * Measure steps px/2+2 (ASCII) / px+2 (wide): 16/30,
    20/38, 24/46; auto width over 720 still rejects the
    whole request, so large accepts less text and small
    more (slot unit limits unchanged).  Default height
    px-2 (26/34/42, the proven 34-for-36 relation;
    vertical ink still unmeasured), explicit h must be
    px-2..160.  EVF/HDMI anchor scaling is unchanged and
    still does not scale rect or px, so a banner fitted
    to an LCD row sits proportionally, not pixel-exact,
    on the EVF.
  * Placement: F +12B (20 free), E +9B net (13 free) after
    equivalent narrow encodings (geometry pointer in
    publish_check, narrow fresh-object zero stores).
    Not camera-verified: 28/44px ink, descenders and the
    style-111 ASCII path are a camera gate.
"""
import menu_host

F_CAVE_BASE = 0x111E24B6     # stock-zero language padding gap
F_CAVE_END = 0x111E2DB0      # next language offset table
BASE = 0x111E24C0            # code start (10B zero head margin)
END = 0x111E2DAC             # last word stays zero (pointed at)
SHOW = BASE
UPDATE = BASE + 4
CLEAR = BASE + 8
VERSION = BASE + 12
STATE_Q = BASE + 16
COMMIT_WRAP = BASE + 20      # fixed-size wrapper, asserted
TRAVERSE_WRAP = BASE + 46    # BASE+20 + 26B commit wrapper
COMMIT_HOOK = 0x102F435A     # mount/commit entry
COMMIT_HOOK_OLD = bytes.fromhex("ff4810b5")  # ldr r0,[pc,#0x3fc]
                                             # + push {r4,lr}
COMMIT_REENTRY = COMMIT_HOOK + 4
TRAVERSE_HOOK = 0x102973BE   # GUI traverse entry
TRAVERSE_HOOK_OLD = bytes.fromhex("2de9f843")  # push.w {r3-r8,sb,lr}
TRAVERSE_REENTRY = TRAVERSE_HOOK + 4
STATE_OFF = 8272             # menu block retired diag area
STATE_SIZE = 944             # 8272..9215 (diag_layout spare)
MAGIC = 0x5548365A           # 'Z6HU'

# state field offsets (from STATE_OFF)
S_PUBLISH, S_OWNER, S_RENDERED, S_VISIBLE = 4, 8, 12, 16
S_LAST_ERR, S_ATTACHED, S_DISP = 20, 24, 28  # byte0 last
# full-render display mode, byte1 live-surface mask (was a
# write-only root pointer, EVF round)
S_DEADLINE, S_HAS_DEADLINE = 32, 36
S_TIMER_GEN = 40             # publish word timer armed for
S_LANG = 44                  # rendered lang: 0 n/a, 1 en, 2 zh
S_PREV_RECT = 48             # 3 x 8B last rect per display
# mode (0 LCD / 1 HDMI / 2 EVF), 0 = none
CANVASES = ((720, 480), (960, 540), (1280, 960))  # HDMI
# 960x540 is a strong inference, LCD/EVF firmware-proven
GEOM_HAS_X, GEOM_HAS_Y = 1, 2
GEOM_HAS_W, GEOM_HAS_H = 4, 8
GEOM_ANCHOR_SHIFT = 8        # 0 centre / 1 left / 2 right
GEOM_SIZE_SHIFT = 10         # 0 36px / 1 28px / 2 44px, 3 bad
HUD_PX = (36, 28, 44)        # stock font-19 style 2/3/27 sizes
SCREEN_W, SCREEN_H = 720, 480
HUD_PAD = 24                 # auto width = text - 2 + pad
HUD_DEFAULT_X, HUD_DEFAULT_Y, HUD_DEFAULT_H = 360, 70, 34
REPAIR_FRAG = 0x111F9C60     # E-cave tail after pair table
REPAIR_FRAG_END = 0x111FA18C  # E cave end (next language table)
LANG_CHANGED = REPAIR_FRAG       # stubs: changed/prepare/ensure
LANG_PREPARE = REPAIR_FRAG + 4
ENSURE_ATTACHED = REPAIR_FRAG + 8
POST_REDRAW = REPAIR_FRAG + 12
PUBLISH_CHECK = REPAIR_FRAG + 16
REASSERT_GEOM = REPAIR_FRAG + 20
EXPIRE_FRAG = 0x1115BD90     # D-cave gap (trig..shutter)
EXPIRE_FRAG_END = 0x1115BEE8  # input_host.SHUTTER_WRAP
EXPIRE_SET = EXPIRE_FRAG         # stubs: set/cancel/cb
EXPIRE_CANCEL = EXPIRE_FRAG + 4
EXPIRE_CB = EXPIRE_FRAG + 8
EXPIRE_TIMER_ID = 0x1A       # stock-scan free (not 0x18)
EXPIRE_SLOT = 0xC200D7F0 + EXPIRE_TIMER_ID * 0x18
S_BUF0, S_BUF1, S_RBUF, S_WIDGET = 72, 264, 456, 648
BUF_STRIDE = 192
# buffer layout: +0 flags, +4 timeout, +8 zh[68], +76 en[68],
# +144 ascii[36], +180 geometry 12B (flags, x|y<<16, w|h<<16)
B_FLAGS, B_TIMEOUT, B_ZH, B_EN, B_ASCII = 0, 4, 8, 76, 144
B_GEOM = 180
assert S_BUF1 == S_BUF0 + BUF_STRIDE
assert S_RBUF == S_BUF1 + BUF_STRIDE
assert S_WIDGET == S_RBUF + BUF_STRIDE
assert S_PREV_RECT + 24 <= S_BUF0
assert S_WIDGET + 284 <= STATE_SIZE  # 932, 12B spare

_GETSTATE = menu_host.F_GETSTATE
_LANG_GET = 0x10409234
_TICK = 0x104026C0
_FIND = 0x10297456
_ATTACH = 0x10297446
_SLOT_ASCII = 0x103FE810
_SLOT_UTF16 = 0x103FE86C
_BINDER = 0x103FDFF8
_INVAL = 0x104ED3B2
_TRAVERSE_FN = 0x102973BF    # container +0x4c value
_TIMER_START = 0x10408ED8    # (id, ms, cb|1) -> 1 ok / 0 busy
_TIMER_STOP = 0x10408F12
_TIMER_SETEXTRA = 0x1040904A  # survive clear-all mark
_REDRAW_OBJ = 0x10409104     # GuiWcEv1 getter
_REDRAW_POST = 0x1040915C    # post(obj, bit)


def _call(addr):
    """movw/movt/blx r3 to a stock/host address (F cave is out
    of bl range of the A cave and most stock code)."""
    a = addr | 1
    return (f"    movw r3, #0x{a & 0xFFFF:04x}\n"
            f"    movt r3, #0x{a >> 16:04x}\n"
            f"    blx r3\n")


def _udiv(rd, rn, rm):
    """udiv rd, rn, rm as .byte (keystone lacks udiv; the
    instruction is stock/package-proven on this CPU)."""
    b = (0xFBB0 | rn).to_bytes(2, "little") + \
        (0xF0F0 | (rd << 8) | rm).to_bytes(2, "little")
    return "    .byte " + ", ".join(str(x) for x in b) + \
        f"  @ udiv r{rd}, r{rn}, r{rm}\n"


_WRAP_ASM = f"""
hud_commit_wrap:
    push.w {{r0, r1, r2, r3, lr}}
    bl hud_dispatch
    pop.w {{r0, r1, r2, r3, lr}}
    movw r0, #0x37e6
    movt r0, #0xc182
    push {{r4, lr}}
    b.w #{COMMIT_REENTRY:#x}
hud_traverse_wrap:
    push.w {{r0, r1, r2, r3, lr}}
    bl hud_traverse_hide
    pop.w {{r0, r1, r2, r3, lr}}
    push.w {{r3, r4, r5, r6, r7, r8, sb, lr}}
    b.w #{TRAVERSE_REENTRY:#x}
"""

_ASM = f"""
    b.w hud_show_i
    b.w hud_update_i
    b.w hud_clear_i
    b.w hud_version_i
    b.w hud_state_i
{_WRAP_ASM}hud_version_i:
    movs r0, #4
    bx lr
hud_state_i:
    push {{r4, lr}}
    bl hud_get_state
    cmp r0, #0
    beq.w hst_none
    ldrb r0, [r4, #20]
    ldrb r1, [r4, #16]
    orr.w r0, r0, r1, lsl #8
    ldr r1, [r4, #4]
    mov r2, r1
    and.w r1, r1, #1
    orr.w r0, r0, r1, lsl #16
    lsr r1, r2, #2
    and.w r1, r1, #0xff
    orr.w r0, r0, r1, lsl #24
    pop {{r4, pc}}
hst_none:
    movs r0, #-1
    pop {{r4, pc}}
hud_get_state:
    movs r2, #1
    b.w hud_state_common
hud_peek_state:
    @ consumer: never initialises; no magic = no-op.
    movs r2, #0
hud_state_common:
    @ r2 = init magic if zero (producer) / peek (consumer)
    @ -> r4 = hud state, r0 = r4 or 0.  Preserves r5-r11.
    push {{r5, lr}}
    mov r5, r2
{_call(_GETSTATE)}    cmp r0, #0
    beq.w hgs_none
    movw r4, #{STATE_OFF}
    add r4, r0
    ldr r0, [r4]
    movw r1, #0x{MAGIC & 0xFFFF:04x}
    movt r1, #0x{MAGIC >> 16:04x}
    cmp r0, r1
    beq.w hgs_ok
    cmp r0, #0
    bne.w hgs_none
    cmp r5, #0
    beq.w hgs_none
    str r1, [r4]
hgs_ok:
    mov r0, r4
    pop {{r5, pc}}
hgs_none:
    movs r0, #0
    pop {{r5, pc}}
hud_check_text:
    @ r0 = text, r1 = unit step 1/2, r2 = ascii flag
    @ -> r0 = len 1..32 or -1.  Clobbers r1-r3, r12.
    cmp r0, #0
    beq.w hct_bad
    movs r3, #0
hct_loop:
    cmp r3, #33
    bhs.w hct_bad
    cmp r1, #2
    beq.w hct_u16
    ldrb r12, [r0]
    b.w hct_have
hct_u16:
    ldrh r12, [r0]
hct_have:
    cmp r12, #0
    beq.w hct_done
    cmp r12, #0x20
    blo.w hct_bad
    cmp r2, #0
    beq.w hct_next
    cmp r12, #0x7f
    bhs.w hct_bad
hct_next:
    add r0, r1
    adds r3, #1
    b.w hct_loop
hct_done:
    cmp r3, #0
    beq.w hct_bad
    mov r0, r3
    bx lr
hct_bad:
    movs r0, #-1
    bx lr
hud_copy_text:
    @ r0 = dst, r1 = src, r2 = unit step; incl terminator.
    cmp r2, #2
    beq.w hcp_u16
hcp_ascii:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne.w hcp_ascii
    bx lr
hcp_u16:
    ldrh r3, [r1], #2
    strh r3, [r0], #2
    cmp r3, #0
    bne.w hcp_u16
    bx lr
hud_buf_ptr:
    @ r4 = state, r0 = publish word -> r0 = its buffer ptr.
    lsr r0, r0, #1
    and.w r0, r0, #1
    movs r1, #{BUF_STRIDE}
    mla r0, r0, r1, r4
    add.w r0, r0, #{S_BUF0}
    bx lr
hud_show_i:
    movs r2, #0
    b.w hud_show_common
hud_update_i:
    cmp r1, #0
    beq.w hup_bad
    ldr r3, [r1, #4]
    cmp r3, r0
    bne.w hup_bad
    mov r0, r1
    movs r2, #1
    b.w hud_show_common
hup_bad:
    movs r0, #2
    bx lr
hud_show_common:
    @ r0 = desc, r2 = 0 show / 1 update.  Publish-only:
    @ validate, copy to inactive buffer, dmb, one publish
    @ store.  No stock GUI calls, no timer.
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    mov r5, r0
    mov r6, r2
    cmp r5, #0
    beq.w hsc_bad
    tst.w r5, #3
    bne.w hsc_bad
    ldr r0, [r5]
    uxth r1, r0
    cmp r1, #32
    blo.w hsc_bad
    lsr r0, r0, #16
    cmp r0, #1
    bne.w hsc_bad
    ldr r7, [r5, #4]
    cmp r7, #0
    beq.w hsc_bad
    ldr r0, [r5, #8]
    movw r1, #0xfff9
    movt r1, #0xffff
    tst r0, r1
    bne.w hsc_bad
    cmp r0, #6
    beq.w hsc_bad
    ldr r0, [r5, #12]
    cmp r0, #0
    beq.w hsc_timeout_ok
    movw r1, #500
    cmp r0, r1
    blo.w hsc_bad
    movw r1, #30000
    cmp r0, r1
    bhi.w hsc_bad
hsc_timeout_ok:
    ldr r0, [r5, #8]
    tst.w r0, #4
    bne.w hsc_check_ascii
    tst.w r0, #2
    bne.w hsc_check_table
    ldr r0, [r5, #16]
    movs r1, #2
    movs r2, #0
    bl hud_check_text
    cmp r0, #0
    blt.w hsc_bad
    b.w hsc_state
hsc_check_ascii:
    ldr r0, [r5, #16]
    movs r1, #1
    movs r2, #1
    bl hud_check_text
    cmp r0, #0
    blt.w hsc_bad
    b.w hsc_state
hsc_check_table:
    ldr r0, [r5, #16]
    cmp r0, #0
    beq.w hsc_bad
    ldr r0, [r0]
    movs r1, #2
    movs r2, #0
    bl hud_check_text
    cmp r0, #0
    blt.w hsc_bad
    ldr r0, [r5, #16]
    ldr r0, [r0, #4]
    movs r1, #2
    movs r2, #0
    bl hud_check_text
    cmp r0, #0
    blt.w hsc_bad
hsc_state:
    bl hud_get_state
    cmp r0, #0
    beq.w hsc_state_err
    ldr r8, [r4, #4]
    ldr r0, [r4, #8]
    cmp r6, #1
    beq.w hsc_update_owner
    tst.w r8, #1
    beq.w hsc_claim
    cmp r0, r7
    bne.w hsc_busy
    b.w hsc_claim
hsc_update_owner:
    cmp r0, r7
    bne.w hsc_busy
hsc_claim:
hsc_copy:
    @ inactive buffer = publish index ^ 1
    eor.w r0, r8, #2
    bl hud_buf_ptr
    mov r9, r0
    ldr r0, [r5, #8]
    str r0, [r9]
    ldr r0, [r5, #12]
    str r0, [r9, #4]
    ldr r0, [r5, #8]
    tst.w r0, #4
    bne.w hsc_copy_ascii
    tst.w r0, #2
    bne.w hsc_copy_table
    add.w r0, r9, #{B_ZH}
    ldr r1, [r5, #16]
    movs r2, #2
    bl hud_copy_text
    add.w r0, r9, #{B_EN}
    ldr r1, [r5, #16]
    movs r2, #2
    bl hud_copy_text
    b.w hsc_publish
hsc_copy_table:
    add.w r0, r9, #{B_ZH}
    ldr r1, [r5, #16]
    ldr r1, [r1]
    movs r2, #2
    bl hud_copy_text
    add.w r0, r9, #{B_EN}
    ldr r1, [r5, #16]
    ldr r1, [r1, #4]
    movs r2, #2
    bl hud_copy_text
    b.w hsc_publish
hsc_copy_ascii:
    add.w r0, r9, #{B_ASCII}
    ldr r1, [r5, #16]
    movs r2, #1
    bl hud_copy_text
hsc_publish:
    @ E-cave frag: store + validate geometry (desc +32 when
    @ size >= 44), reject text that can never fit 720, and
    @ the identical-republish compare (text + timeout +
    @ geometry, language identity).  -> 0 publish /
    @ 1 identical no-op / 2 ERR_BAD.  No GUI/timer call.
    bl #{PUBLISH_CHECK:#x}
    cmp r0, #2
    beq.w hsc_bad
    cmp r0, #0
    bne.w hsc_ok
hsc_do_publish:
    str r7, [r4, #8]
    add.w r0, r8, #4
    eor.w r0, r0, #2
    orr.w r0, r0, #1
    dmb sy
    str r0, [r4, #4]
hsc_ok:
    movs r0, #0
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
hsc_busy:
    movs r0, #1
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
hsc_bad:
    movs r0, #2
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
hsc_state_err:
    movs r0, #3
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
hud_clear_i:
    push {{r4, r5, lr}}
    mov r5, r0
    cmp r5, #0
    beq.w hcl_bad
    bl hud_get_state
    cmp r0, #0
    beq.w hcl_state_err
    ldr r0, [r4, #8]
    cmp r0, #0
    beq.w hcl_ok
    cmp r0, r5
    bne.w hcl_busy
    ldr r0, [r4, #4]
    tst.w r0, #1
    beq.w hcl_ok
    add.w r0, r0, #4
    bic.w r0, r0, #1
    dmb sy
    str r0, [r4, #4]
    @ static scene: post the stock redraw event (E frag)
    @ so dispatch hides now, not at some later commit
    bl #{POST_REDRAW:#x}
hcl_ok:
    movs r0, #0
    pop {{r4, r5, pc}}
hcl_busy:
    movs r0, #1
    pop {{r4, r5, pc}}
hcl_bad:
    movs r0, #2
    pop {{r4, r5, pc}}
hcl_state_err:
    movs r0, #3
    pop {{r4, r5, pc}}
hud_valid:
    @ r0 = ptr -> r0 = 1 iff 4-aligned RAM 0xc0000000..cfffffff
    tst.w r0, #3
    bne.w hv_no
    lsr r1, r0, #28
    cmp r1, #0xc
    bne.w hv_no
    movs r0, #1
    bx lr
hv_no:
    movs r0, #0
    bx lr
hud_context:
    @ -> r0 1 shooting/playback / 0 menu only.  Page-stack
    @ root chain; any broken link is live view (empty stack),
    @ never hide on doubt.  RAM reads only, no stock calls.
    @ Playback type-3/phase-1 does NOT hide (calibration
    @ capture/analysis lives there).
    push {{lr}}
    movw r0, #0xf930
    movt r0, #0xc181
    ldr r3, [r0]
    cmp r3, #0
    beq.w hctx_shoot
    mov r0, r3
    bl hud_valid
    cmp r0, #0
    beq.w hctx_shoot
    ldr r2, [r3, #8]
    cmp r2, #0
    beq.w hctx_shoot
    ldr r3, [r3, #0xc]
    cmp r3, #0
    beq.w hctx_shoot
    mov r0, r3
    bl hud_valid
    cmp r0, #0
    beq.w hctx_shoot
    ldr r3, [r3]
    cmp r3, #0
    beq.w hctx_shoot
    mov r0, r3
    bl hud_valid
    cmp r0, #0
    beq.w hctx_shoot
    ldr r1, [r3]
    movs r2, #1
    lsl r2, r2, #16
    adds r2, #2
    cmp r1, r2
    beq.w hctx_menu
hctx_shoot:
    movs r0, #1
    pop {{pc}}
hctx_menu:
    movs r0, #0
    pop {{pc}}
hud_field_hide:
    movs r0, #0
    b.w hud_field_set
hud_field_show:
    movs r0, #1
hud_field_set:
    @ r4 = state, r0 = visible value; field + dirty only
    @ (stock setter semantics), no stock calls.
    @ Clobbers r0-r2.  Pre-clone writes land in the state
    @ widget scratch (parent 0) and are overwritten by clone.
    add.w r1, r4, #{S_WIDGET}
    str r0, [r1, #0x28]
    movs r0, #1
    str r0, [r1, #0x44]
    ldr r2, [r1, #0x48]
    cmp r2, #0
    beq.w hfs_done
    str r0, [r2, #0x44]
hfs_done:
    bx lr
hud_mode_byte:
    @ -> r0 = [0xc18237e6], the stock refresh loop's display
    @ mode (0 LCD / 1 HDMI / 2 EVF).  Only valid inside a
    @ stock refresh/commit -- which is exactly where dispatch
    @ and the render path read it; never producer/timer.
    movw r0, #0x37e6
    movt r0, #0xc182
    ldrb r0, [r0]
    bx lr
hud_hide_mode:
    @ r4 = state.  Hide on the CURRENT display surface only.
    @ The widget is one object in all three roots, but each
    @ surface keeps its own pixels: S_DISP byte1 records which
    @ surfaces a banner was painted on (live mask).  Live
    @ here = dirty a hidden paint erasing this mode's rect
    @ (+0x10 untouched when the widget geometry is already
    @ this mode's, so the same-display union erase is exactly
    @ the pre-EVF behaviour; another mode's geometry is
    @ replaced by that mode's stored rect) with the parent
    @ pointed at this root, and drop the live bit -- so a
    @ later commit on another surface erases there too, once,
    @ never on every alternating dual-output commit.  Not
    @ live here = invisible and clean, no spurious erase of
    @ stock info.  Invalid mode / pre-clone = old field hide.
    @ No stock calls.  Preserves r4, r7-r11.
    push {{r5, r6, lr}}
    bl hud_mode_byte
    mov r5, r0
    cmp r5, #2
    bhi.w hhm_field
    ldr r0, [r4, #24]
    cmp r0, #0
    beq.w hhm_field
    movs r6, #1
    lsl r6, r6, r5
    ldrb r0, [r4, #29]
    tst r0, r6
    beq.w hhm_quiet
    bic r0, r0, r6
    strb r0, [r4, #29]
    movw r1, #0xe6a0
    movt r1, #0xc201
    movs r0, #0xc8
    mla r1, r5, r0, r1
    add.w r2, r4, #{S_WIDGET}
    str r1, [r2, #0x48]
    ldrb r0, [r4, #28]
    cmp r0, r5
    beq.w hhm_field
    add.w r0, r4, #48
    add r0, r0, r5, lsl #3
    ldr r1, [r0]
    str r1, [r2, #0x10]
    ldr r1, [r0, #4]
    str r1, [r2, #0x14]
hhm_field:
    bl hud_field_hide
    pop {{r5, r6, pc}}
hhm_quiet:
    add.w r2, r4, #{S_WIDGET}
    movs r0, #0
    str r0, [r2, #0x28]
    str r0, [r2, #0x44]
    pop {{r5, r6, pc}}
hud_traverse_hide:
    @ traverse-entry hook body: menu-context field hide only.
    push {{r4, lr}}
    bl hud_peek_state
    cmp r0, #0
    beq.w hth_done
    add.w r0, r4, #{S_WIDGET}
    ldr r0, [r0, #0x28]
    cmp r0, #0
    beq.w hth_done
    bl hud_context
    cmp r0, #0
    bne.w hth_done
    bl hud_field_hide
    movs r0, #2
    str r0, [r4, #16]
    bl #{EXPIRE_CANCEL:#x}
hth_done:
    pop {{r4, pc}}
hud_dispatch:
    @ commit-entry hook body, before the stock commit paints.
    @ r4 state, r5 publish, r9 copy retries, r10 publish save.
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    bl hud_peek_state
    cmp r0, #0
    beq.w hd_done
    movs r9, #3
hd_again:
    ldr r5, [r4, #4]
    dmb sy
    tst.w r5, #1
    beq.w hd_hide
    @ expiry: deadline belongs to the rendered generation
    ldr r0, [r4, #36]
    cmp r0, #0
    beq.w hd_context
    ldr r0, [r4, #12]
    cmp r0, r5
    bne.w hd_context
{_call(_TICK)}    ldr r1, [r4, #32]
    subs r0, r0, r1
    cmp r0, #0
    blt.w hd_context
    @ expired: hide, CAS desired bit off iff unchanged
    bl #{EXPIRE_CANCEL:#x}
    bl hud_hide_mode
    movs r0, #0
    str r0, [r4, #16]
    str r0, [r4, #36]
hd_exp_cas:
    ldrex r0, [r4, #4]
    cmp r0, r5
    bne.w hd_exp_changed
    bic.w r0, r0, #1
    strex r1, r0, [r4, #4]
    cmp r1, #0
    bne.w hd_exp_cas
    str r0, [r4, #12]
    b.w hd_done
hd_exp_changed:
    clrex
    str r5, [r4, #12]
    b.w hd_done
hd_context:
    bl hud_context
    cmp r0, #0
    bne.w hd_shooting
    @ menu: field hide only, keep publish for re-render
    bl #{EXPIRE_CANCEL:#x}
    bl hud_hide_mode
    movs r0, #2
    str r0, [r4, #16]
    b.w hd_done
hd_shooting:
    ldr r0, [r4, #12]
    cmp r0, r5
    bne.w hd_render
    @ language is part of the rendered identity: a switch
    @ since the slot was written forces a full render,
    @ never the early-out / re-assert / rebind paths
    bl #{LANG_CHANGED:#x}
    cmp r0, #0
    bne.w hd_render
    ldr r0, [r4, #24]
    cmp r0, #0
    beq.w hd_render
    ldr r0, [r4, #16]
    cmp r0, #1
    bne.w hd_render
    @ display mode is part of the rendered identity too
    @ (0 LCD / 1 HDMI / 2 EVF, like the language): a switch
    @ full-renders (parent, that canvas's geometry, slot,
    @ dirty) before anything re-asserts.  Mode > 2 is not a
    @ stock commit mode and stock commit paints nothing for
    @ it (returns 0x102f43a6), so neither do we.
    bl hud_mode_byte
    mov r8, r0
    cmp r0, #2
    bhi.w hd_done
    ldrb r1, [r4, #28]
    cmp r0, r1
    bne.w hd_render
hd_same_mode:
    @ 2026-12-18 camera fault: NEVER early-out on a clean
    @ dirty bit.  Identity was recorded before painting and
    @ stock traverse clears dirty unconditionally after the
    @ painter (0x10297402), so a switch that cleared /
    @ overwrote / never presented the first paint left
    @ fields clean and pixels absent, forever.  Like a
    @ stock control, re-assert every commit: E frag points
    @ the parent at this mode's root and rewrites this
    @ mode's stored rect (+0x10 = current rect ALONE, so
    @ the transition union erases once, not every round),
    @ then the old dirty path -- binder + cache invalidate
    @ (layout rebuild next paint; +0x60 itself is never
    @ dropped, that would leak the lazy allocation) -- and
    @ visible + widget/root dirty.  No slot rewrite, no
    @ deadline touch.  Also covers stock-hid and dirty.
    bl #{REASSERT_GEOM:#x}
    mov r0, r6
    movw r1, #264
{_call(_BINDER)}    add.w r0, r4, #{S_WIDGET}
{_call(_INVAL)}    bl hud_field_show
    b.w hd_done
hd_render:
    @ copy published buffer -> render buffer, verify publish
    mov r0, r5
    bl hud_buf_ptr
    mov r6, r0
    add.w r7, r4, #{S_RBUF}
    movs r0, #0
hd_copy_loop:
    cmp r0, #{BUF_STRIDE}
    bhs.w hd_copy_done
    ldr r1, [r6, r0]
    str r1, [r7, r0]
    adds r0, #4
    b.w hd_copy_loop
hd_copy_done:
    ldr r0, [r4, #4]
    cmp r0, r5
    beq.w hd_do_render
    subs r9, #1
    bne.w hd_again
    b.w hd_done
hd_do_render:
    mov r10, r5
    bl hud_do_show
    cmp r0, #0
    bne.w hd_render_fail
    ldr r9, [r4, #12]
    str r10, [r4, #12]
    movs r0, #1
    str r0, [r4, #16]
    movs r0, #0
    str r0, [r4, #20]
    @ a display/language re-render of the same publish must
    @ not restart its timeout (dual output re-renders on
    @ every alternating commit; it would never expire):
    @ deadline + wake timer stay as armed for this publish
    cmp r9, r10
    bne.w hd_expire_set
    ldr r0, [r4, #40]
    cmp r0, r10
    beq.w hd_done
hd_expire_set:
    add.w r6, r4, #{S_RBUF}
    ldr r6, [r6, #4]
    @ D-cave frag: deadline + one-shot expiry wake timer
    @ (r4 state, r6 timeout, r10 publish word rendered)
    bl #{EXPIRE_SET:#x}
    b.w hd_done
hd_render_fail:
    str r0, [r4, #20]
    add.w r0, r4, #{S_WIDGET}
    ldr r0, [r0, #0x28]
    cmp r0, #0
    bne.w hd_done
hd_fail_hidden:
    movs r0, #2
    str r0, [r4, #16]
    b.w hd_done
hd_hide:
    @ no identity early-out: another surface may still hold
    @ the cleared banner (live mask).  hud_hide_mode is a
    @ no-stock-call no-op where nothing is live, and the
    @ timer cancel is a no-op when nothing is armed.
    bl #{EXPIRE_CANCEL:#x}
    bl hud_hide_mode
    movs r0, #0
    str r0, [r4, #16]
    str r0, [r4, #36]
    str r5, [r4, #12]
hd_done:
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
hud_do_show:
    @ r4 = state, render buffer filled -> r0 = 0 ok / fail
    @ 1 mode, 2 root fn, 3 slot buf, 4 slot in use,
    @ 5 template, 6 template type/kind, 7 root unloaded.
    @ Preserves r4, r10, r11.  Never calls commit: the
    @ stock commit after dispatch paints.
    push {{r5, r6, r7, r8, r9, lr}}
    bl hud_mode_byte
    mov r5, r0
    cmp r5, #2
    bhi.w hds_fail1
    movw r6, #0xe6a0
    movt r6, #0xc201
    movs r0, #0xc8
    mla r6, r5, r0, r6
    ldr r0, [r6, #0x4c]
    movw r1, #0x73bf
    movt r1, #0x1029
    cmp r0, r1
    bne.w hds_fail2
    ldr r0, [r6, #0xa4]
    cmp r0, #0
    beq.w hds_fail7
    movw r7, #0xa164
    movt r7, #0xc201
    add.w r7, r7, #3168
    ldr r0, [r7, #4]
    cmp r0, #0
    beq.w hds_fail3
    ldr r0, [r4, #24]
    cmp r0, #0
    bne.w hds_existing
    ldr r0, [r7]
    cmp r0, #0
    bne.w hds_fail4
    movw r0, #0x15c0
    movt r0, #0x1065
    ldr r8, [r0, #0xc8]
    mov r0, r8
    bl hud_valid
    cmp r0, #0
    beq.w hds_fail5
    ldrb r0, [r8, #0x28]
    cmp r0, #3
    blo.w hds_fail5
    ldr r8, [r8, #0x2c]
    mov r0, r8
    bl hud_valid
    cmp r0, #0
    beq.w hds_fail5
    ldr r8, [r8, #0x84]
    mov r0, r8
    bl hud_valid
    cmp r0, #0
    beq.w hds_fail5
    ldr r0, [r8, #4]
    cmp r0, #2
    bne.w hds_fail6
    ldr r0, [r8, #0xc]
    cmp r0, #2
    bne.w hds_fail6
    add.w r9, r4, #{S_WIDGET}
    movs r0, #0
hds_clone_loop:
    cmp r0, #0x11c
    bhs.w hds_clone_done
    ldr r1, [r8, r0]
    str r1, [r9, r0]
    adds r0, #4
    b.w hds_clone_loop
hds_clone_done:
    movw r0, #0x240c
    str r0, [r9]
    movs r0, #2
    str r0, [r9, #4]
    movw r0, #264
    str r0, [r9, #8]
    movs r0, #2
    str r0, [r9, #0xc]
    movw r0, #90
    strh r0, [r9, #0x10]
    movs r0, #70
    strh r0, [r9, #0x12]
    movw r0, #630
    strh r0, [r9, #0x14]
    movs r0, #104
    strh r0, [r9, #0x16]
    movs r0, #0
    str r0, [r9, #0x18]
    str r0, [r9, #0x28]
    str r0, [r9, #0x40]
    @ +0x60 text layout/cache: template is the focal
    @ widget -- never share its cache (bleed + double
    @ free).  Null is binder/invalidate-safe, painter
    @ lazily allocates.  Never stock init 0x1048a0e0.
    str r0, [r9, #0x60]
    movs r0, #1
    str r0, [r9, #0x2c]
    str r0, [r9, #0x38]
    str r0, [r9, #0x44]
    movw r0, #0x1000
    str r0, [r9, #0x34]
    movs r0, #2
    str r0, [r9, #0x3c]
    str r6, [r9, #0x48]
    @ geometry mirrors: +0x58/+0x5c always (were still the
    @ focal rect); +0x98/+0x9c unless the template is a
    @ container (+0x4c = traverse, +0x9c = child-list head)
    ldr r0, [r9, #0x10]
    str r0, [r9, #0x58]
    ldr r1, [r9, #0x14]
    str r1, [r9, #0x5c]
    ldr r2, [r9, #0x4c]
    ldr r3, [r6, #0x4c]
    cmp r2, r3
    beq.w hds_no_mirror
    str r0, [r9, #0x98]
    str r1, [r9, #0x9c]
hds_no_mirror:
    movs r5, #0
hds_add_loop:
    cmp r5, #3
    bhs.w hds_added
    movw r8, #0xe6a0
    movt r8, #0xc201
    movs r0, #0xc8
    mla r8, r5, r0, r8
    movw r0, #0x240c
    mov r1, r8
{_call(_FIND)}    cmp r0, #0
    bne.w hds_add_next
    mov r0, r8
    add.w r1, r4, #{S_WIDGET}
{_call(_ATTACH)}hds_add_next:
    adds r5, #1
    b.w hds_add_loop
hds_added:
    movs r0, #1
    str r0, [r4, #24]
hds_existing:
    @ S_ATTACHED is never trusted alone: the E-cave frag
    @ re-finds 0x240c under the current root on EVERY full
    @ render and re-attaches the three roots (find-deduped)
    @ if stock rebuilt the scene; returns r9 = widget with
    @ parent/root stored
    bl #{ENSURE_ATTACHED:#x}
    bl hud_write_text
    mov r0, r9
    movw r1, #264
{_call(_BINDER)}    mov r0, r9
{_call(_INVAL)}    bl hud_field_show
    movs r0, #0
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail1:
    movs r0, #1
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail2:
    movs r0, #2
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail3:
    movs r0, #3
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail4:
    movs r0, #4
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail5:
    movs r0, #5
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail6:
    movs r0, #6
    pop {{r5, r6, r7, r8, r9, pc}}
hds_fail7:
    movs r0, #7
    pop {{r5, r6, r7, r8, r9, pc}}
hud_write_text:
    @ r4 = state, render buffer filled.  ASCII flags ->
    @ proven ASCII slot write.  Table/single: zh (lang 26)
    @ UTF-16 style 111 font 2; en converted to ASCII slot
    @ write when plain ASCII, else UTF-16 style 111 font 19.
    @ Kind +0xc set before binder; font byte AFTER slot write.
    push {{r5, r6, r7, r8, lr}}
    add.w r8, r4, #{S_RBUF}
    @ E-cave frag: records S_LANG for this slot write
    @ (0 ASCII-flags / 1 non-zh / 2 zh) and returns it
    bl #{LANG_PREPARE:#x}
    cmp r0, #0
    beq.w hwt_ascii
    cmp r0, #2
    beq.w hwt_zh
    add.w r5, r8, #{B_EN}
    add.w r6, r8, #{B_ASCII}
    movs r7, #0
hwt_conv_loop:
    ldrh r0, [r5, r7, lsl #1]
    cmp r0, #0
    beq.w hwt_conv_done
    cmp r0, #0x20
    blo.w hwt_en_utf16
    cmp r0, #0x7f
    bhs.w hwt_en_utf16
    strb r0, [r6, r7]
    adds r7, #1
    cmp r7, #33
    blo.w hwt_conv_loop
    b.w hwt_en_utf16
hwt_conv_done:
    movs r0, #0
    strb r0, [r6, r7]
    b.w hwt_ascii
hwt_en_utf16:
    movs r7, #19
    add.w r5, r8, #{B_EN}
    b.w hwt_utf16
hwt_zh:
    movs r7, #2
    add.w r5, r8, #{B_ZH}
hwt_utf16:
    movs r0, #3
    add.w r1, r4, #{S_WIDGET}
    str r0, [r1, #0xc]
    mov r0, r5
    movw r1, #264
    movs r2, #111
{_call(_SLOT_UTF16)}    b.w hwt_patch
hwt_ascii:
    @ ASCII also goes through style 111 (was stock style
    @ 2): the runtime style table is global, so the size
    @ byte may only be written in the record this host
    @ already owns; style 2 would resize stock text
    movs r7, #19
    movs r0, #2
    add.w r1, r4, #{S_WIDGET}
    str r0, [r1, #0xc]
    add.w r0, r8, #{B_ASCII}
    movw r1, #264
    movs r2, #111
{_call(_SLOT_ASCII)}hwt_patch:
    @ slot writer recopied style 111 (font 15, 36px,
    @ scale 100, tracking 2); write font + px.  The record
    @ is GLOBAL and shared with the menu labels: leaving it
    @ patched garbled the Chinese menu on entry paths that
    @ build widgets before a slot rewrite (2026-12-18 fault).
    @ The menu page getter restores font/36/100/2 before
    @ returning any own page; our re-assert rewrites font+px
    @ every commit.  Neither side may assume the other.
    movw r0, #0xb664
    movt r0, #0xc201
    strb r7, [r0]
    ldr.w r1, [r8, #180]
    lsr r1, r1, #16
    strb r1, [r0, #1]
    pop {{r5, r6, r7, r8, pc}}
"""


_FRAG_ASM = f"""
    b.w hud_expire_set
    b.w hud_expire_cancel
    b.w hud_expire_cb
hud_expire_cancel:
    @ r4 = state.  No-op (zero stock calls) when no timer
    @ is armed; stops the slot only if its cb is still
    @ ours.  Preserves r4-r11.
    push.w {{lr}}
    ldr r0, [r4, #{S_TIMER_GEN}]
    cmp r0, #0
    beq.w hec_done
    movs r0, #0
    str r0, [r4, #{S_TIMER_GEN}]
    movw r3, #0x{EXPIRE_SLOT & 0xFFFF:04x}
    movt r3, #0x{EXPIRE_SLOT >> 16:04x}
    ldr r0, [r3, #0x10]
    movw r1, #0x{(EXPIRE_CB | 1) & 0xFFFF:04x}
    movt r1, #0x{(EXPIRE_CB | 1) >> 16:04x}
    cmp r0, r1
    bne.w hec_done
    movs r0, #{EXPIRE_TIMER_ID}
{_call(_TIMER_STOP)}hec_done:
    pop.w {{pc}}
hud_expire_arm:
    @ r4 = state (gen already stored), r1 = ms.  Busy
    @ slot = gen cleared, deadline still evaluated at
    @ any stock commit.  Preserves r4-r11.
    push.w {{lr}}
    movs r0, #{EXPIRE_TIMER_ID}
    movw r2, #0x{(EXPIRE_CB | 1) & 0xFFFF:04x}
    movt r2, #0x{(EXPIRE_CB | 1) >> 16:04x}
{_call(_TIMER_START)}    cmp r0, #0
    beq.w hea_busy
    movs r0, #{EXPIRE_TIMER_ID}
    movs r1, #1
{_call(_TIMER_SETEXTRA)}    pop.w {{pc}}
hea_busy:
    movs r0, #0
    str r0, [r4, #{S_TIMER_GEN}]
    pop.w {{pc}}
hud_expire_set:
    @ r4 = state, r6 = timeout_ms, r10 = publish word
    @ just rendered.  Old timer cancelled first, then
    @ deadline = tick + timeout and a one-shot wake at
    @ timeout+100.  Timeout 0 = no deadline, no timer.
    push.w {{lr}}
    bl hud_expire_cancel
    cmp r6, #0
    beq.w hes_none
{_call(_TICK)}    adds r0, r0, r6
    str r0, [r4, #{S_DEADLINE}]
    movs r0, #1
    str r0, [r4, #{S_HAS_DEADLINE}]
    str r10, [r4, #{S_TIMER_GEN}]
    add.w r1, r6, #100
    bl hud_expire_arm
    pop.w {{pc}}
hes_none:
    movs r0, #0
    str r0, [r4, #{S_HAS_DEADLINE}]
    pop.w {{pc}}
hud_expire_cb:
    @ One-shot timer callback (GUI window task, stock
    @ timer dispatcher).  Posts the stock redraw event
    @ ONLY if this exact generation is still published,
    @ rendered, desired, visible and past deadline;
    @ early fire re-arms for the remainder.  No GUI or
    @ commit call ever.
    push.w {{r4, r5, r6, lr}}
{_call(_GETSTATE)}    cmp r0, #0
    beq.w heb_done
    movw r4, #{STATE_OFF}
    add r4, r0
    ldr r0, [r4]
    movw r1, #0x{MAGIC & 0xFFFF:04x}
    movt r1, #0x{MAGIC >> 16:04x}
    cmp r0, r1
    bne.w heb_done
    ldr r5, [r4, #{S_TIMER_GEN}]
    cmp r5, #0
    beq.w heb_done
    movs r0, #0
    str r0, [r4, #{S_TIMER_GEN}]
    ldr r0, [r4, #{S_PUBLISH}]
    cmp r0, r5
    bne.w heb_done
    tst.w r0, #1
    beq.w heb_done
    ldr r0, [r4, #{S_RENDERED}]
    cmp r0, r5
    bne.w heb_done
    ldr r0, [r4, #{S_HAS_DEADLINE}]
    cmp r0, #0
    beq.w heb_done
    ldr r0, [r4, #{S_VISIBLE}]
    cmp r0, #1
    bne.w heb_done
{_call(_TICK)}    ldr r1, [r4, #{S_DEADLINE}]
    subs r6, r1, r0
    cmp r6, #0
    ble.w heb_post
    str r5, [r4, #{S_TIMER_GEN}]
    add.w r1, r6, #20
    bl hud_expire_arm
    b.w heb_done
heb_post:
{_call(_REDRAW_OBJ)}    movs r1, #4
{_call(_REDRAW_POST)}heb_done:
    pop.w {{r4, r5, r6, pc}}
"""


_REPAIR_ASM = f"""
    b.w hud_lang_changed
    b.w hud_lang_prepare
    b.w hud_ensure_attached
    b.w hud_post_redraw
    b.w hud_publish_check
    b.w hud_reassert_geom
hud_post_redraw:
    @ Stock redraw event only (GuiWcEv1 bit2), exactly
    @ the expiry callback's post; no GUI/commit call.
    @ Preserves r4-r11.
    push {{lr}}
{_call(_REDRAW_OBJ)}    movs r1, #4
{_call(_REDRAW_POST)}    pop {{pc}}
hud_lang_now:
    @ -> r0 = 2 zh-CN (lang 26) / 1 everything else.
    @ Stock property read only; preserves r4-r11.
    push {{lr}}
    movw r0, #0x1100
{_call(_LANG_GET)}    cmp r0, #26
    beq hln_zh
    movs r0, #1
    pop {{pc}}
hln_zh:
    movs r0, #2
    pop {{pc}}
hud_lang_changed:
    @ r4 = state -> r0 = 1 iff a language was rendered
    @ (S_LANG nonzero) and it is no longer current.
    @ S_LANG 0 (ASCII-flags banner / nothing rendered)
    @ never counts as changed and reads no property.
    @ Preserves r4-r11.
    push {{r5, lr}}
    ldr r5, [r4, #{S_LANG}]
    cmp r5, #0
    beq hlc_no
    bl hud_lang_now
    cmp r0, r5
    beq hlc_no
    movs r0, #1
    pop {{r5, pc}}
hlc_no:
    movs r0, #0
    pop {{r5, pc}}
hud_lang_prepare:
    @ r4 = state, render buffer filled -> r0 = S_LANG
    @ just recorded for this slot write (0 ASCII-flags /
    @ 1 non-zh / 2 zh).  Called only past every render
    @ failure check, so the record matches the slot.
    @ Preserves r4-r11.
    push {{lr}}
    add.w r0, r4, #{S_RBUF}
    ldr r0, [r0]
    tst.w r0, #4
    bne hlp_ascii
    bl hud_lang_now
    str r0, [r4, #{S_LANG}]
    pop {{pc}}
hlp_ascii:
    movs r0, #0
    str r0, [r4, #{S_LANG}]
    pop {{pc}}
hud_ensure_attached:
    @ r4 = state, r6 = current root -> r9 = widget,
    @ parent (+0x48) stored.  Stock language /
    @ scene rebuilds can clear a root child list while
    @ S_ATTACHED stays 1, so every full render re-finds
    @ 0x240c under the current root; missing = re-attach
    @ all three roots with the same find-dedup as the
    @ clone path (roots that kept the widget are skipped).
    @ Preserves r4, r6, r7, r10, r11.
    push {{lr}}
    movw r0, #0x240c
    mov r1, r6
{_call(_FIND)}    cmp r0, #0
    bne hea_done
    movs r5, #0
hea_add_loop:
    cmp r5, #3
    bhs hea_done
    movw r8, #0xe6a0
    movt r8, #0xc201
    movs r0, #0xc8
    mla r8, r5, r0, r8
    movw r0, #0x240c
    mov r1, r8
{_call(_FIND)}    cmp r0, #0
    bne hea_add_next
    mov r0, r8
    add.w r1, r4, #{S_WIDGET}
{_call(_ATTACH)}hea_add_next:
    adds r5, #1
    b hea_add_loop
hea_done:
    add.w r9, r4, #{S_WIDGET}
    str r6, [r9, #0x48]
    @ Fresh-object paint state (see header): the clone
    @ kept the focal widget's +0x90 highlight bg
    @ (+0xc4/+0xc8), +0xb4 auto-size shrink, border /
    @ scroll / inset fields, which defeat the stock
    @ painter's transparent rect clear (0x10386f88).
    @ Reset every full render + transparent bg; the rect
    @ itself is API v2 geometry below (the TEXT was the
    @ R/r residue: 36px monospace, stock paint expands
    @ centred overflow outside the erased rect -- header).
    @ +0xd2/+0xd4/+0xd6/+0xd8 are the second erase's u16
    @ left/top/right/bottom expansion (0x1038711c..50):
    @ zeroed so the erase is exactly the rect; the +0xd0/
    @ +0xd1 border bytes are not touched.
    movs r0, #0
    str r0, [r9, #0x24]
    add.w r1, r9, #0x90
    str r0, [r1]
    str r0, [r1, #0x10]
    str r0, [r1, #0x14]
    str r0, [r1, #0x18]
    str r0, [r1, #0x1c]
    str r0, [r1, #0x24]
    str r0, [r1, #0x2c]
    str r0, [r1, #0x34]
    str r0, [r1, #0x38]
    str r0, [r1, #0x3c]
    str r0, [r1, #0x5c]
    str r0, [r1, #0x60]
    adds r1, #64
    strh r0, [r1, #2]
    strh r0, [r1, #4]
    strh r0, [r1, #6]
    strh r0, [r1, #8]
    str r0, [r9, #0x40]
    movs r0, #2
    str r0, [r9, #0x3c]
    @ API v2 geometry: +0x10 = bounding union of the
    @ previous rendered rect and the new one (the only rect
    @ stock erases), +0x58/+0x98 = new rect (the rect stock
    @ lays the text out in, 0x10387312)
    bl hud_geom_apply
    pop {{pc}}
hud_measure:
    @ r0 = text, r1 = unit step 1/2, r2 = normalised
    @ geom flags (px at bits16..23) -> r0 = auto rect
    @ width.  Outline advances are em fractions (ASCII
    @ 1024/2048, wide 2048/2048) + tracking 2, so a unit
    @ steps px/2+2 or px+2 (28: 16/30, 36: 20/38, 44:
    @ 24/46); sum - 2 trailing tracking + 24 padding.
    @ Clobbers r0-r3, r12.
    lsr r2, r2, #16
    movs r3, #22
hme_loop:
    cmp r1, #2
    beq hme_u16
    ldrb r12, [r0]
    b hme_have
hme_u16:
    ldrh r12, [r0]
hme_have:
    cmp r12, #0
    beq hme_done
    cmp r12, #0x80
    bhs hme_wide
    add.w r3, r3, r2, lsr #1
    b hme_next
hme_wide:
    adds r3, r3, r2
hme_next:
    adds r3, #2
    add r0, r1
    b hme_loop
hme_done:
    mov r0, r3
    bx lr
hud_str_eq:
    @ r0, r1 = texts, r2 = unit step -> r0 = 1 iff equal
    @ up to and including the terminator.  Clobbers r0-r3,r12.
    cmp r2, #2
    beq hse_u16
    ldrb r3, [r0]
    ldrb r12, [r1]
    b hse_have
hse_u16:
    ldrh r3, [r0]
    ldrh r12, [r1]
hse_have:
    cmp r3, r12
    bne hse_no
    cmp r3, #0
    beq hse_yes
    add r0, r2
    add r1, r2
    b hud_str_eq
hse_yes:
    movs r0, #1
    bx lr
hse_no:
    movs r0, #0
    bx lr
hud_publish_check:
    @ Producer, E frag.  r4 state, r5 desc, r7 token,
    @ r8 publish word, r9 inactive buffer (text copied).
    @ Stores normalised geometry at buf+180, validates it
    @ and that every supplied language fits the screen,
    @ then the identical-republish compare.  -> r0 0
    @ publish / 1 identical no-op / 2 ERR_BAD.  Preserves
    @ r4-r10; the only stock call is the language property
    @ read inside hud_lang_changed on a dedup hit.
    push {{r6, r10, lr}}
    add.w r3, r9, #180
    movs r0, #0
    str r0, [r3]
    str r0, [r3, #4]
    str r0, [r3, #8]
    ldr r0, [r5]
    uxth r0, r0
    cmp r0, #44
    blo hpc_geom
    ldr r0, [r5, #32]
    str r0, [r3]
    ldr r0, [r5, #36]
    str r0, [r3, #4]
    ldr r0, [r5, #40]
    str r0, [r3, #8]
hpc_geom:
    ldr r6, [r3]
    movw r1, #0xf0f
    bic.w r0, r6, r1
    cmp r0, #0
    bne hpc_bad
    lsr r0, r6, #8
    and.w r0, r0, #3
    cmp r0, #3
    beq hpc_bad
    @ size tier bits10-11 (0 default 36 / 1 small 28 /
    @ 2 large 44, 3 bad) normalised to px at bits16..23,
    @ so measure/geometry/render and the dedup compare
    @ all read one word; a size change is a new publish
    lsr r0, r6, #10
    and.w r0, r0, #3
    cmp r0, #3
    beq hpc_bad
    adr.w r1, hud_px_tab
    ldrb r0, [r1, r0]
    orr.w r6, r6, r0, lsl #16
    str r6, [r3]
    tst.w r6, #1
    bne hpc_has_x
    movs r0, #0
    strh r0, [r3, #4]
    b hpc_y
hpc_has_x:
    ldrh r0, [r3, #4]
    movw r1, #720
    cmp r0, r1
    bhi hpc_bad
hpc_y:
    tst.w r6, #2
    bne hpc_has_y
    movs r0, #0
    strh r0, [r3, #6]
    b hpc_w
hpc_has_y:
    ldrh r0, [r3, #6]
    movw r1, #479
    cmp r0, r1
    bhi hpc_bad
hpc_w:
    tst.w r6, #4
    bne hpc_has_w
    movs r0, #0
    strh r0, [r3, #8]
    b hpc_h
hpc_has_w:
    ldrh r0, [r3, #8]
    cmp r0, #0
    beq hpc_bad
    movw r1, #720
    cmp r0, r1
    bhi hpc_bad
hpc_h:
    tst.w r6, #8
    bne hpc_has_h
    movs r0, #0
    strh r0, [r3, #10]
    b hpc_text
hpc_has_h:
    ldrh r0, [r3, #10]
    lsr r1, r6, #16
    subs r1, #2
    cmp r0, r1
    blo hpc_bad
    cmp r0, #160
    bhi hpc_bad
hpc_text:
    ldr r0, [r9]
    tst.w r0, #4
    bne hpc_ascii
    add.w r0, r9, #8
    movs r1, #2
    mov r2, r6
    bl hud_measure
    movw r1, #720
    cmp r0, r1
    bhi hpc_bad
    add.w r0, r9, #76
    movs r1, #2
    mov r2, r6
    bl hud_measure
    movw r1, #720
    cmp r0, r1
    bhi hpc_bad
    b hpc_dedup
hpc_ascii:
    add.w r0, r9, #144
    movs r1, #1
    mov r2, r6
    bl hud_measure
    movw r1, #720
    cmp r0, r1
    bhi hpc_bad
hpc_dedup:
    tst.w r8, #1
    beq hpc_publish
    ldr r0, [r4, #8]
    cmp r0, r7
    bne hpc_publish
    lsr r0, r8, #1
    and.w r0, r0, #1
    movs r1, #192
    mla r10, r0, r1, r4
    add.w r10, r10, #{S_BUF0}
    ldr r0, [r9, #0]
    ldr r1, [r10, #0]
    cmp r0, r1
    bne hpc_publish
    ldr r0, [r9, #4]
    ldr r1, [r10, #4]
    cmp r0, r1
    bne hpc_publish
    ldr.w r0, [r9, #180]
    ldr.w r1, [r10, #180]
    cmp r0, r1
    bne hpc_publish
    ldr.w r0, [r9, #184]
    ldr.w r1, [r10, #184]
    cmp r0, r1
    bne hpc_publish
    ldr.w r0, [r9, #188]
    ldr.w r1, [r10, #188]
    cmp r0, r1
    bne hpc_publish
    @ strings compared to their terminators, not whole
    @ buffer regions: the two publish buffers keep stale
    @ tails from earlier longer texts, so the old region
    @ compare missed identical republishes after any
    @ length change (generation bump + deadline refresh)
    ldr r0, [r9]
    tst.w r0, #4
    bne hpc_cmp_ascii
    add.w r0, r9, #8
    add.w r1, r10, #8
    movs r2, #2
    bl hud_str_eq
    cmp r0, #0
    beq hpc_publish
    add.w r0, r9, #76
    add.w r1, r10, #76
    movs r2, #2
    bl hud_str_eq
    cmp r0, #0
    beq hpc_publish
    b hpc_same
hpc_cmp_ascii:
    add.w r0, r9, #144
    add.w r1, r10, #144
    movs r2, #1
    bl hud_str_eq
    cmp r0, #0
    beq hpc_publish
hpc_same:
    bl hud_lang_changed
    cmp r0, #0
    bne hpc_publish
    movs r0, #1
    pop {{r6, r10, pc}}
hpc_publish:
    movs r0, #0
    pop {{r6, r10, pc}}
hpc_bad:
    movs r0, #2
    pop {{r6, r10, pc}}
hud_geom_apply:
    @ r4 = state, r6 = current root, r9 = widget, render
    @ buffer filled, paint state already reset.  Computes
    @ the new rect from the rendered language's text and
    @ the published geometry -- package coordinates stay
    @ 720x480; the anchor x and y are scaled by the current
    @ display canvas (LCD 720x480 / HDMI 960x540 inferred /
    @ EVF 1280x960), the rect width/height are NOT scaled
    @ (stock keeps same-pixel controls, re-laid-out, and our
    @ 36px style is unchanged), clamps into that canvas,
    @ writes +0x10 = bounding union(this mode's previous
    @ rect, new),
    @ +0x58 = new, +0x98 = new unless container, and
    @ stores new as the previous rect.  Records S_LANG via
    @ hud_lang_prepare (past every failure check; the slot
    @ write calls it again and gets the same answer).
    @ Preserves r4, r6, r9.
    push {{r5, r7, r8, r10, r11, lr}}
    sub sp, sp, #16
    bl hud_lang_prepare
    add.w r8, r4, #{S_RBUF}
    cmp r0, #0
    beq hga_ascii
    cmp r0, #2
    beq hga_zh
    add.w r0, r8, #76
    movs r1, #2
    b hga_measure
hga_zh:
    add.w r0, r8, #8
    movs r1, #2
    b hga_measure
hga_ascii:
    add.w r0, r8, #144
    movs r1, #1
hga_measure:
    ldr.w r5, [r8, #180]
    mov r2, r5
    bl hud_measure
    mov r10, r0
    tst.w r5, #4
    beq hga_h
    ldrh.w r0, [r8, #188]
    cmp r0, r10
    bls hga_h
    mov r10, r0
hga_h:
    lsr r11, r5, #16
    subs r11, #2
    tst.w r5, #8
    beq hga_x
    ldrh.w r11, [r8, #190]
hga_x:
    @ mode (validated <= 2 in hud_do_show, same commit;
    @ clamped anyway so the table can never be over-read),
    @ canvas and this mode's previous-rect slot on the stack:
    @ [sp] mode, [sp, #4] W, [sp, #8] H, [sp, #12] prev ptr.
    @ Past every render failure check, so recording the
    @ rendered mode + live surface here matches the paint
    @ the stock commit is about to do.
    movw r0, #0x37e6
    movt r0, #0xc182
    ldrb r0, [r0]
    cmp r0, #2
    bls hga_mode_ok
    movs r0, #0
hga_mode_ok:
    str r0, [sp]
    strb r0, [r4, #28]
    movs r1, #1
    lsl r1, r1, r0
    ldrb r2, [r4, #29]
    orr r2, r2, r1
    strb r2, [r4, #29]
    adr.w r1, hud_canvas_tab
    add r1, r1, r0, lsl #2
    ldrh r2, [r1]
    str r2, [sp, #4]
    ldrh r2, [r1, #2]
    str r2, [sp, #8]
    add.w r1, r4, #48
    add r1, r1, r0, lsl #3
    str r1, [sp, #12]
    movw r7, #360
    tst.w r5, #1
    beq hga_scale_x
    ldrh.w r7, [r8, #184]
hga_scale_x:
    mov r0, r7
    ldr r1, [sp, #4]
    movw r2, #720
    bl hud_scale
    mov r7, r0
hga_anchor:
    lsr r0, r5, #8
    and.w r0, r0, #3
    cmp r0, #1
    beq hga_clamp_x
    cmp r0, #2
    beq hga_right
    lsr r0, r10, #1
    subs r7, r7, r0
    b hga_clamp_x
hga_right:
    subs r7, r7, r10
hga_clamp_x:
    cmp r7, #0
    bge hga_x_hi
    movs r7, #0
hga_x_hi:
    ldr r0, [sp, #4]
    subs r0, r0, r10
    cmp r7, r0
    ble hga_y
    mov r7, r0
hga_y:
    movs r0, #70
    tst.w r5, #2
    beq hga_scale_y
    ldrh.w r0, [r8, #186]
hga_scale_y:
    ldr r1, [sp, #8]
    movw r2, #480
    bl hud_scale
hga_clamp_y:
    ldr r1, [sp, #8]
    subs r1, r1, r11
    cmp r0, r1
    ble hga_rect
    mov r0, r1
hga_rect:
    mov r8, r0
    adds r10, r7, r10
    adds r11, r8, r11
    mov r0, r7
    mov r1, r8
    mov r2, r10
    mov r3, r11
    ldr r12, [sp, #12]
    ldr r5, [r12]
    cmp r5, #0
    bne hga_union
    ldr r5, [r12, #4]
    cmp r5, #0
    beq hga_write
hga_union:
    ldrh r5, [r12]
    cmp r5, r0
    bhs hga_u_t
    mov r0, r5
hga_u_t:
    ldrh r5, [r12, #2]
    cmp r5, r1
    bhs hga_u_r
    mov r1, r5
hga_u_r:
    ldrh r5, [r12, #4]
    cmp r5, r2
    bls hga_u_b
    mov r2, r5
hga_u_b:
    ldrh r5, [r12, #6]
    cmp r5, r3
    bls hga_write
    mov r3, r5
hga_write:
    orr.w r0, r0, r1, lsl #16
    str r0, [r9, #0x10]
    orr.w r2, r2, r3, lsl #16
    str r2, [r9, #0x14]
    orr.w r7, r7, r8, lsl #16
    orr.w r10, r10, r11, lsl #16
    str r7, [r9, #0x58]
    str r10, [r9, #0x5c]
    str r7, [r12]
    str r10, [r12, #4]
    ldr r2, [r9, #0x4c]
    ldr r3, [r6, #0x4c]
    cmp r2, r3
    beq hga_out
    str.w r7, [r9, #0x98]
    str.w r10, [r9, #0x9c]
hga_out:
    add sp, sp, #16
    pop {{r5, r7, r8, r10, r11, pc}}
hud_scale:
    @ r0 = 720x480-space value, r1 = canvas size, r2 = base
    @ (720 or 480) -> r0 = round(value * canvas / base).
    @ LCD is exact identity.  Default banner: EVF centre
    @ 640, y 140 (below the stock top row, in the clear band
    @ under the frame corners); HDMI centre 480, y 79.
    mul r0, r0, r1
    lsr r1, r2, #1
    adds r0, r0, r1
{_udiv(0, 0, 2)}    bx lr
hud_reassert_geom:
    @ r4 = state, r8 = current mode (<= 2, identity already
    @ matched, so this mode's stored rect is the rendered
    @ one -- geom_apply stored it when it recorded the mode)
    @ -> r6 = widget, parent = this mode's root, +0x10 /
    @ +0x58 / +0x98 (unless container) = that rect alone.
    @ No stock calls.  Preserves r4, r5, r7-r11.
    @ Style 111 first (2026-12-18): the record is shared
    @ with the menu, whose page getter now restores the menu
    @ font/px before any widget build -- including a getter
    @ call that lands during shooting.  The banner cache is
    @ invalidated every commit, so rewriting our own font+px
    @ here (menu_host leaf: S_LANG + render geom) makes the
    @ banner self-heal on the next commit, never stick at
    @ menu values.  Clobbers r0-r3 (movw/movt/blx, not bl:
    @ keystone mis-encodes absolute bl in this relaxed frag).
    @ push lr: this was a leaf reached by tail b.w, the blx
    @ would destroy the return (caught by multi test).
    push {{lr}}
{_call(menu_host.HUD_STYLE)}    movw r1, #0xe6a0
    movt r1, #0xc201
    movs r0, #0xc8
    mla r1, r8, r0, r1
    add.w r6, r4, #{S_WIDGET}
    str r1, [r6, #0x48]
    add.w r0, r4, #48
    add r0, r0, r8, lsl #3
    ldr r2, [r0]
    ldr r3, [r0, #4]
    str r2, [r6, #0x10]
    str r3, [r6, #0x14]
    str r2, [r6, #0x58]
    str r3, [r6, #0x5c]
    ldr r0, [r6, #0x4c]
    ldr r1, [r1, #0x4c]
    cmp r0, r1
    beq hrg_done
    str.w r2, [r6, #0x98]
    str.w r3, [r6, #0x9c]
hrg_done:
    pop {{pc}}
hud_canvas_tab:
    @ W, H per display mode: LCD / HDMI (inferred) / EVF
    .hword 720, 480, 960, 540, 1280, 960
hud_px_tab:
    @ tier 0 default / 1 small / 2 large (stock font-19
    @ sizes: style 2 = 36, style 3 = 28, style 27 = 44)
    .byte 36, 28, 44
"""


def assemble_repair_frag(ks):
    code, _ = ks.asm(_REPAIR_ASM, addr=REPAIR_FRAG)
    code = bytes(code)
    assert REPAIR_FRAG + len(code) <= REPAIR_FRAG_END, \
        f"hud repair frag {len(code)}B > E-cave tail"
    return code


def check_repair_branches(code):
    """Direct branches stay inside the fragment; stock
    calls are blx r3."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, REPAIR_FRAG):
        if insn.mnemonic.startswith("b") and \
                insn.mnemonic not in ("blx", "bx", "bic") and \
                "#" in insn.op_str:
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert REPAIR_FRAG <= tgt < REPAIR_FRAG + len(code), \
                f"hud repair branch {insn.address:#x}->{tgt:#x}"


def assemble_frag(ks):
    code, _ = ks.asm(_FRAG_ASM, addr=EXPIRE_FRAG)
    code = bytes(code)
    assert EXPIRE_FRAG + len(code) <= EXPIRE_FRAG_END, \
        f"hud expire frag {len(code)}B > D-cave gap"
    return code


def check_frag_branches(code):
    """Direct branches stay inside the fragment; stock and
    host calls are blx r3."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, EXPIRE_FRAG):
        if insn.mnemonic.startswith("b") and \
                insn.mnemonic not in ("blx", "bx", "bic") and \
                "#" in insn.op_str:
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert EXPIRE_FRAG <= tgt < EXPIRE_FRAG + len(code), \
                f"hud frag branch {insn.address:#x}->{tgt:#x}"


def assemble(ks):
    # Wrapper sizes are load-bearing (fixed stub addresses).
    wrap, _ = ks.asm(_WRAP_ASM + "hud_dispatch:\n    bx lr\n"
                     "hud_traverse_hide:\n    bx lr\n",
                     addr=COMMIT_WRAP)
    wrap = wrap[:TRAVERSE_WRAP - COMMIT_WRAP + 20]
    assert len(wrap) == TRAVERSE_WRAP - COMMIT_WRAP + 20, len(wrap)
    code, _ = ks.asm(_ASM, addr=BASE)
    code = bytes(code)
    assert BASE + len(code) <= END, \
        f"hud host {len(code)}B > budget {END - BASE}B"
    return code


def hook_patches(ks):
    """b.w hooks at commit/traverse entries -> F-cave wrappers."""
    out = []
    for site, old, wrap, name in (
            (COMMIT_HOOK, COMMIT_HOOK_OLD, COMMIT_WRAP,
             "hud commit dispatch hook b.w 0x102f435a -> "
             "hud_commit_wrap (dispatch, replay ldr/push, "
             "re-enter +4; stock commit paints)"),
            (TRAVERSE_HOOK, TRAVERSE_HOOK_OLD, TRAVERSE_WRAP,
             "hud traverse menu-hide hook b.w 0x102973be -> "
             "hud_traverse_wrap (field hide in menu, replay "
             "push.w, re-enter +4)")):
        code, _ = ks.asm(f"b.w #{wrap:#x}\n", addr=site)
        code = bytes(code)
        assert len(code) == 4, (site, len(code))
        out.append((site, old, code, name))
    return out


def check_branches(code):
    """Internal branch targets only -- bl/b AND every
    conditional branch, narrow or .w (2026-12-18: the old
    check skipped F conditionals, the fault audit's blind
    spot) -- plus the two stock re-entry b.w targets and
    the fragment stubs; stock calls are blx r3."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for insn in md.disasm(code, BASE):
        base = insn.mnemonic.split(".")[0]
        if (base.startswith("b") or base in ("cbz", "cbnz")) \
                and base not in ("blx", "bx", "bic") \
                and "#" in insn.op_str:
            tgt = int(insn.op_str.split("#")[-1], 16)
            assert BASE <= tgt < BASE + len(code) or \
                tgt in (COMMIT_REENTRY, TRAVERSE_REENTRY,
                        EXPIRE_SET, EXPIRE_CANCEL,
                        LANG_CHANGED, LANG_PREPARE,
                        ENSURE_ATTACHED, POST_REDRAW,
                        PUBLISH_CHECK, REASSERT_GEOM), \
                f"hud host branch {insn.address:#x}->{tgt:#x}"
