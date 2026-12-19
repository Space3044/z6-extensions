"""电脑当假 Z6：广播尼康 DE00 服务，等蓝牙客户端（手环或本项目
电脑工具）连上来，把它发来的认证、时间、位置与快门约定帧记进
日志并解码。仅用于测试自己的设备。

直接用 WinRT GattServiceProvider（bleak 已经把 winrt 包带进来）。

与真 Z6 的已知差别（判读日志时须记着）：
- 广播名字是电脑名，改不了；本项目客户端认 DE00 的 128 位
  UUID，名字无所谓。IsDiscoverable 与 IsConnectable 同时开启时，
  系统把服务 UUID 放进广播包。
- 默认不放 200b 序列号：记着真相机序列号的客户端会把假序列号
  判为「不是这台相机」而不发业务帧；没有 200b 时直接往下走。
  需要测试序列号路径时用 --serial。
- 2006 默认回成功，真 Z6 可能回 ATT 0x80；加 --att-error-2006
  可模拟后者。
- MTU 与连接参数是 Windows 的，不是相机的。
"""

import argparse
import asyncio
import sys
import uuid
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PC_DIR = HERE.parent
LOCAL_DIR = PC_DIR / "local"
for _d in (HERE, PC_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from fake_proto import LsSecServer, decode_2006, decode_2007  # noqa: E402
from nikon_proto import (  # noqa: E402
    CHAR_2000, CHAR_2002, CHAR_2006, CHAR_2007, SERVICE_DE00, ProtoError,
)

CHAR_200B = CHAR_2000.replace("00002000", "0000200b")
LOGFILE = HERE / "fake-z6.log"


def log(msg):
    line = f"[{datetime.now():%H:%M:%S.%f}"[:-3] + f"] {msg}"
    print(line, flush=True)
    try:
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", default=None,
                    help="放 200b 并报这个序列号（默认不放，见 README）")
    ap.add_argument("--att-error-2006", action="store_true",
                    help="2006 回 ATT 0x80，模拟真 Z6 的回执")
    args = ap.parse_args()

    try:
        from winrt.windows.devices.bluetooth import BluetoothAdapter, BluetoothError
        from winrt.windows.devices.bluetooth.genericattributeprofile import (
            GattCharacteristicProperties as Props,
            GattLocalCharacteristicParameters,
            GattProtectionLevel,
            GattServiceProvider,
            GattServiceProviderAdvertisingParameters,
            GattServiceProviderAdvertisementStatus as AdvStatus,
            GattWriteOption,
        )
        from winrt.windows.foundation import AsyncStatus
        from winrt.windows.storage.streams import Buffer
    except ImportError as e:
        print(f"缺 winrt 包（{e}）。先跑 run.bat，它会装 bleak 把 winrt 带进来。")
        return 1

    try:
        server = LsSecServer(LOCAL_DIR)
    except ProtoError as e:
        print(f"认证材料读不了：{e}")
        return 1
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    chars = {}

    async def win_await(op):
        """PyWinRT 的 IAsyncOperation 转 asyncio（照 bleak 的做法：
        结果在 completed 回调的线程上取）。"""
        fut = loop.create_future()

        def completed(op, status):
            if status == AsyncStatus.COMPLETED:
                result = op.get_results()
                loop.call_soon_threadsafe(
                    lambda: not fut.done() and fut.set_result(result))
            else:
                err = RuntimeError(f"WinRT 异步失败 status={status} "
                                   f"code={getattr(op, 'error_code', '?')}")
                loop.call_soon_threadsafe(
                    lambda: not fut.done() and fut.set_exception(err))

        op.completed = completed
        return await fut

    def to_buffer(data):
        buf = Buffer(len(data))
        buf.length = buf.capacity
        with memoryview(buf) as mv:
            mv[:] = data
        return buf

    async def indicate(data):
        try:
            results = await win_await(chars["2000"].notify_value_async(to_buffer(data)))
            n = len(list(results)) if results is not None else 0
            log(f"  indicate 已发（{n} 个订阅端）")
        except Exception as e:  # noqa: BLE001 - 日志工具，报错照实记
            log(f"  ⚠ indicate 失败：{e}")

    def on_write(name):
        def handler(sender, event_args):
            deferral = event_args.get_deferral()
            op = event_args.get_request_async()

            def completed(op, status):
                try:
                    request = op.get_results()
                    data = bytes(bytearray(request.value))
                    offset = getattr(request, "offset", 0)
                    with_response = request.option == GattWriteOption.WRITE_WITH_RESPONSE
                    if offset:
                        log(f"{name} 写入 offset={offset} len={len(data)}（分片写？）")
                    reply = None
                    if name == "2000":
                        line, reply = server.handle(data)
                        log(line)
                    elif name == "2006":
                        log(decode_2006(data))
                    elif name == "2007":
                        log(decode_2007(data))
                    elif name == "2002":
                        log(f"2002 客户端名字：{data!r}")
                    else:
                        log(f"{name} 写入 {len(data)} 字节：{data.hex(' ')}")
                    if with_response:
                        if name == "2006" and args.att_error_2006:
                            request.respond_with_protocol_error(0x80)
                        else:
                            request.respond()
                    if reply is not None:
                        loop.call_soon_threadsafe(
                            lambda: asyncio.ensure_future(indicate(reply)))
                except Exception as e:  # noqa: BLE001
                    log(f"⚠ 处理 {name} 写入出错：{e!r}")
                finally:
                    deferral.complete()

            op.completed = completed
        return handler

    def on_read(name, value):
        def handler(sender, event_args):
            deferral = event_args.get_deferral()
            op = event_args.get_request_async()

            def completed(op, status):
                try:
                    log(f"{name} 被读，回 {len(value)} 字节")
                    op.get_results().respond_with_value(to_buffer(value))
                except Exception as e:  # noqa: BLE001
                    log(f"⚠ 处理 {name} 读取出错：{e!r}")
                finally:
                    deferral.complete()

            op.completed = completed
        return handler

    def on_subscribed(sender, event_args):
        try:
            clients = list(sender.subscribed_clients)
        except Exception:  # noqa: BLE001
            clients = []
        if not clients:
            log("订阅端没了（手环断开或取消订阅）")
            return
        for c in clients:
            dev = "?"
            try:
                dev = c.session.device_id.id
            except Exception:  # noqa: BLE001
                pass
            log(f"✅ 有设备订阅 2000 indicate：{dev}"
                f" max_pdu={getattr(c, 'max_pdu_size', '?')}")

    async def run():
        adapter = await win_await(BluetoothAdapter.get_default_async())
        if adapter is None:
            log("❌ 没找到蓝牙适配器")
            return 1
        log(f"适配器：BLE={adapter.is_low_energy_supported} "
            f"central={adapter.is_central_role_supported} "
            f"peripheral={adapter.is_peripheral_role_supported}")
        if not adapter.is_peripheral_role_supported:
            log("❌ 这块蓝牙/驱动不支持 peripheral（外设）角色，"
                "假相机无法在这台电脑上广播；换一块支持外设角色的适配器")
            return 1

        result = await win_await(
            GattServiceProvider.create_async(uuid.UUID(SERVICE_DE00)))
        if result.error != BluetoothError.SUCCESS or result.service_provider is None:
            log(f"❌ 建 DE00 服务失败：{result.error}"
                "（DisabledByPolicy=策略禁；蓝牙没开也会这样）")
            return 1
        provider = result.service_provider

        # 属性照真 Z6：2000 读+写+indicate，2002/2006/2007 只写。
        # 2006 不带 write-without-response，客户端按有回执写处理。
        plan = [
            ("2000", CHAR_2000, Props.READ | Props.WRITE | Props.INDICATE),
            ("2002", CHAR_2002, Props.WRITE),
            ("2006", CHAR_2006, Props.WRITE),
            ("2007", CHAR_2007, Props.WRITE),
        ]
        if args.serial:
            plan.append(("200b", CHAR_200B, Props.READ))
        for name, u, props in plan:
            p = GattLocalCharacteristicParameters()
            p.characteristic_properties = props
            p.read_protection_level = GattProtectionLevel.PLAIN
            p.write_protection_level = GattProtectionLevel.PLAIN
            r = await win_await(provider.service.create_characteristic_async(
                uuid.UUID(u), p))
            if r.error != BluetoothError.SUCCESS or r.characteristic is None:
                log(f"❌ 建特征 {name} 失败：{r.error}")
                return 1
            chars[name] = r.characteristic
            if name != "200b":
                r.characteristic.add_write_requested(on_write(name))
        chars["2000"].add_read_requested(on_read("2000", bytes(17)))
        chars["2000"].add_subscribed_clients_changed(on_subscribed)
        if args.serial:
            chars["200b"].add_read_requested(
                on_read("200b", args.serial.encode() + b"\0"))

        provider.add_advertisement_status_changed(
            lambda s, a: log(f"广播状态：{a.status}"))
        adv = GattServiceProviderAdvertisingParameters()
        adv.is_connectable = True
        adv.is_discoverable = True   # 两个都开，系统才把 DE00 UUID 放进广播
        provider.start_advertising(adv)
        log("📡 假 Z6 广播中（名字是电脑名，客户端认 DE00 不认名字）")
        log("现在关掉真相机蓝牙，再让客户端（手环或电脑工具）连接。Ctrl+C 停。")
        log("⚠ 日志含客户端发来的真实坐标，请勿截图或外发。")

        try:
            while True:
                await asyncio.sleep(5)
                # 客户端连上后 Windows 可能停广播；没人订阅又停了就拉回来
                try:
                    if (provider.advertisement_status == AdvStatus.STOPPED
                            and not list(chars["2000"].subscribed_clients)):
                        provider.start_advertising(adv)
                        log("广播停了，已重新拉起")
                except Exception as e:  # noqa: BLE001
                    log(f"⚠ 广播状态检查出错：{e}")
        finally:
            provider.stop_advertising()
            log("已停广播")
        return 0

    try:
        return loop.run_until_complete(run())
    except KeyboardInterrupt:
        print("\n停了。日志在 fake-z6.log")
        return 0


if __name__ == "__main__":
    sys.exit(main())
