/* Z6 AF.PATCH 3D 交接 + AF-C 增强一期 (2026-12-18 B 线, 整合版)
 * 整合改动 (安全/最小写, 见 ../integration.md): 视频里只撤自己
 * 的交接标志、不推进不调退出 (回照片再清理); 全按不置标志,
 * 已挂的退出延到松开/回照片; worker 发请求前复查开关/照片/
 * 区域/模式/工作中/全按 (关开关后挂着的请求绝不发); 会话内
 * 区域/模式被切走时退我们开的跟踪 (err=7) 而非留着; 等咬住
 * 时状态 6 按跟丢处理; 请求块忙重走稳定计时 (计数不刷屏);
 * worker 拒绝也落一行日志 (首测不至于无日志可判).
 * 规格/证据/未验证项见同目录 B-tracking-afc.md. 不是整包: 菜单/开关持久化/
 * 定时器/worker/落卡由整合方提供, 本文件只含状态机 + 两个原厂调用.
 *
 * 线程合同 (重要, 不要合并成一个回调):
 *   aftrk_poll()    20ms 定时器回调. 只读固定地址 + 至多写交接标志一个 word
 *                   + 挂 pending 动作. 绝不调原厂 API (它们拿锁), 绝不碰卡.
 *   aftrk_worker()  worker 任务. 执行 pending 的坐标请求/退出包装, 并在
 *                   log_pending 时让整合方落一行 AF.LOG. 无 pending 立即返回.
 * 整合方在 poll 返回非 0 时 signal worker (仿探针 af_signal, build_afprobe.py).
 * 单写者: 状态机字段只有 poll 写; worker 只写 act 字段与 req_sent_ms 并清 pending,
 * poll 在 pending!=0 时不推进 AF-C 阶段 (见下), 故无锁亦无并发改同一字段.
 *
 * 开关关 = 原厂: 两个开关都关时 poll 只做一次关机清理判定就返回, 不读 AF 块、
 * 不写任何原厂内存. 视频 (ctx!=0) 同理不插手.
 */
#ifndef AF_TRACKING_C_INC
#define AF_TRACKING_C_INC

typedef unsigned char  aft_u8;
typedef unsigned short aft_u16;
typedef unsigned       aft_u32;
typedef short          aft_i16;
typedef int            aft_i32;

/* ---- 固定地址 (C3.80; 出处见 B-tracking-afc.md §1 表) ---- */
#define AFT_S          0xC2529DA0u  /* AF 内部状态块 */
#define AFT_L          0xC2528DACu  /* 主体/结果列表 */
#define AFT_MSG        0xC1F973ECu  /* AF 消息原件 */
#define AFT_REQ        0xC252BD24u  /* 坐标请求块 0x18 B */
#define AFT_FLAG       0xC18D1E08u  /* 交接标志 word (不是字节) */
#define AFT_GATE       0xC252BD0Cu  /* 检测门 */
#define AFT_CTX        0xC24CC980u  /* 属性 0x138D: 0 照片 / 1 视频 */
#define AFT_ZONE_N     0xC235345Cu  /* 合焦区格数 u16 (AF 数据 +0x2D0) */
#define AFT_ZONE_RECT  0xC2353506u  /* 区格矩形 i16[4]/格 (AF 数据 +0x37A) */
#define AFT_HALF_UI    0xC181C754u  /* 界面"半按开的跟踪"字 (B 报告 §8 的
                                       C75C 是笔误; 0x10298BA8 实测 +0x38) */
#define AFT_INPUT_W0   0xC1F90DF8u  /* 输入 word0 (PIXEL 真机在用) */
#define AFT_FULL_MASK  0x50000000u  /* 全按掩码 (PIXEL 真机在用) */

/* 原厂入口 (Thumb, 调用地址 |1). 签名经 EG 反汇编复核, 见规格 §3.1. */
#define AFT_STOCK_REQUEST 0x10076289u /* u32 f(const i16 coords[4]); 恒返回 1 */
#define AFT_STOCK_EXIT    0x10298BE1u /* u32 f(void) 界面退出包装; 0=成功 1=空操作 */

/* ---- 设计参数 (全部未真机验证; 依据见规格 §3.3, 集中在此供首测后调) ---- */
#define AFT_STABLE_MS     200u  /* 结果==2 连续时长 */
#define AFT_MIN_ZONES     2u    /* 触发时合焦格数下限 */
#define AFT_MAX_ZONES     16u   /* 超过视为脏读 (真机见 0-8) */
#define AFT_DRIFT_X       600   /* 稳定期质心漂移上限 (6048 系, 约一格 544) */
#define AFT_DRIFT_Y       400   /* 同上 (4024 系, 一格 366) */
#define AFT_BITE_MS       1000u /* 请求后等状态 4 的上限 */
#define AFT_COOLDOWN_MS   500u  /* 跟丢/失败后同一次半按内再等的间隔 */
#define AFT_MAX_REQ       3u    /* 每次 AF 工作会话请求上限 */
#define AFT_MOVED_PX      8     /* 384 系中心位移 >= 此值记"真推进" */

/* 内存访问: 相机上 volatile 直读固定地址; PC 测试可预先 #define 覆盖. */
#ifndef AFT_RD8
#define AFT_RD8(a)   (*(const volatile aft_u8  *)(unsigned long)(a))
#define AFT_RD16(a)  (*(const volatile aft_u16 *)(unsigned long)(a))
#define AFT_RDI16(a) (*(const volatile aft_i16 *)(unsigned long)(a))
#define AFT_RD32(a)  (*(const volatile aft_u32 *)(unsigned long)(a))
#define AFT_WR32(a,v) (*(volatile aft_u32 *)(unsigned long)(a) = (v))
#endif
#ifndef AFT_CALL_REQUEST
#define AFT_CALL_REQUEST(c) \
  ((aft_u32 (*)(const aft_i16 *))(unsigned long)AFT_STOCK_REQUEST)(c)
#define AFT_CALL_EXIT() \
  ((aft_u32 (*)(void))(unsigned long)AFT_STOCK_EXIT)()
#endif

enum { AFT_ACT_NONE = 0, AFT_ACT_REQUEST = 1, AFT_ACT_EXIT = 2 };
enum { AFT_PH_IDLE = 0,     /* 会话外 / 等合焦 */
       AFT_PH_STABLE = 1,   /* 结果==2 计时中 */
       AFT_PH_WAIT = 2,     /* 请求已发, 等状态 4 */
       AFT_PH_TRACK = 3,    /* 我们开的跟踪运行中 */
       AFT_PH_COOL = 4,     /* 冷却 */
       AFT_PH_DONE = 5 };   /* 本次会话放弃 (上限/主体接管) */
/* last_err / 日志 result 码 */
enum { AFT_E_NONE = 0, AFT_E_TIMEOUT = 1,   /* 1s 内没进 4 (直调不推进?) */
       AFT_E_SCREEN1 = 2,                   /* 回画面1 兜底 */
       AFT_E_SUBJECT = 3,                   /* 主体接管 2/3 */
       AFT_E_LOST = 4,                      /* 跟丢 6/1/0 */
       AFT_E_REJECT = 5,                    /* +0x618/请求块忙, 本轮没发 */
       AFT_E_RELEASE = 6,                   /* 正常松手退出 */
       AFT_E_CONFIG = 7 };                  /* 会话内区域/模式被切走 */

typedef struct {
  /* 整合方填: 开关 (菜单/配置). 改动在下个 poll 生效. */
  aft_u8 sw_3d, sw_afc;
  /* --- 3D --- */
  aft_u8 flag_ours;          /* 交接标志是我们置的 */
  /* --- AF-C --- */
  aft_u8 phase, in_session, req_count;
  aft_u32 phase_ms;          /* 本阶段起点 (时钟 ms, 不数 tick) */
  aft_i32 run_cx, run_cy;    /* 稳定期起点质心 (AF 区系) */
  aft_i32 bite_cx, bite_cy;  /* 咬住时跟踪中心 (L 系) */
  aft_u8 moved_seen, focus_seen;
  /* --- pending 动作 (poll 挂, worker 执行) --- */
  volatile aft_u8 pending, act_rejected;
  aft_i16 act_coords[4];     /* {W,H,x,y} 快照 */
  aft_u32 req_sent_ms;       /* worker 真发出的时刻 */
  /* --- 可观测性: 计数常驻 RAM (菜单值可直接读), 日志一行/请求 --- */
  aft_u32 n_req, n_bite, n_moved, n_focus, n_lost, n_timeout,
          n_reject, n_handover, n_subject;
  aft_u8 last_err;
  aft_i32 last_exp_x, last_exp_y;  /* 期望中心 (L 系, 由请求点折算) */
  aft_i32 last_act_x, last_act_y;  /* 咬住时实际中心 (L 系); -1=没咬住 */
  aft_i32 last_disp;               /* 本次最大位移 (L 系像素) */
  aft_u32 last_dur_ms;             /* 咬住到结束 */
  volatile aft_u8 log_pending;     /* worker 见 1 就落一行并清 0 */
  aft_u32 bite_ms;
} AfTrk;

/* 一次 poll 的只读快照. 全部固定地址, 零指针解引用. */
typedef struct {
  aft_u8 ctx, area, mode, result, sub, istate;
  aft_u32 working, gate, subj_valid, pend618, input0;
  aft_i32 trk_cx, trk_cy;
} AftSnap;

static void aft_snap(AftSnap *v) {
  v->ctx = AFT_RD8(AFT_CTX);
  v->area = AFT_RD8(AFT_MSG + 0x44);
  v->mode = AFT_RD8(AFT_MSG + 0x45);
  v->result = AFT_RD8(AFT_MSG + 0x4C);
  v->sub = AFT_RD8(AFT_MSG + 0x56);
  v->working = AFT_RD32(AFT_MSG + 0x7C);
  v->istate = AFT_RD8(AFT_S + 0x10);
  v->subj_valid = AFT_RD32(AFT_S + 0x38);
  v->pend618 = AFT_RD32(AFT_S + 0x618);
  v->gate = AFT_RD32(AFT_GATE);
  v->input0 = AFT_RD32(AFT_INPUT_W0);
  v->trk_cx = AFT_RDI16(AFT_L + 0x1E);
  v->trk_cy = AFT_RDI16(AFT_L + 0x20);
}

static aft_i32 aft_abs(aft_i32 x) { return x < 0 ? -x : x; }

/* 合焦区格质心 -> 1 成功. 原厂 0x1016A1BE 已把格转成矩形放在
 * AFT_ZONE_RECT (AF-C 状态0 工作中结果2 的真机 DUMP 逐格对上, 规格 §3.2);
 * 不工作/跟踪中该表是旧的, 故调用方必须先过 working+状态0+结果2 门.
 * 区格表与矩形表是不同任务更新的, 读完复查格数/状态, 变了就弃本轮. */
static int aft_centroid(aft_i32 *cx, aft_i32 *cy, aft_i32 *w, aft_i32 *h,
                        aft_u32 *n_out) {
  aft_u32 n = AFT_RD16(AFT_ZONE_N);
  aft_i32 W = AFT_RDI16(AFT_S + 0x48), H = AFT_RDI16(AFT_S + 0x4A);
  aft_i32 sx = 0, sy = 0;
  if (n < 1 || n > AFT_MAX_ZONES || W <= 0 || H <= 0) return 0;
  for (aft_u32 i = 0; i < n; i++) {
    aft_u32 a = AFT_ZONE_RECT + i * 8;
    aft_i32 x0 = AFT_RDI16(a), y0 = AFT_RDI16(a + 2);
    aft_i32 x1 = AFT_RDI16(a + 4), y1 = AFT_RDI16(a + 6);
    if (x1 <= x0 || y1 <= y0 || x0 < 0 || y0 < 0 || x1 > W || y1 > H) return 0;
    sx += (x0 + x1) / 2; sy += (y0 + y1) / 2;
  }
  if (AFT_RD16(AFT_ZONE_N) != n || AFT_RD8(AFT_S + 0x10) != 0) return 0;
  *cx = sx / (aft_i32)n; *cy = sy / (aft_i32)n; *w = W; *h = H; *n_out = n;
  return 1;
}

static void aft_finish(AfTrk *t, aft_u32 now, aft_u8 err, int log_it) {
  t->last_err = err;
  t->last_dur_ms = t->bite_ms ? now - t->bite_ms : 0;
  if (log_it) t->log_pending = 1;
  t->bite_ms = 0; t->moved_seen = 0; t->focus_seen = 0;
}

/* 返回非 0 = 有 pending 动作或日志, 整合方 signal worker. */
static aft_u32 aftrk_poll(AfTrk *t, aft_u32 now) {
  if (!t->sw_3d && !t->sw_afc && !t->flag_ours && t->phase == AFT_PH_IDLE)
    return (t->pending || t->log_pending) ? 1 : 0;  /* 双关不读 AF 块,
                                       但挂着的动作/日志还要叫 worker */
  AftSnap v; aft_snap(&v);
  aft_u32 wake = 0;

  /* ---------- 3D 交接 (最小写: 一个 word) ---------- */
  if (t->flag_ours && v.istate != 4) {
    if (v.istate == 2 || v.istate == 3) t->n_handover++;  /* 推断: 交接命中 */
    t->flag_ours = 0;          /* 原厂退出/交接/兜底都会清标志, 不补写 */
  }
  if ((!t->sw_3d || v.ctx != 0) && t->flag_ours) {
    AFT_WR32(AFT_FLAG, 0); t->flag_ours = 0;    /* 关开关/进视频: 只撤自己置的 */
  } else if (t->sw_3d && !t->flag_ours && v.ctx == 0 && v.area == 6 &&
             !(v.input0 & AFT_FULL_MASK) &&        /* 全按不插手 */
             (v.mode == 1 || v.mode == 2) &&      /* AF-S / AF-C */
             v.gate == 1 && v.istate == 4 &&
             t->phase != AFT_PH_TRACK && t->phase != AFT_PH_WAIT &&
             AFT_RD32(AFT_FLAG) == 0) {
    /* 我们 AF-C 开的跟踪不进这里: 请求时原厂已按检测门置/清标志.
     * 不查主体数: 原厂状态机每帧自己比对 (点包含 + L+0x28<400). */
    AFT_WR32(AFT_FLAG, 1); t->flag_ours = 1;
  }

  /* ---------- AF-C 增强一期 ---------- */
  if (v.ctx != 0) return t->log_pending;  /* 视频不推进不调退出: 我们开的
                                             跟踪回照片再按当时状态清理 */
  if (!t->sw_afc) {                             /* 关: 退我们开的, 回原厂 */
    if (t->phase == AFT_PH_TRACK || t->phase == AFT_PH_WAIT) {
      if ((v.istate == 4 || v.istate == 6 || v.istate == 1) && !t->pending) {
        t->pending = AFT_ACT_EXIT; wake = 1;
      }
      aft_finish(t, now, AFT_E_RELEASE, 1);
    }
    t->phase = AFT_PH_IDLE; t->in_session = 0; t->act_rejected = 0;
    return wake || t->pending || t->log_pending;
  }
  if (t->pending) return 1;    /* worker 还没执行: 不推进阶段, 防重入 */
  if (t->act_rejected) { t->act_rejected = 0; t->n_reject++;
    aft_finish(t, now, AFT_E_REJECT, 1);        /* 拒绝也落一行, 首测可判 */
    t->phase = AFT_PH_COOL; t->phase_ms = now; }
  if (v.input0 & AFT_FULL_MASK) return t->log_pending;  /* 全按/连拍不插手 */

  if (!v.working) {                             /* 松半按 / 松 AF-ON */
    if (t->in_session) {
      if (t->phase == AFT_PH_TRACK || t->phase == AFT_PH_WAIT) {
        if (v.istate == 4 || v.istate == 6 || v.istate == 1) {
          t->pending = AFT_ACT_EXIT; wake = 1;  /* 状态3 不动: 已是原厂主体 */
        }
        aft_finish(t, now, AFT_E_RELEASE, 1);   /* 一请求一行, 没咬住也记 */
      }
      t->in_session = 0; t->phase = AFT_PH_IDLE; t->req_count = 0;
    }
    return wake || t->log_pending;
  }
  if (!t->in_session) { t->in_session = 1; t->req_count = 0;
                        t->phase = AFT_PH_IDLE; }

  /* 会话内区域/模式被切走: 不强行恢复; 我们开的跟踪若还在就退掉
   * (原厂配置变化多半已杀, 退出包装对空状态是空操作), 本次结束 */
  if (v.area != 6 || v.mode != 2) {
    if (t->phase == AFT_PH_TRACK || t->phase == AFT_PH_WAIT) {
      if (v.istate == 4 || v.istate == 6 || v.istate == 1) {
        t->pending = AFT_ACT_EXIT; wake = 1;
      }
      aft_finish(t, now, AFT_E_CONFIG, 1);
    }
    t->phase = AFT_PH_DONE; return wake || t->log_pending;
  }

  switch (t->phase) {
  case AFT_PH_IDLE:
  case AFT_PH_STABLE: {
    aft_i32 cx, cy, W, H; aft_u32 n;
    /* 无主体判据: 状态0 + 子状态0 + 主体有效0. 不用 L 主体数
     * (真机: 状态0 时常残留 1 个类型4 条目, real-20261218 §4). */
    if (v.istate != 0 || v.sub != 0 || v.subj_valid || v.result != 2 ||
        AFT_RD32(AFT_HALF_UI) != 0 ||
        !aft_centroid(&cx, &cy, &W, &H, &n)) {
      t->phase = AFT_PH_IDLE; break;
    }
    if (t->phase == AFT_PH_IDLE) {
      t->phase = AFT_PH_STABLE; t->phase_ms = now;
      t->run_cx = cx; t->run_cy = cy; break;
    }
    if (aft_abs(cx - t->run_cx) > AFT_DRIFT_X ||
        aft_abs(cy - t->run_cy) > AFT_DRIFT_Y) {
      t->phase_ms = now; t->run_cx = cx; t->run_cy = cy; break;  /* 重计时 */
    }
    if (now - t->phase_ms < AFT_STABLE_MS || n < AFT_MIN_ZONES) break;
    if (t->req_count >= AFT_MAX_REQ) { t->phase = AFT_PH_DONE; break; }
    if (v.pend618 || AFT_RD8(AFT_REQ + 0xC)) {
      t->n_reject++; t->last_err = AFT_E_REJECT;
      t->phase = AFT_PH_IDLE;    /* 忙: 重走稳定计时再看, 不排队不刷计数 */
      break;
    }
    t->act_coords[0] = (aft_i16)W; t->act_coords[1] = (aft_i16)H;
    t->act_coords[2] = (aft_i16)cx; t->act_coords[3] = (aft_i16)cy;
    aft_i32 lw = AFT_RD16(AFT_L + 0xA), lh = AFT_RD16(AFT_L + 0xC);
    t->last_exp_x = lw ? cx * lw / W : -1;
    t->last_exp_y = lh ? cy * lh / H : -1;
    t->last_act_x = t->last_act_y = -1; t->last_disp = 0;
    t->req_count++; t->n_req++;
    t->pending = AFT_ACT_REQUEST; t->phase = AFT_PH_WAIT;
    t->phase_ms = now; wake = 1;
    break;
  }
  case AFT_PH_WAIT:
    if (v.istate == 4) {
      t->phase = AFT_PH_TRACK; t->bite_ms = now; t->n_bite++;
      t->bite_cx = v.trk_cx; t->bite_cy = v.trk_cy;
      t->last_act_x = v.trk_cx; t->last_act_y = v.trk_cy;
    } else if (v.istate == 2 || v.istate == 3) {
      t->n_subject++; aft_finish(t, now, AFT_E_SUBJECT, 1);
      t->phase = AFT_PH_DONE;
    } else if (v.istate == 1 || v.istate == 6) { /* 回画面1 兜底 / 直接跟丢 */
      t->pending = AFT_ACT_EXIT; wake = 1;
      aft_finish(t, now, v.istate == 1 ? AFT_E_SCREEN1 : AFT_E_LOST, 1);
      t->phase = AFT_PH_COOL; t->phase_ms = now;
    } else if (now - t->phase_ms >= AFT_BITE_MS) {
      t->n_timeout++; aft_finish(t, now, AFT_E_TIMEOUT, 1);
      t->phase = AFT_PH_COOL; t->phase_ms = now;  /* 状态0: 无害, 不调退出 */
    }
    break;
  case AFT_PH_TRACK: {
    if (v.istate == 4) {
      aft_i32 d = aft_abs(v.trk_cx - t->bite_cx);
      aft_i32 e = aft_abs(v.trk_cy - t->bite_cy);
      if (e > d) d = e;
      if (d > t->last_disp) t->last_disp = d;
      if (d >= AFT_MOVED_PX && !t->moved_seen) { t->moved_seen = 1; t->n_moved++; }
      if (v.result == 2 && !t->focus_seen) { t->focus_seen = 1; t->n_focus++; }
      /* 主体出现但没罩住中心: 一期不退 (咬住原目标; 罩住时原厂标志
       * 自然交接). 理由见规格 §3.4, 要改只改这里. */
    } else if (v.istate == 2 || v.istate == 3) {
      t->n_subject++; aft_finish(t, now, AFT_E_SUBJECT, 1);
      t->phase = AFT_PH_DONE;                    /* 人眼接管, 本次不再抢 */
    } else {                                     /* 6 跟丢 / 1 兜底 / 0 已自动退 */
      if (v.istate == 6 || v.istate == 1) { t->pending = AFT_ACT_EXIT; wake = 1; }
      t->n_lost++; aft_finish(t, now, AFT_E_LOST, 1);
      t->phase = AFT_PH_COOL; t->phase_ms = now;
    }
    break;
  }
  case AFT_PH_COOL:
    if (now - t->phase_ms >= AFT_COOLDOWN_MS)
      t->phase = t->req_count >= AFT_MAX_REQ ? AFT_PH_DONE : AFT_PH_IDLE;
    break;
  default: break;                                /* DONE: 等松手 */
  }
  return wake || t->log_pending;
}

/* worker 任务里调. 返回 1 = 有日志行要落 (整合方格式化+写卡后清
 * log_pending; 字段见规格 §3.5). 原厂调用自带锁, 只在 worker 调. */
static aft_u32 aftrk_worker(AfTrk *t, aft_u32 now) {
  aft_u8 act = t->pending;
  if (act == AFT_ACT_REQUEST) {
    /* 发前全复查: poll 到 worker 之间开关可能已关/已松手/切视频/
     * 全按/改模式 -- 任一不对绝不发. 请求 API 自己也会拒忙 (恒
     * 返回 1, 看不出来), 复查也让 n_reject 说真话. */
    if (!t->sw_afc || AFT_RD8(AFT_CTX) != 0 ||
        AFT_RD8(AFT_MSG + 0x44) != 6 || AFT_RD8(AFT_MSG + 0x45) != 2 ||
        !AFT_RD32(AFT_MSG + 0x7C) ||
        (AFT_RD32(AFT_INPUT_W0) & AFT_FULL_MASK) ||
        AFT_RD32(AFT_S + 0x618) || AFT_RD8(AFT_REQ + 0xC)) {
      t->act_rejected = 1;   /* 阶段只由 poll 改 (单写者) */
    } else {
      (void)AFT_CALL_REQUEST(t->act_coords);     /* 返回值无信息, 认状态转移 */
      t->req_sent_ms = now;
    }
  } else if (act == AFT_ACT_EXIT) {
    if (AFT_RD8(AFT_CTX) != 0 ||
        (AFT_RD32(AFT_INPUT_W0) & AFT_FULL_MASK))
      return t->log_pending;  /* 视频/全按不调退出, pending 留着回头再退 */
    (void)AFT_CALL_EXIT();                       /* 1/4/6 有效, 其余空操作 */
  }
  t->pending = AFT_ACT_NONE;
  return t->log_pending;
}

#endif /* AF_TRACKING_C_INC */
