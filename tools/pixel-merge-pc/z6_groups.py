#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Z6 像素变化电脑合成 —— 分组识别：读 NEF 里的尼康格式标记，把一个
文件夹分成「已标记的组 / 没标记的散片 / 坏文件」。

标记格式（实据：机内标记写入端，照 Z7II 规格）：
  MakerNote 0x56 16B: "0100" + u32 组号 group + u32 frame(格号) + u32 1
  MakerNote 0x5e 28B: "0100" + u8 模式 mode + u8 格子 slot，其余 0
  模式 -> 张数：1->4，2->8，3->16，4->32（标记里没有「共几张」的数字段，
  张数只由模式表达）。机内标记照尼康写 1/2/3/4；模式 2 是尼康
  8 张（4 个位置拍两遍，frame 1..8、后 4 张 slot 17..20），合成端
  按四格两遍平均。旧版对角半格 8 张写的是自有模式码 0x88（尼康
  只用 1..4，冒充不了、也误认不了），带标记的旧组仍照对角表合成，
  frame = 快门序 1..8，
  slot = 真实格子 1,2,3,4,9,10,11,12；读的时候逐张核 slot，对不上
  就当坏标记单列，绝不猜。
  0x51 不是像素变化标记，是原厂常驻压缩信息项（真 Z6 本来就有），
  绝不能拿它判「已标记」。

⚠ 两种组的顺序语义不同，合成端必须看 group["order"]：
  * 标记组 order="nikon-frame"：files 按尼康格号 frame 排。16 张的
    格号序 != 拍摄序（拍摄是蛇形，标记时已换算成格号）；
  * 未标记组 order="shooting"：files 按文件名 = 拍摄次序，frames 是
    拍摄序号 1..n，不是格号。要换算格号用下面的 SHOOTING_TO_FRAME
    （4/8/16/32；未标记 8 张按现行四格两遍，旧对角只有带 0x88
    标记才认得出来）。
  * 0x88 对角 8 张标记组 order 也是 "shooting"（frame 本来就是快门
    序），source="marked"、mode=0x88，合成端照对角位置表用即可。

快：每张只 seek 读 TIFF 头、IFD0 目录、EXIF 目录、MakerNote 头+目录、
0x56 的 16 字节、0x5e 的 28 字节，合计一两 KB。RAW 数据和 MakerNote
里的预览图一个字节都不读，48MB 一张、大文件夹也不卡。

纯标准库，自包含（不 import nef_marker），Windows 直接能用。
只读，绝不改任何文件。
"""
import os
import re
import struct

# 模式（0x5e+4）-> 张数。0x88 = Z6 自有对角半格 8 张（PIXEL v47
# 机内标记；尼康只用 1..4）
Z6_DIAGONAL_MODE = 0x88
MODE_COUNT = {1: 4, 2: 8, 3: 16, 4: 32, Z6_DIAGONAL_MODE: 8}
# 张数 -> 尼康模式（8 只对应尼康两遍式；对角 8 张是 0x88）
COUNT_MODE = {4: 1, 8: 2, 16: 3, 32: 4}
# 对角 8 张快门序 -> 真实格子（16 格空间；机内标记 slot 逐张照此）
DIAGONAL_CELLS = [1, 2, 3, 4, 9, 10, 11, 12]
# 拍摄次序 -> 尼康格号（8 张 frame 本来就是快门序 1..8）
SHOOTING_TO_FRAME = {
    4: [1, 2, 3, 4],
    8: [1, 2, 3, 4, 5, 6, 7, 8],
    16: [1, 5, 2, 6, 10, 14, 9, 13, 4, 8, 3, 7, 11, 15, 12, 16],
    32: list(range(1, 33)),
}

_MAX_IFD_ENTRIES = 512     # 目录条目数上限，防坏文件把我们带去读一大块


class _Bad(Exception):
    """文件结构坏/标记坏：带一句人话原因，进 scan 的 bad 列表，不崩。"""


# ---------------------------------------------------------------- 只读小块
class _Reader:
    """按偏移读小块；越界/读不够一律 _Bad，绝不整文件读入。"""

    def __init__(self, f, size):
        self.f, self.size = f, size

    def read(self, off, n, what):
        if off < 0 or n < 0 or off + n > self.size:
            raise _Bad("%s 越界（偏移 %d，长 %d，文件 %d 字节）"
                       % (what, off, n, self.size))
        self.f.seek(off)
        b = self.f.read(n)
        if len(b) != n:
            raise _Bad("%s 读不够（要 %d 字节，只读到 %d）" % (what, n, len(b)))
        return b


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _parse_ifd(r, off, what):
    """读一个 IFD 目录（只读目录本身）。返回 {tag: (type, count, value)}；
    同 tag 重复时留第一条（TIFF 不该重复，坏文件也不值得为它崩）。"""
    n = _u16(r.read(off, 2, what), 0)
    if n > _MAX_IFD_ENTRIES:
        raise _Bad("%s 条目数 %d 不合理" % (what, n))
    raw = r.read(off + 2, 12 * n, what + " 目录")
    entries = {}
    for i in range(n):
        at = 12 * i
        tag = _u16(raw, at)
        if tag not in entries:
            entries[tag] = (_u16(raw, at + 2), _u32(raw, at + 4),
                            _u32(raw, at + 8))
    return entries


# ---------------------------------------------------------------- 单张标记
def _probe(path):
    """返回 (marker 或 None, 错误或 None)。
    marker=None 且错误=None = 正常 NEF、只是没标记；
    错误非空 = 坏文件，或带了半截/不合法的标记（这种不许混进未标记
    散片里自动切组，宁可单列出来让人看）。"""
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            r = _Reader(f, size)
            head = r.read(0, 8, "TIFF 头")
            if head[:2] == b"MM":
                raise _Bad("大端 TIFF（MM），不是尼康 NEF 的小端布局")
            if head[:2] != b"II" or _u16(head, 2) != 42:
                raise _Bad("不是 TIFF/NEF（文件头对不上）")
            ifd0 = _parse_ifd(r, _u32(head, 4), "IFD0")
            if not ifd0:
                raise _Bad("IFD0 是空的")
            # 没有 EXIF / MakerNote 的正常 TIFF：当没标记，不当坏文件
            ex = ifd0.get(0x8769)
            if ex is None or not ex[2]:
                return None, None
            exif = _parse_ifd(r, ex[2], "EXIF")
            ne = exif.get(0x927C)
            if ne is None:
                return None, None
            note_len, note_off = ne[1], ne[2]
            if note_len < 18:
                return None, None       # 小到不可能是尼康 MakerNote
            if note_off + note_len > size:
                raise _Bad("MakerNote 越界（偏移 %d，长 %d，文件 %d 字节）"
                           "——文件可能没拷全" % (note_off, note_len, size))
            nh = r.read(note_off, 18, "MakerNote 头")
            if nh[:6] != b"Nikon\x00" or nh[10:14] != b"II*\x00":
                return None, None       # 不是尼康小端 MakerNote：没标记
            # 内层 TIFF 在 note+10，目录和外置数据偏移都相对它
            inner = note_off + 10
            ifd_rel = _u32(nh, 14)
            if ifd_rel + 2 > note_len - 10:
                raise _Bad("MakerNote 内层目录偏移 %d 越界" % ifd_rel)
            entries = _parse_ifd(r, inner + ifd_rel, "MakerNote")
            e56, e5e = entries.get(0x56), entries.get(0x5E)
            if e56 is None and e5e is None:
                return None, None       # 0x51 在不在都不算标记
            if e56 is None or e5e is None:
                raise _Bad("像素变化标记只剩一半（有 %s，没 %s）"
                           % ("0x56" if e56 else "0x5e",
                              "0x5e" if e56 else "0x56"))

            def tagdata(e, need, name):
                typ, count, value = e
                if typ != 7 or count < need:
                    raise _Bad("%s 形状不对（type=%d count=%d，应为 type7 "
                               "至少 %d 字节）" % (name, typ, count, need))
                if value + need > note_len - 10:
                    raise _Bad("%s 数据落在 MakerNote 外" % name)
                return r.read(inner + value, need, name)

            d56 = tagdata(e56, 16, "0x56")
            d5e = tagdata(e5e, 28, "0x5e")
            # 版本串已知是 "0100"；读取端放宽到「4 位数字」即可，免得
            # 以后机内版/真尼康版本串变了就整组认不出。真正的把关在
            # 下面的模式/格号范围。
            if not (d56[:4].isdigit() and d5e[:4].isdigit()):
                raise _Bad("标记版本串不对（0x56 %r / 0x5e %r）"
                           % (d56[:4], d5e[:4]))
            group, frame, flag = _u32(d56, 4), _u32(d56, 8), _u32(d56, 12)
            mode, slot = d5e[4], d5e[5]
            if mode not in MODE_COUNT:
                raise _Bad("标记模式 %d 不认识（已知 1=4张 2=尼康8张 "
                           "3=16张 4=32张 136=Z6对角8张）" % mode)
            count = MODE_COUNT[mode]
            if not group:
                raise _Bad("标记组号是 0")
            if not 1 <= frame <= count:
                raise _Bad("标记格号 %d 不在 1..%d 里" % (frame, count))
            if not 1 <= slot <= 32:
                raise _Bad("标记格子 slot=%d 不在 1..32 里" % slot)
            if mode == 2 and slot != (frame if frame <= 4
                                      else frame + 12):
                raise _Bad("尼康 8 张标记第 %d 张格子 slot=%d，"
                           "应为 %d——标记和图案对不上，不敢合成"
                           % (frame, slot,
                              frame if frame <= 4 else frame + 12))
            if mode == Z6_DIAGONAL_MODE and \
                    slot != DIAGONAL_CELLS[frame - 1]:
                raise _Bad("Z6 对角 8 张标记第 %d 张格子 slot=%d，"
                           "应为 %d——标记和图案对不上，不敢合成"
                           % (frame, slot, DIAGONAL_CELLS[frame - 1]))
            return {"path": path, "group": group, "frame": frame,
                    "slot": slot, "mode": mode, "count": count,
                    "flag": flag}, None
    except _Bad as e:
        return None, str(e)
    except (OSError, struct.error) as e:
        return None, "读不了：%s" % e


def read_marker(path):
    """读一张 NEF 的像素变化标记。没标记或读不了都返回 None
    （要分清坏文件和散片，用 scan_folder，它的 bad 里有原因）。

    有标记时返回：
      path   路径（原样传回）
      group  组号 int（0x56+4，同组全同）
      frame  尼康格号 1..count（0x56+8；16 张不是拍摄序；0x88 对角
             8 张是快门序 1..8）
      slot   格子编号（0x5e+5；一般 =frame，尼康 8 张后 4 张是 17..20，
             0x88 是真实格子 1,2,3,4,9,10,11,12）
      mode   模式 1/2/3/4 或 0x88（0x5e+4）
      count  张数 4/8/16/32（由 mode 换算，标记里没有数字段）
      flag   0x56+12，含义未知、已知写法恒为 1，原样带回不把关
    """
    marker, _err = _probe(path)
    return marker


# ---------------------------------------------------------------- 排序/显示名
def natural_key(name):
    """文件名自然序：DSC_9 排在 DSC_10 前面。"""
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r"(\d+)", name)]


def _file_key(path):
    return (natural_key(os.path.basename(path)), path)


def _display_name(files, count, marked):
    """「DSC_2401–DSC_2404 · 标记 4 张」。首尾按文件名取（人认的是
    文件号范围，不是格号序的第一/最后一张）。"""
    names = sorted(files, key=_file_key)
    stems = [os.path.splitext(os.path.basename(p))[0] for p in names]
    span = stems[0] if len(stems) == 1 else "%s–%s" % (stems[0], stems[-1])
    return "%s · %s %d 张" % (span, "标记" if marked else "未标记", count)


def _status(complete, missing, duplicates, problems):
    if complete:
        return "完整"
    bits = []
    if missing:
        bits.append("缺第 %s 格" % "、".join(str(x) for x in missing))
    if duplicates:
        bits.append("第 %s 格重复"
                    % "、".join(str(x) for x in sorted(duplicates)))
    return "；".join(bits) or ("；".join(problems) if problems else "不完整")


# ---------------------------------------------------------------- 扫文件夹
def scan_folder(folder, recursive=False):
    """扫一个文件夹（默认不递归，免得把 nx-marked 之类子文件夹里的
    复印件又算一遍；传进文件路径则扫它所在文件夹）。

    返回 {"marked": [组...], "unmarked": [路径...], "bad": [...]}：
      marked    标记组列表，按组内最小文件名排序（大致就是拍摄先后）。
                组号相同但模式不同算两组（撞号/坏标记不许混，尼康 8
                和对角 8 尤其不许）。
      unmarked  没标记的正常 NEF 路径，文件名自然序。交给
                unmarked_groups() 按用户选的张数切。
      bad       [{"path":..., "error": 人话原因}]：坏文件、半截标记、
                标记不合法。GUI 应单独列出，别混进散片自动切组。
    只认 .nef（大小写不限），其余文件忽略。
    """
    folder = os.path.abspath(folder)
    if os.path.isfile(folder):
        folder = os.path.dirname(folder)
    if not os.path.isdir(folder):
        raise NotADirectoryError("文件夹不存在：%s" % folder)

    paths = []
    if recursive:
        for root, _dirs, names in os.walk(folder):
            paths += [os.path.join(root, x) for x in names
                      if x.lower().endswith(".nef")]
    else:
        paths = [os.path.join(folder, x) for x in os.listdir(folder)
                 if x.lower().endswith(".nef")
                 and os.path.isfile(os.path.join(folder, x))]
    paths.sort(key=_file_key)

    by_key, unmarked, bad = {}, [], []
    for p in paths:
        marker, err = _probe(p)
        if err is not None:
            bad.append({"path": p, "error": err})
        elif marker is None:
            unmarked.append(p)
        else:
            # 组号+模式分键：尼康 8 和对角 8 张数相同，撞号也不许混
            by_key.setdefault((marker["group"], marker["mode"]),
                              []).append(marker)

    marked = [_marked_group(ms) for ms in by_key.values()]
    marked.sort(key=lambda g: _file_key(sorted(g["files"], key=_file_key)[0]))
    return {"marked": marked, "unmarked": unmarked, "bad": bad}


def _marked_group(markers):
    count, mode, group = markers[0]["count"], markers[0]["mode"], \
        markers[0]["group"]
    # 按格号排；同格重复时再按文件名，保证结果稳定
    markers = sorted(markers, key=lambda m: (m["frame"], _file_key(m["path"])))
    frames = [m["frame"] for m in markers]
    missing = [x for x in range(1, count + 1) if x not in frames]
    duplicates = {}
    for m in markers:
        if frames.count(m["frame"]) > 1:
            duplicates.setdefault(m["frame"], []).append(m["path"])
    problems = []
    if missing:
        problems.append("缺第 %s 格（共 %d 张，只有 %d 张）"
                        % ("、".join(str(x) for x in missing),
                           count, len(markers)))
    for fr in sorted(duplicates):
        problems.append("第 %d 格有 %d 张（%s），合成前要留哪张得人定"
                        % (fr, len(duplicates[fr]),
                           "、".join(os.path.basename(p)
                                     for p in duplicates[fr])))
    complete = not missing and not duplicates
    files = [m["path"] for m in markers]
    return {
        "source": "marked",
        # 0x88 的 frame 本来就是快门序；其余 files 是尼康格号序
        "order": "shooting" if mode == Z6_DIAGONAL_MODE
                 else "nikon-frame",
        "group": group,
        "mode": mode,
        "count": count,              # 这组应该有几张
        "files": files,              # 按格号排（重复格都在，不悄悄丢）
        "frames": frames,            # 与 files 一一对应的格号
        "markers": markers,          # 与 files 一一对应的 read_marker 结果
        "complete": complete,        # 一格不少、一格不重才 True
        "missing": missing,
        "duplicates": duplicates,    # {格号: [路径...]}
        "problems": problems,        # 人话问题列表，完整组通常为空
        "name": _display_name(files, count, marked=True),
        "status": _status(complete, missing, duplicates, problems),
    }


# ---------------------------------------------------------------- 未标记切组
def unmarked_groups(files, count, offset=0):
    """没标记的散片按文件名顺序（=拍摄次序）每 count 张切一组，
    供 GUI 让用户选 4/8/16/32。

    offset：先跳过开头几张再切（前面混了普通照片时 GUI 可让用户调，
    不然整串错位；跳过的片不进任何组）。切不整的尾巴也返回一组，
    complete=False 并写明只剩几张，不悄悄丢。

    组字段和标记组同形，区别：source="unmarked"、order="shooting"
    （frames 是拍摄序号 1..n，不是尼康格号）、group/mode=None、
    markers 为空列表。未标记 8 张按现行四格两遍合成；旧对角半格
    没标记时认不出来，只有带 0x88 标记的旧组才走对角表。
    """
    if not isinstance(count, int) or count <= 0:
        raise ValueError("每组张数要是正整数，收到 %r" % (count,))
    if offset < 0:
        raise ValueError("offset 不能是负数，收到 %r" % (offset,))
    files = sorted(files, key=_file_key)[offset:]
    groups = []
    for i in range(0, len(files), count):
        chunk = files[i:i + count]
        n = len(chunk)
        complete = n == count
        missing = list(range(n + 1, count + 1)) if not complete else []
        problems = [] if complete else [
            "只剩 %d 张，不够 %d 张一组（可能前面混了别的照片，"
            "或这组本来就没拍完）" % (n, count)]
        groups.append({
            "source": "unmarked",
            "order": "shooting",
            "group": None,
            "mode": None,
            "count": count,
            "files": chunk,
            "frames": list(range(1, n + 1)),   # 拍摄序号，不是格号
            "markers": [],
            "complete": complete,
            "missing": missing,
            "duplicates": {},
            "problems": problems,
            "name": _display_name(chunk, count, marked=False),
            "status": "完整" if complete else "只剩 %d 张" % n,
        })
    return groups
