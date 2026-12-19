/* 自动拍摄运动检测: 画面差分 (2026-12-18, 取代主体框位移).
 * 算法对齐 JKWTCN/z7ii-extensions 自动拍摄 (MIT, 贡献者
 * tylermcm; 常数/行号据 loader-research/trap-auto-A-z7ii.md
 * §2.3 与 lvframe-A-z7ii.md §8 -- 两报告读的是 commit
 * ff60e34 的 auto_capture/auto_logic.h 真源码; 本地克隆只剩
 * 残片, 本次未再取原文件, 报告没记的细节在下面逐条标「推断」).
 *
 * Z7II 机制 (报告实证):
 * - 384x256 灰度分 24x16 格 (16x16/格), 每格偏移 (2,2) 起
 *   步长 4 抽 4x4=16 样本, 全帧 6144 次字节读, 不拷原图.
 * - 与上一帧格作差, 先扣全帧平均变化 (抗 AE 漂移/整体亮度跳);
 *   格均值变化绝对值 >12 灰阶算变化格; 只数目标区域内的格
 *   (按格中心判); 变化格 >目标区 50% = 相机动了/曝光跳变,
 *   整帧作废; <3 格不算运动; 否则变化格中心重心 (1/16 像素
 *   定点) 为本帧运动点. 上一帧不存在或间隔 >400ms 只存不判.
 * - 重心入 16 点历史, 与 150-600ms 前最老一点比位移; 速度档
 *   1-5 = 约 5/4/3/2/1 秒穿过画面, 是最低速度门 (横用 384、
 *   竖用 256); 方向要求主轴占优 (左/右须 |dx|>=|dy|, 上下
 *   反之 -- 原始像素比, 不是按画面比例归一; 旧框位移版归一
 *   过, 这次按 Z7II 改回); 任意方向 = 横或竖任一达速.
 *   无有效运动点历史清零: 运动必须连续, 断一帧重来.
 * - 组合: 开着的条件必须同时满足 (主体 AND 运动). 主体关+
 *   运动开 = 纯差分触发, 不需要主体框 -- 这正是升级意义
 *   (旧版没框就没有中心, 运动永远不触发). 注意 Z7II 的运动
 *   与主体框互不定位: 框在左边、树叶在右边动, AND 照样成立.
 *
 * 与 Z7II 的已知差异 (诚实版):
 * - 格存 u8 均值 (四舍五入), Z7II 存 u16 和: 阈值判定差
 *   <=0.5 灰阶. 原因: 包状态 adr.w 预算 (见 af_features.h),
 *   768B 装不下, 384B 靠日志缓冲让 256B 才装下.
 * - 速度档中间值 4/3/2 秒: 报告只记「约 5/4/3/2/1」, 原表
 *   精确值未记, 按整数秒. 整体平均 shift 用全 384 格有符号
 *   和/384 向零截断 (报告只说全帧平均, 舍入推断).
 * - 全局作废帧仍更新上一帧格 (推断: 不更新的话相机挪完
 *   之后每帧都与旧位置比, 永远全局作废); 作废清历史.
 * - Z7II 在原厂识别任务钩子里每帧同步算; 我们在包自己 20ms
 *   tick 里按序列号去重算 (钩子/帧所有权全在固件宿主侧).
 *   tick 20ms 对 30fps 帧: 正常每帧都消费到, tick 被压时
 *   跳帧无害 (差分间隔变长, 时窗按时钟算).
 * - 竖拍不换算方向 (Z7II 同样不查方向字段): 左右/上下按
 *   传感器系, 竖拍与直觉差 90 度. 宿主接口若给方向, 整合
 *   时在适配层换算, 算法不动.
 * - 只认 384x256 (照片). 视频 384x216 本来就被上下文门解除,
 *   尺寸不对一律无运动, 不缩放不猜.
 * - 采样相位: 宿主 step 4 从 (0,0) 点采样, Z7II/原包侧版从
 *   (2,2). 每格样本数 (4x4)、格界、阈值、时窗全同, 只有样本
 *   点整体挪 2 像素 (格宽 1/8). host 等价测试同序列双几何对跑
 *   (方向/速度档/区域判定全同, 位移差 <=1 格), 见
 *   test_motion_host.c. 选 step4/divider1 的账见适配层头注.
 *
 * 性能: 每新帧两遍共 12288 次字节读 (96x64 缓冲紧排, 不压栈,
 * 见 au_motion_frame), 30fps 约 37 万次读/秒, 在 20ms tick 里.
 * 单 tick 耗时未仪器化实测; 若取景卡先看 LVSTATS 速率再议
 * divider (改差分间隔=改算法, 见适配层) 或挪 worker.
 * 运动关/未上膛零 acquire (槽原厂); 冷却/拍摄保持钩但不轮询.
 * 真机状态: AF 画面差分自动拍摄已实际拍出多组, 取景帧拷贝
 * 路径在该模式运行过; 未仪器化逐项验收, 各模式与帧率影响
 * 未逐项确认. host 测试 test_motion_host.c. */

#define AU_MO_W 384u
#define AU_MO_H 256u
#define AU_MO_GX 24u
#define AU_MO_GY 16u
#define AU_MO_CELL_TH 12    /* 格均值变化 >12 灰阶 (Z7II) */
#define AU_MO_MIN_CELLS 3u  /* <3 格不算运动 (Z7II) */
#define AU_MO_GAP_MS 400u   /* 帧间隔超此只存不判 (Z7II) */
#define AU_MO_HIST_MIN 150  /* 位移时窗 150-600ms (Z7II) */
#define AU_MO_HIST_MAX 600

/* ---- 固件宿主 lv_* 适配层 (2026-12-18 整合, 合同
 * loader-research/lvframe-api.md; 地址 af_pkg.py 读
 * loader-manifest.json 的 lv_frame 注入 -DAU_LV_*_ADDR, 已 |1,
 * 禁止写死. 未注入 = acquire 恒失败, 运动上膛即解除不假装).
 *
 * step/divider 决定: step 4 + divider 1 (96x64, 约 30 帧/s).
 * 依据, 不是省事:
 * - 算法本来就只吃每格 4x4 个步长 4 的样本 (6144 个), step 4
 *   缓冲正是这批样本 (仅相位 (0,0) vs (2,2), 见文件头). step 1
 *   整拷 98KiB/帧有 94% 字节从不读; step 2 能取到 (2,2) 原样本
 *   但缓冲 4 倍、钩内字节采样指令约 12.5 万/次 (lvframe-api
 *   Unicorn 计数), step 4 约 3.2 万/次 -- 为 2 像素相位付
 *   4 倍钩内开销不值, 等价性有 host 测试兜.
 * - divider 1 保住 Z7II 的时间语义: 差分间隔约 33ms, 格阈值
 *   12 灰阶、>50% 作废、150-600ms 历史全是按每帧标定的.
 *   divider 2 (约 66ms) 差分量翻倍 = 阈值实际减半, 慢速更灵敏
 *   但全局作废/误报也变, 那是改算法不是节流. 探针真机每帧
 *   1536 读 + 每段 2-3 次整帧拷无卡死; step4 每帧拷 6144B
 *   (触碰 64 行 x384B), 且原厂兜底是超时丢下一帧不排队,
 *   最坏识别帧率降不是挂死. 仪器化验收时看 LVSTATS 的
 *   entries/copied 速率与 invalid, 卡再议 divider.
 * - 缓冲: 包状态只余 175B 装不下, 原厂 malloc 2x6144=12288B
 *   一次不释放 (PIXEL 同池 malloc 768KiB 真机在用; 宿主合同
 *   本就要求申请一次不释放). cap 就给 6144: 未知大尺寸整帧
 *   丢弃计数 (算法只认 384x256, 拷来也扔).
 *
 * 生命周期 (简单安全): 自动拍摄上膛校验 (worker) 且运动开
 * 才 acquire -- 槽只在上膛期间被换, 无消费者原厂零开销.
 * 冷却/拍摄/回放期间保持不卸: 识别此时基本无 job, 有也只是
 * step4 小拷 + 最新胜出, 而每组卸/装要多撞锁、多一类失败面;
 * 历史在冷却出口照旧清, 陈帧不进判定. 解除时 tick 只记
 * stats + 挂 pending, worker 调 lv_release (宿主合同:
 * acquire/release 在任务上下文; 撞钩子锁回 BUSY, 下一拍
 * worker 再试, 链由 lv_rel 吊住). 新上膛校验排在旧 release
 * 清完之后. lv_frame/done 在 20ms tick (合同许定时器, 有界
 * RAM 操作); 差分计算同 tick (两遍 6144 读, 见文件头性能).
 * 帧时刻用 tick 的 now (job_ts 单位未知; 帧至多旧一个 tick).
 * LVPRB 探针同卡已装钩时 acquire 回 3, 上膛解除+HUD. */
#define AU_LV_STEP 4u
#define AU_LV_DIV 1u
#define AU_LV_CAP 6144u          /* 96x64 */
typedef struct { u32 size_ver, token, buf0, buf1, cap, step, divider,
                     reserved; } AuLvCfg;
typedef struct { u32 size_ver, seq, job_ts, id, dims, out_dims,
                     step_disp_stride, flags, orient, mode, generation,
                     candidates, buffer; } AuLvOut;
_Static_assert(sizeof(AuLvCfg) == 32 && sizeof(AuLvOut) == 52, "lv abi");
#ifndef AU_LV_ACQUIRE
#ifdef AU_LV_ACQUIRE_ADDR
#define AU_LV_ACQUIRE(c) \
  ((int (*)(const void *))(unsigned long)AU_LV_ACQUIRE_ADDR)(c)
#define AU_LV_RELEASE(tk) \
  ((int (*)(u32))(unsigned long)AU_LV_RELEASE_ADDR)(tk)
#define AU_LV_FRAME(tk, o) \
  ((int (*)(u32, void *))(unsigned long)AU_LV_FRAME_ADDR)((tk), (o))
#define AU_LV_DONE(tk) \
  ((int (*)(u32))(unsigned long)AU_LV_FRAME_DONE_ADDR)(tk)
#define AU_LV_STATS(tk, o) \
  ((int (*)(u32, void *))(unsigned long)AU_LV_STATS_ADDR)((tk), (o))
#define AU_LV_VERSION() \
  ((int (*)(void))(unsigned long)AU_LV_VERSION_ADDR)()
/* 原厂 malloc(size, pool 0) 0x10164A44 (package_common F_MALLOC,
 * PIXEL 768KiB 真机同款) */
#define AU_LV_MALLOC(n) \
  ((u32 (*)(u32, u32))(unsigned long)0x10164A45u)((n), 0u)
#else
#define AU_LV_ACQUIRE(c) ((void)(c), 3)
#define AU_LV_RELEASE(tk) ((void)(tk), 3)
#define AU_LV_FRAME(tk, o) ((void)(tk), (void)(o), 3)
#define AU_LV_DONE(tk) ((void)(tk), 3)
#define AU_LV_STATS(tk, o) ((void)(tk), (void)(o), 3)
#define AU_LV_VERSION() 0
#define AU_LV_MALLOC(n) ((void)(n), 0u)
#endif
#endif

static int au_lv_arm(AuState *s, const AfHost *h, u32 now) { (void)now;
  if (s->lv_on) return 1;
  int rc = 9;                     /* 9 malloc 失败 / 8 版本不对 (日志码) */
  if (!s->lv_buf) s->lv_buf = AU_LV_MALLOC(2u * AU_LV_CAP);
  if (s->lv_buf && !(s->lv_buf & 3u)) {
    if (AU_LV_VERSION() != 1) rc = 8;
    else {
      AuLvCfg c;
      c.size_ver = 32u | (1u << 16); c.token = h->token;
      c.buf0 = s->lv_buf; c.buf1 = s->lv_buf + AU_LV_CAP;
      c.cap = AU_LV_CAP; c.step = AU_LV_STEP; c.divider = AU_LV_DIV;
      c.reserved = 0;
      rc = AU_LV_ACQUIRE(&c);
    }
  }
  lg_kv(s, "t=", now); lg_kv(s, " LV rc=", (u32)rc);
  lg_kv(s, " step=", AU_LV_STEP); lg_kv(s, " div=", AU_LV_DIV);
  lg_s(s, " buf="); lg_hex(s, s->lv_buf); lg_c(s, '\n');
  if (rc) return 0;
  s->lv_on = 1; s->lv_rel = 0; s->lv_gen = 0;
  return 1;
}
static void au_lv_disarm(AuState *s, const AfHost *h, u32 now) { (void)now;
  if (!s->lv_on || s->lv_rel) return;
  u32 st[8]; int rc = AU_LV_STATS(h->token, st);
  lg_kv(s, "t=", now); lg_s(s, " LVSTATS");
  if (rc) lg_kv(s, " rc=", (u32)rc);
  else {
    lg_kv(s, " entries=", st[1]); lg_kv(s, " copied=", st[2]);
    lg_kv(s, " busy=", st[3]); lg_kv(s, " invalid=", st[4]);
    lg_kv(s, " other=", st[5]); lg_kv(s, " gen=", st[6]);
    lg_kv(s, " mof=", s->mo_frames); lg_kv(s, " mog=", s->mo_global);
  }
  lg_c(s, '\n');
  s->lv_rel = 1;                  /* worker 卸钩 (任务上下文) */
}
static void au_lv_release_pending(AuState *s, const AfHost *h) {
  if (!s->lv_rel) return;
  int rc = AU_LV_RELEASE(h->token);
  if (rc == 1) return;            /* 钩子正拷帧占锁: 下一拍再试 */
  s->lv_on = 0; s->lv_rel = 0;    /* 0 成; 3 宿主状态没了, 别吊死链 */
}

static void au_motion_reset(AuState *s) {
  s->mo_valid = 0; s->mo_ok = 0; s->hist_n = 0;
  s->mo_changed = 0; s->mo_dx = s->mo_dy = 0; s->mo_dt = 0;
}

/* 格中心在目标区域内? 区域定义与主体框 au_in_area 同账:
 * 全画面 / 中央 1/2 (各边收 1/4) / 中央 1/3 (收 1/3). */
static int au_mo_cell_in(AuState *s, u32 gx, u32 gy) {
  return au_in_area(s, (i32)(gx * 16 + 8), (i32)(gy * 16 + 8));
}

/* 历史: 重心 1/16 像素定点 (hist_x/y i16, 上限 6144/4096).
 * 每有效帧一点 (旧框版 40ms 间隔门去掉: 30fps 下 16 点约
 * 530ms, 正好铺满 150-600ms 窗). */
static void au_mo_hist_push(AuState *s, u32 now, i32 cx16, i32 cy16) {
  if (s->hist_n == 16) {
    for (u32 i = 1; i < 16; i++) { s->hist_t[i-1] = s->hist_t[i];
      s->hist_x[i-1] = s->hist_x[i]; s->hist_y[i-1] = s->hist_y[i]; }
    s->hist_n = 15;
  }
  s->hist_t[s->hist_n] = now;
  s->hist_x[s->hist_n] = (i16)cx16; s->hist_y[s->hist_n] = (i16)cy16;
  s->hist_n++;
}

/* 方向/速度判定 (Z7II): 与 150-600ms 前最老一点比; 速度档
 * 是最低速门: |dx16|*1000*T >= 16*384*dt (T=秒穿画面). */
static int au_mo_verdict(AuState *s, u32 now, i32 cx16, i32 cy16) {
  i32 ox = 0, oy = 0, dt = 0;
  for (u32 i = 0; i < s->hist_n; i++) {
    i32 d = (i32)(now - s->hist_t[i]);
    if (d >= AU_MO_HIST_MIN && d <= AU_MO_HIST_MAX) {
      dt = d; ox = s->hist_x[i]; oy = s->hist_y[i]; break; }
  }
  s->mo_dx = s->mo_dy = 0; s->mo_dt = 0;
  if (!dt) return 0;
  i32 dx = cx16 - ox, dy = cy16 - oy;
  s->mo_dx = dx; s->mo_dy = dy; s->mo_dt = (u32)dt;  /* 日志诊断 */
  i32 ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
  i32 T = 5 - s->set[AU_SET_SPEED];
  int fastx = ax * 1000 * T >= 16 * 384 * dt;
  int fasty = ay * 1000 * T >= 16 * 256 * dt;
  switch (s->set[AU_SET_MOTION]) {
    case 1: return fastx || fasty;               /* 任意 */
    case 2: return fastx && ax >= ay && dx < 0;  /* 左 */
    case 3: return fastx && ax >= ay && dx > 0;  /* 右 */
    case 4: return fasty && ay >= ax && dy < 0;  /* 上 */
    case 5: return fasty && ay >= ax && dy > 0;  /* 下 */
    default: return 0;
  }
}

/* u = 缓冲像素/样本: 96x64 (宿主 step4, 相位 0) u=1;
 * 384x256 原图 (Z7II 相位 2) u=4. 生产只喂 96x64, 384 路径
 * 留给 host 等价测试同代码对跑, 不是第二套算法. */
static u8 au_mo_cell(const u8 *px, u32 stride, u32 gx, u32 gy, u32 u) {
  u32 sum = 0;
  const u8 *q = px + (gy * 4 * u + u / 2) * stride + gx * 4 * u + u / 2;
  for (u32 y = 0; y < 4; y++, q += stride * u)
    sum += q[0] + q[u] + q[2 * u] + q[3 * u];
  return (u8)((sum + 8) >> 4);
}

/* 吃一帧灰度 (纯算法, host 测试直调): 返回本帧运动判定.
 * 两遍现算格均值 (先整体 shift, 再判格+回写), 不在栈上放
 * 384B 临时格 -- tick 是原厂定时器回调, 栈深未知, 多读一遍
 * 6144 字节比压栈便宜. 租约内帧不变是适配层契约.
 * 尺寸/stride 不对返回 0 且不清状态 (宿主瞬态别毁历史,
 * 真断流由 400ms 间隔门兜). */
static int au_motion_frame(AuState *s, const u8 *px, u32 w, u32 hgt,
                           u32 stride, u32 now) {
  u32 u = w == AU_MO_W && hgt == AU_MO_H ? 4u :
          w == AU_MO_W / 4 && hgt == AU_MO_H / 4 ? 1u : 0u;
  if (!px || !u || stride < w) return 0;
  s->mo_frames++;
  int fresh = !s->mo_valid ||
              (i32)(now - s->mo_ms) > (i32)AU_MO_GAP_MS ||
              (i32)(now - s->mo_ms) < 0;
  i32 shift = 0;
  if (!fresh) {
    i32 tot = 0;
    for (u32 gy = 0; gy < AU_MO_GY; gy++)
      for (u32 gx = 0; gx < AU_MO_GX; gx++)
        tot += (i32)au_mo_cell(px, stride, gx, gy, u) -
               s->mo_grid[gy * AU_MO_GX + gx];
    shift = tot / (i32)(AU_MO_GX * AU_MO_GY);  /* 整体亮度变化 */
  }
  u32 changed = 0, target = 0; i32 sx = 0, sy = 0;
  for (u32 gy = 0; gy < AU_MO_GY; gy++)
    for (u32 gx = 0; gx < AU_MO_GX; gx++) {
      u32 i = gy * AU_MO_GX + gx;
      u8 v = au_mo_cell(px, stride, gx, gy, u);
      i32 d = (i32)v - s->mo_grid[i] - shift;
      s->mo_grid[i] = v;          /* 作废帧也更新, 见文件头 */
      if (fresh || !au_mo_cell_in(s, gx, gy)) continue;
      target++;
      if (d < 0) d = -d;
      if (d > AU_MO_CELL_TH) {
        changed++;
        sx += (i32)(gx * 16 + 8) * 16; sy += (i32)(gy * 16 + 8) * 16;
      }
    }
  s->mo_valid = 1; s->mo_ms = now; s->mo_changed = (u16)changed;
  if (fresh) { s->hist_n = 0; s->mo_ok = 0; return 0; }
  if (target && changed * 2 > target) {   /* >50%: 相机动/曝光跳 */
    s->mo_global++; s->hist_n = 0; s->mo_ok = 0; return 0;
  }
  if (changed < AU_MO_MIN_CELLS) {        /* 断一帧历史清零 */
    s->hist_n = 0; s->mo_ok = 0; return 0;
  }
  i32 cx16 = sx / (i32)changed, cy16 = sy / (i32)changed;
  int ok = au_mo_verdict(s, now, cx16, cy16);
  au_mo_hist_push(s, now, cx16, cy16);
  s->mo_ok = (u8)ok;
  return ok;
}

/* tick 侧: 运动开着才调. lv_frame 只给新帧 (最新胜出, 中间帧
 * 宿主已丢), 帧间保持上一判定 (20ms tick 对 33ms 帧, 不保持
 * 的话条件每隔一 tick 闪断, 100ms 稳定门永远过不去); 超
 * 400ms 没新帧判定过期清零 (Z7II 帧间隙门同值: 识别停了不许
 * 拿旧运动开火). 尺寸/步长不对整帧扔 (视频 384x216 本就被
 * 上下文门解除, 这里是第二道); generation 变清历史. */
static int au_motion_poll(AuState *s, const AfHost *h, u32 now) {
  if (s->lv_on && !s->lv_rel) {
    AuLvOut o;
    if (!AU_LV_FRAME(h->token, &o)) {
      if (o.dims == (AU_MO_W | AU_MO_H << 16) &&
          o.out_dims == (AU_MO_W / 4 | (AU_MO_H / 4) << 16) &&
          (o.step_disp_stride & 0xFFu) == AU_LV_STEP && o.buffer &&
          (!s->mo_valid || o.seq != s->mo_seq)) {
        if (s->lv_gen && o.generation != s->lv_gen)
          au_motion_reset(s);     /* 源尺寸变过: 旧格不可比 */
        s->lv_gen = o.generation;
        s->mo_seq = o.seq;
        (void)au_motion_frame(s, (const u8 *)(unsigned long)o.buffer,
                              AU_MO_W / 4, AU_MO_H / 4, AU_MO_W / 4, now);
      }
      (void)AU_LV_DONE(h->token); /* 领了必还, 扔帧也还 */
    }
  }
  if (s->mo_valid && (i32)(now - s->mo_ms) > (i32)AU_MO_GAP_MS)
    s->mo_ok = 0;
  return s->mo_ok;
}
