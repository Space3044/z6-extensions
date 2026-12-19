"""假相机的纯协议层（无蓝牙，可在任意系统上测试）。

认证相机一侧：收第一帧 -> 随机挑 8 项材料之一出题发第二帧 ->
验第三帧应答 -> 发第四帧。材料与 MAC 复用上一级目录共用的
nikon_proto，不另抄一份。日志文案绝不含随机数、材料或认证帧
内容；时间、位置与快门约定帧照实解码——位置是客户端发来的
真实坐标，日志只应留在自己的电脑上。
"""

import os
import struct
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_PC_DIR = Path(__file__).resolve().parent.parent
if str(_PC_DIR) not in sys.path:
    sys.path.insert(0, str(_PC_DIR))

from nikon_proto import LsSecClient  # noqa: E402


class LsSecServer:
    """一台假相机的认证状态。每次 stage1 自动重开一轮。"""

    def __init__(self, material_dir):
        client = LsSecClient(material_dir)
        self._bf = client._bf          # 同一套展开表
        self._table = client._table    # 8 项出题材料
        self._y = client._y
        self._x = self._c = None
        self._idx = None

    def handle(self, frame):
        """吃 2000 的一笔写入，返回 (日志行, 要 indicate 的帧或 None)。"""
        frame = bytes(frame)
        if len(frame) != 17:
            return f"2000 收到 {len(frame)} 字节，不是 17 字节认证帧", None
        if frame[0] == 1:
            self._x = frame[1:9]
            self._c = os.urandom(8)
            self._idx = os.urandom(1)[0] % 8
            y_ok = frame[9:17] == self._y
            f2 = (b"\x02" + self._c
                  + self._bf.mac24(self._table[self._idx], self._c, self._x))
            who = ("与本机电脑客户端相同" if y_ok
                   else "与本机电脑客户端不同（手环等其他客户端本就不同）")
            return (f"认证 stage1 收到，设备 id {who}，"
                    f"出题项 {self._idx}，发 stage2"), f2
        if frame[0] == 3:
            if self._x is None:
                return "没收到 stage1 就来 stage3，不回", None
            want = self._bf.mac24(self._table[self._idx], self._x, self._c)
            if frame[9:17] != want:
                return "认证 stage3 应答验不过！不发 stage4", None
            mid = "中间=X" if frame[1:9] == self._x else "中间不是 X（相机忽略，无妨）"
            self._x = None
            # stage4 形状：[4][8 个 0][8 字节 ASCII]，客户端只验形状、丢弃内容
            return f"认证 stage3 验过（{mid}），发 stage4 —— 认证成功", \
                b"\x04" + bytes(8) + b"12345678"
        return f"2000 收到帧号 {frame[0]}，不认识", None


def decode_2006(frame, now=None):
    """2006 一笔写入 -> 中文一行。2100 年=快门约定帧，否则按时间帧解。"""
    frame = bytes(frame)
    if len(frame) != 10:
        return f"2006 收到 {len(frame)} 字节（应为 10）：{frame.hex(' ')}"
    year, mo, d, h, mi, s, dst, tzh, tzm = struct.unpack("<HBBBBBBbB", frame)
    if year == 2100:
        return (f"📸 快门约定帧 cmd={h}（{year}-{mo:02d}-{d:02d} "
                f"{mi}:{s} 尾 {dst} {tzh} {tzm}）原始 {frame.hex(' ')}")
    try:
        utc = datetime(year, mo, d, h, mi, s, tzinfo=timezone.utc)
    except ValueError:
        return f"2006 时间字段不合法：{frame.hex(' ')}"
    off_min = abs(tzh) * 60 + tzm
    if tzh < 0:
        off_min = -off_min
    local = utc + timedelta(minutes=off_min)
    now = now or datetime.now(timezone.utc)
    diff = (utc - now).total_seconds()
    sign = "+" if off_min >= 0 else "-"
    return (f"🕐 时间同步 UTC {utc:%Y-%m-%d %H:%M:%S} 时区 {sign}"
            f"{abs(off_min)//60}:{abs(off_min)%60:02d} 夏令时 {dst}"
            f" -> 相机应显示 {local:%Y-%m-%d %H:%M:%S}"
            f"，与电脑差 {diff:+.1f} 秒")


def _coord(b):
    direction = chr(b[0])
    deg = b[1]
    minutes = b[2] + b[3] / 100 + b[4] / 10000
    value = deg + minutes / 60
    if direction in "SW":
        value = -value
    return direction, value


def decode_2007(frame):
    """2007 位置帧 -> 中文一行（真坐标，只留自家电脑）。"""
    frame = bytes(frame)
    if len(frame) != 41:
        return f"2007 收到 {len(frame)} 字节（应为 41）：{frame.hex(' ')}"
    head = struct.unpack_from("<H", frame, 0)[0]
    ns, lat = _coord(frame[2:7])
    ew, lon = _coord(frame[7:12])
    sats = frame[12]
    alt = struct.unpack_from("<H", frame, 14)[0]
    if chr(frame[13]) == "M":
        alt = -alt
    year = struct.unpack_from("<H", frame, 16)[0]
    mo, d, h, mi, s, cs = frame[18:24]
    valid = frame[24]
    datum = frame[25:31].decode("ascii", "replace")
    tail = frame[31:]
    line = (f"📍 位置 {lat:.6f} {ns}, {lon:.6f} {ew} 卫星 {sats} 高度 {alt}m"
            f" UTC {year}-{mo:02d}-{d:02d} {h:02d}:{mi:02d}:{s:02d}.{cs:02d}"
            f" 有效 {valid} {datum}")
    if head != 0x7F:
        line += f" ⚠帧头 {head:#x} 不是 0x7f"
    if any(tail):
        line += f" ⚠尾部非零 {tail.hex(' ')}"
    return line
