"""尼康 Z6 蓝牙协议模块（纯标准库，无蓝牙、无界面）。

电脑端两个工具共用这一份实现：

- 认证（LsSec 四帧）：Blowfish CBC-MAC（IV=01..08、末块 0xff
  填充、只取最后一块；块大端进出）。第一帧为
  [1][本机随机数 X][设备 id Y]，第三帧为 [3][X][应答]，
  第四帧只验形状、相机附带的值直接丢弃。X 取自系统随机数。
- 快门约定帧：本项目相机侧 REMOTE 包识别的 10 字节固定帧。
- 位置帧与时间帧：原厂蓝牙特征的编码，位置百分秒填 0。

认证材料（mac_ctx.bin / table8.bin）由使用者本地自备，本仓库
不提供；设备 id（y.bin）首次运行时在本机随机生成。本模块
不打印、不记录材料内容，也不把它们放进异常信息。
"""

import math
import os
import struct
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "SERVICE_DE00", "CHAR_2000", "CHAR_2002", "CHAR_2006", "CHAR_2007",
    "ProtoError", "MATERIAL_FILES", "LsSecClient", "shutter_frame", "location_frame", "time_frame",
]

_BASE = "3dd4-4255-8d62-6dc7b9bd5561"
SERVICE_DE00 = f"0000de00-{_BASE}"
CHAR_2000 = f"00002000-{_BASE}"   # 认证四帧（写 + indicate）
CHAR_2002 = f"00002002-{_BASE}"   # 客户端名字（本工具目前不用）
CHAR_2006 = f"00002006-{_BASE}"   # 时间；快门约定帧也写这里
CHAR_2007 = f"00002007-{_BASE}"   # 位置


class ProtoError(Exception):
    """协议层错误。信息是中文大白话，绝不含材料或帧内容。"""


_MASK = 0xFFFFFFFF


class _Blowfish:
    """只认预展开的子密钥表（1042 个 32 位字），不做密钥展开。

    认证材料本身就是展开好的表，直接拿它加密。轮结构为标准
    Blowfish：16 轮、撤最后一次交换、再异或 P[16]/P[17]。
    """

    def __init__(self, words):
        if len(words) != 1042:
            raise ProtoError("认证材料里的展开表长度不对")
        self._p = words[:18]
        self._s = (words[18:274], words[274:530],
                   words[530:786], words[786:1042])

    def _f(self, x):
        s = self._s
        return ((((s[0][x >> 24] + s[1][(x >> 16) & 0xFF]) & _MASK)
                 ^ s[2][(x >> 8) & 0xFF]) + s[3][x & 0xFF]) & _MASK

    def encrypt_block(self, block):
        left, right = struct.unpack(">2I", block)
        for i in range(16):
            left ^= self._p[i]
            right ^= self._f(left)
            left, right = right, left
        left, right = right, left
        right ^= self._p[16]
        left ^= self._p[17]
        return struct.pack(">2I", left, right)

    def mac(self, data):
        """CBC-MAC：IV=01..08、尾巴补 0xff、只留末块。"""
        if not data:
            raise ProtoError("内部错误：空数据不能算认证码")
        chain = bytes((1, 2, 3, 4, 5, 6, 7, 8))
        off = 0
        while off < len(data):
            chunk = data[off:off + 8]
            if len(chunk) < 8:
                chunk = chunk + b"\xff" * (8 - len(chunk))
            chain = self.encrypt_block(
                bytes(a ^ b for a, b in zip(chunk, chain)))
            off += 8
        return chain

    def mac24(self, a, b, c):
        return self.mac(a + b + c)


#: 使用者自备的认证材料：(文件名, 字节数)。本仓库不提供这两个文件。
MATERIAL_FILES = (("mac_ctx.bin", 4168), ("table8.bin", 64))


def _read_materials(directory):
    """一次读齐两个材料文件；缺哪个、哪个大小不对，一并说清楚。"""
    directory = Path(directory)
    data, problems = {}, []
    for name, size in MATERIAL_FILES:
        try:
            blob = (directory / name).read_bytes()
        except OSError:
            problems.append(f"缺少 {name}（应为 {size} 字节）")
            continue
        if len(blob) != size:
            problems.append(f"{name} 大小不对（应为 {size} 字节，"
                            f"实际 {len(blob)} 字节）")
            continue
        data[name] = blob
    if problems:
        raise ProtoError(
            "认证材料不齐：" + "；".join(problems)
            + f"。两个文件都应放在 {directory} 目录下"
              "（mac_ctx.bin 4168 字节、table8.bin 64 字节）；"
              "本仓库不提供认证材料，需使用者本地自备")
    return data


def _load_or_create_device_id(directory):
    """本机设备 id（y.bin，8 字节）：没有就随机生成一份并存下。

    它只是这台电脑在认证第一帧里报的 id，不是密钥材料；存下来
    是为了每次运行用同一个 id。删掉 y.bin 即换一个新 id。
    """
    path = Path(directory) / "y.bin"
    try:
        data = path.read_bytes()
    except OSError:
        data = os.urandom(8)
        try:
            with open(path, "xb") as f:
                f.write(data)
        except FileExistsError:            # 并发首次运行，用先写好的那份
            data = path.read_bytes()
        except OSError:
            raise ProtoError(f"无法在 {Path(directory)} 生成本机设备 id "
                             "y.bin，请确认该目录可写") from None
    if len(data) != 8:
        raise ProtoError("本机设备 id y.bin 大小不对（应为 8 字节），"
                         "删掉它重新运行即可自动生成")
    return data


class LsSecClient:
    """认证四帧的本机一侧。一次连接一个实例即可；重连时重新调
    stage1() 也行，它会换新的随机数并把状态清干净。

    用法：发 stage1() 到 2000 → 等 indicate → handle_stage2()
    拿到第三帧发出去 → 等 indicate → parse_stage4() 看过没过。
    """

    def __init__(self, material_dir):
        materials = _read_materials(material_dir)
        ctx = materials["mac_ctx.bin"]
        table = materials["table8.bin"]
        self._y = _load_or_create_device_id(material_dir)
        # 展开表在文件里是小端 32 位字
        self._bf = _Blowfish(struct.unpack("<1042I", ctx))
        self._table = [table[i * 8:(i + 1) * 8] for i in range(8)]
        self._x = None
        self._state = "init"

    def stage1(self) -> bytes:
        """第一帧，17 字节：[1][新随机数 X][设备 id Y]。"""
        self._x = os.urandom(8)
        self._state = "wait2"
        return b"\x01" + self._x + self._y

    def handle_stage2(self, frame: bytes) -> tuple[bytes, int]:
        """吃相机的第二帧，验它、算出第三帧。

        相机从 8 项材料里随机挑一项出题，这边逐项试，中的那项
        就是它挑的；返回 (第三帧 17 字节, 项号 0-7)。
        形状不对或 8 项全不中都抛 ProtoError。
        """
        if self._state != "wait2":
            raise ProtoError("还没发第一帧（或已经处理过第二帧），不能收第二帧")
        frame = bytes(frame)
        if len(frame) != 17 or frame[0] != 2:
            raise ProtoError("收到的不是认证第二帧（长度或帧号不对）")
        cam_nonce, proof = frame[1:9], frame[9:17]
        for idx, entry in enumerate(self._table):
            if self._bf.mac24(entry, cam_nonce, self._x) == proof:
                break
        else:
            raise ProtoError("相机第二帧验不过：8 项材料全不中，"
                             "可能连错了设备或材料不对")
        # 应答把两个随机数换序；中间放 X（相机忽略中间 8 字节）
        answer = self._bf.mac24(self._table[idx], self._x, cam_nonce)
        self._state = "wait4"
        return b"\x03" + self._x + answer, idx

    def parse_stage4(self, frame: bytes) -> bool:
        """看第四帧过没过。形状对（17 字节、帧号 4）就是认证成功。

        不苛求中间 8 字节全零，相机附带的值直接
        丢弃、不返回不打印。形状不对返回 False 且不推进状态，
        调用方可以继续等下一条 indicate。
        """
        if self._state != "wait4":
            raise ProtoError("还没发第三帧，不能收第四帧")
        frame = bytes(frame)
        if len(frame) != 17 or frame[0] != 4:
            return False
        self._state = "done"
        return True


def shutter_frame(cmd: int = 1) -> bytes:
    """2006 快门约定帧，10 字节固定常数（不是密钥）。

    长得像一个 2100-12-31 的时间：时字段就是命令码（1=拍一张），
    分秒 59、尾三字节全 0。命令码只能 0-23（相机校验器把时限在
    这个范围）。前提是相机卡上有 REMOTE 包且遥控快门为 ON，
    否则这帧会落到原厂时间处理、可能把相机时钟改到 2100 年
    ——调用方负责在发送前提醒使用者。
    """
    if not isinstance(cmd, int) or isinstance(cmd, bool) or not 0 <= cmd <= 23:
        raise ProtoError("命令码只能是 0-23 的整数（它占的是时间帧的时字段）")
    return bytes((0x34, 0x08, 0x0C, 0x1F, cmd, 0x3B, 0x3B, 0x00, 0x00, 0x00))


def _encode_coord(microdeg, is_lat):
    """十进制度（微度）转原厂位置帧的度/分编码，整数运算（含取整）。"""
    limit = 90_000_000 if is_lat else 180_000_000
    if abs(microdeg) > limit:
        raise ProtoError("纬度只能在 -90 到 90 之间" if is_lat
                         else "经度只能在 -180 到 180 之间")
    direction = (b"S" if microdeg < 0 else b"N") if is_lat else \
                (b"W" if microdeg < 0 else b"E")
    total = (abs(microdeg) * 3 + 2) // 5      # 单位：1e-4 分
    deg, rem = divmod(total, 600_000)
    if deg > (90 if is_lat else 180) or (deg == (90 if is_lat else 180) and rem):
        raise ProtoError("坐标超出范围")
    return direction + bytes((deg, rem // 10_000,
                              (rem % 10_000) // 100, rem % 100))


def location_frame(lat: float, lon: float, when=None,
                   alt_m: float = 0, sats: int = 0) -> bytes:
    """2007 位置帧，41 字节，原厂位置特征的编码。

    lat/lon 是十进制度（南纬、西经为负）。when=None 用当前 UTC；
    也可以给 datetime（带时区的会换算成 UTC，不带的按 UTC 读）
    或 epoch 秒数。百分秒恒填 0。高度取整到米，
    卫星数 0-255（相机校验器不查这两项的合理性，填 0 也行）。
    """
    for name, value in (("纬度", lat), ("经度", lon), ("高度", alt_m)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise ProtoError(f"{name}不是一个正常数字")
    if not isinstance(sats, int) or isinstance(sats, bool) or not 0 <= sats <= 255:
        raise ProtoError("卫星数只能是 0-255 的整数")
    alt = round(alt_m)
    if abs(alt) > 0xFFFF:
        raise ProtoError("高度超出帧里能装的范围")

    if when is None:
        moment = datetime.now(timezone.utc)
    elif isinstance(when, datetime):
        moment = when.astimezone(timezone.utc) if when.tzinfo else \
            when.replace(tzinfo=timezone.utc)
    elif isinstance(when, (int, float)) and not isinstance(when, bool):
        try:
            moment = datetime.fromtimestamp(when, timezone.utc)
        except (OverflowError, OSError, ValueError):
            raise ProtoError("给的时间不在正常范围内") from None
    else:
        raise ProtoError("when 只能是 None、datetime 或 epoch 秒数")
    if not 2000 <= moment.year <= 2099:
        raise ProtoError("位置帧的时间只能在 2000-2099 年之间")

    frame = bytearray(41)
    frame[0:2] = b"\x7f\x00"                  # 帧头 0x007F 小端
    frame[2:7] = _encode_coord(round(lat * 1_000_000), True)
    frame[7:12] = _encode_coord(round(lon * 1_000_000), False)
    frame[12] = sats
    frame[13:14] = b"M" if alt < 0 else b"P"
    struct.pack_into("<H", frame, 14, abs(alt))
    struct.pack_into("<H", frame, 16, moment.year)
    frame[18:24] = bytes((moment.month, moment.day, moment.hour,
                          moment.minute, moment.second, 0))
    frame[24] = 1                             # 有效标志
    frame[25:31] = b"WGS-84"
    return bytes(frame)


def time_frame(mode="utc", tz_hours=8, tz_minutes=0, when=None) -> bytes:
    """2006 正常时间帧，10 字节。

    相机按 UTC 读年月日时分秒，再按帧尾的时区（夏令时标志、
    时区时 s8、时区分）换算显示时间，正常使用选 "utc"。
    "local" 把本地时间填进年月日时分秒字段，仅供对照测试，
    相机时钟会因此偏一个时区量，可再发一笔 "utc" 或手动改回。
    电脑时间不在 2025-2035 年之间时拒绝生成，避免把明显错误
    的时钟写进相机。
    """
    if mode not in ("utc", "local"):
        raise ProtoError("mode 只能是 utc 或 local")
    if not -23 <= tz_hours <= 23 or not 0 <= tz_minutes <= 59:
        raise ProtoError("时区超出帧范围")
    moment = when or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    if mode == "local":
        from datetime import timedelta
        offset = abs(tz_hours) * 60 + tz_minutes
        if tz_hours < 0:
            offset = -offset
        moment = moment + timedelta(minutes=offset)
    if not 2025 <= moment.year <= 2035:
        raise ProtoError("电脑时间不合理，不发")
    return struct.pack("<HBBBBBBbB", moment.year, moment.month, moment.day,
                       moment.hour, moment.minute, moment.second,
                       0, tz_hours, tz_minutes)
