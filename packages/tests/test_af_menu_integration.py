#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AF+SOUND 真 menu host 整合 Unicorn 测试 (2026-12-18).

借 packages/tests/test_multi_unicorn.py 的真 loader+真 menu host
架子 (loader-eg.bin 原码, 原厂服务 mock): AF 与 SOUND 同场装载,
进 AF 入口必须开组 4 六行 (防 sub_group_load 组>3 静默回退
组 0 开成 SOUND 页; 陷阱/自动最后两行), 拨开关留页+宿主
刷新+AF.CFG 落盘, 嵌套子页里开 choice 列表第四层全程
(5 行窗滚动/星号/光标/OK 选定回子页/左键返回不改/再返回
对焦扩展不串页), 九个多值行逐个真宿主开过, 再进 SOUND 页
不串, 回 AF 状态仍在; 英文一轮.

AF 与 SOUND 均取包测试副本 (base resident; 架子跑无字库尾的
loader-eg.bin). AF_PATCH 可覆盖 AF 包路径, 届时内存里把包头
resident 换成 base resident (包体/CRC 不动). Unicorn 不证真机渲染/光标/触摸.

运行: 经 tests/run.sh, 或设好 Z6_BUILD_DIR/Z6_PACKAGE_TEST_DIR/
Z6_STOCK_EG 后直接 python3 test_af_menu_integration.py.
"""
import json
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_paths import PKGS  # noqa: E402
import test_multi_unicorn as t  # noqa: E402

host, m = t.host, t.m
assert t.MANIFEST["menu_host"]["max_sub_rows"] >= 8
assert "sub_open" in t.MANIFEST["menu_host"]
A = 0x20
_af = bytearray(Path(os.environ.get(
    "AF_PATCH", PKGS / "AF.PATCH")).read_bytes())
struct.pack_into("<I", _af, 8, t.MANIFEST["resident_id"])
AF = bytes(_af)
ZH = ["手动对焦距离显示", "AF-C 对焦框绿色", "AF-C 增强",
      "3D 跟踪", "宽区域AF(L)侦测", "陷阱对焦", "自动拍摄"]
EN = ["MF distance display", "Green AF-C points",
      "AF-C enhancement", "3D tracking", "Wide-area AF L detection",
      "Trap focus",
      "Auto capture"]
VALS = ["ON", "ON", "ON", "ON", "OFF", "OFF", "OFF"]
# 子页逻辑顺序 (v7 用户决定, 字数降序推翻)
TRAP_ZH = ["开关", "启动方式", "连拍张数"]  # v15 启动方式恢复两档
AUTO_ZH = ["开关", "主体检测", "运动", "运动速度",
           "目标区域", "连拍张数", "触发间隔", "未合焦时"]
AUTO_EN = ["Enable", "Subject detection", "Motion",
           "Motion speed", "Target area", "Shots per trigger",
           "Trigger interval", "If not in focus"]


def boot(lang=26):
    run, _ = t.check(
        f"af-sound-lang{lang}",
        {"AF.PATCH": (AF, A), "SOUND.PATCH": (t.SOUND, A)},
        [["AF.PATCH", "S=01"], ["SOUND.PATCH", "S=01"], t.HOST2],
        lang=lang)
    state = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10)) & ~1
    # 组计数: SOUND 组0 三行, AF 组4 六行+组5 三行+组6 八行
    assert [run.u32(state + host.GROUP_CNT_OFF + g * 4)
            for g in range(8)] == [3, 0, 0, 0, 7, 3, 8, 0]
    return run, state, cb0


def labels(run, n=7):
    return [run.last_slot(s) for s in host.LABEL_SLOTS[:n]]


def values(run, n=7):
    return [run.last_slot(s) for s in host.VALUE_SLOTS[:n]]


def enter(run, state, cb0, idx):
    run.uc.mem_write(0xC1F9AC44, b"\0")      # focus = items
    assert run.call(run.row_handler(idx)) == 0
    assert run.call(cb0, (state + host.SUB_OBJ_OFF,)) == 1
    assert run.u32(state + 24) == 1          # view = sub


def back(run, cb0, stay=False):
    _r, meta = run.own_rows()
    ev = run.u32(run.u32(meta + 0x10))
    backs = [e for e in (struct.unpack_from(
        "<4I", run.uc.mem_read(ev, 256), 16 * i) for i in range(16))
        if e[0] in (0x23A, 0x255, 0x2B0)]
    assert backs
    assert run.call(backs[0][1] & ~1) == 0
    _r, meta = run.own_rows()
    ev = run.u32(run.u32(meta + 0x10))
    dest = [e[3] for e in (struct.unpack_from(
        "<4I", run.uc.mem_read(ev, 256), 16 * i) for i in range(16))
        if e[0] in (0x23A, 0x255, 0x2B0)][0]
    if stay:
        return dest
    assert run.call(cb0, (m.OWN_PAGE_OBJ,)) == 1
    return dest


def sel(run, state):
    return struct.unpack("<H", run.uc.mem_read(
        state + host.SUB_OBJ_OFF + 0x16, 2))[0]


def move(run, code):
    _r, meta = run.own_rows()
    ev = run.u32(run.u32(meta + 0x10))
    fn = [e[1] for e in (struct.unpack_from(
        "<4I", run.uc.mem_read(ev, 256), 16 * i) for i in range(16))
        if e[0] == code][0]
    assert run.call(fn & ~1) == 0


def down(run, n=1):
    for _ in range(n):
        move(run, 0x239)


def up(run, n=1):
    for _ in range(n):
        move(run, 0x238)


def open_list(run, state, row, title):
    assert run.call(run.row_handler(row)) == 0
    assert run.u32(state + 24) == 2, "多值行必须进 choice 视图"
    assert run.last_slot(298) == title, run.last_slot(298)


def close_cb0(run, state, cb0):
    # 框架 navigate(943) 后重进页 cb0 (真机同路: fix_events+写槽)
    assert run.call(cb0, (state + host.SUB_OBJ_OFF,)) == 1


def confirm(run, state, cb0, row):
    assert run.call(run.row_handler(row)) == 0
    assert run.u32(state + 24) == 1, "选定必须回子页视图"
    close_cb0(run, state, cb0)


def list_back(run, state, cb0):
    back(run, cb0, stay=True)
    assert run.u32(state + 24) == 1, "左键必须先退列表回子页"
    close_cb0(run, state, cb0)


def main():
    run, state, cb0 = boot()
    assert run.own_rows()[0] == 2
    assert labels(run, 2) == ["对焦扩展", "快门声"], labels(run, 2)
    assert values(run, 2) == [" ", "OFF"], values(run, 2)

    # 进 AF: 必须是组 4 六行 (陷阱/自动最后), 不是 SOUND 页
    enter(run, state, cb0, 0)
    assert run.u32(state + host.SUB_META_OFF + 0x14) == 7 | (7 << 16)
    assert run.last_slot(298) == "对焦扩展"
    assert labels(run) == ZH, labels(run)
    assert values(run) == VALS, values(run)

    # 拨 AF-C 增强 (第 3 行, 位 0x8): 留页, 宿主刷新, 落盘 0x7
    assert run.call(run.row_handler(2)) == 0
    assert run.u32(state + 24) == 1, "拨开关必须留子页"
    assert labels(run) == ZH
    assert values(run) == ["ON", "ON", "OFF", "ON", "OFF", "OFF", "OFF"]
    cfg = run.files["AF.CFG"][0]
    assert len(cfg) == 20 and cfg[:4] == b"Z6AF" and cfg[4] == 0x7 \
        and cfg[5] == 2, cfg

    # 真三级+第四层列表: 陷阱子页原地翻; 连拍张数 7 项在 5 行
    # 窗里滚动选到尾档, OK 回陷阱页光标落原行; 重开窗居中夹取
    # 尾档可见, 移动后左键返回不改; 返回 933
    # 回对焦扩展光标落陷阱入口行.
    # 宽 L 行: 拨 ON 留页+刷新+byte15=1 (byte4 不动), 拨回 OFF
    assert run.call(run.row_handler(4)) == 0
    assert run.u32(state + 24) == 1 and values(run)[4] == "ON"
    cfg = run.files["AF.CFG"][0]
    assert cfg[4] == 0x7 and cfg[15] == 1, cfg.hex()
    assert run.call(run.row_handler(4)) == 0
    assert values(run)[4] == "OFF" and run.files["AF.CFG"][0][15] == 0
    assert run.call(run.row_handler(5)) == 0
    assert run.last_slot(298) == "陷阱对焦"
    assert labels(run, 3) == TRAP_ZH, labels(run, 3)
    assert values(run, 3) == ["OFF", "AUTO", "1"]
    # 启动方式列表: 只有持续/AF-ON 两档, 无半按/任一; 选
    # AF-ON 落盘 byte6=1 回页显 AFON, 再选回持续 (默认)
    open_list(run, state, 1, "启动方式")
    assert run.own_rows()[0] == 2, "启动方式就两档"
    assert labels(run, 2) == ["*自动持续检测", " AF-ON 按钮开关"], \
        labels(run, 2)
    assert not any("半按" in x or "任一" in x for x in labels(run, 2))
    down(run)
    confirm(run, state, cb0, sel(run, state))
    assert run.last_slot(298) == "陷阱对焦"
    assert values(run, 3) == ["OFF", "AFON", "1"] and sel(run, state) == 1
    assert run.files["AF.CFG"][0][6] == 1
    open_list(run, state, 1, "启动方式")
    assert labels(run, 2) == [" 自动持续检测", "*AF-ON 按钮开关"]
    confirm(run, state, cb0, 0)
    assert values(run, 3) == ["OFF", "AUTO", "1"]
    assert run.files["AF.CFG"][0][6] == 0
    open_list(run, state, 2, "连拍张数")
    assert run.own_rows()[0] == 5, "7 项走 5 行窗滚动"
    assert labels(run, 5) == ["*1 张", " 2 张", " 3 张", " 4 张",
                              " 5 张"], labels(run, 5)
    assert sel(run, state) == 0, "光标落当前档"
    down(run, 4)
    assert sel(run, state) == 4 and labels(run, 5)[4] == " 5 张"
    down(run)
    assert labels(run, 5) == [" 2 张", " 3 张", " 4 张", " 5 张",
                              " 10 张"], labels(run, 5)
    down(run)
    assert labels(run, 5) == [" 3 张", " 4 张", " 5 张", " 10 张",
                              " 20 张"] and sel(run, state) == 4
    down(run)                       # 尾档再下回绕到首档
    assert sel(run, state) == 0 and labels(run, 5)[0] == "*1 张"
    up(run)                         # 回绕回尾档
    assert sel(run, state) == 4 and labels(run, 5)[4] == " 20 张"
    confirm(run, state, cb0, 4)
    assert run.last_slot(298) == "陷阱对焦", "选定回陷阱页, 不是父页"
    assert labels(run, 3) == TRAP_ZH
    assert values(run, 3) == ["OFF", "AUTO", "20"]
    assert sel(run, state) == 2, "光标回打开列表的行"
    cfg = run.files["AF.CFG"][0]
    assert cfg[4] == 0x7 and cfg[6:15] == bytes(
        [0, 6, 1, 0, 2, 0, 2, 2, 0]), cfg.hex()  # byte0 持续
    open_list(run, state, 2, "连拍张数")
    assert labels(run, 5) == [" 3 张", " 4 张", " 5 张", " 10 张",
                              "*20 张"], "重开尾档可见+星号"
    assert sel(run, state) == 4
    up(run, 2)
    list_back(run, state, cb0)
    assert run.last_slot(298) == "陷阱对焦"
    assert values(run, 3) == ["OFF", "AUTO", "20"], "左键返回不改"
    assert sel(run, state) == 2
    assert back(run, cb0, stay=True) == 933
    assert run.last_slot(298) == "对焦扩展" and labels(run) == ZH
    assert sel(run, state) == 5, "嵌套返回光标落陷阱入口"

    # 自动子页 8 行 (上限): 七个多值行逐个真宿主开列表核标题/
    # 窗/当前档, 左键回自动页光标落原行 (含最后一行未合焦时);
    # 触发间隔/运动/未合焦时 (末行) 真选定, 连拍张数与陷阱互不动.
    assert run.call(run.row_handler(6)) == 0
    assert run.last_slot(298) == "自动拍摄"
    assert labels(run, 8) == AUTO_ZH, labels(run, 8)
    assert values(run, 8) == ["OFF", "1", "OFF", "3", "FULL", "3",
                               "5s", "SKIP"], values(run, 8)
    for row, title, win, cur in (
            (1, "主体检测", 5, "*1（至少 2.5%）"),
            (2, "运动", 5, "*关闭"),
            (3, "运动速度", 5, "*3（3 秒穿画面）"),
            (4, "目标区域", 3, "*全画面"),
            (5, "连拍张数", 5, "*3 张"),
            (6, "触发间隔", 5, "*5 秒"),
            (7, "未合焦时", 2, "*不拍摄")):
        open_list(run, state, row, title)
        assert run.own_rows()[0] == win, (title, run.own_rows())
        assert cur in labels(run, win), (title, labels(run, win))
        assert labels(run, win)[sel(run, state)] == cur, title
        list_back(run, state, cb0)
        assert run.last_slot(298) == "自动拍摄", title
        assert labels(run, 8) == AUTO_ZH
        assert sel(run, state) == row, (title, "光标回原行")
    assert values(run, 8) == ["OFF", "1", "OFF", "3", "FULL", "3",
                               "5s", "SKIP"], "逐个返回全不改"
    open_list(run, state, 6, "触发间隔")
    assert labels(run, 5) == [" 0 秒", " 2 秒", "*5 秒", " 10 秒",
                              " 30 秒"]
    down(run, 4)                    # 5s -> 5min, 窗滚到尾
    assert labels(run, 5) == ["*5 秒", " 10 秒", " 30 秒",
                              " 1 分钟", " 5 分钟"], labels(run, 5)
    confirm(run, state, cb0, sel(run, state))
    assert values(run, 8)[6] == "5min" and sel(run, state) == 6
    open_list(run, state, 2, "运动")
    down(run, 3)                    # 关闭 -> 向右
    confirm(run, state, cb0, sel(run, state))
    assert values(run, 8)[2] == "RGT" and sel(run, state) == 2
    # 8 行页末行覆盖 (原借运动末行, v7 末行是未合焦时, 照验):
    # 逐行表已验末行左键返回光标, 这里再验末行真选定光标不丢
    open_list(run, state, 7, "未合焦时")
    assert labels(run, 2) == ["*不拍摄", " 仍然拍摄"]
    down(run)
    confirm(run, state, cb0, sel(run, state))
    assert values(run, 8)[7] == "FIRE" and sel(run, state) == 7, \
        "8 行页最后一行选定后光标不丢"
    open_list(run, state, 5, "连拍张数")
    confirm(run, state, cb0, 0)     # 窗首 = 1 张 (当前 3, 窗起 0)
    assert values(run, 8)[5] == "1"
    cfg = run.files["AF.CFG"][0]
    # AF.CFG 字段序不变 (启动方式/陷阱张数/主体/运动/速度/区域/
    # 自动张数/间隔/未合焦), 未合焦已选仍然拍摄=1
    assert cfg[6:15] == bytes([0, 6, 1, 3, 2, 0, 0, 6, 1]), cfg.hex()
    assert back(run, cb0, stay=True) == 933
    assert sel(run, state) == 6, "嵌套返回光标落自动入口"
    assert run.call(run.row_handler(5)) == 0
    assert values(run, 3) == ["OFF", "AUTO", "20"], "陷阱连拍张数独立"
    assert back(run, cb0, stay=True) == 933

    # 返回主页; 进 SOUND 不串页; 回 AF 状态仍在
    back(run, cb0)
    assert run.last_slot(298) == "Z6++"
    assert labels(run, 2) == ["对焦扩展", "快门声"]
    assert values(run, 2) == [" ", "OFF"], values(run, 2)
    enter(run, state, cb0, 1)
    assert run.u32(state + host.SUB_META_OFF + 0x14) == 3 | (3 << 16)
    assert run.last_slot(298) == "快门声"
    assert labels(run, 3) == ["开关", "声音选择", "音量"], labels(run, 3)
    back(run, cb0)
    enter(run, state, cb0, 0)
    assert labels(run) == ZH
    assert values(run) == ["ON", "ON", "OFF", "ON", "OFF", "OFF", "OFF"]

    # 英文: 宿主语言规则选 en 表, 顺序/值同
    run, state, cb0 = boot(lang=1)
    assert labels(run, 2)[0] == "Focus extensions", labels(run, 2)
    enter(run, state, cb0, 0)
    assert run.last_slot(298) == "Focus extensions"
    assert labels(run) == EN, labels(run)
    assert values(run) == VALS
    assert run.call(run.row_handler(6)) == 0
    assert run.last_slot(298) == "Auto capture"
    assert labels(run, 8) == AUTO_EN, labels(run, 8)
    open_list(run, state, 6, "Trigger interval")
    assert labels(run, 5) == [" 0 s", " 2 s", "*5 s", " 10 s",
                              " 30 s"], labels(run, 5)
    list_back(run, state, cb0)
    assert run.last_slot(298) == "Auto capture" and sel(run, state) == 6
    open_list(run, state, 3, "Motion speed")
    assert labels(run, 5)[2] == "*3 (3 s across frame)"
    list_back(run, state, cb0)
    assert back(run, cb0, stay=True) == 933
    assert run.call(run.row_handler(5)) == 0
    assert run.last_slot(298) == "Trap focus"
    assert labels(run, 3) == ["Enable", "Start method",
                               "Shots per trigger"]
    open_list(run, state, 1, "Start method")
    assert labels(run, 2) == ["*Continuous detection",
                               " AF-ON button toggle"], labels(run, 2)
    list_back(run, state, cb0)
    open_list(run, state, 2, "Shots per trigger")
    assert labels(run, 5) == ["*1 shot", " 2 shots", " 3 shots",
                              " 4 shots", " 5 shots"]
    confirm(run, state, cb0, 2)
    assert values(run, 3) == ["OFF", "AUTO", "3"]
    assert back(run, cb0, stay=True) == 933
    back(run, cb0)
    # 七包同卡: 7 主行 (上限 10, 每包一行), 组计数 [3,6,2,5,6,3,8,0],
    # AF/PIXEL/SLOW/SOUND/GRID 五页互不串
    files = {n + ".PATCH": (t.pkg(n + ".PATCH"), A)
             for n in ("SLOW", "SOUND", "GRID", "JOY", "PIXEL", "DEMO")}
    files["AF.PATCH"] = (AF, A)
    run, _ = t.check(
        "all7", files,
        [[n, "S=01"] for n in ("AF.PATCH", "DEMO.PATCH", "GRID.PATCH",
                               "JOY.PATCH", "PIXEL.PATCH", "SLOW.PATCH",
                               "SOUND.PATCH")]
        + [["MENUHOST", "S=01", "M=5a364837"]])
    state = run.u32(m.OWN_PAGE_OBJ + 0x28) - host.OWN_META_OFF
    cb0 = run.u32(run.u32(m.OWN_PAGE_OBJ + 0x10)) & ~1
    assert run.own_rows()[0] == 7
    assert labels(run, 7) == ["像素变化拍摄", "对焦扩展", "长曝光",
                              "画幅与辅助线", "快门声", "摇杆操作",
                              "示范"]
    assert values(run, 7)[1] == " "
    assert [run.u32(state + host.GROUP_CNT_OFF + g * 4)
            for g in range(8)] == [3, 6, 2, 5, 7, 3, 8, 0]
    for idx, title, rows in (
            (1, "对焦扩展", ZH),
            (0, "像素变化拍摄", ["开关", "像素拍摄张数", "延迟时间",
                                  "拍摄间隔", "标定"]),
            (2, "长曝光", ["扩展曝光", "肩屏倒计时"]),
            (4, "快门声", ["开关", "声音选择", "音量"]),
            (3, "画幅与辅助线", ["画幅", "比例", "框外遮挡",
                                  "裁切标记", "辅助线", "线型"])):
        enter(run, state, cb0, idx)
        assert run.last_slot(298) == title, idx
        assert labels(run, len(rows)) == rows, (idx, labels(run, 5))
        back(run, cb0)
    print("AF+SOUND+all7 menu integration OK: group4 seven wide-L + trap/auto last + "
          "trap3/auto8 nested + choice lists scroll/confirm/back/cursor, "
          "pages distinct, zh/en, 7 rows")


if __name__ == "__main__":
    main()
