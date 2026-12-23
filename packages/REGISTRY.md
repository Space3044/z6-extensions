# 固定编号总账

本文件是本项目全部固定编号的唯一登记处，覆盖 loader 宿主、功能包与
仓库外的探针。新增、变更或退役任何编号，必须在同一改动
中更新本文件；源码注释只引用本文件，不再各自声明编号归属。

路径缩写：`EXT/` 为本仓库根目录。「仓库外探针」指未收入本仓库的
一次性真机探针；其编号仍登记于此以防冲突，但源码不在本仓库内，
下表因此不列源码路径。

## 原厂定时器槽

原厂空闲槽经全固件扫描确认仅有九个：
`0x0C 0x0D 0x0E 0x0F 0x16 0x1A 0x1D 0x1E 0x26`，现已全部占用
（9/9），无预留。`timer_start`（`0x10408ED8`）为一次性定时器，
槽被占用时返回 0 且不覆盖原有登记；持续运行靠回调内自行重排。
因此编号冲突不会崩机，但后到者会静默失去定时器，必须按下方规则
把失败变成可见错误。

| 槽 | 归属 | 用途 | survive | 登记处 |
| --- | --- | --- | --- | --- |
| `0x0C` | 固件（loader） | 焦距刷新，75 ms / 500 ms，准常驻 | — | `EXT/loader/src/build_loader.py`（`FOCAL_RT_TIMER_ID`） |
| `0x0D` | SLOW | 肩屏倒计时 | — | `EXT/packages/slow/slow_pkg.py`（`TIMER_ID`） |
| `0x0E` | sound 宿主 | 播放看门狗 | — | `EXT/loader/src/sound_host.py`（`TIMER_ID`） |
| `0x0F` | slow-tier 宿主 | 瞬态 | — | `EXT/loader/src/slow_tier_host.py`（`OFF_TIMER_ID`） |
| `0x16` | PIXEL | 上膛轮询，25 ms | 是 | `EXT/packages/pixel/pixel_pkg.py`（`PIXEL_TIMER_ID`） |
| `0x1A` | HUD 宿主 | 横幅超时 | 是 | `EXT/loader/src/hud_host.py`（`EXPIRE_TIMER_ID`） |
| `0x1D` | 探针公用槽 | LVPRB（当前探针）。同一张卡只放一个探针 | 是 | 仓库外探针 LVPRB（源码不在本仓库） |
| `0x1E` | AF | 常驻链 | 是 | `EXT/packages/af/af_pkg.py`（`TIMER_ID`） |
| `0x26` | REMOTE | 常驻轮询，INIT 起占用；v11（现行批 `release-8c77cba8`）OFF 闲置 500 ms、在途／ON 恒 100 ms（ON 100 ms 为原厂状态机采样语义，不缩短）。旧 AUTO 已退役，不得再放入存储卡使用 | 是 | `EXT/packages/remote/remote_pkg.py`（`TIMER_ID`） |

survive 指启动后打了进出菜单 clear-all 不清除的标记；「—」表示
本文件未登记该属性，以源码为准。

不使用定时器的组件：GRID（裁切标记为固件 XMP 接触点的生成时处理函数，无任务）、JOY、LAMP、DEMO、SOUND 功能包（后台解码为事件唤醒任务 `Z6SNDLD`；v9 另有间隔拍摄轮询任务 `Z6SNDIV`，开关开 500 ms／关 1 s 睡眠循环，无定时器），以及菜单、
input、toplcd、grid、lamp 存储卡指示灯、wide_af 宽区域宿主（十六处接触点分派，单注册者为 AF，零定时器/任务/锁）、AF 包内取景灰度帧（纯拉取，轮询节奏用 AF 自己的链；识别 RAM 关联槽七个由 AF 独占，其他包不得换槽或第二次占用，探针 LVPRB 不得与 AF 运动同时装钩）。

退役警告：`0x18` 为原厂在用槽，不得占用，也不得沿用旧代码的写法。

### 定时器规则

1. 九个槽已满。新的常驻功能不领取新槽，也不必领槽：优先在包内
   自建任务、以原厂任务延时 `0x10170CCA` 睡眠定节奏（创建形态
   照 `au_ensure_consumer`／`pix_ensure_worker`／
   `af_ensure_worker`／`rm_ensure_worker`：RAM 模板
   `0xC18FE314` 的 0x1c 字节描述符整份克隆，只改名域与 -1，
   栈与优先级不应随意修改；只需更新功能包，无需重刷固件），或复用现有定时器链的节奏（须与该链的归属包协调并在此
登记）。宿主 tick 多路复用未实现。除下述一个外当前任务均为事件唤醒、
执行完毕后返回，任务内睡眠轮询皆有界；SOUND v9 `Z6SNDIV`
是常驻睡眠循环（开关开 500 ms 只读原厂间隔状态、关 1 s 只读开关本身，回调不返回），
契约见
   `EXT/loader/FIRMWARE.md` 资源总账。新任务名登记于下方任务名
   表。确需调整槽归属时，先改本文件并说明被让出者的去向。
2. 只启动自己登记的槽；不得停止、覆盖或代管他人的槽。槽忙不构成
   停止他人定时器的理由。
3. 定时器启动失败必须可见报错并 fail-closed：撤销本功能已装的
   钩子与待办，状态置为错误并向相机使用者显示，不得只计数、不得静默
   停留在看似运行的状态。LVPRB 的实现（`lv_abort` 加常驻错误
   横幅与值列 ERR）为参考形态。
4. 探针一律使用 `0x1D`，且同一张卡只放一个探针。

## 其他固定编号

### input 槽（已满）

| 槽 | 归属 |
| --- | --- |
| 0 | JOY |
| 1 | PIXEL |

新的输入消费者不领取新槽，任务路线也解决不了输入槽：须先在本文件中说明复用或让出方案。

### 子页组

尚余一组未分配（组 7）。

| 组 | 归属 |
| --- | --- |
| 0 | SOUND（三行） |
| 1 | GRID 画幅与辅助线（六行，含裁切标记 order 350） |
| 2 | SLOW 长曝光（扩展曝光、肩屏倒计时） |
| 3 | PIXEL |
| 4 | AF 父页（对焦扩展七行，含宽区域侦测） |
| 5 | AF 嵌套页：陷阱对焦（三行，经 `menu_sub_open` 到达，无主入口） |
| 6 | AF 嵌套页：自动拍摄（八行，经 `menu_sub_open` 到达，无主入口） |
| 7 | 空 |

组计数经全套测试为 `[3,6,2,5,7,3,8,0]`（Unicorn）。

### 菜单 order_key

每包一行、按用途排，一屏八行；日常八包以 LAMP 结尾，DEMO（600，仅源码模板）排在日常八包之后，仓库外探针 LVPRB（800）更在其后。order_key 只保相对序。

| order_key | 包 |
| --- | --- |
| 150 | PIXEL 像素变化拍摄 |
| 350 | AF 对焦扩展 |
| 360 | REMOTE 遥控快门 |
| 380 | SLOW 长曝光（父行值空白） |
| 390 | GRID 画幅与辅助线（父行按优先级显比例/线型/OFF） |
| 400 | SOUND 快门声 |
| 500 | JOY 摇杆操作 |
| 550 | LAMP 存储卡指示灯 |
| 600 | DEMO（日常八包之后；仅源码模板，不进发布包） |
| 800 | LVPRB（仓库外探针，排在 DEMO 之后） |

菜单上限 10 行；日常八包 8 行，加 DEMO 9 行，仍留有探针行位置。
值列 80 像素、半角步进 20，最多 4 字符，列内居中；右侧值一律短写（21:9/2.6/4:3/2.35、.618），
列表页保留全名。入口行无箭头。

### 任务名

下表为源码实际写入任务模板名域（client+0x50）的值。

| 任务名 | 归属 | 登记处 |
| --- | --- | --- |
| `Z6SOUND` | sound 宿主 | `EXT/loader/src/sound_host.py`（`lit_name1`/`lit_name2`） |
| `Z6PIXEL` | PIXEL | `EXT/packages/pixel/pixel_pkg.py`（`pix_ensure_worker`） |
| `Z6SNDLD` | SOUND 功能包（后台解码） | `EXT/packages/sound/sound_pkg.py`（`snd_ensure_worker`） |
| `Z6SNDIV` | SOUND 功能包（v9 间隔拍摄轮询，常驻睡眠循环：开关开 500 ms／关 1 s，回调不返回） | `EXT/packages/sound/sound_pkg.py`（`iv_ensure_worker`） |
| `Z6AFPK` | AF | `EXT/packages/af/af_pkg.py`（`af_ensure_worker`） |
| `Z6RM` + 模板尾 | REMOTE | `EXT/packages/remote/remote_pkg.py`（`rm_ensure_worker`） |
| `Z6PVRB` | LVPRB 探针（仓库外） | 仓库外探针 LVPRB（源码不在本仓库） |

REMOTE 只覆写名域前四字节，后四字节仍为原厂任务模板的内容，
实际任务名因此是 `Z6RM` 加模板尾；现行 v11 为此形态；改动它须作为
新版本处理，不得在无关改动中「修正」。新任务名不得与上列
及原厂任务名重复，领取时登记于此，且须写满名域并以 NUL 收尾。

### 包 ID（META pkg_id）

同卡重复包 ID 被 loader 以 `S=10` 拒绝。当前八个日常包加 DEMO 模板：SLOW `SLOW`、
SOUND `SOUN`、GRID `GRID`、JOY `JOY1`、PIXEL `PIX1`（PIXEL 功能包本身，非探针）、AF `AF01`（`0x41463031`，
定义在 `af/af_pkg.py`）、REMOTE `REM1`（`0x52454D31`，定义在
`remote/remote_pkg.py`）、LAMP `LAMP`（`0x4C414D50`）；DEMO 模板 `DEM2`（仅源码，不进发布包）。其余常量在
`EXT/loader/src/meta_section.py`：`HOST` 为菜单宿主预登记，
`SAMP` 为样例夹具，`MENU`/`WL3`/`LV2`/`DEMO`/`HUD1` 为退役
编号，保留以使旧包被正确拒绝，新包不得复用。新包领取四字符
包 ID 时登记于本表；定义放 `meta_section.py` 或包自身均可，但
登记不可缺。
