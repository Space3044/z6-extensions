#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Z6 电脑蓝牙工具（窗口 + bleak 部分）。

在 Windows 电脑上连接自己的 Z6：扫描、连接与认证、发送快门
约定帧（单发与连发 3 次）、写入测试位置、时间同步测试。

分工：
  - 本文件只管窗口和蓝牙收发（扫描 / 连接 / 订阅 / 写入 / 日志）。
  - 协议本身（认证四帧、快门约定帧、位置帧、时间帧）在上一级
    目录共用的 nikon_proto.py；认证材料放在上一级 local/
    目录，由那个模块读取。
  - 认证帧全文与材料内容绝不进日志；日志只记阶段、长度和编号。

线程模型：
  - tkinter 占主线程；asyncio 事件循环跑在后台线程里（bleak 在
    Windows 上要求跑蓝牙的线程不是 GUI 的 STA 线程，后台新线程
    正好符合）。
  - 后台往 queue 里塞「要在窗口线程执行的小函数」，窗口每 80ms
    取出来执行，所以扫描 10 秒、等帧 8 秒都不会卡界面。

bleak API 按 3.1.0 的签名编写（discover(return_adv=True) 返回
dict[地址, (BLEDevice, AdvertisementData)]；AdvertisementData 有
local_name / manufacturer_data / service_data / service_uuids / rssi；
start_notify 的回调是 (特征, bytearray)；client.services 是属性，
有 get_service / get_characteristic；Windows 后端会自己把广播包和
扫描响应合并，所以名字和服务不会互相冲掉）。依赖版本钉在上一级
requirements.txt。
"""

from __future__ import annotations

import asyncio
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import ttk
from typing import Any, Callable, Iterable, Optional

TOOL_DIR = Path(__file__).resolve().parent
PC_DIR = TOOL_DIR.parent            # 共用协议 nikon_proto.py 与 local/ 在这里
LOCAL_DIR = PC_DIR / "local"
if str(PC_DIR) not in sys.path:
    sys.path.insert(0, str(PC_DIR))

# --------------------------------------------------------------------------
# 依赖：缺了也先把窗口开起来，在日志里说清楚，而不是双击没反应
# --------------------------------------------------------------------------
try:
    from bleak import BleakClient, BleakError, BleakScanner

    BLEAK_ERROR: Optional[str] = None
except Exception as exc:  # pragma: no cover - 取决于机器上装没装
    BleakClient = BleakScanner = None  # type: ignore[assignment]
    BleakError = Exception  # type: ignore[assignment,misc]
    BLEAK_ERROR = f"{type(exc).__name__}: {exc}"

try:
    from nikon_proto import (  # noqa: E402
        CHAR_2000,
        CHAR_2002,
        CHAR_2006,
        CHAR_2007,
        SERVICE_DE00,
        LsSecClient,
        ProtoError,
        location_frame,
        shutter_frame,
        time_frame,
    )

    PROTO_ERROR: Optional[str] = None
except Exception as exc:  # pragma: no cover - 协议模块没就位时
    SERVICE_DE00 = CHAR_2000 = CHAR_2002 = CHAR_2006 = CHAR_2007 = ""
    LsSecClient = location_frame = shutter_frame = time_frame = None  # type: ignore[assignment]

    class ProtoError(Exception):  # type: ignore[no-redef]
        pass

    PROTO_ERROR = f"{type(exc).__name__}: {exc}"

# --------------------------------------------------------------------------
# 常量
# --------------------------------------------------------------------------
SCAN_SECONDS = 10.0
CONNECT_TIMEOUT = 15.0     # Windows 建连 + 读服务表有时慢，给足
FRAME_TIMEOUT = 8.0        # 每一帧（写 / 等 indicate）的超时
WRITE_TIMEOUT = 8.0
BURST_GAP = 0.6            # 连发 3 次快门约定帧的间隔
NIKON_COMPANY_ID = 0x0399
DEFAULT_LAT = "39.9042"    # 北京地标（公开坐标），仅作测试位置默认值
DEFAULT_LON = "116.3974"

# --------------------------------------------------------------------------
# 纯函数：不碰蓝牙、不碰窗口，可以单独自测
# --------------------------------------------------------------------------
def normalize_uuid(uuid: Any) -> str:
    """UUID 统一成小写无横线。None / 空串返回空串。"""
    if not uuid:
        return ""
    return str(uuid).strip().strip("{}").replace("-", "").lower()


def uuid_short_code(uuid: Any) -> str:
    """从 UUID 里抠 16 位短码，抠不出来返回空串。

    认三种写法：
      de00                                      -> de00
      0000de00-0000-1000-8000-00805f9b34fb      -> de00（蓝牙标准底座）
      0000de00-3dd4-4255-8d62-ec020b1a5275      -> de00（尼康这种自定义底座）
    自定义底座也认，是因为尼康的 DE00/2000 这些就是「0000+短码+自家后缀」；
    广播里给 16 位、连接后服务表里给 128 位时，两边才能对上号。
    """
    u = normalize_uuid(uuid)
    if len(u) == 4:
        return u
    if len(u) == 32 and u.startswith("0000"):
        return u[4:8]
    if len(u) == 8 and u.startswith("0000"):
        return u[4:8]
    return ""


def uuid_matches(uuid: Any, wanted_uuid: Any, short_code: str) -> bool:
    """先按协议模块给的完整 UUID 精确对，对不上再按 16 位短码对。"""
    u = normalize_uuid(uuid)
    if not u:
        return False
    wanted = normalize_uuid(wanted_uuid)
    if wanted and u == wanted:
        return True
    return bool(short_code) and uuid_short_code(u) == short_code.lower()


def is_nikon(
    name: Optional[str],
    service_uuids: Iterable[Any] = (),
    manufacturer_ids: Iterable[int] = (),
    service_de00: Any = None,
) -> bool:
    """尼康判定，满足任一条就算：

      1. 广播服务里有 DE00（128 位完整写法或 16 位短写法都算）
      2. 名字以 Z_ 开头（Z_6_xxxx 这种）
      3. 厂商编号 0x0399（尼康）

    日常广播可能只带厂商数据、不带 DE00 也不带名字，所以三条都要，
    只认 DE00 会把日常状态的相机漏掉。
    """
    if service_de00 is None:
        service_de00 = SERVICE_DE00
    for uuid in service_uuids or ():
        if uuid_matches(uuid, service_de00, "de00"):
            return True
    if name and str(name).strip().upper().startswith("Z_"):
        return True
    for company_id in manufacturer_ids or ():
        try:
            if int(company_id) == NIKON_COMPANY_ID:
                return True
        except (TypeError, ValueError):
            continue
    return False


def service_summary(
    service_uuids: Iterable[Any] = (),
    manufacturer_ids: Iterable[int] = (),
    limit: int = 6,
) -> str:
    """给列表里看的一行服务摘要：短码大写，长 UUID 只留前 8 位，厂商编号附在后面。"""
    parts: list[str] = []
    seen: set[str] = set()
    for uuid in service_uuids or ():
        u = normalize_uuid(uuid)
        if not u or u in seen:
            continue
        seen.add(u)
        short = uuid_short_code(u)
        parts.append(short.upper() if short else u[:8].upper() + "…")
    text = " ".join(parts[:limit])
    if len(parts) > limit:
        text += f" +{len(parts) - limit}"
    companies = []
    for company_id in manufacturer_ids or ():
        try:
            companies.append(f"厂商{int(company_id):04X}")
        except (TypeError, ValueError):
            continue
    if companies:
        text = (text + "  " if text else "") + " ".join(sorted(set(companies)))
    return text or "（广播里没带服务）"


def parse_lat_lon(lat_text: str, lon_text: str) -> tuple[float, float]:
    """解析经纬度输入框。写错了抛 ValueError，消息可以直接进日志。"""
    try:
        lat = float(str(lat_text).strip())
    except (TypeError, ValueError):
        raise ValueError(f"纬度「{lat_text}」不是数字，例：39.9042") from None
    try:
        lon = float(str(lon_text).strip())
    except (TypeError, ValueError):
        raise ValueError(f"经度「{lon_text}」不是数字，例：116.3974") from None
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"纬度 {lat} 超出范围，应在 -90 到 90 之间（南纬写负数）")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"经度 {lon} 超出范围，应在 -180 到 180 之间（西经写负数）")
    return lat, lon


def pick_characteristic(chars: list[Any], wanted_uuid: Any, short_code: str) -> Any:
    """在一堆特征里挑一个：完整 UUID 精确命中优先，其次短码命中。

    chars 里每个对象只要有 .uuid 就行（bleak 的特征对象或者自测用的假对象）。
    """
    wanted = normalize_uuid(wanted_uuid)
    if wanted:
        for char in chars:
            if normalize_uuid(getattr(char, "uuid", "")) == wanted:
                return char
    for char in chars:
        if uuid_short_code(getattr(char, "uuid", "")) == short_code.lower():
            return char
    return None


def write_response_flag(properties: Iterable[str] = ()) -> bool:
    """要不要带回执写。默认带（2000/2006 都是有回执写）；

    只有特征明说「只能无回执写」时才退到无回执，免得 bleak 直接报错。
    """
    props = {str(p).lower() for p in properties or ()}
    if props and "write" not in props and "write-without-response" in props:
        return False
    return True


def describe_error(exc: BaseException) -> str:
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


# --------------------------------------------------------------------------
# 扫描结果
# --------------------------------------------------------------------------
@dataclass
class ScanEntry:
    device: Any                       # bleak 的 BLEDevice，连接时原样用它
    name: str
    address: str
    rssi: Optional[int]
    service_uuids: list[str] = field(default_factory=list)
    manufacturer_ids: list[int] = field(default_factory=list)
    nikon: bool = False

    @property
    def summary(self) -> str:
        return service_summary(self.service_uuids, self.manufacturer_ids)

    @property
    def display_name(self) -> str:
        return self.name or "（无名字）"


def sort_entries(entries: list[ScanEntry]) -> list[ScanEntry]:
    """尼康排前面，同组里信号强的在前。"""
    return sorted(
        entries,
        key=lambda e: (0 if e.nikon else 1, -(e.rssi if e.rssi is not None else -999),
                       e.display_name),
    )


def entry_from_scan(device: Any, adv: Any) -> ScanEntry:
    """把 bleak 的 (BLEDevice, AdvertisementData) 整理成一行。

    服务 UUID 把 service_uuids 和 service_data 的键合起来看：
    有些广播只在服务数据里露头，漏了就认不出尼康。
    """
    name = (getattr(adv, "local_name", None) or getattr(device, "name", None) or "").strip()
    uuids: list[str] = []
    for uuid in list(getattr(adv, "service_uuids", []) or []):
        if str(uuid) not in uuids:
            uuids.append(str(uuid))
    for uuid in (getattr(adv, "service_data", {}) or {}).keys():
        if str(uuid) not in uuids:
            uuids.append(str(uuid))
    manufacturer_ids = list((getattr(adv, "manufacturer_data", {}) or {}).keys())
    rssi = getattr(adv, "rssi", None)
    return ScanEntry(
        device=device,
        name=name,
        address=str(getattr(device, "address", "") or ""),
        rssi=int(rssi) if isinstance(rssi, (int, float)) else None,
        service_uuids=uuids,
        manufacturer_ids=manufacturer_ids,
        nikon=is_nikon(name, uuids, manufacturer_ids),
    )


# --------------------------------------------------------------------------
# 后台 asyncio 线程
# --------------------------------------------------------------------------
class AsyncWorker:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, name="ble-asyncio", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def submit(self, coro: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def stop(self) -> None:
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except RuntimeError:
            pass


# --------------------------------------------------------------------------
# 窗口
# --------------------------------------------------------------------------
class Z6PcTool:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Z6 电脑蓝牙测试")
        self.root.geometry("1000x740")
        self.root.minsize(820, 600)

        self.worker = AsyncWorker()
        self.ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()

        # 状态（只在窗口线程改；后台想改就往 ui_queue 塞函数）
        self.entries: list[ScanEntry] = []
        self.busy = False               # 扫描 / 连接 / 写入进行中
        self._busy_label = ""
        self.connected = False
        self.authenticated = False
        self.connected_label = ""
        self._generation = 0            # 防旧连接的断连回调清掉新连接

        # 蓝牙会话（只在后台线程用）
        self._client: Any = None
        self._chars: dict[str, Any] = {}
        self._indicate_queue: Optional[asyncio.Queue] = None

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(80, self._poll_ui_queue)

        self.log("Z6 电脑蓝牙工具。相机蓝牙打开、遥控快门拨 ON，"
                 "手机 SnapBridge 先强停（相机一次只能连一个，"
                 "它连着手机电脑就扫不到）。")
        self.log("注意：快门约定帧只在遥控快门 ON 时发送；OFF 或卡上"
                 "没有 REMOTE 包时发送，可能把相机时钟改到 2100 年。")
        if BLEAK_ERROR:
            self.log(f"✗ bleak 没装好：{BLEAK_ERROR}。用 run.bat 启动会自动装；"
                     "手动装是在 clients\\pc 目录执行 py -3 -m pip install -r requirements.txt")
        if PROTO_ERROR:
            self.log(f"✗ 协议模块 nikon_proto.py 没就位：{PROTO_ERROR}。"
                     "扫描还能用，连接+认证用不了。")
        self._refresh_buttons()

    # ---------------- 界面 ----------------
    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}

        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        self.scan_btn = ttk.Button(top, text=f"扫描（{int(SCAN_SECONDS)} 秒）",
                                   command=self._on_scan)
        self.scan_btn.pack(side="left")
        self.show_all_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            top, text="显示全部设备（不只尼康）", variable=self.show_all_var,
            command=self._render_entries,
        ).pack(side="left", padx=(12, 0))
        self.status_var = tk.StringVar(value="未连接")
        ttk.Label(top, textvariable=self.status_var,
                  font=("", 11, "bold")).pack(side="right")

        list_frame = ttk.Frame(self.root)
        list_frame.pack(fill="x", **pad)
        columns = ("mark", "name", "address", "rssi", "services")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=7)
        for col, title, width, anchor in (
            ("mark", "尼康", 48, "center"),
            ("name", "名字", 200, "w"),
            ("address", "地址", 170, "w"),
            ("rssi", "信号", 70, "center"),
            ("services", "广播服务摘要", 460, "w"),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "services"))
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        tree_scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._refresh_buttons())
        self.tree.bind("<Double-1>", lambda _e: self._on_connect())

        actions = ttk.Frame(self.root)
        actions.pack(fill="x", **pad)
        self.connect_btn = ttk.Button(actions, text="连接 + 认证", command=self._on_connect)
        self.connect_btn.pack(side="left")
        self.shutter_btn = ttk.Button(actions, text="发快门约定帧",
                                      command=lambda: self._on_shutter(1))
        self.shutter_btn.pack(side="left", padx=(16, 0))
        self.burst_btn = ttk.Button(actions, text="连发 3 次",
                                    command=lambda: self._on_shutter(3))
        self.burst_btn.pack(side="left", padx=(6, 0))
        self.disconnect_btn = ttk.Button(actions, text="断开", command=self._on_disconnect)
        self.disconnect_btn.pack(side="left", padx=(16, 0))

        loc = ttk.Frame(self.root)
        loc.pack(fill="x", **pad)
        ttk.Label(loc, text="测试位置  纬度").pack(side="left")
        self.lat_var = tk.StringVar(value=DEFAULT_LAT)
        ttk.Entry(loc, textvariable=self.lat_var, width=13).pack(side="left", padx=(4, 10))
        ttk.Label(loc, text="经度").pack(side="left")
        self.lon_var = tk.StringVar(value=DEFAULT_LON)
        ttk.Entry(loc, textvariable=self.lon_var, width=13).pack(side="left", padx=(4, 10))
        self.location_btn = ttk.Button(loc, text="发测试位置", command=self._on_location)
        self.location_btn.pack(side="left")
        ttk.Label(loc, text="（默认北京地标；写进去后拍一张看 EXIF）").pack(side="left", padx=(10, 0))

        tm = ttk.Frame(self.root)
        tm.pack(fill="x", **pad)
        ttk.Label(tm, text="时间同步测试").pack(side="left")
        self.time_mode = tk.StringVar(value="utc")
        ttk.Radiobutton(tm, text="UTC 形", value="utc", variable=self.time_mode).pack(side="left", padx=(10, 0))
        ttk.Radiobutton(tm, text="本地形(+8)", value="local", variable=self.time_mode).pack(side="left", padx=(6, 0))
        ttk.Label(tm, text="帧时区").pack(side="left", padx=(10, 2))
        self.tz_var = tk.StringVar(value="+8")
        ttk.Combobox(tm, textvariable=self.tz_var, width=5, state="readonly",
                     values=[f"{h:+d}" for h in range(-12, 15)]).pack(side="left")
        self.time_btn = ttk.Button(tm, text="同步时间测试", command=self._on_time)
        self.time_btn.pack(side="left", padx=(10, 0))
        ttk.Label(tm, text="（正常用 UTC 形；改过帧时区后，选回本地时区再发一次）").pack(side="left", padx=(10, 0))

        log_head = ttk.Frame(self.root)
        log_head.pack(fill="x", padx=8, pady=(8, 0))
        ttk.Label(log_head, text="日志").pack(side="left")
        ttk.Button(log_head, text="复制全部日志", command=self._copy_log).pack(side="right")
        ttk.Button(log_head, text="清空", command=self._clear_log).pack(side="right", padx=(0, 6))

        log_frame = ttk.Frame(self.root)
        log_frame.pack(fill="both", expand=True, padx=8, pady=(2, 8))
        self.log_text = tk.Text(log_frame, wrap="word", state="disabled",
                                font=("Consolas", 10))
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        log_scroll.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=log_scroll.set)

    # ---------------- 日志 / 线程桥 ----------------
    def post(self, fn: Callable[[], None]) -> None:
        """后台线程调用：把活儿排到窗口线程。"""
        self.ui_queue.put(fn)

    def _poll_ui_queue(self) -> None:
        try:
            while True:
                fn = self.ui_queue.get_nowait()
                try:
                    fn()
                except Exception as exc:  # 窗口别因为一条日志崩掉
                    self.log(f"（界面更新出错，已忽略：{describe_error(exc)}）")
        except queue.Empty:
            pass
        self.root.after(80, self._poll_ui_queue)

    def log(self, message: str) -> None:
        """只能在窗口线程调。后台线程用 log_async。"""
        stamp = time.strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{stamp}] {message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def log_async(self, message: str) -> None:
        self.post(lambda m=message: self.log(m))

    def _copy_log(self) -> None:
        text = self.log_text.get("1.0", "end-1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()  # 让剪贴板在窗口关掉后也还在
        self.log(f"日志已复制（{len(text.splitlines())} 行）。")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    # ---------------- 状态 / 按钮 ----------------
    def _selected_entry(self) -> Optional[ScanEntry]:
        selection = self.tree.selection()
        if not selection:
            return None
        address = selection[0]
        for entry in self.entries:
            if entry.address == address:
                return entry
        return None

    def _refresh_buttons(self) -> None:
        def state(enabled: bool) -> str:
            return "normal" if enabled else "disabled"

        ready = BLEAK_ERROR is None
        self.scan_btn.configure(state=state(ready and not self.busy and not self.connected))
        self.connect_btn.configure(state=state(
            ready and PROTO_ERROR is None and not self.busy and not self.connected
            and self._selected_entry() is not None))
        can_send = self.connected and self.authenticated and not self.busy
        self.shutter_btn.configure(state=state(can_send))
        self.burst_btn.configure(state=state(can_send))
        self.location_btn.configure(state=state(can_send))
        self.time_btn.configure(state=state(can_send))
        self.disconnect_btn.configure(state=state(self.connected and not self.busy))

        if self.busy:
            text = self._busy_label or "忙…"
        elif self.connected and self.authenticated:
            text = f"已连接 · 已认证  {self.connected_label}"
        elif self.connected:
            text = f"已连接 · 未认证  {self.connected_label}"
        else:
            text = "未连接"
        self.status_var.set(text)

    def _set_busy(self, busy: bool, label: str = "") -> None:
        self.busy = busy
        self._busy_label = label or "忙…"
        self._refresh_buttons()

    def _render_entries(self) -> None:
        keep = self.tree.selection()
        keep_address = keep[0] if keep else None
        self.tree.delete(*self.tree.get_children())
        shown = self.entries if self.show_all_var.get() else [e for e in self.entries if e.nikon]
        for entry in shown:
            if not entry.address:
                continue
            self.tree.insert(
                "", "end", iid=entry.address,
                values=("★" if entry.nikon else "",
                        entry.display_name,
                        entry.address,
                        f"{entry.rssi} dBm" if entry.rssi is not None else "?",
                        entry.summary),
            )
        target = None
        if keep_address and self.tree.exists(keep_address):
            target = keep_address
        else:
            for entry in shown:
                if entry.nikon and self.tree.exists(entry.address):
                    target = entry.address
                    break
        if target:
            self.tree.selection_set(target)
            self.tree.see(target)
        self._refresh_buttons()

    # ---------------- 按钮入口（窗口线程） ----------------
    def _on_scan(self) -> None:
        if self.busy or self.connected or BLEAK_ERROR:
            return
        self._set_busy(True, f"扫描中…（{int(SCAN_SECONDS)} 秒）")
        self.log(f"开始扫描 {int(SCAN_SECONDS)} 秒……")
        self.worker.submit(self._scan_coro())

    def _on_connect(self) -> None:
        if self.busy or self.connected:
            return
        entry = self._selected_entry()
        if entry is None:
            self.log("先在列表里选一台设备（没扫到就先扫描）。")
            return
        if PROTO_ERROR:
            self.log(f"✗ 协议模块没就位，认证做不了：{PROTO_ERROR}")
            return
        self._generation += 1
        generation = self._generation
        self._set_busy(True, "连接 + 认证中…")
        self.log(f"准备连接 {entry.display_name}（{entry.address}）"
                 f"{'' if entry.nikon else '——注意：这台没被认成尼康'}")
        self.worker.submit(self._connect_coro(entry, generation))

    def _on_shutter(self, times: int) -> None:
        if self.busy or not (self.connected and self.authenticated):
            return
        from tkinter import messagebox
        if not messagebox.askokcancel(
                "发送快门约定帧",
                "约定帧只应在相机卡上有 REMOTE 包、且遥控快门为 ON 时"
                "发送。\nOFF 或没有 REMOTE 包时，这帧会落到原厂时间处理，"
                "可能把相机时钟改到 2100 年。\n确认遥控快门已 ON，继续？"):
            return
        self._set_busy(True, "发快门约定帧中…")
        self.worker.submit(self._shutter_coro(times))

    def _on_location(self) -> None:
        if self.busy or not (self.connected and self.authenticated):
            return
        try:
            lat, lon = parse_lat_lon(self.lat_var.get(), self.lon_var.get())
        except ValueError as exc:
            self.log(f"✗ {exc}")
            return
        self._set_busy(True, "发测试位置中…")
        self.worker.submit(self._location_coro(lat, lon))

    def _on_time(self) -> None:
        if self.busy or not (self.connected and self.authenticated):
            return
        from tkinter import messagebox
        mode = self.time_mode.get()
        tz = int(self.tz_var.get())
        if not messagebox.askokcancel(
                "同步时间测试",
                f"将以{'UTC' if mode=='utc' else '本地'}形、帧时区 {tz:+d} 写相机时钟。\n"
                "可逆：测完帧时区选回本地时区再发一次（或手动改回）。\n"
                "先记下相机显示时间和设置里的时区，写完两个都看。\n"
                "相机遥控快门应为 ON（正常时间帧会原样转交原厂）。继续？"):
            return
        self._set_busy(True, "同步时间测试中…")
        self.worker.submit(self._time_coro(mode, tz))

    def _on_disconnect(self) -> None:
        if self.busy or not self.connected:
            return
        self._set_busy(True, "断开中…")
        self.worker.submit(self._disconnect_coro(reason="手动断开"))

    def _on_close(self) -> None:
        # 关窗前尽量把蓝牙断干净，不然相机可能还以为连着、半天不广播
        if self._client is not None:
            try:
                future = self.worker.submit(self._disconnect_coro(reason="关窗", quiet=True))
                future.result(timeout=3.0)
            except Exception:
                pass
        self.worker.stop()
        self.root.destroy()

    # ---------------- 后台：扫描 ----------------
    async def _scan_coro(self) -> None:
        try:
            found = await BleakScanner.discover(timeout=SCAN_SECONDS, return_adv=True)
            # return_adv=True 时是 dict[地址, (BLEDevice, AdvertisementData)]
            pairs = found.values() if isinstance(found, dict) else []
            entries = sort_entries([entry_from_scan(d, a) for d, a in pairs])
            nikon = [e for e in entries if e.nikon]

            def done() -> None:
                self.entries = entries
                self._set_busy(False)
                self.log(f"扫描完：一共 {len(entries)} 台，尼康 {len(nikon)} 台。")
                for entry in nikon:
                    self.log(f"  ★ {entry.display_name}  {entry.address}  "
                             f"{entry.rssi if entry.rssi is not None else '?'} dBm  {entry.summary}")
                if not entries:
                    self.log("✗ 一台都没扫到——先怀疑电脑这边：蓝牙开了吗、"
                             "飞行模式、驱动。勾「显示全部设备」再扫，周围总该有几台。")
                elif not nikon:
                    self.log("✗ 扫得到别的设备、就是没有尼康：扫描本身是活的，"
                             "是相机没在广播。查：相机蓝牙开着吗、遥控快门是不是 ON、"
                             "SnapBridge 是不是占着连接、相机睡了没。")
                self._render_entries()

            self.post(done)
        except Exception as exc:
            def failed() -> None:
                self._set_busy(False)
                self.log(f"✗ 扫描出错：{describe_error(exc)}")
                self.log("  常见原因：电脑蓝牙没开 / 飞行模式 / 蓝牙驱动抽风"
                         "（关开一次蓝牙，或者重启电脑再试）。")
            self.post(failed)

    # ---------------- 后台：连接 + 认证 ----------------
    async def _connect_coro(self, entry: ScanEntry, generation: int) -> None:
        client = None
        try:
            # 材料先读好再连接：相机连上后有约 60 秒认证定时器，
            # 缺文件这种事要在连接前就报出来，别连上了才发现、白耗定时器。
            try:
                proto = LsSecClient(LOCAL_DIR)
            except ProtoError as exc:
                self.log_async(f"✗ 认证材料读不了（还没连接）：{exc}")
                return
            except Exception as exc:
                self.log_async(f"✗ 协议模块初始化出错（还没连接）：{describe_error(exc)}")
                return
            self.log_async("认证材料就绪，开始连接……")

            def on_disconnected(_client: Any = None) -> None:
                self._handle_unsolicited_disconnect(generation)

            kwargs: dict[str, Any] = {}
            if sys.platform.startswith("win"):
                # 不用 Windows 缓存的服务表，避免读到旧缓存
                kwargs["winrt"] = {"use_cached_services": False}
            client = BleakClient(entry.device,
                                 disconnected_callback=on_disconnected,
                                 timeout=CONNECT_TIMEOUT, **kwargs)
            try:
                await asyncio.wait_for(client.connect(), CONNECT_TIMEOUT + 5)
            except asyncio.TimeoutError:
                self.log_async(f"✗ 连不上：{int(CONNECT_TIMEOUT)} 秒没连上。"
                               "相机可能已经停止广播了（退出配对页 / 睡了）、"
                               "被 SnapBridge 抢先连了、或者离太远。重新扫描再连。")
                await self._safe_disconnect(client)
                return
            except Exception as exc:
                self.log_async(f"✗ 连不上：{describe_error(exc)}")
                self.log_async("  扫得到却连不上，常见是：广播刚停、相机被手机占着、"
                               "Windows 里留着这台相机的旧配对记录"
                               "（设置→蓝牙里把相机删掉再试，本工具不需要系统配对）。")
                await self._safe_disconnect(client)
                return

            self._client = client
            label = f"{entry.display_name} {entry.address}"
            self.post(lambda: self._mark_connected(label))
            mtu = ""
            try:
                mtu = f"，MTU {client.mtu_size}"
            except Exception:
                pass
            self.log_async(f"✓ 已连接{mtu}。相机有约 60 秒认证定时器，下面马上认证，不拖。")

            if not self._inspect_services(client):
                self.log_async("✗ 关键特征不全，认证做不了，自动断开。"
                               "如果连 DE00 都没有，多半连错设备了；"
                               "有 DE00 没 2000，就是相机侧服务表的问题。")
                await self._disconnect_coro(reason="特征不全", quiet=True)
                return

            ok = await self._authenticate(client, proto)
            if ok:
                self.post(self._mark_authenticated)
                self.log_async("✓✓ 认证成功，保持连接。现在可以发快门约定帧 / 测试位置了。")
            else:
                self.log_async("已自动断开；检查相机设置后可重新扫描连接。")
                await self._disconnect_coro(reason="认证没过", quiet=True)
        except Exception as exc:
            self.log_async(f"✗ 连接流程出错：{describe_error(exc)}")
            if client is not None and self._client is client:
                await self._disconnect_coro(reason="出错", quiet=True)
            elif client is not None:
                await self._safe_disconnect(client)
        finally:
            self.post(lambda: self._set_busy(False))

    def _mark_connected(self, label: str) -> None:
        self.connected = True
        self.authenticated = False
        self.connected_label = label
        self._refresh_buttons()

    def _mark_authenticated(self) -> None:
        self.authenticated = True
        self._refresh_buttons()

    def _mark_disconnected(self) -> None:
        self.connected = False
        self.authenticated = False
        self.connected_label = ""
        self._refresh_buttons()

    def _handle_unsolicited_disconnect(self, generation: int) -> None:
        """相机那边主动断 / 信号掉了。bleak 在哪个线程回调不保证，所以只投递。"""
        def apply() -> None:
            if generation != self._generation or not self.connected:
                return  # 旧连接的回调，或者我们自己刚断的
            self._mark_disconnected()
            self.log("⚠ 连接断了（相机主动断 / 睡了 / 信号掉了 / 认证定时器到了）。"
                     "要继续就重新扫描再连。")
        self._client = None
        self._chars = {}
        self.post(apply)

    def _inspect_services(self, client: Any) -> bool:
        """列服务特征，重点报 DE00/2000/2002/2006/2007 在不在。

        返回 2000 在不在（没有它认证无从谈起）。2006/2007 缺了只警告：
        认证照测，对应按钮发的时候会再报。
        """
        try:
            services = list(client.services)
        except Exception as exc:
            self.log_async(f"✗ 读服务表失败：{describe_error(exc)}")
            return False

        de00 = None
        for service in services:
            if uuid_matches(getattr(service, "uuid", ""), SERVICE_DE00, "de00"):
                de00 = service
                break

        self.log_async(f"服务表共 {len(services)} 个服务：")
        for service in services:
            chars = list(getattr(service, "characteristics", []) or [])
            uuid = str(getattr(service, "uuid", "?"))
            if service is de00:
                self.log_async(f"  ★ DE00  {uuid}")
                for char in chars:
                    props = "/".join(getattr(char, "properties", []) or []) or "?"
                    short = uuid_short_code(getattr(char, "uuid", "")).upper() or "????"
                    self.log_async(f"      {short}  {getattr(char, 'uuid', '?')}  [{props}]")
            else:
                codes = " ".join(
                    (uuid_short_code(getattr(c, "uuid", "")).upper()
                     or normalize_uuid(getattr(c, "uuid", ""))[:8].upper())
                    for c in chars)
                short = uuid_short_code(uuid).upper()
                self.log_async(f"    {short + '  ' if short else ''}{uuid}"
                               f"{'  特征: ' + codes if codes else ''}")

        # 特征先在 DE00 里找（2000 这种短码别家服务也可能有），找不到再全表找
        de00_chars = list(getattr(de00, "characteristics", []) or []) if de00 else []
        all_chars = [c for s in services for c in (getattr(s, "characteristics", []) or [])]
        wanted = (("2000", CHAR_2000, "认证"), ("2002", CHAR_2002, "备用"),
                  ("2006", CHAR_2006, "快门约定帧"), ("2007", CHAR_2007, "位置"))
        self._chars = {}
        checks = [f"DE00 {'✓' if de00 else '✗'}"]
        for code, uuid, _role in wanted:
            char = pick_characteristic(de00_chars, uuid, code) \
                or pick_characteristic(all_chars, uuid, code)
            if char is not None:
                self._chars[code] = char
            checks.append(f"{code} {'✓' if char is not None else '✗'}")
        self.log_async("重点检查：" + "   ".join(checks))
        for code, _uuid, role in wanted:
            if code not in self._chars and code != "2000":
                self.log_async(f"  ⚠ 没有 {code}（{role}），认证照测，那一步会报缺。")
        return "2000" in self._chars

    async def _write(self, client: Any, char: Any, data: bytes,
                     timeout: float = WRITE_TIMEOUT) -> None:
        await asyncio.wait_for(
            client.write_gatt_char(
                char, bytes(data),
                response=write_response_flag(getattr(char, "properties", []) or [])),
            timeout)

    async def _wait_indicate(self, timeout: float = FRAME_TIMEOUT) -> Optional[bytes]:
        assert self._indicate_queue is not None
        try:
            return await asyncio.wait_for(self._indicate_queue.get(), timeout)
        except asyncio.TimeoutError:
            return None

    async def _authenticate(self, client: Any, proto: Any) -> bool:
        """四帧全在 2000：写 stage1 → indicate stage2 → 写 stage3 → indicate stage4。

        每一步失败都分清是哪种失败，因为判读完全不同：
        stage2 不来 = 相机没放行；proof 不中 = 材料/协议；stage4 不来 = 相机收了没回。
        帧内容一律不进日志，只记长度和 idx。
        """
        char2000 = self._chars["2000"]
        loop = asyncio.get_running_loop()
        self._indicate_queue = asyncio.Queue()
        indicate_queue = self._indicate_queue

        def on_indicate(_sender: Any, data: bytearray) -> None:
            payload = bytes(data)
            try:
                loop.call_soon_threadsafe(indicate_queue.put_nowait, payload)
            except RuntimeError:
                pass

        try:
            await asyncio.wait_for(client.start_notify(char2000, on_indicate), FRAME_TIMEOUT)
        except Exception as exc:
            self.log_async(f"✗ 订阅 2000 的 indicate 失败：{describe_error(exc)}。"
                           "订阅不上就收不到 stage2，认证无从谈起。")
            return False
        self.log_async("✓ 已订阅 2000（indicate）")

        # ---- stage1 ----
        try:
            stage1 = proto.stage1()
        except Exception as exc:
            self.log_async(f"✗ 生成 stage1 出错：{describe_error(exc)}")
            return False
        try:
            await self._write(client, char2000, stage1, FRAME_TIMEOUT)
        except asyncio.TimeoutError:
            self.log_async(f"✗ 写 stage1（{len(stage1)} 字节）{int(FRAME_TIMEOUT)} 秒没回执："
                           "相机收了不吭声，或者连接已经假死了。")
            return False
        except Exception as exc:
            self.log_async(f"✗ 写 stage1（{len(stage1)} 字节）被拒：{describe_error(exc)}。"
                           "2000 不接受写，多半是相机侧没放行未配对设备。")
            return False
        self.log_async(f"✓ stage1 已写（{len(stage1)} 字节），等 stage2……")

        # ---- stage2 ----
        stage2 = await self._wait_indicate()
        if stage2 is None:
            if not self._still_connected(client):
                self.log_async("✗ stage2 不来，而且连接已经断了：相机把我们踢了，"
                               "典型就是只认已配对设备、没放行。")
            else:
                self.log_async(f"✗ stage2 不来（等了 {int(FRAME_TIMEOUT)} 秒，连接还在）："
                               "多半相机没放行。确认遥控快门为 ON、相机未息屏，"
                               "拨 OFF 再拨 ON 后重新扫描连接。")
            return False
        self.log_async(f"✓ 收到 stage2（{len(stage2)} 字节），验 proof……")

        try:
            stage3, idx = proto.handle_stage2(stage2)
        except ProtoError as exc:
            self.log_async(f"✗ proof 不中：{exc}")
            self.log_async("  相机回话了，说明放行没问题；是材料或协议这边对不上"
                           "（确认 local/ 里两个材料文件无误）。")
            return False
        except Exception as exc:
            self.log_async(f"✗ 处理 stage2 出错：{describe_error(exc)}")
            return False
        self.log_async(f"✓ proof 中了（idx={idx}），写 stage3……")

        # ---- stage3 ----
        try:
            await self._write(client, char2000, stage3, FRAME_TIMEOUT)
        except asyncio.TimeoutError:
            self.log_async(f"✗ 写 stage3（{len(stage3)} 字节）{int(FRAME_TIMEOUT)} 秒没回执。")
            return False
        except Exception as exc:
            self.log_async(f"✗ 写 stage3（{len(stage3)} 字节）被拒：{describe_error(exc)}")
            return False
        self.log_async(f"✓ stage3 已写（{len(stage3)} 字节），等 stage4……")

        # ---- stage4 ----
        stage4 = await self._wait_indicate()
        if stage4 is None:
            if not self._still_connected(client):
                self.log_async("✗ stage4 不来，连接还断了：相机验完 stage3 把我们踢了，"
                               "多半 stage3 没被它认。")
            else:
                self.log_async(f"✗ stage4 不来（等了 {int(FRAME_TIMEOUT)} 秒，连接还在）："
                               "相机收了 stage3 却不回话。断开后重新扫描连接再试。")
            return False
        try:
            ok = bool(proto.parse_stage4(stage4))
        except Exception as exc:
            self.log_async(f"✗ stage4 收到了（{len(stage4)} 字节）但解析出错："
                           f"{describe_error(exc)}")
            return False
        if not ok:
            self.log_async(f"✗ stage4 收到了（{len(stage4)} 字节），但判定不通过："
                           "相机明确没认这次认证。")
            return False
        self.log_async(f"✓ stage4 通过（{len(stage4)} 字节）")
        return True

    @staticmethod
    def _still_connected(client: Any) -> bool:
        try:
            return bool(client.is_connected)
        except Exception:
            return False

    # ---------------- 后台：快门约定帧 / 位置 / 断开 ----------------
    async def _shutter_coro(self, times: int) -> None:
        try:
            client, char = self._client, self._chars.get("2006")
            if client is None:
                self.log_async("✗ 没连着，发不了。重新扫描连接。")
                return
            if char is None:
                self.log_async("✗ 服务表里没有 2006，快门约定帧没地方写。")
                return
            frame = shutter_frame(1)
            for i in range(1, times + 1):
                if not self._still_connected(client):
                    self.log_async(f"✗ 第 {i} 次没发：连接已经断了。")
                    break
                try:
                    await self._write(client, char, frame)
                    self.log_async(f"✓ 快门约定帧第 {i}/{times} 次已写进 2006"
                                   f"（{len(frame)} 字节，相机给了正常回执）。"
                                   "以相机是否实际拍摄为准。")
                except asyncio.TimeoutError:
                    self.log_async(f"⚠ 快门约定帧第 {i}/{times} 次写了但 {int(WRITE_TIMEOUT)} 秒"
                                   "没等到回执。帧可能已送达，以相机是否实际拍摄为准；连接保持，可以再发。")
                except Exception as exc:
                    # 相机 2006 的回执可能带状态码，电脑这边可能直接报 ATT 错误。
                    # 这不算致命：帧大概率送到了，判据是相机是否拍摄，不是这里的回执。
                    self.log_async(f"⚠ 快门约定帧第 {i}/{times} 次：回执报错"
                                   f"（{describe_error(exc)}），帧可能已送达。"
                                   "相机 2006 的回执本来就可能带状态码，"
                                   "所以这不算失败；连接保持，可以连发。")
                if i < times:
                    await asyncio.sleep(BURST_GAP)
        except Exception as exc:
            self.log_async(f"✗ 发快门约定帧出错：{describe_error(exc)}")
        finally:
            self.post(lambda: self._set_busy(False))

    async def _time_coro(self, mode: str, tz: int = 8) -> None:
        try:
            client, char = self._client, self._chars.get("2006")
            if client is None or char is None:
                self.log_async("✗ 没连着或没有 2006。")
                return
            frame = time_frame(mode, tz_hours=tz)
            self.log_async(f"时间帧({mode}, 时区{tz:+d}) {frame.hex(' ')}，写 2006……")
            try:
                await self._write(client, char, frame)
                self.log_async("✓ 已写，正常回执。现在看相机时钟变成几点："
                               "看相机显示时间 + 设置里的时区：跟着帧时区变=相机吃帧时区；"
                               "没变=只认相机自己设的时区。")
            except Exception as exc:
                self.log_async(f"⚠ 回执报错（{describe_error(exc)}），帧可能已送达，"
                               "以相机时钟实际变化为准。")
        except Exception as exc:
            self.log_async(f"✗ 时间测试出错：{describe_error(exc)}")
        finally:
            self.post(lambda: self._set_busy(False))

    async def _location_coro(self, lat: float, lon: float) -> None:
        try:
            client, char = self._client, self._chars.get("2007")
            if client is None:
                self.log_async("✗ 没连着，发不了。重新扫描连接。")
                return
            if char is None:
                self.log_async("✗ 服务表里没有 2007，位置没地方写。")
                return
            frame = location_frame(lat, lon)
            try:
                await self._write(client, char, frame)
                self.log_async(f"✓ 测试位置已写进 2007（{len(frame)} 字节，"
                               f"纬度 {lat}，经度 {lon}，时间用现在）。"
                               "现在拍一张，看照片 EXIF 里有没有坐标"
                               "（相机缓存位置约 2 小时，别拖太久）。")
            except asyncio.TimeoutError:
                self.log_async(f"⚠ 位置写了但 {int(WRITE_TIMEOUT)} 秒没等到回执，"
                               "帧可能已送达。拍一张看 EXIF 最准；连接保持。")
            except Exception as exc:
                self.log_async(f"⚠ 位置写入回执报错（{describe_error(exc)}），"
                               "帧可能已送达，拍一张看 EXIF 最准。连接保持。")
        except Exception as exc:
            self.log_async(f"✗ 发测试位置出错：{describe_error(exc)}")
        finally:
            self.post(lambda: self._set_busy(False))

    async def _disconnect_coro(self, reason: str = "", quiet: bool = False) -> None:
        client = self._client
        self._client = None
        self._chars = {}
        self._indicate_queue = None
        if client is not None:
            await self._safe_disconnect(client)
        self.post(self._mark_disconnected)
        if not quiet:
            self.log_async(f"已断开{'（' + reason + '）' if reason else ''}。"
                           "相机重新广播可能要等几秒，再扫描。")
        self.post(lambda: self._set_busy(False))

    @staticmethod
    async def _safe_disconnect(client: Any) -> None:
        try:
            await asyncio.wait_for(client.disconnect(), 5.0)
        except Exception:
            pass


def main() -> int:
    # Windows 高分屏下不声明 DPI 感知，tkinter 会被系统拉伸发糊（要在建窗口之前声明）
    if sys.platform.startswith("win"):
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    Z6PcTool(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
