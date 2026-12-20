/* 宽区域 AF (L) 侦测 (2026-12-20): 原厂主体侦测引擎每帧都在
 * 跑, 结果被区域门扔掉; 本模块把宽 L 接进原厂自己的 CV 提交/
 * 状态机/选点/发布/显示, 不自做识别. 机制与已验证参数来自
 * WonderLantern wonder-lantern-z7 的 wide_area_af_z7.S
 * (MIT, Copyright (c) 2026 WonderLantern), 地址/别名/门控按
 * Z6 C 3.80 实测重定, 走本项目自己的固件宿主
 * (loader/src/wide_af_host.py: 十二处接触点 + 分派核 + setter,
 * 逻辑全在本包), 不移植 WonderLantern 核心.
 *
 * 口径 (用户拍板): 开关「宽区域AF(L)侦测」默认 OFF 记卡
 * (AF.CFG byte15), 跟随原厂 a4 四档 (关/仅人脸/人脸人眼/动物,
 * 本包不自设档位不翻译), 一期只照片 (宿主核判照片/视频字节,
 * 视频窗尺寸点根本没钩, 视频完全原厂), 只认宽 L (区域 4),
 * 宽 S 不碰. 探针真机已答脱手检测/三槽/框外主体在槽
 * (2026-12-20), 自动拍摄主体已放宽到宽 L (af_auto.c.inc:
 * L 框即触发区、先过滤槽再选最大、引擎新鲜度门).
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
 * tick 每秒汇总一行进 malloc 的 RAM 日志 (128KiB 封顶截断
 * 停记), worker 安全时机 (自动拍摄空闲/无半全按/拍摄空闲
 * 字节干净) 整份重写 Z6\WIDEL.LOG. 正式包无此路径字符串、
 * 钩内零计数开销. 计数在 CV 核写、tick 核读: 钩内 clean
 * 该行, tick 读前 invalidate, 不逐帧做别的维护. */

#define AFW_TABLE_N 12u
/* 控制账住 AfPkgState.pad_hdr (12B): [0] 已发布开关
 * [1] 注册 rc (0 成 / 3 无块 / 9 未试) [2] 探针块 (正式恒 0);
 * 处理表 12 字住 pad_au[48] 整块. 状态一字不涨. */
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
#else
#define AFW_COUNT(n) ""
#define AFW_PROBE_ROI ""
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
    "    cmp r0, #4\n"
    "    bne .Lafw_submit\n"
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
    "    cmp r0, #4\n"
    "    bne .Lafw_animal_original\n"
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
    "    cmp r5, #4\n"
    "    bne .Lafw_reset_subject\n"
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
    "    cmp r0, #4\n"
    "    bne .Lafw_route_background\n"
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
    "    cmp r0, #4\n"
    "    bne .Lafw_publish_area\n"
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
    "    cmp r3, #4\n"
    "    bne .Lafw_disp_stock_pos\n"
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
    "    cmp r2, #4\n"
    "    bne .Lafw_outline_skip\n"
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
    "    movs r0, #4\n"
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
    "    cmp r2, #4\n"
    "    bne .Lafw_display_no\n"
    "    ldr r2, =afw_af_msg\n"
    "    ldrb r2, [r2, #0x44]\n"
    "    cmp r2, #4\n"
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

    /* AF 上下文启用门: 实时区域 GetInfoData(0x1400) + 实况 a4. */
    "afw_enabled:\n"
    "    push {lr}\n"
    "    movw r0, #0x1400\n"
    "    afw_call 0x10164bfb\n"          /* GetInfoData */
    "    uxtb r0, r0\n"
    "    cmp r0, #4\n"
    "    bne .Lafw_disabled\n"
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
    "    adds r1, #0x80\n"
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
#ifdef AF_WIDEL_PROBE
extern volatile u32 afw_probe_ptr __attribute__((visibility("hidden")));
#endif
#endif /* __arm__ */

#ifdef AF_WIDEL_PROBE
/* 探针块 (malloc 一次不释放): 计数/ROI 在头两行 (钩写 tick
 * 读, 缓存行分开), tick 账其后, 日志整份累积不回卷. */
#define AFW_NCOUNT 11u
#define AFW_LOG_CAP (128u * 1024u)
typedef struct {
  volatile u32 count[16][2];    /* +0, 汇编按号<<3+半按桶 */
  volatile i16 roi[4];          /* +0x80 */
  volatile u32 roi_seq;
  u32 pad0[13];
  u32 prev[16][2];
  u32 next_line, last_write, len, written, stopped, booted;
  u32 n_samp, n_st3, n_valid, n_half, n_in, n_out, n_torn, l_max;
  u32 slot_n[3];
  i16 snap[12];                 /* 三槽框原值 */
  u32 snap_st, snap_valid, snap_cnt, snap_w, snap_h;
  u32 l_cnt, l_id, l_type; i16 l_cx, l_cy;
  char log[AFW_LOG_CAP];
} AfwProbe;
_Static_assert(__builtin_offsetof(AfwProbe, roi) == 0x80, "roi off");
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
#ifdef __arm__
    afw_probe_ptr = blk;
    __asm__ volatile("mcr p15, #0, %0, c7, c10, #1\n dsb sy\n"
                     :: "r"(&afw_probe_ptr) : "memory");
#endif
  }
#endif
  afw_set_on(s, !!(switches & AF_SW_WIDEL));
}

#ifdef AF_WIDEL_PROBE
static void afw_sample(AfwProbe *p)
{
  u32 st = AU_RD8(AU_S + 0x10);
  i16 box[12];
  for (u32 i = 0; i < 12; i++) box[i] = AU_RDI16(AU_S + 0x4C + i * 2);
  if (AU_RD8(AU_S + 0x10) != st) { p->n_torn++; return; }  /* 撕裂弃样 */
  p->n_samp++;
  if (AU_RD32(AU_INPUT) & 0xA8000000u) p->n_half++;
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
static void afw_second(AfPkgState *s, AfwProbe *p, u32 now, u32 on)
{
  char buf[640], *q = buf;
  static const char names[AFW_NCOUNT][8] = {
    " ani=", " sub=", " roi=", " det=", " keep=", " route=",
    " acc=", " fb=", " pub=", " disp=", " outl=" };
#ifdef __arm__
  for (u32 a = 0; a < 0xC0; a += 64)   /* 计数/ROI 行: 读前失效 */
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
  /* v18 自动拍摄目标区快照: ta=宽L,有效,x1,y1,x2,y2 (384x256
   * 系), tabad=宽 L 下 L 框读不到的 tick 数 (无效时不触发) */
  q = af_kv(q, " ta=", s->au.tarea_wide);
  *q++ = ','; q = af_putu(q, s->au.tarea_valid);
  for (u32 i = 0; i < 4; i++) { *q++ = ','; q = af_puti(q, s->au.tarea_box[i]); }
  q = af_kv(q, " tabad=", s->au.dg_roi_bad);
  q = af_kv(q, " auph=", s->au.phase);
  q = af_kv(q, " eng=", AU_RD32(AU_S + 0x3C));
  q = af_kv(q, " aug=", s->au.dg_gate[0]);
  for (u32 i = 1; i < 4; i++) { *q++ = ','; q = af_putu(q, s->au.dg_gate[i]); }
  q = af_kv(q, " aucond=", s->au.dg_cond);
  q = af_kv(q, " autot=", s->au.total);
  *q++ = '\n';
  afw_line(p, buf, (u32)(q - buf));
  p->n_samp = p->n_st3 = p->n_valid = p->n_half = 0;
  p->n_in = p->n_out = p->n_torn = p->l_max = 0;
  p->slot_n[0] = p->slot_n[1] = p->slot_n[2] = 0;
  p->snap_st = 0;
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
    q = af_puts(q, " counts=ani sub roi det keep route acc fb"
                   " pub disp outl (free,half)\n");
    afw_line(p, buf, (u32)(q - buf));
  }
  if (!on && s->au.phase == AU_PH_IDLE) {
    /* 侦测关着但自动拍摄上膛时照记 (v18: 纯运动宽 L 的 ta=
     * 要看得见; 落盘仍等解除后 worker 安全时机) */
    if (p->len != p->written) return AF_WAKE_WORKER | 100;
    return 0;
  }
  int live = AU_RD8(AU_CTX) == 0 && AU_RD8(AU_MSG + 0x44) == 4;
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

/* worker (au 之后): 探针落盘, 安全时机才写, 最多 5 秒一次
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
  if (p->last_write && (i32)(now - p->last_write) < 5000 &&
      s->pad_hdr[0]) return;
  u32 n = p->len;
  if (AFW_WRITE_LOG(p->log, n)) p->written = n;
  p->last_write = now;
#else
  (void)s; (void)now;
#endif
}
