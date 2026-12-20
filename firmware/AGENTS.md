# firmware/ — Agent operating guide

Documentation only in version control. User-supplied Nikon material
may sit here locally: stock `Z_6_0380.bin`, the extracted Z6 C 3.80
EG `eg1620_038000.bi` (or the decrypted container it came from),
stock `Z_30_0120.bin` (or its byte-exact EG), and any other official
images or recovered table files the upstream EG route needs.
`.gitignore` excludes everything except the docs; recovered tables
are local material. Nikon copyright; not project work, not
under any project license: never tracked in this repository and
never published through public channels. The maintainer's own
local use, and private handover to the maintainer themself, are
not publication (see the scope note in the root AGENTS.md).

Rules:
- No decryption or key-recovery tool, and no key, for the Z6 EG
  exists in this repository; never add one, never record key values,
  never invent a source for the EG, and do not write an extraction
  tutorial here. The public route, named in README.md, is upstream
  WonderLantern/nikon-fw-key-tool (GPL-3.0, not bundled): the
  maintainer's actual combination was `Z_8_0312.bin`,
  `Z7_2_0170.bin`, `Z_6_0380.bin` and `Z_50_0260.bin`, decrypted
  locally, `eg` module taken from the tool's module directory; do
  not present untested alternative combinations as verified. The
  only in-tree Z6 container code is the host-builder
  (`tools/host-builder/build_host.py`) reading the `eg` module out
  of a container the user has already decrypted, with the EG
  hash-pinned -- it decrypts nothing. `loader/third_party/z30_container.py` decodes exactly one
  container (Z30 C 1.20, hash-guarded, input-derived mask, no key)
  to read 12 stock glyphs at build time; do not describe it as a
  general extractor and do not extend it to other models here.
- The three in-tree JSONs in `loader/third_party/` are the WL-Z30
  Noto outline table (OFL 1.1; 3064 records, 3020 taken), this
  project's own Noto supplement (currently 阱 alone), and 511
  known-zero offsets (MIT observations, no firmware bytes); the 12 stock Z30 glyph records are
  read at build time and must never be checked in. Do not copy
  firmware bytes, glyph records, icons or dumps into source, tests,
  fixtures or docs. Short stock-byte assertions at patch sites are
  the existing, accepted exception.
- Checks differ by entry point, and docs must not blur them: the
  loader build itself (`loader/src/build_loader.py`) checks the Z6
  EG by length (33,502,842 bytes) and per-site stock-byte assertions
  only, not SHA-256, while the host-builder verifies every stock
  input it is given -- Z6 container, Z6 EG or decrypted container,
  Z30 container -- by size and SHA-256 before building. The Z30
  input is hash-guarded on both paths (container or byte-exact EG).
  Keep the SHA-256 table in README.md accurate if inputs ever
  change, and tell users building through the loader directly to
  verify the EG hash themselves.
- Do not delete or move a user's local firmware copies; excluding
  them from tracking is the whole mechanism.

Files, hashes, thresholds, build commands and failure messages:
README.md.
