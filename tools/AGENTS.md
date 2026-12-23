# tools/ — Agent operating guide

- `host-builder/` is the direct-use entry point: `build_host.py`
  verifies user-supplied stock files, calls the loader release build,
  and by default writes the product only if it matches the pinned
  batch byte-for-byte (the `BATCH` pin: EG size, SHA-256 and resident
  only — it carries no package hashes). `--allow-unpinned` and
  `--no-font` are the development/bring-up exceptions. Packages are
  checked only when `--packages-dir` is given, and that check is
  header, body CRC and resident only, so it cannot distinguish
  package versions that share a resident; exact package bytes are
  the batch `SHA256SUMS` in `../releases/`. Full rules in its own
  AGENTS.md -- no decryption, keys or firmware here. Finished
  bundles (host firmware plus the eight daily packages, DEMO never
  included) are published by the maintainer at
  https://z6.onfoyo.de5.net/ ; this directory is the build-it-
  yourself path. Update the pin in the same change that cuts a
  firmware batch (a package-only update under the same resident
  does not move the pin).
- `pixel-merge-pc/` is the project's own NEF pixel-shift merger
  (4/8/16/32 shots). Entry point on Windows is `run.bat` (drag a
  folder onto it, or double-click and pick a folder in the window);
  the GUI is `z6_pixel_merge.py`, grouping `z6_groups.py`, merge
  core `z6_core.py`, sampling-pattern authority `PATTERNS.md`.
  No argparse CLI: the first argument, if any, is a folder path
  (a file path opens its parent folder; further arguments are
  ignored, and `--help` would be treated as a path, not help).
  Dependencies: `requirements.txt`
  (rawpy/numpy/pillow/tifffile, unpinned, same as run.bat) plus
  tkinter from the standard library. Tests: `test_core.py`,
  `test_groups.py`, `test_gui_logic.py` (synthetic scenes, synthetic
  NEF headers and headless GUI logic with a fake merge — not
  real-NEF evidence). 8 shots is the Nikon 4 cells twice
  (same resolution, averaged); legacy 0x88 diagonal groups are
  half measured, half interpolated — never describe either as
  equivalent to 16 shots. Unmarked 8s are the two-pass layout.
- This directory holds PC tools only (firmware generation, photo
  merging). The REMOTE Bluetooth clients -- band, PC client and
  fake camera -- live in `../clients/`; the camera-side package
  (daily advertising, auth allow, agreed-frame shutter trigger)
  is `../packages/remote/`. Authentication material and keys are
  not in the repository.
- Never add or commit caches, zips, firmware, or keys in this
  directory (`__pycache__/` from local runs is git-ignored).
