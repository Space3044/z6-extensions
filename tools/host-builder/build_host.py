#!/usr/bin/env python3
"""Build the flashable Z6 host firmware from user-supplied stock files.

This is the entry point for users who only want to use the project,
not develop it.  It contains no Nikon firmware, no decryption code
and no keys, and it downloads nothing:

  1. Optionally verify the user's stock ``Z_6_0380.bin`` by size and
     SHA-256 (this file is also the recovery path; keep it).
  2. Take the stock Z6 C 3.80 EG either directly (``--stock-eg``)
     or from an already-decrypted stock container
     (``--decrypted-container``, the plaintext ``.dec`` produced by
     the upstream WonderLantern nikon-fw-key-tool; only the public
     module directory is parsed here, and every module CRC plus the
     EG SHA-256 must check out).
  3. Run the repository's own ``loader/src/build_release.py`` with
     the user's stock ``Z_30_0120.bin`` for the twelve font glyphs
     the Z6 stock font lacks.
  4. Verify the product against the pinned current batch, lay out a
     card-ready directory (``EG162080.BIN`` at the root, optional
     same-batch ``*.PATCH`` under ``Z6/``), and write ``SHA256SUMS``
     and ``BUILD-REPORT.json``.

``EG162080.BIN`` is itself the file the camera's normal firmware
upgrade flow accepts; there is no container-repacking step.  The
output is a modified stock firmware for the user's own camera and
must not be redistributed.

What this tool deliberately does not do: turn the encrypted stock
``Z_6_0380.bin`` into an EG.  That extraction is not in this
repository.  The public upstream route is WonderLantern's
nikon-fw-key-tool (GPL-3.0, not bundled here), which recovers the
container tables from the user's own firmware images and writes the
plaintext container this tool accepts.  See README.md.
"""
import argparse
import binascii
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD_RELEASE = REPO / "loader" / "src" / "build_release.py"

# Stock inputs: Nikon Z6 C 3.80 / Z30 C 1.20 only.  Addresses in the
# loader are hard-coded for C 3.80 with stock-byte assertions, so a
# different version must fail here rather than build something odd.
STOCK = {
    "z6_container": {
        "name": "Z_6_0380.bin", "size": 34923366,
        "sha256": "ff978ffdf77c58c0b861a06e16d432d5886969f3cdd05d62f6c8e82e8a4cea54"},
    "z6_eg": {
        "name": "eg1620_038000.bi", "size": 33502842,
        "sha256": "1e6348d58750e67372d0a8e363932c57ee9c04d0eb8f62803bcd19812df0d25c"},
    "z30_container": {
        "name": "Z_30_0120.bin", "size": 34496798,
        "sha256": "1a5449ef505f1f347ed4e066a6a3f588ea542240680e83f4ebcae3b16da3434a"},
}

# Pinned current batch.  Update this block in the same change that
# cuts a new batch.  The pin is a byte-identity check on the
# product: EG size, SHA-256 and resident_id must all match exactly
# (and the extended font must be present) before the result may be
# described as the pinned batch; the check itself exercises no
# camera function.  A mismatch means the sources and this pin have
# drifted apart: the build stops without writing the output
# directory, unless --allow-unpinned (or --no-font) was given, in
# which case BUILD-REPORT.json records matches_pinned_batch false.
BATCH = {
    "name": "release-f2108f45",
    "eg_file": "EG162080.BIN",
    "eg_size": 34815510,
    "eg_sha256": "f2108f45dc0a115042ef3cef0976567adfa480ed8a83be6e0ba78886dd33631c",
    "resident_id": 0xDFF4CEC7,
}
EG_MODULE = b"eg1620_038000.bi"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def check_stock(kind, path, data=None):
    want = STOCK[kind]
    data = Path(path).read_bytes() if data is None else data
    got = sha256(data)
    if len(data) != want["size"] or got != want["sha256"]:
        raise SystemExit(
            f"{path}: not the stock {want['name']} this project "
            f"supports (size {len(data)}, sha256 {got}; expected "
            f"size {want['size']}, sha256 {want['sha256']}). "
            "Only Nikon Z6 C 3.80 / Z30 C 1.20 are supported.")
    return data


def eg_from_decrypted_container(path):
    """EG module bytes from a plaintext stock container.

    Layout (upstream nikon-fw-key-tool README): 32-byte header, then
    a body starting with 32 ASCII spaces, BE32 module count, BE32
    directory size, 8 zero bytes, then count x (16-byte name, BE32
    offset, BE32 length, 8 zero bytes).  Modules chain without gaps
    and each ends with a big-endian CRC-16 (residue zero); the body
    ends with a 16-byte trailer.  Everything is checked, and the EG
    must still match the pinned stock hash, so a decrypted container
    of another version or model is rejected.
    """
    data = Path(path).read_bytes()
    if len(data) != STOCK["z6_container"]["size"]:
        raise SystemExit(
            f"{path}: size {len(data)} is not a decrypted stock "
            f"Z_6_0380.bin ({STOCK['z6_container']['size']} bytes)")
    body = data[32:]
    if body[:32] != b" " * 32:
        raise SystemExit(f"{path}: no plaintext container label; "
                         "is this the encrypted .bin rather than "
                         "the decrypted .dec?")
    count, dir_size = struct.unpack_from(">2I", body, 32)
    if dir_size != 48 + 32 * count or body[40:48] != bytes(8):
        raise SystemExit(f"{path}: unexpected module directory")
    cursor, eg = dir_size, None
    for index in range(count):
        raw, start, size, r0, r1 = struct.unpack_from(
            ">16s4I", body, 48 + index * 32)
        name = raw.rstrip(b"\0")
        if r0 or r1 or start != cursor or size < 2 \
                or start + size > len(body) - 16:
            raise SystemExit(f"{path}: unexpected module bounds "
                             f"for {name!r}")
        module = body[start:start + size]
        if binascii.crc_hqx(module, 0):
            raise SystemExit(f"{path}: module CRC mismatch "
                             f"for {name!r}")
        if name == EG_MODULE:
            eg = module
        cursor += size
    if cursor != len(body) - 16 or eg is None:
        raise SystemExit(f"{path}: incomplete body or no "
                         f"{EG_MODULE.decode()} module")
    if body[-14:] != bytes(14) or binascii.crc_hqx(body[:-16], 0) \
            != int.from_bytes(body[-16:-14], "big"):
        raise SystemExit(f"{path}: container CRC mismatch")
    return check_stock("z6_eg", path, eg)


def check_patch(path, resident):
    """Same-batch check for a card package: header and body CRC."""
    data = Path(path).read_bytes()
    if len(data) < 24:
        raise SystemExit(f"{path}: too short for a package header")
    magic, fmt, res, _link, body_len, crc = struct.unpack_from(
        "<4sIIIII", data, 0)
    if magic != b"Z6LP" or fmt != 1:
        raise SystemExit(f"{path}: not a Z6 loader package")
    if body_len != len(data) - 24 \
            or binascii.crc32(data[24:]) & 0xFFFFFFFF != crc:
        raise SystemExit(f"{path}: package body CRC mismatch "
                         "(damaged download?)")
    if res != resident:
        raise SystemExit(
            f"{path}: package resident {res:#010x} does not match "
            f"the firmware just built ({resident:#010x}); firmware "
            "and packages must come from the same batch, and the "
            "camera would reject this package (S=05).")
    return data


def check_dependencies():
    missing = []
    for module, package in (("keystone", "keystone-engine==0.9.2"),
                            ("capstone", "capstone==5.0.9")):
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        raise SystemExit(
            "missing Python packages: " + " ".join(missing) +
            "\nInstall them with:\n  "
            f"{sys.executable} -m pip install " + " ".join(missing) +
            "\n(unicorn is tests-only and is not needed here.)")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Build EG162080.BIN from your own stock "
                    "Nikon Z6 C 3.80 files. See README.md.")
    ap.add_argument("--z6-firmware",
                    help="stock Z_6_0380.bin; verified by SHA-256 "
                         "and kept as your recovery file "
                         "(recommended, not a build input)")
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--stock-eg",
                        help="stock eg1620_038000.bi extracted "
                             "from your own Z_6_0380.bin")
    source.add_argument("--decrypted-container",
                        help="plaintext .dec of your own "
                             "Z_6_0380.bin (upstream "
                             "nikon-fw-key-tool output)")
    ap.add_argument("--z30-firmware",
                    help="stock Z_30_0120.bin, for the twelve "
                         "Simplified-Chinese glyphs the Z6 stock "
                         "font lacks (required for the pinned "
                         "batch)")
    ap.add_argument("--packages-dir",
                    help="directory of same-batch *.PATCH files "
                         "(built from ../../packages, or a future "
                         "release package -- none exists yet); "
                         "verified and copied under Z6/")
    ap.add_argument("--out-dir", default="z6-host-output",
                    help="output directory "
                         "(default z6-host-output)")
    ap.add_argument("--allow-unpinned", action="store_true",
                    help="accept a product that differs from the "
                         "pinned camera-tested batch (development "
                         "builds only; the report says so)")
    ap.add_argument("--no-font", action="store_true",
                    help="skip the extended font and the Z30 input. "
                         "This is NOT the pinned batch: the "
                         "resident differs, release packages are "
                         "rejected S=05, and several Chinese "
                         "labels show boxes. Bring-up only.")
    args = ap.parse_args(argv)

    if not BUILD_RELEASE.exists():
        raise SystemExit(f"{BUILD_RELEASE} not found: run this "
                         "tool from a full repository checkout")
    if not args.no_font and not args.z30_firmware:
        ap.error("--z30-firmware is required for the pinned batch "
                 "(or pass --no-font and read its warning)")
    check_dependencies()

    report = {"batch": BATCH["name"], "inputs": {}, "packages": []}
    if args.z6_firmware:
        check_stock("z6_container", args.z6_firmware)
        report["inputs"]["z6_container"] = STOCK["z6_container"]
        print("stock Z_6_0380.bin verified "
              "(keep it: it is the recovery path)")
    if args.stock_eg:
        eg = check_stock("z6_eg", args.stock_eg)
        report["inputs"]["z6_eg"] = dict(STOCK["z6_eg"],
                                          source="--stock-eg")
    else:
        eg = eg_from_decrypted_container(args.decrypted_container)
        report["inputs"]["z6_eg"] = dict(
            STOCK["z6_eg"], source="--decrypted-container")
    print("stock Z6 C 3.80 EG verified")
    if args.z30_firmware:
        # A byte-exact extracted Z30 EG is also accepted by the
        # loader build, which hash-checks it itself; only the
        # container form is pinned here.
        z30 = Path(args.z30_firmware)
        if z30.stat().st_size == STOCK["z30_container"]["size"]:
            check_stock("z30_container", z30)
            report["inputs"]["z30_container"] = \
                STOCK["z30_container"]
            print("stock Z_30_0120.bin verified")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="z6-host-") as tmp:
        tmp = Path(tmp)
        eg_path = tmp / STOCK["z6_eg"]["name"]
        eg_path.write_bytes(eg)
        del eg
        cmd = [sys.executable, str(BUILD_RELEASE),
               "--stock-eg", str(eg_path),
               "--out-dir", str(tmp / "build")]
        if args.no_font:
            cmd.append("--no-font")
        else:
            cmd += ["--z30-firmware", str(Path(args.z30_firmware))]
        print("building loader firmware (a few minutes on a "
              "slow machine; every stock-byte assertion in the "
              "loader must pass) ...")
        subprocess.run(cmd, check=True)
        build = tmp / "build"
        product = (build / BATCH["eg_file"]).read_bytes()
        manifest = json.loads(
            (build / "release-manifest.json").read_text())
        resident = int(manifest["resident_id"], 16)
        digest = sha256(product)
        pinned = (not args.no_font
                  and len(product) == BATCH["eg_size"]
                  and digest == BATCH["eg_sha256"]
                  and resident == BATCH["resident_id"])
        if not pinned and not (args.allow_unpinned or args.no_font):
            raise SystemExit(
                f"product differs from the pinned batch "
                f"{BATCH['name']} (size {len(product)}, sha256 "
                f"{digest}, resident {resident:#010x}; expected "
                f"{BATCH['eg_size']}, {BATCH['eg_sha256']}, "
                f"{BATCH['resident_id']:#010x}). Nothing was "
                "written to the output directory. If you are "
                "building modified sources on purpose, rerun "
                "with --allow-unpinned.")
        (out / BATCH["eg_file"]).write_bytes(product)
        for extra in ("OFL-Noto-CJK.txt", "release-manifest.json",
                      "loader-manifest.json"):
            if (build / extra).exists():
                shutil.copyfile(build / extra, out / extra)
    report.update({
        "eg_file": BATCH["eg_file"], "eg_size": len(product),
        "eg_sha256": digest,
        "resident_id": f"{resident:#010x}",
        "matches_pinned_batch": pinned,
        "font": "skipped (--no-font)" if args.no_font
                else manifest.get("font"),
        "note": "modified stock firmware for your own camera; "
                "do not redistribute. Recovery is flashing the "
                "stock Z_6_0380.bin.",
    })

    if args.packages_dir:
        patches = sorted(Path(args.packages_dir).glob("*.PATCH"))
        if not patches:
            raise SystemExit(f"{args.packages_dir}: no *.PATCH")
        card = out / "Z6"
        card.mkdir(exist_ok=True)
        for patch in patches:
            data = check_patch(patch, resident)
            (card / patch.name).write_bytes(data)
            report["packages"].append({
                "file": f"Z6/{patch.name}", "size": len(data),
                "sha256": sha256(data)})
            print(f"package {patch.name} verified (same batch)")

    lines = []
    for path in sorted(p for p in out.rglob("*") if p.is_file()
                       and p.name not in ("SHA256SUMS",
                                          "BUILD-REPORT.json")):
        lines.append(f"{sha256(path.read_bytes())}  "
                     f"{path.relative_to(out).as_posix()}")
    (out / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    (out / "BUILD-REPORT.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    print(f"\n{BATCH['eg_file']}: {len(product)} bytes, "
          f"sha256 {digest}")
    print("matches the pinned camera-tested batch: "
          + ("yes" if pinned else "NO (see BUILD-REPORT.json)"))
    print(f"output: {out.resolve()}")
    print("Next steps are in README.md: copy EG162080.BIN to the "
          "card root, upgrade through the camera menu, boot once "
          "without a card, then add the Z6/ packages you want.")
    return 0


if __name__ == "__main__":
    main()
