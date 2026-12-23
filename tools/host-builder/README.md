# 宿主固件生成器（直接使用）

本目录供只希望使用本项目、不参与开发的使用者使用：以使用者
自备的 Nikon 官方固件为输入，在本机生成可刷入相机的宿主固件
`EG162080.BIN`，并校验产物与本项目预设的基准批次逐字节
一致。本仓库不包含 Nikon 固件、解密代码或密钥，本工具不下载
任何文件；生成的固件是修改过的原厂固件，供使用者本人的相机使用。

## 原理与边界

Nikon Z6 的官方升级包 `Z_6_0380.bin` 是加密容器，内含四个
模块，其中主程序为 `eg1620_038000.bi`（下称 EG）。本项目的
loader 与全部宿主接口都构建在 EG 之上，产物 `EG162080.BIN`
即修改后的 EG 本体：相机正常的固件升级流程直接接受该文件，
不存在回包成官方升级包的步骤。

因此直接使用共分三步，其中第一步不在本仓库内：

1. **取得 EG（仓库之外，上游公开工具）。** 本仓库不提供容器解密。
   公开的上游路线为 WonderLantern 的
   [nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)
   （GPL-3.0，未随本仓库分发）：该工具不含密钥，而是从使用者
   自备的若干官方固件镜像的常数填充区恢复容器表，再解密出
   明文容器（`.dec`）。本项目的 EG 实际即由维护者以该工具
   取得，所用四个镜像为 `Z_8_0312.bin`、`Z7_2_0170.bin`、
   `Z_6_0380.bin`、`Z_50_0260.bin`，需要 Python 3 与
   NumPy；具体命令以该工具的 README 为准，说明见
   [`../../firmware/README.md`](../../firmware/README.md)。
   恢复出的表文件是使用者的本地材料，
   不应上传或分享。已持有字节准确的 `eg1620_038000.bi` 的
   使用者可跳过本步。
2. **生成宿主固件（本工具）。** 输入上一步的 `.dec` 或
   EG、以及原厂 `Z_30_0120.bin`（简体字库中有 12 个字为 Z6
   原厂所缺、Z30 原厂所有，构建时现场读取，仓库不内嵌其字形）。
   本工具解析明文容器的模块目录并逐模块校验 CRC，核对 EG 的
   SHA-256，调用仓库自身的 `loader/src/build_release.py`
   构建，最后将产物与预设的基准批次（大小、SHA-256、resident
   指纹）比对；不一致时默认拒绝写出。原厂 `Z_6_0380.bin` 不是构建
   输入：以 `--z6-firmware` 给出时，本工具只校验其大小与
   SHA-256，确认手边备有完好的恢复文件（可选，强烈建议）。
3. **放入功能包。** 卡上功能包（`*.PATCH`）为本项目自有代码
   （日常八包与 DEMO 源码的静态编辑段均为空，不含 Nikon 代码）。
   已发布的成品（宿主固件与日常八包，DEMO 不在内）在
   <https://z6.onfoyo.de5.net/>，可直接取用；自行构建则按
   [`../../packages/README.md`](../../packages/README.md)
   （其中 GRID、PIXEL、AF、REMOTE 四包的 C 核心需要 clang、
   ld.lld 与 nm，且字节结果与编译器版本有关，逐字节一致实测为
   23.1.8，其余四包与 DEMO 源码构建不受影响），
   以 `--packages-dir`
   指向功能包目录时，本工具逐包校验包头、包体 CRC 与
   resident 指纹，确认与刚生成的固件同批后复制到输出的 `Z6\`
   目录。逐包用法与限制见 `../../packages/README.md`。

仅支持 Nikon Z6 C 3.80 与 Z30 C 1.20。loader 的地址全部为
C 3.80 硬编码并带原字节断言，其他版本会在校验阶段被拒绝。

## 环境

- Python 3.12（构建验证版本 3.12.3）。
- 两个 Python 包：`keystone-engine==0.9.2`、`capstone==5.0.9`
  （`unicorn` 仅测试需要，直接使用不必安装）。
- 完整的本仓库检出（本工具调用 `../../loader/` 的构建源码，
  不能单独复制本目录使用）。

Windows（PowerShell，Python 自 python.org 安装并勾选
py launcher）：

```powershell
py -3.12 -m pip install keystone-engine==0.9.2 capstone==5.0.9
py -3.12 tools\host-builder\build_host.py `
  --z6-firmware D:\firmware\Z_6_0380.bin `
  --decrypted-container D:\firmware\Z_6_0380.dec `
  --z30-firmware D:\firmware\Z_30_0120.bin `
  --packages-dir D:\z6-packages `
  --out-dir D:\z6-host-output
```

Linux / macOS：

```sh
python3 -m pip install keystone-engine==0.9.2 capstone==5.0.9
python3 tools/host-builder/build_host.py \
  --z6-firmware ~/firmware/Z_6_0380.bin \
  --decrypted-container ~/firmware/Z_6_0380.dec \
  --z30-firmware ~/firmware/Z_30_0120.bin \
  --packages-dir ~/z6-packages \
  --out-dir ~/z6-host-output
```

已持有 EG 时以 `--stock-eg 路径/eg1620_038000.bi` 替代
`--decrypted-container`。`--z6-firmware` 可省略（仅恢复文件
校验，不是构建输入）。`--packages-dir` 可省略，之后手动
放入同批功能包。构建通常约十五秒；慢速机器上数分钟属正常，期间 loader 会打印全部静态补丁与断言结果。

`--no-font` 跳过扩展字库与 Z30 输入，但产物不是基准批次：
resident 指纹不同，现行批次功能包会被相机以 `S=05` 拒绝，且
若干中文标签显示为方框。仅供初期调试，直接使用不要启用。
`--allow-unpinned` 仅供有意构建修改后源码的开发者。

## 输出

| 文件 | 说明 |
| --- | --- |
| `EG162080.BIN` | 宿主固件，放存储卡根目录刷入 |
| `Z6\*.PATCH` | 经同批校验的功能包（提供 `--packages-dir` 时） |
| `SHA256SUMS` | 输出全部文件的校验值 |
| `BUILD-REPORT.json` | 输入校验值、产物大小与 SHA-256、resident、是否与基准批次一致、逐包校验值 |
| `release-manifest.json` / `loader-manifest.json` | 批次与宿主地址清单（后者含本机构建路径，故其校验值与发布版不同，内容其余部分一致） |
| `OFL-Noto-CJK.txt` | 字库中 Noto 字形的 SIL OFL 1.1 许可证 |

现行批次为 `release-8c77cba8`（`EG162080.BIN`
34,815,510 字节，SHA-256
`8c77cba8129a77cc5b8732466606a44aa86d9861870bf7fed783622724e0db4c`，
resident `0x237d3fd2`）。开机加载无固定延时：100 ms
轮询至多 131 次，前 50 次同时看界面门与存储卡，第 51 次
（5.0 秒）起只看存储卡；`WL.LOG` 首行 `S=NN` 为十六进制
轮询次数，其后各包 `S=01` 表示加载成功。本工具以原厂 EG
加原厂 Z30 为输入生成的产物与 `release-8c77cba8` 的 pin
逐字节一致（大小、SHA-256、resident 全部相符），不一致时
默认拒绝写出；日常八包的同批校验全部通过。

## 刷机与安装

1. 备好原厂 `Z_6_0380.bin`。恢复路径只有一条：刷回原厂。
2. 核对 `SHA256SUMS`。`EG162080.BIN` 放存储卡根目录，按相机
   正常升级流程刷入；升级器报错即停，不要反复刷。
3. 不插卡开机：无 Err、菜单正常。此步不过不要放包。
4. 卡上 `Z6\` 里旧 `.PATCH` 全部删除，放入本批需要的包。包
   互相独立，只放需要的即可；DEMO 仅以源码保留供开发者自行构建和研究，不进发布包或成品包，日常不要放卡。
   照片与配置文件不动。
5. 开机后看 `Z6\WL.LOG`：首行 `S=NN` 是开机轮询次数
   （十六进制），其后放入的包应全部 `S=01`。`S=05` 表示
   包与固件不同批，不要尝试绕过校验。

故障处理：先删被测包重启；仍异常则拔卡开机；再异常刷回原厂
`Z_6_0380.bin`。功能说明与已知限制见
[`../../packages/README.md`](../../packages/README.md)。本项目为非官方
修改，刷机风险由使用者自行承担；Nikon 与本项目无关。

## 逐文件说明

| 文件 | 作用 | 执行方式 |
| --- | --- | --- |
| `build_host.py` | 唯一入口：校验原厂输入、解析明文容器模块目录、调用 loader 构建、比对基准批次、校验并组装功能包与校验报告 | `python3 build_host.py --help`；参数见上 |
| `README.md` | 本说明 | 文档，无需执行 |
| `AGENTS.md` | 面向自动化工具的英文规则 | 文档，无需执行 |
