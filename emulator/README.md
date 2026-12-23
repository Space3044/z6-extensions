# 模拟器（QEMU）

本项目不维护独立的模拟器。Nikon Z6 机型来自 WonderLantern 的
[z6-qemu](https://github.com/WonderLantern/z6-qemu)，该项目移植自
R3tr0ooo 的 Z7 QEMU。其实现方式是在官方 QEMU 10.2.4 之上叠加一层
补丁：Z6 机型、显示、ISP、肩屏、按键与拨轮注入、合成 CMOS 画面均由
上游提供。本项目的修改仅包括虚拟存储卡、固件可写开关、超长
MAIN 支持（带字库尾巴的刷机版固件可直接运行）与区域分区／简体
中文（`--language zh-CN`），详见下文
「本项目的修改」。

本目录不包含 Nikon 固件、解密产物、密钥或相机转储文件。固件需由
使用者自行准备，见「固件」一节。

面向自动化工具的精确命令、参数表与注意事项见 [AGENTS.md](AGENTS.md)。

## 目录结构

```
emulator/
├── README.md              本文件
├── AGENTS.md              面向 AI agents 的操作说明
├── z6-qemu/               模拟器本体（上游，含本项目三件补丁的修改）
│   ├── qemu/
│   │   ├── nikon-z6.c             Z6 机型：CPU、内存窗口、显示、外设；本项目三件补丁的机型侧亦在此
│   │   ├── nikon-gpu.h            原厂 GPU 命令的功能模型
│   │   ├── nikon-functional-isp.h ISP 功能模型
│   │   ├── nikon-isp-pixels.h     ISP 像素处理
│   │   ├── nikon-model-config.h   机型配置
│   │   ├── nikon-z6-profile.h     Z6 参数表（地址、时序等）
│   │   └── prepare_source.py      将机型集成进官方 QEMU 源码树
│   ├── COPYING / NOTICE.md        GPL 全文 / 来源与作者署名
│   └── LICENSES/                  QEMU 本身的许可证
├── tools/                 上游构建与控制工具（interactive.py 含本项目的超长 MAIN 与区域语言修改）
├── tests/                 上游测试
├── docs/                  上游文档（build、usage、firmware、debugging、
│                          architecture、testing、display-counter），
│                          以及上游自身的 README（README.md / README.zh-CN.md）
├── patches/
│   ├── z6-qemu-vcard.patch  虚拟存储卡与固件可写开关（应用顺序第一）
│   ├── z6-qemu-oversize-main.patch
│                            超长 MAIN（第二；见「固件」）
│   └── z6-qemu-region-language.patch
│                            区域分区与简体中文（第三；见「本项目的修改」）
│                            三件均已应用于本目录源码，单独存档供审查
│                            差异或升级上游时按此顺序重新应用，反向还原
│                            须按相反顺序；逐件说明见「本项目编写的文件」
├── scripts/               本项目的驱动脚本（逐文件说明见下）
│   ├── menu_walk.py       无头启动、按键注入、截图、RAM 快照、虚拟卡挂载
│   ├── run_session.py     无头运行一轮网页版并保存截图与状态
│   ├── exfat.py           生成虚拟卡 exFAT 镜像（含子目录），列出与提取卡上文件
│   ├── fat32.py           生成虚拟卡 FAT32 镜像（长名与 8.3 短名），列出与提取卡上文件
│   └── vcard_stub.py      guest 侧 Thumb 扇区读写桩，供 menu_walk.py 注入
├── .gitignore             构建产物与本地文件排除规则（.build/、.local/、固件与日志等）
├── .gitattributes         文本文件行尾统一为 LF
├── requirements.txt       Python 依赖：numpy、Pillow
├── requirements-shoulder.txt  可选依赖：unicorn（肩屏伴随 MCU 代码执行）
└── requirements-vcard.txt     本项目虚拟卡脚本依赖：keystone-engine
```

构建产物 `.build/` 与 `.local/`（下载的 QEMU、构建清单、合成 CMOS、
会话记录）生成于 `emulator/` 一层，均已列入 `.gitignore`，不应提交。

`tools/` 为上游文件（GPL-2.0-or-later，来源见 `z6-qemu/NOTICE.md`），
其中 `interactive.py` 含本项目的超长 MAIN 与区域语言修改（见
`patches/` 后两件），其余未改；逐个列明如下。「库模块」表示无命令行入口、由其他工具 import，
不应按脚本直接运行；命令行工具的完整参数以其 `--help` 为准：

| 文件 | 用途 | 执行方式 |
| --- | --- | --- |
| `build.py` | 下载官方 QEMU 10.2.4、校验 SHA-256、集成机型并构建 `qemu-system-arm`，写 `.local/build-manifest.json` | `python tools/build.py [--jobs N] [--work-dir DIR] [--archive TAR]` |
| `interactive.py` | 网页版模拟相机：本地 HTTP 服务，QMP 截图、按键与拨轮注入；固件长度检查与语言参数含本项目修改（见「固件」） | `python tools/interactive.py --firmware <MAIN> [--profile menu\|shooting] [--port 8787] ...` |
| `interactive.html` | 网页版前端，由 `interactive.py` 读取并注入会话令牌 | 不单独打开 |
| `make_cmos.py` | 生成合成 CMOS 场景，或将自备图片转为三种 Bayer 输入，写 `.local/cmos/` | `python tools/make_cmos.py [--image <图片>]` |
| `build_af_display.py` | 以 ARM GNU 工具链构建 QEMU 专用对焦显示批次至 `.local/af-display-build/`，不产生固件 | `python tools/build_af_display.py [--toolchain-dir DIR]` |
| `exposure_trace.py` | 汇总日志中的计数器时序记录为 JSON；不将计时事件称为传感器曝光 | `python tools/exposure_trace.py <log> --output <json>`（`--output` 必填） |
| `raw_input.py` | 校验不可变 Bayer 输入帧清单；加载不等于传入 guest | `python tools/raw_input.py <manifest>` |
| `probe.py` | 启动与图形诊断、RSP 辅助与 fixture 调用；`scripts/menu_walk.py` 亦引用 | 库模块 |
| `rsp.py` | ARM GDB RSP 客户端（仅本机连接），注入按键与读写内存 | 库模块 |
| `shoulder_display.py` | 伴随 MCU 肩屏合成器的受限执行（Unicorn）；非完整 MCU/RTOS/总线模型 | 库模块（需 `requirements-shoulder.txt` 与自备伴随 MCU 镜像） |
| `cmos_source.py` | 确定性 Bayer 激励场景、马赛克与行打包 | 库模块（`make_cmos.py` 引用） |
| `cmos_config.py` | 本地激励选择与活动清单（`.local/cmos/`） | 库模块 |
| `photo_cmos.py` | 照片派生 CMOS 输入与 12 位打包往返 | 库模块（`make_cmos.py` 引用） |
| `capture_diagnostics.py` | C 3.80 guest 拍摄状态的只读诊断 | 库模块 |
| `focus_display.py` | 对焦几何与状态诊断（原厂 ROM 辅助与 GPU，无对焦算法） | 库模块 |
| `af_batch.c` | QEMU 专用对焦诊断批次源码，非可安装模块 | 由 `build_af_display.py` 编译 |

`tests/` 全部为上游文件：

| 文件 | 用途 | 执行方式 |
| --- | --- | --- |
| `run.sh` | 无固件测试总入口（输入、LCD 网格与合成、ISP C 测试，含 ASAN/UBSAN） | `sh tests/run.sh`（需 numpy、Pillow、C 编译器与 glib-2.0） |
| `test_inputs.py` | 合成 RAW 输入往返与坏输入拒绝 | 由 `run.sh` 运行，亦可单独 `python3 tests/test_inputs.py` |
| `test_lcd_grid.py` | 编译并测试实际 scanout 网格函数 | 同上 |
| `test_lcd_overlay.py` | LCD 区域与 bank 合成 | 同上 |
| `test_isp.c` | ISP 像素处理合成检查 | 由 `run.sh` 编译运行 |
| `test_irq99.py` | QTest：RAW 完成中断 IRQ99 等机型隔离检查 | `python tests/test_irq99.py --qemu .build/build/qemu-system-arm`（需已构建） |
| `test_counter_timing.py` | QTest：计数器期限与取消（含 900 秒档；合成输入，非传感器曝光） | `python tests/test_counter_timing.py --qemu .build/build/qemu-system-arm [--report <json>]` |
| `test_shoulder_display.py` | 伴随 MCU 肩屏原生代码受限执行 | `python tests/test_shoulder_display.py --firmware <镜像> --out <目录> [--data <SRAM>]` |
| `test_shoulder_live.py` | 对运行中的网页版核对肩屏像素 | `python tests/test_shoulder_live.py --out <目录> [--url http://127.0.0.1:8787]` |
| `test_af_display_live.py` | 对运行中的网页版核对对焦显示 | `python tests/test_af_display_live.py --out <目录> [--url http://127.0.0.1:8787]` |

`docs/` 为上游文档快照（`build.md`、`usage.md`、`firmware.md`、
`debugging.md`、`architecture.md`、`testing.md`、`display-counter.md`
及上游 `README.md` / `README.zh-CN.md`），路径已适配本仓库布局。
其中「仓库根目录」在本仓库即 `emulator/`；`testing.md` 为上游在
其自身布局下的记录，不构成本目录布局的说明；其提及的 GitHub workflow 未随本仓库收录。文档与源码冲突时以源码与 `--help` 为准。本项目对上游
文档快照的修改只有两类：将 `docs/debugging.md` 顶部导航中两处
乱码分隔符改回间隔号；以及在与本仓库实际不符的篇目
（`build.md`、`usage.md`、`testing.md`、`firmware.md`、
`display-counter.md` 与上游 `README.md` / `README.zh-CN.md`）
顶部加「快照说明」横幅，标注差异（仓库根目录实指 `emulator/`、
GitHub workflow/CI 未随本仓库收录、等长规则已被超长 MAIN
补丁放宽）。横幅以下正文保留上游原文。

### 上游文档导读

本文件是入口与本项目一侧的说明；上游九篇提供本文件未重复
收录的细节，按需查阅即可，无须通读：

- [`docs/architecture.md`](docs/architecture.md)：九篇中最重要的一篇。
  双 Cortex-A15 与内存窗口、辅助启动如何调用原厂函数、图像链路、
  网格寄存器平面、拨轮报告偏移，以及对 QEMU 核心的三处修改，
  修改机型模型前应先读此篇。
- [`docs/build.md`](docs/build.md)：QEMU 10.2.4 压缩包校验值、
  configure 开关、离线构建、WSL 路径与构建报错对照。
- [`docs/debugging.md`](docs/debugging.md)：会话目录与状态接口、
  RSP fixture 的已知陷阱、跟踪环境变量，以及何种回复不构成
  拍摄成功的证据。
- [`docs/display-counter.md`](docs/display-counter.md)：可选的肩屏
  Unicorn 受限执行、对焦框 RAM 辅助与 CAPTG 计数器探针的全部细节；
  本项目未使用该功能，相关细节仅见此篇。
- [`docs/firmware.md`](docs/firmware.md)：所需 MAIN 的长度、校验值、
  加载地址与输入错误对照的权威表，本文件的「固件」一节即指向此处；
  唯其中「必须等长」的上游规则已被本项目的超长 MAIN 补丁放宽，
  现行长度规则以本文件「固件」一节为准（快照正文保留原文，
  差异见该篇顶部横幅）。
- [`docs/testing.md`](docs/testing.md)：上游在其自身布局下的构建与
  测试记录；其中 GitHub workflow/CI 与 ZIP 导出
  未随本仓库收录，本仓库没有 CI（差异见该篇顶部横幅）。
- [`docs/usage.md`](docs/usage.md)：网页版命令与键盘映射之外，
  还有会话重建的细节（网格与模式恢复、快门档位不保留）、三种
  CMOS 输入布局与诊断开关。
- [`docs/README.md`](docs/README.md) 与
  [`docs/README.zh-CN.md`](docs/README.zh-CN.md)：上游自身的英文与
  中文说明，快速开始等内容与本文件大半重复；其中记录的上游限制
  仍有参考价值，相关条目已摘入下文「模拟器的证明范围」。

## 本项目编写的文件

以下文件由本项目编写，不属于上游 z6-qemu：

| 文件 | 作用 |
| --- | --- |
| `README.md` | 本文件。面向使用者的目录、构建、启动、虚拟卡与许可证说明。 |
| `AGENTS.md` | 面向 AI agents 的精确路径、命令、参数表、寄存器表、已知陷阱与禁止事项。 |
| `scripts/menu_walk.py` | 无头测试入口。直接启动已构建的 QEMU（不经网页版），通过 GDB RSP 辅助固件启动并进入菜单或停留在取景，按 `--steps` 注入按键，以 QMP screendump 读取显存并保存 PNG；可选保存 RAM 区域快照和菜单状态，输出记录 JSON。指定 `--vcard-img` 时，它还负责设置 `Z6_VCARD_IMAGE`、在首次就绪时注入 `vcard_stub.py` 生成的扇区桩、注册原厂文件系统卷函数表并挂载 `A:`。它引用上游 `tools/probe.py` 与 `tools/interactive.py` 中的 RSP、QMP、按键和 PNG 代码。 |
| `scripts/run_session.py` | 网页版的无头冒烟测试。启动上游 `tools/interactive.py`，轮询 `/api/status` 等待就绪，保存首帧，发送一次 DOWN 按键，再保存按键后的画面与状态，最后关闭服务。用于验证网页版本身能启动、能出帧、能响应按键；不负责菜单走查或虚拟卡。 |
| `scripts/exfat.py` | 主机侧 exFAT 工具。`build_image()` 生成 240 MiB、512 字节扇区、32 KiB 簇、无 MBR 的虚拟卡镜像，包含引导区、FAT、分配位图、大写表与任意层数的子目录（卡上路径以 `/` 分隔，如 `Z6/PIXEL.PATCH`，父目录自动创建）；命令行 `build`／`list`／`extract` 一步做卡、列卡、取回文件，单文件形式亦可用。`parse_image()` 解析整棵目录树，`parse_root()` 只解析根目录；两者均可取回 guest 写出的日志等文件。240 MiB 容量与大写表长度处理包含针对原厂文件系统边界行为的适配，原因记录在代码注释中。运行方式见「scripts/exfat.py」与「虚拟卡」。 |
| `scripts/fat32.py` | 主机侧 FAT32 工具。1 GiB 稀疏镜像、512 字节扇区、8 KiB 簇、两份 FAT、无 MBR，非纯 8.3 的名字带长文件名条目（短名先截断，如 `AF.PATCH` 为 `AF.PAT`，同目录碰撞才用 `~n`）；命令行 `build`／`list`／`extract` 与 exfat.py 相同，`extract` 亦认短名。menu_walk 按引导扇区报告分区类型，挂载后执行原厂 FAT32 代码。运行方式见「虚拟卡」。 |
| `scripts/vcard_stub.py` | 生成注入 guest RAM 的 Thumb 代码块。`build_stub()` 以 Keystone 汇编三个函数：卷信息（报告 512 字节扇区）、扇区读、扇区写；读写函数只把 LBA、缓冲地址、扇区数和命令写入虚拟卡 MMIO 窗口 `0x2e000000` 并返回状态，实际数据搬运由 QEMU 同步完成。它是 `menu_walk.py` 的内部依赖，通常不单独运行。 |
| `patches/z6-qemu-vcard.patch` | 本项目虚拟存储卡与固件可写开关补丁的单独存档，基于上游提交 `419a1f2`，仅修改 `qemu/nikon-z6.c`（+120 行）。内容为虚拟存储卡 MMIO 设备与固件区可写开关。该补丁已经应用于本目录的 `z6-qemu/qemu/nikon-z6.c`；保留此文件是为了审查差异，以及升级上游时在新检出上重新应用。补丁内路径保持上游布局。 |
| `patches/z6-qemu-oversize-main.patch` | 本项目超长 MAIN 补丁的单独存档（补丁文件 147 行，GPL-2.0-or-later），修改 `qemu/nikon-z6.c` 与 `tools/interactive.py`，补丁内路径为上游布局。它基于**已应用虚拟卡补丁**的树：应用顺序为先 `z6-qemu-vcard.patch`、再本补丁，反向还原须先退本补丁。该补丁已经应用于本目录源码（`z6-qemu/qemu/nikon-z6.c` 与 `tools/interactive.py`）；现行规则见「固件」。 |
| `patches/z6-qemu-region-language.patch` | 本项目区域分区与简体中文补丁的单独存档（补丁文件 249 行，GPL-2.0-or-later），修改 `qemu/nikon-z6.c` 与 `tools/interactive.py`，上游布局路径。基于已应用虚拟卡与超长 MAIN 补丁的树，应用顺序第三，反向须最先退本补丁，已应用于本目录源码。`scripts/menu_walk.py` 同名参数为 MIT，不包含在本补丁中。现行设计见「本项目的修改」。 |

## 固件

### 需要准备的文件

固件须由使用者自行准备，本仓库不提供亦不下载。模拟器需要的文件
称为 **MAIN**：Z6 C 3.80 的主固件本体，33,502,842 字节。

Nikon 官网下载的升级包不能直接使用。升级包是一个容器，内含主
固件与其他芯片的固件，真机刷机时由相机自行拆开分发；模拟器没有
拆包这一步，它直接从主固件的入口启动 CPU，因此只要容器中提取出
的主固件本身。MAIN 的校验值与输入错误对照见
[`docs/firmware.md`](docs/firmware.md)；官方固件链接与本仓库对使用者
自备文件的说明见 [`../firmware/README.md`](../firmware/README.md)，
其中包括经上游工具
[nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)
取得 MAIN（即 EG）的公开路线。

以 MAIN 为基础、保持其布局的修改版固件同样可以运行，包括本项目
刷入相机的固件。以下两小节分别说明原厂与本项目固件的运行方式；
长度检查与内存窗口等技术细节在节末，一般使用无须阅读。

### 运行原厂固件

网页版直接指向 MAIN 即可，无须附加参数；默认检查会核对长度与
原厂哈希，文件不对即明确拒绝：

```sh
python tools/interactive.py --firmware /path/to/z6-c380-main.bin \
    --profile menu --port 8787
```

无头脚本同理：

```sh
python3 scripts/menu_walk.py --eg /path/to/z6-c380-main.bin --label stock
```

需要简体中文时，两条路径都附加 `--language zh-CN`。不加此参数时
模拟器按欧洲版机身开机，语言列表中没有简体中文；原因与实现见
「本项目的修改」。

### 运行本项目固件

使用刷机版 `EG162080.BIN` 本身，带字库尾巴的整固件即可，不需要
另行准备模拟器专用版本。唯一区别是网页版须附加
`--allow-modified-firmware`，声明这不是原厂 MAIN：

```sh
python tools/interactive.py --firmware /path/to/EG162080.BIN \
    --allow-modified-firmware --language zh-CN --profile menu --port 8787
```

无头脚本无须该参数，直接以 `--eg` 指向它：

```sh
python3 scripts/menu_walk.py --eg /path/to/EG162080.BIN --label current \
    --language zh-CN
```

须注意：`--allow-modified-firmware` 是使用者断言该文件为 MAIN
布局，长度区间分不清升级包与修改版固件，**官网升级包加此参数
仍然不能用**，误给升级包的结果不在保证范围内。

现行固件 `release-8c77cba8`（34,815,510 字节，带字库尾巴，
大小与布局同基准版）按上述方式作为输入，`--language zh-CN`
为简体中文菜单。
虚拟卡只限无头脚本 `scripts/menu_walk.py`：同批功能包须经它
加载，网页版不注入扇区桩、不挂载存储卡，设置
`Z6_VCARD_IMAGE` 亦然。无头辅助启动的断点会挡住界面初始化，
加载可能走第 51 次起只检查存储卡的回退路径，而非真机上界面门
提前打开的路径，故模拟器中的加载时机不得引作开机时序。截图为
显存读取，模拟器结果不构成真机验证，范围见「模拟器的证明范围」。

### 技术细节：超长固件补丁的必要性

固件窗口为加载地址 `0x10020000`、`0x02000000` 字节（至
`0x12020000` 为止，MAIN 之后仅余 51,590 字节），装不下本项目
固件的 1,312,668 字节简体字库尾巴（全长 34,815,510 字节，止于
`0x12153E16`，超出窗口 1,261,078 字节）；窗口之外在模型中是
「缺席 flash」，读回全 `0xFF`。本项目的超长 MAIN 补丁
（`patches/z6-qemu-oversize-main.patch`）修改网页版与机型本体的
长度检查、窗口之外的映射与复制引擎源上限，现行规则如下：

- **网页版默认仍严格检查原厂**：长度须恰为 33,502,842 字节且哈希与
  原厂 MAIN 相同。仅在附加 `--allow-modified-firmware` 时，长度才
  放宽为区间 33,502,842 至 66,977,792 字节。上限为模型缺席 flash
  的终点 `0x14000000` 减加载地址 `0x10020000`，是模型自身提供的
  唯一非任意界限，**不宣称真机 flash 的容量**。
- 机型本体加载 `-bios` 时采用同一长度区间，故无头脚本同样可运行
  超长固件。
- 仅当文件超过原厂窗口 `0x02000000` 字节时，才按实际超出量映射
  尾巴区（RAM 或 ROM 跟随 `Z6_VCARD_EG_RAM`），复制引擎的源地址
  上限随文件尾抬高。不能无条件扩大 ROM：等长或窗口之内的文件不
  建立尾巴区，缺席 flash 的 `0xFF` 读取与原复制界限均不变，原厂
  路径行为与上游一致。

现行固件的两个字体表字面量指向 `0x12153D54` 与 `0x12153DB4`，
均在尾巴之内，故尾巴必须可读，文字才能完整渲染。默认区域的语言列表中无简体中文与日文；简体中文须显式附加
`--language zh-CN`（见「本项目的修改」）。

### 基础 EG（等长）

等长的基础 EG 亦在模拟器的接受范围内：构建产出的
`loader-eg.bin`（即 `--no-font` 构建的 `EG162080.BIN`）与 MAIN
等长，含 loader、全部宿主与静态改动，唯字库仍为原厂 867 字。
须注意：其 resident 指纹与
带尾巴的刷机版不同，现行功能包会被它以 `S=05` 拒绝，在模拟器中
测试功能包须按基础 resident 重新打包，且简体标签中原厂字库缺失
的字会显示为方框；网页版使用基础 EG 时同样附加
`--allow-modified-firmware`。一般使用应直接运行带尾巴的整固件。

## 依赖与构建

环境要求为 Linux（或 WSL）、**Python 3.12 或更新**（`build.py` 使用的
压缩包提取 API 要求，见 `docs/build.md`）。在 `emulator/` 目录下执行：

```sh
sudo apt-get update
sudo apt-get install build-essential ninja-build pkg-config python3-venv \
    libglib2.0-dev libpixman-1-dev zlib1g-dev libfdt-dev
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-shoulder.txt   # 可选，仅肩屏需要
python -m pip install -r requirements-vcard.txt      # 虚拟卡脚本需要（keystone-engine）
python tools/build.py --jobs 4
python tools/make_cmos.py
```

说明：

- `build.py` 参数：`--jobs N`（默认 4）、`--work-dir`（默认 `.build/`）、
  `--archive`（预下载的官方 QEMU 压缩包，用于离线构建）。
- `make_cmos.py --image /path/to/your.jpg` 可将取景画面替换为自备图片，
  重启模拟器后生效。
- 修改机型源码必须在构建之前完成。构建时二进制哈希与
  `build.py` 的 `SOURCES` 所列七个 `z6-qemu/qemu/` 源码哈希记入
  `.local/build-manifest.json`；只有网页版在启动时校验该清单，
  不符即拒绝启动，须重新构建。`tools/*.py` 与 `scripts/*.py`
  不在清单之内；无头脚本 `scripts/menu_walk.py` 不校验任何哈希，
  直接运行清单所指的二进制，源码已改而二进制未重建时不会
  在此被发现。
- WSL 与错误对照等细节见 `docs/build.md`。

如需从上游原版重新开始：克隆 <https://github.com/WonderLantern/z6-qemu>，
切换至提交 `419a1f2`，以 `git apply` **依次**应用
`patches/z6-qemu-vcard.patch`、`patches/z6-qemu-oversize-main.patch`
与 `patches/z6-qemu-region-language.patch`（逐件基于已应用前件的
树，顺序不可交换；反向还原须按相反顺序），再按上述步骤构建。本项目的脚本默认使用当前目录；如需指向其他位置的
检出，设置 `Z6_QEMU_DIR=/path/to/checkout`（该检出同样须包含 `tools/`
与已构建的 `.local/`）。

## 启动方式一：网页版（interactive）

```sh
# 菜单
python tools/interactive.py --firmware /path/to/z6-c380-main.bin \
    --profile menu --port 8787

# 取景（须先运行 make_cmos.py）
python tools/interactive.py --firmware /path/to/z6-c380-main.bin \
    --profile shooting --photo-liveview --port 8787
```

随后打开 <http://127.0.0.1:8787/>。键盘映射：M 菜单、P 回放、I i 菜单、
方向键、Enter 确认、Esc 返回、Delete 删除、`[`/`]` 主拨轮、`{`/`}` 副拨轮；
拨轮区域亦支持鼠标滚轮。Ctrl+C 停止服务。

常用参数（完整列表见 `python tools/interactive.py --help`）：
`--firmware`（必填）、`--allow-modified-firmware`（修改版固件，含超长 MAIN；不加此参数时严格检查原厂等长与哈希，见「固件」）、
`--profile menu|shooting`、`--port`（默认 8787）、`--photo-liveview`、
`--no-lens`、`--keep-awake`、`--companion-firmware`（肩屏伴随 MCU 镜像，可选）、
`--language zh-CN`（简体中文，区域 9 加开机选择）、`--region 0..10`
（仅提供区域分区后备、不选择语言；无头脚本同名，见
「本项目的修改」）。

屏幕画面并非真实渲染管线的输出：模拟器将画面存放于约定的内存区域，
服务读取显存（QMP screendump）并转换为 PNG 供浏览器显示。本项目的
无头脚本读取同一区域。

## 启动方式二：无头脚本

### scripts/menu_walk.py

辅助启动并进入菜单，按步骤注入按键，每步读取显存并保存 PNG 截图，
可选保存 RAM 快照用于前后差分。截图、日志与记录 JSON 写于 `scripts/`
同级目录，`--label` 为文件名前缀。第一步之前自动截取一张（00-boot），
其后每个按键一张。

```sh
# 原厂固件，执行若干菜单步骤
python3 scripts/menu_walk.py --eg /path/to/your-main.bin --label stock \
    --steps down,down,right,ok

# 带虚拟卡（测试 loader 读卡）、停留在取景、固件可写
python3 scripts/menu_walk.py --eg /path/to/your-main.bin --label test \
    --vcard-img /tmp/card.img --no-menu --eg-ram --steps wait3,menu
```

参数表见 [AGENTS.md](AGENTS.md)。

### scripts/run_session.py

无头运行一轮网页版：启动 `tools/interactive.py`，等待就绪、截图、
发送一个按键、再次截图，然后关闭。参数为位置参数，`--` 之后的内容
原样传递给 interactive.py：

```sh
python3 scripts/run_session.py smoke 8791 120 -- \
    --firmware /path/to/z6-c380-main.bin --profile menu
#              label 端口 超时（秒）
```

产出位于 `scripts/` 同级目录：`<label>-status.json`（按键前后的
状态与按键回复／错误都在其中，没有单独的 after-key JSON）、
`<label>-frame.png`、`<label>-after-key-frame.png`、
`<label>-server.log`。

### scripts/exfat.py

生成与读取虚拟卡镜像：240 MiB exFAT，512 字节扇区、32 KiB 簇，支持
任意层数的子目录。生成卡镜像、列出卡上文件、提取文件均有命令行，无须编写 Python：

```sh
# 功能包放进卡上 Z6/（--dir 设定其后裸文件的卡上目录）
python3 scripts/exfat.py build /tmp/card.img --dir Z6 ../packages/build/*.PATCH
# 逐个指定卡上路径、空目录、回根目录
python3 scripts/exfat.py build /tmp/card.img --mkdir DCIM \
    Z6/SOUND/1.WAV=./1.wav --dir Z6 ../packages/build/*.PATCH --dir / ./NOTE.TXT
python3 scripts/exfat.py list /tmp/card.img
python3 scripts/exfat.py extract /tmp/card.img Z6/WL.LOG /tmp/WL.LOG
python3 scripts/exfat.py extract /tmp/card.img Z6/WL.LOG -   # 输出到标准输出
```

`--dir /` 回到根目录；`卡上路径=本地文件` 不受 `--dir` 影响；
`--mkdir` 加入空目录；`extract` 省略输出路径时写到当前目录下同名
文件，卡上路径不分大小写。单文件形式亦可用：

```sh
python3 scripts/exfat.py /tmp/card.img ./SOMEFILE.BIN
python3 scripts/exfat.py /tmp/card.img ./local.bin CARDNAME.BIN  # 指定卡上文件名
```

模块接口：`build_image(path, files)` 的 `files` 为
`[(卡上路径, bytes)]`（路径可含 `/`，父目录自动创建；
`(路径, None)` 或尾随 `/` 表示空目录），仅根目录输入时镜像布局
保持不变；`parse_image(path)` 返回整棵目录树
（目录亦在内，数据为空），`parse_root(path)` 只返回根目录。
读取时按条目声明走连续簇（NoFatChain）或 FAT 链，因此 guest
新建或改写的文件（日志、配置）同样可取回。

### scripts/vcard_stub.py

guest 侧 Thumb 扇区桩。`menu_walk.py --vcard-img` 时自动注入，无需
单独运行。依赖 `keystone-engine`。

## 虚拟卡

上游不包含存储卡，而本项目的 loader 从存储卡加载，因此需要虚拟卡
才能测试。虚拟卡只在无头脚本 `scripts/menu_walk.py` 中存在，
网页版没有。流程如下：以 `exfat.py` 生成镜像；以
`menu_walk.py --vcard-img <镜像>` 启动；脚本将扇区桩注入 guest 内存，
注册为原厂文件系统的卷函数表并挂载 `A:`；此后执行的是原厂文件系统
代码。功能包须位于卡上 `Z6/` 子目录，`exfat.py build --dir Z6`
直接生成该结构（任意层数均可，不限于 `Z6`）。完整命令如下
（固件与功能包为按根目录 README 本地构建的产物，路径按本地实际
构建位置调整；在本目录下执行）：

```sh
# 1. 生成卡镜像：八个日常功能包放入 Z6/（DEMO 仅源码保留，日常不放卡）
python3 scripts/exfat.py build /tmp/card.img --dir Z6 ../packages/build/*.PATCH

# 2. 无头运行现行固件并挂载虚拟卡
python3 scripts/menu_walk.py --eg ../loader/build/EG162080.BIN --label vcard \
    --vcard-img /tmp/card.img --language zh-CN --eg-ram --steps wait3

# 3. 取回 loader 写在卡上的日志（首行 LOADER S=NN 为十六进制轮询次数；每包一行，S=01 为加载成功）
python3 scripts/exfat.py extract /tmp/card.img Z6/WL.LOG /tmp/WL.LOG
cat /tmp/WL.LOG
python3 scripts/exfat.py list /tmp/card.img   # 亦可列出 guest 写入的其他文件
```

FAT32 卡以 `scripts/fat32.py` 同样生成（1 GiB 稀疏镜像、8 KiB
簇、长文件名条目与 8.3 短名并存，命令行与 exfat.py 相同）：
menu_walk 按引导扇区识别文件系统并向原厂挂载代码报告相应的
分区类型，此后枚举与打开文件的是原厂 FAT32 代码本身，功能包
在日志中以短名出现（如 `AF.PAT`）。支持范围为 FAT32 与 exFAT，
FAT12/16 不在支持范围内；真机 FAT32 全链路（挂载、扫描、配置
创建与回读、像素扫描与标记、WAV 探活）尚未验证，虚拟卡上
原厂 FAT32 代码枚举与打开成功不记为真机验证。

```sh
python3 scripts/fat32.py build /tmp/card.img --dir Z6 ../packages/build/*.PATCH
python3 scripts/menu_walk.py --eg ../loader/build/EG162080.BIN --label vcard \
    --vcard-img /tmp/card.img --language zh-CN --eg-ram --steps wait3
python3 scripts/fat32.py extract /tmp/card.img Z6/WL.LOG -
```

`exfat.py` 支持子目录建卡、列卡与取回 guest 写入的文件；日志中
每包 `S=01` 表示该包加载成功。虚拟卡只能说明加载与菜单渲染的
逻辑，不说明开关与功能本身，更不构成真机验证。

需要说明的是：虚拟卡**不是**真机卡槽的模型。真机卡槽为 PCIe/NVMe，此处
仅为约定的 MMIO 窗口（`0x2e000000`，环境变量 `Z6_VCARD_IMAGE` 指向
镜像，由 menu_walk 自动设置）；固件写入扇区地址、数量与缓冲地址，
QEMU 同步搬运数据。它只能测试 loader 读卡之后的逻辑；真机的卡识别、
时序与写卡速度均不在其证明范围内。注入所用地址属于 C 3.80，更换
固件版本须重新定位。

寄存器表见 [AGENTS.md](AGENTS.md)。

## 本项目的修改

共四项，虚拟卡、固件可写与区域分区均由环境变量控制、未启用时
行为与上游完全一致；超长 MAIN 只对非原厂等长的文件改变行为
（网页版默认仍严查原厂，等长或窗口之内的文件不建立尾巴区，
见「固件」）：

1. 虚拟存储卡（`Z6_VCARD_IMAGE`），见上文。
2. 固件区可写开关（`Z6_VCARD_EG_RAM=1`，即 menu_walk 的 `--eg-ram`）。
   默认固件为只读 ROM；启用后切换为 RAM，使探针期间固件对自身代码区
   的写入能够生效。此项仅描述模拟器行为，不说明真机 EG 是否可写。
3. 超长 MAIN 支持（`patches/z6-qemu-oversize-main.patch`，应用顺序
   第二）。网页版附加 `--allow-modified-firmware` 时长度放宽为
   区间，机型 `-bios` 采用同一区间；文件超过原厂窗口时按实际超出
   量映射尾巴区，复制引擎源上限随文件尾抬高。该参数是使用者断言
   文件为 MAIN 布局，升级包仍不能用；界限与规则见「固件」。
4. 区域分区与简体中文（`patches/z6-qemu-region-language.patch`，
   应用顺序第三，反向还原须最先退本补丁）。语言列表由持久项
   `0x33` 的销售区域码决定，存于 flash 分区 19（物理
   `0x133E0000`、`0x20000` 字节）首字，固件每次查询均重新从 flash
   载入；模型无此 flash，默认回退区域 4（欧洲）。为保持未启用时与上游
   完全一致，区域分区默认不启用、不动 guest。显式启用时才以 RAM 后备该分区（除首字为
   区域码外全 `0xFF`，第二字含义未知保持 `0xFF`；不跨进程持久；
   固件尾巴伸入分区 19 时明确拒绝）。网页版与无头同名参数：
   `--language zh-CN` 同时完成两步（机型以 `Z6_REGION=9` 后备分区 19，
   辅助启动在系统状态初始化后调用原厂简体选择，先于功能包注册；
   选择点不可再提前，图像内存点会挂起）；`--region 0..10` 只后备
   区域、不选语言，供研究，与 `--language` 冲突即拒绝。

## 测试

```sh
sh tests/run.sh
```

该命令运行上游的无固件测试：输入与 RAW 往返、LCD 网格与合成、ISP
（C，启用 ASAN/UBSAN）。`test_irq99.py` 与 `test_counter_timing.py`
只需已构建的二进制（`--qemu .build/build/qemu-system-arm`），
不需要固件；`test_*_live.py` 与 `test_shoulder_display.py` 需要固件
镜像或运行中的网页版。运行方式见上文文件表与 `docs/testing.md`。

## 现行能力与限制

模拟器结果一律不构成真机验证。

- **构建与测试**：`tools/build.py` 自行下载并校验官方 QEMU
  10.2.4，在本目录布局下构建，产物已列入 `.gitignore`。上游测试
  入口为 `tests/run.sh`、`test_irq99.py` 与
  `test_counter_timing.py`（其中 900 秒档为虚拟计数器期限，不是
  曝光证据）；肩屏与对焦显示的 live 测试需要固件镜像或运行中的
  网页版，见「测试」。
- **固件**：原厂 MAIN、等长基础 EG 与带字库尾巴的整固件均在接受
  范围内；网页版默认严格检查原厂，修改版须
  `--allow-modified-firmware`，过小文件拒绝，官网升级包仍不能用。
  无头辅助启动可能走只检查存储卡的回退路径（见「固件」），
  加载与菜单渲染不说明开关、功能本身或真机开机时序。
- **语言**：语言选择仅提供简体中文（`--language zh-CN`，区域 9
  分区加原厂简体选择）；不加参数时为英文、区域 4。繁体中文与
  日文没有选择路径，`--region` 只后备区域分区、不选择语言。
  区域分区第二字的含义未知并保持 `0xFF`；分区为 RAM 后备、
  不跨进程持久，不建模真实 flash 写入。
- **虚拟卡**：`exfat.py` 支持任意层数子目录建卡、列卡与取回
  guest 写入的文件，仅根目录输入时镜像布局保持不变。
- **补丁存档**：三件补丁须按虚拟卡、超长 MAIN、区域语言的顺序
  应用，反向还原按相反顺序，并与本目录已应用源码保持对应。

已知现象：焦点在页签列、尚未进入页面时 screendump 行名空白、
只有 OFF，进入页面后完整显示；行名空白不表示功能包缺失。

## 模拟器的证明范围

模拟器不建模 sequencer 计时与真实时序、CMOS 曝光、音频、伴随 MCU
电源、关机时序、防抖行为、真机存储卡，以及原厂 GUI 的全部事件时机。
肩屏的 Unicorn 受限执行同样不是完整 MCU/RTOS/总线模型。慢门实际
曝光、快门声、肩屏关机熄灭、提示残留等真机问题均在其证明范围之外。模拟器中通过
仅说明指令与逻辑可执行，**不等于真机验证**。

上游记录的、实际使用中容易遇到的限制如下（见 `docs/README.md`
与 `docs/usage.md`）：默认配置无镜头，
选 S 仍显示 A 且无法调整快门，快门测试应使用 M 档，上游亦未
完全查明原因；副拨轮
输入已接通，但无镜头时光圈变化不在保证范围内；从菜单退回持续取景须经
**Shooting start**，该操作会重建 guest；网格设置在重建时恢复、曝光
模式在拍摄启动成功后重新应用，但快门档位不跨重建保留。

## 许可证

`z6-qemu/`、`tools/`、`tests/`、`docs/` 均为上游代码（本项目的
修改见下），
**GPL-2.0-or-later**，版权与署名归上游作者（WonderLantern，以及
Z7 QEMU 的 R3tr0ooo 及贡献者），原文见 `z6-qemu/COPYING` 与
`z6-qemu/NOTICE.md`；QEMU 本身的许可证见
`z6-qemu/LICENSES/QEMU-LICENSE.txt`。本项目对它的三件修改
（`patches/z6-qemu-vcard.patch`、
`patches/z6-qemu-oversize-main.patch` 与
`patches/z6-qemu-region-language.patch`，均已应用于本目录源码）
同样按 GPL-2.0-or-later 发布；仓库根目录自有代码的 MIT 许可
（[`../LICENSE`](../LICENSE)）不覆盖本目录的上述部分，也不改变其
GPL 义务。本目录的 GPL 亦不改变本仓库其他部分的许可证，但分发本
目录时须履行 GPL-2.0-or-later 义务：保留版权与
许可证原文（`COPYING`、`NOTICE.md`、`LICENSES/`）、标明本项目的
修改（虚拟卡、超长 MAIN 与区域语言三件补丁及其已应用源码），分发构建出的 QEMU 二进制时须
同时提供对应完整源码（本目录覆盖层与补丁，加构建所用官方 QEMU
10.2.4 源码或其等效获取方式）并以 GPL 条款授权，不得附加限制。
三件补丁与已应用源码的对应关系为：`patches/z6-qemu-vcard.patch`
基于上游 `419a1f2` 的 `qemu/nikon-z6.c`；
`patches/z6-qemu-oversize-main.patch` 基于已应用虚拟卡补丁的树，
`patches/z6-qemu-region-language.patch` 再基于已应用前两件的树，
后两件均修改 `qemu/nikon-z6.c` 与 `tools/interactive.py`
（`scripts/menu_walk.py` 的同名参数为本项目 MIT 代码，不进上游
补丁）。三者均已应用于本目录副本，应用顺序为虚拟卡、超长
MAIN、区域语言，反向还原须按相反顺序逐件退回，方能精确还原
上游文件。

`scripts/` 为本项目自身的代码，按仓库根目录的 MIT 许可
（[`../LICENSE`](../LICENSE)）授权；它们会引用 `tools/` 中的 GPL
模块，与该等模块组合分发时，组合体须履行 GPL-2.0-or-later 义务。
