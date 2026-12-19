# 手环模拟器补丁（m67）

本目录不含模拟器本体，只含一件补丁：给上游
[AstralSightStudios/qemu-miwear](https://github.com/AstralSightStudios/qemu-miwear)
加上小米手环 8 Pro（m67，best1502x）支持。模拟器本体请从上游
仓库取得；固件须由使用者自行准备，本仓库不提供小米固件、
NAND/NOR 镜像或任何设备数据。

## 钉住的上游版本

- 仓库：`https://github.com/AstralSightStudios/qemu-miwear`
- 分支：`dp-1700-exp`
- 提交：`492a2fb92ba83d324858a5c85f732f268d4532fb`

补丁以该提交为基线。其他提交上可能需要手工调整，本项目不
保证可直接套用。

## 补丁内容

`qemu-miwear-m67.patch`（19 个文件，约 1,485 行新增）：

- m67 板型：best1502x 机器配置、电池开路电压表、固件产品名
  识别（旧代 `lchz.watch.*`）、控制台 UART 选择。
- sensor 核执行：Cortex-M 传感器子系统真执行 `vela_sensor.bin`
  （`-M sensor-exec=off` 可关，释放延时可调），含其时钟、
  UART、共享内存与启动握手。
- 蓝牙子系统：best1502x 的 BT 控制器启动事件、LE 广播与扫描
  路径补全、RF 校准序列应答。
- 存储与镜像：256 MB DS35 NAND 几何与缓存列寻址、旧代固件
  镜像头（版本 4.0）、`emu/mknand.py` 的 m67 YAFFS2 镜像生成。
- 时钟与外设：CMU/PMU/DMA/SPI/DSI 的 best1502x 差异，
  SysTick 外部参考时钟。
- `emu/nsh.py`：旧代固件的 NuttX shell 注入（任务结构与
  字面量偏移两代兼容）。

## 构建与运行

```sh
git clone https://github.com/AstralSightStudios/qemu-miwear
cd qemu-miwear
git checkout 492a2fb92ba83d324858a5c85f732f268d4532fb
git apply /path/to/qemu-miwear-m67.patch
mkdir build && cd build
../configure --target-list=arm-softmmu --disable-werror
make -j
```

依赖与平台注意事项以上游 `emu/PROGRESS.md` 为准（QEMU 常规
依赖：meson、ninja、glib、pixman、dtc 等）。

运行须自备 m67 固件目录（`vela_ap.bin` 等）与 NAND 镜像，
从上游仓库根目录使用其 `emu/run.sh`：

```sh
FW=<固件目录> emu/run.sh <输出目录> <秒数>
```

`GUI=1` 开窗口，`NSH=<端口>` 提供 NuttX shell，`BT_PORT=<端口>`
接蓝牙对端（H4 HCI）。参数细节见 `emu/run.sh` 头部说明。

## 能力边界

- 模拟器真执行原厂 AP 与 sensor 固件，适合验证界面、表盘
  加载路径、shell 交互与蓝牙协议逻辑。
- 它不建模真机的电源、看门狗时序、射频与 GNSS。息屏常驻、
  耗电、搜星、真机重启循环一类行为只能在真机上确认；
  模拟器通过不等于真机安全，手环客户端的点击加载、保险丝
  与 LOCKED 设计不因模拟器结果而放宽。
- 补丁中的硬件参数（电压表、时钟、几何）来自对固件行为的
  观察与推断，注释中标明推断处；它们不是小米或芯片厂商的
  官方数据。

## 许可

qemu-miwear 是 QEMU 的分支，整体为 GPL-2.0，各源文件许可
见其文件头与上游 `LICENSE`。本补丁是对该代码的修改，按
**GPL-2.0-or-later** 发布，与被修改文件的许可一致；它不在
本仓库根目录 MIT 的范围内。小米固件与设备数据不在任何许可
范围内，本目录亦不包含。

## 文件

| 文件 | 作用 |
| --- | --- |
| `qemu-miwear-m67.patch` | m67 支持补丁，`git apply` 套用到上述上游提交 |
| `README.md` | 本文 |
