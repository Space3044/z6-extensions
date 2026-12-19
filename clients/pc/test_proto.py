#!/usr/bin/env python3
"""nikon_proto 自测：python3 test_proto.py 直接跑。

不连蓝牙、不碰相机。认证测试默认使用合成材料（合成密钥的
预展开表加合成出题表，写在临时目录），无真实材料也能完整
运行；local/ 下两个真实材料文件都在时，末尾另外跑一轮
真实材料的双角色认证，缺任何一个则打印 SKIP 并说明。输出
只有过/不过，绝不打印材料和认证帧。
"""
import base64
import struct
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import nikon_proto as proto
from nikon_proto import (LsSecClient, ProtoError, location_frame,
                         shutter_frame, time_frame)

FAILED = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILED.append(name)


def raises(fn):
    try:
        fn()
    except ProtoError:
        return True
    return False


# ---------------------------------------------------------------- UUID
check("UUID 形状", proto.SERVICE_DE00 == "0000de00-3dd4-4255-8d62-6dc7b9bd5561"
      and proto.CHAR_2000.startswith("00002000-")
      and proto.CHAR_2002.startswith("00002002-")
      and proto.CHAR_2006.startswith("00002006-")
      and proto.CHAR_2007.startswith("00002007-")
      and all(u == u.lower() and len(u) == 36 for u in (
          proto.SERVICE_DE00, proto.CHAR_2000, proto.CHAR_2002,
          proto.CHAR_2006, proto.CHAR_2007)))

# ------------------------------------------------- 合成向量（公开测试数据）
# 下面是合成密钥 00 01 .. 07 的预展开表（测试夹具），是公开测试数据、不是任何设备的认证材料。期望值
# 为该合成表下三组 MAC（24 字节全零 / 13 字节补 0xff / 8 字节）。
_SYNTH_CTX = base64.b64decode(
    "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"
    "yyY5upqXaSnZ6g=="
)
_bf = proto._Blowfish(struct.unpack("<1042I", _SYNTH_CTX))
check("合成向量 MAC 24 字节全零",
      _bf.mac(bytes(24)).hex() == "83e7b7b3c646deb3")
check("合成向量 MAC 13 字节（尾巴补 0xff）",
      _bf.mac(bytes(range(13))).hex() == "5250c451a1cb1997")
check("合成向量 MAC 8 字节",
      _bf.mac(bytes(range(8))).hex() == "53785e144cdcc6a0")

# ------------------------------------------------- 认证双角色，8 项全试
# 合成材料目录：合成展开表 + 合成出题表（8 项互不相同）。
# y.bin 不预置，顺带验首次运行自动生成。
_TMP = tempfile.TemporaryDirectory()
SYNTH = Path(_TMP.name)
(SYNTH / "mac_ctx.bin").write_bytes(_SYNTH_CTX)
(SYNTH / "table8.bin").write_bytes(
    bytes((i * 37 + 11) & 0xFF for i in range(64)))
_y1 = LsSecClient(SYNTH).stage1()[9:17]
check("y.bin 首次运行自动生成（8 字节）且之后保持不变",
      (SYNTH / "y.bin").stat().st_size == 8
      and LsSecClient(SYNTH).stage1()[9:17] == _y1)

# 测试里扮相机：挑第 idx 项出题，看本机能不能认出项号、应答对不对、
# 第四帧认不认。用模块内部 MAC 和合成材料（仅内存，不打印）。
for idx in range(8):
    client = LsSecClient(SYNTH)
    f1 = client.stage1()
    assert len(f1) == 17 and f1[0] == 1
    x = f1[1:9]
    cam_nonce = bytes((idx * 31 + i * 17 + 3) & 0xFF for i in range(8))
    proof = client._bf.mac24(client._table[idx], cam_nonce, x)
    f3, got = client.handle_stage2(b"\x02" + cam_nonce + proof)
    # 相机一侧验第三帧：中间是 X，应答是换序后的 MAC
    want = client._bf.mac24(client._table[idx], x, cam_nonce)
    ok = (got == idx and len(f3) == 17 and f3[0] == 3
          and f3[1:9] == x and f3[9:17] == want)
    # 第四帧：相机形态 [4][全零][相机的值]，这里用合成值
    ok = ok and client.parse_stage4(b"\x04" + bytes(8) + b"\x11" * 8) is True
    check(f"认证双角色 第 {idx} 项", ok)

_c = LsSecClient(SYNTH)
check("每次 stage1 换新随机数", _c.stage1()[1:9] != _c.stage1()[1:9])
check("重连可直接重新 stage1", len(_c.stage1()) == 17)

# ------------------------------------------------------------- 错误分支
with tempfile.TemporaryDirectory() as tmp:
    try:
        LsSecClient(tmp)
        _msg = ""
    except ProtoError as exc:
        _msg = str(exc)
    check("缺材料报错且同时点名两个文件与大小",
          "mac_ctx.bin" in _msg and "4168" in _msg
          and "table8.bin" in _msg and "64" in _msg)
    check("缺材料时不生成 y.bin", not Path(tmp, "y.bin").exists())
    Path(tmp, "mac_ctx.bin").write_bytes(b"\x00" * 10)
    Path(tmp, "table8.bin").write_bytes(b"\x00" * 64)
    check("材料大小不对报错", raises(lambda: LsSecClient(tmp)))
    Path(tmp, "mac_ctx.bin").write_bytes(_SYNTH_CTX)
    Path(tmp, "y.bin").write_bytes(b"\x00" * 3)
    check("y.bin 大小不对报错", raises(lambda: LsSecClient(tmp)))

_c = LsSecClient(SYNTH)
check("没发第一帧就收第二帧报错",
      raises(lambda: _c.handle_stage2(b"\x02" + bytes(16))))
check("没发第三帧就收第四帧报错",
      raises(lambda: _c.parse_stage4(b"\x04" + bytes(16))))
_c.stage1()
check("第二帧长度不对报错", raises(lambda: _c.handle_stage2(b"\x02" + bytes(8))))
check("第二帧帧号不对报错", raises(lambda: _c.handle_stage2(b"\x09" + bytes(16))))
check("第二帧 8 项全不中报错",
      raises(lambda: _c.handle_stage2(b"\x02" + bytes(16))))

_c = LsSecClient(SYNTH)
_f1 = _c.stage1()
_nonce = b"\x2a" * 8
_c.handle_stage2(b"\x02" + _nonce
                 + _c._bf.mac24(_c._table[0], _nonce, _f1[1:9]))
check("第四帧形状不对返回 False 且可继续等",
      _c.parse_stage4(b"\x04" + bytes(4)) is False
      and _c.parse_stage4(b"\x07" + bytes(16)) is False
      and _c.parse_stage4(b"\x04" + bytes(16)) is True)

# ----------------------------------------------------------- 快门约定帧
# 本项目公开的固定约定帧，逐字节断言（这帧不是秘密）
check("快门约定帧逐字节为公开常数",
      shutter_frame() == bytes((0x34, 0x08, 0x0C, 0x1F, 0x01,
                                0x3B, 0x3B, 0x00, 0x00, 0x00)))
check("换命令只换时字段",
      shutter_frame(2)[4] == 2
      and shutter_frame(2)[:4] + shutter_frame(2)[5:]
      == shutter_frame(1)[:4] + shutter_frame(1)[5:])
check("命令码越界报错", raises(lambda: shutter_frame(24))
      and raises(lambda: shutter_frame(-1)))

# --------------------------------------------------------------- 位置帧
# 期望帧：北京地标（公开坐标）、2026-12-18 03:16:56 UTC、卫星 0、高度 0
_WANT = bytes((
    0x7F, 0x00, 0x4E, 0x27, 0x36, 0x19, 0x14, 0x45, 0x74, 0x17, 0x54,
    0x28, 0x00, 0x50, 0x00, 0x00, 0xEA, 0x07, 0x0C, 0x12, 0x03, 0x10,
    0x38, 0x00, 0x01, 0x57, 0x47, 0x53, 0x2D, 0x38, 0x34, 0x00,
    0, 0, 0, 0, 0, 0, 0, 0, 0))
_f = location_frame(39.9042, 116.3974, when=1797563816)
check("北京地标位置帧 41 字节且和期望帧逐字节一致",
      len(_f) == 41 and len(_WANT) == 41 and _f == _WANT)


def decode(frame, off):
    """把帧里一个坐标解回十进制度（带符号）。"""
    direction = chr(frame[off])
    deg, minute, hi, lo = frame[off + 1:off + 5]
    value = deg + (minute + (hi * 100 + lo) / 10_000) / 60
    return -value if direction in "SW" else value


check("北京地标解回 39.9042/116.3974",
      abs(decode(_f, 2) - 39.9042) < 1e-5
      and abs(decode(_f, 7) - 116.3974) < 1e-5)

for name, lat, lon, dirs in (
        ("悉尼 南/东", -33.8688, 151.2093, b"SE"),
        ("纽约 北/西", 40.7128, -74.0060, b"NW"),
        ("里约 南/西", -22.9068, -43.1729, b"SW"),
        ("零点", 0.0, 0.0, b"NE"),
        ("极点/日期线", 90.0, 180.0, b"NE"),
        ("南极/西经界", -90.0, -180.0, b"SW")):
    f = location_frame(lat, lon, when=1797563816)
    check(f"半球 {name}",
          f[2:3] + f[7:8] == dirs
          and abs(decode(f, 2) - lat) < 1e-5
          and abs(decode(f, 7) - lon) < 1e-5)

_f = location_frame(39.9042, 116.3974, when=1797563816, alt_m=-12.4, sats=9)
check("负高度/卫星数", _f[12] == 9 and _f[13:14] == b"M"
      and struct.unpack_from("<H", _f, 14)[0] == 12)
check("带时区 datetime 换算 UTC（北京时间 11:16:56 = UTC 03:16:56）",
      location_frame(39.9042, 116.3974, when=datetime(
          2026, 12, 18, 11, 16, 56,
          tzinfo=timezone(timedelta(hours=8)))) == _WANT)
check("不带时区 datetime 按 UTC 读",
      location_frame(39.9042, 116.3974,
                     when=datetime(2026, 12, 18, 3, 16, 56)) == _WANT)
_now = location_frame(39.9042, 116.3974)
check("when=None 用当前 UTC、百分秒 0",
      struct.unpack_from("<H", _now, 16)[0] == datetime.now(timezone.utc).year
      and _now[23] == 0 and _now[24] == 1 and _now[25:31] == b"WGS-84")
check("坐标/卫星越界报错",
      raises(lambda: location_frame(91, 0))
      and raises(lambda: location_frame(0, -181))
      and raises(lambda: location_frame(float("nan"), 0))
      and raises(lambda: location_frame(0, 0, sats=256))
      and raises(lambda: location_frame(0, 0, when=datetime(1999, 1, 1))))

# --------------------------------------------------------------- 时间帧
_T = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
check("时间帧 UTC 形字段与时区尾",
      time_frame("utc", 8, 0, when=_T)
      == struct.pack("<HBBBBBBbB", 2026, 12, 18, 12, 0, 0, 0, 8, 0))
check("时间帧本地形 +8 前移 8 小时",
      time_frame("local", 8, 0, when=_T)[4] == 20)
check("时间帧本地形 -3:30 后移 3 小时 30 分（分钟带符号）",
      time_frame("local", -3, 30, when=_T)[4:6] == bytes((8, 30)))
check("时间帧拒绝不合理年份与模式",
      raises(lambda: time_frame("utc", 8, 0, when=datetime(
          2020, 1, 1, tzinfo=timezone.utc)))
      and raises(lambda: time_frame("x")))

# --------------------------------------------- 真实材料（可选，缺则 SKIP）
_REAL = HERE / "local"
_missing = [n for n, _ in proto.MATERIAL_FILES
            if not (_REAL / n).is_file()]
if _missing:
    print(f"SKIP 真实材料双角色认证：local/ 缺 {'、'.join(_missing)}"
          "（合成材料部分已完整覆盖协议逻辑；真实材料由使用者"
          "本地自备，本仓库不提供）")
else:
    _ok = True
    for idx in range(8):
        _c = LsSecClient(_REAL)
        _f1 = _c.stage1()
        _nonce = bytes((idx * 13 + i * 7 + 1) & 0xFF for i in range(8))
        _f3, _got = _c.handle_stage2(
            b"\x02" + _nonce
            + _c._bf.mac24(_c._table[idx], _nonce, _f1[1:9]))
        _ok = _ok and _got == idx and _c.parse_stage4(b"\x04" + bytes(16))
    check("真实材料双角色认证 8 项", _ok)

print()
if FAILED:
    print(f"FAILED: {len(FAILED)} 项不过")
    sys.exit(1)
print("ALL PASS")
