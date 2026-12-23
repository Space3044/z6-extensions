# packages/ — Agent operating guide

For AI agents. The human-facing guide is [README.md](README.md). This file
keeps only exact paths, commands, parameters, baselines, contracts, known
traps, and technical prohibitions. Where it conflicts with the code, the
code wins; fix this file. Host addresses are authoritative only in the built
`loader-manifest.json`; never copy them into package source as permanent
values. Loader-side contracts (package format, host API signatures, S codes)
are in [../loader/AGENTS.md](../loader/AGENTS.md) and are not repeated here
beyond what package work needs.

## Factual baseline

- Target: Nikon Z6 firmware C 3.80 only. Stock service addresses in package
  code (file service, BodyVR, etc.) are hard-coded C 3.80 values with their
  contracts in comments; host addresses come from `loader-manifest.json` at
  build time.
- Current batch `release-8c77cba8` (resident
  `0x237d3fd2`; EG 34,815,510 B, SHA-256
  `8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c`).
  Versions: SLOW v8, SOUND v9, GRID v5, JOY v3, PIXEL v57, AF v25,
  REMOTE v11, LAMP v1 (the eight daily packages); DEMO v4 is a
  source-only template, never in a release/finished bundle or on a
  daily card (REMOTE v10 is superseded; do not use it). `S=01` in `WL.LOG` means only that a package loaded;
  never tick a function off from the load result alone. Boot wait:
  zero fixed delay, 100 ms polling up to 131 attempts, the
  first 50 checking the UI gate plus card, from attempt 51 (5.0 s)
  card only; the first `WL.LOG` line is `LOADER S=NN`, the attempt count
  in hex. Load timing follows UI-gate and card readiness; make no
  general latency claim. Flash
  the current batch only: never flash, use or restamp other
  batches or stale AF/REMOTE copies; `release-545b3044` in
  particular has a known extended-exposure freeze and must not
  be flashed. Batch SHA256SUMS in
  `../releases/release-8c77cba8/`:

  | Package | Bytes | SHA-256 |
  | --- | ---: | --- |
  | `SLOW.PATCH` | 2932 | `77a33bafbe63a1833c0e6d2da87ae0cbfe5f8cb11dbb2d29b431d2075fff601c` |
  | `SOUND.PATCH` | 6792 | `ca7857940f0f3d23f3ef880a9d6ea271c85fc89f7da07aee6685a209add5915f` |
  | `GRID.PATCH` | 6892 | `4bc2d8d861002833e33f0d120a4e5dbddfbb1a6ff1d189fb010248be93143cc0` |
  | `JOY.PATCH` | 1356 | `8a66c40b1050d032237d8f17e51acb5c76c9469746a82ed51116ec3dede64bb2` |
  | `PIXEL.PATCH` | 72800 | `7ffa5cce7987aa64f1d84fea2788ce10bedbfe8288ba050e449e9bbaa626aa6f` |
  | `AF.PATCH` | 36668 | `c829f7b35eda222ab2ef580b51c47eaf4f9fe4f103a0b5a015b9937a1e686578` |
  | `REMOTE.PATCH` | 6608 | `63b67345c23db7b714c9df5c79ad7585621c9e66787f04b83f79ad3e310841ca` |
  | `LAMP.PATCH` | 1216 | `0201f4ad3daaafe6effdab95d04901499503c3dd41b436a2e267a6f5f74039b3` |
  | `DEMO.PATCH` | 1744 | `2976e58543260bcc4eea3a94cd3ebd41990c208e61ac0cbb5043f4aefd989110` |


- **Compiler sensitivity:** GRID/PIXEL/AF/REMOTE carry compiled C
  blobs; byte-identity of all four was verified
  with Ubuntu clang / LLD **23.1.8**. A different clang may legitimately
  produce equivalent but byte-different C blobs; only those four SHAs
  change, the other four daily packages and DEMO are unaffected by compiler version. Do not treat such a SHA change under a different clang as a
  code regression without checking the compiler version first, and do
  not claim byte-identity for a C-core package built with an unrecorded
  clang.
- **Real hardware:** Unicorn/QEMU is not the camera (see
  Prohibitions). Touch input is not implemented: no package
  intercepts or handles touch shutter / touch AF, so user-facing
  text must tell users to switch touch shooting options off
  before pixel shift, trap focus, auto capture and remote
  shutter. After a batch change, the first extended-exposure
  use should be a shorter tier, not a full 900 s exposure.
- Tests: a partial or subset run is not a full-suite pass, and
  Unicorn is not camera verification. The suite is long (PIXEL
  Unicorn dominates).
- Source comments: package headers and assembly retain `vNN` batch
  notes and cite research documents not in this repository. Treat
  them as provenance notes, not as paths that resolve or as
  current behaviour — where a note conflicts with the code, the
  code wins. This file states only the current result.
- SOUND embeds no audio; byte-identical builds need no audio assets and there
  is no user-asset parameter. Card WAVs are entirely user-supplied.

- Safety: uncertified third-party firmware modification, not
  affiliated with Nikon; flashing can brick the camera or lose data.
  Only recovery is stock `Z_6_0380.bin`; no rescue package exists or
  may be presented as a safety net (loader README has the full text).

## Build (under packages/)

Build the loader first (`../loader/src/build_release.py`); packages read its
`loader-manifest.json`.

```sh
pip install -r requirements.txt   # -r ../loader/requirements.txt (keystone/capstone/unicorn)
python3 build_packages.py --stock-eg /path/eg1620_038000.bi --out-dir build
# subset:       python3 build_packages.py --stock-eg ... --out-dir build slow joy
# single:       python3 slow/build.py --stock-eg ... --out-dir build
Z6_STOCK_EG=/path/eg1620_038000.bi sh tests/run.sh  # Z6_BUILD_DIR unset = ../loader/build; if set, use an absolute path (run.sh cds into tests/)
```

Parameters (as defined in `common/cli.py`; the nine
`<kind>/build.py` entries -- eight daily packages plus DEMO -- accept
the same options minus the positional):

- Positional `PACKAGE ...`: subset of `slow sound grid joy pixel af remote
  lamp demo` (lowercase, exactly `cli.KINDS`); default all nine build
  targets (eight daily + DEMO template; DEMO output is not a release
  package). Unknown names are an
  argparse error.
- `--stock-eg PATH`: stock Z6 C 3.80 EG, or `$Z6_STOCK_EG`. In package
  builds it is used for the build-time glyph checks (font coverage
  map; labels validated against the extended Simplified font), and
  REMOTE additionally asserts its Bluetooth evidence addresses
  against it. No package reads the loader's two Z30 JSON files
  (both ship in-tree; see ../loader/AGENTS.md). Glyph checks
  run at package-module import time, which is why `cli.py` parses arguments
  and sets `$Z6_STOCK_EG` before importing any package module.
- `--loader-manifest PATH`: else `$Z6_LOADER_MANIFEST`, else
  `$Z6_BUILD_DIR/loader-manifest.json`, else
  `../loader/build/loader-manifest.json` (relative to `packages/`). First
  existing candidate wins; none existing is a hard error telling you to build
  the loader.
- `--release-manifest PATH`, `--resident 0x...`: resident resolution, in
  order:
  1. `--resident` (parsed with `int(value, 0)`);
  2. `--release-manifest` if given, else `release-manifest.json` **next to
     the loader manifest** — the normal release case, because the font tail
     changes the resident and the loader manifest holds only the base
     resident (`0x10b37040` for batch `release-8c77cba8`), not the release one
     (`0x237d3fd2`);
  3. the loader manifest's base `resident_id` (test copies against a bare
     `loader-eg.bin`).
  The build prints the manifest path and `resident 0x... (from <source>)`;
  check that line before trusting an output. Note the exception in step 2:
  an explicitly passed `--release-manifest` that does not exist silently
  falls through to the base resident.
- `--out-dir PATH`: default `packages/build` (absolute, derived from the
  script location, not the cwd). Created if missing.
- `--badcrc`: also write `<NAME>-badcrc.PATCH` fixtures (byte 40 of the
  package flipped with `^= 0xFF`).

GRID, PIXEL, AF and REMOTE additionally need `clang` (target `thumbv7em-none-eabi`), `ld.lld`,
and `nm` on PATH; `$Z6_CLANG` / `$Z6_LD_LLD` override the first two. The C
host tests need a host `cc`. `sound/make_shutter_wavs.py` is optional and
needs numpy + scipy. `pixel/cal_blob_build.py` caches the compiled blob in the system temp dir
keyed by source hash and rejects undefined symbols via `nm`.

Output per package: `<NAME>.PATCH` in the out dir, one printed line with
size, tail size, and SHA-256.

## Files (per file)

| File | Responsibilities |
| --- | --- |
| `build_packages.py` | Whole-set entry: all nine build targets (eight daily packages + DEMO template) or a named subset. Thin wrapper over `common/cli.py`. |
| `README.md` / `AGENTS.md` | Human guide (eight daily packages + DEMO template) / this file. |
| `REGISTRY.md` | Sole fixed-number ledger (stock timer slots 9/9, input slots 2/2, submenu groups with only 7 free, order_keys, task names, pkg_ids); check it before claiming any number, update it in the same change. |
| `common/cli.py` | Shared argument/path/resident resolution (above); loads `packages/<kind>/<kind>_pkg.py` by path so the nine directories (eight daily + DEMO) need no package boilerplate and cannot shadow each other. |
| `common/package_common.py` | Shared build machinery: stock file-service addresses; `{zh,en}` label tables and build-time glyph checks against the user EG's font coverage (extended Simplified font); HUD text width checks; `sub_desc`/`choice_desc` descriptor emitters; the common INIT skeleton (register main row, then run the package's enable code); Keystone assembly + Capstone check + relocation discovery and assertions (exact label-table counts, `adr.w` range guard, short-branch check); `pack()` package format (META reuses loader's `meta_section`; EDITS always empty — hooks live in the firmware hosts). |
| `common/key_sim.c.inc` | Shared simulated-key layer (AF auto capture + REMOTE, compiled into each): half/full-press edge injection into the stock switch edge handler, ownership/release discipline, physical-key takeover, bounded waits. |
| `requirements.txt` | `-r ../loader/requirements.txt`; comments record the clang/ld.lld/nm/cc and numpy/scipy externals. |
| `slow/slow_pkg.py` (707 lines) / `slow/build.py` | SLOW v8: merged 长曝光 page (group 2), two switches + top-LCD countdown + `SLOW.CFG`. Tier tables are static firmware, not here. |
| `sound/sound_pkg.py` (2077 lines) / `sound/build.py` | SOUND v9: WAV probing, background decode task `Z6SNDLD`, in-camera decode/resample, choice pages, `SOUND.CFG`, interval-timer mute task `Z6SNDIV` (500 ms on / 1 s off, read-only stock state, no card file). No embedded audio. |
| `sound/ATTRIBUTION.md` | Four development recordings: sources, authors, licences (slot 3 CC BY-NC 4.0). |
| `sound/make_shutter_wavs.py` | Optional: rebuild the four card WAVs from user-supplied original downloads (numpy + scipy). |
| `sound/.gitignore` | Ignores local `sound/local/` recordings; no audio is tracked, card WAVs are user-supplied. |
| `grid/grid_pkg.py` (1191 lines) / `grid/build.py` | GRID v5: merged 画幅与辅助线 page (group 1, six rows), all guide/frame/mask handler logic registered via the firmware grid host, crop-mark menu row + generation-time XMP handler wrapper, C blob build; `GRID.CFG`. Needs clang + ld.lld + nm. |
| `grid/crop_core.c` (155 lines) / `grid/crop_core.h` (91 lines) | Freestanding C crop-mark core: generation-time guards + 372-byte Adobe `crs:` crop through the stock bounded append, coordinates from the capture record's CropArea rectangle; no file I/O, no task, no card log. Shared by camera blob and host test. |
| `joy/joy_pkg.py` (293 lines) / `joy/build.py` | JOY v3: input slot 0 remap (menu/playback only); `JOY.CFG`. |
| `pixel/pixel_pkg.py` (7600 lines) / `pixel/build.py` | PIXEL v57: menu + calibration submenu, arming and full-press interception (input slot 1), series state machine, settings snapshot/restore, HUD banners, calibration and marking orchestration, `PIXEL.CFG` / `PIXELCAL.DAT`. |
| `pixel/cal_core.c` (2258 lines) / `pixel/cal_core.h` (224 lines) | Freestanding C core, fixed-point, no floating point: in-camera NEF green-subgrid registration + MakerNote marking. Shared by camera blob and host test. |
| `pixel/cal_blob_build.py` | Build-time clang + ld.lld compile to a position-independent Thumb blob embedded in the TAIL; source-hash cache in the system temp dir; no prebuilt blob/hex in the repo. |
| `af/af_pkg.py` (1341 lines) / `af/build.py` | AF v25 glue: group 4 parent (seven rows) + group 5/6 nested subpages, nine choice lists, `AF.CFG`, timer chain 0x1E + worker, C blob build (wide-af host address injected from the manifest; `Z6_AF_WIDEL_PROBE=1` is a test-only probe build, never a release package). |
| `af/af_features.c` / `af/af_features.h` | AF C scheduler (tick/worker split, HUD arbitration) and interface/state layout. |
| `af/af_colour_distance.c.inc` / `af/af_tracking.c.inc` | Green AF-C points + MF distance display; 3D handoff + AF-C enhancement state machine. |
| `af/af_lv.c.inc` | Live-view grey frame in-package (moved from the firmware G cave, same ABI/validation chain): seven RAM slot swap on arming, synchronous job copy, double buffer, stock restore on release; single consumer, state malloc'd once behind a package-RAM pointer word. |
| `af/af_wide.c.inc` | Wide-area (S)/(L) adapters for the firmware host's sixteen sites (photo only, stock a4, area-box filtering, in-box subject focus drive; the auto-capture area-box snapshot is in `af_auto.c.inc`); probe logging only under `AF_WIDEL_PROBE` (the probe's sampling still covers wide (L)/auto-area only). |
| `af/af_auto.h` / `af/af_auto.c.inc` / `af/af_motion.c.inc` | Trap focus + auto capture parameters/state machines; grey-frame motion difference + in-package lv adapter. Version semantics are recorded in the headers — read them before editing. |
| `remote/remote_pkg.py` (762 lines) / `remote/build.py` | REMOTE v11 glue: menu switch, `REMOTE.CFG` (only file IO; no card log), timer 0x26 poll, stock CURRENT_TIME callback wrapper + code-frame queue, build-time stock-EG Bluetooth evidence assertions, C blob build. |
| `remote/remote_features.c` | REMOTE C core: stock-state-machine wireless bring-up, daily advertising, wake restore/bounded recovery, shot queue + simulated keys. |
| `lamp/lamp_pkg.py` / `lamp/build.py` | LAMP v1: access-lamp switch, `LAMP.CFG`, firmware `lamp_set`; no timer/group/input slot. |
| `demo/demo_pkg.py` (178 lines) / `demo/build.py` | DEMO v4, source-only: developer template + HUD demo (`hud_version()` is now 4); the tier table is the package-side sample code. Never in a release bundle or on a daily card. |
| `tests/run.sh` | Builds test copies of all nine build targets (eight daily + DEMO) at the loader build's **base** resident plus badcrc fixtures, then runs thirteen Unicorn tests + seven C host tests. PIXEL Unicorn dominates. |
| `tests/test_paths.py` | Shared test-path helper (not a test, not run by `run.sh`): `$Z6_BUILD_DIR`, `$Z6_PACKAGE_TEST_DIR`, `$Z6_STOCK_EG`. |
| `tests/test_grid_unicorn.py` / `test_grid_xmp_unicorn.py` (real stock crd writer + append: stock byte-identical refusals, stock+372B crs, rectangles x ratios, INIT registration) / `test_sound_unicorn.py` (1551 checks at v9) / `test_sound_interval_unicorn.py` (88 checks: interval normalisation, mute/restore, claim rules, 500 ms/1 s cadence, no card file) / `test_toplcd_unicorn.py` (998 checks) | Per-package Unicorn tests. |
| `tests/test_multi_unicorn.py` | Whole-round load/menu/JOY/PIXEL full-press interception/HUD dispatch/bad-package rejection. |
| `tests/test_hud_v2_unicorn.py` | DEMO + HUD geometry; depends on `test_multi_unicorn.py`'s harness. |
| `tests/test_pixel_unicorn.py` | Builds PIXEL directly from source, then tests series/calibration/marking paths. |
| `tests/test_af_unicorn.py` / `test_af_menu_integration.py` | Actual AF package (nested pages, choice lists, trap/auto chains) and true menu-host integration (AF+SOUND, seven packs, zh/en). `AF_MANIFEST`/`AF_PATCH`/`AF_RESIDENT` override the test-copy defaults. |
| `tests/test_lamp_unicorn.py` | Actual LAMP package: default ON, toggle/config/host word, persisted OFF at INIT, corrupt->ON, language, current menu layout, full set, zero resources, duplicate S=10. |
| `tests/test_remote_unicorn.py` | REMOTE scenarios (47 sims at v11): code frames, bring-up, daily switch, wake restore, queue/fixed hold, no-log/CFG-only IO, old log untouched, lost-signal persistent wake. |
| `tests/test_wide_unicorn.py` | Wide-area detection (S)/(L) sixteen adapters: animal/CV/detection-window/state-machine/select/job/publish/display/outline, focus-drive gates and engine mode word (S and L written/restored separately), package/live area mismatch and out-of-box stock fallback. |
| `tests/test_af_host.c` / `test_auto_host.c` / `test_motion_host.c` / `test_wide_host.c` / `test_fake_lv.h` / `test_key_sim_host.c` | C host tests: AF arbitration, trap/auto semantics, motion difference (synthetic; optional grey-frame directory argument), wide-area adapter logic and area-box filtering, fake in-package lv, shared key simulation. |
| `tests/test_cal_host.c` | Calibration C core host test on synthetic NEFs (`cc -Wall -O1 -I../pixel ... cal_core.c -lm`). |
| `tests/test_grid_crop_host.c` | Crop-mark C core host test: coordinates, 372-byte XMP text, every fail-closed guard, format-call emit byte-identical to the text reference. |
| `tests/z6_nef_fixture.py` | Actual Z6 NEF layout fixture, built from a recorded NEF layout; sentinel pattern, not a real photo. |
| `tests/retired_menu_fixture.py` | Retired MENU/merged-package builder, test fixture only (see Tests). |

Every package module has the same shape: header docstring (function/menu/
config/defaults — read it before editing that package), `CONFIG` (file,
version, pkg_id, order_key, label, magic), `LABELS`, `STATE_SIZE`,
`LABEL_TABLES`, its own `_xxx_fns(man)` Thumb assembly, `_enable_asm(man)`
(INIT registration), and `pack_package(man, resident)`.

## Package contracts

Common: card path `Z6\*.PATCH` (on FAT32 the stock file service
enumerates 8.3 short names, e.g. `AF.PAT`, and the loader accepts
`.PATCH` and `.PAT` alike, opening the enumerated name; identity is
META + validation, never the filename, and `WL.LOG` prints the short
name -- do not rename files to `.PAT` by hand. FAT32 is by design in
scope but **not yet verified on a real FAT32 card**; never state it
as camera-verified), up to 16, independent packages (present =
feature present, absent = stock behaviour, no menu row). Menu is the eighth
tab, max 10 rows. Language is a firmware-host rule: Simplified Chinese uses
own text + font 2; Traditional and everything else English + font 19; value
column always ASCII. Choice pages: move previews, OK confirms, left rolls
back, current item marked `*`. Configs live in `A:\Z6\`, magic + CRC16;
missing/corrupt/out-of-range falls back to that package's defaults without
blocking boot. EDITS is always empty. Chinese labels are validated against
the extended font, so packages only pair with the release firmware —
enforced by the resident stamp.

Menu order (one row per package, by purpose): PIXEL 150, AF 350, REMOTE 360, SLOW 380
(长曝光 parent, blank value, group 2), GRID 390 (画幅与辅助线,
priority value ratio/pattern/OFF, group 1 six rows), SOUND 400,
JOY 500, LAMP 550 (last daily row), DEMO 600 after the daily set
(source-only template), LVPRB probe 800 after DEMO.  8 daily rows,
9 with DEMO, cap 10; row counts per submenu group 0..7
[3,6,2,5,7,3,8,0] (group 4 = AF parent, seven rows), group 7 free.  Value column
80 px centred, max 4 halfwidth chars: short forms only
(21:9/2.6/4:3/2.35, .618), full names in choice lists, no +/>
markers.  SLOW parent value_fn MUST keep ensure_registered
(toplcd exp callback without opening the subpage; tested).
Config formats are per package below (magic, size, defaults).
Current names: 摇杆操作, 框外遮挡 / Mask outside frame, 像素拍摄张数 /
Number of shots, 延迟时间 / Delay, 拍摄间隔 / Interval until
next shot.

### SLOW v8

- One main row 长曝光 / Long exposure (380, blank parent value — two
  independent switches have no single state), group 2 subpage with two
  rows: 扩展曝光 / Extended long exposure, 肩屏倒计时 / Control panel
  countdown; OK toggles and stays on the page. The parent value_fn
  keeps the top-LCD exposure-callback lazy registration, so the
  callback is not lost if the subpage is never opened.
- Tiers fixed in firmware, not configurable: past stock 30″, 60/90/120/180/
  240/300/480/600/720/900 s, then Bulb/Time. Real exposure and EXIF are the
  nominal seconds. The package holds only the switches and the countdown;
  static tables and hooks are loader-side (boot-time descriptor cache).
- Countdown starts only at exposure ≥10 s (extended 60–900″ first, else
  stock 10–30″ including 1/6-stop steps, display scaled by nominal seconds).
  Bulb/Time never; <10 s never. Safety events release the top LCD
  unconditionally.
- `Z6\SLOW.CFG` (8 B, magic `Z6S2`, byte4 extended, byte5 countdown,
  CRC16). Missing/bad = extended **OFF**, countdown **ON**, and the file is
  neither created nor rewritten; legacy magic `Z6SL` migrates (extended as
  stored, countdown default ON). Menu toggles persist intent even if the
  host completes the switch asynchronously.
- Extended OFF = stock dial; switching off while on an extended tier goes
  through the host reset sequence, possibly timer-delayed. Boot OFF never
  builds the 122-entry table. Countdown OFF does not affect extended
  exposure. Absent = stock.

### SOUND v9

- Main row 快门声 / Shutter sound (400), sub-page: Enable (100), Sound
  selection (200), Volume (300; 50/75/100/150/200%, default 100%; 150/200%
  are loudness-calibrated x3/x6 drive + soft limiting, not linear clipping).
  Value column OFF or slot number, `<n>?` if present but undecodable.
- Card root `SHUTTER\1.WAV`..`5.WAV`, **five slots only** (a sixth is
  neither shown nor read). Existence probed once
  at boot; new files need a restart; a missing selected file falls back to
  the first present slot without rewriting config; undecodable stays listed
  as `<n>?` and is silent.
- Decode in camera: RIFF WAV, PCM u8/s16/s24/s32 or float32, mono/stereo
  (extra channels ignored), 8–96 kHz, WAVE_FORMAT_EXTENSIBLE; peak
  normalized to 0.89 FS (gain capped x8), Catmull-Rom resample to 48 kHz
  stereo s16 (48 kHz native exact passthrough), tail fade. Output capped at
  `0x40000` B (~1.37 s), input read capped at 1.25 MiB (`0x140000`).
- Trigger is firmware-side (passive tap on the stock callback common to all
  three exposure routes; stock callback first, then queue playback). **No
  silent/electronic/mechanical gating in code** — but the mechanical
  shutter does not play the custom sound; do not describe it as sounding.
  **No resident suppression of stock beeps**: the audio channel is held only
  during own playback (~0.4 s typical); while a stock beep plays, previews
  yield and exposure sounds are held until the stock state event. There is
  no designed boot-silence period — do not reintroduce one.
  **Start-up window, a separate fact:** INIT only probes slots, reads config and (sound
  enabled) creates the event-woken `Z6SNDLD` task unsignalled; the
  first finalize `value_fn` signals it and decode runs in the
  background under one lock (later menu loads synchronous, same
  lock; task-creation failure falls back to synchronous decode).
  A shot before staging completes is silent — typical tens of ms,
  large files hundreds of ms. Decode buffers are transient and
  freed on every path; no resident audio buffer.
- Long exposure: start sound; end sound only if exposure ≥1000 ms and the
  start sound actually played (a start sound held until the end event plays
  once, not twice). Bursts: new request truncates and replays, requests
  coalesce, no queue.
- Interval timer: `Z6SNDIV`, created at INIT on or off and
  signalled once from the first finalize `value_fn`, sleep-polls
  the one stock interval struct `0xC2376340` read-only every
  500 ms while the package switch is on (stock getter
  normalisation: 1/2 running, 3 paused only with a zero first
  word, values above 3 never mute) and clears the sound host's
  enabled bit for a running or paused series, restoring only its
  own claim, only with the switch still on and a sound still
  loaded.  Switch off: nothing but the switch is read, once a
  second, and any claim is voided, never restored.  A mute that
  was already there (PIXEL) is not claimed; one that lifts
  mid-series is re-cleared on the next poll.  A sound already
  playing is not cut; a shot within one poll of the state
  changing can still sound.  No card file, no timer slot.
- `Z6\SOUND.CFG`; missing/bad = **OFF**, volume 100%. byte4 = selection
  (0 = OFF), byte5 packs volume + selected slot, so OFF across a restart
  still remembers the slot; legacy config readable. Absent = stock audio.

### GRID v5

- One main row 画幅与辅助线 / Aspect ratio and grid (390), group 1
  subpage, six rows: 画幅, 比例, 框外遮挡 / Mask outside frame,
  裁切标记 / NEF crop mark (order 350), 辅助线, 线型. Patterns
  2x2 / 3x3 / 4x4 / **0.618** (two lines each
  way at 0.382/0.618; the name is `0.618`, never "golden
  ratio"/黄金分割/φ forms). Ratios 21:9 / 65:25 / 4:3 / 2.35:1.
  Parent value by priority, short forms only (80 px column, max 4
  chars): frame on = ratio (21:9/2.6/4:3/2.35), else guides on =
  pattern (.618 etc.), both off = OFF; no `+`/`>` markers, full
  names stay in the choice lists.
- One stock descriptor, one line set: **frame wins**. Frame on = frame (and
  mask) only, guides wait; guides show when the frame turns off. Guides
  inside the frame and decoupling from the stock switch are not
  implemented. Custom lines ride the stock channel and
  may not show while the stock framing grid is off (no forced enable).
- Crop mark (default **ON**, `GRID.CFG` byte 9; an old `GRID.CFG`
  gains it ON automatically, switching it off persists):
  generation-time.  The firmware wrap on the stock crd writer's
  closing append calls table +16 `xmp_fn(ctx, buf, meta_ctx)`
  after the stock closing tag; with frame and mark on the C core
  appends the 372-byte Adobe `crs:` crop through the stock
  bounded append (`%u.%06u` per coordinate, no package/stack
  text buffer).  Coordinates are dynamic from this photo's
  capture-record CropArea rectangle (`[meta_ctx+0xe8]` =
  record+0x1028, u16 {l,t,r,b} at record+0x182), never a setting
  or plane table, so FX/DX/1:1/16:9, Auto DX and queued frames
  use the actual plane; sensor orientation, portrait included.
  Lightroom / Camera Raw show the ratio on import and the crop
  tool restores the full frame.  NEF only (the crd buffer only
  reaches the NEF XMP), JPEGs unmarked.  No task, polling, DCIM
  scan, file rewrite or card log; `GRID.CFG` is the only file
  opened, an old `GRID.LOG` is left alone.  `grid_set` is
  INIT-usable (toplcd `tl_block`), so a persisted frame is
  registered before the first shot; dispatch/XMP stay
  published-only.
- Crop-mark limits (state them in user-facing text): every guard
  is fail-closed (frame/mark on, ratio in range, overflow==0,
  remaining>373, pointer cross-checks 0x30/0xCB0, sane
  rectangle) -- refusal means the stock text byte for byte,
  never a discarded crd section; switches and ratio are read
  when each photo's metadata is generated, so a ratio changed
  while frames are queued applies to later-generated frames;
  bursts and immediate power-off/card removal keep the mark;
  together with pixel shift 4/16 frames also carry the crop
  mark, while 8/32 switch to a no-XMP directory copy for NX
  Studio so it does not apply there (the PC merger reads RAW
  samples either way); the downstream
  packet insertion is unbounded stock code, so an extreme
  IPTC/copyright packet is a real-camera test item, as are
  in-camera rating/NEF processing of a marked file (a stock crd
  locator expects crd adjacent to `</rdf:RDF>`).
- `Z6\GRID.CFG` (12 B, magic `Z6GR`, byte 9 crop mark). Default
  frame and guides **OFF**, crop mark **ON**, ratio preselected
  21:9, pattern 3x3. Frame and guides off or absent = stock path,
  fail-closed; frame off or mark off = stock text.

### JOY v3

- 摇杆操作 / Sub-selector navigation (500), single row, OK toggles.
- Input slot 0. Only when the GUI root is the menu root, or photo playback
  (root type 3 and playback phase 1): cardinal sub-selector directions map
  to multi-selector direction bits, press maps to OK, original sub-selector
  bits cleared. Diagonals are cleared, not mapped. Shooting (focus point,
  f2 role) and the i-menu are untouched.
- `Z6\JOY.CFG` (8 B, magic `Z6JY`); missing/corrupt = **ON**. OFF or failed
  slot registration = report passed through byte-identical. Absent = stock.

### PIXEL v57

- 像素变化拍摄 / Pixel shift shooting (150), sub-page: Enable (100),
  像素拍摄张数 / Number of shots (200; 4/8/16/32, default 4),
  延迟时间 / Delay (300; 3/5/7/10 s, default 7), 拍摄间隔 /
  Interval until next shot (350; 0/1/2/5 s, default 0, calibration
  rounds force 0),
  Calibration (400). Frames/delay/interval are snapshotted at arming;
  changes while armed or running are ignored.
- Patterns: 4 = 2x2 whole-pixel grid (colour/moiré, not resolution); 8 =
  Nikon's layout, the same 4 cells twice in order; 16 = 4x4
  half-pixel, serpentine shutter order; 32 = 16 half-pixel positions in
  Z7II standard order, two passes for noise, not quarter-pixel.
- Trigger semantics (settled design, aligned with the reference body): switch
  forced OFF at boot; ON arms and exits to live view, 120 s window, timeout
  disarms with a banner; only a full-press rising edge in live-view context
  counts, and it is intercepted rather than passed to the stock shooting
  path (no ordinary frame); half-press never triggers;
  delay counts from the real full-press.  Cancel is one latched
  bit (v54): before the first full press the half press is
  ignored completely (level, release, repetition, calibration
  included; stock AF keeps working); after that full press and
  its 500 ms shutter-free window any new half/full level cancels,
  as do re-entering the menu (only after the arm was seen out of
  it) and switching to video, while playback does not.  An
  exposure is never cut -- the latch is honoured when that frame
  finishes; calibration checks it between rounds, after analysis
  and before any table save; cancel takes the existing abort
  exit (sensor centred, settings and shutter sound restored,
  switch OFF, no half-group marking), with only the existing
  canceled banner. After the delay, bounded waits for idle/live view;
  bracketing on = outright refusal with its own banner; VR, image review,
  etc. are snapshotted and restored; unstable camera (baseline gate) = no
  shoot. Own shutter sound is suppressed from arming to series end.
  Completion, cancel, and failure all re-centre the sensor, restore
  settings, and switch OFF.
- Calibration: the Calibration row re-reads the table on every open and lists
  4/8/16/32 calibrated/not (no accuracy/date stored — do not invent them in
  UI); selecting a row arms calibration for that frame count without changing
  the Frames setting or CFG; selecting Calibration while calibration-armed
  disarms; ignored while a normal series is armed/running. One table per
  frame count, read automatically afterwards (never re-calibrate before every
  shoot); missing/bad table = default positions; success overwrites only that
  count, failure keeps the old table. Max 6 rounds, N+1 frames per round
  (last returns to origin to measure drift), drift gate 3/16 pixel (drift
  rounds retry without adjusting), 1000 ms settle, two valid rounds and max
  error ≤1/8 pixel to save. Calibration frames are **not** auto-deleted.
  `Z6\PIXELCAL.DAT` (magic `Z6PC`; v1 112 B region, byte6 = 8-shot
  pattern -- 2 = two-pass, anything else drops the 8 bit on load, so a
  diagonal table shows uncalibrated and never drives the new series;
  earlier code ignores byte6, so a downgrade must recalibrate 8 -- 72 B
  tail extension when a 32 table exists, a bad extension rejects only the
  extension).
- Marking: after a fully successful normal series, MakerNote group/
  cell (`0x56`) and mode/slot (`0x5e`) in stock Nikon shape; stock `0x51`
  preserved byte-identical. Nikon modes 1/2/3/4 (16 serpentine
  order converted to Nikon cell numbers; 8 frame 1..8, slot 1..4 then
  17..20, the Z7II reference values). Group number
  derives from folder number + first-frame filename, not a camera counter.
  Discipline: pre-series DCIM baseline scan (scan failure = shoot anyway,
  unmarked; the callback skips names holding + , ; = [ ] -- legal FAT
  short-name characters the stock FAT path validator refuses, so a
  foreign directory cannot fail the whole round on FAT32; DCF names
  never hold them); wait for card idle (max 10 s, timeout = whole group unmarked);
  new NEF count must equal frame count exactly; all pre-validation passes
  before writing any file; two-phase append, final 8-byte pointer commit,
  any failure rolls the pointer back — photos remain valid ordinary NEFs.
  **8/32 second stage** (NX Studio derives repeated-shot noise reduction
  from XMP through a model table without the Z6): marker committed and
  verified first, then a tag-700-free IFD0 copy appended at the even EOF
  (entries and next verbatim, stock EXIF pointer included -- only IFD0 is
  copied), close/reopen/exact size + old header + marked pointer +
  byte-identical readback, one 4-byte header commit, final reopen proving
  header/directory/pointer/both marker tags. No tag 700 = done as-is.
  Any failure restores every switched header: whole group marked on the
  stock directory, never half-switched, failure banner. Stock IFD0/XMP
  stay unreferenced, so in-camera crop marks do not apply to 8/32; 4/16
  keep the stock directory and their IO is unchanged.
  Calibration/cancel/failure never marked. Marking runs in the background
  with the shutter still held and **no in-progress banner**
  (by design); failure shows a 3 s banner. Not specially handled:
  dual-card B slot, filename wraparound at 9999, group-number
  collision after format. **v52** marker IO is chunked
  (16 KB readback pieces, whole-directory reads): 85 file-service
  calls per file for the marker stage; chunking changes only the IO
  granularity, not the bytes written, gates or two-stage commit,
  and tests produce byte-identical NEFs.
  Camera benefit depends on per-call RPC cost and may be
  imperceptible — do not claim a measured speedup.
- HUD: PIXEL passes explicit geometry (centred x=360, y=70, no width/height;
  firmware measures in the displayed language). Hidden in menu, shown in
  playback; appearance does not wake the display, so a static scene waits
  for the next stock refresh and countdown digits may lag or skip. Normal
  line (own addition — the Z7II reference has no normal-series banner, do not
  claim alignment): ready → countdown → preparing → shooting n/N; **success
  clears immediately**, no completion or marking banner; cancel/failure
  reasons stay 3 s; menu OFF clears silently. Calibration line: preparing →
  round shooting/analysing → writing record → 3 s conclusion. No top-LCD digit codes (by design). Full English string set exists.
- **No card log** (settled design): the series trace is RAM-only,
  the binary carries no `.LOG` path, and old logs on the card are
  left alone. The failure banner text is the pre-existing
  "not marked: photos OK" for every marking failure; an 8/32
  directory-stage failure in fact leaves the group marked on the
  stock directory (PC merge unaffected, NX Studio may refuse) --
  user-facing text says so, the banner itself was not reworded.
  NX Studio merges to NEFX, which third parties support per model:
  Lightroom Classic does not accept Z6 NEFX, so user-facing text
  must direct users to export 16-bit TIFF from NX Studio first
  (the PC tool writes 16-bit TIFF directly).
- `Z6\PIXEL.CFG` (8 B, magic `Z6PX`, byte4 switch, byte5 packed
  frames/delay/interval indices; legacy byte5=0 decodes as 4 frames/7 s/0).
  Missing/bad = 4/7 s/0. Switch forced OFF at boot and written back
  (settings bits kept); ON arms in RAM only; calibration mode is not
  persisted. Calibration and series capture force uncompressed
  14-bit NEF, so user-facing text must not ask the user to set the
  file format first. No in-camera merge (settled design: too slow in camera); the PC merge tool is
  `../tools/pixel-merge-pc/`, not in this directory. Absent = no row, no full-press interception, stock.

### AF v25

- 对焦扩展 / Focus extensions (350), subpage group 4 (seven rows: MF
  distance display, Green AF-C points, AF-C enhancement, 3D tracking,
  Wide-area detection, then Trap focus and Auto capture entries), nested group 5 (trap, 3
  rows) and group 6 (auto, 8 rows) via firmware `menu_sub_open`. Value
  column blank when idle (a count would mislead), TRAP/AUTO when armed.
  Timer 0x1E (survive), one worker, no input slot, no EDITS, **no card log** (there is no AF log to collect). Video is never touched; both
  tracking switches off = no AF-block reads, no stock writes.
- Four always-on switches default ON. Distance display is MF-only,
  ring-turn triggered, ~2.5 s hold (Z30-referenced behaviour, Z6-probed
  addresses). Green points restyle AF-C rows only and restore stock on
  off/video. Tracking hands a stable in-focus subject to the stock
  coordinate request; locking stock calls run only in the worker.
  Range lock is **not** implemented.
- Wide-area detection: one switch for wide-area (S) and (L),
  default OFF, persisted (`AF.CFG` byte15, same configuration bit
  as the earlier wide-(L)-only switch). Photo only; follows stock
  a4 (off/face/face+eye/animal); the S and L boxes share one stock
  source, the detection window follows the current area-box centre,
  only subjects whose centre is inside the area box are accepted,
  the subject box is shown with the current area's outline kept at
  its stock size (outline style = area, never hard-coded), and
  focus follows the in-box subject: three further stock area gates
  (PDAF window -- wide (L) takes the large-area route, wide (S) is
  already a subject window but keeps the wide-area mode parameter
  -- frame descriptor subject block, AF-task engine mode word) are
  restored to the stock subject path only for a qualified in-box
  subject. The mode word is written 4 for the engine run only when
  it holds exactly the current area's stock value (S=2, L=3) and is
  restored to that original value before the result message, so
  geometry, display and message area stay the selected wide area
  and genuine auto-area is never touched; an unexpected mode word
  is never written. No qualified subject (or subject outside the
  box) = stock wide-area focus that frame, no hysteresis, never an
  out-of-box subject. Video is stock; switch off or package absent =
  stock replay at all sixteen firmware sites. Detection mechanism
  and verified parameters from WonderLantern Z7 wide-area
  detection (MIT); the focus-drive gates are this project's own
  Z6 work, own host/package form. Release builds carry no probe and no card log
  (`Z6_AF_WIDEL_PROBE=1` test builds only).
- Trap/auto are mutually exclusive, boot OFF, disarm on menu entry,
  single-frame + self-timer off + bracketing off, specific-reason HUD
  refusals, quality per camera settings. Choice lists for all nine
  multi-value settings (no OK cycling); value column short ASCII (<=4
  chars, 80 px slot).
- Trap: **MF only** (deliberately unlike Z7II), 100 ms focus confirm,
  150 ms focus loss to re-arm, shots 1/2/3/4/5/10/20. Start method:
  continuous detection (default) or **AF-ON tap toggle** (own
  improvement over Z7II hold: tap starts, tap pauses, long press counts
  once, 120 ms debounce lockout, vertical AF-ON included). Half/full
  press only ever cancel, in every phase.
- Auto: subject (off/1-5 area floor, default 1) AND motion (off/any/
  left/right/up/down, default off), speed 1-5 (default 3), area full/
  central 1/2 / 1/3, shots default 3, interval default 5 s, unfocused
  skip/shoot-anyway (default skip). Motion is grey-frame difference
  (24x16 cells, global-mean subtraction, centroid history; subject off
  + motion on = pure difference, no box needed; motion and box are not
  co-located, as in the reference). Known differences from Z7II are
  listed in `af_motion.c.inc` — do not claim full alignment. Simulated
  keys: half-press drives stock AF (500 ms), full-press fixed 200 ms
  hold, >=700 ms cycle + shutter estimate, **no completion signal on
  the key path** (the direct-release busy bytes never move there,
  camera-proven — never reintroduce that criterion).
  In wide-area (S)/(L) the target area is the area box itself
  (value column AF-S/AF-L; the menu full/1/2/1/3 setting is saved
  but inert, unreadable box or display data not matching the
  current area = no trigger, no centre fallback), and the subject
  condition accepts auto-area AF or wide (S)/(L) with the detection
  switch on (subjects filtered by the box first, in-box only, stale
  detection results never trigger); pure motion checks neither area
  nor the detection switch and uses the area box in wide (S)/(L).
  Switching between the supported configurations does not disarm.
  Bulb/Time refused; no arming time cap; busy is not failure.
  Half-press AF start must stay at the stock default (AF-ON-only AF
  start means the simulated half-press does not focus).
- `Z6\AF.CFG` v2 20 B (switches + nine setting bytes; v1 migrates,
  legacy start-method values can never make half-press start). Trap/auto
  switches are not persisted. Absent = stock.

### REMOTE v11 (v10 superseded, do not use)

- 遥控快门 / Remote shutter (360), single toggle row. Timer 0x26
  (survive, occupied from INIT; v11: 500 ms only when OFF and idle,
  100 ms whenever ON or anything is in flight — the ON 100 ms is
  stock state-machine sampling semantics, do not shorten it), one
  worker, no subpage group,
  no EDITS. Camera side: daily Bluetooth advertising, auth
  allow, and the agreed-frame shutter trigger. The band and PC
  clients are in `../clients/`; a client also pushes location
  and time (with time zone) over the stock characteristics --
  this package swallows only the agreed shutter frames and
  tail-calls stock for everything else.
- Bring-up goes through the stock LifeShareService state machine only
  (slow-advertising event after the stock init action, then daily
  advertising; the stock machine usually switches to daily itself and
  the package accepts that). **Never bare-call the low-level
  advertising API** — it can hold the Wdc lock forever and deadlock
  the pairing page (camera-proven). Nonzero Wdc op number = refuse to start.
  Recovery is bounded (max 3 re-bring-ups per boot, 8 s stable gate,
  then stop; never force-release stock locks, never retry-storm).
- `Z6\REMOTE.CFG` (8 B, `Z6RM`): missing/bad = OFF, not created at
  boot; ON persists across boot and display-sleep wake (wake is a full
  reboot for this package), automatic bring-up waits 5 s after boot
  (manual toggle 1 s). ON means the whole wireless stack powers up
  every boot; stock Bluetooth off may be overridden up to 3 times —
  real off is the REMOTE switch.
- Shutter: agreed code frames on the stock CURRENT_TIME characteristic
  are swallowed and queued (max 4 pending, excess dropped); every other
  frame tail-calls stock unchanged. Per shot: gates re-checked,
  simulated half-press (focus wait <=2 s, timeout still fires, MF does
  not wait), full-press fixed 200 ms, next shot >=700 ms after
  full-press start plus shutter estimate at >=1 s (long-exposure NR
  black frame not included). Bulb/Time refused; remote B, interval and delay are outside the settled scope. Physical keys, OFF, leaving live view or
  video clear the queue. Quality per camera settings. There is no
  completion confirmation — focus-priority refusal and success are
  indistinguishable in the package; count photos. The burst
  interval rests entirely on the >=700 ms gate plus the shutter
  estimate (A/P shutter values follow metering, so the estimate
  may not match the actual exposure); the package is designed
  for a single client, with no dual-connection support.
- Security boundary (settled design): the agreed frame is a
  public fixed constant in the source, not a key, and there is no
  own trigger code beyond it; anyone nearby who completes stock
  auth while
  advertising can trigger the shutter. Do not add anti-trigger codes without a design change, and
  state this boundary in user-facing text. **No card log (v11, same rule as AF/PIXEL):**
  `Z6\REMOTE.LOG` is never created or written, the binary carries no such
  path string, only file IO is `REMOTE.CFG`, old logs on the card
  are left alone, and the worker only does advertising and shots.
  There is no REMOTE log to collect; a connection failure can
  be judged only by its external symptoms. Worker wake is a persistent state predicate (capture/start/stop
  pending, or switch phase 2/5 awaiting the worker), not a pure edge
  signal — an edge signal is lost if the worker is not built yet. No
  work = no signal, so no busy loop; argument and lost-signal test
  in the source headers/tests. OFF and idle, state changes are
  noticed at most 500 ms late. Absent = stock Bluetooth.

### LAMP v1

- 存储卡指示灯 / Memory card access lamp (550: last daily row,
  DEMO 600 after).  The
  English is the Nikon Z7/Z6 manual's exact term; the manual's
  full Simplified term is 存储卡存取指示灯, the row uses a six-character short name.  Traditional/others English.
- One switch row, default **ON**, `Z6\LAMP.CFG` 8 B magic `Z6LA`
  + CRC16 (missing/corrupt/out-of-range = ON, file untouched).
  INIT reads config and calls firmware `lamp_set` (pre-finalize
  block pointer works); value_fn retries per render only if the
  apply failed.  No timer, no input slot, no subpage group
  (group 7 stays free), EDITS empty, pkg_id `LAMP`.
- OFF edge cases: from boot until the loader scans the card and loads this package the lamp lights as stock (the interval follows UI gate and card readiness);
  lit-when-switched-off finishes that write; update blink still
  shows; no still-writing signal, so switch the camera off
  before removing the card.  Daily set without DEMO is
  8 rows, 9 with DEMO.

### DEMO v4

- Source-only developer template/demo. Never include DEMO in a release or finished-user bundle; daily users should not put it on the card.

- 示范 / Demo (600). OK advances one tier, value column 1–10, eleventh press
  clears to OFF. Banners are hidden in the menu by the host: select tier,
  exit to live view, re-enter to change. HUD is single-owner; do not arm
  PIXEL while testing DEMO (DEMO publishes fail busy and the return value is
  ignored, but the tier counter still advances).
- Tiers: 1 all-default short (32 B descriptor); 2 all-default long auto
  width (zh 516 / en 602; the English tier may erase side icons until the
  next stock refresh); 3 y=380 centred; 4 left anchor x=20, y=380; 5 right
  anchor x=700, y=380; 6 explicit minimum width 400 (x=360, y=70;
  transparent background, so visually identical to short text — the width is
  only the erase extent); 7 timeout 3000 ms; 8/9/10 the same long text at y=380 in font
  size small 28 / default 36 / large 44 (geom_flags bits10-11); 11 clear.
- No persistence, boot OFF, no file I/O.

Tool entries beyond the builders above: `pixel/cal_blob_build.py`
has no arguments — imported by `pixel_pkg.py` at build time, and
runnable alone (`python3 pixel/cal_blob_build.py`) only to compile
the C blob and print its size, entry offsets and SHA-256 as a
compiler self-check; source-hash cache in the system temp dir,
undefined symbols are an assertion failure, missing clang names
`Z6_CLANG`/`Z6_LD_LLD`. `sound/make_shutter_wavs.py` requires
`--src` and `--out` (both required),
numpy + scipy (not in `requirements.txt`), and the four original
Freesound downloads under their exact download filenames (hard-coded
in its `CLIPS` table); it writes `1.WAV`..`4.WAV` only, slot 3 is
CC BY-NC 4.0 non-commercial, and no audio is in this repository.
There are no per-package READMEs: README.md carries the
per-package sections and the limits summary in one place; `sound/ATTRIBUTION.md` is the
only subdirectory document.

## Tests

```sh
Z6_STOCK_EG=/path/eg1620_038000.bi sh tests/run.sh  # Z6_BUILD_DIR unset = ../loader/build; if set, use an absolute path (run.sh cds into tests/)
```

- `run.sh` needs `$Z6_STOCK_EG` and a loader build dir (`$Z6_BUILD_DIR`,
  default `../../loader/build` relative to `tests/`) containing
  `loader-eg.bin` + `loader-manifest.json`. It reads the base `resident_id`
  from that manifest and builds test copies of all nine build targets
  (eight daily + DEMO) with `--resident`
  pinned to it plus `--badcrc`, into `$Z6_PACKAGE_TEST_DIR` (default
  `$Z6_BUILD_DIR/packages-test`) — the tests run the `loader-eg.bin` without the font tail,
  not the release EG with the appended font, so test copies are **not** the release
  packages and must not be put on a card with release firmware. `$PYTHON`
  overrides `python3`. The C-core packages need clang + ld.lld; the C host tests need
  `cc`. Allow tens of minutes; a silent PIXEL Unicorn run is not
  necessarily stuck, and a partial run is not a pass.
- Retired fixtures, no prebuilt binaries: MENU/merged packages are
  regenerated at build time by `tests/retired_menu_fixture.py` from the
  current manifest + user EG. The retired package's firmware slow API
  (`get_ext`/`set_ext`) no longer exists, so the fixture points those two
  calls at the current `get_enabled`/`set_enabled` stubs (commented in
  place) — the test only verifies `S=12` rejection and legacy no-META
  loading, not its slow row, and `get_enabled`'s 0/1 sits inside the old
  0..10 clamp. Sample and forbidden-edit variants come from the loader's
  `pack_patch`. The old-resident case (`S=05`) is the current SLOW body
  stamped with a wrong resident, not a historical binary; the loader rejects
  on the header alone, so coverage is equivalent.
- Not in this directory: the in-camera NEF marking C core's host cross-check
  (`test_mark_host`), which depends on two independent PC-side parsers whose
  tools are not in this repository. PIXEL Unicorn covers the marking path;
  the calibration core has `test_cal_host.c`. It can be included here only together with those tools.

## Card installation

- Firmware first, per [../loader/AGENTS.md](../loader/AGENTS.md): stock
  recovery path ready, flash, boot without a card, confirm no Err.
- Then `Z6\*.PATCH`, current batch only, only the packages needed (DEMO is source-only, excluded from release/finished bundles, and not for daily shooting); old-batch packages removed; photos untouched. On FAT32 the files enumerate as `*.PAT` short names and the loader accepts both suffixes (no manual rename); FAT32 is not yet verified on a real FAT32 card.
  Shutter WAVs at card root `SHUTTER\1.WAV`..`5.WAV`. Check `Z6\WL.LOG`:
  first line `LOADER S=NN` is the boot poll attempt count in hex (zero
  fixed delay, 100 ms, up to 131; first 50 UI gate plus card, from
  51 / 5.0 s card only), then `S=01` loaded, `S=05` resident
  mismatch. `S=01` means only that the package loaded.

## Known traps

- Resident change = whole-batch package replacement. Re-stamping (header
  bytes 8..11) only when the body is genuinely compatible. Never overwrite
  same-named files from different batches in one directory.
- The loader manifest's resident is the **base** resident. Building packages
  from a manifest directory without `release-manifest.json` silently stamps
  the base resident — correct for tests, `S=05` on release firmware. Read
  the build's `resident ... (from ...)` line.
- Packages carry no EDITS. Hooks and static changes live in the firmware;
  edit forbidden regions cover caves, hooks, and static sites (`S=09`/
  `S=13`). A feature needing a new hook is loader work plus a new batch, not
  a package edit.
- Package INIT timing differs per host (loader AGENTS.md, Host API
  contracts): main and sub rows register in INIT before finalize, and
  the enable segment after the main row already calls several hosts
  (slow switch, audio stage, grid table, `lamp_set`, JOY/PIXEL input),
  while grid dispatch/XMP, HUD and lv go through the
  published-block-only `get_state` (`grid_set` itself is
  INIT-usable via `tl_block`; lv is acquired lazily, never in
  INIT; SLOW's top-LCD
  exposure callback registers lazily from menu callbacks). Do not
  generalise one host's timing to the others, "fix" a lazy
  registration into INIT, or ignore enable-segment return codes.
- Build assertions are load-bearing: glyph coverage, exact label-table
  counts, `adr.w` range, short branches, PIXEL marker word count 42, HUD
  text widths. Adding a label table or literal means updating the count
  deliberately and record why; never weaken an assertion to make
  a build pass.
- PIXEL's marker word `0x5049584C` is followed by a word relocated via
  `extra_relocs`; `package_common`'s label-table discovery excludes it on
  purpose. Do not simplify that exclusion away.
- Host addresses come from the manifest. A loader change that moves a host
  also changes the resident; rebuild packages against the new manifest
  rather than patching addresses in package code.
- HUD appearance does not wake the display; long-distance banner moves erase
  stock information between the two positions until the next stock refresh.
  HUD rendering is firmware-side: HDMI banner geometry is
  inferred, not calibrated against the output resolution, so
  long-text margins may differ from the main screen (loader
  AGENTS.md). A banner "not showing" in a static scene is
  not by itself a publish failure — check `hud_state()` and the refresh
  path before changing code.
- Calibration failure in the field is scene drift of the same order
  as the error being measured, not algorithm error. The save gate is
  1/8 pixel with two valid rounds; do not chase noise by loosening the drift
  gate (3/16) or the save gate. Target: matte plane of irregular fine
  texture both ways (text/book page); regular grids misregister, plain or
  glossy surfaces fail, photographing a monitor mismeasures through the
  screen grid.
- Settled names and values: slow tiers fixed and not module-configurable;
  `0.618` is the pattern name; English labels must be standard and accurate
  (e.g. Extended long exposure, Pixel shift shooting) even where the
  Chinese name is shorter; volume tiers are 50/75/100/150/200% (no 25%);
  five WAV slots.
- Features outside the settled scope stay out: 60-minute video (duration table is
  stock 29:59), DCIM card-free access, in-camera pixel-shift merging.
  Do not add any of them as package work.

## Prohibitions

- Do not present Unicorn or emulator results as real-hardware
  verification. Neither models sequencer timing, audio,
  companion-MCU power, shutdown sequencing, stock drawing
  pixels/refresh, or card writes. State proven / inferred /
  untested separately in work reports; current documents state
  function, usage and limits, not acceptance ledgers, and must
  not claim that everything is verified. Do not upgrade a load
  result (`S=01`) into a function tick, and do not claim a
  measured speedup for PIXEL's chunked marking or a general
  boot latency from the poll count.
- Do not weaken glyph checks, label-table counts, `adr.w`/branch guards, HUD
  width checks, the resident check, or loader-side validation to make a build
  or a package pass. Do not re-stamp a resident onto an incompatible body.
- Do not add invented grace, delay, retry, or pre-arm workarounds to the
  audio, input, or HUD paths; fix root causes against the verified
  mechanisms. In particular, do not add resident stock-beep suppression or a
  boot silence window to SOUND — the current design is deliberate.
  (v7's window before background decode has staged the sound is
  not such a designed window; do not "fix" it with delays or
  retries.)
- Do not loosen the PIXEL calibration drift or save gates, auto-delete
  calibration frames, mark calibration/cancelled/failed frames, carry
  a diagonal 8 table into the two-pass series, switch a directory
  before its copy reads back identical, or write a series card log.
- Do not reintroduce the direct-release busy-byte criterion on simulated-key
  paths, bare low-level Bluetooth advertising calls, an AF card log, a
  trap half-press start, or remote B/interval/delay; do not use or restamp
  AF/REMOTE copies from other batch directories (the current batch record's copies are the current ones).
- Do not transplant WonderLantern's hard-coded core; borrow verified
  mechanisms and parameters (slow tiers, top-LCD countdown) through this
  project's own loader and APIs. WL's MIT licence excludes its four sound
  implementation files — do not import them; sound here is an independent
  rewrite. Pixel shift references JKWTCN/z7ii-extensions (trigger semantics,
  in-camera calibration, 32-shot order, banner text); shift amounts are
  self-calibrated — do not copy Z7II values, and do not claim Z7II alignment
  for the normal-series banner, which is this project's own addition.
  AF distance display references WonderLantern's Z30 behaviour; trap/auto
  configuration and the motion-difference algorithm reference
  JKWTCN/z7ii-extensions (MIT, auto-capture contributor tylermcm) with
  differences recorded in the source headers (MF-only trap, AF-ON tap
  toggle, edge-handler key injection are own decisions). REMOTE's
  simulated-key approach references the same project; its Bluetooth
  bring-up is own Z6 stock-state-machine work.
- Do not remove or weaken attribution: WonderLantern and JKWTCN as above, and
  the shutter recordings in `sound/ATTRIBUTION.md` — tim.kahn (CC BY 4.0),
  Tormy (CC BY 4.0), timjpower (**CC BY-NC 4.0, non-commercial**), hmilleo
  (CC0), licences as recorded at download time. This project's own code
  and documentation are MIT (root `LICENSE`); that changes nothing for
  the third-party parts above.
- Do not invent commands, parameters, addresses, defaults, or UI data (the
  calibration table stores no accuracy or date); read the code, `--help`, or
  the built `loader-manifest.json` first.
