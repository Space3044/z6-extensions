#!/usr/bin/env python3
"""REMOTE.PATCH Unicorn test. Logic/relocation/call shape only;
Unicorn is not the camera (Bluetooth task, card, standby untested).

v11: the card log is gone, so nothing here reads log lines.  Every
branch the log used to prove is asserted through behaviour and
state instead: stock posts/stop calls/adv stops, key edges and
their times (200 ms hold, focus wait, MF no-wait, >=700 ms cycle),
package state words (sw_phase/own/waiting/queue/ready_at/...),
settings-GET counts (3 per capture examined, which separates
"queue cleared" from "single shot dropped"), worker signals
(persistent wake), timer intervals, and the file-operation record
(REMOTE.LOG never appears; the only file ever touched is
REMOTE.CFG, checked for every Sim at the end).  What is genuinely
lost with the log: the diagnostic payloads themselves (stock
snapshot bytes, stage timings, focus-outcome codes as codes --
the outcomes are still separated by their timing), and the
64 KiB log cap / ring-capacity cases, which no longer exist.
"""
import binascii, json, struct, sys
from pathlib import Path
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
    UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
    UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_SP)

BASE, LINK, STACK, RET = 0xC3000000, 0x20000000, 0xC3300000, 0xC3F00000
CELL, STOCK = 0xC28216E8, 0x1029F38F
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import BUILD, PKGS  # noqa: E402
MAN = json.loads((BUILD / "loader-manifest.json").read_text())
REG = int(MAN["menu_host"]["register"], 16)
REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
S = BASE + 0x100
CFG, LOG = "A:\\Z6\\REMOTE.CFG", "A:\\Z6\\REMOTE.LOG"
ALL_SIMS = []
# package state words (remote_pkg.py state map + remote_features.c Rm
# at +0x360; layout deliberately uncompressed in v11)
OFF = dict(pending=0x14, enabled=0x360, shot_seq=0x368, cap=0x370,
           capturing=0x374, start=0x378, stop_p=0x37C, waiting=0x380,
           own=0x384, tried=0x388, stopping=0x3D0, phase=0x3DC,
           tick_ms=0x3F4, rescues=0x3F8, restored=0x404, ever_up=0x410,
           recoveries=0x414, q_head=0x420, q_tail=0x424, ready_at=0x428,
           ready_valid=0x42C)
def st(c, k): return c.r32(S + OFF[k])
def queue(c): return st(c, "q_head") - st(c, "q_tail")
def holds(c):
    """full-press hold of every shot, from edge times"""
    on, out = None, []
    for t, i, v in c.edge_times:
        if (i, v) == (0x22, 1): on = t
        elif (i, v) == (0x22, 0) and on is not None: out.append(t - on); on = None
    return out
def half_to_full(c):
    """half-press -> full-press gap of every shot (focus wait)"""
    half, out = None, []
    for t, i, v in c.edge_times:
        if (i, v) == (0x11, 1): half = t
        elif (i, v) == (0x22, 1) and half is not None: out.append(t - half)
    return out
def file_ops(c): return [o for o in c.ops if o[0] in ("open","write","lseek","close")]

def load():
    d = (PKGS / "REMOTE.PATCH").read_bytes()
    magic, fmt, res, link, blen, crc = struct.unpack_from("<4sIIIII", d)
    assert (magic, fmt, link, res) == (b"Z6LP", 1, LINK, MAN["resident_id"])
    assert len(d) == 24 + blen and binascii.crc32(d[24:]) & 0xFFFFFFFF == crc
    secs, o = {}, 24
    while o < 24 + blen:
        t, v, ln = struct.unpack_from("<HHI", d, o); secs[t] = d[o+8:o+8+ln]; o += 8 + ln
    assert sorted(secs) == [1,2,3,4,5]
    assert struct.unpack_from("<I", secs[3])[0] == 0          # zero EDITS
    assert struct.unpack_from("<II", secs[4]) == (1, 0)
    assert struct.unpack_from("<II", secs[5]) == (0x52454D31, 11)   # v11, no log
    tail = bytearray(secs[1]); n, = struct.unpack_from("<I", secs[2])
    delta = BASE - LINK
    for r in struct.unpack_from(f"<{n}I", secs[2], 4):
        typ, off = r >> 28, r & 0x0FFFFFFF
        if typ == 0:
            w, = struct.unpack_from("<I", tail, off)
            struct.pack_into("<I", tail, off, (w + delta) & 0xFFFFFFFF)
        else:
            r2, r3 = struct.unpack_from("<HH", tail, off)
            imm = ((r2&15)<<12)|(((r2>>10)&1)<<11)|(((r3>>12)&7)<<8)|(r3&255)
            imm = (imm + (delta >> 16)) & 0xFFFF
            r2 = (r2 & 0xFBE0)|(imm>>12)|(((imm>>11)&1)<<10)
            r3 = (r3 & 0x8F00)|(((imm>>8)&7)<<12)|(imm&255)
            struct.pack_into("<HH", tail, off, r2, r3)
    return bytes(tail)

class Sim:
    def __init__(self):
        self.time, self.files, self.fds, self.stock_calls = 10000, {}, {}, []
        self.timer = None; self.bad = []; self.desc = None
        self.posts = []; self.stop_calls = []; self.bare = []; self.adv_stops = []; self.inits = 0; self.init_block = False
        self.releases = []; self.settings = {}; self.release_ret = 0
        self.start_ret = 1; self.cap_done = True
        # v8 假开关边沿处理: 半按对焦/全按变忙回闲 (深测 key-sim host)
        self.edges = []; self.key_shots = 0
        self.key_focus = True; self.key_accept = False; self.key_idle = True
        self.full_times = []   # v9 真机形态: CAPST 按键路径不动
        self.ev = {}; self.user_on_half = None; self.ops = []  # file/edge order
        self.signals = 0; self.gets = 0; self.edge_times = []
        self.delay_hook = None; self.seeded_log = False
        ALL_SIMS.append(self)
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for a, n in [(0x10000000,0x2000000),(0xC1000000,0x1000000),
                     (0xC2000000,0x1000000),(0xC3000000,0x1000000)]:
            uc.mem_map(a, n)
        uc.mem_write(BASE, load())
        # Hooks are range-limited on purpose.  Unicorn 2.1.4 with a
        # CODE hook plus a MEM_WRITE hook hitting the same block
        # mis-executes an IT block followed by a short conditional
        # branch (isolated 2026-12-19: beq lands 4 bytes late, so
        # the v11 OFF transition skipped a movw and stored to
        # 0xC2820000; the encoding and Cortex-M7 semantics are
        # correct, and either hook alone is fine).  Mocks are all
        # stock firmware addresses, and bad writes are by definition
        # outside package RAM/stack, so nothing is lost.
        uc.hook_add(UC_HOOK_CODE, self._code,
                    begin=0x10000000, end=0x11FFFFFF)
        for lo, hi in [(0x10000000, 0x11FFFFFF), (0xC1000000, 0xC2FFFFFF),
                       (0xC3400000, 0xC3FFFFFF)]:
            uc.hook_add(UC_HOOK_MEM_WRITE, self._write, begin=lo, end=hi)
        self.mocks = {
            REG: self.m_reg, 0x10408ED8: self.m_timer,
            0x1040904A: lambda: 0, 0x101F6EB2: self.m_clock,
            0x1027DB32: self.m_open, 0x1027DBD8: self.m_fwrite,
            0x1027DB5C: self.m_close, 0x1027DC06: self.m_lseek,
            0x1027DBA8: self.m_fread,
            0x10164A44: lambda: 0xC3200000, 0x101EBD3C: lambda: 0,
            0x10171008: self.m_event, 0x10170BF6: self.m_task,
            0x10170D32: lambda: 0, 0x10170D38: self.m_signal,
            0x10036048: lambda: 0, 0x10052F20: lambda: 0,
            STOCK & ~1: self.m_stock,
            0x102A0A76: lambda: self.posts.append(self.reg(0)),
            0x1029F87C: self.m_stop, 0x104AB46A: self.m_init,
            # v3 bare APIs: traps, v4 must never call them
            0x102DF822: lambda: self.bare.append("start"),
            0x102DF8DE: self.m_adv_stop,
            0x102DBC8C: lambda: self.bare.append("auto"),
            0x102DF714: lambda: self.bare.append("power"),
            0x101EEDB4: self.m_release, 0x10060A38: self.m_edge,
            0x10409234: self.m_get,
            0x10170CCA: self.m_delay,
        }
        assert all(0x10000000 <= a <= 0x11FFFFFF for a in self.mocks)
    def w32(self,a,v): self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
    def r32(self,a): return struct.unpack("<I", self.uc.mem_read(a,4))[0]
    def reg(self,i): return self.uc.reg_read(REGS[i])
    def _write(self,uc,acc,addr,size,value,data):
        if not (0xC3000000 <= addr < 0xC3400000 or addr in (CELL, 0xC2821718)):
            self.bad.append((hex(addr), size, hex(value)))
    def _code(self,uc,addr,size,data):
        fn = self.mocks.get(addr)
        if fn is None: return
        uc.reg_write(UC_ARM_REG_R0, (fn() or 0) & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    def call(self, addr, *args):
        uc = self.uc; uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        for i in range(4): uc.reg_write(REGS[i], args[i] if i < len(args) else 0)
        sent = [0x5E170000+i for i in range(4)]
        regs = [UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7]
        for r,v in zip(regs,sent): uc.reg_write(r,v)
        uc.reg_write(UC_ARM_REG_LR, RET|1)
        uc.emu_start(addr|1, RET, count=3000000)
        assert [uc.reg_read(r) for r in regs] == sent, "callee-saved"
        assert not self.bad, self.bad[:5]
        return uc.reg_read(UC_ARM_REG_R0)
    def m_reg(self): self.desc = bytes(self.uc.mem_read(self.reg(0),32)); return 0
    def m_timer(self):
        assert self.timer is None, "double chain"
        self.timer = (self.reg(0), self.reg(1), self.reg(2)); return 1
    def m_clock(self): self.w32(self.reg(0)+4, self.time); return 0
    def m_stock(self):
        self.stock_calls.append(tuple(self.reg(i) for i in range(4))); return 0x1234
    def m_event(self): self.w32(self.reg(0), 0xE1); return 0
    def m_task(self): self.w32(self.reg(0), 0x71); return 0
    def m_close(self):
        fd = self.reg(0); self.ops.append(("close", self.fds[fd][0] if fd in self.fds else fd)); return 0
    def m_open(self):
        p = bytes(self.uc.mem_read(self.reg(0),32)).split(b"\0")[0].decode()
        self.ops.append(("open", p))
        if self.reg(1) in (0,2) and p not in self.files: return -1
        fd = 10 + len(self.fds); self.fds[fd] = [p,0]
        if self.reg(1) == 0x302: self.files[p] = b""
        return fd
    def m_fwrite(self):
        fd,buf,n = self.reg(0),self.reg(1),self.reg(2); p,pos = self.fds[fd]
        self.ops.append(("write", p))
        d = bytearray(self.files[p]); d[pos:pos+n] = bytes(self.uc.mem_read(buf,n))
        self.files[p] = bytes(d); self.fds[fd][1] = pos+n; self.w32(self.reg(3),n); return 0
    def m_fread(self):
        fd,buf,n = self.reg(0),self.reg(1),self.reg(2); p,pos = self.fds[fd]
        d = self.files[p][pos:pos+n]; self.uc.mem_write(buf, d)
        self.fds[fd][1] = pos+len(d); self.w32(self.reg(3), len(d)); return 0
    def m_lseek(self):
        fd = self.reg(0); p = self.fds[fd][0]; self.ops.append(("lseek", p))
        self.fds[fd][1] = len(self.files[p]) if self.reg(2)==2 else 0
        self.w32(self.reg(3), self.fds[fd][1]); return 1
    def m_signal(self): self.signals += 1; return 0
    def m_get(self):
        self.gets += 1; return self.settings.get(self.reg(0), 0)
    def m_delay(self):
        self.time += self.reg(0)
        for k in list(self.ev):
            if self.time >= self.ev[k]:
                del self.ev[k]
                if k == "f": self.uc.mem_write(0xC1F973EC+0x4C, bytes([2]))
                elif k == "b":
                    self.uc.mem_write(0xC18B84E1, bytes([1]))
                    self.uc.mem_write(0xC18B84EE, bytes([3]))
                elif k == "i":
                    self.uc.mem_write(0xC18B84E1, bytes([0]))
                    self.uc.mem_write(0xC18B84EE, bytes([0]))
                elif k == "u": self.w32(0xC1F90DF8, 0x80000000)
        if self.delay_hook: self.delay_hook()
        return 0
    def m_edge(self):
        i, st = self.reg(0), self.reg(1); self.edges.append((i, st))
        self.edge_times.append((self.time, i, st))
        self.ops.append(("edge", i, st))
        SW, MSG = 0xC18B8AF4, 0xC1F973EC
        if i == 0x11:
            self.w32(SW+0x14, st)
            if st:
                self.uc.mem_write(MSG+0x4C, bytes([0])); self.w32(MSG+0x7C, 1)
                if self.key_focus: self.ev["f"] = self.time + 120
                if self.user_on_half is not None:
                    self.ev["u"] = self.time + self.user_on_half
            else: self.w32(MSG+0x7C, 0)
        elif i == 0x22:
            self.w32(SW+0x18, st)
            if st:
                self.key_shots += 1; self.full_times.append(self.time)
                if self.key_accept:
                    self.ev["b"] = self.time + 30
                    if self.key_idle: self.ev["i"] = self.time + 180
        else: raise AssertionError(f"第三开关不许按 {i:#x}")
        return 0
    def m_init(self):
        self.inits += 1
        if self.init_block: self.uc.mem_write(self.reg(0), bytes([2]))
        else: self.w32(0xC2835A40+0x130, 1)
        return 1
    def m_stop(self): self.stop_calls.append((self.reg(0), self.reg(1))); return 1
    def m_adv_stop(self):
        self.adv_stops.append((bytes(self.uc.mem_read(self.reg(0),20)), self.reg(1)))
        return 1
    def m_release(self):
        self.releases.append((bytes(self.uc.mem_read(self.reg(0),20)), self.reg(1)))
        if not self.release_ret and self.cap_done:
            self.w32(S+0x3AC, 0x04100038); self.w32(S+0x3A8, 1)
        return self.release_ret
    def tick(self):
        # 100 ms ON/in-flight, 500 ms OFF idle; advance by the
        # interval the package actually armed
        assert self.timer and self.timer[0] == 0x26 and self.timer[1] in (100, 500), self.timer
        cb = self.timer[2]; ms = self.timer[1]; self.timer = None; self.time += ms
        self.call(cb & ~1)
    def worker(self): self.call(self.r32(0xC3200000+0x2c) & ~1)
    def frame(self, year, mo, d, h, mi, s, tz=0, dst=0):
        a = 0xC31F0000; b = bytearray(20)
        struct.pack_into("<HBBBBB", b, 0, year, mo, d, h, mi, s)
        struct.pack_into("<hH", b, 10, tz, dst)
        struct.pack_into("<I", b, 16, 0xDEAD)
        self.uc.mem_write(a, bytes(b)); return a
    def send(self, *f, **kw):
        a = self.frame(*f, **kw)
        return self.call(self.r32(CELL) & ~1, 0x04050002, a, 0xAABB, 0xCCDD), a

WDC, SVC, AUTH, NAS = 0xC2902CCC, 0xC18E1FA8, 0xC2821710, 0xC2835A40
CODE = (2100, 12, 31, 1, 59, 59)
def toggle(c):
    a = struct.unpack_from("<I", c.desc, 16)[0]; c.call(a & ~1, S)
def run(c, n):
    for _ in range(n): c.tick(); c.worker()
def set_svc(c, svc, s40=0, s41=0):
    for off, v in [(0x20, svc), (0x40, s40), (0x41, s41)]:
        c.uc.mem_write(SVC + off, bytes([v]))
def menu_val(c):
    v = struct.unpack_from("<I", c.desc, 12)[0]
    return bytes(c.uc.mem_read(c.call(v & ~1, S), 4))

# --- callback wrapper / code frames (OFF, then ON counting) --------------
s = Sim()
assert s.call(BASE) == 1                       # INIT, cell still empty
assert s.desc and struct.unpack_from("<H", s.desc, 4)[0] == 360
assert s.r32(CELL) == 0 and s.r32(S+0x10) != 0
s.tick(); assert s.r32(CELL) == 0              # empty cell, no wrap
s.w32(CELL, STOCK); s.tick()
wrapper = s.r32(CELL); assert wrapper not in (0, STOCK)
s.tick(); assert s.r32(CELL) == wrapper        # no double wrap

rc, a = s.send(*CODE)                          # exact code, but OFF
assert rc == 0 and not s.stock_calls and s.r32(a+16) == 0
assert st(s, "shot_seq") == 0                  # OFF: swallowed, not counted
rc, a = s.send(2100,6,15,12,0,0)               # any 2100: still swallowed
assert rc == 0 and not s.stock_calls and s.r32(a+16) == 0
rc, a = s.send(2026,12,18,13,40,0, tz=480)     # normal: stock, args exact
assert rc == 0x1234 and s.stock_calls == [(0x04050002, a, 0xAABB, 0xCCDD)]
rc, a = s.send(2099,12,31,1,59,59)             # old 2099 idea is NOT a code
assert len(s.stock_calls) == 2
rc, a = s.send(2100,12,31,23,59,59)            # hour 23: swallowed, no shot
assert len(s.stock_calls) == 2 and st(s, "shot_seq") == 0
for _ in range(20): s.send(*CODE)              # no ring to fill any more
assert len(s.stock_calls) == 2 and st(s, "shot_seq") == 0
run(s, 5)
assert s.files == {} and s.signals == 0        # OFF idle: no file, no wake

s.w32(CELL, 0); s.tick()                       # Bluetooth off clears cell
assert s.r32(CELL) == 0
s.w32(CELL, 0x1029F387); s.tick()              # other callback: never wrap
assert s.r32(CELL) == 0x1029F387
s.w32(CELL, STOCK); s.tick()                   # re-registration re-wrapped
assert s.r32(CELL) == wrapper

toggle(s); s.tick()                            # ON: exact code counts, by number
for _ in range(3): s.send(*CODE)
s.send(2100,12,31,2,59,59); s.send(2100,12,31,1,59,58)
s.send(2100,11,31,1,59,59); s.send(2026,12,18,13,40,0, tz=480)
assert st(s, "shot_seq") == 3 and len(s.stock_calls) == 3
s.tick()
assert queue(s) == 3 and st(s, "cap") == 1 and s.signals >= 1
toggle(s); s.tick()                            # OFF clears queue + pending
assert queue(s) == 0 and st(s, "cap") == 0
assert menu_val(s) == b"OFF\0" and LOG not in s.files
print("REMOTE wrapper/code-frame unicorn OK (no log, OFF never wakes)")

# --- stock globals are read for gates only, never snapshotted ------------
# (v2 B-line log retired in v11.)  The bad-write hook fails any write
# outside our RAM + CELL + auth allow, so flapping every stock field
# below also proves stock globals are never written; no file and no
# worker signal may come out of it either.
b = Sim(); assert b.call(BASE) == 1
def b8(a, v): b.uc.mem_write(a, bytes([v]))
b.w32(WDC + 0x2E4, 0xC2910000); b8(WDC + 0x304, 1)
b8(SVC + 0x20, 6); b8(SVC + 0x40, 2); b.w32(AUTH + 0x40, 0x11112222)
b.w32(CELL, STOCK); b.tick()
assert b.r32(CELL) not in (0, STOCK) and b.timer[1] == 500   # OFF idle
b.w32(WDC + 0x2F4, 1); b8(WDC + 0x304, 0)      # pairing page shape
b.w32(AUTH + 8, 1); b8(SVC + 0x20, 3); run(b, 5)
assert b.r32(AUTH+8) == 1                      # OFF from boot: untouched
for i in range(230):                           # flapping field, v2 cap case
    b8(SVC + 0x41, i & 1); b8(WDC + 0x2E9, i % 10); b.tick(); b.worker()
rc, _a = b.send(*CODE); b.tick()
assert rc == 0 and not b.stock_calls and st(b, "shot_seq") == 0
assert b.files == {} and b.signals == 0 and not b.posts and not b.bare
print("REMOTE stock-globals read-only unicorn OK")


# --- bring-up + shutter ---------------------------------------------------
def fresh():
    c = Sim(); assert c.call(BASE) == 1
    c.w32(WDC + 0x2E4, 0xC2910000); c.w32(NAS + 0x130, 1); c.w32(NAS + 0x128, 5)
    c.w32(0xC18B8AF8, 0x11); c.w32(0xC18B8AFC, 0x22); c.w32(0xC18B8B00, 0x33)
    c.uc.mem_write(0xC1F973EC+0x45, bytes([2]))   # AF-C
    c.w32(0xC24CD9C0, 168)                        # Tv24 约 1/128
    c.w32(CELL, STOCK); c.tick()          # wrap
    return c
def stop_cb(c, w0=1, w1=1, kind=0):
    c.uc.mem_write(0xC31E0000, struct.pack("<IIB3x", w0, w1, kind))
    c.call(c.r32(S+0x3C8) & ~1, 0xC31E0000)   # single-arg ptr, v4 shape
def ble_cb(c, res=1, ev=0x040B0007):
    c.w32(0xC31E0100, res)
    c.call(c.r32(S+0x3D8) & ~1, ev, 0xC31E0100)   # (event, &result)
def daily_ok(c):
    run(c, 3); assert len(c.adv_stops) >= 1        # stock stop-adv called
    c.w32(WDC+0x2F4, 0); ble_cb(c, 1); run(c, 3)   # adv cleared, cb result 1
    assert c.posts[-1] == 0x20, c.posts            # state-6 daily door
    set_svc(c, 6, s40=1, s41=1); c.uc.mem_write(WDC+0x304, bytes([1]))
    c.w32(WDC+0x2F4, 1); c.uc.mem_write(WDC+0x2E9, bytes([8])); run(c, 3)
    assert st(c, "phase") == 7                     # daily up, rescue armed
def raise_ok(c):
    toggle(c); run(c, 13)
    assert c.posts == [4], c.posts
    set_svc(c, 1, s41=8); run(c, 5)
    set_svc(c, 6); c.uc.mem_write(WDC+0x304, bytes([2])); run(c, 2)
    assert st(c, "waiting") == 1 and st(c, "own") == 1   # up, not adv yet
    assert st(c, "ever_up") == 0 and st(c, "phase") == 0
    c.w32(WDC+0x2F4, 1); run(c, 3)
    assert st(c, "waiting") == 0 and st(c, "ever_up") == 1
    daily_ok(c)

c = fresh()
run(c, 30)                                # OFF: never post/allow/shoot
c.send(*CODE); run(c, 5)
assert not c.posts and not c.releases and c.r32(AUTH+8) == 0
toggle(c)
run(c, 9); assert not c.posts             # 1s stable first
run(c, 4)
assert c.posts == [4] and not c.bare      # one slow event, no bare APIs
assert c.inits == 0 and st(c, "tried") == 1 and st(c, "waiting") == 1
assert c.r32(AUTH+8) == 1
set_svc(c, 1, s41=8); run(c, 50); assert c.posts == [4]   # waiting: no re-post
set_svc(c, 6); c.uc.mem_write(WDC+0x304, bytes([2])); run(c, 2)
c.w32(WDC+0x2F4, 1); run(c, 3)
assert st(c, "own") == 1 and st(c, "ever_up") == 1   # svc6 adv1 mod2 = raised
daily_ok(c); assert c.posts == [4, 0x20] and len(c.adv_stops) == 1
assert c.adv_stops[0][0] == bytes(20)      # zeroed ignored arg
c.w32(AUTH+8, 0); c.tick(); assert c.r32(AUTH+8) == 1

# capture: CAPST 不动 (真机形态), 固定持有 + 排队.  Focus outcomes
# are separated by half->full time now, not by a log code.
c.send(*CODE); c.tick(); c.worker()
assert c.key_shots == 1 and not c.releases          # 直接请求退役
assert c.edges == [(0x11,1),(0x22,1),(0x22,0),(0x11,0)], c.edges
assert holds(c) == [200], holds(c)                  # 全按固定持有 200ms
assert 100 <= half_to_full(c)[0] < 500              # 合焦 (假对焦 120ms)
assert st(c, "ready_valid") == 1 and st(c, "ready_at") == c.full_times[0] + 700
c.send(2100,12,31,2,59,59); run(c, 3)
assert c.key_shots == 1                             # 非暗号不拍
for _ in range(3): c.send(*CODE)                    # 连发三次
c.tick(); c.worker(); assert c.key_shots == 4, c.key_shots   # 三张不丢
d = [y-x for x,y in zip(c.full_times, c.full_times[1:])]
assert all(x >= 700 for x in d), d                  # 张间隔门
assert holds(c) == [200]*4
for _ in range(6): c.send(*CODE)                    # 队列至多 4
c.tick(); assert queue(c) == 4 and st(c, "cap") == 1 # 超出两发丢弃
c.worker(); assert c.key_shots == 8, c.key_shots and queue(c) == 0
n0 = c.key_shots
# Gate cases: 3 settings GETs per capture examined, so GET count
# separates "single shot dropped, queue continues" (2 codes = 6)
# from "queue cleared" (3 codes = 3).
c.settings[0x208] = 1                               # 每张复查单张
g0 = c.gets
for _ in range(2): c.send(*CODE)
c.tick(); c.worker()
assert c.key_shots == n0 and c.gets - g0 == 6 and queue(c) == 0
c.settings.clear(); c.uc.mem_write(0xC24CC980, bytes([1]))   # 视频: 清队列
g0 = c.gets
for _ in range(3): c.send(*CODE)
c.tick(); c.worker()
assert c.key_shots == n0 and c.gets - g0 == 3 and queue(c) == 0
c.uc.mem_write(0xC24CC980, bytes([0])); c.w32(0xC23766A8, 0x1234)  # 准入
g0 = c.gets
for _ in range(2): c.send(*CODE)
c.tick(); c.worker()
assert c.key_shots == n0 and c.gets - g0 == 6
c.w32(0xC23766A8, 0); c.w32(0xC24CD9E4, 1)          # Bulb/Time 拒
g0 = c.gets; e0 = len(c.edges)
for _ in range(2): c.send(*CODE)
c.tick(); c.worker()
assert c.key_shots == n0 and c.gets - g0 == 6 and len(c.edges) == e0
c.w32(0xC24CD9E4, 0); c.w32(0xC1F90DF8, 0x80000000)  # 用户半按着: 清队列
g0 = c.gets; n = len(c.edges)
for _ in range(3): c.send(*CODE)
c.tick(); c.worker()
assert c.key_shots == n0 and len(c.edges) == n and c.gets - g0 == 3
c.w32(0xC1F90DF8, 0)
c.uc.mem_write(0xC1F973EC+0x45, bytes([0]))         # MF: 不等对焦
c.send(*CODE); c.tick(); c.worker()
assert c.key_shots == n0+1 and half_to_full(c)[-1] == 0, half_to_full(c)
c.uc.mem_write(0xC1F973EC+0x45, bytes([2])); c.key_focus = False
c.send(*CODE); c.tick(); c.worker()                 # 2s 超时照样全按
assert c.key_shots == n0+2 and half_to_full(c)[-1] >= 2000, half_to_full(c)
assert holds(c)[-1] == 200
assert c.r32(0xC18B8AF4+0x14) == 0 and c.r32(0xC18B8AF4+0x18) == 0
c.key_focus = True; c.user_on_half = 50
g0 = c.gets
for _ in range(3): c.send(*CODE)                    # 对焦中接管清队列
c.tick(); c.worker()
assert c.key_shots == n0+2 and c.gets - g0 == 3 and queue(c) == 0
assert c.edges[-1] == (0x11, 1)                     # 不发打架的松开
c.user_on_half = None; c.w32(0xC1F90DF8, 0); c.w32(0xC18B8AF4+0x14, 0)
c.w32(0xC24CD9C0, (-120) & 0xFFFFFFFF)              # 30s 长曝光排队
t0 = len(c.full_times)
for _ in range(2): c.send(*CODE)
c.tick(); c.worker()
assert c.key_shots == n0+4
assert c.full_times[t0+1] - c.full_times[t0] >= 32700, c.full_times[t0:]
assert st(c, "ready_at") == c.full_times[-1] + 32700  # 32s 上界 + 700ms
c.w32(0xC24CD9C0, 168)
c.call(c.r32(S+0x3C4) & ~1, 0x04100038, 7)          # 退役回调桩还在
assert c.r32(S+0x3A8) == 1 and c.r32(S+0x3B0) == 7
print("REMOTE queue/hold/gates unicorn OK")

# connect/disconnect: stock re-advertises (mode 1), we never re-post
c.w32(WDC+0x2F4, 0); c.w32(WDC+0x2F8, 1); run(c, 20)
c.w32(WDC+0x2F8, 0); set_svc(c, 6, s40=1)
c.uc.mem_write(WDC+0x304, bytes([1])); c.w32(WDC+0x2F4, 1); run(c, 30)
assert c.posts == [4, 0x20] and not c.bare

# OFF: stock stop request once, ptr callback, svc 7 -> 0
toggle(c); run(c, 3)
assert c.r32(AUTH+8) == 0 and len(c.stop_calls) == 1 and c.stop_calls[0][0] == 0
assert st(c, "stopping") == 1
set_svc(c, 7, s41=1); c.w32(WDC+0x2F4, 0); stop_cb(c); run(c, 3)
assert c.r32(S+0x39C) == 0 and st(c, "stopping") == 1  # cb flag consumed
set_svc(c, 0); run(c, 30)
assert st(c, "stopping") == 0 and st(c, "own") == 0
assert len(c.stop_calls) == 1 and c.posts == [4, 0x20]
toggle(c); run(c, 13); assert c.posts == [4, 0x20, 4]   # new ON re-arms
print(f"REMOTE bring-up unicorn OK posts={len(c.posts)} stop={len(c.stop_calls)} "
      f"releases={len(c.releases)}")

# power-up failure: back to 0, no retry, no stop; stuck state times out
d = fresh(); toggle(d); run(d, 13); assert d.posts == [4]
set_svc(d, 1, s41=8); run(d, 5); set_svc(d, 0); run(d, 200)
assert d.posts == [4] and st(d, "waiting") == 0 and st(d, "tried") == 1
assert st(d, "own") == 0 and st(d, "ever_up") == 0
toggle(d); run(d, 10); assert not d.stop_calls
toggle(d); run(d, 13); assert d.posts == [4, 4]
set_svc(d, 1, s41=8); run(d, 160)
assert st(d, "waiting") == 0 and d.posts == [4, 4]     # 15s: hands off

# stock already up / mid-transition / pairing: never post, never stop
for svc in (1, 2, 6, 7):
    e = fresh(); set_svc(e, svc, s40=1 if svc == 6 else 0)
    toggle(e); run(e, 40); assert not e.posts, svc
    toggle(e); run(e, 10); assert not e.stop_calls, svc
e = fresh(); set_svc(e, 2, s40=1, s41=3); e.w32(WDC+0x2F4, 1)
e.uc.mem_write(WDC+0x304, bytes([0])); e.w32(AUTH+8, 1)
toggle(e); run(e, 30); assert not e.posts
toggle(e); run(e, 10)
assert not e.stop_calls and e.r32(AUTH+8) == 1   # pairing untouched

# takeover while own: yield, OFF stops nothing, same cycle no re-post
f = fresh(); raise_ok(f)
set_svc(f, 2, s40=1, s41=3); run(f, 3)
assert st(f, "own") == 0
set_svc(f, 0); f.w32(WDC+0x2F4, 0); run(f, 40)
assert f.posts == [4, 0x20]                       # toggle required
toggle(f); run(f, 10); assert not f.stop_calls
# takeover while waiting
h = fresh(); toggle(h); run(h, 13); set_svc(h, 1, s41=8); run(h, 3)
set_svc(h, 2, s40=1, s41=3); run(h, 3)
assert st(h, "waiting") == 0 and st(h, "own") == 0
toggle(h); run(h, 10); assert not h.stop_calls

# stop never reaches 0: hands off after 15s, no second stop
i = fresh(); raise_ok(i); toggle(i); run(i, 3)
assert len(i.stop_calls) == 1 and st(i, "stopping") == 1
run(i, 170)
assert st(i, "stopping") == 0 and st(i, "own") == 0
assert len(i.stop_calls) == 1 and not i.bare
print("REMOTE failure/takeover/stop unicorn OK")

# menu / full-press gates
g = fresh(); toggle(g); g.w32(WDC+0x2F4, 1); run(g, 3)
g.w32(0xC181F930, 0xC31D0000); g.w32(0xC31D0008, 1)
g.w32(0xC31D000C, 0xC31D0100); g.w32(0xC31D0100, 0xC31D0200)
g.w32(0xC31D0200, 0x00010002)             # GUI root = menu: 清队列
g0 = g.gets
for _ in range(3): g.send(*CODE)
g.tick(); g.worker()
assert not g.releases and not g.edges and g.gets - g0 == 3 and queue(g) == 0
g.w32(0xC181F930, 0); g.w32(0xC1F90DF8, 0x40000000)   # full held: 单发丢
g0 = g.gets
for _ in range(2): g.send(*CODE)
g.tick(); g.worker()
assert not g.releases and not g.edges and g.gets - g0 == 6
g.w32(0xC1F90DF8, 0)
g.send(*CODE); g.tick(); g.worker()
assert g.key_shots == 1 and holds(g) == [200]
print("REMOTE gates unicorn OK")

# --- stock init prerequisite + stuck-op refusal ---
j = fresh(); j.w32(NAS+0x130, 0); toggle(j); run(j, 13)
assert j.inits == 1 and j.posts == [4] and st(j, "waiting") == 1
k = fresh(); toggle(k); run(k, 13)
assert k.inits == 0 and k.posts == [4]            # already initialised
m = fresh(); m.w32(NAS+0x130, 0); m.init_block = True; toggle(m); run(m, 40)
assert m.inits == 1 and not m.posts and st(m, "tried") == 1
assert st(m, "waiting") == 0                      # 飞行门挡: 本周期停手
n = fresh(); n.w32(NAS+0x130, 0)
n.uc.mem_write(WDC+0x2E8, bytes([1])); n.uc.mem_write(WDC+0x2E9, bytes([1]))
toggle(n); run(n, 60)                             # v3 stuck-op shape
assert n.inits == 0 and not n.posts and not n.bare and st(n, "tried") == 1
toggle(n); run(n, 10); assert not n.stop_calls
print("REMOTE init/refusal unicorn OK")


# --- 切日常档 -------------------------------------------------------------
def slow_ok(c):
    toggle(c); run(c, 13); assert c.posts == [4]
    set_svc(c, 1, s41=8); run(c, 3)
    set_svc(c, 6); c.uc.mem_write(WDC+0x304, bytes([2]))
    c.uc.mem_write(WDC+0x2E9, bytes([8])); c.w32(WDC+0x2F4, 1); run(c, 3)
    assert st(c, "own") == 1 and st(c, "ever_up") == 1

v = fresh(); slow_ok(v)
assert len(v.adv_stops) == 1 and v.posts == [4]   # stop first, daily not yet
assert st(v, "phase") == 3                        # 等停回调
v.w32(WDC+0x2F4, 0); ble_cb(v, 1); run(v, 3)
assert v.posts == [4, 0x20] and st(v, "phase") == 6   # 已投日常, 等播
set_svc(v, 6, s40=1, s41=1); v.uc.mem_write(WDC+0x304, bytes([1]))
v.w32(WDC+0x2F4, 1); run(v, 5)
assert st(v, "phase") == 7
sig0 = v.signals; run(v, 300)                     # 30s ON settled
assert v.signals == sig0 and v.timer[1] == 100    # 无心跳/无叫醒/恒 100ms
# stock disconnect re-advertise (s40 stays 1 path): we post nothing
v.w32(WDC+0x2F4, 0); v.w32(WDC+0x2F8, 1); run(v, 20)
v.w32(WDC+0x2F8, 0); run(v, 100)                  # s40=1, adv=0: never post
assert v.posts == [4, 0x20]
v.w32(WDC+0x2F4, 1); run(v, 5)
# stock drops s40 and never re-pulls: bounded rescue after 8 s, max 3
for expect in (1, 2, 3):
    set_svc(v, 6, s40=0, s41=1); v.w32(WDC+0x2F4, 0); run(v, 70)
    assert v.posts.count(0x20) == expect, v.posts   # not before 8 s
    run(v, 20); assert v.posts.count(0x20) == expect + 1
    assert st(v, "rescues") == expect
    set_svc(v, 6, s40=1, s41=1); v.w32(WDC+0x2F4, 1); run(v, 5)
set_svc(v, 6, s40=0, s41=1); v.w32(WDC+0x2F4, 0); run(v, 150)
assert v.posts.count(0x20) == 4 and not v.bare      # 3 rescues, then hands off
print("REMOTE daily happy/rescue unicorn OK")

# stop callback failure / timeout / stuck op: hands off, no daily, no retry
w = fresh(); slow_ok(w); assert len(w.adv_stops) == 1
w.w32(WDC+0x2F4, 0); ble_cb(w, 0); run(w, 200)
assert w.posts == [4] and len(w.adv_stops) == 1 and st(w, "phase") == 8
x = fresh(); slow_ok(x); run(x, 360)                # cb never comes: 35 s
assert st(x, "phase") == 8 and x.posts == [4] and len(x.adv_stops) == 1
y = fresh(); toggle(y); run(y, 13); set_svc(y, 1, s41=8); run(y, 3)
set_svc(y, 6); y.uc.mem_write(WDC+0x304, bytes([2]))
y.uc.mem_write(WDC+0x2E8, bytes([1])); y.w32(WDC+0x2F4, 1); run(y, 80)
assert not y.adv_stops and st(y, "phase") == 8     # 操作号不清: 不切

# connected in slow tier: never stop advertising under a connection
z = fresh(); toggle(z); run(z, 13); set_svc(z, 1, s41=8); run(z, 3)
set_svc(z, 6); z.uc.mem_write(WDC+0x304, bytes([2])); z.w32(WDC+0x2F8, 1)
run(z, 50); assert not z.adv_stops and st(z, "phase") == 7

# daily op fails (stp=09): hands off once, no auto retry
q = fresh(); slow_ok(q); q.w32(WDC+0x2F4, 0); ble_cb(q, 1); run(q, 3)
assert q.posts == [4, 0x20]
set_svc(q, 6, s40=1, s41=1); q.uc.mem_write(WDC+0x2E9, bytes([9])); run(q, 200)
assert st(q, "phase") == 8 and q.posts == [4, 0x20] and len(q.adv_stops) == 1

# OFF while waiting for stop callback: stop request only after callback
r = fresh(); slow_ok(r); assert len(r.adv_stops) == 1
toggle(r); run(r, 30); assert not r.stop_calls      # lock may be held: wait
assert st(r, "phase") == 3
r.w32(WDC+0x2F4, 0); ble_cb(r, 1); run(r, 5)
assert len(r.stop_calls) == 1 and r.posts == [4]    # no daily after OFF
set_svc(r, 0); run(r, 10)
assert st(r, "stopping") == 0 and st(r, "own") == 0

# takeover mid-switch: yield, no daily post
t = fresh(); slow_ok(t); t.w32(WDC+0x2F4, 0); ble_cb(t, 1)
set_svc(t, 2, s40=1, s41=3); run(t, 30)
assert t.posts == [4] and not t.stop_calls and st(t, "own") == 0

# ON with stock already up: full rate, nothing pending, no wake at all
u = fresh(); toggle(u); set_svc(u, 6, s40=1)
run(u, 300)                                          # 30 s at 100 ms
assert u.timer[1] == 100 and u.signals == 0 and not u.posts
print("REMOTE daily failure/off/takeover unicorn OK")


# --- REMOTE.CFG / wake restore / stock daily / bounded recovery ----------
def _crc16(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c
def cfg_bytes(v, rsvd=0):
    h = b"Z6RM" + bytes([v, rsvd]); return h + struct.pack(">H", _crc16(h))
assert cfg_bytes(0).hex() == "5a36524d0000f052"
assert cfg_bytes(1).hex() == "5a36524d0100c363"
def fresh_cfg(data):
    c = Sim()
    if data is not None: c.files[CFG] = data
    assert c.call(BASE) == 1
    c.w32(WDC + 0x2E4, 0xC2910000); c.w32(NAS + 0x130, 1)
    c.w32(CELL, STOCK); c.tick()
    return c
def stock_daily(c):
    # v6 real-camera shape: stop-adv -> stock re-pulls daily itself
    # (mod=1 s40=1 adv=1) before the callback is processed
    set_svc(c, 1, s41=8); run(c, 3)
    set_svc(c, 6); c.uc.mem_write(WDC+0x304, bytes([2]))
    c.uc.mem_write(WDC+0x2E9, bytes([8])); c.w32(WDC+0x2F4, 1); run(c, 3)
    assert len(c.adv_stops) >= 1
    set_svc(c, 6, s40=1); c.uc.mem_write(WDC+0x304, bytes([1]))
    c.w32(WDC+0x2F4, 1); ble_cb(c, 1); run(c, 3)
    assert st(c, "phase") == 7              # recognised, no 0x20 sent

# CFG ON at INIT (= standby wake, fresh state): 5 s settle, then v6 chain
a = fresh_cfg(cfg_bytes(1))
assert menu_val(a) == b"ON\0\0"
assert st(a, "enabled") == 1 and st(a, "restored") == 1
run(a, 40); assert not a.posts             # boot settle, not the 1 s gate
run(a, 20); assert a.posts == [4], a.posts
stock_daily(a)
assert a.posts == [4]                      # no 0x20 needed or sent
# disconnect: stock re-advertises, we post nothing (real-camera boot 4)
a.w32(WDC+0x2F4, 0); a.w32(WDC+0x2F8, 1); run(a, 20)
a.w32(WDC+0x2F8, 0); a.w32(WDC+0x2F4, 1); run(a, 30)
assert a.posts == [4] and a.r32(AUTH+8) == 1
# wireless dropped whole while camera stays awake: 8 s stable + 1 s
# gate, full v6 sequence again; failures bounded at 3 per boot
set_svc(a, 0); a.w32(WDC+0x2F4, 0); run(a, 70)
assert a.posts == [4]                      # shutdown window: hands off
run(a, 40); assert a.posts == [4, 4] and st(a, "recoveries") == 1
for expect in (3, 4):
    set_svc(a, 1, s41=8); run(a, 3); set_svc(a, 0); run(a, 130)
    assert len(a.posts) == expect, a.posts
set_svc(a, 1, s41=8); run(a, 3); set_svc(a, 0); run(a, 300)
assert a.posts == [4, 4, 4, 4] and not a.bare
assert st(a, "recoveries") == 3 and st(a, "ever_up") == 0   # 用完停手
toggle(a); run(a, 5); toggle(a); run(a, 15)
assert len(a.posts) == 5                   # manual toggle re-arms
print("REMOTE wake/stock-daily/bounded-recovery unicorn OK")

# valid OFF / missing / corrupt: never auto-start, boot rewrites nothing
o = fresh_cfg(cfg_bytes(0)); run(o, 100)
assert not o.posts and menu_val(o) == b"OFF\0"
assert st(o, "enabled") == 0 and st(o, "restored") == 0 and o.signals == 0
toggle(o); run(o, 13); assert o.posts == [4]   # manual ON: plain 1 s gate
assert o.files[CFG] == cfg_bytes(1)            # toggle persisted ON
toggle(o); assert o.files[CFG] == cfg_bytes(0) # and OFF, exact bytes
for bad in (b"Z6RM\x01\x00\x00\x00", cfg_bytes(1)[:6], cfg_bytes(2),
            b"XXXX" + cfg_bytes(1)[4:], b""):
    q = fresh_cfg(bad); run(q, 100)
    assert not q.posts and menu_val(q) == b"OFF\0", bad
    assert q.files[CFG] == bad                 # untouched at boot
    assert st(q, "enabled") == 0 and st(q, "restored") == 0
m2 = fresh_cfg(None); run(m2, 100)
assert not m2.posts and CFG not in m2.files    # first use: OFF, no file
# reserved byte nonzero with good CRC still reads (SLOW convention)
r2 = fresh_cfg(cfg_bytes(1, 0x5A)); run(r2, 70); assert r2.posts == [4]
print("REMOTE cfg off/corrupt/toggle-write unicorn OK")

# auto-restore failures stay bounded: airplane gate / stuck op
g2 = fresh_cfg(cfg_bytes(1)); g2.w32(NAS+0x130, 0); g2.init_block = True
run(g2, 300)
assert g2.inits == 1 and not g2.posts and st(g2, "tried") == 1
h2 = fresh_cfg(cfg_bytes(1)); h2.uc.mem_write(WDC+0x2E8, bytes([1]))
run(h2, 300)
assert not h2.posts and not h2.bare and st(h2, "tried") == 1
# recovery never fights pairing / nonzero op
p2 = fresh_cfg(cfg_bytes(1)); run(p2, 60); assert p2.posts == [4]
stock_daily(p2)
set_svc(p2, 2, s40=1, s41=3); p2.uc.mem_write(WDC+0x304, bytes([0]))
run(p2, 200); assert p2.posts == [4]           # pairing: no recovery
set_svc(p2, 0); p2.w32(WDC+0x2F4, 0)
p2.uc.mem_write(WDC+0x2E8, bytes([2])); run(p2, 200)
assert p2.posts == [4]                         # op held: no recovery
p2.uc.mem_write(WDC+0x2E8, bytes([0])); run(p2, 120)
assert p2.posts == [4, 4]                      # clean + stable: one re-raise
# user OFF is final: no in-life recovery, CFG OFF
toggle(p2); run(p2, 5); set_svc(p2, 0); run(p2, 200)
assert p2.posts == [4, 4] and p2.files[CFG] == cfg_bytes(0)
print("REMOTE auto-failure/pairing/off-final unicorn OK")


# --- v11: persistent wake (the log ring used to re-signal) ---------------
# Each case drops the signal the edge tick sent (pending bit cleared,
# or no worker at all) and proves the next tick sends it again; an
# edge-only wake would strand the work forever.
def drop_signal(c): c.w32(S + OFF["pending"], 0)

# worker not created yet: start pending survives, fires once it exists
wk = fresh(); wptr = wk.r32(S+0x10); wk.w32(S+0x10, 0)
wk.w32(S + OFF["enabled"], 1)              # menu action would recreate it
for _ in range(30): wk.tick()
assert st(wk, "start") == 1 and wk.signals == 0 and not wk.posts
wk.w32(S+0x10, wptr); wk.tick()
assert wk.signals == 1 and st(wk, "pending") == 1
wk.worker(); assert wk.posts == [4] and st(wk, "start") == 0

# capture pending, signal lost
cp = fresh(); toggle(cp); cp.tick()
cp.send(*CODE); cp.tick()
assert st(cp, "cap") == 1 and st(cp, "pending") == 1
drop_signal(cp); cp.tick()
assert st(cp, "pending") == 1              # re-signalled, not stranded
cp.worker(); assert cp.key_shots == 1 and st(cp, "cap") == 0
run(cp, 3)
assert st(cp, "pending") == 0              # work done: no busy wake

# stop pending, signal lost
sp = fresh(); raise_ok(sp); toggle(sp); sp.tick()
assert st(sp, "stop_p") == 1 and st(sp, "pending") == 1
drop_signal(sp); sp.tick()
assert st(sp, "pending") == 1
sp.worker(); assert len(sp.stop_calls) == 1 and st(sp, "stop_p") == 0

# sw_phase 2 (stop-adv) and 5 (daily post), signal lost each time
sw = fresh(); toggle(sw); run(sw, 13); assert sw.posts == [4]
set_svc(sw, 1, s41=8); run(sw, 3)
set_svc(sw, 6); sw.uc.mem_write(WDC+0x304, bytes([2])); sw.w32(WDC+0x2F4, 1)
sw.tick()                                  # ticks only: worker not run
assert st(sw, "phase") == 2 and not sw.adv_stops and st(sw, "pending") == 1
drop_signal(sw); sw.tick(); assert st(sw, "pending") == 1
sw.worker(); assert len(sw.adv_stops) == 1 and st(sw, "phase") == 3
sw.w32(WDC+0x2F4, 0); ble_cb(sw, 1); sw.tick()
assert st(sw, "phase") == 5 and sw.posts == [4] and st(sw, "pending") == 1
drop_signal(sw); sw.tick(); assert st(sw, "pending") == 1
sw.worker(); assert sw.posts == [4, 0x20] and st(sw, "phase") == 6

# code arriving mid-capture (wrapper only bumps shot_seq): the next
# tick queues and wakes it, cycle gate still applies
mc = fresh(); raise_ok(mc)
def _mid():
    if mc.key_shots == 1 and st(mc, "shot_seq") == 1:
        assert st(mc, "capturing") == 1
        mc.w32(S + OFF["shot_seq"], 2)     # as the BT wrapper would
mc.delay_hook = _mid
mc.send(*CODE); mc.tick(); mc.worker()
assert mc.key_shots == 1 and st(mc, "shot_seq") == 2
mc.delay_hook = None; mc.tick()
assert st(mc, "cap") == 1 and st(mc, "pending") == 1
mc.worker()
assert mc.key_shots == 2 and mc.full_times[1] - mc.full_times[0] >= 700
print("REMOTE v11 persistent-wake unicorn OK")


# --- OFF idle 500 ms / zero card I/O around the shutter ------------------
w2 = fresh()
assert w2.timer[1] == 500, w2.timer          # fresh() ticked once, OFF idle
w2.tick(); assert w2.timer[1] == 500
w2.w32(CELL, STOCK); w2.tick()               # wrap still happens OFF
assert w2.r32(CELL) != STOCK and w2.timer[1] == 500
toggle(w2); w2.tick(); assert w2.timer[1] == 100   # ON: full rate again
x2 = fresh(); raise_ok(x2); toggle(x2); x2.tick()
assert x2.timer[1] == 100                    # own/stop pending: no slowdown
run(x2, 3); assert len(x2.stop_calls) == 1 and x2.timer[1] == 100
set_svc(x2, 0); x2.w32(WDC+0x2F4, 0); run(x2, 3)
assert x2.timer[1] == 500                    # settled OFF: idle rate

# single shot and four queued: no card I/O at all, before or after
y2 = fresh(); raise_ok(y2)
y2.send(*CODE); y2.tick(); y2.ops.clear(); y2.worker()
assert y2.key_shots == 1 and not file_ops(y2), y2.ops
assert holds(y2) == [200]
t0 = len(y2.full_times)
for _ in range(4): y2.send(*CODE)
y2.tick(); y2.ops.clear(); y2.worker()
assert y2.key_shots == 5 and not file_ops(y2), y2.ops
assert holds(y2) == [200]*5                  # 200 ms hold, every shot
d = [bb-aa for aa, bb in zip(y2.full_times[t0:], y2.full_times[t0+1:])]
assert len(d) == 3 and all(v >= 700 for v in d), d
for _ in range(6): y2.send(*CODE)            # queue still max 4
y2.tick(); assert queue(y2) == 4
y2.worker(); assert y2.key_shots == 9

# an old log on the card is left exactly alone
z2 = fresh(); z2.files[LOG] = b"x" * 65536; z2.seeded_log = True
raise_ok(z2); z2.send(*CODE); run(z2, 3)
assert z2.key_shots == 1 and z2.files[LOG] == b"x" * 65536
assert not [o for o in z2.ops if len(o) > 1 and o[1] == LOG]
print("REMOTE off-idle/zero-card-io unicorn OK")

# --- whole-suite file discipline ------------------------------------------
for c in ALL_SIMS:
    paths = {o[1] for o in file_ops(c)}
    assert paths <= {CFG}, paths             # CFG is the only file touched
    assert c.seeded_log or LOG not in c.files
    assert not c.bare                        # bare low-level APIs never called
print(f"REMOTE v11 unicorn OK sims={len(ALL_SIMS)} "
      f"(REMOTE.LOG never created/opened; CFG only)")
