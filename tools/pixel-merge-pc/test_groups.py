#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""z6_groups 测试：合成最小 NEF 头（思路同 标记写入端测试的 fixture，
真 Z6 布局：0x51 原厂压缩项本来就有、0x54、标记才加 0x56/0x5e），
测标记分组/缺格/重复/未标记切组/坏文件不崩/大文件只读小块。
本地没有真 NEF——这证明的是对已知标记格式读得对，不冒充真机验证。
跑：python test_groups.py"""
import builtins
import hashlib
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z6_groups as zg


def p16(v):
    return struct.pack("<H", v)


def p32(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


def ent(tag, typ, count, value):
    return struct.pack("<HHII", tag, typ, count, value)


def ifd(entries, nxt=0):
    return p16(len(entries)) + b"".join(entries) + p32(nxt)


NOTE_HEADER = b"Nikon\x00\x02\x11\x00\x00II*\x00\x08\x00\x00\x00"


def make_note(group=None, frame=1, mode=1, slot=None, only=None,
              version=b"0100", flag=1, marker_offset=None, note_pad=0):
    """0x51/0x54 永远在（真 Z6 这样）；group 非空才加标记。
    only="56"/"5e" 造半截标记；note_pad 模拟 MakerNote 里的预览图。"""
    tags = [0x51, 0x54]
    if group is not None and only != "5e":
        tags.append(0x56)
    if group is not None and only != "56":
        tags.append(0x5E)
    tags.append(0xA7)
    end = 18 + 2 + 12 * len(tags) + 4
    rel = lambda o: o - 10                 # 相对 note+10
    data, entries = bytearray(), []
    for tag in tags:
        if tag == 0xA7:
            entries.append(ent(tag, 4, 1, 12345))
            continue
        if tag == 0x51:
            blob = bytearray(range(0xA1, 0xA1 + 24)); blob[10:12] = p16(10)
        elif tag == 0x54:
            blob = bytearray(20); blob[0:4] = b"0100"
            blob[8:12] = p32(111); blob[16:20] = p32(222)
        elif tag == 0x56:
            blob = bytearray(16); blob[0:4] = version
            blob[4:8] = p32(group); blob[8:12] = p32(frame)
            blob[12:16] = p32(flag)
        else:                              # 0x5e
            blob = bytearray(28); blob[0:4] = version
            blob[4] = mode; blob[5] = frame if slot is None else slot
        off = marker_offset if (marker_offset is not None
                                and tag == 0x56) else rel(end + len(data))
        entries.append(ent(tag, 7, len(blob), off))
        data += blob
    return NOTE_HEADER + ifd(entries) + bytes(data) + b"\xff" * note_pad


def make_nef(**kw):
    note = make_note(**kw)
    make_s, model_s = b"NIKON CORPORATION\x00", b"NIKON Z 6\x00"
    ifd0_at, n0 = 8, 3
    data_at = ifd0_at + 2 + 12 * n0 + 4
    make_at = data_at
    model_at = make_at + len(make_s)
    exif_at = model_at + len(model_s)
    note_at = exif_at + 2 + 24 + 4
    e0 = [ent(0x010F, 2, len(make_s), make_at),
          ent(0x0110, 2, len(model_s), model_at),
          ent(0x8769, 4, 1, exif_at)]
    exif = ifd([ent(0x927C, 7, len(note), note_at), ent(0xA001, 3, 1, 1)])
    return (b"II*\x00" + p32(ifd0_at) + ifd(e0) + make_s + model_s
            + exif + note + bytes(range(256)) * 4)   # 尾巴冒充 RAW


def write(folder, name, blob):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name)
    with open(p, "wb") as f:
        f.write(blob)
    return p


tmp = tempfile.mkdtemp()
ok = []


def check(name, cond):
    assert cond, name
    ok.append(name)


# ---- 1. 单张标记字段 / 0x51 不算标记
d = os.path.join(tmp, "one")
p = write(d, "DSC_2401.NEF", make_nef(group=32000002, frame=3, mode=1))
h0 = hashlib.sha256(open(p, "rb").read()).hexdigest()
m = zg.read_marker(p)
check("4张标记字段", m == {"path": p, "group": 32000002, "frame": 3,
                           "slot": 3, "mode": 1, "count": 4, "flag": 1})
check("只读不动文件", hashlib.sha256(open(p, "rb").read()).hexdigest() == h0)
check("只有原厂0x51/0x54=没标记",
      zg.read_marker(write(d, "DSC_2402.NEF", make_nef())) is None)
check("32张 mode4", zg.read_marker(write(
    d, "DSC_2403.NEF", make_nef(group=7, frame=32, mode=4)))["count"] == 32)
m8 = zg.read_marker(write(d, "DSC_2404.NEF",
                          make_nef(group=7, frame=6, mode=2, slot=18)))
check("尼康8张后4张 slot=frame+12", (m8["count"], m8["frame"], m8["slot"])
      == (8, 6, 18))
check("文件不存在返回None不崩",
      zg.read_marker(os.path.join(d, "没有.NEF")) is None)

# ---- 2. 扫文件夹：两组标记 + 散片 + 忽略非 NEF/子文件夹
d = os.path.join(tmp, "scan")
for i in range(4):                         # 4 张组，DSC_2401-2404
    write(d, "DSC_%04d.NEF" % (2401 + i),
          make_nef(group=1002, frame=i + 1, mode=1))
grid16 = zg.SHOOTING_TO_FRAME[16]          # 16 张：文件名=拍摄序，格号蛇形换算
for i, fr in enumerate(grid16):
    write(d, "DSC_%04d.NEF" % (3001 + i),
          make_nef(group=2002, frame=fr, mode=3))
for i in range(3):
    write(d, "DSC_%04d.nef" % (4001 + i), make_nef())    # 小写扩展名也认
write(d, "说明.txt", b"not a nef")
write(d, "DSC_9999.JPG", make_nef(group=9, frame=1, mode=1))
write(os.path.join(d, "nx-marked"), "DSC_2401.NEF",
      make_nef(group=1002, frame=1, mode=1))             # 子文件夹复印件
s = zg.scan_folder(d)
check("两组标记/无坏", len(s["marked"]) == 2 and not s["bad"])
g4, g16 = s["marked"]
check("组按最小文件名排", (g4["count"], g16["count"]) == (4, 16))
check("4张组完整", g4["complete"] and g4["frames"] == [1, 2, 3, 4]
      and g4["missing"] == [] and g4["duplicates"] == {}
      and g4["problems"] == [] and g4["status"] == "完整"
      and g4["order"] == "nikon-frame" and g4["group"] == 1002
      and g4["mode"] == 1 and len(g4["markers"]) == 4)
check("显示名", g4["name"] == "DSC_2401–DSC_2404 · 标记 4 张")
check("16张按格号排不是文件名", g16["frames"] == list(range(1, 17))
      and [os.path.basename(x) for x in g16["files"]][:4]
      == ["DSC_3001.NEF", "DSC_3003.NEF", "DSC_3011.NEF", "DSC_3009.NEF"]
      and g16["complete"])
check("散片3张/非NEF忽略/不递归",
      [os.path.basename(x) for x in s["unmarked"]]
      == ["DSC_4001.nef", "DSC_4002.nef", "DSC_4003.nef"])
check("recursive才进子文件夹",
      zg.scan_folder(d, recursive=True)["marked"][0]["duplicates"] != {})
check("传文件路径扫所在文件夹", len(zg.scan_folder(g4["files"][0])["marked"]) == 2)

# ---- 3. 缺格 / 重复 / 尼康 8 警告 / 同号不同张数
d = os.path.join(tmp, "broken-groups")
for i, fr in enumerate([1, 2, 4]):                     # 缺第 3 格
    write(d, "DSC_%04d.NEF" % (1001 + i), make_nef(group=11, frame=fr, mode=1))
for i, fr in enumerate([1, 2, 2, 3, 4]):               # 第 2 格两张
    write(d, "DSC_%04d.NEF" % (2001 + i), make_nef(group=22, frame=fr, mode=1))
for i in range(8):                                     # 尼康两遍式 8
    write(d, "DSC_%04d.NEF" % (3001 + i),
          make_nef(group=33, frame=i + 1, mode=2,
                   slot=i + 1 if i < 4 else i + 13))
for i in range(4):                                     # 组号 11 又来个 16 张
    write(d, "DSC_%04d.NEF" % (4001 + i),
          make_nef(group=11, frame=i + 1, mode=3))
gs = zg.scan_folder(d)["marked"]
check("同组号不同张数不混", len(gs) == 4)
miss, dup, nikon8 = gs[0], gs[1], gs[2]
check("缺格标出", not miss["complete"] and miss["missing"] == [3]
      and miss["status"] == "缺第 3 格" and "缺第 3 格" in miss["problems"][0]
      and len(miss["files"]) == 3)
check("重复格标出且不丢片", not dup["complete"]
      and list(dup["duplicates"]) == [2] and len(dup["duplicates"][2]) == 2
      and len(dup["files"]) == 5 and "重复" in dup["status"])
check("尼康8完整无问题", nikon8["complete"]
      and nikon8["problems"] == []
      and [m["slot"] for m in nikon8["markers"]]
      == [1, 2, 3, 4, 17, 18, 19, 20])

# ---- 4. 未标记切组
files = [os.path.join("x", "DSC_%04d.NEF" % (5001 + i)) for i in range(10)]
gs = zg.unmarked_groups(list(reversed(files)), 4)      # 输入乱序也要排好
check("10张切4=2组+尾巴", [len(g["files"]) for g in gs] == [4, 4, 2]
      and gs[0]["files"] == files[:4] and gs[0]["complete"]
      and gs[0]["frames"] == [1, 2, 3, 4] and gs[0]["order"] == "shooting"
      and gs[0]["group"] is None and gs[0]["mode"] is None)
check("尾巴不丢并说明", not gs[2]["complete"] and gs[2]["missing"] == [3, 4]
      and gs[2]["status"] == "只剩 2 张" and "不够 4 张" in gs[2]["problems"][0])
check("8/16/32都能切", [len(zg.unmarked_groups(files * 4, c))
                        for c in (8, 16, 32)] == [5, 3, 2])
check("offset跳过开头混入的片",
      zg.unmarked_groups(files, 4, offset=2)[0]["files"] == files[2:6])
check("自然序 DSC_9 在 DSC_10 前",
      [os.path.basename(x) for x in zg.unmarked_groups(
          [os.path.join("x", n) for n in ("DSC_10.NEF", "DSC_9.NEF")], 4)[0]["files"]]
      == ["DSC_9.NEF", "DSC_10.NEF"])
check("空散片空列表", zg.unmarked_groups([], 4) == [])
for bad_count in (0, -4, "4"):
    try:
        zg.unmarked_groups(files, bad_count)
        raise AssertionError("坏张数没拒")
    except ValueError:
        pass
check("坏张数拒", True)

# ---- 5. 坏文件：单列带原因，整文件夹不崩，散片不受连累
d = os.path.join(tmp, "bad")
write(d, "DSC_0001.NEF", "这是一段文字，不是 NEF".encode("utf-8"))
write(d, "DSC_0002.NEF", make_nef(group=5, frame=1, mode=1)[:30])   # 截断
write(d, "DSC_0003.NEF", b"MM\x00*" + p32(8) + b"\x00" * 64)       # 大端
write(d, "DSC_0004.NEF", make_nef(group=5, frame=1, mode=1, only="56"))
write(d, "DSC_0005.NEF", make_nef(group=5, frame=1, mode=9))        # 模式不认识
write(d, "DSC_0006.NEF", make_nef(group=5, frame=99, mode=1))       # 格号越界
write(d, "DSC_0007.NEF", make_nef(group=5, frame=1, mode=1,
                                  marker_offset=999999))             # 数据越界
write(d, "DSC_0008.NEF", make_nef(group=5, frame=1, mode=1, version=b"XXXX"))
write(d, "DSC_0009.NEF", b"")                                        # 空文件
write(d, "DSC_0010.NEF", make_nef())                                 # 正常散片
write(d, "DSC_0011.NEF", make_nef(group=66, frame=1, mode=1))        # 正常标记
s = zg.scan_folder(d)
check("9个坏文件全单列", len(s["bad"]) == 9
      and all(x["error"] for x in s["bad"]))
check("坏文件原因人话", any("只剩一半" in x["error"] for x in s["bad"])
      and any("模式 9" in x["error"] for x in s["bad"])
      and any("格号 99" in x["error"] for x in s["bad"]))
check("好片不受连累", len(s["unmarked"]) == 1 and len(s["marked"]) == 1
      and s["marked"][0]["missing"] == [2, 3, 4])
check("坏文件read_marker全None不崩",
      all(zg.read_marker(x["path"]) is None for x in s["bad"]))

# ---- 6. 快：48MB 文件 + 大预览图，只读一两 KB
d = os.path.join(tmp, "big")
p = write(d, "DSC_6001.NEF",
          make_nef(group=88, frame=2, mode=3, note_pad=300000))
with open(p, "r+b") as f:
    f.truncate(48 * 1024 * 1024)                # 稀疏撑到真 NEF 大小
counter = [0]
real_open = builtins.open


class Counting:
    def __init__(self, f):
        self._f = f

    def read(self, n=-1):
        b = self._f.read(n)
        counter[0] += len(b)
        return b

    def __getattr__(self, k):
        return getattr(self._f, k)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return self._f.__exit__(*a)


builtins.open = lambda *a, **k: Counting(real_open(*a, **k))
try:
    m = zg.read_marker(p)
finally:
    builtins.open = real_open
check("48MB只读小块(实读 %d 字节)" % counter[0],
      m["frame"] == 2 and m["count"] == 16 and counter[0] < 4096)

# ---- 7. 空文件夹
d = os.path.join(tmp, "empty"); os.makedirs(d)
check("空文件夹", zg.scan_folder(d)
      == {"marked": [], "unmarked": [], "bad": []})

# ---- 8. 机内对角 8 张（PIXEL v47 模式 0x88）：认组、拍摄序、
#         和尼康两遍 8 张绝不混、格子对不上当坏标记
d = os.path.join(tmp, "diag8")
cells = [1, 2, 3, 4, 9, 10, 11, 12]
for i in range(8):
    write(d, "DSC_%04d.NEF" % (4001 + i),
          make_nef(group=424242, frame=i + 1, mode=0x88,
                   slot=cells[i]))
# 同组号的尼康两遍 8 张：张数相同也必须分开两组
for i in range(8):
    write(d, "DSC_%04d.NEF" % (5001 + i),
          make_nef(group=424242, frame=i + 1, mode=2,
                   slot=i + 1 if i < 4 else i + 13))
s = zg.scan_folder(d)
check("对角8与尼康8同号不混", len(s["marked"]) == 2 and not s["bad"])
diag = [g for g in s["marked"] if g["mode"] == 0x88][0]
nik = [g for g in s["marked"] if g["mode"] == 2][0]
check("对角8完整拍摄序无问题", diag["complete"]
      and diag["order"] == "shooting" and diag["count"] == 8
      and diag["frames"] == list(range(1, 9))
      and diag["problems"] == []
      and [m["slot"] for m in diag["markers"]] == cells
      and [os.path.basename(x) for x in diag["files"]]
      == ["DSC_%04d.NEF" % (4001 + i) for i in range(8)])
check("尼康8格号序无问题", nik["order"] == "nikon-frame"
      and nik["problems"] == [])
d = os.path.join(tmp, "diag8bad")
for i in range(8):
    write(d, "DSC_%04d.NEF" % (4001 + i),
          make_nef(group=99, frame=i + 1, mode=0x88,
                   slot=cells[i] if i != 5 else 18))  # 第6张格子错
s = zg.scan_folder(d)
check("对角8格子错单列坏文件", len(s["bad"]) == 1
      and "格子" in s["bad"][0]["error"]
      and len(s["marked"]) == 1
      and s["marked"][0]["missing"] == [6])

# ---- 9. 机内 8/32 的目录副本：文件头指向尾部追加的 IFD0
#         （EXIF/标记还在原地），读取端照头走、认组不变
d = os.path.join(tmp, "nxdir")
for i in range(8):
    blob = bytearray(make_nef(group=777, frame=i + 1, mode=2,
                              slot=i + 1 if i < 4 else i + 13))
    stock = bytes(blob[8:8 + 2 + 36 + 4])
    if len(blob) & 1:
        blob += b"\x00"
    root = len(blob)
    blob += stock
    blob[4:8] = p32(root)
    write(d, "DSC_%04d.NEF" % (6001 + i), bytes(blob))
s = zg.scan_folder(d)
check("目录副本8认组", len(s["marked"]) == 1 and not s["bad"]
      and s["marked"][0]["complete"]
      and s["marked"][0]["mode"] == 2)

print("全部 %d 项 PASS：" % len(ok))
for x in ok:
    print("  ok", x)
