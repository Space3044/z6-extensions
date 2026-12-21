# 宿主 API 示例索引

本文索引各固件宿主接口在现有功能包中的实际用例：使用某个
接口前，可在此查到应参考的代码。
接口契约本身（描述符布局、返回码全表、机制与限制）见
[`../loader/FIRMWARE.md`](../loader/FIRMWARE.md) 与
[`../loader/AGENTS.md`](../loader/AGENTS.md)；固定编号与资源归属以
[`../packages/REGISTRY.md`](../packages/REGISTRY.md) 为唯一登记处。
本文只作索引，不复制契约。引用以文件与符号名为准，行号为当前批次（`release-8c77cba8`）的大致位置，会随改动漂移。

## 未提供全接口演示包的原因

DEMO 包只演示一行菜单与 HUD 横幅两个接口（横幅十档几何与
字号演示，日常拍摄不应放在卡上）。输入槽 2/2 已满、原厂定时器
槽 9/9 已满，横幅、肩屏数字、曝光事件、取景帧、网格处理表、
音频暂存均为单占用者且无排队：一个把全部接口都演示一遍的包
必然与实际功能争用槽位与占用权，同卡时互相冲突；单独放入
存储卡时演示的形态也不是实际组合中的形态。因此本项目以
实际功能包为用例，本文逐项索引。

共同规则如下：宿主地址一律构建时从 `loader-manifest.json`
读取并置 Thumb 低位（`|1`），不得在包源码硬编码；用清单键前
先重建 loader，非现行清单可能缺键、绑定错 resident。菜单行与子行必须在 INIT 中、菜单完成注册（定版）之前注册；依赖菜单 RAM 块的接口按各自
契约懒注册或在主行注册成功后的 enable 段调用，参考用例时须连同这一前提一并遵守。模拟器与 Unicorn 通过不等于真机验证。

当前资源分配状态（以 REGISTRY 为准）：主菜单
上限 10 行，日常八包 8 行、加 DEMO 9 行；子页 8 组中只剩组 7
（0=SOUND、1=GRID 六行、2=SLOW、3=PIXEL、4=AF 父页、5/6=AF 嵌套）；
原厂定时器表 9/9、输入槽 2/2 已满；新常驻功能不领取定时器槽，应自建任务加睡眠循环，或复用
现有定时器链的节奏，见下节。

## 周期运行：自建任务（不领取定时器槽）

已满的只是原厂定时器表。新功能需要周期运行时，优先在包内
自建任务、以任务睡眠定节奏，只需更新功能包，无需重刷固件；
宿主 tick 多路复用未实现。契约与三项注意事项（模板克隆、
关机时序、不触及 GUI 绘制与输入报告）见 FIRMWARE 资源总账。

- 示例（创建）：`packages/pixel/pixel_pkg.py` 的
  `pix_ensure_worker` 最完整（client 0x60 清零、描述符
  0x1c 自 RAM 模板 `0xC18FE314` 克隆、只改名域与 -1、
  事件加回调加创建加启动、失败回滚、成功才发布、懒做
  幂等）；AF `af_ensure_worker`、REMOTE `rm_ensure_worker`
  形态相同，SOUND `snd_ensure_worker`（`Z6SNDLD`，v7：
  INIT 创建任务但不发送信号，定版 value 函数发送信号，创建失败同步回退）
  形态亦相同，SOUND `iv_ensure_worker`（`Z6SNDIV`，INIT 创建，
  创建后只发送一次信号）亦相同，
  固件侧原形是音频宿主 `au_ensure_consumer`。
- 示例（唤醒）：音频 `au_signal_pending`／`au_consumer`
  （生产者置 pending 位加信号 `0x10170D38`，回调排空）；
  REMOTE `rm_signal`／`rm_worker_cb`（v11：定时器链按
  状态持续信号——有待拍／待启动／待停止或切档等 worker 的
  阶段即在本次轮询发送信号，无待处理事项时不发送。纯边沿信号在 worker 尚未建好
  时会丢；新包若用边沿信号，须有等价的按状态条件补发机制，不得
  假设信号必达）。
- 示例（睡眠）：原厂任务延时 `0x10170CCA`；PIXEL
  `pix_delay` 与 `pix_wait_trigger`（任务里 100 ms 睡眠
  轮询、有界，并发布倒计时横幅），模拟按键
  `packages/common/key_sim.c.inc` 的 `KS_DELAY`（10 ms 一轮）；
  常驻睡眠循环见 SOUND `Z6SNDIV`（回调不返回，开关开 500 ms
  只读原厂间隔状态、关 1 s 只读开关本身）。
- 注意事项：除 SOUND 间隔任务外，当前任务都是事件唤醒、执行完毕后返回，
  任务内睡眠皆有界；回调不返回的常驻睡眠循环现行例为 SOUND
  `Z6SNDIV`。新包采用这一组合时，仍须在真机核对
  循环中关机／息屏／再开与开关关闭后的行为，已有先例不代替
  这一核对。栈与优先级在未解码的模板
  字段内，不应随意修改；忙等
  禁止；循环期间信号只闩锁合并，生产者置标志由循环读；
  任务名登记 REGISTRY。复用现有定时器链的限制（该链归原包所有、
  取景帧纯拉取不是时钟源、输入回调只置标志、横幅刷新未
  暴露回调）见 FIRMWARE 同节。

## 菜单

### 1. 主菜单行 `menu_register`

在自有第八页签里加一行。清单键 `menu_host.register`；包侧
几乎不直调，`packages/common/package_common.py` 的 `build_tail`
（约 L291）在 INIT 骨架里统一代调，主行成功后才跑包的
enable 段。描述符 32 字节：排序键、标志、`{中文, 英文}` 标签
表、值函数、动作函数、上下文。

- 示例：最小的实际功能包 `packages/lamp/lamp_pkg.py` 的 `CONFIG`、
  `value_fn`、`action_fn`、`pack_package`；模板
  `packages/demo/demo_pkg.py` 的 `CONFIG`、`_demo_fns`；
  子页入口行见 `packages/slow/slow_pkg.py` 的 CONFIG
  （标志含组号与入口位）。
- 资源：至多 10 行、每屏 8 行；值列 ASCII、最多 4 字符、
  列内居中，须短写。
- 注意事项：定版后注册得 ERR_STATE；摘要函数仍被调用但返回值不再
  显示，不要依赖摘要；主行不校验组号字节，入口组号写错不会
  报错、会开错页；零行注册时菜单保持原厂。

### 2. 子页 `menu_register_sub`

给一行主菜单挂一页开关与选项。清单键
`menu_host.register_sub`；标准用法是 `package_common.py` 的
`desc_helpers` 返回的 `sub_desc`（约 L228）。

- 示例：`packages/slow/slow_pkg.py` 的 `_enable_asm`（组 2
  两行，可完整查看）；`packages/sound/sound_pkg.py` 的
  `_enable_asm`（组 0 三行加列表描述符，子页与列表页配套的
  样板）。AF 为控制代码体积使用自有精简描述符，新包应使用共享
  发射器，不应沿用该形态。
- 资源：8 组 × 每组 8 行一屏全显；只剩组 7，领取须登记
  REGISTRY。组号静态分配、无运行时仲裁，两包同组会合并成
  一个子页共用上限。
- 注意事项：每个入口至少一行子行，空组会使后续入口不再打开；
  入口行的动作函数永不被调用，懒初始化不要放那里；9 行
  以上不是改一个常数能做到的。

### 3. 嵌套子页 `menu_sub_open`

从子页里再翻一页，共三级，只嵌套一层。代码符号
`menu_sub_open(group, title_table)`，清单键 `menu_host.sub_open`。

- 示例：唯一使用者 AF。`packages/af/af_pkg.py` 的
  `af_act_entry`（约 L595）调用清单地址，组号由模式算出；
  行表 `ALL_ROWS`（父组 4、陷阱组 5、自动组 6，后两组无
  主入口）。
- 资源：嵌套组同样占用静态分配的子页组；新增嵌套页将占用最后一组（组 7）。
- 注意事项：非子页视图、已嵌套、空组、标题为空一律 ERR_STATE，
  且失败是静默留父页；切页签、预览、切语言一律回主视图。

### 4. 列表选择页 `menu_choice_open`

多值选项的列表选择：移动即预览、OK 确认、左键返回并回滚。
清单键 `menu_host.choice_open`，5 行窗口、至多 32 项；共享
发射器 `package_common.py` 的 `choice_desc`（约 L262）。

- 示例：预听型见 `packages/sound/sound_pkg.py` 的
  `vol_action_fn` 与五个回调（`vol_count_fn`/`vol_current_fn`/
  `vol_label_fn`/`vol_preview_fn`/`vol_set_fn`），声音选择
  同构；无预听型见 `packages/af/af_pkg.py` 的 `af_ch_*`
  一组（单描述符打开时现填）。
- 注意事项：宿主只留描述符指针，描述符必须常驻包状态、不能放栈
  上；预览回调里不要落盘，确认才写配置；当前值的星号标记
  是包自己在标签回调里做的，不是宿主功能。

## 显示与取景

### 5. HUD 横幅 `hud_show` / `hud_clear` 等

在拍摄画面上显示一行自有提示，与原厂拍摄信息同层。入口
`hud_show(desc)`、`hud_update(token, desc)`、`hud_clear(token)`、
`hud_version()`（现返回 4）、`hud_state()`（打包状态字，不是
错误码）；清单键 `hud.show` 等。坐标恒按 720×480 提交，固件
按显示语言量宽并换算后屏、取景器与 HDMI 的落点。

- 示例：汇编样板 `packages/pixel/pixel_pkg.py` 的
  `pix_hud_show` / `pix_hud_clear`（约 L6955）；C 侧见
  `packages/af/af_auto.c.inc` 的 `au_hud` 与
  `packages/af/af_colour_distance.c.inc` 的 `afcd_publish`
  （小档字号、主动让行；`hud_state` 的唯一实际调用也在该文件）；十种几何与字号形态见 DEMO 的十档表。
  `hud_update` 与 `hud_version` 没有任何包在调用：同占用者更换文案的当前做法是再次调用 `hud_show`；首个使用
  update 的包须将其视为未经验证的路径。
- 资源：单占用者，无排队无优先级；超时定时器 `0x1A` 归
  宿主，功能包不领取该槽。
- 注意事项：后到者得 BUSY，须由各包之间协调（短提示丢弃、长占用
  主动让行）；只发布、零原厂 GUI 调用，出现不唤醒、等下次
  原厂刷新；菜单中隐藏、回放显示；文案超限整条拒绝不截断，
  构建期宽度检查不分字号，大档文案构建能过、真机仍可能被
  拒绝；框宽只是擦除范围，不应设置无必要的最小宽度；
  HDMI 的落点几何为推断换算，长文案与边界位置应留余量。

### 6. 取景灰度帧（包内，非固件 API）

固件不提供灰度帧接口。识别引擎灰度取景帧（拍照 384×256、
视频 384×216，约 30 job/秒）的接入整套在 AF 包内
（`packages/af/af_lv.c.inc` 的 `aflv_acquire` / `aflv_release` /
`aflv_frame` / `aflv_done` / `aflv_stats`）：无静态钩子、
无定时器，上膛占用时才换七个识别 RAM 槽，解除恢复原厂。

- 示例：唯一消费者 AF 画面差分。`af_lv.c.inc` 的验证链、
  双缓冲与缓存维护；`af_motion.c.inc` 的 `au_lv_arm`、
  `au_lv_disarm`、`au_motion_poll`。
- 资源：七槽单一资源，单消费者 claim；新功能要同一帧须在
  AF 包内做共享分发，不得第二次占用或再换槽。缓冲由包
  提供，轮询节奏自备。
- 注意事项：懒占用、绝不在 INIT；拷贝在识别 job 内同步
  完成，「按需拷最新帧」不存在；领了帧必须归还；尺寸
  generation 变化须重置自有状态；槽非原厂时占用返回 3。

### 7. 网格与画幅 `grid_set`

借原厂网格绘制通道画自有辅助线与画幅框。入口
`grid_set(cfg, table)`，清单键 `grid.grid_set`；固件只持有
五个钩子与分发，处理逻辑全在包里——这是新宿主应优先照的
形状。

- 示例：`packages/grid/grid_pkg.py` 的 `grd_boot`（建处理
  表）、`grd_apply`、`grd_suppress_handler`、
  `grd_frame_handler`、`grd_crop_handler`（裁切处理函数
  必须自己调用原厂显示程序，宿主不代调）。
- 资源：单注册者一张表，后注册直接覆盖、无仲裁；现归 GRID。
- 注意事项：表 +16 `xmp_fn(ctx, buf, meta_ctx)` 是生成时 XMP
  接触点（GRID `grd_xmp_handler` 与 `packages/grid/crop_core.c`
  的 `grd_xmp_fn`：原厂 `crd:` 结尾写完后调用，守卫齐全才经
  原厂有界 append 追加 Adobe `crs:` 字段；无文件输入输出、
  无任务、无日志，JPEG 不标）。处理函数在拍摄元数据链路上，
  必须小而 fail-closed：判空、查 overflow/remaining、只调
  原厂 append。`grid_set` INIT 可用，分发与 XMP 只认已发布块。
  `cfg` 只保存、不使用，实际状态保存在包内，只改 cfg 不会改变显示；
  表必须常驻包 RAM，宿主不校验函数指针；画幅与辅助线共用
  同一通道，画幅开时辅助线不显，同时显示与脱钩原厂开关
  均未实现；GRID 当前在失败时只保存错误码、不报错；新包不应沿用这种
  静默失败形态。

### 8. 肩屏数字与曝光事件 `toplcd_*`

在机顶肩屏显示自有数字（如长曝光倒计时），并接收曝光开始、
结束与安全事件。入口 `toplcd_acquire` / `toplcd_release` /
`toplcd_set_digits` / `toplcd_refresh` / `toplcd_exp_register`；
清单键 `toplcd` 下同名键。完整返回码以
`loader/src/toplcd_host.py` 头注为准（FIRMWARE 未列全）。

- 示例：唯一消费者 SLOW，五入口全用。
  `packages/slow/slow_pkg.py` 的 `ensure_registered`（懒注册，
  挂在所有值与动作回调上，只挂子页行会丢回调）、`exp_cb`
  分发事件 6/7/15/16、`timer_cb` 轮询并在显示值变化时才
  `set_digits`。
- 资源：单占用者加曝光事件单注册者（现为 SLOW；音频宿主先行
  分发是唯一旁路且只供音频）。新功能要曝光事件须先解决共用。
  倒计时定时器归 SLOW `0x0D`。
- 注意事项：每位只许 0–9、空白、秒号只许最右位，非法数字整组
  拒绝（错位会崩伴随 MCU）；电源闩锁不得绕过，安全事件须
  立即释放、不能走定时器；每 tick 直发会队列洪泛；回调须
  轻量；事件 6 只在长曝光路线出现，快曝光开始信号不在此。

## 拍摄与输入

### 9. 音频 `sound_*`

暂存一段 PCM 并经原厂音频路径播放。入口 `sound_stage` /
`sound_trigger` / `sound_stop` / `sound_state` / `sound_diag`；
清单键 `sound` 下同名键。曝光开始与长曝光结束由固件内部
触发，不经功能包；`sound_state`/`sound_diag` 无功能包用例。

- 示例：`packages/sound/sound_pkg.py` 的 `snd_load_stage`
  （读 WAV、包内解码重采样后暂存）、`snd_preview`（唯一
  trigger 调用点，恒为预览）、`snd_stop_host`、`snd_boot`。
- 资源：单声道单暂存，无混音；看门狗定时器 `0x0E` 与消费
  任务归宿主。新功能发声须与 SOUND 协调暂存归属。
- 注意事项：触发与停止全异步，已排队不等于已发声；无延时、重试
  与预备；无静音与快门类型门控（设计决定），亦无设计上的开机
  静音期——但 SOUND 在后台
  解码暂存完成前按快门，该张无声（典型几十毫秒级、大文件几百毫秒级）；
  像素变化系列期间快门声受抑制；
  模拟器不建模音频。

### 10. 慢门档位 `slow_*`

开关扩展曝光档位（60–900 秒十档，固定不可配置）并查询当前
档。入口 `slow_set_enabled` / `slow_get_enabled` /
`slow_current_tier`；清单键 `slow_shutter` 下同名键。

- 示例：`packages/slow/slow_pkg.py` 的 `ext_action_fn`
  （设开关、持久化意图、回读镜像）、`sync_tier`、
  `sync_enabled`、`_enable_asm`（INIT 读配置后恢复开关）。
- 资源：静态表占四个空洞，宿主瞬态定时器 `0x0F`；开关关或
  无调用方即原厂行为。
- 注意事项：表必须开机即在 ROM，不得改运行时修改；验证应以实际曝光与 EXIF 为准，不能只看显示档位（显示扩展
  档不证明实际曝光）；
  关闭可能延迟生效，配置记意图；PTP 选扩展档不可用。

### 11. 输入 `input_register`（重映射与全按拦截）

在原厂输入报告与快门事件的单一接触点上注册处理函数。入口
`input_register(slot, fn|1, ctx)`，清单键
`symbols.input_register`。槽 0 为菜单与回放按键重映射，槽 1
为全按拦截；报告路径先跑槽 1，未被拦截才恢复全按位再跑槽 0。

- 示例（重映射）：`packages/joy/joy_pkg.py` 的
  `joy_register_input` 与 `joy_handler`（仅主菜单与照片回放
  把摇杆翻译成方向与 OK，拍摄与 i 菜单不动）。
- 示例（全按拦截）：`packages/pixel/pixel_pkg.py` 的
  `pix_input_register` 与 `pix_input_handler`（约 L1256）。
  一个处理函数接六种入口形态：输入报告（全按位已掩码）、
  固件四层（src=0 全按发布器、1 配对分发、2 事件总线、
  4 拍摄请求兜底门）、包内第五条路线（src=3，
  `pix_disp_install` 上膛时校验签名后换入 `pix_dispatcher`，
  从不换回、靠门控放行）。写处理函数以该文件注释与
  `loader/src/input_host.py` 为准。
- 资源：槽 2/2 已满、无多路复用；新输入消费者没有现成路，
  须先改 REGISTRY 说明复用或让出。
- 注意事项：回调内不得文件输入输出、分配或日志；注册无占用检查
  无注销，只许 INIT 一次；全按拦截不可简化，仅掩码输入报告经真机证实会遗漏；须处理同一次按压多层重复到达、按下与松开配对、
  本包自身拍摄的放行；半按始终由原厂处理，无触摸输入接口。

### 12. 存储卡指示灯 `lamp_set`

开关机背绿灯。入口 `lamp_set(on)`，清单键 `access_lamp.set`；
固件在原厂点亮入口拦截，关时请求不入队，写卡逻辑无从察觉。

- 示例：`packages/lamp/lamp_pkg.py` 的 `lamp_apply`、
  `_enable_asm`（读配置即应用）、`value_fn`（未成功时渲染
  时重试一次）、`action_fn`。
- 资源：单标志字、无所有者仲裁，最后调用者赢；零定时器。
  新包不得调用该接口而与 LAMP 的开关冲突。
- 注意事项：加载器完成加载之前无法抑制，开机初期仍会闪烁；亮着时拨关不立刻灭；刷固件闪烁
  放行，但格式化等同入口请求在关状态下同样无灯；关灯后应
  先关机再拔卡。

### 13. 宽区域侦测 `wide_af_set`

十六处拍照专用接触点（CV、AF 选点与发布、显示、对焦驱动与
AF 任务引擎）把原厂主体侦测引擎接进宽区域 (S) 与 (L)，框内主体
同时供显示与对焦。入口 `wide_af_set(table, on)`，清单键 `wide_af.set`，
处理表为十六个适配器字（0 为该处原厂）；契约见
`loader/FIRMWARE.md` 第 14 节。

- 示例：`packages/af/af_wide.c.inc` 的十六个适配器与注册，
  宿主在 `loader/src/wide_af_host.py`。
- 资源：单注册者、后注册覆盖；零定时器、零任务、零锁。
  新包不得与 AF 同时注册。
- 注意事项：适配器永不返回、自行绝对地址续行；无包、关、
  坏魔数、空表项、视频一律固件桩内原厂回放。宿主不判区域，
  区域判据全在适配器；现行消费者只管拍照与宽区域 (S)／(L)，
  视频原厂。

## 无运行时 API 的静态项

- **Loader 本体与包加载契约**：包不调用 loader，只有被调用的
  INIT。实际形态见 `package_common.py` 的 `build_tail` 与
  `pack`（静态编辑段恒空），模板看 DEMO 的 `pack_package`。
  钩子全在固件侧；resident 不符整包拒绝，任何空洞、钩子或
  字库字节变化整批重打包；校验未通过的包不会写入任何数据，但 INIT 失败会停止整轮
  加载且无回滚；包 ID 先登记 REGISTRY；只认 C 3.80。开机
  等待无初始延时：自回调起每 100 毫秒轮询、共 131 次
  （名义 0 至 13.0 秒），前 50 次须界面门（GUI 页面栈字
  `[0xC181F930]` 非零）与卡就绪同时满足，第 51 次（名义
  5.0 秒）起只看卡；`WL.LOG` 首行 `LOADER S=NN` 为十六进制
  轮询次数，名义等待 (N-1)×100 毫秒（自回调起，非拨开关）。
  包的 INIT 因此可能在回调后随即运行，不得假设开机后
  已过数秒。
- **页签图标**：静态注入，包无从换图标。取景界面自有图片
  控件未实现，拍摄画面提示一律使用 HUD 文字。
- **字库与语言**：简体 3900 字，无取字 API。标签以
  `{中文, 英文}` 表提交，简体中文、其余语言一律英文，值列
  恒 ASCII；新文案须过构建期字形检查（`check_labels`），
  英文译名完整准确，不因中文缺字缩写。
- **斑马纹与焦距**：静态写入固件、无开关，功能包不得重复携带。焦距刷新占用
  定时器 `0x0C`、准常驻，是定时器表已满的原因之一。
- **诊断碎片区**：零填充加地址图，无运行时行为。不得删除，也不得恢复诊断写入者；慢门别名窗口区域内不得放置代码，新宿主的地址选定须通过
  构建期的地址别名检查。

## 开发路径概要

主行参考 LAMP 或 DEMO，子页参考 SLOW，列表参考 SOUND
（预听）或 AF（无预听），嵌套只有 AF 一例，横幅的汇编用法
参考 PIXEL、C 用法参考 AF；肩屏、音频、慢门、
网格、指示灯、宽区域侦测各只有一个实际消费者，输入两槽分别参考 JOY
与 PIXEL，周期运行参考 PIXEL 的自建任务，常驻睡眠循环参考
SOUND 间隔任务。
动手前先查 REGISTRY：当前的硬约束是输入槽已满、
子页组只剩 7、单占用者各一份，菜单还剩 1–2 行；原厂定时器表
虽满，周期运行走任务路线，不必领槽。
