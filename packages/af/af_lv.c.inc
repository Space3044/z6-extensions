/* 取景灰度帧 (2026-12-20 自固件 G 空洞宿主搬入 AF 包, 用户决定:
 * 唯一消费者就是本包运动差分, 固件空间让出来). 行为等价搬移:
 * 同一 ABI (cfg/out/stats 字节布局、0 成/1 忙/2 坏/3 状态)、
 * 同一验证链与拷后复核、同一节流/点采样/双缓冲最新胜出、
 * 同一缓存维护 (DCCMVAC clean + 屏障, 绝不纯 invalidate)、
 * 钩子恒以原厂关联函数的返回值返回. 原固件宿主合同与真机
 * 探针证据见 loader-research/lvframe-{A..E,api}.md (研究区).
 *
 * 机制: 无静态钩子、无定时器. 原厂识别七个阶段表 (0x200..
 * 0x206) 的关联阶段函数指针在 RAM, 执行器每 job 现读, 原厂
 * 运行时无人重写 (注册只有开机一处, scatter 只在开机搬一次
 * -- 故关机/摘包重启槽必回原厂, 不留陈指针; 息屏唤醒不重新
 * 加载包, 包体与槽同在 RAM, 钩子仍有效). acquire 校验七槽
 * 原厂值 + 原厂序言后换成本包钩子, release 只恢复仍指向本
 * 钩子的槽. 包不在卡上/未上膛 = 槽原厂、零开销, 完全原厂.
 * 包加载比固件晚不影响: acquire 本就只在自动拍摄上膛校验
 * (worker) 时发生, 从不在 INIT. 防重复接管: 单 token, 槽非
 * 原厂 (探针同卡/上轮未卸) 一律回 3 拒绝, 不叠钩.
 *
 * 状态: malloc 一次不释放 (160B, 包状态 adr.w 预算装不下),
 * 指针字住包体 RAM (探针 afw_probe_ptr 同款, 写后 clean);
 * 钩子在识别任务上下文靠它找状态, 无 ctx. 钩内不拿等待锁
 * (trylock 撞了丢帧)、不分配、不写卡、不调原厂 API (只读
 * 固定地址 + 最后调原厂关联函数本身); 灰度平面只在 job
 * 拥有帧引用时同步拷, 拷后复核不过整帧丢弃计数.
 * 视频 384x216 现状保持: 尺寸链照收 (cap 够则拷), 运动判定
 * 仍只认 384x256, 与固件宿主时期逐项相同.
 *
 * 分发口径: aflv_* 是包内单一帧流 (单消费者 claim). 后续
 * 运动主体对焦/防遮挡要同一帧时, 在包内做一层共享 claim
 * 分发, 不得第二次 acquire, 不得再换槽. 本版不做那些功能. */

typedef struct {
  volatile u32 token, active, busy, buf[2], cap, step, div,
               phase, held, ready, gen, dims, entries, copied,
               drop_busy, invalid, drop_other;
  volatile u32 meta[2][11];     /* 每缓冲 44B, 布局同原宿主 */
} AflvState;
_Static_assert(sizeof(AflvState) == 160, "lv state 160B");

#define AFLV_STOCK_FN   0x100B9469u  /* 原厂关联 (Thumb) */
#define AFLV_STOCK_CODE 0x100B9468u
#define AFLV_PROLOGUE   0x6841B510u  /* push {r4,lr}; ldr r1,[r0,#4] */
#define AFLV_OWNER      0xC2528C58u  /* 识别帧引用 owner */
#define AFLV_DISPLAY    0xC18237E6u  /* 0 LCD 1 HDMI 2 EVF */
static const u32 aflv_slots[7] = {
  0xC18BA410u, 0xC18BA8F8u, 0xC18BB74Cu, 0xC18BB010u,
  0xC18BBD28u, 0xC18BC94Cu, 0xC18BC210u };
static const u32 aflv_descs[7] = {
  0xC18BA89Cu, 0xC18BAFB4u, 0xC18BBCCCu, 0xC18BB6CCu,
  0xC18BC1B4u, 0xC18BCECCu, 0xC18BC8CCu };

#ifndef AFLV_R32
#define AFLV_R32(a) (*(const volatile u32 *)(unsigned long)(a))
#define AFLV_R16(a) (*(const volatile u16 *)(unsigned long)(a))
#define AFLV_R8(a)  (*(const volatile u8 *)(unsigned long)(a))
#define AFLV_W32(a, v) (*(volatile u32 *)(unsigned long)(a) = (v))
#endif
#ifndef AFLV_MALLOC
#define AFLV_MALLOC(n) \
  ((u32 (*)(u32, u32))(unsigned long)0x10164A45u)((n), 0u)
#endif
#ifndef AFLV_STOCK_CALL
#define AFLV_STOCK_CALL(job) \
  ((int (*)(u32))(unsigned long)AFLV_STOCK_FN)(job)
#endif

#ifdef __arm__
__asm__(".syntax unified\n.thumb\n.text\n.p2align 2\n"
        ".global aflv_state_ptr\n.hidden aflv_state_ptr\n"
        "aflv_state_ptr: .word 0\n");
extern volatile u32 aflv_state_ptr __attribute__((visibility("hidden")));
#define AFLV_PTR aflv_state_ptr
static void aflv_clean(u32 a)
{ __asm__ volatile("mcr p15, #0, %0, c7, c10, #1" :: "r"(a & ~63u)
                   : "memory"); }
static void aflv_dsb(void)
{ __asm__ volatile("dsb sy" ::: "memory"); }
static int aflv_trylock(AflvState *s)   /* 0 锁住 / 1 忙, 永不等 */
{
  u32 old, rc;
  __asm__ volatile(
      "ldrex %0, [%2]\n cmp %0, #0\n bne 1f\n"
      "strex %1, %3, [%2]\n cmp %1, #0\n bne 1f\n"
      "dmb sy\n movs %1, #0\n b 2f\n"
      "1: clrex\n movs %1, #1\n 2:\n"
      : "=&r"(old), "=&r"(rc)
      : "r"(&s->busy), "r"(1u) : "cc", "memory");
  return (int)rc;
}
static void aflv_unlock(AflvState *s)
{
  __asm__ volatile("dmb sy" ::: "memory");
  s->busy = 0;
  __asm__ volatile("dmb sy" ::: "memory");
}
#else
static volatile u32 aflv_state_word;
#define AFLV_PTR aflv_state_word
static void aflv_clean(u32 a) { (void)a; }
static void aflv_dsb(void) {}
static int aflv_trylock(AflvState *s)
{ if (s->busy) return 1; s->busy = 1; return 0; }
static void aflv_unlock(AflvState *s) { s->busy = 0; }
#endif

static AflvState *aflv_state(void)
{ return (AflvState *)(unsigned long)AFLV_PTR; }

static int aflv_hook(u32 job);

static int aflv_version(void) { return 1; }

/* cfg 32B: size_version(32|1<<16) token buf0 buf1 cap step
 * divider reserved (同原宿主) */
static int aflv_acquire(const void *cfgp)
{
  const u32 *c = (const u32 *)cfgp;
  if (!c || ((u32)(unsigned long)c & 3u)) return 2;
  if ((c[0] & 0xFFFFu) < 32u || (c[0] >> 16) != 1u) return 2;
  if (!c[1]) return 2;
  if (!c[2] || (c[2] & 3u) || !c[3] || (c[3] & 3u) || c[2] == c[3])
    return 2;
  if (c[4] < 1024u || c[4] > 0x100000u) return 2;
  if (c[5] != 1u && c[5] != 2u && c[5] != 4u) return 2;
  if (c[6] < 1u || c[6] > 30u) return 2;
  AflvState *s = aflv_state();
  if (!s) {                     /* malloc 一次不释放, 行对齐 */
    u32 raw = AFLV_MALLOC(sizeof(AflvState) + 64u);
    if (!raw) return 3;
    u32 blk = (raw + 63u) & ~63u;
    u8 *p = (u8 *)(unsigned long)blk;
    for (u32 i = 0; i < sizeof(AflvState); i++) p[i] = 0;
    AFLV_PTR = blk;
#ifdef __arm__
    aflv_clean((u32)(unsigned long)&aflv_state_ptr);
    aflv_dsb();
#endif
    s = (AflvState *)(unsigned long)blk;
  }
  if (aflv_trylock(s)) return 1;
  int rc = 1;
  if (s->token) goto out;
  rc = 3;
  if (AFLV_R32(AFLV_STOCK_CODE) != AFLV_PROLOGUE) goto out;
  for (u32 i = 0; i < 7u; i++)
    if (AFLV_R32(aflv_slots[i]) != AFLV_STOCK_FN) goto out;
  /* 状态先, 槽最后; 全程持锁, 钩子早进只丢一帧 */
  s->buf[0] = c[2]; s->buf[1] = c[3]; s->cap = c[4];
  s->step = c[5] | ((c[5] == 2u ? 1u : c[5] == 4u ? 2u : 0u) << 8);
  s->div = c[6]; s->phase = c[6] - 1u;
  s->held = s->ready = 0xFFFFFFFFu;
  s->gen = s->dims = s->entries = s->copied = 0;
  s->drop_busy = s->invalid = s->drop_other = 0;
  s->token = c[1]; s->active = 1;
  aflv_dsb();
  for (u32 i = 0; i < 7u; i++) {
    AFLV_W32(aflv_slots[i],
             (u32)(unsigned long)(void *)aflv_hook | 1u);
    aflv_clean(aflv_slots[i]);
  }
  aflv_dsb();
  rc = 0;
out:
  aflv_unlock(s);
  return rc;
}

static int aflv_release(u32 token)
{
  AflvState *s = aflv_state();
  if (!s) return 3;
  if (aflv_trylock(s)) return 1;
  if (!token || s->token != token) { aflv_unlock(s); return 1; }
  s->active = 0;
  aflv_dsb();
  u32 hook = (u32)(unsigned long)(void *)aflv_hook | 1u;
  for (u32 i = 0; i < 7u; i++)
    if (AFLV_R32(aflv_slots[i]) == hook) {
      AFLV_W32(aflv_slots[i], AFLV_STOCK_FN);
      aflv_clean(aflv_slots[i]);
    }
  aflv_dsb();
  s->token = 0; s->held = s->ready = 0xFFFFFFFFu;
  aflv_unlock(s);
  return 0;
}

/* claim 最新帧; out 52B: size_version + meta 11 字 + buffer */
static int aflv_frame(u32 token, void *outp)
{
  u32 *o = (u32 *)outp;
  if (!o || ((u32)(unsigned long)o & 3u)) return 2;
  AflvState *s = aflv_state();
  if (!s) return 3;
  if (aflv_trylock(s)) return 1;
  int rc = 1;
  if (!token || s->token != token) goto out;
  if (s->held != 0xFFFFFFFFu || s->ready == 0xFFFFFFFFu) goto out;
  u32 b = s->ready;
  s->held = b; s->ready = 0xFFFFFFFFu;
  o[0] = 52u | (1u << 16);
  for (u32 i = 0; i < 11u; i++) o[1 + i] = s->meta[b][i];
  o[12] = s->buf[b];
  rc = 0;
out:
  aflv_unlock(s);
  return rc;
}

static int aflv_done(u32 token)
{
  AflvState *s = aflv_state();
  if (!s) return 3;
  if (aflv_trylock(s)) return 1;
  int rc = 1;
  if (token && s->token == token) { s->held = 0xFFFFFFFFu; rc = 0; }
  aflv_unlock(s);
  return rc;
}

static int aflv_stats(u32 token, void *outp)  /* 无锁快照 */
{
  u32 *o = (u32 *)outp;
  if (!o || ((u32)(unsigned long)o & 3u)) return 2;
  AflvState *s = aflv_state();
  if (!s) return 3;
  if (!token || s->token != token) return 1;
  o[0] = 32u | (1u << 16);
  o[1] = s->entries; o[2] = s->copied; o[3] = s->drop_busy;
  o[4] = s->invalid; o[5] = s->drop_other; o[6] = s->gen;
  o[7] = s->active;
  return 0;
}

/* 钩子: job 在识别任务同步上下文. 验证链 = 原宿主/探针逐项;
 * 任一不过丢帧计数, 最后恒调原厂关联并原样返回其值. */
static int aflv_hook(u32 job)
{
  AflvState *s = aflv_state();
  if (!s || !s->active) return AFLV_STOCK_CALL(job);
  s->entries++;
  if (aflv_trylock(s)) { s->drop_busy++; return AFLV_STOCK_CALL(job); }
  u32 seq, id, fdesc, w, h, stride, frame, img;
  if (!s->active) goto unlock;
  if (!job || (job & 3u)) goto invalid;
  seq = AFLV_R32(job);
  {
    u32 desc = AFLV_R32(job + 0x0Cu), i;
    for (i = 0; i < 7u; i++) if (desc == aflv_descs[i]) break;
    if (i == 7u) goto invalid;
    id = AFLV_R32(desc + 4u);
  }
  if (AFLV_R32(job + 4u) || AFLV_R32(job + 0x80u)) goto invalid;
  if (!(AFLV_R32(job + 0x1Cu) & 0x20u)) goto invalid;
  if (AFLV_R32(job + 0x184u)) goto invalid;
  frame = AFLV_R32(job + 0x180u);
  if (!frame || (frame & 3u)) goto invalid;
  if (AFLV_R32(AFLV_OWNER) != frame) goto invalid;
  if (!(AFLV_R32(frame + 0x138u) & 4u)) goto invalid;
  if (AFLV_R32(frame + 8u) != seq) goto invalid;
  fdesc = AFLV_R32(frame + 0x74u);
  if (fdesc < 0x40000000u || (fdesc & 3u)) goto invalid;
  img = AFLV_R32(job + 0xDCu);
  if (AFLV_R32(fdesc + 0x44u) != img) goto invalid;
  stride = AFLV_R16(job + 0xACu);
  w = AFLV_R16(job + 0xBAu);
  h = AFLV_R16(job + 0xBCu);
  if (w < 32u || w > 1024u || h < 32u || h > 768u) goto invalid;
  if (stride < w || stride > 2048u) goto invalid;
  if (stride * h > 0x180000u) goto invalid;
  if (img < 0x40000000u || (img & 3u)) goto invalid;
  if (img + stride * h < img) goto invalid;
  {                             /* 节流: 只数有效 job */
    u32 phase = s->phase + 1u;
    if (phase < s->div) { s->phase = phase; goto unlock; }
    s->phase = 0;
  }
  {
    u32 step = s->step & 0xFFu, shift = s->step >> 8;
    u32 ow = (w + step - 1u) >> shift, oh = (h + step - 1u) >> shift;
    u32 bytes = ow * oh;
    if (bytes > s->cap) goto other;
    u32 target = s->held == 0u ? 1u : 0u;  /* 永不写 held */
    if (s->ready == target) s->ready = 0xFFFFFFFFu;
    u32 dst = s->buf[target];
    if (step == 1u && !(w & 3u) && !(stride & 3u)) {
      u32 *d = (u32 *)(unsigned long)dst;
      for (u32 y = 0; y < oh; y++)
        for (u32 x = 0; x < w / 4u; x++)
          *d++ = AFLV_R32(img + y * stride + x * 4u);
    } else {
      u8 *d = (u8 *)(unsigned long)dst;
      for (u32 y = 0; y < oh; y++)
        for (u32 x = 0; x < ow; x++)
          *d++ = AFLV_R8(img + y * stride * step + x * step);
    }
    /* 拷后复核 (探针): owner/序号/反引用/job 图指针/引用位 */
    if (AFLV_R32(AFLV_OWNER) != frame) goto other;
    if (AFLV_R32(frame + 8u) != seq) goto other;
    if (AFLV_R32(fdesc + 0x44u) != img) goto other;
    if (AFLV_R32(job + 0xDCu) != img) goto other;
    if (!(AFLV_R32(frame + 0x138u) & 4u)) goto other;
    for (u32 a = dst & ~63u; a < dst + bytes; a += 64u) aflv_clean(a);
    aflv_dsb();
    u32 dims = w | (h << 16);
    if (dims != s->dims) { s->dims = dims; s->gen++; }
    volatile u32 *m = s->meta[target];
    m[0] = seq; m[1] = AFLV_R32(job + 0x90u); m[2] = id;
    m[3] = s->dims; m[4] = ow | (oh << 16);
    m[5] = step | ((u32)AFLV_R8(AFLV_DISPLAY) << 8) | (stride << 16);
    m[6] = AFLV_R32(job + 0x1Cu); m[7] = AFLV_R32(job + 0x1B4u);
    m[8] = AFLV_R32(job + 0x1BCu); m[9] = s->gen;
    m[10] = AFLV_R32(job + 0x1C0u);
    aflv_dsb();
    s->ready = target;
    s->copied++;
    goto unlock;
  }
invalid:
  s->invalid++;
  goto unlock;
other:
  s->drop_other++;
unlock:
  aflv_unlock(s);
  return AFLV_STOCK_CALL(job);
}
