/* AF 包自动快门模块合成内存行为测试 (2026-12-18 合并后原样保留): 真 af_auto.c.inc + 假原厂
 * 内存/GET/释放 API/落卡/HUD. 证状态机与门逻辑, 不证真机
 * (mq 动体宽度/API 对不对焦/时序全在不建模区).
 * cc -Wall -Wextra -Werror -O1 test_auto_host.c -o /tmp/t && /tmp/t */
#include <assert.h>
#include <stdio.h>
#include <string.h>

static unsigned char TM[0x01100000];
#define TM_BASE 0xC1800000u
static unsigned char *tm(unsigned a)
{ assert(a >= TM_BASE && a < TM_BASE + sizeof TM); return TM + (a - TM_BASE); }
static unsigned tm8(unsigned a) { return *tm(a); }
static unsigned tm16(unsigned a) { return tm8(a) | tm8(a+1) << 8; }
static unsigned tm32(unsigned a) { return tm16(a) | (unsigned)tm16(a+2) << 16; }
static void tw8(unsigned a, unsigned v) { *tm(a) = v; }
static void tw16(unsigned a, unsigned v) { tw8(a,v); tw8(a+1,v>>8); }
static void tw32(unsigned a, unsigned v) { tw16(a,v); tw16(a+2,v>>16); }

static unsigned NOW, settings[0x600];
static int n_release, release_ret, cb_mode;   /* n_release=照片总数
                                                 (直接+按键); cb 1完成 0永不 */
static int n_direct, n_key, key_accept, n_edges, n_full;
static unsigned edges[4096][2], edges_t[4096];
static long ev_focus, ev_user, ev_review;
static int user_on_half, user_on_full, key_residual, review_on_half, key_limit;
static unsigned user_bits;
static void gui(unsigned which);
static unsigned last_req[5];
static char LOG[65536]; static unsigned logn;
static int n_hud; static unsigned hud_zh0;
static char hud_zh[160], hud_en[160];   /* 最近一次 HUD 中英全文 */
static void *g_state;

static unsigned t_get(unsigned id) { return id < 0x600 ? settings[id] : 0; }
static unsigned t_release(void *req, unsigned cb)
{
  (void)cb; n_release++; n_direct++; memcpy(last_req, req, 20);
  if (release_ret) return (unsigned)release_ret;
  if (cb_mode == 2) tw8(0xC18B84E0u + 1, 1);  /* 曝光不回闲, 无回调 */
  else if (cb_mode) {       /* 原厂: 空闲清零后 cb(0x04100038,0) */
    unsigned *st = g_state; st[1] = 0x04100038u; st[2] = 0; st[0] = 1;
  }
  return 0;
}
/* 假原厂开关边沿处理 + 对焦/拍摄: 半按后 mq==0 才对得上
 * (60ms 后结果 2). v13 真机形态: 全按后忙字节全程不动
 * (REMOTE v8 实测; 旧假造 30ms 忙 180ms 闲正是测试绿真机红
 * 的原因, 不许加回). n_full=全按次数, n_key=真出照片数
 * (key_accept=0 模拟合焦优先真拒: 不出照片也无任何信号). */
#define T_SW 0xC18B8AF4u
#define T_MSG 0xC1F973ECu
#define T_CAPST 0xC18B84E0u
static void t_edge(unsigned id, unsigned st)
{
  assert(n_edges < 4096);
  edges[n_edges][0] = id; edges[n_edges][1] = st;
  edges_t[n_edges] = NOW; n_edges++;
  if (id == 0x11) {
    tw32(T_SW + 0x14, st);
    if (st) {
      tw8(T_MSG + 0x4C, 0);
      if (tm8(T_MSG + 0x45)) {
        tw32(T_MSG + 0x7C, 1);
        if (!tm8(T_MSG + 0x4D)) ev_focus = (long)NOW + 60;
      }
      if (user_on_half >= 0) ev_user = (long)NOW + user_on_half;
      if (review_on_half >= 0) ev_review = (long)NOW + review_on_half;
    } else { tw32(T_MSG + 0x7C, 0);
             if (key_residual) tw32(0xC1F90DF8u, 0x80000000u); }
  } else if (id == 0x22) {
    tw32(T_SW + 0x18, st);
    if (st) {
      n_full++;
      if (key_accept && (!key_limit || n_key < key_limit))
        { n_key++; n_release++; }
      if (user_on_full >= 0) ev_user = (long)NOW + user_on_full;
      /* 忙字节不动: 真机形态 */
    }
  } else assert(0 && "第三开关不许按");
}
static void t_delay(unsigned ms)
{
  NOW += ms;
  if (ev_focus >= 0 && (long)NOW >= ev_focus)
    { ev_focus = -1; tw8(T_MSG + 0x4C, 2); }
  if (ev_user >= 0 && (long)NOW >= ev_user)
    { ev_user = -1; tw32(0xC1F90DF8u, user_bits); }
  if (ev_review >= 0 && (long)NOW >= ev_review)
    { ev_review = -1; gui(2); }
}
static int t_log_rc, n_log_append;   /* v14: 0 成 / 1 满停记 / 2 I/O 失败 */
static int t_log(const char *b, unsigned n)
{ n_log_append++;
  if (t_log_rc == 2) return 2;       /* 写失败: 本批丢弃 */
  assert(logn + n < sizeof LOG); memcpy(LOG + logn, b, n); logn += n; LOG[logn] = 0;
  return t_log_rc; }
static unsigned t_hud(const void *d);

#define AU_RD8(a) ((u8)tm8(a))
#define AU_RD16(a) ((u16)tm16(a))
#define AU_RDI16(a) ((i16)tm16(a))
#define AU_RD32(a) tm32(a)
#define AU_GET(id) t_get(id)
#define AU_RELEASE(r, c) t_release((r), (c))
#define AU_DELAY(ms) t_delay(ms)
#define AU_NOW() NOW
#define AU_LOG_APPEND(b, n) t_log((b), (n))
#define KS_EDGE(id, st) t_edge((id), (st))
#define AU_HUD_SHOW(h, d) t_hud(d)
static unsigned char SET[9];
#define AU_SETTINGS(h) SET
#include "af_features.h"
/* 假宿主画面: 平背景 + 亮块, 33ms 一帧, 位置按 NOW (scene_t0 起) */
static unsigned char SCENE[384 * 256];
static int scene_on, sc_x, sc_y, sc_vx, sc_vy;
static unsigned scene_t0;
#include "test_fake_lv.h"
static int t_lv_next(unsigned *seq, const unsigned char **px)
{
  if (!scene_on) return 0;
  unsigned q = NOW / 33;
  int el = (int)(q * 33 - scene_t0); if (el < 0) el = 0;
  memset(SCENE, 40, sizeof SCENE);
  int x = sc_x + sc_vx * el / 1000, y = sc_y + sc_vy * el / 1000;
  for (int j = y; j < y + 64; j++)
    for (int i = x; i < x + 64; i++)
      if (i >= 0 && i < 384 && j >= 0 && j < 256) SCENE[j * 384 + i] = 230;
  *seq = q; *px = SCENE;
  return 1;
}
#include "af_auto.c.inc"
static void scene(int x, int y, int vx, int vy)
{ scene_on = 1; sc_x = x; sc_y = y; sc_vx = vx; sc_vy = vy; scene_t0 = NOW; }

static void u16_to_utf8(const unsigned short *u, char *o, unsigned cap)
{ /* 只需 BMP (文案无代理对); 撞上代理对直接断言, 不悄悄截 */
  unsigned n = 0;
  for (; *u; u++) {
    unsigned c = *u; assert(c < 0xD800 || c > 0xDFFF);
    if (c < 0x80) { assert(n + 2 <= cap); o[n++] = (char)c; }
    else if (c < 0x800) { assert(n + 3 <= cap);
      o[n++] = (char)(0xC0 | c >> 6); o[n++] = (char)(0x80 | (c & 63)); }
    else { assert(n + 4 <= cap);
      o[n++] = (char)(0xE0 | c >> 12);
      o[n++] = (char)(0x80 | ((c >> 6) & 63));
      o[n++] = (char)(0x80 | (c & 63)); }
  }
  o[n] = 0;
}
static unsigned t_hud(const void *d)
{
  const AuDesc *x = d; const void *const *tab = x->text;
  assert(x->flags == 2 && x->timeout == 3000);
  hud_zh0 = ((const unsigned short *)tab[0])[0]; n_hud++;
  u16_to_utf8(tab[0], hud_zh, sizeof hud_zh);
  u16_to_utf8(tab[1], hud_en, sizeof hud_en);
  return 0;
}
static void assert_hud(const char *zh, const char *en)
{
  if (strcmp(hud_zh, zh) || strcmp(hud_en, en))
    fprintf(stderr, "HUD got [%s] / [%s], want [%s] / [%s]\n",
            hud_zh, hud_en, zh, en);
  assert(!strcmp(hud_zh, zh) && !strcmp(hud_en, en));
}
static AuState S; static AfHost H; static unsigned MODE, FIDX;
static int WIDE_ON, ENG_FROZEN;   /* v18 宽 L 开关原值 / 引擎计数冻住 */
static unsigned tick(unsigned dt)   /* 胶水同款: DISARM 清模式, WAKE 跑 worker */
{
  NOW += dt;
  if (!ENG_FROZEN) tw32(AU_S + 0x3C, NOW / 33);  /* 引擎约 30/s */
  unsigned r = au_tick(&S, &H, NOW,
                       MODE | (WIDE_ON ? AU_TICK_WIDEL : 0u));
  if (r & AU_DISARM) MODE = 0;
  if (r & AU_WAKE) au_worker(&S, &H, NOW);
  return r;
}
static void run(unsigned ms) { for (unsigned t = 0; t < ms; t += 20) tick(20); }
static void gui(unsigned which)     /* 1 取景(空栈) 0 菜单 2 回放 */
{
  if (which == 1) { tw32(AU_ROOT, 0); return; }
  tw32(AU_ROOT, 0xC1900000u); tw32(0xC1900008u, 1);
  tw32(0xC190000Cu, 0xC1900100u); tw32(0xC1900100u, 0xC1900200u);
  tw32(0xC1900200u, which == 0 ? 0x00010002u : 3u);
  tw8(AU_PHASEB, 1);
}
static void reset(void)
{
  memset(TM, 0, sizeof TM); memset(settings, 0, sizeof settings);
  NOW = 100000; n_release = release_ret = 0; cb_mode = 1;
  n_direct = n_key = n_edges = n_full = 0; key_accept = 1;
  ev_focus = ev_user = ev_review = -1;
  user_on_half = user_on_full = review_on_half = -1; user_bits = 0;
  tw32(0xC24CD9C0u, 168);   /* Tv24 快快门 (0=1s, 不设会误走长曝光估算) */
  key_residual = key_limit = 0;
  tw32(T_SW + 4, 0x11); tw32(T_SW + 8, 0x22); tw32(T_SW + 0xC, 0x33);
  scene_on = 0; t_lv_reset();
  logn = 0; LOG[0] = 0; n_hud = 0; hud_zh[0] = hud_en[0] = 0;
  t_log_rc = 0; n_log_append = 0;
  MODE = 0; FIDX = 0; WIDE_ON = 0; ENG_FROZEN = 0;
  tw8(AU_MSG + 0x4D, 2); tw32(AU_DIST, 12345);
  memset(&H, 0, sizeof H); H.token = 0x1234; H.cap_cb = 0x9999;
  { static const unsigned char d[9] = {0,0,1,0,2,0,2,2,1};
    memcpy(SET, d, 9); }  /* 测试默认: 持续0/1张/主体1/自动3张/5s/仍拍 */
  g_state = &S; au_init(&S, &H);
}
static void arm_trap(void)
{ tw8(AU_MSG + 0x45, 0); tw8(AU_MSG + 0x44, 1); gui(1); MODE = 1; run(1400);
  assert(S.phase == AU_PH_WAIT); }
static void arm_auto(void)
{ tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 2); gui(1);
  MODE = 2; run(800); assert(S.phase == AU_PH_WAIT); }
static void box_slot(int i, int cx, int cy, int w, int h)
{ unsigned e = AU_S + 0x4C + (unsigned)i * 8;
  tw16(e, cx - w/2); tw16(e + 2, cy - h/2);
  tw16(e + 4, cx + w/2); tw16(e + 6, cy + h/2); }
static void box(int cx, int cy, int w, int h)  /* 6048x4024 系 */
{ tw8(AU_S + 0x10, 3); tw32(AU_S + 0x38, 1); tw32(AU_S + 0x40, 1);
  for (int i = 0; i < 24; i++) tw8(AU_S + 0x4C + i, 0);  /* 三槽先清 */
  box_slot(0, cx, cy, w, h);
  tw32(AU_L + 0x38, 1); tw32(AU_L + 0x3C, 7);   /* id=7 */
  tw8(AU_L + 0x40, 2);   /* 默认类型2 (脸框): 原始面积语义不变,
                            眼框用例自己改类型1 */
  tw16(AU_L + 0x42, cx * 384 / 6048); tw16(AU_L + 0x44, cy * 256 / 4024); }
static void eye(void) { tw8(AU_L + 0x40, 1); }  /* L 条目0 类型1 */
static void subject(int on)
{ if (on) box(3024, 2012, 1200, 1200);   /* 5.9% 面积, 过 1/2 档 */
  else { tw8(AU_S + 0x10, 0); tw32(AU_S + 0x38, 0); } }
static void lbox(int w, int h, int x1, int y1, int x2, int y2)
{ tw8(AU_AFPKT + 0x44, 4); tw16(AU_AFPKT + 0x90, w);
  tw16(AU_AFPKT + 0x92, h); tw16(AU_AFPKT + 0x94, x1);
  tw16(AU_AFPKT + 0x96, y1); tw16(AU_AFPKT + 0x98, x2);
  tw16(AU_AFPKT + 0x9A, y2); }
static void mq(unsigned v) { tw8(AU_MSG + 0x4D, v); }
static void keys(unsigned v) { tw32(AU_INPUT, v); }
/* v16 点按: 按 60ms 松 80ms (人手量级; 连着点边沿隔 140ms,
 * 过 120ms 去抖窗). 精确时序用例自己逐 tick 摆 */
static void tap(unsigned b) { keys(b); run(60); keys(0); run(80); }
#define T_AFON 0x00200000u
#define T_AFON_V 0x00100000u   /* 竖拍 AF-ON */

int main(void)
{
  reset(); assert(tick(20) == 0 && !n_release && !logn);

  /* 陷阱持续: 首次已合焦直接拍 (Z7II); 停焦平面只一组;
   * 失焦 150ms 再武装; 请求逐字节 */
  reset(); arm_trap(); mq(0); run(300); assert(n_release == 1);
  assert(((unsigned char *)last_req)[1] == 0 && last_req[3] == 1 &&
         last_req[4] == 1);
  assert(strstr(LOG, "ARM mode=1") && strstr(LOG, "mqhist"));
  run(4000); assert(n_release == 1);
  mq(2); run(100); mq(0); run(400); assert(n_release == 1); /* 失焦<150 */
  mq(2); run(200); mq(0); run(300); assert(n_release == 2);
  /* 抖动: 合焦带 60ms 非零闪烁不重触发; 失焦 60ms 0 脉冲不拍 */
  run(1200);
  for (int i = 0; i < 20; i++) { mq(2); run(60); mq(0); run(440); }
  assert(n_release == 2);
  reset(); arm_trap();
  for (int i = 0; i < 10; i++) { mq(0); run(60); mq(2); run(300); }
  assert(!n_release);
  /* 回放不吃冷却 */
  reset(); arm_trap(); mq(0); run(300); assert(n_release == 1);
  gui(2); run(4000); gui(1); mq(5); run(100); mq(0); run(300);
  assert(n_release == 1 && S.phase == AU_PH_COOL);

  /* v15 启动方式两档 + 旧配置映射 (不用删配置): 0 持续
   * (含旧半按/v10-v14 的 0) / 旧 2 任一/3 持续/坏值退默认
   * 持续 -- 不按键照拍; 1 AF-ON 原样保留 (下段深测).
   * 持续档半按/AF-ON (含竖拍/10PIN 位) 任一位 = 取消且不拍,
   * 冷却里同样; 上膛过渡期一直按住半按, 进等待第一 tick
   * 就取消 (与自动同门) */
  { static const int OLD[5] = {0, 2, 3, 4, 255};
    for (int i = 0; i < 5; i++) {
      reset(); SET[0] = OLD[i]; arm_trap(); mq(0); run(500);
      assert(n_release == 1 && S.set[0] == 0);  /* 没按键照拍 */
      assert(strstr(LOG, "START src=continuous"));
      assert(strstr(LOG, "src=continuous dist="));
    } }
  /* v16 AF-ON 点按开关 (用户决定: 按住会抖, 点的; 半按彻底
   * 取消): 没点不拍 / 点一下松开照拍 / 不连发 / 再点暂停 /
   * 再点恢复 (不失焦也能再拍) */
  reset(); SET[0] = 1; arm_trap();
  assert(S.set[0] == 1);                        /* 旧 AF-ON 原样 */
  assert_hud("陷阱对焦 点按AF-ON", "Trap focus: press AF-ON");
  mq(0); run(2000);
  assert(!n_release && MODE == 1 && !S.trap_active); /* 没点不触发 */
  assert(!strstr(LOG, "START src="));
  tap(T_AFON);                                  /* 点一下已松开 */
  assert(n_release == 1 && MODE == 1 && S.trap_active);
  assert_hud("陷阱对焦检测中", "Trap focus: detecting");
  assert(strstr(LOG, "tstart=1") && strstr(LOG, "START src=afon"));
  assert(strstr(LOG, "src=afon dist="));
  run(4000); assert(n_release == 1 && MODE == 1); /* 松着手不连发 */
  mq(2); run(300); mq(0); run(500); assert(n_release == 2);
  /* 检测中失焦 150ms 自动再武装, 不用再点 */
  tap(T_AFON);                                  /* 再点: 暂停 */
  assert(!S.trap_active && MODE == 1);
  assert_hud("陷阱对焦已暂停", "Trap focus paused");
  assert(strstr(LOG, "STOP src=afon"));
  mq(2); run(300); mq(0); run(2000);
  assert(n_release == 2 && MODE == 1);          /* 暂停中合焦也不拍 */
  tap(T_AFON_V);                                /* 竖拍 AF-ON 恢复 */
  assert(n_release == 3 && S.trap_active && MODE == 1);
  /* 还合着焦能再拍 (停再开清失焦账, 承 v15 松开再按) */
  run(1400); assert(n_release == 3);            /* 恢复后仍不连发 */
  /* 合焦确认从零: 检测中已合焦 60ms 时点停, 再点开不许借旧
   * 计时立刻拍, 必须重新满 100ms (与持续档首次同) */
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  mq(0); run(60); tap(T_AFON);                  /* 暂停 (计时作废) */
  assert(!n_release && !S.trap_active);
  keys(T_AFON); tick(20); keys(0);              /* 点开边沿 */
  assert(S.trap_active && !n_release);
  run(60); assert(!n_release);                  /* 确认未满 */
  run(40); assert(n_release == 1);              /* 满 100ms 拍 */
  /* 长按只翻一次: 按住 2s 一句提示, 按住合焦拍一组不连发,
   * 松开不影响; 再长按只暂停一次, 不反复翻转 */
  reset(); SET[0] = 1; arm_trap(); mq(2);
  { int hud0 = n_hud; keys(T_AFON); run(2000);
    assert(S.trap_active && n_hud == hud0 + 1);
    mq(0); run(500); assert(n_release == 1);
    run(3000); assert(n_release == 1 && S.trap_active);
    keys(0); run(200); assert(S.trap_active);   /* 松开什么都不做 */
    hud0 = n_hud; keys(T_AFON); run(2000);
    assert(!S.trap_active && n_hud == hud0 + 1);
    keys(0); run(500); assert(!S.trap_active && n_release == 1); }
  /* 抖动: 边沿后 120ms 内的新边沿不翻, 抖完按住不松过了窗
   * 也不补翻; 之后真点按照常 */
  reset(); SET[0] = 1; arm_trap(); mq(2);
  keys(T_AFON); tick(20); keys(0); tick(20);
  keys(T_AFON); tick(20);                       /* 40ms 后又来边沿 */
  assert(S.trap_active);
  run(500); assert(S.trap_active);              /* 按住不补翻 */
  keys(0); run(200); tap(T_AFON);
  assert(!S.trap_active && MODE == 1);
  /* 抖动串 (每 40ms 一条边沿, 拖过一个窗) 也只翻一次 */
  reset(); SET[0] = 1; arm_trap(); mq(2);
  for (int i = 0; i < 6; i++) { keys(T_AFON); tick(20); keys(0); tick(20); }
  assert(S.trap_active && MODE == 1);
  run(300); tap(T_AFON); assert(!S.trap_active);
  /* 上膛过渡期一直按住 AF-ON: 不算点按, 松开再点才开始 */
  reset(); SET[0] = 1; keys(T_AFON); arm_trap(); mq(0); run(1000);
  assert(!n_release && !S.trap_active && MODE == 1);
  keys(0); run(200); tap(T_AFON); assert(n_release == 1);
  /* 冷却里点停当场停 (冷却走完合焦也不拍); 冷却里点开,
   * 走完就检测 (还合着焦再拍, 失焦账点开时已清) */
  reset(); SET[0] = 1; arm_trap(); mq(0); tap(T_AFON);
  assert(n_release == 1 && S.phase == AU_PH_COOL);
  tap(T_AFON); assert(!S.trap_active);
  mq(2); run(1500); mq(0); run(1000);
  assert(n_release == 1 && MODE == 1);
  reset(); SET[0] = 1; arm_trap(); mq(0); tap(T_AFON);
  assert(n_release == 1 && S.phase == AU_PH_COOL);
  tap(T_AFON); tap(T_AFON);                     /* 冷却内停又开 */
  assert(S.trap_active && S.phase == AU_PH_COOL);
  run(2000); assert(n_release == 2 && MODE == 1);
  /* 恢复期 (长曝光等回闲) 点停照样算; 回闲后暂停不拍, 点开再拍 */
  reset(); SET[0] = 1; cb_mode = 2; arm_trap(); mq(0); tap(T_AFON);
  assert(n_release == 1 && S.phase == AU_PH_RECOVER);
  tap(T_AFON); assert(!S.trap_active && MODE == 1);
  tw8(T_CAPST + 1, 0); cb_mode = 1; run(2000);
  assert(n_release == 1 && MODE == 1);
  tap(T_AFON); run(500); assert(n_release == 2);
  /* 配置瞬变确认期点按不丢 (共同门在配置门前) */
  reset(); SET[0] = 1; arm_trap(); mq(2);
  tw8(AU_MSG + 0x45, 2); run(100); tap(T_AFON);
  assert(S.trap_active && MODE == 1);
  tw8(AU_MSG + 0x45, 0); mq(0); run(500); assert(n_release == 1);
  /* 回放里点的不算; 回取景状态原样 */
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  gui(2); tap(T_AFON); gui(1); run(200);
  assert(S.trap_active && MODE == 1);
  /* 半按彻底取消, 任何阶段只取消不能启动: 等点按 / 检测中 /
   * 暂停 / 冷却 / 恢复; 全按同取消 (原厂照拍) */
  reset(); SET[0] = 1; arm_trap(); mq(0);
  keys(0x80000000u); tick(20);
  assert(MODE == 0 && !n_release && strstr(LOG, "key=half"));
  assert_hud("陷阱对焦已解除", "Trap focus off");
  keys(0); run(1000); assert(!n_release);       /* 不自重武装 */
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  assert(S.trap_active); keys(0x80000000u); tick(20);
  assert(MODE == 0 && !n_release);
  assert_hud("陷阱对焦已解除", "Trap focus off");
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON); tap(T_AFON);
  assert(!S.trap_active); keys(0x80000000u); tick(20);
  assert(MODE == 0 && !n_release);              /* 暂停中半按也彻底取消 */
  reset(); SET[0] = 1; arm_trap(); mq(0); tap(T_AFON);
  assert(n_release == 1 && S.phase == AU_PH_COOL);
  keys(0x80000000u); tick(20); assert(MODE == 0);
  reset(); SET[0] = 1; cb_mode = 2; arm_trap(); mq(0); tap(T_AFON);
  assert(S.phase == AU_PH_RECOVER);
  keys(0x80000000u); tick(20); assert(MODE == 0);
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  keys(0x40000000u); tick(20);
  assert(MODE == 0 && !n_release && strstr(LOG, "key=full"));
  /* 拍摄中半按: tick 锁存, 组不打断, 组后兑现取消 (合成
   * CAPTURE 阶段直测 -- host worker 同步跑, 真机 tick 100ms
   * 采样, 这里也按 100ms 摆) */
  reset(); arm_trap(); S.phase = AU_PH_CAPTURE;
  keys(0x80000000u); tick(100); assert(S.cancel_key == 1 && MODE == 1);
  keys(0); S.phase = AU_PH_COOL; S.phase_ms = NOW; S.cool_ms = 1000;
  tick(20);
  assert(MODE == 0 && strstr(LOG, "key=half")); /* 已松手也兑现+记对键 */
  assert_hud("陷阱对焦已解除", "Trap focus off");
  /* 拍摄中点 AF-ON: 不掐曝光不取消, 奇偶锁存组后暂停;
   * 点两次净零; 点开还按着进拍摄不误认新点按; 同组半按优先;
   * 锁存撞照片查看留着, 回取景兑现 */
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  S.phase = AU_PH_CAPTURE;
  keys(T_AFON); tick(100); keys(0); tick(100);
  assert(S.trap_active && !S.cancel_key && (S.afon & 2));
  S.phase = AU_PH_COOL; S.phase_ms = NOW; S.cool_ms = 1000; tick(20);
  assert(!S.trap_active && MODE == 1);
  assert_hud("陷阱对焦已暂停", "Trap focus paused");
  mq(0); run(2000); assert(!n_release);
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  S.phase = AU_PH_CAPTURE;
  keys(T_AFON); tick(100); keys(0); tick(100);
  keys(T_AFON_V); tick(100); keys(0); tick(100);  /* 两下 (含竖拍) */
  assert(!(S.afon & 2) && !S.cancel_key);
  S.phase = AU_PH_COOL; S.phase_ms = NOW; S.cool_ms = 1000; tick(20);
  assert(S.trap_active && MODE == 1);           /* 净零, 不粘键 */
  reset(); SET[0] = 1; arm_trap(); mq(2);
  keys(T_AFON); run(100); assert(S.trap_active);  /* 点开还按着 */
  S.phase = AU_PH_CAPTURE; tick(100); tick(100); tick(100);
  assert(!(S.afon & 2) && !S.cancel_key);
  keys(0); tick(100);
  S.phase = AU_PH_COOL; S.phase_ms = NOW; S.cool_ms = 1000; tick(20);
  assert(S.trap_active && MODE == 1);           /* 没被自己暂停 */
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  S.phase = AU_PH_CAPTURE;
  keys(T_AFON); tick(100); keys(0x80000000u); tick(100); keys(0);
  assert((S.afon & 2) && S.cancel_key == 1);
  S.phase = AU_PH_COOL; S.phase_ms = NOW; S.cool_ms = 1000; tick(20);
  assert(MODE == 0);                            /* 半按优先于点按 */
  assert_hud("陷阱对焦已解除", "Trap focus off");
  reset(); SET[0] = 1; arm_trap(); mq(2); tap(T_AFON);
  S.phase = AU_PH_CAPTURE;
  keys(T_AFON); tick(100); keys(0); tick(100);
  S.phase = AU_PH_COOL; S.phase_ms = NOW; S.cool_ms = 1000;
  gui(2); tick(100); assert(S.trap_active && (S.afon & 2));
  gui(1); tick(20); assert(!S.trap_active && MODE == 1);
  { static const unsigned K[5] = {0x80000000u, 0x20000000u,
                                  0x08000000u, 0x00200000u, 0x00100000u};
    for (int i = 0; i < 5; i++) {
      reset(); arm_trap(); mq(0); keys(K[i]); tick(20);
      assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=4"));
      assert_hud("陷阱对焦已解除", "Trap focus off");
      keys(0); run(600); assert(!n_release);    /* 取消了不自重武装 */
    } }
  reset(); arm_trap(); mq(0); run(300); assert(n_release == 1);
  assert(S.phase == AU_PH_COOL);
  keys(0x80000000u); tick(20); assert(MODE == 0); /* 冷却里半按也取消 */
  reset(); tw8(AU_MSG + 0x45, 0); tw8(AU_MSG + 0x44, 1); gui(1);
  keys(0x80000000u); MODE = 1; run(1400);
  assert(MODE == 0 && !n_release);              /* 按住半按上不了膛 */
  /* 全按解除 (原厂照拍) / 菜单 / 视频 */
  reset(); arm_trap(); keys(0x40000000u); tick(20); assert(MODE == 0);
  reset(); arm_trap(); gui(0); tick(20); assert(MODE == 0);
  reset(); arm_trap(); tw8(AU_CTX, 1); tick(20); assert(MODE == 0);
  /* 陷阱 MF-only (2026-12-18 用户决定, 与 Z7II 不同):
   * AF-S/AF-C 上膛即拒+具体文案+零释放; MF 正常; 中途切 AF 解除 */
  for (int fm = 1; fm <= 2; fm++) {
    reset(); tw8(AU_MSG + 0x45, fm); tw8(AU_MSG + 0x44, 6);
    gui(1); MODE = 1; run(3200); mq(0); run(400);  /* 含配置确认期 */
    assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=13"));
    assert_hud("陷阱对焦需要手动对焦", "Trap focus needs manual focus");
  }
  reset(); arm_trap();
  assert_hud("陷阱对焦持续检测中", "Trap focus: continuous detection");
  mq(0); run(300); assert(n_release == 1);       /* MF 照常拍 */
  reset(); arm_trap(); tw8(AU_MSG + 0x45, 2); run(100);
  assert(MODE == 1);                    /* 确认期内不解除 */
  run(2400);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=13"));
  assert_hud("陷阱对焦需要手动对焦", "Trap focus needs manual focus");

  /* 连拍张数各档 1/2/3/4/5/10/20 准确 */
  { static const int F[7] = {1,2,3,4,5,10,20};
    for (int i = 0; i < 7; i++) {
      reset(); SET[1] = i; arm_trap(); mq(0); run(400);
      assert(n_release == F[i]);
    } }
  /* 设置 fail-closed, 逐个说具体话; 同开按 释放>自拍>包围 */
  reset(); settings[0x208] = 1; gui(1); MODE = 1; run(400);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=14"));
  assert_hud("请用单张拍摄模式", "Set single-frame release");
  reset(); settings[7] = 1; gui(1); MODE = 1; run(400);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=15"));
  assert_hud("请关闭自拍", "Turn off self-timer");
  reset(); settings[0x56B] = 1; gui(1); MODE = 1; run(400);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=16"));
  assert_hud("请关闭包围曝光", "Turn off bracketing");
  reset(); settings[0x208] = 1; settings[7] = 1; settings[0x56B] = 1;
  gui(1); MODE = 1; run(400);
  assert(MODE == 0 && strstr(LOG, "DISARM r=14"));   /* 先说单张 */
  assert_hud("请用单张拍摄模式", "Set single-frame release");
  reset(); settings[7] = 1; settings[0x56B] = 1;
  gui(1); MODE = 1; run(400);
  assert(MODE == 0 && strstr(LOG, "DISARM r=15"));
  /* v12: ret=30 三下不解除 (旧版约三秒锤完就退); 连续拒满
   * 60s 才解除+具体话. 曝光超时进恢复, 不直接解除 (详测在后) */
  reset(); release_ret = 30; arm_trap(); mq(0); run(12000);
  assert(MODE == 1 && n_release >= 2);
  assert_hud("相机未拍稍后重试", "Shot refused, will retry");
  run(150000); assert(MODE == 0);
  assert_hud("相机一直拒绝拍摄", "Camera keeps refusing shots");
  reset(); cb_mode = 0; arm_trap(); mq(0); run(300);
  assert(n_release == 1 && strstr(LOG, "CAPTIMEOUT"));
  assert(MODE == 1);                    /* 已回闲: 恢复后继续, 不退 */

  /* 自动: 主体检测档位 (1200x1200=5.9%: 1/2 拍, 3/4/5 不拍) */
  for (int g = 1; g <= 5; g++) {
    reset(); SET[2] = g; arm_auto(); subject(1); mq(0); run(600);
    assert(n_release == (g <= 2 ? 3 : 0));
  }
  /* 上膛文案只报状态 (v8 用户决定, 不写解除方式) */
  reset(); arm_auto();
  assert_hud("自动拍摄已上膛", "Auto capture armed");
  /* 都关拒绝开启 (17) */
  reset(); SET[2] = 0; SET[3] = 0; tw8(AU_MSG + 0x45, 2);
  tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 2); gui(1); MODE = 2;
  run(200); assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=17"));
  assert_hud("请开启主体检测或运动", "Enable subject or motion");
  /* 主体开着的对焦配置逐项具体话: 18 需AF / 19 区域 / 20 检测 */
  reset(); tw8(AU_MSG + 0x45, 0); tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 2);
  gui(1); MODE = 2; run(3200);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=18"));
  assert_hud("主体检测需要自动对焦", "Subject detection needs AF");
  reset(); tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 1); tw8(AU_DETECT, 2);
  gui(1); MODE = 2; run(3200);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=19"));
  assert_hud("请用自动区域或宽区域AF", "Set auto-area or wide-area AF");
  reset(); tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 0);
  gui(1); MODE = 2; run(3200);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=20"));
  assert_hud("请开启人脸人眼检测", "Turn on face/eye detection");
  /* 中途关检测: 每 tick 共同门同样解除+同提示 */
  reset(); arm_auto(); tw8(AU_DETECT, 0); run(100);
  assert(MODE == 2); run(2400);         /* 确认满才解除 */
  assert(MODE == 0 && strstr(LOG, "DISARM r=20"));
  assert_hud("请开启人脸人眼检测", "Turn on face/eye detection");
  /* 目标区域: 中央框全档过; 左上框只全画面 */
  for (int a = 0; a < 3; a++) {
    reset(); SET[5] = a; arm_auto(); box(700, 600, 1200, 1200);
    mq(0); run(600); assert(n_release == (a == 0 ? 3 : 0));
    reset(); SET[5] = a; arm_auto(); subject(1); mq(0); run(600);
    assert(n_release == 3);
  }
  /* 触发间隔: 条件一直满足, 5s 后再拍 (不要求离开); 0s 立即轮 */
  reset(); arm_auto(); subject(1); mq(0); run(600);
  assert(n_release == 3); run(3000); assert(n_release == 3);
  run(3000); assert(n_release == 6);
  reset(); SET[7] = 0; arm_auto(); subject(1); mq(0); run(1500);
  assert(n_release >= 6);
  /* 未合焦时: 不拍摄=500ms 放弃不拍; 仍然拍摄=照拍; 中途合焦即拍 */
  reset(); SET[8] = 0; arm_auto(); subject(1); mq(5); run(4000);
  assert(!n_release && MODE == 2);
  mq(0); run(2000); assert(n_release == 3);
  reset(); SET[8] = 1; arm_auto(); subject(1); mq(5); run(1200);
  assert(n_release == 3);
  /* 自动连拍张数/半按解除 */
  reset(); SET[6] = 5; arm_auto(); subject(1); mq(0); run(600);
  assert(n_release == 10);
  reset(); arm_auto(); keys(0x80000000u); tick(20); assert(MODE == 0);
  assert_hud("自动拍摄已解除", "Auto capture off");
  assert(strstr(LOG, "key=half"));
  reset(); arm_auto(); keys(0x00200000u); tick(20); assert(MODE == 0);
  assert_hud("自动拍摄已解除", "Auto capture off");
  assert(strstr(LOG, "key=afon"));

  /* ---- 眼框有效面积 (2026-12-18 真机日志后定版: 只做加法) ---- */
  /* 远距眼框 62x62 类型1 检测档2: 有效 3844*25=96100, 仍不过
   * 1 档 608000 -- 远距本就不该拍, 估计不许把门槛偷偷降没.
   * 菜单解除时 GATE 总结必须落卡 (LOG 是 worker 落卡缓冲) */
  reset(); arm_auto(); box(3024, 2012, 62, 62); eye(); mq(0); run(600);
  assert(!n_release && S.cur_box == 3844 && S.cur_eff == 96100);
  assert(S.dg_maxbox == 3844 && S.dg_maxeff == 96100 && S.dg_gate[2] > 0);
  assert(strstr(LOG, "tstart=0 sub=1 mot=0 spd=2 tarea=0 wait=2 unf=1"));
  gui(0); run(100);
  assert(MODE == 0 &&
         strstr(LOG, "GATE maxbox=3844 maxeff=96100 min=608000"));
  assert(strstr(LOG, " cond=0 focus=0 skip=0 g1=") && strstr(LOG, " g3="));
  subject(0); gui(1); MODE = 2; run(800);        /* 再上膛计数清零 */
  assert(S.phase == AU_PH_WAIT && !S.dg_maxbox && !S.dg_maxeff);
  /* 近距眼框 180x180 类型1: 32400*25=810000 过 1 档能拍 */
  reset(); arm_auto(); box(3024, 2012, 180, 180); eye(); mq(0); run(600);
  assert(n_release == 3);
  assert(strstr(LOG, "boxa=32400 eff=810000 min=608000 slot=0"));
  /* 真机回归 (AUTO.LOG): box0 小眼框 + L count=1 + S 个数 1,
   * 另有槽是大框在过门, 拍了 3 组+13 组. 三槽取最大必须保持,
   * 按个数限框会把能拍的改坏. 类型4 (真机 TRIG 见过) 排除
   * x25 遮掩, 纯靠原始最大框过门 */
  reset(); arm_auto(); box(3205, 1859, 228, 228); tw8(AU_L + 0x40, 4);
  box_slot(1, 3024, 2012, 1000, 1000); mq(0); run(600);
  assert(n_release == 3);
  assert(strstr(LOG, "boxa=1000000 eff=1000000 min=608000 slot=1 scnt=1"));
  /* 脸框先出现后变小眼框: 锁存保持, 眼框阶段照拍 */
  reset(); SET[8] = 0; arm_auto(); box(3024, 2012, 900, 900);
  mq(5); run(60);                                /* 锁存 810000, 未稳满 */
  box(3024, 2012, 62, 62); eye(); mq(0); run(400);
  assert(n_release == 3 && strstr(LOG, "boxa=3844 eff=810000"));
  /* 状态3 丢失 >500ms 清锁存: 同一只小眼框回来不许借旧脸 */
  reset(); arm_auto(); box(3024, 2012, 900, 900); run(60);
  subject(0); run(700);
  box(3024, 2012, 62, 62); eye(); mq(0); run(600);
  assert(!n_release && S.cur_eff == 96100);
  /* 主体 id 变化清锁存 (换人不借上一个人的脸) */
  reset(); arm_auto(); box(3024, 2012, 900, 900); run(60);
  box(3024, 2012, 62, 62); eye(); tw32(AU_L + 0x3C, 8); mq(0); run(600);
  assert(!n_release && S.cur_eff == 96100);
  /* 检测档1 (仅人脸): 小框不是眼框, 不放大 */
  reset(); arm_auto(); tw8(AU_DETECT, 1);
  box(3024, 2012, 180, 180); eye(); mq(0); run(600);
  assert(!n_release && S.cur_eff == 32400);
  /* 门计数: 无主体 g1 / 区域 g2 / 运动 g4 / 准入 adm / 放弃 skip */
  reset(); arm_auto(); run(200); assert(S.dg_gate[0] > 0);
  reset(); SET[5] = 1; arm_auto(); box(700, 600, 1200, 1200);
  mq(0); run(300); assert(!n_release && S.dg_gate[1] > 0);
  reset(); SET[2] = 0; SET[3] = 1; arm_auto(); mq(0); run(500);
  assert(!n_release && S.dg_gate[3] > 0);       /* 无帧运动不成立 */
  reset(); arm_auto(); subject(1); tw32(AU_SLOT, 1); mq(0); run(600);
  assert(!n_release && S.dg_adm > 0 && S.dg_focus >= 1 && S.dg_cond > 0);
  reset(); SET[8] = 0; arm_auto(); subject(1); mq(5); run(2000);
  assert(!n_release && S.dg_skip > 0);
  gui(0); run(100);
  assert(MODE == 0 && strstr(LOG, " GATE maxbox=1440000"));

  /* 运动=画面差分 (2026-12-18): 没主体框照样触发 (升级意义);
   * 右移 160px/s 只中任意/右 */
  for (int dir = 1; dir <= 5; dir++) {
    reset(); SET[2] = 0; SET[3] = dir; SET[4] = 2; SET[6] = 0;
    arm_auto(); subject(0); mq(0); scene(32, 96, 160, 0); run(1500);
    assert(n_release == (dir == 1 || dir == 3 ? 1 : 0));
  }
  /* 纯运动不查对焦模式/区域 (MF 单点, 探针帧都在); 主体开着仍查 */
  reset(); SET[2] = 0; SET[3] = 3; SET[6] = 0;
  tw8(AU_MSG + 0x45, 0); tw8(AU_MSG + 0x44, 1); gui(1); MODE = 2;
  run(800); assert(S.phase == AU_PH_WAIT);
  mq(0); scene(32, 96, 160, 0); run(1500); assert(n_release == 1);
  assert(strstr(LOG, "moch=") && strstr(LOG, "modt="));
  reset(); SET[2] = 1; SET[3] = 3;
  tw8(AU_MSG + 0x45, 0); tw8(AU_MSG + 0x44, 1); gui(1); MODE = 2;
  run(3200); assert(MODE == 0);
  /* 静止画面 / 无帧 (宿主未接入) / 慢于档 不拍 */
  reset(); SET[2] = 0; SET[3] = 1; arm_auto(); mq(0);
  scene(160, 96, 0, 0); run(3000); assert(!n_release);
  reset(); SET[2] = 0; SET[3] = 1; arm_auto(); mq(0);
  run(3000); assert(!n_release && MODE == 2);   /* scene_on=0 fail-closed */
  reset(); SET[2] = 0; SET[3] = 1; SET[4] = 4; arm_auto(); mq(0);
  scene(32, 96, 160, 0); run(1500); assert(!n_release);
  /* 主体 AND 运动: 框太小不拍; 框够大+动拍; 框够大静止不拍.
   * 差分与框互不定位 (Z7II 同), 框在中央、亮块在别处动也成立 */
  reset(); SET[2] = 5; SET[3] = 1; arm_auto(); subject(1); mq(0);
  scene(32, 96, 160, 0); run(1500); assert(!n_release);
  reset(); SET[2] = 1; SET[3] = 1; SET[6] = 0; arm_auto(); subject(1);
  mq(0); scene(32, 16, 160, 0); run(1500); assert(n_release == 1);
  reset(); SET[2] = 1; SET[3] = 1; arm_auto(); subject(1); mq(0);
  scene(160, 96, 0, 0); run(2000); assert(!n_release);
  /* 速度档: 2.4s 穿画面过档1-3 不过 4/5 */
  for (int sp = 0; sp < 5; sp++) {
    reset(); SET[2] = 0; SET[3] = 3; SET[4] = sp; SET[6] = 0;
    arm_auto(); mq(0); scene(32, 96, 160, 0); run(1500);
    assert(n_release == (sp <= 2 ? 1 : 0));
  }
  /* 运动关/未上膛/陷阱: 零 lv acquire */
  reset(); scene(32, 96, 160, 0); run(500); assert(!n_lv_acq);
  reset(); arm_auto(); subject(1); mq(0); scene(32, 96, 160, 0);
  run(600); assert(n_release == 3 && !n_lv_acq);  /* 主体版不碰画面 */
  reset(); arm_trap(); scene(32, 96, 160, 0); mq(0); run(600);
  assert(!n_lv_acq);
  /* 武装超时 / 长武装不刷日志 / 互斥换模式 */
  reset(); arm_trap(); NOW += 7200000u; tick(20);
  assert(MODE == 1);                    /* v12: 无武装总上限 (旧 30 分钟删) */
  mq(0); run(300); assert(n_release == 1);
  reset(); arm_trap(); unsigned n0 = logn; run(60000); assert(logn == n0);
  reset(); arm_trap(); MODE = 2; tw8(AU_MSG + 0x45, 2);
  tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 2); run(1000);
  assert(S.phase == AU_PH_WAIT && S.mode == 2);

  /* lv 生命周期: 上膛才装钩/冷却保持/解除卸钩+stats/失败解除 */
  reset(); SET[2] = 0; SET[3] = 3; SET[6] = 0; SET[7] = 1;
  arm_auto(); assert(n_lv_acq == 1 && FLV_on && S.lv_on);
  mq(0); scene(32, 96, 160, 0); run(1500);
  assert(n_release == 1 && n_lv_acq == 1 && FLV_on);  /* 冷却不卸 */
  gui(0); run(300);                                    /* 菜单解除 */
  assert(MODE == 0 && !FLV_on && n_lv_rel == 1);
  assert(strstr(LOG, "LV rc=0 step=4 div=1") &&
         strstr(LOG, "LVSTATS entries=") && strstr(LOG, "invalid=0"));
  gui(1); MODE = 2; run(800);                          /* 再上膛能再装 */
  assert(S.phase == AU_PH_WAIT && n_lv_acq == 2 && FLV_on);
  /* release 撞锁: 链吊住, 下拍 worker 清掉 */
  FLV_rel_busy = 2; gui(0); run(600);
  assert(!FLV_on && !S.lv_rel && n_lv_rel == 2);
  /* acquire 失败 (探针同卡 rc=3 / 别的消费者 rc=1): 解除+HUD,
   * 不拍不假装; 运动关的主体版不受影响 */
  for (int rc = 1; rc <= 3; rc += 2) {
    reset(); FLV_rc = rc; SET[2] = 0; SET[3] = 1;
    tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 2);
    gui(1); MODE = 2; int hud0 = n_hud; run(600);
    assert(MODE == 0 && !n_release && !FLV_on && n_hud > hud0);
    assert(strstr(LOG, rc == 1 ? "LV rc=1" : "LV rc=3"));
    assert_hud("取景画面不可用", "Live view frame unavailable");
  }
  reset(); FLV_rc = 3; arm_auto(); subject(1); mq(0); run(600);
  assert(n_release == 3 && !n_lv_acq);                 /* 主体版不碰 lv */

  /* ---- v11 模拟按键 ---- */
  /* 合焦整组: 半按整组按住, 每张一个全按脉冲, 零直接请求;
   * 自己半按不取消自己 (先 CAPTURE 后按键) */
  reset(); key_residual = 1; arm_auto(); subject(1); mq(0); run(600);
  assert(n_key == 3 && !n_direct && MODE == 2);
  { static const unsigned W[][2] = {{0x11,1},{0x22,1},{0x22,0},
      {0x22,1},{0x22,0},{0x22,1},{0x22,0},{0x11,0}};
    assert(n_edges == 8);
    for (int i = 0; i < 8; i++)
      assert(edges[i][0] == W[i][0] && edges[i][1] == W[i][1]); }
  assert(strstr(LOG, "KEYFOCUS") && strstr(LOG, "KEYFRAME i=2"));
  assert(strstr(LOG, "pressed hold=200 gap=700"));
  assert(!tm8(T_CAPST + 1) && !tm8(T_CAPST + 8) && !tm8(T_CAPST + 0xE));
  assert(edges_t[2] - edges_t[1] == 200);       /* 固定持有 */
  assert(edges_t[3] - edges_t[1] == 700 && edges_t[5] - edges_t[3] == 700);
  assert(S.total == 3 && !S.fails);             /* 忙不动也拍满三张 */
  /* 松键残留遮罩: 残留半按位不解除不触发, 干净后用户半按照常取消 */
  run(200); assert(MODE == 2 && n_key == 3);  /* 残留位还在, 没被取消 */
  keys(0); tick(20);
  keys(0x80000000u); tick(20); assert(MODE == 0);
  /* 未合焦不拍摄: 半按 500ms 松键放弃, 零全按; 仍然拍摄:
   * 超时松半按退直接请求整组 (字面承诺), 零全按 */
  reset(); SET[8] = 0; arm_auto(); subject(1); mq(5); run(600);
  assert(!n_release && S.dg_skip >= 1 && !tm32(T_SW + 0x14));
  for (int i = 0; i < n_edges; i++) assert(edges[i][0] == 0x11);
  reset(); SET[8] = 1; arm_auto(); subject(1); mq(5); run(600);
  assert(n_direct == 3 && !n_key && strstr(LOG, "KEYFIRE direct"));
  for (int i = 0; i < n_edges; i++) assert(edges[i][0] == 0x11);
  /* 每组前复查: 上膛后拨连拍/自拍/包围, 触发时解除+具体话, 零按键 */
  reset(); arm_auto(); settings[0x208] = 1; subject(1); mq(0); run(600);
  assert(MODE == 0 && !n_release && !n_edges && strstr(LOG, "DISARM r=14"));
  assert_hud("请用单张拍摄模式", "Set single-frame release");
  reset(); arm_auto(); settings[7] = 1; subject(1); mq(0); run(600);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=15"));
  reset(); arm_auto(); settings[0x56B] = 1; subject(1); mq(0); run(600);
  assert(MODE == 0 && !n_release && strstr(LOG, "DISARM r=16"));
  /* 对焦中用户半按接管: 解除, 不发半按松开 (他正按着), 零照片 */
  reset(); SET[8] = 0; arm_auto(); subject(1); mq(5);
  user_on_half = 100; user_bits = 0x80000000u; run(600);
  assert(!n_release && n_edges == 1 && edges[0][1] == 1);
  run(200); assert(MODE == 0);
  /* v13 真机形态核心: 合焦优先真拒 (不出照片、无信号) 与拍成
   * 分不清 -- 照常全按满组、零失败账、永不因没见忙退出
   * (旧版这里第一张就停, 60s 后自己退出) */
  reset(); key_accept = 0; arm_auto(); subject(1); mq(0); run(8000);
  assert(!n_release && n_full >= 3 && MODE == 2 && !S.fails);
  assert(!tm32(T_SW + 0x14) && !tm32(T_SW + 0x18));
  run(150000);
  assert(!n_release && MODE == 2 && !S.fails && n_full >= 30);
  assert(!tm32(T_SW + 0x14) && !tm32(T_SW + 0x18));
  /* 直接请求退路仍有真信号: 未合焦仍拍 + ret=30 连续拒满
   * 60s 才解除 (拒拍账只剩这一类+id+看门狗) */
  reset(); SET[8] = 1; release_ret = 30; arm_auto(); subject(1);
  mq(5); run(12000);
  assert(MODE == 2 && n_direct >= 2 && !n_full);
  run(150000); assert(MODE == 0);
  assert_hud("相机一直拒绝拍摄", "Camera keeps refusing shots");
  /* 陷阱一字不动: 直接请求, 零边沿 */
  reset(); arm_trap(); mq(0); run(400);
  assert(n_direct == 1 && !n_edges);
  /* 开关 id 不对: 不按键, 真故障进拒拍账, 满 60s 解除 */
  reset(); tw32(T_SW + 4, 0); arm_auto(); subject(1); mq(0); run(150000);
  assert(!n_release && !n_edges && MODE == 0);


  /* ---- v12 退出纪律 (「拍几组后自己退出」逐条) ---- */
  /* 忙永远不退出: 持有残留占 70s (超拒拍解除窗口) 仍上膛,
   * 零失败账, 提示一次; 清掉照常拍 */
  reset(); arm_auto(); tw32(T_SW + 0x14, 1); subject(1); mq(0);
  run(70000);
  assert(MODE == 2 && !n_release && !S.fails);
  assert_hud("相机忙稍后重试", "Camera busy, will retry");
  tw32(T_SW + 0x14, 0); run(3000); assert(n_release == 3);
  /* 准入忙同理: 空闲字节占着 tick 一直等, 不进 worker 不记账 */
  reset(); arm_auto(); subject(1); tw8(T_CAPST + 1, 1); mq(0);
  run(70000); assert(MODE == 2 && !n_release && !S.fails);
  tw8(T_CAPST + 1, 0); run(1000); assert(n_release == 3);
  /* 缓冲跟不上: 拒 20s 后缓过来照常拍, 账清掉不攒到下轮 */
  reset(); key_accept = 0; arm_auto(); subject(1); mq(0); run(20000);
  assert(MODE == 2 && !n_release && !S.fails && n_full >= 6);
  key_accept = 1; run(10000);
  assert(n_release >= 3 && !S.fails && MODE == 2);
  reset(); release_ret = 30; arm_trap(); mq(0); run(20000);
  assert(MODE == 1); release_ret = 0; run(10000);
  assert(S.total == 1 && !S.fails && MODE == 1);
  /* 后半组被吞 (缓冲满, 无信号): 照常按满, 零失败账, 下组照常 */
  reset(); key_limit = 1; arm_auto(); subject(1); mq(0); run(3000);
  assert(n_release == 1 && n_full == 3 && !S.fails && MODE == 2);
  key_limit = 0; run(8000); assert(n_release >= 4 && MODE == 2);
  /* 配置瞬变: 模式闪 0 / 区域闪单点各 500ms 不解除不拍,
   * 恢复照常; 拍后冷却里瞬变同理 (AF 重启形态) */
  reset(); arm_auto(); subject(1); mq(0);
  tw8(AU_MSG + 0x45, 0); run(500); assert(MODE == 2 && !n_release);
  tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 1); run(500);
  assert(MODE == 2 && !n_release);
  tw8(AU_MSG + 0x44, 6); run(1000); assert(n_release == 3);
  tw8(AU_MSG + 0x45, 0); run(800); tw8(AU_MSG + 0x45, 2);
  run(6000); assert(n_release == 6 && MODE == 2);
  /* 换原因不凑时长: 模式不对 1.5s 接区域不对 1.5s 不解除 */
  reset(); arm_auto(); tw8(AU_MSG + 0x45, 0); run(1500);
  tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 1); run(1500);
  assert(MODE == 2); run(1000); assert(MODE == 0);
  assert_hud("请用自动区域或宽区域AF", "Set auto-area or wide-area AF");
  /* 长曝光: 直接请求 20s 等不回闲进恢复+明说等待, 期间
   * AF 消息全乱也不解除; 回闲后按正常节奏继续拍 */
  reset(); cb_mode = 2; arm_trap(); mq(0); run(300);
  assert(S.phase == AU_PH_RECOVER && MODE == 1);
  assert_hud("曝光未结束等待中", "Waiting for exposure to end");
  tw8(AU_MSG + 0x45, 2); run(5000); assert(MODE == 1);
  tw8(AU_MSG + 0x45, 0); tw8(T_CAPST + 1, 0); cb_mode = 1;
  run(1400); mq(2); run(300); mq(0); run(400);
  assert(n_release == 2 && MODE == 1);
  /* v13 按键长曝光: 不等忙字节, 按快门估算等满再下一张.
   * 2s 档 (Tv24=-24) 周期 2000+700; 0.8s 一段也估 (1700);
   * 30s 档向上取整 32s+700. 不进 RECOVER, 不退出 */
  reset(); tw32(0xC24CD9C0u, (unsigned)-24); arm_auto();
  subject(1); mq(0); run(1000);
  assert(n_release == 3 && MODE == 2 && S.phase != AU_PH_RECOVER);
  assert(edges_t[3] - edges_t[1] == 2700 && edges_t[5] - edges_t[3] == 2700);
  assert(strstr(LOG, "pressed hold=200 gap=2700"));
  reset(); SET[6] = 1; tw32(0xC24CD9C0u, 7); arm_auto();
  subject(1); mq(0); run(1000);
  assert(n_release == 2 && edges_t[3] - edges_t[1] == 1700);
  reset(); SET[6] = 0; tw32(0xC24CD9C0u, (unsigned)-118); arm_auto();
  subject(1); mq(0); run(1000);
  assert(n_release >= 1 && strstr(LOG, "gap=32700") && MODE == 2);  /* 间隔<周期: 冷却 0, 等满即下组 */
  /* 组间隔取大: 触发间隔 0s + 2s 快门, 下组不撞曝光;
   * 触发间隔 5s + 快快门, 从末张全按起至少 5s */
  reset(); SET[6] = 0; SET[7] = 0; tw32(0xC24CD9C0u, (unsigned)-24);
  arm_auto(); subject(1); mq(0); run(3000);
  assert(n_full >= 2);
  { unsigned f[8]; int nf = 0;
    for (int i = 0; i < n_edges && nf < 8; i++)
      if (edges[i][0] == 0x22 && edges[i][1]) f[nf++] = edges_t[i];
    assert(nf >= 2 && f[1] - f[0] >= 2700); }
  /* B/Time 明拒: 上膛拒 / 中途拨到 B 触发时拒, 零按键不粘键;
   * 陷阱路径不查 (一字不动) */
  reset(); tw32(0xC24CD9E4u, 1); tw8(AU_MSG + 0x45, 2);
  tw8(AU_MSG + 0x44, 6); tw8(AU_DETECT, 2); gui(1); MODE = 2; run(600);
  assert(MODE == 0 && !n_edges && !n_release);
  assert_hud("自动拍摄不支持B门", "Auto capture: no Bulb/Time");
  reset(); arm_auto(); tw32(0xC24CD9E4u, 1); subject(1); mq(0); run(600);
  assert(MODE == 0 && !n_edges && !n_release);
  assert_hud("自动拍摄不支持B门", "Auto capture: no Bulb/Time");
  reset(); tw32(0xC24CD9E4u, 1); arm_trap(); mq(0); run(400);
  assert(n_direct == 1 && !n_edges);            /* 陷阱不受 B 门门影响 */
  /* 持有期用户半按接管: 全按已计, 解除, 全按不粘 */
  reset(); arm_auto(); subject(1); mq(0);
  user_on_full = 100; user_bits = 0x80000000u; run(1000);
  assert(n_full == 1 && MODE == 0 && !tm32(T_SW + 0x18));
  /* 真回不来: 恢复上限到才解除, 明说曝光太久 */
  reset(); cb_mode = 2; arm_trap(); mq(0); run(300);
  assert(S.phase == AU_PH_RECOVER);
  NOW += AU_RECOVER_MAX_MS; tick(20);
  assert(MODE == 0);
  assert_hud("曝光太久已解除", "Exposure too long, disarmed");
  /* 恢复中半按照常取消 (不被长曝光绑死) */
  reset(); cb_mode = 2; arm_trap(); mq(0); run(300);
  keys(0x80000000u); tick(20); assert(MODE == 0);
  assert_hud("陷阱对焦已解除", "Trap focus off");
  /* 对焦中照片查看冒出来: 跳过本组不解除 (旧版误判菜单) */
  reset(); SET[8] = 0; arm_auto(); subject(1); mq(5);
  review_on_half = 100; run(1000);
  assert(MODE == 2 && !n_release && !tm32(T_SW + 0x14));
  review_on_half = -1; gui(1); mq(0); run(3000);
  assert(n_release == 3 && MODE == 2);
  /* 视频解除有自己的话 (旧版静默) */
  reset(); arm_auto(); tw8(AU_CTX, 1); tick(20);
  assert(MODE == 0);
  assert_hud("视频模式已解除", "Video mode, disarmed");

  /* ---- 账目场景 (v15 包内日志已整套摘除, 这里的 sink 只在
   * host 编译时存在, 拿格式化账目断言状态机; 真包不写
   * AF.LOG 由 Unicorn 断言. 满/失败 sink 用例同理只证
   * 账目路径不影响拍摄) ---- */
  /* 全链: BOOT 版本/上膛设置/触发/合焦/每张全按/组结局/半按
   * 取消原因, 一轮读得出来; BOOT 只一行 (第二轮上膛不重复) */
  reset(); arm_auto(); subject(1); mq(0); run(1000);
  assert(n_release == 3);
  assert(strstr(LOG, "BOOT v=25 cap=131072"));
  assert(strstr(LOG, "ARM mode=2 frames=3") && strstr(LOG, "unf=1"));
  assert(strstr(LOG, "ARMED mode=2") && strstr(LOG, "TRIG mode=2"));
  assert(strstr(LOG, "KEYFOCUS") && strstr(LOG, "out=1"));
  assert(strstr(LOG, "KEYFRAME i=0 pressed hold=200 gap=700 tv=168"));
  assert(strstr(LOG, "KEYFRAME i=2"));
  assert(strstr(LOG, "GROUP rc=1 shot=3 total=3"));
  keys(0x80000000u); tick(20); keys(0);
  assert(MODE == 0 && strstr(LOG, "DISARM r=4"));
  assert(strstr(LOG, "input=0x80000000") && strstr(LOG, "GATE"));
  { const char *b = strstr(LOG, "BOOT"); assert(b && !strstr(b + 4, "BOOT")); }
  MODE = 2; run(1000);
  { const char *b = strstr(LOG, "BOOT"); assert(!strstr(b + 4, "BOOT")); }
  /* 对焦不成功 + 不拍摄: SKIP 实证行, 零全按, 组结局 rc=-2 */
  reset(); SET[8] = 0; arm_auto(); subject(1); mq(5); run(1000);
  assert(!n_full && !n_release && MODE == 2);
  assert(strstr(LOG, "out=0") && strstr(LOG, "SKIP unfocused foc=500"));
  assert(strstr(LOG, "GROUP rc=-2 shot=0") && !strstr(LOG, "KEYFRAME"));
  /* 未合焦仍然拍摄: 直接退路明记, 每张 CAP/CAPDONE */
  reset(); SET[8] = 1; arm_auto(); subject(1); mq(5); run(1000);
  assert(n_direct == 3 && strstr(LOG, "KEYFIRE direct"));
  assert(strstr(LOG, "CAPDONE2") && strstr(LOG, "GROUP rc=1 shot=3"));
  /* 配置门: 瞬变 pending->ok 不解除; 真切满 2s pending 后
   * DISARM 同码 (r=19 区域) */
  reset(); arm_auto(); tw8(AU_MSG + 0x44, 1); run(800);
  tw8(AU_MSG + 0x44, 6); run(200);
  assert(MODE == 2 && strstr(LOG, "CFG pending r=19"));
  assert(strstr(LOG, "CFG ok r=19"));
  tw8(AU_MSG + 0x44, 1); run(2400);
  assert(MODE == 0 && strstr(LOG, "DISARM r=19"));
  /* 20 张组: 缓冲近满帧间落盘, 一张不丢, 结局行在 */
  reset(); SET[6] = 6; SET[7] = 6; arm_auto(); subject(1); mq(0);
  run(1000);
  assert(n_full == 20 && strstr(LOG, "KEYFRAME i=19"));
  assert(strstr(LOG, "GROUP rc=1 shot=20") && !S.log_dropped);
  /* 忙不退出且有账: 准入字节占着触发被 tick 丢轮 (GATE adm),
   * worker 撞忙走 GROUP rc=-4 的路在 Unicorn/旧用例已证逻辑,
   * 这里证忙期间不解除、清了照拍 */
  reset(); arm_auto(); subject(1); mq(0); tw8(T_CAPST + 1, 1);
  run(3000); assert(MODE == 2 && !n_release);
  tw8(T_CAPST + 1, 0); run(1000); assert(n_release == 3);
  /* 日志满 (sink 回 1): 本机停记, 不再写卡, 拍摄照常不退出 */
  reset(); t_log_rc = 1; arm_auto(); subject(1); mq(0); run(1000);
  assert(n_release == 3 && MODE == 2 && S.log_stop);
  { int n = n_log_append; run(8000);
    assert(n_release >= 6 && n_log_append == n); }
  /* 日志 I/O 失败 (回 2): 本批丢, 不停记不停拍; 恢复后照记 */
  reset(); t_log_rc = 2; arm_auto(); subject(1); mq(0); run(1000);
  assert(n_release == 3 && MODE == 2 && !S.log_stop && !logn);
  t_log_rc = 0; run(8000);
  assert(n_release >= 6 && strstr(LOG, "GROUP rc=1"));

  /* v18 宽 L 目标区 = L 框: 快照换算/边角/菜单档不生效/无效
   * 不触发/移框清历史; 自动区域中央三档回归 */
  reset(); S.set[AU_SET_AREA] = 0;            /* 菜单全画面 */
  tw8(AU_MSG + 0x44, 4); lbox(6048, 4024, 0, 0, 2016, 1341);
  au_area_snapshot(&S);
  assert(S.tarea_wide && S.tarea_valid);
  assert(S.tarea_box[0] == 0 && S.tarea_box[1] == 0 &&
         S.tarea_box[2] == 128 && S.tarea_box[3] == 86);
  assert(au_in_area(&S, 64, 40) && !au_in_area(&S, 192, 128));
  assert(!au_in_area(&S, 128, 40) && !au_in_area(&S, 64, 86));
  /* 移框清运动历史 (重心不跨区) */
  S.mo_valid = 1; S.hist_n = 5; S.mo_ok = 1;
  lbox(6048, 4024, 4032, 2683, 6048, 4024); au_area_snapshot(&S);
  assert(S.tarea_box[0] == 256 && S.tarea_box[2] == 384 &&
         S.tarea_box[3] == 256);
  assert(!S.mo_valid && !S.hist_n && !S.mo_ok);
  assert(au_in_area(&S, 320, 220) && !au_in_area(&S, 64, 40));
  /* DX 平面宽高随包走, x/y 分开算 */
  lbox(3936, 2624, 984, 656, 1968, 1312); au_area_snapshot(&S);
  assert(S.tarea_box[0] == 96 && S.tarea_box[1] == 64 &&
         S.tarea_box[2] == 192 && S.tarea_box[3] == 128);
  /* 无效: 包区域对不上 / 框无面积 -> 不触发不回退中央, 有计数 */
  tw8(AU_AFPKT + 0x44, 6); au_area_snapshot(&S);
  assert(S.tarea_wide && !S.tarea_valid && S.dg_roi_bad == 1);
  assert(!au_in_area(&S, 192, 128));
  lbox(6048, 4024, 1000, 1000, 1000, 2000); au_area_snapshot(&S);
  assert(!S.tarea_valid && S.dg_roi_bad == 2 && !au_in_area(&S, 64, 64));
  /* 自动区域中央三档原样 */
  tw8(AU_MSG + 0x44, 6); au_area_snapshot(&S);
  assert(!S.tarea_wide);
  S.set[AU_SET_AREA] = 0; assert(au_in_area(&S, 0, 0));
  S.set[AU_SET_AREA] = 1;
  assert(au_in_area(&S, 192, 128) && !au_in_area(&S, 95, 128) &&
         au_in_area(&S, 96, 64));
  S.set[AU_SET_AREA] = 2;
  assert(au_in_area(&S, 192, 128) && !au_in_area(&S, 127, 128) &&
         au_in_area(&S, 128, 85));
  /* 全链纯运动: 框在左上边角, 中央动不拍/框内动拍 (菜单档
   * 设中央 1/3 也不生效); 框无效不拍 */
  reset(); SET[2] = 0; SET[3] = 1; SET[5] = 2; SET[6] = 0;
  arm_auto(); tw8(AU_MSG + 0x44, 4); lbox(6048, 4024, 0, 0, 2016, 1341);
  mq(0); scene(160, 128, 160, 0); run(1500);
  assert(!n_release && MODE == 2);
  scene(0, 8, 160, 0); run(1500); assert(n_release == 1);
  reset(); SET[2] = 0; SET[3] = 1; SET[6] = 0;
  arm_auto(); tw8(AU_MSG + 0x44, 4);        /* 显示包全零 = 读不到 */
  mq(0); scene(0, 8, 160, 0); run(1500);
  assert(!n_release && MODE == 2 && S.dg_roi_bad > 0);
  /* 纯运动上膛中切区域不解除, 触发区跟随: 自动->宽L 中央动
   * 不拍, 切回自动中央动照拍 */
  reset(); SET[2] = 0; SET[3] = 1; SET[6] = 0;
  arm_auto(); mq(0); tw8(AU_MSG + 0x44, 4);
  lbox(6048, 4024, 0, 0, 2016, 1341);
  scene(160, 128, 160, 0); run(1200);
  assert(!n_release && MODE == 2 && S.phase == AU_PH_WAIT);
  tw8(AU_MSG + 0x44, 6); scene(32, 96, 160, 0); run(1500);
  assert(n_release == 1 && MODE == 2);
  /* v18 主体放宽到宽 L: 框内主体拍 (框外更大槽不抢最大),
   * 只有框外不拍, 开关关具体提示, 支持配置互切不解除,
   * 不支持区域 2s 确认解除, 引擎冻住的陈旧框不拍 */
  reset(); WIDE_ON = 1; tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 4);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341); gui(1);
  MODE = 2; run(800); assert(S.phase == AU_PH_WAIT);
  box(1000, 670, 1200, 1200); box_slot(1, 4500, 3000, 1600, 1600);
  mq(0); run(1000); assert(n_release == 3);
  reset(); WIDE_ON = 1; tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 4);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341); gui(1);
  MODE = 2; run(800); box(4500, 3000, 1600, 1600); mq(0); run(2000);
  assert(!n_release && MODE == 2);
  reset(); tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 4);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341); gui(1);
  MODE = 2; run(3200); assert(MODE == 0);
  assert_hud("请开启宽区域侦测", "Turn on wide-area detection");
  reset(); WIDE_ON = 1; arm_auto();          /* 自动区域上膛 */
  tw8(AU_MSG + 0x44, 4); lbox(6048, 4024, 0, 0, 2016, 1341);
  run(1500); assert(MODE == 2 && S.phase == AU_PH_WAIT);
  tw8(AU_MSG + 0x44, 6); run(1500);
  assert(MODE == 2 && S.phase == AU_PH_WAIT);
  tw8(AU_MSG + 0x44, 4); run(500);
  box(1000, 670, 1200, 1200); mq(0); run(1000);
  assert(n_release == 3);                    /* 切回宽 L 照拍 */
  reset(); WIDE_ON = 1; arm_auto(); tw8(AU_MSG + 0x44, 1);
  run(2400); assert(MODE == 0);              /* 单点不支持 */
  assert_hud("请用自动区域或宽区域AF", "Set auto-area or wide-area AF");
  reset(); WIDE_ON = 1; tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 4);
  tw8(AU_DETECT, 0); lbox(6048, 4024, 0, 0, 2016, 1341); gui(1);
  MODE = 2; run(3200); assert(MODE == 0);    /* a4 关 */
  reset(); WIDE_ON = 1; ENG_FROZEN = 1;
  tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 4); tw8(AU_DETECT, 2);
  lbox(6048, 4024, 0, 0, 2016, 1341); gui(1); MODE = 2; run(800);
  box(1000, 670, 1200, 1200); mq(0); run(2000);
  assert(!n_release && MODE == 2);           /* 陈旧框不拍 */
  ENG_FROZEN = 0; run(1000); assert(n_release == 3);

  /* 宽 S 自动拍摄: S 框即触发区 (主体框内拍/框外不拍/包区域
   * 对不上不触发), 开关关具体提示, S<->L 互切不解除 */
  reset(); WIDE_ON = 1; tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 3);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341);
  tw8(AU_AFPKT + 0x44, 3); gui(1);
  MODE = 2; run(800); assert(S.phase == AU_PH_WAIT);
  box(1000, 670, 1200, 1200); mq(0); run(1000);
  assert(n_release == 3);
  reset(); WIDE_ON = 1; tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 3);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341);
  tw8(AU_AFPKT + 0x44, 3); gui(1);
  MODE = 2; run(800); box(4500, 3000, 1600, 1600); mq(0); run(2000);
  assert(!n_release && MODE == 2);
  tw8(AU_MSG + 0x44, 4); tw8(AU_AFPKT + 0x44, 4); run(1500);
  assert(MODE == 2 && S.phase == AU_PH_WAIT);   /* S->L 不解除 */
  reset(); tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 3);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341);
  tw8(AU_AFPKT + 0x44, 3); gui(1);
  MODE = 2; run(3200); assert(MODE == 0);
  assert_hud("请开启宽区域侦测", "Turn on wide-area detection");
  reset(); WIDE_ON = 1; tw8(AU_MSG + 0x45, 2); tw8(AU_MSG + 0x44, 3);
  tw8(AU_DETECT, 2); lbox(6048, 4024, 0, 0, 2016, 1341);
  tw8(AU_AFPKT + 0x44, 4); gui(1);   /* 显示包仍是 L: 框不认 */
  MODE = 2; run(800); box(1000, 670, 1200, 1200); mq(0); run(2000);
  assert(!n_release && MODE == 2);

  printf("test_auto_host PASS (hud=%d)\n", n_hud);
  return 0;
}
