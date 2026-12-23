# releases/ — Agent operating guide

The record of batches, not the binaries. Modified firmware
(EG162080.BIN) and *.PATCH packages are excluded by .gitignore and
rebuilt locally from source plus user-supplied firmware
(../firmware/README.md); loader-manifest.json is excluded because
the builder embeds an absolute local path in it. The repository is
public and pull requests are welcome; .gitignore here states what a
commit must exclude, and an agent still does not commit, push or
publish anything without maintainer approval for the specific
change. Kept here as record: README.md (current batch, flashing,
risk), this file, .gitignore, release-f2108f45/ (public
baseline), release-d5c35687/,
release-64bbcea1/ and release-8c77cba8/
(current, each with its own README.md; binaries and
loader-manifest.json may exist locally and stay excluded), and
HISTORY.md. release-f2108f45 is the public baseline: batches
before it have no directory in the repository and remain only as
entries in the history list, while batches published after the
baseline keep their directories here. Flash only the current batch;
a superseded batch is not a rollback offer; recovery is stock.

Current batch: release-8c77cba8 (2026-12-21, resident
0x237d3fd2, release-8c77cba8/; EG162080.BIN 34,815,510 bytes,
SHA-256 8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c).
Boot wait: no fixed delay, 100 ms polling
up to 131 checks, first 50 requiring the stock UI gate
(0xC181F930) plus card ready, from check 51 (nominal 5.0 s) card
only, to a nominal 13.0 s; WL.LOG first line `LOADER S=NN` is the
check count in hex, nominal wait (N-1) x 100 ms from the callback.
Hooks: 70 + 28 data differences. Daily card packages (eight):
SLOW v8, SOUND v9, GRID v5, JOY v3, PIXEL v57, AF v25, REMOTE v11,
LAMP v1. DEMO v4 is additionally kept as source only.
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
task; PIXEL v57 (package-only update, same resident, batch
composition and SHA256SUMS follow v57) unifies cancel (half
press ignored before the first full press), skips DCIM names
holding + , ; = [ ] (legal FAT short-name characters the stock
FAT path validator refuses), shoots 8 as Nikon's layout (the
4 whole-pixel cells twice, mode 2; the diagonal 8 calibration
table is dropped on load and 8 must be recalibrated, 4/16/32
tables unaffected), marks all four counts in Nikon modes, and
for 8/32 appends a tag-700-free IFD0 copy after the marker is
committed, switching the TIFF header only after readback
(NX Studio looks the model up in an XMP noise table without
the Z6; RAW/EXIF/marker unmoved, stock IFD0 and XMP left
unreferenced, so in-camera crop marks do not apply to 8/32;
any failure restores every switched header, group marked on
the stock directory). No card log. NX Studio output is NEFX,
which Lightroom Classic does not accept for the Z6: export
16-bit TIFF from NX Studio first; the PC tool writes TIFF
directly. The card scan accepts .PATCH and the FAT 8.3 short
name .PAT and opens the enumerated name (stock FILESVC
delivers only short names on FAT and rejects long-name paths
there), so FAT32 and exFAT cards take the same path; identity
is META plus validation, never the filename, WL.LOG prints
short names on FAT32, and the S=02 line carries the stock
scan error verbatim or the enumerated/reject counts.
Supported card filesystems are FAT32 and exFAT (the Z6 formats
32 GB and below as FAT32, larger as exFAT); FAT12/16 are not
supported. Functional limit: the FAT32 short-name path is
implemented but has not been verified on a real camera; exFAT is
the path in daily use, and a loading failure on a FAT32 card is
rechecked on exFAT first. Configs, the calibration table and
the log are 8.3 already and move between cards unchanged; shutter WAVs must be
exactly SHUTTER\1..5.WAV on either filesystem; the hard-coded
WL.PATCH malloc-failure fallback is exFAT-only and no release
contains that file. AF v25 carries wide-area detection for wide
(S) and (L) under one switch: sixteen photo-only firmware sites
(H cave host, photo/video only -- the area criteria live in the
AF package) feed the stock subject engine into the wide areas,
following stock a4, in-box subjects only, default OFF and
persisted; focus follows the in-box subject (the stock area
gates -- PDAF window route, descriptor subject block, engine
mode word -- restored to the subject path only for a qualified
in-box subject, per-area stock parameters, mode word restored
before the result message; no qualified subject = stock
wide-area focus, no hysteresis); video is stock, switch off or
package absent replays stock at every site.
Auto capture accepts auto-area or detection-on wide (S)/(L)
(in-box only), with the area box itself as the target area
(AF-S/AF-L). The
release AF package carries no probe and writes no card log.
The live-view grey-frame access moved from the firmware G
cave into the AF package (same ABI, validation chain and
motion parameters; stock when the package is absent or
disarmed; no firmware lv API). Apart from PIXEL and AF, the packages
are unchanged apart from the batch stamp.
NN varies by body, card and boot and guarantees no particular
wait; loading is not function acceptance, and first use tests one
package at a time. Never present loading, simulator output or an
unobserved path as function verification.

Defective, abandoned and intermediate batches are never flashed:
545b3044 freezes when extended exposure is switched on; 80f670c0
(abandoned HUD attempt) and 1be67889 (abandoned card-free DCIM
scheme, never flashed) are abandoned; f152286a, b6646ea0,
5d6a6835 and 9a47092c are intermediate test batches that were
never published as releases, as is the same-firmware lamp
intermediate package combination (no record directory of its
own). Superseded published batches (64a6374b, f2108f45,
d5c35687, 64bbcea1) are records only and are not flashed either;
only the current batch is flashed.
Never mix batches: firmware and packages are one set; on failure
remove the tested package and restart, then boot cardless, then
flash stock Z_6_0380.bin. Before flashing the current batch over 545b3044,
delete Z6\SLOW.CFG from the card.

The current SHA256SUMS has 14 lines (firmware, the eight daily
packages, the DEMO source-build checksum, OFL text,
loader-manifest.json, release-manifest.json, README.md).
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
  re-stamp old builds; the defective, abandoned, intermediate and
  superseded batches listed above are never flashed.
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
