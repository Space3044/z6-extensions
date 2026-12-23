# tools/host-builder/ — Agent operating guide

User-facing entry point for people who only want to use the project:
`build_host.py` verifies user-supplied stock files, calls
`../../loader/src/build_release.py`, by default writes the product
only if it matches the pinned batch, checks `*.PATCH` files when
`--packages-dir` is given, and writes an output directory
(`EG162080.BIN`, the loader/release manifests and OFL text when the
loader build produced them, optional packages under `Z6/`) plus
`SHA256SUMS` / `BUILD-REPORT.json`. It needs a full repository
checkout, not this directory alone. Human guide: [README.md](README.md).

Interface (`python3 build_host.py --help` is authoritative):
exactly one of `--stock-eg` / `--decrypted-container` is required;
`--z30-firmware` is required unless `--no-font` (the stock
`Z_30_0120.bin` container, or its byte-exact stock EG, which the
loader build hash-checks itself); `--z6-firmware` is optional and
only verified as the recovery file, never a build input;
`--packages-dir` is optional; `--out-dir` defaults to
`z6-host-output`; `--allow-unpinned` accepts a product that differs
from the pin (development only, and the report says so).

## Established facts

- `EG162080.BIN` is the modified bare EG and is itself flashable
  through the camera's normal upgrade flow. No container repacking exists or
  is needed; do not invent one.
- The only firmware-extraction step outside this repository is
  encrypted `Z_6_0380.bin` -> EG. The public upstream route is
  WonderLantern's nikon-fw-key-tool (GPL-3.0, not bundled; recovers
  the container tables from the user's own images, needs NumPy, and
  writes a plaintext `.dec`). This project's EG was actually
  obtained with the four images `Z_8_0312.bin`, `Z7_2_0170.bin`,
  `Z_6_0380.bin` and `Z_50_0260.bin` — state that set, do not
  teach or vouch for alternative combinations, and leave commands
  to the upstream documentation. This tool accepts that `.dec`
  (module directory parsed, every module CRC, container CRC and the
  pinned EG SHA-256 checked) or a byte-exact `--stock-eg`. It
  contains no decryption code, no tables, no keys, and downloads
  nothing.
- `../../loader/third_party/z30_container.py` is Z30-C-1.20-specific
  (pinned hash/size, input-derived mask from known-zero offsets,
  MIT, WonderLantern wl-z30). It cannot process the Z6 container.
  A Z6 analogue is plausible, but publishing
  known-zero offsets for the Z6 file is a maintainer decision; do not
  generate or commit such material without it.
- The `BATCH` pin covers the EG only (size, SHA-256, resident); it
  carries no package names, versions or hashes. A default run
  refuses a product that differs from `release-8c77cba8`, and
  `--packages-dir` checks each `*.PATCH` it finds for header, body
  CRC and the built firmware's resident — any nonzero count
  (no fixed package-count or 16-on-card limit here), and nothing
  that distinguishes package versions sharing a resident (for
  example a package-only update merged into the batch, which
  needs no pin change and is not identified by
  this check). Exact current package bytes are
  `../../releases/release-8c77cba8/SHA256SUMS`; do not describe the
  package check as more than same-resident.
  `loader-manifest.json` embeds the local build path in its
  `loader_eg` field, so its checksum does not reproduce across
  machines.
- Dependencies: Python 3.12, keystone-engine 0.9.2, capstone 5.0.9.
  The tool only checks that keystone/capstone import; it enforces
  neither the Python nor the package versions, so the pinned
  versions must be installed as documented. No unicorn, clang or
  lld for the firmware itself. Packages carry no Nikon code (all
  eight daily packages' and the DEMO source sample's EDITS
  sections empty) and ship prebuilt in the maintainer's finished
  bundles -- users may also build them from source
  (the four C-core packages GRID/PIXEL/AF/REMOTE need clang +
  ld.lld + nm, byte-identity with clang 23.1.8 and
  clang-version-sensitive; the other four daily packages and the
  DEMO source build are unaffected). Finished bundles (host
  firmware plus the eight daily packages, DEMO never included)
  are published by the maintainer at https://z6.onfoyo.de5.net/ ;
  point users who only want to use the project there, and present
  this tool as the build-it-yourself path.

## Rules

- The `BATCH` pin is the batch `release-8c77cba8`
  (EG 34,815,510 B, SHA-256
  `8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c`,
  resident `0x237d3fd2`). Update it in the same change that cuts a
  firmware batch; a package-only update under the same resident
  does not move it. Boot loading has no fixed delay:
  attempts 1..131, 100 ms between attempts, attempts 1..50 require
  the GUI gate first and then the card, from attempt 51 (nominal
  5.0 s) card only; the `LOADER` line of `WL.LOG`
  `S=NN` is the hex attempt count and `S=01` per package means
  loaded. Never weaken the stock hash, CRC,
  resident or pin checks to make a build pass.
- `--no-font` is bring-up only and bypasses the pin without
  `--allow-unpinned`: different resident, current-batch packages
  fail this tool's resident check if supplied and are rejected
  S=05 on camera, Chinese boxes. Never present it as the user path,
  and do not change font defaults here (the twelve Z30 glyphs,
  including 超 used by PIXEL HUD text, are read at build time from
  the user's Z30 firmware).
- Never add or commit firmware, decrypted containers, tables, keys,
  caches or build output in this directory (`__pycache__/` from
  local runs is git-ignored; the default output directory is
  created relative to the caller's working directory). The output
  firmware is modified stock firmware for the user's own camera;
  do not publish it through public channels or suggest sharing
  recovered table files publicly. Privately handing the maintainer
  their own build is ordinary handover, not distribution (see the
  scope note in the root AGENTS.md); whether a build is published
  publicly is the maintainer's decision at the time.
- Simulator/build success is not camera verification. The pin only
  proves byte-identity with the pinned batch;
  do not state more than that.
