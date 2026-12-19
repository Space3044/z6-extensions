/* key_sim.c.inc 合成内存测试: 假原厂边沿处理/对焦/拍摄状态.
 * 证状态机/松键纪律/超时, 不证真机 (边沿注入与忙窗口零真机样本).
 * 运行见 tests/run.sh */
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef unsigned char u8; typedef unsigned u32; typedef int i32;

static unsigned char TM[0x01100000];
#define TM_BASE 0xC1800000u
static unsigned char *tm(unsigned a)
{ assert(a >= TM_BASE && a < TM_BASE + sizeof TM); return TM + (a - TM_BASE); }
static unsigned tm8(unsigned a) { return *tm(a); }
static unsigned tm32(unsigned a)
{ return tm8(a) | tm8(a+1) << 8 | tm8(a+2) << 16 | (unsigned)tm8(a+3) << 24; }
static void tw8(unsigned a, unsigned v) { *tm(a) = v; }
static void tw32(unsigned a, unsigned v)
{ tw8(a,v); tw8(a+1,v>>8); tw8(a+2,v>>16); tw8(a+3,v>>24); }

#define SW 0xC18B8AF4u
#define MSG 0xC1F973ECu
#define INPUT 0xC1F90DF8u
#define CAPST 0xC18B84E0u
static unsigned NOW;
static unsigned edges[64][2]; static int n_edges;
static int af_work, accept, ctx_ok, frozen;
static int focus_delay, busy_delay, idle_delay;   /* -1 = 永不 */
static long ev_focus, ev_busy, ev_idle, ev_user;
static unsigned user_bits;
static void t_edge(unsigned id, unsigned st)
{
  assert(n_edges < 64);
  edges[n_edges][0] = id; edges[n_edges][1] = st; n_edges++;
  if (id == 0x11) {
    tw32(SW + 0x14, st);
    if (st && af_work) tw32(MSG + 0x7C, 1);
    if (st && focus_delay >= 0) ev_focus = (long)NOW + focus_delay;
    if (!st) tw32(MSG + 0x7C, 0);
  } else if (id == 0x22) {
    tw32(SW + 0x18, st);
    if (st && accept) {
      ev_busy = (long)NOW + busy_delay;
      ev_idle = idle_delay < 0 ? -1 : (long)NOW + idle_delay;
    }
  } else assert(0 && "第三开关不许按");
}
static void t_delay(unsigned ms)
{
  if (frozen) return;
  NOW += ms;
  if (ev_focus >= 0 && (long)NOW >= ev_focus)
    { ev_focus = -1; tw8(MSG + 0x4C, 2); tw8(MSG + 0x4D, 0); }
  if (ev_busy >= 0 && (long)NOW >= ev_busy)
    { ev_busy = -1; tw8(CAPST + 1, 1); tw8(CAPST + 0xE, 3); }
  if (ev_idle >= 0 && (long)NOW >= ev_idle)
    { ev_idle = -1; tw8(CAPST + 1, 0); tw8(CAPST + 0xE, 0); }
  if (ev_user >= 0 && (long)NOW >= ev_user)
    { ev_user = -1; tw32(INPUT, user_bits); }
}
#define KS_RD8(a) ((u8)tm8(a))
#define KS_RD32(a) tm32(a)
#define KS_NOW() NOW
#define KS_DELAY(ms) t_delay(ms)
#define KS_EDGE(id, st) t_edge((id), (st))
#define KS_CTX_OK() ctx_ok
#include "../common/key_sim.c.inc"

static Ks K;
static void reset(void)
{
  memset(TM, 0, sizeof TM); NOW = 100000; n_edges = 0;
  af_work = 1; accept = 1; ctx_ok = 1; frozen = 0;
  focus_delay = 120; busy_delay = 30; idle_delay = 180;
  ev_focus = ev_busy = ev_idle = ev_user = -1; user_bits = 0;
  tw32(SW + 4, 0x11); tw32(SW + 8, 0x22); tw32(SW + 0xC, 0x33);
  tw8(MSG + 0x45, 2); tw8(MSG + 0x4D, 5);
  ks_prepare(&K);
}
static int seq_is(const unsigned (*want)[2], int n)
{
  if (n_edges != n) return 0;
  for (int i = 0; i < n; i++)
    if (edges[i][0] != want[i][0] || edges[i][1] != want[i][1]) return 0;
  return 1;
}
int main(void)
{
  /* 门: id 零/重复/持有残留/物理键 一律不过 */
  reset(); assert(ks_gate_ok(&K));
  reset(); tw32(SW + 4, 0); ks_prepare(&K); assert(!ks_gate_ok(&K));
  reset(); tw32(SW + 8, 0x11); ks_prepare(&K); assert(!ks_gate_ok(&K));
  reset(); tw32(SW + 0xC, 0); ks_prepare(&K); assert(!ks_gate_ok(&K));
  reset(); tw32(SW + 0x14, 1); assert(!ks_gate_ok(&K));
  reset(); tw32(INPUT, 0x00200000u); assert(!ks_gate_ok(&K));

  /* AF 全链: 半按->工作中->合焦->全按->见忙松全按->回闲->松半按.
   * 时刻/变化表/边沿顺序逐项 */
  reset(); ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_OK);
  assert(K.work_ms == 0 && K.focus_ms == 120 && K.focus_outcome == 1);
  assert(ks_frame(&K) == KS_OK);
  assert(K.busy_ms == 30 && K.idle_ms == 180 && K.ch_n == 3);
  assert((K.ch_t[1] & 0x7FFFFFFFu) == 30 && K.ch_st[1] == (1u | 3u << 16));
  assert(K.half_owned && !K.full_owned);      /* 组内半按还按着 */
  ks_release(&K);
  { static const unsigned W[][2] = {{0x11,1},{0x22,1},{0x22,0},{0x11,0}};
    assert(seq_is(W, 4)); }
  ks_release(&K); assert(n_edges == 4);       /* 重复松开不连发 */

  /* 空闲残留 result=2 且半按不驱动 AF (仅 AF-ON 设置形态):
   * 不认旧信号, 500ms 超时, 半按还按着交调用方 */
  reset(); tw8(MSG + 0x4C, 2); tw8(MSG + 0x4D, 0);
  af_work = 0; focus_delay = -1; ks_prepare(&K); ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_NO && K.focus_ms == 500);
  assert(K.work_ms == 0xFFFFFFFFu && K.half_owned);
  ks_release(&K);
  /* 结果离开 2 再回来: 认 */
  reset(); tw8(MSG + 0x4C, 2); af_work = 0; focus_delay = 200;
  ks_prepare(&K); ks_half(&K); tw8(MSG + 0x4C, 0);
  assert(ks_wait_focus(&K, 500) == KS_OK && K.focus_ms == 200);
  ks_release(&K);

  /* MF: mq==0 持续 100ms 才认; 一直失焦超时 */
  reset(); tw8(MSG + 0x45, 0); tw8(MSG + 0x4D, 0); focus_delay = -1;
  ks_prepare(&K); ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_OK && K.focus_ms == 100);
  ks_release(&K);
  reset(); tw8(MSG + 0x45, 0); focus_delay = -1; ks_prepare(&K); ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_NO); ks_release(&K);

  /* 拒拍 (合焦优先形态): 500ms 没见忙, 全按已松, 半按还在 */
  reset(); accept = 0; ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_OK);
  unsigned t0 = NOW; assert(ks_frame(&K) == KS_NO);
  assert(NOW - t0 == 500 && K.busy_ms == 0xFFFFFFFFu);
  assert(!K.full_owned && K.half_owned && !tm32(SW + 0x18));
  ks_release(&K); assert(!tm32(SW + 0x14));

  /* 曝光不回闲: 20s 超时, 全按早已松 */
  reset(); idle_delay = -1; ks_half(&K); ks_wait_focus(&K, 500);
  t0 = NOW; assert(ks_frame(&K) == KS_TIMEOUT);
  assert(NOW - t0 == 20000 && !K.full_owned); ks_release(&K);

  /* 接管: 对焦中用户半按 -> 不发半按松开 (他正按着) */
  reset(); focus_delay = -1; ks_half(&K);
  ev_user = (long)NOW + 100; user_bits = 0x80000000u;
  assert(ks_wait_focus(&K, 500) == KS_TAKEOVER);
  { static const unsigned W[][2] = {{0x11,1}}; assert(seq_is(W, 1)); }
  assert(!K.half_owned && K.takeover);
  /* 只按 AF-ON: 半按是我们的, 必须松, 不粘键 */
  reset(); focus_delay = -1; ks_half(&K);
  ev_user = (long)NOW + 100; user_bits = 0x00200000u;
  assert(ks_wait_focus(&K, 500) == KS_TAKEOVER);
  { static const unsigned W[][2] = {{0x11,1},{0x11,0}};
    assert(seq_is(W, 2)); }
  /* 等忙中用户全按+半按: 两颗都不发松开 */
  reset(); accept = 0; ks_half(&K); ks_wait_focus(&K, 500);
  ev_user = (long)NOW + 100; user_bits = 0xC0000000u;
  assert(ks_frame(&K) == KS_TAKEOVER);
  { static const unsigned W[][2] = {{0x11,1},{0x22,1}};
    assert(seq_is(W, 2)); }
  /* 等忙中用户只半按: 全按是我们的照松, 半按不碰 */
  reset(); accept = 0; ks_half(&K); ks_wait_focus(&K, 500);
  ev_user = (long)NOW + 100; user_bits = 0x80000000u;
  assert(ks_frame(&K) == KS_TAKEOVER);
  { static const unsigned W[][2] = {{0x11,1},{0x22,1},{0x22,0}};
    assert(seq_is(W, 3)); }

  /* 上下文丢失 / 时钟冻住: 都松干净退出, 不死循环 */
  reset(); focus_delay = -1; ctx_ok = 0; ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_CTX && !tm32(SW + 0x14));
  reset(); focus_delay = -1; frozen = 1; ks_half(&K);
  assert(ks_wait_focus(&K, 500) == KS_WATCHDOG && !K.half_owned);
  reset(); frozen = 1; accept = 0; ks_half(&K);
  assert(ks_frame(&K) == KS_WATCHDOG && !K.half_owned && !K.full_owned);

  /* 输入干净有界 */
  reset(); assert(ks_input_clean(500));
  tw32(INPUT, 0x80000000u); t0 = NOW;
  assert(!ks_input_clean(500) && NOW - t0 == 500);

  printf("test_key_sim_host PASS\n");
  return 0;
}
