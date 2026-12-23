# emulator/ — Agent operating guide

For AI agents. The human-facing guide is [README.md](README.md). This file
keeps only exact paths, commands, parameters, known traps, and prohibitions.
Where it conflicts with the code, the code wins; update this file in
the same change.

## Factual baseline

- Upstream: WonderLantern/z6-qemu, commit `419a1f2`, an overlay on official
  QEMU 10.2.4; upstream is itself ported from R3tr0ooo's Z7 QEMU.
  GPL-2.0-or-later.
- This project's modifications to upstream, three patches, all
  GPL-2.0-or-later and already applied to this directory's sources:
  `patches/z6-qemu-vcard.patch` (+120 lines, `qemu/nikon-z6.c` only,
  against upstream `419a1f2`) — virtual memory card
  (`Z6_VCARD_IMAGE`) plus a writable-firmware switch
  (`Z6_VCARD_EG_RAM=1`), behaviour matching upstream with neither
  enabled; and `patches/z6-qemu-oversize-main.patch` (147-line patch
  file, `qemu/nikon-z6.c` + `tools/interactive.py`, upstream-layout
  paths) — oversize MAIN support, below. The oversize patch is based
  on the tree **with the virtual-card patch applied**: apply vcard
  first, then oversize. Third,
  `patches/z6-qemu-region-language.patch` (249-line patch file, same
  two files/paths), based on the tree with both earlier patches
  applied: sales-region flash partition plus Simplified Chinese,
  below. Apply vcard, oversize, region/language; reverse in the
  opposite order. Patches and applied sources must correspond exactly.
- Official QEMU itself is not included here; `tools/build.py` downloads it at
  build time when no archive is present (or takes `--archive`) and
  verifies its hash either way.
- Firmware is supplied by the user: Z6 C 3.80 MAIN, 33,502,842 bytes,
  or a modified image keeping MAIN layout; the official upgrade
  package is not a substitute. Checksums are in `docs/firmware.md`.
  Firmware window `0x10020000` + `0x02000000`, ending `0x12020000`
  (51,590 bytes past MAIN; absent flash beyond, `0xFF` reads).
  **Web UI default still strictly checks stock**: exactly 33,502,842
  bytes plus the stock hash; only `--allow-modified-firmware` widens
  the length to 33,502,842..66,977,792, the upper bound being the
  model's absent-flash end `0x14000000` minus load address
  `0x10020000` — the only non-arbitrary bound the model itself
  supplies, **no claim about real flash capacity**. The machine's
  `-bios` uses the same interval, so headless scripts run oversize
  firmware too. Only when the file exceeds the stock window
  `0x02000000` is a tail region mapped, sized to the actual excess
  (RAM/ROM following `Z6_VCARD_EG_RAM`), with the copy engine's source
  bound raised to the file end; never enlarge the ROM unconditionally
  — same-length or in-window files create no tail region and keep the
  absent-flash `0xFF` reads and the original copy bound unchanged. A
  length interval cannot tell an upgrade package from a MAIN-layout
  image: `--allow-modified-firmware` is the operator's assertion of MAIN
  layout, and **upgrade packages still cannot be used**. The current
  `release-8c77cba8` `EG162080.BIN` (34,815,510 bytes, 1,312,668-byte
  font tail; same size and layout as the baseline, whose emulator
  boot was observed) is the current input shape for same-batch
  packages from a virtual card with the Simplified Chinese menu. The virtual card
  exists only in headless `scripts/menu_walk.py`: the web UI injects no
  sector stub and mounts no card, even if `Z6_VCARD_IMAGE` is set. Headless assisted boot
  holds GUI init at a breakpoint, so loading may take the card-only
  fallback from poll 51 rather than the camera's early GUI-gate path --
  never cite emulator loading as boot-timing evidence. Its two
  font-table literals point at `0x12153D54`/`0x12153DB4`, inside the
  tail, so the tail must be readable for text to render fully. The
  same-length base EG (`loader-eg.bin`, `--no-font`; stock 867-glyph
  font) remains usable, but its resident differs: current packages
  are rejected `S=05`, repack at the base resident to test packages
  that way, expect boxes outside the stock font, and the web UI still
  needs `--allow-modified-firmware`.
- **Region/language.** Language list = persistent item `0x33` sales
  region, flash partition 19 physical `0x133E0000` + `0x20000`, first
  LE word is the code, getter `0x101F62D2` reloads flash every query
  (RAM pokes useless); absent `0xFF` falls back to region 4, whose
  list has no Simplified Chinese or Japanese. Machine: only explicit
  `Z6_REGION` (strict 0..10, bad values exit 2) maps RAM there,
  `0xFF` except first word (second word unknown, stays `0xFF`); RAM so
  writes land, non-persistent across processes; normal subregion beats
  the -100 unknown region; a firmware tail ending past `0x133E0000` with
  region enabled is refused (ending exactly there is allowed). Unset = no region, upstream
  byte-for-byte — the partition stays off by default. Shared Python in
  `tools/interactive.py` (`LANGUAGES`, `add_language_arguments`,
  `resolve_language`, `apply_language`; menu_walk imports it, MIT
  script not in the upstream patch): `--language zh-CN` implies region
  9 and calls the stock Simplified thunk `0x104C7B64` (setting
  `0x1100`=26, GUI resource 8) right after system-state init;
  `--region` alone only verifies the getter, conflicts with
  `--language` are rejected. Do not move the selection earlier: at the
  image-memory checkpoint the thunk hangs (GUI resource 0);
  system-state is the earliest safe point and precedes card
  package/menu-host registration. Language selection provides
  Simplified Chinese only; without the parameter the default is
  English, region 4. Traditional Chinese and Japanese have no
  selection path, and `--region` only backs the partition without
  selecting a language. Limits: second word unknown (`0xFF`), RAM
  backing is non-persistent, and real flash writes are not modelled.
- The project root is `emulator/` (not `z6-qemu/`). `.build/` and `.local/`
  are generated under `emulator/`. `scripts/menu_walk.py` and `scripts/run_session.py`
  default to `emulator/` as root; `Z6_QEMU_DIR=/path/to/checkout`
  points those two at another checkout (it must contain `tools/` and a
  built `.local/`). `exfat.py`/`vcard_stub.py` use no root.

## Paths

Upstream files (based on upstream `419a1f2`; this project's
modifications are described in the baseline above and in the three
files under `patches/`):

| Path | Contents |
| --- | --- |
| `z6-qemu/qemu/nikon-z6.c` | Machine model plus this project's three patches, machine side (see `patches/`) |
| `z6-qemu/qemu/nikon-{gpu,functional-isp,isp-pixels,model-config,z6-profile}.h` | GPU/ISP/configuration/parameter tables |
| `z6-qemu/qemu/prepare_source.py` | Integrates the machine into the QEMU source tree (required for the build; do not move) |
| `tools/build.py` | Build; its source manifest points at `z6-qemu/qemu/...` (this project's path adaptation) |
| `tools/interactive.py` / `.html` | Web UI; `interactive.py` carries this project's oversize-MAIN and region/language changes (see `patches/`), the rest is upstream |
| `tools/probe.py`, `tools/rsp.py` | Headless boot/diagnostics, ARM GDB RSP; used by the scripts |
| `tools/make_cmos.py`, `tools/shoulder_display.py` | Synthetic CMOS; shoulder display (needs unicorn) |
| `tests/run.sh` | Upstream firmware-free tests |
| `docs/` | Upstream documentation plus the upstream README in English and Chinese |
| `requirements.txt` / `requirements-shoulder.txt` | numpy, Pillow; optional unicorn==2.1.4 |
| `requirements-vcard.txt` | This project's: keystone-engine (scripts/vcard_stub.py) |
| `.gitignore` | Excludes `.build/`, `.local/`, `.venv/`, firmware/log/binary products; do not weaken |
| `.gitattributes` | Text files normalized to LF (`* text=auto eol=lf`) |

Upstream `tools/` entry points (per argparse/`--help`): CLI — `build.py [--jobs/--work-dir/--archive]`,
`interactive.py --firmware ...`, `make_cmos.py [--image]`,
`build_af_display.py [--toolchain-dir]`,
`exposure_trace.py <log> --output <json>`, `raw_input.py <manifest>`.
Library modules only (no CLI; do not document as scripts): `probe.py`,
`rsp.py`, `shoulder_display.py`, `cmos_source.py`, `cmos_config.py`,
`photo_cmos.py`, `capture_diagnostics.py`, `focus_display.py`;
`interactive.html` is served by interactive.py, `af_batch.c` is compiled
by build_af_display.py. Upstream `tests/`: `run.sh` (firmware-free:
test_inputs/test_lcd_grid/test_lcd_overlay/test_isp.c),
`test_irq99.py --qemu`, `test_counter_timing.py --qemu [--report]`,
`test_shoulder_display.py --firmware --out [--data]`,
`test_shoulder_live.py`/`test_af_display_live.py --out [--url]`.
Per-file Chinese table: README.md. `docs/` is an upstream snapshot with
paths adapted: "repository root" there means `emulator/` here, its
build records are for the upstream layout and do not verify this
one, and the GitHub workflow it mentions is not included. Python 3.12+ required
(build.py archive extraction API). This project's changes to the
upstream docs snapshot are only: restoring two garbled navigation
separators in `docs/debugging.md` to middle dots, and a "Snapshot
note" banner at the top of each doc that disagrees with this
repository (`build.md`, `usage.md`, `testing.md`, `firmware.md`,
`display-counter.md`, upstream `README.md` / `README.zh-CN.md`)
stating the differences (repository root means `emulator/`, no
GitHub workflow/CI in this repository, exact-length rule superseded
by the oversize-MAIN patch). Body text below each banner is the
upstream original.

Reading the upstream docs (full Chinese guide: README.md): `architecture.md`
is the essential one (CPUs/memory windows, assisted boot, image pipeline,
grid registers, dial offsets, the three QEMU-core changes — read before
touching the machine model); `build.md` archive hash/configure/offline/WSL/
error table; `debugging.md` sessions, RSP fixture traps, trace variables,
evidence discipline; `display-counter.md` optional shoulder Unicorn harness,
focus-box RAM aid, CAPTG probe (not used by this project; the only
detailed record); `firmware.md` authoritative MAIN length/hash/load-address table
(its upstream exact-length rule is superseded by the oversize patch;
current length rules are in the baseline above, banner aside the
snapshot body is untouched);
`testing.md` upstream records in its own layout, not this layout's
verification; `usage.md` guest-recreation quirks, CMOS layouts, diagnostic
switches; upstream `README.md`/`README.zh-CN.md` mostly duplicate this
directory's README but document upstream limits: no-lens profile selecting S still displays A and
cannot adjust Tv (use M for shutter tests), sub-dial aperture not
assured without a lens, returning from menus to continuous live view recreates the
guest, and shutter settings are not retained across recreation.

## Files written by this project (per file)

| File | Entry points, responsibilities, and dependencies |
| --- | --- |
| `README.md` | Human-facing guide. Keep it in sync with this file whenever commands, parameters, or layout change. |
| `AGENTS.md` | This file: exact paths, parameters, registers, traps, and prohibitions. |
| `scripts/menu_walk.py` | Headless test entry point. `main()` parses arguments; `MenuSession` launches the QEMU binary directly (path taken from `.local/build-manifest.json`). It assists boot over GDB RSP (menu-idle `0x100531BC` and other C 3.80 addresses), injects keys, takes QMP screendump screenshots and `pmemsave` RAM snapshots (`MEM_REGIONS`: `0xC0000000`/`0xC1000000`/`0xC1800000`), parses menu page records, and writes `<label>-record.json`. With `--vcard-img` it sets `Z6_VCARD_IMAGE`, injects the sector stub at the first ready breakpoint, registers the volume function table, and calls the stock mount of `A:`; `--eg-ram` sets `Z6_VCARD_EG_RAM=1`. Depends on upstream `tools/probe.py` (`Remote`, `call_fixture`), `tools/interactive.py` (`QMP`, `ppm_pixels`, `rgb_png`, `KEYS`, and the shared language helpers), and `vcard_stub.py` in the same directory; the root comes from `Z6_QEMU_DIR` or the parent of `scripts/`. Output is written in `scripts/` itself. |
| `scripts/run_session.py` | Top-level script, no `main()`: arguments are `<label> <port> <timeout> -- <interactive arguments>`. It starts `tools/interactive.py --no-current` at the root, polls `/api/status`, saves `/api/frame`, takes the token from the index page, POSTs one DOWN key, saves the frame and status again, and shuts down with SIGINT. It only verifies that the web UI starts, produces frames, and responds to a key; it does not walk menus or mount the virtual card. Output lands in `scripts/` itself. |
| `scripts/exfat.py` | Host-side exFAT, subdirectories included. Constants: 240 MiB, 512 B sectors, 32 KiB clusters, one FAT, no MBR. `build_image(path, files)` takes `[(path_on_card, bytes)]` — paths may contain `/` at any depth (`Z6/PIXEL.PATCH`), parents are created, `(path, None)` or a trailing `/` is an empty directory, duplicate files and file/directory conflicts raise `ValueError` (a directory named again is kept) — writes boot region/FAT/bitmap/upcase/tree sparsely, returns a layout dict (`directories`, `files` by full path). Allocation is depth-first in insertion order, so root-only input keeps the established image layout byte for byte; directories are attribute `0x10`, NoFatChain `0x03`, valid = data length = cluster multiple, and FAT chains are written anyway (stock FS may clear NoFatChain on extension; the root has no entry). `parse_image(path)` returns `(boot_info, {path: {attributes, is_dir, first_cluster, data_length, valid_length, flags, data}})` for the whole tree (directory data `b''`); `parse_root(path)` is root only, same entry shape. Reads follow NoFatChain or the FAT per entry, skip deleted/label/bitmap/upcase entries, and follow the root's FAT chain. CLI: `build`/`list`/`extract` plus the single-file form (below). The 240 MiB size and the upcase table's +2 bytes adapt to stock filesystem boundaries; see the code comments; do not change it back to 256 MiB without re-verifying those boundaries. |
| `scripts/fat32.py` | Host-side FAT32, subdirectories included: 1 GiB sparse, 512 B sectors, 8 KiB clusters, 2 FATs, no MBR, long-name entries where a name is not plain 8.3 (short name truncated first, `~n` on collision). Same card-path rules and `build`/`list`/`extract` CLI as exfat.py; `parse_image()` carries `short_name` and follows the first FAT. Details and the stock-parser boundary: its section below. |
| `scripts/vcard_stub.py` | A single entry point, `build_stub()`, returning `(code, offsets)` where offsets contains `info`/`read`/`write`/`code_len`. It assembles Thumb with Keystone (`keystone-engine`): info reports the type and 512 B sectors; read/write put the LBA, buffer, sector count, and command (1/2) into the `0x2e000000` MMIO and return the status. `menu_walk.py` injects it into guest RAM and registers it as the stock volume function table; it is not run standalone and has no command-line interface. |
| `patches/z6-qemu-vcard.patch` | Archived virtual-card/writable-firmware patch against upstream `419a1f2`, `qemu/nikon-z6.c` only, +120 lines, already applied to `z6-qemu/qemu/nikon-z6.c`. Purpose: reviewing the diff and reapplying it when upgrading upstream. Paths keep the upstream layout; do not rewrite them to this layout. Regenerate this patch whenever the virtual-card implementation changes. Applied first of the three. |
| `patches/z6-qemu-oversize-main.patch` | Archived oversize-MAIN patch, 147-line patch file, GPL-2.0-or-later, `qemu/nikon-z6.c` + `tools/interactive.py` in upstream-layout paths (do not rewrite them to this layout), already applied to `z6-qemu/qemu/nikon-z6.c` and `tools/interactive.py`. Based on the tree with the vcard patch applied: apply vcard, then this, then region/language; reverse in opposite order. Design and bounds: baseline above. Regenerate whenever the oversize implementation changes, keeping the order and the patch/source correspondence exact. |
| `patches/z6-qemu-region-language.patch` | Archived region/language patch, 249-line patch file, GPL-2.0-or-later, `qemu/nikon-z6.c` + `tools/interactive.py`, upstream-layout paths, already applied. Based on vcard+oversize tree: apply third, reverse first. `scripts/menu_walk.py` same-name args are MIT, not in this patch. Design: baseline. |

## Build (under emulator/, Linux/WSL)

```sh
sudo apt-get update
sudo apt-get install build-essential ninja-build pkg-config python3-venv \
    libglib2.0-dev libpixman-1-dev zlib1g-dev libfdt-dev
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -r requirements.txt            # numpy, Pillow
python -m pip install -r requirements-shoulder.txt   # optional unicorn
python -m pip install -r requirements-vcard.txt      # keystone-engine, virtual-card scripts
python tools/build.py --jobs 4
python tools/make_cmos.py
```

- `build.py`: `--jobs N` (1..64, default 4), `--work-dir` (default `.build/`),
  `--archive <pre-downloaded QEMU archive>` (offline).
- `make_cmos.py --image <jpg>` changes the live-view image; takes effect on
  restart.
- **Modify machine sources before building**: the binary hash and the
  seven `z6-qemu/qemu/` source hashes in `build.py`'s `SOURCES` are
  recorded in `.local/build-manifest.json`; the web UI verifies them at
  launch and rejects a mismatch until rebuilt. `tools/*.py` and
  `scripts/*.py` are not in that list, and `scripts/menu_walk.py`
  verifies no hashes at all -- it runs whatever binary the manifest
  names, so a stale binary is not caught there.
- Starting over from upstream: clone upstream → `419a1f2` →
  `git apply patches/z6-qemu-vcard.patch` →
  `git apply patches/z6-qemu-oversize-main.patch` →
  `git apply patches/z6-qemu-region-language.patch` → build. That
  order is required (each patch is based on the previous tree;
  reverse in the opposite order). The patch paths use the
  upstream layout (`qemu/nikon-z6.c`, `tools/interactive.py`); do not
  edit the patches to fit this layout. The patches carry no
  `scripts/`, `requirements-vcard.txt` or this directory's docs; copy
  those separately for the virtual-card scripts.

## Web UI

```sh
python tools/interactive.py --firmware <main.bin> --profile menu --port 8787
python tools/interactive.py --firmware <main.bin> --profile shooting --photo-liveview --port 8787
```

- <http://127.0.0.1:8787/>; Ctrl+C stops it. Run `make_cmos.py` first
  for `--photo-liveview` (it needs the active CMOS inputs); plain menu
  or shooting profiles do not.
- Parameters: `--firmware` (required), `--allow-modified-firmware`
  (modified firmware incl. oversize MAIN; without it, stock exact
  length + hash are strictly checked — see the baseline),
  `--profile menu|shooting` (default `menu`), `--port` (default 8787), `--photo-liveview`,
  `--no-lens`, `--keep-awake`, `--companion-firmware`,
  `--language zh-CN`, `--region 0..10` (baseline). `--help` is
  authoritative for the full list.
- Keyboard: M menu, P playback, I i-menu, arrow keys, Enter OK, Esc back,
  Delete, `[`/`]` main dial, `{`/`}` sub-dial; the dial areas accept the
  mouse wheel.
- Frame source: QMP screendump reads the agreed framebuffer and converts it
  to PNG; this is not the real rendering pipeline. The headless scripts read
  the same place.

## scripts/menu_walk.py

```sh
python3 scripts/menu_walk.py --eg <main.bin> --label stock --steps down,down,right,ok
python3 scripts/menu_walk.py --eg <main.bin> --label test \
    --vcard-img /tmp/card.img --no-menu --eg-ram --steps wait3,menu
```

| Parameter | Meaning |
| --- | --- |
| `--eg` (required) | Firmware file |
| `--label` (required) | Output filename prefix |
| `--steps` | Comma-separated: keys `menu/play/delete/i/ok/up/down/left/right/half`, `wait<N>` waits N seconds, `shot:<name>` takes a screenshot |
| `--no-menu` | Boot without pressing MENU (shooting/idle screen; not a live-view guarantee) |
| `--settle` | Seconds to wait after boot and after each key (default 2.5) |
| `--vcard-img` | Virtual-card image; injects the sector stub and mounts `A:` |
| `--eg-ram` | Writable firmware region (`Z6_VCARD_EG_RAM=1`) |
| `--language zh-CN` | Region 9 partition + stock Simplified selection at the system-state checkpoint (shared `tools/interactive.py` logic; same name in the web UI) |
| `--region 0..10` | Back partition 19 only, no language selection; conflicts with `--language` are rejected |
| `--mem-each` / `--mem-c180-only` | RAM snapshot at every screenshot point / with `--mem-each`, limit it to the C180 region (alone it snapshots nothing) |

- Output (screenshots/logs/JSON) lands in `scripts/` itself:
  `<label>-00-boot-menu.png` (or `-00-boot-nomenu.png`) is captured
  before the first step, then one numbered shot per key, `wait<N>` and
  `shot:<name>` token.
- Trap: a `mem:<name>` step is **not implemented**; the code accepts only the syntax above. Use `--mem-each`
  for RAM snapshots. Do not reference `mem:` in documentation or commands.

## scripts/run_session.py

```sh
python3 scripts/run_session.py <label> <port> <timeout-seconds> -- <interactive.py arguments verbatim>
python3 scripts/run_session.py smoke 8791 120 -- --firmware <main.bin> --profile menu
```

Starts interactive → waits until ready → screenshot → one DOWN key
(only when running and the page token is found) → screenshot again →
shutdown; it records errors in the status JSON rather than asserting.
Output in `scripts/` itself: `<label>-status.json` (both statuses and
the key reply/error live in it; there is no after-key JSON),
`<label>-frame.png`, `<label>-after-key-frame.png`, `<label>-server.log`.

## scripts/exfat.py

240 MiB exFAT, 512-byte sectors, any directory depth (not hard-coded
to `Z6`). The copyable card → run → log sequence is in README
"虚拟卡"; the tool itself:

```sh
python3 scripts/exfat.py build /tmp/card.img --dir Z6 ../packages/build/*.PATCH
python3 scripts/exfat.py build /tmp/card.img --mkdir DCIM \
    SHUTTER/1.WAV=./1.wav --dir Z6 ../packages/build/*.PATCH --dir / ./NOTE.TXT
python3 scripts/exfat.py list /tmp/card.img
python3 scripts/exfat.py extract /tmp/card.img Z6/WL.LOG /tmp/WL.LOG   # or - for stdout
python3 scripts/exfat.py /tmp/card.img ./SOMEFILE.BIN                  # single file
python3 scripts/exfat.py /tmp/card.img ./local.bin CARDNAME.BIN        # single file, renamed
```

`--dir` sets the card directory for the bare files after it
(`--dir /` = root); `CARD/PATH=LOCAL` is explicit and ignores
`--dir`; `--mkdir` adds an empty directory; `extract` is
case-insensitive and defaults to the basename in the current
directory. Module API (`build_image`/`parse_image`/`parse_root`)
and its contracts: file table above. Limits: a directory the guest
itself creates or extends past one cluster is outside the assured
scope, and card loading says nothing about switches, functions, or
real hardware.

## scripts/fat32.py

The FAT32 counterpart: 1 GiB sparse, 512-byte sectors, 8 KiB
clusters, 2 FATs, no MBR, long-name entries wherever a name is
not plain 8.3, same `build`/`list`/`extract` CLI and card-path
rules as exfat.py (no single-file form; `extract` also matches
the short name). Short names truncate first (AF.PATCH -> AF.PAT),
`~n` only on a collision in the directory; other writers choose
differently. `parse_image()` keys entries by long name and
carries `short_name`, following the first FAT so guest-written
files come back. `menu_walk.py` sniffs the boot sector and has
the stub report partition type 0x0c for FAT32, 7 otherwise --
the stock mount (`0x10256b78`) chooses its parser from that byte
(7 exFAT, 0x0b/0x0c FAT32, 1/4/6/0x0e FAT12/16), so from the
mount on it is the stock FAT32 code enumerating 8.3 short names
and opening them, not a model of it. Supported card filesystems are
FAT32 and exFAT; FAT12/16 are out of scope (the partition-type byte
above only selects the stock parser). The real-camera FAT32 chain
(mount, scan, config create/read-back, pixel scan/mark, WAV probe)
is not yet verified on hardware; virtual-card enumeration/opening by
stock FAT32 code is not hardware verification. Card detection, the
natural mount trigger, timing and real cards stay outside the
scope, as with exFAT.

```sh
python3 scripts/fat32.py build /tmp/card.img --dir Z6 ../packages/build/*.PATCH
python3 scripts/fat32.py extract /tmp/card.img Z6/WL.LOG -
```

## Virtual-card protocol

Flow: `exfat.py` or `fat32.py` builds the image → `menu_walk.py --vcard-img <image>` →
the sector stub is injected into guest memory, registered as the stock
filesystem's volume function table, and `A:` is mounted → from there on it
is stock filesystem code. Guest logs and the like are pulled back with
`exfat.py extract` (or `parse_image()`).

MMIO `0x2e000000`; the image path comes from the `Z6_VCARD_IMAGE`
environment variable (menu_walk sets it automatically); operations complete
synchronously:

| Offset | Meaning |
| --- | --- |
| `+0x00` | Magic `VCAR` (read-only) |
| `+0x04` | Capacity in sectors (read-only) |
| `+0x08` | LBA |
| `+0x0c` | Guest buffer address |
| `+0x10` | Sector count |
| `+0x14` | Command: 1=read, 2=write |
| `+0x18` | Status: 0 or negative errno (read-only) |
| `+0x1c` | Completed-operation count (read-only) |

## Tests

```sh
sh tests/run.sh
```

Firmware-free items: input/RAW round-trip, LCD grid and compositing, ISP
(C, ASAN/UBSAN). `test_irq99.py` and `test_counter_timing.py` need only
the built binary (`--qemu .build/build/qemu-system-arm`), no firmware;
`test_*_live.py` need a running web UI, and
`test_shoulder_display.py --firmware` needs the companion-MCU image
(hash-checked; the Z6 MAIN is not accepted), plus unicorn; see
`docs/testing.md`. Capabilities and limits:
README.md.

## Known traps

- Changing the seven manifest `z6-qemu/qemu/` sources after a build →
  the web UI's launch hash verification rejects them; `menu_walk.py`
  checks nothing and silently runs the stale binary. Change sources
  first, then build.
- The virtual-card injection addresses are C 3.80's; relocate them for
  another firmware version instead of assuming they are general.
- The virtual card is not a PCIe/NVMe model: it only tests loader logic
  after the card is read. Card detection, timing, and write speed cannot be
  inferred from it.
- `--eg-ram` describes the emulator only; it says nothing about EG
  writability on real hardware.
- `tools/`, `tests/` and `docs/` are stored apart from the emulator body but are still
  upstream GPL code; the `tools/build.py` source manifest is adapted to
  `z6-qemu/qemu/...`, so moving files means updating the manifest and the
  documentation links.
- Screenshots are framebuffer reads; GUI event timing, refresh, and residue
  behaviour may differ from real hardware.
- **Loading is not function or timing evidence.** Headless assisted
  boot holds GUI init at a breakpoint, so package loading may take the
  card-only fallback from poll 51 rather than the camera's early
  GUI-gate path; do not cite it as boot-timing evidence. Emulator
  loading and menu rendering say nothing about switches or functions
  themselves. The 900 s case in `test_counter_timing.py` is a
  **virtual** counter deadline, not exposure evidence.
- **Language limits.** Selection provides Simplified Chinese only
  (default English, region 4); Traditional Chinese and Japanese have
  no selection path. Live tests need a running web UI; the shoulder-display test needs
  the companion-MCU image.
- Unexplained: with focus on the tab column and the page not yet
  entered, screendump row names are blank (only OFF); complete once
  the page is entered. No conclusion has been established; blank rows
  do not indicate missing packages.

## Prohibitions

- Do not present emulator results as real-hardware verification. It does not
  model real timing, CMOS exposure, audio, companion-MCU power, shutdown
  sequencing, IBIS, a real card, or all of the stock GUI's event timing.
  This project's real-hardware faults (actual slow-shutter exposure, shutter
  sound, shoulder display at shutdown, prompt residue) all fall outside that
  scope.
- Do not remove or weaken the GPL attribution (`z6-qemu/COPYING`,
  `z6-qemu/NOTICE.md`, `z6-qemu/LICENSES/`); upstream code and this project's three
  patches (virtual card, oversize MAIN and region/language, with their applied sources)
  are GPL-2.0-or-later — the root MIT `LICENSE` does not cover them
  or change that — and distributing binaries means meeting the GPL
  obligations. `scripts/` is this project's own code under the root MIT,
  but `menu_walk.py` imports GPL modules from `tools/` (and
  `run_session.py` launches them), so a combined distribution
  must meet GPL-2.0-or-later.
- Do not invent commands, parameters, or defaults; read the code or `--help`
  before adding documentation.
- Do not rename upstream code to pass it off as this project's, or delete
  provenance notes from the upstream documentation.
