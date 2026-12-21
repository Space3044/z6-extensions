#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Z6 像素变化电脑合成 —— 核心（读 NEF 原始传感器数据，样本逐个归位）。

图案、符号、裁切、8 张插值的权威是同目录 PATTERNS.md，本文照它的表和
公式实现，不再自己猜符号。颜色链（黑/白电平、白平衡、相机矩阵、sRGB
曲线、方向旋转）和内嵌预览复测沿用已在真机 4 张上验证过的
先行 4 张合成工具的做法（未随仓收录），自包含，不 import 它。

四档诚实版：
  4 张  同分辨率，每点实测 1 红 2 绿 1 蓝，零去马赛克。
  8 张  尼康四格两遍：同分辨率，每点 2 红 4 绿 2 蓝两遍平均降噪，
        颜色同 4 张、噪声更少，不增加像素数。旧版带 0x88 标记的
        对角半格组仍认：2 倍网格一半实测、一半四邻插值，标明。
  16 张 2 倍网格每点实测 1 红 2 绿 1 蓝，零插值、零去马赛克。
  32 张 16 格拍两遍平均，分辨率同 16，静止场景噪声约少 √2；画面
        动过的地方两遍平均就是重影，v1 不做运动检测。

「真 2 倍」的限定：采样点真 2 倍密、每点真全 RGB，但每个样本仍是整
像素面积积分（孔径没变小），加上镜头 MTF 和标定残差，实际锐度增益
明显小于字面「分辨率翻倍」，高频端是渐进衰减。不做反卷积找补，
锐化留给后期。输出 2W-2 不是 2W，不补边不拉伸。

不做 DNG：合成图已经是全 RGB，不再是拜耳数据；要出 DNG 只能是
Linear DNG，得自己拼 ColorMatrix/AsShotNeutral/前向矩阵等一整套
色彩元数据，各软件认的程度还不一致，拼错就是颜色悄悄偏掉。16 位
TIFF（sRGB + ICC）装的是同一份像素，修图软件都认，颜色所见即所得。
真要 RAW 工作流的无损感，TIFF 16 位已经够；DNG 等有真需求再说。

顺序语义（和 z6_groups.py 对齐，绝不能混）：
  order="shooting"     files 是拍摄次序。16 张拍摄是蛇形。
  order="nikon-frame"  files 按尼康格号排。16 张格号序 != 蛇形；
  旧对角 8 张（模式 0x88）分组端给的是 shooting，靠 mode 分表；
                       32 张格号 = 快门序（标准序两遍）；4/8 两者同序。
  未标记 8 张按现行四格两遍；旧对角没标记认不出来，不猜。

位移复测只警告、不改归位：用内嵌预览相位相关 + 梯度精修测每帧相对
首帧的画面位移，和理想值比，偏差 >0.25 原像素就列帧号警告。测不准
（纹理太少/峰太弱）就明说测不准，照理想表合成，不挡路，也不自动
拿测出来的数去挪样本（半像素帧测错 0.1 就能把整张拼出伪色）。

内存（Z6 可见区约 6064x4040 量级、2 倍约 97MP 估算）：
  累加器 float32 97MPx3x4B ≈ 1.17GB，这是大头，躲不掉（分条带要把
  32 个 NEF 反复读很多遍，慢得多，不值得）。省法：不建全图计数数组
  （计数按奇偶+边缘代表点解析断言，省约 290MB）；逐帧读、归位完就
  释放（单帧 float32 约 100MB）；颜色转换/OETF 分行块在累加器上原地
  做；转 16 位时分块写进 uint16（约 0.58GB）后立刻释放累加器，JPEG
  的 8 位图（约 0.29GB）从 uint16 分块导出后释放 uint16。
  峰值出现在「累加器 + uint16」共存那一刻。按 6080x4044 -> 12158x8086
  （98MP）实测过：合成+颜色阶段峰值 RSS 1.59GB（含测试自己攒的帧），
  转 16 位那一刻 1.91GB。16GB 机器宽裕，8GB 也能跑。
  （实际数随 LibRaw 给的可见区尺寸略变，日志里会报真实尺寸。）

依赖：rawpy、numpy、pillow、tifffile（rawpy/tifffile 懒加载，纯数学
部分没装也能测）。
"""
import io
import math
import os

import numpy as np
from PIL import Image, ImageCms

__all__ = ["merge_group", "offsets_for", "reconstruct"]

# ---------------------------------------------------------------- 位置表
# (a,b) = (2cx, -2cy)：2 倍网格上样本落在 U=2i+a, V=2j+b。
# b 是负的：y 命令越大样本越靠上。两轴不对称是实测符号（PATTERNS §1）。
#
# 拍摄序（快门序），PATTERNS §2/§3/§4.1/§4.2：
_SHOOTING = {
    4: [(0, 0), (2, 0), (2, -2), (0, -2)],
    8: [(0, 0), (2, 0), (2, -2), (0, -2)] * 2,
    # 16 蛇形：cy=0 行 cx 0->1.5，cy=.5 行 1.5->0，cy=1 行 0->1.5，
    # cy=1.5 行 1.5->0
    16: [(0, 0), (1, 0), (2, 0), (3, 0),
         (3, -1), (2, -1), (1, -1), (0, -1),
         (0, -2), (1, -2), (2, -2), (3, -2),
         (3, -3), (2, -3), (1, -3), (0, -3)],
}
# 尼康格号 1..16 的位置（PATTERNS §4.2 前 16 帧；32 张就是它拍两遍，
# 格号 17..32 = 1..16 原样重复）
_GRID16 = [(0, 0), (2, 0), (2, -2), (0, -2),      # 格 1-4   原网格
           (1, 0), (3, 0), (3, -2), (1, -2),      # 格 5-8   左右半点
           (1, -1), (3, -1), (3, -3), (1, -3),    # 格 9-12  对角半点
           (0, -1), (2, -1), (2, -3), (0, -3)]    # 格 13-16 上下半点
_SHOOTING[32] = _GRID16 + _GRID16    # 32 快门序 = 标准序两遍 = 格号序

# 旧版对角半格 8 张（标记模式 0x88 才走这张表）
_DIAGONAL8 = [(0, 0), (2, 0), (2, -2), (0, -2),
              (1, -1), (3, -1), (3, -3), (1, -3)]
DIAGONAL_MODE = 0x88

COUNTS = (4, 8, 16, 32)


def offsets_for(count, order, frames=None, mode=None):
    """每张文件在 2 倍网格上的归位偏移 (a,b)，与 files 一一对应。

    a=2cx、b=-2cy（cx,cy 是固件命令位置，单位原像素）；样本落在
    U=2i+a, V=2j+b。4 张也给这套（全是偶数，落在原网格上）。

    count   4/8/16/32
    order   "shooting"（拍摄次序，16 是蛇形）或 "nikon-frame"
            （尼康格号序；16 格号序 != 蛇形，32 格号=快门，4 相同）
    frames  与 files 对应的编号列表：shooting 时是拍摄序号，
            nikon-frame 时是格号。省略 = 1..count。

    mode    标记模式；只有 0x88（旧对角半格）改变 8 张的表，
            其余/未标记 8 张都是尼康四格两遍。
    """
    if count not in COUNTS:
        raise ValueError("张数只认 4/8/16/32，收到 %r" % (count,))
    if order not in ("shooting", "nikon-frame"):
        raise ValueError("顺序只认 shooting（拍摄次序）或 nikon-frame"
                         "（尼康格号序），收到 %r" % (order,))
    if frames is None:
        frames = list(range(1, count + 1))
    frames = list(frames)
    for f in frames:
        if not isinstance(f, (int, np.integer)) or not 1 <= int(f) <= count:
            raise ValueError("编号 %r 不在 1..%d 里" % (f, count))
    if count == 8 and mode == DIAGONAL_MODE:
        return [_DIAGONAL8[int(f) - 1] for f in frames]
    if order == "shooting":
        table = _SHOOTING[count]
        return [table[int(f) - 1] for f in frames]
    if count == 8:      # frame 5..8 = 格 1..4 第二遍
        return [_GRID16[(int(f) - 1) % 4] for f in frames]
    # 尼康格号：4/16 直接查格子表，32 的 17..32 是第二遍同格
    return [_GRID16[(int(f) - 1) % 16] for f in frames]


# ---------------------------------------------------------------- 裁切/计数
def _grid(count, w, h, diagonal=False):
    """累加器覆盖的 2 倍网格矩形 (U0,U1,V0,V1,step)，端点都含。

    16/32：PATTERNS §5.3 的精确公共裁切，尺寸 (2W-2)x(2H-2)，
           矩形内每点计数恒定。
    8：    先按 16 的矩形累加（实测点在里面全是完整的），插值完再
           剥掉外圈一层半像素，得到 §6.2 的 (2W-4)x(2H-4)——这样
           每个缺点的四邻都齐全，零边缘特例。
    4 和四格两遍 8：只取偶偶点（step=2），(W-1)x(H-1)。
    """
    if count == 4 or (count == 8 and not diagonal):
        return 2, 2 * w - 2, 0, 2 * h - 4, 2
    return 2, 2 * w - 1, -1, 2 * h - 4, 1


def _chan_map(colors, color_desc):
    """2x2 拜耳单元 -> 输出通道号（0红1绿2蓝）。颜色一律取实际读到的
    颜色图，不按坐标奇偶猜 RGGB 相位（visible 裁切原点决定相位）。"""
    cmap = {}
    for pj in (0, 1):
        for pi in (0, 1):
            idx = int(colors[pj, pi])
            ch = color_desc[idx] if idx < len(color_desc) else "?"
            if ch not in "RGB":
                raise ValueError("拜耳颜色 %r（%s）不认识，不是 RGB 传感器"
                                 % (ch, color_desc))
            cmap[(pj, pi)] = "RGB".index(ch)
    if sorted(cmap.values()) != [0, 1, 1, 2]:
        raise ValueError("2x2 拜耳单元不是 1红2绿1蓝（%s），没法全 RGB 重建"
                         % (color_desc,))
    return cmap


def _check_periodic(colors):
    """颜色图必须是严格 2x2 周期，后面的分相位切片归位才成立。"""
    for pj in (0, 1):
        for pi in (0, 1):
            if not np.all(colors[pj::2, pi::2] == colors[pj, pi]):
                raise ValueError("传感器颜色图不是 2x2 周期（X-Trans 之类？），"
                                 "这个工具只做 Z6 的拜耳")


def _expected(count, u, v, diagonal=False):
    if count == 32 or (count == 8 and not diagonal):
        return (2, 4, 2)          # 两遍平均
    if count == 8 and (u % 2) != (v % 2):
        return (0, 0, 0)          # 棋盘格缺点，靠插值
    return (1, 2, 1)


def _verify_counts(count, w, h, offsets, cmap, diagonal=False):
    """断言每点样本计数，不建全图计数数组。

    计数只取决于 (U,V) 的奇偶/模 4 类和离边缘多远，所以查遍
    「四边各 8 个 + 中间 8 个」在两个轴上的全部组合，就把所有奇偶类
    和所有边缘情形都覆盖了（内点和中间代表点同类同计数）。
    不对就报错，不糊弄——计数不对说明位置表/裁切/张数对不上。
    """
    u0, u1, v0, v1, step = _grid(count, w, h, diagonal)

    def reps(lo, hi):
        n = (hi - lo) // step + 1
        ks = set(range(min(8, n))) | set(range(max(0, n - 8), n)) \
            | set(range(max(0, n // 2 - 4), min(n, n // 2 + 4)))
        return [lo + step * k for k in sorted(ks)]

    for v in reps(v0, v1):
        for u in reps(u0, u1):
            cnt = [0, 0, 0]
            for a, b in offsets:
                if (u - a) % 2 or (v - b) % 2:
                    continue
                i, j = (u - a) // 2, (v - b) // 2
                if 0 <= i < w and 0 <= j < h:
                    cnt[cmap[(j % 2, i % 2)]] += 1
            if tuple(cnt) != _expected(count, u, v, diagonal):
                raise ValueError(
                    "样本计数不对：%d 张在网格点 (U=%d,V=%d) 收到红绿蓝 "
                    "%s，应为 %s。位置表、张数或拜耳排列对不上，停下不拼糊"
                    % (count, u, v, tuple(cnt),
                         _expected(count, u, v, diagonal)))


# ---------------------------------------------------------------- 重建
def reconstruct(frame_iter, colors, offsets, count, color_desc="RGBG",
                on_frame=None, on_interpolate=None):
    """把一组的拜耳帧拼成全 RGB（相机色 float32，未白平衡）。

    frame_iter  逐帧给出 float 数组（已减黑电平、归一化），顺序同
                offsets；逐帧消费、归位完即弃，不攒内存。
    colors      传感器颜色图（各帧相同，调用方校验过）。
    offsets     offsets_for() 的结果。
    on_frame(k, n) / on_interpolate(fraction)  进度回调（可选）。

    归位用完整的 (a,b)，不压成奇偶四类：cx=0 和 cx=1 都是偶 U，但差
    1 个原像素，正是这 1 像素让两帧在同一点贡献不同拜耳颜色。
    实现上按拜耳 2x2 相位切片整块相加，不建全图布尔掩码。
    """
    h, w = colors.shape
    if w < 8 or h < 8:
        raise ValueError("传感器尺寸 %dx%d 太小" % (w, h))
    _check_periodic(colors)
    cmap = _chan_map(colors, color_desc)
    # 8 张哪种图案由位置表本身定：有半像素偏移 = 旧对角，
    # 全是偶数 = 四格两遍。两张表不可能混。
    diagonal = count == 8 and any(a % 2 or b % 2
                                  for a, b in offsets)
    _verify_counts(count, w, h, offsets, cmap, diagonal)
    u0, u1, v0, v1, step = _grid(count, w, h, diagonal)
    acc = np.zeros(((v1 - v0) // step + 1, (u1 - u0) // step + 1, 3),
                   dtype=np.float32)
    stride = 4 // step      # 传感器隔 2 像素 = 输出隔 4/step 格

    n = len(offsets)
    for k, (frame, (a, b)) in enumerate(zip(frame_iter, offsets)):
        if frame.shape != (h, w):
            raise ValueError("第 %d 帧尺寸 %s 和颜色图 %s 不一致"
                             % (k + 1, frame.shape, (h, w)))
        # 能落进矩形的传感器列/行范围
        i_lo = max(0, -((a - u0) // 2))          # ceil((u0-a)/2)
        i_hi = min(w - 1, (u1 - a) // 2)
        j_lo = max(0, -((b - v0) // 2))
        j_hi = min(h - 1, (v1 - b) // 2)
        for (pj, pi), ch in cmap.items():
            i0 = i_lo + (pi - i_lo) % 2
            j0 = j_lo + (pj - j_lo) % 2
            if i0 > i_hi or j0 > j_hi:
                continue
            nu = (i_hi - i0) // 2 + 1
            nv = (j_hi - j0) // 2 + 1
            uu = (2 * i0 + a - u0) // step
            vv = (2 * j0 + b - v0) // step
            acc[vv:vv + stride * nv:stride,
                uu:uu + stride * nu:stride, ch] += \
                frame[j0:j0 + 2 * nv:2, i0:i0 + 2 * nu:2]
        del frame
        if on_frame:
            on_frame(k + 1, n)

    # 平均：两遍的（32/四格 8）红蓝除 2、四绿除 4；其余两绿
    # 取平均。对角 8 缺点此时是 0，整图除不影响。
    for ch, d in enumerate((2, 4, 2) if count == 32
                           or (count == 8 and not diagonal)
                           else (1, 2, 1)):
        if d > 1:
            acc[..., ch] *= np.float32(1.0 / d)

    if diagonal:
        _interpolate_8(acc, on_interpolate)
        acc = acc[1:-1, 1:-1]     # 剥外圈 -> (2W-4)x(2H-4)，见 _grid
    return acc


def _interpolate_8(acc, on_progress=None):
    """8 张棋盘缺点方向自适应插值，原地、分块。

    累加器坐标 u=U-2, v=V+1；实测点 U,V 同奇偶，缺点是 u%2==v%2 的点
    （PATTERNS §6.2 警告过奇偶会翻，这里是从 U,V 推的，不是猜的）。
    只填内圈（外圈之后剥掉），每个缺点的上下左右四邻全是实测全 RGB，
    所以原地填不会污染别的缺点的邻点。

    横向估计 H=(L+R)/2、纵向 V=(上+下)/2；权重由绿通道两方向邻点差
    决定（三通道共用一组权重，防彩边）：哪个方向变化小多信哪个
    （竖边缘时上下像、多信纵向），权重钳在 [1/4,3/4] 防纹理区选错边
    选到底。四邻平均就是权重恒 1/2 的特例，高频对比度压得更狠。
    """
    h, w = acc.shape[:2]
    jobs = []
    for p in (0, 1):
        v0 = 1 + (p - 1) % 2
        u0 = 1 + (p - 1) % 2
        vs = list(range(v0, h - 1, 2))
        us = list(range(u0, w - 1, 2))
        if vs and us:
            jobs.append((vs, us[0], us[-1]))
    total = sum(len(vs) for vs, _, _ in jobs) or 1
    done = 0
    for vs, ua, ub in jobs:
        cols = slice(ua, ub + 1, 2)
        left, right = slice(ua - 1, ub, 2), slice(ua + 1, ub + 2, 2)
        for s in range(0, len(vs), 128):          # 128 个子行一块
            chunk = vs[s:s + 128]
            va, vb = chunk[0], chunk[-1]
            rows = slice(va, vb + 1, 2)
            l = acc[rows, left]
            r = acc[rows, right]
            up = acc[va - 1:vb:2, cols]
            dn = acc[va + 1:vb + 2:2, cols]
            dh = np.abs(l[..., 1] - r[..., 1])    # 横向邻点绿差
            dv = np.abs(up[..., 1] - dn[..., 1])
            # 横向差大 -> 少信横向；两差都 0 时对半
            wgt = np.full(dh.shape, 0.5, dtype=np.float32)
            np.divide(dv, dh + dv, out=wgt, where=(dh + dv) > 0)
            np.clip(wgt, 0.25, 0.75, out=wgt)
            wgt = wgt[..., None]
            acc[rows, cols] = (l + r) * (0.5 * wgt) \
                + (up + dn) * (0.5 * (1.0 - wgt))
            done += len(chunk)
            if on_progress:
                on_progress(done / total)


# ---------------------------------------------------------------- 颜色链
# 沿用 merge_pixel_raw.py 已验证的管线：LibRaw rgb_cam 优先，没有就从
# 相机 XYZ 矩阵推导；行归一化保证中性灰还是中性灰。
_XYZ_TO_SRGB = np.array([[3.2404542, -1.5371385, -0.4985314],
                         [-0.9692660, 1.8760108, 0.0415560],
                         [0.0556434, -0.2040259, 1.0572252]], dtype=np.float64)


def _row_normalize(m):
    s = m.sum(axis=1, keepdims=True)
    if np.any(~np.isfinite(m)) or np.any(np.abs(s) < 1e-6):
        raise ValueError("矩阵不可用")
    return m / s


def _camera_to_srgb(color_matrix, rgb_xyz_matrix):
    try:
        cm = np.asarray(color_matrix, dtype=np.float64)
        if cm.shape == (3, 4) and np.any(np.abs(cm) > 1e-6):
            m = cm[:, :3].copy()
            if np.linalg.norm(cm[:, 3]) > 0.01:   # 第二个绿有单独列
                m[:, 1] += cm[:, 3]
            m = _row_normalize(m)
            if np.all(np.diag(m) > 0.3):
                return m, "LibRaw rgb_cam"
    except Exception:
        pass
    xyz_to_cam = np.asarray(rgb_xyz_matrix, dtype=np.float64)[:3, :3]
    m = _row_normalize(_XYZ_TO_SRGB @ np.linalg.inv(xyz_to_cam))
    return m, "由相机 XYZ 矩阵推导"


def _srgb_oetf(linear):
    x = np.clip(linear, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x,
                    1.055 * np.power(x, 1.0 / 2.4) - 0.055).astype(np.float32)


def _color_convert_inplace(img, gains, matrix, on_progress=None):
    """白平衡 -> 相机色转线性 sRGB -> sRGB 曲线，分行块原地做，
    不产生第二份全图 float。只做标准曲线，不加相机色调曲线/锐化：
    直出会比机内 JPEG 平淡，这是故意的，修图时自己加。"""
    mat_t = matrix.T.astype(np.float32)
    h = img.shape[0]
    for y in range(0, h, 128):
        block = img[y:y + 128]
        block *= gains
        img[y:y + 128] = _srgb_oetf(block @ mat_t)
        if on_progress:
            on_progress(min(1.0, (y + 128) / h))


def _rotate_for_flip(img, flip):
    if flip == 3:
        return np.rot90(img, 2)
    if flip == 5:
        return np.rot90(img, 1)
    if flip == 6:
        return np.rot90(img, -1)
    return img


# ---------------------------------------------------------------- 读 NEF
def _load_nef(path):
    """归一化拜耳（减黑电平、除白电平）+ 颜色图 + 元数据。
    黑电平按 2x2 相位切片减，不建全图掩码。"""
    import rawpy
    with rawpy.imread(path) as raw:
        bayer = raw.raw_image_visible.astype(np.float32)
        colors = raw.raw_colors_visible.copy()
        info = dict(
            colors=colors,
            color_desc=raw.color_desc.decode("ascii", "replace"),
            black=list(raw.black_level_per_channel),
            white=int(raw.white_level),
            wb=[float(v) for v in raw.camera_whitebalance],
            color_matrix=np.array(raw.color_matrix),
            rgb_xyz=np.array(raw.rgb_xyz_matrix),
            flip=int(getattr(raw.sizes, "flip", 0) or 0))
    black, white = info["black"], info["white"]
    for pj in (0, 1):
        for pi in (0, 1):
            idx = int(colors[pj, pi])
            b = black[idx] if idx < len(black) else black[0]
            cell = bayer[pj::2, pi::2]
            cell -= np.float32(b)
            cell *= np.float32(1.0 / max(white - b, 1))
    np.clip(bayer, 0.0, None, out=bayer)
    info["bayer"] = bayer
    return info


# ---------------------------------------------------------------- 位移复测
def _embedded_gray_crop(path, size=1024):
    """内嵌最大 JPEG 的中心灰度裁切。返回 (crop float64, 预览全尺寸)。
    只把裁切转 float，全图预览不攒。"""
    with open(path, "rb") as f:
        data = f.read()
    best, start = None, 0
    while True:
        i = data.find(b"\xff\xd8\xff", start)
        if i < 0:
            break
        j = data.find(b"\xff\xd9", i)
        if j < 0:
            break
        if best is None or j - i > len(best):
            best = data[i:j + 2]
        start = i + 3
    del data
    if best is None:
        raise ValueError("没找到内嵌 JPEG")
    img = Image.open(io.BytesIO(best)).convert("L")
    w, h = img.size
    s = min(size, w, h)
    box = ((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)
    return np.asarray(img.crop(box), dtype=np.float64), (w, h)


def _blur(x, passes=2):
    """3x3 盒式模糊几遍：压去马赛克/JPEG 的高频假纹理。各帧拜耳相位
    相对场景不一样，预览细纹里的伪细节每帧都不同，不压会带偏复测。"""
    for _ in range(passes):
        p = np.pad(x, 1, mode="edge")
        x = (p[:-2, :-2] + p[:-2, 1:-1] + p[:-2, 2:] +
             p[1:-1, :-2] + p[1:-1, 1:-1] + p[1:-1, 2:] +
             p[2:, :-2] + p[2:, 1:-1] + p[2:, 2:]) / 9.0
    return x


def _phase_shift(a, b):
    """b 相对 a 的位移粗测：b[y,x] ~= a[y-dy, x-dx]。相位相关+抛物线，
    同旧工具。返回 (dx, dy, 峰值)。"""
    h, w = a.shape
    win = np.outer(np.hanning(h), np.hanning(w))
    fa = np.fft.fft2((a - a.mean()) * win)
    fb = np.fft.fft2((b - b.mean()) * win)
    r = fb * np.conj(fa)
    r /= (np.abs(r) + 1e-12)
    corr = np.fft.ifft2(r).real
    py, px = np.unravel_index(np.argmax(corr), corr.shape)

    def fit(vm, v0, vp):
        d = vm - 2 * v0 + vp
        return 0.5 * (vm - vp) / d if d != 0 else 0.0

    dy = py + fit(corr[(py - 1) % h, px], corr[py, px], corr[(py + 1) % h, px])
    dx = px + fit(corr[py, (px - 1) % w], corr[py, px], corr[py, (px + 1) % w])
    if dy > h / 2:
        dy -= h
    if dx > w / 2:
        dx -= w
    return float(dx), float(dy), float(corr[py, px])


def _warp_uniform(img, dx, dy, margin):
    """双线性取 img[y+dy, x+dx]，y/x 只取内圈（整图同一个位移，
    四个切片加权就够，不用逐像素坐标数组）。"""
    ix, iy = math.floor(dx), math.floor(dy)
    fx, fy = dx - ix, dy - iy
    h, w = img.shape
    y0, x0 = margin + iy, margin + ix
    hh, ww = h - 2 * margin, w - 2 * margin
    return ((img[y0:y0 + hh, x0:x0 + ww] * (1 - fx) +
             img[y0:y0 + hh, x0 + 1:x0 + 1 + ww] * fx) * (1 - fy) +
            (img[y0 + 1:y0 + 1 + hh, x0:x0 + ww] * (1 - fx) +
             img[y0 + 1:y0 + 1 + hh, x0 + 1:x0 + 1 + ww] * fx) * fy)


def _refine_shift(a, b, dx, dy):
    """梯度最小二乘精修亚像素位移。相位相关抛物线对半像素有往整数
    拉的偏差，半像素帧（8/16/32 的大多数）光靠它会误报；这里迭代
    「把 b 按当前位移挪回去、残差对梯度回归出还差多少」。"""
    margin = 8
    if abs(dx) > margin - 2 or abs(dy) > margin - 2:
        return dx, dy, False
    a_in = a[margin:-margin, margin:-margin]
    for _ in range(5):
        bw = _warp_uniform(b, dx, dy, margin)
        gy, gx = np.gradient(bw)
        r = (a_in - bw).ravel()
        gx, gy = gx.ravel(), gy.ravel()
        sxx, syy, sxy = gx @ gx, gy @ gy, gx @ gy
        det = sxx * syy - sxy * sxy
        if det <= 1e-9 * (sxx + syy) ** 2 or sxx + syy <= 0:
            return dx, dy, False          # 纹理太少/只有单方向纹理
        rx, ry = gx @ r, gy @ r
        ddx = (syy * rx - sxy * ry) / det
        ddy = (sxx * ry - sxy * rx) / det
        if not (np.isfinite(ddx) and np.isfinite(ddy)) \
                or abs(ddx) > 1.5 or abs(ddy) > 1.5:
            return dx, dy, False
        dx, dy = dx + float(ddx), dy + float(ddy)
        if abs(ddx) < 1e-4 and abs(ddy) < 1e-4:
            break
    return dx, dy, True


def _measure_pair(a, b):
    """(dx, dy, peak, 可信)；a/b 是已模糊的中心裁切。"""
    dx, dy, peak = _phase_shift(a, b)
    if peak < 0.03 or a.std() < 1.0:
        return dx, dy, peak, False
    dx, dy, ok = _refine_shift(a, b, dx, dy)
    return dx, dy, peak, ok


def _preview_to_sensor(dx, dy, psize, sensor_wh, flip):
    """预览像素位移 -> 传感器原像素位移。

    内嵌预览是相机转好向的显示图，尺寸也和传感器可见区不完全一样
    （Z6 预览比可见区略小），所以先按显示尺寸比例换算，再把旋转
    逆回去。位移本身 <=1.5 像素，裁切原点差几十像素不影响比例到
    值得计较的程度（误差 <0.02 像素）。预览方向和 flip 对不上就
    返回 None（测不准，明说，不硬换算）。"""
    pw, ph = psize
    w, h = sensor_wh
    if flip in (5, 6):
        if pw > ph:
            return None
        disp_w, disp_h = h, w
    else:
        if pw < ph:
            return None
        disp_w, disp_h = w, h
    dx, dy = dx * disp_w / pw, dy * disp_h / ph
    if flip == 3:            # 显示 = 传感器转 180
        return -dx, -dy
    if flip == 5:            # 显示 = rot90 逆时针：(dx',dy')=(dy,-dx)
        return -dy, dx
    if flip == 6:            # 显示 = rot90 顺时针：(dx',dy')=(-dy,dx)
        return dy, -dx
    return dx, dy


def _check_shifts(files, offsets, sensor_wh, flip, say, on_frame=None):
    """复测每帧相对首帧的画面位移 vs 理想值。返回警告列表。

    理想画面位移 = (-cx, +cy) = (-a/2, -b/2)，相对首帧取差。
    只警告不改归位，测不准也照常合成。"""
    warnings = []
    try:
        base, psize = _embedded_gray_crop(files[0])
    except Exception as e:
        return ["位移复测没做成（首帧内嵌预览读不了：%s），按理想位置合成，"
                "实际位移准不准这次没验" % e]
    base = _blur(base)
    say("位移复测：内嵌预览 %dx%d，中心裁切相位相关+梯度精修，"
        "换算回传感器原像素（只警告，不改归位）" % psize)
    a0, b0 = offsets[0]
    unmeasured = []
    for k in range(1, len(files)):
        if on_frame:
            on_frame(k, len(files) - 1)
        a, b = offsets[k]
        ideal = (-(a - a0) / 2.0, -(b - b0) / 2.0)
        try:
            crop, ps = _embedded_gray_crop(files[k])
            if ps != psize or crop.shape != base.shape:
                raise ValueError("预览尺寸和首帧不一致")
            dx, dy, peak, ok = _measure_pair(base, _blur(crop))
            conv = _preview_to_sensor(dx, dy, psize, sensor_wh, flip) \
                if ok else None
        except Exception:
            conv, peak = None, 0.0
        if conv is None:
            unmeasured.append(k + 1)
            say("  第%d张 测不准（纹理太少/峰太弱 peak %.3f），跳过，"
                "按理想 (%+.2f,%+.2f) 拼" % (k + 1, peak, ideal[0], ideal[1]))
            continue
        dev = (conv[0] - ideal[0], conv[1] - ideal[1])
        mag = math.hypot(*dev)
        say("  第%d张 实测 (%+.2f,%+.2f) 理想 (%+.2f,%+.2f) 偏差 %.2f px"
            " (peak %.3f)" % (k + 1, conv[0], conv[1], ideal[0], ideal[1],
                              mag, peak))
        if mag > 3.0:
            warnings.append(
                "第%d张实测位移 (%.2f,%.2f) 和理想差 %.2f 像素，差得离谱"
                "——多半混进了别的组/标定废片，或周期纹理把复测骗了。"
                "仍按理想表合成，结果大概率发糊重影，先核对这组文件"
                % (k + 1, conv[0], conv[1], mag))
        elif mag > 0.25:
            warnings.append(
                "第%d张位移偏差 %.2f 原像素（实测 %+.2f,%+.2f，理想 "
                "%+.2f,%+.2f），超过 0.25。这帧没落到理想格子上（没标定/"
                "标定漂了/三脚架动过），合成图会糊一截或出伪色；"
                "不自动挪样本，归位仍按理想表"
                % (k + 1, mag, conv[0], conv[1], ideal[0], ideal[1]))
    if unmeasured:
        warnings.append("第 %s 张位移测不准（中心纹理太少或太糊），"
                        "这几帧的实际位置没验过，按理想表合成"
                        % "、".join(str(x) for x in unmeasured))
    return warnings


# ---------------------------------------------------------------- 输出
def _icc():
    try:
        return ImageCms.ImageCmsProfile(
            ImageCms.createProfile("sRGB")).tobytes()
    except Exception:
        return None


def _to_uint(img, dtype, scale, on_progress=None):
    out = np.empty(img.shape, dtype=dtype)
    h = img.shape[0]
    for y in range(0, h, 128):
        out[y:y + 128] = np.rint(
            np.clip(img[y:y + 128].astype(np.float32), 0.0, 1.0)
            * scale).astype(dtype) if scale > 1 else \
            np.rint(img[y:y + 128].astype(np.float32) / 257.0).astype(dtype)
        if on_progress:
            on_progress(min(1.0, (y + 128) / h))
    return out


def _save_tiff(path, u16, icc):
    import tifffile
    kw = dict(photometric="rgb", compression="zlib", predictor=True,
              tile=(256, 256))
    try:
        tifffile.imwrite(path, u16, iccprofile=icc,
                         compressionargs={"level": 3}, **kw)
    except TypeError:      # 老版 tifffile 参数名不一样
        try:
            tifffile.imwrite(path, u16, iccprofile=icc, **kw)
        except TypeError:
            tifffile.imwrite(path, u16, photometric="rgb",
                             compression="zlib")


# ---------------------------------------------------------------- 主入口
def merge_group(group, out_dir=None, progress=None, log=None):
    """合成一组（z6_groups.py 的组 dict），写 16 位 TIFF + JPEG + 日志。

    group     至少要有 count / files / order，frames 缺省 1..count；
              mode=0x88 走旧对角表；不完整组人话拒绝（ValueError）。
    out_dir   输出目录，缺省 = NEF 同目录。文件名 = 首帧 stem +
              "-pixel<张数>"，绝不覆盖原片（和输入同名直接报错）。
    progress  progress(fraction 0..1, text)，按真实完成量报：
              复测逐帧、读帧归位逐帧、插值/颜色/转位深分块。
              TIFF/JPEG 压缩是整块调用，进去前报到该段起点、出来报满，
              不假装知道压缩内部进度。
    log       log(text)，每行日志同时进日志文件。

    返回 {'tif','jpg','width','height','warnings':[...],'log_path'}
    width/height 是转好向的最终尺寸。失败抛异常，日志文件照样写。
    """
    lines = []

    def say(msg=""):
        lines.append(str(msg))
        if log:
            log(str(msg))

    def prog(frac, text):
        if progress:
            progress(max(0.0, min(1.0, float(frac))), text)

    count = group.get("count")
    files = list(group.get("files") or [])
    order = group.get("order") or "shooting"
    frames = group.get("frames")
    problems = list(group.get("problems") or [])

    if count not in COUNTS:
        raise ValueError("张数只认 4/8/16/32，这组是 %r" % (count,))
    if len(files) != count or group.get("complete") is False:
        raise ValueError("这组不完整，合成不了：%s"
                         % ("；".join(problems) or
                            "应有 %d 张，实际 %d 张" % (count, len(files))))
    if frames is not None and sorted(int(f) for f in frames) != \
            list(range(1, count + 1)):
        raise ValueError("编号 %s 不是 1..%d 各一张（缺格或重复），"
                         "合成前先把组弄对" % (list(frames), count))
    offsets = offsets_for(count, order, frames,
                          mode=group.get("mode"))
    diagonal = count == 8 and group.get("mode") == DIAGONAL_MODE

    out_dir = os.path.abspath(out_dir or os.path.dirname(
        os.path.abspath(files[0])))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(files[0]))[0]
    base = os.path.join(out_dir, "%s-pixel%d" % (stem, count))
    tif, jpg, log_path = base + ".tif", base + ".jpg", base + "-log.txt"
    inputs = {os.path.abspath(p) for p in files}
    if inputs & {tif, jpg, log_path}:
        raise ValueError("输出文件名和原片撞了，拒绝覆盖原片：%s" % base)

    warnings = []
    if diagonal:
        warnings.append("旧版 8 张对角半格：2 倍网格一半是实测、一半是"
                        "插值的（四邻方向自适应），不等于 16 张的干净 2 倍")
    elif count == 8:
        warnings.append("8 张是 4 个位置拍两遍平均：同分辨率降噪，"
                        "画面动过的地方会重影，不做运动检测")
    if count == 32:
        warnings.append("32 张是 16 格拍两遍平均：静止场景降噪，画面动过"
                        "的地方（云、水、人）会重影，v1 不做运动检测")

    try:
        say("Z6 像素变化合成：%d 张，%s" % (
            count, "尼康格号序" if order == "nikon-frame" else "拍摄次序"
            + ("（蛇形）" if count == 16 else "")))
        for i, p in enumerate(files):
            say("  第%d张  %s  归位 (a,b)=%s" % (
                i + 1, os.path.basename(p), offsets[i]))

        prog(0.01, "读第 1 张 RAW")
        first = _load_nef(files[0])
        colors, desc = first["colors"], first["color_desc"]
        h, w = colors.shape
        say("传感器可见区 %dx%d，颜色 %s，黑电平 %s，白电平 %d，"
            "相机白平衡 %s，flip=%d"
            % (w, h, desc, first["black"], first["white"],
               [round(v, 3) for v in first["wb"]], first["flip"]))

        # ---- 复测（0.02..0.15），只警告
        warnings += _check_shifts(
            files, offsets, (w, h), first["flip"], say,
            on_frame=lambda k, n: prog(0.02 + 0.13 * (k - 1) / max(n, 1),
                                       "复测位移 %d/%d" % (k, n)))

        # ---- 逐帧读 + 归位（0.15..0.65）
        def frame_iter():
            yield first.pop("bayer")
            for p in files[1:]:
                info = _load_nef(p)
                if info["colors"].shape != colors.shape or \
                        not np.array_equal(info["colors"][:2, :2],
                                           colors[:2, :2]):
                    raise ValueError("%s 尺寸/拜耳排列和第 1 张不一致，"
                                     "不是同一组/同一台机器拍的"
                                     % os.path.basename(p))
                yield info["bayer"]

        img = reconstruct(
            frame_iter(), colors, offsets, count, desc,
            on_frame=lambda k, n: prog(0.15 + 0.50 * k / n,
                                       "读 RAW 归位 %d/%d 张" % (k, n)),
            on_interpolate=lambda f: prog(0.65 + 0.05 * f,
                                          "8 张棋盘缺点插值"))
        del colors
        say("重建完成 %dx%d（%s）" % (img.shape[1], img.shape[0], {
            4: "同分辨率，每点 1红2绿1蓝实测",
            8: ("2 倍网格，一半实测一半插值" if diagonal
                else "同分辨率，每点 2红4绿2蓝两遍平均"),
            16: "2 倍网格，每点 1红2绿1蓝实测，零插值",
            32: "2 倍网格，每点 2红4绿2蓝两遍平均，零插值"}[count]))

        # ---- 颜色（0.70..0.82），分块原地
        wb = first["wb"]
        gains = np.ones(3, dtype=np.float32)
        for idx, ch in enumerate(desc):
            if ch in "RGB" and idx < len(wb) and wb[idx] > 0:
                gains["RGB".index(ch)] = wb[idx]
        gains = (gains / gains[1]).astype(np.float32)
        matrix, msrc = _camera_to_srgb(first["color_matrix"],
                                       first["rgb_xyz"])
        say("白平衡增益 R/G/B = %s；相机色->sRGB 矩阵来源：%s"
            % ([round(float(g), 3) for g in gains], msrc))
        for row in matrix:
            say("  " + " ".join("%+.4f" % v for v in row))
        say("只做标准 sRGB 曲线，不加相机色调曲线/锐化：直出比机内 "
            "JPEG 平淡是故意的，细节都在，修图时自己加")
        _color_convert_inplace(
            img, gains, matrix,
            on_progress=lambda f: prog(0.70 + 0.12 * f, "白平衡+颜色转换"))
        img = _rotate_for_flip(img, first["flip"])
        height, width = img.shape[:2]

        # ---- 16 位 TIFF（0.82..0.93）
        u16 = _to_uint(img, np.uint16, 65535,
                       on_progress=lambda f: prog(0.82 + 0.04 * f,
                                                  "转 16 位"))
        del img
        prog(0.86, "写 16 位 TIFF（zlib，大图稍等）")
        _save_tiff(tif, u16, _icc())
        prog(0.93, "TIFF 写完")

        # ---- JPEG（0.93..1.0）
        u8 = _to_uint(u16, np.uint8, 1,
                      on_progress=lambda f: prog(0.93 + 0.03 * f,
                                                 "转 8 位"))
        del u16
        prog(0.96, "写 JPEG")
        Image.fromarray(u8).save(jpg, quality=93, subsampling=0,
                                 icc_profile=_icc())
        del u8
        prog(1.0, "完成")

        say("")
        say("好了：%dx%d" % (width, height))
        say("  16bit TIFF：%s（%.0f MB，修图用这张）"
            % (tif, os.path.getsize(tif) / 1e6))
        say("  JPEG：%s（%.0f MB）" % (jpg, os.path.getsize(jpg) / 1e6))
        say("  不出 DNG：合成图已是全 RGB，Linear DNG 要自己拼一整套"
            "色彩元数据、各软件认得还不一致；16 位 TIFF 是同一份像素")
        if count in (16, 32):
            say("  预期别吹过头：采样点真 2 倍密，但每样本仍是整像素"
                "面积积分，锐度增益小于字面翻倍，高频端渐进衰减")
        for x in warnings:
            say("警告：" + x)
        return {"tif": tif, "jpg": jpg, "width": int(width),
                "height": int(height), "warnings": warnings,
                "log_path": log_path}
    except Exception as e:
        say("失败：%s" % e)
        raise
    finally:
        try:
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except OSError:
            pass
