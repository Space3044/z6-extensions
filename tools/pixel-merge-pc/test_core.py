#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""z6_core 合成数学测试：已知真值的合成场景，逐档验。

没有真 NEF（这台机器上没有，也没装 rawpy/tifffile），所以这里验的是
位置表/符号/裁切/归位/插值/复测数学本身：先造一张 2 倍网格上的
真值场景，按每帧的 (a,b) 和拜耳颜色抽出传感器帧，再让核心拼回去
和真值比。真机那头（LibRaw 读 Z6、颜色链、TIFF 写出）要等用户在
Windows 上拿真 NEF 跑——颜色链沿用已真机验证的 4 张工具，但这份
测试不冒充真机证据。

跑法：python test_core.py    全过打印 PASS，有一项不过直接断言失败。
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z6_core as core

W, H = 41, 30          # 奇数宽故意：边缘/奇偶别只在偶数尺寸上碰巧对
DESC = "RGBG"
# RGGB 颜色图（索引按 DESC：0=R 1=G 2=B 3=G）
COLORS = np.zeros((H, W), dtype=np.uint8)
COLORS[0::2, 0::2], COLORS[0::2, 1::2] = 0, 1
COLORS[1::2, 0::2], COLORS[1::2, 1::2] = 3, 2
CHAN = np.array([0, 1, 2, 1])

# 真值场景覆盖所有样本可能落的 U,V，还留余量给「符号翻了」的坏帧抽样
U_MIN, U_MAX = -4, 2 * W + 4
V_MIN, V_MAX = -6, 2 * H + 4


def random_scene(seed=7):
    rng = np.random.default_rng(seed)
    return rng.random((V_MAX - V_MIN + 1, U_MAX - U_MIN + 1, 3),
                      dtype=np.float32)


def smooth_scene():
    u = np.arange(U_MIN, U_MAX + 1, dtype=np.float64)[None, :]
    v = np.arange(V_MIN, V_MAX + 1, dtype=np.float64)[:, None]
    s = np.empty((len(v), u.shape[1], 3))
    s[..., 0] = 0.5 + 0.3 * np.sin(u / 9.0) * np.cos(v / 11.0) + u / 400.0
    s[..., 1] = 0.5 + 0.3 * np.sin((u + v) / 13.0)
    s[..., 2] = 0.5 + 0.25 * np.cos(u / 7.0 - v / 15.0)
    return s.astype(np.float32)


def make_frames(scene, offsets, add=None):
    """按 PATTERNS 的定义抽帧：帧像素 (i,j) 拍到场景 U=2i+a, V=2j+b，
    颜色取传感器固定颜色图。add[k] 给第 k 帧加常数（测 32 两遍平均）。"""
    frames = []
    ii, jj = np.arange(W), np.arange(H)
    chan = CHAN[COLORS]
    for k, (a, b) in enumerate(offsets):
        us = 2 * ii + a - U_MIN
        vs = 2 * jj + b - V_MIN
        patch = scene[np.ix_(vs, us)]                    # HxWx3
        f = np.take_along_axis(patch, chan[..., None], 2)[..., 0].copy()
        if add is not None:
            f += np.float32(add[k])
        frames.append(f.astype(np.float32))
    return frames


def truth(scene, count, diagonal=False):
    """该档输出矩形对应的真值（PATTERNS §5.3/§6.2；4 与四格
    两遍 8 只取偶偶点，对角 8 是剥圈后的 2 倍矩形）。"""
    if count == 4 or (count == 8 and not diagonal):
        us = np.arange(2, 2 * W - 1, 2)
        vs = np.arange(0, 2 * H - 3, 2)
    elif count == 8:
        us = np.arange(3, 2 * W - 1)
        vs = np.arange(0, 2 * H - 4)
    else:
        us = np.arange(2, 2 * W)
        vs = np.arange(-1, 2 * H - 3)
    return scene[np.ix_(vs - V_MIN, us - U_MIN)], us, vs


def check(name, cond, detail=""):
    assert cond, "%s 失败 %s" % (name, detail)
    print("  ok  %-46s %s" % (name, detail))


def main():
    global COLORS
    scene = random_scene()

    print("位置表抽查（对 PATTERNS 表）")
    check("4 拍摄序", core.offsets_for(4, "shooting")
          == [(0, 0), (2, 0), (2, -2), (0, -2)])
    check("8 四格两遍", core.offsets_for(8, "shooting")
          == [(0, 0), (2, 0), (2, -2), (0, -2)] * 2
          == core.offsets_for(8, "nikon-frame"))
    check("旧对角 0x88 帧5-8",
          core.offsets_for(8, "shooting", mode=0x88)[4:]
          == [(1, -1), (3, -1), (3, -3), (1, -3)])
    check("16 蛇形帧5-8 往回走", core.offsets_for(16, "shooting")[4:8]
          == [(3, -1), (2, -1), (1, -1), (0, -1)])
    check("16 格号序 != 蛇形",
          core.offsets_for(16, "nikon-frame")
          != core.offsets_for(16, "shooting"))
    check("32 格号=快门、两遍相同",
          core.offsets_for(32, "nikon-frame")
          == core.offsets_for(32, "shooting")
          and core.offsets_for(32, "shooting")[:16]
          == core.offsets_for(32, "shooting")[16:])
    check("frames 子集按编号取",
          core.offsets_for(16, "nikon-frame", [13, 1]) == [(0, -1), (0, 0)])
    check("尼康 8 frame5-8 = 格1-4",
          core.offsets_for(8, "nikon-frame", [5, 6, 7, 8])
          == [(0, 0), (2, 0), (2, -2), (0, -2)])

    print("随机场景（最狠：插值/错位一格都藏不住）")
    expect_size = {4: (W - 1, H - 1), 8: (W - 1, H - 1),
                   16: (2 * W - 2, 2 * H - 2), 32: (2 * W - 2, 2 * H - 2)}
    for count in (4, 8, 16, 32):
        offs = core.offsets_for(count, "shooting")
        out = core.reconstruct(iter(make_frames(scene, offs)), COLORS,
                               offs, count, DESC)
        want, _, _ = truth(scene, count)
        err = float(np.abs(out - want).max())
        check("%d 张尺寸" % count,
              (out.shape[1], out.shape[0]) == expect_size[count],
              "%dx%d" % (out.shape[1], out.shape[0]))
        check("%d 张重建误差 0" % count, err == 0.0, "max|err|=%.3g" % err)

    # 32 两遍平均：第二遍整体 +0.2，出来应正好真值 +0.1（三通道都是：
    # 红蓝 1+1、绿 2+2）
    offs = core.offsets_for(32, "shooting")
    out = core.reconstruct(
        iter(make_frames(scene, offs, add=[0] * 16 + [0.2] * 16)),
        COLORS, offs, 32, DESC)
    want, _, _ = truth(scene, 32)
    err = float(np.abs(out - (want + np.float32(0.1))).max())
    check("32 两遍真平均（第二遍+0.2 -> +0.1）", err < 1e-6,
          "max|err|=%.3g" % err)

    # 四格 8 两遍平均：第二遍 +0.2 -> 真值 +0.1
    offs = core.offsets_for(8, "nikon-frame")
    out = core.reconstruct(
        iter(make_frames(scene, offs, add=[0] * 4 + [0.2] * 4)),
        COLORS, offs, 8, DESC)
    want, _, _ = truth(scene, 8)
    err = float(np.abs(out - (want + np.float32(0.1))).max())
    check("8 四格两遍真平均", err < 1e-6, "max|err|=%.3g" % err)

    # 旧对角 8：实测点必须分毫不差，缺点在随机场景上必然错
    offs = core.offsets_for(8, "shooting", mode=0x88)
    out = core.reconstruct(iter(make_frames(scene, offs)), COLORS,
                           offs, 8, DESC)
    want, us, vs = truth(scene, 8, diagonal=True)
    measured = (us[None, :] % 2) == (vs[:, None] % 2)
    check("对角 8 尺寸 (2W-4)x(2H-4)",
          (out.shape[1], out.shape[0]) == (2 * W - 4, 2 * H - 4),
          "%dx%d" % (out.shape[1], out.shape[0]))
    check("8 张实测点恰好一半",
          abs(measured.mean() - 0.5) < 0.02, "%.3f" % measured.mean())
    err = float(np.abs(out - want)[measured].max())
    check("8 张实测点误差 0", err == 0.0, "max|err|=%.3g" % err)

    print("8 张插值质量")
    sm = smooth_scene()
    out = core.reconstruct(iter(make_frames(sm, offs)), COLORS,
                           offs, 8, DESC)
    want, us, vs = truth(sm, 8, diagonal=True)
    measured = (us[None, :] % 2) == (vs[:, None] % 2)
    e = np.abs(out - want)
    check("平滑场景实测点误差 0", float(e[measured].max()) == 0.0)
    check("平滑场景插值点小误差", float(e[~measured].max()) < 0.01,
          "max=%.4f mean=%.5f" % (e[~measured].max(), e[~measured].mean()))

    # 方向自适应 vs 四邻平均：只随 U 变的竖条纹，上下邻点和缺点同值、
    # 左右差一大截——自适应应明显赢恒 1/2 权重
    u = np.arange(U_MIN, U_MAX + 1, dtype=np.float64)
    stripes = np.tile((0.5 + 0.4 * np.sin(u / 2.5))[None, :, None],
                      (V_MAX - V_MIN + 1, 1, 3)).astype(np.float32)
    out = core.reconstruct(iter(make_frames(stripes, offs)), COLORS,
                           offs, 8, DESC)
    want, us, vs = truth(stripes, 8, diagonal=True)
    measured = (us[None, :] % 2) == (vs[:, None] % 2)
    adaptive = float(np.abs(out - want)[~measured].mean())
    # 四邻平均的缺点误差解析算：竖条纹里上=下=真值，误差=|(L+R)/2-真值|/2
    f = lambda uu: 0.5 + 0.4 * np.sin(np.asarray(uu, float) / 2.5)
    miss_u = us[None, :].repeat(len(vs), 0)[~measured]
    plain = float(np.abs((f(miss_u - 1) + f(miss_u + 1)) / 2
                         - f(miss_u)).mean() / 2)
    check("竖条纹方向自适应赢四邻平均", adaptive < 0.65 * plain,
          "自适应 %.4f vs 四邻 %.4f" % (adaptive, plain))

    print("顺序与符号（错了必须看得出来）")
    # 标记 16 格号序 = 拍摄蛇形序，同一组帧换个排法结果分毫不差
    snake = core.offsets_for(16, "shooting")
    frames_shot = make_frames(scene, snake)
    shot_to_frame = [1, 5, 2, 6, 10, 14, 9, 13, 4, 8, 3, 7, 11, 15, 12, 16]
    frames_grid = [frames_shot[shot_to_frame.index(g)] for g in range(1, 17)]
    a = core.reconstruct(iter(frames_shot), COLORS, snake, 16, DESC)
    b = core.reconstruct(iter(frames_grid), COLORS,
                         core.offsets_for(16, "nikon-frame"), 16, DESC)
    check("16 格号序 = 蛇形序结果一致", np.array_equal(a, b))
    # 拿蛇形表套格号序的帧（最容易犯的错）必须糊得明显
    c = core.reconstruct(iter(frames_grid), COLORS, snake, 16, DESC)
    check("16 次序套错误差大", float(np.abs(c - a).mean()) > 0.1,
          "mean|err|=%.3f" % np.abs(c - a).mean())

    # 符号翻了：帧按翻了的符号抽（y 样本落下边 / x 落左边），核心按
    # 正确表拼——误差必须大，证明测试真能抓住符号错
    for name, bad in (("y 符号翻了 (b 取正)", [(x, -y) for x, y in snake]),
                      ("x 符号翻了 (a 取负)", [(-x, y) for x, y in snake])):
        out = core.reconstruct(iter(make_frames(scene, bad)), COLORS,
                               snake, 16, DESC)
        check(name + "误差大", float(np.abs(out - a).mean()) > 0.1,
              "mean|err|=%.3f" % np.abs(out - a).mean())

    # 换一种拜耳相位（BGGR）照样精确：颜色取颜色图，不猜 RGGB
    saved = COLORS
    COLORS = np.zeros((H, W), dtype=np.uint8)
    COLORS[0::2, 0::2], COLORS[0::2, 1::2] = 2, 3
    COLORS[1::2, 0::2], COLORS[1::2, 1::2] = 1, 0
    out = core.reconstruct(iter(make_frames(scene, snake)), COLORS,
                           snake, 16, DESC)
    check("BGGR 相位 16 张误差 0", float(np.abs(out - a).max()) == 0.0)
    COLORS = saved

    print("位移复测数学")
    rng = np.random.default_rng(3)
    base = core._blur(rng.random((512, 512)) * 255, passes=3)

    def fft_shift(img, dx, dy):
        fy = np.fft.fftfreq(img.shape[0])[:, None]
        fx = np.fft.fftfreq(img.shape[1])[None, :]
        return np.fft.ifft2(np.fft.fft2(img)
                            * np.exp(-2j * np.pi * (fx * dx + fy * dy))).real

    for dx, dy in ((-0.5, 0.0), (-1.5, 0.5), (0.0, 1.5), (-1.0, 1.0),
                   (-0.5, 0.5)):
        mx, my, peak, ok = core._measure_pair(
            core._blur(base), core._blur(fft_shift(base, dx, dy)))
        check("复测 (%+.1f,%+.1f)" % (dx, dy),
              ok and abs(mx - dx) < 0.05 and abs(my - dy) < 0.05,
              "测得 (%+.3f,%+.3f) peak %.3f" % (mx, my, peak))
    _, _, _, ok = core._measure_pair(np.full((256, 256), 128.0),
                                     np.full((256, 256), 128.0))
    check("纯色画面明说测不准", not ok)
    # 预览比例+旋转换算：竖拍 flip=6，预览里画面往下挪 1 预览像素
    conv = core._preview_to_sensor(0.0, 1.0, (4024, 6048), (6064, 4040), 6)
    check("竖拍预览位移换算回传感器",
          conv is not None and abs(conv[0] - 6064 / 6048) < 1e-9
          and conv[1] == 0.0, str(conv))
    check("预览方向和 flip 对不上 -> None",
          core._preview_to_sensor(1, 0, (6048, 4024), (6064, 4040), 6)
          is None)

    print("merge_group 把关（不碰真文件就该拒的）")
    for name, group, needle in (
            ("缺格组", {"count": 16, "order": "nikon-frame",
                        "files": ["x.NEF"] * 15, "complete": False,
                        "problems": ["缺第 7 格"]}, "缺第 7 格"),
            ("张数不对", {"count": 12, "files": ["x.NEF"] * 12}, "4/8/16/32")):
        try:
            core.merge_group(group)
            raise AssertionError(name + " 没被拒绝")
        except ValueError as e:
            check(name + "拒绝", needle in str(e), str(e)[:40])

    print("\nPASS 全部通过（合成场景；无真 NEF，真机链路未验）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
