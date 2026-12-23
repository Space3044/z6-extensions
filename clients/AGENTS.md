# clients/ — Agent operating guide

Bluetooth clients for the camera-side REMOTE package
(`../packages/remote/`: daily advertising, stock-authentication
allow, agreed-frame shutter queue). Clients connect and
authenticate, send the shutter frame, and push location and time
over the stock characteristics; every non-agreed frame is handled
by stock camera logic. The camera accepts one connection at a
time, so only one client is in use at once. Human guide:
[README.md](README.md). The nearest directory `AGENTS.md` wins on
detail; where any doc conflicts with code, code wins.

| Path | What | Read first |
| --- | --- | --- |
| `band/` | Z6CAM v6 for the Xiaomi Band 8 Pro (m67), firmware v1.6.113 only: shutter, background location, time with time zone; merged watchface (米环融合包) only as the current form, loading one native module on an explicit tap only; the standalone watchface is historical, still buildable from source | `band/AGENTS.md` (load gate, fuse/LOCKED, assertions, slot margin) |
| `pc/` | Windows PC client (tkinter + bleak: scan, connect + authenticate, shutter single/burst, test location, time-sync test) and fake camera (WinRT GATT peripheral that logs and decodes what a client sends), sharing one protocol implementation | `pc/AGENTS.md` (one protocol implementation, pinned bleak, log rules) |

## Hard rules

- **Authentication material never enters the repository.** The
  material files and the local device value are supplied or
  generated locally; docs state filename, size and local
  placement only — never how to obtain them, their contents,
  hashes of contents, or derived tables. The same applies to
  keys, stock Xiaomi watchface/font/firmware, the third-party
  original, fonts, every built package or other product, logs,
  captures and coordinates. A real built band package contains
  the builder's material in plaintext-equivalent form: own band
  only: never commit it, publish it, or attach it in public
  channels; privately handing the builder their own package is
  ordinary handover, not distribution. Each
  directory's `.gitignore` encodes this; do not weaken one to
  add a file.
- **The agreed shutter frame is a public constant**, not a
  credential; while the camera advertises, anything completing
  stock authentication can trigger the shutter. Say so wherever
  client or REMOTE use is described, with "turn the remote
  shutter OFF when not in use". The frame is sent only with
  REMOTE present and ON — otherwise it reaches stock time
  handling and can move the camera clock.
- **Nothing secret or personal in logs, reports or issues:**
  material bytes, authentication frames, the local device
  value, serial numbers and coordinates never appear. The fake
  camera's log contains real coordinates by design; never
  commit or quote a real log.
- **Scope is settled:** shutter, location, time with time zone.
  No B mode, no interval timer, no camera parameter control, no
  extra anti-trigger code, no dual-connection support. Dropped
  items stay dropped unless the maintainer reopens them.
- **Host, protocol and simulator tests are not device
  verification.** They prove logic only, never real Bluetooth,
  GNSS, power, touch or camera behaviour; keep proven /
  inferred / untested separate in reports. Judgement on device
  is by behaviour (photos produced, EXIF, clock), never by a
  write response alone. Current docs carry no acceptance
  ledger: state the function, its use and its limits.
- **Tests run without real material** (synthetic fixtures only
  in the tree); a test must never require, embed or print real
  material. Never ask for local inputs to be committed or
  pasted.
- Own code and documentation here are MIT (root `LICENSE`);
  local inputs are not in the repository and not under MIT, and
  the third-party original's licence is not established — only
  own addon/build code ships, with its dangerous functions
  named in user-facing text.
- Docs: formal written Chinese READMEs for humans (plain
  language first, then terms), English `AGENTS.md` for agents;
  each directory only its own topic; current state only, no
  evolution narrative, no verification ledger, no pointers to
  archives.
