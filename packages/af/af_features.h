/* AF.PATCH 功能接口 (2026-12-18 骨架, 子任务 C).
 *
 * 骨架 (汇编胶水, af_pkg.py) 管: 「对焦扩展」一行 + 组 4/5/6 子页、
 * Z6\AF.CFG 持久化、20ms 起步的一次性定时器链、时钟、宿主地址表.
 * 功能实现者只填 af_features.c 里的两个模块 tick + worker
 * (和需要时 af_features_init_user), 不碰菜单/卡/定时器.
 *
 * 纪律 (探针 afprobe 已真机跑通的那套, 写功能在此之上加写):
 * - tick 跑在原厂定时器回调上下文: 必须短, 不读卡, 不等锁,
 *   不做无界循环. 探针 20ms 采样真机 191s 无事, 但那是只读;
 *   写原厂内存/直调原厂函数前先看各自逆向报告的门.
 * - 单写者: 开关字只由菜单动作改, tick 只读快照 (参数 switches);
 *   C 状态只有 tick 一条链在写 (INIT 在定时器武装前), 不用锁.
 * - tick 必须幂等/自初始化: 开机即 ON 的功能第一 tick 就要能跑,
 *   没有单独的 on 钩子. 关有 *_off (见下).
 * - 无可写全局/无字符串字面量依赖 .data: blob 只许 .text
 *   (af_pkg.py 断言), 状态全在 AfPkgState, 常量表进 .rodata
 *   并入 .text 段 (PIC, 任意地址跑).
 */
#ifndef AF_FEATURES_H
#define AF_FEATURES_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned u32;

/* 开关位 = AF.CFG byte4. 不许改位 (旧配置兼容); 菜单顺序另定
 * (父页 v6 用户指定、子页逻辑顺序, 见 af_pkg.py ROWS/ALL_ROWS
 * 行编码查位), 位序 != 菜单顺序. */
#define AF_SW_COLOR    0x1u   /* 对焦框颜色 */
#define AF_SW_DISTANCE 0x2u   /* 对焦距离显示 */
#define AF_SW_HANDOFF  0x4u   /* 3D 跟踪主体交接 */
#define AF_SW_AFC      0x8u   /* AF-C 增强 */
#define AF_SW_WIDEL    0x20u  /* 宽区域 AF (L) 侦测 (AF.CFG byte15;
                                 0x10 永久留空 -- 行编码模式位) */
#define AF_SW_ALL      0x2Fu

/* 宿主地址表: 胶水在 INIT 按 loader-manifest.json 填, 已 |1
 * (Thumb), 直接当函数指针调. 固件宿主地址不许写死在 C 里;
 * 原厂 C 3.80 地址可以写死 (与现有包一致, 注明合同出处).
 * token = 包状态指针, HUD owner token 用它. */
typedef struct {
  u32 hud_show;               /* (const void *desc32or44) -> rc */
  u32 hud_update;
  u32 hud_clear;              /* (void *token) -> rc */
  u32 hud_version;            /* () -> u32 */
  u32 token;                  /* 包状态指针 (u32 存, host 测试同布局) */
  u32 hud_state;              /* () -> 状态字 (A 线查菜单隐藏用) */
  u32 cap_cb;                 /* +24 释放完成回调桩 |1 (无 ctx, 自动快门) */
  u32 settings;               /* +28 设置字节数组指针 (AU_SET_N) */
} AfHost;                     /* 32B, 包状态 +0x80 */

static inline u32 af_hud_show(const AfHost *h, const void *desc)
{ return ((u32 (*)(const void *))(__UINTPTR_TYPE__)h->hud_show)(desc); }
static inline u32 af_hud_clear(const AfHost *h)
{ return ((u32 (*)(u32))(__UINTPTR_TYPE__)h->hud_clear)(h->token); }

#include "af_auto.h"          /* AuState (须在 AfHost 后) */

/* C 状态 (包状态 +0x1a0). 总上限来历: INIT 的 adr.w state 是
 * imm12 (<=4095), 包状态头 0x1a0 + 本结构必须留在这之内 --
 * 合并 AUTO 后旧的 768/1024/1216 预留块按实测收紧 (cd 64 位
 * 测试下 80B / trk 116B), 自动快门日志双缓冲 2x1280 原样保留.
 * 2026-12-18 差分格 384B+判定账: 日志 2x1024->2x896 让位,
 * 净 +164 (整包 3916/4091, 余 175). 同日眼框修复再 +60
 * (有效面积锁存 5 字 + GATE 诊断 10 字, 日志缓冲不动):
 * STATE_SIZE = C_STATE_OFF 0x2FC + 3172 + 40 = 3976/4091,
 * 余 115. v12 退出纪律 +12 (配置确认/拒拍串): 3184,
 * STATE_SIZE 3988/4091, 余 103. v14 日志 +12 (boot/停记/配置行数):
 * 3196, STATE_SIZE 4000/4091, 余 91. v16 点按去抖 +4 (边沿时刻;
 * 位占旧 pad): 3200, STATE_SIZE 4004/4091, 余 87. 再涨先改胶水
 * 取状态的方式 (字面量标记, PIXEL
 * 先例), 不要硬涨.
 * AF_AU_OFF/AF_C_STATE_BYTES 由 af_pkg.py 读本文件, 单一来源:
 * 完成回调桩按 C_STATE_OFF+AF_AU_OFF 写 AuState 头三字. */
#define AF_AU_OFF 448u
#define AF_C_STATE_BYTES 3200u
typedef struct {
  u32 prev_switches;          /* 调度器: 上一 tick 的有效开关 (含暂停) */
  u32 ticks;                  /* 调度器: tick 计数 */
  u32 diag[14];               /* [0] cd [1] trk [2] worker [3..11] AF
                                 [12] auto mode|phase<<8 [13] auto 总张数 */
  u32 hud_hold_until;         /* 自动快门提示后距离让行截止 (同 token) */
  u32 pad_hdr[3];
  u8 cd[128];                 /* A 线 AfCdBlock */
  u8 trk[176];                /* B 线 AfTrk */
  u8 pad_au[64];   /* 宽 L 适配器表 16 字 */
  AuState au;                 /* 自动快门 (头三字完成回调写) */
} AfPkgState;
_Static_assert(__builtin_offsetof(AfPkgState, au) == AF_AU_OFF, "au off");
_Static_assert(sizeof(AfPkgState) == AF_C_STATE_BYTES, "C state size");
_Static_assert(sizeof(AfHost) == 32, "host table size");

/* ---- 胶水只调这三个 (调度器, af_features.c 已实现, 勿改签名) ---- */
#define AF_WAKE_WORKER 0x80000000u  /* tick 返回值高位: 叫醒 worker */
#define AF_DISARM      0x40000000u  /* tick 返回: 胶水清自动快门模式字
                                       (= AU_DISARM, 断言见 af_features.c) */
/* af_feature_tick 第四参 packed: bits0-3 四开关 (AF.CFG byte4 原位)
 * | 模式<<8 (0 关 1 陷阱 2 自动, 开机恒 0 不持久化)
 * 设置经 AfHost.settings 字节数组 (AF.CFG v2). */
void af_feature_init(AfPkgState *s, const AfHost *h, u32 switches);
/* 返回 [AF_WAKE_WORKER|][AF_DISARM|] 下次间隔 ms: 间隔 0 = 没活
 * (开关/模式非零时胶水兜底轮询, 全关停链); 非零胶水夹 [10,1000]. */
u32 af_feature_tick(AfPkgState *s, const AfHost *h, u32 now_ms,
                    u32 packed);
/* worker 任务上下文 (探针同款任务, 胶水建/叫醒): 拿锁的原厂调用
 * 与写卡只许在这里, 定时器 tick 里绝不许 (B 线合同). */
void af_feature_worker(AfPkgState *s, const AfHost *h, u32 now_ms);

/* ---- 实现者/整合者填这四个 (模块级, 对齐 A/B 两份 .inc) ----
 * *_module_tick: 本模块任一开关开, 或刚全关的那一次 (还原), 才被
 *   调; switches 是全包快照, 自己看自己的位. now_ms 原厂毫秒钟
 *   (回绕, 差值无符号/有符号差). 返回 [AF_WAKE_WORKER|] 间隔:
 *   活跃 20 (A/B 名义 20ms, 时限按时钟不数 tick), 菜单/视频/闲
 *   可回 100..500 或 0, 不要 20ms 空转妨碍待机. 必须幂等自初始化.
 *   A 线: af_cd_tick(state, now, sw&1, sw&2); B 线: 填 sw_3d/sw_afc
 *   后 aftrk_poll(), 非零就带 AF_WAKE_WORKER.
 * af_worker_user: B 线 aftrk_worker() + 自动快门 worker.
 *   v14 起自动快门写卡上 Z6/AF.LOG (2026-12-18 用户要求,
 *   worker 安全时机落盘, 见 af_auto.c.inc); 跟踪线不记. */
void af_features_init_user(AfPkgState *s, const AfHost *h);
u32 af_cd_module_tick(AfPkgState *s, const AfHost *h, u32 now_ms,
                      u32 switches);
u32 af_trk_module_tick(AfPkgState *s, const AfHost *h, u32 now_ms,
                       u32 switches);
void af_worker_user(AfPkgState *s, const AfHost *h, u32 now_ms);

#endif
