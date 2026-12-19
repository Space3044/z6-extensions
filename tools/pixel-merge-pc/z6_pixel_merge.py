#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Z6 像素变化电脑合成 —— Windows 中文界面（tkinter，零额外界面依赖）。

用法：
  * 把装 NEF 的文件夹拖到 run.bat 上（文件夹路径经命令行参数进来）；
  * 或双击 run.bat，窗口里点「选文件夹」。
tkinter 原生不支持把文件拖进窗口，所以不做窗口内拖放、也不依赖
tkinterdnd2；拖到 bat 上就是拖放入口。

分工：分组识别在 z6_groups.py，合成核心在 z6_core.py
（merge_group(group, out_dir=None, progress=None, log=None)），
本文件只管界面 + 一层可无头测试的纯逻辑（组列表构建/选择校验/
警告归拢，见 test_gui_logic.py）。z6_core 延迟到点「合成」时才
import：核心或它的依赖出问题时窗口照样能开，错误写进日志区，
不至于双击没反应。

合成跑在后台线程里，进度/日志经队列回主线程刷新；合成期间
扫描、选文件夹、张数、偏移、合成按钮全部禁用，不能重复点、
也不能合成到一半把列表换掉。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from z6_groups import scan_folder, unmarked_groups  # noqa: E402

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except Exception:          # 没 tkinter 的环境也能 import 纯逻辑跑测试
    tk = None

COUNT_OPTIONS = (4, 8, 16, 32)

# 各张数出什么（诚实版，出处 PATTERNS.md §0/§5.4/§6.2，别吹翻倍）
COUNT_NOTES = {
    4: "4 张：和单张一样大，但每个像素都有真测的红绿蓝，颜色干净、"
       "没摩尔纹。赢的是颜色，不是像素数。",
    8: "8 张：出 2 倍尺寸，但只有一半的点是真拍到的，另一半是按邻居"
       "插值补的。比 4 张细节多一截（横竖线条受益最大），不等于 16 张。",
    16: "16 张：2 倍尺寸，每个点都是真拍到的全彩色，零插值。采样是真"
        "2 倍密，但像素本身没变小、镜头也有上限，实际锐度别指望字面翻倍。",
    32: "32 张：16 个位置拍两遍平均，尺寸和 16 张一样，好处是降噪。"
        "场景里有东西在动的话，两遍平均会出重影。",
}

EIGHT_INTERPOLATION_WARNING = (
    "8 张对角：2 倍网格里一半是真拍到的点、一半是插值补的，"
    "细节介于 4 张和 16 张之间，不等于 16 张的真 2 倍采样。")


# ================================================================ 纯逻辑
# 下面这些函数不碰界面，test_gui_logic.py 无头直接测。

def clamp_offset(offset, n_unmarked):
    """「跳过开头几张」夹到 0..散片数；填了怪东西当 0。"""
    try:
        offset = int(offset)
    except (TypeError, ValueError):
        return 0
    return max(0, min(offset, max(0, n_unmarked)))


def is_nikon_eight(group):
    """标记模式 2 = 尼康 8 张（4 个位置拍两遍），不是 Z6 对角半格 8 张。"""
    return group.get("source") == "marked" and group.get("mode") == 2


def validate_group(group):
    """这组能不能合成。返回 (能不能, 不能的话一句人话原因)。

    不完整（缺格/重复格/尾巴不够张）一律拦：硬拼只会出伪色糊图，
    还不如说清缺什么。尼康两遍式 8 张也拦——Z6 的对角半格 8 张
    机内标的是自有模式 0x88，带尼康 8 标记（模式 2）的组按对角
    位置拼必然是错的。
    """
    if not group:
        return False, "先在列表里选一组。"
    if is_nikon_eight(group):
        return False, ("这组带的是尼康 8 张标记（4 个位置拍两遍降噪），"
                       "不是 Z6 的对角半格 8 张，按对角位置拼会拼错，"
                       "所以不合成。Z6 机内标的对角 8 张是自有模式，"
                       "列表里直接能选；旧的没标记片在「未标记」"
                       "那边选 8 张切组。")
    if not group.get("complete"):
        problems = group.get("problems") or [group.get("status") or "不完整"]
        return False, "这组不完整，不能合成：" + "；".join(problems)
    if len(group.get("files") or []) != group.get("count"):
        return False, ("这组标的是 %s 张，实际文件 %d 张，对不上，不合成。"
                       % (group.get("count"), len(group.get("files") or [])))
    return True, ""


def pre_merge_notes(group):
    """合成前就该让人知道的事（显示在详情区，不弹窗打扰）。"""
    notes = []
    if group.get("count") in COUNT_NOTES:
        notes.append(COUNT_NOTES[group["count"]])
    if group.get("source") == "unmarked":
        notes.append("未标记组是按文件名顺序切的：前面要是混了普通照片或"
                     "标定废片，整组会错位。用「跳过开头」调，或先把废片挪走。")
    return notes


def build_rows(scan, count=4, offset=0):
    """扫描结果 + 用户选的未标记张数/偏移 -> 列表行。

    顺序：标记组、未标记组、坏文件（坏文件永远单列在最后，不混进
    散片切组，也不让整个文件夹崩掉）。每行：
      kind      "group" / "bad"
      group     组 dict（坏文件行是 None）
      label     列表第一列
      count_text 张数列
      status    状态列
      can_merge 能不能点合成
      problems  人话问题列表
      detail    选中时详情区显示的全文
    """
    if count not in COUNT_OPTIONS:
        raise ValueError("未标记每组张数只能是 4/8/16/32，收到 %r" % (count,))
    scan = scan or {}
    unmarked = scan.get("unmarked") or []
    offset = clamp_offset(offset, len(unmarked))
    groups = list(scan.get("marked") or [])
    if unmarked:
        groups += unmarked_groups(unmarked, count, offset=offset)

    rows = []
    for g in groups:
        can, why = validate_group(g)
        problems = list(g.get("problems") or [])
        lines = ["%s　|　%s" % (g.get("name", "?"), g.get("status", ""))]
        lines += ["⚠ " + p for p in problems]
        if not can and why and not problems:
            lines.append("⚠ " + why)
        elif is_nikon_eight(g):
            lines.append("⚠ " + why)
        lines += pre_merge_notes(g)
        names = [os.path.basename(p) for p in g.get("files") or []]
        if names:
            lines.append("文件（%d 张）：%s" % (len(names), "、".join(names)))
        rows.append({
            "kind": "group", "group": g, "label": g.get("name", "?"),
            "count_text": "%d 张" % g.get("count", 0),
            "status": g.get("status", ""), "can_merge": can,
            "why_not": why, "problems": problems,
            "detail": "\n".join(lines),
        })
    for b in scan.get("bad") or []:
        name = os.path.basename(b.get("path", "?"))
        error = b.get("error") or "读不了"
        rows.append({
            "kind": "bad", "group": None, "label": name,
            "count_text": "—", "status": "坏文件", "can_merge": False,
            "why_not": "这是坏文件，不能合成：%s" % error,
            "problems": [error],
            "detail": ("%s　|　坏文件\n⚠ %s\n这张不会进任何组，"
                       "其余照片不受影响。常见原因：没拷全、卡读错、"
                       "或者根本不是 NEF。" % (name, error)),
        })
    return rows


def validate_selection(row):
    """列表里选中的行能不能合成。返回 (能不能, 原因)。"""
    if row is None:
        return False, "先在列表里选一组。"
    if row.get("kind") != "group":
        return False, row.get("why_not") or "这一行不是可合成的组。"
    return validate_group(row.get("group"))


def first_mergeable(rows):
    """默认选中第一组能合成的；一组都不能就选第一行；空列表 None。"""
    for i, r in enumerate(rows):
        if r.get("can_merge"):
            return i
    return 0 if rows else None


def summary_text(folder, scan, count=4, offset=0):
    """扫描完一行总结，写进日志/状态。"""
    scan = scan or {}
    marked = scan.get("marked") or []
    unmarked = scan.get("unmarked") or []
    bad = scan.get("bad") or []
    if not marked and not unmarked and not bad:
        return "%s 里没有 NEF。换个文件夹，或者确认照片拷过来了。" % folder
    bits = []
    if marked:
        bits.append("标记组 %d 组" % len(marked))
    if unmarked:
        offset = clamp_offset(offset, len(unmarked))
        n = len(unmarked_groups(unmarked, count, offset=offset))
        bits.append("未标记 %d 张（按每组 %d 张%s切成 %d 组）"
                    % (len(unmarked), count,
                       "、跳过开头 %d 张" % offset if offset else "", n))
    if bad:
        bits.append("坏文件 %d 个（单列在列表最后）" % len(bad))
    return "%s：%s。" % (folder, "，".join(bits))


def collect_warnings(group, result):
    """核心回的警告 + 界面保证不漏的。8 张一半插值这句核心说了就不
    重复，没说界面补上——不能让用户以为 8 张是真 2 倍。"""
    warnings = [str(w) for w in ((result or {}).get("warnings") or []) if w]
    if (group or {}).get("count") == 8 and \
            not any("插值" in w for w in warnings):
        warnings.append(EIGHT_INTERPOLATION_WARNING)
    return warnings


def format_result_lines(group, result):
    """合成成功后写进日志的几行：出了什么、多大、在哪。"""
    result = result or {}
    lines = ["合成完成：%s" % (group or {}).get("name", "")]
    w, h = result.get("width"), result.get("height")
    if w and h:
        lines.append("尺寸：%d × %d（约 %.1f 百万像素）"
                     % (w, h, w * h / 1e6))
    for key, label in (("tif", "TIFF（修图用这个）"), ("jpg", "JPG（预览）"),
                       ("log_path", "合成日志")):
        if result.get(key):
            lines.append("%s：%s" % (label, result[key]))
    return lines


def output_folder_of(result):
    """输出文件夹 = TIFF 所在目录（核心决定放哪，界面不猜路径）。"""
    for key in ("tif", "jpg", "log_path"):
        p = (result or {}).get(key)
        if p:
            return os.path.dirname(os.path.abspath(p))
    return None


def initial_folder(argv):
    """命令行第一个参数 -> 要打开的文件夹，没有就 None。

    拖到 bat 上的路径可能带引号残渣（尾反斜杠把收尾引号转义了）、
    可能是单个文件、可能是「D:\\.」（bat 给盘根补的点），都在这
    归一。路径不存在也原样返回归一结果，让扫描去报错说清，
    别悄悄当没传。
    """
    args = [a for a in (argv or []) if a and a.strip()]
    if not args:
        return None
    p = args[0].strip().strip('"').strip()
    if not p:
        return None
    p = os.path.abspath(p)
    if os.path.isfile(p):
        p = os.path.dirname(p)
    return p


def run_merge(group, merge_fn=None, progress=None, log=None, out_dir=None):
    """校验 -> 调核心 -> 归拢警告。界面线程和测试共用这一条路；
    merge_fn 可注入假的（测试不碰真核心）。"""
    can, why = validate_group(group)
    if not can:
        raise ValueError(why)
    if merge_fn is None:
        from z6_core import merge_group as merge_fn  # 延迟：缺核心窗口也能开
    result = dict(merge_fn(group, out_dir=out_dir,
                           progress=progress, log=log) or {})
    result["warnings"] = collect_warnings(group, result)
    return result


# ================================================================ 界面
class App:
    def __init__(self, root, folder=None):
        self.root = root
        self.folder = None
        self.scan = None
        self.rows = []
        self.busy = False
        self.last_output_dir = None
        self._queue = None

        root.title("Z6 像素变化合成")
        root.geometry("980x720")
        root.minsize(760, 560)
        self._style()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.log("把装 NEF 的文件夹拖到 run.bat 上，或点「选文件夹」。"
                 "有标记的组会自动认出来；没标记的按文件名顺序切组，"
                 "在下面选每组几张。原片只读，不会改。")
        if folder:
            self.load_folder(folder)

    # ---------------------------------------------------------- 搭建
    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("vista")       # Windows 原生样子
        except tk.TclError:
            pass
        font = ("Microsoft YaHei UI", 10)
        self.root.option_add("*Font", font)
        for name in ("TLabel", "TButton", "TRadiobutton", "TSpinbox",
                     "Treeview", "Treeview.Heading"):
            style.configure(name, font=font)
        style.configure("Treeview", rowheight=26)
        style.configure("Big.TButton", font=("Microsoft YaHei UI", 11, "bold"),
                        padding=(16, 6))

    def _build(self):
        pad = {"padx": 10, "pady": 4}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        self.btn_pick = ttk.Button(top, text="选文件夹…",
                                   command=self.pick_folder)
        self.btn_pick.pack(side="left")
        self.btn_rescan = ttk.Button(top, text="重新扫描",
                                     command=self.rescan, state="disabled")
        self.btn_rescan.pack(side="left", padx=(6, 0))
        self.lbl_folder = ttk.Label(top, text="（还没选文件夹）")
        self.lbl_folder.pack(side="left", padx=(10, 0))

        ctrl = ttk.Frame(self.root)
        ctrl.pack(fill="x", **pad)
        ttk.Label(ctrl, text="未标记照片每组：").pack(side="left")
        self.var_count = tk.IntVar(value=4)
        self.radios = []
        for c in COUNT_OPTIONS:
            r = ttk.Radiobutton(ctrl, text="%d 张" % c, value=c,
                                variable=self.var_count,
                                command=self.rebuild)
            r.pack(side="left", padx=2)
            self.radios.append(r)
        ttk.Label(ctrl, text="　跳过开头：").pack(side="left")
        self.var_offset = tk.StringVar(value="0")
        self.spin_offset = ttk.Spinbox(
            ctrl, from_=0, to=0, width=5, textvariable=self.var_offset,
            command=self.rebuild)
        self.spin_offset.pack(side="left")
        self.spin_offset.bind("<Return>", lambda _e: self.rebuild())
        self.spin_offset.bind("<FocusOut>", lambda _e: self.rebuild())
        ttk.Label(ctrl, text="张（前面混了普通照片/废片时调）").pack(side="left")

        self.lbl_note = ttk.Label(self.root, text=COUNT_NOTES[4],
                                  foreground="#555555", justify="left")
        self.lbl_note.pack(fill="x", padx=10)

        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True, **pad)
        self.tree = ttk.Treeview(frame, columns=("count", "status"),
                                 selectmode="browse", height=9)
        self.tree.heading("#0", text="组")
        self.tree.heading("count", text="张数")
        self.tree.heading("status", text="状态")
        self.tree.column("#0", width=560, stretch=True)
        self.tree.column("count", width=80, anchor="center", stretch=False)
        self.tree.column("status", width=240, stretch=False)
        self.tree.tag_configure("bad", foreground="#b00020")
        self.tree.tag_configure("broken", foreground="#b26a00")
        scroll = ttk.Scrollbar(frame, orient="vertical",
                               command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_detail())

        self.lbl_detail = ttk.Label(self.root, text="", justify="left",
                                    anchor="nw")
        self.lbl_detail.pack(fill="x", padx=10, pady=(2, 4))
        self.root.bind("<Configure>", self._on_resize)

        actions = ttk.Frame(self.root)
        actions.pack(fill="x", **pad)
        self.btn_merge = ttk.Button(actions, text="合成选中的组",
                                    style="Big.TButton",
                                    command=self.start_merge,
                                    state="disabled")
        self.btn_merge.pack(side="left")
        self.btn_open = ttk.Button(actions, text="打开输出文件夹",
                                   command=self.open_output, state="disabled")
        self.btn_open.pack(side="left", padx=(8, 0))
        self.lbl_status = ttk.Label(actions, text="")
        self.lbl_status.pack(side="left", padx=(12, 0))

        self.bar = ttk.Progressbar(self.root, mode="determinate",
                                   maximum=100, value=0)
        self.bar.pack(fill="x", padx=10, pady=(2, 6))

        log_frame = ttk.Frame(self.root)
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.txt = tk.Text(log_frame, height=9, wrap="word",
                           font=("Microsoft YaHei UI", 10), state="disabled")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical",
                                   command=self.txt.yview)
        self.txt.configure(yscrollcommand=log_scroll.set)
        self.txt.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

    def _on_resize(self, _event=None):
        width = max(300, self.root.winfo_width() - 30)
        self.lbl_note.configure(wraplength=width)
        self.lbl_detail.configure(wraplength=width)

    # ---------------------------------------------------------- 日志/状态
    def log(self, text):
        self.txt.configure(state="normal")
        self.txt.insert("end", str(text).rstrip("\n") + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _set_status(self, text):
        self.lbl_status.configure(text=text)

    def _set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for w in [self.btn_pick, self.spin_offset] + self.radios:
            w.configure(state=state)
        self.btn_rescan.configure(
            state="disabled" if busy or not self.folder else "normal")
        self.tree.configure(selectmode="none" if busy else "browse")
        self._refresh_merge_button()

    def _refresh_merge_button(self):
        can = (not self.busy
               and validate_selection(self._selected_row())[0])
        self.btn_merge.configure(state="normal" if can else "disabled")

    # ---------------------------------------------------------- 扫描/列表
    def pick_folder(self):
        folder = filedialog.askdirectory(
            title="选装 NEF 的文件夹",
            initialdir=self.folder or os.path.expanduser("~"))
        if folder:
            self.load_folder(folder)

    def rescan(self):
        if self.folder:
            self.load_folder(self.folder)

    def load_folder(self, folder):
        folder = os.path.abspath(folder)
        if os.path.isfile(folder):
            folder = os.path.dirname(folder)
        try:
            scan = scan_folder(folder)
        except Exception as e:                 # 文件夹不存在/没权限等
            self.log("打不开这个文件夹：%s（%s）" % (folder, e))
            messagebox.showerror("打不开文件夹",
                                 "%s\n\n%s" % (folder, e), parent=self.root)
            return
        self.folder, self.scan = folder, scan
        self.lbl_folder.configure(text=folder)
        self.btn_rescan.configure(state="normal")
        self.spin_offset.configure(to=len(scan.get("unmarked") or []))
        self.var_offset.set("0")
        self.log(summary_text(folder, scan, self.var_count.get(), 0))
        self.rebuild()

    def rebuild(self):
        """张数/偏移变了只重切组，不重新读盘。"""
        if self.busy:
            return
        count = self.var_count.get()
        self.lbl_note.configure(text=COUNT_NOTES[count])
        if self.scan is None:
            return
        offset = clamp_offset(self.var_offset.get(),
                              len(self.scan.get("unmarked") or []))
        self.var_offset.set(str(offset))
        self.rows = build_rows(self.scan, count, offset)
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            tag = ("bad" if r["kind"] == "bad"
                   else "" if r["can_merge"] else "broken")
            self.tree.insert("", "end", iid=str(i), text=r["label"],
                             values=(r["count_text"], r["status"]),
                             tags=(tag,) if tag else ())
        pick = first_mergeable(self.rows)
        if pick is not None:
            self.tree.selection_set(str(pick))
            self.tree.focus(str(pick))
            self.tree.see(str(pick))
        self._show_detail()

    def _selected_row(self):
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            return self.rows[int(sel[0])]
        except (ValueError, IndexError):
            return None

    def _show_detail(self):
        row = self._selected_row()
        self.lbl_detail.configure(text=row["detail"] if row else "")
        self._refresh_merge_button()

    # ---------------------------------------------------------- 合成
    def start_merge(self):
        if self.busy:                          # 双保险：按钮禁用 + 这里拦
            return
        row = self._selected_row()
        can, why = validate_selection(row)
        if not can:
            messagebox.showwarning("这组还不能合成", why, parent=self.root)
            return
        import queue
        import threading
        group = row["group"]
        self._queue = queue.Queue()
        self._set_busy(True)
        self.bar.configure(value=0)
        self._set_status("正在合成…")
        self.log("")
        self.log("开始合成：%s（%d 张）。大图要一会儿，窗口可以放着，"
                 "别关。" % (group.get("name", ""), group.get("count", 0)))
        for note in pre_merge_notes(group)[:1]:
            self.log(note)

        q = self._queue

        def progress(fraction, text=""):
            q.put(("progress", fraction, text))

        def log(text):
            q.put(("log", str(text)))

        def worker():
            try:
                result = run_merge(group, progress=progress, log=log)
            except Exception as e:
                import traceback
                q.put(("error", e, traceback.format_exc()))
            else:
                q.put(("done", group, result))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll)

    def _poll(self):
        import queue
        try:
            while True:
                msg = self._queue.get_nowait()
                if msg[0] == "progress":
                    _, fraction, text = msg
                    try:
                        pct = max(0.0, min(1.0, float(fraction))) * 100
                    except (TypeError, ValueError):
                        pct = 0.0
                    self.bar.configure(value=pct)
                    self._set_status("%s　%d%%" % (text or "正在合成…", pct))
                elif msg[0] == "log":
                    self.log(msg[1])
                elif msg[0] == "done":
                    self._merge_done(msg[1], msg[2])
                    return
                elif msg[0] == "error":
                    self._merge_failed(msg[1], msg[2])
                    return
        except queue.Empty:
            pass
        if self.busy:
            self.root.after(100, self._poll)

    def _merge_done(self, group, result):
        self._set_busy(False)
        self.bar.configure(value=100)
        self._set_status("合成完成")
        for line in format_result_lines(group, result):
            self.log(line)
        self.last_output_dir = output_folder_of(result)
        self.btn_open.configure(
            state="normal" if self.last_output_dir else "disabled")
        warnings = result.get("warnings") or []
        for w in warnings:
            self.log("⚠ " + w)
        if warnings:
            messagebox.showwarning(
                "合成完了，但有提醒",
                "\n\n".join(warnings)
                + "\n\n（这些也写在窗口下面的日志里了。）",
                parent=self.root)

    def _merge_failed(self, error, trace):
        self._set_busy(False)
        self.bar.configure(value=0)
        self._set_status("合成失败")
        if isinstance(error, ImportError):
            hint = ("合成核心或它的依赖没装好（%s）。关掉窗口，重新双击 "
                    "run.bat，首次运行会自动装 rawpy / numpy / pillow / "
                    "tifffile；还不行就把下面这段发出来看。" % error)
        else:
            hint = str(error) or error.__class__.__name__
        self.log("合成失败：" + hint)
        self.log(trace.rstrip())
        messagebox.showerror("合成失败", hint + "\n\n细节在窗口下面的日志里。",
                             parent=self.root)

    def open_output(self):
        folder = self.last_output_dir
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning("找不到输出文件夹",
                                   "输出文件夹不在了：%s" % folder,
                                   parent=self.root)
            return
        if hasattr(os, "startfile"):           # Windows
            os.startfile(folder)
        else:
            import subprocess
            subprocess.Popen(["open" if sys.platform == "darwin"
                              else "xdg-open", folder])

    def _on_close(self):
        if self.busy and not messagebox.askyesno(
                "正在合成", "合成还没完，现在关会中断它，"
                "输出文件可能只写了一半。确定要关吗？",
                default="no", parent=self.root):
            return
        self.root.destroy()


def main(argv=None):
    if tk is None:
        print("这个 Python 没有 tkinter，装 python.org 的官方 Python 再试。")
        return 1
    root = tk.Tk()
    App(root, initial_folder(sys.argv[1:] if argv is None else argv))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
