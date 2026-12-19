#!/usr/bin/env python3
"""米环管理 v1.7 + Z6CAM v6 entry, one watchface package.

The third-party original package is NOT in this repository and its
licence is not established here: --orig is the builder's own local
copy, pinned by SHA-256 below so a different version fails loudly
instead of being patched blind. Only this project's own addon and
build code ship. The original's own functions stay in the result,
including its dangerous ones (rebind, file cleanup); see README.md.
A real package also contains the authentication material inside
lua/59.bin: own band only, never distribute or commit it.

What is built: the original main1.lua with ONLY the home page visuals
restyled (design A: self-drawn cards in home_ui.lua; the four
original callbacks are attached unchanged, asserted) + page/card
addon + the v6 loader script wrapped in Z6_START(), first run only on
Z6 card tap. Loader adaptations, asserted: its nil full-screen root
becomes the Z6 page, label y 36->60 (clear of Back), tap button
recoloured to the home grey. Everything else -- prepare/LOAD two
taps, fuse/stage marks, LOCKED manual clear, resource checks -- is
the loader text unchanged. Chinese home text ships as pre-rendered
hz_*.bin images (home_text_images.py), because this host's lvgl.Font
ignores name and size, so Lua Chinese Labels are boxes.

Packaging: new main1 + lua/59.bin + 11 hz_*.bin appended, a new
40-entry class5 table (28 original rows, row0 repointed, +59.bin
+images), face header class5 pair updated, ID/name changed. Every
other original byte is asserted identical. --sim swaps in the
synthetic 59.bin from `build_z6.py --synthetic`.
"""
import argparse, hashlib, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
BAND = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(BAND, "tools")); sys.path.insert(0, HERE)
from face_format import chain, entries
import home_text_images
NEW_ID, NEW_NAME = b"267130077", "米环管理v1.7 Z6".encode()
# The exact original this patch was written against. A hash only:
# the package itself is a local input and never ships here.
ORIG_SHA = "b069d777afbe22086c88d9723de3454385c02f2b2bfbde44a1794dec9ec8bb93"
A = None; SIM = False

def need(path, what):
    if not path or not os.path.isfile(path):
        sys.exit(f"error: missing {what}: {path}\n"
                 f"       It is a local input you supply yourself; see "
                 f"clients/band/README.md, external inputs.")
    return open(path, "rb").read()

def main():
    orig = need(A.orig, "third-party original package (--orig)")
    if hashlib.sha256(orig).hexdigest() != ORIG_SHA:
        sys.exit("error: --orig is not the pinned original this patch was "
                 "written against (SHA-256 mismatch); refusing to patch "
                 "a different version blind")
    pairs, ent = entries(orig)
    name, main1 = chain(orig, ent[5][0][1], ent[5][0][2])
    # ---- home restyle: visuals only, callbacks verbatim ----
    ui = open(os.path.join(HERE, "home_ui.lua")).read()
    for bad in ("os.execute", "io.open", "insmod", "/data/", "Timer"):
        assert bad not in ui, bad
    m = main1.decode()
    assert m.count("---- \u9996\u9875") == 1
    m = m.replace("---- \u9996\u9875", ui + "\n---- \u9996\u9875")
    m, n = re.subn(r"    printf\(imgPath\('title'\)\).*?text_align = lvgl\.ALIGN\.CENTER\n    \}\n",
                   "    mhz_header(root)\n", m, count=1, flags=re.S)
    assert n == 1 and "imgPath('title')" not in m
    for src, card in [
        ("local bindNew = root:Image { src = imgPath('rebind'), x = 6, y = 70 }",
         'local bindNew = mhz_row(root, "rebind", 356, "hz_reb", "hz_reb_s", true)'),
        ("local apps = root:Image { src = imgPath('apps'), x = 6, y = 166 }",
         'local apps = mhz_row(root, "apps", 164, "hz_apps", "hz_apps_s")'),
        ("local df = root:Image { src = imgPath('cc_title'), x = 6, y = 262 }",
         'local df = mhz_row(root, "storage", 228, "hz_stor", "hz_stor_s")'),
        ("local lsFileClearTitle = root:Image { src = imgPath('lsfile_card'), x = 6, y = 358 }",
         'local lsFileClearTitle = mhz_row(root, "clean", 292, "hz_clean", "hz_clean_s")'),
    ]:
        assert m.count(src) == 1, src
        m = m.replace(src, card)
    # name the storage handler so sim can trigger the real callback
    a = "    df:onevent(lvgl.EVENT.SHORT_CLICKED, function(obj, code)"
    b = "    end)\n\n    local lsFileClearTitle"
    assert m.count(a) == 1 and m.count(b) == 1
    m = m.replace(a, "    MHZ_STORAGE = function(obj, code)")
    m = m.replace(b, "    end\n    df:onevent(lvgl.EVENT.SHORT_CLICKED, MHZ_STORAGE)\n\n    local lsFileClearTitle")
    for keep in ("showPage(bindNewPage)", "showPage(appsPage1)",
                 "runCommandAndgetResult('df -h')", "showPage(lfFilePage)",
                 "createBindPage", "createlfFilePage", "createAppPage"):
        assert keep in m, keep
    main1 = m.encode()
    head = open(os.path.join(HERE, "z6_page_addon_head.lua"), "rb").read()
    for bad in (b"os.execute", b"io.open", b"insmod", b"/data/", b"Timer"):
        assert bad not in head, bad          # boot-time addon is inert
    loader = need(os.path.join(A.z6_build_dir, "z6.lua"),
                  "loader script z6.lua (run ../build_z6.py first)").decode()
    root_old = ("local ro=lv.Object(nil,{w=lv.HOR_RES(),h=lv.VER_RES(),"
                "bg_color=0,bg_opa=lv.OPA(100),border_width=0,pad_all=0,})")
    assert loader.count(root_old) == 1 and loader.count("y=36") == 2
    # trailing space is load-bearing: minified source is "...})pcall(...",
    # without it the token becomes Z6_PAGEpcall (sim caught exactly this)
    assert loader.count("bg_color=0x2255AA") == 1
    adapted = loader.replace(root_old, "local ro=Z6_PAGE ").replace("y=36", "y=60").replace("bg_color=0x2255AA", "bg_color=0x232629")
    assert "Z6_PAGEpcall" not in adapted and "local ro=Z6_PAGE pcall" in adapted
    # prove nothing else changed
    assert adapted.replace("local ro=Z6_PAGE ", root_old).replace("y=60", "y=36").replace("bg_color=0x232629", "bg_color=0x2255AA") == loader
    lua = (main1 + head + b"\nfunction Z6_START()\n"
           + adapted.encode() + b"\nend\n")
    res = need(os.path.join(A.z6_build_dir,
                            "z6_sim_59.bin" if SIM else "z6_59.bin"),
               "Z6CAM resource (run ../build_z6.py first)")
    assert len(res) == 31652
    mk = lambda nm, body: (struct.pack("<I", len(body))[:3] + bytes([len(nm)])
                           + b"\0"*16 + nm + body)
    if A.num0:
        print(home_text_images.check_num0(A.num0))
    need(A.font, "Chinese font (--font)")
    imgs = home_text_images.make(A.font)
    assert len(imgs) == 11
    for nm, *_ in imgs:      # every image is actually referenced
        assert (f'"{nm}"' in ui) or (f'"{nm}"' in m), nm
    e_main, e_59 = mk(name, lua), mk(b"lua/59.bin", res)
    extra = [(28, e_59)] + [(29+i, mk(f"lua/{nm}.bin".encode(), d))
                            for i, (nm, d, w, h, t) in enumerate(imgs)]
    base = len(orig) + (-len(orig)) % 16
    off_main = base; pos = off_main + len(e_main); rows = []
    for j, e in extra:
        rows.append((j, pos, len(e))); pos += len(e)
    off_tab = pos + (-pos) % 16
    table = bytearray(orig[pairs[5][1]:pairs[5][1] + 28*16])
    struct.pack_into("<II", table, 8, off_main, len(e_main))
    for j, o, ln in rows:
        table += bytes([j, 0, 0, 5]) + struct.pack("<III", 0, o, ln)
    out = bytearray(orig + b"\0"*(base-len(orig)) + e_main
                    + b"".join(e for _, e in extra)
                    + b"\0"*(off_tab-pos) + table)
    out[40:49] = NEW_ID
    out[104:168] = NEW_NAME.ljust(64, b"\0")
    struct.pack_into("<II", out, 176 + 40, 40, off_tab)
    out = bytes(out)
    p2, e2 = entries(out)
    assert p2[5] == (40, off_tab) and p2[0] == pairs[0]
    n2, l2 = chain(out, e2[5][0][1], e2[5][0][2])
    assert l2 == lua
    n59, r59 = chain(out, e2[5][28][1], e2[5][28][2])
    assert n59 == b"lua/59.bin" and r59 == res
    for i, (nm, d, w, h, t) in enumerate(imgs):
        ni, ri = chain(out, e2[5][29+i][1], e2[5][29+i][2])
        assert ni == f"lua/{nm}.bin".encode() and ri == d, nm
    for j in range(1, 28):
        assert e2[5][j][:3] == ent[5][j][:3]
    allowed = [(40, 49), (104, 168), (216, 224)]
    diff = [i for i in range(len(orig)) if orig[i] != out[i]]
    assert all(any(a <= i < b for a, b in allowed) for i in diff), diff
    tag = "mihuan-z6-sim" if SIM else "mihuan-z6"
    for ext in (("bin",) if SIM else ("bin", "face")):
        p = os.path.join(A.out_dir, f"{tag}.{ext}")
        open(p, "wb").write(out); os.chmod(p, 0o600 if not SIM else 0o644)
    print(f"{tag} size={len(out)} id={NEW_ID.decode()} main1={len(lua)} "
          f"(orig {len(main1)} + head {len(head)} + v6 loader {len(adapted)}) "
          f"59.bin={len(res)} hz={[(n,w,h) for n,d,w,h,t in imgs]} "
          f"table@{off_tab} orig-diff={diff}")
    print(f"sha256={hashlib.sha256(out).hexdigest()}")
    assert hashlib.sha256(open(A.orig, 'rb').read()).hexdigest() == ORIG_SHA


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--orig", required=True,
                    help="your own local copy of the third-party original "
                         "package (SHA-256 pinned, not in this repository)")
    ap.add_argument("--font", required=True,
                    help="local Chinese font file for the home text images")
    ap.add_argument("--num0", help="optional stock true-color image to "
                    "assert the LVGL header layout against")
    ap.add_argument("--z6-build-dir", default=os.path.join(BAND, "build"),
                    help="directory holding z6.lua and z6_59.bin")
    ap.add_argument("--out-dir", default=os.path.join(BAND, "build"))
    ap.add_argument("--sim", action="store_true",
                    help="synthetic 59.bin instead of the real resource")
    A = ap.parse_args(); SIM = A.sim
    os.makedirs(A.out_dir, exist_ok=True)
    main()
