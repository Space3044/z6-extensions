#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""z6_pixel_merge 无头测试：只测非界面逻辑（组列表构建/选择校验/
警告归拢/参数归一）和 run.bat 的引号坑，不开窗口、不碰真合成核心
（merge_fn 注入假的）。界面本身长什么样、按钮点不点得动，这里
证明不了，得在 Windows 上真开一次。
跑：python test_gui_logic.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import z6_pixel_merge as gui   # 无显示也能 import：窗口只在 main() 里建

ok = []


def check(name, cond):
    assert cond, name
    ok.append(name)


def group(name="DSC_2401–DSC_2404 · 标记 4 张", count=4, n=None,
          complete=True, problems=(), source="marked", mode=1,
          status=None, start=2401):
    n = count if n is None else n
    return {
        "source": source,
        "order": "nikon-frame" if source == "marked" else "shooting",
        "group": 1002 if source == "marked" else None,
        "mode": mode if source == "marked" else None,
        "count": count,
        "files": [os.path.join("x", "DSC_%04d.NEF" % (start + i))
                  for i in range(n)],
        "frames": list(range(1, n + 1)), "markers": [],
        "complete": complete, "missing": [], "duplicates": {},
        "problems": list(problems), "name": name,
        "status": status or ("完整" if complete else "不完整"),
    }


scatter = [os.path.join("x", "DSC_%04d.NEF" % (5001 + i)) for i in range(10)]
bad = [{"path": os.path.join("x", "DSC_9999.NEF"),
        "error": "不是 TIFF/NEF（文件头对不上）"}]

# ---- 1. 组列表：标记在前、未标记居中、坏文件垫底，状态/详情齐全
scan = {"marked": [group()], "unmarked": scatter, "bad": bad}
rows = gui.build_rows(scan, count=4, offset=0)
check("行序 标记/未标记x3/坏文件",
      [r["kind"] for r in rows] == ["group"] * 4 + ["bad"]
      and rows[0]["group"]["source"] == "marked"
      and all(r["group"]["source"] == "unmarked" for r in rows[1:4]))
check("完整组可合成", rows[0]["can_merge"] and rows[1]["can_merge"]
      and rows[0]["status"] == "完整" and rows[0]["count_text"] == "4 张")
check("尾巴2张不可合成并说明", not rows[3]["can_merge"]
      and "不够 4 张" in rows[3]["detail"] and rows[3]["status"] == "只剩 2 张")
check("坏文件单列带原因不崩", not rows[4]["can_merge"]
      and rows[4]["label"] == "DSC_9999.NEF" and rows[4]["status"] == "坏文件"
      and "文件头对不上" in rows[4]["detail"]
      and "其余照片不受影响" in rows[4]["detail"])
check("详情含文件名单和张数说明", "DSC_2401.NEF" in rows[0]["detail"]
      and "摩尔纹" in rows[0]["detail"])
check("未标记详情提醒错位", "跳过开头" in rows[1]["detail"])
check("空扫描空列表", gui.build_rows({"marked": [], "unmarked": [],
                                      "bad": []}) == []
      and gui.build_rows(None) == [])
for c in (4, 8, 16, 32):
    r = gui.build_rows({"marked": [], "unmarked": scatter * 4, "bad": []},
                       count=c)
    assert r and all(x["group"]["count"] == c for x in r), c
check("4/8/16/32 都能切", True)
try:
    gui.build_rows(scan, count=5)
    raise AssertionError("5 张没拒")
except ValueError:
    check("怪张数拒", True)

# ---- 2. 偏移微调
rows = gui.build_rows(scan, count=4, offset=2)
check("offset 跳过开头2张", os.path.basename(rows[1]["group"]["files"][0])
      == "DSC_5003.NEF" and len(rows) == 1 + 2 + 1)
check("offset 夹取", gui.clamp_offset(-3, 10) == 0
      and gui.clamp_offset(99, 10) == 10 and gui.clamp_offset("abc", 10) == 0
      and gui.clamp_offset(None, 10) == 0 and gui.clamp_offset("3", 10) == 3)
check("offset 超界不崩只剩标记+坏",
      [r["kind"] for r in gui.build_rows(scan, 4, offset=999)]
      == ["group", "bad"])

# ---- 3. 选择校验
check("没选", gui.validate_selection(None)[0] is False)
check("坏文件行拦", gui.validate_selection(rows[-1])[0] is False)
miss = group(complete=False, n=3, status="缺第 3 格",
             problems=["缺第 3 格（共 4 张，只有 3 张）"])
can, why = gui.validate_group(miss)
check("缺格拦并说清", not can and "缺第 3 格" in why)
nikon8 = group(name="DSC_3001–DSC_3008 · 标记 8 张", count=8, mode=2,
               start=3001)
check("尼康两遍8可合成", gui.validate_group(nikon8) == (True, ""))
r = gui.build_rows({"marked": [nikon8], "unmarked": [], "bad": []})[0]
check("尼康8详情说降噪不说插值", r["can_merge"]
      and "降噪" in r["detail"] and "插值" not in r["detail"])
diag8 = group(name="DSC_4001–DSC_4008 · 标记 8 张", count=8,
              mode=0x88, start=4001)
diag8["order"] = "shooting"     # 机内 0x88：frame 就是快门序
check("Z6机内对角8标记组可合成", gui.validate_group(diag8) == (True, "")
      and gui.build_rows({"marked": [diag8], "unmarked": [],
                          "bad": []})[0]["can_merge"])
check("Z6未标记8可合成",
      gui.build_rows({"marked": [], "unmarked": scatter[:8], "bad": []},
                     count=8)[0]["can_merge"])
weird = group(count=4, n=5)                     # complete 却张数对不上
check("张数对不上拦", gui.validate_group(weird)[0] is False)
check("正常组放行", gui.validate_group(group()) == (True, ""))
check("默认选第一组能合成的",
      gui.first_mergeable(gui.build_rows(
          {"marked": [miss], "unmarked": scatter[:4], "bad": bad})) == 1
      and gui.first_mergeable([]) is None
      and gui.first_mergeable(gui.build_rows(
          {"marked": [], "unmarked": [], "bad": bad})) == 0)

# ---- 4. 总结一行
check("空文件夹总结", "没有 NEF" in gui.summary_text(
    "D:/照片", {"marked": [], "unmarked": [], "bad": []}))
s = gui.summary_text("D:/照片", scan, count=4, offset=2)
check("混合总结", "标记组 1 组" in s and "未标记 10 张" in s
      and "跳过开头 2 张" in s and "坏文件 1 个" in s)

# ---- 5. 警告归拢：漂移原样、旧对角插值不漏不重
g8 = gui.build_rows({"marked": [], "unmarked": scatter[:8], "bad": []},
                    count=8)[0]["group"]
check("四格8不加插值警告", gui.collect_warnings(
    g8, {"warnings": ["第 3 张漂移 0.4 像素"]}) == ["第 3 张漂移 0.4 像素"])
w = gui.collect_warnings(diag8, {"warnings": ["第 3 张漂移 0.4 像素"]})
check("对角8补插值警告", len(w) == 2 and "漂移" in w[0] and "插值" in w[1])
w = gui.collect_warnings(diag8, {"warnings": ["一半插值，核心已说"]})
check("核心说了插值不重复", w == ["一半插值，核心已说"])
check("16张不加插值", gui.collect_warnings(group(count=16, mode=3),
                                            {"warnings": []}) == [])
check("结果没warnings字段不崩", gui.collect_warnings(group(), {}) == [])

# ---- 6. run_merge：假核心，进度/日志透传，校验在调核心之前
calls, seen = [], []


def fake_merge(g, out_dir=None, progress=None, log=None):
    calls.append((g, out_dir))
    progress(0.5, "读 NEF 4/8")
    log("核心日志一行")
    progress(1.0, "写 TIFF")
    return {"tif": os.path.join("x", "out", "DSC_5001_8张.tif"),
            "jpg": os.path.join("x", "out", "DSC_5001_8张.jpg"),
            "width": 11000, "height": 7300,
            "warnings": ["第 3 张漂移 0.4 像素"],
            "log_path": os.path.join("x", "out", "DSC_5001_8张.log")}


result = gui.run_merge(g8, merge_fn=fake_merge,
                       progress=lambda f, t="": seen.append(("p", f, t)),
                       log=lambda t: seen.append(("l", t)))
check("假核心被调一次/out_dir默认None", len(calls) == 1
      and calls[0][0] is g8 and calls[0][1] is None)
check("进度日志透传", seen == [("p", 0.5, "读 NEF 4/8"), ("l", "核心日志一行"),
                                ("p", 1.0, "写 TIFF")])
check("警告只剩漂移", len(result["warnings"]) == 1)
try:
    gui.run_merge(miss, merge_fn=fake_merge)
    raise AssertionError("不完整组进了核心")
except ValueError:
    check("不完整组根本不调核心", len(calls) == 1)


def boom(g, out_dir=None, progress=None, log=None):
    raise RuntimeError("RAW 解码失败")


try:
    gui.run_merge(group(), merge_fn=boom)
    raise AssertionError("核心错误被吞了")
except RuntimeError:
    check("核心错误原样抛给界面显示", True)

lines = gui.format_result_lines(g8, result)
check("结果日志含尺寸和三件套", any("11000 × 7300" in x for x in lines)
      and any(x.endswith(".tif") for x in lines)
      and any(x.endswith(".jpg") for x in lines)
      and any(x.endswith(".log") for x in lines))
check("结果缺字段不崩", gui.format_result_lines(g8, {}) != []
      and gui.output_folder_of({}) is None)
check("输出文件夹=TIFF所在目录",
      gui.output_folder_of(result)
      == os.path.dirname(os.path.abspath(result["tif"])))

# ---- 7. 命令行文件夹归一（拖到 bat 上的各种形状）
tmp = tempfile.mkdtemp()
folder = os.path.join(tmp, "照片 文件夹")
os.makedirs(folder)
one = os.path.join(folder, "DSC_0001.NEF")
open(one, "wb").close()
check("无参数", gui.initial_folder([]) is None
      and gui.initial_folder(["", "  "]) is None)
check("中文+空格文件夹", gui.initial_folder([folder]) == folder)
check("拖单个文件取所在文件夹", gui.initial_folder([one]) == folder)
check("引号残渣", gui.initial_folder(['"%s"' % folder]) == folder
      and gui.initial_folder([folder + '"']) == folder)
check("尾部 /. （盘根补点同理）",
      gui.initial_folder([os.path.join(folder, ".")]) == folder)
gone = os.path.join(tmp, "不存在")
check("不存在也返回让扫描报错", gui.initial_folder([gone]) == gone)

# ---- 8. run.bat 静态检查：CRLF、引号坑、首次装库
here = os.path.dirname(os.path.abspath(__file__))
bat = open(os.path.join(here, "run.bat"), "rb").read()
# 只看真执行的行：rem 注释里故意写了反面例子 "%~dp0"
text = "\n".join(x for x in bat.decode("ascii").splitlines()
                 if not x.lower().startswith("rem"))
check("bat CRLF 无裸LF（goto 标签才认）",
      bat.count(b"\n") == bat.count(b"\r\n") > 0)
check("bat 脚本路径带文件名不用裸 %~dp0",
      '"%~dp0z6_pixel_merge.py"' in text and '"%~dp0"' not in text)
check("bat 剥尾反斜杠/盘根补点",
      'set "TARGET=%TARGET:~0,-1%"' in text
      and 'set "TARGET=%TARGET%."' in text and "%~1" in text)
check("bat 不用延迟展开（! 在文件夹名里不丢）",
      "EnableDelayedExpansion" not in text and "!TARGET" not in text)
check("bat 首次装四库且先验后装",
      "pip install rawpy numpy pillow tifffile" in text
      and text.index("import rawpy,numpy,PIL,tifffile")
      < text.index("pip install"))
check("bat 无参数也能开窗口", ":noarg" in text)

# ---- 9. 界面静态护栏（真窗口行为得在 Windows 验，这里只防回退）
src = open(os.path.join(here, "z6_pixel_merge.py"), encoding="utf-8").read()
check("合成在线程里+队列回主线程", "threading.Thread" in src
      and "queue.Queue" in src and "after(100" in src)
check("忙时拦重复点", "if self.busy:" in src and "_set_busy(True)" in src)
check("核心延迟import", "from z6_core import merge_group" in src
      and "\nfrom z6_core" not in src)
check("不依赖tkinterdnd2", "tkinterdnd2" not in src.replace(
    "也不依赖\ntkinterdnd2", "").replace("tkinterdnd2；", ""))
check("诚实文案在", "别指望字面翻倍" in gui.COUNT_NOTES[16]
      and "降噪" in gui.COUNT_NOTES[8] and "降噪" in gui.COUNT_NOTES[32])

print("全部 %d 项 PASS：" % len(ok))
for x in ok:
    print("  ok", x)
