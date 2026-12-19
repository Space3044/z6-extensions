#!/usr/bin/env python3
"""META section (type=5, REQUIRED) shared by all Z6 patch packages.

Payload: pkg_id u32, version u32, flags u32 (bit0 = dependencies
required), n_deps u32, n_res u32, name char[16], deps u32[n_deps],
res[n_res] each {kind u32, lo u32, hi u32} inclusive ranges.
Resource kinds: 1 page, 2 dynamic slot (exclusive), 3 control ID,
4 summary-slot overwriter (RETIRED 2026-12-13: packages use
summary_fn, result discarded since 2026-12-15; enum kept for old
META compatibility), 5 edit address range.  The menu host
pre-registers page 0 / slots 277-299 / IDs 0x2400-0x240b (pkg
HOST), so retired
MENU/WL/level2 packages declaring those resources are rejected
S=12; register-API packages (SLOW/DEMO) declare no resources.
Loader (build_loader.py meta_check) rejects duplicate pkg_id
(S=10), missing dependency (S=11), same-kind resource overlap
with an already-loaded package (S=12), malformed META (S=15),
all before any write. Legacy packages without META load with
pkg_id 0 and are not registered. Old loaders reject REQUIRED
META with S=0d (fail-closed).
"""
import struct

PKG_MENU = 0x4D454E55   # 'MENU'
PKG_SLOW = 0x534C4F57   # 'SLOW'
PKG_WL3 = 0x574C3300    # 'WL3' combined menu+slow (legacy single pack)
PKG_SAMP = 0x53414D50   # 'SAMP' prototype sample
PKG_L2 = 0x4C563200     # 'LV2' level-2 demo
PKG_DEMO = 0x44454D4F   # 'DEMO' menu text-edit demo
PKG_DEM2 = 0x44454D32   # 'DEM2' menu-host demo row (DEMO.PATCH)
PKG_HOST = 0x484F5354   # 'HOST' loader menu host (pre-registered)
PKG_SOUN = 0x534F554E   # 'SOUN' shutter sound row (SOUND.PATCH)
PKG_GRID = 0x47524944   # 'GRID' aspect frame + guide lines (GRID.PATCH)
PKG_JOY1 = 0x4A4F5931   # 'JOY1' sub-selector menu/playback nav (JOY.PATCH)
PKG_PIX1 = 0x50495831   # 'PIX1' pixel-shift telemetry probe (PIXEL.PATCH)
PKG_HUD1 = 0x48554431   # 'HUD1' main-screen scene probe (HUD.PATCH)
PKG_LAMP = 0x4C414D50   # 'LAMP' memory-card access lamp (LAMP.PATCH)

RES_PAGE, RES_SLOT, RES_ID, RES_SUMMARY, RES_EDIT = 1, 2, 3, 4, 5

# Retired-package resource declarations (kept so repacked old
# MENU/WL/level2 packages hit the host pre-registration, S=12).
MENU_RES = [(RES_PAGE, 0, 0), (RES_SLOT, 291, 298), (RES_ID, 0x2400, 0x2404)]
SLOW_RES = [(RES_SLOT, 288, 289), (RES_ID, 0x2405, 0x2405),
            (RES_SUMMARY, 299, 299)]
WL3_RES = [(RES_PAGE, 0, 0), (RES_SLOT, 288, 289), (RES_SLOT, 291, 298),
           (RES_ID, 0x2400, 0x2405), (RES_SUMMARY, 299, 299)]
L2_RES = [(RES_SLOT, 298, 299), (RES_ID, 0x2400, 0x2400)]


def meta_payload(pkg_id, version, name, deps=(), res=(), flags=1):
    assert pkg_id and len(deps) <= 8 and len(res) <= 8
    raw_name = name.encode()[:15]
    payload = struct.pack("<IIIII", pkg_id, version, flags,
                          len(deps), len(res))
    payload += raw_name.ljust(16, b"\0")
    payload += b"".join(struct.pack("<I", d) for d in deps)
    payload += b"".join(struct.pack("<III", *r) for r in res)
    return payload


def meta_section(pkg_id, version, name, deps=(), res=(), flags=1):
    payload = meta_payload(pkg_id, version, name, deps, res, flags)
    pad = (-len(payload)) % 4
    return struct.pack("<HHI", 5, 1, len(payload) + pad) + \
        payload + b"\0" * pad
