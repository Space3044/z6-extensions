# clients/pc — Agent operating guide

Two Windows PC tools for the camera-side REMOTE package
(`../../packages/`, remote shutter): a Bluetooth client
(`bluetooth-remote/`, tkinter + bleak) and a fake camera (`fake-camera/`,
WinRT GATT peripheral) that logs and decodes what a client sends.
Human guide: [README.md](README.md). Where any doc conflicts with
code, code wins; fix the doc.

## Layout

| Path | What |
| --- | --- |
| `nikon_proto.py` | The single shared protocol implementation, stdlib only: LsSec four-frame authentication (Blowfish CBC-MAC over a pre-expanded table), the project's fixed shutter frame, location and time frames, material loading, local device-id generation |
| `test_proto.py` | Protocol self-test; synthetic material by default, one extra real-material round only when both files are present, otherwise an explicit SKIP line |
| `bluetooth-remote/z6_bluetooth_remote.py` | GUI client: scan, connect + authenticate, shutter frame (single / burst of 3), test location, time-sync test. tkinter main thread, asyncio/bleak on a worker thread |
| `bluetooth-remote/run.bat` | Launcher; first run installs `../requirements.txt` |
| `fake-camera/fake_z6.py` | WinRT `GattServiceProvider` advertising DE00; `--serial`, `--att-error-2006`; appends `fake-z6.log` |
| `fake-camera/fake_proto.py` | Pure protocol side of the fake camera: server authentication reusing `nikon_proto`, frame decoders. No Bluetooth |
| `fake-camera/test_fake.py` | Synthetic-material test of the fake-camera protocol layer |
| `fake-camera/run.bat` | Launcher; first run installs `../requirements.txt` |
| `local/` | Local-only inputs, ignored in full (create it if absent) |
| `requirements.txt` | `bleak==3.1.0` — the client is written against that API; on Windows it also brings the winrt packages |
| `.gitignore` | Excludes `local/` (authentication material, device id), `*.bin`, logs, ZIPs and caches; do not weaken |

## Hard rules

- **Authentication material never enters the repository.**
  `local/mac_ctx.bin` (4168 bytes) and `local/table8.bin`
  (64 bytes) are supplied locally by the user. Docs state name,
  size and placement only — never how to obtain them, and never
  their contents, hashes of contents, or derived tables. The
  same applies to `local/y.bin` (8-byte local device id,
  generated on first run), `*.bin` generally, logs and ZIPs;
  `.gitignore` covers all of these, and no change may weaken it.
- **One protocol implementation.** Both tools import
  `nikon_proto.py` from this directory (path bootstrap relative
  to `__file__`). Never copy it into a tool directory or fork a
  second MAC/frame implementation; the fake camera's server side
  deliberately reuses the client's loaded tables.
- **Nothing secret in logs or exceptions.** Material bytes,
  nonces and authentication frames never appear in log lines,
  error messages or test output — stage, length and index only.
  The fake camera does decode location frames, so its log
  contains real coordinates; keep the warning in the tool and
  the README, and never commit or quote a real log.
- **The shutter frame is a public constant, not a key.** Keep
  that stated plainly, with "turn the remote shutter OFF when
  not in use". The client must keep its confirmation dialog:
  sent while REMOTE is absent or OFF, the frame reaches stock
  time handling and can set the camera clock to 2100.
- **Material errors are complete and early.** Missing or
  wrong-size files are reported together, by name and expected
  size, before any Bluetooth connection (the camera's ~60 s
  authentication timer starts at connect). `y.bin` is generated
  only after the material checks pass.
- **Tests run without real material.** Synthetic fixtures only
  in the tree: the synthetic-key expanded table in
  `test_proto.py` and deterministic pseudo-random tables in
  `test_fake.py`, both written to temporary directories. A test
  must never require, embed or print real material; the optional
  real-material round in `test_proto.py` skips loudly when the
  files are absent.
- **bleak stays pinned** until the client is re-checked against
  a newer API. The signatures relied on are listed in the
  `z6_bluetooth_remote.py` module docstring.
- Windows is the only Bluetooth platform here: the client needs
  a BLE central, the fake camera a peripheral-capable adapter
  and WinRT. Protocol layers (`nikon_proto.py`, `fake_proto.py`)
  stay platform-independent and testable anywhere. Do not claim
  protocol tests prove Windows Bluetooth behaviour.

## Commands

```sh
python3 test_proto.py             # protocol, synthetic (+ real if present)
python3 fake-camera/test_fake.py  # fake-camera protocol layer, synthetic
python3 -m py_compile nikon_proto.py test_proto.py \
    bluetooth-remote/z6_bluetooth_remote.py fake-camera/fake_z6.py \
    fake-camera/fake_proto.py fake-camera/test_fake.py
```

On Windows: `bluetooth-remote\run.bat` (no arguments; it does not
pass any through) and `fake-camera\run.bat` (arguments pass through
to `fake_z6.py`, e.g. `run.bat --serial 12345678`).

## Pitfalls

- The camera accepts one connection; SnapBridge holding it is
  the usual "not found". Daily advertising may carry only
  manufacturer data, so Nikon detection accepts DE00, a `Z_`
  name, or company id 0x0399 — do not narrow it to DE00.
- A 2006 write may return an ATT error even when the frame was
  delivered. Judgement is by camera behaviour (photo taken,
  EXIF, clock), never by the write response alone; keep the log
  wording that says so.
- `parse_stage4` returns False on a malformed frame without
  advancing state; the GUI currently treats the first stage-4
  indicate as final. Change that only deliberately.
- Time frames: the camera reads the fields as UTC plus the
  trailing timezone. `local` mode exists for comparison tests
  only. The GUI offers whole-hour offsets -12..+14; offsets
  outside the camera's own table may be ignored. Generation is
  refused outside 2025-2035 by design.
- The fake camera advertises under the PC's name, omits 200b by
  default (a remembered-serial client would refuse a fake
  serial), and accepts any device id — a band's id differing
  from the local `y.bin` is normal and the log says so.
- Batch files keep CRLF line endings and quoted `%~dp0` paths;
  paths with spaces or non-ASCII characters must keep working.
