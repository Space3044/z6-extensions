#!/usr/bin/env python3
"""假相机协议层自测：python3 fake-camera/test_fake.py 直接跑。

无蓝牙、无真实材料：合成材料（确定性伪随机展开表与出题表，
写在临时目录）下，客户端对假相机走完认证四帧，另验错误应答
被拒、不同设备 id 的客户端照样放行，以及时间/位置/约定帧
解码往返。Windows 蓝牙层不在本测试范围内。
"""
import hashlib
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _d in (HERE, HERE.parent):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))
from fake_proto import LsSecServer, decode_2006, decode_2007  # noqa: E402
from nikon_proto import (  # noqa: E402
    LsSecClient, location_frame, shutter_frame, time_frame,
)


def synth_dir(root, name, device_id=None):
    """一份合成材料目录；展开表与出题表固定，设备 id 可指定。"""
    d = Path(root) / name
    d.mkdir()
    (d / "mac_ctx.bin").write_bytes(
        hashlib.shake_256(b"synthetic test fixture, not material").digest(4168))
    (d / "table8.bin").write_bytes(
        bytes((i * 37 + 11) & 0xFF for i in range(64)))
    if device_id is not None:
        (d / "y.bin").write_bytes(device_id)
    return d


with tempfile.TemporaryDirectory() as tmp:
    home = synth_dir(tmp, "home")           # y.bin 首次运行自动生成
    other = synth_dir(tmp, "other", device_id=b"\xa5" * 8)

    # 认证 30 轮（随机出题项），每轮客户端必须验过第二、四帧
    idxs = set()
    for _ in range(30):
        srv, cli = LsSecServer(home), LsSecClient(home)
        line, f2 = srv.handle(cli.stage1())
        assert f2 and "与本机电脑客户端相同" in line, line
        f3, idx = cli.handle_stage2(f2)
        idxs.add(idx)
        line, f4 = srv.handle(f3)
        assert f4 and "认证成功" in line, line
        assert cli.parse_stage4(f4)

    # 不同设备 id（手环等其他客户端）：照样出题、照样放行
    srv, cli = LsSecServer(home), LsSecClient(other)
    line, f2 = srv.handle(cli.stage1())
    assert f2 and "与本机电脑客户端不同" in line, line
    f3, _ = cli.handle_stage2(f2)
    line, f4 = srv.handle(f3)
    assert f4 and cli.parse_stage4(f4), line

    # 坏应答必须被拒；没收第一帧就来第三帧也不回
    srv, cli = LsSecServer(home), LsSecClient(home)
    _, f2 = srv.handle(cli.stage1())
    f3, _ = cli.handle_stage2(f2)
    bad = f3[:9] + bytes([f3[9] ^ 1]) + f3[10:]
    line, f4 = srv.handle(bad)
    assert f4 is None and "验不过" in line
    line, reply = LsSecServer(home).handle(b"\x03" + bytes(16))
    assert reply is None

print("auth ok, idx seen", sorted(idxs))
print(decode_2006(shutter_frame(1)))
assert "快门约定帧" in decode_2006(shutter_frame(1))
now = datetime(2026, 12, 18, 12, 20, 44, tzinfo=timezone.utc)
for tz in ((8, 0), (5, 30), (-3, 30)):
    line = decode_2006(time_frame("utc", *tz, when=now), now=now)
    print(line)
    assert "时间同步" in line and "差 +0.0 秒" in line
line = decode_2007(location_frame(39.9042, 116.3974, when=now, sats=12))
print(line)
assert "39.904" in line and "116.397" in line and "卫星 12" in line
line = decode_2007(location_frame(-33.8688, 151.2093, when=now))
print(line)
assert "-33.868" in line
print(decode_2006(b"\x01\x02"))
print(decode_2007(bytes(20)))
print("ALL PASS（合成材料；真实材料不在本测试范围内）")
