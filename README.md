# z6-extensions — Nikon Z6 自有扩展系统

为 Nikon Z6 增加原厂没有的功能：刷入一次修改过的固件（通用加载器与公共接口），此后功能以独立文件放在存储卡上，放上即启用、删掉即移除，无须为每个功能重新刷机。

未经 Nikon 认证，与 Nikon 无任何关系。仅适用于 **Nikon Z6、固件 C 3.80**。刷机有使相机无法开机的可能，先读「风险与恢复」。

当前批次 `release-8c77cba8`（2026-12-21，resident `0x237d3fd2`；`EG162080.BIN` 34,815,510 字节，SHA-256 `8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c`）。只刷现行批次，固件与功能包不得混批。

本仓库只有源码与文档：不含 Nikon 固件、密钥与蓝牙认证材料。已发布的成品见 <https://z6.onfoyo.de5.net/>。

## 功能

逐包用法与限制见 [`packages/README.md`](packages/README.md)。

| 功能 | 内容 |
| --- | --- |
| SLOW v8 扩展曝光 | 快门过 30 秒后增加 60–900 秒十档再到 Bulb/Time，实曝与 EXIF 为真实秒数；肩屏倒计时；开关记住状态 |
| SOUND v9 快门声 | 卡上自备 WAV（5 槽、五档音量、列表预览）；长曝光开始与结束各一声；原厂间隔拍摄进行中或暂停时自动静音、结束恢复。包内不含音频 |
| GRID v5 辅助线与画幅 | 2×2／3×3／4×4／0.618 辅助线；21:9、65:25、4:3、2.35:1 画幅框与框外遮挡；裁切标记默认开：画幅开着拍 NEF，裁切框在照片元数据生成时写入内嵌 XMP（RAW 不动，Lightroom／ACR 导入按比例显示且可恢复；连拍与拍完立刻关机均保留）。JPEG 不标；与像素变化同时开时 4／16 张每张也带裁切标记，8／32 张不生效 |
| JOY v3 摇杆操作 | 主菜单与回放中以副选择器移动与确认 |
| PIXEL v57 像素变化拍摄 | 防抖微移自动拍 4／8／16／32 张 NEF，机内标定、写入组标记，合成在电脑端（[`tools/pixel-merge-pc/`](tools/pixel-merge-pc/)） |
| AF v25 对焦扩展 | 手动对焦距离、AF-C 绿框与增强、3D 跟踪、宽区域侦测（拍照、默认关、跟随原厂 a4，一个开关同时管宽区域 (S) 与 (L)；框内主体显示主体框且对焦以该主体为目标，无合格主体回原厂宽区域对焦，视频原厂）、陷阱对焦、自动拍摄（宽 S／L 下主体只认框内、目标区域即区域框，值列 AF-S／AF-L）。不自做识别模型，视频不插手 |
| REMOTE v11 遥控快门 | 相机侧蓝牙广播与认证放行，客户端经约定帧触发快门、连发排队，并可推送位置与时间；手环与电脑客户端在 [`clients/`](clients/) |
| LAMP v1 存储卡指示灯 | 机背绿灯开关，默认开、记住状态。关后应先关机再拔卡 |
| DEMO v4 示范包 | 仅源码保留的开发者样板：一行菜单与 HUD 横幅十档几何、字号演示；不进发布包或成品包，日常不要放卡 |

固件本体的静态内容（无功能包亦在）：简体字库 867 字扩至 3900 字、第八页签菜单页与芯片图标、照片斑马纹、焦距显示与实时刷新、取景横幅。

机制参考 WonderLantern（Z30／Z6／Z7 宽区域侦测）与 JKWTCN/z7ii-extensions 的已验证做法，经本项目自己的加载器实现，不移植其核心；地址与数值均按 Z6 实测。

## 架构

固件侧（[`loader/`](loader/)）在原厂主程序的代码空洞中写入加载器与宿主接口：菜单、肩屏、音频、输入、慢门档位、网格、横幅、指示灯、宽区域侦测接触点（取景灰度帧在 AF 包内，见其说明）。开机扫描存储卡 `Z6\*.PATCH`（至多 16 个），逐包校验后加载，结果写 `Z6\WL.LOG`；坏包不阻断其余包。FAT32 与 exFAT 存储卡均支持：原厂文件服务在 FAT 上只交付 8.3 短文件名（`AF.PATCH` 枚举为 `AF.PAT`），扫描同时接受短名并按枚举到的名字打开，包身份由包内 META 与校验决定、不靠文件名；`WL.LOG` 在 FAT32 上因此打印短名。加载无固定延时：每 100 毫秒轮询，界面就绪且卡就绪即加载，5 秒后只看卡。细节见 [`loader/FIRMWARE.md`](loader/FIRMWARE.md)。

功能包（[`packages/`](packages/)）互相独立，只放需要的；包不在或开关关闭时为原厂行为。日常八包与仅源码保留的 DEMO 示范包均不含 Nikon 代码；DEMO 不进成品包、日常不要放卡。固件与功能包必须同批次（resident 指纹绑定），混批的包会被拒绝。

规模：70 处钩子、28 处数据差异、8 个代码空洞，另加字库尾巴，全部登记并审计。地址为 C 3.80 硬编码带原字节断言，其他版本构建时即失败。

## 要求

- Nikon Z6，固件 C 3.80；其他机型与版本不支持。
- 存储卡 FAT32 或 exFAT（Z6 机内格式化 32 GB 及以下为 FAT32、更大容量为 exFAT）；FAT12/16 不在支持范围内。限制：FAT32 短名支持已实现，但尚未在真机上验证；日常使用优先 exFAT，FAT32 卡上出现加载异常时先换 exFAT 卡复测。配置文件、标定表与日志本就是 8.3 短名，可在两种存储卡之间原样搬移。
- 官方固件自备：Z6 C 3.80 [中文](https://downloadcenter.nikonimglib.com/zh-cn/download/fw/557.html)、[英文](https://downloadcenter.nikonimglib.com/en/download/fw/557.html)；Z30 C 1.20 [英文](https://downloadcenter.nikonimglib.com/en/download/fw/556.html)（字库 12 个字构建时现场读取）。只认 [`firmware/README.md`](firmware/README.md) 的大小和 SHA-256。
- Python 3.12；GRID、PIXEL、AF、REMOTE 四包另需 clang、ld.lld 与 nm（逐字节一致为 23.1.8，其余四包与 DEMO 源码构建不受影响）。

## 路径一：直接使用

自备官方固件、在本机生成；已发布的成品见 <https://z6.onfoyo.de5.net/>。完整步骤见 [`tools/host-builder/README.md`](tools/host-builder/README.md)，概要：

1. 下载 Z6 C 3.80 与 Z30 C 1.20，核对校验值。原厂 `Z_6_0380.bin` 是唯一的恢复文件，刷机前必须备好。
2. 取得 Z6 主程序（EG）。本仓库不提供解密工具或密钥；公开路线为 WonderLantern 的 [nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)（GPL-3.0），从自备的若干官方镜像恢复容器表（另需 NumPy），解密后取出 `eg` 模块并核对哈希。本项目实际所用的四个镜像见 [`firmware/README.md`](firmware/README.md)。恢复出的表文件不应上传或分享。
3. `tools/host-builder/build_host.py` 一条命令生成固件，并与现行批次逐字节比对，不一致拒绝写出。产物 `EG162080.BIN` 可直接经相机升级流程刷入。
4. 功能包按 [`packages/README.md`](packages/README.md) 构建。
5. 刷机与上卡按 [`releases/README.md`](releases/README.md)：核对校验值，刷入后不插卡开机确认无 Err，放入本批需要的包，开机看 `WL.LOG` 各包应为 `S=01`。

这仍需命令行，不是开箱即用的消费级安装。无法取得 EG 者只能阅读源码与文档。

## 路径二：研究与构建

先构建 loader，功能包再读取其清单打包，顺序不可颠倒：

```sh
cd loader && pip install -r requirements.txt
python3 src/build_release.py \
  --stock-eg /path/eg1620_038000.bi \
  --z30-firmware /path/Z_30_0120.bin \
  --out-dir build
cd ../packages
pip install -r requirements.txt
python3 build_packages.py --stock-eg /path/eg1620_038000.bi --out-dir build
```

参数、测试与契约见各目录文档。干净重建应与 [`releases/release-8c77cba8/SHA256SUMS`](releases/release-8c77cba8/SHA256SUMS) 相符（例外见 releases 说明）；不符先查明原因，不得改清单迁就产物。

新功能先读 [`packages/REGISTRY.md`](packages/REGISTRY.md) 与 [`loader/FIRMWARE.md`](loader/FIRMWARE.md) 的资源总账，模板看 `packages/demo/`。

## 风险与恢复

- 刷入修改固件**有变砖、功能异常、照片或设置丢失的可能**，不保证保修不受影响；由相机所有者自行决定并承担后果。不构成对任何机身的保证。
- 恢复只有一条路：**刷回原厂 `Z_6_0380.bin`**。没有救援包；若已无法进入原厂升级流程，本仓库内没有办法挽回。刷机用充足电量，中途不断电、不拔卡；报错即停。
- **模拟器不等于真机**，不建模曝光计时、音频、电源与关机时序。
- REMOTE 的约定触发帧是源码中的公开常数、不是凭据：附近能完成原厂认证的设备都能触发快门。不用时拨 OFF。
- 手环客户端是非官方修改，仅小米手环 8 Pro 固件 v1.6.113，加载原生模块可能造成死机、重启或数据丢失，见 [`clients/band/`](clients/band/)。
- 使用像素变化、陷阱对焦、自动拍摄、遥控等快门触发功能前，建议关闭触控快门、触控 AF。触摸输入未打通；这是稳妥用法，不表示已证实会出故障。

故障处理见 [`releases/README.md`](releases/README.md)。

## 目录

| 目录 | 内容 |
| --- | --- |
| [`loader/`](loader/) | 固件侧本体；逐条说明 [`FIRMWARE.md`](loader/FIRMWARE.md) |
| [`packages/`](packages/) | 日常八个功能包、DEMO 示范源码与资源总账 [`REGISTRY.md`](packages/REGISTRY.md) |
| [`clients/`](clients/) | REMOTE 客户端：手环 Z6CAM、电脑客户端与假相机 |
| [`tools/`](tools/) | 固件生成器、像素变化电脑合成 |
| [`emulator/`](emulator/) | QEMU 模拟器（上游 z6-qemu 加本项目补丁） |
| [`firmware/`](firmware/) | 自备固件清单、官方链接、校验值 |
| [`releases/`](releases/) | 批次记录、校验值、刷机说明 |
| [`docs/PRINCIPLES.md`](docs/PRINCIPLES.md) | 各功能实现原理 |
| [`docs/API-EXAMPLES.md`](docs/API-EXAMPLES.md) | 宿主 API 示例索引 |

主要目录有中文 `README.md` 与英文 `AGENTS.md`；例外：`docs/` 为专题文档（无 `AGENTS.md`），`tools/pixel-merge-pc/` 只有中文 `README.md`（规则见 `tools/AGENTS.md`），各批次记录目录只有中文说明。

仓库根文件：`README.md` 本说明、`AGENTS.md` 面向自动化工具的英文规则、`LICENSE` MIT 许可文本、`.gitignore` 排除产物与本地材料、`.gitattributes` 统一换行（文本 LF、`.bat` CRLF）。

## 参与

公开供研究、复现与改进，欢迎问题报告与 Pull Request。

## 已知限制

- REMOTE 客户端的认证材料须本地自备，仓库不提供、也不说明取得方式；手环客户端仅小米手环 8 Pro 固件 v1.6.113，电脑客户端与假相机仅 Windows，相机一次只连接一个设备。
- 资源已基本分完（定时器 9/9、input 槽满、子页组仅剩第 7 组），扩容暂未研究；文件删除、触摸、对焦控制、视频链路等接口未打通。模拟器覆盖有限，见 [`emulator/`](emulator/)。
- PTP 选扩展曝光档不可用；范围锁未实现；标定表为单机身数据，换机身须重新标定。
- 存储卡命名：快门声必须正好是卡根 `SHUTTER\1.WAV` 至 `5.WAV`，功能包与配置必须在 `Z6\` 下，长描述名在两种文件系统上都不支持。FAT32 上包的短名拼法由写入存储卡的操作系统决定（`AF.PAT` 或 `AF~1.PAT`），不影响加载。`DCIM` 应只留相机自己的目录：大量外来目录或照片可能挤占像素变化扫描的窗口。细则见 [`releases/README.md`](releases/README.md)。

## 许可

自有代码与文档按 **MIT** 授权，Copyright (c) 2026 Space3044，见 [`LICENSE`](LICENSE)。提交即确认有权提交并同意按 MIT 授权（另有许可的目录按该处许可）；第三方代码须注明来源与许可，不清者不合入。

第三方部分各按自身许可，Nikon 固件不在任何许可范围内：

| 部分 | 许可 |
| --- | --- |
| `emulator/` 上游源码与本项目补丁 | GPL-2.0-or-later，见 [`emulator/README.md`](emulator/README.md) |
| `clients/band/emulator/` 手环模拟器补丁（上游 qemu-miwear 不入库） | GPL-2.0-or-later，见 [`clients/band/emulator/README.md`](clients/band/emulator/README.md) |
| `loader/third_party/`（WonderLantern WL-Z30） | MIT，须保留署名 |
| 扩展字形轮廓（Noto Sans CJK） | SIL OFL 1.1 |
| 机制参考 JKWTCN/z7ii-extensions | MIT |
| 快门声录音（不入库） | 各自许可，见 [`packages/sound/ATTRIBUTION.md`](packages/sound/ATTRIBUTION.md)；Canon AE-1 为 CC BY-NC 4.0 |
| nikon-fw-key-tool（仓库之外） | GPL-3.0 |
| Nikon 固件 | Nikon 所有（原厂固件不在仓库内） |
| 客户端本地输入（认证材料、小米固件与原厂表盘、第三方原包、字体） | 不在仓库内，不在 MIT 范围内；构建产物含构建者自己的本地输入 |
