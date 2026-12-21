/* AF 包自动快门模块 (2026-12-18 合并, 合并当时未真机; 现行
 * 口径见 ../README.md 文末: 陷阱 AF-ON 点按与画面差分自动
 * 拍摄拍出多组已真机, 各方向/速度/区域未逐项). 合同见 af_auto.h;
 * 逻辑与独立 AUTO 包逐行一致, 只改: 陷阱 HUD 文案恢复
 * 「陷阱对焦」, 宿主表用全包 AfHost. 调度/暂停/HUD 仲裁在
 * af_features.c, 本文件不知道 AF 功能存在.
 * tick (定时器): 只读固定地址 + 状态机 + HUD 发布.
 * worker: 设置校验 (GET 拿锁类) / 模拟按键 / 释放 API, 全在这里.
 * v11 (2026-12-18 用户决定, 未真机): 自动拍摄改模拟按键
 * (../common/key_sim.c.inc, REMOTE 共用一份): 条件成立先
 * 进 CAPTURE 阶段, worker 里半按让原厂对焦 -> 等合焦 500ms
 * (Z7II 同值) -> 半按整组按住, 每张一个全按脉冲, 见忙松全按
 * 等回闲. 陷阱保持直接释放请求一字不动 (手动对焦半按零收益,
 * 还丢完成回调加延迟, key-sim-audit.md §3). 「未合焦时」语义
 * 不变: 不拍摄 = 松键放弃本轮; 仍然拍摄 = 超时那一下松半按退
 * 直接请求拍整组 (全按可能被合焦优先拒, 选项名字是承诺).
 * 对焦这 500ms 在 worker 里, 条件不复查 (画面帧合同许 tick 不
 * 许 worker 搅差分历史): 主体半秒里离开可能对着背景拍一组,
 * 明说接受. 单张/自拍/包围每组前复查 (连拍档按住全按原厂
 * 自己连发, 上膛查一次不够了). 自己取消自己的坑两层堵:
 * 先 CAPTURE 后按键 (tick 拍摄中不插手) + 松键残留遮罩
 * (key_held, 看到输入字干净才清). 注入期间物理键 = 用户接管,
 * 本轮作废并解除, 不发打架的松开. AF 上膛时 REMOTE 来暗号
 * 模拟半按: live 物理字不变, 本包的门看不见, 但持有状态被占
 * 会让本包下一组按键门拒一轮 -- 跨包不仲裁, 文档明说.
 * v14 (2026-12-18 用户要求) 日志加回卡上 Z6/AF.LOG: tick 只
 * 攒 RAM 双缓冲, 落盘全在 worker (上膛校验后/每组开拍前/
 * 缓冲近满的帧间/组后/解除后), 曝光与按键持有期绝不写卡;
 * 日志失败/满了只停记, 拍摄照常. v15 用户决定日志去掉:
 * 包内写卡+格式化整套编译期摘除 (见 AU_NO_LOG), 本文件里
 * lg_* 调用在包里全是空操作, 只 host 测试 sink 用. */

/* ---- 固定地址 C3.80 (出处 B 报告 §1-3 / PIXEL 现行源码) ---- */
#define AU_MSG    0xC1F973ECu /* AF 消息: +44 区域 +45 模式 +4C 结果
                                 +4D 合焦量 mq (0=合焦) +56 子状态 +7C 工作中 */
#define AU_S      0xC2529DA0u /* 内部状态: +10 状态 +38 主体有效 +4C 框 */
#define AU_L      0xC2528DACu /* 主体列表: +38 个数, 条目 +3C+i*64 */
#define AU_CTX    0xC24CC980u /* 0 照片 / 非 0 视频 */
#define AU_INPUT  0xC1F90DF8u /* 输入字, 快门位 0xF0000000 */
#define AU_ROOT   0xC181F930u /* GUI 根链 (pix_context 同款) */
#define AU_PHASEB 0xC183DF3Cu
#define AU_DIST   0xC18D4114u /* 距离全局 (对数码) */
#define AU_DISP   0xC181B7D8u /* 显示块: +8 行 +28 chan_mask */
#define AU_DETECT 0xC24DC334u /* 属性 0x1003 检测开关 */
#define AU_MFPT   0xC24DC360u /* 属性 0x100E MF 对焦点显示 (强候选) */
#define AU_SLOT   0xC23766A8u /* 释放回调槽 */
#define AU_CAPST  0xC18B84E0u /* 空闲字节 +1/+8/+E */
#define AU_CAPB   0xC20AA8E3u
#define AU_READY  0xC2376DACu /* 只记不门 (脱手时为 0, PIXEL 教训) */
#define AU_TV     0xC24CD9C0u /* DSID 0x204 当前 Tv24 (REMOTE v9/SLOW 同址) */
#define AU_20D    0xC24CD9E4u /* DSID 0x20d: 非零 = Bulb/Time (同上) */
#define AU_AFPKT  0xC23514F4u /* 原厂 AF 显示包 (帧组装 0x1016B6C0 的固定
                                 出参, 字面量 0x1016B71C): +44 区域
                                 (ctx+0x20 起 0x4C 拷贝), +90 坐标系
                                 宽高两 u16, +94 当前 AF 区域框 XYXY
                                 i16 (ctx+0xE0 起 12B 拷贝, 0x1016B7C0).
                                 原厂每帧自己组装, 与本包宽 L 侦测
                                 开关无关; +90 是坐标系的实证:
                                 0x1016A17C 无主体时中心取 +90/+92
                                 各一半, 主体框中心与框同系. */

#ifndef AU_SETTINGS
#define AU_SETTINGS(h) ((const u8 *)(unsigned long)(h)->settings)
#endif
#ifndef AU_RD8
#define AU_RD8(a)   (*(const volatile u8 *)(unsigned long)(a))
#define AU_RD16(a)  (*(const volatile u16 *)(unsigned long)(a))
#define AU_RDI16(a) (*(const volatile i16 *)(unsigned long)(a))
#define AU_RD32(a)  (*(const volatile u32 *)(unsigned long)(a))
#endif
#ifndef AU_GET
/* DSID getter 0x10409234 (PIXEL pix_get 真机在用) */
#define AU_GET(id) ((u32 (*)(u32))(unsigned long)0x10409235u)(id)
#define AU_RELEASE(req, cb) \
  ((u32 (*)(void *, u32))(unsigned long)0x101EEDB5u)((req), (cb))
#define AU_DELAY(ms) ((void (*)(u32))(unsigned long)0x10170CCBu)(ms)
static u32 au_now_stock(void) {
  u32 t[2] = {0, 0};
  ((void (*)(u32 *))(unsigned long)0x101F6EB3u)(t);
  return t[1];
}
#define AU_NOW() au_now_stock()
#endif
#ifndef AU_HUD_SHOW
#define AU_HUD_SHOW(h, d) \
  ((u32 (*)(const void *))(unsigned long)(h)->hud_show)(d)
#endif
/* v15 (2026-12-18 用户决定: AF 日志去掉, 这版不写日志):
 * 包内整套摘除 -- 无 AF.LOG 路径/FILESVC 写卡, 日志格式化
 * 调用编译期变空操作 (下 lg_* 宏, 参数都不求值), 不留半套
 * 拖慢触发/拍摄; 卡上旧 AF.LOG 不碰不删. v14 的真机日志已
 * 判读完 (见 v15 测法说明), 诊断价值已兑现. 只有 host 测试
 * 预先定义 AU_LOG_APPEND sink 时格式化才编进来, 拿账目断言
 * 状态机 (不进包, Unicorn 真包断言不新建/不改 AF.LOG).
 * 状态里的日志双缓冲字段留位不挪布局, 恒零不碰. */
#ifndef AU_LOG_APPEND
#define AU_NO_LOG 1
#define AU_LOG_APPEND(b, n) 0
#endif

/* ---- HUD 短提示 (先占者赢, BUSY 就丢; 不常驻, B 报告 §4) ---- */
static const u16 AU_T_TRAP_ZH[] = {0x9677,0x9631,0x5bf9,0x7126,0x6301,0x7eed,0x68c0,0x6d4b,0x4e2d,0}; /* 陷阱对焦持续检测中 */
static const u16 AU_T_TRAP_EN[] = {0x54,0x72,0x61,0x70,0x20,0x66,0x6f,0x63,0x75,0x73,0x3a,0x20,0x63,0x6f,0x6e,0x74,0x69,0x6e,0x75,0x6f,0x75,0x73,0x20,0x64,0x65,0x74,0x65,0x63,0x74,0x69,0x6f,0x6e,0}; /* Trap focus: continuous detection */
static const u16 AU_T_TRAPAFON_ZH[] = {0x9677,0x9631,0x5bf9,0x7126,0x20,0x70b9,0x6309,0x41,0x46,0x2d,0x4f,0x4e,0}; /* 陷阱对焦 点按AF-ON */
static const u16 AU_T_TRAPAFON_EN[] = {0x54,0x72,0x61,0x70,0x20,0x66,0x6f,0x63,0x75,0x73,0x3a,0x20,0x70,0x72,0x65,0x73,0x73,0x20,0x41,0x46,0x2d,0x4f,0x4e,0}; /* Trap focus: press AF-ON */
/* v16 点开/点停各一句 (只在翻转那一下出, 不刷屏; 同 token
 * 顶掉上一句). 冷却/恢复期点开也说检测中 -- 意思已开启,
 * 冷却走完才真判, 说明里明说 */
static const u16 AU_T_TRAPDET_ZH[] = {0x9677,0x9631,0x5bf9,0x7126,0x68c0,0x6d4b,0x4e2d,0}; /* 陷阱对焦检测中 */
static const u16 AU_T_TRAPDET_EN[] = {0x54,0x72,0x61,0x70,0x20,0x66,0x6f,0x63,0x75,0x73,0x3a,0x20,0x64,0x65,0x74,0x65,0x63,0x74,0x69,0x6e,0x67,0}; /* Trap focus: detecting */
static const u16 AU_T_TRAPPAU_ZH[] = {0x9677,0x9631,0x5bf9,0x7126,0x5df2,0x6682,0x505c,0}; /* 陷阱对焦已暂停 */
static const u16 AU_T_TRAPPAU_EN[] = {0x54,0x72,0x61,0x70,0x20,0x66,0x6f,0x63,0x75,0x73,0x20,0x70,0x61,0x75,0x73,0x65,0x64,0}; /* Trap focus paused */
static const u16 AU_T_AUTO_ZH[] = {0x81ea,0x52a8,0x62cd,0x6444,0x5df2,0x4e0a,0x819b,0}; /* 自动拍摄已上膛 */
static const u16 AU_T_AUTO_EN[] = {0x41,0x75,0x74,0x6f,0x20,0x63,0x61,0x70,0x74,0x75,0x72,0x65,0x20,0x61,0x72,0x6d,0x65,0x64,0}; /* Auto capture armed */
/* v12: 每个解除原因一句自己的话 (旧「自动快门已解除/自动
 * 拍摄失败」两句盖一切退役; 菜单/用户拨关在菜单里不出 HUD,
 * 文案仍各归各, 哪天要出不用再拆). 忙/拒重试与曝光等待是
 * 不解除的状态提示, 一串只说一次. */
static const u16 AU_T_MENU_ZH[] = {0x8fdb,0x5165,0x83dc,0x5355,0x5df2,0x89e3,0x9664,0}; /* 进入菜单已解除 */
static const u16 AU_T_MENU_EN[] = {0x4d,0x65,0x6e,0x75,0x20,0x6f,0x70,0x65,0x6e,0x65,0x64,0x2c,0x20,0x64,0x69,0x73,0x61,0x72,0x6d,0x65,0x64,0}; /* Menu opened, disarmed */
static const u16 AU_T_VIDEO_ZH[] = {0x89c6,0x9891,0x6a21,0x5f0f,0x5df2,0x89e3,0x9664,0}; /* 视频模式已解除 */
static const u16 AU_T_VIDEO_EN[] = {0x56,0x69,0x64,0x65,0x6f,0x20,0x6d,0x6f,0x64,0x65,0x2c,0x20,0x64,0x69,0x73,0x61,0x72,0x6d,0x65,0x64,0}; /* Video mode, disarmed */
/* v15 用户定: 按键解除按模式说, 不用不说模式的「手动按键
 * 已解除」; 配置门/B 门等具体原因提示照旧各说各的 */
static const u16 AU_T_TRAPOFF_ZH[] = {0x9677,0x9631,0x5bf9,0x7126,0x5df2,0x89e3,0x9664,0}; /* 陷阱对焦已解除 */
static const u16 AU_T_TRAPOFF_EN[] = {0x54,0x72,0x61,0x70,0x20,0x66,0x6f,0x63,0x75,0x73,0x20,0x6f,0x66,0x66,0}; /* Trap focus off */
static const u16 AU_T_AUTOOFF_ZH[] = {0x81ea,0x52a8,0x62cd,0x6444,0x5df2,0x89e3,0x9664,0}; /* 自动拍摄已解除 */
static const u16 AU_T_AUTOOFF_EN[] = {0x41,0x75,0x74,0x6f,0x20,0x63,0x61,0x70,0x74,0x75,0x72,0x65,0x20,0x6f,0x66,0x66,0}; /* Auto capture off */
static const u16 AU_T_NOVIEW_ZH[] = {0x672a,0x8fdb,0x5165,0x53d6,0x666f,0x5df2,0x89e3,0x9664,0}; /* 未进入取景已解除 */
static const u16 AU_T_NOVIEW_EN[] = {0x4e,0x6f,0x20,0x6c,0x69,0x76,0x65,0x20,0x76,0x69,0x65,0x77,0x2c,0x20,0x64,0x69,0x73,0x61,0x72,0x6d,0x65,0x64,0}; /* No live view, disarmed */
static const u16 AU_T_LV_ZH[] = {0x53d6,0x666f,0x753b,0x9762,0x4e0d,0x53ef,0x7528,0}; /* 取景画面不可用 */
static const u16 AU_T_LV_EN[] = {0x4c,0x69,0x76,0x65,0x20,0x76,0x69,0x65,0x77,0x20,0x66,0x72,0x61,0x6d,0x65,0x20,0x75,0x6e,0x61,0x76,0x61,0x69,0x6c,0x61,0x62,0x6c,0x65,0}; /* Live view frame unavailable */
static const u16 AU_T_REFUSED_ZH[] = {0x76f8,0x673a,0x4e00,0x76f4,0x62d2,0x7edd,0x62cd,0x6444,0}; /* 相机一直拒绝拍摄 */
static const u16 AU_T_REFUSED_EN[] = {0x43,0x61,0x6d,0x65,0x72,0x61,0x20,0x6b,0x65,0x65,0x70,0x73,0x20,0x72,0x65,0x66,0x75,0x73,0x69,0x6e,0x67,0x20,0x73,0x68,0x6f,0x74,0x73,0}; /* Camera keeps refusing shots */
static const u16 AU_T_CAPTO_ZH[] = {0x66dd,0x5149,0x592a,0x4e45,0x5df2,0x89e3,0x9664,0}; /* 曝光太久已解除 */
static const u16 AU_T_CAPTO_EN[] = {0x45,0x78,0x70,0x6f,0x73,0x75,0x72,0x65,0x20,0x74,0x6f,0x6f,0x20,0x6c,0x6f,0x6e,0x67,0x2c,0x20,0x64,0x69,0x73,0x61,0x72,0x6d,0x65,0x64,0}; /* Exposure too long, disarmed */
static const u16 AU_T_BUSY_ZH[] = {0x76f8,0x673a,0x5fd9,0x7a0d,0x540e,0x91cd,0x8bd5,0}; /* 相机忙稍后重试 */
static const u16 AU_T_BUSY_EN[] = {0x43,0x61,0x6d,0x65,0x72,0x61,0x20,0x62,0x75,0x73,0x79,0x2c,0x20,0x77,0x69,0x6c,0x6c,0x20,0x72,0x65,0x74,0x72,0x79,0}; /* Camera busy, will retry */
static const u16 AU_T_RETRY_ZH[] = {0x76f8,0x673a,0x672a,0x62cd,0x7a0d,0x540e,0x91cd,0x8bd5,0}; /* 相机未拍稍后重试 */
static const u16 AU_T_RETRY_EN[] = {0x53,0x68,0x6f,0x74,0x20,0x72,0x65,0x66,0x75,0x73,0x65,0x64,0x2c,0x20,0x77,0x69,0x6c,0x6c,0x20,0x72,0x65,0x74,0x72,0x79,0}; /* Shot refused, will retry */
static const u16 AU_T_WAITEXP_ZH[] = {0x66dd,0x5149,0x672a,0x7ed3,0x675f,0x7b49,0x5f85,0x4e2d,0}; /* 曝光未结束等待中 */
static const u16 AU_T_WAITEXP_EN[] = {0x57,0x61,0x69,0x74,0x69,0x6e,0x67,0x20,0x66,0x6f,0x72,0x20,0x65,0x78,0x70,0x6f,0x73,0x75,0x72,0x65,0x20,0x74,0x6f,0x20,0x65,0x6e,0x64,0}; /* Waiting for exposure to end */
/* 具体原因文案 (2026-12-18; 与 af_pkg.py 字库清单同文,
 * 中文半角空格不用全角逗号; 数组脚本生成, host 测试全文对账) */
static const u16 AU_T_TRAPMF_ZH[] = {0x9677,0x9631,0x5bf9,0x7126,0x9700,0x8981,0x624b,0x52a8,0x5bf9,0x7126,0}; /* 陷阱对焦需要手动对焦 */
static const u16 AU_T_TRAPMF_EN[] = {0x54,0x72,0x61,0x70,0x20,0x66,0x6f,0x63,0x75,0x73,0x20,0x6e,0x65,0x65,0x64,0x73,0x20,0x6d,0x61,0x6e,0x75,0x61,0x6c,0x20,0x66,0x6f,0x63,0x75,0x73,0}; /* Trap focus needs manual focus */
static const u16 AU_T_REL_ZH[] = {0x8bf7,0x7528,0x5355,0x5f20,0x62cd,0x6444,0x6a21,0x5f0f,0}; /* 请用单张拍摄模式 */
static const u16 AU_T_REL_EN[] = {0x53,0x65,0x74,0x20,0x73,0x69,0x6e,0x67,0x6c,0x65,0x2d,0x66,0x72,0x61,0x6d,0x65,0x20,0x72,0x65,0x6c,0x65,0x61,0x73,0x65,0}; /* Set single-frame release */
static const u16 AU_T_SELF_ZH[] = {0x8bf7,0x5173,0x95ed,0x81ea,0x62cd,0}; /* 请关闭自拍 */
static const u16 AU_T_SELF_EN[] = {0x54,0x75,0x72,0x6e,0x20,0x6f,0x66,0x66,0x20,0x73,0x65,0x6c,0x66,0x2d,0x74,0x69,0x6d,0x65,0x72,0}; /* Turn off self-timer */
static const u16 AU_T_BRK_ZH[] = {0x8bf7,0x5173,0x95ed,0x5305,0x56f4,0x66dd,0x5149,0}; /* 请关闭包围曝光 */
static const u16 AU_T_BRK_EN[] = {0x54,0x75,0x72,0x6e,0x20,0x6f,0x66,0x66,0x20,0x62,0x72,0x61,0x63,0x6b,0x65,0x74,0x69,0x6e,0x67,0}; /* Turn off bracketing */
static const u16 AU_T_NOCOND_ZH[] = {0x8bf7,0x5f00,0x542f,0x4e3b,0x4f53,0x68c0,0x6d4b,0x6216,0x8fd0,0x52a8,0}; /* 请开启主体检测或运动 */
static const u16 AU_T_NOCOND_EN[] = {0x45,0x6e,0x61,0x62,0x6c,0x65,0x20,0x73,0x75,0x62,0x6a,0x65,0x63,0x74,0x20,0x6f,0x72,0x20,0x6d,0x6f,0x74,0x69,0x6f,0x6e,0}; /* Enable subject or motion */
static const u16 AU_T_NEEDAF_ZH[] = {0x4e3b,0x4f53,0x68c0,0x6d4b,0x9700,0x8981,0x81ea,0x52a8,0x5bf9,0x7126,0}; /* 主体检测需要自动对焦 */
static const u16 AU_T_NEEDAF_EN[] = {0x53,0x75,0x62,0x6a,0x65,0x63,0x74,0x20,0x64,0x65,0x74,0x65,0x63,0x74,0x69,0x6f,0x6e,0x20,0x6e,0x65,0x65,0x64,0x73,0x20,0x41,0x46,0}; /* Subject detection needs AF */
static const u16 AU_T_AREA_ZH[] = {0x8bf7,0x7528,0x81ea,0x52a8,0x533a,0x57df,0x6216,0x5bbd,0x533a,0x57df,0x41,0x46,0}; /* 请用自动区域或宽区域AF */
static const u16 AU_T_AREA_EN[] = {0x53,0x65,0x74,0x20,0x61,0x75,0x74,0x6f,0x2d,0x61,0x72,0x65,0x61,0x20,0x6f,0x72,0x20,0x77,0x69,0x64,0x65,0x2d,0x61,0x72,0x65,0x61,0x20,0x41,0x46,0}; /* Set auto-area or wide-area AF */
static const u16 AU_T_WIDEL_ZH[] = {0x8bf7,0x5f00,0x542f,0x5bbd,0x533a,0x57df,0x4fa6,0x6d4b,0}; /* 请开启宽区域侦测 */
static const u16 AU_T_WIDEL_EN[] = {0x54,0x75,0x72,0x6e,0x20,0x6f,0x6e,0x20,0x77,0x69,0x64,0x65,0x2d,0x61,0x72,0x65,0x61,0x20,0x64,0x65,0x74,0x65,0x63,0x74,0x69,0x6f,0x6e,0}; /* Turn on wide-area detection */
static const u16 AU_T_DET_ZH[] = {0x8bf7,0x5f00,0x542f,0x4eba,0x8138,0x4eba,0x773c,0x68c0,0x6d4b,0}; /* 请开启人脸人眼检测 */
static const u16 AU_T_DET_EN[] = {0x54,0x75,0x72,0x6e,0x20,0x6f,0x6e,0x20,0x66,0x61,0x63,0x65,0x2f,0x65,0x79,0x65,0x20,0x64,0x65,0x74,0x65,0x63,0x74,0x69,0x6f,0x6e,0}; /* Turn on face/eye detection */
static const u16 AU_T_BULB_ZH[] = {0x81ea,0x52a8,0x62cd,0x6444,0x4e0d,0x652f,0x6301,0x42,0x95e8,0}; /* 自动拍摄不支持B门 */
static const u16 AU_T_BULB_EN[] = {0x41,0x75,0x74,0x6f,0x20,0x63,0x61,0x70,0x74,0x75,0x72,0x65,0x3a,0x20,0x6e,0x6f,0x20,0x42,0x75,0x6c,0x62,0x2f,0x54,0x69,0x6d,0x65,0}; /* Auto capture: no Bulb/Time */
enum { AU_H_TRAP=0, AU_H_TRAP_AFON, AU_H_AUTO, AU_H_MENU, AU_H_VIDEO,
       AU_H_TRAP_OFF, AU_H_AUTO_OFF, AU_H_NOVIEW, AU_H_LV, AU_H_REFUSED, AU_H_CAPTO,
       AU_H_BUSY, AU_H_RETRY, AU_H_WAITEXP, AU_H_TRAPMF,
       AU_H_REL, AU_H_SELF, AU_H_BRK, AU_H_NOCOND, AU_H_NEEDAF,
       AU_H_AREA, AU_H_DET, AU_H_BULB, AU_H_TRAP_DET, AU_H_TRAP_PAU,
       AU_H_WIDEL };
typedef struct { u32 size_ver, token, flags, timeout; const void *text;
                 u32 reserved[3], geom, xy, wh; } AuDesc;
_Static_assert(sizeof(void *) != 4 || sizeof(AuDesc) == 44, "hud desc");
static void au_hud(const AfHost *h, u32 which) {
  const void *table[2];
  switch (which) {                  /* 不用指针表: PIC blob 零重定位 */
    case AU_H_TRAP: table[0] = AU_T_TRAP_ZH; table[1] = AU_T_TRAP_EN; break;
    case AU_H_TRAP_AFON: table[0] = AU_T_TRAPAFON_ZH; table[1] = AU_T_TRAPAFON_EN; break;
    case AU_H_TRAP_DET: table[0] = AU_T_TRAPDET_ZH; table[1] = AU_T_TRAPDET_EN; break;
    case AU_H_TRAP_PAU: table[0] = AU_T_TRAPPAU_ZH; table[1] = AU_T_TRAPPAU_EN; break;
    case AU_H_AUTO: table[0] = AU_T_AUTO_ZH; table[1] = AU_T_AUTO_EN; break;
    case AU_H_TRAPMF: table[0] = AU_T_TRAPMF_ZH; table[1] = AU_T_TRAPMF_EN; break;
    case AU_H_REL:  table[0] = AU_T_REL_ZH;  table[1] = AU_T_REL_EN;  break;
    case AU_H_SELF: table[0] = AU_T_SELF_ZH; table[1] = AU_T_SELF_EN; break;
    case AU_H_BRK:  table[0] = AU_T_BRK_ZH;  table[1] = AU_T_BRK_EN;  break;
    case AU_H_NOCOND: table[0] = AU_T_NOCOND_ZH; table[1] = AU_T_NOCOND_EN; break;
    case AU_H_NEEDAF: table[0] = AU_T_NEEDAF_ZH; table[1] = AU_T_NEEDAF_EN; break;
    case AU_H_AREA: table[0] = AU_T_AREA_ZH; table[1] = AU_T_AREA_EN; break;
    case AU_H_WIDEL: table[0] = AU_T_WIDEL_ZH; table[1] = AU_T_WIDEL_EN; break;
    case AU_H_DET:  table[0] = AU_T_DET_ZH;  table[1] = AU_T_DET_EN;  break;
    case AU_H_MENU: table[0] = AU_T_MENU_ZH; table[1] = AU_T_MENU_EN; break;
    case AU_H_VIDEO: table[0] = AU_T_VIDEO_ZH; table[1] = AU_T_VIDEO_EN; break;
    case AU_H_TRAP_OFF: table[0] = AU_T_TRAPOFF_ZH; table[1] = AU_T_TRAPOFF_EN; break;
    case AU_H_AUTO_OFF: table[0] = AU_T_AUTOOFF_ZH; table[1] = AU_T_AUTOOFF_EN; break;
    case AU_H_NOVIEW: table[0] = AU_T_NOVIEW_ZH; table[1] = AU_T_NOVIEW_EN; break;
    case AU_H_LV:   table[0] = AU_T_LV_ZH;   table[1] = AU_T_LV_EN;   break;
    case AU_H_REFUSED: table[0] = AU_T_REFUSED_ZH; table[1] = AU_T_REFUSED_EN; break;
    case AU_H_CAPTO: table[0] = AU_T_CAPTO_ZH; table[1] = AU_T_CAPTO_EN; break;
    case AU_H_BUSY: table[0] = AU_T_BUSY_ZH; table[1] = AU_T_BUSY_EN; break;
    case AU_H_RETRY: table[0] = AU_T_RETRY_ZH; table[1] = AU_T_RETRY_EN; break;
    case AU_H_WAITEXP: table[0] = AU_T_WAITEXP_ZH; table[1] = AU_T_WAITEXP_EN; break;
    case AU_H_BULB: table[0] = AU_T_BULB_ZH; table[1] = AU_T_BULB_EN; break;
    default:        table[0] = AU_T_AUTOOFF_ZH; table[1] = AU_T_AUTOOFF_EN; break;
  }
  AuDesc d; char *q = (char *)&d;
  for (u32 i = 0; i < sizeof d; i++) q[i] = 0;
  d.size_ver = 44u | (1u << 16);
  d.token = h->token; d.flags = 2; d.timeout = 3000;  /* 具体原因要读得完 (让行 3.1s 见 af_features.c) */
  d.text = table;                   /* 几何全 0 = 宿主默认居中 */
  (void)AU_HUD_SHOW(h, &d);         /* BUSY 丢弃, 不重试不抢 */
}

/* ---- 日志格式化 (只 host 测试 sink; 包内 AU_NO_LOG 全空) ---- */
#ifdef AU_NO_LOG
#define lg_c(s, c) ((void)0)
#define lg_s(s, t) ((void)0)
#define lg_u(s, v) ((void)0)
#define lg_i(s, v) ((void)0)
#define lg_kv(s, k, v) ((void)0)
#define lg_hex(s, v) ((void)0)
#define lg_hist(s, now) ((void)0)
#else
static void lg_c(AuState *s, char c) {
  if (s->log_stop) return;    /* 文件满了: 本机停记, 不攒不叫醒 */
  u32 n = s->log_len[s->log_cur];
  if (n < AU_LOG_BUF - 1) { s->log[s->log_cur][n] = c;
                            s->log_len[s->log_cur] = n + 1; }
  else s->log_dropped++;
}
static void lg_s(AuState *s, const char *t) { while (*t) lg_c(s, *t++); }
static void lg_u(AuState *s, u32 v) {
  char r[10]; u32 n = 0;
  if (!v) r[n++] = '0';
  while (v) { r[n++] = (char)('0' + v % 10); v /= 10; }
  while (n) lg_c(s, r[--n]);
}
static void lg_i(AuState *s, i32 v) {
  if (v < 0) { lg_c(s, '-'); v = -v; } lg_u(s, (u32)v);
}
static void lg_kv(AuState *s, const char *k, u32 v) { lg_s(s, k); lg_u(s, v); }
static void lg_hex(AuState *s, u32 v) {
  lg_s(s, "0x");
  for (i32 i = 28; i >= 0; i -= 4) {
    u32 d = (v >> i) & 15;
    lg_c(s, (char)(d < 10 ? '0' + d : 'a' + d - 10));
  }
}
static void lg_hist(AuState *s, u32 now) {
  /* mq 变化环: 相对 now 的毫秒差:值 (动体宽度/抖动/方向语义全靠它) */
  if (!s->mq_n) return;
  lg_kv(s, "t=", now); lg_s(s, " mqhist");
  u32 n = s->mq_n, start = (s->mq_head + 32 - n) & 31;
  for (u32 i = 0; i < n; i++) {
    u32 j = (start + i) & 31;
    lg_c(s, ' '); lg_i(s, (i32)(s->mq_t[j] - now));
    lg_c(s, ':'); lg_u(s, s->mq_v[j]);
  }
  lg_c(s, '\n');
}

#endif
/* GUI 上下文: 0 菜单 2 回放/查看 1 取景 (pix_context 逐条同款) */
static u32 au_gui(void) {
  u32 r = AU_RD32(AU_ROOT);
  if (!r) return 1;
  if (!AU_RD32(r + 8)) return 1;
  r = AU_RD32(r + 0xC);
  if (!r) return 1;
  r = AU_RD32(r);
  if (!r) return 1;
  r = AU_RD32(r);
  if (r == 0x00010002u) return 0;
  if ((r & 0xFFFFu) == 3 && AU_RD8(AU_PHASEB) == 1) return 2;
  return 1;
}
static int au_admission(void) {     /* pix_cap_admission 同款, 不查 ready */
  return AU_RD32(AU_SLOT) == 0 && !AU_RD8(AU_CAPST + 1) &&
         !AU_RD8(AU_CAPST + 8) && !AU_RD8(AU_CAPST + 0xE) &&
         AU_RD8(AU_CAPB) != 1;
}
static void au_lv_disarm(AuState *s, const AfHost *h, u32 now);
static int au_lv_arm(AuState *s, const AfHost *h, u32 now);
static void au_lv_release_pending(AuState *s, const AfHost *h);
static u32 au_area_min(AuState *s);   /* 主体档门槛, 关=0 (表在下面) */
/* 本轮卡在哪道门, 一行说清 (2026-12-18: 真机「人眼对上不拍」
 * 时日志里什么都看不出来). 只在解除时落, 不做每秒 STAT --
 * 计数在 RAM 里攒, 菜单解除也走 au_disarm + WAKE 落卡
 * (gui==0 回 DISARM|WAKE; 菜单拨 OFF 时 log_len 非零吊 WAKE;
 * worker 里解除的本轮 au_flush). g1 无主体/无框 g2 区域
 * g3 面积 g4 运动, 都是拦截 tick 数 (一 tick 只记第一道). */
static void au_log_gate(AuState *s, u32 now) { (void)s; (void)now; /* 包内无日志 */
  lg_kv(s, "t=", now); lg_s(s, " GATE");
  lg_kv(s, " maxbox=", s->dg_maxbox); lg_kv(s, " maxeff=", s->dg_maxeff);
  lg_kv(s, " min=", au_area_min(s));
  lg_kv(s, " cond=", s->dg_cond); lg_kv(s, " focus=", s->dg_focus);
  lg_kv(s, " skip=", s->dg_skip);
  lg_kv(s, " g1=", s->dg_gate[0]); lg_kv(s, " g2=", s->dg_gate[1]);
  lg_kv(s, " g3=", s->dg_gate[2]); lg_kv(s, " g4=", s->dg_gate[3]);
  lg_kv(s, " adm=", s->dg_adm); lg_c(s, '\n');
}
/* ---- 按键位 (EG ROM 开关名表实证 0x1063EC4C: ID_SW0_*) ---- */
#define AU_IN_HALF 0xA8000000u  /* RELEASE_HALF|VPOS|10PIN */
#define AU_IN_FULL 0x54000000u  /* RELEASE_ON|VPOS|10PIN */
#define AU_IN_AFON 0x00300000u  /* AF_ON|AF_ON_VPOS */
/* 取消键解码 (日志 key= 与拍摄中锁存同口径): 全按优先 (真机
 * 全按多半连半按位一起在), 其次半按, 最后 AF-ON. AF-ON 档
 * 陷阱里 AF-ON 是开关不是取消, 这里只在调用方已认定取消时
 * 给名字, 门控在 tick */
static u32 au_key_of(u32 input) {
  if (input & AU_IN_FULL) return 2;
  if (input & AU_IN_HALF) return 1;
  if (input & AU_IN_AFON) return 3;
  return 0;
}
/* ---- v16 AF-ON 点按开关 (用户决定: 按住会抖, 点的) ----
 * 输入是轮询位 (取景 20ms / 拍摄·恢复·回放 100ms 一采样),
 * 只认按下边沿: DOWN 锁存上次电平, 长按多少拍只翻一次,
 * 松开本身什么都不做. 机身与竖拍 AF-ON 是同一个或位 (两颗
 * 同时按算一次). 去抖: 认下的边沿后 AU_AFON_LOCKOUT_MS 内
 * 的新边沿算抖动丢弃, 但电平照锁存 -- 抖完按住不松, 过了
 * 窗也不会补翻; 真点按当 tick 生效不等窗. 诚实边界: 比
 * 采样间隔还短的点按 (取景 <20ms / 拍摄中 <100ms) 可能
 * 整个漏掉, 人手点按一般远长于此; 拍摄中漏了组后补点即可,
 * 状态不会粘住. PENDING = 拍摄中点按的奇偶锁存 (点一次
 * 组后翻, 点两次净零), 组后共同门兑现, 半按/全按优先. */
#define AU_AFON_DOWN 1u
#define AU_AFON_PENDING 2u
#define AU_AFON_SEEN 4u
static void au_afon_sync(AuState *s, u32 input) {
  /* 只跟电平不认边沿 (上膛过渡/回放: 那时按的不算, 也不能
   * 把按住的状态带进取景变成一条假边沿) */
  if (input & AU_IN_AFON) s->afon |= AU_AFON_DOWN;
  else s->afon &= (u8)~AU_AFON_DOWN;
}
static int au_afon_edge(AuState *s, u32 now, u32 input) {
  int was = !!(s->afon & AU_AFON_DOWN);
  au_afon_sync(s, input);
  if (!(input & AU_IN_AFON) || was) return 0;
  if ((s->afon & AU_AFON_SEEN) &&
      (i32)(now - s->afon_edge_ms) < (i32)AU_AFON_LOCKOUT_MS) {
    s->afon_edge_ms = now;          /* 抖动串续窗: 稳下来才认下一次 */
    return 0;                       /* 电平已锁存, 不翻 */
  }
  s->afon |= AU_AFON_SEEN; s->afon_edge_ms = now;
  return 1;
}
static void au_trap_toggle(AuState *s, const AfHost *h, u32 now) {
  (void)now;                        /* 包内无日志, now 只记账 */
  s->trap_active = (u8)!s->trap_active;
  s->signal_since = 0; s->absent_run = 0;
  if (s->trap_active) {
    /* 点开 = 新一轮检测: 合焦确认从零 (已合焦也要满 100ms,
     * 与持续档首次同), 失焦账清掉 -- 停再开还合着焦也能
     * 再拍一组 (承 v15 松开再按), 不用先转环失焦. 检测中
     * 不点停, 拍后失焦 150ms 才再武装的不连发照旧 */
    s->need_loss = 0;
    lg_kv(s, "t=", now); lg_s(s, " START src=afon\n");
    au_hud(h, AU_H_TRAP_DET);
  } else {
    lg_kv(s, "t=", now); lg_s(s, " STOP src=afon\n");
    au_hud(h, AU_H_TRAP_PAU);
  }
}
static void au_disarm(AuState *s, const AfHost *h, u32 now, u32 reason,
                      int hud) {
  if (s->phase == AU_PH_IDLE) return;
  lg_kv(s, "t=", now); lg_kv(s, " DISARM r=", reason);
  lg_kv(s, " mode=", s->mode); lg_kv(s, " total=", s->total);
  lg_kv(s, " bursts=", s->bursts); lg_kv(s, " fails=", s->fails);
  lg_kv(s, " phase=", s->phase);
  lg_kv(s, " age=", now - s->arm_ms);   /* 上膛了多久退的 */
  lg_s(s, " input="); lg_hex(s, AU_RD32(AU_INPUT));
  /* r=4 时 key= 直接说是哪颗 (v15; input 原字仍留, 竖拍/10PIN
   * 细分看位). 拍摄中锁存的键优先于当前输入字 (人可能已松手);
   * key=none = 非按键原因, 或注入期接管后键已松且没锁存 */
  { u32 k = s->cancel_key ? s->cancel_key : au_key_of(AU_RD32(AU_INPUT));
    lg_s(s, k == 1 ? " key=half" : k == 2 ? " key=full"
                  : k == 3 ? " key=afon" : " key=none"); (void)k; }
  s->cancel_key = 0; s->trap_active = 0; s->afon = 0;
  lg_kv(s, " dropped=", s->log_dropped); lg_c(s, '\n');
  if (s->mode == AU_MODE_AUTO) au_log_gate(s, now);
  au_lv_disarm(s, h, now);   /* stats 落日志 + 挂 worker release */
  lg_hist(s, now);
  s->phase = AU_PH_IDLE; s->disarm_reason = (u8)reason;
  s->capture_pending = 0; s->validate_pending = 0;
  if (hud) {                 /* 逐码映射: 一码一句话 (v12);
                                default 只剩用户拨关与死码占位 */
    u32 w;
    switch (reason) {
      case AU_R_MENU:    w = AU_H_MENU; break;
      case AU_R_VIDEO:   w = AU_H_VIDEO; break;
      case AU_R_SHUTTER: w = s->mode == AU_MODE_TRAP ? AU_H_TRAP_OFF
                                                      : AU_H_AUTO_OFF; break;
      case AU_R_NOVIEW:  w = AU_H_NOVIEW; break;
      case AU_R_LV:      w = AU_H_LV; break;
      case AU_R_REFUSED: w = AU_H_REFUSED; break;
      case AU_R_CAPTIMEOUT: w = AU_H_CAPTO; break;
      case AU_R_TRAP_MF: w = AU_H_TRAPMF; break;
      case AU_R_RELEASE: w = AU_H_REL; break;
      case AU_R_SELF:    w = AU_H_SELF; break;
      case AU_R_BRACKET: w = AU_H_BRK; break;
      case AU_R_NOCOND:  w = AU_H_NOCOND; break;
      case AU_R_NEED_AF: w = AU_H_NEEDAF; break;
      case AU_R_AREA:    w = AU_H_AREA; break;
      case AU_R_WIDEL:   w = AU_H_WIDEL; break;
      case AU_R_DETECT:  w = AU_H_DET; break;
      case AU_R_BULB:    w = AU_H_BULB; break;
      default:           w = s->mode == AU_MODE_TRAP ? AU_H_TRAP_OFF
                                                      : AU_H_AUTO_OFF; break;
    }
    au_hud(h, w);
  }
}
/* 对焦配置门: 返回 0 过, 非零是具体解除原因码 (名字留旧的,
 * 语义已变). SETTLE 与每 tick 共同门都调: 中途切模式同样
 * 解除+同一句提示, 不许上膛后偷偷换配置继续跑. */
static u32 au_focus_cfg_ok(AuState *s) {
  u8 area = AU_RD8(AU_MSG + 0x44), mode = AU_RD8(AU_MSG + 0x45);
  if (s->mode == AU_MODE_TRAP)
    /* MF-only 是 2026-12-18 用户新决定, 与 Z7II 故意不同:
     * Z7II 不查模式 (AF 半按合焦即拍); Z6 陷阱只认预置焦平面,
     * AF 下 mq 是原厂对焦结果, 留着只会「一合焦就拍」骗人. */
    return mode != 0 ? AU_R_TRAP_MF : 0;
  /* 纯运动 (主体关): 差分帧探针实证 MF/单点/自动都有
   * (probe-lvframe real-v3), 不查模式/区域 -- 比 Z7II 宽
   * (它只有识别模式有帧), Z6 帧来源决定的, 非抄错; 合焦门
   * 仍走 mq/未合焦时设置. 主体开着仍要 AF 自动区域+检测,
   * 顺序即提示优先级: 先模式, 再区域, 最后检测开关. */
  /* 区域切换口径 (2026-12-20 用户确认): 上膛后在支持的配置
   * 之间切换不解除、继续跑, 触发区跟随当前区域 (自动=中央
   * 三档, 宽 S/L=区域框, 见 au_area_snapshot), 切区域/移框清运动
   * 差分历史与面积锁存防误触发; 只有切到不支持的配置才走
   * 2 秒确认解除. 纯运动不查区域. 主体 (探针真机已证宽 L
   * 脱手检测约 30/s、眼框在槽, 2026-12-20): 自动区域, 或
   * 宽 S/L + 宽区域侦测开关开 + a4 开; 侦测开关关单独提示开
   * 开关, 不是笼统区域不对. wide_on 是 tick 传进来的开关原值
   * (不进 eff, 上膛暂停误杀不了). */
  if (!s->set[AU_SET_SUBJECT]) return 0;
  if (mode == 0) return AU_R_NEED_AF;
  if (area - 3u <= 1u && !s->wide_on) return AU_R_WIDEL;
  if (area != 6 && area - 3u > 1u) return AU_R_AREA;
  if (!AU_RD8(AU_DETECT)) return AU_R_DETECT;
  return 0;
}
/* 配置门确认期 (v12): 返回 0 过 / -1 不对但还没确认满 (暂停
 * 触发, 不解除) / >0 连续不对满 AU_CFG_CONFIRM_MS 的原因码.
 * 不是盲延时: 同一原因连续在场才算, 好了或换原因都重计;
 * 拍摄/回放/恢复期间不调本函数且账先清 (那几段 AF 消息不
 * 可信, 也不许把旧账带回取景凑时长). 真切模式的代价只是
 * 晚 2 秒解除, 期间一帧不拍. */
static int au_cfg_gate(AuState *s, u32 now) {
  u32 cfg = au_focus_cfg_ok(s);
  if (!cfg) {
    if (s->cfg_reason && s->cfg_log_n < AU_CFG_LOG_MAX) {
      s->cfg_log_n++;
      lg_kv(s, "t=", now); lg_kv(s, " CFG ok r=", s->cfg_reason);
      lg_kv(s, " after=", now - s->cfg_since); lg_c(s, '\n');
    }
    s->cfg_reason = 0; return 0;
  }
  if (s->cfg_reason != cfg) {
    s->cfg_reason = (u8)cfg; s->cfg_since = now;
    /* 配置不对开始确认 (v14): 2 秒后 DISARM 同码 = 真切了设置;
     * 中间 CFG ok = AF 重启瞬变. 只记变化且每轮封顶, 不刷屏 */
    if (s->cfg_log_n < AU_CFG_LOG_MAX) {
      s->cfg_log_n++;
      lg_kv(s, "t=", now); lg_kv(s, " CFG pending r=", cfg);
      lg_kv(s, " fmode=", AU_RD8(AU_MSG + 0x45));
      lg_kv(s, " area=", AU_RD8(AU_MSG + 0x44));
      lg_kv(s, " detect=", AU_RD8(AU_DETECT)); lg_c(s, '\n');
    }
    return -1;
  }
  return (i32)(now - s->cfg_since) >= (i32)AU_CFG_CONFIRM_MS
             ? (int)cfg : -1;
}
static void au_snapshot(AuState *s, u32 now) {
  s->trig_ms = now; s->trig_dist = AU_RD32(AU_DIST);
  s->trig_input = AU_RD32(AU_INPUT);
  s->trig_mq = AU_RD8(AU_MSG + 0x4D); s->trig_result = AU_RD8(AU_MSG + 0x4C);
  s->trig_istate = AU_RD8(AU_S + 0x10); s->trig_area = AU_RD8(AU_MSG + 0x44);
  s->trig_fmode = AU_RD8(AU_MSG + 0x45); s->trig_chan = AU_RD8(AU_DISP + 0x28);
  u32 n = AU_RD32(AU_L + 0x38); if (n > 7) n = 7;
  s->trig_count = (u8)n; s->trig_type = 0; s->trig_cx = s->trig_cy = -1;
  if (n) { u32 e = AU_L + 0x3C;
           s->trig_type = AU_RD8(e + 4);
           s->trig_cx = AU_RDI16(e + 6); s->trig_cy = AU_RDI16(e + 8); }
  for (u32 i = 0; i < 4; i++)      /* S 框只记日志不设门 (B §2.2) */
    s->trig_box[i] = AU_RDI16(AU_S + 0x4C + i * 2);
}

static const u8 AU_FRAMES[7] = {1, 2, 3, 4, 5, 10, 20};
static const u32 AU_WAITS[7] = {0, 2000, 5000, 10000, 30000,
                                60000, 300000};
/* 面积门: 6048x4024 的 2.5/5/10/15/20% (Z9/Z7II 同比例).
 * 门槛对的是「脸有多大」, 不是当前框 -- 见 au_box 的眼框根因.
 * 探针远距脸约 304x304 = 0.38%, 1 档也要主体够近, 语义如此;
 * GATE/TRIG 行记原始与有效面积供事后核. */
static const u32 AU_AREA_MIN[5] = {608000u, 1217000u, 2434000u,
                                   3650000u, 4867000u};
#define AU_FRAME_AREA (6048u * 4024u)
static u32 au_area_min(AuState *s) {
  return s->set[AU_SET_SUBJECT]
             ? AU_AREA_MIN[s->set[AU_SET_SUBJECT] - 1] : 0;
}
static void au_eff_clear(AuState *s) {
  s->eff_latch = 0; s->eff_id = 0; s->eff_lost = 0;
}
/* 当前主体框 + 有效面积 (2026-12-18 眼框问题; 探针复算 +
 * 真机 AUTO.LOG 实账, 两份证据要一起看):
 * box0 是当前选中的对焦框, 人眼认到后长期是小眼框 (探针
 * 62x62 = 画面 0.016%, 1 档门槛 608000 是它的 158 倍; 脸框
 * 只在眼锁定前短暂出现 304-346px). 但真机日志里自动拍摄
 * 其实拍了很多 (主体单独轮 3 组 + 13 组全拍到, 用户确认
 * 使用没问题): TRIG 时 box0 是 228x228/78x78 这类小眼框、
 * L count=1, 照样触发 -- 说明三槽取最大时另有槽是大框
 * (脸框或陈旧框) 在过门. 所以绝对不把框限制到 S+0x40
 * 个数内, 保持读三槽取最大, 否则会把现在能拍的改坏;
 * 陈旧框风险只记日志 (TRIG 的 slot/scnt/boxa) 不修, 等
 * 样本说清大框到底是哪槽、是不是陈旧的再议. 没拍到的
 * 几轮日志也对得上: 半按/全按解除 (r=4)、运动开着 AND
 * 不成立, 不是面积门硬堵.
 * 本次只做加法: 有效面积 = 本次状态3 连续期间的锁存最大
 * 值, 候选先是三槽最大原始面积 (有效面积永远 >= 现在的
 * 最大框面积, 现有可触发性一分不降); L 条目0 类型 ==1
 * 且检测档 !=1 (人眼/动物档, 框可能只剩眼框) 时候选再与
 * box0*25 (钳画面总面积; 只放大眼框槽, 不放大大脸框,
 * 保大小档位区分) 取大 -- 眼/脸边长比约 1:5, 补
 * 「只有小眼框、没有大槽」那一类. 状态3 观察到丢失
 * >500ms、或主体 id (L 条目0 s32, 非零) 变化, 清锁存.
 * 诚实边界: 类型有串扰 (眼框时以 1 为主、脸框时以 2 为主,
 * 真机 TRIG 还见过类型 4, 不是干净的「是眼睛」位), *25
 * 是估计不是测量, 大框配类型1 会把有效面积估大; 锁存只
 * 涨不跌, 主体走远后也可能偏大到状态3 丢失为止. 区域门
 * 仍用最大框中心 (与旧行为同), 只有面积门用有效面积;
 * 原始/有效/槽号都记进 GATE/TRIG, 真机样本回来再校准 25.
 * 冷却/回放期间条件不判定, 没观察到的丢失不算丢失
 * (不然拍一组等 5s, 锁存就没了).
 * 返回三槽最大原始面积, 0=无主体/无框; cur_* 同步写好,
 * 中心折 384x256 系写 cx/cy. */
static int au_in_area(AuState *s, i32 cx, i32 cy);  /* 下 (宽 S/L 框/中央三档) */
static u32 au_box(AuState *s, u32 now, i32 *cx, i32 *cy) {
  s->cur_box = s->cur_eff = 0; s->cur_slot = 0;
  /* 引擎新鲜度 (v18): 现有判定原本无新鲜度门 -- 宽 L 探针
   * 真机实证 CV 停后 (菜单/待机尾部 sub=0 一百多秒) 状态3/
   * 有效位/三槽旧框原样留着不刷新. 取景里 CV 约 30/s 在跑,
   * 但宽 S/L 主体不许拿陈旧框开火: 引擎帧计数 S+0x3C (真机约
   * 28/s) 必须先被看见动过、且最近一次变化在 500ms 内.
   * 只门宽 S/L: 自动区域是已真机跑通的旧行为, 不顺手改. */
  { u32 ec = AU_RD32(AU_S + 0x3C);
    if (!s->eng_seen) { s->eng_seen = 1; s->eng_cnt = ec; s->eng_ms = 0; }
    else if (ec != s->eng_cnt) { s->eng_cnt = ec; s->eng_ms = now; }
    if (s->tarea_wide &&
        (!s->eng_ms || (i32)(now - s->eng_ms) > 500)) return 0; }
  if (AU_RD8(AU_S + 0x10) != 3 || !AU_RD32(AU_S + 0x38)) {
    if (s->eff_latch) {
      if (!s->eff_lost) { s->eff_lost = 1; s->eff_lost_ms = now; }
      else if ((i32)(now - s->eff_lost_ms) > (i32)AU_EFF_LOSS_MS)
        au_eff_clear(s);
    }
    return 0;
  }
  if (s->eff_lost) {              /* 回来了: 丢太久的旧锁存不认 */
    if ((i32)(now - s->eff_lost_ms) > (i32)AU_EFF_LOSS_MS)
      au_eff_clear(s);
    s->eff_lost = 0;
  }
  u32 best = 0, box0 = 0;
  for (u32 i = 0; i < 3; i++) {   /* 三槽全读取最大, 不按 S+0x40 限 (见上) */
    u32 e = AU_S + 0x4C + i * 8;
    i32 x1 = AU_RDI16(e), y1 = AU_RDI16(e + 2);
    i32 x2 = AU_RDI16(e + 4), y2 = AU_RDI16(e + 6);
    if (x2 <= x1 || y2 <= y1 || x1 < 0 || y1 < 0 ||
        x2 > 6048 || y2 > 4024) continue;
    /* 宽 S/L 先按区域框过滤再选最大 (探针实证槽里框内框外主体
     * 都在, 列表没按 L 过滤; 不先过滤, 框外大框抢最大槽,
     * 框内真主体反而被区域门挡掉). 自动区域三槽全读照旧. */
    if (s->tarea_wide &&
        !au_in_area(s, (x1 + x2) / 2 * 384 / 6048,
                    (y1 + y2) / 2 * 256 / 4024)) continue;
    u32 a = (u32)(x2 - x1) * (u32)(y2 - y1);
    if (!i) box0 = a;   /* 当前选中框 (眼框在这槽) */
    if (a > best) { best = a; s->cur_slot = (u8)i;
      *cx = (x1 + x2) / 2 * 384 / 6048;
      *cy = (y1 + y2) / 2 * 256 / 4024; }
  }
  if (!best) return 0;            /* 状态3 在但框脏: 锁存留着, 本 tick 无框 */
  i32 id = 0; u8 type = 0;
  if (AU_RD32(AU_L + 0x38)) {     /* 条目只在个数内读 (陈旧条目警告) */
    id = (i32)AU_RD32(AU_L + 0x3C);
    type = AU_RD8(AU_L + 0x3C + 4);
  }
  if (id) {
    if (s->eff_id && id != s->eff_id) s->eff_latch = 0;  /* 换人了 */
    s->eff_id = id;
  }
  u32 cand = best;
  if (type == 1 && AU_RD8(AU_DETECT) != 1) {
    /* 只放大 box0 眼框, 不放大三槽最大: 大脸框在场时 *25
     * 会饱和到全画面、大小档位失去区分. eff=max(最大框, box0*25) */
    u32 est = box0 * AU_EYE_AREA_SCALE;
    if (est > AU_FRAME_AREA) est = AU_FRAME_AREA;
    if (est > cand) cand = est;
  }
  if (cand > s->eff_latch) s->eff_latch = cand;
  s->cur_box = best; s->cur_eff = s->eff_latch;
  if (best > s->dg_maxbox) s->dg_maxbox = best;
  if (s->cur_eff > s->dg_maxeff) s->dg_maxeff = s->cur_eff;
  return best;
}
static void au_motion_reset(AuState *s);   /* af_motion.c.inc (下) */
/* 目标区域快照 (v18, 用户拍板; v25 扩宽 S): 宽区域 S/L
 * (区域 3/4) 下目标区域 = 区域框本身, 菜单全画面/中央 1/2/中央 1/3 不生效 (框放哪
 * 哪儿就是触发区, 与 Z9 自动拍摄同口径); 其余区域照旧中央
 * 三档. 主体条件首版仍只认自动区域, 但判区走同一 au_in_area,
 * 主体放宽到宽 S/L 后主体框中心自然按区域框判.
 * L 框读原厂 AF 显示包 (AU_AFPKT): 原厂帧组装每帧从 ctx 拷
 * 坐标系宽高 + 区域框, 侦测开关关着照样有, 不依赖宽 L 钩子
 * (钩内 ROI 只在开关开时存在, 且是当帧 CV 请求里的, tick 拿
 * 不到). 坐标系不假设 6048x4024: 用包里自带的宽高换算到
 * 384x256, x/y 分开算 (两轴比例差约 0.2%; DX 等影像区域下
 * 宽高随平面走, 取景灰度帧同平面). 左/上向下取整、右/下
 * 向上取整, 不缩框; 框先钳进坐标系 (原厂框理应在内, 越界
 * 边钳掉不整框作废).
 * 显示包是原厂任务在写的活内存, 无锁读可能撕裂: 区域/宽高/
 * 框整组读两遍, 两遍一致且包内区域与实况同为 S 或同为 L 才认. 读不到/
 * 不合格 (宽高零、框无面积、撕裂、包区域对不上) = 宽 S/L 下
 * 本 tick 不触发, 绝不回退中央偷偷触发; dg_roi_bad 计数,
 * 探针版 WIDEL.LOG 的 ta= 字段看得见.
 * 区域/框/有效性一变就清运动历史: 格差分本身全帧可比, 但
 * 重心历史混两个区域会把「触发区挪了」算成主体速度 (移框
 * 瞬间变化格集合跳变, 重心凭空位移). 清完下一帧只存不判,
 * 移框期间不触发, 停稳后正常差分. */
static void au_area_snapshot(AuState *s) {
  u8 msg_area = AU_RD8(AU_MSG + 0x44);
  u8 wide = msg_area - 3u <= 1u, valid = 0;   /* 宽 S/L: 框即触发区 */
  i16 box[4] = {0, 0, 0, 0};
  if (wide) {
    i32 a = AU_RD8(AU_AFPKT + 0x44);
    i32 w = AU_RD16(AU_AFPKT + 0x90), h = AU_RD16(AU_AFPKT + 0x92);
    i32 x1 = AU_RDI16(AU_AFPKT + 0x94), y1 = AU_RDI16(AU_AFPKT + 0x96);
    i32 x2 = AU_RDI16(AU_AFPKT + 0x98), y2 = AU_RDI16(AU_AFPKT + 0x9A);
    if (a == msg_area && AU_RD8(AU_AFPKT + 0x44) == a &&
        AU_RD16(AU_AFPKT + 0x90) == w && AU_RD16(AU_AFPKT + 0x92) == h &&
        AU_RDI16(AU_AFPKT + 0x94) == x1 && AU_RDI16(AU_AFPKT + 0x96) == y1 &&
        AU_RDI16(AU_AFPKT + 0x98) == x2 && AU_RDI16(AU_AFPKT + 0x9A) == y2 &&
        w > 0 && h > 0 && x2 > x1 && y2 > y1) {
      if (x1 < 0) x1 = 0;
      if (y1 < 0) y1 = 0;
      if (x2 > w) x2 = w;
      if (y2 > h) y2 = h;
      if (x2 > x1 && y2 > y1) {
        box[0] = (i16)(x1 * 384 / w);
        box[1] = (i16)(y1 * 256 / h);
        box[2] = (i16)((x2 * 384 + w - 1) / w);
        box[3] = (i16)((y2 * 256 + h - 1) / h);
        valid = box[2] > box[0] && box[3] > box[1];
      }
    }
    if (!valid) s->dg_roi_bad++;
  }
  if (wide != s->tarea_wide || valid != s->tarea_valid ||
      box[0] != s->tarea_box[0] || box[1] != s->tarea_box[1] ||
      box[2] != s->tarea_box[2] || box[3] != s->tarea_box[3]) {
    s->tarea_wide = wide; s->tarea_valid = valid;
    for (u32 i = 0; i < 4; i++) s->tarea_box[i] = box[i];
    au_motion_reset(s);           /* 触发区变了: 重心历史不跨区 */
    au_eff_clear(s);              /* 面积锁存也不跨区借 */
  }
}
static int au_in_area(AuState *s, i32 cx, i32 cy) {
  if (s->tarea_wide)              /* 宽 S/L: 框即区域; 框无效恒 0 */
    return s->tarea_valid &&
           cx >= s->tarea_box[0] && cx < s->tarea_box[2] &&
           cy >= s->tarea_box[1] && cy < s->tarea_box[3];
  u32 a = s->set[AU_SET_AREA];
  if (!a) return 1;
  i32 mx = a == 1 ? 384 / 4 : 384 / 3;   /* 中央1/2 收1/4; 1/3 收1/3 */
  i32 my = a == 1 ? 256 / 4 : 256 / 3;
  return cx >= mx && cx < 384 - mx && cy >= my && cy < 256 - my;
}
#include "af_motion.c.inc"    /* 差分算法+宿主画面适配层 (用 au_in_area) */

/* 自动条件: 开着的必须同时满足 (Z7II AND). 运动是画面差分,
 * 与主体框互不定位 (Z7II 同); 主体关+运动开 = 纯差分, 没框
 * 照样触发. 运动每 tick 先喂帧再判主体: 框瞬时丢失不许断
 * 差分历史 (Z7II 每帧两样都算). 运动关 = 零 acquire. */
static int au_conditions(AuState *s, const AfHost *h, u32 now) {
  au_area_snapshot(s);            /* 本 tick 触发区 (宽 S/L=区域框) 先定死 */
  int motion = s->set[AU_SET_MOTION] ? au_motion_poll(s, h, now) : 1;
  if (s->set[AU_SET_SUBJECT]) {
    i32 cx = -1, cy = -1;
    /* 一 tick 只记第一道拦截门 (GATE 行 g1..g4); 运动已先喂过
     * 帧, 记账顺序不影响差分历史. 区域看当前框中心, 面积
     * 看有效面积 (眼框锁存/估计, 见 au_box). */
    if (!au_box(s, now, &cx, &cy)) { s->dg_gate[0]++; return 0; }
    if (!au_in_area(s, cx, cy)) { s->dg_gate[1]++; return 0; }
    if (s->cur_eff < au_area_min(s)) { s->dg_gate[2]++; return 0; }
  } else s->cur_box = s->cur_eff = 0;
  if (!motion) { s->dg_gate[3]++; return 0; }
  s->dg_cond++;
  return 1;
}

void au_init(AuState *s, const AfHost *h) {
  (void)h;
  u8 *p = (u8 *)s;
  for (u32 i = 0; i < sizeof(*s); i++) p[i] = 0;
}

static u32 au_tick_inner(AuState *s, const AfHost *h, u32 now,
                         u32 packed) {
  u32 mode = packed & 3u;
  s->wide_on = !!(packed & AU_TICK_WIDEL);
  s->ticks++;
  if (!s->boot_seen) { s->boot_seen = 1; s->boot_ms = now; }
  if (mode == AU_MODE_OFF) {        /* 菜单拨 OFF / 胶水已清 */
    if (s->phase != AU_PH_IDLE && s->phase != AU_PH_CAPTURE)
      au_disarm(s, h, now, AU_R_USER, 0);
    if (s->phase == AU_PH_IDLE) { s->disarm_reason = 0; s->mode = 0; }
    if (s->phase == AU_PH_CAPTURE) return 100;  /* 拍完下一 tick 再解除 */
    return s->log_len[s->log_cur] || s->capture_pending || s->lv_rel
               ? AU_WAKE | 100 : 0;   /* release 撞锁: 下一拍 worker 再试 */
  }
  if (s->phase == AU_PH_IDLE) {     /* 新上膛 (菜单拨 ON, 胶水已退菜单) */
    if (s->disarm_reason && s->mode == mode && !s->hud_pending) {
      /* 上一轮是我们解除的、胶水还没清模式字: 不自重武装 */
      return AU_DISARM | (s->log_len[s->log_cur] || s->lv_rel ? AU_WAKE : 0);
    }
    s->mode = (u8)mode;
    { const u8 *set = AU_SETTINGS(h);
      /* byte0 启动方式 v15 两档 (编码账见 af_auto.h 文件头):
       * 0 持续 (含旧半按/v10-v14 的 0) / 1 AF-ON (旧 1 原样);
       * 旧 2 任一/3 持续/坏值越界退默认 0 持续, 半按永不启动 */
      static const u8 DFLT[AU_SET_N] = {0,0,1,0,2,0,2,2,0};
      static const u8 CNT[AU_SET_N] = {2,7,6,6,5,3,7,7,2};
      for (u32 i = 0; i < AU_SET_N; i++)
        s->set[i] = set && set[i] < CNT[i] ? set[i] : DFLT[i]; }
    s->frames = AU_FRAMES[s->set[mode == AU_MODE_TRAP
                                 ? AU_SET_TRAP_FRAMES
                                 : AU_SET_AUTO_FRAMES]];
    s->phase = AU_PH_SETTLE; s->arm_ms = s->phase_ms = now;
    s->free_since = 0; s->total = s->bursts = s->fails = 0;
    s->need_loss = 0; s->validated = 0; s->key_held = 0;
    s->cfg_reason = 0; s->told = 0; s->fail_since = s->fail_last = 0;
    s->cfg_log_n = 0; s->trap_active = 0; s->cancel_key = 0;
    s->afon = 0; s->afon_edge_ms = 0;
    if (!s->boot_logged) {          /* 首次上膛才落 BOOT (见 af_auto.h) */
      s->boot_logged = 1;
      lg_kv(s, "t=", s->boot_ms); lg_kv(s, " BOOT v=", AU_LOG_VERSION);
      lg_kv(s, " cap=", AU_LOG_MAX); lg_c(s, '\n');
    }
    s->validate_pending = 1; s->disarm_reason = 0; au_motion_reset(s);
    s->mq_n = s->mq_head = 0; s->mq_valid = 0;
    au_eff_clear(s); s->cur_box = s->cur_eff = 0;
    s->dg_maxbox = s->dg_maxeff = s->dg_cond = s->dg_focus = 0;
    s->dg_skip = s->dg_adm = 0;
    s->dg_gate[0] = s->dg_gate[1] = s->dg_gate[2] = s->dg_gate[3] = 0;
    s->tarea_wide = s->tarea_valid = 0; s->dg_roi_bad = 0;
    s->tarea_box[0] = s->tarea_box[1] = s->tarea_box[2] = s->tarea_box[3] = 0;
    if (mode == AU_MODE_AUTO && !s->set[AU_SET_SUBJECT] &&
        !s->set[AU_SET_MOTION]) {   /* Z7II: 都关拒绝开启 */
      s->phase = AU_PH_WAIT; au_disarm(s, h, now, AU_R_NOCOND, 1);
      return AU_DISARM | AU_WAKE;
    }
    return AU_WAKE | 20;
  }
  if (s->mode != mode) {            /* 菜单里换了模式: 本轮作废, 下 tick 重来 */
    au_disarm(s, h, now, AU_R_USER, 0);
    s->disarm_reason = 0; s->mode = 0;
    return AU_WAKE | 20;
  }
  if (s->phase == AU_PH_CAPTURE) {
    /* worker 在拍, 不插手不打断曝光. 陷阱只多记一件事 (v15):
     * 用户这时按了取消键就锁存, 组拍完下一 tick 兑现解除 --
     * 半按任何阶段都算数, 只是不掐正在曝光的这一组. tick
     * 拍摄中 100ms 一采样, 极短点按可能漏 (组后还按着必取消,
     * 明说). 直接请求不写 live 物理字 (v14 真机日志: 陷阱四组
     * 零自取消), 锁存到的必是真键. 自动拍摄不锁存: 模拟按键
     * 的接管由 worker 自己轮询 (ks_takeover), 两套不打架.
     * AF-ON 档 (v16): 拍摄中点按不掐曝光也不取消, 边沿奇偶
     * 锁存 PENDING, 组后共同门兑现翻转 (点一次组后暂停,
     * 点两次净零); 同组又半按则半按优先彻底取消. 点开那下
     * 还按着进的拍摄: DOWN 已锁存, 不会误认成新点按. */
    if (s->mode == AU_MODE_TRAP) {
      u32 in = AU_RD32(AU_INPUT);
      if (s->set[AU_SET_TRAP_START]) {
        if (au_afon_edge(s, now, in)) s->afon ^= AU_AFON_PENDING;
        in &= ~AU_IN_AFON;
      }
      if (!s->cancel_key) s->cancel_key = (u8)au_key_of(in);
    }
    return 100;
  }
  if (s->cancel_key) {             /* 拍摄中按的取消, 组后兑现 */
    au_disarm(s, h, now, AU_R_SHUTTER, 1); return AU_DISARM | AU_WAKE;
  }
  if (s->disarm_reason) return AU_DISARM | AU_WAKE;

  /* mq 历史 (变化才记) */
  u8 mq = AU_RD8(AU_MSG + 0x4D);
  if (!s->mq_valid || mq != s->last_mq) {
    s->mq_t[s->mq_head] = now; s->mq_v[s->mq_head] = mq;
    s->mq_head = (s->mq_head + 1) & 31;
    if (s->mq_n < 32) s->mq_n++;
    s->last_mq = mq; s->mq_valid = 1;
  }
  u32 gui = au_gui();
  u32 input = AU_RD32(AU_INPUT);
  if (AU_RD8(AU_CTX) != 0) { au_disarm(s, h, now, AU_R_VIDEO, 1);
                             return AU_DISARM | AU_WAKE; }
  /* 武装总时长无上限 (v12 删 30 分钟: 5 分钟间隔时它就是
   * 「拍几组自己退出」; 待机/电池原厂管, 半按/菜单随时取消) */
  if (s->phase == AU_PH_SETTLE) {
    au_afon_sync(s, input);         /* 过渡期按的不算点按 (v16) */
    if (gui != 1) {                 /* 菜单退出过渡 / 还在回放 */
      if ((i32)(now - s->arm_ms) >= (i32)AU_VIEW_DEADLINE_MS) {
        au_disarm(s, h, now, AU_R_NOVIEW, 1); return AU_DISARM | AU_WAKE;
      }
      return (s->validate_pending ? AU_WAKE : 0) | 50;
    }
    if (!s->validated)
      return (s->validate_pending ? AU_WAKE : 0) | 50;
    { int cfg = au_cfg_gate(s, now);   /* 退菜单 AF 重启瞬态同门 */
      if (cfg > 0) { au_disarm(s, h, now, (u32)cfg, 1);
                     return AU_DISARM | AU_WAKE; }
      if (cfg < 0) { s->free_since = 0; return 20; } }
    if (input & AU_IN_FULL) { s->free_since = 0; return 20; }
    if (!s->free_since) s->free_since = now;
    if ((i32)(now - s->free_since) < (i32)AU_SETTLE_FREE_MS) return 20;
    s->phase = AU_PH_WAIT; s->signal_since = 0;
    lg_kv(s, "t=", now); lg_kv(s, " ARMED mode=", s->mode);
    lg_kv(s, " frames=", s->frames); lg_kv(s, " mq=", mq);
    lg_kv(s, " dist=", AU_RD32(AU_DIST));
    lg_kv(s, " chan=", AU_RD8(AU_DISP + 0x28));
    lg_kv(s, " row=", AU_RD8(AU_DISP + 8));
    lg_kv(s, " tstart=", s->set[AU_SET_TRAP_START]); lg_c(s, '\n');
    if (s->mode == AU_MODE_TRAP && !s->set[AU_SET_TRAP_START]) {
      s->trap_active = 1;          /* 持续档: 上膛即检测 */
      lg_kv(s, "t=", now); lg_s(s, " START src=continuous\n");
    }
    /* 上膛提示说清在等什么 (v16): 持续检测中 / 点按 AF-ON /
     * 自动照旧. 不写解除方式 (v8 用户决定不变) */
    au_hud(h, s->mode != AU_MODE_TRAP ? AU_H_AUTO
              : s->set[AU_SET_TRAP_START] ? AU_H_TRAP_AFON : AU_H_TRAP);
    return AU_WAKE | 20;
  }
  /* WAIT / COOL 共同门 */
  if (gui == 0) { au_disarm(s, h, now, AU_R_MENU, 0);
                  return AU_DISARM | AU_WAKE; }
  if (gui == 2) {                   /* 回放/照片查看: 冷却按取景
                                     * 时间算, 不让回放吃掉 1s 后
                                     * 把判定点落在 AF 刚恢复的
                                     * 瞬态上 (2026-12-18 根因) */
    s->signal_since = 0; s->absent_run = 0; au_motion_reset(s);
    au_afon_sync(s, input);         /* 回放里点的不算 (v16); 拍摄中
                                       锁存的 PENDING 留着, 回取景兑现 */
    s->cfg_reason = 0;              /* 回放期配置账不带回取景 */
    if (s->phase == AU_PH_RECOVER && au_admission())
      s->phase = AU_PH_COOL;        /* 查看画面都出来了: 曝光已完 */
    if (s->phase == AU_PH_COOL) s->phase_ms = now;
    return 100;
  }
  if (s->key_held && !(input & AU_IN_AFON)) {
    /* 松键残留遮罩 (v11): worker 松了模拟键, 输入字可能滞后
     * 一两个扫描周期; 看到半按/全按位全 0 才清 (事实不是猜的
     * 固定延时), 残留期间暂停不触发也不解除. AF-ON 我们从不
     * 按, 它出现必是用户, 照常走下面的取消门. 代价: 用户恰在
     * 残留窗口里真半按同位, 这次取消吞到他松手为止 (扫描周期
     * 量级, 明说接受). 注入静态上不写 live, 这是双保险. */
    if (input & (AU_IN_HALF | AU_IN_FULL)) return 20;
    s->key_held = 0;
  }
  if (input & AU_IN_FULL) {         /* 全按: 原厂照拍, 我们解除
                                       (Z7II 吃全按; Z6 无输入槽吃不了) */
    au_disarm(s, h, now, AU_R_SHUTTER, 1); return AU_DISARM | AU_WAKE;
  }
  /* 半按只取消, 永远不启动 (v15 用户纠正: 「半按只是关闭,
   * 之前其他的剩下的当做开始, 还是可以选择的」). WAIT/COOL/
   * FOCUS/RECOVER 共同门, 等点按时/检测中/暂停/冷却/恢复里
   * 按都彻底取消; 拍摄中锁存组后兑现 (上), 且优先于同组
   * 锁存的 AF-ON 点按. 全按同取消 (原厂照拍, 上一门).
   * AF-ON 分档: 陷阱 AF-ON 档它是开关 (绝不自我取消); 持续
   * 档与自动拍摄里它仍是取消, 与 v10-v14 一字不差. */
  if (input & AU_IN_HALF) {
    au_disarm(s, h, now, AU_R_SHUTTER, 1); return AU_DISARM | AU_WAKE;
  }
  if ((input & AU_IN_AFON) &&
      !(s->mode == AU_MODE_TRAP && s->set[AU_SET_TRAP_START])) {
    au_disarm(s, h, now, AU_R_SHUTTER, 1); return AU_DISARM | AU_WAKE;
  }
  if (s->mode == AU_MODE_TRAP && s->set[AU_SET_TRAP_START]) {
    /* v16 点按开关: 上膛先不检测, 点一下开始 (松开不影响),
     * 再点暂停仍上膛, 再点恢复. 共同门位置承重: 半按/全按
     * 门之后 (彻底取消优先), 恢复/配置确认/冷却之前 --
     * 冷却里点停当场停 (冷却走完也不拍), 冷却里点开走完
     * 就检测, 配置瞬变期点按也不丢. 检测本身只在 WAIT 跑.
     * 拍摄中锁存的 PENDING 与本 tick 新边沿按奇偶合账, 只
     * 翻至多一次只出一句提示. */
    int flip = !!(s->afon & AU_AFON_PENDING);
    s->afon &= (u8)~AU_AFON_PENDING;
    if (au_afon_edge(s, now, input)) flip ^= 1;
    if (flip) au_trap_toggle(s, h, now);
  }
  if (s->phase == AU_PH_RECOVER) {
    /* 曝光超时不退出 (v12): 只等相机回闲 (准入全清) 再按
     * 正常间隔冷却继续; 上面的菜单/按键门照常能取消. 不查
     * 对焦配置/条件 -- 曝光黑屏期 AF 消息不可信, 查了就是
     * 把长曝光判成配置不对. 回闲那一刻配置账从零起. */
    if (au_admission()) {
      s->phase = AU_PH_COOL; s->phase_ms = now; s->cfg_reason = 0;
      lg_kv(s, "t=", now); lg_s(s, " RECOVERED\n");
      return AU_WAKE | 20;
    }
    if ((i32)(now - s->phase_ms) >= (i32)AU_RECOVER_MAX_MS) {
      au_disarm(s, h, now, AU_R_CAPTIMEOUT, 1);
      return AU_DISARM | AU_WAKE;
    }
    return 100;
  }
  { int cfg = au_cfg_gate(s, now);  /* 中途切 AF/区域/检测: 连续
                                       满确认期才解除+同提示,
                                       瞬变只暂停这一拍 */
    if (cfg > 0) { au_disarm(s, h, now, (u32)cfg, 1);
                   return AU_DISARM | AU_WAKE; }
    if (cfg < 0) return 20; }
  if (s->phase == AU_PH_COOL) {
    if ((i32)(now - s->phase_ms) < (i32)s->cool_ms) return 20;
    s->phase = AU_PH_WAIT; s->signal_since = 0;
    s->absent_run = 0; au_motion_reset(s); /* 拍摄后画面已变, 历史重来 */
  }
  int fire = 0;
  if (s->mode == AU_MODE_TRAP) {
    /* 持续档上膛即检测; AF-ON 档没点开/已暂停就不检测
     * (trap_active, 上面共同门维护; 半按永远走取消门, 到不
     * 了这里). 首次不要求先失焦 (Z7II, 上膛/点开时
     * 已合焦就直接拍一组); 拍后失焦连续 150ms 才再武装 --
     * 单采样门真机证伪 (mq 抖动一直拍), 150 是用户定的
     * Z7II 值, 合焦确认 100ms 挡失焦 0 脉冲 (见 af_auto.h). */
    if (!s->trap_active) return 20;   /* 等点按 AF-ON / 已暂停 */
    if (mq != 0) {
      s->signal_since = 0;
      if (s->need_loss) {
        if (!s->absent_run) { s->absent_run = 1; s->absent_since = now; }
        else if ((i32)(now - s->absent_since) >= (i32)AU_TRAP_LOSS_MS)
          s->need_loss = 0;
      }
    } else {
      s->absent_run = 0;
      if (!s->need_loss) {
        if (!s->signal_since) s->signal_since = now;
        fire = (i32)(now - s->signal_since) >= (i32)AU_TRAP_CONFIRM_MS;
      }
    }
  } else if (s->phase == AU_PH_FOCUS) {
    /* 条件已确认: 复查一次就进 CAPTURE, 对焦等待在 worker 里
     * 按住半按做 (v11). 顺序承重: 先 CAPTURE 阶段再按键 --
     * tick 拍摄中在上面直接返回, 自己的半按取消不了自己.
     * 准入不过留在这阶段下 tick 再试 (旧行为同款). */
    if (!au_conditions(s, h, now)) { s->phase = AU_PH_WAIT;
                                  s->signal_since = 0; return 20; }
    fire = 1;
  } else {
    if (!au_conditions(s, h, now)) { s->signal_since = 0; return 20; }
    if (!s->signal_since) s->signal_since = now;
    if ((i32)(now - s->signal_since) >= (i32)AU_COND_STABLE_MS) {
      s->phase = AU_PH_FOCUS; s->phase_ms = now; s->signal_since = 0;
      s->dg_focus++;
    }
    return 20;
  }
  if (!fire) return 20;
  if (!au_admission()) { s->dg_adm++; return 20; }  /* 曝光/写卡中: 丢轮不排队 */
  au_snapshot(s, now);
  lg_kv(s, "t=", now); lg_kv(s, " TRIG mode=", s->mode);
  lg_kv(s, " mq=", s->trig_mq); lg_kv(s, " result=", s->trig_result);
  lg_kv(s, " istate=", s->trig_istate); lg_kv(s, " type=", s->trig_type);
  lg_kv(s, " count=", s->trig_count);
  lg_s(s, " c="); lg_i(s, s->trig_cx); lg_c(s, ','); lg_i(s, s->trig_cy);
  lg_s(s, " box=");
  for (u32 i = 0; i < 4; i++) { if (i) lg_c(s, ','); lg_i(s, s->trig_box[i]); }
  if (s->mode == AU_MODE_AUTO) {    /* box= 是坐标, boxa= 原始面积 */
    lg_kv(s, " boxa=", s->cur_box); lg_kv(s, " eff=", s->cur_eff);
    lg_kv(s, " min=", au_area_min(s));
    lg_kv(s, " slot=", s->cur_slot); lg_kv(s, " scnt=", AU_RD32(AU_S + 0x40));
  }
  if (s->mode == AU_MODE_AUTO && s->set[AU_SET_MOTION]) {
    lg_kv(s, " moch=", s->mo_changed); lg_s(s, " mod=");
    lg_i(s, s->mo_dx); lg_c(s, ','); lg_i(s, s->mo_dy);
    lg_kv(s, " modt=", s->mo_dt); lg_kv(s, " mof=", s->mo_frames);
    lg_kv(s, " mog=", s->mo_global);
  }
  if (s->mode == AU_MODE_TRAP)
    lg_s(s, s->set[AU_SET_TRAP_START] ? " src=afon" : " src=continuous");
  lg_kv(s, " dist=", s->trig_dist); lg_s(s, " ready=");
  lg_hex(s, AU_RD32(AU_READY)); lg_c(s, '\n');
  lg_hist(s, now);
  s->phase = AU_PH_CAPTURE; s->capture_pending = 1; s->cfg_reason = 0;
  return AU_WAKE | 20;
}

u32 au_tick(AuState *s, const AfHost *h, u32 now, u32 packed) {
  u32 r = au_tick_inner(s, h, now, packed);
  /* RAM 里有日志就叫 worker 落盘 (CFG 变化这类 tick 里记的行
   * 不许等下一组, 断电就没了); 拍摄中不催 (worker 正忙,
   * 组后自己 flush), 全关停链的 0 也不许被空缓冲吊住 --
   * log_len 非零才加, 落完即静 */
  if (s->log_len[s->log_cur] && s->phase != AU_PH_CAPTURE) {
    r |= AU_WAKE;
    if (!(r & ~(AU_WAKE | AU_DISARM))) r |= 100;
  }
  return r;
}

/* ---- worker ---- */
static void au_flush(AuState *s) {
  u32 cur = s->log_cur;
  if (!s->log_len[cur]) return;
  s->log_cur = (u8)(cur ^ 1);       /* tick 之后写另一边 */
  if (AU_LOG_APPEND(s->log[cur], s->log_len[cur]) == 1)
    s->log_stop = 1;                /* 满了停记; I/O 失败下批再试 */
  s->log_len[cur] = 0;
}
/* 组中安全点 (一张周期等满/直接请求回闲后) 缓冲近满才落盘:
 * 20 张组不溢出把 GROUP/DISARM 挤掉; 小组永不到线, 零组中
 * 写卡. 曝光/持有期不调本函数 */
static void au_flush_maybe(AuState *s) {
  if (s->log_len[s->log_cur] >= AU_LOG_FLUSH_AT) au_flush(s);
}
static void au_validate(AuState *s, const AfHost *h, u32 now) {
  /* DSID: 7 自拍 0x208 释放模式 0x56B 包围 0x576 静音 0x308 查看
   * (PIXEL 设置表真机同款). 一期只认单张+自拍关+包围关. */
  s->settings[0] = AU_GET(7); s->settings[1] = AU_GET(0x208);
  s->settings[2] = AU_GET(0x56B); s->settings[3] = AU_GET(0x576);
  s->settings[4] = AU_GET(0x308); s->settings[5] = AU_RD8(AU_DETECT);
  lg_kv(s, "t=", now); lg_kv(s, " ARM mode=", s->mode);
  lg_kv(s, " frames=", s->frames);
  lg_kv(s, " fmode=", AU_RD8(AU_MSG + 0x45));
  lg_kv(s, " area=", AU_RD8(AU_MSG + 0x44));
  lg_kv(s, " self=", s->settings[0]); lg_kv(s, " rel=", s->settings[1]);
  lg_kv(s, " bracket=", s->settings[2]); lg_kv(s, " silent=", s->settings[3]);
  lg_kv(s, " review=", s->settings[4]); lg_kv(s, " detect=", s->settings[5]);
  lg_kv(s, " mfpt=", AU_RD8(AU_MFPT));
  lg_kv(s, " chan=", AU_RD8(AU_DISP + 0x28));
  lg_kv(s, " dist=", AU_RD32(AU_DIST));
  /* 本包设置快照 (area= 上面是原厂 AF 区域, tarea= 才是目标区域;
   * frames= 已是实际张数, 其余设置字节全在这, 事后不用猜档位) */
  lg_kv(s, " tstart=", s->set[AU_SET_TRAP_START]);
  lg_kv(s, " sub=", s->set[AU_SET_SUBJECT]);
  lg_kv(s, " mot=", s->set[AU_SET_MOTION]);
  lg_kv(s, " spd=", s->set[AU_SET_SPEED]);
  lg_kv(s, " tarea=", s->set[AU_SET_AREA]);
  lg_kv(s, " wait=", s->set[AU_SET_WAIT]);
  lg_kv(s, " unf=", s->set[AU_SET_UNFOCUSED]); lg_c(s, '\n');
  /* 三设置拆开报具体话, 优先级 释放 > 自拍 > 包围 (同开只说
   * 第一件要改的, 改完再上膛会说下一件) */
  if (s->settings[1]) au_disarm(s, h, now, AU_R_RELEASE, 1);
  else if (s->settings[0]) au_disarm(s, h, now, AU_R_SELF, 1);
  else if (s->settings[2]) au_disarm(s, h, now, AU_R_BRACKET, 1);
  else if (s->mode == AU_MODE_AUTO && AU_RD32(AU_20D))
    au_disarm(s, h, now, AU_R_BULB, 1);   /* v13: 只自动; 陷阱不查 */
  else if (s->mode == AU_MODE_AUTO && s->set[AU_SET_MOTION] &&
           !au_lv_arm(s, h, now))
    /* 画面拿不到 (探针同卡/别的消费者/槽非原厂): 解除+HUD
     * 「取景画面不可用」, 不许假装上膛等永远不来的帧. rc 在日志. */
    au_disarm(s, h, now, AU_R_LV, 1);
  else s->validated = 1;
}
static int au_capture_one(AuState *s, const AfHost *h, u32 idx) { (void)idx;
  /* PIXEL pix_capture 最小集, 但 +1 保持 0 (v9 2026-12-18:
   * 原厂 0x101EEDB4 +1=1 覆盖画质成 NEF, =0 按相机设置,
   * 见 remote-v7 README; PIXEL 保持 1 是对的); +C=1 +10=1;
   * 等 cb+空闲清零+ev38,
   * 400x50ms. 返回 1 成 / 0 真拒 (ret 非零/完成事件不对) /
   * -1 等待超时 (曝光可能还在走) / -4 忙 (准入不过: 时序器/
   * 回调槽/写卡占着, v12 起不记失败不退出). ret 码语义未钉
   * (30 既可能是缓冲满也可能是 PIXEL 互锁, trap-auto-B §3),
   * 所以拒拍不按码分忙闲, 按连续时长分 (见 af_auto.h). */
  u32 req[5]; req[0] = req[1] = req[2] = req[3] = req[4] = 0;
  if (!au_admission()) {
    s->dg_adm++;
    lg_kv(s, "t=", AU_NOW()); lg_kv(s, " CAP", idx);
    lg_s(s, " admission=0 slot="); lg_hex(s, AU_RD32(AU_SLOT));
    lg_kv(s, " b1=", AU_RD8(AU_CAPST + 1)); lg_kv(s, " b8=", AU_RD8(AU_CAPST + 8));
    lg_kv(s, " be=", AU_RD8(AU_CAPST + 0xE)); lg_kv(s, " cb=", AU_RD8(AU_CAPB));
    lg_c(s, '\n');
    return -4;                      /* 忙, 不是失败 */
  }
  req[3] = 1; req[4] = 1;   /* req+1=0: 画质按相机设置 */
  s->cb_flag = 0; s->cb_ev = 0; s->cb_r1 = 0;
  u32 t0 = AU_NOW(), dist0 = AU_RD32(AU_DIST);
  u32 ret = AU_RELEASE(req, h->cap_cb);
  u32 dist1 = AU_RD32(AU_DIST); (void)t0; (void)dist0; (void)dist1;
  lg_kv(s, "t=", t0); lg_kv(s, " CAP", idx); lg_kv(s, " ret=", ret);
  lg_kv(s, " dist_pre=", dist0); lg_kv(s, " dist_ret=", dist1);
  lg_s(s, " ready="); lg_hex(s, AU_RD32(AU_READY)); lg_c(s, '\n');
  if (ret) return 0;                /* 30=条件不成立/PIXEL 互锁等, 原码在日志 */
  for (u32 i = 0; i < AU_CAP_WAIT_POLLS; i++) {
    if (s->cb_flag && !AU_RD8(AU_CAPST + 1) && !AU_RD8(AU_CAPST + 8) &&
        !AU_RD8(AU_CAPST + 0xE)) {
      if (s->cb_ev != 0x04100038u) {
        /* 回调来了且已回闲, 事件不对 = 原厂报了别的结局:
         * 真拒, 不是超时 (旧版 break 落进 CAPTIMEOUT 直接解除) */
        lg_kv(s, "t=", AU_NOW()); lg_kv(s, " CAPERR", idx);
        lg_s(s, " ev="); lg_hex(s, s->cb_ev);
        lg_kv(s, " r1=", s->cb_r1); lg_c(s, '\n');
        return 0;
      }
      lg_kv(s, "t=", AU_NOW()); lg_kv(s, " CAPDONE", idx);
      lg_s(s, " ev="); lg_hex(s, s->cb_ev);
      lg_kv(s, " r1=", s->cb_r1);
      lg_kv(s, " dist_post=", AU_RD32(AU_DIST));
      lg_kv(s, " mq=", AU_RD8(AU_MSG + 0x4D));
      lg_kv(s, " dur=", AU_NOW() - t0); lg_c(s, '\n');
      return 1;
    }
    AU_DELAY(50);
  }
  lg_kv(s, "t=", AU_NOW()); lg_kv(s, " CAPTIMEOUT", idx);
  lg_kv(s, " flag=", s->cb_flag); lg_s(s, " ev="); lg_hex(s, s->cb_ev);
  lg_kv(s, " b1=", AU_RD8(AU_CAPST + 1)); lg_kv(s, " b8=", AU_RD8(AU_CAPST + 8));
  lg_kv(s, " be=", AU_RD8(AU_CAPST + 0xE)); lg_c(s, '\n');
  return -1;
}
#define KS_RD8(a) AU_RD8(a)
#define KS_RD32(a) AU_RD32(a)
#define KS_NOW() AU_NOW()
#define KS_DELAY(ms) AU_DELAY(ms)
#define KS_CTX_OK() (au_gui() == 1 && AU_RD8(AU_CTX) == 0)
#include "../common/key_sim.c.inc"

static void au_log_key(AuState *s, Ks *k, const char *stage, u32 idx) {
  (void)s; (void)k; (void)idx; /* 包内无日志 */
  /* 分阶段记 (缓冲 890B, 一行全记三张就溢): PRE 记 id/抑制,
   * FOCUS 记对焦, FRAME 记忙窗口与变化表 */
  lg_kv(s, "t=", AU_NOW()); lg_s(s, " KEY"); lg_s(s, stage);
  if (stage[0] == 'P') {
    lg_s(s, " ids="); lg_hex(s, k->half_id);
    lg_c(s, ','); lg_hex(s, k->full_id);
    lg_s(s, " pre="); lg_hex(s, k->pre_msg);
    lg_s(s, " inh="); lg_hex(s, k->inhibit);
    lg_s(s, " ready="); lg_hex(s, k->ready_pre);
  } else if (stage[0] == 'F' && stage[1] == 'O') {
    lg_kv(s, " work=", k->work_ms); lg_kv(s, " foc=", k->focus_ms);
    lg_kv(s, " out=", k->focus_outcome);
    lg_s(s, " msg="); lg_hex(s, k->msg_focus);
    lg_s(s, " ready="); lg_hex(s, k->ready_focus);
  } else {
    lg_kv(s, " i=", idx); lg_s(s, " pressed");
    lg_kv(s, " hold=", AU_FULL_HOLD_MS);
    lg_kv(s, " gap=", k->idle_ms);   /* 借 idle_ms 存本张周期 (v13 无回闲) */
    lg_s(s, " tv="); lg_i(s, (i32)k->busy_ms);
    /* 借 busy_ms 存全按时 Tv24 (0=1s, -24=2s, 168 约 1/128):
     * gap = 曝光估算+700, 两数对不上就是估算错了 */
  }
  lg_c(s, '\n');
}
/* v13 曝光上界: REMOTE v9 rm_exp_ceil_ms 同账 (>=1s 向上取整
 * 到 2 的幂秒, 30s 档盖 32s, 钳 1024s), 另补 1/4-1s 一段 --
 * REMOTE 只估 >=1s, 0.8s 快门 700ms 周期下一按可能撞在曝光
 * 里被吞; 自动一组多张更常撞, 故 Tv24<=48 都估 (1/4 以下
 * 700ms 下限够). 边界如实: A/P 档当前快门值是否等于实曝是
 * 推断; 长曝光降噪黑帧不在估算内, 开降噪时后一张仍可能被
 * 相机吞掉 (无完成信号, 数照片才看得见). */
static u32 au_exp_ceil_ms(i32 tv) {
  if (tv > 48) return 0;
  if (tv > 24) return 500u;
  if (tv > 0) return 1000u;
  u32 stops = (u32)(-tv + 23) / 24u;
  if (stops > 10) stops = 10;
  return 1000u << stops;
}
/* 等到时刻 (曝光/持有期): 不查 gui (黑屏形态零样本), 只认
 * 用户物理键接管. 返回 1 = 接管 (键已按共用层规则清).
 * 轮询上限防时钟冻住. */
static int au_wait_until(Ks *k, u32 until, u32 step) {
  u32 polls = 0;
  while ((i32)(AU_NOW() - until) < 0) {
    if (ks_takeover(k)) return 1;
    if (++polls > 40000u) break;
    AU_DELAY(step);
  }
  return ks_takeover(k);
}
/* 一张模拟全按 (v13, 替代 ks_frame 的忙判据): 固定持有
 * 200ms 松全按 (半按整组按住, 松全按不结束普通曝光), 再等
 * 满本张周期 (曝光估算+700ms, 从全按起算) 才返回 -- 下一张
 * 与组后冷却都不撞曝光. 无接受/完成信号: 返回 1 只代表
 * 已全按, 合焦优先真拒拍与拍成日志/界面分不清, 只能数
 * 照片. 返回 -2 = 接管 (全按已发出, 张数照计, 键已清). */
static int au_full_press(Ks *k, u32 *gap_out) {
  i32 tv = (i32)AU_RD32(AU_TV);
  u32 gap = au_exp_ceil_ms(tv) + AU_CYCLE_MS;
  *gap_out = gap; k->idle_ms = gap; k->busy_ms = (u32)tv;
  u32 t0 = AU_NOW();
  KS_EDGE(k->full_id, 1); k->full_owned = 1;
  if (au_wait_until(k, t0 + AU_FULL_HOLD_MS, 10)) return -2;
  k->full_owned = 0; KS_EDGE(k->full_id, 0);
  if (au_wait_until(k, t0 + gap, 50)) return -2;
  return 1;
}
/* 自动一组 (v11 模拟按键, v13 无忙判据). 返回 1 已全按满组
 * (或查看画面停组, 已按的算) / 0 真信号故障 (id/看门狗/直接
 * 请求拒) / -1 直接请求曝光超时 /
 * -2 本轮不拍 (未合焦不拍摄/查看画面, 冷却 1s 不记失败) /
 * -3 已解除 (门/接管/菜单/视频) / -4 忙 (准入/持有残留,
 * 不记失败). 张数写 shot_out, 解除前拍到的也算账; 拍到过
 * 一张的组在 worker 一律算成 (后半组撞忙/查看不罚整轮).
 * 陷阱不走这里. gap_out = 末张模拟周期 (直接请求 0), worker
 * 拿它与触发间隔取大. */
static int au_auto_group(AuState *s, const AfHost *h, u32 *shot_out,
                         u32 *gap_out) {
  (void)ks_frame;                   /* 共用层忙判据 v13 不用 (定罪见头) */
  u32 shot = 0; *shot_out = 0; *gap_out = 0;
  /* 单张/自拍/包围每组前复查 (上膛后拨转盘旧版发现不了;
   * 按键版连拍档张数失控/自拍错位, 必须查). 具体话同上膛. */
  s->settings[0] = AU_GET(7); s->settings[1] = AU_GET(0x208);
  s->settings[2] = AU_GET(0x56B);
  u32 now = AU_NOW();
  if (s->settings[1]) { au_disarm(s, h, now, AU_R_RELEASE, 1); return -3; }
  if (s->settings[0]) { au_disarm(s, h, now, AU_R_SELF, 1); return -3; }
  if (s->settings[2]) { au_disarm(s, h, now, AU_R_BRACKET, 1); return -3; }
  if (AU_RD32(AU_20D)) { au_disarm(s, h, now, AU_R_BULB, 1); return -3; }
  if (AU_RD8(AU_CTX)) { au_disarm(s, h, now, AU_R_VIDEO, 1); return -3; }
  u32 gui = au_gui();
  if (gui == 0) { au_disarm(s, h, now, AU_R_MENU, 0); return -3; }
  if (gui != 1) { lg_kv(s, "t=", now); lg_s(s, " SKIP review\n");
                  return -2; }      /* 查看画面: 半按语义是回取景, 不按 */
  if (!au_admission()) { s->dg_adm++;
    lg_kv(s, "t=", now); lg_s(s, " BUSY admission\n");
    return -4; }                    /* 忙不记失败 */
  Ks k; ks_prepare(&k);
  au_log_key(s, &k, "PRE", 0);
  if (!ks_gate_ok(&k)) {
    if (ks_physical()) { au_disarm(s, h, now, AU_R_SHUTTER, 1); return -3; }
    if (AU_RD32(KS_SW + 0x14) || AU_RD32(KS_SW + 0x18)) {
      lg_kv(s, "t=", AU_NOW()); lg_s(s, " BUSY held\n");
      return -4; }                  /* 持有残留 (遥控正按/上一轮没清): 忙 */
    lg_kv(s, "t=", AU_NOW()); lg_s(s, " FAULT ids\n");
    return 0;                       /* 开关 id 不对: 真故障, 进拒拍账 */
  }
  ks_half(&k);
  int fr = ks_wait_focus(&k, AU_FOCUS_WAIT_MS);
  au_log_key(s, &k, "FOCUS", 0);
  if (fr < 0) {                     /* 键已清 */
    if (fr == KS_TAKEOVER) { au_disarm(s, h, AU_NOW(), AU_R_SHUTTER, 1); return -3; }
    if (fr == KS_CTX) {
      s->key_held = 1;              /* 键已由共用层松干净 */
      if (AU_RD8(AU_CTX)) { au_disarm(s, h, AU_NOW(), AU_R_VIDEO, 1);
                            return -3; }
      if (au_gui() == 0) { au_disarm(s, h, AU_NOW(), AU_R_MENU, 0);
                           return -3; }
      lg_kv(s, "t=", AU_NOW()); lg_s(s, " SKIP review\n");
      return -2;                    /* 查看画面冒出来: 跳过本组,
                                       旧版误判菜单直接解除 (v12) */
    }
    s->key_held = 1;
    lg_kv(s, "t=", AU_NOW()); lg_s(s, " FAULT watchdog\n");
    return 0;                       /* 看门狗 */
  }
  if (fr == KS_NO && !s->set[AU_SET_UNFOCUSED]) {
    s->dg_skip++; ks_release(&k); s->key_held = 1;
    /* 对焦不成功绝不全按的实证行: 有 SKIP 无 KEYFRAME = 没拍 */
    lg_kv(s, "t=", AU_NOW()); lg_s(s, " SKIP unfocused");
    lg_kv(s, " foc=", k.focus_ms); lg_c(s, '\n');
    return -2;                      /* 不拍摄: 松键放弃, 1s 后重看 */
  }
  if (fr == KS_NO) {
    /* 仍然拍摄: 松半按退直接请求整组 (合焦优先拒不了直接请求,
     * 字面承诺保住; 陷阱的现成路径, 零新拍摄代码) */
    ks_release(&k); s->key_held = 1;
    lg_kv(s, "t=", AU_NOW()); lg_s(s, " KEYFIRE direct\n");
    int rc = 1;
    for (u32 i = 0; i < s->frames; i++) {
      if (i) AU_DELAY(AU_FRAME_GAP_MS);
      rc = au_capture_one(s, h, i);
      if (rc != 1) break;
      shot++; au_flush_maybe(s);    /* 已回闲, 近满才落盘 */
    }
    *shot_out = shot; return rc;
  }
  for (u32 i = 0; i < s->frames; i++) {
    if (i) {
      /* 上一张周期已在 au_full_press 里等满 (半按整组按住:
       * AF-C 持续跟, AF-S 锁第一张); 这里只复查人/界面/B 门,
       * 不查忙字节 (按键路径它不动, 查了必误判) */
      if (ks_takeover(&k)) {
        *shot_out = shot;
        au_disarm(s, h, AU_NOW(), AU_R_SHUTTER, 1); return -3;
      }
      if (AU_RD32(AU_20D)) {
        *shot_out = shot; ks_release(&k); s->key_held = 1;
        au_disarm(s, h, AU_NOW(), AU_R_BULB, 1); return -3;
      }
      if (AU_RD8(AU_CTX) || au_gui() == 0) {
        *shot_out = shot; ks_release(&k); s->key_held = 1;
        au_disarm(s, h, AU_NOW(),
                  AU_RD8(AU_CTX) ? AU_R_VIDEO : AU_R_MENU,
                  AU_RD8(AU_CTX) ? 1 : 0);
        return -3;
      }
      if (au_gui() != 1) break;     /* 查看画面: 停组, 已按的算成 */
    }
    int rc = au_full_press(&k, gap_out);
    shot++;                         /* 已全按即计 (无完成确认) */
    au_log_key(s, &k, "FRAME", i);
    if (rc >= 0) au_flush_maybe(s); /* 本张周期已等满才许组中落盘 */
    if (rc < 0) {                   /* 接管: 键已清, 本轮作废解除 */
      *shot_out = shot;
      au_disarm(s, h, AU_NOW(), AU_R_SHUTTER, 1); return -3;
    }
  }
  *shot_out = shot;
  ks_release(&k); s->key_held = 1;
  return 1;
}
void au_worker(AuState *s, const AfHost *h, u32 now) {
  au_lv_release_pending(s, h);   /* 上一轮 release 先清 (撞锁下拍再来) */
  if (s->validate_pending && !s->lv_rel) {
    s->validate_pending = 0;
    if (s->phase == AU_PH_SETTLE) au_validate(s, h, now);
  }
  if (s->capture_pending) {
    s->capture_pending = 0;
    au_flush(s);                    /* TRIG/mqhist 开拍前先落盘 (相机
                                       还闲着; REMOTE 也是先 drain 再拍):
                                       组中缓冲从空起, 崩了也留得下触发账 */
    int rc = 1; u32 shot = 0, gap = 0;
    if (s->mode == AU_MODE_AUTO)    /* v11: 自动按键, 陷阱直接 (下) */
      rc = au_auto_group(s, h, &shot, &gap);
    else for (u32 i = 0; i < s->frames; i++) {
      if (i) AU_DELAY(AU_FRAME_GAP_MS);
      rc = au_capture_one(s, h, i);
      if (rc != 1) break;           /* 拒/超时整组停, 不重试轰炸 */
      shot++; au_flush_maybe(s);
    }
    s->total += shot;
    u32 t = AU_NOW();
    /* Z7II: 无总上限. 陷阱冷却 1s+失焦 150ms; 自动等设置时长,
     * 条件一直满足到期再拍 (不要求主体离开) */
    u32 normal = s->mode == AU_MODE_TRAP ? AU_COOLDOWN_MS
                                         : AU_WAITS[s->set[AU_SET_WAIT]];
    /* v13 组间隔取大: 模拟末张周期已在 worker 等满, 冷却只补
     * 触发间隔超出的部分 -- 从末张全按起算 = max(触发间隔,
     * 700ms/曝光估算周期). 0s 间隔长曝光也不会撞曝光; 直接
     * 请求/陷阱 gap=0, 间隔仍从拍完算, 一字不变. */
    if (gap) normal = normal > gap ? normal - gap : 0;
    if (rc == -3) {                 /* 已解除 (门/接管), 张数已算 */
    } else if (rc == -2) {          /* 未合焦不拍摄/查看: 不记失败 */
      s->phase = AU_PH_COOL; s->phase_ms = t;
      s->cool_ms = AU_REFOCUS_GAP_MS;
    } else if (rc == -1) { s->bursts++;
      /* 曝光等不回闲 (v12 不再直接解除): 绝不重发, 进恢复
       * 阶段只等相机回闲再按正常间隔继续 (长曝光/降噪/慢卡
       * 都走这条; 实在超 AU_RECOVER_MAX_MS 才解除并明说).
       * 曝光确实开始了, 拒拍账清掉. */
      s->fails = 0; s->told = 0; s->need_loss = 1;
      s->phase = AU_PH_RECOVER; s->phase_ms = t; s->cool_ms = normal;
      lg_kv(s, "t=", t); lg_s(s, " RECOVER\n");
      au_hud(h, AU_H_WAITEXP);
    } else if (shot) { s->bursts++;
      s->fails = 0; s->told = 0;    /* 拍到过就算成: 后半组撞忙/
                                       查看/拒不罚整轮 */
      s->phase = AU_PH_COOL; s->phase_ms = t; s->need_loss = 1;
      s->cool_ms = normal;
    } else if (rc == -4) {
      /* 忙 (准入/持有残留): 跳过这组, 1s 后 tick 准入门会
       * 一直等到空闲; 不记失败, 永远不因忙退出 */
      s->phase = AU_PH_COOL; s->phase_ms = t;
      s->cool_ms = AU_COOLDOWN_MS; s->need_loss = 0;
      if (!s->told) { s->told = 1; au_hud(h, AU_H_BUSY); }
    } else { s->bursts++;
      /* 真信号拒 (直接请求 ret 非零/完成事件不对/id 不对/
       * 看门狗; 模拟全按无信号永不到这): 5s 一
       * 重试, 连续拒满 60s 才解除 -- 缓冲腾槽/写卡在这窗口
       * 里必然缓过来, 卡满/互锁/注入不通才耗得满. 陷阱不清
       * need_loss 旧账: 主体还在焦平面就该重试, 不等它离开. */
      if (!s->fails || (i32)(t - s->fail_last) > (i32)AU_REFUSE_STREAK_MS) {
        s->fails = 0; s->fail_since = t;
      }
      s->fails++; s->fail_last = t;
      if (s->fails >= AU_FAIL_MAX &&
          (i32)(t - s->fail_since) >= (i32)AU_REFUSE_MAX_MS)
        au_disarm(s, h, t, AU_R_REFUSED, 1);
      else { s->phase = AU_PH_COOL; s->phase_ms = t;
             s->cool_ms = AU_REFUSE_GAP_MS; s->need_loss = 0;
             if (!s->told) { s->told = 1; au_hud(h, AU_H_RETRY); } }
    }
    /* 每组一行结局 (v14, 定罪「拍着拍着退出」的主账): rc 1 成/
     * 0 真拒/-1 曝光等不回闲/-2 跳组 (未合焦/查看)/-3 已解除
     * (原因看上面 DISARM)/-4 忙. fails 是拒拍串 (满 60 秒且
     * >=3 才解除), cool 是接下来等多久, phase 0=已解除 */
    lg_kv(s, "t=", t); lg_s(s, " GROUP rc="); lg_i(s, rc);
    lg_kv(s, " shot=", shot); lg_kv(s, " total=", s->total);
    lg_kv(s, " bursts=", s->bursts); lg_kv(s, " fails=", s->fails);
    lg_kv(s, " cool=", s->cool_ms); lg_kv(s, " phase=", s->phase);
    lg_kv(s, " gap=", gap); lg_c(s, '\n');
  }
  au_lv_release_pending(s, h);   /* 拍摄中解除的也在本轮卸钩 */
  au_flush(s);
}
