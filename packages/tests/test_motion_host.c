/* 画面差分算法 host 测试 (2026-12-18): 真 af_motion.c.inc
 * (经 af_auto.c.inc), 合成帧 + 探针真帧 (raw 灰度, 由
 * 调用方以目录参数传入 raw 灰度帧; 无参数时只跑合成帧,
 * 真帧不在本仓库中). 证算法判定, 不证真机 (帧时序/缓存/tick 耗时/真场景
 * 对比度全在不建模区). 用法见 tests/run.sh. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned char FAKE[384 * 256];
static unsigned fake_seq;
static int fake_on;
#define AU_RD8(a) ((u8)((a) & 0))
#define AU_RD16(a) ((u16)((a) & 0))
#define AU_RDI16(a) ((i16)((a) & 0))
#define AU_RD32(a) ((a) & 0u)
#define AU_GET(id) 0u
#define AU_RELEASE(r, c) ((void)(r), (c) & 0u)
#define AU_DELAY(ms) ((void)(ms))
#define AU_NOW() 0u
#define AU_LOG_APPEND(b, n) ((void)(b), (void)(n), 0)
#define AU_HUD_SHOW(h, d) ((void)(h), (void)(d), 0u)
static unsigned char SET[9];
#define AU_SETTINGS(h) SET
#include "af_features.h"
#include "test_fake_lv.h"
static int t_lv_next(unsigned *seq, const unsigned char **px)
{ if (!fake_on) return 0; *seq = fake_seq; *px = FAKE; return 1; }
#include "af_auto.c.inc"

static AuState S;
static unsigned char IMG[384 * 256];
static void setup(int motion, int speed, int area)
{
  memset(&S, 0, sizeof S);
  S.set[AU_SET_MOTION] = motion; S.set[AU_SET_SPEED] = speed;
  S.set[AU_SET_AREA] = area;
}
static void rect(unsigned char *im, int x, int y, int w, int h, int v)
{
  for (int j = y; j < y + h; j++)
    for (int i = x; i < x + w; i++)
      if (i >= 0 && i < 384 && j >= 0 && j < 256) im[j * 384 + i] = v;
}
/* 背景 bg + 亮块以 (vx,vy) px/s 运动, 30fps 喂 ms 毫秒, 返回曾判中.
 * small=1 走生产几何: 宿主 step4 相位 (0,0) 的 96x64; 0 = 384
 * 原图 Z7II 相位 (2,2). eq 非空时记首中位移/最大变化格. */
typedef struct { int hit, dx, dy; unsigned dt, mx; } Eq;
static unsigned char SMALL[96 * 64];
static void down4(const unsigned char *src)
{
  for (int y = 0; y < 64; y++)
    for (int x = 0; x < 96; x++) SMALL[y * 96 + x] = src[y*4*384 + x*4];
}
static int moving_g(const unsigned char *bg, int x0, int y0, int w, int h,
                    int vx, int vy, int ms, unsigned t0, int small, Eq *eq)
{
  int hit = 0;
  if (eq) memset(eq, 0, sizeof *eq);
  for (int t = 0; t <= ms; t += 33) {
    memcpy(IMG, bg, sizeof IMG);
    rect(IMG, x0 + vx * t / 1000, y0 + vy * t / 1000, w, h, 230);
    int ok;
    if (small) { down4(IMG);
      ok = au_motion_frame(&S, SMALL, 96, 64, 96, t0 + t); }
    else ok = au_motion_frame(&S, IMG, 384, 256, 384, t0 + t);
    if (eq) {
      if (S.mo_changed > eq->mx) eq->mx = S.mo_changed;
      if (ok && !hit) { eq->dx = S.mo_dx; eq->dy = S.mo_dy;
                        eq->dt = S.mo_dt; }
    }
    hit |= ok;
  }
  if (eq) eq->hit = hit;
  return hit;
}
static int moving(const unsigned char *bg, int x0, int y0, int w, int h,
                  int vx, int vy, int ms, unsigned t0)
{ return moving_g(bg, x0, y0, w, h, vx, vy, ms, t0, 0, 0); }
/* 同序列双几何: 判定必须同; 首中位移差 <=1 格 (16px=256 定点,
 * 重心按格离散, 相位 2px 最多挪一格边界), 方向符号同 */
static void equiv(const char *name, const unsigned char *bg,
                  int motion, int speed, int area, int x0, int y0,
                  int w, int h, int vx, int vy, int ms)
{
  Eq a, b;
  setup(motion, speed, area);
  moving_g(bg, x0, y0, w, h, vx, vy, ms, 100000, 0, &a);
  setup(motion, speed, area);
  moving_g(bg, x0, y0, w, h, vx, vy, ms, 100000, 1, &b);
  printf("equiv %-14s hit %d/%d dx %d/%d dy %d/%d cells %u/%u\n",
         name, a.hit, b.hit, a.dx, b.dx, a.dy, b.dy, a.mx, b.mx);
  assert(a.hit == b.hit);
  if (a.hit) {
    assert(abs(a.dx - b.dx) <= 256 && abs(a.dy - b.dy) <= 256);
    assert((a.dx > 0) == (b.dx > 0) && (a.dy > 0) == (b.dy > 0));
  }
}
static unsigned char FLAT[384 * 256], TEX[384 * 256];
static unsigned char *load(const char *dir, const char *name)
{
  char path[512]; snprintf(path, sizeof path, "%s/%s", dir, name);
  FILE *f = fopen(path, "rb");
  if (!f) return 0;
  unsigned char *b = malloc(384 * 256);
  assert(fread(b, 1, 384 * 256, f) == 384 * 256); fclose(f);
  return b;
}

int main(int argc, char **argv)
{
  memset(FLAT, 40, sizeof FLAT);
  for (int gy = 0; gy < 16; gy++)          /* 格级纹理 (相机抖动用) */
    for (int gx = 0; gx < 24; gx++)
      rect(TEX, gx * 16, gy * 16, 16, 16, 30 + (gx * 37 + gy * 91) % 170);

  /* 方向: 右移 160px/s (2.4s 穿画面) 只中任意/右 */
  for (int d = 1; d <= 5; d++) {
    setup(d, 2, 0);
    assert(moving(FLAT, 32, 96, 64, 64, 160, 0, 900, 100000) ==
           (d == 1 || d == 3));
  }
  /* 左/上/下各中自己方向 */
  setup(2, 2, 0); assert(moving(FLAT, 288, 96, 64, 64, -160, 0, 900, 100000));
  setup(4, 2, 0); assert(moving(FLAT, 160, 176, 64, 64, 0, -110, 900, 100000));
  setup(5, 2, 0); assert(moving(FLAT, 160, 16, 64, 64, 0, 110, 900, 100000));
  setup(3, 2, 0); assert(!moving(FLAT, 160, 16, 64, 64, 0, 110, 900, 100000));
  /* 对角 45 度: |dx|>=|dy| 边界, 右和下都可能中 (Z7II 原始像素比),
   * 只断言任意中, 不假装方向互斥 */
  setup(1, 2, 0); assert(moving(FLAT, 32, 32, 64, 64, 130, 130, 800, 100000));

  /* 速度档是最低速门: 2.4s 穿画面过档1-3 (5/4/3s), 不过 4/5 (2/1s) */
  for (int sp = 0; sp < 5; sp++) {
    setup(3, sp, 0);
    assert(moving(FLAT, 32, 96, 64, 64, 160, 0, 900, 100000) == (sp <= 2));
  }
  /* 快: 400px/s 过档5 */
  setup(3, 4, 0); assert(moving(FLAT, 16, 96, 64, 64, 400, 0, 600, 100000));
  /* 慢到档1 以下 (60px/s=6.4s 穿) 不中; 注: 抽样步长 4 下慢速
   * 高反差边还会断帧清历史, 真机慢主体灵敏度是已知未知 */
  setup(1, 0, 0); assert(!moving(FLAT, 32, 96, 64, 64, 60, 0, 1500, 100000));

  /* 区域: 顶部运动全画面中, 中央1/2 与 1/3 不中; 中央运动全中 */
  for (int a = 0; a < 3; a++) {
    setup(3, 2, a);
    assert(moving(FLAT, 32, 0, 64, 48, 160, 0, 900, 100000) == (a == 0));
    setup(3, 2, a);
    assert(moving(FLAT, 128, 96, 64, 64, 160, 0, 700, 100000));
  }
  /* 静止 / 太小 (<3 格) / 低反差 (格变化 <=12) 不中 */
  setup(1, 0, 0);
  for (int t = 0; t < 2000; t += 33) {
    memcpy(IMG, TEX, sizeof IMG);
    assert(!au_motion_frame(&S, IMG, 384, 256, 384, 100000 + t));
  }
  setup(1, 0, 0); assert(!moving(FLAT, 32, 96, 8, 8, 200, 0, 900, 100000));
  setup(1, 0, 0);
  { int hit = 0;                            /* 亮块只比背景高 10 */
    for (int t = 0; t <= 900; t += 33) {
      memset(IMG, 40, sizeof IMG);
      rect(IMG, 32 + 160 * t / 1000, 96, 64, 64, 50);
      hit |= au_motion_frame(&S, IMG, 384, 256, 384, 100000 + t);
    }
    assert(!hit); }

  /* 曝光整体跳 +40 / 渐变: shift 扣掉, 不中也不算全局作废 */
  setup(1, 0, 0);
  for (int t = 0, k = 0; t < 1500; t += 33, k++) {
    int add = k < 10 ? 0 : 40 + (k - 10) * 2;
    for (int i = 0; i < 384 * 256; i++) {
      int v = TEX[i] / 2 + add; IMG[i] = v > 255 ? 255 : v;
    }
    assert(!au_motion_frame(&S, IMG, 384, 256, 384, 100000 + t));
  }
  assert(S.mo_global == 0);
  /* 相机抖动: 全纹理横移 16px -> >50% 格变化, 整帧作废不中;
   * 挪完静止也不中 (作废帧更新了上一帧) */
  setup(1, 0, 0);
  memcpy(IMG, TEX, sizeof IMG);
  au_motion_frame(&S, IMG, 384, 256, 384, 100000);
  for (int j = 0; j < 256; j++)
    for (int i = 0; i < 384; i++)
      IMG[j * 384 + i] = TEX[j * 384 + (i + 16) % 384];
  assert(!au_motion_frame(&S, IMG, 384, 256, 384, 100033));
  assert(S.mo_global == 1 && S.mo_changed > 192);
  for (int t = 66; t < 1000; t += 33)
    assert(!au_motion_frame(&S, IMG, 384, 256, 384, 100000 + t));
  /* 连续抖动 (每帧移 16) 也不中 */
  setup(1, 0, 0);
  for (int t = 0, k = 0; t < 1200; t += 33, k++) {
    for (int j = 0; j < 256; j++)
      for (int i = 0; i < 384; i++)
        IMG[j * 384 + i] = TEX[j * 384 + (i + k * 16) % 384];
    assert(!au_motion_frame(&S, IMG, 384, 256, 384, 100000 + t));
  }
  /* 断流 >400ms: 只存不判, 历史清零; 尺寸不对无运动 */
  setup(3, 2, 0);
  assert(moving(FLAT, 32, 96, 64, 64, 160, 0, 600, 100000));
  memcpy(IMG, FLAT, sizeof IMG); rect(IMG, 200, 96, 64, 64, 230);
  assert(!au_motion_frame(&S, IMG, 384, 256, 384, 101200));
  assert(S.hist_n == 0);
  assert(!au_motion_frame(&S, IMG, 384, 216, 384, 101233));
  /* 运动停下: 一帧静止判定即清 (条件消失回等待的依据) */
  setup(3, 2, 0);
  assert(moving(FLAT, 32, 96, 64, 64, 160, 0, 600, 100000));
  memcpy(IMG, FLAT, sizeof IMG); rect(IMG, 128, 96, 64, 64, 230);
  au_motion_frame(&S, IMG, 384, 256, 384, 100733);
  assert(!au_motion_frame(&S, IMG, 384, 256, 384, 100766) && !S.mo_ok);

  /* poll: seq 去重 (同帧不重算), 帧间保持判定, 400ms 无新帧过期,
   * 无帧 fail-closed, 每 acquire 必 release */
  setup(3, 2, 0); fake_on = 1; t_lv_reset();
  { AfHost H; memset(&H, 0, sizeof H); H.token = 0x1234; int hit = 0;
    assert(!au_motion_poll(&S, &H, 99999));  /* 未 acquire: 无帧 */
    assert(au_lv_arm(&S, &H, 100000) && n_lv_acq == 1);
    for (int t = 0; t <= 900; t += 20) {    /* 20ms tick, 33ms 帧 */
      fake_seq = t / 33;
      memcpy(FAKE, FLAT, sizeof FAKE);
      rect(FAKE, 32 + 160 * (int)fake_seq * 33 / 1000, 96, 64, 64, 230);
      hit |= au_motion_poll(&S, &H, 100000 + t);
    }
    assert(hit && S.mo_frames <= 28);       /* 只新帧: 不是每 tick 一帧 */
    assert(n_lv_done == FLV_copied);        /* 领了必还 */
    fake_on = 0;
    assert(!au_motion_poll(&S, &H, 100000 + 900 + 500));  /* 过期清零 */
    setup(1, 0, 0);
    assert(!au_motion_poll(&S, &H, 200000));              /* 无帧不中 */
    /* 解除: stats 进日志, release 撞锁下拍再试, 成后槽归还 */
    S.lv_on = 1; au_lv_disarm(&S, &H, 200100);
    assert(S.lv_rel && strstr(S.log[S.log_cur], "LVSTATS entries="));
    FLV_rel_busy = 1; au_lv_release_pending(&S, &H);
    assert(S.lv_rel && FLV_on);
    au_lv_release_pending(&S, &H);
    assert(!S.lv_on && !S.lv_rel && !FLV_on && n_lv_rel == 1);
    FLV_rc = 3;                             /* 探针同卡/槽非原厂 */
    assert(!au_lv_arm(&S, &H, 200200) && !S.lv_on);
    FLV_rc = 0;
  }

  /* ---- 几何等价: 384 相位(2,2) vs 生产 96x64 相位(0,0) ---- */
  for (int d = 1; d <= 5; d++)
    equiv("dir", FLAT, d, 2, 0, 32, 96, 64, 64, 160, 0, 900);
  equiv("left", FLAT, 2, 2, 0, 288, 96, 64, 64, -160, 0, 900);
  equiv("up", FLAT, 4, 2, 0, 160, 176, 64, 64, 0, -110, 900);
  equiv("down", FLAT, 5, 2, 0, 160, 16, 64, 64, 0, 110, 900);
  equiv("diag", FLAT, 1, 2, 0, 32, 32, 64, 64, 130, 130, 800);
  equiv("offset-odd", FLAT, 3, 2, 0, 35, 99, 61, 57, 160, 0, 900);
  for (int sp = 0; sp < 5; sp++)
    equiv("speed", FLAT, 3, sp, 0, 32, 96, 64, 64, 160, 0, 900);
  equiv("fast", FLAT, 3, 4, 0, 16, 96, 64, 64, 400, 0, 600);
  equiv("slow", FLAT, 1, 0, 0, 32, 96, 64, 64, 60, 0, 1500);
  equiv("small", FLAT, 1, 0, 0, 32, 96, 8, 8, 200, 0, 900);
  for (int a = 0; a < 3; a++) {
    equiv("area-top", FLAT, 3, 2, a, 32, 0, 64, 48, 160, 0, 900);
    equiv("area-mid", FLAT, 3, 2, a, 128, 96, 64, 64, 160, 0, 700);
  }
  equiv("texture-bg", TEX, 3, 2, 0, 32, 96, 64, 64, 160, 0, 900);
  equiv("static", TEX, 1, 0, 0, 160, 96, 64, 64, 0, 0, 900);

  /* ---- 探针真帧 (静止室内场景) ---- */
  if (argc > 1) {
    unsigned char *a = load(argv[1], "LVP3_img0.gray");
    unsigned char *b = load(argv[1], "LVP3_img1.gray");
    unsigned char *c = load(argv[1], "LVP1_img0.gray");
    unsigned char *d = load(argv[1], "LVP1_img2.gray");
    unsigned char *dark = load(argv[1], "LVP2_img0.gray");
    assert(a && b && c && d && dark);
    /* 同帧重复 / 盖镜头全黑: 零变化 */
    setup(1, 0, 0);
    for (int t = 0; t < 2000; t += 33)
      assert(!au_motion_frame(&S, a, 384, 256, 384, 100000 + t));
    assert(S.mo_changed == 0);
    setup(1, 0, 0);
    for (int t = 0; t < 1000; t += 33)
      assert(!au_motion_frame(&S, dark, 384, 256, 384, 100000 + t));
    /* 数秒间隔的真静止场景两帧交替喂 (噪声/AE 微漂上限):
     * 报变化格数, 判定不许中 (重心不动) */
    setup(1, 0, 0); unsigned mx = 0;
    for (int t = 0, k = 0; t < 3000; t += 33, k++) {
      assert(!au_motion_frame(&S, k & 1 ? b : a, 384, 256, 384,
                              100000 + t));
      if (S.mo_changed > mx) mx = S.mo_changed;
    }
    printf("real LVP3 static pair: max changed cells=%u/384 global=%u\n",
           mx, S.mo_global);
    setup(1, 0, 0); mx = 0;
    for (int t = 0, k = 0; t < 3000; t += 33, k++) {
      assert(!au_motion_frame(&S, k & 1 ? d : c, 384, 256, 384,
                              100000 + t));
      if (S.mo_changed > mx) mx = S.mo_changed;
    }
    printf("real LVP1 static pair: max changed cells=%u/384 global=%u\n",
           mx, S.mo_global);
    /* 真背景 + 移动亮块 (人造运动): 右中, 左不中, 顶部中央区不中 */
    setup(3, 2, 0); assert(moving(a, 32, 96, 64, 64, 160, 0, 900, 100000));
    setup(2, 2, 0); assert(!moving(a, 32, 96, 64, 64, 160, 0, 900, 100000));
    setup(3, 2, 1); assert(!moving(a, 32, 0, 64, 48, 160, 0, 900, 100000));
    equiv("real-bg", a, 3, 2, 0, 32, 96, 64, 64, 160, 0, 900);
    equiv("real-bg-left", a, 2, 2, 0, 32, 96, 64, 64, 160, 0, 900);
    equiv("real-area", a, 3, 2, 1, 32, 0, 64, 48, 160, 0, 900);
    /* 真帧整体平移 8px/帧 (手持抖): 只报数不断言全局 --
     * 暗室内场景平坦, 变化格可能不过 50%, 这正是真机要测的 */
    setup(1, 0, 0); int hit = 0; mx = 0;
    for (int t = 0, k = 0; t < 990; t += 33, k++) {
      for (int j = 0; j < 256; j++)
        for (int i = 0; i < 384; i++) {
          int x = i + k * 8; IMG[j * 384 + i] = a[j * 384 + (x > 383 ? 383 : x)];
        }
      hit |= au_motion_frame(&S, IMG, 384, 256, 384, 100000 + t);
      if (S.mo_changed > mx) mx = S.mo_changed;
    }
    printf("real whole-frame pan 8px/frame: hit=%d max changed=%u/384 "
           "global=%u (reported, not asserted)\n", hit, mx, S.mo_global);
  }
  printf("test_motion_host PASS\n");
  return 0;
}
