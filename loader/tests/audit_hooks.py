#!/usr/bin/env python3
"""Audit every static hook/patch site in loader-eg.bin vs stock.

Born from the 2026-12-14 boot Err: the Apex us/ns hooks covered
push(2B)+half of ldrd(4B) and the pass path replayed only the
push, jumping entry+2 into the ldrd tail.  This audit enumerates
ALL diff ranges outside the caves and checks, per site:
  * covered stock bytes decode as whole instructions, or the site
    is a flagged entry-replacement whose trampoline replays the
    covered instructions and re-enters at a boundary;
  * the trampoline's return/re-entry target matches the table.
Run after build_loader.py.  Exit nonzero on any mismatch.
"""
import sys
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

HERE = Path(__file__).resolve().parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent / "src"))
import z6_paths as _zp  # noqa: E402
BUILD = _zp.build_dir()
BASE = 0x10020000
stock = _zp.stock_eg().read_bytes()
new = (BUILD / "loader-eg.bin").read_bytes()
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

# site, covered_len, kind, expected re-entry/return (None = full
# replacement returning via pop/bx, or inline fallthrough)
SITES = [
    (0x1007420C, 4, "bl->preset frag (D cave), movw/movt/bx "
     "original target", 0x101E364C),
    (0x100F50D2, 4, "bl->wrapper, blx original, pop pc", None),
    (0x101120F0, 4, "b.w, replay strd, pop {r4,pc}", None),
    (0x1011C14A, 4, "ENTRY-REPL apex ns: replay push+ldrd, b +6",
     0x1011C150),
    # rewrite 2026-12-14: step entry restored stock; getter /
    # sync / boundary / multistep / display / ptp / safety2 hooks
    (0x10090102, 4, "REPL dial list getter 122/112, bx lr", None),
    (0x100F511A, 4, "bl->wrapper safety2, blx original, pop pc", None),
    (0x1012A696, 4, "bl sync+gate, b +4", 0x1012A69A),
    (0x1012A6CC, 4, "b.w boundary clamp, replay cmp.w sb, b +4",
     0x1012A6D0),
    (0x1012A786, 4, "b.w sync+getter, b +4", 0x1012A78A),
    (0x1012A874, 4, "bl multistep guard, b +4 / break +12",
     0x1012A878),
    (0x1012A744, 4, "bl batch shoulder-notify wrap, bl original "
     "DSID batch, pop pc", None),
    (0x10331640, 4, "b.w ptp guard, replay push.w, b +4",
     0x10331644),
    (0x1037A8BC, 4, "b.w disp idx r5, replay ldrsb, b +4",
     0x1037A8C0),
    (0x1036A7CC, 4, "b.w disp idx r0, replay ldrb/sxtb, b +6",
     0x1036A7D2),
    (0x1041E71A, 4, "b.w disp idx r4, replay ldrsb, b +4",
     0x1041E71E),
    (0x102F9E94, 4, "b.w disp range, replay cmp/bls", 0x102F9E98),
    (0x102F9EBC, 4, "b.w disp range, replay cmp/blo", 0x102F9EC0),
    (0x1041E546, 4, "b.w disp range, replay adds/beq", 0x1041E54A),
    (0x1041E730, 4, "b.w disp range, replay cmp/blt", 0x1041E734),
    # 2026-12-14 slow DSID descriptor: hooked loop is DSID
    # 0x204 (photo) cap rebuild; descriptor deps/source
    # statically patched to cave tables (data diffs below);
    # cache bypass bne->b same target (1B diff at site+1),
    # loop head covered add.w replayed on pass paths,
    # ext pairs skipped via stock increment when off/ctx;
    # apex rational covered
    # push+ldr-literal, trampoline replays push + movw/movt
    # r2=0xc1808004 (the literal), b +4.
    (0x101508FC, 2, "inline 0x204 bne->b cache bypass, same target",
     0x10150922),
    (0x1015093E, 4, "b.w 0x204 cap filter, replay add.w, b +4", 0x10150942),
    (0x101C4790, 4, "b.w apex rat, replay push+mov r2 lit, b +4",
     0x101C4794),
    (0x1017B626, 4, "bl->wrapper, blx original, pop pc", None),
    (0x1017B69A, 4, "bl->wrapper, blx original, pop pc", None),
    # 2026-12-15 sound common-callback trigger: covered
    # blx r2 + ldr r0,ctx (whole insns), wrapper calls the
    # stock callback exactly, returns r0=ctx, resumes +4
    # (subs r0,#0x4c).  Dispatcher entry 0x1017be70 is
    # stock again (be70 counter removed, asserted below).
    (0x1017B362, 4, "bl->trig wrap var0, blx stock cb, "
     "r0=ctx, pop pc=+4", None),
    (0x1017B4F8, 4, "bl->trig wrap var1, blx stock cb, "
     "r0=ctx, pop pc=+4", None),
    (0x1017BA92, 4, "bl->trig wrap var2, blx stock cb, "
     "r0=ctx, pop pc=+4", None),
    (0x101C486E, 4, "ENTRY-REPL apex us: replay push+ldrd, b +6",
     0x101C4874),
    (0x1023D794, 4, "bl->menu stub (r2=4), fallback stock", None),
    (0x102AE2CA, 4, "b.w EXIF, replay add via r2, bx ip=+4",
     None),  # bx ip = site+4
    (0x102AE2FA, 4, "b.w EXIF, replay add via r2, bx ip=+4",
     None),  # bx ip = site+4
    (0x102F8F2C, 8, "ldr pc lit focal, replay movs/bl/cmp, ret +8",
     None),  # ldr pc literal = site+8
    (0x10326246, 4, "b.w, replay push.w, b +4", 0x1032624A),
    (0x103264F2, 4, "b.w, replay push.w, b +4", 0x103264F6),
    (0x1036AB1A, 4, "b.w, substitute ldr, b +4", 0x1036AB1E),
    (0x103794A0, 10, "inline grid suppress H, fallthrough +10",
     0x103794AA),
    (0x10379516, 10, "inline grid suppress V, fallthrough +10",
     0x10379520),
    (0x103FE650, 4, "b.w->menu stub (r2=0), fallback stock", None),
    (0x103FF942, 8, "REPL page getter, replay cmp/mov/mov.w"
     " in fallback, bx lr", None),
    (0x1042AB3A, 4, "b.w, replay push+sub, b +4", 0x1042AB3E),
    (0x1042D53A, 4, "b.w consumer, replay ldr/cbz/bl, b +8",
     0x1042D542),
    (0x104BFEFE, 4, "REPL tab icon, replay push+mov r4,r1,"
     " pop pc", None),
    (0x1053B092, 4, "b.w toplcd build, replay push.w stub, b +4",
     0x1053B096),
    # DSID write trace (H19) removed in the clean release:
    # pending-queue funnels 0x101d7fea / 0x101d7f02 are
    # stock again (asserted below).
    # 2026-12-15 derivation clamp: covered cmp r7,r5 + bge,
    # wrapper replays cmp and resumes +4 (mov r4,r5) or
    # +6 via movw/movt/bx from the D cave.
    (0x100DAD66, 4, "b.w clamp stub, replay cmp r7,r5, "
     "movw/movt/bx +4/+6", 0x100DAD6A),
    # 2026-12-16 input host: setter covered 18B whole insns,
    # ldr pc literal -> input_publish (A cave), stock copy
    # replayed + handlers, resume +0x12 pending path.
    (0x101B63E6, 18, "ldr pc lit input_publish, replay copy, "
     "resume +0x12", 0x101B63F8),
    # 2026-12-16 v17 shutter-event eat: full-press publisher
    # covered 14B whole insns, ldr pc literal -> shutter_wrap
    # (D cave tail); eaten publishes nothing, else wrapper
    # replays stock publish 0x1005f7fc(0x1020484f,&state,4)
    # and returns to caller (no re-entry).
    (0x10205BF8, 14, "ldr pc lit shutter_wrap, slot1 "
     "handler(ctx,src=0,state) eat or stock publish", None),
    # 2026-12-16 v18 deeper dispatch (v17 real: ordinary+4):
    # pair down/up covered 4B whole insns, b.w B-cave wrapper,
    # full pair word0==0x200 asked src=1, else stock replay
    # (down resume +4, up direct/publish tail); event bus
    # covered push.w, b.w wrapper (A cave until 2026-12-19,
    # now B cave 0x10d32850 -- A-cave slot was the slow
    # stable alias backing), 0x17 id0x200/0x19
    # asked src=2, else replay push.w resume +4.
    (0x10062022, 4, "b.w pair_down, replay push/movs, "
     "resume +4", 0x10062026),
    (0x1006206E, 4, "b.w pair_up, replay ldr/cbz, "
     "direct/publish tail", 0x10062076),
    (0x100629C2, 4, "b.w event_wrap, replay push.w, "
     "resume +4", 0x100629C6),
    # 2026-12-16 v19 capture-request backstop gate:
    # covered push.w, b.w B-cave cap_wrap, handler src=4
    # eaten returns 30, else replay push.w resume +4.
    (0x101EEDB4, 4, "b.w cap_wrap, replay push.w, "
     "resume +4 / return 30", 0x101EEDB8),
    # 2026-12-17 HUD Z7II arch: commit entry covered
    # ldr r0,[pc] + push {r4,lr} (whole insns), wrapper
    # dispatches then replays movw/movt r0=0xc18237e6 +
    # push, b +4 (stock commit paints); traverse entry
    # covered push.w, wrapper menu field-hide, replay
    # push.w, b +4.
    (0x102F435A, 4, "b.w hud commit wrap, dispatch, "
     "replay ldr-mode-ptr/push, b +4", 0x102F435E),
    (0x102973BE, 4, "b.w hud traverse wrap, menu "
     "field-hide, replay push.w, b +4", 0x102973C2),
    # 2026-12-19 access lamp: light-on entry covered
    # movs r1,#1 + mov r2,r0 (whole insns), b.w B-cave stub ->
    # G-cave wrapper; off returns 0, else replay both and
    # movw/movt/bx ip to +4 (G cave is past b.w range, so no
    # branch target for the audit to find).  Extinguish
    # 0x101e5368 and AF-assist 0x101e5302/5308 stock.
    (0x101E5352, 4, "b.w lamp stub, replay movs/mov, "
     "movw/movt/bx ip +4 / return 0", None),
    # GRID generation-time XMP: crd writer last append covered
    # bl 0x10194918 (whole insn), B-cave wrap runs stock append
    # unchanged then optional xmp_fn(ctx,buf,meta_ctx), pop pc
    # to +4 (stock overflow check).  No package = stock text.
    (0x10194902, 4, "bl->grid xmp wrap, stock append then "
     "optional xmp_fn, pop pc", None),
    # Wide-area AF (L) host (2026-12-20, wide_af_host.py):
    # twelve mid-function sites -> H-cave stubs (CV five via
    # C-cave literal veneers, AF four in-place literals,
    # display three b.w).  No package/off/bad magic/video =
    # stock replay with literal resumes; preview/frame also
    # supply a NULL build stack argument stock ignores;
    # outline replays into the stock blx r4.  The video
    # window-size site 0x100b759a is deliberately unhooked.
    (0x10073B82, 4, "b.w wide animal, replay cmp r0,#6", 0x10073B86),
    (0x10073E1A, 4, "b.w wide submit, blx stock submit", 0x10073E1E),
    (0x100B9162, 4, "b.w wide detwin, blx stock window", 0x100B9166),
    (0x100BB492, 4, "b.w wide keep, replay cmp r5,#6", 0x100BB496),
    (0x100BB560, 4, "b.w wide route, replay cmp r0,#6", 0x100BB564),
    (0x1016A3B6, 12, "ldr pc lit wide select, replay ldrb/"
     "mov sl lit/mov fp", 0x1016A3C2),
    (0x1016A606, 12, "ldr pc lit wide preview, stock args + "
     "NULL stack rectangle, blx build", 0x1016A612),
    (0x1016B7DC, 14, "ldr pc lit wide frame, stock args + "
     "NULL stack rectangle, blx build", 0x1016B7EA),
    (0x1016E59C, 10, "ldr pc lit wide publish, replay cmp/"
     "area result", 0x1016E5A6),
    (0x10368880, 10, "b.w wide dispmode, replay push/ldrb/"
     "movs/cmp r1,#7 last", 0x1036888A),
    (0x10368358, 10, "b.w wide disppos, replay ldr/ldrb/cmp",
     0x10368362),
    (0x104394E0, 10, "b.w wide outline, replay four moves "
     "into stock blx r4", 0x104394EA),
    (0x101140FC, 16, "ldr pc lit wide pdaf, replay args + "
     "blx stock setup; in-ROI subject keeps r7=1", 0x1011410C),
    (0x101854DA, 12, "ldr pc lit wide desc, replay cmp area,#6 "
     "subject filler/clear +0x178", 0x101854E6),
    (0x100E8496, 4, "b.w wide engset (engine prepare BL), "
     "replay blx stock prepare; adapter may write engine "
     "mode 4 for a wide-L subject", 0x100E849A),
    (0x100E8B52, 4, "b.w wide engmsg, replay two loads before "
     "the result message reads the mode word; adapter "
     "restores 3", 0x100E8B56),
    # 2026-12-15 video dropped by user: diag4 hooks removed
    # (six sites back to stock bytes, verified in
    # build_loader); zebra NOPs are true NOP halfwords
    # 0xbf00 stored LE as 00bf.
]
# Non-hook diffs by identity (merged range starts): zebra NOPs,
# tail CRC16, icon literals, display literals/counts,
# DSID descriptor deps/source pointers, H17 main-table cluster
# (literals/consumers/counts; table itself in the D cave),
# H21 pair-table literals (table itself in the E cave).
# Count-only checking was a gap.
DATA_RANGES = {
    0x10158E7E, 0x10158F32,            # zebra NOPs
    0x12013678,                        # tail CRC16 (merged tail)
    0x10405E84, 0x10406B28, 0x10407478,  # icon literals
    0x102FA09C, 0x102FEA5C, 0x1037AB34, 0x1041E6D4,  # disp lits
    0x102F5A36, 0x102FE8AE, 0x1036A89C, 0x1037A8F6,  # disp counts
    0x114D3518,                        # descriptor deps+source ptrs
    0x10331BAC, 0x10331E74,            # H17 main table literals
    0x103314F2, 0x1033166C, 0x10331E3A,  # H17 consumers
    0x103316A6, 0x1033192E, 0x10331CCA,  # H17 counts 109->119
    0x102FE7E6, 0x102FE7F8, 0x1037B238,  # H17 counts cont.
    0x102FEA48, 0x1037B3BC,            # H21 pair table literals
}
DATA_DIFFS = len(DATA_RANGES)
CAVES = [(0x1002D884, 0x10030000), (0x10D30840, 0x10D32C00),
         (0x10D49704, 0x10D4A000),
         (0x1115B632, 0x1115BF28),  # D cave main+preset+clamp+trig
         (0x111F9896, 0x111FA18C),  # E cave pair table
         (0x111E24B6, 0x111E2DB0),  # F cave hud host
         (0x11210C76, 0x11211570),  # G cave lamp host
         (0x111CB0D6, 0x111CB9D0)]  # H cave wide-af host


def dis(buf, addr, n):
    return list(md.disasm(buf[addr - BASE:addr - BASE + n], addr))


def whole_insns(addr, length):
    """Covered stock bytes decode to exactly `length` of insns."""
    total = 0
    for i in dis(stock, addr, length + 4):
        total += i.size
        if total >= length:
            return total == length
    return False


def branch_targets_in_caves(target):
    """All b/bl/bx targets reachable in cave code (linear scan)."""
    out = set()
    # caves mix code/data; linear disasm desyncs, so decode a
    # single insn at every 2B offset (presence check only --
    # the table above is the audited claim, this catches typos)
    for lo, hi in CAVES:
        for addr in range(lo, hi - 4, 2):
            for i in dis(new, addr, 4):
                if i.mnemonic in ("b", "b.w", "bl") and "#" in i.op_str:
                    try:
                        out.add(int(i.op_str.split("#")[1], 16))
                    except ValueError:
                        pass
                break
    # literal-pool re-entries (ldr ip,lit; bx ip with
    # lit = target|1 in E/D cave pools)
    for lo, hi in CAVES:
        for addr in range(lo, hi - 4, 2):
            w = int.from_bytes(new[addr - BASE:addr - BASE + 4],
                               "little")
            if w & 1:
                out.add(w & ~1)
    # movw/movt/bx re-entries (preset frag in the D cave is
    # outside bl range of its stock target): presence check
    # for an adjacent movw+movt pair building target|1.
    for lo, hi in CAVES:
        for addr in range(lo, hi - 8, 2):
            pair = list(dis(new, addr, 8))
            if len(pair) < 2:
                continue
            a, b = pair[0], pair[1]
            if a.size == 4 and a.mnemonic == "movw" \
                    and b.mnemonic == "movt":
                try:
                    ra, ia = a.op_str.split(", #")
                    rb, ib = b.op_str.split(", #")
                    if ra == rb:
                        out.add((int(ib, 16) << 16
                                 | int(ia, 16)) & ~1)
                except ValueError:
                    pass
    return out


def main():
    fails = []
    # 1. Enumerate diff ranges; every non-cave range must be a
    #    listed site or a known data diff.
    ranges, s = [], None
    for i in range(len(stock)):
        if stock[i] != new[i]:
            if s is None:
                s = i
        elif s is not None:
            ranges.append((BASE + s, BASE + i))
            s = None
    if s is not None:
        ranges.append((BASE + s, BASE + len(stock)))
    merged = []
    for a, b in ranges:
        if merged and a - merged[-1][1] <= 4:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    unknown = []
    for a, b in merged:
        if any(lo <= a < hi for lo, hi in CAVES):
            continue
        # A site's diff range may start inside the covered bytes
        # (e.g. bne->b differs only in the second byte).
        if any(s <= a and b <= s + length
               for s, length, _k, _r in SITES):
            continue
        unknown.append((a, b))
    print(f"diff ranges {len(merged)}, non-cave non-site "
          f"{len(unknown)} (expect {DATA_DIFFS} data diffs):")
    for a, b in unknown:
        print(f"  data {a:#x}..{b:#x} {b - a}B")
    if {a for a, _b in unknown} != DATA_RANGES:
        fails.append(
            "data diff identity mismatch: extra "
            f"{sorted(hex(a) for a, _ in unknown if a not in DATA_RANGES)}"
            " missing "
            f"{sorted(hex(a) for a in DATA_RANGES if a not in {x for x, _ in unknown})}")

    targets = branch_targets_in_caves(None)
    for site, length, kind, reentry in SITES:
        entry_repl = kind.startswith("ENTRY-REPL")
        whole = whole_insns(site, length)
        status = []
        if not whole and not entry_repl:
            status.append("COVERED BYTES SPLIT AN INSTRUCTION")
        if entry_repl and whole:
            status.append("flagged entry-repl but whole (recheck)")
        if reentry is not None and reentry not in targets \
                and not kind.startswith("inline"):
            status.append(f"no cave branch to re-entry {reentry:#x}")
        # Apex-specific: pass path must contain stock ldrd and
        # branch entry+6, never entry+2/+4.
        if site in (0x101C486E, 0x1011C14A):
            if site + 2 in targets or site + 4 in targets:
                status.append("branch into covered ldrd tail")
        if site == 0x101C4790 and site + 2 in targets:
            status.append("branch into covered ldr-literal tail")
        print(f"{site:#x} len={length} whole={whole} {kind}"
              + (f"  FAIL: {'; '.join(status)}" if status else "  ok"))
        fails += [f"{site:#x}: {s}" for s in status]

    # Input setter literal must point at input_publish
    # (manifest symbol, thumb bit set).
    import json as _json
    import struct as _struct
    _man = _json.loads((BUILD / "loader-manifest.json").read_text())
    _pub = int(_man["symbols"]["input_publish"], 16)
    _lit = _struct.unpack_from("<I", new, 0x101B63E6 - BASE + 14)[0]
    _ok = _lit == (_pub | 1)
    print(f"0x101b63e6 literal {_lit:#x} -> input_publish "
          f"{_pub:#x}" + ("  ok" if _ok else "  FAIL"))
    if not _ok:
        fails.append("input setter literal != input_publish|1")
    _wrap = int(_man["symbols"]["shutter_wrap"], 16)
    _slit = _struct.unpack_from("<I", new,
                                0x10205BF8 - BASE + 10)[0]
    _sok = _slit == (_wrap | 1)
    print(f"0x10205bf8 literal {_slit:#x} -> shutter_wrap "
          f"{_wrap:#x}" + ("  ok" if _sok else "  FAIL"))
    if not _sok:
        fails.append("shutter literal != shutter_wrap|1")

    # Removed diag hooks must be stock in the EG image:
    # dispatcher entry counter (be70) and the H19 DSID
    # write-trace funnels.  Covered bytes were the stock
    # push.w at each site (whole instruction).
    stock_sites = [
        (0x1017BE70, "2de9f047", "dispatcher entry (be70)"),
        (0x101D7FEA, "2de9f047", "DSID batch funnel (H19)"),
        (0x101D7F02, "2de9f047", "DSID single funnel (H19)"),
    ]
    for site, stock_hex, label in stock_sites:
        want = bytes.fromhex(stock_hex)
        cur = new[site - BASE:site - BASE + len(want)]
        ok = cur == want == stock[site - BASE:site - BASE
                                  + len(want)] \
            and whole_insns(site, len(want))
        print(f"{site:#x} len={len(want)} removed diag hook "
              f"stock ({label})" + ("  ok" if ok
                                     else "  FAIL: not stock"))
        if not ok:
            fails.append(f"{site:#x}: {label} not stock")

    if fails:
        print("\nAUDIT FAIL:")
        for f in fails:
            print(" ", f)
        return 1
    print(f"\nAUDIT PASS: {len(SITES)} hook sites + input/shutter literals "
          f"+ {len(stock_sites)} removed-diag stock sites, "
          f"{len(unknown)} data diffs, caves excluded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
