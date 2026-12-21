#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AF.PATCH Unicorn 测试: 真包校验 (包头/CRC/段/零 EDITS) +
loader 语义重定位装载 + mock 宿主/原厂 API, 跑 INIT/真子菜单
(组 4 六行陷阱/自动最后 + 组 5/6 嵌套注册/{zh,en} 标签表/
入口调 menu_sub_open 组+标题/八个多值 choice 列表全档位
中英标签+星号+选定落盘+返回不改/裸 ON/OFF 值/拨开关落盘/陷阱/自动
上膛-释放-解除/互斥/各自连拍张数+旧配置迁移/主行空白-TRAP-AUTO/
worker 重试/callee-saved/主行 fallback 无副作用)/AF.CFG 回读/
定时器链, 外加真功能全链: 样式表绿/恢复、距离 HUD、AF-C
请求->咬住->松手退出、3D 标志、视频门; v15/v16: 启动方式
两档 (无半按档/旧配置映射/AF-ON 点按开关/半按只取消/按模式
解除提示), 日志整套去掉 -- 陷阱/自动/跟踪都不新建也不改
AF.LOG/AUTO.LOG, 拍摄照常.
写钩子断言原厂内存只写样式表与交接标志两处, 宿主内存一字不写.
宿主地址/resident 读 manifest 不写死 (test_paths 的 loader 构建
目录与包测试副本; AF_MANIFEST/AF_PATCH/AF_RESIDENT 可覆盖: 本测试 mock register_sub/sub_open/choice_open 只记
描述符, 五个列表函数真跑; 真宿主进页/嵌套+列表翻页归
test_af_menu_integration 与 loader 的 nested 测试).

只证逻辑/重定位/调用形态. 不证真机: 组 4 真注册/进页/留页刷新
(整合测试跑真 menu host 另核)、渲染、INIT 起链、直调推进、
交接命中、HUD 版面、待机耗电. Unicorn 不是相机.
运行: 经 tests/run.sh, 或在设好 Z6_BUILD_DIR/Z6_PACKAGE_TEST_DIR
后直接 python3 test_af_unicorn.py (包取测试副本, base resident).
"""
import binascii
import json
import os
import struct
import sys
from pathlib import Path

from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE,
                     UC_MODE_THUMB, Uc)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_SP)

BASE, LINK = 0xC3000000, 0x20000000
STACK, RET = 0xC3300000, 0xC3F00000
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_paths import BUILD, PKGS  # noqa: E402
_MP = Path(os.environ.get("AF_MANIFEST", BUILD / "loader-manifest.json"))
_MAN = json.loads(_MP.read_text())
_RES = int(os.environ["AF_RESIDENT"], 0) if "AF_RESIDENT" in os.environ \
    else _MAN["resident_id"]
assert _MAN["menu_host"]["max_sub_groups"] >= 5
REG = int(_MAN["menu_host"]["register"], 16)
REG_SUB = int(_MAN["menu_host"]["register_sub"], 16)
SUB_OPEN = int(_MAN["menu_host"]["sub_open"], 16)
CHOICE_OPEN = int(_MAN["menu_host"]["choice_open"], 16)
WIDE_SET = int(_MAN["wide_af"]["set"], 16)
# 取景灰度帧已搬入 AF 包 (af_lv.c.inc): 真包换七个 RAM 槽,
# 测试合成识别 job 喂槽里的钩子, 只 mock 原厂关联函数
LV_SLOTS = (0xC18BA410, 0xC18BA8F8, 0xC18BB74C, 0xC18BB010,
            0xC18BBD28, 0xC18BC94C, 0xC18BC210)
LV_DESCS = (0xC18BA89C, 0xC18BAFB4, 0xC18BBCCC, 0xC18BB6CC,
            0xC18BC1B4, 0xC18BCECC, 0xC18BC8CC)
LV_STOCK = 0x100B9469
HUD = {k: int(_MAN["hud"][k], 16)
       for k in ("show", "update", "clear", "version", "state")}
PKG = Path(os.environ.get("AF_PATCH", PKGS / "AF.PATCH"))
CFG = "A:\\Z6\\AF.CFG"
CELLS = ([(6, c, 0x0104) for c in (1, 2, 3, 4)]
         + [(6, c, 0x0105) for c in (6, 7, 8)]
         + [(7, c, 0x0101) for c in (1, 2, 3, 4)]
         + [(7, c, 0x0100) for c in (6, 7, 8)]
         + [(8, c, 0x0101) for c in (1, 2, 3, 4, 5)]
         + [(8, c, 0x0100) for c in (6, 7, 8)])
REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 \
                else (crc << 1) & 0xFFFF
    return crc


def load_pkg(expect_resident=_RES):
    d = PKG.read_bytes()
    magic, fmt, res, link, blen, crc = struct.unpack_from("<4sIIIII", d)
    assert (magic, fmt, link) == (b"Z6LP", 1, LINK), (magic, fmt, link)
    assert res == expect_resident, hex(res)
    assert len(d) == 24 + blen
    assert binascii.crc32(d[24:]) & 0xFFFFFFFF == crc, "body CRC32"
    secs, o = {}, 24
    while o < 24 + blen:
        t, v, ln = struct.unpack_from("<HHI", d, o)
        assert v == 1 and ln % 4 == 0
        secs[t] = d[o + 8:o + 8 + ln]
        o += 8 + ln
    assert sorted(secs) == [1, 2, 3, 4, 5], sorted(secs)
    assert struct.unpack_from("<I", secs[3])[0] == 0        # 零 EDITS
    assert struct.unpack_from("<II", secs[4]) == (1, 0)     # INIT @0
    pkg_id, ver = struct.unpack_from("<II", secs[5])
    assert (pkg_id, ver) == (0x41463031, 25)
    assert secs[5][20:36].split(b"\0")[0] == b"AF"
    tail = bytearray(secs[1])
    n, = struct.unpack_from("<I", secs[2])
    relocs = struct.unpack_from(f"<{n}I", secs[2], 4)
    delta = BASE - LINK
    for r in relocs:
        typ, off = r >> 28, r & 0x0FFFFFFF
        assert off < len(tail), hex(r)
        if typ == 0:
            w, = struct.unpack_from("<I", tail, off)
            assert LINK <= w < LINK + len(tail), (hex(off), hex(w))
            struct.pack_into("<I", tail, off, (w + delta) & 0xFFFFFFFF)
        else:                                   # MOVT, loader 同算法
            r2, r3 = struct.unpack_from("<HH", tail, off)
            imm = ((r2 & 0xF) << 12) | (((r2 >> 10) & 1) << 11) | \
                  (((r3 >> 12) & 7) << 8) | (r3 & 0xFF)
            imm = (imm + (delta >> 16)) & 0xFFFF
            r2 = (r2 & 0xFBE0) | (imm >> 12) | (((imm >> 11) & 1) << 10)
            r3 = (r3 & 0x8F00) | (((imm >> 8) & 7) << 12) | (imm & 0xFF)
            struct.pack_into("<HH", tail, off, r2, r3)
    return bytes(tail), relocs


class Sim:
    def __init__(self, files=None, timer_ok=True, malloc_ok=True):
        self.time = 10000
        self.calls = []
        self.files = dict(files or {})
        self.fds = {}
        self.malloc_ok = malloc_ok
        self.sub_raw = []
        self.timer_ok = timer_ok
        self.timer = None
        self.bad_writes = []
        self.hud, self.stock = [], []
        self.settings, self.releases, self.release_ret = {}, [], 0
        self.edges, self.key_shots, self.ev = [], 0, {}
        self.heap = 0xC3200000
        self.lv_scene = None      # (t0, x0, vx) 384 系亮块
        self.lv_last, self.lv_stock_calls = -1, 0
        self.wide = None
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.mem_map(0x10000000, 0x02000000)
        uc.mem_map(0xC1000000, 0x02000000)  # 任务模板只读
        uc.mem_map(0xC3000000, 0x01000000)
        tail, self.relocs = load_pkg()
        self.tail_len = len(tail)
        uc.mem_write(BASE, tail)
        uc.hook_add(UC_HOOK_CODE, self._code)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._write)
        self.mocks = {
            REG: self.m_register, REG_SUB: self.m_register_sub,
            SUB_OPEN: lambda: self.calls.append(
                ("sub_open", self.reg(0), self.reg(1))) or 0,
            CHOICE_OPEN: self.m_choice_open,
            0x10408ED8: self.m_timer, 0x1040904A: self.m_survive,
            0x101F6EB2: self.m_clock,
            0x1027DB32: self.m_open, 0x1027DBA8: self.m_read,
            0x1027DBD8: self.m_write, 0x1027DB5C: lambda: 0,
            0x10164A44: self.m_malloc,
            0x101EBD3C: lambda: 0,
            0x10171008: self.m_event, 0x10170BF6: self.m_task,
            0x10170D32: lambda: 0,
            0x10170D38: lambda: self.calls.append("signal") or 0,
            0x10036048: lambda: 0, 0x10052F20: lambda: 0,
            HUD["show"]: self.m_hud_show,
            HUD["clear"]: self.m_hud_clear,
            HUD["state"]: lambda: 0,
            0x100B9468: self.m_lv_stock,
            WIDE_SET: self.m_wide_set,
            0x10076288: self.m_request, 0x10298BE0: self.m_exit,
            0x1027DC06: self.m_lseek,
            0x10409234: lambda: self.settings.get(self.reg(0), 0),
            0x101EEDB4: self.m_release, 0x10060A38: self.m_edge,
            0x10170CCA: self.m_delay,
            0x102752E0: lambda: self.calls.append("menu_prep") or 0,
            0x10402598: lambda: self.calls.append(
                ("menu_post", self.reg(0), self.reg(1))) or 0,
        }
        for i, (sl, de) in enumerate(zip(LV_SLOTS, LV_DESCS)):
            self.w32(sl, LV_STOCK); self.w32(de + 4, 0x200 + i)
        self.w32(0x100B9468, 0x6841B510)   # 原厂关联序言
        # 原厂样式表初值 (探针真机核对的 22 格 + 其余哨兵)
        for i in range(17 * 9):
            self.uc.mem_write(0xC181B860 + (i // 9) * 18 + (i % 9) * 2,
                              struct.pack("<H", 0x0201))
        for a, v in ((0xC18B8AF8, 0x11), (0xC18B8AFC, 0x22),
                     (0xC18B8B00, 0x33), (0xC24CD9C0, 168)):  # 开关 id + 快快门 Tv24
            uc.mem_write(a, struct.pack("<I", v))
        for r, c, v in CELLS:
            self.uc.mem_write(0xC181B860 + r * 18 + c * 2,
                              struct.pack("<H", v))
    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def reg(self, i):
        return self.uc.reg_read(REGS[i])

    @property
    def state(self):
        return BASE + 0x100

    def sw(self):
        return self.r32(self.state + 0xC)

    def mode(self):
        return self.r32(self.state + 0x308)

    def _write(self, uc, access, addr, size, value, data):
        if not (0xC3000000 <= addr < 0xC3400000
                or 0xC181B860 <= addr < 0xC181B860 + 306
                or addr == 0xC18D1E08 or addr in LV_SLOTS
                or addr == 0xC21838D0):  # 宽 L 引擎模式字 (engset/engmsg)
            self.bad_writes.append((hex(addr), size, hex(value)))

    def _code(self, uc, addr, size, data):
        fn = self.mocks.get(addr)
        if fn is None:
            return
        rc = fn()
        uc.reg_write(UC_ARM_REG_R0, (rc or 0) & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def call(self, addr, *args, sentinels=False):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
        for i in range(4):
            uc.reg_write(REGS[i], args[i] if i < len(args) else 0)
        _sent = [0x5E170000 + i for i in range(4)]
        _regs = [UC_ARM_REG_R4, UC_ARM_REG_R5,
                 UC_ARM_REG_R6, UC_ARM_REG_R7]
        if sentinels:
            for r, v in zip(_regs, _sent):
                uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(addr | 1, RET, count=2000000)
        if sentinels:
            assert [uc.reg_read(r) for r in _regs] == _sent, \
                "callee-saved r4-r7 必须保 (宿主跨调用依赖)"
        assert not self.bad_writes, f"包外写: {self.bad_writes[:8]}"
        return uc.reg_read(UC_ARM_REG_R0)

    def m_register(self):
        self.desc = bytes(self.uc.mem_read(self.reg(0), 32))
        self.calls.append("register")
        return 0

    def m_register_sub(self):
        self.sub_raw.append(bytes(self.uc.mem_read(self.reg(0), 32)))
        self.calls.append("register_sub")
        return 0

    def m_timer(self):
        assert self.timer is None, "槽还占着就重复 start (双链?)"
        self.timer = (self.reg(0), self.reg(1), self.reg(2))
        self.calls.append(("timer",) + self.timer[:2])
        if not self.timer_ok:
            self.timer = None
            return 0
        return 1

    def m_survive(self):
        self.survive = (self.reg(0), self.reg(1))
        return 0

    def m_clock(self):
        self.w32(self.reg(0) + 4, self.time)
        return 0

    def m_open(self):
        p = bytes(self.uc.mem_read(self.reg(0), 32)).split(b"\0")[0].decode()
        mode = self.reg(1)
        if mode in (0, 2) and p not in self.files:
            return -1
        fd = 10 + len(self.fds)
        self.fds[fd] = [p, 0]
        if mode == 0x302:
            self.files[p] = b""
        return fd

    def m_read(self):
        fd, buf, n = self.reg(0), self.reg(1), self.reg(2)
        p, pos = self.fds[fd]
        data = self.files[p][pos:pos + n]
        self.uc.mem_write(buf, data)
        self.fds[fd][1] += len(data)
        self.w32(self.reg(3), len(data))
        return 0

    def m_write(self):
        fd, buf, n = self.reg(0), self.reg(1), self.reg(2)
        p, pos = self.fds[fd]
        d = bytearray(self.files[p])
        d[pos:pos + n] = bytes(self.uc.mem_read(buf, n))
        self.files[p] = bytes(d)
        self.fds[fd][1] = pos + n
        self.w32(self.reg(3), n)
        return 0

    def m_lseek(self):
        fd, whence = self.reg(0), self.reg(2)
        p = self.fds[fd][0]
        self.fds[fd][1] = len(self.files[p]) if whence == 2 else 0
        self.w32(self.reg(3), self.fds[fd][1])
        return 1

    def m_hud_show(self):
        d = struct.unpack("<11I", bytes(self.uc.mem_read(self.reg(0), 44)))
        if d[2] == 4:
            text = bytes(self.uc.mem_read(d[4], 16)).split(b"\0")[0]
        elif d[2] == 2:      # {zh,en} 表: 解出双语全文供文案断言
            text = tuple(
                bytes(self.uc.mem_read(self.r32(d[4] + 4 * k), 96))
                .decode("utf-16-le").split("\0")[0] for k in range(2))
        else:
            text = b"<table>"
        self.hud.append(("show", d, text))
        return 0

    def m_hud_clear(self):
        self.hud.append(("clear", self.reg(0)))
        return 0

    def m_request(self):
        self.stock.append(("request", struct.unpack(
            "<4h", bytes(self.uc.mem_read(self.reg(0), 8)))))
        return 1

    def m_exit(self):
        self.stock.append(("exit",))
        return 0

    def m_release(self):
        self.releases.append(bytes(self.uc.mem_read(self.reg(0), 20)))
        assert self.reg(1) & 1
        if self.release_ret:
            return self.release_ret
        c = self.state + 0x31C + 448   # AuState 头 (AF_AU_OFF)
        self.w32(c + 4, 0x04100038); self.w32(c + 8, 0); self.w32(c, 1)
        return 0

    def m_edge(self):
        # 假边沿处理: AF 且 mq==0 半按 60ms 对上; v13 真机形态全按忙字节不动
        i, st = self.reg(0), self.reg(1); self.edges.append((i, st))
        SW, MSG = 0xC18B8AF4, 0xC1F973EC
        if i == 0x11:
            self.w32(SW + 0x14, st)
            if st:
                self.w8(MSG + 0x4C, 0)
                if self.uc.mem_read(MSG + 0x45, 1)[0]:
                    self.w32(MSG + 0x7C, 1)
                    if not self.uc.mem_read(MSG + 0x4D, 1)[0]:
                        self.ev["f"] = self.time + 60
            else:
                self.w32(MSG + 0x7C, 0)
        elif i == 0x22:
            self.w32(SW + 0x18, st)
            if st:
                self.key_shots += 1   # 忙字节不动 (REMOTE v8 实测)
        else:
            raise AssertionError(f"第三开关不许按 {i:#x}")
        return 0

    def m_delay(self):
        self.time += self.reg(0)
        for k in list(self.ev):
            if self.time >= self.ev[k]:
                del self.ev[k]
                if k == "f":
                    self.w8(0xC1F973EC + 0x4C, 2)
                else:
                    raise AssertionError(k)
        return 0

    # 原厂内存种子
    def w8(self, a, v):
        self.uc.mem_write(a, bytes([v & 0xFF]))

    def w16(self, a, v):
        self.uc.mem_write(a, struct.pack("<H", v & 0xFFFF))

    def seed_af(self):
        self.w8(0xC1F973EC + 0x44, 6); self.w8(0xC1F973EC + 0x45, 2)
        self.w8(0xC1F973EC + 0x4C, 2); self.w32(0xC1F973EC + 0x7C, 1)
        self.w16(0xC2529DA0 + 0x48, 6048); self.w16(0xC2529DA0 + 0x4A, 4024)
        self.w16(0xC2528DAC + 0xA, 384); self.w16(0xC2528DAC + 0xC, 256)
        self.w32(0xC252BD0C, 1); self.w16(0xC235345C, 2)
        for i, r in enumerate(((2214, 1103, 2746, 1457),
                               (2758, 1103, 3290, 1457))):
            for j, v in enumerate(r):
                self.w16(0xC2353506 + i * 8 + j * 2, v)
        self.w8(0xC18D4090, 1)                      # 镜头就绪 1.82m
        self.w32(0xC18DB6D8 + 8, 0xC2808AC0)
        self.w32(0xC18DB6D8 + 0xC, 0xC2808C00)
        self.w32(0xC18DB6D8 + 0x10, 0xC2808D40)
        self.w32(0xC18D40EC, 7); self.w32(0xC18D40F4, 99)
        self.w32(0xC18D4114, 23148)
        self.w16(0xC2808C00 + 0x2F, 23148)
        self.w16(0xC2808C00 + 0x31, 1121)

    def m_malloc(self):
        if not self.malloc_ok:
            return 0
        p = self.heap
        self.heap += (self.reg(0) + 63) & ~63
        return p

    # 真包内 LV: 槽指向包钩子即已 acquire; 合成 job 喂钩子
    @property
    def lv(self):
        return self.r32(LV_SLOTS[0]) if self.r32(LV_SLOTS[0]) != LV_STOCK else None

    def m_lv_stock(self):
        self.lv_stock_calls += 1
        return 7

    def lv_inject(self, bad=False):
        hook = self.lv
        if hook is None or (self.lv_scene is None and not bad):
            return
        seq = self.time // 33
        if not bad and seq == self.lv_last:
            return
        self.lv_last = seq
        JOB, FRAME, FDESC, IMG = 0xC3400000, 0xC3410000, 0xC3411000, 0xC3420000
        t0, x0, vx = self.lv_scene or (self.time, 32, 0)
        x = x0 + vx * max(0, seq * 33 - t0) // 1000
        img = bytearray([40]) * (384 * 256)
        for j in range(96, 160):
            for i in range(max(0, x), min(384, x + 64)):
                img[j * 384 + i] = 230
        self.uc.mem_write(IMG, bytes(img))
        for a in (JOB, FRAME, FDESC):
            self.uc.mem_write(a, bytes(0x400))
        self.w32(JOB, seq); self.w32(JOB + 0x0C, LV_DESCS[0])
        self.w32(JOB + 0x1C, 0x20); self.w32(JOB + 0x180, FRAME)
        self.w32(JOB + 0xDC, IMG); self.w32(JOB + 0x90, seq * 33369)
        self.w16(JOB + 0xAC, 384); self.w16(JOB + 0xBA, 384)
        self.w16(JOB + 0xBC, 256)
        self.w32(FRAME + 8, seq + (1 if bad else 0))
        self.w32(FRAME + 0x74, FDESC); self.w32(FRAME + 0x138, 4)
        self.w32(FDESC + 0x44, IMG); self.w32(0xC2528C58, FRAME)
        assert self.call(hook & ~1, JOB) == 7, "钩子恒返回原厂值"

    def m_event(self):
        self.w32(self.reg(0), 0x1111)
        return 0

    def m_wide_set(self):
        self.calls.append(("wide_set", self.reg(0), self.reg(1)))
        self.wide = (self.reg(0), self.reg(1))
        return 0

    def m_task(self):
        self.w32(self.reg(0), 0x2222)
        self.worker_cb = self.r32(self.reg(0) + 0x2C) & ~1
        return 0

    # ---- 驱动 ----
    def init(self):
        assert self.call(BASE) == 1
        d = struct.unpack("<IHHIIIIII", self.desc)
        assert d[0] == 32 | (1 << 16) and d[1] == 350 and d[2] == 0x403, d
        self.value_fn, self.action_fn = d[4] & ~1, d[5] & ~1
        assert d[6] == 0 and d[7] == self.state
        assert self.r32(self.state) == 0x5A364141        # 'Z6AA' (v12)
        assert len(self.sub_raw) == 18, self.calls  # 七+三+八
        assert [self.r32(self.state + 0x60 + 4 * i)
                for i in range(18)] == [0] * 18
        assert self.mode() == 0, "开机恒关"
        self.subs = []
        _plan = [(4, 100 * (i + 1)) for i in range(7)] + \
            [(5, 100 * (i + 1)) for i in range(3)] + \
            [(6, 100 * (i + 1)) for i in range(8)]
        for i, raw in enumerate(self.sub_raw):
            q = struct.unpack("<IHHIIIIII", raw)
            g, order = _plan[i]
            assert q[0] == 32 | (1 << 16) and q[1] == order
            assert q[2] == (g << 8) | 2 and q[6] == 0 \
                and q[7] == self.state, q
            for fn in (q[4], q[5]):
                assert fn & 1 and BASE <= (fn & ~1) < BASE + self.tail_len
            self.subs.append(q)
        return d

    def value(self):
        p = self.call(self.value_fn, self.state)
        if p == 0:
            return ""                       # 闲时空白 (NULL)
        return bytes(self.uc.mem_read(p, 8)).split(b"\0")[0].decode()

    def labels(self, i):
        tab = self.subs[i][3]
        out = []
        for k in range(2):
            p = self.r32(tab + 4 * k)
            raw = bytes(self.uc.mem_read(p, 64))
            out.append(raw.decode("utf-16-le").split("\0")[0])
        return tuple(out)

    def switch_values(self):
        out = []
        for q in self.subs:
            p = self.call(q[4] & ~1, self.state, sentinels=True)
            out.append(bytes(self.uc.mem_read(p, 8))
                       .split(b"\0")[0].decode())
        return out

    def toggle(self, i):
        return self.call(self.subs[i][5] & ~1, self.state,
                         sentinels=True)

    def m_choice_open(self):
        self.choice_ptr = self.reg(0)
        self.calls.append(("choice_open", self.choice_ptr))
        return 0

    def open_choice(self, i, lang=26):
        # 点多值行: 必须调宿主 choice_open 一次, 描述符 32B
        # {size|ver, 本行双语标题表, 五函数, ctx=状态}, 设置不动
        self.settings[0x1100] = lang
        _before = (bytes(self.uc.mem_read(self.state + 0x310, 9)),
                   dict(self.files), self.mode())
        self.choice_ptr = None
        assert self.toggle(i) == 0
        assert self.choice_ptr, "多值行必须开 choice 列表, 不许循环"
        d = struct.unpack("<8I", bytes(
            self.uc.mem_read(self.choice_ptr, 32)))
        assert d[0] == 32 | (1 << 16) and d[1] == self.subs[i][3], d
        assert d[7] == self.state
        for fn in d[2:7]:
            assert fn & 1 and BASE <= (fn & ~1) < BASE + self.tail_len
        assert (bytes(self.uc.mem_read(self.state + 0x310, 9)),
                self.files, self.mode()) == _before, "打开列表不许改设置"
        self.choice = d
        return d

    def ch(self, k, *args):
        # k: 2 count 3 label 4 current 5 set 6 preview; 全带
        # r4-r7 哨兵 (宿主 synth/confirm 跨调用依赖)
        return self.call(self.choice[k] & ~1, self.state, *args,
                         sentinels=True)

    def ch_labels(self):
        return [bytes(self.uc.mem_read(self.ch(3, i), 64))
                .decode("utf-16-le").split("\0")[0]
                for i in range(self.ch(2))]

    def tick(self, dt=20):
        assert self.timer, "没有待发定时器"
        cb = self.timer[2] & ~1
        self.timer = None                    # 分发器调前停槽
        self.time += dt
        self.lv_inject()                     # 识别 job 先于 tick
        self.call(cb)

    def run(self, ms):
        for _ in range(ms // 20):
            if not self.timer:
                break
            self.tick(20)
            if self.r32(self.state + 0x34):
                self.call(self.worker_cb)


DFLT = [0, 0, 1, 0, 2, 0, 2, 2, 0]  # byte0 持续检测默认
def cfg_bytes(sw, ver=2, magic=b"Z6AF", setts=None, wide=0):
    b = bytearray(20)
    b[:4] = magic
    b[4], b[5] = sw, ver
    b[6:15] = bytes(DFLT if setts is None else setts)
    b[15] = wide
    c = crc16(bytes(b[:18]))
    b[18], b[19] = c >> 8, c & 0xFF
    return bytes(b)


def cfg_v1(sw, frames=0, auto=None):
    b = bytearray(12)
    b[:4] = b"Z6AF"
    b[4], b[5], b[6] = sw, 1, frames
    b[7] = 0 if auto is None else auto + 1
    c = crc16(bytes(b[:10]))
    b[10], b[11] = c >> 8, c & 0xFF
    return bytes(b)


def main():
    # 1. 无配置: 默认全开 0xF, 父页陷阱/自动最后两行, 索引->位
    #    映射逐项 (idx0 距离0x2 / 1 绿框0x1 / 2 AF-C 增强0x8 /
    #    3 3D 0x4 / 4 陷阱入口 / 5 自动入口), 落盘/{zh,en} 标签
    #    表+裸 ON/OFF 全核 (value/action 带 r4-r7 哨兵)
    s = Sim()
    s.init()
    assert s.sw() == 0xF and s.r32(s.state + 0x24) == 0
    assert s.timer[:2] == (0x1E, 20) and s.survive == (0x1E, 1)
    assert CFG not in s.files, "缺配置不许建文件"
    host = [s.r32(s.state + 0xA8 + 4 * i) for i in range(6)]
    assert host == [HUD[k] | 1 for k in
                    ("show", "update", "clear", "version")] \
        + [s.state, HUD["state"] | 1], [hex(x) for x in host]
    assert s.value() == "", "主行闲时空白, 不许再有计数"
    # 子页逻辑顺序 (v7; v15 启动方式恢复): 6 陷阱开关 7 启动
    # 方式 8 陷阱张数, 9 自动开关 10 主体 11 运动 12 速度
    # 13 区域 14 张数 15 间隔 16 未合焦
    ZH = ["手动对焦距离显示", "AF-C 对焦框绿色", "AF-C 增强",
          "3D 跟踪", "宽区域侦测", "陷阱对焦", "自动拍摄",
          "开关", "启动方式", "连拍张数",
          "开关", "主体检测", "运动", "运动速度",
          "目标区域", "连拍张数", "触发间隔", "未合焦时"]
    EN = ["MF distance display", "Green AF-C points",
          "AF-C enhancement", "3D tracking",
          "Wide-area detection", "Trap focus",
          "Auto capture",
          "Enable", "Start method", "Shots per trigger",
          "Enable", "Subject detection", "Motion",
          "Motion speed", "Target area", "Shots per trigger",
          "Trigger interval", "If not in focus"]
    assert [s.labels(i) for i in range(18)] == list(zip(ZH, EN))
    assert all(len(e) <= 24 for e in EN + ["Focus extensions"])
    _tab = struct.unpack("<IHHIIIIII", s.desc)[3]
    assert [bytes(s.uc.mem_read(s.r32(_tab + 4 * k), 64))
            .decode("utf-16-le").split("\0")[0]
            for k in range(2)] == ["对焦扩展", "Focus extensions"]
    # 默认: 四常开 ON, 陷阱/自动 OFF
    DVALS = ["ON", "ON", "ON", "ON", "OFF", "OFF", "OFF", "OFF", "AUTO",
             "1", "OFF", "1", "OFF", "3", "FULL", "3", "5s", "SKIP"]
    assert s.switch_values() == DVALS, s.switch_values()
    # v18 目标区域行 (14): 宽 L 下值槽 AF-L (菜单档不生效),
    # 切回自动区域照常显示档位; 值槽最多 4 字符
    s.w8(0xC1F973EC + 0x44, 4)
    assert s.switch_values()[14] == "AF-L", s.switch_values()
    s.w8(0xC1F973EC + 0x44, 3)
    assert s.switch_values()[14] == "AF-S", s.switch_values()
    s.w8(0xC1F973EC + 0x44, 6)
    assert s.switch_values()[14] == "FULL"
    s.w8(0xC1F973EC + 0x44, 0)
    # 入口只调 menu_sub_open (组 5/6 + 入口行标签表作标题), 不上膛
    s.calls.clear(); s.toggle(5); s.toggle(6)
    assert s.calls == [("sub_open", 5, s.subs[5][3]),
                       ("sub_open", 6, s.subs[6][3])], s.calls
    assert s.mode() == 0 and CFG not in s.files
    for idx, bit in ((0, 0x2), (1, 0x1), (2, 0x8), (3, 0x4)):
        assert s.toggle(idx) == 0            # 关这一项
        assert s.sw() == 0xF ^ bit, (idx, hex(s.sw()))
        assert s.files[CFG] == cfg_bytes(0xF ^ bit), idx
        assert s.value() == ""
        assert s.switch_values()[idx] == "OFF", idx
        assert s.mode() == 0
        s.toggle(idx)                        # 开回
        assert s.sw() == 0xF and s.files[CFG] == cfg_bytes(0xF)
    # 宽 L (行 4, 位 0x20): 默认 OFF, INIT 已注册表 (关态),
    # 表 16 项全带 Thumb 位落包内; 拨 ON 落盘 byte15=1 且 byte4
    # 不动, 下一 tick 经宿主 setter 发布; 拨回 OFF byte15=0.
    assert s.wide is not None and s.wide[1] == 0
    _tab = [s.r32(s.wide[0] + 4 * i) for i in range(16)]
    assert all(x & 1 and BASE <= (x & ~1) < BASE + s.tail_len
               for x in _tab) and len(set(_tab)) == 16, _tab
    assert b"WIDEL" not in PKG.read_bytes() and b".LOG" not in PKG.read_bytes(), "正式包无探针无日志"
    s.toggle(4)
    assert s.sw() == 0x2F and s.files[CFG] == cfg_bytes(0xF, wide=1)
    assert s.switch_values()[4] == "ON"
    s.tick()
    assert s.wide[1] == 1, "tick 发布宽 L 开"
    s.toggle(4); s.tick()
    assert s.sw() == 0xF and s.files[CFG] == cfg_bytes(0xF)
    assert s.wide[1] == 0
    # 九个多值全走 choice 列表 (不循环; 启动方式只有持续/AF-ON, 无半按档): 每行中英全档位标签+
    # 星号只在当前档+光标档 (current_fn), preview/返回不改,
    # 逐档选定落盘 v2 互不动, 越界 set 不写, 最后选回默认.
    # 期望表独立写 (不 import build_af, 改文案必须两处对上).
    _FR = [("1 张", "1 shot"), ("2 张", "2 shots"),
           ("3 张", "3 shots"), ("4 张", "4 shots"),
           ("5 张", "5 shots"), ("10 张", "10 shots"),
           ("20 张", "20 shots")]
    # 行 -> (字段, 值槽串, [(zh, en)])
    CHOICES = {
        8: (0, ["AUTO", "AFON"],
            [("自动持续检测", "Continuous detection"),
             ("AF-ON 按钮开关", "AF-ON button toggle")]),
        9: (1, ["1", "2", "3", "4", "5", "10", "20"], _FR),
        11: (2, ["OFF", "1", "2", "3", "4", "5"],
             [("关闭", "Off"), ("1（至少 2.5%）", "1 (min. 2.5%)"),
              ("2（至少 5%）", "2 (min. 5%)"),
              ("3（至少 10%）", "3 (min. 10%)"),
              ("4（至少 15%）", "4 (min. 15%)"),
              ("5（至少 20%）", "5 (min. 20%)")]),
        12: (3, ["OFF", "ANY", "LEFT", "RGT", "UP", "DOWN"],
             [("关闭", "Off"), ("任意方向", "Any direction"),
              ("向左", "Left"), ("向右", "Right"),
              ("向上", "Up"), ("向下", "Down")]),
        13: (4, ["1", "2", "3", "4", "5"],
             [("1（5 秒穿画面）", "1 (5 s across frame)"),
              ("2（4 秒穿画面）", "2 (4 s across frame)"),
              ("3（3 秒穿画面）", "3 (3 s across frame)"),
              ("4（2 秒穿画面）", "4 (2 s across frame)"),
              ("5（1 秒穿画面）", "5 (1 s across frame)")]),
        14: (5, ["FULL", "1/2", "1/3"],
             [("全画面", "Entire frame"), ("中央 1/2", "Central 1/2"),
              ("中央 1/3", "Central 1/3")]),
        15: (6, ["1", "2", "3", "4", "5", "10", "20"], _FR),
        16: (7, ["0s", "2s", "5s", "10s", "30s", "1min", "5min"],
             [("0 秒", "0 s"), ("2 秒", "2 s"), ("5 秒", "5 s"),
              ("10 秒", "10 s"), ("30 秒", "30 s"),
              ("1 分钟", "1 min"), ("5 分钟", "5 min")]),
        17: (8, ["SKIP", "FIRE"],
             [("不拍摄", "Do not shoot"),
              ("仍然拍摄", "Shoot anyway")]),
    }
    assert sorted(f for f, _v, _l in CHOICES.values()) == list(range(9))
    _n = 2 + 8 + 2   # 入口 + 四开关往返 + 宽 L 往返
    for idx, (field, vals, labs) in CHOICES.items():
        for lang, k in ((26, 0), (1, 1)):
            s.open_choice(idx, lang=lang); _n += 1
            assert s.ch(2) == len(vals), idx
            assert s.ch(4) == DFLT[field], (idx, "光标落当前档")
            assert s.ch_labels() == [
                ("*" if i == DFLT[field] else " ") + labs[i][k]
                for i in range(len(vals))], (idx, lang, s.ch_labels())
            assert all(len(x) <= 24 for x in s.ch_labels())
            # 移动 preview 全档 + 左键返回 (宿主拿原档再 preview):
            # 设置/文件一字不动
            for i in range(len(vals)):
                assert s.ch(6, i) == 0
            assert s.ch(6, DFLT[field]) == 0
            assert s.files[CFG] == cfg_bytes(0xF), (idx, "返回不改")
            assert s.ch(4) == DFLT[field]
        # 繁体 (27) 回退英文, 与宿主语言规则一致
        s.open_choice(idx, lang=27); _n += 1
        assert s.ch_labels()[DFLT[field]] == "*" + labs[DFLT[field]][1]
        for i, w in enumerate(vals):
            assert s.ch(5, i) == 0
            assert s.switch_values()[idx] == w, (idx, w)
            assert s.ch(4) == i and s.mode() == 0
            _set = list(DFLT); _set[field] = i
            assert s.files[CFG] == cfg_bytes(0xF, setts=_set), (idx, i)
            assert s.ch_labels()[i].startswith("*"), (idx, i, "星号跟选定")
        assert s.ch(5, len(vals)) == 0, "越界选定不写"
        assert s.ch(3, 99) == s.ch(3, 0), "越界标签夹到首档"
        assert s.switch_values()[idx] == vals[-1]
        assert s.ch(5, DFLT[field]) == 0
        assert s.files[CFG] == cfg_bytes(0xF), idx
    assert s.r32(s.state + 0x10) == _n
    # 两处连拍张数独立: 陷阱选 20 不动自动 3, 反之亦然
    s.open_choice(9); s.ch(5, 6)
    assert s.switch_values()[9] == "20" and s.switch_values()[15] == "3"
    s.open_choice(15); assert s.ch(4) == 2; s.ch(5, 0)
    assert s.switch_values()[9] == "20" and s.switch_values()[15] == "1"
    s.open_choice(9); s.ch(5, 0); s.open_choice(15); s.ch(5, 2)
    assert s.files[CFG] == cfg_bytes(0xF)
    # 主行 fallback 直调无副作用 (正常宿主不调它)
    _before = (s.sw(), dict(s.files), s.timer, s.r32(s.state + 0x10))
    assert s.call(s.action_fn, s.state, sentinels=True) == 0
    assert (s.sw(), s.files, s.timer, s.r32(s.state + 0x10)) == _before

    # 2. 定时器链: 照片闲 100ms; C diag 计数; 全关送达
    #    一次还原 tick 后停链; 菜单再开复活
    s.tick()
    assert s.timer[:2] == (0x1E, 100), s.timer
    c = s.state + 0x31C
    assert [s.r32(c + 8 + 4 * i) for i in range(3)] == [3, 3, 0]   # 宽 L 发布两 tick 在前
    assert s.r32(s.state + 0x30) == 0xC3200000, "INIT 建 worker"
    s.w32(s.state + 0x34, 1)                # 手挂 pending 跑 worker
    s.call(s.worker_cb)
    assert s.r32(c + 16) == 1 and s.r32(s.state + 0x34) == 0
    for i in (0, 1, 2, 3):
        s.toggle(i)
    assert s.sw() == 0 and s.files[CFG] == cfg_bytes(0)
    s.tick(100)
    assert s.timer is None, "全关还原后必须停链"
    assert [s.r32(c + 8 + 4 * i) for i in range(2)] == [4, 4], \
        "全关各送达一次还原 tick"
    assert s.value() == "" and s.timer is None
    s.toggle(2)                          # 只开 AF-C 增强
    assert s.sw() == 0x8 and s.timer[:2] == (0x1E, 20)
    s.tick()
    assert s.r32(c + 12) == 5 and s.r32(c + 8) == 4, "双关模块零调用"

    # 3. 旧配置照读 (位定义不变) / 坏配置退默认全开
    s = Sim(files={CFG: cfg_bytes(0xC)})
    s.init()
    assert s.sw() == 0xC and s.r32(s.state + 0x24) == 1
    for old, on in ((0x3, (0, 1)), (0x8, (2,)), (0x4, (3,)),
                    (0xF, (0, 1, 2, 3))):
        s = Sim(files={CFG: cfg_v1(old)})
        s.init()
        assert s.sw() == old and s.mode() == 0, "旧配置开不出上膛"
        assert [s.labels(i)[0] for i in range(18)] == ZH, hex(old)
        _v = list(DVALS)
        for i in (0, 1, 2, 3):
            _v[i] = "ON" if i in on else "OFF"
        _v[15] = "1"      # v1 自动连拍张数继承陷阱 1, 非 v2 默认 3
        assert s.switch_values() == _v, (hex(old), s.switch_values())
    # 宽 L 配置: byte15=1 开机 ON 且 INIT 已发布; 坏 byte15
    # OFF; 旧 v2 (byte15=0) OFF 且其余无损 (上); v1 不读 byte15
    s = Sim(files={CFG: cfg_bytes(0xC, wide=1)}); s.init()
    assert s.sw() == 0x2C and s.wide[1] == 1 and s.switch_values()[4] == "ON"
    s = Sim(files={CFG: cfg_bytes(0xC, wide=7)}); s.init()
    assert s.sw() == 0xC and s.wide[1] == 0
    # v1 迁移: 陷阱 5 (旧2) 自动未设 -> 两边 5; 改自动落 v2
    s = Sim(files={CFG: cfg_v1(0x5, frames=2)}); s.init()
    assert s.switch_values()[9] == "5" and s.switch_values()[15] == "5"
    s.open_choice(15); s.ch(5, 5)            # 列表选 10 张
    assert s.switch_values()[15] == "10" and s.switch_values()[9] == "5"
    _set = list(DFLT); _set[1] = 4; _set[6] = 5
    assert s.files[CFG] == cfg_bytes(0x5, setts=_set)
    # v1 byte7 越界复制陷阱; byte6 越界只退连拍张数; v2 字段越界逐项退
    _b = bytearray(cfg_v1(0x5, frames=1)); _b[7] = 9
    _c = crc16(bytes(_b[:10])); _b[10], _b[11] = _c >> 8, _c & 0xFF
    s = Sim(files={CFG: bytes(_b)}); s.init()
    assert s.switch_values()[9] == "3" and s.switch_values()[15] == "3"
    s = Sim(files={CFG: cfg_v1(0x5, frames=3)}); s.init()
    assert s.sw() == 0x5 and s.switch_values()[9] == "1"
    # v15 旧启动方式映射: 0 半按/2 任一/3 持续/坏值 -> 持续
    # (AUTO), 1 AF-ON 原样; 半按永不启动, 不用删配置
    for _old, _want, _val in ((0, 0, "AUTO"), (1, 1, "AFON"),
                              (2, 0, "AUTO"), (3, 0, "AUTO"),
                              (255, 0, "AUTO")):
        _set = list(DFLT); _set[0] = _old; _set[1] = 6
        s = Sim(files={CFG: cfg_bytes(0x5, setts=_set)}); s.init()
        assert s.switch_values()[9] == "20"
        assert s.uc.mem_read(s.state + 0x310, 1)[0] == _want, _old
        assert s.switch_values()[8] == _val, (_old, s.switch_values())
    for bad in (cfg_bytes(0xC, ver=3), cfg_bytes(0x1C),
                cfg_bytes(0xC, magic=b"Z6XX"),
                cfg_bytes(0xC)[:19] + bytes([255]), b"Z6AF"+bytes([12])):
        s = Sim(files={CFG: bad})
        s.init()
        assert s.sw() == 0xF and s.mode() == 0, bad.hex()
    s = Sim(files={CFG: cfg_bytes(0)})
    s.init()
    assert s.sw() == 0 and s.timer is None, "全关配置开机不起链"

    # 4. 英文同顺序已在 1 的标签表核 (繁体回退英文是宿主规则,
    #    包测试不假装验); worker 重试搬家: INIT 建任务失败,
    #    拨开关 (非零) 建成; 拨到全关不建
    s = Sim(malloc_ok=False)
    s.init()
    assert s.r32(s.state + 0x30) == 0 and s.r32(s.state + 0x38) == 1
    s.malloc_ok = True
    s.toggle(0)                              # 关距离, 余 0xD 非零
    assert s.sw() == 0xD and s.r32(s.state + 0x30) == 0xC3200000, \
        "拨开关必须重试建 worker"
    s = Sim(files={CFG: cfg_bytes(0x2)}, malloc_ok=False)
    s.init()
    assert s.r32(s.state + 0x30) == 0
    s.malloc_ok = True
    s.toggle(0)                              # 拨到全关
    assert s.sw() == 0 and s.r32(s.state + 0x30) == 0, "全关不建 worker"
    assert s.timer is not None, "全关仍送达一次还原 tick"

    # 5. INIT 起链失败 -> 进菜单 value_fn 兜底复活
    s = Sim(timer_ok=False)
    s.init()
    assert s.timer is None and s.r32(s.state + 0x28) == 1
    s.timer_ok = True
    assert s.value() == "" and s.timer[:2] == (0x1E, 20)

    # 6. 无配置真功能全链: 默认全开下绿框+AF-C 请求/咬住/松手
    #    +3D 标志+视频 (距离在 8, 同样无配置); 旧 AF.LOG 不许碰
    LOG = "A:\\Z6\\AF.LOG"
    s = Sim(files={LOG: b"old\n"})
    s.init(); assert s.sw() == 0xF
    s.seed_af()
    s.tick(20)
    assert all(struct.unpack("<H", s.uc.mem_read(
        0xC181B860 + r * 18 + c * 2, 2))[0] == 0x0102 for r, c, _ in CELLS)
    assert s.hud == [], "AF-C 工作中距离不许显 (照 Z30 只 MF)"
    s.tick(200)                                  # 稳定满 -> pending
    assert s.stock == [], "定时器里绝不调原厂 API"
    s.call(s.worker_cb)                          # worker 真发
    assert s.stock == [("request", (6048, 4024, 2752, 1280))], s.stock
    s.w8(0xC2529DA0 + 0x10, 4)
    s.w16(0xC2528DAC + 0x1E, 172); s.w16(0xC2528DAC + 0x20, 82)
    s.tick(50)
    s.w16(0xC2528DAC + 0x1E, 213); s.tick(500)
    s.w32(0xC1F973EC + 0x7C, 0); s.tick(20)     # 松手
    s.call(s.worker_cb)
    assert s.stock[-1] == ("exit",)
    assert s.files[LOG] == b"old\n", "跟踪不碰 AF.LOG"
    s.tick(20)                                   # 状态4 还在: 3D 置标志
    assert s.r32(0xC18D1E08) == 1
    s.w8(0xC24CC980, 1); s.tick(20)              # 视频: 恢复表+撤标志
    assert s.r32(0xC18D1E08) == 0 and s.timer[:2] == (0x1E, 250)
    assert struct.unpack("<H", s.uc.mem_read(
        0xC181B860 + 6 * 18 + 2, 2))[0] == 0x0104

    # 7. 跟踪超时全链也不新建 AF.LOG (日志只记陷阱/自动)
    s = Sim(files={CFG: cfg_bytes(0x8)})
    s.init(); s.seed_af()
    s.tick(20); s.tick(200); s.call(s.worker_cb)
    s.tick(1000); s.call(s.worker_cb)            # 超时收尾
    assert LOG not in s.files, "跟踪不新建 AF.LOG"

    # 8. 距离照 Z30 (无配置默认全开): 只 MF 转环, 居中 x360,
    #    停手 2.5s 收; 绿框同时生效, 3D/AF-C 在 MF 不插手
    s = Sim()
    s.init(); assert s.sw() == 0xF
    s.seed_af()
    s.w8(0xC1F973EC + 0x45, 0); s.w32(0xC1F973EC + 0x7C, 0)
    s.tick(20); s.tick(100)
    assert s.hud == [], "MF 静止不占横幅"
    assert struct.unpack("<H", s.uc.mem_read(
        0xC181B860 + 6 * 18 + 2, 2))[0] == 0x0102, "默认绿框生效"
    assert s.stock == [] and s.r32(0xC18D1E08) == 0, "MF 不发请求/不置标志"
    s.w32(0xC18D4114, 24000); s.w16(0xC2808C00 + 0x2F, 24000)
    s.tick(100)                                  # 转环
    assert s.hud and s.hud[-1][0] == "show", s.hud
    d = s.hud[-1][1]
    assert d[0] == 44 | 1 << 16 and d[8] == 3 | (1 << 10) \
        and d[9] == 360 | 374 << 16 and d[10] == 0, [hex(x) for x in d]
    s.tick(2400)
    assert s.hud[-1][0] == "show", "2.5s 内不许收"
    s.tick(200)
    assert s.hud[-1][0] == "clear", "停手 2.5s 必须收"

    # 9. 陷阱全链 (默认四开同场): 子页拨 ON 退菜单/主行 TRAP/
    #    不按键持续检测拍/释放请求逐字节/半按取消回空白 (v10)
    MSG, S_, L_ = 0xC1F973EC, 0xC2529DA0, 0xC2528DAC
    ALOG = "A:\\Z6\\AUTO.LOG"
    s = Sim(); s.init()
    s.w8(MSG + 0x45, 0); s.w8(MSG + 0x44, 1); s.w8(MSG + 0x4D, 2)
    s.w32(0xC18D4114, 12345)
    s.toggle(7)
    assert s.mode() == 1 and s.value() == "TRAP" and s.sw() == 0xF
    assert s.switch_values()[5:7] == ["ON", "OFF"]   # 入口一眼见
    assert CFG not in s.files, "上膛不写配置 (不持久化)"
    s.run(1000)
    assert "menu_prep" in s.calls
    assert ("menu_post", 0xC182ECC4, 0x10001) in s.calls
    assert s.hud, "上膛 HUD"
    s.w8(MSG + 0x4D, 0); s.run(400)
    assert len(s.releases) == 1, "上膛后不按键持续检测就拍"
    assert s.releases[0] == struct.pack("<IIIII", 0, 0, 0, 1, 1)  # req+1=0 画质按相机设置
    assert ALOG not in s.files and LOG not in s.files, "v16 不写任何日志"
    assert not s.edges, "陷阱保持直接, 零边沿"
    s.run(3000); assert len(s.releases) == 1, "停在焦平面不连发"
    s.w32(0xC1F90DF8, 0x80000000); s.run(100)   # 快门半按
    assert s.mode() == 0 and s.value() == "", "半按取消上膛清模式"
    assert LOG not in s.files and ALOG not in s.files, \
        "陷阱全链不新建日志"
    assert s.hud[-1][2] == ("陷阱对焦已解除", "Trap focus off"), s.hud[-1]
    assert ("陷阱对焦持续检测中", "Trap focus: continuous detection") \
        in [h[2] for h in s.hud if h[0] == "show"], s.hud
    s.w32(0xC1F90DF8, 0); s.run(600)
    assert len(s.releases) == 1, "取消后不自重武装"
    s.w32(0xC1F90DF8, 0)
    # 完成回调桩直测 (无 ctx, 存 AuState 头 = C+448)
    cb = s.r32(s.state + 0xA8 + 24) & ~1
    s.w32(s.state + 0x31C + 448, 0)
    s.call(cb, 0x04100038, 7)
    assert [s.r32(s.state + 0x31C + 448 + 4 * i)
            for i in range(3)] == [1, 0x04100038, 7]

    # 10. 互斥 + 自动拍摄: 陷阱开着点自动只剩自动; 主体稳定拍,
    #     人不走不连发; 再拨同行关
    # 陷阱 5 张 / 自动 3 张: 自动触发必须拍 3, 证胶水按模式选连拍张数
    _set = list(DFLT); _set[1] = 4; _set[6] = 2; _set[8] = 1
    s = Sim(files={CFG: cfg_bytes(0xF, setts=_set)}); s.init()
    s.w8(MSG + 0x45, 0); s.toggle(7); assert s.mode() == 1
    s.toggle(10)
    assert s.mode() == 2 and s.switch_values()[5:7] == ["OFF", "ON"]
    assert s.value() == "AUTO"
    s.w8(MSG + 0x45, 2); s.w8(MSG + 0x44, 6); s.w8(0xC24DC334, 2)
    s.w8(MSG + 0x4D, 5); s.run(1000)
    s.w8(S_ + 0x10, 3); s.w32(S_ + 0x38, 1); s.w32(L_ + 0x38, 1)
    s.w16(S_ + 0x4C, 2424); s.w16(S_ + 0x4E, 1412)
    s.w16(S_ + 0x50, 3624); s.w16(S_ + 0x52, 2612)
    s.run(1400); assert len(s.releases) == 3, len(s.releases)
    assert not s.key_shots and all(i == 0x11 for i, _ in s.edges), \
        "未合焦仍拍: 半按 500ms 松开退直接请求, 零全按"
    assert LOG not in s.files and ALOG not in s.files, \
        "自动全链不新建日志"
    s.run(3000); assert len(s.releases) == 3, "触发间隔 5s 内不连发"
    s.toggle(10); assert s.mode() == 0

    # 11. 四开关全关: 无链无 worker, 拨陷阱起链建 worker 照拍
    #     (连拍张数 3); 包围拒上膛清模式
    _set = list(DFLT); _set[0] = 2; _set[1] = 2; _set[6] = 4  # 旧「任一」配置照持续拍
    s = Sim(files={CFG: cfg_bytes(0, setts=_set)}); s.init()
    assert s.timer is None and s.r32(s.state + 0x30) == 0
    s.w8(MSG + 0x45, 0); s.w8(MSG + 0x4D, 2); s.toggle(7)
    assert s.timer[:2] == (0x1E, 20) and s.r32(s.state + 0x30)
    s.run(1000); s.w8(MSG + 0x4D, 0); s.run(400)
    assert len(s.releases) == 3, "陷阱用陷阱连拍张数 (自动不同也不串)"
    s = Sim(); s.init(); s.settings[0x56B] = 1
    s.w8(MSG + 0x45, 0); s.toggle(7); s.run(600)
    assert s.mode() == 0 and not s.releases, "包围拒上膛"

    # 12. 纯运动差分全链 (真包内 LV 钩子+合成 job): MF 单点没主体框,
    #     上膛才 acquire (step4/div1/双缓冲), 亮块右移拍 1 张,
    #     冷却保持, 拨关 release; acquire 失败解除
    _set = list(DFLT)
    _set[2], _set[3], _set[6], _set[8] = 0, 3, 0, 1
    s = Sim(files={CFG: cfg_bytes(0, setts=_set)}); s.init()
    s.w8(MSG + 0x45, 0); s.w8(MSG + 0x44, 1); s.w8(MSG + 0x4D, 0)
    assert s.lv is None
    s.toggle(10); assert s.mode() == 2
    s.run(1000)
    assert s.lv is not None, "上膛校验必须 acquire"
    assert all(s.r32(a) == s.lv for a in LV_SLOTS), "七槽同钩"
    s.lv_inject(bad=True)                     # 序号不符: 丢帧不崩, 原厂照调
    s.lv_scene = (s.time, 32, 160)
    s.run(1800)
    assert s.key_shots == 1 and not s.releases, "MF 合焦确认后按键一张"
    assert s.edges == [(0x11,1),(0x22,1),(0x22,0),(0x11,0)], s.edges
    assert s.lv is not None, "冷却保持钩"
    s.toggle(10); s.run(400)
    assert s.mode() == 0 and s.lv is None, "拨关必须 release"
    assert all(s.r32(a) == LV_STOCK for a in LV_SLOTS), "七槽全恢复原厂"
    assert ALOG not in s.files and LOG not in s.files, "运动全链也不写日志"
    s = Sim(files={CFG: cfg_bytes(0, setts=_set)}); s.init()
    s.w32(LV_SLOTS[3], 0xDEAD0001)           # 探针同卡/槽非原厂
    s.w8(MSG + 0x45, 0); s.toggle(10); s.run(600)
    assert s.mode() == 0 and not s.releases and s.lv is None
    assert ALOG not in s.files

    # 13. v16 AF-ON 点按开关真包 + 日志去掉: 旧 AF.LOG 原样
    #     不碰, 没点不拍, 点一下松开照拍不连发, 长按只停一次,
    #     竖拍点恢复再拍, 半按只取消+按模式提示 (拍摄中锁存/
    #     抖动/冷却细目在 host, 这里 worker 同步跑不交错);
    #     自动半按提示「自动拍摄已解除」
    def _tap(sim, bits=0x00200000):
        sim.w32(0xC1F90DF8, bits); sim.run(60)
        sim.w32(0xC1F90DF8, 0); sim.run(80)
    _set = list(DFLT); _set[0] = 1
    s = Sim(files={CFG: cfg_bytes(0xF, setts=_set),
                   LOG: b"old v14 log\n"}); s.init()
    s.w8(MSG + 0x45, 0); s.w8(MSG + 0x44, 1); s.w8(MSG + 0x4D, 0)
    s.toggle(7); s.run(2000)
    assert s.mode() == 1 and not s.releases, "没点 AF-ON 不触发"
    assert ("陷阱对焦 点按AF-ON", "Trap focus: press AF-ON") \
        in [h[2] for h in s.hud if h[0] == "show"], s.hud
    _tap(s)                                     # 点一下已松开
    assert len(s.releases) == 1 and s.mode() == 1, "点开照拍, 不自我取消"
    assert s.hud[-1][2] == ("陷阱对焦检测中", "Trap focus: detecting"), s.hud
    s.run(3000); assert len(s.releases) == 1, "松着手检测中不连发"
    s.w32(0xC1F90DF8, 0x00200000); s.run(2000)  # 长按: 只暂停一次
    assert len(s.releases) == 1 and s.mode() == 1, \
        "长按反复翻转会清失焦账再拍 -- 没拍才算只翻一次"
    assert s.hud[-1][2] == ("陷阱对焦已暂停", "Trap focus paused"), s.hud
    s.w32(0xC1F90DF8, 0); s.run(200)
    _tap(s, 0x00100000)                         # 竖拍 AF-ON 恢复
    assert len(s.releases) == 2 and s.mode() == 1, "停再开不失焦可再拍"
    s.w32(0xC1F90DF8, 0x80000000); s.run(200)   # 冷却里半按只取消
    assert s.mode() == 0 and len(s.releases) == 2
    assert s.hud[-1][2] == ("陷阱对焦已解除", "Trap focus off")
    assert s.files[LOG] == b"old v14 log\n", "旧 AF.LOG 一字不改"
    assert ALOG not in s.files
    # 半按不能启动 AF-ON 档: 重新上膛直接半按 = 取消零照片
    s.w32(0xC1F90DF8, 0); s.toggle(7); s.run(1000)
    s.w32(0xC1F90DF8, 0x80000000); s.run(600)
    assert s.mode() == 0 and len(s.releases) == 2, "半按绝不启动"
    # 自动拍摄半按取消说自己的模式
    s = Sim(); s.init()
    s.w8(MSG + 0x45, 2); s.w8(MSG + 0x44, 6); s.w8(0xC24DC334, 2)
    s.w8(MSG + 0x4D, 5); s.toggle(10); s.run(1000)
    assert s.mode() == 2
    s.w32(0xC1F90DF8, 0x80000000); s.run(200)
    assert s.mode() == 0
    assert s.hud[-1][2] == ("自动拍摄已解除", "Auto capture off"), s.hud
    assert LOG not in s.files and ALOG not in s.files

    print(f"AF unicorn OK: tail {s.tail_len}B relocs {len(s.relocs)} "
          f"{[hex(r) for r in s.relocs]}")


if __name__ == "__main__":
    main()
