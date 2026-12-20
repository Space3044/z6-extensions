# releases/ — Agent operating guide

The record of batches, not the binaries. Modified firmware
(EG162080.BIN) and *.PATCH packages are excluded by .gitignore and
rebuilt locally from source plus user-supplied firmware
(../firmware/README.md); loader-manifest.json is excluded because
the builder embeds an absolute local path in it. The repository is not
git-initialised; .gitignore here states what a future commit must
exclude, and nothing is committed, pushed or published without
maintainer approval. Kept here as record: README.md (current
batch, flashing, risk), this file, .gitignore, release-f2108f45/ (public baseline) and release-d5c35687/
(current, each with its own README.md; binaries and
loader-manifest.json may exist locally and stay excluded), and
HISTORY.md. release-f2108f45 is the public baseline: batches
before it have no directory in the repository and remain only as
entries in the history list, while batches published after the
baseline keep their directories here. Flash only the current batch;
a superseded batch is not a rollback offer; recovery is stock.

Current batch: release-d5c35687 (2026-12-20, resident
0xdab468f7, release-d5c35687/; EG162080.BIN 34,815,510 bytes,
SHA-256 d5c35687063462290811b6dd11a43f1af91b0fd12f5b5192ded77bf53c2b0548).
**Untested on camera.** Boot wait: no fixed delay, 100 ms polling
up to 131 checks, first 50 requiring the stock UI gate
(0xC181F930) plus card ready, from check 51 (nominal 5.0 s) card
only, to a nominal 13.0 s; WL.LOG first line `LOADER S=NN` is the
check count in hex, nominal wait (N-1) x 100 ms from the callback.
Hooks: 54 + 28 data differences. Packages: SLOW v8, SOUND v9,
GRID v5, JOY v3, PIXEL v54, AF v16, REMOTE v11, LAMP v1, DEMO v4.
DEMO is source-only developer material: never include it in a
release or finished-user bundle, and do not instruct daily users
to put it on the card; its batch checksum is only for verifying a
local developer build. GRID v5's crop mark is generation-time:
the firmware wrap on the stock crd writer's closing append calls
the package xmp_fn, which guards everything fail-closed and
appends the 372-byte Adobe crs crop from the capture record's
CropArea rectangle -- NEF only, JPEG unmarked, no task or file
rewrite, bursts and immediate power-off keep it. grid_set is
INIT-usable via toplcd tl_block. SOUND v9 adds the interval mute
task; PIXEL v54 unifies cancel (half press ignored before the
first full press). Six packages differ from the baseline only in
the header resident word. Extreme IPTC packets and in-camera
rating/processing of marked files are real-camera test items.
NN varies by body, card and boot and guarantees no particular
wait; loading is not function acceptance, and first use tests one
package at a time. Never present loading, simulator output or an
unobserved path as function verification.

Defective and intermediate batches are never flashed: 545b3044
freezes when extended exposure is switched on; f152286a and the
same-firmware lamp intermediate package combination (no record
directory of its own) are intermediate and are not used either.
Never mix batches: firmware and packages are one set; on failure
remove the tested package and restart, then boot cardless, then
flash stock Z_6_0380.bin. Before flashing the current batch over 545b3044,
delete Z6\SLOW.CFG from the card.

The current SHA256SUMS has 14 lines (firmware, nine packages,
OFL text, loader-manifest.json, release-manifest.json, README.md).
The loader-manifest.json line records the original build only --
it contains a local path and will not hash-match elsewhere -- and
the README.md line is a record file, not a build product. Every
other line must match a clean rebuild (byte-identity of the four
C-core packages GRID/PIXEL/AF/REMOTE requires clang 23.1.8;
another clang may legitimately change only those four). Any unexplained mismatch must be investigated, not
absorbed by editing the sums.

Rules:
- Firmware batches are named only `release-<hash>`: the first eight
  lowercase hex digits of that batch's EG162080.BIN SHA-256, with
  the record directory bearing the same name. No feature words,
  dates or other descriptors in the name; composition belongs in
  the documents. A package-only update under the same resident
  (firmware unchanged) is not a new firmware release and gets no
  duplicate directory: merge it into its batch record, whose
  composition and `SHA256SUMS` then reflect the latest packages.
  Only a separate archival or intermediate update not merged into
  its batch, if any, is named by date and purpose, stating the
  firmware batch and resident it belongs to; it must not use the
  firmware-batch form.
- release-f2108f45 is the public baseline. Pre-baseline batches
  remain only as HISTORY.md entries; the baseline and every batch
  published after it keep their directories in releases/ and are
  not removed when superseded.
- Never track, upload or redistribute release binaries; never
  regenerate SHA256SUMS to match an unexplained build.
- Same batch only: firmware and packages share the resident
  fingerprint (S=05 is the loader rejecting a mismatch). Never
  re-stamp old builds; 545b3044 is known-defective and f152286a
  intermediate -- neither is ever flashed.
- Risk statements must state the risk plainly: not Nikon-certified, flashing can
  brick the camera, no zero-risk claims, simulator/Unicorn is not
  camera verification. The only recovery is flashing stock
  Z_6_0380.bin; if the camera cannot reach the update flow this
  project has no recovery. Never present any unverified package
  as a safety net.
- Evidence discipline governs change and batch reports, not these
  current docs: reports keep proven / inferred / untested separate,
  with dates and what was actually observed. Current docs carry no
  verification ledger and no history pointers, and removing a ledger
  never upgrades a claim.
- 60-minute video and card-free DCIM access are not features and
  are never presented as such. That is not the in-camera DCIM scan
  GRID's crop mark and PIXEL's marking perform on the card, which
  are current behaviour.
