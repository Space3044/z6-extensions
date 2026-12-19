/* REMOTE v11 (2026-12-19, 未真机; 机上仍 v9, v10 亦未真机):
 * 卡上日志整个摘掉, 与 AF/PIXEL 摘日志同一口径 (用户拍板).
 * 本包不再创建或写任何日志文件, 卡上旧日志原样留着不动;
 * 唯一文件 I/O 是 Z6/REMOTE.CFG 开关配置. 连不上/不拍靠
 * 现象判 (菜单开关/广播在不在/照片有没有/WL.LOG 的 S 码),
 * 没有包内诊断行可看 -- 这是摘日志的实价. 下方 v10 及以前
 * 各段与文末码表是历史记录 (读旧卡日志用), 现行口径以本段
 * 为准; v10 的日志落盘时机/环容量/心跳退役随日志一并作废,
 * OFF 闲置 500ms、ON/在途恒 100ms 原样保留 (500ms 的风险
 * 增量同 v10 段: 回调包装窗至多 500ms, 手动拨 ON 至多晚
 * 500ms 被看见; OFF 轮询现只剩回调包装与开关翻转两件).
 * 语义一字未动: 广播拉起/停止门、认证放行、暗号排队至多 4、
 * 全按固定持有 200ms、张间隔 >=700ms (含长曝光估算)、半按
 * 对焦/MF 不等/Bulb-Time 拒/接管清队列、开关持久化与唤醒
 * 恢复、机内恢复有界 3 次、2100 帧全吞 (只有精确暗号且 ON
 * 才记一发)、正常时间帧原样 tail-call 原厂、回调包装轮询.
 * 摘掉的机件: 日志环/格式化/落盘/蓝牙快照 (B 行)/心跳残骸/
 * 只增不读的计数 (胶水侧见 remote_pkg.py), C 侧 note/diag
 * 全家与全部调用点、拍摄阶段账、持有期 gui 掩码. 危险调用
 * 前的落盘随日志消失: 原厂初始化/停广播/投日常/停止请求
 * 的门复查与调用时序不变, 只是前面不再有一次卡 I/O, 调用
 * 只会更早. 诊断用的原厂 RAM 只读 (diag 快照/持有期掩码)
 * 一并去掉, 判定用的读一个不少.
 * 叫醒改法 (本版唯一机制变化, 必须): v10 定时器靠「日志环
 * 非空或 rm_tick 返回非零」叫醒 worker, 环在 worker 没建好/
 * 正忙时一直非空, 等于持续重发信号. 环没了以后 rm_tick 的
 * 边沿 wake 不够: start/stop/cap pending 各只在置位那一
 * tick wake 一次, 那时 worker 没建好 (信号是空操作, 连
 * pending 位都不置) 或信号被吞, 活就永远没人干. 故 tick
 * 末按状态持续叫醒: cap/start/stop pending 任一在、或
 * sw_phase 2/5 (停广播/投日常待 worker), 本 tick 就发信号.
 * 这五样是 worker 的全部活 (rm_worker 只查这五样), tick 里
 * 产生 worker 活的转变也只有这五样. 不忙转: worker 每段
 * 入口无条件清自己的 pending, 2/5 必进 3/8 或 6/8, 活干
 * 完谓词即假; worker 正忙 (连拍/原厂调用) 时每 100ms 重发
 * 一次事件信号只是把 pending 位再置一遍, worker 排空循环
 * 至多多跑一轮空转. 队列非空但 cap_pending 为 0 的形态
 * (拍摄中拨 OFF 又拨回 ON、两 tick 之间翻完) v10 同样不拍
 * (worker 只认 cap_pending), 本版不顺手改语义, 也不把队列
 * 放进谓词 (那会永久叫醒一个不干活的 worker).
 * 状态布局不压缩: C 状态仍在 +0x360, 退役字段改 reserved
 * 占位, 汇编硬编码偏移 (0x360/0x368/0x370 起的回调字/
 * 0x3f4/0x404) 全部原样. 开机版本行 (k=06) 随日志消失,
 * 版本只在包头.
 *
 * REMOTE v10 (2026-12-19, 性能, 未真机): 语义全同 v9 (广播/放行/
 * 排队/全按 200ms/间隔 >=700ms/至多 4 发/半按对焦/Bulb-Time 拒/
 * 恢复有界 3 次一字未动), 只动日志落盘时机与闲置轮询:
 * - 日志不挡快门: v9 worker 先把环里攒的行 (暗号行/B 行等) 逐行
 *   开/关文件落盘才拍, 卡越慢快门越晚. v10 有待拍时跳过前置落盘,
 *   每发拍完 (或门拒/接管结算完) 才刷一次, 一次开/lseek/多行写/
 *   关; 拍摄段结束再刷一次 (环空不开文件), 保证广播段「先落盘
 *   才调原厂」两行 (k=12 cmd=01/k=13 cmd=01) 在原厂调用前照旧
 *   落盘. 逐发刷还顺手修环容量: 16 槽环, v9 四发连拍光拍摄行就
 *   16 行 (每发 k=16 三行+终局一行), 拍摄中再来 B 行/暗号行必丢
 *   日志; v10 每发清环, 关键诊断行全保留. 刷卡在两发之间, 本来
 *   就有 >=700ms 强制间隔 (长曝光更长); 单发时在松键后, 与 v9
 *   拍后落盘同一位置量级, 只是开/关从每行一次降到每批一次.
 *   64 KiB 上限照旧逐行查 (批内累计), 开不了文件照旧吞行不堵环.
 * - 心跳退役: v6 探针期 k=14 (ON 每 5 秒一行, 至多 120 行) 摘除,
 *   状态变化有 B 行 (变化才发, 上限 200) 与 k=08/0e/13/15 结算行,
 *   常态 ON 不再周期写卡. k=14 码退役不复用.
 * - OFF 闲置降频: 100ms -> 500ms, 仅当开关关且无任何在途状态
 *   (waiting/stopping/own/sw_phase/start/stop/cap pending/
 *   capturing/回调旗全空). OFF 仍须轮询的东西实核就四件: 原厂
 *   回调登记后包装 (不包装则 2100 帧会进原厂 CURRENT_TIME),
 *   开关翻转结算, B 状态变化行, 暗号行叫醒 worker; 500ms 对四件
 *   都够 -- 登记发生在原厂初始化里, 广播/连接/认证都在其后,
 *   包装窗从 100ms 涨到至多 500ms 是本版如实的风险增量 (窗内
 *   恰有客户端完成认证并写暗号才会漏进原厂, REMOTE 关着时
 *   客户端本不该发); 手动拨 ON 至多晚 500ms 被看见, 拉起本来
 *   就有 1 秒稳定门+数秒上电, 不可感知. 在途过渡 (上电中途拨
 *   OFF/等停回调/停止结算) 全程保持 100ms, 唤醒恢复开机即 ON
 *   也恒 100ms. 菜单 ensure 起链仍 100ms.
 * - ON 的 100ms 不缩短, 评估过: 0x26 链一 tick 干时钟/回调包装/
 *   蓝牙快照约 30 次原厂 RAM 读/整个状态机/放行维持写/定时器
 *   重装 (原厂 start+setextra), 整体提速会改状态机采样率 --
 *   v9 真机形态 (svc 过渡/原厂自己切日常的 101-138ms 窗) 是
 *   100ms 采样下证实的, 采快了可能看见 v9 看不见的中间态而
 *   误让位/误放弃. 只把捡暗号拆成快链技术上可行 (AF 20ms/
 *   PIXEL 25ms 链真机在跑, 定时器服务本身不是障碍), 但平均
 *   只省半个周期量级 (100->25ms 平均约 40ms), 对着半按对焦
 *   真机 134-443ms 不可感知, 不值得为它把链拆两段再真机重验
 *   采样语义. 包装器在蓝牙分发上下文直接叫醒 worker 能省满
 *   一个周期, 但该上下文性质未证实, 「只碰内存」纪律不破.
 *
 * REMOTE 一期 v9 (2026-12-18): v8 + 忙判据退役/暗号排队 (见头注 v9 段).
 * v7 原题: v6 + 卡上开关持久化/唤醒自动恢复.
 * v6 原题: 慢档无门上电 -> 切原厂日常档快播 + 暗号快门.
 *
 * v3 真机失败根因 (z6-adv-start-fail.md / z6-adv-upper.md, 本版逐条
 * 复核): 日常 svc=00 = 无线整片没上电 (射频关/对侧栈没使能/GATT
 * 没下发), 裸调底层开广播 0x102DF822 必被对侧拒 (stp=09 result=0
 * 就是失败出口). v4 不补裸上电序列, 把请求交给原厂
 * LifeShareService 状态机正门:
 *
 * - 拉起: 0x102A0A76(4) 投主事件 (原厂慢档入口 0x1029F72E 本体 =
 *   清完成位 + 投事件 4 + 无超时同步等; 上电失败分支不置完成位,
 *   同步等会永远堵住 worker, 所以只投不等 -- 状态机记账与原厂
 *   调用一致: pending 0x20, s41=8). 状态 0 handler 0x1029FF5C
 *   收 0x274 内的 4 -> 0x1029FEEE -> 0x102A0E70 先整套上电
 *   (WDP 射频/BleIF GATT 注册/回调登记/配对对账), 最后慢档
 *   0x1029FE2A: 状态 6, pending=1, 延时 150ms 同步开模式 2
 *   (约 2.2 秒一播, DE00 可连接无限播, s40 保持 0). 不查已配对
 *   设备/设置, 不进配对. 断连后原厂按 pending 位 1 大概率自转
 *   日常模式 1 (静态, 未真机), 包不插手重开.
 * - 门 (全只读): 开关 ON, svc==0, 没播没连, 稳定 1 秒, 每个 ON
 *   周期至多投一次. svc 6 时投 4 会抢原厂活动, 绝不; 1-5/7 不投.
 *   失败/超时只记日志, 拨开关才再试. 成功 (svc=6 且播/连) 记
 *   own; svc 离开 6 (配对接管/原厂自己停) 立刻让位清 own, 本
 *   周期不再投 (退出配对页要恢复就拨一次开关).
 * - 停止: 只当 own 且 svc==6 调原厂 0x1029F87C(0, cb) (存 cb 到
 *   +0x48, 投事件 0x80; 慢档 s40=0 直接断电回 0, 已转日常
 *   s40=1 先停广播, 断开事件后断电 -- 后者静态推断, 日志看 svc
 *   是否真回 0, 15 秒没回只记日志停手, 绝不强行断电). cb 是
 *   单参数指针 (0x1029FD64: cb(&{u32,u32,u8 kind}) 栈结构),
 *   与 v3 底层回调 (ev, &result) 形态不同, 桩已换, 只抄三字.
 * - 网络应用层初始化标志 0xC2835A40+0x130/+0x128 (u32, 原厂
 *   慢档调用方 0x104AB660 查 +0x130) 一期只记日志不当门: 若日常
 *   为 0 且上电失败, 下一步才评估补原厂初始化动作.
 *
 * v5 (2026-12-18 卡死日志 REMOTE-e530493a 后): 那次真机装的不是
 * v4, 是 lvframe 批内重盖章的 v3 (5876B, 裸 0x102DF822+40 秒超时
 * k=0d; v4 从不发 k=0d). 本开机从未开过无线时裸开广播停在步 1
 * (对侧没起来, 完成回调永不来), 而异步开广播持 Wdc 锁
 * 0xC2903980+0xC 不放 (只在完成蹦床 0x102DF7FC 放), 配对入口的
 * 初始化 0x102DF60E / 上电 0x102DF714 拿同一把锁是无超时等
 * (0x101EBE84: r2=-1), 故进配对页死锁. v5 两道补强:
 * (1) 投慢档前补原厂初始化动作 0x104AB46A(&byte) -- 原厂慢档
 * 调用方 0x104AB660 的前置就是 NAS+0x130 非零, 而新开机日常
 * 大概率为 0 (卡死日志无 s41 变化行, 与卡在初始化一致, 推断).
 * 动作本体: 查飞行模式类门 0x104AABC8 (挡则 byte=2), 已初始化
 * 直接回, 否则电源保持位 0x100 + 同步 Wdc 消息 0 模式 0 + 置
 * +0x130. 配对入口每次走的也是它, 本机多次配对成功即它能完成.
 * byte=2 或事后 +0x130 仍 0 就放弃本周期, 不投事件.
 * (2) Wdc 操作号 +0x2E8 非零一律拒绝启动 (有未完成异步操作 =
 * 锁可能被占, 再调初始化会把 worker 也堵死), 记 k=12 cmd=09.
 * 初始化后复查 svc/op/播/连, 变了就放弃. 不做反初始化 (未测,
 * 电源保持位/待机影响如实记 README, 重启清). 绝不强放原厂锁.
 *
 * v6 (2026-12-18, v5 真机 + z6-adv-statemachine.md): v5 慢档真机
 * 成功 (1.6 秒 svc=06 adv=01 mod=02 stp=08, 对侧 0x5001 亲口确认),
 * 但约 2.2 秒一播且广播包无名字, 外部扫描没认出来. v6 保留慢档
 * 上电, 成功后切日常档 mod=01 (前 30 秒 30-60ms 快播, 之后约
 * 1.1 秒). 门只在上电完成分发里查 [证]: 状态 6 handler
 * 0x102A089E 收事件 0x20 -> 0x1029FEEE (pending 位 1, s41=1) ->
 * 0x102A0E70: 状态 6 且 s40==0 直达日常本体 0x102A0E54 (状态 6,
 * 设期望 ID, LifeShareBle 消息 0x20005, s40=1), 不查配对/设置.
 * s40 非零时事件 0x20 走另一分支 0x1029FE7A, 所以投前必查 s40==0.
 * 日常本体不先停广播, 故先停慢档:
 * - 停广播 0x102DF8DE(arg, cb) 本版逐指令复核: 拿 Wdc 锁
 *   0xC290398C (无超时), cb 存 0xC2903980+0x44, 调 0x102DBC34
 *   -- 该函数第一行就覆盖 r0 (arg 被彻底忽略, 原厂调用方
 *   0x102B04A4 传未初始化的 sp), 只存完成蹦床 0x102DF873 到
 *   WDC+0x234 并置 WDCble 任务事件 0x8000, 恒回 1. 异步投递
 *   成功不放锁; 蹦床 0x102DF872 放锁后 cb(0x040B0007, &result).
 *   停操作机 (操作 2, 0x102DADF0, 步号 +0x2EA): 没播直接成功;
 *   播着下发停广播 IPC, IPC 完成事件后起 30 秒看门狗等对侧
 *   「已停止」指示, 超时走失败出口照样回调 (result 0); 成功
 *   result 1, 只清 adv, 不发断开通知 (连着时才断连, 本包只在
 *   con==0 调). 回调在操作号清零之前, 故投日常前再等 op==0.
 *   残余风险如实: IPC 完成事件永不来则锁被占死本开机 (原厂自己
 *   停日常广播也是同一条路同一风险; 本包只在刚上电成功、对侧
 *   几秒前刚应答过、op==0 时调一次, 超时 35 秒 (盖住原厂 30 秒
 *   看门狗) 记日志停手, 绝不强放锁/重试轰炸).
 * - 断连重播原厂现成 [证, z6-adv-upper.md 2.6]: 断开事件清
 *   s40 后按 pending 位 1 重拉日常本体, 外加 WDCble auto
 *   re-advertise. 包只加有限兜底: 自己拉起的日常若 s40==0 且
 *   没播没连 op==0 稳定 8 秒 (原厂没接上), 至多再投 3 次事件
 *   0x20, 每次仍走状态 6 正门; s40==1 时绝不投 (那是原厂在播
 *   或原厂失败态, 投了走错分支).
 * - 心跳: 开关 ON 时每 5 秒一行 k=14, 至多 120 行 (10 分钟),
 *   变化行 (B) 照旧. OFF/让位/配对接管即取消切档; 停广播回调
 *   等待中拨 OFF, 等回调/超时后才发原厂停止, 不和锁打架.
 *
 * v7 (2026-12-18, v6 真机日志 REMOTE-70bbe7b0 判读):
 * - 成功链三轮全通, 但日常档不是我们投 0x20 切的: 停慢档广播
 *   后 101-138ms 内原厂自己已 mod=01 s40=01 adv=01 (停广播引发
 *   断开类事件, 状态 6 handler 按 pending 位 1 重拉日常本体,
 *   z6-adv-upper.md 2.6), 回调到时日常已在播. v6 阶段 4 等
 *   「没播且 s40=0」永远等不到, 5 秒超时记 k=13 cmd=05 进
 *   阶段 8 放弃 -- 广播在跑, 但断连兜底 (阶段 7) 从未武装.
 *   v7 认账: 回调后/阶段 4/6 见 svc=6 s40=1 mod=1 且播或连,
 *   即日常成功 (k=13 cmd=0c 原厂已切好, 不投 0x20); 0x20
 *   正门保留为原厂没接上时的兜底, 门条件一字不改.
 * - 断连本身不断电 [真机]: 外部客户端断开同一轮询内原厂已重播
 *   mod=01 s40=01, 放行下一 tick 恢复. 真正杀广播的是原厂
 *   电源管理: s41=04 (停止全部) -> op=02 -> svc 7/0, 随后
 *   日志下一行就是 seq=01/ms 从约 5.3 秒重数/k=06 的全新
 *   INIT -- 息屏唤醒 (或关机再开) 对本包就是重新开机, 状态
 *   区清零, v6 开机恒 OFF 故开关变 OFF. 没有任何一轮 tick
 *   跨过息屏活着; 包代码里也无任何路径自清 enabled.
 * - 故 v7 主路 = 卡上 Z6/REMOTE.CFG (SLOW/SOUND 同款 8B,
 *   'Z6RM'+开关+保留+CRC16 BE; 汇编在 INIT 读/菜单切换写,
 *   上下文与 SLOW 相同). 无/坏文件默认 OFF 且开机不建不改;
 *   记 ON 则开机自动 ON, 但自动拉起多等开机后 5 秒 (手动拨
 *   仍 v6 的 1 秒稳定门), 其余前置原样: svc=0/没播没连/
 *   操作号 0 (非零拒绝)/原厂初始化/飞行门挡就本周期停手.
 *   用户拨 OFF 记 OFF, 不再自动开. 写失败静默 (同 SLOW).
 * - 机内兜底 (相机没睡、无线被原厂停掉的情形; 真机第四轮
 *   断连后约 1 秒 svc 回 0 且 tick 还活了至少 1.3 秒): 本周期
 *   证明过播/连 (ever_up), 开关仍 ON, svc=0 没播没连操作号 0
 *   稳定 8 秒 (息屏关机序列在日志里几秒内 tick 就停了, 8 秒
 *   门保证不和关机打架; 配对中 svc 非 0 不进), 才按 v6 全套
 *   序列重拉, 每开机至多 3 次, 用完记日志停手 (拨开关/重开
 *   才再来). 没证明过播/连的失败不触发, 不无限重试.
 *
 * v8 (2026-12-18 用户决定, 未真机): 快门从「直接叫原厂拍一张」
 * (释放请求 0x101EEDB4, 不先对焦) 改模拟按键: 一个暗号在
 * worker 里走完半按 -> 等合焦 -> 全按 -> 见忙松全按 -> 等回闲
 * -> 松半按 (../common/key_sim.c.inc, AF 自动拍摄共用一份;
 * 机制/风险见 ../key-sim-research.md 与 ../key-sim-audit.md).
 * 暗号帧不变, 蓝牙上没有新帧, 外部客户端无需改动. 买到的是半按
 * 让原厂自己对焦; 代价明说: 没有完成回调了, 完成靠状态字节
 * 变忙->变闲 (按键路径忙窗口零真机样本, k=16 阶段行就是为
 * 首测定的); AF-S 合焦优先没对上时原厂可能拒拍 (旧直接请求
 * 照拍), 日志 cmd=0c 看得见, 不退直接请求 (遥控本义是按了就
 * 按, 拍不拍原厂说了算). 对焦上限 2 秒: 自动拍摄 500ms 是
 * 赶转瞬条件, 遥控是人等着, 一次暗光/长焦拉风箱值得等; 再长
 * 快门就像坏了, 还把 capturing 窗口撑到连发全丢. 超时照样
 * 全按 (cmd=0b 与合焦拍 cmd=00 区分). MF 不等对焦: 半按紧接
 * 全按 (边沿处理要求半按在先, 裸全按只会进待办), cmd=0a.
 * 新增门 cmd=09: 物理半按/AF-ON 按着、持有残留、开关 id 不对
 * 一律丢 (旧版用户半按着发暗号照拍, 现在会和模拟键打架).
 * 注入期间用户按物理键 = 接管, 本轮作废不发打架的松开.
 * 释放回调桩/字段留着不删 (胶水不 churn), C 侧不再调用.
 * 连发 3 次 (客户端 0.6s 间隔) 大概率后两发撞 capturing 丢
 * (cmd=08), 不是坏了; 间隔等真机单张耗时再议, 客户端这次不动.
 *
 * v9 (2026-12-18, v8 真机日志 REMOTE-d33ac208 判读):
 * - 证实: 半按对焦真工作 (fmode=2, 合焦 134-443ms); 照片真
 *   拍了, 但每一发 CAPST+1/+8/+E/CAPB/回调槽 10ms 轮询整
 *   500ms 零变化, 终局全 cmd=0c「没见忙」. 那三字节是直接
 *   释放接口 0x101EEDB4 一层的账 (写入函数 0x101EFC3E 等,
 *   batch-20261216-pixel-v12), 按键路径不走那一层, 不是窗口
 *   太短漏采. ready 字: 按键前 0/半按后 1/终局 1 = 半按就绪位,
 *   不报曝光. 固件曝光共同回调旁听 (sound_trig_host, 三路线
 *   真机有声证实会跑) 现行版已删诊断计数器, 只在 SOUND 状态
 *   存在时置 F_CBSTART -- 包须独立, 不能靠它; ev6/ev7 只在
 *   长曝光路线. gui/phase 黑屏期形态零样本, 不盲赌新地址当
 *   判据 (v9 只把持有期 gui 掩码/phase 记进 k=16 供以后看).
 *   Z7II 能判接受靠它自己的拍摄相位字节 6-10 (trap-auto-A
 *   1.5), Z6 对应字节未定位, 不照抄 500ms 未接受取消.
 * - 诚实设计: 全按固定持有 200ms 后松 (边沿异步分发+原厂
 *   释放裁决的余量; 人手全按量级, v8 的 500ms 是白等判据).
 *   终局改 cmd=10/11/12「已全按, 无完成确认」, 不再冒充拒拍/
 *   拍成. 合焦优先真拒拍与拍成日志分不清, 这是无信号的实价.
 *   松全按不结束普通曝光 (曝光时长原厂 sequencer 走完);
 *   B/Time (DSID 0x20d RAM 0xC24CD9E4 非零, SLOW 同址) 明拒
 *   cmd=13 -- 遥控 B 门本来不做, 固定持有更不能冒充.
 * - 连发排队: 暗号按个数入队 (同 tick 多发也数, v8 边沿合
 *   并+拍摄中丢是「连发三次两张」根因), 待拍至多 4, 超了
 *   cmd=08 记丢数. 每发全套门复查+重新半按对焦. 张间隔:
 *   下一发不早于本发全按起 700ms (机身连拍周期约 180ms,
 *   旧直接请求 170-180ms 一发含回调, 700 是留足黑屏/缓冲的
 *   保守值, 推断未真机); 快门 >=1s 时按 DSID 0x204 当前
 *   Tv24 (RAM 0xC24CD9C0, SLOW 同址) 向上取整到 2 的幂秒
 *   +700ms 再许下一发 (A/P 档该值是否等于实曝是推断; 长曝光
 *   降噪黑帧不在估算内, 排队发仍可能被吞, 如实). 等待中
 *   用户按物理键/拨 OFF 清队列; 离开取景/视频/接管同样清.
 * - 共用层 key_sim.c.inc 本版不动 (AF 并行线在改): REMOTE
 *   侧自有 rm_full_press 替代 ks_frame, 半按/对焦/松键照用
 *   共用层. AF v11 同病见 README (ks_frame 必 KS_NO).
 *
 * tick (100ms; OFF 闲置 500ms, 见 v10 段): 只读原厂状态 + 状态机,
 *   唯一写原厂 RAM 的是认证放行 auth+8; v11 起不记任何日志,
 *   tick 末按 pending 状态持续叫醒 worker (见头注 v11 段).
 *   worker: 投事件/停止请求/模拟按键. 广播链 v7 原样不动.
 *
 * 历史日志码表 (v10 及以前; v11 不再发任何行, 保留只为读旧
 * 卡上的日志. R 行, parsed= 16B 载荷 hex; 诊断载荷 p0 字节
 * svc/s40/s41/mod, p1 字节 adv/con/stp/op (adv/con 钳 0xff)):
 *  k=08 开关 cmd=1开/0关      载荷 p2=NAS+0x130 p3=NAS+0x128
 *  k=09 已投慢档事件 4 aux=投递返回  载荷同 k=08
 *  k=0b 已调停止请求 aux=返回  载荷 p2=svc+0x4c p3=Wdc+0x244
 *  k=0c 快门终局 cmd: 0合焦拍成 1菜单/回放 2视频 3全按按着
 *       4自拍/连拍/包围 5准入 6退役(旧直接请求返回) 7曝光
 *       不回闲 8拍摄中丢 9按键门(物理键/残留/id) a手动对焦
 *       拍成 b对焦超时照拍成 c原厂拒拍/没见忙 d用户接管
 *       e离开取景 f看门狗; 成 aux=总耗时ms, c/7 aux=对焦结局
 *       (0超时 1合焦 2手动), 载荷 p0=gui|视频<<8|全按<<16
 *       p1=自拍 p2=释放模式 p3=包围
 *  k=16 按键阶段 (v8 首测账; msg=模式|结果<<8|mq<<16|工作中<<24,
 *       状态=b1|b8<<8|be<<16|capb<<24): cmd=0按键前 aux=msg
 *       p=半按id/全按id/抑制字段/ready; cmd=1对焦后 aux=耗时ms
 *       p0=结局|msg<<8 p1=工作中首次ms(全1=没见) p2=msg p3=ready;
 *       cmd=2拍摄 aux=见忙ms(全1=没见) p0=回闲ms|变化数<<24
 *       p1=末状态 p2=忙时ready p3=末ready; cmd=10+i 状态变化表
 *       (每行两条: 时刻,状态,时刻,状态; 时刻自全按起, bit31=
 *       当时回调槽非零, 第一条是全按前基线)
 *  k=0e 拉起结果 aux=耗时ms cmd: 1成(svc6且播/连) 2上电后回0
 *       3十五秒超时(看载荷 svc/adv)  载荷 p2=svc+0x4c p3=Wdc+0x244
 *  k=0f 停止回调 aux=结构字0   载荷 p2=结构字1 p3=结构字2(kind)
 *  k=10 停止结果 aux=耗时ms cmd: 1 svc回0 2十五秒没回0(停手)
 *  k=11 让位 cmd: 1 own时svc离开6 2等待中原厂接管(2-5/7)
 *  k=12 v5 前置 cmd: 1将调原厂初始化(落盘后才调) 2初始化被门挡/
 *       未成放弃(aux=byte) 3初始化后状态变了放弃 9操作号非零拒绝
 *  k=13 切日常 cmd: 1将调原厂停广播(落盘后才调) 2停调用返回
 *       aux=返回 3停回调 aux=result(载荷 p2=事件码) 4停超时
 *       5停失败/状态不对放弃 6已投日常事件0x20 aux=投递返回
 *       7日常成 aux=耗时ms 8日常超时/失败 aux=耗时ms
 *       9不切 aux=因(1连着 2非慢档 3操作号不清) a取消(让位/OFF)
 *       b断连兜底再投 aux=第几次 c原厂已切好日常(真机常态,不投0x20)
 *  k=15 v7 cmd: 1开机配置 aux=0无/坏默认关 1记关 2记开
 *       2机内恢复重拉 aux=第几次 3恢复次数用完停手
 *  k=14 心跳 (v6-v9, v10 退役不复用)
 *  k=0a/0d 是 v3 底层启停的码, v4 起不再发; k=06 cmd=0a 是 v10.
 *  v9 码: k=0c cmd=08 队列满丢(aux=丢数) 10合焦已全按
 *       11手动已全按 12对焦超时照全按 13 B/Time拒 (10-12 均
 *       无完成确认, aux=本发耗时ms); k=16 cmd=02 aux=全按持有
 *       ms p0=Tv24 p1=下一发最早间隔ms p2=持有期gui掩码|
 *       phase<<8|CAPST动过<<16 p3=末ready; 变化表 cmd=10+i 退役.
 */
typedef unsigned int u32;
typedef unsigned char u8;
typedef int i32;

#define RM_OFF 0x360u          /* C 状态在包状态区的位置 (汇编同款) */
typedef struct {
  u32 enabled, was, shot_seq, last_seq;
  u32 cap_pending, capturing, start_pending, stop_pending;
  u32 waiting, own, tried, idle_since;
  u32 stop_cb_w2, op_since, seen_nonzero, stop_cb_flag;
  u32 stop_cb_w0, stop_cb_w1, cap_cb_flag, cap_cb_ev;
  u32 cap_cb_r1, rsvd_log0, rsvd_log1, idle_valid;  /* v11: shots 计数退役 */
  u32 rsvd_enqueue, cap_cb, stop_cb, rsvd_wrapper;
  u32 stopping, stop_since;
  u32 ble_cb, sw_phase, sw_since, ble_cb_flag;  /* v6: +0x78 起 */
  u32 ble_cb_ev, ble_cb_res, rsvd_flush, tick_ms;  /* v10 心跳/v11 flush 退役 */
  u32 rescues, dead_valid;
  u32 rsvd_cfg, restored, boot_ms, boot_valid;  /* v7: +0xA0 起; cfg_code 只进过日志 */
  u32 ever_up, recoveries, gone_since, gone_valid;
  u32 q_head, q_tail, ready_at, ready_valid;  /* v9: +0xC0 起 */
} Rm;
_Static_assert(sizeof(Rm) <= 0xD0, "state");

#define RD8(a)  (*(const volatile u8 *)(unsigned long)(a))
#define RD32(a) (*(const volatile u32 *)(unsigned long)(a))
#define WDC   0xC2902CCCu
#define SVC   0xC18E1FA8u      /* LifeShareService */
#define NAS   0xC2835A40u      /* NetworkApplicationService */
#define AUTH  0xC2821710u
#define CTX   0xC24CC980u      /* 0 照片 / 非 0 视频 */
#define INPUT 0xC1F90DF8u
#define ROOT  0xC181F930u
#define PHASEB 0xC183DF3Cu
#define SLOT  0xC23766A8u
#define CAPST 0xC18B84E0u
#define CAPB  0xC20AA8E3u

static u32 now_stock(void) {
  u32 t[2]; t[0] = 0; t[1] = 0;
  ((void (*)(u32 *))(unsigned long)0x101F6EB3u)(t);
  return t[1];
}
static int daily_up(u32 svc, u32 adv, u32 con) {
  return svc == 6 && RD8(SVC + 0x40) == 1 &&
         RD8(WDC + 0x304) == 1 && (adv || con);
}

/* sw_phase: 0 无 1 等op清(停) 2 停调用待worker 3 等停回调
 * 4 等op清(日常) 5 日常投递待worker 6 等日常播 7 在跑 8 本周期放弃 */
u32 rm_tick(u8 *st) {
  Rm *s = (Rm *)(st + RM_OFF);
  u32 now = *(u32 *)(st + 0x38);
  u32 adv = RD32(WDC + 0x2F4), con = RD32(WDC + 0x2F8);
  u32 svc = RD8(SVC + 0x20);

  if (!s->boot_valid) {                 /* 首 tick: 起算开机稳定门 */
    s->boot_valid = 1; s->boot_ms = now;
  }

  /* 停止回调桩只抄三字置旗; 结算靠下面轮询 svc, 旗清掉即可
   * (留着会让 tick_ms 误判在途). */
  s->stop_cb_flag = 0;

  if (s->ble_cb_flag) {                 /* 停广播回调 (锁已由蹦床放) */
    s->ble_cb_flag = 0;
    if (s->sw_phase == 3) {
      if (!s->enabled) s->sw_phase = 0; /* OFF 的停止随后照常发 */
      else if (s->own && daily_up(svc, adv, con)) {
        s->sw_phase = 7; s->dead_valid = 0;   /* 真机常态: 原厂已切好 */
      } else if (s->ble_cb_res && svc == 6 && s->own) {
        s->sw_phase = 4; s->sw_since = now;
      } else s->sw_phase = 8;
    }
  }

  if (s->enabled != s->was) {
    s->was = s->enabled;
    s->idle_valid = 0;
    if (s->enabled) {
      s->tried = 0;                     /* 新 ON 周期至多投一次 */
      s->sw_phase = 0; s->rescues = 0; s->dead_valid = 0;
      s->ever_up = 0; s->recoveries = 0; s->gone_valid = 0;
      s->last_seq = s->shot_seq;        /* 关着时攒下的一律作废 */
    } else {
      s->start_pending = 0; s->cap_pending = 0; s->dead_valid = 0;
      s->q_head = s->q_tail;            /* 拨 OFF 清队列 */
      s->gone_valid = 0;
      if (s->sw_phase != 3)             /* 等停回调的让它等完, 不打架 */
        s->sw_phase = 0;
      if (!(adv && RD8(WDC + 0x304) == 0))  /* 配对页的放行不碰 */
        *(volatile u32 *)(unsigned long)(AUTH + 8) = 0;
    }
  }

  /* 状态结算 (不看开关: 上电中途拨 OFF, 到了 6 照样记账再停) */
  if (s->waiting) {
    u32 el = now - s->op_since;
    if (svc) s->seen_nonzero = 1;
    if (svc == 6) {
      s->own = 1;                       /* 无线是我们拉起来的 */
      if (adv || con) {
        s->waiting = 0; s->ever_up = 1;
        if (!s->enabled) s->sw_phase = 0;
        else if (con) s->sw_phase = 7;  /* 连着不切档 */
        else if (RD8(WDC + 0x304) != 2 || RD8(SVC + 0x40))
          s->sw_phase = 7;              /* 非慢档不切 */
        else { s->sw_phase = 1; s->sw_since = now; }
      } else if ((i32)el >= 15000) {    /* 上了电但没播起来: own 保留 */
        s->waiting = 0;
      }
    } else if ((svc >= 2 && svc <= 5) || svc == 7) {
      s->waiting = 0; s->own = 0;       /* 配对接管/原厂在停: 让位 */
    } else if (svc == 0 && s->seen_nonzero) {
      s->waiting = 0;                   /* 上电失败回 0, 不重试 */
    } else if ((i32)el >= 15000)        /* 停在 0/1: 停手放弃 */
      s->waiting = 0;
  } else if (s->stopping) {
    u32 el = now - s->stop_since;
    if (svc == 0) { s->stopping = 0; s->own = 0; }
    else if ((i32)el >= 15000) {        /* 没回 0 也不强行断电 */
      s->stopping = 0; s->own = 0;
    }
  } else if (s->own && svc != 6)        /* 配对接管/原厂自己停了 */
    s->own = 0;

  /* v6 切日常: 每段至多一次, 失败停手, 拨开关才再试 */
  if (s->sw_phase >= 1 && s->sw_phase <= 6 && s->sw_phase != 3 &&
      (svc != 6 || !s->own)) {
    s->sw_phase = 0;                    /* 让位/OFF: 切档取消 */
  } else if (s->sw_phase == 1) {        /* 慢档操作号清了才停广播 */
    if (con) s->sw_phase = 7;
    else if (!RD8(WDC + 0x2E8)) { s->sw_phase = 2; s->sw_since = now; }
    else if ((i32)(now - s->sw_since) >= 5000) s->sw_phase = 8;
  } else if (s->sw_phase == 2 || s->sw_phase == 5) {
    /* worker 的活 (停广播/投日常): tick 末谓词持续叫醒, 这里
     * 不动 dead_valid, 与 v10 同. */
  }
  else if (s->sw_phase == 3) {          /* 原厂 30 秒看门狗 + 余量 */
    if ((i32)(now - s->sw_since) >= 35000)
      s->sw_phase = s->enabled ? 8 : 0;
  } else if (s->sw_phase == 4) {        /* 回调在操作号清零之前 */
    if (daily_up(svc, adv, con)) {      /* 原厂已切好, 不投 0x20 */
      s->sw_phase = 7; s->dead_valid = 0;
    } else if (!RD8(WDC + 0x2E8) && !adv && !con && !RD8(SVC + 0x40)) {
      s->sw_phase = 5; s->sw_since = now;
    } else if ((i32)(now - s->sw_since) >= 5000) s->sw_phase = 8;
  } else if (s->sw_phase == 6) {
    u32 el = now - s->sw_since;
    if (daily_up(svc, adv, con)) { s->sw_phase = 7; s->dead_valid = 0; }
    else if (((i32)el >= 2000 && RD8(WDC + 0x2E9) == 9 && !RD8(WDC + 0x2E8) &&
                RD8(SVC + 0x40) == 1) || (i32)el >= 15000)
      s->sw_phase = 8;
  } else if (s->sw_phase == 7 && s->enabled && s->own && svc == 6 &&
             !RD8(SVC + 0x40) && !adv && !con && !RD8(WDC + 0x2E8)) {
    /* 断连本该原厂按 pending 位 1 重拉; 8 秒没接上才兜底, 至多 3 次 */
    if (s->rescues >= 3) s->dead_valid = 0;
    else if (!s->dead_valid) { s->dead_valid = 1; s->idle_since = now; }
    else if ((i32)(now - s->idle_since) >= 8000) {
      s->dead_valid = 0; s->rescues++;
      s->sw_phase = 5; s->sw_since = now;
    }
  } else s->dead_valid = 0;


  /* v7 机内兜底: 证明过播/连, 原厂把无线整套停了且相机还醒着.
   * svc=0 稳定 8 秒才动 (关机/息屏序列几秒内 tick 已停, 不打架;
   * 配对/过渡态 svc 非 0 不进; 操作号非零不进), 每开机至多 3 次,
   * 重拉走下面 v6 全套门 (再稳 1 秒/操作号/原厂初始化). */
  if (s->enabled && s->ever_up && s->tried && !s->waiting && !s->own &&
      !s->stopping && !s->start_pending && !s->stop_pending &&
      s->sw_phase != 3 && svc == 0 && !adv && !con && !RD8(WDC + 0x2E8)) {
    if (!s->gone_valid) { s->gone_valid = 1; s->gone_since = now; }
    else if ((i32)(now - s->gone_since) >= 8000) {
      s->gone_valid = 0;
      if (s->recoveries >= 3)
        s->ever_up = 0;                 /* 用完停手, 拨开关才再来 */
      else {
        s->recoveries++; s->tried = 0; s->sw_phase = 0;
        s->rescues = 0; s->dead_valid = 0; s->idle_valid = 0;
      }
    }
  } else s->gone_valid = 0;

  if (s->enabled) {
    *(volatile u32 *)(unsigned long)(AUTH + 8) = 1;  /* 断连会被清, 维持 */
    if (!s->tried && !s->waiting && !s->own && !s->stopping &&
        !s->start_pending && svc == 0 && !adv && !con && RD8(WDC + 0x2E8)) {
      s->tried = 1;                     /* 未完成异步操作: 锁可能被占, 拒 */
    } else if (!s->tried && !s->waiting && !s->own && !s->stopping &&
        !s->start_pending && svc == 0 && !adv && !con) {
      if (!s->idle_valid) { s->idle_valid = 1; s->idle_since = now; }
      else if ((i32)(now - s->idle_since) >= 1000 &&
               (!s->restored || (i32)(now - s->boot_ms) >= 5000)) {
        s->start_pending = 1; s->idle_valid = 0;
      }
    } else s->idle_valid = 0;
  } else if (s->own && !s->waiting && !s->stopping && !s->stop_pending &&
             s->sw_phase != 3 && svc == 6) {
    s->stop_pending = 1;                /* 只停自己拉起来的 */
  }

  if (s->shot_seq != s->last_seq) {      /* v9: 按个数入队, 不合并 */
    u32 n = s->shot_seq - s->last_seq;
    s->last_seq = s->shot_seq;
    if (s->enabled) {
      u32 room = s->q_head - s->q_tail >= 4 ? 0 : 4 - (s->q_head - s->q_tail);
      u32 take = n < room ? n : room;
      s->q_head += take;                /* 待拍至多 4, 超了丢 */
      if (take) s->cap_pending = 1;
    }
  }
  /* v10: 下一 tick 间隔. ON 或任何在途状态恒 100ms (状态机采样
   * 率是 v9 真机形态的一部分, 头注); OFF 且全闲才 500ms --
   * 仍轮询回调包装/开关翻转, 只是慢五倍. */
  s->tick_ms = (s->enabled || s->waiting || s->stopping || s->own ||
                s->sw_phase || s->start_pending || s->stop_pending ||
                s->cap_pending || s->capturing || s->stop_cb_flag ||
                s->ble_cb_flag) ? 100u : 500u;
  /* v11 持续叫醒 (头注): 这五样是 worker 的全部活, 任一在就
   * 发信号, 不靠置位那一 tick 的边沿 -- worker 没建好/正忙/
   * 拍摄中新暗号都不会丢信号, 活干完谓词即假, 不忙转. */
  return s->cap_pending || s->start_pending || s->stop_pending ||
         s->sw_phase == 2 || s->sw_phase == 5;
}

/* ---- 快门 (gui/准入同 AF; 拍摄 v8 模拟按键) ---- */
static u32 rm_gui(void) {
  u32 r = RD32(ROOT);
  if (!r) return 1;
  if (!RD32(r + 8)) return 1;
  r = RD32(r + 0xC);
  if (!r) return 1;
  r = RD32(r);
  if (!r) return 1;
  r = RD32(r);
  if (r == 0x00010002u) return 0;
  if ((r & 0xFFFFu) == 3 && RD8(PHASEB) == 1) return 2;
  return 1;
}
static int admission(void) {             /* 不查 ready 字 (PIXEL 教训) */
  return RD32(SLOT) == 0 && !RD8(CAPST + 1) && !RD8(CAPST + 8) &&
         !RD8(CAPST + 0xE) && RD8(CAPB) != 1;
}
#define GET(id) ((u32 (*)(u32))(unsigned long)0x10409235u)(id)
#define DELAY(ms) ((void (*)(u32))(unsigned long)0x10170CCBu)(ms)

#define KS_RD8(a) RD8(a)
#define KS_RD32(a) RD32(a)
#define KS_NOW() now_stock()
#define KS_DELAY(ms) DELAY(ms)
#define KS_CTX_OK() (rm_gui() == 1 && !RD8(CTX))
#include "../common/key_sim.c.inc"
#define RM_FOCUS_WAIT_MS 2000u  /* 遥控不等转瞬: 见头注 v8 段 */
#define RM_FULL_HOLD_MS 200u    /* v9: 无接受信号, 固定持有 (头注) */
#define RM_CYCLE_MS 700u        /* 全按起算下一发最早 (快门 <1s) */
#define RM_TV  0xC24CD9C0u      /* DSID 0x204 当前 Tv24 (SLOW 同址) */
#define RM_20D 0xC24CD9E4u      /* DSID 0x20d: 非零 = Bulb/Time */

/* 快门 >=1s 的曝光上界: Tv24<=0 时向上取整到 2 的幂秒
 * (0->1s, -24->2s, -120->32s 盖 30s, 扩展档同理), 其余 0.
 * 钳 1024s 防坏值移位爆炸. */
static u32 rm_exp_ceil_ms(i32 tv) {
  if (tv > 0) return 0;
  u32 stops = (u32)(-tv + 23) / 24u;
  if (stops > 10) stops = 10;
  return 1000u << stops;
}
/* 等到上一发允许的时刻. 返回 0 = 队列作废 (OFF/用户按了
 * 物理键); 曝光中不查 gui (黑屏形态零样本, 等完门会查). */
static int rm_wait_ready(Rm *s) {
  u32 polls = 0;
  while (s->ready_valid && (i32)(now_stock() - s->ready_at) < 0) {
    if (!s->enabled || ks_physical()) return 0;
    if (++polls > 22000u) break;        /* 时钟冻住也退得出来 */
    DELAY(50);
  }
  return s->enabled;
}

/* 返回 1 = 清掉剩余队列 (接管/离开取景/视频), 0 = 本发已
 * 结算 (已全按或单发门拒), 队列继续. */
static int capture(Rm *s) {
  (void)ks_frame;                       /* 共用层忙判据 v9 不用 (头注) */
  u32 gui = rm_gui(), video = RD8(CTX);
  u32 full = (RD32(INPUT) & 0x54000000u) ? 1 : 0;  /* RELEASE_ON|VPOS|10PIN */
  u32 selftimer = GET(7), relmode = GET(0x208), bracket = GET(0x56B);
  /* 单张/自拍/包围每张复查 (v3 起如此; 改按键后更不能放:
   * 连拍档按住全按原厂自己连发, 自拍延时让完成等待全错位).
   * why 的数值是历史日志码 (头注码表), 现只用 1/2 分清队列. */
  u32 why = gui != 1 ? 1 : video ? 2 : full ? 3 :
            (selftimer || relmode || bracket) ? 4 : RD32(RM_20D) ? 19 :
            !admission() ? 5 : 0;
  if (why)
    return why == 1 || why == 2;        /* 离开取景/视频: 清队列 */
  Ks k; ks_prepare(&k);
  if (!ks_gate_ok(&k))                  /* 物理半按/AF-ON/残留/id 不对 */
    return ks_physical() != 0;          /* 用户手在键上: 清队列 */
  ks_half(&k);
  /* MF: 不等, 半按紧接全按. AF: 等合焦至多 2 秒, 超时照样
   * 全按 (KS_NO 不拦); 负数 = 键已清 (接管规则见 key_sim). */
  int fr = k.fmode == 0 ? KS_OK : ks_wait_focus(&k, RM_FOCUS_WAIT_MS);
  if (fr < 0) return 1;
  if (ks_takeover(&k)) return 1;
  /* 全按固定持有: 无接受/完成信号可等 (头注 v9 证实段).
   * 接管即按共用层规则清键. 合焦优先真拒拍与拍成无信号可
   * 分, 这是无信号的实价, 摘日志后连结局行也没有. */
  i32 tv = (i32)RD32(RM_TV);
  u32 t_full = now_stock(), polls = 0;
  KS_EDGE(k.full_id, 1);
  k.full_owned = 1;
  while (now_stock() - t_full < RM_FULL_HOLD_MS && ++polls <= 220u) {
    if (ks_takeover(&k)) return 1;
    DELAY(10);
  }
  s->ready_at = t_full + rm_exp_ceil_ms(tv) + RM_CYCLE_MS;
  s->ready_valid = 1;
  ks_release(&k);                       /* 先全按后半按 */
  ks_input_clean(500);                  /* 残留不许毒下一暗号 */
  return 0;
}

void rm_worker(u8 *st) {
  Rm *s = (Rm *)(st + RM_OFF);
  if (s->cap_pending) {                  /* 快门优先于广播 */
    s->cap_pending = 0;
    s->capturing = 1;
    while (s->enabled && s->q_tail != s->q_head) {
      if (!rm_wait_ready(s)) { s->q_tail = s->q_head; break; }
      s->q_tail++;
      if (capture(s)) { s->q_tail = s->q_head; break; }
    }
    s->capturing = 0;
  }
  if (s->start_pending) {
    s->start_pending = 0;
    if (s->enabled && !s->tried && !s->waiting && !s->own &&
        !s->stopping && RD8(SVC + 0x20) == 0 && !RD8(WDC + 0x2E8) &&
        !RD32(WDC + 0x2F4) && !RD32(WDC + 0x2F8)) {
      s->tried = 1;
      if (!RD32(NAS + 0x130)) {         /* 原厂慢档调用方的前置 */
        u8 b = 0;
        ((u32 (*)(u8 *))(unsigned long)0x104AB46Bu)(&b);
        if (b == 2 || !RD32(NAS + 0x130)) return;  /* 被门挡/未成: 本周期停手 */
      }
      if (!s->enabled || RD8(SVC + 0x20) || RD8(WDC + 0x2E8) ||
          RD32(WDC + 0x2F4) || RD32(WDC + 0x2F8))
        return;                          /* 初始化后状态变了: 放弃 */
      s->waiting = 1; s->seen_nonzero = 0;
      s->op_since = now_stock();
      /* 慢档事件 4 进 LifeShare 主事件组, 非阻塞, 结果靠轮询 */
      ((u32 (*)(u32))(unsigned long)0x102A0A77u)(4);
    }
  }
  if (s->sw_phase == 2) {               /* 原厂停广播, 本周期只调一次 */
    if (s->enabled && s->own && RD8(SVC + 0x20) == 6 &&
        !RD8(WDC + 0x2E8) && !RD32(WDC + 0x2F8)) {
      u32 arg[5]; arg[0] = arg[1] = arg[2] = arg[3] = arg[4] = 0;
      s->ble_cb_flag = 0; s->sw_phase = 3; s->sw_since = now_stock();
      /* arg 被 0x102DBC34 彻底忽略 [证]; 原厂传未初始化 sp, 我们清零 */
      ((u32 (*)(u32 *, u32))(unsigned long)0x102DF8DFu)(arg, s->ble_cb);
    } else s->sw_phase = 8;
  }
  if (s->sw_phase == 5) {               /* 状态 6 正门投日常事件 */
    if (s->enabled && s->own && RD8(SVC + 0x20) == 6 &&
        !RD8(SVC + 0x40) && !RD8(WDC + 0x2E8) &&
        !RD32(WDC + 0x2F4) && !RD32(WDC + 0x2F8)) {
      s->sw_phase = 6; s->sw_since = now_stock();
      ((u32 (*)(u32))(unsigned long)0x102A0A77u)(0x20);
    } else s->sw_phase = 8;
  }
  if (s->stop_pending) {
    s->stop_pending = 0;
    if (!s->enabled && s->own && !s->waiting && !s->stopping &&
        RD8(SVC + 0x20) == 6) {
      s->stopping = 1; s->stop_since = now_stock(); s->stop_cb_flag = 0;
      ((u32 (*)(u32, u32))(unsigned long)0x1029F87Du)(0, s->stop_cb);
    }
  }
}
