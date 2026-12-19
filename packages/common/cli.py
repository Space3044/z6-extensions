"""Command-line plumbing shared by the package builders.

Inputs, none of them bundled in this repository:

- the loader build's ``loader-manifest.json`` (host addresses;
  the sole authority for them), from ``--loader-manifest``,
  ``$Z6_LOADER_MANIFEST``, ``$Z6_BUILD_DIR/loader-manifest.json``
  or ``../../loader/build/loader-manifest.json``;
- the resident fingerprint to stamp into the headers, from
  ``--resident``, else ``--release-manifest``, else a
  ``release-manifest.json`` next to the loader manifest (the
  normal release case: the font tail changes the resident, so
  the loader manifest's base resident is *not* the release
  one), else the loader manifest itself (test copies against a
  bare ``loader-eg.bin``);
- the user's stock Z6 C 3.80 EG for the glyph checks
  (``--stock-eg`` / ``$Z6_STOCK_EG``).

Arguments are parsed before any package module is imported,
because the glyph checks run at import time.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

COMMON_DIR = Path(__file__).resolve().parent
PACKAGES_DIR = COMMON_DIR.parent
KINDS = ("slow", "sound", "grid", "joy", "pixel", "af", "remote",
         "lamp", "demo")


def _manifest_path(explicit):
    candidates = [explicit, os.environ.get("Z6_LOADER_MANIFEST")]
    if os.environ.get("Z6_BUILD_DIR"):
        candidates.append(str(Path(os.environ["Z6_BUILD_DIR"])
                              / "loader-manifest.json"))
    candidates.append(str(PACKAGES_DIR.parent / "loader" / "build"
                          / "loader-manifest.json"))
    for c in candidates:
        if c and Path(c).exists():
            return Path(c)
    raise SystemExit(
        "loader-manifest.json not found: build the loader first "
        "(loader/src/build_release.py) or pass "
        "--loader-manifest PATH / set Z6_BUILD_DIR")


def _resident(args, manifest_path, manifest):
    if args.resident is not None:
        return int(args.resident, 0), "--resident"
    release = (Path(args.release_manifest)
               if args.release_manifest
               else manifest_path.parent / "release-manifest.json")
    if release.exists():
        data = json.loads(release.read_text())
        value = data["resident_id"]
        return (int(value, 0) if isinstance(value, str) else value,
                str(release))
    return manifest["resident_id"], "loader manifest (base)"


def load_package(kind):
    """Import packages/<kind>/<kind>_pkg.py by path, so the nine
    directories need no package boilerplate and cannot shadow
    each other."""
    path = PACKAGES_DIR / kind / f"{kind}_pkg.py"
    spec = importlib.util.spec_from_file_location(f"{kind}_pkg", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main(kinds=KINDS, argv=None):
    ap = argparse.ArgumentParser(
        description="Build Z6 feature packages (*.PATCH).")
    ap.add_argument("--stock-eg",
                    help="stock Z6 C 3.80 EG (or $Z6_STOCK_EG)")
    ap.add_argument("--loader-manifest",
                    help="loader build's loader-manifest.json")
    ap.add_argument("--release-manifest",
                    help="release-manifest.json to take the "
                         "resident fingerprint from")
    ap.add_argument("--resident",
                    help="resident fingerprint override, e.g. "
                         "0x2e2dacdf (default: release manifest "
                         "next to the loader manifest, else the "
                         "loader manifest's base resident)")
    ap.add_argument("--out-dir", default=str(PACKAGES_DIR / "build"),
                    help="output directory (default packages/build)")
    ap.add_argument("--badcrc", action="store_true",
                    help="also write <NAME>-badcrc.PATCH test "
                         "fixtures (one body byte flipped)")
    if len(kinds) > 1:
        ap.add_argument("packages", nargs="*",
                        metavar="PACKAGE",
                        help="subset to build (default: all nine)")
    args = ap.parse_args(argv)
    if args.stock_eg:
        os.environ["Z6_STOCK_EG"] = args.stock_eg
    manifest_path = _manifest_path(args.loader_manifest)
    manifest = json.loads(manifest_path.read_text())
    resident, source = _resident(args, manifest_path, manifest)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    selected = getattr(args, "packages", None) or list(kinds)
    unknown = [k for k in selected if k not in KINDS]
    if unknown:
        ap.error(f"unknown package(s) {unknown}; "
                 f"choose from {list(KINDS)}")
    print(f"loader manifest {manifest_path}")
    print(f"resident {resident:#010x} (from {source})")
    for kind in selected:
        module = load_package(kind)
        data, tail = module.pack_package(manifest, resident)
        name = module.CONFIG["file"]
        (out / name).write_bytes(data)
        print(f"{name}: {len(data)}B tail {len(tail)}B "
              f"sha256 {hashlib.sha256(data).hexdigest()}")
        if args.badcrc:
            bad = bytearray(data)
            bad[40] ^= 0xFF
            (out / f"{name[:-len('.PATCH')]}-badcrc.PATCH"
             ).write_bytes(bytes(bad))
    return out
