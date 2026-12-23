# z6-extensions — Agent operating guide (root)

Custom loader + host APIs + independent card feature packages for the
Nikon Z6, firmware **C 3.80 only**. Current batch
`release-8c77cba8` (resident `0x237d3fd2`, 2026-12-21;
`EG162080.BIN` 34,815,510 bytes, SHA-256
`8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c`).
Hook audit: 70 hooks + 28 data differences. Boot wait: no initial delay,
poll every 100 ms for 131 polls (nominal 0..13.0 s from the loader
callback); the first 50 polls require both the GUI gate (stock GUI
page-stack word `[0xC181F930]` nonzero, i.e. GUI init finishing)
and card ready; from poll 51 (nominal 5.0 s) the GUI gate is
dropped and only the card is checked. `WL.LOG` first line `LOADER S=NN`, NN the poll
count in hex; nominal wait (N-1)x100 ms from the callback, not
from the power switch. Flash only the current batch;
never mix batches or flash intermediate builds. Human guide: [README.md](README.md). This file is the
map and the cross-cutting rules only — exact commands, contracts,
addresses and pitfalls live in the nearest directory `AGENTS.md`, which
wins on detail. Where any doc conflicts with code, code wins; fix the doc.

Safety, stated plainly in user-facing text: uncertified third-party
firmware modification, not affiliated with Nikon; flashing can brick
the camera, lose data, and may affect the warranty. Only recovery is
flashing stock `Z_6_0380.bin` through the stock updater. There is no
rescue package and none may be presented as a safety net.

## Repository map

| Path | What | Read first |
| --- | --- | --- |
| `loader/` | Firmware side: loader, all host APIs, static changes, package format, font tail, hook audit | `loader/AGENTS.md`, `loader/FIRMWARE.md` (every static change/API, resource ledger, new-package entry) |
| `packages/` | Eight daily card packages: SLOW v8, SOUND v9, GRID v5, JOY v3, PIXEL v57, AF v25, REMOTE v11, LAMP v1; plus DEMO v4, source-only developer sample, never on the card in daily use and not in any finished bundle; shared build machinery, tests | `packages/AGENTS.md`, `packages/REGISTRY.md` (sole fixed-number ledger), `packages/README.md` (per-package use and limits) |
| `clients/` | REMOTE Bluetooth clients: `band/` Z6CAM v6 for the Xiaomi Band 8 Pro (m67, firmware v1.6.113 only; shutter, background location, time with time zone; merged watchface only, explicit-tap load only) and `pc/` Windows PC client + fake camera sharing one protocol implementation. Authentication material and all other local inputs stay out | `clients/AGENTS.md`, then the directory's own |
| `tools/host-builder/` | Direct-use entry: verifies user stock files by size and SHA-256, builds `EG162080.BIN`, and by default writes it only if it matches the pinned batch byte-for-byte (`--allow-unpinned`/`--no-font` are the development/bring-up exceptions) | its `AGENTS.md` (BATCH pin rules) |
| `tools/pixel-merge-pc/` | PC pixel-shift merger (4/8/16/32; 8 is the Nikon 4 cells twice, legacy diagonal groups still read) | `tools/AGENTS.md` |
| `emulator/` | QEMU: upstream WonderLantern z6-qemu (GPL-2.0-or-later) + own virtual-card, oversize-MAIN and region/language patches (that order). Builds in this layout; the default web check is strict stock, `--allow-modified-firmware` widens to 33,502,842..66,977,792, upgrade packages are unusable, and the default language is English (`--language zh-CN` for Simplified Chinese). `scripts/exfat.py` and `scripts/fat32.py` build subdirectory cards (exFAT and FAT32 images respectively) and extract guest files (`build --dir Z6`/`list`/`extract`, any depth). Details in `emulator/README.md` | `emulator/AGENTS.md` |
| `firmware/` | Docs only: user-supplied inputs, official links, hashes, thresholds | `firmware/AGENTS.md`, `firmware/README.md` |
| `releases/` | Batch records, `SHA256SUMS`, manifests, flashing/test procedure. No binaries tracked | `releases/README.md`, `releases/AGENTS.md` |
| `docs/API-EXAMPLES.md` | Host API example index (Chinese): per interface, the live package code to copy, resources, pitfalls | that file, before writing a new package |

Not in this repository, by design: Nikon firmware/EG/decrypted
containers, keys or recovered table files, any Z6 decryption or
key-recovery tool (public route is upstream WonderLantern
nikon-fw-key-tool, GPL-3.0, not bundled; the only in-tree Z6
container code is the host-builder reading the `eg` module out of a
container the user has already decrypted, hash-pinned), client
authentication material or local device values, stock Xiaomi
watchface/font/firmware, the third-party band original, fonts, any
client build product, shutter audio, probes, card logs/photos.
Releases are published manually by the maintainer at
https://z6.onfoyo.de5.net/ — one host firmware plus one feature-pack
ZIP per batch; flash only the current batch.

Scope of these rules: "not in this repository" and "never commit"
govern what enters this public repository. They do not govern the
maintainer's own local tree or local builds, and privately handing
the maintainer an artifact built on their own machine from their
own materials is ordinary handover, not distribution. Whether any
build is published publicly remains the maintainer's decision at
the time.

The three JSONs in `loader/third_party/` **do** ship: the WL-Z30
Noto Sans CJK outline table (OFL 1.1, not Nikon glyphs; 3064 records,
3020 taken), this project's own Noto supplement (currently the one
glyph 阱), and 511 container known-zero offsets (WL observation,
MIT; no firmware bytes). Twelve stock glyphs are still read at build time from
the user's Z30 C 1.20 firmware.

## Build and test (main line; details in directory docs)

Python 3.12 (verified 3.12.3); the package C host tests also need a host `cc`, and the four C-core packages GRID/PIXEL/AF/REMOTE also
need clang + ld.lld + nm (byte-identity verified with 23.1.8;
another clang may legitimately change only those four SHAs; the
other four daily packages and the DEMO source build are
unaffected). Order is fixed — packages read the loader manifest
and resident:

```sh
cd loader && pip install -r requirements.txt
python3 src/build_release.py --stock-eg /path/eg1620_038000.bi \
  --z30-firmware /path/Z_30_0120.bin --out-dir build
cd ../packages && pip install -r requirements.txt
python3 build_packages.py --stock-eg /path/eg1620_038000.bi --out-dir build
# hook audit + loader tests / package tests (long: PIXEL Unicorn dominates)
cd ../loader && Z6_STOCK_EG=/path/eg1620_038000.bi sh tests/run.sh
cd ../packages && Z6_STOCK_EG=/path/eg1620_038000.bi sh tests/run.sh
```

Both test scripts `cd` into their own `tests/` first, so a relative
`Z6_BUILD_DIR` would resolve under `tests/`; leave it unset for the
default `loader/build` above, or give an absolute path.
Direct use, from the repository root:
`python3 tools/host-builder/build_host.py --help`.
A clean rebuild must match
`releases/release-8c77cba8/SHA256SUMS` except the
`loader-manifest.json` line (it embeds the local build path and
cannot reproduce across machines) and the batch `README.md` line
(a record file, not a build product); GRID/PIXEL/AF/REMOTE byte-identity
requires clang 23.1.8. A mismatch
beyond that is investigated,
never absorbed by editing checksums. Build outputs go to ignored
`build/` directories or /tmp — never overwrite `releases/`.

## Hard rules

- **C 3.80 hard-coding is the design.** Addresses carry original-byte
  assertions; never weaken, skip or "make tolerant" an assertion, hash,
  CRC or pin check to make a build pass. Assertion failure means wrong
  firmware or an undeclared change.
- **Resident change = whole-batch repack.** Any cave/host/font change
  changes the resident; rebuild loader, then all packages, update the
  host-builder `BATCH` pin, release records and docs in the same
  change. Never mix batches, never restamp old builds, never
  overwrite a different batch under the same name in the same directory.
  Package-only updates keep the resident and say so.
- **Batch naming.** A firmware batch is `release-<hash>` only: the
  first eight lowercase hex digits of its `EG162080.BIN` SHA-256,
  record directory identically named, no feature words or dates.
  A package-only update under the same resident is not a new
  firmware release and gets no duplicate directory: it is merged
  into its batch record, whose composition and `SHA256SUMS` then
  reflect the latest packages. Only a separate archival or
  intermediate update not merged into its batch, if any, is named
  by date and purpose, stating its firmware batch and resident.
  See `releases/README.md`.
- **Hooks are registered.** Base EG vs stock is exactly 70 hook sites +
  28 data differences + 8 caves; the release build additionally
  redirects the two font-table literals (`0x103FCA94/98`) to the
  font tail, outside that base-EG audit
  (`loader/tests/audit_hooks.py`). A new hook/data diff is
  declared there and in `loader/FIRMWARE.md` in the same change; an
  audit identity mismatch is an undeclared change — investigate, do not
  just register it.
- **Package EDITS stay empty.** Hooks live in firmware hosts; the eight
  daily packages and the DEMO source sample carry no static firmware
  edits and no Nikon code. A feature needing a new hook is a firmware-host change plus a batch, not a
  package edit. Packages are independent, unbundled, max 16 on card;
  absent or switched off = stock behaviour for that feature (the
  firmware's no-switch static patches -- photo zebra, focal-length
  display/refresh -- stay in either way).
- **Check the ledger before claiming resources.**
  `packages/REGISTRY.md` is the sole register: stock timer table 9/9,
  input slots full, submenu group 7 only, no host tick multiplexer
  (not implemented). New resident work does not claim
  a timer slot: it builds its own task in the package and paces it
  with the stock task delay (package-only, no reflash; creation shape
  `pix_ensure_worker` and kin, contract and caveats in
  `loader/FIRMWARE.md` resource ledger), or joins an existing chain.
  The current always-on sleep-loop example is SOUND v9's
  interval task `Z6SNDIV` (signalled once, the callback never
  returns and polls state between sleeps; the other shipped
  tasks are event-woken and return, with bounded in-task sleep
  polling). A new sleep loop still verifies
  shutdown/standby and switch-off behaviour on camera before it
  ships -- an existing example does not carry that check over. Input
  slots, the last submenu group (7), and single-owner resources stay
  hard limits. Cave space: eight caves; the H cave (the former
  2,298-byte language-padding gap, enabled for the wide-area
  AF (L) host after a D-G-grade pointer audit) holds the 1,020-byte
  host, the 406-byte card-scan fragment and 854 contiguous free
  bytes; the G cave, its
  grey-frame host moved into the AF package, holds 2,114 free
  bytes (1,994 contiguous before the lamp host); the other six
  hold 821 fragmented bytes -- 3,789 free in total. New firmware-side work still keeps logic
  in a package where a package can hold it; expansion beyond
  these caves has not been researched
  (ledger in `loader/FIRMWARE.md`). Number changes
  update REGISTRY in the same change.
- **Simulator is never camera verification.** QEMU/Unicorn do not model
  sequencer timing, audio, companion-MCU power, shutdown sequencing or
  stock drawing. Keep proven / inferred / untested separate, with
  dates and exact bytes where claimed; "batch in use" is not every path
  proven. Proven means observed on a real camera, recorded with batch
  and package version (checksum where practical), body firmware,
  operation and phenomenon -- shooting claims by the actual number of
  photos produced, exposure claims by real exposure and EXIF.
  Inferred conclusions state their basis and are never written as
  camera fact. This evidence discipline governs reports and batch
  records; current docs themselves carry no acceptance ledger
  (see Docs below) and never claim a corner was verified by
  omitting it -- they simply state the function and its limits.
- **References are mechanisms, not cores.** Borrow verified
  WonderLantern / JKWTCN mechanisms through this loader; do not
  transplant their cores, copy Z7II/Z30 numbers, or invent
  delay/grace/retry workarounds where the reference has none. State
  remaining differences when claiming alignment. Dropped items
  (60-minute video, in-camera merge, DCIM card-free access, pixel
  icon) stay dropped unless the maintainer reopens them.
- **REMOTE trigger frame is a public constant**, not a credential; while
  advertising, anything completing stock authentication can trigger the
  shutter. Say so wherever REMOTE use is described, with "turn it
  OFF when not in use". The clients live in `clients/` (band and
  PC); authentication material, keys, third-party originals,
  stock watchfaces/firmware, fonts and every client build product
  never enter this repository — docs state filename, size and
  local placement only, never how to obtain material. A real
  built band package contains the builder's material in
  plaintext-equivalent form and is never published through
  public channels; private handover to the builder is not
  distribution.
- **Never commit:** firmware or EG or decrypted containers (stock or
  modified, including `EG162080.BIN`), `*.PATCH` and other build
  binaries, `loader-manifest.json`, keys, recovered tables, credentials,
  card logs/configs/calibration, photos/NEF (serial numbers, EXIF),
  user WAVs, caches, zips, personal absolute paths, client
  authentication material or local device values, stock Xiaomi
  watchface/font/firmware, the third-party band original, fonts,
  client packages/products/logs (fake-camera logs carry real
  coordinates). The same applies
  to issue attachments: scrub serial numbers, EXIF location and
  personal paths, and quote only the necessary log lines. `.gitignore` files
  (root, `firmware/`, `releases/`, `loader/`, `emulator/`, `clients/band/`,
  `clients/pc/`) encode this; do not
  weaken them to add a file. The eight daily packages are own code
  and are published by the maintainer as finished bundles at
  https://z6.onfoyo.de5.net/ (host firmware plus the eight daily
  packages; DEMO is never included) — that publication is not a
  commit of binaries to this repository.
- **MIT** for this project's own code and documentation
  (Copyright (c) 2026 Space3044; root `LICENSE` stays the clean standard
  MIT text, scope and exceptions live in README's licence section). The
  root MIT covers own work only and changes nothing else: third-party parts
  keep theirs — the emulator's upstream source and this
  project's virtual-card, oversize-MAIN and region/language patches
  GPL-2.0-or-later (applied in that order; the patches and their
  applied sources `emulator/z6-qemu/qemu/nikon-z6.c` and
  `emulator/tools/interactive.py` must stay exactly corresponding
  -- do not tidy research-era names inside them; `emulator/scripts/`
  is own MIT code, though a combined distribution with the GPL
  modules it imports carries the GPL obligations), WL-Z30 MIT with attribution, Noto OFL 1.1, JKWTCN
  MIT, shutter recordings per `packages/sound/ATTRIBUTION.md`
  (Canon AE-1 CC BY-NC). Client own code is MIT; client local
  inputs (authentication material, stock Xiaomi watchface/firmware,
  the third-party original -- licence not established, only own
  addon/build code ships -- and fonts) are not in the repository
  and not under MIT. Nikon firmware is not ours. Submitting a
  change means the submitter has the right to submit it and licenses
  it under MIT -- or, in a directory or file carrying its own licence
  (such as the GPL-2.0-or-later parts of `emulator/`), under that
  licence. Third-party code must name its source and licence and be
  confirmed licensable this way; unclear provenance or licensing is
  not merged.
- **Docs:** formal written Chinese READMEs for humans (plain language
  first, then terms), English `AGENTS.md` for agents; each directory
  only its own topic; own files listed one by one with purpose and how
  to run; loader docs describe interfaces, not package internals.
  Menu wording/layout conventions are in the directory docs — follow
  them, they are quality requirements, not polish. **Current docs
  state only the current state** (what it is now, use/build,
  current limits, live safety warnings). They do not narrate evolution and do not point to the
  archive: no previous-batch comparisons or results, failed
  rounds, incident narratives, superseded conclusions, or "see
  history" references. History is archived separately in
  `docs/history/` and `releases/HISTORY.md`; current docs and the
  archive do not cross-reference each other (the archive's own
  index, `docs/history/README.md`, excepted). Current docs carry no
  verification ledger: no dates with
  who-confirmed-what, no not-retested or unverified checklists, no
  log-sample narratives, no per-feature verification-status columns,
  and no repeated "loading is not acceptance" disclaimers. Say what
  the function is, how to use it, and the limits that affect use
  (unimplemented interfaces, public constants, no-mixed-batches,
  brick risk, simulator boundaries; `S=01` only as what the log
  means in use). Removing the ledger never upgrades anything:
  do not add "all verified" claims, and a corner that matters is
  written as a functional limit or left unstated. Verification
  evidence itself is recorded with the change or batch report
  under the discipline above, not narrated in current docs.
  When a batch or conclusion is superseded, its
  record moves to the archive and the current doc is rewritten to
  the new state, leaving no pointer behind.
- This repository is public (github.com/Space3044/z6-extensions);
  issue reports and pull requests are welcome. That fact does not
  authorise an agent to push, merge, publish releases or upload
  firmware on its own: those actions still need maintainer
  approval for the specific change.

## Change flow and verification gates

1. Read the nearest `AGENTS.md`, and `REGISTRY.md` if resources are
   touched. Check the current batch and current limits first.
2. Smallest change that does the job; same change updates registry,
   hook audit and FIRMWARE/README/AGENTS as applicable.
3. Build in order into ignored output; run `audit_hooks.py` for any
   firmware change and the relevant test subset (say exactly what ran
   and what did not — the full package suite is long). Compare bytes
   against `SHA256SUMS` when the change should not move them; when it
   should, list every file that moved and why.
4. Report proven / inferred / untested separately, with dates, compiler
   version for C-core packages, and the recovery path. A diagnostic-only
   batch is labelled as such up front. Camera test instructions: fewest
   actions first, one package under test, what success looks like, and what
   results to record; never a step that deletes photos; exposure claims by
   real exposure and EXIF, not the displayed tier; an untested new
   batch's 900 s tier is never exposed in full on first test.
5. Nothing is "fixed" or "safe" from simulator results. Untested stays
   labelled untested until verified on camera.
