# 构建输入：使用者自备的固件

本仓库不包含任何 Nikon 固件、解密产物或密钥。本目录在版本库中
只有文档（见 `.gitignore`：除文档外全部排除跟踪）；构建所需的
固件材料由使用者自行取得、放在本地，不得随本仓库再分发。
Nikon 固件版权归 Nikon 所有，不是本项目的作品，不在本项目任何
许可范围内。

## 使用者自备文件

| 文件 | 版本 | 大小（字节） | SHA-256 | 用途 |
| --- | --- | ---: | --- | --- |
| `Z_6_0380.bin` | Nikon Z6 C 3.80 官方固件 | 34,923,366 | `ff978ffdf77c58c0b861a06e16d432d5886969f3cdd05d62f6c8e82e8a4cea54` | 原厂恢复文件（刷机前必须备好，见 [`../releases/README.md`](../releases/README.md)）；EG 的来源 |
| `eg1620_038000.bi` | Z6 C 3.80 的 EG（由使用者从自己的 `Z_6_0380.bin` 取得） | 33,502,842 | `1e6348d58750e67372d0a8e363932c57ee9c04d0eb8f62803bcd19812df0d25c` | loader 与全部功能包的构建输入（`--stock-eg`） |
| `Z_30_0120.bin` | Nikon Z30 C 1.20 官方固件 | 34,496,798 | `1a5449ef505f1f347ed4e066a6a3f588ea542240680e83f4ebcae3b16da3434a` | 字库构建中 12 个简体字的来源（`--z30-firmware`）；亦可改用其逐字节准确的 EG（33,939,514 字节，SHA-256 `8a99ced2d8220729ba067587b0624bf30c81757abc5d728768134b1c7fd457fa`） |

官方下载页（Nikon 页面明写不允许复制，故本仓库
只链接详情页、不镜像文件）：

- Z6 C 3.80：[中文](https://downloadcenter.nikonimglib.com/zh-cn/download/fw/557.html)、
  [英文](https://downloadcenter.nikonimglib.com/en/download/fw/557.html)
- Z30 C 1.20：[英文](https://downloadcenter.nikonimglib.com/en/download/fw/556.html)

只认上表版本与校验值：其他版本、其他机型或同名文件均不得替代，
地址硬编码与原字节断言会使构建失败。链接日后若变更，以 Nikon
官方下载中心按机型与版本检索为准，校验值不变。构建前先自行核对上表校验值：
Z30 输入在代码中按大小与 SHA-256 严格校验，Z6 EG 则只校验
长度（33,502,842 字节）与逐处原字节断言，代码不校验其
SHA-256，因此 EG 的校验值核对不能省略。

## 构建门槛：Z6 EG 的取得

只有官方 `Z_6_0380.bin` 不能直接构建：构建输入是解开的 EG。
**本仓库不提供 Z6 的 EG 提取工具，也不提供任何密钥。**
公开的取得路线是上游工具
[WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)
（GPL-3.0，未随本仓库分发，与本项目无隶属关系，许可亦与
本项目分开）。该工具不含 Nikon 固件或密钥：它从使用者自备
的若干个旧方案官方镜像中在本地恢复容器的 XOR 表，再解密
单个镜像。Z6 在其密钥恢复与解密的支持列表中；重新打包与
签名仅支持 Z8、Z9，本项目不需要——修改完成的 EG 本身即可
经相机正常升级流程刷入，无须回包成官方升级包。

使用该工具需要 Python 3 与 NumPy，并须多备官方镜像。
本项目的 EG 实际即按此路线取得：维护者使用
该上游工具，以 `Z_8_0312.bin`、`Z7_2_0170.bin`、
`Z_6_0380.bin`、`Z_50_0260.bin` 四个官方镜像在本地恢复
容器表，解密 `Z_6_0380.bin` 得到完整容器的明文，再按工具
输出的模块目录取出其中 `eg` 模块；所得 `eg1620_038000.bi`
的大小与 SHA-256 即上表所列。具体命令与要求以上游文档
为准，本文不重复其教程。恢复出的表文件是本地材料，不应
上传或分享。

上游文档列明的已知组合中，Z8 一项为 C 3.11；该版本已被
Nikon 官方 C 3.12 取代（[英文下载页](https://downloadcenter.nikonimglib.com/en/download/fw/608.html)
现提供 `Z_8_0312.bin`），维护者实际使用的亦为 C 3.12，
即上述组合。Z7II C 1.70 为官方现行
版本（[英文下载页](https://downloadcenter.nikonimglib.com/en/download/fw/561.html)）。

因此这一步不是一键操作，仍是本项目目前最高的构建门槛。
取得 EG 后必须以上表大小与 SHA-256 确认无误再构建；若不能
取得 EG，本仓库对使用者而言只能阅读源码与文档。

仓库内 `loader/third_party/z30_container.py` 不是通用提取工具，
不能用于 Z6：它源自 WonderLantern WL-Z30（MIT），只解开
**Z30 C 1.20 这一个**容器——输入大小与 SHA-256、模块名、
已知零偏移全部写死为该版本，掩码由输入自身推导，代码中没有
密钥，也没有可迁移到 Z6 的参数。它存在的唯一目的是构建期
从使用者自备的 Z30 固件中读取下述 12 个字。

## Z30 字形依赖的构成

简体字库由原厂 867 字扩至 3900 字，新增 3033 字（GB2312 一级
3012、可打印 ASCII 20、另加「阱」1 字），来源分三部分，见
`loader/src/build_font_tail.py`：

- **仓库内字形表**（`loader/third_party/z30_120_extra_glyphs_font2.json`，
  3064 条记录）：字形轮廓源自 Noto Sans CJK（SIL OFL 1.1），
  由 WL-Z30 转换，不是 Nikon 字形；其中与 Z6 原厂重合的 44 条
  不采用，实际取用 3020 字。`loader/third_party/noto_cjk_sc_extra_glyphs_font2.json`
  为本项目自有补充表，目前只有「阱」一字，同样是 Noto 轮廓。
  两表与 OFL 许可证文本均在仓库内，无需自备 Noto 字体文件。
- **12 个原厂字**（余剩力占原唯峰干扰映识超）：Z6 原厂简体
  字库缺、Z30 原厂有，且不在上述 Noto 表中。构建期由
  `z30_container.py` 从使用者自备的 `Z_30_0120.bin`（或其
  逐字节准确的 EG）中当场读取；这 12 条原厂字形记录不纳入仓库。
  除这 12 个字与字库度量一致性断言外，Z30 固件不被取用
  任何其他内容。
- `loader/third_party/z30_120_zero_samples.json` 是 511 个
  已知零字节的**偏移量**（WL-Z30 的版本特定观察，MIT），
  不含固件字节或掩码表，仅供上述 Z30 容器解开之用；直接
  提供 Z30 EG 时不经过它。

结论：自备 Z30 C 1.20 官方固件即可走通字库构建，无需另行
提取或再生任何字形表。`--no-font` 可跳过字库尾巴（则不需要
Z30 固件），但 resident 指纹随之不同、简体自有文字多处成
方框，仅供初期调试（bring-up），不是现行批次，功能包须按该次构建的
指纹重新打包。

## 文件放置位置与构建命令

文件可放在任意本地路径，以参数或环境变量（`Z6_STOCK_EG`、
`Z30_STOCK_EG`）指明；放在本目录亦可，本目录除文档外全部
排除跟踪，不会误入版本库。以下命令假定两份输入放在本目录，
并从**仓库根目录**执行（不是从本目录执行）；顺序不可颠倒，
先构建 loader，功能包再读取其清单。两个 `--out-dir build`
均为相对当时工作目录，产物分别落在 `loader/build/` 与
`packages/build/`，目录不存在时由脚本自动创建。

```sh
cd loader && pip install -r requirements.txt
python3 src/build_release.py \
  --stock-eg ../firmware/eg1620_038000.bi \
  --z30-firmware ../firmware/Z_30_0120.bin \
  --out-dir build
cd ../packages && pip install -r requirements.txt
python3 build_packages.py --stock-eg ../firmware/eg1620_038000.bi --out-dir build
```

`build_release.py` 的 `--skip-loader` 只跳过 loader 本体的重建、
复用输出目录已有的 `loader-eg.bin` 与清单，**不免除原厂 EG**：
`--stock-eg`（或环境变量 `Z6_STOCK_EG`）仍必填，缺了直接报错
退出。产物中的 `OFL-Noto-CJK.txt` 也不是无条件产物：只有带
字库尾巴的构建（未加 `--no-font`）才把许可证复制到输出目录，
`--no-font` 构建不写它（目录里若有旧的一份，是上次构建留下的，
见下「构建失败不删旧文件」）。

功能包构建读取上一步生成的 `loader/build/loader-manifest.json`
与 `release-manifest.json`（宿主地址与 resident 指纹以清单
为准；发行清单缺失时包构建静默回退基础 resident、产物在发行
固件上得 `S=05`，须核对构建打印的 resident 来源行）；GRID、
PIXEL、AF、REMOTE 四包另需 `clang`、`ld.lld`
与 `nm`（逐字节一致为 clang 23.1.8，其余四个日常包与 DEMO
模板不受影响）。参数细节
见 [`../loader/README.md`](../loader/README.md) 与
[`../packages/README.md`](../packages/README.md)。地址全部
硬编码且带原字节断言，只适用于 C 3.80；其他版本会在断言处
失败，不会生成看似可用的产物。

## 缺失或不符时的报错

- 未给 Z6 EG（无 `--stock-eg` 且未设 `Z6_STOCK_EG`）：
  `stock Z6 C 3.80 EG required: pass --stock-eg PATH or set
  Z6_STOCK_EG (...)`，退出码 1，不生成任何文件。
- EG 路径不存在：Python `FileNotFoundError`（在依赖导入之后、
  读取输入之时）。EG 长度不符：`build_loader.py` 长度断言
  `AssertionError`；版本不符但长度偶合时，随后的原字节断言
  逐处失败。
- 未给 Z30 固件且未加 `--no-font`：`stock Z30 C 1.20 EG
  required for the font tail: pass --z30-firmware PATH or set
  Z30_STOCK_EG (or --no-font)`。注意此检查在 loader 构建
  完成之后才发生，输出目录中会留有中间产物；本次构建不写出
  新的 `EG162080.BIN`，但**构建失败不会删除输出目录中已有的
  旧文件**——若目录里原先有旧批次的 `EG162080.BIN`（或旧的
  清单与许可证），它会原样留着，看起来像构建成功。判断构建
  是否成功须看退出码与本次打印的清单，不得只看文件是否存在；
  换批次构建前应先清空输出目录或核对文件时间与校验值。此
  「失败不删旧文件」对其他构建失败（断言、校验不符）同样成立。
- Z30 文件不符（大小或 SHA-256 不对）：`ValueError: Original
  Z_30_0120.bin SHA-256 mismatch; only stock Z30 C 1.20 is
  supported`，在解开容器之前即拒绝。

## 逐文件说明

| 文件 | 作用 | 执行方式 |
| --- | --- | --- |
| `README.md` | 本清单：自备材料、校验值、门槛与报错 | 文档，无需执行 |
| `AGENTS.md` | 面向自动化工具的英文规则 | 文档，无需执行 |
| `.gitignore` | 本目录除文档外全部排除跟踪 | 由 git 读取 |
| 本地固件文件（不纳入仓库） | 见上表 | 作为构建输入或刷机恢复文件，不直接执行 |
