# 历史关键批次清单

只列里程碑与转折批次；同日中间轮次（尤其 2026-12-13 至 15 的
哈希后缀批次与像素 v22 至 v39 的逐版包）不在本表逐一列出。
任何批次的二进制均不在仓库内，须以自备固件在本地构建：
修改过的固件含 Nikon 原厂固件，功能包须按构建者自己的 loader
清单打包。表中已放弃项（60 分钟录像、DCIM）仅为历史记录，
不是功能。「真机结论」只记真机事实，模拟器通过不记为验证。
`release-f2108f45` 为公开基准版。公开前的批次不保留批次目录，
只剩本表与下文的历史记录，近期三批的校验值清单并入文末；
基准版及此后发布的批次均保留各自的批次目录，不因被新版取代而删除。

批次命名规矩为 `release-<EG162080.BIN 的 SHA-256 前八位>`，
不带功能词或日期；历史批次亦按此
编号，功能与改动列在编号之后的内容栏。同 resident 仅更新
功能包不产生新的固件批次：更新并入所属批次记录，该批组成以
最新功能包为准、`SHA256SUMS` 按此计算，不另设副本目录，本表
仍可按包名与版本单列并注明所属批次；未并入所属批次的单独
留档或中间更新（如有）方以日期与用途命名。

| 批次 | 日期 | 内容（功能／改动） | 真机结论 | 被谁取代 |
| --- | --- | --- | --- | --- |
| 原型（无批次名） | 2026-12-12 | loader 链路、页表、包格式、虚拟卡矩阵 | 未上真机 | 2026-12-13 多包批 |
| release-a3d143ec | 2026-12-13 | 肩屏宿主与倒计时 | 倒计时真机成功 | release-60e6fd1e |
| release-60e6fd1e | 2026-12-13 | 慢门开关加拨轮选档（步进拦截） | 拨轮与实曝未通 | 2026-12-14 六项修复 |
| release-203d4e09 | 2026-12-14 | 六项修复：跳变、假曝光、短曝光声、遮挡、灭屏 | 部分有效，机制仍脆弱 | release-c67390a3 重写 |
| release-c67390a3 | 2026-12-14 | 自有 loader 重写：宿主拥有机制、音频消费任务、电源闩锁 | 架构定型 | 后续同日批次 |
| release-aa04e7ab | 2026-12-14 | GRID：0.618 线型与框外遮挡四处根因 | 真机成功；此后至菜单方案 B 前仅更新包头指纹 | release-64a6374b（GRID v2 合页） |
| release-4d4457bf | 2026-12-14 | 肩屏与主屏慢档同步、关机灭屏 | 真机修好 | release-e559558f |
| release-e559558f | 2026-12-15 | 推导钳制钩与 119 对表补全 | 慢门实曝与 EXIF 真机正常 | release-bc4d3666 |
| release-bc4d3666 | 2026-12-15 | 快门声改三路线共同回调旁听；双开关持久化 | 全部真机成功，功能线收尾 | release-f4775486 |
| release-f4775486 | 2026-12-15 | 摇杆首发、菜单 10 行 | 视频瞬间取消等三件暴露 | release-3b5e262d |
| release-3b5e262d | 2026-12-15 | 干净版：移除 60 分钟录像与诊断钩子、删功能日志 | 无真机验证记录 | release-802c60d8 |
| release-802c60d8 | 2026-12-15 | 语言缓存刷新、默认扩展 OFF、改名副屏计时 | 待真机即被像素线推进 | release-7d1eb22b |
| release-1be67889 | 2026-12-16 | DCIM 免拔卡方案 | 未采用，未刷入真机，作废 | —（已放弃） |
| release-7d1eb22b | 2026-12-16 | 像素触发与 Z7/Z7II 对齐（吃全按、等稳、关回放） | 稳定门限误判，未拍 | release-0118a820 起逐版 |
| release-543076cb / release-e3a5b20b / release-c4a594b9 | 2026-12-16 | 全按四层拦截逐层补漏 | v20 四张真机成功 | release-ab0c00f3 |
| release-ab0c00f3 | 2026-12-16 | 修 group3 注册缺陷；像素子页、8 张、标定 v22–v39 的固件基线 | 8 张真机成功；标定多轮未存表 | release-cb021c38 |
| release-cb021c38 | 2026-12-16 | HUD 宿主首版（定时器驱动） | 后证为故障根源 | release-dba24b34 |
| release-876b8f08 | 2026-12-17 | 简体字库扩至 3899 字、名称恢复准确形态 | 真机刷入成功 | release-74147d34 起 HUD 轮次 |
| release-74147d34 / release-bbdc8637 / release-e5fe7399 | 2026-12-17 | HUD 方框、kind、菜单防御 | 乱码与快门保护的根因当时未确认 | release-dba24b34 |
| release-dba24b34 | 2026-12-17 | HUD 照 Z7II 架构重做；32 张、标定子菜单、全程提示 | 标定四档全满 | release-a3c3cb55 |
| release-a3c3cb55 | 2026-12-17 | 横幅过期修复；机内 NEF 标记 v47；成功立刻消失 | 标记日志确认成功 | release-3765d31a |
| release-80f670c0 | 2026-12-17 | HUD 宽框尝试 | 废弃批，不应刷入 | release-3765d31a |
| release-3765d31a | 2026-12-17 | HUD 接口 v2（包传几何、固件量宽擦并集） | 当时未真机验证，后批继承 | release-fdbd0bf9 |
| release-fdbd0bf9 | 2026-12-18 | EVF 横幅几何 | 切屏提示丢失 | release-fe870ae3 |
| release-fe870ae3 | 2026-12-18 | 每轮刷新重画提示框 | 取景器提示真机正常 | release-b0128ce4 |
| release-b0128ce4 | 2026-12-18 | 子菜单组扩 8、对焦加强真子菜单 | 未单独验证即推进 | release-8b8002c2 |
| release-8b8002c2 | 2026-12-18 | HUD 三档字号、距离小字贴条 | 未单独验证 | release-46e7653d |
| release-46e7653d | 2026-12-18 | 子页 8 行、补「阱」、陷阱与自动并入 AF | 真机运行但暴露乱码与连拍问题，不构成验证 | release-ef520904 |
| release-ef520904 | 2026-12-18 | 真三级子菜单、菜单样式恢复、AF 列表选择 | AF 使用无问题（15:30 确认） | release-545b3044 |
| release-545b3044 | 2026-12-18 | 取景灰度帧宿主；运动改画面差分 | 真机运行；2026-12-19 打开扩展曝光卡死加快门保护（v18 事件 wrapper 压在慢门稳定字影子窗口背衬上） | release-64a6374b |
| release-f152286a | 2026-12-19 | 事件 wrapper 搬 B 洞退役 EXIF 表区；构建期别名账断言；测试影子页与固件同内存 | 未单独真机（修复原样并入 release-64a6374b） | release-64a6374b |
| release-64a6374b | 2026-12-19 | 慢门修复加存储卡指示灯与菜单方案 B（53 钩子；八行+DEMO，合页改名；存储卡指示灯中间批次作废） | 2026-12-19 在一台 Z6 上整批真机验证成功，各细节未逐项验证；同日 900″ 真机实曝成功（长曝光降噪关，EXIF 具体秒数与倒计时全程未逐项验证），指示灯关状态连拍等其余细节未逐项验证 | release-f2108f45（非缺陷批，被开机提速批取代） |
| release-f2108f45 | 2026-12-19 | 开机等待：零固定延时、100 ms 轮询至多 131 次（前 50 次原厂界面门 `0xC181F930` 加存储卡就绪，第 51 次名义 5.0 秒起只看卡回退）；`WL.LOG` 首行 `LOADER S=NN` 记检查次数（十六进制，名义等待 (N-1) × 100 ms）；固件对上一批仅回调 98 字节、日志标记 2 字节、resident 与尾 CRC，钩子 53／28 不变；九包整套重打包，SOUND v7／PIXEL v52／REMOTE v11 性能更新随批上机 | 2026-12-19 维护者刷机确认开机速度提升、基本正常；当次日志 `LOADER S=07`（第 7 次，名义约 0.6 秒自回调，一次样本），AF／GRID／JOY／LAMP／PIXEL／REMOTE／SLOW／SOUND 八包与 MENUHOST 均 `S=01`，DEMO 不在当次日志；同日维护者真机确认 SOUND v7／PIXEL v52／REMOTE v11 功能正常；扩展曝光 ON 开机、广播提前拉起、唤醒、无卡与 `NN` 稳定性未逐项验证；900″ 与 HDMI 为 release-64a6374b 的结果 | release-d5c35687 |
| release-d5c35687 | 2026-12-20 | GRID 裁切标记生成时写入（原厂 crd 结尾 append 钩子 0x10194902 + 36 字节包装，处理表 +16 xmp_fn，坐标读拍摄记录 CropArea 矩形，守卫 fail-closed，删后台任务/扫描/改文件）；grid_set 经 tl_block INIT 可注册；钩子 54/28；随批 SOUND v9 间隔静音、PIXEL v54 统一取消、GRID v5，六包只变 resident 字 | 2026-12-20 在一台 Z6 上真机确认：GRID 4:3 画幅拍 NEF、拍完立即关机，Lightroom 读出 5364×4024 可恢复裁切；PIXEL v54 与 SOUND v9 使用正常。取消与静音细节、连拍、其他比例与 DX 等未逐项验证 | —（本表末批） |
| keysim（REMOTE v8 + AF v11） | 2026-12-18 | 模拟半按全按首版 | 对焦为真实对焦；确认忙状态判据缺陷 | REMOTE v9 / AF v13 起 |
| AF v12–v15 | 2026-12-18 | 功能自行退出问题审计、固定持有、由日志确认根因、启动方式恢复 | v14 日志无自行退出与误报 | AF v16 |
| AF v16 | 2026-12-18 | 陷阱 AF-ON 点按开关 | 真机确认成功 | 包体未变，随 release-64a6374b 整批、release-f2108f45 日志 `S=01` |
| REMOTE v4–v8 | 2026-12-18 | 原厂广播、日常快播、记开关、模拟按键 | v6 日常链全通；v8 连发丢张 | REMOTE v9 |
| REMOTE v9 | 2026-12-18 | 约定触发帧排队、固定持有、张间隔 | 单发与连发 3 张真机成功，相机端验证完成 | 随 release-64a6374b 整批；v11 于 2026-12-19 真机确认功能正常 |
| 性能包更新（SOUND v7／PIXEL v52／REMOTE v10→v11） | 2026-12-19 | 后台解码、标记分块；REMOTE v10 日志合并写与 OFF 500 ms 同日被 v11 取代（移除卡上日志、按状态唤醒后台任务，OFF 500 ms 保留），v10 未上真机、不应使用；当时 resident 不变、只换三包 | 当时未真机验证（专属与整合 Unicorn 通过，不记为真机验证）；三包版本内容随 release-f2108f45 重打包上机、日志 `S=01`，同日维护者真机确认快门声／机内标记／遥控快门功能正常（PIXEL v52 实际加速未实测） | 版本内容随 release-f2108f45；release-64a6374b resident 的三包文件勿与 release-f2108f45 固件混用 |
| GRID v3→v4（裁切标记） | 2026-12-19 | 所属 release-f2108f45（resident `0xdff4cec7` 不变、只换包，固件与其余八包不变）：画幅子页六行含裁切标记（默认开），拍摄后约 1.5 秒空闲时将裁切写入 NEF 内嵌 XMP（Adobe `crs:`）作原地同长补丁，只标 NEF、JPEG 不标，不要与像素变化拍摄同时开启，拍完等几秒再关机或拔卡；同日摘除 `GRID.LOG` 出 v4 干净版（不写日志，10,696 字节，SHA-256 `8bec504fd38940cc16b75ffce83b305f6bfbd80702495aada321ba4508317a0b`），并入 release-f2108f45，该批组成与 `SHA256SUMS` 以 v4 为准 | v3 裁切标记真机确认成功（维护者回报成功，细节未逐项验证）；v4 本身改动仅删日志与版本号，离线对照标记字节同 v3（离线对照不记为真机验证） | —（v4 并入 release-f2108f45） |

## 近期旧批次记录

上表里程碑之外的批次组成、差异与当时注意事项，集中记于本节。
本节的缺陷批次与中间批次不应再刷入；`release-64a6374b`
不是缺陷批次，只是被 `release-f2108f45` 取代。任何批次均须
固件与功能包整套同用、不得混批。

### release-545b3044（2026-12-18）

固件批次 `release-545b3044`（resident `0x2e2dacdf`），
其中 AF 与 REMOTE 为同批后续只换包的最新版本。批次目录
已移除，校验值见文末清单。本批含已知缺陷：
打开扩展曝光开关即卡死并触发快门保护（普通模式、正常档位
亦然，根因为像素 v18 的事件 wrapper 压在慢门稳定字影子窗口
的物理背衬上，开关一开即盖坏 live 代码），
其扩展曝光开关不应再打开。

| 文件 | 版本与来源 | 真机状态（当时记录） |
| --- | --- | --- |
| `EG162080.BIN` | release-545b3044固件，34,815,510 字节；含 loader、当时全部宿主（无存储卡指示灯宿主）、3900 字简体字库 | 已真机运行（下述 AF v16、REMOTE v9 均在其上确认）；AF 画面差分自动拍摄已在真机实际拍出多组，说明取景帧拷贝路径在该模式下真机运行过；但未做单独仪器化验收、各拍摄模式／帧率影响未逐项确认 |
| `SLOW.PATCH` | v7，release-545b3044（包体自 2026-12-15 定型后仅更新包头指纹） | 功能线已验（实曝／EXIF、双开关、倒计时）；该批组合未逐项验证 |
| `SOUND.PATCH` | v6，release-545b3044 | 功能线已验（快／长曝光声、预览、音量）；该批组合未逐项验证 |
| `GRID.PATCH` | v1，release-545b3044（内容自 2026-12-14 未改） | 仅 0.618 与遮挡真机成功；四比例／四线型逐项未记录 |
| `JOY.PATCH` | v2，release-545b3044 | 未逐项真机确认 |
| `PIXEL.PATCH` | v50，release-545b3044 | 4／8 张系列、四档标定表、机内标记已验；16／32 正常系列尚未完成真机验证 |
| `DEMO.PATCH` | v4，release-545b3044，开发者示范 | 十档均未真机验证 |
| `AF.PATCH` | **v16，只换包**（`release-545b3044` 的 AF v16 包更新，32,108 字节） | 2026-12-18 该批字节真机成功（陷阱 AF-ON 点按开关、整包使用）；距离／绿框／跟踪等逐项未全 |
| `REMOTE.PATCH` | **v9，只换包**（10,576 字节） | 2026-12-18 真机确认单发与连发 3 张、日常广播 |
| `release-manifest.json` | 当时批次清单（目录已移除） | resident 见上 |
| `OFL-Noto-CJK.txt` | 字库尾巴的 Noto OFL 许可证（同现行批） | — |
| `SHA256SUMS` | 本批全部文件校验值（见文末清单） | `loader-manifest.json` 一行除外（该文件含本地绝对路径，跨机器必然不符） |

本批在 `release-fe870ae3`（取景器提示真机确认，修复 `release-fdbd0bf9` 切屏
丢横幅）之后，历 `release-b0128ce4`、`release-8b8002c2`、`release-46e7653d`、
`release-ef520904` 叠入子页 8 组、HUD 三档字号、子页每组 8 行、字库
补「阱」、嵌套子页与菜单样式恢复，至本批再加取景灰度帧宿主
（逐批见上表）；嵌套子页与字库随 AF 真机使用。本批其余六包
包体与再上一批逐字节相同、只换包头章，新宿主组合（字号档、
菜单往返等）未逐项真机验证。

release-545b3044原始随附的 AF 与 REMOTE 均为旧版，该批以 AF v16 与
REMOTE v9 为准，文末校验值清单亦按此计算；不应使用旧包，也不应改写其
包头指纹。AF v11 至 v15、REMOTE v8 含已知的忙判据缺陷
（旧直接拍摄接口的忙字节在模拟按键路径上不动，等忙判据失效），
不应使用。

### release-f152286a（2026-12-19，未单独真机验证）

`release-f152286a`（resident `0xc361da1e`，批次目录已移除，
校验值见文末清单）只修一件事：`release-545b3044` 打开扩展曝光开关
即卡死并触发快门保护。根因为像素 v18 的事件总线 wrapper
位于固件 `0x1002f4c0`，正是慢门稳定字影子窗口 `0xcc42f4c0`
的物理背衬，开关一开即盖坏 live 代码。本批将 wrapper 搬至 B 洞
`0x10d32850`，构建期加别名账断言（全部三处影子窗口与代码／
数据洞重叠即失败），其余行为不动：固件与 `release-545b3044` 的差异
仅 wrapper 搬家、钩子分支、resident 与 CRC，八个包（AF v16、
REMOTE v9 内容同上批）仅更新包头指纹 4 字节。本批未单独真机验证，
修复原样并入 `release-64a6374b`，不再单独刷入；当时注意事项为刷入
前先删卡上 `Z6\SLOW.CFG`（卡死时开关可能已写为 ON）、900″
首测只看显示勿整档实曝（后续 `release-64a6374b` 已于
2026-12-19 900″ 真机实曝成功）。

### release-64a6374b 的形成（2026-12-19）

本批不是缺陷批次：2026-12-19 在一台 Z6 上整批真机验证成功
（细节未逐项验证），同日 900″ 真机实曝与 HDMI 横幅正常均为
本批结果；其后被开机提速的 `release-f2108f45` 取代。
本处只记形成过程：慢门内存
重叠修复原样保留，加存储卡指示灯开关（固件在原厂点亮入口
`0x101e5352` 一个钩子：开透传、关直接返回、刷固件闪烁放行、
熄灭与 AF 辅助照明不碰；独立 `LAMP.PATCH` v1，零定时器／
子页组／输入槽）与菜单方案 B（每包一行、日常八行，DEMO
最后共九行，组 7 仍空，值列短写）。固件对 `release-f152286a` 的差异
仅指示灯钩子／宿主／跳板、编辑禁区表一端、resident 与尾
CRC16；AF／REMOTE／SOUND／DEMO 与存储卡指示灯中间批次逐字节相同；
SLOW v8／GRID v2／JOY v3／PIXEL v51 为合页改名真改，配置与
标定表兼容。同固件、菜单方案 B 之前的存储卡指示灯中间包组合（`release-64a6374b`）作废，未发布；
`release-f152286a` 未经真机验证即被本批取代。相对慢门修复批，
AF／REMOTE／SOUND／DEMO 仅包头四字节不同，LAMP 为新包。

### release-f2108f45 的形成（2026-12-19）

本处记形成过程：开机等待此前沿用 WL-Z6 的固定 5 秒，扩展因此明显晚
于原厂界面出现。维护者要求提速后，参照状态门加轮询的路线
改写自有开机回调：零固定延时、100 毫秒轮询至多 131 次，前
50 次同时检查原厂界面门 `0xC181F930` 与存储卡就绪，第 51 次
（名义 5.0 秒）起退回旧行为只检查存储卡，故最坏情形不早于
旧行为放弃。固件对 `release-64a6374b` 仅回调 98 字节、日志
标记 2 字节、resident 与尾 CRC，钩子 53 处加数据差异 28 处
不变；九包整套重打包，同日性能三包 SOUND v7／PIXEL v52／
REMOTE v11 随批上机。构建机验证为 Unicorn 开机等待 59 项与
模拟器回退路径 `S=33` 等（均非真机证据）；
2026-12-19 维护者真机刷入确认速度提升、基本正常，当次
`LOADER S=07`、八包与 MENUHOST 均 `S=01`（DEMO 不在当次
日志）；同日维护者真机确认 SOUND v7／PIXEL v52／
REMOTE v11 功能正常。扩展曝光持久化 ON 开机、遥控广播提前拉起、
待机唤醒、无卡开机与 `NN` 稳定性未逐项验证。

## 旧批次校验值清单

以下为三个已移除批次目录当时的 `SHA256SUMS` 原文，仅作历史
对照；`loader-manifest.json` 一行记录原始构建，跨机器必然不符。

### release-545b3044

```
545b30441288fa0b2d982ade4674f8114257a793d717df6089d4cced65a24d6f  EG162080.BIN
468ff5f3ec1911ee12537b349e5e55db9229c6e5301943564ffa5652378645da  SLOW.PATCH
6b5c9f087453094af4669c9a50840a2783a385b78e9ec040984976ffd47e5775  SOUND.PATCH
eb86ae81e8339d4f6cb9f6373e15520bd5403fe7938ee007d489977dbad60f56  GRID.PATCH
27f54ab3e235d3029ed441cebc4200d7f7d9dc8487dab4357e659299bfe08a9d  JOY.PATCH
675349b13a041cf2f265f6860c64d2ee40b3b127db1c1663761f99ed03a198ba  PIXEL.PATCH
904154b103a2c44dc9e91bae4b57d059b3579b404780b59e8dad314332fe9f6a  DEMO.PATCH
64c584a054f893662c9e00b38b8e10b2f09c57eb13580475af2af4792874f394  AF.PATCH
e156a855d784d70bb1b0a45de3a89abb8290511561d392baa0465bf4a0654c69  REMOTE.PATCH
60158ea710d2c995c3e16f675535902b95100bb5236b6ff8eb61f1200ae19aa4  release-manifest.json
8350600027e8c1ab22575e76b87e854f7e2583402951b87fe416b97e8cb2cc90  loader-manifest.json
70d45ca6e59e052c4d4ddc7efe094493e13d1baf1a3b93e88bf03e683e1d1c80  OFL-Noto-CJK.txt
```

### release-f152286a

```
f152286a5e5c9041b4c34ca8c6245b9ea5a0feaca159342cc687f9189e0648f6  EG162080.BIN
f2f4781233db37832efb41865b916366597e4d7aaf81c2c427c08104aad9447a  SLOW.PATCH
8de4270176023246f0b16a686eb626adae1e6fa3ae0b4187aa1c07a36dd9022e  SOUND.PATCH
73f10c7206cf17e8c4336232b23202fb8ce26fc68bd927c5f5124fae92c09199  GRID.PATCH
aa9ac67fb137a2d16b68de7b4cddf7ede77024fa39fdaffbe812aa8353e67d13  JOY.PATCH
f8bf47e87a947da6cb45a29b3cc2470c465b6d4b9eb67fd1d8bfa5cd1b41a0c9  PIXEL.PATCH
b5dabdd8f8a33c329ce4397f367eaa6586bc5f030d0b25d6212a8d5697b56c39  DEMO.PATCH
d930279e20b987a9e6b358ae9de25b489e8de81c68086ee2710b34ecd1800c07  AF.PATCH
c7918cbceaaacdbc33ece53e418226c4b1c548993efc76e7fc53b084f5b211d6  REMOTE.PATCH
c12fa032cbb74bc3c9e194c07baa742060f1b4f37a170df65fe67386257c1844  release-manifest.json
2b81b17a3b762a691a04561a74cdd30d8220f9e6b0ff43e5c254416cdde34d76  loader-manifest.json
70d45ca6e59e052c4d4ddc7efe094493e13d1baf1a3b93e88bf03e683e1d1c80  OFL-Noto-CJK.txt
```

### release-64a6374b

```
598df71a95c964b7350613348cd2dc5be898d1d2f9406ce409e23cbebf2ed344  AF.PATCH
863e11d01e6788d1ef4717578e7420788b8ee21131de9717502a7d1c4d686b70  DEMO.PATCH
64a6374b9c17a08b58d389122313f9f6982f75b60683762be2384bb61f6932e1  EG162080.BIN
b9317eda7ed76a23c74c397539e65815d9f581cb868529157f761a8a16aed8af  GRID.PATCH
75ed8736cea400475d2c0cf230ab43de8569d65ef124f9b3e4798a72a143d690  JOY.PATCH
a6033c9558ab645d2a7a5d7a01277f075fee6ffe5634afbce9ee052e228bf3f9  LAMP.PATCH
70d45ca6e59e052c4d4ddc7efe094493e13d1baf1a3b93e88bf03e683e1d1c80  OFL-Noto-CJK.txt
d4115da87cfa4f14265d622d2480c95924090e19077820dd4088757cd0043281  PIXEL.PATCH
6fa1adc285d586dd31804860e915adef92760902d1e80300ccaf3e11ec485aed  REMOTE.PATCH
0cb57af6a8c2ad84da8d40bf9e68d04c3603d52d8f260d3c78644852d99b5fb0  SLOW.PATCH
250b0c27f08a6397b4f8654de6a0e863dbe8f191fdabd52931140c5b430f178c  SOUND.PATCH
e3082d2ea27ee0483240f5fb49abd2a21700076ee2a35cf09c6c74a6faf01bf8  loader-manifest.json
bcbc26c618b0e377d567dae60a7dc4981fae5cc6e53505a54f44df65efcdadb8  release-manifest.json
5a1ee25e11afd8d92bbe22b7c9eddff5543b9be4fd4d153a63d199a3b17d4b7f  测法说明.md
```
