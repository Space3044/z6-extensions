/* AF.PATCH C 核心: 调度器 (骨架) + A 线框颜色/距离 + B 线
 * 3D 交接/AF-C 增强整合 (2026-12-18, 整合当时未真机; 现行口径见 ../README.md
 * 文末: AF 整包真机使用, 距离/绿框/跟踪等逐项未全). 合同见
 * af_features.h; 规格见 ../A-colour-distance.md、
 * ../B-tracking-afc.md、../C-skeleton.md, 整合决定与规格
 * 冲突取舍见 ../integration.md. freestanding, 无 libc,
 * 无可写全局.
 *
 * 分工: 定时器 tick 只读固定地址 + 至多写样式表边沿/交接
 * 标志一个 word + 发 HUD (宿主契约许定时器发布) + 挂 pending;
 * 拿锁的原厂请求/退出/释放只在 worker (全包一个 worker:
 * 先 AF 退出/请求, 再自动快门校验/释放 -- 上膛
 * 清理挂的跟踪退出永远排在释放前面). HUD token = 包状态全包
 * 一个: 距离与自动快门提示由调度器仲裁 (见 af_feature_tick).
 * 节律: 活跃 (半按/工作中/跟踪中/横幅在/有 pending) 20ms,
 * 照片闲 100ms, 视频 250ms (只等切回照片), 全关停链.
 * 100ms 闲的代价: 切视频后绿框最多多挂约一个闲 tick、距离
 * MF 转环检测最多迟 100ms; 换来不 20ms 空转 (待机未测, C 线纪律). */
#include "af_features.h"
#include "af_colour_distance.c.inc"
#include "af_tracking.c.inc"
#include "af_auto.c.inc"
_Static_assert(AF_WAKE_WORKER == AU_WAKE && AF_DISARM == AU_DISARM,
               "tick return flags must merge bit-for-bit");

typedef struct { AfCdHost host; AfCdState st; } AfCdBlock;
_Static_assert(sizeof(AfCdBlock) <= 128, "cd block");
_Static_assert(sizeof(AfTrk) <= 176, "trk block");
static AfCdBlock *cd_of(AfPkgState *s) { return (AfCdBlock *)s->cd; }
static AfTrk *trk_of(AfPkgState *s) { return (AfTrk *)s->trk; }

void af_features_init_user(AfPkgState *s, const AfHost *h)
{
  AfCdBlock *c = cd_of(s);
  c->host.hud_show =
    (int (*)(const void *))(__UINTPTR_TYPE__)h->hud_show;
  c->host.hud_clear =
    (int (*)(afcd_u32))(__UINTPTR_TYPE__)h->hud_clear;
  c->host.hud_state = (int (*)(void))(__UINTPTR_TYPE__)h->hud_state;
  af_cd_init(&c->st, &c->host, h->token);
  /* AfTrk 全零即空闲, 开关每 tick 由快照填 */
  au_init(&s->au, h);          /* 模式字在胶水, 开机恒关 */
}

u32 af_cd_module_tick(AfPkgState *s, const AfHost *h, u32 now_ms,
                      u32 switches)
{
  (void)h;
  s->diag[0]++;
  AfCdBlock *c = cd_of(s);
  af_cd_tick(&c->st, now_ms, !!(switches & AF_SW_COLOR),
             !!(switches & AF_SW_DISTANCE));
  s->diag[10] = c->st.colour_applied | (c->st.colour_broken << 1) |
                (c->st.dist_owning << 2);
  if (!(switches & (AF_SW_COLOR | AF_SW_DISTANCE))) return 0;
  if (AFCD_RD8(AFCD_CTX) != 0) return 250;    /* 视频: 已恢复, 等切回 */
  if (c->st.dist_owning || (AFCD_RD32(AFCD_INPUT_W0) & 0xA0000000u) ||
      AFCD_RD32(AFCD_MSG + 0x7C))
    return 20;
  return 100;
}

u32 af_trk_module_tick(AfPkgState *s, const AfHost *h, u32 now_ms,
                       u32 switches)
{
  (void)h;
  s->diag[1]++;
  AfTrk *t = trk_of(s);
  t->sw_3d = !!(switches & AF_SW_HANDOFF);
  t->sw_afc = !!(switches & AF_SW_AFC);
  u32 wake = aftrk_poll(t, now_ms) ? AF_WAKE_WORKER : 0;
  s->diag[3] = t->n_req;   s->diag[4] = t->n_bite;
  s->diag[5] = t->n_timeout; s->diag[6] = t->n_reject;
  s->diag[7] = t->n_handover; s->diag[8] = t->last_err;
  s->diag[9] = t->phase;
  if (t->pending || t->log_pending) return AF_WAKE_WORKER | 20;
  if (!(switches & (AF_SW_HANDOFF | AF_SW_AFC))) return wake;
  if (AFT_RD8(AFT_CTX) != 0) return wake | 250;
  if (AFT_RD32(AFT_MSG + 0x7C) || AFT_RD8(AFT_S + 0x10) == 4 ||
      t->phase != AFT_PH_IDLE || t->in_session)
    return wake | 20;
  return wake | 100;
}

/* ---- 跟踪线日志: 仍不写卡 (v14 用户要的是自动拍摄/陷阱
 * 诊断, 在 af_auto.c.inc 写 Z6/AF.LOG; 跟踪请求账掺进去只会
 * 刷爆上限还难读). 本段格式化只在 host 测试注入
 * AF_LOG_APPEND sink 时跑 (状态机断言靠它). */
#ifdef AF_LOG_APPEND
#define AF_LOG_SINK 1
#else
#define AF_LOG_SINK 0
#define AF_LOG_APPEND(buf, len) ((void)(buf), (void)(len))
#endif

static char *af_puts(char *p, const char *t)
{ while (*t) *p++ = *t++; return p; }
static char *af_putu(char *p, u32 v)
{
  char r[10]; unsigned n = 0;
  if (!v) r[n++] = '0';
  while (v) { r[n++] = (char)('0' + v % 10); v /= 10; }
  while (n) *p++ = r[--n];
  return p;
}
static char *af_puti(char *p, int v)
{ if (v < 0) { *p++ = '-'; v = -v; } return af_putu(p, (u32)v); }
static char *af_kv(char *p, const char *k, u32 v)
{ return af_putu(af_puts(p, k), v); }

#include "af_wide.c.inc"        /* 宽 L: 适配器+开关+探针 (af_kv 后) */

void af_worker_user(AfPkgState *s, const AfHost *h, u32 now_ms)
{
  s->diag[2]++;
  AfTrk *t = trk_of(s);
  (void)aftrk_worker(t, now_ms);              /* 原厂请求/退出, 自带锁 */
  if (t->log_pending) {
  t->log_pending = 0;
  if (AF_LOG_SINK) {          /* 正式包到此为止, 不格式化不写卡 */
  AfTrk v = *t;
  char buf[224], *p = buf;
  p = af_kv(p, "req=", v.n_req);
  p = af_kv(p, " err=", v.last_err);
  p = af_puti(af_puts(p, " exp="), v.last_exp_x);
  *p++ = ','; p = af_puti(p, v.last_exp_y);
  p = af_puti(af_puts(p, " act="), v.last_act_x);
  *p++ = ','; p = af_puti(p, v.last_act_y);
  p = af_puti(af_puts(p, " disp="), v.last_disp);
  p = af_kv(p, " dur=", v.last_dur_ms);
  p = af_kv(p, " bite=", v.n_bite);
  p = af_kv(p, " moved=", v.n_moved);
  p = af_kv(p, " focus=", v.n_focus);
  p = af_kv(p, " lost=", v.n_lost);
  p = af_kv(p, " timeout=", v.n_timeout);
  p = af_kv(p, " reject=", v.n_reject);
  p = af_kv(p, " ho=", v.n_handover);
  p = af_kv(p, " subj=", v.n_subject);
  *p++ = '\n';
  AF_LOG_APPEND(buf, (u32)(p - buf));
  s->diag[11]++;
  }
  }
  /* 自动快门最后: 释放可阻塞数秒 (曝光等待), AF 的退出
   * 不许被它压住; 反过来上膛期 AF 已暂停, 这里没有新请求可抢. */
  au_worker(&s->au, h, now_ms);
  af_wide_worker(s, now_ms);   /* 探针落盘最后, 不压释放 */
}

/* ================= 调度器: 骨架, 勿改语义 ================= */

void af_feature_init(AfPkgState *s, const AfHost *h, u32 switches)
{
  u8 *p = (u8 *)s;
  for (u32 i = 0; i < sizeof(*s); i++) p[i] = 0;
  af_features_init_user(s, h);
  af_wide_init(s, switches);  /* 开机 ON 不等第一 tick (prev 仍 0) */
}

static u32 merge(u32 a, u32 b)
{
  u32 flags = (a | b) & (AF_WAKE_WORKER | AF_DISARM);
  a &= ~(AF_WAKE_WORKER | AF_DISARM);
  b &= ~(AF_WAKE_WORKER | AF_DISARM);
  return flags | (!a ? b : (!b || a < b ? a : b));
}

/* 上膛期 (模式非零, 或模式已清但还在拍摄/收尾) 的互斥, 用
 * 「有效开关」实现, 不在各模块里加暗门:
 * - AF-C 增强 + 3D 交接暂停: 有效位清零的第一 tick 走既有关开关
 *   还原路 (撤自己置的交接标志; 我们开的跟踪挂 worker 退出;
 *   挂着未发的请求 worker 复查 sw_afc=0 绝不发). 理由: 自动拍摄
 *   要 AF 自动区域+主体检测的原厂状态原样 (状态3 在场判据),
 *   增强抢跟踪会把状态推进 4/交接标志搅乱判据; 陷阱是 MF 本来
 *   就不插手, 同一条规则少一类状态. 退出若因全按/视频被延后,
 *   worker 每次先跑 aftrk_worker, 校验/释放前都会重试.
 * - 距离显示暂停: 全机一条横幅同 token, 上膛提示/解除提示优先;
 *   有效位清零即收距离横幅+清基线 (陷阱 MF 转环调焦也不出数 --
 *   调焦在拨 ON 之前做, 上膛后横幅留给状态提示). 解除后再让
 *   3.1s (提示 timeout 3s, 具体原因要读得完), 免得转环数字同 token 顶掉「已解除」.
 * - 绿框保留: 只改样式表显示, 不动 AF 状态机; 自动拍摄时绿框
 *   正好帮用户看原厂在跟什么, 陷阱 MF 下 AF-C 行不显示无影响.
 * 开关本身/配置都不动: 解除后有效开关自动回到菜单值, 模块
 * 幂等自初始化, 不需要恢复钩子. */
u32 af_feature_tick(AfPkgState *s, const AfHost *h, u32 now_ms,
                    u32 packed)
{
  u32 switches = packed & AF_SW_ALL;
  u32 mode = (packed >> 8) & 3u;
  if (mode == 3) mode = 0;
  int armed = mode != 0 || s->au.phase != AU_PH_IDLE;
  u32 eff = switches & ~AF_SW_WIDEL;  /* 宽 L 不进 eff/prev */
  if (armed) {
    eff &= AF_SW_COLOR;
    s->hud_hold_until = now_ms + 3100u;
  } else if (s->hud_hold_until &&
             (i32)(now_ms - s->hud_hold_until) < 0) {
    eff &= ~AF_SW_DISTANCE;    /* 解除提示还没走完 */
  }
  /* 本模块开着, 或上一 tick 开着 (刚全关/刚暂停, 送达还原那
   * 一次), 才调. 双关模块零调用: B 线"双关不读 AF 块"、A 线表
   * 恢复都靠这个. prev 存有效开关, 暂停/恢复与拨开关同路. */
  u32 live = eff | s->prev_switches;
  s->prev_switches = eff;
  s->ticks++;
  u32 next = 0;
  if (live & (AF_SW_COLOR | AF_SW_DISTANCE))
    next = merge(next, af_cd_module_tick(s, h, now_ms, eff));
  if (live & (AF_SW_HANDOFF | AF_SW_AFC))
    next = merge(next, af_trk_module_tick(s, h, now_ms, eff));
  /* 自动快门最后 tick: 上膛第一 tick 先收距离横幅/挂跟踪退出,
   * 再武装. 关且空闲时不读原厂内存. */
  next = merge(next, au_tick(&s->au, h, now_ms,
                             mode | (switches & AF_SW_WIDEL
                                         ? AU_TICK_WIDEL : 0u)));
  next = merge(next, af_wide_tick(s, now_ms, switches));
  s->diag[12] = s->au.mode | ((u32)s->au.phase << 8);
  s->diag[13] = s->au.total;
  return next;                /* 全关且已还原: 0, 胶水停链 */
}

void af_feature_worker(AfPkgState *s, const AfHost *h, u32 now_ms)
{
  af_worker_user(s, h, now_ms);
}
