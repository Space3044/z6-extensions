/* AF.PATCH 合成内存行为测试 (2026-12-18): 真 af_features.c +
 * 假原厂内存/宿主/原厂调用/落卡. 证状态机与门逻辑, 不证真机
 * (直调推进/交接/版面都要上机). 运行见 tests/run.sh. */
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
static int n_release, n_au_hud;
static unsigned au_hud_zh0, au_hud_token;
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
#include "af_features.c"
static unsigned t_au_hud(const void *d)
{
  const AuDesc *x = d; const void *const *tab = x->text;
  assert(x->flags == 2 && x->timeout == 3000);
  au_hud_zh0 = ((const unsigned short *)tab[0])[0];
  au_hud_token = x->token; n_au_hud++;
  return 0;
}

/* ---- 假 HUD 宿主 ---- */
static int hud_rc, hud_st, n_show, n_clear;
static AfCdDesc hud_desc;
static char hud_text[64];
static int t_show(const void *d)
{
  hud_desc = *(const AfCdDesc *)d; n_show++;
  if (hud_desc.flags == 4) snprintf(hud_text, 64, "%s", (const char *)hud_desc.text);
  else {
    const void *const *tab = hud_desc.text;
    assert(((const unsigned short *)tab[0])[0] == 0x65E0);   /* 无 */
    snprintf(hud_text, 64, "INF");
  }
  return hud_rc;
}
static int t_clear(unsigned tok) { assert(tok == 0x1234); n_clear++; return 0; }
static int t_state(void) { return hud_st; }

static AfPkgState S;
static AfHost H;
static AfTrk *T(void) { return trk_of(&S); }
static AfCdState *C(void) { return &cd_of(&S)->st; }

static void reset(void)
{
  memset(TM, 0, sizeof TM);
  n_request = n_exit = n_log = n_show = n_clear = hud_rc = hud_st = 0;
  n_release = n_au_hud = 0; aulogn = 0; AULOG[0] = 0; g_au = &S.au;
  last_log[0] = hud_text[0] = 0; NOW = 100000;
  ev_f = -1; tw32(0xC24CD9C0u, 168);  /* 快快门 */
  tw32(0xC18B8AF4u + 4, 0x11); tw32(0xC18B8AF4u + 8, 0x22);
  tw32(0xC18B8AF4u + 0xC, 0x33);
  for (unsigned i = 0; i < 17 * 9; i++)          /* 非目标格哨兵 */
    tw16(AFCD_STYLE_TABLE + (i / 9) * 18 + (i % 9) * 2, 0x0201);
  for (unsigned i = 0; i < AFCD_NCELLS; i++)
    tw16(afcd_cell(&AFCD_CELLS[i]), AFCD_CELLS[i].stock);
  tw8(AFT_MSG + 0x44, 6); tw8(AFT_MSG + 0x45, 2);
  tw16(AFT_S + 0x48, 6048); tw16(AFT_S + 0x4A, 4024);
  tw16(AFT_L + 0xA, 384); tw16(AFT_L + 0xC, 256);
  tw32(AFT_GATE, 1);
  { static const unsigned char d[9] = {0,0,1,0,2,0,0,2,1};
    memcpy(SET, d, 9); }  /* 退役位0/1张/仍拍 */
  memset(&H, 0, sizeof H); H.token = 0x1234;
  af_feature_init(&S, &H, 0);
  cd_of(&S)->host.hud_show = t_show;
  cd_of(&S)->host.hud_clear = t_clear;
  cd_of(&S)->host.hud_state = t_state;
}
static unsigned tick(unsigned sw, unsigned dt)   /* 推进时钟, worker 自动跑 */
{
  NOW += dt;
  unsigned r = af_feature_tick(&S, &H, NOW, sw);
  if (r & AF_WAKE_WORKER) af_feature_worker(&S, &H, NOW);
  return r;
}
static void zones(int n, int dx)
{
  tw16(AFT_ZONE_N, n);
  int r[2][4] = {{2214,1103,2746,1457},{2758,1103,3290,1457}};
  for (int i = 0; i < 2; i++)
    for (int j = 0; j < 4; j++)
      tw16(AFT_ZONE_RECT + i * 8 + j * 2, r[i][j] + (j % 2 == 0 ? dx : 0));
}
static void runp(unsigned packed, unsigned ms)
{ for (unsigned t = 0; t < ms; t += 20) tick(packed, 20); }
static void afc_ready(void)   /* 工作中+自动+AF-C+无主体+结果2+2格 */
{
  tw32(AFT_MSG + 0x7C, 1); tw8(AFT_MSG + 0x4C, 2);
  tw8(AFT_S + 0x10, 0); tw8(AFT_MSG + 0x56, 0); tw32(AFT_S + 0x38, 0);
  zones(2, 0);
}
static void to_request(void)  /* 稳定 200ms -> 请求已发 (worker 自动) */
{
  int before = n_request;
  tick(0x8, 20); tick(0x8, 200);
  assert(n_request == before + 1);
}
static void lens(unsigned raw, unsigned fine)
{
  tw8(AFCD_LENS_READY, 1);
  tw32(AFCD_CMDTAB07 + 8, AFCD_CMD07_B0);
  tw32(AFCD_CMDTAB07 + 0xC, AFCD_CMD07_B1);
  tw32(AFCD_CMDTAB07 + 0x10, AFCD_CMD07_B2);
  tw32(AFCD_LENS_IDS, 7); tw32(AFCD_LENS_IDS + 8, 99);
  tw32(AFCD_DIST_GLOBAL, raw);
  tw16(AFCD_CMD07_B1 + 0x2F, raw); tw16(AFCD_CMD07_B1 + 0x31, fine);
  tw16(AFCD_CMD07_B2 + 0x2F, 0); tw16(AFCD_CMD07_B2 + 0x31, 0);
}

int main(void)
{
  /* 调度: 双关零调用, 全关还原只送一次 */
  reset(); tick(0x3, 20);
  assert(S.diag[0] == 1 && S.diag[1] == 0);
  tick(0, 20); tick(0, 20);
  assert(S.diag[0] == 2 && S.diag[1] == 0);

  /* 颜色: 22 格绿/其余不动/视频恢复/回照片/关开关恢复 */
  reset(); tick(0x1, 20);
  for (unsigned i = 0; i < AFCD_NCELLS; i++)
    assert(tm16(afcd_cell(&AFCD_CELLS[i])) == 0x0102);
  assert(tm16(AFCD_STYLE_TABLE + 5 * 18 + 2) == 0x0201);  /* 空闲 */
  assert(tm16(AFCD_STYLE_TABLE + 9 * 18 + 2) == 0x0201);  /* 没对上红闪 */
  assert(tm16(AFCD_STYLE_TABLE + 7 * 18 + 10) == 0x0201); /* 行7列5隐藏不解 */
  assert(tm16(AFCD_STYLE_TABLE + 8 * 18) == 0x0201);      /* 列0 */
  tw8(AFCD_CTX, 1); assert((tick(0x1, 20) & 0xFFFF) == 250);
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == AFCD_CELLS[0].stock);
  tw8(AFCD_CTX, 0); tick(0x1, 20);
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == 0x0102);
  tick(0, 20);
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == AFCD_CELLS[0].stock);
  /* 校验失败 fail-closed: 一格不对一格不写, 修好也整机禁用 */
  reset(); tw16(afcd_cell(&AFCD_CELLS[3]), 0x0103); tick(0x1, 20);
  assert(C()->colour_broken && tm16(afcd_cell(&AFCD_CELLS[0])) == AFCD_CELLS[0].stock);
  tw16(afcd_cell(&AFCD_CELLS[3]), AFCD_CELLS[3].stock); tick(0x1, 20);
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == AFCD_CELLS[0].stock);

  /* 距离换算 (真机锚点) */
  char b[12];
  afcd_fmt(b, afcd_raw_mm(0x4400)); assert(!strcmp(b, "0.50 m"));
  afcd_fmt(b, afcd_raw_mm(23148));  assert(!strcmp(b, "1.82 m"));
  afcd_fmt(b, afcd_raw_mm(0x7984)); assert(!strcmp(b, "10.9 m"));

  /* 距离照 Z30: AF 一律不显 (含转环微调/半按)/只 MF 转环/
   * <=32 不触发慢转累积/居中无框几何/停手 2.5s 收/切 AF 立收 */
  reset(); lens(23148, 1121);                 /* reset 模式=2 AF-C */
  tw32(AFCD_INPUT_W0, 0x80000000u); tw32(AFCD_MSG + 0x7C, 1);
  tick(0x2, 20); lens(24000, 1000); tick(0x2, 100);
  assert(n_show == 0);                        /* AF-C 半按+工作中+距离变 */
  tw8(AFCD_MSG + 0x45, 1); lens(23148, 1121); tick(0x2, 100);
  assert(n_show == 0);                        /* AF-S 转环微调 (Z30 也不显) */
  tw8(AFCD_MSG + 0x45, 4); lens(24000, 1000); tick(0x2, 100);
  assert(n_show == 0);                        /* AF-F */
  tw8(AFCD_MSG + 0x45, 0); lens(23148, 1121);
  tick(0x2, 20); tick(0x2, 100);
  assert(n_show == 0);                        /* MF 首样本基线/静止/半按都不出 */
  lens(23148 + 32, 1120); tick(0x2, 100);
  assert(n_show == 0);                        /* 门限内不触发, 基线不跟 */
  lens(23148 + 33, 1120); tick(0x2, 100);     /* 累积越门 = 转环 */
  assert(n_show == 1 && !strcmp(hud_text, "1.84 m"));
  assert(hud_desc.size_ver == (44u | 1u << 16) && hud_desc.token == 0x1234 &&
         hud_desc.flags == 4 && hud_desc.geom_flags == (3u | (1u << 10)) &&
         hud_desc.xy == (360u | 374u << 16) && hud_desc.wh == 0);
  tick(0x2, 200); assert(n_show == 1);        /* 同文案不重发 */
  lens(23148 + 40, 1119); tick(0x2, 100);     /* 窗内小变化不续命 */
  tick(0x2, 2100); assert(n_clear == 0);      /* 停手 2.4s 还在 */
  tick(0x2, 200); assert(n_clear == 1 && !C()->dist_owning);  /* 2.5s 收 */
  lens(24000, 1000); tick(0x2, 100); assert(C()->dist_owning);
  tw8(AFCD_MSG + 0x45, 2); tick(0x2, 20);
  assert(!C()->dist_owning);                  /* 切 AF 立收 */
  tw8(AFCD_MSG + 0x45, 0); tick(0x2, 100);
  assert(!C()->dist_owning);                  /* 回 MF 静止不冒 (基线已清) */
  /* BUSY 让行 + 250ms 窗内重试; 无限远; 对账失败不显; 菜单让出; 视频收 */
  reset(); tw8(AFCD_MSG + 0x45, 0); lens(23148, 1121); tick(0x2, 20);
  hud_rc = 1; lens(24000, 1000); tick(0x2, 100);
  assert(n_show == 1 && !C()->dist_owning);
  tick(0x2, 100); assert(n_show == 1);
  hud_rc = 0; tick(0x2, 200); assert(n_show == 2 && C()->dist_owning);
  lens(0x7984, 0); tick(0x2, 200);
  assert(!strcmp(hud_text, "INF"));
  hud_st = 2 << 8; tick(0x2, 20); assert(!C()->dist_owning && n_clear == 1);
  hud_st = 0; tw32(AFCD_DIST_GLOBAL, 20000);   /* 与 cmd07 对不上 */
  int sh = n_show; tick(0x2, 300); assert(n_show == sh);
  reset(); tw8(AFCD_MSG + 0x45, 0); lens(23148, 0); tick(0x2, 20);
  lens(24000, 0); tick(0x2, 100);             /* 没见过细位置>0: 不判无限远 */
  assert(C()->dist_owning && strcmp(hud_text, "INF"));
  tw8(AFCD_CTX, 1); tick(0x2, 20); assert(!C()->dist_owning);

  /* 3D: 置/关开关撤/检测关不置/全按不置/视频撤自己/AF-S/交接计数 */
  reset(); tw8(AFT_S + 0x10, 4); tick(0x4, 20);
  assert(tm32(AFT_FLAG) == 1 && T()->flag_ours);
  tick(0, 20); assert(tm32(AFT_FLAG) == 0);
  tw32(AFT_GATE, 0); tick(0x4, 20); assert(tm32(AFT_FLAG) == 0);
  tw32(AFT_GATE, 1); tw32(AFT_INPUT_W0, 0x40000000u); tick(0x4, 20);
  assert(tm32(AFT_FLAG) == 0);                 /* 全按 */
  tw32(AFT_INPUT_W0, 0); tw8(AFT_MSG + 0x45, 1); tick(0x4, 20);
  assert(tm32(AFT_FLAG) == 1);                 /* AF-S 也给 */
  tw8(AFT_CTX, 1); tick(0x4, 20); assert(tm32(AFT_FLAG) == 0);
  tw8(AFT_CTX, 0); tick(0x4, 20); assert(tm32(AFT_FLAG) == 1);
  tw8(AFT_S + 0x10, 3); tick(0x4, 20);         /* 交接: 计数, 不补写原厂的活 */
  assert(T()->n_handover == 1 && !T()->flag_ours && tm32(AFT_FLAG) == 1);
  reset(); tw8(AFT_S + 0x10, 4); tw32(AFT_FLAG, 1); tick(0x4, 20);
  assert(!T()->flag_ours);                     /* 不是我们置的不认领 */
  tick(0, 20); assert(tm32(AFT_FLAG) == 1);    /* 也不撤 */

  /* AF-C 触发门: 200ms 连续/结果回落重置/1格不发/漂移重置/忙不刷计数 */
  reset(); afc_ready();
  tick(0x8, 20); tick(0x8, 100); assert(n_request == 0);
  tw8(AFT_MSG + 0x4C, 0); tick(0x8, 20);
  tw8(AFT_MSG + 0x4C, 2); tick(0x8, 20); tick(0x8, 150);
  assert(n_request == 0);
  zones(2, 900); tick(0x8, 100); assert(n_request == 0);   /* 漂移重计时 */
  tick(0x8, 200); assert(n_request == 1);
  assert(req_coords[0] == 6048 && req_coords[1] == 4024 &&
         req_coords[2] == 2752 + 900 && req_coords[3] == 1280);
  reset(); afc_ready(); zones(1, 0);
  tick(0x8, 20); tick(0x8, 400); assert(n_request == 0);
  reset(); afc_ready(); tw32(AFT_S + 0x618, 1);
  tick(0x8, 20); tick(0x8, 200); tick(0x8, 20); tick(0x8, 20);
  assert(n_request == 0 && T()->n_reject == 1);
  reset(); afc_ready(); tw32(AFT_S + 0x38, 1);   /* 有主体不抢 */
  tick(0x8, 20); tick(0x8, 400); assert(n_request == 0);
  reset(); afc_ready(); tw8(AFT_CTX, 1);         /* 视频不发 */
  tick(0x8, 20); tick(0x8, 400); assert(n_request == 0);

  /* 咬住->推进/合焦->松手退出+一行日志 */
  reset(); afc_ready(); to_request();
  assert(T()->last_exp_x == 174 && T()->last_exp_y == 81);
  tw8(AFT_S + 0x10, 4); tw16(AFT_L + 0x1E, 172); tw16(AFT_L + 0x20, 82);
  tick(0x8, 50); assert(T()->phase == AFT_PH_TRACK && T()->n_bite == 1);
  tw16(AFT_L + 0x1E, 213); tick(0x8, 500);       /* 中心移 41, 结果2 */
  tw32(AFT_MSG + 0x7C, 0); tick(0x8, 20);
  assert(n_exit == 1 && n_log == 1);
  assert(strstr(last_log, "req=1 err=6 exp=174,81 act=172,82 disp=41"));
  assert(strstr(last_log, "bite=1 moved=1 focus=1"));

  /* 超时/冷却/会话上限 3/主体接管让位/跟丢 */
  reset(); afc_ready();
  for (int i = 0; i < 3; i++) {
    to_request();
    tick(0x8, 1000);                             /* 状态0 超时, 不调退出 */
    assert(T()->phase == AFT_PH_COOL && n_exit == 0);
    tick(0x8, 500);
  }
  assert(n_request == 3 && T()->n_timeout == 3 && n_log == 3);
  assert(strstr(last_log, "err=1"));
  tick(0x8, 20); tick(0x8, 600); assert(n_request == 3);   /* 上限 */
  tw32(AFT_MSG + 0x7C, 0); tick(0x8, 20);                  /* 松手重置会话 */
  afc_ready(); to_request(); assert(n_request == 4);
  tw8(AFT_S + 0x10, 3); tick(0x8, 50);                     /* 主体接管 */
  assert(T()->phase == AFT_PH_DONE && n_exit == 0 && strstr(last_log, "err=3"));
  reset(); afc_ready(); to_request();
  tw8(AFT_S + 0x10, 4); tick(0x8, 50);
  tw8(AFT_S + 0x10, 6); tick(0x8, 50);                     /* 跟丢补退出 */
  assert(n_exit == 1 && T()->phase == AFT_PH_COOL && strstr(last_log, "err=4"));

  /* 全按不插手; worker 复查全按拒绝; 关开关后挂着的请求不发 */
  reset(); afc_ready(); tw32(AFT_INPUT_W0, 0x10000000u);
  tick(0x8, 20); tick(0x8, 400); assert(n_request == 0);
  reset(); afc_ready();
  NOW += 20; af_feature_tick(&S, &H, NOW, 0x8);
  NOW += 200; unsigned r = af_feature_tick(&S, &H, NOW, 0x8);
  assert((r & AF_WAKE_WORKER) && T()->pending == AFT_ACT_REQUEST);
  tw32(AFT_INPUT_W0, 0x40000000u);               /* poll 与 worker 之间全按 */
  af_feature_worker(&S, &H, NOW); assert(n_request == 0);
  tw32(AFT_INPUT_W0, 0); tick(0x8, 20);
  assert(T()->n_reject == 1 && strstr(last_log, "err=5"));
  reset(); afc_ready();
  NOW += 20; af_feature_tick(&S, &H, NOW, 0x8);
  NOW += 200; af_feature_tick(&S, &H, NOW, 0x8);
  NOW += 20; af_feature_tick(&S, &H, NOW, 0);    /* 关开关 */
  af_feature_worker(&S, &H, NOW);
  assert(n_request == 0 && n_log == 1);

  /* 视频中不退我们开的跟踪, 回照片松手才退; 模式切走退; 关开关退 */
  reset(); afc_ready(); to_request();
  tw8(AFT_S + 0x10, 4); tick(0x8, 50);
  tw8(AFT_CTX, 1); tw32(AFT_MSG + 0x7C, 0); tick(0x8, 100);
  assert(n_exit == 0 && T()->phase == AFT_PH_TRACK);
  tw8(AFT_CTX, 0); tick(0x8, 20); assert(n_exit == 1);
  reset(); afc_ready(); to_request();
  tw8(AFT_S + 0x10, 4); tick(0x8, 50);
  tw8(AFT_MSG + 0x44, 1); tick(0x8, 20);          /* 区域切走 */
  assert(n_exit == 1 && strstr(last_log, "err=7"));
  reset(); afc_ready(); to_request();
  tw8(AFT_S + 0x10, 4); tick(0x8, 50);
  tick(0, 20); assert(n_exit == 1 && T()->phase == AFT_PH_IDLE);

  /* 节律: 闲 100 / 工作 20 / 全关 0 */
  reset(); assert(tick(0xF, 20) == 100);
  tw32(AFT_MSG + 0x7C, 1); assert((tick(0xF, 20) & 0xFFFF) == 20);
  tw32(AFT_MSG + 0x7C, 0); tick(0xF, 20);
  assert(tick(0, 20) == 0);

  /* 我们开的跟踪不认领交接标志; 画面1兜底; MF 转环出距离 */
  reset(); afc_ready();
  tick(0xC, 20); tick(0xC, 200); assert(n_request == 1);
  tw8(AFT_S + 0x10, 4); tick(0xC, 50); tick(0xC, 50);
  assert(tm32(AFT_FLAG) == 0 && !T()->flag_ours);
  reset(); afc_ready(); to_request();
  tw8(AFT_S + 0x10, 1); tick(0x8, 50);
  assert(n_exit == 1 && strstr(last_log, "err=2"));
  reset(); lens(23148, 1121); tw8(AFT_MSG + 0x45, 0);   /* MF */
  tick(0x2, 20); assert(n_show == 0);
  lens(0x4400, 4095); tick(0x2, 100);
  assert(n_show == 1 && !strcmp(hud_text, "0.50 m"));

  /* 默认全开 0xF (菜单顺序/落盘在 Unicorn 测; 这里核位定义
   * 不变 + 四项在同一开关字下各过自己的门, 不换开关) */
  assert(AF_SW_COLOR == 0x1 && AF_SW_DISTANCE == 0x2 &&
         AF_SW_HANDOFF == 0x4 && AF_SW_AFC == 0x8 &&
         AF_SW_WIDEL == 0x20 && AF_SW_ALL == 0x2F);
  reset(); tw8(AFT_S + 0x10, 4); tick(0xF, 20);
  for (unsigned i = 0; i < AFCD_NCELLS; i++)
    assert(tm16(afcd_cell(&AFCD_CELLS[i])) == 0x0102);  /* 绿框 */
  assert(tm32(AFT_FLAG) == 1 && T()->flag_ours);        /* 3D 标志 */
  afc_ready(); tick(0xF, 20); tick(0xF, 200);
  assert(n_request == 1);                               /* AF-C 请求 */
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == 0x0102);
  tw32(AFT_MSG + 0x7C, 0); tick(0xF, 20);               /* 松手收尾 */
  tw8(AFT_MSG + 0x45, 0); lens(23148, 1121); tick(0xF, 100);
  assert(n_show == 0);                                  /* MF 基线 */
  lens(24000, 1000); tick(0xF, 100);
  assert(n_show == 1 && C()->dist_owning);              /* 距离 */

  /* ===== 合并仲裁 (2026-12-18) =====
   * 上膛暂停 AF-C/3D/距离, 绿框保留; 解除自动恢复. */
  /* 3D 标志: 上膛第一 tick 撤自己置的 */
  reset(); tw8(AFT_S + 0x10, 4); tick(0xF, 20);
  assert(tm32(AFT_FLAG) == 1 && T()->flag_ours);
  tw8(AU_DETECT, 2); tw8(AU_MSG + 0x4D, 5);
  tick(0xF | 2u << 8, 20);
  assert(tm32(AFT_FLAG) == 0 && !T()->flag_ours);
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == 0x0102);   /* 绿框保留 */

  /* 我们开的跟踪: 上膛挂退出且 worker 先退后校验; 武装期
   * AF-C 条件全满足也不发请求; 主体到场照拍; 解除后恢复 */
  reset(); afc_ready();
  tick(0xF, 20); tick(0xF, 200); assert(n_request == 1);
  tw8(AFT_S + 0x10, 4); tick(0xF, 50); assert(T()->phase == AFT_PH_TRACK);
  tw8(AU_DETECT, 2); tw8(AU_MSG + 0x4D, 5);
  tick(0xF | 2u << 8, 20);                    /* 拨 ON: 还原 tick+worker */
  assert(n_exit == 1 && T()->phase == AFT_PH_IDLE);
  runp(0xF | 2u << 8, 800);
  assert(S.au.phase == AU_PH_WAIT && n_au_hud == 1);
  assert(au_hud_token == 0x1234);             /* 全包一个 HUD token */
  afc_ready();                                /* 工作中+结果2+区格: 本会请求 */
  runp(0xF | 2u << 8, 1000);
  assert(n_request == 1 && tm32(AFT_FLAG) == 0);
  assert(tm16(afcd_cell(&AFCD_CELLS[0])) == 0x0102);
  tw8(AU_S + 0x10, 3); tw32(AU_S + 0x38, 1); tw32(AU_L + 0x38, 1);
  tw16(AU_S + 0x4C, 2424); tw16(AU_S + 0x4E, 1412);
  tw16(AU_S + 0x50, 3624); tw16(AU_S + 0x52, 2612);  /* 1200x1200 框 */
  runp(0xF | 2u << 8, 1200); assert(n_release == 1);
  tick(0xF, 20);                              /* 解除 (胶水清模式同效) */
  afc_ready(); tick(0xF, 20); tick(0xF, 200);
  assert(n_request == 2);                     /* AF-C 自动恢复, 无需重拨 */

  /* HUD: 距离小字在显 -> 陷阱上膛收横幅, 武装期转环不出数,
   * 解除提示让行 3.1s 后才恢复 (同 token 不顶提示) */
  reset(); tw8(AFT_MSG + 0x45, 0); lens(23148, 1121);
  tick(0xF, 20); lens(24000, 1000); tick(0xF, 100);
  assert(n_show == 1 && C()->dist_owning);
  assert(hud_desc.geom_flags == (3u | (1u << 10)) &&
         hud_desc.xy == (360u | 374u << 16)); /* 小字贴条不回退 */
  tw8(AU_MSG + 0x4D, 2);
  tick(0xF | 1u << 8, 20);
  assert(n_clear == 1 && !C()->dist_owning);
  runp(0xF | 1u << 8, 800);
  assert(S.au.phase == AU_PH_WAIT && au_hud_zh0 == 0x9677); /* 陷 */
  lens(25000, 900); runp(0xF | 1u << 8, 500);
  assert(n_show == 1);                        /* 武装期距离不出 */
  tick(0xF, 20);                              /* 解除 */
  lens(26000, 800); runp(0xF, 1000);
  assert(n_show == 1);                        /* 提示让行期内不出 */
  runp(0xF, 2500);                            /* 让行走完, 只建基线 */
  lens(27000, 700); tick(0xF, 100);
  assert(n_show == 2 && C()->dist_owning);    /* 距离恢复 */

  /* 四开关全关陷阱照样上膛拍摄 (链不靠 AF 开关活); 连拍张数索引
   * 经 packed bits16 到模块 */
  reset(); SET[1] = 2; tw8(AFT_MSG + 0x45, 0); tw8(AU_MSG + 0x4D, 2);
  assert(tick(1u << 8, 20) & 0xFFFF);
  runp(1u << 8, 800);
  assert(S.au.phase == AU_PH_WAIT && S.au.frames == 3);
  tw8(AU_MSG + 0x4D, 0); runp(1u << 8, 300);
  assert(n_release == 3 && strstr(AULOG, "ARM mode=1"));

  puts("AF host synthetic OK");
  return 0;
}
