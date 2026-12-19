/* Z6 AF 框颜色 + 距离显示 (2026-12-18 A 线片段, 整合版,
 * 整合当时未真机; 随 AF 整包使用过, 逐项验收无记录,
 * 见 ../README.md 文末).
 * 整合改动 (安全/最小写, 见 ../integration.md): 内存访问宏化供
 * 合成内存测试 (相机上同直读); cmd07 命令表校验失败不缓存
 * (服务未就绪不整机禁用, 过了才缓存, 仍 fail-closed); 菜单门移到读数后
 * 并更新距离基线 (菜单藏横幅即让出,
 * 出菜单不因旧基线冒横幅). 其余逻辑同 A 线原样.
 *
 * 规格/证据分级见同目录 A-colour-distance.md. 地址全部来自
 * z6-af2-partA/C + afprobe 真机日志, 本文件不引入新地址.
 *
 * 集成合同 (父级负责):
 *  - 抄 afprobe C 管线 (clang thumbv7em -fPIC -ffreestanding, 只 .text,
 *    无未定义符号): 本文件无全局可写量、无 libm、无 64 位除法;
 *    宿主 HUD 入口经 AfCdHost 函数指针进来 (地址从当批 manifest 取,
 *    |1 Thumb 位由胶水保证), 不在本文件抄死.
 *  - 共享轮询 tick 调 af_cd_tick() (名义 20ms 即可; 真机实到平均
 *    27.6ms/最大 270ms, 故本文件所有时限按传入的 ms 时钟算, 不数 tick).
 *    只要颜色或距离任一开关开, tick 就必须在跑 -- 颜色靠它发现
 *    切视频并恢复原厂表, 距离靠它到期收横幅.
 *  - 开关动作里可直接调 af_cd_tick() 一次让关开关立即生效, 也可等
 *    下个 tick. token 用 AF 包 state 指针 (与包内其他 HUD 共用一个
 *    token 时, 包内必须自己仲裁: 本文件假定距离是 AF 包内唯一的
 *    HUD 发布者, 见规格 §2.5).
 *  - now_ms 单调 ms (u32 回卷安全: 全部用有符号差).
 */

typedef unsigned char afcd_u8;
typedef unsigned short afcd_u16;
typedef unsigned afcd_u32;
typedef int afcd_s32;

typedef struct {
  int (*hud_show)(const void *desc);
  int (*hud_clear)(afcd_u32 token);
  int (*hud_state)(void);          /* 可为 0: 退化为不查菜单隐藏 */
} AfCdHost;

typedef struct {
  const AfCdHost *host;
  afcd_u32 token;
  afcd_u8 colour_applied;          /* 表当前是我们的值 */
  afcd_u8 colour_broken;           /* 校验不过, 本次开机永不写表 */
  afcd_u8 colour_checked;
  afcd_u8 dist_owning;             /* 横幅是我们占的 (show 成功过) */
  afcd_u8 lens_seen;               /* 已建立镜头/距离基线 */
  afcd_u8 fine_seen_nonzero;       /* 本支镜头见过细位置 >0 (inf 门) */
  afcd_u8 table_checked, table_ok; /* cmd07 命令表校验缓存 */
  afcd_u32 lens_id0, lens_id1;     /* C18D40EC 型号类 / C18D40F4 序列号 */
  afcd_u32 last_raw;               /* 上次有效距离原始码, 0=无基线 */
  afcd_u32 active_until;           /* 距离横幅活动截止 ms */
  afcd_u32 next_publish;           /* 发布节流 */
  char shown[12];                  /* 已发布文案键 ("I"=无限远) */
} AfCdState;

/* ---- 固定地址 (证据见规格 §1.1/§2.1) ---- */
#define AFCD_STYLE_TABLE 0xC181B860u  /* 17x9 u16, 行距 18B */
#define AFCD_CTX         0xC24CC980u  /* u8: 0 照片 / 1 视频 */
#define AFCD_MSG         0xC1F973ECu  /* +0x44 区域 +0x45 模式 +0x7C 工作中 */
#define AFCD_INPUT_W0    0xC1F90DF8u  /* bit31 半按 / bit29 竖拍半按 */
#define AFCD_LENS_READY  0xC18D4090u  /* u8 ==1 就绪 */
#define AFCD_LENS_IDS    0xC18D40ECu  /* +0 型号类 u32, +8 序列号 u32 */
#define AFCD_DIST_GLOBAL 0xC18D4114u  /* u32; 原生=cmd07 距离 u16 原样 */
#define AFCD_CMDTAB07    0xC18DB6D8u  /* +8/+0xC/+0x10 三缓冲指针 */
#define AFCD_CMD07_B0    0xC2808AC0u
#define AFCD_CMD07_B1    0xC2808C00u
#define AFCD_CMD07_B2    0xC2808D40u

#define AFCD_GREEN 0x0102u            /* 显示 + 纯绿 00FF00 */
#define AFCD_DIST_HOLD_MS 2500u       /* 停手后留多久 (Z30 SHOW_MS 原值) */
#define AFCD_DIST_DIFF 32             /* 距离码变化门限 (Z30 同: >32 才算转环,
                                         基线也只在越门时更新, 慢转会累积越门) */
#define AFCD_PUBLISH_MS 100u          /* 文案变化发布节流 */
#define AFCD_BUSY_RETRY_MS 250u       /* 横幅被占时的重试图距 */

#ifndef AFCD_RD8
#define AFCD_RD8(a)  (*(volatile afcd_u8  *)(unsigned long)(a))
#define AFCD_RD16(a) (*(volatile afcd_u16 *)(unsigned long)(a))
#define AFCD_RD32(a) (*(volatile afcd_u32 *)(unsigned long)(a))
#define AFCD_WR16(a,v) (*(volatile afcd_u16 *)(unsigned long)(a) = (v))
#endif
static afcd_u8 afcd_r8(afcd_u32 a) { return AFCD_RD8(a); }
static afcd_u32 afcd_r32(afcd_u32 a) { return AFCD_RD32(a); }
/* cmd07 +0x2F/+0x31 是奇地址 u16: 逐字节读, 不赌非对齐访问 */
static afcd_u32 afcd_r16u(afcd_u32 a) {
  return (afcd_u32)afcd_r8(a) | ((afcd_u32)afcd_r8(a + 1) << 8);
}
static int afcd_due(afcd_u32 now, afcd_u32 t) {
  return (afcd_s32)(now - t) >= 0;
}

/* ================= 框颜色 =================
 * 只改 AF-C 三行: 6 特殊(启动约133ms) / 7 工作无结果 / 8 对上,
 * 列 1-4 固定 + 6 主体 + 7 跟踪画面1 + 8 跟踪中, 外加行8列5 普通
 * 自动对上. 共 22 格, 全部 0x0102. 不动: 列0 (微点/非法兜底),
 * 行6/7 列5 (原厂隐藏, 不解除隐藏 -- 见规格 §1.3 限制),
 * 行5 空闲, 行9 没对上 (红闪保留), AF-S/AF-F/MF 全部行.
 * 原厂值是探针真机逐格核对过的常量, 恢复写常量, 不写运行时存档. */
typedef struct { afcd_u8 row, col; afcd_u16 stock; } AfCdCell;
static const AfCdCell AFCD_CELLS[] = {
  {6,1,0x0104},{6,2,0x0104},{6,3,0x0104},{6,4,0x0104},
  {6,6,0x0105},{6,7,0x0105},{6,8,0x0105},
  {7,1,0x0101},{7,2,0x0101},{7,3,0x0101},{7,4,0x0101},
  {7,6,0x0100},{7,7,0x0100},{7,8,0x0100},
  {8,1,0x0101},{8,2,0x0101},{8,3,0x0101},{8,4,0x0101},
  {8,5,0x0101},
  {8,6,0x0100},{8,7,0x0100},{8,8,0x0100},
};
#define AFCD_NCELLS (sizeof(AFCD_CELLS) / sizeof(AFCD_CELLS[0]))

static afcd_u32 afcd_cell(const AfCdCell *c) {
  return AFCD_STYLE_TABLE + c->row * 18u + c->col * 2u;
}

/* 写前全量校验: 每格必须是原厂值或我们的目标值. 任一不符 =
 * 地址/版本/别人改过, 本次开机整项禁用, 一格不写 (fail-closed). */
static int afcd_colour_check(AfCdState *s) {
  unsigned i;
  if (s->colour_checked) return !s->colour_broken;
  s->colour_checked = 1;
  for (i = 0; i < AFCD_NCELLS; i++) {
    afcd_u16 v = AFCD_RD16(afcd_cell(&AFCD_CELLS[i]));
    if (v != AFCD_CELLS[i].stock && v != AFCD_GREEN) {
      s->colour_broken = 1;
      return 0;
    }
  }
  return 1;
}

static void afcd_colour_write(AfCdState *s, int on) {
  unsigned i;
  if (on == (int)s->colour_applied) return;   /* 只在边沿写, 不重断言 */
  if (on && !afcd_colour_check(s)) return;
  for (i = 0; i < AFCD_NCELLS; i++)
    AFCD_WR16(afcd_cell(&AFCD_CELLS[i]),
              on ? (afcd_u16)AFCD_GREEN : AFCD_CELLS[i].stock);
  s->colour_applied = (afcd_u8)on;
}

/* ================= 距离 =================
 * 原生镜头: 距离 u16 是尼康对数码 x256, 米 = 0.01 * 10^(code/40),
 * code = raw/256 (真机: 0x4400=0.50m 恰为 24-200 标称最近;
 * 0x7984 折 10.9m 是该镜头 24mm 饱和值, 不是真实距离).
 * 下表 code 32..160 的毫米数 (10*10^(code/40) 四舍五入), 低字节
 * 线性插值 (误差 <0.1%, 远小于镜头报告步进约 3%). */
static const afcd_u32 AFCD_MM[] = {
  63, 67, 71, 75, 79, 84, 89, 94,
  100, 106, 112, 119, 126, 133, 141, 150,
  158, 168, 178, 188, 200, 211, 224, 237,
  251, 266, 282, 299, 316, 335, 355, 376,
  398, 422, 447, 473, 501, 531, 562, 596,
  631, 668, 708, 750, 794, 841, 891, 944,
  1000, 1059, 1122, 1189, 1259, 1334, 1413, 1496,
  1585, 1679, 1778, 1884, 1995, 2113, 2239, 2371,
  2512, 2661, 2818, 2985, 3162, 3350, 3548, 3758,
  3981, 4217, 4467, 4732, 5012, 5309, 5623, 5957,
  6310, 6683, 7079, 7499, 7943, 8414, 8913, 9441,
  10000, 10593, 11220, 11885, 12589, 13335, 14125, 14962,
  15849, 16788, 17783, 18836, 19953, 21135, 22387, 23714,
  25119, 26607, 28184, 29854, 31623, 33497, 35481, 37584,
  39811, 42170, 44668, 47315, 50119, 53088, 56234, 59566,
  63096, 66834, 70795, 74989, 79433, 84140, 89125, 94406,
  100000,
};
#define AFCD_RAW_MIN 8192u    /* code 32 = 0.063m, 以下当无效 */
#define AFCD_RAW_MAX 40960u   /* code 160 = 100m, 以上当无效 */

static afcd_u32 afcd_raw_mm(afcd_u32 raw) {
  afcd_u32 c = (raw >> 8) - 32, f = raw & 255;
  if (c >= 128) return AFCD_MM[128];
  return AFCD_MM[c] + (AFCD_MM[c + 1] - AFCD_MM[c]) * f / 256;
}

/* "0.50 m" / "1.82 m" (<10m 两位小数) / "10.9 m" (>=10m 一位).
 * 返回长度. out 至少 12 字节. */
static unsigned afcd_fmt(char *out, afcd_u32 mm) {
  char rev[6];
  unsigned n = 0, r = 0;
  afcd_u32 whole, frac, fdig;
  afcd_u32 centi = (mm + 5) / 10;             /* 0.01m 单位 */
  if (centi < 1000) { whole = centi / 100; frac = centi % 100; fdig = 2; }
  else { afcd_u32 d = (mm + 50) / 100; whole = d / 10; frac = d % 10; fdig = 1; }
  if (!whole) rev[r++] = '0';
  while (whole) { rev[r++] = (char)('0' + whole % 10); whole /= 10; }
  while (r) out[n++] = rev[--r];
  out[n++] = '.';
  if (fdig == 2) out[n++] = (char)('0' + frac / 10);
  out[n++] = (char)('0' + frac % 10);
  out[n++] = ' ';
  out[n++] = 'm';
  out[n] = 0;
  return n;
}

/* 读一次距离. 返回 1 有效: *raw 原始码, *inf 是否判无限远.
 * 门 (任一不过 = 无效, 调用者收横幅, 不显示假数):
 *  就绪==1; cmd07 命令表指针与静态期望一致 (探针同款校验);
 *  全局在对数码合理域内; 且全局恰等于 cmd07 双缓冲某一
 *  份的距离 u16 (真机 735/735 样本成立; FTZ 全局是毫米表
 *  值, 一般过不了这道对账 -- 一期不显示 FTZ, 见规格 §2.2).
 * 细位置取距离对上的那份; 两份都对上且细位置不一致时细位置
 * 作废 (只显数字, 不判无限远). 双缓冲奇偶相位未知, 不猜. */
static int afcd_dist_read(AfCdState *s, afcd_u32 *raw, int *inf) {
  afcd_u32 g, d1, d2, f1, f2, fine;
  int m1, m2, fine_ok;
  *inf = 0;
  if (afcd_r8(AFCD_LENS_READY) != 1) return 0;
  if (!s->table_checked) {
    s->table_ok = afcd_r32(AFCD_CMDTAB07 + 8) == AFCD_CMD07_B0 &&
                  afcd_r32(AFCD_CMDTAB07 + 0xC) == AFCD_CMD07_B1 &&
                  afcd_r32(AFCD_CMDTAB07 + 0x10) == AFCD_CMD07_B2;
    s->table_checked = s->table_ok;  /* 失败不缓存: 就绪竞态不整机禁用 */
  }
  if (!s->table_ok) return 0;
  /* 换镜头: 清基线与细位置学习 (序列号/型号任一变) */
  if (!s->lens_seen || afcd_r32(AFCD_LENS_IDS) != s->lens_id0 ||
      afcd_r32(AFCD_LENS_IDS + 8) != s->lens_id1) {
    s->lens_id0 = afcd_r32(AFCD_LENS_IDS);
    s->lens_id1 = afcd_r32(AFCD_LENS_IDS + 8);
    s->lens_seen = 1;
    s->fine_seen_nonzero = 0;
    s->last_raw = 0;
  }
  g = afcd_r32(AFCD_DIST_GLOBAL);
  if (g < AFCD_RAW_MIN || g > AFCD_RAW_MAX) return 0;
  d1 = afcd_r16u(AFCD_CMD07_B1 + 0x2F); f1 = afcd_r16u(AFCD_CMD07_B1 + 0x31);
  d2 = afcd_r16u(AFCD_CMD07_B2 + 0x2F); f2 = afcd_r16u(AFCD_CMD07_B2 + 0x31);
  m1 = d1 == g; m2 = d2 == g;
  if (!m1 && !m2) return 0;
  fine_ok = (m1 != m2) || (f1 == f2);
  fine = m1 ? f1 : f2;
  if (fine_ok && fine) s->fine_seen_nonzero = 1;
  /* 无限远 = 细位置到远端 0 (真机 24-200: 远端 0 / 近端 4095).
   * 不写死米数 (饱和值随镜头/焦距变); 本支镜头没见过细位置
   * >0 时不判 (防不报细位置的镜头恒 0 假无限远; 开机正停在
   * 无限远则先显饱和数字, 动一次对焦后正常). */
  *inf = fine_ok && fine == 0 && s->fine_seen_nonzero;
  *raw = g;
  return 1;
}

static void afcd_dist_clear(AfCdState *s) {
  if (s->dist_owning) s->host->hud_clear(s->token);
  s->dist_owning = 0;
  s->shown[0] = 0;
}

/* 发布一条: 照 Z30 (focus_lock.c v62-v69) 下方居中、原厂 MF
 * 距离条上方、白字无框. 无框是宿主既有形态, 不是包能选的:
 * HUD 控件 +0x3c=2/+0x40=0 透明 (原厂透明填充空操作), +0xcc=0
 * 边框路不走 (hud_host.py / hud-residue-rootcause2.md §2 反汇编);
 * 所谓"框"只是擦除矩形, 看不见, 但会擦掉矩形内原厂墨迹 --
 * 故不设最小宽 (宿主按文案自动量宽, "1.82 m" 小档 118), 擦得越小
 * 越好. 字色同 PIXEL 横幅 (style 2/111, 描述符无颜色字段, 包改
 * 不了; RGB 未解, 真机已见的那套字). 36px 字比 Z30 的 24px 大,
 * 宿主按字号给高 26.
 * 位置实读 (2026-12-18, 原厂 wid 0x38 entry 矩形 + 图标资源
 * 0x1230..0x123b 解图定性: 花/无穷远/条; 更新函数
 * 0x102f9276, 0..100 位置标记 0x102f9118): LCD 花图标
 * 234..264、无穷远 456..486 (各 30x30, y 372..402), 条
 * 246..474 x 402..424; 两图标中心与条中心均为 x=360 (屏幕
 * 中心). 数字用 HUD 小档 28px (最接近 30px 图标; 默认 36
 * 偏大), 居中 x=360、y=374, 框高 26 落在图标行 374..400,
 * 条上方 2px, 擦除矩形 ("1.82 m" 118 宽, 301..419) 不碰两
 * 图标与条. EVF 原厂图标 444..480/800..836 (36x36,
 * y 765..801), 条 458..822 x 805..833, 中心 640; 宿主只换算
 * 锚点不缩放框/字号, 数字落 (581..699, 748..774): 条上方、
 * 横向在两图标之间, 但比图标行高约 17px 且 28px 字对 36px
 * 图标偏小 -- 单一 720 系坐标不能同时贴合两屏, 以 LCD 为准.
 * HDMI (960x540 推断) y=421, 图标行 418..448 内.
 * 常驻由本文件到期自收 (不用宿主 timeout). */
typedef struct {              /* 宿主 HUD desc 44B (32 位机上; text 用
                                 指针宽只为 64 位合成测试不截断) */
  afcd_u32 size_ver, token, flags, timeout;
  const void *text;
  afcd_u32 reserved[3], geom_flags, xy, wh;
} AfCdDesc;
_Static_assert(sizeof(void *) != 4 || sizeof(AfCdDesc) == 44, "hud desc");
static int afcd_publish(AfCdState *s, const char *key) {
  static const afcd_u16 ZH_INF[] = {0x65E0, 0x9650, 0x8FDC, 0}; /* 无限远 */
  static const afcd_u16 EN_INF[] = {'I','n','f','i','n','i','t','y',0};
  const void *table[2];
  AfCdDesc d;
  unsigned i;
  char *q = (char *)&d;
  for (i = 0; i < sizeof d; i++) q[i] = 0;
  d.size_ver = 44u | (1u << 16);
  d.token = s->token;                         /* timeout 0: 自管到期 */
  if (key[0] == 'I' && !key[1]) {
    table[0] = ZH_INF; table[1] = EN_INF;
    d.flags = 2;                              /* {简体, 英文} 表 */
    d.text = table;
  } else {
    d.flags = 4;                              /* ASCII: "1.82 m" 中英通用 */
    d.text = key;
  }
  d.geom_flags = 1u | 2u | (1u << 10);        /* +32 has_x|has_y, 居中, 小档 28px */
  d.xy = 360u | (374u << 16);                 /* +36 x | y<<16 (wid 0x38 实读) */
  d.wh = 0;                                   /* +40 宽自动量, h=0 默认 34 */
  return s->host->hud_show(&d);
}

static int afcd_streq(const char *a, const char *b) {
  while (*a && *a == *b) { a++; b++; }
  return *a == *b;
}

/* ================= 入口 ================= */
void af_cd_init(AfCdState *s, const AfCdHost *host, afcd_u32 token) {
  unsigned i;
  char *p = (char *)s;
  for (i = 0; i < sizeof(*s); i++) p[i] = 0;
  s->host = host;
  s->token = token;
}

/* colour_on / dist_on = 菜单开关当前值. 视频 (ctx!=0) 两项都
 * 退回原厂: 颜色恢复表, 距离收横幅. */
void af_cd_tick(AfCdState *s, afcd_u32 now, int colour_on, int dist_on) {
  int photo = afcd_r8(AFCD_CTX) == 0;
  afcd_u32 raw;
  int inf, active;
  char key[12];

  afcd_colour_write(s, colour_on && photo);

  if (!dist_on || !photo) { afcd_dist_clear(s); s->last_raw = 0; return; }
  /* 只 MF, 照 Z30 v68: focus_lock.c fl_draw 模式 1/2/4 (AF-S/C/F)
   * 一律不显, 没有手动微调例外 -- AF 下转环 (M/A 覆盖) 模式字节
   * 仍是 AF, 所以 Z30 不显, 这里同样不显 (Z6 探针复测实证 AF-S
   * 转环模式不切 MF、距离照变、不发 0x48). Z6 消息 +0x45:
   * 0 MF / 1 AF-S / 2 AF-C / 4 AF-F (探针真机见 0/2, 静态钉死
   * 0/1/2); Z30 是"非 1/2/4 即 MF" (其 MF 值未确认), Z6 值已知,
   * 收紧为 ==0, 非法值不显. 非 MF 清基线: 进 MF 首个样本只建
   * 基线, AF 刚驱动完切 MF 不会冒数 (顶替 Z30 的 0x48 驱动后
   * 400ms 静默门 -- 我们没有驱动钩子, MF 也不发 0x48, 探针实证). */
  if (afcd_r8(AFCD_MSG + 0x45) != 0) {
    afcd_dist_clear(s);
    s->last_raw = 0;
    return;
  }
  if (!afcd_dist_read(s, &raw, &inf)) { afcd_dist_clear(s); return; }
  /* 横幅被菜单藏 (hud_state byte1==2; 只在有 desired 横幅时
   * 出现): 立刻让出, 免得用户在菜单里开 PIXEL 上膛被我们
   * 挡住 (全机一条, 先占者赢). 菜单里转环新发布的那条下个
   * tick 也走这里收掉. 基线照更新, 出菜单不因旧值冒横幅. */
  if (s->host->hud_state) {
    int st = s->host->hud_state();
    if (st >= 0 && ((st >> 8) & 255) == 2) {
      afcd_dist_clear(s);
      s->last_raw = raw;
      s->active_until = now;
      return;
    }
  }

  /* 触发照 Z30: 只认转环 = 距离码偏离基线 >32 (半按/AF 工作中
   * 都不触发; MF 半按不动环也不出). 基线只在越门时更新, 慢转
   * 累积越门; 窗内文案跟当前值走 (小变化也更新数字, 但不续命).
   * 停手 2.5s 从最后一次越门变化算 (闲轮询 100ms, 检测最多迟
   * 100ms; 显示中 tick 20ms). 首个样本只建基线. */
  if (!s->last_raw) {
    s->last_raw = raw;
    if (!s->dist_owning) return;
  } else {
    afcd_s32 diff = (afcd_s32)raw - (afcd_s32)s->last_raw;
    if (diff > AFCD_DIST_DIFF || diff < -AFCD_DIST_DIFF) {
      s->last_raw = raw;
      s->active_until = now + AFCD_DIST_HOLD_MS;
    }
  }
  active = !afcd_due(now, s->active_until);   /* 窗内 (含 BUSY 重试) */
  if (!active) { afcd_dist_clear(s); return; }

  if (inf) { key[0] = 'I'; key[1] = 0; }
  else afcd_fmt(key, afcd_raw_mm(raw));
  if (s->dist_owning && afcd_streq(key, s->shown)) return;
  if (!afcd_due(now, s->next_publish)) return;
  if (afcd_publish(s, key) == 0) {
    unsigned i;
    s->dist_owning = 1;
    for (i = 0; i < sizeof(s->shown); i++) { s->shown[i] = key[i]; if (!key[i]) break; }
    s->next_publish = now + AFCD_PUBLISH_MS;
  } else {
    /* BUSY (PIXEL 等占着) 或 STATE: 不抢, 慢点再试; 对方收了
     * 且我们仍在活动期才接得上. */
    s->dist_owning = 0;
    s->shown[0] = 0;
    s->next_publish = now + AFCD_BUSY_RETRY_MS;
  }
}
