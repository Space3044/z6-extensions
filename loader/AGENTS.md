# loader/ — Agent operating guide

For AI agents. The human-facing guide is [README.md](README.md);
[FIRMWARE.md](FIRMWARE.md) documents every static firmware change
and host API item by item (mechanism, contract, why firmware,
consumers, idle cost, resources, limits), the resource ledger
entry point, and where a new package starts. This file
keeps only exact paths, commands, parameters, formats, addresses, known
traps, and prohibitions. Where it conflicts with the code, the code wins;
fix this file. Current state only. Host addresses are authoritative only in the built
`loader-manifest.json`; addresses quoted here are the current batch's
values, not permanent promises.

## Factual baseline

- Target: Nikon Z6 firmware C 3.80 only. `EG_BASE 0x10020000`. All
  addresses hard-coded with original-byte assertions; a build against any
  other version fails by design.
- Current batch `release-8c77cba8`
  (resident `0x237d3fd2`). Hooks/data are 70/28.
  Flash the current batch only. Current
  values (manifest authoritative):
  - `loader-eg.bin` sha256
    `2b5c5fa801efb92fda74e70cf064026a79213a20a49778dd11a7ed4a5aa6c627`,
    base resident `0x10b37040`
  - `EG162080.BIN` 34,815,510 B, sha256
    `8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c`,
    resident `0x237d3fd2`
  - Font tail 1,312,668 B; Simplified Chinese 867 to 3900 glyphs
    (+3012 GB2312 level-1, +20 ASCII, +own Noto 阱 U+9631)
  - `tests/run.sh` is the current suite (hook audit 70/28 + loader and
    host Unicorn tests, lamp and the 59-check boot-wait test
    included). AF/REMOTE come from `../packages/` or the current
    batch record; never use or re-stamp copies from other batch
    directories. The grey frame is in the AF package (step 4 /
    divider 1, acquire at arm only)
- **Offline results are not camera verification.** Unicorn/QEMU
  do not model sequencer timing, audio, companion-MCU power,
  shutdown sequencing, or stock drawing pixels; the boot-wait
  test proves the polling and fallback logic only, not when the
  GUI or the card is ready on a camera, and an emulator load
  count does not stand for a camera one. Technical boundaries
  to keep stated as such: the HDMI 960x540 canvas is an inferred
  conversion, not a stock-table reading; the live-view frame
  copy's effect on recognition frame rate is not quantified
  (step 1 copies 98 KiB per frame, and a job overrun drops the
  next frame); touch input is not implemented; PTP cannot select
  the extended exposure tiers; no new image widget exists on the
  shooting screen, so shooting prompts are HUD text. Do not
  upgrade any of these into a measured or verified claim.
- Scope: loader body + all host APIs + static firmware changes (zebra,
  focal display/realtime refresh, host firmware-side static data and
  hooks, font, chip icon) + package format/packing tools
  (`meta_section`, sample `pack_patch`) + loader-only tests. Feature
  packages are **not** here; see [../packages/](../packages/).
- Static diff vs stock: 24,833 differing bytes in the base EG
  (manifest `diff_bytes_vs_stock`), enumerated by the hook audit
  as 70 hook sites + 28 data differences + 8 caves. Zebra/focal
  are static, no switches, by design.
- Some source docstrings cite `loader-research/*.md` reports that are
  not in this repository — provenance only, not paths that resolve.

Safety statement to use in user-facing text: this is an uncertified
third-party firmware modification, not affiliated with Nikon; flashing
can brick the camera or lose data and may affect the warranty. The
only recovery is flashing stock `Z_6_0380.bin` through the stock
updater. There is no rescue package and none may be presented as a
safety net; if the camera cannot enter the stock upgrade flow, this
repository cannot recover it.

The two Z30 JSON files under `third_party/` are included in this
repository; neither contains Nikon firmware bytes, keys or stock
glyphs. `z30_120_extra_glyphs_font2.json` is Noto Sans CJK outlines
(SIL OFL 1.1) converted by WonderLantern WL-Z30 — not Nikon glyphs —
trimmed here to Simplified font 2 (3064 records, 44 overlapping Z6
stock unused, 3020 glyphs actually taken). It is read unconditionally
by `build_font_tail.py` (and as the byte-exact guard by
`tools/build_noto_glyphs.py`); this repository has no script that
regenerates it (upstream's tool does). `--no-font` is a bring-up shape
only, not a release. `z30_120_zero_samples.json` is 511 container
known-zero offsets (a WL-Z30 version-specific observation, MIT; no
firmware bytes, mask table or keys — container offsets, not font
data), read only when decoding the user-supplied stock
`Z_30_0120.bin`; `load_z30_eg()` accepts a byte-exact extracted Z30
EG first, bypassing it. Package glyph checks read neither file
(stock EG coverage + GB2312 level 1 + the own Noto table). The
remaining build inputs are the user-supplied firmware files
(../firmware/README.md).

## Build (under loader/)

```sh
pip install -r requirements.txt   # keystone-engine 0.9.2 / capstone 5.0.9 / unicorn 2.1.4; verified Python 3.12.3
python3 src/build_release.py \
  --stock-eg /path/eg1620_038000.bi \
  --z30-firmware /path/Z_30_0120.bin \
  --out-dir build
# outputs: build/EG162080.BIN + OFL-Noto-CJK.txt (OFL only with font tail)
#          + loader-eg.bin + loader-manifest.json + release-manifest.json
Z6_STOCK_EG=/path/eg1620_038000.bi sh tests/run.sh  # Z6_BUILD_DIR unset = loader/build; if set, use an absolute path (run.sh cds into tests/)
```

Inputs, both user-supplied; this repository contains no Nikon firmware,
no extraction tool, and no keys:

- Stock Z6 C 3.80 EG `eg1620_038000.bi` (33,502,842 B, sha256
  `1e6348d5...d25c`; full value in the manifest), extracted by the user
  from `Z_6_0380.bin`. `--stock-eg` or `$Z6_STOCK_EG`.
- Stock Z30 C 1.20 `Z_30_0120.bin` (or a byte-correct EG), only for 12
  Simplified glyphs missing on Z6, present in stock Z30, absent from
  the Noto extra table. `--z30-firmware` (alias `--z30-eg`) or
  `$Z30_STOCK_EG`. A wrongly decoded Z30 EG is rejected by sha256 — do
  not work around that check.

Parameters and variants:

- `build_release.py`: `--stock-eg`, `--z30-firmware`/`--z30-eg`,
  `--out-dir`, `--no-font` (skip font tail; Chinese shows boxes,
  bring-up only, different resident; the OFL licence copy is written
  only with the font tail, not under `--no-font`), `--skip-loader`
  (reuse existing `loader-eg.bin` + `loader-manifest.json` in the
  output dir; the EG is asserted against that manifest's sha256;
  `--stock-eg`/`$Z6_STOCK_EG` is still required and resolved first).
  A failed build does not delete stale outputs already in the output
  dir -- judge success by exit code and the printed manifest, never
  by a file merely existing. Its `RESIDENT_PARTS` is bound by
  assertion to `build_loader`'s resident CRC inputs.
- `src/build_loader.py --stock-eg ... --out-dir ...` alone builds only
  the base EG.

## Flashing and recovery

- `EG162080.BIN` is itself the flashable file; no container repacking
  step exists in this project: place it at the card root and run the
  camera's normal firmware upgrade flow.
- Procedure, in order: have the stock `Z_6_0380.bin` recovery path ready
  first; flash `EG162080.BIN` (if the updater refuses or errors, stop —
  do not retry repeatedly); boot **without a card** and confirm no Err;
  only then add packages under `Z6\`, current batch only, old-batch
  packages removed, photos untouched; check `Z6\WL.LOG` for `S=01`.
- If something goes wrong, flash stock `Z_6_0380.bin`.

## Files (per file)

| File | Responsibilities |
| --- | --- |
| `src/build_release.py` | Clean whole-batch build from source + user EG; assertion-bound to `build_loader` resident inputs. |
| `src/build_loader.py` (5181 lines) | Loader Thumb assembly (registration skeleton, card scan up to 16 packages, four-layer validation, EDITS/INIT, `WL.LOG`), static patches (zebra 2 NOPs, focal trampoline + realtime refresh v2), host assembly into caves, resident CRC, tail CRC16, `loader-manifest.json` (**sole authority for package-side addresses**). The architecture summary is in the header docstring; read it first. |
| `src/build_font_tail.py` | Simplified font-extension tail, build + assertions, plus the project's own Noto table (867 -> 3900 code points: +3012 GB2312 level-1, +20 ASCII, +阱 U+9631; tail 1,312,668 B). Font 2 is 2048-em outlines, so one record serves the menu and all HUD size tiers. |
| `src/menu_host.py` | Menu host (B cave): eighth tab, 10 rows, sub-pages 8 groups x 8 rows, choice list page (5-row window, up to 32 items), language rule. **Constants are baked into the assembly text** — see the NOTE at the top and edit with extreme care. |
| `src/toplcd_host.py` | Top-LCD host: single-owner digit API, exposure-event dispatch, power latch. |
| `src/sound_host.py` | Audio host (C cave): own consumer task, 48 kHz stereo PCM. |
| `src/sound_trig_host.py` | Audio trigger host: passive tap on the stock callback common to all three exposure routes. |
| `src/slow_tier_host.py` | Firmware-side static data and hooks for the Slow host API; must stay static (boot-time descriptor cache). |
| `src/slow_dial_host.py` | Slow host dial-side hooks: boundary clamp + multistep guard. |
| `src/grid_host.py` | Grid host: firmware holds only 5 hooks + dispatch + `grid_set`; handler logic is supplied by the caller via a handler table. |
| `src/input_host.py` | Input host: report-publish arbitration (slot 0 = menu/playback remap, slot 1 = full-press eat), shutter/pair/event/capture four-layer full-press interception. The second handler argument is a report pointer or a small `src` integer (0/1/2/4 firmware; 3 is package-side), not uniformly NULL; the layer contracts are in its docstring -- do not simplify them away. |
| `src/hud_host.py` | Shooting banner API (`hud_version()` 4; the manifest `hud.desc`/`contract` description still says v2 and omits the font-size bits -- the code and this file are authoritative) + EVF/HDMI display modes + per-commit re-assert (F cave 2264 B, manifest `hud.bytes`, + E fragment 1323 B + D 334 B): packages only publish, firmware measures width, stock commit path renders. |
| `src/lamp_host.py` | Access-lamp host (G-cave tail 184 B + B-cave stub): hook on stock light-on `0x101E5352`, `lamp_set`, update-blink LR pass. No timer. |
| `src/wide_af_host.py` | Wide-area detection (S)+(L) host v3 (H cave 1,020 B + C-cave CV/AF-task veneers): 16 photo-only sites (CV 5, AF select/job/publish 4, display 3, focus drive pdaf/desc, engine engset/engmsg), shared dispatch core + `wide_af_set`, stock replay when no package/off/bad magic/zero entry/video; logic in the AF package adapters. No timer/task/lock. |
| `src/tab_icon_host.py` | Eighth-tab chip icon (group 9, 5 PNGs + colour bar, lookup hook). |
| `src/diag_layout.py` | Shared RAM block / fragment address map. |
| `src/diag_host.py` | Zero-fill of retired diagnostic fragments; keeps the address map stable. Do not delete. |
| `src/meta_section.py` | META section (type 5) + pkg_id registry. |
| `src/pack_patch.py` | Sample package + bad-package fixtures (badcrc/badorig/badforbidden x2). |
| `src/z6_paths.py` | Path / environment-variable resolution. |
| `third_party/z30_fonts.py` | WL-Z30 `fonts.py` trimmed (decode/encode/extend_font verbatim; Z30 package-resource loading removed). MIT, WonderLantern. |
| `third_party/z30_container.py` | Z30 container unpacking; plumbing only changed. MIT. |
| `third_party/z30_120_zero_samples.json` | 511 Z30 C 1.20 container known-zero offsets (WL observation, MIT; no firmware bytes). |
| `third_party/z30_120_extra_glyphs_font2.json` | 2.0 MB, Simplified font 2 only; Noto outlines, OFL. The Noto font file itself is not included, only converted glyph records. |
| `third_party/z30_font_source.py` | WL-Z30 Noto outline conversion (MIT, verbatim except the Glyph import and an optional .ttc face index). Only `tools/build_noto_glyphs.py` imports it; the firmware build needs no fontTools. |
| `third_party/noto_cjk_sc_extra_glyphs_font2.json` | Own extra glyphs outside GB2312 level 1 / stock / the WL table (currently only 阱 U+9631), Noto Sans CJK SC outlines converted with WL's method and placement, OFL, records only. `packages/common` reads this same table for its coverage set. |
| `tools/build_noto_glyphs.py` | Regenerates that JSON from a user-supplied Z30 firmware + Noto Sans CJK SC Regular (fontTools); refuses to write unless a fixed set of WL-table glyphs regenerates byte-identical. `--write` / `--check`; see its docstring. Adding a character also means updating the exact counts in `build_font_tail.py`. |
| `third_party/LICENSE-wl-z30-MIT.txt` / `OFL-Noto-CJK.txt` | Licence texts. Attribution is mandatory; see Prohibitions. |
| `assets/chip-alpha-M32-box-64x52.png` / `chip-M32-box-64x52.svg` | Chip-icon alpha PNG (build-required) and its SVG source. No icon generator is included. |
| `tests/run.sh` | Packs the sample fixtures, then runs the hook audit and the eleven Unicorn tests below. |
| `tests/audit_hooks.py` | Hook/data diff audit: 70 hook sites + 28 data differences vs stock. |
| `tests/test_loader_unicorn.py` / `test_slow_unicorn.py` / `test_tab_icon_unicorn.py` (35 items) / `test_focal_rt_unicorn.py` / `test_menu_groups_unicorn.py` | Unicorn tests for loader, slow host, tab icon, focal realtime, menu subpage groups (8-group registration, caps, group load) / `test_menu_subrows_unicorn.py` (7/8-row subpages end to end: finalize, entry, in-place toggles, choice round trip, no group bleed, canaries) / `test_menu_nested_unicorn.py` (nested flip, back 933/934, style-111 getter restore + HUD self-heal) / `test_lamp_unicorn.py` (access-lamp host; 25 checks) / `test_wide_af_unicorn.py` (wide-area detection host: 16 sites stock replay, adapter registers, setter; 243 checks) / `test_boot_wait_unicorn.py` (boot callback + ready check: gate closed never polls the card, load at attempt k with r7=k, attempt-51 card-only fallback, 131-attempt timeout at 130 x 100 ms, delay abort, re-entry zero calls; 59 checks) / `test_scan_unicorn.py` (card-scan callback + S=02 diagnostic: FAT short and exFAT long names, collisions, AppleDouble, near suffixes, dedup, 16-cap, counters, scan error verbatim; 58 checks). |
| `requirements.txt` | keystone-engine 0.9.2, capstone 5.0.9, unicorn 2.1.4 (tests only). |
| `README.md` / `FIRMWARE.md` / `AGENTS.md` | Human guide / per-item firmware and host-API documentation / this file. |
| `.gitignore` | Local ignore rules for build output and firmware-class files (`build/`, `*.bin`, `*.bi`, `*.PATCH`, etc.); root rules also apply. |

Tool entries (everything else under `src/` and `third_party/` is an
imported module with no CLI; `build_font_tail.make_tail()` is called
by `build_release.py`):

- `src/build_release.py` / `src/build_loader.py`: parameters above.
  `build_loader.py` builds the base EG of the release; follow the
  flashing procedure above.
- `src/pack_patch.py`: no arguments. Reads `$Z6_BUILD_DIR`
  (default `loader/build`) `loader-manifest.json`, writes the SAMP
  sample `WL.PATCH` plus `WL-badcrc/-badorig/-badforbidden/
  -badforbidden-b.PATCH` fixtures there. `tests/run.sh` runs it
  first. Not a feature package for installation on a card.
- `tests/audit_hooks.py`: no arguments; needs `$Z6_STOCK_EG` and a
  build dir with `loader-eg.bin` + manifest. Audits the **base** EG:
  70 hook sites + 28 data diffs + 8 caves (as declared in
  `SITES`/`DATA_RANGES`/`CAVES`), whole-instruction coverage,
  re-entry targets, input/shutter literals, three retired diag hooks
  back to stock; nonzero exit on any mismatch. The font tail's two
  font-table pointers (`0x103FCA94/98`) are outside 70/28 because
  the base EG has no tail. A data-diff identity mismatch means an
  undeclared change — investigate it before registering anything.
- `tools/build_noto_glyphs.py`: `--z30-firmware` and `--noto`
  required, `--font-number` for `.ttc`, exactly one of
  `--write`/`--check`. Needs fontTools (not in
  `requirements.txt`), user-supplied Z30 firmware, a Noto Sans CJK SC Regular
  font, and the in-tree WL glyph table as its byte-exact
  guard. Writes only `third_party/noto_cjk_sc_extra_glyphs_font2.json`.

## Package format and loader contract

Card path `A:\Z6\*.PATCH`: FILESVC op24 scan (two passes, masks
0x27+0x07) accepting case-folded `.PATCH` and `.PAT`, name 5..12
chars, `._` AppleDouble names skipped, sorted by name, cap 16
(truncation logged). Stock FILESVC delivers only 8.3 short names
on FAT12/16/32 (AF.PATCH enumerates as AF.PAT, a collision as a
unique AF~1.PAT) and its open validator rejects a long-name path
there outright, so the enumerated name is the one opened; exFAT
gives the long name. Identity is META pkg_id plus the four-layer
validation, never the filename: a stray .PAT is zero-write
rejected by validation, and a FAT AppleDouble short name (writer-
dependent, e.g. `__AF.PAT`) likewise only costs a slot and an
`S=04` line. The callback and the S=02 diagnostic are the H-cave
scan fragment (`SCAN_FRAG`, after the wide-area AF host; the
A-cave collect chunk keeps only the stable stubs and helpers),
reached by movw/movt tail stubs, H being past b.w range of A. One
package file at most 1 MiB (`0x100000`; over that, or under the
24 B header, is `S=04`). Log
`A:\Z6\WL.LOG`: first the `LOADER S=NN` marker (below), then one
line per package (`S=/E=/T=/B=/M=/P=`), trailing MENUHOST line.
No packages: an `S=02` line whose M is the stock scan error
verbatim when the scan failed, else
`0xCC000000 | min(enumerated,0xfff)<<12 | min(rejects,0xfff)` --
callback entries over both passes (the marker WL.LOG included)
and entries rejected for name shape or suffix; directories,
duplicates and the 16-cap are enumerated only. No card: silent
timeout, no log. Card filesystems by design are FAT32 and exFAT
(the Z6 formats 32 GB and below as FAT32, larger as exFAT);
FAT12/16 are not supported, the shared short-name mechanism
notwithstanding. **FAT32 has not been verified on a real FAT32
card**: the short-name scan path is implemented and Unicorn-tested
only, so do not state FAT32 support as camera-verified. `WL.LOG` prints the enumerated name, so FAT32
lines carry short names whose exact spelling is the writing
system's. The malloc-failure fallback hard-codes
`A:\Z6\WL.PATCH` and therefore works on exFAT only; no release
contains that file, so it is not a support surface.

Boot wait (code and its comment in `src/build_loader.py` are
authoritative): no initial fixed delay. The callback makes up to
131 attempts, 100 ms of stock task delay between attempts
(nominal checks 0, 100, ..., 13000 ms; no sleep after the last).
Attempts 1..50 first require the GUI gate `[0xC181F930] != 0`
(the stock GUI page-stack word, whose only nonzero writer runs in
stock stage-3 GUI init after the menu page table is registered,
so a nonzero gate implies that table exists) and only then check
the card; from attempt 51 (nominal 5000 ms) the gate is dropped
and only the card is checked, through the nominal 13.0 s window.
States 1 running / 2 loaded / 3 silent timeout / 4 delay aborted;
event bit0 clear or a nonzero state makes no calls at all. The
callback is exactly 98 B so `load_attempt` keeps its address
(build-asserted). `WL.LOG`'s first line
`LOADER S=NN` records the attempt that loaded, NN in hex;
nominal wait is `(N-1) x 100 ms` from the callback, not from the
power switch, and stock delay granularity plus the checks
themselves make the real wait slightly longer. `N >= 0x33` means
the gate or the card was not ready before 5 s and the fallback
loaded -- not a failure. Do not add a fixed delay or move the gate
into the ready check (zero slack there). Package INIT runs as soon
as the gate and card allow: a host or package
change that assumes stock services have long been up must check
this timing. Any change to this timing is checked on camera
across the boot edges it can move -- persisted switches on at
boot, packages that start stock subsystems at boot, standby
wake, and no card -- not by the Unicorn test alone.

Header, 24 B little-endian: `Z6LP`, format=1, resident_id,
link_base=`0x20000000`, body_len, body_crc32. Sections: type u16,
flags u16 (bit0 REQUIRED), len u32.

- 1 TAIL
- 2 RELOCS (count + `(type<<28)|offset`; 0=ABS32, 1=MOVT)
- 3 EDITS (count; per item addr u32, len u16, nreloc u16, expected,
  replacement, pad4, relocs)
- 4 INIT (count + tail offsets)
- 5 META (pkg_id, version, flags, n_deps, n_res, name[16], deps,
  res{kind,lo,hi}; kind 1 page, 2 slot, 3 ID, 4 summary retired,
  5 edit region)

All validation precedes any write: magic/format, CRC32, resident, every
edit's original bytes + structure + forbidden regions, META
dedup/dependencies/resources. A bad package writes nothing and does not
block later packages, **except** `S=0b` page-table assertion, `S=0f`
readback, and `S=0e` INIT failure, which stop the whole round (already
written, no rollback).

S codes: `01` OK, `02` no files, `03` read, `04` format, `05` resident
mismatch, `06` no memory, `07` CRC, `08` structure, `09` original-byte
mismatch, `0a` close, `0b` page table, `0d` unknown section, `0e` INIT,
`0f` readback, `10` duplicate pkg_id, `11` missing dependency, `12`
resource conflict, `13` edit in forbidden region, `14` over 16 packages
truncated, `15` bad META. `0c` is unused.

The menu host pre-registers pkg HOST (page 0 / slots 277-299 / IDs
`0x2400-0x240b`); retired MENU/WL packages get `S=12`. Legacy packages
without META have pkg_id=0 and do not register.

Resident fingerprint: crc32(A cave [resident word zeroed] + loader hook
+ B/C/D/E/F/G caves + input hook + HUD commit/traverse hooks +
access-lamp light-on hook + GRID XMP crd-closing hook + H cave +
the sixteen wide-area detection hook sites, in that order;
`build_release.RESIDENT_PARTS`); the font
batch adds the font-table literals + tail. Resident word at
`0x1002F7F0`. **Any cave/hook/font byte change means the resident
changes and all packages must be repacked or re-stamped; old packages
get `S=05`.** Re-stamping changes only header bytes 8..11 (body CRC
excludes the header) and is allowed only when the body is genuinely
compatible.

## Host API contracts

AAPCS Thumb; call addresses need `|1`. Most APIs require the menu RAM
block, else ERR_STATE degradation to stock. "INIT only registers menu
rows" is **not** the rule: main and sub rows must register in INIT,
before finalize, and the shared INIT skeleton runs a package's enable
segment only after its main row registered -- SLOW (slow switch), SOUND
(audio stage), GRID (handler table), LAMP (`lamp_set`) and JOY/PIXEL
input registration all call hosts there. Preconditions differ per host
and must be copied with the example: slow/audio/lamp (and top-LCD) block
derivation accepts the pre-finalize pointer (+0x24 fallback), the input
table is shadow RAM and needs no menu block, `grid_set` resolves the
block through toplcd `tl_block` (published preferred, pre-finalize
fallback) so INIT registration works, while grid dispatch/XMP wrap,
and HUD go through menu `get_state`, which accepts only the
published (post-finalize) block -- HUD is used after finalize, and SLOW's top-LCD exposure callback registers
lazily from menu callbacks. Do not generalise one host's timing to the
others, and do not ignore enable-segment return codes.

### Menu

`register 0x10D30840` / `register_sub 0x10D32900` /
`choice_open 0x10D3107E`. Descriptor 32 B, copied by the host:
`+0` size_version (low16 at least 32, high16=1), `+4` u16 order_key,
`+6` u16 flags (bit0 sub-page entry, bit1 label is a {zh,en} UTF-16
pointer table, high byte = sub-page group 0-7), `+8` label_utf16,
`+12` value_fn(ctx) returning ASCII, `+16` action_fn(ctx), `+20`
summary_fn(ctx), `+24` ctx, `+28` summary_prio. Returns 0 / 1 ERR_FULL
(over 10 rows) / 2 ERR_BAD_DESC / 3 ERR_STATE. Sub-pages: 8 groups,
up to 8 rows per group (`register_sub` group > 7
is ERR_BAD_DESC, 9th row of a group is ERR_FULL; main registration
does not validate the group byte and the group load clamps an
out-of-range entry to group 0). Groups are a host RAM table only
(descs at block +12000, 256 B stride = 8 descs exactly, the
8 u32 group counts separately at +14048; block 14080 B) sharing the one subpage object, page record, and
slot/row-ID pool -- no stock ID or cave cost per group. Controls/dispatch/events/stubs/slots are built for 10 rows and geometry
holds the 8 screen rows (last box y426..474), so a subpage is
total=n / per_screen=n, one screen, no scrolling; the current-group
copy is 4288..4544 (the full stride, exactly between the top-LCD state
and the subpage object; `sub_group_load` is boxed by the next B-cave
patch at +72). 9+ rows would need a wider stride, a relocated copy, and
per_screen capping in the three n|n<<16 sub meta writes. The choice
5-row window is a separate synth array. Group numbers are a static project-wide allocation
with no runtime arbitration and no META resource kind: two packages
on one group merge into one subpage under the shared 8-row cap, so a
new package takes a group no existing package uses (current allocation: 0 SOUND, 1 GRID frame+guides+crop mark six rows, 2 SLOW long exposure, 3 PIXEL, 4 AF parent, 5/6 AF nested; **only 7 is free** -- see ../packages/REGISTRY.md). Main-menu rows are not the binding constraint: cap 10, the eight feature packages (PIXEL, AF, REMOTE, SLOW, GRID, SOUND, JOY, LAMP) take 8 rows on one screen, DEMO makes 9, and a probe package also fits; input slots 2/2, only submenu group 7, and the single-owner resources are the binding limits (no timer, input-slot or group expansion is implemented); the stock timer table is also 9/9, but periodic work does not need a slot -- a package builds its own task and paces it with the stock task delay (see FIRMWARE.md resource ledger; the current always-on sleep-loop example is SOUND's interval task `Z6SNDIV`, and a new loop still checks shutdown/standby and switch-off behaviour on camera).
An entry row's `action_fn` is not called; sub rows toggle in place
(`action_fn`, then the host rewrites slots and rebinds the row, so
`value_fn` ASCII such as ON/OFF shows in the row's value column and
the user stays on the subpage). Register at least one sub row for
every entry: an empty group leaves the sub count 0 and later entries
stop opening. Nested subpages (used by AF):
`sub_open 0x10D32498` = `menu_sub_open(group, {zh,en} title table)`
called from a sub row action flips the current subpage in place to
another registered group (ordinary descriptor rows, so toggles stay on the page);
one level only, back reloads the parent group, reselects the entry
row and leaves the framework destination 933 (stay) -- plain sub
back is still 934. Refusals are ERR_STATE (not sub view, already
nested, empty/out-of-range group, null title). `view_reset` clears
the nest. Sub rows may open a choice list. Choice descriptor 32 B {size|ver<<16, title table, count_fn,
label_fn, current_fn, set_fn, preview_fn, ctx}: 5-row window, up to 32
items, move previews, OK confirms, left rolls the preview back.
Language: Simplified Chinese (26) uses zh + font 2; everything else
English + font 19.

### Top LCD

Stubs from `0x10D31240`, 4 B apart. Full return codes (header of
`src/toplcd_host.py`; the same number means
different things per entry): `acquire(token)` 0 / 1 ERR_BUSY (other owner
or power-latched) / 2 ERR_BAD (zero token) / 3 ERR_STATE (no menu block);
`release(token)` 0 (rebuilds the stock/ext field and flushes) / 1
ERR_NOT_OWNER (including no state, zero or mismatched token);
`set_digits(token, packed, dot)` 0 / 1 ERR_NOT_OWNER (including no state,
power-latched, zero or mismatched token) / 2 ERR_BAD_DIGITS (rejected
whole, no state change, no flush), packed =
`d0|d1<<8|d2<<16|d3<<24`, digit domain 0-9 / 0xff blank / 11
(double-quote glyph) rightmost only (10 or a misplaced 11 crashes the
companion MCU); `refresh()` 0 (rebuild + override + flush, no owner
needed) / 3 ERR_STATE (no menu block, or power-latched);
`exp_register(cb, ctx)` 0 (same cb+ctx re-register idempotent) / 1
ERR_BUSY / 2 ERR_BAD (zero cb) / 3 ERR_STATE, with cb(ctx, event),
6=start, 7=end, 15/16=safety (single registrant; the audio host sees
every event first; callbacks must be light). Only a stock visible build
releases the power latch.

### Audio

From `0x10D497FA`. `sound_stage(pcm, bytes)`: 48 kHz stereo s16,
4..0x40000 bytes, 4-aligned, copied without touching stock audio,
returns 0/2/3/5. `sound_trigger(flags)`: bit0 = preview, asynchronous
acceptance (0 = queued, not audible). `sound_stop()` asynchronous.
`sound_state()`; `sound_diag(idx)`. No pre-arm, delay, retry, or grace.

### Slow

From `0x1002F104`. `set_enabled(on)` returns actual state (first ON may
lazily initialise host data; OFF may be delayed); `get_enabled()`;
`current_tier()` returns 0..10. No caller or switch off = stock.

### Grid

`grid_set 0x1002FFE4`: `grid_set(cfg, table)` returns 0/3. cfg bit0
frame, bits1-2 ratio, bit3 mask outside frame (the source's
`crop_on`, not the NEF crop mark), bit4 guides, bits5-6 line type. Table
{frame_fn, crop_fn, ctx, suppress_fn, xmp_fn}. No registration = stock path.
**cfg is stored and never read**: dispatch consults only the handler
table; the display truth is the caller's package state, read by the
handlers via ctx. Changing cfg alone, or re-calling `grid_set` with a
new cfg and the same table, changes nothing on screen; the cfg bits are
the caller's own packing convention, not an executed host contract.
Single registrant, a later registration overwrites the table pointer
with no arbitration. `grid_set` uses toplcd `tl_block` (INIT-usable);
dispatch and the XMP wrap use published-only `get_state`. The fifth
hook is the stock crd writer's closing append (`0x10194902` ->
36 B B-cave wrap `0x10D323C8`): stock append unchanged first, then
optional `xmp_fn(ctx, buf, meta_ctx)` (buf {cursor, remaining,
overflow}); all mark logic and guards live in GRID, fail-closed.
The hook bytes are in the resident CRC (build_loader + build_release
RESIDENT_PARTS, same order).

### Input

`register 0x1002FD82`: `input_register(slot, fn|1, ctx)` returns 0/-1
(bad slot, or fn low bit clear). Slot 0 menu/playback remap; slot 1
full-press eat; no occupancy check, no unregister, INIT once only. The
second handler argument is **not** uniformly `live=NULL`. A slot-1
handler has six entry shapes -- the report, four firmware layers, and
the package-side dispatcher -- and slot 0 only the report:

| Shape | 2nd argument | 3rd argument |
| --- | --- | --- |
| Input report | live report pointer (slot 1 sees word0 with the full bits masked; if not eaten they are restored before slot 0, if eaten slot 0 still sees the masked report; slot 0 runs either way) | original word0 |
| src=0 full-press publisher (firmware) | integer 0 (the only layer whose second argument is zero) | state, nonzero down / 0 up |
| src=1 pair dispatch (firmware) | integer 1 | state 1/0 |
| src=2 event bus (firmware) | integer 2 | state 1/0 |
| src=3 input dispatcher (package-side, not firmware) | integer 3 | state 1/0 |
| src=4 capture-request gate (firmware) | integer 4 | always 1 |

So `handler(ctx, live_ptr, orig_word0)` and `handler(ctx, src, state)`
share one signature, distinguished by the second argument (PIXEL tests 4
first, then <=3, else treats it as the report pointer); nonzero return =
eaten, read only for slot 1. Counting: report + four firmware layers +
one package route = six shapes; the dispatcher is the fifth route only
when counting routes beyond the report. It is installed package-side at
arm time after signature validation (PIXEL `pix_disp_install` swaps in
`pix_dispatcher`, never swaps back, gates instead); firmware provides
only report arbitration and the four layers. One press can arrive at
several layers, so the handler owns duplicate handling, down/up pairing
and letting its own captures through. Hook addresses are in
`input_host.py`'s docstring and the package shape in PIXEL's
`pix_input_handler` -- read them before touching this API, and do not
simplify the layers away. No I/O, allocation, or logging in callbacks.

### HUD

From `0x111E24C0`; `hud_version()` returns 4, descriptor version still 1.
`hud_show(desc)` / `hud_update(token, desc)` / `hud_clear(token)` return
0 / 1 BUSY (another owner; for update also no owner or owner mismatch) /
2 BAD (descriptor, text or geometry; update token not equal to the
descriptor token; zero clear token) / 3 STATE (no published menu block,
or state magic mismatch); clear also returns 0 when there is no owner or
the banner is not desired. `hud_state()` is not in that set: it returns
a packed state word -- byte0 last_err, byte1 visible (0 hidden / 1 shown
/ 2 context-hidden), byte2 desired bit (0/1), byte3 low 8 bits of the
publish generation -- or -1 with no menu block or a magic mismatch;
never read it as a 0/1/2/3 error code. The built manifest's
`hud.desc`/`hud.contract` description still says API v2 and omits
the font-size bits (geom_flags bits10-11, below): addresses come from
the manifest, the contract from this file and `src/hud_host.py`. Packages only publish
(zero stock GUI calls; timers/workers may publish), text copied at
publish, single owner, hidden in menu, shown in playback, timeout/clear
wake the display, appearance does not (a static scene waits for the next
stock refresh).

Descriptor: `+0` size_version (low16 at least 32, high16=1; the
geometry at +32 is read only when the size is at least 44, so
32..43 means all-default geometry), `+4` token,
`+8` flags (bit1 {zh,en} table / bit2 ASCII / neither = single UTF-16;
both bits, or any other bit, is BAD),
`+12` timeout_ms (0 or 500..30000), `+16` text, `+20..31` reserved,
write zero, `+32` geom_flags (bit0 x, bit1 y, bit2 w, bit3 h, bits8-9
anchor 0 centre / 1 left / 2 right, bits10-11 font size 0 default
36 px / 1 small 28 / 2 large 44 / 3 bad, all other bits 0), `+36` u16 x,
`+38` y, `+40` w (minimum width), `+42` h (px-2..160). Defaults: centre
360, y 70, auto width, h px-2 (26/34/42). Firmware measures width in
the displayed language (ASCII px/2+2 / non-ASCII px+2, sum-2+24;
16/30, 20/38, 24/46); a supplied width is only a
floor. Auto width over 720 rejects the whole banner. Text change erases
the union rectangle. Coordinate space 720x480; the box is translated
into the screen, never shrunk. Text limits UTF-16 1..32 / ASCII 1..32,
rejected whole, never truncated. Font sizes: stock style table `0x11EB6380` font 19 is 28/36/44 px
(styles 3/2/27), glyphs are 2048-em outlines (font 2 included), tracking
2 at every tier. The runtime style table `0xC201AF74` is global, so the
HUD writes px only into host-owned style 111 (`0xC201B664+1`) and routes
ASCII through 111 too — never resize stock style 2. Style 111 is
**shared with the own menu**: a stale font in it garbles the
Chinese menu. Contract: the
menu page getter restores {Simplified 2 / other 19, 36, 100, 2}
before returning any own page object ((2,0)/(2,955)/(2,956)), and
the HUD re-assert rewrites its own font+px every commit, so neither
side can stick the other with its values. Do not add a third writer
without joining this contract. Px is normalised into the
published flags bits16-23, so a size-only change re-renders with union
erase; EVF/HDMI anchor scaling still does not scale rect or px.

Displays: the
stock refresh mode byte `[0xC18237E6]` is 0 LCD / 1 HDMI / 2 EVF, roots
`0xC201E6A0/E768/E830`; the one widget hangs in all three, as stock
controls do. Package coordinates stay 720x480 — the host scales anchor
x/y by canvas (LCD 720x480, HDMI 960x540 **inferred**, EVF 1280x960;
default banner EVF centre 640, y 140), never scales rect size or the
font size, and clamps per canvas. Mode is part of the rendered
identity (a switch fully re-renders), previous rects are per mode, a
live-surface mask makes clear/expiry erase each painted surface once,
and a same-publish display re-render does not restart the timeout.
EVF+HDMI subset refresh temporarily runs mode 0
with root 0 re-pointed to HDMI; not special-cased (stock subset controls
draw LCD geometry there too). F-cave branches must stay `.w`: Keystone
narrow-branch relaxation mis-encodes absolute `bl #addr` targets in the
same assembly (`check_branches` catches it); E is relaxed (internal
labels only); `check_branches` checks F conditional branches too.

Lost-paint rule (do not optimise away): stock
traverse clears a widget's dirty bit unconditionally after the
painter (`0x10297402`), and the eye-sensor switch runs a GUI
migration outside commit (`0x103e98d4`: clear, root channel
re-point, dirty-all, direct traverse) plus flush/present, so a
banner painted once can lose its pixels with every field clean.
A desired banner in shooting context is therefore re-asserted on
EVERY commit dispatch -- current root as parent, this mode's
stored rect at `+0x10/+0x58/+0x98`, binder + cache invalidate,
visible + widget/root dirty -- exactly the per-refresh
re-evaluation stock controls get. The union erase rect exists
only for the full-render transition paint; re-asserts erase the
current rect alone. Invisible banners are never re-dirtied, and
re-asserts touch no deadline. Never zero `+0x60` per round (the
painter lazily allocates it; dropping the pointer leaks pool
objects) -- the stock invalidate (`cache+0xd8=1`) forces layout
rebuild. No delay/retry timer, switch hook, or second widget.

### Live-view grey frame (not in firmware)

No firmware API. The whole grey-plane access (seven RAM
associate slots, validation chain, double buffer) lives in
the AF package, its sole consumer (`packages/af/af_lv.c.inc`,
same ABI the former host had); the manifest carries no
`lv_frame` key and menu-block 9256..9415 is spare zero. The
seven slots are a single resource: no other package may swap
them or acquire a second stream.

### Access lamp

`lamp_set(on)` at `lamp_host.BASE` `0x11211440` (G-cave tail; manifest `access_lamp.set` authoritative; one flag word, no owner arbitration, last caller wins) -> 0 OK / 3 no menu
block.  One static hook on the stock light-on entry `0x101E5352`
(covered movs r1,#1; mov r2,r0) via a 10 B B-cave long-jump stub
`0x10D3288C` (G cave is past b.w range; resume likewise
movw/movt/bx ip).  Flag menu-block +8144: 0 stock/on,
`0x5A364C00` off, anything else stock.  Off returns 0 (stock
always returns 0), no request queues; extinguish `0x101E5368`
and AF-assist `0x101E5302/5308` untouched; firmware-update blink
passed by LR `0x10274E89` (Thumb bit set; LR itself is odd).  Block
derivation +0x28-2496 with +0x24 pre-finalize fallback, so INIT
after menu_register works.  No timer/task/polling.  Until the loader has loaded and a package has registered,
boot lights as stock (that interval now varies with the poll); lit-when-switched-off finishes the write;
that cancelling a never-queued request is harmless is a static
inference.

## Code caves and key addresses (C 3.80 only)

- A `0x1002D884..0x10030000` loader + slow + strings + resident word
  (L1 template starts at `0x10030000`; never cross it)
- B `0x10D30840..0x10D32C00` menu / top LCD / icon / fragments
- C `0x10D49704..0x10D4A000` slow-host static data + audio (final word `0x4E`
  asserted)
- D `0x1115B632..0x1115BF28` language-text padding gap: slow-host
  static data + fragments
- E `0x111F9896..0x111FA18C` same kind: slow-host static data + HUD fragment
- F `0x111E24B6..0x111E2DB0` HUD host
- G `0x11210C76..0x11211570` same kind: lamp host in the tail,
  the rest zero (last word zero, pointed at)
- H `0x111CB0D6..0x111CB9D0` same kind: wide-area detection (S)/(L) host
  (1,020 B body at `0x111CB0E0`, 16 photo-only sites, CV/AF-task veneers in
  C) plus the 406 B card-scan fragment at `0x111CB4E0`
  (collect callback + S=02 diagnostic); last word zero, pointed at
- Free space in the current batch (measured by placement
  intervals; counting strings, the resident word and
  runtime-written alias windows as used): A 352 B, B 238 B,
  C 66 B (56 B wide-area CV/AF-task veneers), D 112 B, E 19 B, F 34 B,
  G 2,114 B (grey-frame host moved to the AF package; 1,994 B
  contiguous before the lamp host, 120 B tail), H 854 B --
  3,789 B total; outside G/H all fragments, G's 1,994 B is the
  largest contiguous block (H host body 1,020 B, build print;
  trailing words zero). No large retired-diagnostic
  reserve remains. H (`0x111CB0D6..0x111CB9D0`, 2,298 B) is a
  language-padding gap enabled with a D-G-grade pointer audit
  asserted in the build. Logic still belongs in packages where
  a package can hold it.

- Loader hook `0x101120F0`; input hook `0x101B63E6`; HUD commit
  `0x102F435A` / traverse `0x102973BE`; font-table literals
  `0x103FCA94/98`; stock font tables `0x1090D0C0/0x1090D120` (24
  entries, Simplified = 2)
- The font tail attaches at the old CRC16 slot (`EG_BASE+len-2`); new
  tail CRC16 big-endian, crc_hqx residue 0. EG length changes
  33,502,842 to 34,815,510.

## Known traps

- C 3.80 only. Original-byte assertions failing on another version is
  the designed behaviour, not a bug to relax.
- Resident changes mean whole-batch package replacement; old packages
  get `S=05`. Never overwrite same-named files from different batches in
  one directory.
- The Z30 sha256 rejection in the build is load-bearing: it rejects
  a wrongly decoded EG.
- Package INIT timing: rows before finalize, then the enable segment
  after the main row succeeds; which hosts work there depends on the
  host's block derivation (pre-finalize fallback, shadow RAM, or
  published-only) -- see Host API contracts. Do not "fix" a lazy
  registration into INIT, or an enable-segment call into a lazy one,
  without checking that host.
- Edit forbidden regions cover caves, hooks, and static sites; packages
  must not re-carry zebra or other static changes (`S=09`/`S=13`).
- Runtime descriptor edits for the slow-host static data do not take
  effect (boot-time cache) — that is why it is statically built. Do not
  convert it to runtime edits.
- HUD long-distance moves erase stock information between the two
  positions until the next stock refresh. The HDMI 960x540
  canvas is an inferred conversion; EVF and HDMI scale the
  anchor only, never the rect or the font size.
- `menu_host.py` constants are baked into the assembly text; edit it
  with extra care.
- Top-LCD digit 10, or 11 anywhere but the rightmost position, crashes
  the companion MCU; the host's whole-group rejection must stay.
- Output EG is modified stock firmware and is not redistributed
  through public channels; privately handing the maintainer their
  own build is ordinary handover, not distribution.

## Prohibitions

- Do not present Unicorn or emulator results as real-hardware
  verification. The AF in-package grey-frame copy's frame-rate cost is not
  quantified -- do not claim a measured cost for it.
  Neither models sequencer timing, audio, companion-MCU power, shutdown
  sequencing, or stock drawing pixels.
- Do not weaken original-byte assertions, sha256 input checks, edit
  forbidden regions, or the resident check to make a build or a package
  pass.
- Do not re-stamp a package's resident unless its body is genuinely
  compatible with the new firmware.
- Do not add invented grace, delay, retry, or pre-arm workarounds to the
  audio, input, or HUD paths; fix root causes against the verified
  mechanisms.
- Do not transplant WonderLantern's hard-coded core; borrow verified
  mechanisms and parameters through this project's own loader and APIs.
  WL's MIT licence excludes its four sound implementation files — do not
  import them; sound here is an independent rewrite.
- Do not remove or weaken attribution: WonderLantern (MIT,
  `third_party/LICENSE-wl-z30-MIT.txt`) and Noto CJK (OFL,
  `third_party/OFL-Noto-CJK.txt`, also included with build outputs). This
  repository's own code and documentation are MIT (root `LICENSE`,
  Copyright (c) 2026 Space3044); third-party parts keep their own
  licences per the licence table in the root README, and Nikon
  firmware is outside all of it.
- Do not invent commands, parameters, addresses, or defaults; read the
  code or the built `loader-manifest.json` first. Do not quote host
  addresses as permanent.
