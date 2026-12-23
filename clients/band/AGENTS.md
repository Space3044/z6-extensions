# clients/band — Agent operating guide

Z6CAM v6, the Nikon Z6 Bluetooth client for the Xiaomi Band 8 Pro
(m67), firmware **v1.6.113 only**. Every firmware entry address is
hard-coded; another band or firmware is a port, not a rebuild.
Human guide: [README.md](README.md). Code wins over docs.

One current package: the merged watchface (米环融合包) `267130077`
(third-party 米环管理 v1.7 original + own entry). The standalone
watchface `267130078` (same-length patch of the stock program
watchface `267130009`) is historical only — no longer the current
form and not maintained or recommended as such; it remains
buildable from source via `build_z6.py --base`, loading the same
module. The native module
lives in memory only and loads **only on an explicit tap** — never at
boot, display or in the background. That gate, the fuse and the
LOCKED manual-clear state are the safety design: a single-point
crash may crash at most once and must never loop or auto-retry. Do
not weaken them, and never ship a load-bearing package whose loading
path changed without saying so up front. Recovery is restart,
switch away / delete the package, manual LOCKED clear; there is no
rescue mechanism and none may be presented as one.

## What is not here, and must stay out

Authentication material (`mac_ctx.bin` 4,168 B, `table8.bin` 64 B),
`y.bin`, stock Xiaomi watchface/font/firmware, the third-party
original, every `.bin`/`.face` product, generated headers, logs,
NAND images, screenshots, simulator drivers and the simulator
tree itself (`emulator/` holds only the m67 patch against pinned
upstream qemu-miwear, GPL-2.0-or-later, plus its README; firmware
and images stay out). The LsSec algorithm in
`src/z6cam.c` is own code and ships; the material is read at run
time from a file the builder supplied, and docs state only filename,
size and local placement — never how to obtain it. A real built
package contains that material in plaintext-equivalent form: own
band only: never commit it, publish it, or attach it in public
channels (privately handing the builder their own package is
ordinary handover, not distribution), and
never print material bytes, the client value, serial numbers or
coordinates in logs, reports or issues. `.gitignore` here encodes
this; do not weaken it to add a file. The third-party original's
licence is not established: only own addon/build code ships, the
original is a local input pinned by SHA-256, and its dangerous
functions (rebind, file cleanup) stay in the result and stay named
in user-facing text.

## Build and test

```sh
cd clients/band
python3 build_z6.py --synthetic            # no local inputs at all
python3 build_z6.py                        # real resources (local/ material)
python3 build_z6.py --base /path/resource.bin   # historical standalone only
python3 merged-watchface/build_merged_watchface.py --orig /path/orig.bin --font /path/font.ttf
python3 merged-watchface/build_merged_watchface.py --sim --orig ... --font ...
python3 tests/test_host.py && python3 tests/test_power.py
python3 tests/test_ui.py && lua5.4 tests/test_home.lua
python3 tests/test_lua.py                  # needs lupa + a synthetic build
```

Toolchain: clang + ld.lld + llvm-objcopy + llvm-nm
(arm-none-eabi/cortex-m33), found via `$LLVM_DIR`, PATH, then
`/usr/lib/llvm-*/bin`; host `gcc`/`cc` for tests; Pillow + fonttools
only for `merged-watchface/home_text_images.py`, lupa only for `test_lua.py`
(`requirements.txt`). Outputs go to ignored `build/`, local inputs
default to ignored `local/`; `y.bin` is generated there on first use
and kept, so rebuilds stay the same client. Missing inputs fail
before compiling, naming the file. `Z6_BAND_BUILD` points
`test_lua.py` at another build directory. Host tests write fixed
names under `/tmp` — do not run two suites in parallel.

## Contracts and pitfalls

- **Assertions are the gate.** Stub <= 1,472 B at `0x003a0080`,
  resource slot exactly 31,652 B (20 B `Z6CR` header + ELF +
  4,232 B material; the real ELF leaves only a few hundred bytes),
  zero undefined symbols, forbidden firmware addresses absent from
  `stub.c`, loader strings present, exactly one `insmod`, stock
  base ID and same-length patch with differences only in allowed
  ranges, merged-watchface original SHA-256 and every non-allowed original
  byte identical. Never weaken, skip or "make tolerant" one to make
  a build pass. Another clang may change bytes legitimately; there
  is no pinned product hash, because `y.bin` and the material are
  local.
- **`Z6_SIM` is not a product.** Synthetic material, English-only UI
  (the Chinese string block is compiled out for the slot), scripted
  taps and a synthetic fix in the source under `#ifdef`. The builder
  asserts the real ELF has Chinese and no `Z6-SIM`, the sim ELF the
  reverse. Simulator drivers are not in this tree. Simulator and
  host results prove logic only — never real Bluetooth, GNSS,
  power, touch or screen-off behaviour; keep proven / inferred /
  untested separate in reports, and current docs carry no acceptance
  ledger (limits are written as functional limits).
- **On-device names are a compatibility contract.**
  `/data/p40.fuse`, `/data/p40s.txt`, `/data/p40.txt`,
  `/data/p40mat.bin`, `/data/p39cnt.bin`, `/data/z6cam.id`, the
  `camapp_v4x.fuse` leftovers the loader clears, module name
  `z6cam`, app id `0x45`, watchface IDs above. Renaming any of them
  breaks fuse semantics against already-installed packages. The
  counter in `p39cnt.bin` is never reset by the loader.
- **Lua minifier:** `text` must never be renamed (LVGL table key;
  `tx=` makes every label show the default Text) — asserted.
  Comments and `--` lines are stripped, string literals copied
  verbatim, long-bracket strings unsupported. In the merged-watchface build
  the trailing space in `local ro=Z6_PAGE ` is load-bearing
  (minified text continues `pcall(...)` with no separator); the
  round-trip assertion proves the three loader adaptations are the
  only changes.
- **Home text is images on purpose.** This host's `lvgl.Font`
  ignores name and size (any argument returns the same Latin-only
  default), so Chinese Lua labels are boxes. Do not "fix" it with
  another font name. The native module is unaffected: it calls the
  firmware font entry directly and falls back to English if the
  first font fails. Font choice changes image widths; subtitles
  centre by real width, titles do not.
- **Serial before business.** Authentication, then serial read,
  then time/location/shutter. First candidate learned, mismatch =
  disconnect with zero business writes, unreadable serial proceeds
  flagged. One camera at a time, no multi-camera list; reselect
  clears the stored serial and expects other Nikons off. Scanning
  matches the Nikon service generally — the serial guards the body.
- **GPS honesty.** Three stable eligible frames, no fix = nothing
  written, fix timestamp never refreshed, >30 min not pushable,
  altitude 0, 120 s session cap with 15/30/60 min backoff in
  foreground and background alike (a tap may preempt backoff once).
  Never relax the gates to get a fix, never display or log
  coordinates.
- **Power shape.** Service holds a wakelock for its whole run (no
  proven lock-free sleep on this firmware), 6 h hard cap, foreground
  search expires at 240 s but never mid-round, page exit clears an
  unconnected search only, round end sends cmd5 so the stub timer
  drops 200 ms -> 2 s, manager thread exits when the service is off
  (detached; the UI timer recreates it). No screen-off event is
  known in this framework — do not guess one. Do not invent
  delay/grace/retry workarounds around the state machine.
- **tty start:** no `mw` of any kind until the literal `sensor>`
  prompt is seen; at most two empty lines, fuse already on disk.
  The stub knows no UUID and no authentication; the AP picks
  handles. Write cap 41 B, one op at a time, disconnect wins.
- **Scope is settled:** shutter (single), background location, time
  with time zone. No B mode, no interval timer, no camera parameter
  control, no extra anti-trigger code. The REMOTE trigger frame is
  a public constant, not a credential — say so wherever use is
  described. Dropped items stay dropped unless the maintainer
  reopens them.
- **Docs:** formal written Chinese README, English AGENTS.md,
  current state only, no evolution narrative, no verification
  ledger, no pointers to archives. Plain language first, then terms.

## Change flow

1. Read this file and the README limits; check the slot margin
   before adding code (`build_z6.py` prints it) — the real resource
   is a few hundred bytes from full and the simulator stub only
   a few bytes (the real stub has a little more).
2. Smallest change; update the source audit in `build_z6.py` when a
   mechanism it asserts legitimately changes, in the same change.
3. `--synthetic` build plus the host tests that cover the change;
   say exactly what ran and what did not. A real build needs local
   inputs — never ask for them to be committed or pasted.
4. Report proven / inferred / untested separately, with the
   recovery path. Band test instructions: fewest actions first,
   what success looks like, `LOCKED` means stop and report the
   stage code, never a step that deletes photos or triggers the
   third-party dangerous functions.
