#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""宽 L 适配器 (af_wide.c.inc) Unicorn: 真 AF 包注册的处理表,
原厂被调方 mock (框中心/框内/换算/提交/检测窗/build/
GetInfoData/几何), 逐适配器驱动放行与回原厂两路.

证门逻辑与当帧字段写, 不证真机侦测/对焦/绘制 (原厂引擎、
CV 任务、显示栈都不在 Unicorn 里). 宿主桩的关/视频/无包
回放在 loader/tests/test_wide_af_unicorn.py.
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_af_unicorn as t  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR,  # noqa
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

OBJ, STACK = 0xC3100000, 0xC3380000
CV, MSG, A4, DISP = 0xC252ADA0, 0xC1F973EC, 0xC24DC334, 0xC181B7D8
NAMES = ["animal", "submit", "detwin", "keep", "route", "select",
         "preview", "frame", "publish", "dispmode", "disppos",
         "outline", "pdaf", "desc", "engset", "engmsg"]
STOPS = {0x10073BA2, 0x10073B86, 0x10073E1E, 0x100B9166,
         0x100BB4AA, 0x100BB496, 0x100BB564, 0x100BB50C,
         0x1016A590, 0x1016A3C2, 0x1016A612, 0x1016B7EA,
         0x1016E5AA, 0x1016E5A6, 0x103688A8, 0x1036888A,
         0x10368374, 0x10368362, 0x104394EC,
         0x1011410C, 0x101854E6, 0x100E849A, 0x100E8B56}
N = 0


def eq(a, b, what):
    global N
    N += 1
    assert a == b, f"{what}: {a!r} != {b!r}"


class W:
    def __init__(self):
        s = self.s = t.Sim()
        s.init()
        self.tab = {n: s.r32(s.wide[0] + 4 * i)
                    for i, n in enumerate(NAMES)}
        self.area, self.calls = 4, []
        self.vt_rc = 0
        s.mocks.update({
            0x10163F24: self.m_center, 0x10164148: self.m_in,
            0x10073044: lambda: 0,          # map: 恒等
            0x101EB01C: lambda: self.calls.append("submit") or 0x2A,
            0x100B9016: self.m_detwin,
            0x1016A326: self.m_build,
            0x10164BFA: lambda: self.area,
            0x10170F2C: self.m_zero,
            0x10367B26: self.m_prepare,
            0x10465D58: lambda: self.calls.append("clip") or 1,
            0x1048B53A: lambda: 9,
            0x105282C4: lambda: self.calls.append("add") or 0,
            0x10400000: lambda: self.calls.append("vtable") or self.vt_rc,
            0x10113F04: lambda: self.calls.append(("pdaf_setup", self.s.reg(3), self.s.reg(1))) or 0,
            0x10184EFA: lambda: self.calls.append(("desc_subject", self.s.reg(1))) or 0,
            0x1018D716: lambda: self.calls.append(("prepare", self.s.r32(0xC21838D0))) or 0,
        })
        self.hit = None
        s.uc.hook_add(UC_HOOK_CODE, self._code)

    def _code(self, uc, addr, size, _):
        if addr in STOPS:
            self.hit = addr
            uc.emu_stop()

    def box(self, a):
        return struct.unpack("<4h", bytes(self.s.uc.mem_read(a, 8)))

    def wbox(self, a, b):
        self.s.uc.mem_write(a, struct.pack("<4h", *b))

    def m_center(self):
        b = self.box(self.s.reg(0))
        self.s.uc.mem_write(self.s.reg(1), struct.pack(
            "<2h", (b[0] + b[2]) // 2, (b[1] + b[3]) // 2))
        return 0

    def m_in(self):
        b = self.box(self.s.reg(0))
        x, y = struct.unpack("<2h", bytes(
            self.s.uc.mem_read(self.s.reg(1), 4)))
        return int(b[0] <= x <= b[2] and b[1] <= y <= b[3])

    def m_detwin(self):
        self.s.uc.mem_write(self.s.reg(2), struct.pack("<2H", 111, 222))
        return 0

    def m_build(self):
        sp = self.s.uc.reg_read(UC_ARM_REG_SP)
        self.calls.append(("build", self.s.r32(sp)))
        return 0x5A

    def m_zero(self):
        self.s.uc.mem_write(self.s.reg(0), bytes(self.s.reg(1)))
        return 0

    def m_prepare(self):
        self.calls.append(("prepare", self.s.uc.mem_read(self.s.reg(0) + 4, 1)[0]))
        self.s.uc.mem_write(self.s.reg(0) + 6, struct.pack("<2H", 300, 200))
        return 0

    def run(self, name, regs=None, sp=STACK):
        s = self.s
        r = [0x11110000 + i for i in range(13)]
        for i, v in (regs or {}).items():
            r[i] = v
        for i, v in enumerate(r):
            s.uc.reg_write(UC_ARM_REG_R0 + i, v)
        s.uc.reg_write(UC_ARM_REG_SP, sp)
        s.uc.reg_write(UC_ARM_REG_LR, 0x10099999)
        self.hit = None
        s.uc.emu_start(self.tab[name], 0, count=100000)
        return [s.uc.reg_read(UC_ARM_REG_R0 + i) for i in range(13)]

    def a4(self, v):
        self.s.uc.mem_write(A4, bytes([v]))


def main():
    w = W()
    s = w.s
    # animal
    s.w32(CV + 0xF6C, 1)
    w.run("animal", {0: 4, 5: CV}); eq(w.hit, 0x10073BA2, "animal L")
    w.run("animal", {0: 6, 5: CV}); eq(w.hit, 0x10073BA2, "animal auto")
    w.run("animal", {0: 3, 5: CV}); eq(w.hit, 0x10073BA2, "animal S")
    w.run("animal", {0: 2, 5: CV}); eq(w.hit, 0x10073B86, "animal 动态原厂")
    s.w32(CV + 0xF6C, 0)
    w.run("animal", {0: 4, 5: CV}); eq(w.hit, 0x10073B86, "animal CV 关")

    # submit: ctx 宽 L + a4 + 框 -> 藏中心; a4=0/自动区域不写
    outer, ctx, req = OBJ, OBJ + 0x1000, OBJ + 0x2000
    s.w32(outer + 0x130, ctx)
    s.w32(outer + 0x74, OBJ + 0x3000)
    s.uc.mem_write(OBJ + 0x3000 + 0x22, struct.pack("<2H", 6048, 4024))
    s.uc.mem_write(ctx + 0x20, b"\x04"); s.uc.mem_write(ctx + 0x38, b"\x02")
    w.wbox(ctx + 0xE4, (1000, 800, 3000, 2400))
    s.uc.mem_write(ctx + 0xEC, struct.pack("<2H", 6048, 4024))
    s.w32(CV + 0xF6C, 1)

    def submit():
        s.uc.mem_write(req, bytes(0x2C))
        w.calls.clear()
        out = w.run("submit", {0: 0x201, 2: req, 3: 77, 4: outer, 6: 0x201})
        eq(w.hit, 0x10073E1E, "submit 续行")
        eq(out[0], 0x2A, "submit 返回值")
        eq(w.calls, ["submit"], "原厂提交一次")
        return bytes(s.uc.mem_read(req, 0x2C))
    q = submit()
    eq(q[0x11], 1, "藏点有效")
    eq(struct.unpack_from("<H", q, 0x12)[0], 2000, "藏点 x")
    eq(struct.unpack_from("<H", q, 0x1A)[0], 1600, "藏点 y")
    s.uc.mem_write(ctx + 0x38, b"\x00")
    eq(submit()[0x11], 0, "a4 关不藏点")
    s.uc.mem_write(ctx + 0x38, b"\x03"); s.uc.mem_write(ctx + 0x20, b"\x06")
    eq(submit()[0x11], 0, "自动区域不藏点")
    s.uc.mem_write(ctx + 0x20, b"\x04"); w.wbox(ctx + 0xE4, (0, 0, 0, 0))
    eq(submit()[0x11], 0, "框无面积不藏点")
    w.wbox(ctx + 0xE4, (1000, 800, 3000, 2400))

    # detwin
    job, centre = OBJ + 0x4000, OBJ + 0x4800
    s.uc.mem_write(job + 0x191, b"\x01")
    s.uc.mem_write(job + 0x192, struct.pack("<H", 2000))
    s.uc.mem_write(job + 0x19A, struct.pack("<H", 1600))
    w.run("detwin", {0: job, 1: job + 0xBA, 2: centre, 3: centre + 4})
    eq(w.hit, 0x100B9166, "detwin 续行")
    eq(struct.unpack("<2H", bytes(s.uc.mem_read(centre, 4))),
       (2000, 1600), "检测窗中心换 L 中心")
    s.uc.mem_write(job + 0x191, b"\x00")
    w.run("detwin", {0: job, 1: job + 0xBA, 2: centre, 3: centre + 4})
    eq(struct.unpack("<2H", bytes(s.uc.mem_read(centre, 4))),
       (111, 222), "无藏点原厂中心")

    # keep / route: 指针链 + a4, 空链回原厂
    st = OBJ + 0x5000
    s.w32(st + 0x1C, outer)
    s.uc.mem_write(ctx + 0x38, b"\x02")
    w.run("keep", {0: st, 2: CV, 5: 4}); eq(w.hit, 0x100BB4AA, "keep L")
    w.run("route", {0: 4, 5: st}); eq(w.hit, 0x100BB564, "route L")
    s.w32(st + 0x1C, 0)
    w.run("keep", {0: st, 2: CV, 5: 4}); eq(w.hit, 0x100BB496, "keep 空链")
    w.run("route", {0: 4, 5: st}); eq(w.hit, 0x100BB50C, "route 空链")
    s.w32(st + 0x1C, outer); s.uc.mem_write(ctx + 0x38, b"\x00")
    w.run("keep", {0: st, 2: CV, 5: 4}); eq(w.hit, 0x100BB496, "keep a4 关")
    w.run("keep", {0: st, 2: CV, 5: 6}); eq(w.hit, 0x100BB4AA, "keep 自动")

    # preview / frame: L 框栈参
    w.calls.clear()
    out = w.run("preview", {4: OBJ, 5: outer})
    eq((w.hit, w.calls, out[0]),
       (0x1016A612, [("build", OBJ + 0x78)], 0x5A), "preview ROI 栈参")
    w.calls.clear()
    s.w32(OBJ + 0x1000, ctx)
    w.run("frame", {4: OBJ, 5: OBJ + 0x1000, 8: OBJ + 0x9C})
    eq((w.hit, w.calls), (0x1016B7EA, [("build", OBJ + 0x94)]),
       "frame ROI 栈参")

    # select: 框内收 / 框外与无主体目标 0 / ROI 空与非 L 回原厂
    out_b, subj, roi = OBJ + 0x6000, OBJ + 0x7000, OBJ + 0x7800
    w.wbox(roi, (1000, 800, 3000, 2400))
    w.wbox(subj + 0x38, (1800, 1400, 2200, 1800))
    s.uc.mem_write(subj + 0x20, b"\x00\x02"); s.w32(subj + 0x2C, 1)
    w.a4(2); w.area = 4
    s.w32(STACK + 0x30, roi)

    def select():
        s.uc.mem_write(out_b, bytes(0x2C0))
        return w.run("select", {4: out_b, 5: 0, 6: subj})
    select()
    eq(w.hit, 0x1016A590, "select 汇合")
    eq((s.r32(out_b + 0x28C), s.r32(out_b + 0x2AC)), (1, 1), "目标/主体 1")
    eq(s.uc.mem_read(out_b + 0x2A9, 1), b"\x02", "主体状态")
    eq(w.box(out_b + 4), (1800, 1400, 2200, 1800), "主体框")
    w.wbox(subj + 0x38, (4000, 1400, 4400, 1800))
    select(); eq(s.r32(out_b + 0x28C), 0, "框外目标 0 不回原厂")
    eq(w.hit, 0x1016A590, "框外仍汇合")
    w.wbox(subj + 0x38, (1800, 1400, 2200, 1800)); s.w32(subj + 0x2C, 0)
    select(); eq(s.r32(out_b + 0x28C), 0, "无主体目标 0")
    s.w32(subj + 0x2C, 1); s.w32(STACK + 0x30, 0)
    out = select()
    eq(w.hit, 0x1016A3C2, "ROI 空回原厂 (开关竞态)")
    eq((out[10], out[11]), (0xC235318C, 1), "原厂路 sl/fp")
    s.w32(STACK + 0x30, roi); w.area = 6
    select(); eq(w.hit, 0x1016A3C2, "自动区域回原厂")
    w.area = 4; w.a4(0)
    select(); eq(w.hit, 0x1016A3C2, "a4 关回原厂")
    w.a4(2)

    # publish: 框内发主体, 动物状态 3 发区域
    w.wbox(STACK + 4, (1000, 800, 3000, 2400))
    w.run("publish", {0: 4, 4: subj, 5: OBJ + 0x8000})
    eq(w.hit, 0x1016E5AA, "publish 主体")
    s.uc.mem_write(subj + 0x21, b"\x03")
    out = w.run("publish", {0: 4, 4: subj, 5: OBJ + 0x8000})
    eq((w.hit, out[0], out[1]), (0x1016E5A6, 0, 3), "publish 动物发区域")
    s.uc.mem_write(subj + 0x21, b"\x02")

    # dispmode: 主体包借样式; 实况不一致回原厂且标志正确
    pkt = OBJ + 0x9000
    s.uc.mem_write(pkt, bytes(0x360))
    s.uc.mem_write(pkt + 0x44, b"\x04"); s.uc.mem_write(pkt + 0x5C, b"\x02")
    s.uc.mem_write(pkt + 0x56, b"\x02")
    s.w32(pkt + 0x328, 1); s.w32(pkt + 0x348, 1)
    s.uc.mem_write(pkt + 0x9C, struct.pack("<2H", 6048, 4024))
    w.wbox(pkt + 0xA0, (1800, 1400, 2200, 1800))
    s.uc.mem_write(MSG + 0x44, b"\x04")
    out = w.run("dispmode", {0: pkt})
    eq((w.hit, out[0], out[4]), (0x103688A8, pkt, 0), "dispmode 主体样式")
    s.uc.mem_write(MSG + 0x44, b"\x06")
    out = w.run("dispmode", {0: pkt})
    eq((w.hit, out[1]), (0x1036888A, 4), "dispmode 实况不一致原厂")
    cpsr = s.uc.reg_read(UC_ARM_REG_CPSR)
    eq((bool(cpsr >> 31), bool(cpsr & (1 << 29))), (True, False),
       "dispmode cmp r1,#7 标志")
    s.uc.mem_write(MSG + 0x44, b"\x04")

    # disppos
    s.w32(DISP + 0x6C, pkt); s.uc.mem_write(DISP + 2, b"\x05")
    w.run("disppos", {0: 0, 4: DISP}); eq(w.hit, 0x10368374, "disppos 主体")
    s.uc.mem_write(DISP + 2, b"\x01")
    w.run("disppos", {0: 0, 4: DISP}); eq(w.hit, 0x10368362, "disppos 原厂")

    # outline: 虚表真调 + 追加; 满 42 不追加; 虚表非零原样带回
    draw, geom, cmd, vt = OBJ + 0xA000, OBJ + 0xB000, OBJ + 0xC000, OBJ + 0xD000
    s.w32(vt + 4, 0x10400001)
    s.uc.mem_write(geom + 4, b"\x05")
    s.uc.mem_write(cmd + 0x18, struct.pack("<H", 10))
    w.calls.clear(); w.vt_rc = 0
    out = w.run("outline", {4: draw, 5: geom, 6: OBJ, 7: cmd, 8: vt,
                            10: 1, 11: draw + 0x40C})
    eq(w.hit, 0x104394EC, "outline 续行")
    eq(w.calls, ["vtable", ("prepare", 4), "clip", "add"], "外框追加全路 L 样式4")
    eq((out[0], out[4]), (0, 0x10400001), "outline r0/r4")
    s.uc.mem_write(cmd + 0x18, struct.pack("<H", 42)); w.calls.clear()
    w.run("outline", {4: draw, 5: geom, 7: cmd, 8: vt, 10: 1,
                      11: draw + 0x40C})
    eq(w.calls, ["vtable"], "线满 42 不追加")
    w.vt_rc = 5; w.calls.clear()
    out = w.run("outline", {4: draw, 5: geom, 7: cmd, 8: vt, 10: 1,
                            11: draw + 0x40C})
    eq((w.calls, out[0]), (["vtable"], 5), "虚表非零原样")

    # pdaf/desc: 框内主体恢复原厂主体路, 框外/无主体原厂大区域
    g = 0xC235318C
    s.uc.mem_write(g + 0x20, b"\x00\x02"); s.w32(g + 0x2C, 1)
    w.wbox(g + 0x38, (1800, 1400, 2200, 1800))
    s.uc.mem_write(ctx + 0x20, b"\x04")
    s.uc.mem_write(ctx + 0x31, b"\x00\x02")
    w.wbox(ctx + 0xE4, (1000, 800, 3000, 2400)); w.area = 4; w.a4(2)
    w.calls.clear()
    out = w.run("pdaf", {0: 1, 4: ctx + 32, 5: 3, 6: 2, 7: 0, 8: OBJ + 0xE000, 9: 1, 10: outer})
    eq((w.hit, w.calls, out[7]), (0x1011410C, [("pdaf_setup", 1, 4)], 1), "pdaf 框内主体路")
    w.wbox(g + 0x38, (4000, 1400, 4400, 1800)); w.calls.clear()
    out = w.run("pdaf", {0: 1, 4: ctx + 32, 5: 3, 6: 2, 7: 0, 8: OBJ + 0xE000, 9: 1, 10: outer})
    eq((w.calls, out[7]), ([("pdaf_setup", 0, 3)], 0), "pdaf 框外大区域")
    w.wbox(g + 0x38, (1800, 1400, 2200, 1800))
    desc = OBJ + 0xF000
    s.uc.mem_write(desc + 333, b"\x04"); s.w32(desc + 376, 0xDEADBEEF); w.calls.clear()
    w.run("desc", {0: 0, 4: desc, 7: outer})
    eq((w.hit, w.calls), (0x101854E6, [("desc_subject", desc + 376)]), "desc 框内填主体")
    s.w32(g + 0x2C, 0); w.calls.clear()
    w.run("desc", {0: 0, 4: desc, 7: outer})
    eq((w.calls, s.r32(desc + 376)), ([], 0), "desc 无主体清零")
    s.uc.mem_write(desc + 333, b"\x06"); w.calls.clear()
    w.run("desc", {0: 0, 4: desc, 7: outer})
    eq(w.calls, [("desc_subject", desc + 376)], "desc 自动区域原厂")
    # engset/engmsg: area4 类1 模式3 -> 预备时已是 4, 消息前
    # 恢复 3 且 tbb 寄存器不动; 类0 不写; 真自动不误伤
    ws, d = 0xC21838C0, 0xC2152370 + 0xC30
    s.w32(0xC219527C, d); s.uc.mem_write(d + 0x14D, b"\x04")
    s.w32(d + 0x178, 1); s.w32(ws + 0x10, 3); w.calls.clear()
    w.run("engset", {0: ws, 1: ws + 0xD314})
    eq((w.hit, w.calls), (0x100E849A, [("prepare", 4)]), "engset 写4再预备")
    s.w32(OBJ + 0x74, ws); s.w32(ws + 0x7C, 0x5EED)
    out = w.run("engmsg", {0: 1, 2: 4, 3: 3, 4: OBJ})
    eq((w.hit, s.r32(ws + 0x10), out[0], out[2], out[3], out[1], out[6]),
       (0x100E8B56, 3, 1, 4, 3, ws, 0x5EED), "engmsg 恢复3 寄存器原样")
    s.w32(d + 0x178, 0); s.w32(ws + 0x10, 3); w.calls.clear()
    w.run("engset", {0: ws, 1: ws + 0xD314})
    eq(w.calls, [("prepare", 3)], "engset 类0 原厂")
    s.uc.mem_write(d + 0x14D, b"\x06"); s.w32(d + 0x178, 1)
    s.w32(ws + 0x10, 4); w.calls.clear()
    w.run("engset", {0: ws, 1: ws + 0xD314})
    w.run("engmsg", {0: 1, 2: 4, 3: 3, 4: OBJ})
    eq(s.r32(ws + 0x10), 4, "真自动消息 area 不误伤")

    # ---- 宽 S (区域3) 全链: 与 L 同纪律, 三处分叉单验 ----
    s.uc.mem_write(ctx + 0x20, b"\x03"); s.uc.mem_write(ctx + 0x38, b"\x02")
    s.w32(CV + 0xF6C, 1); s.w32(outer + 0x74, OBJ + 0x3000)
    q = submit(); eq(q[0x11], 1, "S 藏点")
    s.w32(st + 0x1C, outer)
    w.run("keep", {0: st, 2: CV, 5: 3}); eq(w.hit, 0x100BB4AA, "keep S")
    w.run("route", {0: 3, 5: st}); eq(w.hit, 0x100BB564, "route S")
    w.run("keep", {0: st, 2: CV, 5: 2}); eq(w.hit, 0x100BB496, "keep 动态原厂")
    w.area = 3; w.a4(2); s.w32(STACK + 0x30, roi)
    s.w32(subj + 0x2C, 1); w.wbox(subj + 0x38, (1800, 1400, 2200, 1800))
    select(); eq(s.r32(out_b + 0x28C), 1, "select S 框内")
    w.wbox(subj + 0x38, (4000, 1400, 4400, 1800))
    select(); eq(s.r32(out_b + 0x28C), 0, "select S 框外目标0")
    w.wbox(subj + 0x38, (1800, 1400, 2200, 1800))
    w.run("publish", {0: 3, 4: subj, 5: OBJ + 0x8000})
    eq(w.hit, 0x1016E5AA, "publish S 主体")
    s.uc.mem_write(pkt + 0x44, b"\x03"); s.uc.mem_write(MSG + 0x44, b"\x03")
    out = w.run("dispmode", {0: pkt})
    eq(w.hit, 0x103688A8, "dispmode S 主体样式")
    s.uc.mem_write(MSG + 0x44, b"\x04")
    w.run("dispmode", {0: pkt})
    eq(w.hit, 0x1036888A, "dispmode 包S实况L 回原厂")
    s.uc.mem_write(MSG + 0x44, b"\x03"); s.uc.mem_write(DISP + 2, b"\x05")
    w.run("disppos", {0: 0, 4: DISP}); eq(w.hit, 0x10368374, "disppos S")
    s.uc.mem_write(cmd + 0x18, struct.pack("<H", 10)); w.vt_rc = 0
    w.calls.clear()
    w.run("outline", {4: draw, 5: geom, 6: OBJ, 7: cmd, 8: vt,
                      10: 1, 11: draw + 0x40C})
    eq(w.calls, ["vtable", ("prepare", 3), "clip", "add"], "S 外框样式3 不是 L 尺寸")
    # pdaf S: 原厂 tbb 给 r7=1/r5=2, 框内只改模式参数 2->4
    s.uc.mem_write(g + 0x20, b"\x00\x02"); s.w32(g + 0x2C, 1)
    w.wbox(g + 0x38, (1800, 1400, 2200, 1800)); w.calls.clear()
    out = w.run("pdaf", {0: 1, 4: ctx + 32, 5: 2, 6: 2, 7: 1,
                         8: OBJ + 0xE000, 9: 1, 10: outer})
    eq((w.calls, out[7], out[5]), ([("pdaf_setup", 1, 4)], 1, 4), "pdaf S 框内模式4")
    w.wbox(g + 0x38, (4000, 1400, 4400, 1800)); w.calls.clear()
    out = w.run("pdaf", {0: 1, 4: ctx + 32, 5: 2, 6: 2, 7: 1,
                         8: OBJ + 0xE000, 9: 1, 10: outer})
    eq((w.calls, out[5]), ([("pdaf_setup", 1, 2)], 2), "pdaf S 框外原厂模式2")
    w.wbox(g + 0x38, (1800, 1400, 2200, 1800))
    s.uc.mem_write(desc + 333, b"\x03"); w.calls.clear()
    w.run("desc", {0: 0, 4: desc, 7: outer})
    eq(w.calls, [("desc_subject", desc + 376)], "desc S 填主体")
    s.w32(g + 0x2C, 0); s.w32(desc + 376, 0xDEADBEEF); w.calls.clear()
    w.run("desc", {0: 0, 4: desc, 7: outer})
    eq((w.calls, s.r32(desc + 376)), ([], 0), "desc S 无主体清零")
    # 引擎 S: 模式2+类1 -> 窗口内4, 消息前恢复2; 模式意外不写
    s.uc.mem_write(d + 0x14D, b"\x03"); s.w32(d + 0x178, 1)
    s.w32(ws + 0x10, 2); w.calls.clear()
    w.run("engset", {0: ws, 1: ws + 0xD314})
    eq(w.calls, [("prepare", 4)], "engset S 写4")
    s.w32(OBJ + 0x74, ws)
    w.run("engmsg", {0: 1, 2: 4, 3: 3, 4: OBJ})
    eq(s.r32(ws + 0x10), 2, "engmsg S 恢复2 (消息 area3)")
    s.w32(ws + 0x10, 3); w.calls.clear()
    w.run("engset", {0: ws, 1: ws + 0xD314})
    eq(w.calls, [("prepare", 3)], "engset S 模式意外不写")
    s.w32(d + 0x178, 0); s.w32(ws + 0x10, 2); w.calls.clear()
    w.run("engset", {0: ws, 1: ws + 0xD314})
    eq(w.calls, [("prepare", 2)], "engset S 类0 原厂")
    assert not s.bad_writes, s.bad_writes[:8]
    print(f"WIDE ADAPTER UNICORN PASS: {N} checks (animal/submit/"
          "detwin/keep/route/select/jobs/publish/display/outline, "
          "stock fallbacks, NULL ROI, capacity 42, engine "
          "nail set/restore)")


if __name__ == "__main__":
    main()
