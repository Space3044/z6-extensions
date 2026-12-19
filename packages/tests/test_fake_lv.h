/* 假 lv_* 宿主 (host 测试共用): 按 lvframe-api.md 合同的最小
 * 形态 -- 单消费者、step 点采样进包双缓冲、只给新帧 (最新
 * 胜出)、领了须还、release 可撞锁回 BUSY. 场景由各测试的
 * t_lv_next(&seq,&px) 给 (384x256 原图或 0=暂无帧). 不证真机:
 * 真钩子/校验链/跨核在 loader 的 test_lv_unicorn 与探针. */
#include <sys/mman.h>
static int t_lv_next(unsigned *seq, const unsigned char **px);
static int FLV_on, FLV_held = -1, FLV_rc, FLV_rel_busy;
static unsigned FLV_cfg[8], FLV_gen = 1, FLV_entries, FLV_copied;
static unsigned n_lv_acq, n_lv_rel, n_lv_frame, n_lv_done;
static long FLV_last = -1;
static unsigned t_lv_malloc(unsigned n)
{
  /* 包里缓冲是 u32: host 也要 32 位地址 */
  void *p = mmap(0, n, PROT_READ | PROT_WRITE,
                 MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
  assert(p != MAP_FAILED);
  return (unsigned)(unsigned long)p;
}
static int t_lv_acquire(const void *c)
{
  memcpy(FLV_cfg, c, 32); n_lv_acq++;
  if (FLV_rc) return FLV_rc;
  if (FLV_on) return 1;                 /* 单消费者 */
  assert(FLV_cfg[0] == (32u | 1u << 16) && FLV_cfg[1] &&
         FLV_cfg[2] && FLV_cfg[3] == FLV_cfg[2] + FLV_cfg[4] &&
         FLV_cfg[4] == 6144 && FLV_cfg[5] == 4 && FLV_cfg[6] == 1 &&
         !FLV_cfg[7]);                  /* step4/div1/cap 决定钉死 */
  FLV_on = 1; FLV_held = -1; FLV_last = -1;
  FLV_entries = FLV_copied = 0;
  return 0;
}
static int t_lv_release(unsigned tk)
{
  assert(tk == FLV_cfg[1]);
  if (FLV_rel_busy > 0) { FLV_rel_busy--; return 1; }  /* 钩子占锁 */
  FLV_on = 0; FLV_held = -1; n_lv_rel++;
  return 0;
}
static int t_lv_frame(unsigned tk, void *out)
{
  unsigned seq; const unsigned char *px; unsigned *o = out;
  n_lv_frame++;
  if (!FLV_on || tk != FLV_cfg[1] || FLV_held >= 0) return 1;
  if (!t_lv_next(&seq, &px) || (long)seq == FLV_last) return 1;
  FLV_last = seq; FLV_entries++; FLV_copied++;
  int b = (int)(FLV_copied & 1);
  unsigned char *d = (unsigned char *)(unsigned long)FLV_cfg[2 + b];
  for (int y = 0; y < 64; y++)          /* 宿主 step4: 相位 (0,0) */
    for (int x = 0; x < 96; x++) d[y * 96 + x] = px[y * 4 * 384 + x * 4];
  FLV_held = b;
  memset(o, 0, 52);
  o[0] = 52u | 1u << 16; o[1] = seq; o[3] = 0x200;
  o[4] = 384u | 256u << 16; o[5] = 96u | 64u << 16;
  o[6] = 4u | 384u << 16; o[10] = FLV_gen; o[12] = FLV_cfg[2 + b];
  return 0;
}
static int t_lv_done(unsigned tk)
{
  (void)tk; assert(FLV_held >= 0); FLV_held = -1; n_lv_done++; return 0;
}
static int t_lv_stats(unsigned tk, void *out)
{
  unsigned *o = out; (void)tk;
  memset(o, 0, 32);
  o[0] = 32u | 1u << 16; o[1] = FLV_entries; o[2] = FLV_copied;
  o[6] = FLV_gen; o[7] = (unsigned)FLV_on;
  return FLV_on ? 0 : 1;
}
static void t_lv_reset(void)
{
  FLV_on = 0; FLV_held = -1; FLV_rc = 0; FLV_rel_busy = 0; FLV_gen = 1;
  n_lv_acq = n_lv_rel = n_lv_frame = n_lv_done = 0; FLV_last = -1;
}
#define AU_LV_ACQUIRE(c) t_lv_acquire(c)
#define AU_LV_RELEASE(tk) t_lv_release(tk)
#define AU_LV_FRAME(tk, o) t_lv_frame((tk), (o))
#define AU_LV_DONE(tk) t_lv_done(tk)
#define AU_LV_STATS(tk, o) t_lv_stats((tk), (o))
#define AU_LV_VERSION() 1
#define AU_LV_MALLOC(n) t_lv_malloc(n)
