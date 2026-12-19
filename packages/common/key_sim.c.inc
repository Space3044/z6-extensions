/* 共用模拟按键层 (2026-12-18): AF 自动拍摄 + REMOTE 遥控快门
 * 共用一份, 各包编译进去 (key-sim-audit.md §5: 不做运行时共用,
 * 不各抄一份). 机制与边界见 ../key-sim-research.md:
 *
 * 注入点 = 原厂开关边沿处理 0x10060A38(id, state) (Thumb
 * 0x10060A39), 不是回调本身、不是输入报告. 它维护半按/全按
 * 持有状态和先后待办, 再异步通知原厂事件任务 -- 等于冒充原厂
 * 开关服务报了一次边沿, 下游全是原厂 (对焦/测光/合焦优先/
 * 快门声/照片查看都按原厂语义走). id 是运行时注册返回值
 * (状态对象 0xC18B8AF4 +4 半按 +8 全按 +0xC 第三开关),
 * 必须动态读, 不写死; 第三开关 (疑 AF-ON) 身份未证, 只读来
 * 校验三者互异, 一期不按它.
 *
 * 零真机样本 (2026-12-18 写下时): 边沿注入的拦截侧 PIXEL 真机
 * 证实过, 反过来主动调用没试过. 下游可能查 live 物理位、抑制
 * 字段非零时回调直接返回、AF 启动设成仅 AF-ON 时半按不对焦 --
 * 失效形态大概率是没反应, 不承诺. 状态字节在按键路径上的忙
 * 窗口同样零样本, 所以本层把每阶段状态记进 Ks (变化时刻表,
 * 不是逐 tick 刷), 调用方落日志, 首测一轮定窗口.
 *
 * 纪律:
 * - 只在包的 worker 任务里调 (边沿处理只存状态+发事件信号,
 *   回调在原厂事件任务跑; 定时器/输入/AF 上下文不许).
 * - 只松自己持有的 (owned), 永远先全按后半按 (反了进待办).
 *   重复松开会重复注册松开回调, 不无条件兜底连发.
 * - live 输入字是物理报告, 注入不改它 (研究 §1.1 静态实证),
 *   所以注入期间 live 出现半按/全按/AF-ON 位 = 用户真按了.
 *   接管时不发会打架的松开: 用户正按着的那颗丢 owned (他松手
 *   时原厂边沿自然收尾), 其余自己持有的照松 (只按 AF-ON 时
 *   半按/全按都是我们的, 必须松, 否则粘键).
 * - 每条等待都有时钟上限 + 轮询次数上限 (时钟冻住也退得出来)
 *   + 持有截止看门狗; 负数出口按键已按上面规则清干净, 调用方
 *   不用再补松键 (KS_TIMEOUT 除外: 曝光可能还在走, 全按已松,
 *   半按留给调用方决定, 现行两包都立刻松).
 * - 政策留各包: 门控/张数/冷却/未合焦怎么办/日志码不在这里.
 *   无可写全局, 状态全在调用方的 Ks (栈上即可, worker 阻塞链).
 *
 * 包含方先定义 u8/u32/i32; 可注入 KS_RD8/KS_RD32/KS_NOW/
 * KS_DELAY/KS_EDGE/KS_CTX_OK (host 测试假造内存与时钟),
 * 默认是原厂 C 3.80 实地址. */
#ifndef KS_RD8
#define KS_RD8(a)   (*(const volatile u8 *)(unsigned long)(a))
#define KS_RD32(a)  (*(const volatile u32 *)(unsigned long)(a))
#endif
#ifndef KS_NOW
static u32 ks_now_stock(void) {
  u32 t[2] = {0, 0};
  ((void (*)(u32 *))(unsigned long)0x101F6EB3u)(t);
  return t[1];
}
#define KS_NOW() ks_now_stock()
#endif
#ifndef KS_DELAY
#define KS_DELAY(ms) ((void (*)(u32))(unsigned long)0x10170CCBu)(ms)
#endif
#ifndef KS_EDGE
#define KS_EDGE(id, st) \
  ((void (*)(u32, u32))(unsigned long)0x10060A39u)((id), (st))
#endif
#ifndef KS_CTX_OK
#define KS_CTX_OK() 1     /* 取景且照片; 各包用自己的 gui 判定注入 */
#endif

#define KS_SW     0xC18B8AF4u /* 开关状态对象: +4/+8/+C id, +14/+18 持有 */
#define KS_MSG    0xC1F973ECu /* AF 消息: +44 区域 +45 模式 +4C 结果
                                 +4D mq +7C u32 工作中 */
#define KS_INPUT  0xC1F90DF8u /* live 物理输入字 */
#define KS_CAPST  0xC18B84E0u /* 拍摄空闲字节 +1/+8/+E */
#define KS_CAPB   0xC20AA8E3u
#define KS_SLOT   0xC23766A8u /* 释放回调槽 (只记不当忙判据, 见下) */
#define KS_READY  0xC2376DACu /* ready 字; +0xC 抑制类字段 (非零回调
                                 直接返回, 语义未命名, 首测必记) */
#define KS_IN_HALF 0xA8000000u /* 机身|竖拍|10PIN 半按 */
#define KS_IN_FULL 0x54000000u
#define KS_IN_AFON 0x00300000u

#define KS_POLL_MS 10u
#define KS_BUSY_WAIT_MS 500u  /* 全按后没见忙 = 原厂拒拍 (Z7II 同值;
                                 自拍已被前置门排除) */
#define KS_CAP_WAIT_MS 20000u /* 全按起等回闲 (现行直接请求 400x50ms
                                 同数, 不顺手改) */
#define KS_MF_CONFIRM_MS 100u /* MF mq==0 持续 (单采样已被真机证伪) */
#define KS_CHANGES 12u

enum { KS_OK = 1, KS_NO = 0,          /* 成 / 拒拍或对焦超时 */
       KS_TIMEOUT = -1,               /* 曝光等不回闲, 绝不重发 */
       KS_TAKEOVER = -2,              /* 用户按了物理键 */
       KS_CTX = -3,                   /* 离开取景/切视频 */
       KS_WATCHDOG = -4 };            /* 持有截止/轮询上限 */
enum { KS_F_TIMEOUT = 0, KS_F_FOCUSED = 1, KS_F_MF = 2 };

typedef struct {
  u32 half_id, full_id, third_id;
  u8 half_owned, full_owned, takeover, fmode;
  u32 deadline, t_half;
  /* 首测账: pre / 对焦 / 每张. msg 打包 = 模式|结果<<8|mq<<16|
   * (工作中?1:0)<<24; 状态打包 = b1|b8<<8|be<<16|capb<<24;
   * 变化时刻 bit31 = 当时回调槽非零. work_ms/busy_ms 全 1 = 没见. */
  u32 pre_msg, inhibit, ready_pre;
  u8 pre_result, focus_outcome, ch_n, ch_drop;
  u32 work_ms, focus_ms, msg_focus, ready_focus;
  u32 busy_ms, idle_ms, ready_busy, ready_end, final_st;
  u32 ch_t[KS_CHANGES], ch_st[KS_CHANGES];
} Ks;

static u32 ks_msg(void) {
  return KS_RD8(KS_MSG + 0x45) | (KS_RD8(KS_MSG + 0x4C) << 8) |
         (KS_RD8(KS_MSG + 0x4D) << 16) |
         ((KS_RD32(KS_MSG + 0x7C) ? 1u : 0u) << 24);
}
static u32 ks_state(void) {
  return KS_RD8(KS_CAPST + 1) | (KS_RD8(KS_CAPST + 8) << 8) |
         (KS_RD8(KS_CAPST + 0xE) << 16) | (KS_RD8(KS_CAPB) << 24);
}
static int ks_busy(u32 st) { return (st & 0xFFFFFFu) != 0; }
static int ks_idle(void) { return !ks_busy(ks_state()); }
static u32 ks_physical(void) {
  return KS_RD32(KS_INPUT) & (KS_IN_HALF | KS_IN_FULL | KS_IN_AFON);
}

static void ks_prepare(Ks *k) {
  u8 *p = (u8 *)k;
  for (u32 i = 0; i < sizeof(*k); i++) p[i] = 0;
  k->half_id = KS_RD32(KS_SW + 4);
  k->full_id = KS_RD32(KS_SW + 8);
  k->third_id = KS_RD32(KS_SW + 0xC);
  k->fmode = KS_RD8(KS_MSG + 0x45);
  k->pre_result = KS_RD8(KS_MSG + 0x4C);
  k->pre_msg = ks_msg();
  k->inhibit = KS_RD32(KS_READY + 0xC);
  k->ready_pre = KS_RD32(KS_READY);
  k->work_ms = k->busy_ms = 0xFFFFFFFFu;
}
/* 按键前置门 (取景/释放模式/准入等政策门在各包, 这里只管键):
 * id 三个都非零且互异, 物理键全松, 持有状态全 0 (防和物理/
 * 上一轮残留叠; 万一真粘键, 关机重开必清, 状态全在 RAM). */
static int ks_gate_ok(Ks *k) {
  return k->half_id && k->full_id && k->third_id &&
         k->half_id != k->full_id && k->half_id != k->third_id &&
         k->full_id != k->third_id && !ks_physical() &&
         !KS_RD32(KS_SW + 0x14) && !KS_RD32(KS_SW + 0x18);
}
static void ks_release(Ks *k) {     /* 先全按后半按, 只松 owned */
  if (k->full_owned) { k->full_owned = 0; KS_EDGE(k->full_id, 0); }
  if (k->half_owned) { k->half_owned = 0; KS_EDGE(k->half_id, 0); }
}
/* 用户接管: 返回 1 = 本轮作废 (键已按规则清: 用户按着的那颗
 * 不发松开, 其余 owned 照松). 没人按返回 0. */
static int ks_takeover(Ks *k) {
  u32 in = ks_physical();
  if (!in) return 0;
  if (in & KS_IN_FULL) k->full_owned = 0;
  if (in & KS_IN_HALF) k->half_owned = 0;
  ks_release(k);
  k->takeover = 1;
  return 1;
}
static void ks_half(Ks *k) {
  k->t_half = KS_NOW();
  k->deadline = k->t_half + 10000u;  /* 对焦段持有上限; 每张再续 */
  KS_EDGE(k->half_id, 1);
  k->half_owned = 1;
}

/* 按住半按等合焦. AF: 结果 +0x4C==2 为主 (mq 会滞后/抖, 只记
 * 日志, 研究 §3), 且必须是本轮新出现的 -- 注入前已是 2 的
 * 空闲残留不认, 要先看到工作中非零或结果离开 2 再回来.
 * MF: 半按不驱动任何东西, mq==0 持续 100ms (陷阱同款确认).
 * 不读框颜色/样式行 (AF 包改框色会污染).
 * 返回 KS_OK 合焦 / KS_NO 超时 (半按还按着, 怎么办调用方定) /
 * 负数已清键. */
static int ks_wait_focus(Ks *k, u32 timeout_ms) {
  u32 t0 = KS_NOW(), polls = 0, mq_since = 0;
  int saw_work = 0, left2 = 0, mq_run = 0;
  for (;;) {
    if (ks_takeover(k)) return KS_TAKEOVER;   /* 接管优先于合焦/超时 */
    u32 now = KS_NOW(), el = now - t0;
    if (KS_RD32(KS_MSG + 0x7C)) {
      if (!saw_work) k->work_ms = el;
      saw_work = 1;
    }
    u8 result = KS_RD8(KS_MSG + 0x4C), mq = KS_RD8(KS_MSG + 0x4D);
    if (result != 2) left2 = 1;
    int focused;
    if (k->fmode == 0) {
      if (mq) mq_run = 0;
      else if (!mq_run) { mq_run = 1; mq_since = now; }
      focused = mq_run && (i32)(now - mq_since) >= (i32)KS_MF_CONFIRM_MS;
    } else
      focused = result == 2 && (saw_work || left2 || k->pre_result != 2);
    if (focused || el >= timeout_ms) {
      k->focus_ms = el; k->msg_focus = ks_msg();
      k->ready_focus = KS_RD32(KS_READY);
      k->focus_outcome = focused ? KS_F_FOCUSED : KS_F_TIMEOUT;
      return focused ? KS_OK : KS_NO;
    }
    if (!KS_CTX_OK()) { ks_release(k); return KS_CTX; }
    if ((i32)(now - k->deadline) >= 0 || ++polls > timeout_ms / KS_POLL_MS + 200u) {
      ks_release(k); return KS_WATCHDOG;
    }
    KS_DELAY(KS_POLL_MS);
  }
}

static void ks_note_change(Ks *k, u32 t0) {
  u32 st = ks_state();
  u32 t = (KS_NOW() - t0) | (KS_RD32(KS_SLOT) ? 0x80000000u : 0u);
  if (k->ch_n && k->ch_st[k->ch_n - 1] == st &&
      (k->ch_t[k->ch_n - 1] & 0x80000000u) == (t & 0x80000000u))
    return;                         /* 只记变化, 日志环装得下 */
  if (k->ch_n >= KS_CHANGES) { k->ch_drop = 1; return; }
  k->ch_t[k->ch_n] = t; k->ch_st[k->ch_n] = st; k->ch_n++;
}
/* 一张: 全按 -> 见忙即松全按 (曝光原厂走完) -> 等回闲.
 * 忙判据只认空闲三字节 (研究 §2); 回调槽/CAPB 只进变化表 --
 * 首测若照片拍了而三字节没动, 变化表里看得见谁动了, 再改判据,
 * 不先猜. 诚实边界: 极快静音曝光忙窗口可能短于 10ms 轮询,
 * 会被判拒拍 (照片其实在卡上), 首测别用那个组合.
 * 曝光中不查上下文 (黑屏期 gui 形态零样本), 也不中途认接管
 * (拍完调用方查, 张数账不乱).
 * 返回 KS_OK / KS_NO 没见忙 (全按已松, 半按还在) /
 * KS_TIMEOUT 不回闲 (同上) / 其余负数已清键. */
static int ks_frame(Ks *k) {
  if (ks_takeover(k)) return KS_TAKEOVER;
  k->ch_n = 0; k->ch_drop = 0;
  k->busy_ms = 0xFFFFFFFFu; k->idle_ms = 0;
  k->deadline = KS_NOW() + 25000u;  /* 500ms 见忙 + 20s 回闲 + 余量 */
  u32 t0 = KS_NOW(), polls = 0;
  ks_note_change(k, t0);            /* 全按前基线 */
  KS_EDGE(k->full_id, 1);
  k->full_owned = 1;
  for (;;) {                        /* 等变忙 */
    ks_note_change(k, t0);
    if (!ks_idle()) break;
    u32 now = KS_NOW();
    if (ks_takeover(k)) { k->final_st = ks_state(); return KS_TAKEOVER; }
    if (now - t0 >= KS_BUSY_WAIT_MS) {
      k->full_owned = 0; KS_EDGE(k->full_id, 0);
      k->final_st = ks_state(); k->ready_end = KS_RD32(KS_READY);
      return KS_NO;
    }
    if ((i32)(now - k->deadline) >= 0 || ++polls > KS_BUSY_WAIT_MS / KS_POLL_MS + 200u) {
      ks_release(k); return KS_WATCHDOG;
    }
    KS_DELAY(KS_POLL_MS);
  }
  k->busy_ms = KS_NOW() - t0;
  k->ready_busy = KS_RD32(KS_READY);
  k->full_owned = 0; KS_EDGE(k->full_id, 0);   /* 见忙即松全按 */
  polls = 0;
  for (;;) {                        /* 等回闲 */
    ks_note_change(k, t0);
    u32 now = KS_NOW();
    if (ks_idle()) {
      k->idle_ms = now - t0;
      k->final_st = ks_state(); k->ready_end = KS_RD32(KS_READY);
      return KS_OK;
    }
    if (now - t0 >= KS_CAP_WAIT_MS) {
      k->idle_ms = now - t0;
      k->final_st = ks_state(); k->ready_end = KS_RD32(KS_READY);
      return KS_TIMEOUT;
    }
    if ((i32)(now - k->deadline) >= 0 || ++polls > KS_CAP_WAIT_MS / KS_POLL_MS + 500u) {
      ks_release(k); return KS_WATCHDOG;
    }
    KS_DELAY(KS_POLL_MS);
  }
}
/* 松键后等物理输入字干净 (有界; 用户正按着就不陪他耗).
 * 注入本身不写 live, 这是防残留的双保险, 不是靠它清状态. */
static __attribute__((unused)) int ks_input_clean(u32 timeout_ms) {
  u32 t0 = KS_NOW();
  while (ks_physical()) {
    if (KS_NOW() - t0 >= timeout_ms) return 0;
    KS_DELAY(KS_POLL_MS);
  }
  return 1;
}
