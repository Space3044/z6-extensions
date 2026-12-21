#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AF.PATCH 构建 (骨架+真功能整合): 汇编胶水 (菜单/配置/定时器) + C 功能 blob.

复用 z6-extensions/packages/common/package_common.py 的包形/INIT/
字库断言/重定位断言 (九个包同一套), 不再 import 探针时期的
menu-evidence MK. 定时器/时钟/FILESVC 形态抄 AFPRB 探针
(真机跑通) 与 JOY 配置 (CRC16), 子菜单形态抄 SOUND/GRID/PIXEL 现行包.

菜单形态 (2026-12-18 重组, 用户原话「它们两个设个子菜单, 别
共用。为什么那个对焦扩展还是 4/4 呢？」): 一行「对焦扩展」
(flags 0x403, 闲时空白 -- 计数必误导: 陷阱/自动互斥且开机恒
关、进菜单解除, 6/6 永达不到, 4/4 又漏两个功能; 上膛显
TRAP/AUTO) + 组 4 六子行, 其中陷阱对焦/自动拍摄是入口, 经
固件 menu_sub_open 原地翻到各自真子页 (组 5 陷阱 2 行 / 组 6
自动 8 行, 原地拨留页, 返回回对焦扩展). v6 (2026-12-18 用户
决定): 陷阱对焦/自动拍摄放父页最后两行; 九个多值设置不再
按 OK 循环, 点进去是固件宿主 choice 列表页 (5 行窗滚动,
上限 32 项, 本包最多 7 项; 当前值 * 标记且光标落当前项,
OK 选定落盘回子页, 左键返回不改; 无预听, preview 是空操作).
开关仍原地拨. choice 从嵌套行打开是宿主设计内路径
(menu_host: retview=子页, flip 按当前组计数+嵌套标题重写槽,
光标回 state+52 的打开行, back 先退 choice 再退嵌套), 整合
测试跑真宿主核全程; 未真机. v7 (2026-12-18 用户决定): 陷阱/
自动子页改逻辑顺序 (见 ALL_ROWS 注释), HUD 提示改具体原因文案. v8
(2026-12-18 用户决定): 不再写 AF.LOG/AUTO.LOG (旧日志不碰,
日志格式化只留 host 测试 sink), 上膛提示只报状态、不写解除方式. v9
(2026-12-18): 自动/陷阱拍摄请求 req+1 改 0, 画质按相机设置
(原抄 PIXEL 的 1 强制 NEF, 见 remote-v7 README). v10
(2026-12-18 用户决定): 陷阱启动对齐自动 -- 开关上膛后持续
检测, 半按/AF-ON 改取消上膛, 启动方式行删掉 (陷阱子页只剩
开关+连拍张数), AF.CFG byte6 退役留位旧值无义. v11 (2026-12-18 用户决定,
未真机): 自动拍摄改模拟按键 (../common/key_sim.c.inc, 与 REMOTE v8 共用;
半按对焦 500ms/全按脉冲/未合焦仍拍退直接请求/每组复查单张
自拍包围/残留遮罩), 陷阱保持直接请求. 先测 REMOTE 定忙窗口. v12 (2026-12-18, 「拍几组后自己退出」):
忙不记失败/拒拍连续 60s 才解除/曝光超时等回闲/配置瞬变
2s 确认/删 30 分钟上限/解除提示逐原因具体化 (见 af_auto.h).
v13 (2026-12-18, REMOTE v8 真机定罪同修): 自动模拟按键退役
忙判据, 固定持有 200ms+快门估算周期, B/Time 明拒, 拒拍账只留
真信号 (见 af_auto.h). v14 (2026-12-18 用户明确要求加回日志):
Z6/AF.LOG 只记陷阱/自动, RAM 双缓冲 worker 安全时机落盘,
128KiB 封顶截断停记, 拍摄逻辑不动 (见 af_auto.c.inc). v15
(2026-12-18 用户纠正 v10): 半按只取消, 启动方式行恢复两档
(0 自动持续检测默认 / 1 按住 AF-ON 按钮; 含半按的旧 0/2
不回来, 旧配置映射见 af_auto.h), 陷阱子页 开关/启动方式/
连拍张数; 按键解除提示按模式; 同日用户决定 AF 日志去掉,
包内不写 AF.LOG (写卡+格式化整套编译期摘除, AU_NO_LOG). v16
(2026-12-18 用户决定): AF-ON 档改点按开关 (按住会抖; 点开/
点停/半按彻底取消, 编码与旧配置映射不动, 见 af_auto.h).
配置对齐 Z7II (2026-12-18 用户决定): AF.CFG v2 20B 九设置
字节, v1 安全迁移 (开关+连拍张数映射, 其余默认); 开关不持久化. 独立 AUTO 包作废:
它的定时器 0x26/AUTO.CFG 释放, 本包一条定时器链 (0x1E) 一个
worker. 依赖固件 menu_sub_open + 字库「阱」: 两项都硬断言
(fail-closed). 入口
action_fn 宿主不调用 (enter_sub 直接开页), 故 worker 重试在
拨开关动作里; 子行拨开关后宿主自己刷新值槽并留页, ON/OFF
走正规右侧值槽, 包不再依赖宿主内部布局. AF 子页其后已在真机使用
(见 ../README.md 真机状态).

resident 只进包头, 不烧进包体 (探针烧了, 这里故意不烧):
包体与 resident 无关, --resident 换批不用改代码, 兼容时也可
只重盖章. 宿主地址全部读 loader-manifest.json.

构建经 packages/common/cli.py 的统一入口 (../build_packages.py
或本目录 build.py; 原厂 EG、loader 清单与 resident 的来源见
../README.md「构建」). 固件依赖 (嵌套子页、子行数、字库「阱」)
一律硬断言, 不再有临时放行开关. 本文件头注中的历史批次与研究
文档名属溯源记录, 不保证在本仓库中可解析.
"""
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
import package_common  # noqa: E402
from package_common import (CLOCK_NOW, F_CLOSE, F_MALLOC, F_OPEN,  # noqa: E402
                            F_READ, F_WRITE, _check_hud_widths,
                            _check_label, _label_table_asm, build_tail,
                            check_labels, pack)

# 父页六行顺序 (v6 用户指定, 字数排序让位): 手动对焦距离
# 显示 / AF-C 对焦框绿色 / AF-C 增强 / 3D 跟踪, 陷阱对焦+
# 自动拍摄最后两行. 嵌套子页开关第一 (SOUND/PIXEL/GRID
# 先例, 且光标默认落开关行, 日常上膛两下), 其余逻辑顺序
# (v7 用户决定, 字数降序推翻; 明细见 ALL_ROWS).
# 行编码 (af_row_tab): 0x1..0x8 = AF.CFG byte4 开关位 (一位
# 不变: 0x1 绿框 0x2 距离 0x4 3D 0x8 AF-C), 0x10|模式 = 该
# 模式开关 (1 陷阱 2 自动, 互斥不持久化), 0x30|模式 = 子页
# 入口 (组 4+模式), 0x40|字段 = choice 列表. 英文全 <=24.
ROWS = [
    ("手动对焦距离显示", "MF distance display", 0x2),
    ("AF-C 对焦框绿色", "Green AF-C points", 0x1),
    ("AF-C 增强", "AF-C enhancement", 0x8),
    ("3D 跟踪", "3D tracking", 0x4),
    # 宽区域位 0x20: 0x10 是行编码模式位, 永久留空 (别顺手补齐).
    ("宽区域侦测", "Wide-area detection", 0x20),  # 管宽 S+L; 配置位/CFG byte15 不动
    ("陷阱对焦", "Trap focus", 0x31),
    ("自动拍摄", "Auto capture", 0x32),
]
# 设置字段 (顺序=AF.CFG v2 byte6..14=af_auto.h AU_SET_*, 三处
# 同账): (右侧值槽短写表, 默认索引). 值槽实账: 矩形 x622..702
# 共 80px (menu_host geometry, 原厂顶层页同), style2 字体19
# 36px tracking2 等宽半角, 每字符步进 20px, 串宽 20n-2
# (hud_host 字表+QEMU 原厂画字校准) -- 4 字符=78px 装得下,
# 5 字符=98px 溢出矩形 (原厂画字不裁, 会压向标签, 不冒险).
# 故短写全 <=4 字符, 中英文同一套 ASCII (值槽宿主合同就是
# ASCII, ON/OFF 先例), 全名/完整说明在 choice 列表里. 构建
# 断言逐串算像素宽. 配置对齐 Z7II (2026-12-18 用户决定).
FIELDS = [
    (("AUTO", "AFON"), 0),                         # 0 启动方式 持续(默认)/AF-ON点按
    (("1", "2", "3", "4", "5", "10", "20"), 0),    # 1 陷阱连拍张数
    (("OFF", "1", "2", "3", "4", "5"), 1),         # 2 主体检测
    (("OFF", "ANY", "LEFT", "RGT", "UP", "DOWN"), 0),    # 3 运动
    (("1", "2", "3", "4", "5"), 2),                # 4 运动速度 3
    (("FULL", "1/2", "1/3"), 0),                   # 5 目标区域
    (("1", "2", "3", "4", "5", "10", "20"), 2),    # 6 自动连拍张数 3
    (("0s", "2s", "5s", "10s", "30s", "1min", "5min"), 2),  # 7 触发间隔 5s
    (("SKIP", "FIRE"), 0),                         # 8 未合焦不拍摄
]
# choice 列表文案 (与 FIELDS 同序同档, 构建断言逐档对齐):
# (zh, en), 列表里宿主不走 {zh,en} 表 (label_fn 回裸 UTF-16),
# 包在打开时按原厂语言 getter 缓存语种 (PIXEL 标定列表先例:
# 26 简体, 其余英文). 数值含义按 af_auto.c.inc 实账写: 主体
# 档=框面积下限占画面比例, 速度档=穿过画面秒数, 区域=中央
# 保留比例. 标记 * / 空格前缀 (GRID/PIXEL 先例), 含标记
# <=24 单元 (UTF-16 槽上限), 中文字形走扩展字库断言.
_FRAMES_LABELS = [("1 张", "1 shot")] + [
    (f"{n} 张", f"{n} shots") for n in (2, 3, 4, 5, 10, 20)]
CHOICE_LABELS = [
    [("自动持续检测", "Continuous detection"),
     ("AF-ON 按钮开关", "AF-ON button toggle")],  # 无半按档; v16 点按
    _FRAMES_LABELS,
    [("关闭", "Off")] + [
        (f"{i}（至少 {p}%）", f"{i} (min. {p}%)")
        for i, p in enumerate(("2.5", "5", "10", "15", "20"), 1)],
    [("关闭", "Off"), ("任意方向", "Any direction"),
     ("向左", "Left"), ("向右", "Right"),
     ("向上", "Up"), ("向下", "Down")],
    [(f"{i}（{6 - i} 秒穿画面）", f"{i} ({6 - i} s across frame)")
     for i in range(1, 6)],
    [("全画面", "Entire frame"), ("中央 1/2", "Central 1/2"),
     ("中央 1/3", "Central 1/3")],
    _FRAMES_LABELS,
    [("0 秒", "0 s"), ("2 秒", "2 s"), ("5 秒", "5 s"),
     ("10 秒", "10 s"), ("30 秒", "30 s"),
     ("1 分钟", "1 min"), ("5 分钟", "5 min")],
    [("不拍摄", "Do not shoot"), ("仍然拍摄", "Shoot anyway")],
]
assert [len(c) for c in CHOICE_LABELS] == [len(v) for v, _d in FIELDS]
CHOICE_OPTIONS = sum(len(v) for v, _d in FIELDS)    # 45, 标签表账
CHOICE_STRIDE = 48          # UTF-16 固定宽: 标记+文案+NUL <=48B
assert CHOICE_STRIDE == 48  # af_ch_label_fn 用 <<5+<<4 算, 改宽先改汇编
LANG_GETTER = 0x10409234    # 原厂 DSID getter (PIXEL pix_get 真机在用;
                            # 0x1100=语言, 26 简体, 宿主同一 getter)
NEST_LABELS = {
    "sw": ("开关", "Enable"),
    "frames": ("连拍张数", "Shots per trigger"),
    "wait": ("触发间隔", "Trigger interval"),
    "subject": ("主体检测", "Subject detection"),
    "speed": ("运动速度", "Motion speed"),
    "area": ("目标区域", "Target area"),
    "unfocused": ("未合焦时", "If not in focus"),
    "motion": ("运动", "Motion"),
    "start": ("启动方式", "Start method"),
}
# 子页行序 (v7 逻辑顺序, 2026-12-18 用户决定; 原中文汉字数
# 降序推翻): 开关第一 (先例+光标); 陷阱 启动方式·连拍张数
# (v15 启动方式恢复, v7 原位); 自动 主体检测·运动·运动速度·
# 目标区域·连拍张数·触发间隔·未合焦时. 自动 8 行=宿主上限.
# 行编码 0x40|字段 = choice 列表, 回调按行编码分发, 故
# FIELDS/CHOICE_LABELS/AU_SET_*/AF.CFG 字段序一字不动, 只有
# 行位置/order 变. 全局序号: 6 陷阱开关 7 启动方式 8 陷阱
# 张数, 9 自动开关 10 主体 11 运动 12 速度 13 区域 14 张数
# 15 间隔 16 未合焦. 状态描述符区本就预留 17 行 (见下).
ALL_ROWS = [(4, 100 * (i + 1), f"af_sw{i}_label_str", c)
            for i, (_z, _e, c) in enumerate(ROWS)] + [
    (5, 100, "af_nest_sw_label_str", 0x11),
    (5, 200, "af_nest_start_label_str", 0x40),
    (5, 300, "af_nest_frames_label_str", 0x41),
    (6, 100, "af_nest_sw_label_str", 0x12),
    (6, 200, "af_nest_subject_label_str", 0x42),
    (6, 300, "af_nest_motion_label_str", 0x43),
    (6, 400, "af_nest_speed_label_str", 0x44),
    (6, 500, "af_nest_area_label_str", 0x45),
    (6, 600, "af_nest_frames_label_str", 0x46),
    (6, 700, "af_nest_wait_label_str", 0x47),
    (6, 800, "af_nest_unfocused_label_str", 0x48),
]
assert sorted(c for _, _, c in ROWS if c < 0x30) == [1, 2, 4, 8, 0x20]
assert len(ALL_ROWS) == 18
# 四常开项默认全开 (用户 2026-12-18 定); 陷阱/自动默认关闭且
# 开机恒关 (模式字不进配置, 任何旧/坏配置都开不出上膛).
# 卡上已有旧 AF.CFG 则照旧配置读, 删掉才全开.--defaults 隔离包.
DEFAULT_SWITCHES = 0xF
TIMER_ID = 0x1E     # 原厂扫描空闲 0c/0d/0e/0f/16/1a/1d/1e/26 中
                    # 0c focal 0d SLOW 0e sound 0f slow-host 16 PIXEL
                    # 1a HUD 1d AFPRB 探针 -- 选 1e; AUTO 合并后 0x26 释放
TIMER_START, TIMER_SETEXTRA = 0x10408ED8, 0x1040904A
# worker 任务 (探针 af_ensure_worker 逐行改名, 真机跑通过; PIXEL 同源)
TASK_TEMPLATE, TASK_EVENT_CREATE = 0xC18FE314, 0x10171008
TASK_CREATE, TASK_ENTRY = 0x10170BF6, 0x10170CEC
TASK_START, TASK_SIGNAL = 0x10170D32, 0x10170D38
TASK_DELETE, TASK_EVENT_DELETE = 0x10036048, 0x10052F20
DCACHE_CLEAN = 0x101EBD3C
SUB_GROUP = 4               # 子页组: SOUND=0 GRID=1/2 PIXEL=3 AF=4
                            # (loader 扩 8 组时划定, manifest 断言见 main)
MARKER = 0x4146504B         # 'AFPK' 字面量标记
C_STATE_OFF = 0x31C   # 18 行描述符 +0x20 (模式 0x308/退菜单 0x30c/设置 0x310)
_hdr = (HERE / "af_features.h").read_text()   # 状态账单一来源
AU_OFF = int(re.search(r"#define AF_AU_OFF (\d+)u", _hdr).group(1))
C_STATE_BYTES = int(re.search(
    r"#define AF_C_STATE_BYTES (\d+)u", _hdr).group(1))
# choice 单描述符挂 C 状态之后 (不挪既有偏移): 宿主同一时刻
# 只开一个列表且留的是描述符指针, 打开时按字段现填即可,
# 九份描述符+桩只会撑爆 adr.w 预算 (见 af_act_field 注释).
CHOICE_OFF = C_STATE_OFF + C_STATE_BYTES     # 32B 描述符
CHOICE_FIELD_OFF = CHOICE_OFF + 32           # 当前列表字段
CHOICE_LANG_OFF = CHOICE_OFF + 36            # 0 简体 1 英文
STATE_SIZE = CHOICE_OFF + 40
assert STATE_SIZE <= 4091, STATE_SIZE   # INIT adr.w state imm12
# 包状态 (十八行): +0x40 主描述符
# +0x60 register_sub 返回码 +0xa8 宿主表 (32B, +28 设置指针)
# +0xc8 描述符 (18x32; 返回码第 18 个 +0xa4 用满, 再加行撞宿主表) +0x308 模式 +0x30c 退菜单待办 +0x310 设置字节[9]
# +0x31c C 状态, 其后 choice 描述符/字段/语种 (CHOICE_*_OFF).

CONFIG = dict(
    file="AF.PATCH", version=25,
    pkg=0x41463031, name="AF",      # 'AF01', 与现行 pkg_id 无撞
    order_key=350,                  # 方案 B: 像素变化 150 之后, 遥控快门 360 前
    summary_prio=0, summary=False,
    label=("对焦扩展", "Focus extensions"),
    flags=3 | (SUB_GROUP << 8),  # 0x403 子页入口+双语表+组4
    magic_ok=0x5A364141,            # 'Z6AA' (魔数不随版走; v12 退出纪律, v11 自动模拟按键)
    magic_full=0x5A364146,          # 'Z6AF'
    magic_bad=0x5A364142)           # 'Z6AB'
# 日志 BOOT v= 必须等于包版本 (事后看日志不用猜哪版写的)
assert int(re.search(r"#define AU_LOG_VERSION (\d+)u",
                     (HERE / "af_auto.h").read_text()).group(1)) \
    == CONFIG["version"]
LABEL_TABLES = 17                   # 主行 + 七父行 + 九子页 {zh,en} 表 (宽 L +1)
                                    # (断言承重: 数据巧合不许被静默重定位)


def build_blob(man):
    """af_features.c -> PIC Thumb blob (探针 gen_af_blob 同款断言:
    只有 .text, 无未定义符号). 每次现编, 无预编译产物."""
    lv_defs = []  # 取景灰度帧已搬入本包 (af_lv.c.inc), 无固件地址
    wide = man.get("wide_af")
    assert wide and wide.get("version") == 3, \
        "manifest 无 wide_af v3 (旧批): 宽 L 引擎钉眼必须配新宿主固件"
    lv_defs.append(f"-DAF_WIDE_SET_ADDR={int(wide['set'], 16) | 1:#x}u")
    if os.environ.get("Z6_AF_WIDEL_PROBE") == "1":
        lv_defs.append("-DAF_WIDEL_PROBE")
        print("AF: WIDEL PROBE build (test only, writes "
              "Z6\\WIDEL.LOG; not a release package)")
    with tempfile.TemporaryDirectory(prefix="afpkg-") as td:
        td = pathlib.Path(td)
        ld = td / "blob.ld"
        ld.write_text(
            "SECTIONS { . = 0; .text : { *(.text) *(.text*) "
            "*(.rodata*) } /DISCARD/ : { *(.ARM.exidx) "
            "*(.comment) *(.note*) *(.ARM.attributes) } }\n")
        subprocess.run(
            [os.environ.get("Z6_CLANG", "clang"),
             "-target", "thumbv7em-none-eabi", "-mcpu=cortex-m7",
             "-mthumb", "-Os", "-ffreestanding", "-fno-builtin",
             "-fno-stack-protector", "-fno-jump-tables", "-fPIC",
             "-Wall", "-Wextra", "-Werror", *lv_defs,
             "-c", str(HERE / "af_features.c"), "-o", str(td / "a.o")],
            check=True)
        subprocess.run([os.environ.get("Z6_LD_LLD", "ld.lld"),
                        "-T", str(ld), "-o", str(td / "a.elf"),
                        str(td / "a.o")], check=True, capture_output=True)
        nm = subprocess.run(["nm", str(td / "a.elf")], check=True,
                            capture_output=True, text=True).stdout
        assert not [l for l in nm.splitlines() if " U " in l], nm
        offs = {m.group(2): int(m.group(1), 16) & ~1
                for m in map(lambda l: re.match(r"([0-9a-f]+) T (\w+)", l),
                             nm.splitlines()) if m}
        d = (td / "a.elf").read_bytes()
        e_shoff, = struct.unpack_from("<I", d, 32)
        es, enum, estr = struct.unpack_from("<HHH", d, 46)
        secs = [struct.unpack_from("<IIIIIIIIII", d, e_shoff + i * es)
                for i in range(enum)]
        strtab = secs[estr][4]
        blob, names = None, []
        for s in secs:
            if s[1] == 0 or s[5] == 0:
                continue
            name = d[strtab + s[0]:d.index(b"\0", strtab + s[0])].decode()
            if name.startswith((".symtab", ".strtab", ".shstrtab")):
                continue
            names.append(name)
            if name == ".text":
                blob = d[s[4]:s[4] + s[5]]
        assert names == [".text"], f"只有 .text 才许 (可写全局?): {names}"
        fns = ("af_feature_init", "af_feature_tick", "af_feature_worker")
        assert blob and all(f in offs for f in fns), offs
        return blob, {f: offs[f] for f in fns}


def pack_package(man, resident):
    blob, offs = build_blob(man)

    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    def mov32(reg, v):
        return (f"    movw {reg}, #0x{v & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{v >> 16:04x}\n")

    hud = {k: int(man["hud"][k], 16)
           for k in ("show", "update", "clear", "version", "state")}
    mh = man["menu_host"]
    assert mh["max_sub_groups"] > SUB_GROUP, mh["max_sub_groups"]
    assert "sub_open" in mh, "固件无 menu_sub_open (嵌套子页), 换新批 manifest"
    # choice 宿主实账 (manifest): 5 行窗滚动, 上限 32 项; 本包
    # 最多 7 项 (连拍张数/触发间隔), 装得下靠滚动不是靠一屏.
    assert mh["choice"]["max_options"] >= max(
        len(v) for v, _d in FIELDS), mh["choice"]
    assert mh["choice"]["window_rows"] == 5, mh["choice"]
    assert mh["max_sub_rows"] >= len(ROWS) and \
        ord("阱") in package_common._FONT2_EXT, (
            f"固件依赖未齐: max_sub_rows={mh['max_sub_rows']} "
            f"(需 >={len(ROWS)}), 阱字形="
            f"{ord('阱') in package_common._FONT2_EXT}")
    for zh, en, _c in ROWS:
        _check_label((zh, en))
    row_tab = bytes(c for _g, _o, _l, c in ALL_ROWS)  # idx -> 行编码
    _starts, _n = [], 0
    for _vals, _d in FIELDS:
        _starts.append(_n); _n += len(_vals)
    field_tab = b"".join(bytes((len(v), st, d, 0))
                         for (v, d), st in zip(FIELDS, _starts))
    field_strs = b"".join(x.encode().ljust(8, b"\0")
                          for v, _d in FIELDS for x in v)
    assert all(len(x) < 8 for v, _d in FIELDS for x in v)
    mode_strs = b"".join(x.ljust(8, b"\0") for x in (b"TRAP\0", b"AUTO\0"))
    cfg_path = b"A:\\Z6\\AF.CFG\0".ljust(16, b"\0")
    # choice 标签表: [语种][全局档位][* / 空格] 固定宽, 放 C
    # blob 之后经字面量标记取 (9KB 数据进代码区会撑爆 INIT 到
    # 标签表的 adr.w imm12; 现行最远已 3848/4095, 见 af_ch_*).
    def _px(text):
        # style111 36px tracking2: 宽字步进 38, ASCII 20, 串宽
        # 步进和-2 (hud_host 同一实账); 标签矩形 x78..612=534px
        return sum(38 if ord(c) >= 0x80 else 20 for c in text) - 2
    for _vals, _d in FIELDS:
        for _v in _vals:
            assert len(_v) <= 4 and 20 * len(_v) - 2 <= 80, \
                ("值槽短写超 80px", _v)
    for _zh, _en in [(z, e) for z, e, _c in ROWS] + \
            list(NEST_LABELS.values()):
        assert _px(_zh) <= 534 and _px(_en) <= 534, ("行名超宽", _zh, _en)
    for _field in CHOICE_LABELS:
        for _zh, _en in _field:
            _check_label((_zh, _en))     # 扩展字库 + ASCII + <=24
            assert len(_zh) + 1 <= 24 and len(_en) + 1 <= 24, \
                ("choice 含标记超槽", _zh, _en)
            assert _px("*" + _zh) <= 534 and _px("*" + _en) <= 534, \
                ("choice 含标记超标签矩形", _zh, _en)
    choice_labels = b""
    for _lang in (0, 1):
        for _field in CHOICE_LABELS:
            for _pair in _field:
                for _m in ("*", " "):
                    _raw = (_m + _pair[_lang]).encode("utf-16-le") \
                        + b"\0\0"
                    assert len(_raw) <= CHOICE_STRIDE, _pair
                    choice_labels += _raw.ljust(CHOICE_STRIDE, b"\0")
    assert len(choice_labels) == 2 * CHOICE_OPTIONS * 2 * CHOICE_STRIDE
    # 入口行号按 ROWS 现查 (v6 挪到最后两行后不再写死 2/3)
    trap_idx = [c for _z, _e, c in ROWS].index(0x31)
    auto_idx = [c for _z, _e, c in ROWS].index(0x32)

    stubs = ""
    for name in ("af_feature_init", "af_feature_tick",
                 "af_feature_worker"):
        stubs += (f"c_{name}:\n    adr.w r12, af_blob_lit\n"
                  f"    ldr r12, [r12, #4]\n")
        n = offs[name] + 1
        assert n < 65536, (name, n)   # movw 一次到位
        # 旧 addw imm12 分块随 blob 涨大变长, 探针版把 INIT 到
        # 标签表的 adr.w 顶出 imm12 (守卫实测回绕); 固定长桩
        # 让胶水布局与 blob 大小无关. r3 借一格栈, 参数原样.
        stubs += (f"    push {{r3}}\n    movw r3, #{n}\n"
                  "    add r12, r3\n    pop {r3}\n    bx r12\n")

    sw_stubs = "".join(
        f"af_sw{i}_value_fn:\n    movs r1, #{i}\n    b.w af_switch_value\n"
        f"af_sw{i}_action_fn:\n    movs r1, #{i}\n    b.w af_switch_action\n"
        for i in range(len(ALL_ROWS)))
    sw_labels = "".join(_label_table_asm(f"af_sw{i}_label_str", (zh, en))
                        for i, (zh, en, _c) in enumerate(ROWS))
    sw_labels += "".join(_label_table_asm(f"af_nest_{k}_label_str", v)
                         for k, v in NEST_LABELS.items())

    # 状态: +0xc 开关 +0x10 拨开关次数 +0x14/+0x18 废弃留空
    # (旧 choice 上次项/语言缓存, 不回收改义) +0x1c tick 数
    # +0x20 定时器链活 +0x24 配置有效 +0x28 起链失败数
    # +0x2c 上次间隔 +0x30 worker +0x34 worker pending +0x38 worker 失败数
    # 其余布局见文件头 C_STATE_OFF 旁注释
    fns = f"""
value_fn:
    @ 纯显示 + 兜底起链 (INIT 起链失败/链死后, 进菜单即复活;
    @ SLOW value_fn 做宿主调用有先例). 链活时 ensure 立即返回.
    push.w {{r4, lr}}
    mov r4, r0
    ldr r0, [r4, #0xc]
    ldr r1, [r4, #0x308]
    orrs r0, r0, r1
    cmp r0, #0
    beq.w af_val_count
    bl af_timer_ensure
af_val_count:
    @ 闲时空白 (NULL, 宿主写空白槽): 无单一主状态, 计数必误导
    @ (见文件头). 上膛整格 TRAP/AUTO (进菜单多半已解除, 主要
    @ 是 SETTLE 窗口/诊断; 取景靠 HUD 提示).
    ldr r0, [r4, #0x308]
    cmp r0, #1
    blo.w af_val_blank
    cmp r0, #2
    bhi.w af_val_blank
    subs r0, #1
    adr.w r1, af_mode_strs
    add.w r0, r1, r0, lsl #3
    pop.w {{r4, pc}}
af_val_blank:
    movs r0, #0
    pop.w {{r4, pc}}
af_desc_head:
    @ v15 注册收紧: 十七行 unrolled 的 INIT 到标签表 adr.w 超
    @ imm12 (守卫实测溢出约 49B), 头尾抽助手省约 30B/行.
    @ r5 描述符 r0 order r1 flags; 只碰 r0/r1, r4/r5 不动.
    strh r0, [r5, #4]
    strh r1, [r5, #6]
    movw r0, #32
    movt r0, #1
    str r0, [r5]
    bx lr
af_desc_tail:
    @ r5 描述符 r4 状态 -> register_sub 返回码 (描述符字段与
    @ package_common sub_desc 逐字同: +20 零 +24 状态 +28 零)
    push.w {{lr}}
    movs r0, #0
    str r0, [r5, #20]
    str r4, [r5, #24]
    str r0, [r5, #28]
    mov r0, r5
{call('r3', int(man["menu_host"]["register_sub"], 16))}    pop.w {{pc}}
action_fn:
    @ 主行 fallback: 正常永不被调 (宿主 enter_sub 直接开组 4 子页,
    @ 入口 action_fn 不调用). 无害空转 -- AF 没有「单开关」可拨,
    @ 子页没注册上时点入口无反应 + +0x60 返回码可查, 好过乱拨.
    movs r0, #0
    bx lr
{sw_stubs}af_switch_value:
    @ r0 ctx r1 idx -> 裸 "ON"/"OFF"/短写 (右侧值槽, GRID 同款).
    @ 纯函数零 I/O, 只碰 r0-r3 (宿主 write_all_slots 跨调用用 r4-r8).
    @ 行编码: <0x10 开关位 / 0x10|模式开关 / 0x40|字段短写 /
    @ 0x30|模式入口 (值同模式开关, 一眼见上没上膛).
    adr.w r2, af_row_tab
    ldrb r2, [r2, r1]
    cmp r2, #0x40
    bhs.w af_sw_field
    cmp r2, #0x30
    bhs.w af_sw_mode
    b.w af_sw_low
af_sw_low:
    tst.w r2, #0x10
    bne.w af_sw_mode
    ldr r0, [r0, #0xc]
    tst r0, r2
    beq.w af_sw_off
    b.w af_sw_on
af_sw_mode:
    and.w r2, r2, #3
    ldr r0, [r0, #0x308]
    cmp r0, r2
    bne.w af_sw_off
af_sw_on:
    adr.w r0, af_on_str
    bx lr
af_sw_off:
    adr.w r0, af_off_str
    bx lr
af_sw_field:
    and.w r2, r2, #15
    @ 目标区域 (字段 5) 在宽区域 L 下不生效 (L 框即触发区,
    @ v18): 值槽直接显示 AF-L, 不显示 FULL/1/2/1/3 骗人.
    @ 值槽 80px 最多 4 字符, AF(L) 五字符装不下. 区域读 AF
    @ 消息 +0x44 (自动拍摄门同一来源, 只读字节, 值函数仍纯
    @ 显示零 I/O); 点进去改档照常存, 切回自动区域即生效.
    cmp r2, #5
    bne.w af_sw_fnorm
    movw r1, #0x7430
    movt r1, #0xc1f9
    ldrb r1, [r1]
    cmp r1, #3
    bne.w af_sw_fchk4
    adr.w r0, af_afs_str
    bx lr
af_sw_fchk4:
    cmp r1, #4
    bne.w af_sw_fnorm
    adr.w r0, af_afl_str
    bx lr
af_sw_fnorm:
    adr.w r1, af_field_tab
    add.w r1, r1, r2, lsl #2
    add.w r0, r0, #0x310
    ldrb r0, [r0, r2]
    ldrb r3, [r1]
    cmp r0, r3
    blo.w af_sw_fok
    ldrb r0, [r1, #2]
af_sw_fok:
    ldrb r1, [r1, #1]
    adds r0, r0, r1
    adr.w r1, af_field_strs
    add.w r0, r1, r0, lsl #3
    bx lr
af_switch_action:
    @ r0 ctx r1 idx. 常开开关: 拨+落盘+worker 重试+保链, 宿主
    @ 刷新值槽留页. 模式行互斥: 拨 ON = 置模式+退菜单待办
    @ (首个定时器回调退, PIXEL v10/AUTO 原样)+worker+链; 再拨
    @ 同行 = 关. 多值设置: 开 choice 列表, 不起链不武装. 保 r4-r7.
    push.w {{r4, r5, r6, r7, lr}}
    mov r4, r0
    ldr r0, [r4, #0x10]
    adds r0, #1
    str r0, [r4, #0x10]
    adr.w r2, af_row_tab
    ldrb r5, [r2, r1]
    cmp r5, #0x40
    bhs.w af_act_field
    cmp r5, #0x30
    bhs.w af_act_entry
    tst.w r5, #0x10
    bne.w af_act_mode
    ldr r0, [r4, #0xc]
    eor.w r0, r0, r5
    and.w r0, r0, #0x2f
    str r0, [r4, #0xc]
    bl af_config_write
    ldr r0, [r4, #0xc]
    ldr r1, [r4, #0x308]
    orrs r0, r0, r1
    cmp r0, #0
    beq.w af_sw_chain
    bl af_ensure_worker
af_sw_chain:
    bl af_timer_ensure
    b.w af_act_done
af_act_mode:
    and.w r5, r5, #3
    ldr r0, [r4, #0x308]
    cmp r0, r5
    beq.w af_act_off
    str r5, [r4, #0x308]
    movs r0, #1
    str r0, [r4, #0x30c]
    bl af_ensure_worker
    bl af_timer_ensure
    b.w af_act_done
af_act_off:
    movs r0, #0
    str r0, [r4, #0x308]
    str r0, [r4, #0x30c]
    bl af_timer_ensure
    b.w af_act_done
af_act_field:
    @ 多值设置开宿主 choice 列表 (r1 仍是行号, r5 行编码):
    @ 单描述符现填 -- 标题直接取本行已注册描述符的双语标签表
    @ (+0xc8+32*行+8, 不另建表), 字段/语种缓存供通用 af_ch_*
    @ 读. 语种按原厂 getter (26 简体, 其余英文, 宿主同一规则;
    @ choice 标签不走宿主语言表, PIXEL 先例). 打开失败 (宿主
    @ ERR_STATE 等) 就留在子页, 设置一字不动. 不起链不上膛
    @ (上膛快照, 菜单里改设置先解除是功能层的事). 返回后宿主
    @ rd_refresh 写的是列表槽 (SOUND/GRID 打开同形, 真机先例).
    mov r6, r1
    and.w r5, r5, #15
    str r5, [r4, #{CHOICE_FIELD_OFF:#x}]
    movw r0, #0x1100
{call('r3', LANG_GETTER)}    movs r1, #0
    cmp r0, #26
    beq.w af_act_lang
    movs r1, #1
af_act_lang:
    str r1, [r4, #{CHOICE_LANG_OFF:#x}]
    addw r7, r4, #{CHOICE_OFF}    @ add.w 修饰立即数编不了 0xf24 (状态涨后)
    movw r0, #32
    movt r0, #1
    str r0, [r7]
    add.w r0, r4, #0xc8
    add r0, r0, r6, lsl #5
    ldr r0, [r0, #8]
    str r0, [r7, #4]
    adr.w r0, af_ch_count_fn
    adds r0, #1
    str r0, [r7, #8]
    adr.w r0, af_ch_label_fn
    adds r0, #1
    str r0, [r7, #12]
    adr.w r0, af_ch_current_fn
    adds r0, #1
    str r0, [r7, #16]
    adr.w r0, af_ch_set_fn
    adds r0, #1
    str r0, [r7, #20]
    adr.w r0, af_ch_preview_fn
    adds r0, #1
    str r0, [r7, #24]
    str r4, [r7, #28]
    mov r0, r7
{call('r3', int(mh["choice_open"], 16))}    b.w af_act_done
af_act_entry:
    @ 固件 menu_sub_open 原地翻到该模式子页 (组 5/6, 标题=入口
    @ 行标签表); 返回后宿主 rd_refresh 写的是新页槽 (choice
    @ 打开同形, 真机先例). 失败 (3) 就留在父页, 无害.
    and.w r5, r5, #3
    adds r0, r5, #4
    cmp r5, #1
    bne.w af_act_e2
    adr.w r1, af_sw{trap_idx}_label_str
    b.w af_act_eopen
af_act_e2:
    adr.w r1, af_sw{auto_idx}_label_str
af_act_eopen:
{call('r3', int(mh["sub_open"], 16))}af_act_done:
    movs r0, #0
    pop.w {{r4, r5, r6, r7, pc}}
af_boot:
    @ INIT (菜单注册成功后): 读配置, 填宿主表, C init, 有开关起链.
    @ 开机回调等 5s 才装包, 定时器服务此时应在; 万一起不来,
    @ value_fn 进菜单时兜底 (链标志留 0).
    push.w {{r5, lr}}
    bl af_config_read
    add.w r5, r4, #0xa8
{mov32('r0', hud['show'] | 1)}    str r0, [r5]
{mov32('r0', hud['update'] | 1)}    str r0, [r5, #4]
{mov32('r0', hud['clear'] | 1)}    str r0, [r5, #8]
{mov32('r0', hud['version'] | 1)}    str r0, [r5, #12]
    str r4, [r5, #16]
{mov32('r0', hud['state'] | 1)}    str r0, [r5, #20]
    adr.w r0, af_cap_cb
    adds r0, #1
    str r0, [r5, #24]
    add.w r0, r4, #0x310
    str r0, [r5, #28]
    movs r0, #0
    str r0, [r4, #0x308]
    str r0, [r4, #0x30c]
    add.w r0, r4, #{C_STATE_OFF:#x}
    add.w r1, r4, #0xa8
    ldr r2, [r4, #0xc]
    bl c_af_feature_init
    ldr r0, [r4, #0xc]
    cmp r0, #0
    beq.w af_boot_done
    bl af_ensure_worker
    bl af_timer_ensure
af_boot_done:
    pop.w {{r5, pc}}
af_timer_ensure:
    push.w {{lr}}
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w af_ensure_done
    movs r1, #20
    bl af_timer_start
af_ensure_done:
    pop.w {{pc}}
af_timer_start:
    @ r1 间隔 ms, 链必须为 0. start 成功立刻打 survive 标记 (探针同款);
    @ 失败 (槽忙) 只计数, 链留 0 等下次 ensure, 绝不停别人的定时器.
    push.w {{lr}}
    movs r0, #{TIMER_ID}
    adr.w r2, af_timer_cb
    adds r2, #1
{call('r3', TIMER_START)}    cmp r0, #0
    beq.w af_tstart_fail
    movs r0, #1
    str r0, [r4, #0x20]
    movs r0, #{TIMER_ID}
    movs r1, #1
{call('r3', TIMER_SETEXTRA)}    pop.w {{pc}}
af_tstart_fail:
    ldr r0, [r4, #0x28]
    adds r0, #1
    str r0, [r4, #0x28]
    pop.w {{pc}}
af_timer_cb:
    @ 一次性定时器: 分发器调前已停槽. 入口先清链, tick 期间菜单
    @ ensure 起了新链的话这里见链活就不重复起 (恒一条链).
    push.w {{r4, r5, r6, lr}}
    adr.w r4, af_state_lit
    ldr r4, [r4, #4]
    movs r0, #0
    str r0, [r4, #0x20]
    ldr r0, [r4, #0x1c]
    adds r0, #1
    str r0, [r4, #0x1c]
    ldr r0, [r4, #0x30c]
    cmp r0, #0
    beq.w af_cb_noexit
    movs r0, #0
    str r0, [r4, #0x30c]
    movs r0, #0
{call('r3', 0x102752E0)}    movw r0, #0xecc4
    movt r0, #0xc182
    movw r1, #1
    movt r1, #1
{call('r3', 0x10402598)}af_cb_noexit:
    bl af_now_ms
    mov r5, r0
    add.w r0, r4, #{C_STATE_OFF:#x}
    add.w r1, r4, #0xa8
    mov r2, r5
    ldr r3, [r4, #0xc]
    and.w r3, r3, #0x2f
    ldr r6, [r4, #0x308]
    orr.w r3, r3, r6, lsl #8
    bl c_af_feature_tick
    mov r5, r0
    tst.w r5, #0x40000000
    beq.w af_cb_nodis
    bic.w r5, r5, #0x40000000
    movs r0, #0
    str r0, [r4, #0x308]
    lsl r0, r5, #2
    cmp r0, #0
    bne.w af_cb_nodis
    orr.w r5, r5, #100
af_cb_nodis:
    tst.w r5, #0x80000000
    beq.w af_cb_nowake
    bic.w r5, r5, #0x80000000
    bl af_signal
af_cb_nowake:
    cmp r5, #0
    bne.w af_cb_clamp
    ldr r0, [r4, #0xc]
    and.w r0, r0, #0x2f
    ldr r1, [r4, #0x308]
    orrs r0, r0, r1
    cmp r0, #0
    beq.w af_cb_done
    movw r5, #500
    b.w af_cb_arm
af_cb_clamp:
    cmp r5, #10
    bhs.w af_cb_hi
    movs r5, #10
af_cb_hi:
    movw r0, #1000
    cmp r5, r0
    bls.w af_cb_arm
    mov r5, r0
af_cb_arm:
    str r5, [r4, #0x2c]
    ldr r0, [r4, #0x20]
    cmp r0, #0
    bne.w af_cb_done
    mov r1, r5
    bl af_timer_start
af_cb_done:
    pop.w {{r4, r5, r6, pc}}
af_now_ms:
    push.w {{lr}}
    sub sp, #8
    mov r0, sp
{call('r3', CLOCK_NOW)}    ldr r0, [sp, #4]
    add sp, #8
    pop.w {{pc}}
af_crc16:
    @ JOY 同款 CRC-16/CCITT (poly 0x1021, init 0)
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
af_crc_byte:
    cmp r5, #0
    beq.w af_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
af_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w af_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
af_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w af_crc_bit
    b.w af_crc_byte
af_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
af_config_read:
    @ AF.CFG v2 20B: 'Z6AF' byte4 开关 byte5=2 byte6..14 设置[9]
    @ 15..17 零 18..19 CRC16 BE over 18. 旧 v1 12B 安全迁移:
    @ 开关照读, 陷阱/自动连拍张数旧索引 0/1/2 (1/3/5) -> 新表
    @ 0/2/4, 其余 Z7II 默认; 下次拨设置写 v2. 旧包读 v2 版本
    @ 不符走默认 (安全). 字段越界逐项退默认, 模式永不进文件.
    @ 缺/坏 = 默认不建文件 (SLOW 先例).
    push.w {{r5, r6, r7, lr}}
    sub sp, #48
    adr.w r1, af_field_tab
    add.w r2, r4, #0x310
    movs r0, #0
af_cfg_dflt:
    ldrb r3, [r1, #2]
    strb r3, [r2, r0]
    adds r1, r1, #4
    adds r0, r0, #1
    cmp r0, #9
    blo.w af_cfg_dflt
    adr.w r0, af_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w af_cfg_default
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #20
    add r3, sp, #32
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w af_cfg_default
    ldr r0, [sp]
    movw r1, #0x365a
    movt r1, #0x4641
    cmp r0, r1
    bne.w af_cfg_default
    ldrb r6, [sp, #4]
    tst.w r6, #0xf0
    bne.w af_cfg_default
    ldrb r0, [sp, #5]
    cmp r0, #2
    beq.w af_cfg_v2
    cmp r0, #1
    bne.w af_cfg_default
    ldr r0, [sp, #32]
    cmp r0, #12
    bne.w af_cfg_default
    mov r0, sp
    movs r1, #10
    bl af_crc16
    ldrb r1, [sp, #10]
    lsl r1, r1, #8
    ldrb r2, [sp, #11]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w af_cfg_default
    ldrb r7, [sp, #6]
    cmp r7, #3
    blo.w af_cfg_fok
    movs r7, #0
af_cfg_fok:
    lsl r7, r7, #1
    add.w r2, r4, #0x310
    strb r7, [r2, #1]
    ldrb r0, [sp, #7]
    cmp r0, #1
    blo.w af_cfg_acopy
    cmp r0, #3
    bhi.w af_cfg_acopy
    subs r0, r0, #1
    lsl r0, r0, #1
    b.w af_cfg_astore
af_cfg_acopy:
    mov r0, r7
af_cfg_astore:
    strb r0, [r2, #6]
    b.w af_cfg_ok
af_cfg_v2:
    ldr r0, [sp, #32]
    cmp r0, #20
    bne.w af_cfg_default
    mov r0, sp
    movs r1, #18
    bl af_crc16
    ldrb r1, [sp, #18]
    lsl r1, r1, #8
    ldrb r2, [sp, #19]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w af_cfg_default
    @ byte15 宽 L (1=ON 其余 OFF): 只在 v2 长度+CRC 过后看
    @ (v1 12B 的栈 +15 是垃圾, 顺序承重); 旧包不看 byte15,
    @ 回退只丢宽 L 开关. 不升版不进 byte4 (bit5 会让旧包整份退默认)
    ldrb r0, [sp, #15]
    cmp r0, #1
    bne.w af_cfg_nw
    orr.w r6, r6, #0x20
af_cfg_nw:
    adr.w r1, af_field_tab
    add.w r2, r4, #0x310
    movs r7, #0
af_cfg_loop:
    add.w r0, sp, #6
    ldrb r0, [r0, r7]
    ldrb r3, [r1]
    cmp r0, r3
    bhs.w af_cfg_skip
    strb r0, [r2, r7]
af_cfg_skip:
    adds r1, r1, #4
    adds r7, r7, #1
    cmp r7, #9
    blo.w af_cfg_loop
af_cfg_ok:
    movs r0, #1
    str r0, [r4, #0x24]
    mov r0, r6
    b.w af_cfg_done
af_cfg_default:
    movs r0, #{DEFAULT_SWITCHES}
af_cfg_done:
    str r0, [r4, #0xc]
    add sp, #48
    pop.w {{r5, r6, r7, pc}}
af_config_write:
    @ v2 20B; 失败静默
    push.w {{r5, r6, lr}}
    sub sp, #48
    movs r0, #0
    str r0, [sp]
    str r0, [sp, #4]
    str r0, [sp, #8]
    str r0, [sp, #12]
    str r0, [sp, #16]
    movw r0, #0x365a
    movt r0, #0x4641
    str r0, [sp]
    ldr r0, [r4, #0xc]
    and.w r0, r0, #15
    strb r0, [sp, #4]
    movs r0, #2
    strb r0, [sp, #5]
    ldr r0, [r4, #0xc]
    tst.w r0, #0x20
    beq.w af_cfgw_nw
    movs r0, #1
    strb r0, [sp, #15]
af_cfgw_nw:
    add.w r1, r4, #0x310
    movs r6, #0
af_cfgw_loop:
    ldrb r0, [r1, r6]
    add.w r2, sp, #6
    strb r0, [r2, r6]
    adds r6, r6, #1
    cmp r6, #9
    blo.w af_cfgw_loop
    mov r0, sp
    movs r1, #18
    bl af_crc16
    lsr r1, r0, #8
    strb r1, [sp, #18]
    strb r0, [sp, #19]
    adr.w r0, af_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w af_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #20
    add r3, sp, #32
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}af_cfgw_done:
    add sp, #48
    pop.w {{r5, r6, pc}}
af_signal:
    @ 叫醒 worker; worker 不在就丢并计数 (boot/拨开关会再建, 下个
    @ tick 模块 pending 还在会再带 wake). 保 r4/r5.
    push.w {{r5, lr}}
    ldr r0, [r4, #0x30]
    cmp r0, #0
    beq.w af_sig_none
af_sig_pend:
    ldrex r0, [r4, #0x34]
    orr.w r0, r0, #1
    strex r1, r0, [r4, #0x34]
    cmp r1, #0
    bne.w af_sig_pend
    dmb sy
    ldr r0, [r4, #0x30]
    movs r1, #1
{call('r3', TASK_SIGNAL)}    pop.w {{r5, pc}}
af_sig_none:
    ldr r0, [r4, #0x38]
    adds r0, #1
    str r0, [r4, #0x38]
    pop.w {{r5, pc}}
af_worker_cb:
    push.w {{r4, r5, lr}}
    adr.w r4, af_state_lit
    ldr r4, [r4, #4]
af_worker_drain:
    ldrex r5, [r4, #0x34]
    cmp r5, #0
    beq.w af_worker_done
    movs r0, #0
    strex r1, r0, [r4, #0x34]
    cmp r1, #0
    bne.w af_worker_drain
    dmb sy
    bl af_now_ms
    mov r2, r0
    add.w r0, r4, #{C_STATE_OFF:#x}
    add.w r1, r4, #0xa8
    bl c_af_feature_worker
    b.w af_worker_drain
af_worker_done:
    pop.w {{r4, r5, pc}}
af_ensure_worker:
    @ -> 已有/建成/失败计数, 不阻塞调用方. 探针同款: 任务模板拷贝
    @ + 事件 + 建任务 + 启动, 任一步失败回滚. INIT 建任务未真机验
    @ (探针/PIXEL 都在菜单动作建), 故拨开关时再试一次.
    push.w {{r5, r6, lr}}
    ldr r0, [r4, #0x30]
    cmp r0, #0
    bne.w af_wok_done
    movs r0, #0x60
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w af_wok_fail
    mov r5, r0
    movs r1, #0
    movs r2, #0x60
af_wok_zero:
    subs r2, #4
    str r1, [r5, r2]
    bne.w af_wok_zero
    add.w r0, r5, #0x40
{mov32('r1', TASK_TEMPLATE)}    movs r2, #0x1c
af_wok_copy:
    subs r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne.w af_wok_copy
    movs r1, #0x1c
{call('r3', DCACHE_CLEAN)}    movw r0, #0x365a
    movt r0, #0x4641
    str r0, [r5, #0x50]
    movw r0, #0x4b50
    str r0, [r5, #0x54]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{call('r3', TASK_EVENT_CREATE)}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble.w af_wok_regfail
    adr.w r0, af_worker_cb
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{mov32('r1', TASK_ENTRY | 1)}    add.w r2, r5, #0x40
{call('r3', TASK_CREATE)}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble.w af_wok_cleanup2
    cmp r6, #0
    bne.w af_wok_cleanup1
    mov r0, r5
{call('r3', TASK_START)}    cmp r0, #0
    bne.w af_wok_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #0x30]
    dmb sy
af_wok_done:
    pop.w {{r5, r6, pc}}
af_wok_cleanup1:
    ldr r0, [r5]
{call('r3', TASK_DELETE)}    cmp r0, #0
    bne.w af_wok_regfail
    movs r0, #0
    str r0, [r5]
af_wok_cleanup2:
    ldr r0, [r5, #0x20]
{call('r3', TASK_EVENT_DELETE)}    cmp r0, #0
    bne.w af_wok_regfail
    movs r0, #0
    str r0, [r5, #0x20]
af_wok_regfail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
af_wok_fail:
    ldr r0, [r4, #0x38]
    adds r0, #1
    str r0, [r4, #0x38]
    pop.w {{r5, r6, pc}}
af_cap_cb:
    @ 原厂释放完成回调 (无 ctx): ev/r1 存 AuState 头, dmb 后置旗
    push.w {{r4, lr}}
    adr.w r4, af_state_lit
    ldr r4, [r4, #4]
    addw r4, r4, #{C_STATE_OFF + AU_OFF}
    str r0, [r4, #4]
    str r1, [r4, #8]
    dmb sy
    movs r0, #1
    str r0, [r4]
    pop.w {{r4, pc}}
{stubs}af_code_end:
    .hword 0xde00
    .balign 4
af_row_tab:
    .byte {", ".join(str(b) for b in row_tab)}
    .balign 4
af_mode_strs:
    .byte {", ".join(str(b) for b in mode_strs)}
af_field_tab:
    .byte {", ".join(str(b) for b in field_tab)}
af_field_strs:
    .byte {", ".join(str(b) for b in field_strs)}
    .balign 4
af_on_str:
    .byte {", ".join(str(b) for b in b"ON" + bytes(2))}
af_off_str:
    .byte {", ".join(str(b) for b in b"OFF" + bytes(1))}
af_afl_str:
    .byte {", ".join(str(b) for b in b"AF-L" + bytes(4))}
af_afs_str:
    .byte {", ".join(str(b) for b in b"AF-S" + bytes(4))}
af_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
{sw_labels}af_ch_count_fn:
    @ choice 通用五函数 (字段/语种在状态, af_act_field 打开时
    @ 缓存). 放标签表之后是 adr.w 预算: INIT 注册十六行到标签
    @ 表最远已近 imm12 上限, 这段进主代码区会把标签表推过界
    @ (keystone 静默回绕, 宿主 guard 会抓); 这里到 af_field_tab
    @ /字面量都近, af_act_field 的 adr.w 到这里也够. 分支全 .w
    @ (build_tail 的短分支检查在 af_code_end 的 udf 处停, 这段
    @ 靠写死 .w + Unicorn 全档位真跑背书, 不靠那道检查).
    @ count/current/label 只碰 r0-r3/r12: 宿主 choice_open/
    @ synth 跨调用用 r4-r7 (状态/窗/行), 碰了就串页.
    ldr r1, [r0, #{CHOICE_FIELD_OFF:#x}]
    adr.w r2, af_field_tab
    add.w r2, r2, r1, lsl #2
    ldrb r0, [r2]
    bx lr
af_ch_current_fn:
    @ 当前档 (越界退默认, 与值槽/配置读同一口径); 宿主据此
    @ 落光标并把 5 行窗居中夹取, 7 项的尾档打开就看得见.
    ldr r1, [r0, #{CHOICE_FIELD_OFF:#x}]
    adr.w r2, af_field_tab
    add.w r2, r2, r1, lsl #2
    add.w r0, r0, #0x310
    ldrb r0, [r0, r1]
    ldrb r3, [r2]
    cmp r0, r3
    blo.w af_ch_cur_ok
    ldrb r0, [r2, #2]
af_ch_cur_ok:
    bx lr
af_ch_label_fn:
    @ r1 档位 -> 裸 UTF-16 (当前档 * 前缀, 其余空格对齐).
    @ 表账 [语种][全局档位][标记] x {CHOICE_STRIDE}B, 在 C blob
    @ 之后经字面量取. 档位越界退 0 (宿主只问窗内, 防御而已).
    ldr r2, [r0, #{CHOICE_FIELD_OFF:#x}]
    adr.w r3, af_field_tab
    add.w r3, r3, r2, lsl #2
    ldrb r12, [r3]
    cmp r1, r12
    blo.w af_ch_lab_idx
    movs r1, #0
af_ch_lab_idx:
    add.w r12, r0, #0x310
    ldrb r12, [r12, r2]
    ldrb r2, [r3]
    cmp r12, r2
    blo.w af_ch_lab_cur
    ldrb r12, [r3, #2]
af_ch_lab_cur:
    movs r2, #0
    cmp r1, r12
    beq.w af_ch_lab_mark
    movs r2, #1
af_ch_lab_mark:
    ldrb r12, [r3, #1]
    adds r1, r1, r12
    ldr r3, [r0, #{CHOICE_LANG_OFF:#x}]
    movs r12, #{CHOICE_OPTIONS}
    mul r3, r3, r12
    adds r1, r1, r3
    adds r1, r1, r1
    adds r1, r1, r2
    lsl r0, r1, #5
    add.w r0, r0, r1, lsl #4
    adr.w r1, af_choice_lit
    ldr r1, [r1, #4]
    adds r0, r0, r1
    bx lr
af_ch_set_fn:
    @ OK 选定: 写设置字节+落盘 AF.CFG v2 (格式/其余字段不动),
    @ 宿主随后 flip 回子页并重写值槽. 保 r5-r7: choice_confirm
    @ 返回后还要用 r4 宿主状态/r6 choice 状态翻页 (r4 这里
    @ 压栈换包状态, af_config_write 自己保 r5/r6). 越界不写.
    push.w {{r4, lr}}
    mov r4, r0
    ldr r2, [r4, #{CHOICE_FIELD_OFF:#x}]
    adr.w r3, af_field_tab
    add.w r3, r3, r2, lsl #2
    ldrb r3, [r3]
    cmp r1, r3
    bhs.w af_ch_set_done
    add.w r0, r4, #0x310
    strb r1, [r0, r2]
    bl af_config_write
af_ch_set_done:
    movs r0, #0
    pop.w {{r4, pc}}
af_ch_preview_fn:
    @ 无预听无临时值: 移动什么都不做, 左键返回时宿主拿原档
    @ 再调一次也是空操作 -- 返回不改是结构保证, 不是回滚.
    movs r0, #0
    bx lr
    .balign 4
af_state_lit:
    .word {MARKER}, state
af_blob_lit:
    .word {MARKER}, af_blob
af_choice_lit:
    .word {MARKER}, af_choice_labels
af_blob:
    .byte {", ".join(str(b) for b in blob)}
    .balign 4
af_choice_labels:
    .byte {", ".join(str(b) for b in choice_labels)}
    .balign 4
"""

    def extra_relocs(tail):
        pos = [i for i in range(len(tail) - 3)
               if bytes(tail[i:i + 4]) == struct.pack("<I", MARKER)]
        assert len(pos) == 3, pos   # state/blob/choice 标签表
        return [i + 4 for i in pos]

    def sub_desc(off, order, label, value, action, flags=0):
        # package_common sub_desc 的收紧版 (头尾走 af_desc_*,
        # 描述符逐字段相同; v15 十七行 adr.w 预算, 见 af_desc_head)
        return f"""
    add.w r5, r4, #{off:#x}
    movw r0, #{order}
    movw r1, #{flags | 2}
    bl af_desc_head
    adr.w r0, {label}
    str r0, [r5, #8]
    adr.w r0, {value}
    adds r0, #1
    str r0, [r5, #12]
    adr.w r0, {action}
    adds r0, #1
    str r0, [r5, #16]
    bl af_desc_tail
"""
    # 先注册十七子行 (组 4 父页 + 组 5/6 嵌套) 再 boot; 返回码
    # 存 +0x60 诊断. 组 5/6 无主入口, 只经 menu_sub_open 到达.
    enable = "".join(
        sub_desc(0xC8 + 32 * i, order, label,
                 f"af_sw{i}_value_fn", f"af_sw{i}_action_fn",
                 flags=group << 8)
        + f"    str r0, [r4, #{0x60 + 4 * i:#x}]\n"
        for i, (group, order, label, _c) in enumerate(ALL_ROWS)) \
        + "    bl af_boot\n"
    fns = re.sub(r"@[^\n]*", "", fns)   # keystone 只吃 ASCII, 中文注释先剥
    check_labels(CONFIG, [(z, e) for z, e, _ in ROWS] + list(NEST_LABELS.values()))
    # HUD 文案全表 (af_auto.c.inc 同一精确文案, 两处必须对上;
    # 旧「设置不支持/对焦设置不对」已拆成具体原因). 口径是
    # HUD 不是菜单标签: _check_label 的英文 <=24 是菜单 UTF-16
    # 槽, HUD 宿主按实测宽画框 (package_common _hud_table_asm
    # 同组断言): 中文字形在扩展字库且 <=18 宽字/<=24 单元,
    # 英文 ASCII <=32, 两语自动宽 <=720 (超了宿主整条拒收).
    _hud_texts = [
        ("陷阱对焦持续检测中", "Trap focus: continuous detection"),
        ("陷阱对焦 点按AF-ON", "Trap focus: press AF-ON"),
        ("陷阱对焦检测中", "Trap focus: detecting"),
        ("陷阱对焦已暂停", "Trap focus paused"),
        ("自动拍摄已上膛", "Auto capture armed"),
        ("进入菜单已解除", "Menu opened, disarmed"),
        ("视频模式已解除", "Video mode, disarmed"),
        ("陷阱对焦已解除", "Trap focus off"),
        ("自动拍摄已解除", "Auto capture off"),
        ("未进入取景已解除", "No live view, disarmed"),
        ("取景画面不可用", "Live view frame unavailable"),
        ("相机一直拒绝拍摄", "Camera keeps refusing shots"),
        ("曝光太久已解除", "Exposure too long, disarmed"),
        ("相机忙稍后重试", "Camera busy, will retry"),
        ("相机未拍稍后重试", "Shot refused, will retry"),
        ("曝光未结束等待中", "Waiting for exposure to end"),
        ("陷阱对焦需要手动对焦", "Trap focus needs manual focus"),
        ("请用单张拍摄模式", "Set single-frame release"),
        ("请关闭自拍", "Turn off self-timer"),
        ("请关闭包围曝光", "Turn off bracketing"),
        ("请开启主体检测或运动", "Enable subject or motion"),
        ("主体检测需要自动对焦", "Subject detection needs AF"),
        ("请用自动区域或宽区域AF", "Set auto-area or wide-area AF"),
        ("请开启宽区域侦测", "Turn on wide-area detection"),
        ("请开启人脸人眼检测", "Turn on face/eye detection"),
        ("自动拍摄不支持B门", "Auto capture: no Bulb/Time"),
        ("无限远", "Infinity"),       # 距离 HUD (af_colour_distance)
    ]
    for _zh, _en in _hud_texts:
        for _ch in _zh:
            assert ord(_ch) in package_common._FONT2_EXT, \
                ("hud cn glyph", _zh, _ch)
        assert sum(ord(c) >= 0x80 for c in _zh) <= 18 \
            and len(_zh) <= 24, ("hud cn len", _zh)
        assert all(0x20 <= ord(c) < 0x7F for c in _en) \
            and len(_en) <= 32, ("hud en", _en)
    _check_hud_widths(_hud_texts)   # 自动宽 <=720, 一次列全超宽的
    tail, relocs, init_off = build_tail(
        CONFIG, man, fns, enable, STATE_SIZE, LABEL_TABLES,
        extra_relocs=extra_relocs)
    return pack(CONFIG, tail, relocs, init_off, resident)
