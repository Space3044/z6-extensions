/* 宽区域侦测 (2026-12-20 宽 L, v25 扩宽 S): 原厂主体侦测
 * 引擎每帧都在跑, 结果被区域门扔掉; 本模块把宽 S/L 接进原厂自己的 CV 提交/
 * 状态机/选点/发布/显示, 不自做识别. 机制与已验证参数来自
 * WonderLantern wonder-lantern-z7 的 wide_area_af_z7.S
 * (MIT, Copyright (c) 2026 WonderLantern), 地址/别名/门控按
 * Z6 C 3.80 实测重定, 走本项目自己的固件宿主
 * (loader/src/wide_af_host.py: 十六处接触点 + 分派核 + setter,
 * 逻辑全在本包), 不移植 WonderLantern 核心.
 *
 * 口径 (用户拍板): 开关「宽区域侦测」默认 OFF 记卡
 * (AF.CFG byte15), 跟随原厂 a4 四档 (关/仅人脸/人脸人眼/动物,
 * 本包不自设档位不翻译), 一期只照片 (宿主核判照片/视频字节,
 * 视频窗尺寸点根本没钩, 视频完全原厂). v25 (2026-12-21) 扩到宽 S (区域 3), 开关改名「宽区域侦测」一管
 * S+L, 配置位不变: 宿主十六接触点只判照片/视频+魔数,
 * 区域判据全在本包, 故只换包. 固件实证: S 框同 ctx+0xe4
 * (PDAF 设置无条件读), 引擎模式字 S=2/L=3/自动=4
 * (0x100e78dc tbb), S 在 PDAF 本来 r7=1 主体窗只差模式
 * 参数 (0x101140e8 tbb; L r7=0), 外框样式=区域 (S=3/L=4,
 * 0x10367a96 尺寸表不同, 不许写死 4). 钉眼标志改存原
 * 模式字, 消息前照写回 (S 回 2 报 area3). 探针真机已答脱手检测/三槽/框外主体在槽
 * (2026-12-20), 自动拍摄主体已放宽到宽 S/L (af_auto.c.inc:
 * 区域框即触发区、先过滤槽再选最大、引擎新鲜度门).
 *
 * 适配器合同 (宿主头注): 永不返回, 进门 r0-r11/lr/sp 与原厂
 * 钩点逐位相同 (r12=适配器地址, 标志未定义), 自己绝对地址
 * 续行. 关/无包/视频由宿主桩回放原厂, 本文件代码在 CV 路径
 * 上零运行. 每处独立判门: 帧内 a4 读当帧 ctx+0x38, 启用/
 * 显示门读实况 (AF 上下文调原厂 GetInfoData(0x1400) 读实时
 * 区域 -- 原厂在同一函数几十字节外刚调过; 显示上下文读 AF
 * 消息 +0x44, 可能晚一帧, 只会少画一帧主体样式). a4 读 u8
 * (属性缓存高字节未证为零). 与参考实现的差异, 明说:
 * - keep/route 的指针链加空检查 (Z6 +0x1c 未在本函数内直证,
 *   空则回原厂路);
 * - select 的 ROI 为 NULL 回原厂选点 (宿主关态恒供 NULL 栈参,
 *   开关在作业与选点之间翻转也不读垃圾栈; 参考实现无运行时
 *   开关, 没有这个竞态);
 * - 宽 L 无合格主体时目标数 0 不回原厂选点, 照参考取舍
 *   (防自动区域主体漏进来; 代价是该帧 AF 目标为空).
 * 描边追加在栈上开 0x260 几何工作区, 照参考; 显示任务栈
 * 余量静态未知, 这条路不再加栈.
 *
 * 并发: 开关只有 INIT/tick 写 (经宿主 setter 发布魔数);
 * 适配器无常驻状态 (ROI 中心藏进当帧 CV 请求闲置字节
 * +0x11/+0x12/+0x1a, 请求每帧清零不串帧), 可重入. 钩内不拿
 * 锁不分配不写卡; 调的原厂函数都是该站点原厂自己在调的同类.
 * 宽 L 不进调度器 eff/prev (上膛暂停会误杀, 且无还原语义:
 * 关 = 宿主短路), af_wide_tick 拿配置原值单独跑.
 *
 * 探针 (只测试版, 构建开关 Z6_AF_WIDEL_PROBE=1 ->
 * AF_WIDEL_PROBE): 钩内只加计数 (半按分桶) + 抄当帧 L 框,
 * tick 每秒汇总一行进 malloc 的 RAM 日志 (512KiB 封顶截断
 * 停记), worker 安全时机 (自动拍摄空闲/无半全按/拍摄空闲
 * 字节干净) 整份重写 Z6\WIDEL.LOG. 正式包无此路径字符串、
 * 钩内零计数开销. 计数在 CV 核写、tick 核读: 钩内 clean
 * 该行, tick 读前 invalidate, 不逐帧做别的维护. */

#define AFW_TABLE_N 16u
/* 控制账住 AfPkgState.pad_hdr (12B): [0] 已发布开关
 * [1] 注册 rc (0 成 / 3 无块 / 9 未试) [2] 探针块 (正式恒 0);
 * 处理表 16 字住 pad_au[64] 整块 (trk 预留共让 16B). */
static u32 *afw_table(AfPkgState *s) { return (u32 *)(void *)s->pad_au; }

#ifndef AF_WIDE_SET
#ifdef AF_WIDE_SET_ADDR
#define AF_WIDE_SET(t, on) \
  ((u32 (*)(void *, u32))(unsigned long)AF_WIDE_SET_ADDR)((t), (on))
#else
#define AF_WIDE_SET(t, on) ((void)(t), (void)(on), 3u)  /* host 测试无宿主 */
#endif
#endif

#ifdef __arm__
#ifdef AF_WIDEL_PROBE
#define AFW_COUNT(n) \
  "    push {r0, r1, r2, r3, r12, lr}\n" \
  "    movs r0, #" #n "\n" \
  "    bl afw_count\n" \
  "    pop {r0, r1, r2, r3, r12, lr}\n"
#define AFW_PROBE_ROI \
  "    push {r0, r1, r2, r3, r12, lr}\n" \
  "    add.w r0, r6, #0xe4\n" \
  "    bl afw_probe_roi\n" \
  "    pop {r0, r1, r2, r3, r12, lr}\n"
/* v22 钉眼探针钩内分桶 (D 报告第5节): 只读 r12/标志, 计数宏全保寄存器;
 * 判定逻辑与 v21 逐字一致. 号: 11 pdhit 12 pd4 13 pd4r7
 * 14 pd4r90 15 pdgate0 16 pddis 17-20 pd trk/st/cnt/out
 * 21 pdgo 22 pd6 23 dehit 24 de4 25 de6 26 dedis 27 dectx
 * 28-31 de trk/st/cnt/out 32 dego 33 declear. */
#define AFW_COUNT_REASON(base) \
  "    push {r0, r1, r2, r3, r12, lr}\n" \
  "    add r0, r1, #" #base "\n" \
  "    bl afw_count\n" \
  "    pop {r0, r1, r2, r3, r12, lr}\n"
#define AFW_PD_ENTRY \
  AFW_COUNT(11) \
  "    ldrb r12, [r4]\n" \
  "    cmp r12, #6\n" \
  "    bne .Lafw_pdp_not6\n" \
  AFW_COUNT(22) \
  "    b .Lafw_pdp_done\n" \
  ".Lafw_pdp_not6:\n" \
  "    cmp r12, #4\n" \
  "    bne .Lafw_pdp_done\n" \
  AFW_COUNT(12) \
  "    cmp r7, #0\n" \
  "    beq .Lafw_pdp_r70\n" \
  AFW_COUNT(13) \
  "    b .Lafw_pdp_gate\n" \
  ".Lafw_pdp_r70:\n" \
  "    cmp r9, #0\n" \
  "    bne .Lafw_pdp_gate\n" \
  AFW_COUNT(14) \
  ".Lafw_pdp_gate:\n" \
  "    ldr r12, =0xc1884ec8\n" \
  "    ldr r12, [r12]\n" \
  "    cmp r12, #0\n" \
  "    bne .Lafw_pdp_done\n" \
  AFW_COUNT(15) \
  ".Lafw_pdp_done:\n"
#define AFW_DE_ENTRY \
  AFW_COUNT(23) \
  "    ldrb.w r12, [r4, #333]\n" \
  "    cmp r12, #4\n" \
  "    bne .Lafw_dep_not4\n" \
  AFW_COUNT(24) \
  "    b .Lafw_dep_done\n" \
  ".Lafw_dep_not4:\n" \
  "    cmp r12, #6\n" \
  "    bne .Lafw_dep_done\n" \
  AFW_COUNT(25) \
  ".Lafw_dep_done:\n"
/* setup 返回后 (r0-r3 已死, 续行全重设): 抄中心/模式/主体块.
 * push 10 字保 8 字节对齐, C 按 AAPCS 保 r4-r11. */
#define AFW_PD_SNAP \
  "    push.w {r4, r5, r6, r7, r8, r9, r10, r11, r12, lr}\n" \
  "    mov r0, sp\n" \
  "    bl afw_probe_pd_snap\n" \
  "    pop.w {r4, r5, r6, r7, r8, r9, r10, r11, r12, lr}\n"
#define AFW_DE_SNAP \
  "    push {r4, r7, r12, lr}\n" \
  "    mov r0, r4\n" \
  "    mov r1, r7\n" \
  "    bl afw_probe_de_snap\n" \
  "    pop {r4, r7, r12, lr}\n"
/* afw_enabled 里 GetInfoData 原始返回值 -> 探针块 +0x12c
 * (最近一次任一站点; 分桶才是站点级证据). 碰 r12. */
#define AFW_PROBE_GID \
  "    ldr r12, afw_probe_ptr\n" \
  "    cmp r12, #0\n" \
  "    beq .Lafw_gid_done\n" \
  "    str.w r0, [r12, #0x12c]\n" \
  ".Lafw_gid_done:\n"
#else
#define AFW_COUNT(n) ""
#define AFW_PROBE_ROI ""
#define AFW_COUNT_REASON(base) ""
#define AFW_PD_ENTRY ""
#define AFW_DE_ENTRY ""
#define AFW_PD_SNAP ""
#define AFW_DE_SNAP ""
#define AFW_PROBE_GID ""
#endif

/* 适配器汇编: 逻辑照 WonderLantern Z7 (MIT, 见文件头), Z6
 * 地址逐处实测 (钩子/助手/字段表见 loader/src/wide_af_host.py
 * 与本文件头). 计数点只在分支已定、标志已死处, 寄存器全保. */
__asm__(
    ".syntax unified\n"
    ".thumb\n"
    ".text\n"
    ".equ afw_cv_state, 0xc252ada0\n"
    ".equ afw_af_display, 0xc181b7d8\n"
    ".equ afw_af_msg, 0xc1f973ec\n"
    ".equ afw_a4, 0xc24dc334\n"
    ".macro afw_call address\n"
    "    ldr r12, =\\address\n"
    "    blx r12\n"
    ".endm\n"
    ".macro afw_resume address\n"
    "    ldr.w pc, 1f\n"
    "    .p2align 2\n"
    "1:  .word \\address\n"
    ".endm\n"
    ".macro afw_require reg, fallback\n"
    "    sub.w \\reg, \\reg, #1\n"
    "    cmp \\reg, #2\n"
    "    bhi \\fallback\n"
    ".endm\n"

    /* submit: 当帧 L 框中心经原厂 AF->CV 换算, 藏进请求闲置
     * 字节 (+0x11 有效 +0x12 x +0x1a y), 调度拷贝到作业
     * +0x180. 任一字段不过不写, 原样提交. */
    ".p2align 2\n.global afw_submit\n"
    ".hidden afw_submit\n.thumb_func\nafw_submit:\n"
    "    push.w {r4, r5, r6, r7, r8, lr}\n"
    "    sub sp, #8\n"
    "    mov r5, r2\n"
    "    mov r7, r3\n"
    "    mov r8, r6\n"
    "    ldr.w r6, [r4, #0x130]\n"
    "    cmp r6, #0\n"
    "    beq .Lafw_submit\n"
    "    ldrb.w r0, [r6, #0x20]\n"
    "    subs r0, #3\n"               /* 宽 S=3 / 宽 L=4 (框同 ctx+0xe4) */
    "    cmp r0, #1\n"
    "    bhi .Lafw_submit\n"
    AFW_COUNT(1)
    "    ldrb.w r0, [r6, #0x38]\n"
    "    afw_require r0, .Lafw_submit\n"
    "    ldr r0, =afw_cv_state\n"
    "    ldr.w r0, [r0, #0xf6c]\n"
    "    cbz r0, .Lafw_submit\n"
    "    add.w r0, r6, #0xe4\n"
    "    bl afw_validate_roi\n"
    "    cbz r0, .Lafw_submit\n"
    "    add.w r1, r6, #0xec\n"
    "    ldrh r0, [r1]\n"
    "    cbz r0, .Lafw_submit\n"
    "    ldrh r0, [r1, #2]\n"
    "    cbz r0, .Lafw_submit\n"
    "    ldr r3, [r4, #0x74]\n"
    "    cbz r3, .Lafw_submit\n"
    "    ldrh r0, [r3, #0x22]\n"
    "    cbz r0, .Lafw_submit\n"
    "    ldrh r0, [r3, #0x24]\n"
    "    cbz r0, .Lafw_submit\n"
    "    add.w r0, r6, #0xe4\n"
    "    add r1, sp, #4\n"
    "    afw_call 0x10163f25\n"          /* box_center */
    "    add r0, sp, #4\n"
    "    str r0, [sp]\n"
    "    mov r2, r0\n"
    "    mov r0, r4\n"
    "    add.w r1, r6, #0xec\n"
    "    ldr r3, [r4, #0x74]\n"
    "    adds r3, #0x22\n"
    "    afw_call 0x10073045\n"          /* map_cv_center */
    "    ldrh.w r0, [sp, #4]\n"
    "    ldrh.w r1, [sp, #6]\n"
    "    strh r0, [r5, #0x12]\n"
    "    strh r1, [r5, #0x1a]\n"
    "    movs r0, #1\n"
    "    strb r0, [r5, #0x11]\n"
    AFW_COUNT(2)
    AFW_PROBE_ROI
    ".Lafw_submit:\n"
    "    mov r0, r8\n"
    "    ldr r1, [r4, #8]\n"
    "    mov r2, r5\n"
    "    mov r3, r7\n"
    "    afw_call 0x101eb01d\n"          /* submit_cv */
    "    add sp, #8\n"
    "    pop.w {r4, r5, r6, r7, r8, lr}\n"
    "    afw_resume 0x10073e1f\n"

    /* animal: 到达已含当帧 a4==3; 宽 L 且 CV 使能 -> 原厂
     * 动物作业 0x206. */
    ".p2align 2\n.global afw_animal\n"
    ".hidden afw_animal\n.thumb_func\nafw_animal:\n"
    "    cmp r0, #6\n"
    "    beq .Lafw_animal_stage\n"
    "    cmp r0, #3\n"
    "    beq .Lafw_animal_wide\n"
    "    cmp r0, #4\n"
    "    bne .Lafw_animal_original\n"
    ".Lafw_animal_wide:\n"
    "    ldr.w r12, [r5, #0xf6c]\n"
    "    cmp r12, #0\n"
    "    beq .Lafw_animal_original\n"
    AFW_COUNT(0)
    ".Lafw_animal_stage:\n"
    "    afw_resume 0x10073ba3\n"
    ".Lafw_animal_original:\n"
    "    afw_resume 0x10073b87\n"

    /* detwin: 尺寸照原厂, 有藏点才换中心. 无藏点逐字节原厂. */
    ".p2align 2\n.global afw_detwin\n"
    ".hidden afw_detwin\n.thumb_func\nafw_detwin:\n"
    "    push {r0, r1, r2, r3, r4, lr}\n"
    "    afw_call 0x100b9017\n"          /* detection_window */
    "    ldr r0, [sp]\n"
    "    ldrb.w r1, [r0, #0x191]\n"
    "    cmp r1, #1\n"
    "    bne .Lafw_window_return\n"
    AFW_COUNT(3)
    "    ldr r2, [sp, #8]\n"
    "    ldrh.w r1, [r0, #0x192]\n"
    "    strh r1, [r2]\n"
    "    ldrh.w r1, [r0, #0x19a]\n"
    "    strh r1, [r2, #2]\n"
    ".Lafw_window_return:\n"
    "    pop.w {r0, r1, r2, r3, r4, lr}\n"
    "    afw_resume 0x100b9167\n"

    /* keep: 宽 L 跨帧保留主体状态 (原厂每帧清零就在这里). */
    ".p2align 2\n.global afw_keep\n"
    ".hidden afw_keep\n.thumb_func\nafw_keep:\n"
    "    cmp r5, #6\n"
    "    beq .Lafw_keep_subject\n"
    "    cmp r5, #3\n"
    "    beq .Lafw_keep_wide\n"
    "    cmp r5, #4\n"
    "    bne .Lafw_reset_subject\n"
    ".Lafw_keep_wide:\n"
    "    ldr.w r12, [r2, #0xf6c]\n"
    "    cmp r12, #0\n"
    "    beq .Lafw_reset_subject\n"
    "    ldr.w r12, [r0, #0x1c]\n"
    "    cmp r12, #0\n"
    "    beq .Lafw_reset_subject\n"
    "    ldr.w r12, [r12, #0x130]\n"
    "    cmp r12, #0\n"
    "    beq .Lafw_reset_subject\n"
    "    ldrb.w r12, [r12, #0x38]\n"
    "    afw_require r12, .Lafw_reset_subject\n"
    AFW_COUNT(4)
    ".Lafw_keep_subject:\n"
    "    afw_resume 0x100bb4ab\n"
    ".Lafw_reset_subject:\n"
    "    afw_resume 0x100bb497\n"

    /* route: 宽 L 进主体候选晋升 (CV 使能原厂已查). */
    ".p2align 2\n.global afw_route\n"
    ".hidden afw_route\n.thumb_func\nafw_route:\n"
    "    cmp r0, #6\n"
    "    beq .Lafw_route_subject\n"
    "    cmp r0, #3\n"
    "    beq .Lafw_route_wide\n"
    "    cmp r0, #4\n"
    "    bne .Lafw_route_background\n"
    ".Lafw_route_wide:\n"
    "    ldr.w r12, [r5, #0x1c]\n"
    "    cmp r12, #0\n"
    "    beq .Lafw_route_background\n"
    "    ldr.w r12, [r12, #0x130]\n"
    "    cmp r12, #0\n"
    "    beq .Lafw_route_background\n"
    "    ldrb.w r12, [r12, #0x38]\n"
    "    afw_require r12, .Lafw_route_background\n"
    AFW_COUNT(5)
    ".Lafw_route_subject:\n"
    "    afw_resume 0x100bb565\n"
    ".Lafw_route_background:\n"
    "    afw_resume 0x100bb50d\n"

    /* preview/frame: 当帧 L 框作 build 的第一栈参 (关态宿主
     * 供 NULL, 恒供是承重合同). */
    ".p2align 2\n.global afw_preview\n"
    ".hidden afw_preview\n.thumb_func\nafw_preview:\n"
    "    add.w r0, r4, #0x80\n"
    "    movs r1, #0\n"
    "    mov r6, r0\n"
    "    add.w r3, r4, #0x78\n"
    "    sub sp, #8\n"
    "    str r3, [sp]\n"
    "    afw_call 0x1016a327\n"          /* build_af_targets */
    "    add sp, #8\n"
    "    afw_resume 0x1016a613\n"
    ".p2align 2\n.global afw_frame\n"
    ".hidden afw_frame\n.thumb_func\nafw_frame:\n"
    "    ldr r0, [r5]\n"
    "    movw r1, #0x2970\n"
    "    add r1, r0\n"
    "    mov r0, r8\n"
    "    add.w r3, r4, #0x94\n"
    "    sub sp, #8\n"
    "    str r3, [sp]\n"
    "    afw_call 0x1016a327\n"
    "    add sp, #8\n"
    "    afw_resume 0x1016b7eb\n"

    /* select: build 内部. 不启用/ROI 空 -> 原厂全程; 启用时
     * 只收框中心在 L 内的主体, 无合格主体目标数 0. */
    ".p2align 2\n.global afw_select\n"
    ".hidden afw_select\n.thumb_func\nafw_select:\n"
    "    ldr r10, =0xc235318c\n"
    "    mov.w r11, #1\n"
    "    bl afw_enabled\n"
    "    cbz r0, .Lafw_select_original\n"
    "    ldr r0, [sp, #0x30]\n"
    "    cbz r0, .Lafw_select_original\n"
    "    ldrb.w r0, [r6, #0x20]\n"
    "    cbnz r0, .Lafw_select_fallback\n"
    "    ldrb.w r0, [r6, #0x21]\n"
    "    subs r0, #1\n"
    "    cmp r0, #2\n"
    "    bhi .Lafw_select_fallback\n"
    "    ldr r0, [r6, #0x2c]\n"
    "    cbz r0, .Lafw_select_fallback\n"
    "    ldr r0, [sp, #0x30]\n"
    "    add.w r1, r6, #0x38\n"
    "    bl afw_inside_roi\n"
    "    cbz r0, .Lafw_select_fallback\n"
    AFW_COUNT(6)
    "    movs r0, #1\n"
    "    str.w r0, [r4, #0x28c]\n"
    "    str.w r0, [r4, #0x2ac]\n"
    "    ldrb.w r0, [r6, #0x21]\n"
    "    strb.w r0, [r4, #0x2a9]\n"
    "    ldrd r0, r1, [r6, #0x38]\n"
    "    strd r0, r1, [r4, #4]\n"
    "    afw_resume 0x1016a591\n"
    ".Lafw_select_fallback:\n"
    AFW_COUNT(7)
    "    str.w r5, [r4, #0x28c]\n"
    "    afw_resume 0x1016a591\n"
    ".Lafw_select_original:\n"
    "    ldrb.w r0, [r6, #0x20]\n"
    "    afw_resume 0x1016a3c3\n"

    /* publish: AF 结果 getter. 状态只 1-2 (动物 3 原厂在这里
     * 本来就没框). */
    ".p2align 2\n.global afw_publish\n"
    ".hidden afw_publish\n.thumb_func\nafw_publish:\n"
    "    cmp r0, #6\n"
    "    beq .Lafw_publish_subject\n"
    "    cmp r0, #3\n"
    "    beq .Lafw_publish_wide\n"
    "    cmp r0, #4\n"
    "    bne .Lafw_publish_area\n"
    ".Lafw_publish_wide:\n"
    "    bl afw_enabled\n"
    "    cbz r0, .Lafw_publish_area\n"
    "    ldrb.w r0, [r4, #0x20]\n"
    "    cbnz r0, .Lafw_publish_area\n"
    "    ldrb.w r0, [r4, #0x21]\n"
    "    subs r0, #1\n"
    "    cmp r0, #1\n"
    "    bhi .Lafw_publish_area\n"
    "    ldr r0, [r4, #0x2c]\n"
    "    cbz r0, .Lafw_publish_area\n"
    "    add r0, sp, #4\n"
    "    add.w r1, r4, #0x38\n"
    "    bl afw_inside_roi\n"
    "    cbz r0, .Lafw_publish_area\n"
    AFW_COUNT(8)
    ".Lafw_publish_subject:\n"
    "    afw_resume 0x1016e5ab\n"
    ".Lafw_publish_area:\n"
    "    movs r1, #3\n"
    "    strb r1, [r5, #1]\n"
    "    movs r0, #0\n"
    "    afw_resume 0x1016e5a7\n"

    /* dispmode: 函数入口. 主体成立借自动区域主体样式分类;
     * 不成立 cmp r1,#7 是跳前最后设标志的指令 (窗后 bhs). */
    ".p2align 2\n.global afw_dispmode\n"
    ".hidden afw_dispmode\n.thumb_func\nafw_dispmode:\n"
    "    push {r4, r5, r6, lr}\n"
    "    mov r5, r0\n"
    "    bl afw_display_subject\n"
    "    cmp r0, #0\n"
    "    mov r0, r5\n"
    "    mov.w r4, #0\n"
    "    bne .Lafw_display_style\n"
    "    ldrb.w r1, [r0, #0x44]\n"
    "    cmp r1, #7\n"
    "    afw_resume 0x1036888b\n"
    ".Lafw_display_style:\n"
    AFW_COUNT(9)
    "    afw_resume 0x103688a9\n"

    /* disppos: 主体样式 5-6 时不画固定 L 居中框 (外框由
     * outline 追加到同一绘制命令). */
    ".p2align 2\n.global afw_disppos\n"
    ".hidden afw_disppos\n.thumb_func\nafw_disppos:\n"
    "    ldr r1, [r4, #0x6c]\n"
    "    ldrb.w r3, [r1, #0x44]\n"
    "    cmp r3, #6\n"
    "    beq .Lafw_disp_subject_pos\n"
    "    cmp r3, #3\n"
    "    beq .Lafw_disp_wide_pos\n"
    "    cmp r3, #4\n"
    "    bne .Lafw_disp_stock_pos\n"
    ".Lafw_disp_wide_pos:\n"
    "    ldrb r3, [r4, #2]\n"
    "    subs r3, #5\n"
    "    cmp r3, #1\n"
    "    bls .Lafw_disp_subject_pos\n"
    ".Lafw_disp_stock_pos:\n"
    "    afw_resume 0x10368363\n"
    ".Lafw_disp_subject_pos:\n"
    "    afw_resume 0x10368375\n"

    /* outline: 先真调被覆盖的虚表调用 (主体描边), 返回零且
     * 宽 L 主体样式/线数 <42 (原厂保留线容量, 三处实证) 才
     * 追加 L 外框. */
    ".p2align 2\n.global afw_outline\n"
    ".hidden afw_outline\n.thumb_func\nafw_outline:\n"
    "    push.w {r4, r5, r6, r7, r8, lr}\n"
    "    mov r0, r8\n"
    "    mov r1, r11\n"
    "    mov r2, r7\n"
    "    ldr.w r12, [r8, #4]\n"
    "    sub sp, #8\n"
    "    str.w r10, [sp]\n"
    "    blx r12\n"
    "    add sp, #8\n"
    "    cbnz r0, .Lafw_outline_done\n"
    "    ldr r1, =afw_af_display\n"
    "    ldr r0, [r1, #0x6c]\n"
    "    cbz r0, .Lafw_outline_skip\n"
    "    ldrb r2, [r0, #0x44]\n"
    "    cmp r2, #3\n"
    "    beq .Lafw_outline_wide\n"
    "    cmp r2, #4\n"
    "    bne .Lafw_outline_skip\n"
    ".Lafw_outline_wide:\n"
    "    ldrb r2, [r5, #4]\n"
    "    subs r2, #5\n"
    "    cmp r2, #1\n"
    "    bhi .Lafw_outline_skip\n"
    "    ldrh r2, [r7, #0x18]\n"
    "    cmp r2, #42\n"
    "    bhs .Lafw_outline_skip\n"
    AFW_COUNT(10)
    "    bl .Lafw_append_outline\n"
    ".Lafw_outline_skip:\n"
    "    movs r0, #0\n"
    ".Lafw_outline_done:\n"
    "    pop.w {r4, r5, r6, r7, r8, lr}\n"
    "    ldr.w r4, [r8, #4]\n"
    "    afw_resume 0x104394ed\n"

    ".Lafw_append_outline:\n"
    "    push.w {r4, r5, r6, r7, r8, lr}\n"
    "    sub.w sp, #0x260\n"
    "    mov r8, r0\n"
    "    add r5, sp, #8\n"
    "    mov r0, r5\n"
    "    movw r1, #0x258\n"
    "    afw_call 0x10170f2d\n"          /* zero */
    "    ldrb r0, [r8, #0x44]\n"      /* 样式=区域: S=3/L=4, 外框尺寸表不同 */
    "    strb r0, [r5, #4]\n"
    "    ldr r0, =afw_af_display\n"
    "    ldr r0, [r0, #0x40]\n"
    "    cmp r0, #0\n"
    "    it ne\n"
    "    movne r0, #1\n"
    "    strb.w r0, [r5, #0x1d0]\n"
    "    mov r0, r5\n"
    "    mov r1, r8\n"
    "    mov r2, r10\n"
    "    afw_call 0x10367b27\n"          /* prepare_focus_geometry */
    "    ldrh r0, [r5, #6]\n"
    "    ldrh r1, [r5, #8]\n"
    "    cbz r0, .Lafw_outline_return\n"
    "    cbz r1, .Lafw_outline_return\n"
    "    strh r0, [r5, #4]\n"
    "    strh r1, [r5, #6]\n"
    "    mov r0, r4\n"
    "    movs r1, #1\n"                  /* 红; 合焦才绿 (侦测到 != 合焦) */
    "    ldrb r2, [r8, #0x4c]\n"
    "    cmp r2, #2\n"
    "    bne .Lafw_outline_color\n"
    "    ldr r2, [r8, #0x7c]\n"
    "    cbz r2, .Lafw_outline_color\n"
    "    movs r1, #2\n"
    ".Lafw_outline_color:\n"
    "    afw_call 0x1048b53b\n"          /* focus_palette_entry */
    "    strb r0, [r5, #8]\n"
    "    add.w r1, r11, #0x1f8\n"
    "    add.w r0, r5, #0x1f8\n"
    "    ldm r1, {r1, r2, r3, r12}\n"
    "    stm.w r0, {r1, r2, r3, r12}\n"
    "    mov r0, r5\n"
    "    movs r1, #1\n"
    "    afw_call 0x10465d59\n"          /* clip_focus_rectangles */
    "    cbz r0, .Lafw_outline_return\n"
    "    mov r1, r5\n"
    "    mov r2, r7\n"
    "    add.w r3, r7, #0x18\n"
    "    afw_call 0x105282c5\n"          /* add_focus_outline */
    ".Lafw_outline_return:\n"
    "    add.w sp, #0x260\n"
    "    pop.w {r4, r5, r6, r7, r8, pc}\n"

    /* 显示门: 当帧字段同帧 + 实况一致 (区域/a4 刚切时别画). */
    "afw_display_subject:\n"
    "    ldrb r2, [r0, #0x44]\n"
    "    subs r3, r2, #3\n"
    "    cmp r3, #1\n"
    "    bhi .Lafw_display_no\n"
    "    ldr r3, =afw_af_msg\n"
    "    ldrb r3, [r3, #0x44]\n"
    "    cmp r2, r3\n"                 /* 包与实况区域须同为 S 或同为 L */
    "    bne .Lafw_display_no\n"
    "    ldr r2, =afw_a4\n"
    "    ldrb r2, [r2]\n"
    "    ldrb r3, [r0, #0x5c]\n"
    "    cmp r2, r3\n"
    "    bne .Lafw_display_no\n"
    "    afw_require r2, .Lafw_display_no\n"
    "    ldrb r2, [r0, #0x55]\n"
    "    cbnz r2, .Lafw_display_no\n"
    "    ldrb r2, [r0, #0x56]\n"
    "    afw_require r2, .Lafw_display_no\n"
    "    ldr.w r2, [r0, #0x328]\n"
    "    cmp r2, #1\n"
    "    bne .Lafw_display_no\n"
    "    ldr.w r2, [r0, #0x348]\n"
    "    cmp r2, #1\n"
    "    bne .Lafw_display_no\n"
    "    ldrh.w r2, [r0, #0x9c]\n"
    "    cbz r2, .Lafw_display_no\n"
    "    ldrh.w r2, [r0, #0x9e]\n"
    "    cbz r2, .Lafw_display_no\n"
    "    add.w r0, r0, #0xa0\n"
    "    b afw_validate_roi\n"
    ".Lafw_display_no:\n"
    "    movs r0, #0\n"
    "    bx lr\n"


    /* 对焦驱动 (2026-12-20 第二轮静态定罪): 显示/选点之后还有
     * 两道原厂区域门. (1) PDAF 窗口设置 0x10114054: 宽 L 被
     * tbb 直接送 0x101140fa 置 r7=0 (大区域路 0x10113c00,
     * 前景强目标胜), 自动区域有主体 (r9: ctx 跟踪 0 且状态
     * 非零) 才留 r7=1 (主体路 0x1011397a); 单点/宽 S 等本来
     * 就是 1. (2) AF 帧描述符 0x1018511e: 0x101854da 只在
     * 区域 6 调原厂 0x10184efa 填主体块 +0x178 (种类/框,
     * 源 ctx+0x31/32 与 ctx+0x16b8, 预览组装无区域门已填),
     * 否则清零; AF 任务多处读 +0x178 分类. 两处都只在宽 L
     * 启用、主体合格且框中心在当帧 L 框内时恢复原厂主体路,
     * 区域字节本身不动 (显示/EXIF/几何不受影响); PDAF 路
     * 还须把本次调用的区域模式 r5 由 3 改 4 -- 0x1018d8e4
     * 只认模式 4 (自动区域) 才用主体框算对焦中心, 否则用
     * 区域中心. 这是栈上单次调用参数, 不写任何全局. 其余逐字
     * 原厂. 主体合格判据与 select 同: 全局主体跟踪 0、状态
     * 1-3、计数非零. */
    ".p2align 2\n.global afw_pdaf\n"
    ".hidden afw_pdaf\n.thumb_func\nafw_pdaf:\n"
    AFW_PD_ENTRY
    "    cmp r9, #0\n"                 /* ctx 跟踪 0 且主体状态非零 */
    "    beq .Lafw_pdaf_stock\n"
    "    ldrb r1, [r4]\n"
    "    subs r1, #3\n"                /* S 本来 r7=1 主体窗, 只差模式参数; */
    "    cmp r1, #1\n"                 /* L r7=0 大区域 (原厂 tbb 0x101140e8) */
    "    bhi .Lafw_pdaf_stock\n"
    "    push {r0, r1, r2, r3, lr}\n"
    "    bl afw_enabled\n"
    "    cbnz r0, .Lafw_pdaf_en\n"
    AFW_COUNT(16)
    "    b .Lafw_pdaf_done\n"
    ".Lafw_pdaf_en:\n"
    "    add.w r0, r4, #0xc4\n"          /* ctx+0xe4 L 框 */
    "    bl .Lafw_subject_in_roi\n"
    "    cbnz r0, .Lafw_pdaf_go\n"
    AFW_COUNT_REASON(16)
    "    b .Lafw_pdaf_done\n"
    ".Lafw_pdaf_go:\n"
    AFW_COUNT(21)
    "    movs r7, #1\n"
    "    movs r5, #4\n"
    ".Lafw_pdaf_done:\n"
    "    pop {r0, r1, r2, r3, lr}\n"
    ".Lafw_pdaf_stock:\n"
    "    mov r2, r6\n"
    "    strd r0, r8, [sp]\n"
    "    mov r3, r7\n"
    "    mov r1, r5\n"
    "    mov r0, r10\n"
    "    afw_call 0x10113f05\n"
    AFW_PD_SNAP
    "    afw_resume 0x1011410d\n"

    ".p2align 2\n.global afw_desc\n"
    ".hidden afw_desc\n.thumb_func\nafw_desc:\n"
    AFW_DE_ENTRY
    "    ldrb.w r1, [r4, #333]\n"
    "    cmp r1, #6\n"
    "    beq .Lafw_desc_subject\n"
    "    cmp r1, #3\n"
    "    beq .Lafw_desc_wide\n"
    "    cmp r1, #4\n"
    "    bne .Lafw_desc_clear\n"
    ".Lafw_desc_wide:\n"
    "    push {r0, r1, r2, r3, lr}\n"
    "    bl afw_enabled\n"
    "    cbnz r0, .Lafw_desc_en\n"
    AFW_COUNT(26)
    "    b .Lafw_desc_no\n"
    ".Lafw_desc_en:\n"
    "    ldr.w r0, [r7, #0x130]\n"
    "    cbz r0, .Lafw_desc_ctxno\n"
    "    ldrb.w r1, [r0, #0x31]\n"
    "    cbnz r1, .Lafw_desc_ctxno\n"
    "    ldrb.w r1, [r0, #0x32]\n"
    "    subs r1, #1\n"
    "    cmp r1, #2\n"
    "    bls .Lafw_desc_ctxok\n"
    ".Lafw_desc_ctxno:\n"
    AFW_COUNT(27)
    "    b .Lafw_desc_no\n"
    ".Lafw_desc_ctxok:\n"
    "    add.w r0, r0, #0xe4\n"
    "    bl .Lafw_subject_in_roi\n"
    "    cbnz r0, .Lafw_desc_go\n"
    AFW_COUNT_REASON(27)
    "    b .Lafw_desc_no\n"
    ".Lafw_desc_go:\n"
    AFW_COUNT(32)
    "    pop {r0, r1, r2, r3, lr}\n"
    "    b .Lafw_desc_subject\n"
    ".Lafw_desc_no:\n"
    "    pop {r0, r1, r2, r3, lr}\n"
    ".Lafw_desc_clear:\n"
    AFW_COUNT(33)
    "    movs r0, #0\n"
    "    str.w r0, [r4, #376]\n"
    "    afw_resume 0x101854e7\n"
    ".Lafw_desc_subject:\n"
    "    add.w r1, r4, #376\n"
    "    mov r0, r7\n"
    "    afw_call 0x10184efb\n"
    AFW_DE_SNAP
    "    afw_resume 0x101854e7\n"

    /* 引擎钉眼 (2026-12-20 v22 探针坐实): AF 任务组装参数时
     * 在 0x100e78d4 按描述符 area 重算引擎模式字 (宽 L=3/自动
     * =4), 引擎只认 4, 主体块送达也没人读 (真机 mode=3/目标点
     * 32767 默认点 245/245). engset 钩引擎预备 BL 本身
     * (0x100e8496, 组装刚重写模式字、第一个消费者之前),
     * desc area 4 且主体类 1..2 (desc 站点自己填的, 即开关开/
     * 主体合格/框内全过) 且模式字确为 3 才写 4; engmsg 在结果
     * 消息反映射 (0x100e8b58) 前按自有标志恢复 3, 几何/显示/
     * 消息 area 全程宽 L, 真自动区域永不误伤 (标志只认自己写
     * 过的帧). 类 0 帧保持 3 = 原厂大区域, 不加迟滞 (自动区域
     * 无主体帧走全幅扫描, 宽 L 回大区域正是要的回退). 中间
     * 中止路 (0x100e84c4/流水非零) 不发消息, 模式字留 4 到下
     * 帧组装重写, 消费者都在组装之后. 逻辑在 afw_nail_set/
     * restore (C, AF 任务单写者, 无锁不分配). */
    ".p2align 2\n.global afw_engset\n"
    ".hidden afw_engset\n.thumb_func\nafw_engset:\n"
    "    push {r0, r1, r12, lr}\n"      /* r0=工作区 r1=工作块 */
    "    bl afw_nail_set\n"
    "    pop {r0, r1, r12, lr}\n"
    "    afw_call 0x1018d717\n"          /* 引擎预备, 原样真调 */
    "    afw_resume 0x100e849b\n"

    ".p2align 2\n.global afw_engmsg\n"
    ".hidden afw_engmsg\n.thumb_func\nafw_engmsg:\n"
    "    ldr r1, [r4, #0x74]\n"          /* 被覆盖的两条原厂 */
    "    ldr r6, [r1, #0x7c]\n"
    "    push {r0, r1, r2, r3, r12, lr}\n"  /* r0=1/r2=4/r3=3 消息 tbb 活 */
    "    mov r0, r1\n"
    "    bl afw_nail_restore\n"
    "    pop {r0, r1, r2, r3, r12, lr}\n"
    "    afw_resume 0x100e8b57\n"

    /* r0 = L 框 -> 全局主体合格且中心在框内 = 1 (select 同判据);
     * r1 = 拒绝原因 1 跟踪 2 状态 3 计数 4 框外/框无效 (探针分桶,
     * 调用方都 push 了 r1, 正式包行为不变) */
    ".thumb_func\n.Lafw_subject_in_roi:\n"
    "    push {r4, lr}\n"
    "    mov r4, r0\n"
    "    ldr r1, =0xc235318c\n"
    "    ldrb.w r2, [r1, #0x20]\n"
    "    cbz r2, .Lafw_sub_st\n"
    "    movs r1, #1\n"
    "    b .Lafw_sub_no\n"
    ".Lafw_sub_st:\n"
    "    ldrb.w r2, [r1, #0x21]\n"
    "    subs r2, #1\n"
    "    cmp r2, #2\n"
    "    bls .Lafw_sub_cnt\n"
    "    movs r1, #2\n"
    "    b .Lafw_sub_no\n"
    ".Lafw_sub_cnt:\n"
    "    ldr r2, [r1, #0x2c]\n"
    "    cbnz r2, .Lafw_sub_in\n"
    "    movs r1, #3\n"
    "    b .Lafw_sub_no\n"
    ".Lafw_sub_in:\n"
    "    mov r0, r4\n"
    "    add.w r1, r1, #0x38\n"
    "    bl afw_inside_roi\n"
    "    movs r1, #4\n"
    "    pop {r4, pc}\n"
    ".Lafw_sub_no:\n"
    "    movs r0, #0\n"
    "    pop {r4, pc}\n"

    /* AF 上下文启用门: 实时区域 GetInfoData(0x1400) + 实况 a4. */
    "afw_enabled:\n"
    "    push {lr}\n"
    "    movw r0, #0x1400\n"
    "    afw_call 0x10164bfb\n"          /* GetInfoData */
    AFW_PROBE_GID
    "    uxtb r0, r0\n"
    "    subs r0, #3\n"                /* 实时宽 S 或宽 L */
    "    cmp r0, #1\n"
    "    bhi .Lafw_disabled\n"
    "    ldr r0, =afw_a4\n"
    "    ldrb r0, [r0]\n"
    "    afw_require r0, .Lafw_disabled\n"
    "    movs r0, #1\n"
    "    pop {pc}\n"
    ".Lafw_disabled:\n"
    "    movs r0, #0\n"
    "    pop {pc}\n"

    /* r0 = L 框, r1 = 主体框 (有符号 XYXY): 中心在框内 = 1. */
    "afw_inside_roi:\n"
    "    push {r4, lr}\n"
    "    bl afw_validate_roi\n"
    "    cbz r0, .Lafw_outside\n"
    "    sub sp, #8\n"
    "    mov r4, r0\n"
    "    mov r0, r1\n"
    "    mov r1, sp\n"
    "    afw_call 0x10163f25\n"          /* box_center */
    "    mov r0, r4\n"
    "    mov r1, sp\n"
    "    afw_call 0x10164149\n"          /* point_in_box */
    "    add sp, #8\n"
    ".Lafw_outside:\n"
    "    pop {r4, pc}\n"

    "afw_validate_roi:\n"
    "    cbz r0, .Lafw_invalid\n"
    "    ldrsh.w r2, [r0]\n"
    "    ldrsh.w r3, [r0, #4]\n"
    "    cmp r2, r3\n"
    "    bge .Lafw_invalid\n"
    "    ldrsh.w r2, [r0, #2]\n"
    "    ldrsh.w r3, [r0, #6]\n"
    "    cmp r2, r3\n"
    "    bge .Lafw_invalid\n"
    "    bx lr\n"
    ".Lafw_invalid:\n"
    "    movs r0, #0\n"
    "    bx lr\n"

    /* 钉眼标志字 (包体 RAM, AF 任务单写者): 本帧模式字是我们
     * 写的 4 = 原模式字 (S=2/L=3), 0 = 没写. 每帧 engset 先清,
     * engmsg 只认它恢复. */
    ".p2align 2\n.global afw_nail_flag\n"
    ".hidden afw_nail_flag\nafw_nail_flag: .word 0\n"
#ifdef AF_WIDEL_PROBE
    /* 探针计数: r0 = 计数号; 块指针字 INIT 写 (包体 RAM 可写,
     * 写后 clean). 半按分桶读输入字 (固定地址只读). 每计数
     * 单站点写; clean 该行给 tick 核看. 碰 r0-r3 (调用方全保). */
    ".p2align 2\n.global afw_probe_ptr\n"
    ".hidden afw_probe_ptr\nafw_probe_ptr: .word 0\n"
    ".thumb_func\nafw_count:\n"
    "    ldr r1, afw_probe_ptr\n"
    "    cbz r1, .Lafw_count_done\n"
    "    ldr r2, =0xc1f90df8\n"
    "    ldr r2, [r2]\n"
    "    ldr r3, =0xa8000000\n"
    "    tst r2, r3\n"
    "    ite ne\n"
    "    movne r2, #4\n"
    "    moveq r2, #0\n"
    "    add r1, r1, r0, lsl #3\n"
    "    add r1, r1, r2\n"
    "    ldr r0, [r1]\n"
    "    adds r0, #1\n"
    "    str r0, [r1]\n"
    "    mcr p15, #0, r1, c7, c10, #1\n"
    "    dsb sy\n"
    ".Lafw_count_done:\n"
    "    bx lr\n"
    /* r0 = 当帧 L 框: 抄 8B + 序号到探针块 +0x80 (submit 单写者) */
    ".thumb_func\nafw_probe_roi:\n"
    "    ldr r1, afw_probe_ptr\n"
    "    cbz r1, .Lafw_roi_done\n"
    "    add.w r1, r1, #0x120\n"
    "    ldrd r2, r3, [r0]\n"
    "    strd r2, r3, [r1]\n"
    "    ldr r2, [r1, #8]\n"
    "    adds r2, #1\n"
    "    str r2, [r1, #8]\n"
    "    mcr p15, #0, r1, c7, c10, #1\n"
    "    dsb sy\n"
    ".Lafw_roi_done:\n"
    "    bx lr\n"
#endif
    ".ltorg\n");
#define AFW_DECL(n) extern char n[] __attribute__((visibility("hidden")))
AFW_DECL(afw_animal); AFW_DECL(afw_submit); AFW_DECL(afw_detwin);
AFW_DECL(afw_keep); AFW_DECL(afw_route); AFW_DECL(afw_select);
AFW_DECL(afw_preview); AFW_DECL(afw_frame); AFW_DECL(afw_publish);
AFW_DECL(afw_dispmode); AFW_DECL(afw_disppos); AFW_DECL(afw_outline);
AFW_DECL(afw_pdaf); AFW_DECL(afw_desc);
AFW_DECL(afw_engset); AFW_DECL(afw_engmsg);
extern volatile u32 afw_nail_flag __attribute__((visibility("hidden")));
#ifdef AF_WIDEL_PROBE
extern volatile u32 afw_probe_ptr __attribute__((visibility("hidden")));
#endif
#else
volatile u32 afw_nail_flag;
#ifdef AF_WIDEL_PROBE
volatile u32 afw_probe_ptr;
#endif
#endif /* __arm__ */

#ifdef AF_WIDEL_PROBE
/* 探针块 (malloc 一次不释放): 计数/ROI 在头两行 (钩写 tick
 * 读, 缓存行分开), tick 账其后, 日志整份累积不回卷. */
#define AFW_NCOUNT 34u
#define AFW_LOG_CAP (512u * 1024u)   /* v22 一行约 1.1KB, 够约 7 分钟 */
/* v22 钉眼探针快照 (只读; 钩写 tick 读, 与计数同在头区).
 * pd 槽: 0 宽L go 1 宽L 原厂 2 自动; setup 返回后抄, 故 go 槽
 * r5/r7 是改后值 (进门 3/0 由原厂 tbb 定死). de 槽: 0 宽L 1 自动,
 * 填充器返回后抄. 哨兵 -1 = 指针没过防御, 不崩不猜. */
typedef struct {
  u32 seq, r5, r6, r7, r9, gate, bypass, ctxb;  /* ctxb: 20/21/31/32 字节打包 */
  u32 gtrk, gcnt, gmode, gtype, gsub8;
  i16 ctr[4], box[4], roi[4];     /* 输出+0x9c 中心两点/全局主体框/L 框 */
} AfwPdSnap;
typedef struct { u32 seq, type, w4, w8, ctxb; } AfwDeSnap;  /* ctxb: 14c/14d/31/32 */
/* tick 引擎快照 (E 报告字段): 半按期间 20ms 刷, 每秒行优先用它 */
typedef struct {
  u32 area, fmode, mode, sub, eclass, esub8, gate, bypass, ring;
  i16 tgt[2], rpt[2], cache[2];   /* 引擎目标点/区域点/缓存钉点 */
  u32 gmode, gr7, gclass, dptr, darea, dclass, dw8, dr7;
  i16 dctr[4], dbox[4];           /* desc 窗口中心/区域框 */
  u32 early[4], gtrk, gcnt, dist, res, mq, subst, working;
  i16 gbox[4];
  u32 cells; i16 cent[2], cell0[4];
  u32 p154, p158;                 /* 参数+0x154/+0x158 (缓存钉点两条件) */
} AfwTick;
/* v23 钉眼钩内快照 (engmsg 当帧抄, 帧同步): 槽 0 钉眼半按
 * 1 钉眼脱手 2 自动区域对照 (模式 4 且非我们写的). */
typedef struct {
  u32 seq, mode, eclass, eval, eval4, p154, p158;
  i16 tgt[2], cache[2], sec[2];   /* 目标点/缓存钉点/工作+0x17e 次点 */
} AfwNailSnap;
#define AFW_NNAIL 16u             /* 计数名见 afw_second */
typedef struct {
  volatile u32 count[36][2];    /* +0, 汇编按号<<3+半按桶 */
  volatile i16 roi[4];          /* +0x120 */
  volatile u32 roi_seq, gid;    /* gid = GetInfoData 最近原始返回 */
  AfwPdSnap pd[3];
  AfwDeSnap de[2];
  volatile u32 nail_c[AFW_NNAIL][2];  /* AF 任务写, tick 读 (头区内) */
  AfwNailSnap nail[3];
  u32 nail_prev[AFW_NNAIL][2];
  u32 prev[36][2];
  u32 next_line, last_write, len, written, stopped, booted;
  u32 n_samp, n_st3, n_valid, n_half, n_in, n_out, n_torn, l_max;
  u32 slot_n[3];
  i16 snap[12];                 /* 三槽框原值 */
  u32 snap_st, snap_valid, snap_cnt, snap_w, snap_h;
  u32 l_cnt, l_id, l_type; i16 l_cx, l_cy;
  AfwTick half_snap; u32 half_valid;
  char line[2560];   /* 每秒行缓冲住探针块, 不压 tick 栈 */
  char log[AFW_LOG_CAP];
} AfwProbe;
_Static_assert(__builtin_offsetof(AfwProbe, roi) == 0x120, "roi off");
_Static_assert(__builtin_offsetof(AfwProbe, gid) == 0x12C, "gid off");
/* 指针防御: 只认 C 段 RAM 对齐指针, 其余 0 (读方记 -1) */
static u32 afw_ptr(u32 a)
{
  u32 v = AU_RD32(a);
  return v >= 0xC0000000u && v < 0xC4000000u && !(v & 3u) ? v : 0;
}
static u32 afw_bypass(void)     /* D: [[0xC1884918+0x34]+0x1A4], 1 = PDAF 整条旁路 */
{
  u32 v = afw_ptr(0xC1884918u + 0x34u);
  return v ? AU_RD32(v + 0x1A4u) : 0xFFFFFFFFu;
}
#ifdef __arm__
static void afw_clean(const void *a, u32 n)
{
  u32 x = (u32)(unsigned long)a & ~63u, e = (u32)(unsigned long)a + n;
  for (; x < e; x += 64)
    __asm__ volatile("mcr p15, #0, %0, c7, c10, #1\n" :: "r"(x) : "memory");
  __asm__ volatile("dsb sy\n" ::: "memory");
}
/* 钩内快照 (汇编直调): r = push 的 r4..r11; r4=ctx+0x20 r8=输出块.
 * 只在区域 4/6 抄, 其余区域零开销返回. */
__attribute__((used, visibility("hidden")))
void afw_probe_pd_snap(const u32 *r)
{
  AfwProbe *p = (AfwProbe *)(unsigned long)afw_probe_ptr;
  u32 c = r[0], area = AU_RD8(c);
  if (!p || (area != 4 && area != 6)) return;
  AfwPdSnap *t = &p->pd[area == 6 ? 2 : r[3] ? 0 : 1];
  t->r5 = r[1]; t->r6 = r[2]; t->r7 = r[3]; t->r9 = r[5];
  t->gate = AU_RD32(0xC1884EC8u); t->bypass = afw_bypass();
  t->ctxb = area | AU_RD8(c + 1) << 8 | AU_RD8(c + 0x11) << 16 |
            AU_RD8(c + 0x12) << 24;
  t->gtrk = AU_RD8(0xC235318Cu + 0x20) | AU_RD8(0xC235318Cu + 0x21) << 8;
  t->gcnt = AU_RD32(0xC235318Cu + 0x2C);
  t->gmode = AU_RD32(0xC21958B4u); t->gtype = AU_RD32(0xC21958D0u);
  t->gsub8 = AU_RD32(0xC21958D0u + 8);
  for (u32 i = 0; i < 4; i++) {
    t->ctr[i] = AU_RDI16(r[4] + 0x9C + i * 2);
    t->box[i] = AU_RDI16(0xC235318Cu + 0x38 + i * 2);
    t->roi[i] = AU_RDI16(c + 0xC4 + i * 2);
  }
  t->seq++;                     /* 最后发布 */
  afw_clean(t, sizeof *t);
}
__attribute__((used, visibility("hidden")))
void afw_probe_de_snap(u32 d, u32 outer)
{
  AfwProbe *p = (AfwProbe *)(unsigned long)afw_probe_ptr;
  u32 area = AU_RD8(d + 0x14D);
  if (!p || (area != 4 && area != 6)) return;
  AfwDeSnap *t = &p->de[area == 6];
  u32 c = afw_ptr(outer + 0x130u);
  t->type = AU_RD32(d + 0x178); t->w4 = AU_RD32(d + 0x17C);
  t->w8 = AU_RD32(d + 0x180);
  t->ctxb = AU_RD8(d + 0x14C) | area << 8 |
            (c ? AU_RD8(c + 0x31) << 16 | AU_RD8(c + 0x32) << 24
               : 0xFFFF0000u);
  t->seq++;
  afw_clean(t, sizeof *t);
}
#endif /* __arm__ */
#ifndef AFW_MALLOC
#define AFW_MALLOC(n) \
  ((u32 (*)(u32, u32))(unsigned long)0x10164A45u)((n), 0u)
#endif
#ifndef AFW_WRITE_LOG
static int afw_write_log(const char *buf, u32 n)
{
  static const char path[] = "A:\\Z6\\WIDEL.LOG";
  int fd = ((int (*)(const char *, u32, u32))(unsigned long)0x1027DB33u)
    (path, 0x302u, 0x20u);
  if (fd < 0) return 0;
  u32 out = 0;
  ((u32 (*)(int, const char *, u32, u32 *))(unsigned long)0x1027DBD9u)
    (fd, buf, n, &out);
  ((void (*)(int))(unsigned long)0x1027DB5Du)(fd);
  return out == n;
}
#define AFW_WRITE_LOG(b, n) afw_write_log((b), (n))
#endif
static AfwProbe *afw_probe(AfPkgState *s)
{ return (AfwProbe *)(unsigned long)s->pad_hdr[2]; }
static void afw_line(AfwProbe *p, const char *buf, u32 n)
{
  if (p->stopped) return;
  if (p->len + n + 20u > AFW_LOG_CAP) {
    const char *t = "LOG TRUNCATED\n";
    while (*t && p->len < AFW_LOG_CAP) p->log[p->len++] = *t++;
    p->stopped = 1;
    return;
  }
  for (u32 i = 0; i < n; i++) p->log[p->len + i] = buf[i];
  p->len += n;                  /* 整行写完才发布长度 */
}
#endif /* AF_WIDEL_PROBE */

/* 引擎钉眼逻辑 (适配器注释见 afw_engset). AF 任务上下文,
 * 固定地址, 每帧至多写模式字两次; desc 指针只认 8 槽环内,
 * 其余一律不写 (fail-closed 回原厂). 探针计数/快照只在
 * 测试版, 正式包零日志开销. */
#ifndef AFW_WR32
#define AFW_WR32(a, v) (*(volatile u32 *)(unsigned long)(a) = (v))
#endif
#ifdef AF_WIDEL_PROBE
static AfwProbe *afw_nail_probe(u32 *half)
{
  *half = !!(AU_RD32(AU_INPUT) & 0xA8000000u);
  return (AfwProbe *)(unsigned long)afw_probe_ptr;
}
#define AFW_NC(p, n, h) do { if (p) (p)->nail_c[n][h]++; } while (0)
static void afw_nail_clean(AfwProbe *p)
{
#ifdef __arm__
  if (p) afw_clean((void *)p->nail_c,
                   sizeof p->nail_c + sizeof p->nail);
#else
  (void)p;
#endif
}
#endif
__attribute__((used, visibility("hidden")))
void afw_nail_set(u32 ws)
{
  afw_nail_flag = 0;              /* 上帧中止路的残留到此为止 */
#ifdef AF_WIDEL_PROBE
  u32 h; AfwProbe *p = afw_nail_probe(&h);
  AFW_NC(p, 0, h);                /* eshit */
#endif
  u32 d = AU_RD32(0xC219527Cu);
  if (d < 0xC2152370u || d + 0x400u > 0xC2152370u + 8u * 0xC30u)
    goto out;
  { u32 area = AU_RD8(d + 0x14D);
    if (area - 3u > 1u) {         /* 只宽 S=3 / 宽 L=4 */
#ifdef AF_WIDEL_PROBE
      if (area == 6) AFW_NC(p, 9, h);   /* es6 */
#endif
      goto out;
    }
    /* 引擎模式字原厂 tbb (0x100e78dc): S=2 / L=3 / 自动=4.
     * 只认当帧区域对应的那个值, 对不上不写 (fail-closed). */
    u32 want = area - 1u, mode = AU_RD32(ws + 0x10),
        cls = AU_RD32(d + 0x178);
#ifdef AF_WIDEL_PROBE
    AFW_NC(p, 1, h);
    AFW_NC(p, mode == want ? 3 : 4, h);
    AFW_NC(p, cls <= 2 ? 5 + cls : 8, h);
#endif
    if (mode == want && cls - 1u <= 1u) {
      AFW_WR32(ws + 0x10, 4);
      afw_nail_flag = want;       /* 标志即原模式字, 恢复照写回 */
#ifdef AF_WIDEL_PROBE
      AFW_NC(p, 2, h);            /* esgo: 真写 4 */
#endif
    }
  }
out:
#ifdef AF_WIDEL_PROBE
  afw_nail_clean(p);
#endif
  ;
}
__attribute__((used, visibility("hidden")))
void afw_nail_restore(u32 ws)
{
  u32 mode = AU_RD32(ws + 0x10);
#ifdef AF_WIDEL_PROBE
  u32 h; AfwProbe *p = afw_nail_probe(&h);
  AFW_NC(p, 10, h);               /* emhit */
  if (p && (afw_nail_flag || mode == 4)) {
    u32 wk = ws + 0xD314u;        /* 引擎工作块 */
    i16 tx = AU_RDI16(wk + 0xC8), ty = AU_RDI16(wk + 0xCA);
    if (afw_nail_flag) {
      AFW_NC(p, 11, h);
      AFW_NC(p, mode == 4 ? 12 : 13, h);
      AFW_NC(p, tx == 32767 && ty == 32767 ? 14 : 15, h);
    }
    AfwNailSnap *t = &p->nail[afw_nail_flag ? (h ? 0 : 1) : 2];
    t->mode = mode; t->eclass = AU_RD32(ws + 0x80);
    t->eval = AU_RD32(wk + 0x3C); t->eval4 = AU_RD32(wk + 0x40);
    t->p154 = AU_RD32(ws + 0x158); t->p158 = AU_RD32(ws + 0x15C);
    t->tgt[0] = tx; t->tgt[1] = ty;
    for (u32 i = 0; i < 2; i++) {
      t->cache[i] = AU_RDI16(0xC1884EC2u + i * 2);
      t->sec[i] = AU_RDI16(wk + 0x17E + i * 2);
    }
    t->seq++;                     /* 最后发布 */
  }
  afw_nail_clean(p);
#else
  (void)mode;
#endif
  if (afw_nail_flag) {
    AFW_WR32(ws + 0x10, afw_nail_flag);  /* S 回 2 / L 回 3: 消息 area 原样 */
    afw_nail_flag = 0;
  }
}

static void afw_set_on(AfPkgState *s, u32 on)
{
  if (s->pad_hdr[0] == on && s->pad_hdr[1] == 0) return;
  s->pad_hdr[1] = AF_WIDE_SET(afw_table(s), on);
  if (s->pad_hdr[1] == 0) s->pad_hdr[0] = on;
}

static void af_wide_init(AfPkgState *s, u32 switches)
{
  u32 *t = afw_table(s);
#ifdef __arm__
  /* 宿主表序 (wide_af_host.TABLE_OFF): animal submit detwin
   * keep route select preview frame publish dispmode disppos
   * outline. 两处同改. */
  t[0] = (u32)(unsigned long)afw_animal | 1u;
  t[1] = (u32)(unsigned long)afw_submit | 1u;
  t[2] = (u32)(unsigned long)afw_detwin | 1u;
  t[3] = (u32)(unsigned long)afw_keep | 1u;
  t[4] = (u32)(unsigned long)afw_route | 1u;
  t[5] = (u32)(unsigned long)afw_select | 1u;
  t[6] = (u32)(unsigned long)afw_preview | 1u;
  t[7] = (u32)(unsigned long)afw_frame | 1u;
  t[8] = (u32)(unsigned long)afw_publish | 1u;
  t[9] = (u32)(unsigned long)afw_dispmode | 1u;
  t[10] = (u32)(unsigned long)afw_disppos | 1u;
  t[11] = (u32)(unsigned long)afw_outline | 1u;
  t[12] = (u32)(unsigned long)afw_pdaf | 1u;
  t[13] = (u32)(unsigned long)afw_desc | 1u;
  t[14] = (u32)(unsigned long)afw_engset | 1u;
  t[15] = (u32)(unsigned long)afw_engmsg | 1u;
#else
  for (u32 i = 0; i < AFW_TABLE_N; i++) t[i] = 0x1001u + 16u * i;
#endif
  s->pad_hdr[0] = 0; s->pad_hdr[1] = 9; s->pad_hdr[2] = 0;
#ifdef AF_WIDEL_PROBE
  u32 raw = AFW_MALLOC(sizeof(AfwProbe) + 64u);
  u32 blk = raw ? (raw + 63u) & ~63u : 0;   /* 缓存行对齐 */
  if (blk) {
    u8 *p = (u8 *)(unsigned long)blk;
    for (u32 i = 0; i < sizeof(AfwProbe); i++) p[i] = 0;
    s->pad_hdr[2] = blk;
    afw_probe_ptr = blk;
#ifdef __arm__
    __asm__ volatile("mcr p15, #0, %0, c7, c10, #1\n dsb sy\n"
                     :: "r"(&afw_probe_ptr) : "memory");
#endif
  }
#endif
  afw_set_on(s, !!(switches & AF_SW_WIDEL));
}

#ifdef AF_WIDEL_PROBE
/* E 引擎字段 + D 旁路/早退 + 合焦结果, 一次全抄 (只读).
 * desc 指针只认 8 槽环内; 其余 d* = -1. 坐标系不假设:
 * 自动区域行就是宽 L 行的基准. */
static void afw_snap_tick(AfwTick *t)
{
  t->area = AU_RD8(AU_MSG + 0x44); t->fmode = AU_RD8(AU_MSG + 0x45);
  t->mode = AU_RD32(0xC21838D0u); t->sub = AU_RD32(0xC21838CCu);
  t->eclass = AU_RD32(0xC2183940u); t->esub8 = AU_RD32(0xC2183940u + 8);
  t->gate = AU_RD32(0xC1884EC8u); t->bypass = afw_bypass();
  t->ring = AU_RD16(0xC1882D08u + 0x10) | AU_RD16(0xC1882D08u + 0xE) << 16 |
            (u32)AU_RD16(0xC1882D08u + 0x12) << 24;
  for (u32 i = 0; i < 2; i++) {
    t->tgt[i] = AU_RDI16(0xC2190C9Cu + i * 2);
    t->rpt[i] = AU_RDI16(0xC2183A38u + i * 2);
    t->cache[i] = AU_RDI16(0xC1884EC2u + i * 2);
  }
  t->gmode = AU_RD32(0xC21958B4u); t->gr7 = AU_RD32(0xC21958B8u);
  t->gclass = AU_RD32(0xC21958D0u);
  u32 d = AU_RD32(0xC219527Cu);
  t->dptr = d;
  t->darea = t->dclass = t->dw8 = t->dr7 = 0xFFFFFFFFu;
  for (u32 i = 0; i < 4; i++) t->dctr[i] = t->dbox[i] = -1;
  if (d >= 0xC2152370u && d + 0x400u <= 0xC2152370u + 8u * 0xC30u) {
    t->darea = AU_RD8(d + 0x14D); t->dclass = AU_RD32(d + 0x178);
    t->dw8 = AU_RD32(d + 0x180); t->dr7 = AU_RD32(d + 20 + 0xA8);
    for (u32 i = 0; i < 4; i++) {
      t->dctr[i] = AU_RDI16(d + 20 + 0x9C + i * 2);
      t->dbox[i] = AU_RDI16(d + 0x152 + i * 2);
    }
  }
  t->early[0] = AU_RD32(0xC235318Cu); t->early[1] = AU_RD32(0xC235318Cu + 4);
  t->early[2] = AU_RD32(AU_S + 0x14); t->early[3] = AU_RD32(AU_S + 0x18);
  t->gtrk = AU_RD8(0xC235318Cu + 0x20) | AU_RD8(0xC235318Cu + 0x21) << 8;
  t->gcnt = AU_RD32(0xC235318Cu + 0x2C);
  for (u32 i = 0; i < 4; i++) t->gbox[i] = AU_RDI16(0xC235318Cu + 0x38 + i * 2);
  t->dist = AU_RD32(AU_DIST);
  t->res = AU_RD8(AU_MSG + 0x4C); t->mq = AU_RD8(AU_MSG + 0x4D);
  t->subst = AU_RD8(AU_MSG + 0x56); t->working = AU_RD32(AU_MSG + 0x7C);
  t->p154 = AU_RD32(0xC2183A18u); t->p158 = AU_RD32(0xC2183A1Cu);
  t->cells = AU_RD16(0xC235345Cu);
  t->cent[0] = t->cent[1] = -1;
  for (u32 i = 0; i < 4; i++) t->cell0[i] = AU_RDI16(0xC2353506u + i * 2);
  if (t->cells >= 1 && t->cells <= 16) {
    int sx = 0, sy = 0, ok = 1;
    for (u32 i = 0; i < t->cells; i++) {
      i16 x0 = AU_RDI16(0xC2353506u + i * 8), y0 = AU_RDI16(0xC2353506u + i * 8 + 2);
      i16 x1 = AU_RDI16(0xC2353506u + i * 8 + 4), y1 = AU_RDI16(0xC2353506u + i * 8 + 6);
      if (x1 <= x0 || y1 <= y0) { ok = 0; break; }
      sx += ((int)x0 + x1) / 2; sy += ((int)y0 + y1) / 2;
    }
    if (ok && AU_RD16(0xC235345Cu) == t->cells) {
      t->cent[0] = (i16)(sx / (int)t->cells);
      t->cent[1] = (i16)(sy / (int)t->cells);
    }
  }
}
static void afw_sample(AfwProbe *p)
{
  u32 st = AU_RD8(AU_S + 0x10);
  i16 box[12];
  for (u32 i = 0; i < 12; i++) box[i] = AU_RDI16(AU_S + 0x4C + i * 2);
  if (AU_RD8(AU_S + 0x10) != st) { p->n_torn++; return; }  /* 撕裂弃样 */
  p->n_samp++;
  if (AU_RD32(AU_INPUT) & 0xA8000000u) {
    p->n_half++;
    afw_snap_tick(&p->half_snap); p->half_valid = 1;
  }
  if (st == 3) p->n_st3++;
  u32 valid = AU_RD32(AU_S + 0x38);
  if (valid) p->n_valid++;
  u32 ln = AU_RD32(AU_L + 0x38);
  if (ln > p->l_max) p->l_max = ln;
  for (u32 i = 0; i < 3; i++) {
    i16 *b = box + i * 4;
    if (b[2] <= b[0] || b[3] <= b[1]) continue;
    p->slot_n[i]++;
    if (p->roi_seq) {
      int cx = ((int)b[0] + b[2]) / 2, cy = ((int)b[1] + b[3]) / 2;
      if (cx >= p->roi[0] && cx <= p->roi[2] &&
          cy >= p->roi[1] && cy <= p->roi[3]) p->n_in++;
      else p->n_out++;
    }
  }
  if (st == 3 || !p->snap_st) {
    for (u32 i = 0; i < 12; i++) p->snap[i] = box[i];
    p->snap_st = st; p->snap_valid = valid;
    p->snap_cnt = AU_RD32(AU_S + 0x40);
    p->snap_w = AU_RD16(AU_S + 0x48); p->snap_h = AU_RD16(AU_S + 0x4A);
    p->l_cnt = ln;
    p->l_id = AU_RD32(AU_L + 0x3C); p->l_type = AU_RD8(AU_L + 0x40);
    p->l_cx = AU_RDI16(AU_L + 0x42); p->l_cy = AU_RDI16(AU_L + 0x44);
  }
}
static char *afw_box(char *q, const i16 *b)
{
  for (u32 i = 0; i < 4; i++) {
    if (i) *q++ = ',';
    q = af_puti(q, b[i]);
  }
  return q;
}
static char *afw_kvi(char *q, const char *k, u32 v)
{ return af_puti(af_puts(q, k), (int)v); }
static char *afw_csv(char *q, u32 v) { *q++ = ','; return af_putu(q, v); }
static char *afw_csvi(char *q, int v) { *q++ = ','; return af_puti(q, v); }
static char *afw_bytes(char *q, u32 v)   /* 打包四字节 */
{
  q = af_putu(q, v & 255);
  for (u32 i = 1; i < 4; i++) q = afw_csv(q, v >> i * 8 & 255);
  return q;
}
static char *afw_pd_line(char *q, const char *k, const AfwPdSnap *t)
{
  q = af_kv(q, k, t->seq);
  if (!t->seq) return q;
  q = afw_csv(q, t->r5); q = afw_csv(q, t->r6);
  q = afw_csv(q, t->r7); q = afw_csv(q, t->r9);
  q = af_puts(q, " gate="); q = af_putu(q, t->gate);
  q = afw_kvi(q, " byp=", t->bypass);
  q = af_puts(q, " ctxb="); q = afw_bytes(q, t->ctxb);
  q = af_kv(q, " g=", t->gtrk & 255); q = afw_csv(q, t->gtrk >> 8);
  q = afw_csv(q, t->gcnt); q = afw_csv(q, t->gmode);
  q = afw_csv(q, t->gtype); q = afw_csv(q, t->gsub8);
  q = af_puts(q, " ctr="); q = afw_box(q, t->ctr);
  q = af_puts(q, " box="); q = afw_box(q, t->box);
  q = af_puts(q, " l="); return afw_box(q, t->roi);
}
static void afw_second(AfPkgState *s, AfwProbe *p, u32 now, u32 on)
{
  char *buf = p->line, *q = buf;
  static const char names[AFW_NCOUNT][11] = {
    " ani=", " sub=", " roi=", " det=", " keep=", " route=",
    " acc=", " fb=", " pub=", " disp=", " outl=",
    " pdhit=", " pd4=", " pd4r7=", " pd4r90=", " pdgate0=",
    " pddis=", " pdtrk=", " pdst=", " pdcnt=", " pdout=",
    " pdgo=", " pd6=", " dehit=", " de4=", " de6=", " dedis=",
    " dectx=", " detrk=", " dest=", " decnt=", " deout=",
    " dego=", " declear=" };
#ifdef __arm__
  for (u32 a = 0; a < __builtin_offsetof(AfwProbe, prev); a += 64)   /* 计数/ROI 行: 读前失效 */
    __asm__ volatile("mcr p15, #0, %0, c7, c6, #1\n"
                     :: "r"((u8 *)p + a) : "memory");
  __asm__ volatile("dsb sy\n" ::: "memory");
#endif
  q = af_kv(q, "t=", now);
  q = af_kv(q, " on=", on);
  q = af_kv(q, " ctx=", AU_RD8(AU_CTX));
  q = af_kv(q, " area=", AU_RD8(AU_MSG + 0x44));
  q = af_kv(q, " fmode=", AU_RD8(AU_MSG + 0x45));
  q = af_kv(q, " a4=", AU_RD8(AU_DETECT));
  q = af_kv(q, " half=", p->n_half);
  *q++ = '/'; q = af_putu(q, p->n_samp);
  for (u32 i = 0; i < AFW_NCOUNT; i++) {
    q = af_puts(q, names[i]);
    for (u32 b = 0; b < 2; b++) {
      u32 v = p->count[i][b];
      if (b) *q++ = ',';
      q = af_putu(q, v - p->prev[i][b]);   /* 本秒增量, 脱手,半按 */
      p->prev[i][b] = v;
    }
  }
  { static const char nn[AFW_NNAIL][10] = {
      " eshit=", " esL=", " esgo=", " esm3=", " esmX=",
      " esc0=", " esc1=", " esc2=", " escX=", " es6=",
      " emhit=", " emflag=", " emm4=", " emmX=", " emsent=",
      " emreal=" };
    for (u32 i = 0; i < AFW_NNAIL; i++) {
      q = af_puts(q, nn[i]);
      for (u32 b = 0; b < 2; b++) {
        u32 v = p->nail_c[i][b];
        if (b) *q++ = ',';
        q = af_putu(q, v - p->nail_prev[i][b]);
        p->nail_prev[i][b] = v;
      }
    } }
  q = af_kv(q, " st3=", p->n_st3);
  q = af_kv(q, " valid=", p->n_valid);
  q = af_kv(q, " Lmax=", p->l_max);
  q = af_kv(q, " in=", p->n_in);
  q = af_kv(q, " out=", p->n_out);
  q = af_kv(q, " torn=", p->n_torn);
  q = af_kv(q, " slots=", p->slot_n[0]);
  *q++ = ','; q = af_putu(q, p->slot_n[1]);
  *q++ = ','; q = af_putu(q, p->slot_n[2]);
  q = af_puts(q, " roi=");
  { i16 r[4]; for (u32 i = 0; i < 4; i++) r[i] = p->roi[i];
    q = afw_box(q, r); }
  *q++ = '#'; q = af_putu(q, p->roi_seq);
  q = af_kv(q, " S=", p->snap_st);
  *q++ = ','; q = af_putu(q, p->snap_valid);
  *q++ = ','; q = af_putu(q, p->snap_cnt);
  *q++ = ','; q = af_putu(q, p->snap_w);
  *q++ = ','; q = af_putu(q, p->snap_h);
  for (u32 i = 0; i < 3; i++) {
    q = af_puts(q, i == 0 ? " b0=" : i == 1 ? " b1=" : " b2=");
    q = afw_box(q, p->snap + i * 4);
  }
  q = af_kv(q, " Ln=", p->l_cnt);
  q = af_kv(q, " L0=", p->l_id);
  *q++ = ','; q = af_putu(q, p->l_type);
  *q++ = ','; q = af_puti(q, p->l_cx);
  *q++ = ','; q = af_puti(q, p->l_cy);
  q = af_kv(q, " reg=", s->pad_hdr[1]);
  /* v22: 钩快照 (宽L go 优先, 没 go 给原厂槽) + 引擎快照
   * (本秒有半按用最后一次半按采样, src=1; 否则现采 src=0) */
  q = afw_kvi(q, " gid=", p->gid);
  q = afw_pd_line(q, p->pd[0].seq ? " pd4g=" : " pd4s=",
                  p->pd[0].seq ? &p->pd[0] : &p->pd[1]);
  q = afw_pd_line(q, " pd6s=", &p->pd[2]);
  for (u32 i = 0; i < 2; i++) {
    const AfwDeSnap *t = &p->de[i];
    q = af_kv(q, i ? " de6s=" : " de4s=", t->seq);
    if (!t->seq) continue;
    q = afw_csv(q, t->type); q = afw_csv(q, t->w4);
    q = afw_csv(q, t->w8); *q++ = ','; q = afw_bytes(q, t->ctxb);
  }
  { const AfwTick *t = &p->half_snap;
    if (!p->half_valid) afw_snap_tick(&p->half_snap);
    q = af_kv(q, " src=", p->half_valid);
    q = af_kv(q, " sa=", t->area); q = afw_csv(q, t->fmode);
    q = af_kv(q, " mode=", t->mode); q = afw_csv(q, t->sub);
    q = af_puts(q, " tgt="); q = af_puti(q, t->tgt[0]); q = afw_csvi(q, t->tgt[1]);
    q = af_puts(q, " rpt="); q = af_puti(q, t->rpt[0]);
    q = afw_csvi(q, t->rpt[1]);
    q = af_puts(q, " cache="); q = af_puti(q, t->cache[0]);
    q = afw_csvi(q, t->cache[1]);
    q = af_kv(q, " eclass=", t->eclass); q = afw_csv(q, t->esub8);
    q = af_kv(q, " egate=", t->gate); q = afw_kvi(q, " byp=", t->bypass);
    q = af_kv(q, " ring=", t->ring & 0xFFFFu);
    q = afw_csv(q, t->ring >> 16 & 255); q = afw_csv(q, t->ring >> 24);
    q = af_kv(q, " gmode=", t->gmode); q = afw_csv(q, t->gr7);
    q = afw_csv(q, t->gclass);
    q = af_kv(q, " dptr=", t->dptr); q = afw_kvi(q, " darea=", t->darea);
    q = afw_csvi(q, (int)t->dclass); q = afw_csvi(q, (int)t->dw8);
    q = afw_csvi(q, (int)t->dr7);
    q = af_puts(q, " dctr="); q = afw_box(q, t->dctr);
    q = af_puts(q, " dbox="); q = afw_box(q, t->dbox);
    q = af_kv(q, " early=", t->early[0]);
    for (u32 i = 1; i < 4; i++) q = afw_csv(q, t->early[i]);
    q = af_kv(q, " gsub=", t->gtrk & 255); q = afw_csv(q, t->gtrk >> 8);
    q = afw_csv(q, t->gcnt);
    q = af_puts(q, " gbox="); q = afw_box(q, t->gbox);
    q = af_kv(q, " dist=", t->dist);
    q = af_kv(q, " res=", t->res); q = afw_csv(q, t->mq);
    q = afw_csv(q, t->subst); q = afw_csv(q, t->working);
    q = af_kv(q, " cells=", t->cells);
    q = af_puts(q, " cent="); q = af_puti(q, t->cent[0]);
    q = afw_csvi(q, t->cent[1]);
    q = af_puts(q, " cell0="); q = afw_box(q, t->cell0);
    q = af_kv(q, " p154=", t->p154); q = afw_csv(q, t->p158);
  }
  /* v23 钩内当帧快照: enh 钉眼半按 enf 钉眼脱手 en6 自动对照;
   * =seq,恢复前模式,引擎类,评估+0x3c,+0x40,p154,p158
   * etgt/ecache/esec 同槽. tick mode= 多半仍 3 (4 只活在
   * AF 任务引擎窗口内), 判读看这里不看 tick mode. */
  for (u32 i = 0; i < 3; i++) {
    const AfwNailSnap *t = &p->nail[i];
    q = af_kv(q, i == 0 ? " enh=" : i == 1 ? " enf=" : " en6=",
              t->seq);
    if (!t->seq) continue;
    q = afw_csv(q, t->mode); q = afw_csv(q, t->eclass);
    q = afw_csv(q, t->eval); q = afw_csv(q, t->eval4);
    q = afw_csv(q, t->p154); q = afw_csv(q, t->p158);
    q = af_puts(q, " etgt="); q = af_puti(q, t->tgt[0]);
    q = afw_csvi(q, t->tgt[1]);
    q = af_puts(q, " ecache="); q = af_puti(q, t->cache[0]);
    q = afw_csvi(q, t->cache[1]);
    q = af_puts(q, " esec="); q = af_puti(q, t->sec[0]);
    q = afw_csvi(q, t->sec[1]);
  }
  *q++ = '\n';
  afw_line(p, buf, (u32)(q - buf));
  p->n_samp = p->n_st3 = p->n_valid = p->n_half = 0;
  p->n_in = p->n_out = p->n_torn = p->l_max = 0;
  p->slot_n[0] = p->slot_n[1] = p->slot_n[2] = 0;
  p->snap_st = 0; p->half_valid = 0;
}
#endif

/* 配置原值单独调 (不进 eff/prev, 见文件头). 正式包: 开着
 * 500ms 只发布开关, 关着 0. 探针版开着照片+宽 L 20ms 采样. */
static u32 af_wide_tick(AfPkgState *s, u32 now, u32 switches)
{
  u32 on = !!(switches & AF_SW_WIDEL);
  afw_set_on(s, on);
#ifdef AF_WIDEL_PROBE
  AfwProbe *p = afw_probe(s);
  if (!p) return on ? 500 : 0;
  if (!p->booted) {
    char buf[160], *q = buf;
    p->booted = 1; p->next_line = now + 1000u;
    q = af_kv(q, "BOOT probe=1 t=", now);
    q = af_kv(q, " reg=", s->pad_hdr[1]);
    q = af_kv(q, " on=", on);
    q = af_kv(q, " ctx=", AU_RD8(AU_CTX));
    q = af_kv(q, " area=", AU_RD8(AU_MSG + 0x44));
    q = af_kv(q, " a4=", AU_RD8(AU_DETECT));
    q = af_puts(q, " probe=v23-engine-nail counts=(free,half)/s"
                   " src=1 half-snap\n");
    afw_line(p, buf, (u32)(q - buf));
  }
  if (!on && s->au.phase == AU_PH_IDLE) {
    /* 侦测关着但自动拍摄上膛时照记 (v18: 纯运动宽 L 的 ta=
     * 要看得见; 落盘仍等解除后 worker 安全时机) */
    if (p->len != p->written) return AF_WAKE_WORKER | 100;
    return 0;
  }
  u32 ar = AU_RD8(AU_MSG + 0x44);
  int live = AU_RD8(AU_CTX) == 0 && (ar == 4 || ar == 6);  /* v22: 自动区域同字段对照 */
  if (live) afw_sample(p);
  u32 wake = 0;
  if ((i32)(now - p->next_line) >= 0) {
    p->next_line = now + 1000u;
    afw_second(s, p, now, on);
    wake = AF_WAKE_WORKER;
  }
  return wake | (live ? 20u : 100u);
#else
  (void)now;
  return on ? 500 : 0;
#endif
}

/* worker (au 之后): 探针落盘, 安全时机才写, 最多 2 秒一次
 * (关开关后 len!=written 的 tick 会再叫醒, 安全即写). */
static void af_wide_worker(AfPkgState *s, u32 now)
{
#ifdef AF_WIDEL_PROBE
  AfwProbe *p = afw_probe(s);
  if (!p || p->len == p->written) return;
  if (s->au.phase != AU_PH_IDLE) return;
  if (AU_RD32(AU_INPUT) & (AU_IN_HALF | AU_IN_FULL)) return;   /* 半/全按不写卡 */
  if (AU_RD8(AU_CAPST + 1) || AU_RD8(AU_CAPST + 8) ||
      AU_RD8(AU_CAPST + 0xE)) return;
  if (p->last_write && (i32)(now - p->last_write) < 2000 &&
      s->pad_hdr[0]) return;
  u32 n = p->len;
  if (AFW_WRITE_LOG(p->log, n)) p->written = n;
  p->last_write = now;
#else
  (void)s; (void)now;
#endif
}
