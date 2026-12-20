/* AF.PATCH 内自动快门模块 (2026-12-18 由独立 AUTO 包合并,
 * 用户决定): 陷阱对焦 (字库补「阱」后菜单名恢复) + 主体
 * 自动拍摄. 与 AF 共用定时器链/worker/HUD token, 仲裁见
 * af_features.c 调度器; 零 EDITS 零钩子, 只轮询
 * 原厂只读状态 + worker 调 PIXEL 真机证实的原厂释放 API.
 * 证据/边界见 ../../trap-auto-{A-z7ii,B-z6,C-integration}.md.
 * 配置对齐 Z7II (2026-12-18 用户决定, A 报告 §1/§2/§5):
 * 陷阱 张数 1-20/失焦 150ms (v10 起启动方式删, 见下); 自动 主体 1-5/运动/
 * 运动速度/目标区域/连拍张数/触发间隔/未合焦时. 运动=画面
 * 差分 (2026-12-18 改, af_motion.c.inc): 灰度帧经固件 lv_*
 * 宿主取得 (识别灰度面, 拷贝路径已在该模式真机运行, 未仪器
 * 化逐项验收); 地址未注入时运动 fail-closed, 见该文件适配层.
 * v11 (2026-12-18) 自动拍摄改模拟按键: 开关边沿处理
 * 0x10060A38 早已定位 (旧注「按键回调未定位」过期, 见
 * ../../key-sim-research.md), 半按让原厂自己对焦, 合焦认
 * 半按后新出现的结果 2; 「不拍摄」500ms 没对上松键放弃,
 * 「仍然拍摄」超时退直接请求保字面承诺. 陷阱保持直接请求.
 * 陷阱 2026-12-18 用户新决定只认 MF (Z7II 不查模式, AF 半按
 * 合焦也拍; Z6 这边 AF 下 mq 是原厂对焦结果, 陷阱语义会变成
 * 「一合焦就拍」, 故上膛/中途切 AF 都解除并提示改手动).
 * v10 (2026-12-18 用户决定): 陷阱启动对齐自动 -- 菜单开关
 * 上膛后持续检测, 不再按住快门半按/AF-ON; 半按与 AF-ON
 * 都改成取消上膛 (与自动同一道门), 菜单启动方式行删掉,
 * AF.CFG byte6 退役留位 (旧值一律无义, 不用删配置).
 * 未真机 (2026-12-18; 眼框面积修复同日, 也未真机).
 * v12 (2026-12-18, 用户现象「拍几组后自己退出模式」): 退出
 * 路径全审后只留真退出 -- 相机忙/准入不记失败不退出, 拒拍
 * 看连续时长不看三下快锤, 曝光超时进恢复等待不直接解除,
 * 对焦配置瞬变须连续确认, 30 分钟武装上限删 (Z7II 本来无;
 * 触发间隔 5 分钟时它就是「拍几组自己退出」, 安全收益只有
 * 防忘关, 待机/电池原厂管, 半按/菜单随时能取消). 每个解除
 * 原因一句自己的 HUD, 「失败/已解除」笼统文案退役.
 * v13 (2026-12-18, REMOTE v8 真机定罪同修): 模拟按键路径上
 * 直接释放接口那三字节根本不动 (REMOTE 每发轮询 500ms 零变化,
 * 照片真拍了却报拒拍), 故自动拍摄全按固定持有+按快门值估
 * 间隔, 张数按已全按计, 无完成确认; 忙判据不再判成败/张数/
 * 拒拍. 拒拍账只剩真信号: 直接请求 (陷阱/未合焦仍拍) 的
 * 返回码/完成事件、开关 id 不对、对焦等待看门狗. B/Time
 * 自动拍摄明拒. 陷阱直接路径一字不动.
 * v14 (2026-12-18 用户明确要求加回日志, 推翻 v8 摘日志):
 * Z6/AF.LOG 只记自动快门 (陷阱/自动), 跟踪线不记. RAM 双
 * 缓冲照旧, worker 安全时机落盘, 总量封顶; 拍摄逻辑一字
 * 不动, 只加 BOOT/SKIP/BUSY/FAULT/CFG/GROUP 行与落盘.
 * v15 (2026-12-18 用户纠正 v10 的误解): 半按只是取消, 不
 * 等于其余启动方式全删. 原四档 (0 快门按钮半按 / 1 AF-ON
 * 按钮 / 2 任一按钮 / 3 自动持续检测, 旧包字符串实证) 只
 * 去掉含半按启动的 0/2, 恢复可选行两档: 0 自动持续检测
 * (默认, =v10-v14 现行行为) / 1 按住 AF-ON 按钮 (原语义:
 * 按住才检测, 松开停检测, 再按可再拍). 编码故意这样排:
 * v10-v14 卡上 byte6=0 仍是持续; 没被 v10+ 写过的旧卡
 * 0 半按->持续, 1 AF-ON 原样, 2 任一/3 持续越界退默认
 * 持续 -- 旧值无一能让半按启动, 也不用删配置. 半按在陷阱
 * 任何阶段只取消 (拍摄中 tick 采样锁存, 组拍完取消, 不打断
 * 曝光); 全按同样取消 (原厂照拍); AF-ON 只在 AF-ON 档是
 * 开始, 持续档/自动拍摄里仍是取消. 按键解除提示按模式说
 * 「陷阱对焦已解除/自动拍摄已解除」, 笼统「手动按键已
 * 解除」退役 (v14 真机日志判读: 两次 r=4 都是真半按位
 * 0x80000000, 不是误报/自己退出, 见 v15 测法说明).
 * v16 (2026-12-18 用户决定): AF-ON 档从「按住检测」改点按
 * 开关 (原话大意: 按住会抖, 肯定是点的; 半按彻底取消).
 * 上膛先不检测; 点一下 (按下边沿) 开始检测, 松开不影响;
 * 再点一下暂停 (仍上膛), 再点恢复; 半按/全按在任何阶段
 * 彻底取消上膛. 长按只算一次 (边沿锁存+去抖锁定期, 见
 * af_auto.c.inc au_afon_edge); 拍摄中点按奇偶锁存, 组后
 * 兑现, 半按优先. 点开重置合焦确认与失焦账: 已合焦确认
 * 100ms 后可拍 (与持续档首次同), 停再开不失焦也能再拍
 * (承 v15 松开再按); 检测中拍完一组不连发 (失焦 150ms
 * 再武装) 不变. 配置编码/映射不动 (1 还是 AF-ON 档).
 *
 * 与 Z7II 的关键差异 (诚实版, v11): 两边都是按键注入先驱动
 * AF 再拍, Z6 注入点上移一层到边沿处理 (持有状态/待办全是
 * 原厂的), 不按 AF-ON (第三开关身份未证; 用户设「AF 启动=
 * 仅 AF-ON」时半按不对焦, 说明里明说保持默认). 边沿注入与
 * 按键路径忙窗口零真机样本, 先测 REMOTE (有卡上阶段日志)
 * 再测本包. 陷阱/仍然拍摄走释放 API 0x101EEDB4 (PIXEL 33
 * 系列真机背书). fail-closed 只认单张+自拍关+包围关, 自动
 * 每组前复查. */
#ifndef AF_AUTO_H
#define AF_AUTO_H
/* 由 af_features.h 在 AfHost 之后包含: u8/u16/u32/AfHost 已定义 */
typedef short i16;
typedef int i32;


#define AU_MODE_OFF 0u
#define AU_MODE_TRAP 1u
#define AU_MODE_AUTO 2u
#define AU_WAKE 0x80000000u     /* tick 返回: 叫醒 worker */
#define AU_DISARM 0x40000000u   /* tick 返回: 胶水清菜单模式字 */
#define AU_TICK_WIDEL 0x100u    /* tick packed: 宽 L 侦测开关原值
                                   (调度器单独传, 不进 eff/prev --
                                   上膛暂停清 eff 不能误杀宽 L) */

/* 设计参数 (未真机; 依据 B 报告 §4, 集中供首测后调) */
#define AU_SETTLE_FREE_MS 500u  /* 上膛: 取景稳定满此久 (退菜单过渡) */
#define AU_VIEW_DEADLINE_MS 8000u /* 拨 ON 后到不了取景就解除 */
#define AU_TRAP_CONFIRM_MS 100u /* mq==0 持续. Z7II 单报告即触发,
                                 * 但它有独立确认位; Z6 mq 无确认位
                                 * 且静止就抖 (失焦 0 脉冲约
                                 * 100-120ms, 40 已真机证伪一直拍).
                                 * 100 约 3 引擎帧, 下限不是富余;
                                 * 动体宽度无样本, mqhist 再调 */
#define AU_TRAP_LOSS_MS 150u    /* 再失焦连续满此久才再武装
                                 * (Z7II FOCUS_REARM_MS, 用户定;
                                 * 单采样门已真机证伪) */
#define AU_COND_STABLE_MS 100u  /* 自动: 条件连续 (Z7II 2 识别帧;
                                 * 轮询版按时钟, 引擎约 28/s) */
#define AU_FOCUS_WAIT_MS 500u   /* 按住半按等合焦 (Z7II 同值, 本来
                                 * 就是真驱动 AF 的数; 暗光拉风箱
                                 * 样本回来再调, 不先发明长等待) */
#define AU_REFOCUS_GAP_MS 1000u /* 未合焦放弃后重新检测间隔 (Z7II) */
#define AU_AFON_LOCKOUT_MS 120u /* v16 点按去抖: 认下的按下边沿后
                                 * 此窗内新边沿算抖动不翻转 (电平
                                 * 照锁存, 按住不松过了窗也不补翻).
                                 * 人手两次真点按 (按-松-再按) 压不
                                 * 进 120ms; 输入报告本身去没去抖
                                 * 无实证, 这道是双保险不是猜延时
                                 * -- 点按当 tick 就生效, 不等窗 */
#define AU_COOLDOWN_MS 1000u    /* 陷阱一组后冷却, 按取景时间
                                 * (Z7II 无; 保留防回放/黑屏瞬态) */
#define AU_FRAME_GAP_MS 300u    /* 直接请求组内张间 (陷阱/仍拍) */
#define AU_FULL_HOLD_MS 200u    /* v13 全按固定持有 (REMOTE v9 同值:
                                 * 边沿异步分发+原厂裁决余量, 人手
                                 * 量级; 推断未真机) */
#define AU_CYCLE_MS 700u        /* v13 全按起算下一张最早 (快门快时;
                                 * REMOTE v9 同值, 保守推断未真机).
                                 * 组内无用户张间隔设置 (菜单触发
                                 * 间隔是组间隔), 故组内只此下限+
                                 * 曝光估算; 组间隔从末张全按起与
                                 * 本周期取大 (见 au_worker) */
/* 武装总时长无上限 (v12 删 30 分钟, 见文件头). 拒拍退出看
 * 时长不看次数: 旧版失败冷却只有 1s, 缓冲/写卡跟不上时三组
 * 约三秒锤完就解除, 正是「拍几组后退出」的头号嫌疑 (准入
 * 空闲字节是时序器完成, 不等于文件落卡, trap-auto-B §3:
 * 缓冲满时空闲照样过、ret 非零). 现在拒拍 5s 一重试, 连续
 * 拒满 60s (且至少 3 次) 才认定卡满/互锁/注入不通这类真
 * 故障解除; 两次拒拍隔 >30s 不算一串 (主体走了又来不攒账).
 * 忙 (准入/空闲字节/持有残留) 永远不进这本账. v13: 模拟
 * 按键无完成/拒拍信号, 永不入账; 账里只剩直接请求真拒、
 * 开关 id 不对、对焦看门狗. */
#define AU_FAIL_MAX 3u
#define AU_REFUSE_GAP_MS 5000u  /* 拒拍后重试间隔 (给写卡腾槽) */
#define AU_REFUSE_MAX_MS 60000u /* 连续拒拍满此久才解除 */
#define AU_REFUSE_STREAK_MS 30000u /* 两拒隔超此久, 旧账作废 */
#define AU_CFG_CONFIRM_MS 2000u /* 对焦配置不对须连续满此久才解除:
                                 * 模式/区域在 AF 消息里, 拍摄/照片
                                 * 查看回取景时 AF 重启, 消息瞬态零
                                 * 真机样本但 mq 瞬态有前科 (陷阱一直
                                 * 拍根因); 未确认期间暂停触发不解除,
                                 * 换原因重计. 检测开关是属性缓存,
                                 * 本不易瞬变, 同门同待遇少一类状态 */
#define AU_RECOVER_MAX_MS 2100000u /* 曝光超时后等回闲上限 35 分钟:
                                 * 扩展 900 秒+长曝降噪同长也装得下;
                                 * worker 不阻塞, tick 100ms 轮询,
                                 * 半按/菜单照常能取消. 超了才解除
                                 * 并明说曝光太久 */
#define AU_CAP_WAIT_POLLS 400u
#define AU_EFF_LOSS_MS 500u     /* 状态3 观察到丢失超此久清面积锁存 */
#define AU_EYE_AREA_SCALE 25u   /* 眼框估计成脸: 边长比约 1:5 的平方
                                 * (探针复算眼 62 / 脸 304-346px);
                                 * 是估计不是测量, 见 af_auto.c.inc */

/* 设置字节 (胶水状态, AfHost.settings 指过来; 顺序=AF.CFG v2
 * byte6..14=af_pkg.py FIELDS, 三处同账不许单改) */
enum { AU_SET_TRAP_START=0, /* 0 自动持续检测 1 AF-ON 点按开关 (v16) */
       AU_SET_TRAP_FRAMES,  /* 1/2/3/4/5/10/20 索引, 默认 0 */
       AU_SET_SUBJECT,      /* 0 关 1-5 (2.5/5/10/15/20%), 默认 1 */
       AU_SET_MOTION,       /* 0 关 1 任意 2 左 3 右 4 上 5 下 */
       AU_SET_SPEED,        /* 0-4 = 档 1-5 (5/4/3/2/1 秒穿画面) */
       AU_SET_AREA,         /* 0 全 1 中央1/2 2 中央1/3 */
       AU_SET_AUTO_FRAMES,  /* 同陷阱表, 默认 2 (=3 张) */
       AU_SET_WAIT,         /* 0/2/5/10/30s/1m/5m, 默认 2 */
       AU_SET_UNFOCUSED,    /* 0 不拍摄 1 仍然拍摄 */
       AU_SET_N };

enum { AU_PH_IDLE=0, AU_PH_SETTLE, AU_PH_WAIT, AU_PH_COOL,
       AU_PH_CAPTURE, AU_PH_FOCUS,
       AU_PH_RECOVER };  /* 曝光等不回闲: 只等相机回闲再继续,
                            不查对焦配置 (曝光中 AF 消息不可信) */
enum { AU_R_NONE=0, AU_R_USER, AU_R_MENU, AU_R_VIDEO, AU_R_SHUTTER,
       AU_R_TIMEOUT, /* 5 旧 30 分钟上限, v12 不再产生, 占位 */ AU_R_SETTINGS, AU_R_FOCUSCFG, AU_R_REFUSED,
       AU_R_CAPTIMEOUT, AU_R_TOTAL, AU_R_NOVIEW, AU_R_LV, /* 12 画面宿主不可用 */
       /* 6/7 是旧笼统码, 保留占位不再产生 (旧日志 r= 还能对上);
        * 13 起是 2026-12-18 用户要的具体原因, 一码一 HUD 文案 */
       AU_R_TRAP_MF=13,  /* 陷阱不是 MF */
       AU_R_RELEASE=14,  /* 释放模式不是单张 */
       AU_R_SELF=15,     /* 自拍开着 */
       AU_R_BRACKET=16,  /* 包围曝光开着 */
       AU_R_NOCOND=17,   /* 自动: 主体与运动都关 */
       AU_R_NEED_AF=18,  /* 自动主体开着却是 MF */
       AU_R_AREA=19,     /* 自动主体开着却不是自动区域 */
       AU_R_DETECT=20, /* 自动主体开着却关了原厂检测 */
       AU_R_BULB=21, /* 自动: B/Time (固定持有冒充不了, 明拒) */
       AU_R_WIDEL=22 }; /* 自动主体在宽 L 但宽 L 侦测开关关 */

#define AU_LOG_VERSION 24u  /* = af_pkg.py CONFIG version, 构建断言 */
#define AU_LOG_MAX 131072u  /* AF.LOG 总上限 (旧 AUTO.LOG 同值): 满了
                               写一行 LOG TRUNCATED 后本机停记, 不删
                               旧的、不无限追加; 要新日志先删卡上旧文件 */
#define AU_LOG_FLUSH_AT 640u /* 组中缓冲到此数才在帧间安全点落盘
                                (20 张组不溢出丢解除原因; 3 张组
                                只组前/组后各一次) */
#define AU_CFG_LOG_MAX 16u  /* 每轮上膛配置门变化最多记这么多行,
                               AF 重启抖动不许刷爆缓冲 */
#define AU_LOG_BUF 878u   /* 1024->896 让差分格; ->890 让 lv 账; ->878 让宽 L 目标区快照+新鲜度 24B */
typedef struct {
  /* 前三字汇编回调桩按固定偏移写 (af_pkg.py af_cap_cb) */
  volatile u32 cb_flag, cb_ev, cb_r1;
  u8 phase, mode, frames, need_loss, validated, key_held;
  u8 validate_pending, capture_pending, disarm_reason, hud_pending;
  u8 last_mq, mq_valid, absent_run, hist_n;
  u8 set[AU_SET_N];             /* 上膛快照 (菜单改设置先解除) */
  u8 eff_lost;                  /* 已观察到状态3 丢失 (eff_lost_ms 有效) */
  u8 cur_slot;                  /* 最近最大框在第几槽 (日志看谁在过门) */
  u8 trap_active;               /* 陷阱检测中 (持续恒1; AF-ON 档点开才1) */
  u32 arm_ms, phase_ms, free_since, signal_since, absent_since;
  u32 cool_ms;                  /* 本轮冷却时长 (陷阱 1s/自动触发间隔) */
  /* 差分重心历史 (384x256 系 1/16 像素定点, 每有效帧一点) */
  u32 hist_t[16]; i16 hist_x[16], hist_y[16];
  u32 total, bursts, fails, log_dropped, ticks;
  u32 settings[6];              /* 自拍/释放/包围/静音/查看/检测 */
  /* 主体有效面积锁存 + 本轮门诊断 (2026-12-18 眼框根因修复;
   * 上膛清零, 解除时自动模式落一行 GATE, 不每秒刷日志) */
  u32 eff_latch;                /* 状态3 连续期间有效面积最大值 */
  i32 eff_id;                   /* 锁存对应的 L 条目0 id (0=未知) */
  u32 eff_lost_ms;              /* 状态3 丢失被观察到的时刻 */
  u32 cur_box, cur_eff;         /* 最近一次条件判定: 原始框/有效面积 */
  u32 dg_maxbox, dg_maxeff;     /* 本轮原始/有效面积最大值 */
  u32 dg_cond, dg_focus, dg_skip; /* 条件成立 tick / 进 FOCUS / 未合焦放弃 */
  u32 dg_gate[4];               /* 拦截 tick: [0]无主体无框 [1]区域
                                   [2]面积 [3]运动 (日志 g1..g4) */
  u32 dg_adm;                   /* 准入拒绝 (tick 丢轮 + worker 首查) */
  /* 触发快照 (tick 挂, worker 拍+落日志) */
  u32 trig_ms, trig_dist, trig_input;
  u8 trig_mq, trig_result, trig_istate, trig_area, trig_fmode;
  u8 trig_type, trig_count, trig_chan;
  i32 trig_cx, trig_cy, trig_box[4];
  /* mq 变化环 (最近 32 次; 触发/解除时整段落卡) */
  u32 mq_t[32]; u8 mq_v[32]; u8 mq_n, mq_head;
  /* 画面差分 (af_motion.c.inc): 上一帧 24x16 格均值 + 判定账 */
  u8 mo_valid, mo_ok; u16 mo_changed;
  u32 mo_seq, mo_ms, mo_global, mo_frames, mo_dt;
  i32 mo_dx, mo_dy;
  u8 mo_grid[24 * 16];
  u32 lv_buf, lv_gen;   /* 双缓冲 malloc 一次不释放; 尺寸代 */
  u8 lv_on, lv_rel;             /* 已 acquire / 待 worker release */
  u8 cancel_key; u8 afon;       /* 拍摄中锁存的取消键 0无1半按2全按3AF-ON,
                                   组后 tick 兑现; afon=v16 点按位
                                   (DOWN/PENDING/SEEN, 见 c.inc; 占旧 pad) */
  /* v12 退出纪律: 配置瞬变确认 + 拒拍串 (忙不入账) + 提示去重 */
  u32 cfg_since, fail_since, fail_last;
  u8 cfg_reason;                /* 正在确认的配置原因码 (0=无) */
  u8 told;                      /* 本串忙/拒已提示过 (拍成清) */
  /* v14 日志: boot 时刻 (首个 tick) / 已记 BOOT / 满了停记 /
   * 本轮配置门行数. BOOT 懒到首次上膛才写 RAM: 全关机型不因
   * 一行日志把定时器链吊着, 跟踪单独跑也不碰 AF.LOG */
  u32 boot_ms;
  u8 boot_seen, boot_logged, log_stop, cfg_log_n;
  u32 afon_edge_ms;             /* v16 上次认下的 AF-ON 按下边沿 (去抖) */
  /* v18 宽 L 目标区快照 (每 tick 判条件前刷, 见 af_auto.c.inc
   * au_area_snapshot): 384x256 系 XYXY (右/下不含); wide=当前
   * 区域 4, valid=L 框读到且合格. 宽 L 下菜单目标区域不生效,
   * 框无效一律不触发. dg_roi_bad=宽 L 下快照失败 tick 数. */
  i16 tarea_box[4];
  u8 tarea_wide, tarea_valid, eng_seen, wide_on;
  u32 dg_roi_bad;
  u32 eng_cnt, eng_ms;          /* 引擎帧计数 S+0x3C 与上次变化时刻
                                   (宽 L 主体新鲜度门, 见 au_box) */
  u8 log_cur; u32 log_len[2];
  char log[2][AU_LOG_BUF];
} AuState;
/* 大小由 af_features.h 的 AF_C_STATE_BYTES 总账断言 (adr.w imm12) */

/* 固件宿主 lv_* 结构/适配层见 af_motion.c.inc. */

void au_init(AuState *s, const AfHost *h);
/* packed = mode (设置经 AfHost.settings). 返回 [AU_WAKE|][AU_DISARM|]间隔ms */
u32 au_tick(AuState *s, const AfHost *h, u32 now, u32 packed);
void au_worker(AuState *s, const AfHost *h, u32 now);
#endif
