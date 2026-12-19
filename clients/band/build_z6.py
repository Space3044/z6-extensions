#!/usr/bin/env python3
"""Build the Z6CAM v6 band client (m67 v1.6.113 only).

Two modes:

  --synthetic   No authentication material, no stock watchface: the
                simulator variants and the minified loader script,
                with synthetic (random, seeded) material. This is
                what the host Lua tests need. Never install a
                synthetic package on a band expecting it to work:
                authentication cannot succeed with synthetic bytes.
  (default)     The real resources. Requires the builder's own local
                authentication material files (see README.md; they
                are not in this repository and are never printed).
                With --base it also writes the standalone watchface
                as a same-length patch of that stock base; without
                --base only the resources the merged-watchface
                build needs are written.

A real built package contains the authentication material in
plaintext-equivalent form: build it for your own band only, never
distribute or commit it. Outputs go to build/ (ignored); local
inputs default to local/ (ignored). y.bin, the 8-byte client value,
is generated locally on first use and then kept, so rebuilds stay
the same client.

Toolchain: clang + ld.lld + llvm-objcopy + llvm-nm for
arm-none-eabi/cortex-m33. Lookup order per tool: $LLVM_DIR, PATH,
then /usr/lib/llvm-*/bin (newest first). Another clang may
legitimately change the bytes; the size and content assertions here
are the gate, not a pinned hash.
"""
import argparse, glob, hashlib, os, random, re, shutil, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
sys.path.insert(0, os.path.join(HERE, "tools"))
from face_format import parse_chain, pad_lua, MAINS, MAGIC, ID_OFF, BASE_ID, BASE_NAME
from lua_minify import minify

NEW_ID = b"267130078"; NEW_NAME = b"Z6 CAM   "
MAT_SIZES = (("mac_ctx.bin", 4168), ("table8.bin", 64))
A = None          # parsed arguments, set in main()
TOOLS = {}


def tool(name):
    if name not in TOOLS:
        cands = []
        if os.environ.get("LLVM_DIR"):
            cands.append(os.path.join(os.environ["LLVM_DIR"], name))
        if shutil.which(name):
            cands.append(shutil.which(name))
        cands += sorted(glob.glob(f"/usr/lib/llvm-*/bin/{name}"), reverse=True)
        found = next((c for c in cands if os.access(c, os.X_OK)), None)
        if not found:
            sys.exit(f"error: {name} not found (set LLVM_DIR to an LLVM bin "
                     f"directory, or put clang/ld.lld/llvm-objcopy/llvm-nm "
                     f"on PATH)")
        TOOLS[name] = found
    return TOOLS[name]


def need(path, what, size=None):
    if not path or not os.path.isfile(path):
        sys.exit(f"error: missing {what}: {path}\n"
                 f"       It is a local input you supply yourself; see "
                 f"clients/band/README.md, external inputs. "
                 f"(--synthetic builds without it.)")
    d = open(path, "rb").read()
    if size is not None and len(d) != size:
        sys.exit(f"error: {what} is {len(d)} bytes, expected {size}: {path}")
    return d


def material():
    a = need(A.mac_ctx, "authentication material mac_ctx.bin", 4168)
    b = need(A.table8, "authentication material table8.bin", 64)
    return a + b


def sim_material():
    r = random.Random(40040); return bytes(r.randrange(256) for _ in range(4232))


def out(name):
    return os.path.join(A.out_dir, name)


def ensure_y():
    p = A.y
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        y = bytearray(os.urandom(8)); y[0] = 1
        open(p, "wb").write(y); os.chmod(p, 0o600)
        print(f"generated local client value {p} (8B, kept for rebuilds)")
    y = need(p, "local client value y.bin", 8)
    assert y[0] == 1, "y.bin first byte must be 1"
    h = out("z6_y.h")
    open(h, "w").write("static const unsigned char g_y[8]={%s};\n"
                       % ",".join(str(x) for x in y))
    os.chmod(h, 0o600)


CFLAGS = ["--target=arm-none-eabi", "-mcpu=cortex-m33", "-mthumb",
          "-mfloat-abi=soft", "-Oz", "-ffreestanding", "-fno-builtin",
          "-fno-exceptions", "-fno-unwind-tables",
          "-fno-asynchronous-unwind-tables"]


def build_stub(sim=False, nz=False):
    tag = "_simnz" if nz else "_sim" if sim else ""
    subprocess.run([tool("clang")] + CFLAGS
                   + (["-DZ6_SIM", "-DZ6_SIM_NOZ6"] if nz else ["-DZ6_SIM"] if sim else [])
                   + ["-c", os.path.join(SRC, "stub.c"), "-o", out("stub" + tag + ".o")], check=True)
    subprocess.run([tool("ld.lld"), "-T", os.path.join(SRC, "stub.ld"),
                    "-o", out("stub" + tag + ".elf"), out("stub" + tag + ".o")],
                   check=True, capture_output=True)
    subprocess.run([tool("llvm-objcopy"), "-O", "binary",
                    out("stub" + tag + ".elf"), out("stub" + tag + ".bin")], check=True)
    assert subprocess.run([tool("llvm-nm"), "-u", out("stub" + tag + ".elf")],
                          capture_output=True, text=True).stdout.strip() == ""
    sym = {}
    for ln in subprocess.run([tool("llvm-nm"), out("stub" + tag + ".elf")],
                             capture_output=True, text=True).stdout.splitlines():
        q = ln.split()
        if len(q) == 3: sym[q[2]] = int(q[0], 16)
    assert sym["hook_entry"] == 0x003a0080
    b = open(out("stub" + tag + ".bin"), "rb").read(); b = b + b"\0" * ((-len(b)) % 4)
    assert len(b) <= 1472, len(b)
    st = re.sub(r"/\*.*?\*/", "", open(os.path.join(SRC, "stub.c")).read(), flags=re.S)
    for a in ("060abb19", "060abb59", "060aa9cd", "060ab05d"): assert a not in st, a
    for a in ("060ac889", "060ac4fd", "060ab949", "060ab9cd", "060aba15"): assert a in st, a
    words = list(struct.unpack("<%dI" % (len(b) // 4), b))
    init = [0] * 40; init[1] = 5; init[22] = 9; init[38] = 0x390d3001
    init += [0] * 12
    init += [sym["on_result"] | 1, 0, sym["on_started"] | 1, sym["on_stopped"] | 1]
    init += [160, 80, 0, 0]
    o = sym["on_other"] | 1
    init += [sym["on_state"] | 1, sym["on_disc"] | 1, sym["on_read"] | 1,
             sym["on_write"] | 1, sym["on_notify"] | 1, o, o, o, sym["on_mtu"] | 1]
    init += [0] + [0] * 4; assert len(init) == 74
    mat = sim_material() if (sim or nz) else material()
    h = "#define CODE_N %d\n#define INIT_N %d\n#define MAT_SUM %uu\n" % (len(words), len(init), sum(mat))
    h += "static const unsigned g_code[%d]={%s};\n" % (len(words), ",".join("0x%08x" % w for w in words))
    h += "static const unsigned g_init[%d]={%s};\n" % (len(init), ",".join("0x%08x" % w for w in init))
    open(out("z6_code" + tag + ".h"), "w").write(h)
    print(f"stub{tag} {len(b)}B/1472 margin {1472-len(b)}")


VARIANTS = (("z6cam", [], {}),
            ("z6cam_sim", ["-DZ6_SIM"], {"sim": True}),
            ("z6cam_simnz", ["-DZ6_SIM", "-DZ6_SIM_NOZ6"], {"nz": True}))


def compile_payload(variants):
    ensure_y()
    for _n, _e, kw in variants:
        build_stub(**kw)
    for name, extra, _kw in variants:
        # -I out_dir: the generated z6_code*.h / z6_y.h live there, not
        # in src/ (quoted includes fall through to -I when src/ has none)
        subprocess.run([tool("clang")] + CFLAGS + extra + ["-I", A.out_dir,
                        "-c", os.path.join(SRC, "z6cam.c"), "-o", out(name + ".o")], check=True)
        subprocess.run([tool("ld.lld"), "-r", "-e", "module_initialize",
                        "-o", out(name + ".elf"), out(name + ".o")], check=True)
        subprocess.run([tool("llvm-objcopy"), "-x", "-R", ".comment", "-R",
                        ".ARM.attributes", "-R", ".ARM.exidx", "-R",
                        ".llvm_addrsig", "-R", ".note.GNU-stack", "-N", "$t",
                        "-N", "$d", "-N", "$x", "-N", "z6cam.c",
                        out(name + ".elf"), out(name + ".x")], check=True)
        os.replace(out(name + ".x"), out(name + ".elf"))
        u = subprocess.run([tool("llvm-nm"), "-u", out(name + ".elf")],
                           capture_output=True, text=True)
        assert u.stdout.strip() == "", u.stdout


def resource(elf, mat):
    d = b"Z6CR" + struct.pack("<IIII", len(elf), sum(elf), len(mat), sum(mat)) + elf + mat
    assert len(d) <= 31652, len(d)
    return d + b"\0" * (31652 - len(d))


def audit_source():
    src = open(os.path.join(SRC, "z6cam.c")).read()
    code = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    assert "bttool" not in code and "pmconfig" not in code
    assert code.count('find_id(0x2000)') >= 1 and 'send_op(1,0)' in code
    assert "find_id(0x2006)" in code and "(g_p6&12)!=8" in code
    assert "send_op(2,41)" in code and "send_op(3,0)" in code
    assert "{0x34,0x08,0x0c,0x1f,0x01,0x3b,0x3b,0x00,0x00,0x00}" in code
    assert "g_time_mode" not in code and "tz_frame(ep,g_txd)" in code and "0x0c303a79" in code and "fix_pushable" in code
    assert "21600" in code and "PM_WL_STAY" in code and "PTHREAD_CREATE" in code
    # v6 power mechanisms (wakelock deliberately unchanged above)
    assert "fg_arm()" in code and "fg_expire(now)" in code and "now-g_fg0>=240" in code
    assert code.count("g_fg=1") == 1 and "now-g_gps_since>120" in code
    assert "stub_idle()" in code and "tx_add(MBOX+4,5,1,0)" in code
    assert "if(!g_svc&&!g_want_svc) break;" in code and "0x01010164" in code
    assert "BT state TMO" in code and "a==8&&!connected()" in code
    assert "REMOTE  ON" in code and "SHOOT" in code and "RESELECT" in code and "0x0c6fc4e5" in code and "0x3c0942dc" in code
    assert "NOT NIKON noDE00" in code and "btmsg_kick(1)" in code
    assert '"/data/p40.fuse"' in code and "p39cnt" in code
    assert "tty_probe" in code and "NO SENSOR REPLY" in code and "A EMPTY NO WRITE" not in code
    st2 = open(os.path.join(SRC, "stub.c")).read()
    assert "06037be1" in st2 and "TIMER_STOP" in st2 and "n<=41" in st2
    assert "M[1]==7" in st2 and "060ab989" in st2 and "2000:200" in st2


def make_lua():
    lua = minify(open(os.path.join(SRC, "z6_template.lua")).read()).encode()
    for need_ in (b"59.bin", b"Z6CR", b"/data/p40mat.bin", b"RES ", b'local P="/data/z6cam.elf"',
                  b"LOCKED PROBE", b"WAIT 5s", b"CONFIRM", b"/data/p40.fuse", b"reset-z", b"STOP x photo", b"reboot first", b"p40loc", b"p41loc", b"p42loc", b"p43rem", b"REMOTE ON? check cam", b"INIT, MOD ABSENT", b"ERR FILES", b"text=text", b'text="Z6 CAM"', b'text="TAP HERE"'):
        assert need_ in lua, need_
    assert lua.count(b"insmod") == 1 and b"p39cnt" not in lua and b"{tx=" not in lua and b"tx=tx" not in lua
    open(out("z6.lua"), "wb").write(lua)
    return lua


def write_resource(name, elf, mat, mode):
    d = resource(elf, mat)
    p = out(name); open(p, "wb").write(d); os.chmod(p, mode)
    print(f"resource {name} {20+len(elf)+len(mat)}/31652 "
          f"margin {31652-20-len(elf)-len(mat)}")
    return d


def standalone_face(lua, res):
    base = need(A.base, "stock program watchface base (resource.bin)")
    base_md5 = hashlib.md5(base).hexdigest()
    assert base[:4] == MAGIC and base[ID_OFF:ID_OFF+9] == BASE_ID, \
        "base is not the stock program watchface this patch expects " \
        f"(ID {base[ID_OFF:ID_OFF+9]!r}, expected {BASE_ID!r})"
    entries, chain_end = parse_chain(base); mains = [x for x in entries if x[1] in MAINS]
    img = [x for x in entries if x[1] == b"lua/59.bin"]
    assert len(img) == 1 and img[0][3] == 31652
    print(f"mains {[m[3] for m in mains]} script margin {min(m[3] for m in mains)-len(lua)}")
    o = bytearray(base); allowed = []
    for off, name, coff, ln in mains:
        assert len(lua) <= ln; o[coff:coff+ln] = pad_lua(lua, ln); allowed.append((coff, coff+ln))
    off, name, coff, ln = img[0]; o[coff:coff+ln] = res; allowed.append((coff, coff+ln))
    o[ID_OFF:ID_OFF+9] = NEW_ID; allowed.append((ID_OFF, ID_OFF+9))
    noff = base.find(BASE_NAME); o[noff:noff+9] = NEW_NAME; allowed.append((noff, noff+9))
    o = bytes(o); assert len(o) == len(base)
    diff = [i for i in range(len(base)) if base[i] != o[i]]
    assert not [i for i in diff if not any(a <= i < b for a, b in allowed)]
    e2, end2 = parse_chain(o); assert end2 == chain_end and len(e2) == len(entries)
    assert [(e[1], e[2], e[3]) for e in e2] == [(e[1], e[2], e[3]) for e in entries]
    for ext in ("face", "bin"):
        p = out(f"z6cam.{ext}"); open(p, "wb").write(o); os.chmod(p, 0o600)
        print(f"wrote {p} {len(o)}B md5={hashlib.md5(o).hexdigest()} "
              f"sha256={hashlib.sha256(o).hexdigest()}")
    assert hashlib.md5(open(A.base, "rb").read()).hexdigest() == base_md5
    print("base unchanged", base_md5, "diff", len(diff))


def main():
    global A
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--synthetic", action="store_true",
                    help="simulator variants + loader script only, "
                         "synthetic material, no local inputs")
    ap.add_argument("--base", help="stock program watchface resource.bin; "
                    "only needed for the standalone watchface")
    ap.add_argument("--mac-ctx", default=os.path.join(HERE, "local", "mac_ctx.bin"))
    ap.add_argument("--table8", default=os.path.join(HERE, "local", "table8.bin"))
    ap.add_argument("--y", default=os.path.join(HERE, "local", "y.bin"),
                    help="8-byte local client value (generated if absent)")
    ap.add_argument("--out-dir", default=os.path.join(HERE, "build"))
    A = ap.parse_args()
    os.makedirs(A.out_dir, exist_ok=True)
    audit_source()
    if A.synthetic:
        compile_payload(VARIANTS[1:])
        lua = make_lua()
        simelf = open(out("z6cam_sim.elf"), "rb").read()
        assert "未连接".encode() not in simelf      # sim slimming only
        write_resource("z6_sim_59.bin", simelf, sim_material(), 0o644)
        write_resource("z6_simnz_59.bin",
                       open(out("z6cam_simnz.elf"), "rb").read(),
                       sim_material(), 0o644)
        open(out("sim_mat.bin"), "wb").write(sim_material())
        print(f"synthetic: simelf {len(simelf)}B lua {len(lua)}B; "
              f"no real material, nothing installable")
        return
    material()                      # fail before compiling, not after
    compile_payload(VARIANTS)
    elf = open(out("z6cam.elf"), "rb").read()
    simelf = open(out("z6cam_sim.elf"), "rb").read()
    assert b"Z6CAM" in elf and b"Z6-SIM" not in elf and b"bttool" not in elf
    assert "未连接".encode() in elf and "未连接".encode() not in simelf
    lua = make_lua()
    res = write_resource("z6_59.bin", elf, material(), 0o600)
    write_resource("z6_sim_59.bin", simelf, sim_material(), 0o644)
    write_resource("z6_simnz_59.bin",
                   open(out("z6cam_simnz.elf"), "rb").read(),
                   sim_material(), 0o644)
    open(out("sim_mat.bin"), "wb").write(sim_material())
    print(f"elf {len(elf)}B simelf {len(simelf)}B lua {len(lua)}B")
    if A.base:
        standalone_face(lua, res)
    else:
        print("no --base: standalone watchface skipped "
              "(resources + z6.lua are what merged-watchface/build_merged_watchface.py needs)")


if __name__ == "__main__":
    main()
