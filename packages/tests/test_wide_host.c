/* 宽 L 调度/探针 C host 测试 (2026-12-20): 真 af_features.c
 * 带 AF_WIDEL_PROBE + 假原厂内存/宿主 setter/落卡. 适配器
 * 汇编在 test_wide_unicorn.py, 宿主桩在 loader 测试; 这里证
 * 开关发布/上膛不误杀/探针每秒一行与安全落盘. 不证真机. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>

static unsigned char TM[0x01100000];
#define TM_BASE 0xC1800000u
static unsigned char *tm(unsigned a)
{ assert(a >= TM_BASE && a < TM_BASE + sizeof TM); return TM + (a - TM_BASE); }
static unsigned tm8(unsigned a) { return *tm(a); }
static unsigned tm16(unsigned a) { return tm8(a) | tm8(a + 1) << 8; }
static unsigned tm32(unsigned a) { return tm16(a) | (unsigned)tm16(a + 2) << 16; }
static void tw8(unsigned a, unsigned v) { *tm(a) = v; }
static void tw16(unsigned a, unsigned v) { tw8(a, v); tw8(a + 1, v >> 8); }
static void tw32(unsigned a, unsigned v) { tw16(a, v); tw16(a + 2, v >> 16); }

static int n_request, n_exit, n_log;
static short req_coords[4];
static char last_log[256];
static unsigned test_request(const short *c)
{ n_request++; memcpy(req_coords, c, 8); return 1; }
static unsigned test_exit(void) { n_exit++; return 0; }
static void test_log(const char *b, unsigned n)
{ n_log++; assert(n < sizeof last_log); memcpy(last_log, b, n); last_log[n] = 0; }

#define AFCD_RD8(a) ((afcd_u8)tm8(a))
#define AFCD_RD16(a) ((afcd_u16)tm16(a))
#define AFCD_RD32(a) tm32(a)
#define AFCD_WR16(a, v) tw16((a), (v))
#define AFT_RD8(a) ((aft_u8)tm8(a))
#define AFT_RD16(a) ((aft_u16)tm16(a))
#define AFT_RDI16(a) ((aft_i16)tm16(a))
#define AFT_RD32(a) tm32(a)
#define AFT_WR32(a, v) tw32((a), (v))
#define AFT_CALL_REQUEST(c) test_request(c)
#define AFT_CALL_EXIT() test_exit()
#define AF_LOG_APPEND(b, n) test_log((b), (n))
/* 自动快门假原厂 (深测在 test_auto_host.c; 这里只测合并仲裁) */
static unsigned NOW;
static int n_release;
static char AULOG[16384]; static unsigned aulogn;
static void *g_au;
static unsigned t_release(void *req, unsigned cb)
{ (void)req; (void)cb; n_release++;
  unsigned *st = g_au; st[1] = 0x04100038u; st[2] = 0; st[0] = 1;
  return 0; }
static int t_aulog(const char *b, unsigned n)  /* v14: 0 成/1 满/2 失败 */
{ assert(aulogn + n < sizeof AULOG); memcpy(AULOG + aulogn, b, n);
  aulogn += n; AULOG[aulogn] = 0; return 0; }
static unsigned t_au_hud(const void *d);
#define AU_RD8(a) ((u8)tm8(a))
#define AU_RD16(a) ((u16)tm16(a))
#define AU_RDI16(a) ((i16)tm16(a))
#define AU_RD32(a) tm32(a)
#define AU_GET(id) (0u)
#define AU_RELEASE(r, c) t_release((r), (c))
/* 假边沿处理 (深测在 test_auto_host): 半按对焦 60ms; v13
 * 真机形态全按忙字节不动; n_release 数照片 (直接+按键) */
static long ev_f;
static void t_edge(unsigned id, unsigned st)
{
  if (id == 0x11) { tw32(0xC18B8AF4u + 0x14, st);
    if (st) { tw8(0xC1F973ECu + 0x4C, 0); tw32(0xC1F973ECu + 0x7C, 1);
              ev_f = (long)NOW + 60; } }
  else if (id == 0x22) { tw32(0xC18B8AF4u + 0x18, st);
    if (st) n_release++; }  /* 忙字节不动 */
}
static void t_delay(unsigned ms)
{
  NOW += ms;
  if (ev_f >= 0 && (long)NOW >= ev_f) { ev_f = -1; tw8(0xC1F973ECu + 0x4C, 2); }
}
#define AU_DELAY(ms) t_delay(ms)
#define KS_EDGE(id, st) t_edge((id), (st))
#define AU_NOW() NOW
#define AU_LOG_APPEND(b, n) t_aulog((b), (n))
#define AU_HUD_SHOW(h, d) t_au_hud(d)
static unsigned char SET[9];
#define AU_SETTINGS(h) SET
#include <sys/mman.h>
static unsigned wide_on, wide_calls; static void *wide_tab;
static unsigned t_wide_set(void *t, unsigned on)
{ wide_tab = t; wide_on = on; wide_calls++; return 0; }
#define AF_WIDE_SET(t, on) t_wide_set((t), (on))
#define AF_WIDEL_PROBE 1
static unsigned t_malloc(unsigned n)
{ void *p = mmap(0, n, PROT_READ | PROT_WRITE,
                 MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
  assert(p != MAP_FAILED); return (unsigned)(unsigned long)p; }
#define AFW_MALLOC(n) t_malloc(n)
static char WLOG[262144]; static unsigned wlogn, wlog_writes;
static int t_wlog(const char *b, unsigned n)
{ assert(n < sizeof WLOG); memcpy(WLOG, b, n); WLOG[n] = 0;
  wlogn = n; wlog_writes++; return 1; }
#define AFW_WRITE_LOG(b, n) t_wlog((b), (n))
#define AFW_WR32(a, v) tw32((a), (v))
#include "af_features.c"
static unsigned t_au_hud(const void *d) { (void)d; return 0; }

static AfPkgState S; static AfHost H;
int main(void)
{
  NOW = 100000; g_au = &S.au; H.token = 0x1234;
  tw8(AU_MSG + 0x44, 4); tw8(AU_MSG + 0x45, 2); tw8(AU_DETECT, 2);
  af_feature_init(&S, &H, AF_SW_WIDEL);
  assert(wide_on == 1 && wide_tab == (void *)S.pad_au);
  assert(S.pad_hdr[1] == 0 && S.pad_hdr[2]);
  AfwProbe *p = afw_probe(&S);
  /* 上膛 (陷阱模式) 不误杀宽 L: eff 之外单独调 */
  NOW += 20; af_feature_tick(&S, &H, NOW, AF_SW_WIDEL | 1u << 8);
  assert(wide_on == 1);
  /* 关/开下一 tick 发布, 同值不重复调宿主 */
  unsigned c = wide_calls;
  NOW += 20; af_feature_tick(&S, &H, NOW, 0); assert(wide_on == 0);
  NOW += 20; af_feature_tick(&S, &H, NOW, 0);
  assert(wide_calls == c + 1);
  NOW += 20; af_feature_tick(&S, &H, NOW, AF_SW_WIDEL);
  assert(wide_on == 1);
  /* 探针: 状态3 + 框内框 + 框外框, 计数增量, 每秒一行 */
  tw8(AU_S + 0x10, 3); tw32(AU_S + 0x38, 1); tw32(AU_S + 0x40, 2);
  tw16(AU_S + 0x48, 6048); tw16(AU_S + 0x4A, 4024);
  static const short boxes[12] = {1800,1400,2200,1800,
                                  4000,1400,4400,1800, 0,0,0,0};
  for (int i = 0; i < 12; i++) tw16(AU_S + 0x4C + i * 2, boxes[i]);
  tw32(AU_L + 0x38, 1); tw32(AU_L + 0x3C, 42); tw8(AU_L + 0x40, 1);
  p->roi[0] = 1000; p->roi[1] = 800; p->roi[2] = 3000; p->roi[3] = 2400;
  p->roi_seq = 7; p->count[1][0] = 30; p->count[6][1] = 5;
  /* v22 引擎字段: 模式3/默认目标点/主体类1/desc 指针垃圾 -> -1 */
  tw32(0xC21838D0u, 3); tw16(0xC2190C9Cu, 100); tw16(0xC2190C9Cu + 2, 50);
  tw32(0xC2183940u, 1); tw32(0xC219527Cu, 0xDEADBEEFu);
  tw32(0xC1884EC8u, 1); p->count[11][1] = 9; p->count[21][1] = 4;
  for (int i = 0; i < 400; i++) {
    NOW += 20;
    unsigned r = af_feature_tick(&S, &H, NOW, AF_SW_WIDEL);
    if (r & AF_WAKE_WORKER) af_feature_worker(&S, &H, NOW);
  }
  assert(strstr(WLOG, "BOOT probe=1"));
  assert(strstr(WLOG, "sub=30,0") && strstr(WLOG, "acc=0,5"));
  assert(strstr(WLOG, "roi=1000,800,3000,2400#7"));
  assert(strstr(WLOG, "b0=1800,1400,2200,1800"));
  assert(strstr(WLOG, "mode=3,") && strstr(WLOG, "tgt=100,50"));
  assert(strstr(WLOG, "eclass=1,") && strstr(WLOG, "darea=-1"));
  assert(strstr(WLOG, "pdhit=0,9") && strstr(WLOG, "pdgo=0,4"));
  assert(strstr(WLOG, "in=") && !strstr(WLOG, "in=0 out=0"));
  int lines = 0; for (unsigned i = 0; i < wlogn; i++) lines += WLOG[i] == 10;
  assert(lines >= 3);
  /* 半按不写卡; 松开后关开关即写 */
  unsigned wr = wlog_writes;
  p->count[1][0] += 3;
  for (int i = 0; i < 60; i++) {
    NOW += 20;
    unsigned r = af_feature_tick(&S, &H, NOW, AF_SW_WIDEL);
    tw32(AU_INPUT, 0x80000000u);
    if (r & AF_WAKE_WORKER) af_feature_worker(&S, &H, NOW);
  }
  assert(wlog_writes == wr);
  tw32(AU_INPUT, 0);
  NOW += 20;
  unsigned r = af_feature_tick(&S, &H, NOW, 0);
  if (r & AF_WAKE_WORKER) af_feature_worker(&S, &H, NOW);
  assert(wlog_writes > wr && strstr(WLOG, "sub=3,0"));
  /* v23 钉眼: area4 类1 模式3 -> 写 4, engmsg 恢复 3 + 当帧
   * 快照; 类0/真自动/垃圾 desc 不写不恢复 */
  { unsigned ws = 0xC21838C0u, d = 0xC2152370u + 0xC30u;
    tw32(0xC219527Cu, d); tw8(d + 0x14D, 4); tw32(d + 0x178, 1);
    tw32(ws + 0x10, 3); tw32(AU_INPUT, 0x80000000u);
    afw_nail_set(ws);
    assert(tm32(ws + 0x10) == 4 && afw_nail_flag == 3);  /* 标志即原模式字 */
    tw16(ws + 0xD314 + 0xC8, 3000); tw16(ws + 0xD314 + 0xCA, 1500);
    tw32(ws + 0x80, 1);
    afw_nail_restore(ws);
    assert(tm32(ws + 0x10) == 3 && afw_nail_flag == 0);
    assert(p->nail[0].seq == 1 && p->nail[0].mode == 4 &&
           p->nail[0].tgt[0] == 3000 && p->nail_c[15][1] == 1 &&
           p->nail_c[2][1] == 1 && p->nail_c[12][1] == 1);
    tw32(d + 0x178, 0); tw32(ws + 0x10, 3);   /* 类0: 原厂大区域 */
    afw_nail_set(ws); assert(tm32(ws + 0x10) == 3 && !afw_nail_flag);
    afw_nail_restore(ws); assert(tm32(ws + 0x10) == 3);
    tw8(d + 0x14D, 6); tw32(d + 0x178, 1); tw32(ws + 0x10, 4);
    afw_nail_set(ws); assert(tm32(ws + 0x10) == 4 && !afw_nail_flag);
    afw_nail_restore(ws);          /* 真自动: 消息 area 不许误伤 */
    assert(tm32(ws + 0x10) == 4 && p->nail[2].seq == 1);
    tw32(0xC219527Cu, 0xDEADBEEFu); tw32(ws + 0x10, 3);
    afw_nail_set(ws); assert(tm32(ws + 0x10) == 3 && !afw_nail_flag);
    /* 宽 S: area3 模式2 类1 -> 4, 恢复 2; 模式3 意外不写; 类0 原厂 */
    tw32(0xC219527Cu, d); tw8(d + 0x14D, 3); tw32(d + 0x178, 1);
    tw32(ws + 0x10, 2); afw_nail_set(ws);
    assert(tm32(ws + 0x10) == 4 && afw_nail_flag == 2);
    afw_nail_restore(ws);
    assert(tm32(ws + 0x10) == 2 && afw_nail_flag == 0);
    tw32(ws + 0x10, 3); afw_nail_set(ws);
    assert(tm32(ws + 0x10) == 3 && !afw_nail_flag);
    tw32(d + 0x178, 0); tw32(ws + 0x10, 2); afw_nail_set(ws);
    assert(tm32(ws + 0x10) == 2 && !afw_nail_flag);
    tw32(AU_INPUT, 0); }
  /* 满上限截断停记, 不回卷 */
  p->len = AFW_LOG_CAP - 25; memset(p->log + p->len, 0, 25); p->stopped = 0;
  afw_line(p, "xxxxxxxxxx\n", 11);
  assert(p->stopped && strstr(p->log + AFW_LOG_CAP - 25, "TRUNCATED"));
  printf("WIDE HOST PASS: publish/armed/probe lines/safe write/truncate\n");
  return 0;
}
