#!/usr/bin/env python3
"""REMOTE.PATCH v11 (2026-12-19, 未真机; 机上仍 v9): 卡上日志
整个摘掉 (用户拍板, 与 AF/PIXEL 同口径; 语义/叫醒改法/实价见
remote_features.c 头注 v11 段). 胶水侧拆掉: 日志路径与字符串、
16 槽日志环与 rm_enqueue、蓝牙快照 rm_bt_poll (B 行)、合并落盘
与格式化全家、rm_enqueue_c/rm_flush_c、包装器/定时器的诊断
计数与开机/包装/其他回调行 (last_cell 只为去重日志, 一并走;
回调处理只剩「恰是原厂回调才包装」)、worker 的落盘段 (worker
只剩排空 pending 位 + C 的广播/拍摄). 包装器仍只碰内存:
2100 帧全吞, 精确暗号且 ON 才记一发 (shot_seq 后留 dmb, v10
那道屏障在日志环里), 正常帧原样 tail-call 原厂. 定时器叫醒
只看 rm_tick 返回值, C 侧已改 pending 状态持续叫醒 (头注).
唯一文件 I/O 是 REMOTE.CFG; 卡上旧日志不碰. 状态区布局与
偏移不压缩 (见 STATE_SIZE 处), 退役区留空. v10 的 OFF 闲置
500ms/ON·在途 100ms 保留.

REMOTE.PATCH v10 (2026-12-19, 性能, 未真机): 日志合并落盘且不挡
快门 (待拍跳过前置落盘, 每发拍完刷一次, 一批一次开/关), 心跳 k=14
退役, OFF 闲置轮询 100->500ms (ON/在途恒 100ms; 机制/风险/100ms
不缩短的理由见 remote_features.c 头注 v10 段). 语义全同 v9.
一期 v9: v8 + 忙判据退役 (真机证实按键路径不动)/
全按固定持有 200ms/暗号排队至多 4 (见 remote_features.c 头注 v9). v7: v6 + REMOTE.CFG 开关持久化/唤醒自动恢复
(机制/真机判读见 remote_features.c 头注 v7 段). v6 原题: 慢档上电 -> 原厂停广播 -> 状态6正门切日常快播 + 暗号快门, Z6 C 3.80.

v3 裸调底层开广播真机失败 (svc=00 无线没上电, stp=09 result=0);
v4 只投原厂 LifeShareService 慢档事件 4 (0x102A0A76, 非阻塞),
状态机自己整套上电+GATT+模式 2 广播, 停止用原厂 0x1029F87C 且
只停自己拉起来的, 快门链不动. 机制/风险/日志码见
remote_features.c 头注与 ../README.md. 构建经
packages/common/cli.py 的统一入口 (../build_packages.py 或本目录
build.py); 原厂 EG 在构建期除字形检查外还作下方固件证据断言. 以下是探针期证据, 仍有效:

No capture, no firmware edits, no config.  Polls the stock CURRENT_TIME
(0x2006) callback cell from timer 0x26 and wraps it only when the exact
stock callback is present.  The wrapper runs in the stock Bluetooth
dispatch context, so it touches memory only: exact year-2100 code frames
(and, for safety, every other year-2100 frame) are swallowed and queued;
all other frames are tail-called to stock with r0-r3 unchanged.
(Probe-era text; the log queue it describes was removed in v11.)

Firmware evidence (stock eg1620_038000.bi, base 0x10020000; asserted
below at build time):
- 0x102a116a loads callback 0x1029f38f, calls setter 0x102b0900,
  which stores it at 0xC2821694+0x54 = 0xC28216E8.
- 0x102b01b8 dispatch: characteristic 0x2006 parsed at 0x102b01f2;
  0x102b0266 loads cell +0x54 and calls cb(0x04050002, parsed_sp).
  Parsed (20 B, zeroed first): +0 u16 year, +2 month, +3 day, +4 hour,
  +5 minute, +6 second, +0xa s16 timezone minutes, +0xc u16 DST
  minutes, +0x10 result word (read back after the callback).
- Stock callback 0x1029f38e replaces r0 with 0x04050002 and fans r1
  out to six subscribers (0x102a0ae4).  It does not read r2/r3, but the
  wrapper preserves them anyway.
- Air/internal: object ROM image 0x11f4a2cc says air 10 B, internal
  12 B; field table 0x11f4a20c (9 plain memcpy fields) maps air
  2,1,1,1,1,1,1,1,1 to internal offsets 0,2,3,4,5,6,8,10,11.
  Validator 0x10529994: year 0 or 1582..9999, month<=12, day<=31,
  hour<=23, min/sec<=59, internal+8 in {0,2,4,8,0xff},
  internal+10 signed -23..23, internal+11<=59.
- Lifecycle: 0x102b06a6 (phase 2) clears the callback cells including
  +0x54; registration is via 0x102a1132 in the phase-3 path.  Hence
  the poll runs forever (100 ms; 500 ms while OFF and fully idle,
  v10): empty/other -> wait, exact stock ->
  wrap, ours -> leave alone.  Bluetooth off/on re-registration is
  re-wrapped; double wrapping is impossible by construction.

v2 Bluetooth status (READ ONLY, historical: the snapshot/log was
removed in v11; the globals below stay asserted at build time as
firmware evidence, and the C core still reads most of them for its
gates.  Research
prior camera-side Bluetooth research notes (not in this repo), re-verified in the eg
2026-12-18, key literals/instructions asserted below).  Every 100 ms
tick snapshotted stock globals that stock code itself accesses
unconditionally (hence mapped RAM, initialised or not) into kind-7
log lines.  Nothing is ever written outside our state, the v1
callback cell and (v4+) the auth allow word.
- WdcBleCtrl 0xC2902CCC (literal 0x102db3b0, loaded by the op
  machine 0x102dafb4): +0x2e8 u8 op, +0x2e9 u8 step, +0x304 u8 mode
  (ldrb 0x102db09e), +0x2f4 u32 advertising (str 0x102db190),
  +0x2f8 u32 connected (ldr 0x102dad46), +0x308 u32 auto-re-advertise
  (setter 0x102dbc8c), +0x2e4 context pointer (nonzero only).
- LifeShareService 0xC18E1FA8 (literal 0x1029f470): +0x20 u8 state
  (ldrb 0x1029f090, state table +0x200), +0x40/+0x41 u8 enums
  (ldrb 0x1029f11a; semantics NOT pinned, logged raw).
- Auth 0xC2821710 (literal 0x102e9320): +4 u32 authenticated,
  +8 u32 pairing-allow (getter 0x102e92ba; nonzero skips the paired
  id compare), +0x48 u8 auth stage (ldrb 0x102e92cc, switch <5),
  +0x40/+0x44 paired id (presence bit only, id never logged).
- Mode-1 (daily) advertising template 0xC2344ED5+0x1e (literal
  0x103106e4; init 0x103104d8 writes 02 01 1a 11 07, memcpy 16 B
  DE00 UUID LE from 0x114c7922 at +5, 08 ff at +0x15, status byte
  +0x1d): de00 bit = those fixed bytes all in place, plus the raw
  flags/status bytes.  Manufacturer device id at +0x19 is not read
  into the log.
Word fields were logged clamped to 0xff.
"""
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
from package_common import (CLOCK_NOW, F_CLOSE, F_MALLOC,  # noqa: E402
                            F_OPEN, F_READ, F_WRITE, build_tail,
                            check_labels, pack)
TIMER_ID = 0x26                             # released by AUTO->AF merge
TIMER_START, TIMER_SETEXTRA = 0x10408ED8, 0x1040904A
TASK_TEMPLATE, TASK_EVENT_CREATE = 0xC18FE314, 0x10171008
TASK_CREATE, TASK_ENTRY = 0x10170BF6, 0x10170CEC
TASK_START, TASK_SIGNAL = 0x10170D32, 0x10170D38
TASK_DELETE, TASK_EVENT_DELETE = 0x10036048, 0x10052F20
DCACHE_CLEAN = 0x101EBD3C
CELL = 0xC28216E8
STOCK_CB = 0x1029F38F
MARKER = 0x524D504B                         # 'RMPK'
STATE_SIZE = 0x430
# state: +c chain +10 worker +14 pending
# +38 now_ms (tick-updated; C 状态机读) +40 menu desc
# 其余 +18..+37/+3c/+60..+35f 是 v11 退役的日志区 (计数/环/
# 缓冲/蓝牙快照), 留空不压缩: C 状态在 +0x360, 汇编多处硬编码
# 偏移, 压缩要全量重核且无收益 (状态区本就是包内一块).
# +360 C state (remote_features.c Rm, 0xd0: +0 enabled +8 shot_seq
# +0xa4 restored, 汇编配置读写用 0x360/0x404; +0xa0 原 cfg_code
# 退役 reserved
# +0x3c adv cb flag/ev/result +0x48 cap cb flag/ev/r1 +0x60 host ptrs
# (enqueue/wrapper 两格退役) +0x94 tick_ms, 汇编 0x3f4)
CONFIG = dict(
    file="REMOTE.PATCH", version=11,
    pkg=0x52454D31, name="REM1", order_key=360,
    summary_prio=0, summary=False,
    label=("遥控快门", "Remote shutter"), flags=2,
    magic_ok=0x5A365231, magic_full=0x5A365246, magic_bad=0x5A365242)
LABEL_TABLES = 1


def assert_firmware_evidence(eg_path):
    d = pathlib.Path(eg_path).read_bytes()
    B = 0x10020000
    w = lambda a: struct.unpack_from("<I", d, a - B)[0]
    assert w(0x102A11C4) == STOCK_CB                 # callback literal
    assert w(0x102B09E4) == 0xC2821694               # cell struct base
    assert w(0x102B05C0) == 0xC2821694
    assert w(0x102B05C4) == 0x04050002               # event r0
    assert w(0x1029F478) == 0x04050003               # stock cb: -1
    # setter 0x102b0900: ldr r1,[pc,#0xe0]; str r0,[r1,#0x54]; bx lr
    assert d[0x102B0900 - B:0x102B0906 - B].hex() == "384948657047"
    # 2006 object: id/props, air len, internal len
    assert w(0x11F4A2CC) == 0x00082006 and w(0x11F4A2D0) == 10
    assert w(0x11F4A308) == 12
    fields = []
    for i in range(9):
        e = 0x11F4A20C + i * 20
        off, _t = struct.unpack_from("<HH", d, e - B)
        fields.append((off, w(e + 8), w(e + 12)))    # off, size, bitptr
    assert fields == [(0,2,0),(2,1,0),(3,1,0),(4,1,0),(5,1,0),
                      (6,1,0),(8,1,0),(10,1,0),(11,1,0)], fields
    assert w(0x11F4A2C0) == 0xC18B5438 and w(0x11F4A2C4) == 9
    assert w(0x11F4A2C8) == 10
    # v2 Bluetooth globals: bases + the stock accesses that pin width
    assert w(0x102DB3B0) == 0xC2902CCC               # WdcBleCtrl
    assert w(0x1029F470) == 0xC18E1FA8               # LifeShareService
    assert w(0x102E9320) == 0xC2821710               # auth struct
    assert w(0x103106E4) == 0xC2344ED5               # adv templates
    for a, h in [(0x102DAFBA, "94f8e802"),   # ldrb.w r0,[r4,#0x2e8] op
                 (0x102DB09E, "94f80403"),   # ldrb.w r0,[r4,#0x304] mode
                 (0x102DB190, "c4f8f462"),   # str.w  r6,[r4,#0x2f4] adv
                 (0x102DAD46, "d4f8f802"),   # ldr.w  r0,[r4,#0x2f8] conn
                 (0x102DBC8C, "e349c1f80803"),  # auto setter +0x308
                 (0x102E92BA, "194880680028"),  # allow getter auth+8
                 (0x1029F090, "94f82000"),   # ldrb.w r0,[r4,#0x20] svc
                 (0x1029F11A, "90f84000"),   # ldrb.w r0,[r0,#0x40]
                 (0x102E92CC, "94f84800")]:  # ldrb.w r0,[r4,#0x48] stage
        assert d[a - B:a - B + len(h) // 2].hex() == h, (hex(a), h)
    assert w(0x10062194) == 0x10060A39   # 开关描述符里的边沿处理入口
    assert w(0x10060CB8) == 0xC18B8AF4   # 开关状态对象 (id/持有)
    assert d[0x114C7922 - B:0x114C7922 - B + 16].hex() == \
        "6155bdb9c76d628d5542d43d00de0000"            # DE00 UUID, LE
    # v4 upper-layer entries (re-verified by disassembly 2026-12-18;
    # see remote_features.c header). v3 bare 0x102DF822 is gone.
    assert w(0x104AB7AC) == 0xC2835A40               # NetworkAppService
    for a, h in [(0x102A0A76, "0146e248d0f60bbb"),  # post main event
                 (0x1029F740, "042001f098f9"),      # slow entry: movs #4; bl post
                 (0x1029FF78, "14f41d7f"),          # state0: tst #0x274 (incl 4)
                 (0x1029FE2A, "70b504463e25062084f82000"),  # slow: state 6
                 (0x1029F87C, "0eb560b1012829d0"),  # stop request (kind, cb)
                 (0x1029F8D4, "8020"),               #   kind 0 -> event 0x80
                 (0x1029F8E2, "fe4a9164"),           #   cb stored +0x48
                 (0x1029FD64, "3eb5826c"),           # stop cb notify: ldr +0x48
                 (0x1029FEE2, "c864"),               # start result -> svc+0x4c
                 (0x104AB660, "524810b5d0f83001"),   # stock caller: ldr +0x130
                 (0x104AB46A, "38b50446"),           # stock init action
                 (0x101EBE84, "10b5006801214ff0ff32"), # Wdc lock take, r2=-1
                 (0x101EEDB4, "2de9f04f"),           # stock release request
                 (0x101EEEFC, "41f21b30"),           #   reads quality attr 0x131b
                 (0x101EEF04, "6178c6b239b1012902d0"), # req+1: 0 keep / 1 / 2
                 (0x101EEF14, "012600e00326"),       #   1->quality 1, 2->quality 3
                 (0x10524BFA, "8df800408df80140"),   # stock interval: req+0/+1 = 0
                 (0x10409234, "cdf545bf"),           # DSID getter
                 (0x10170CCA, "c5f6e1b9"),          # task delay
                 # v6 (逐指令复核 2026-12-18, 见 remote_features.c 头注)
                 (0x102DF8DE, "2de9f0410746fe48"),  # Wdc stop-adv API
                 (0x102DBC34, "f94810b5c0f83412"),  #   r0 overwritten: arg ignored
                 (0x102DF872, "0b4838b5446c"),      #   completion trampoline
                 (0x102B04A4, "4b4968462ff019fa"),  #   stock caller passes sp
                 (0x102DADF0, "2de9f84f624c0025"),  #   stop op machine (op 2)
                 (0x102A0E54, "10b50446062084f82000"), # daily body: state 6
                 (0x102A0E80, "880616d594f8400070b1"), # state6+0x20+s40==0 door
                 # v8 开关边沿处理 (key-sim-research.md §1.3 逐指令)
                 (0x10060A38, "70b59f4c0025012263689842"),
                 (0x1005F83C, "0e280a460bd21b4b")]:  # register idx<14
        assert d[a - B:a - B + len(h) // 2].hex() == h, (hex(a), h)


def build_blob():
    """remote_features.c -> PIC Thumb blob (AF 包同款断言: 只有 .text,
    无未定义符号). 每次现编."""
    with tempfile.TemporaryDirectory(prefix="remote-") as td:
        td = pathlib.Path(td)
        ld = td / "blob.ld"
        ld.write_text(
            "SECTIONS { . = 0; .text : { *(.text) *(.text*) "
            "*(.rodata*) } /DISCARD/ : { *(.ARM.exidx) "
            "*(.comment) *(.note*) *(.ARM.attributes) } }\n")
        subprocess.run(
            [os.environ.get("Z6_CLANG", "clang"),
             "-target", "thumbv7em-none-eabi", "-mcpu=cortex-m7",
             "-mthumb", "-Os", "-ffreestanding", "-fno-builtin",
             "-fno-stack-protector", "-fno-jump-tables", "-fPIC",
             "-Wall", "-Wextra", "-Werror",
             "-c", str(HERE / "remote_features.c"), "-o", str(td / "a.o")],
            check=True)
        subprocess.run([os.environ.get("Z6_LD_LLD", "ld.lld"),
                        "-T", str(ld), "-o", str(td / "a.elf"),
                        str(td / "a.o")], check=True, capture_output=True)
        nm = subprocess.run(["nm", str(td / "a.elf")], check=True,
                            capture_output=True, text=True).stdout
        assert not [l for l in nm.splitlines() if " U " in l], nm
        offs = {m.group(2): int(m.group(1), 16) & ~1
                for m in map(lambda l: re.match(r"([0-9a-f]+) T (\w+)", l),
                             nm.splitlines()) if m}
        d = (td / "a.elf").read_bytes()
        e_shoff, = struct.unpack_from("<I", d, 32)
        es, enum, estr = struct.unpack_from("<HHH", d, 46)
        secs = [struct.unpack_from("<IIIIIIIIII", d, e_shoff + i * es)
                for i in range(enum)]
        strtab = secs[estr][4]
        blob, names = None, []
        for s in secs:
            if s[1] == 0 or s[5] == 0:
                continue
            name = d[strtab + s[0]:d.index(b"\0", strtab + s[0])].decode()
            if name.startswith((".symtab", ".strtab", ".shstrtab")):
                continue
            names.append(name)
            if name == ".text":
                blob = d[s[4]:s[4] + s[5]]
        assert names == [".text"], f"只有 .text 才许: {names}"
        fns = ("rm_tick", "rm_worker")
        assert blob and all(f in offs for f in fns), offs
        return blob, {f: offs[f] for f in fns}


def pack_package(man, resident):
    assert_firmware_evidence(os.environ["Z6_STOCK_EG"])

    def call(reg, addr):
        return (f"    movw {reg}, #0x{(addr | 1) & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{(addr | 1) >> 16:04x}\n"
                f"    blx {reg}\n")

    def mov32(reg, v):
        return (f"    movw {reg}, #0x{v & 0xFFFF:04x}\n"
                f"    movt {reg}, #0x{v >> 16:04x}\n")

    cfg_path = b"A:\\Z6\\REMOTE.CFG\0".ljust(20, b"\0")

    blob, offs = build_blob()
    stubs = ""
    for name in ("rm_tick", "rm_worker"):
        stubs += (f"c_{name}:\n    adr.w r12, rm_blob_lit\n"
                  f"    ldr r12, [r12, #4]\n")
        n = offs[name] + 1
        while n:
            stubs += f"    addw r12, r12, #{min(n, 4095)}\n"
            n -= min(n, 4095)
        stubs += "    bx r12\n"

    fns = f"""
value_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl rm_timer_ensure
    ldr.w r0, [r4, #0x360]
    cmp r0, #0
    beq.w rm_val_off
    adr.w r0, rm_on_str
    pop.w {{r4, pc}}
rm_val_off:
    adr.w r0, rm_off_str
    pop.w {{r4, pc}}
action_fn:
    push.w {{r4, lr}}
    mov r4, r0
    bl rm_ensure_worker
    bl rm_timer_ensure
    ldr.w r0, [r4, #0x360]
    cmp r0, #0
    bne.w rm_act_off
    movs r0, #1
    b.w rm_act_store
rm_act_off:
    movs r0, #0
rm_act_store:
    str.w r0, [r4, #0x360]
    dmb sy
    bl rm_config_write
    movs r0, #0
    pop.w {{r4, pc}}

rm_crc16:
    @ r0 = ptr, r1 = len -> r0 = CRC-16/XMODEM (SLOW/SOUND
    @ convention); preserves r4 (package state).
    push.w {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    movs r6, #0
rm_crc_byte:
    cmp r5, #0
    beq.w rm_crc_done
    ldrb r0, [r4], #1
    subs r5, #1
    lsl r0, r0, #8
    eors r6, r6, r0
    movs r1, #8
rm_crc_bit:
    tst.w r6, #0x8000
    lsl r6, r6, #1
    beq.w rm_crc_next
    movw r0, #0x1021
    eors r6, r6, r0
rm_crc_next:
    uxth r6, r6
    subs r1, #1
    bne.w rm_crc_bit
    b.w rm_crc_byte
rm_crc_done:
    mov r0, r6
    pop.w {{r4, r5, r6, pc}}
rm_config_read:
    @ REMOTE.CFG 8B: 'Z6RM' byte4 switch, byte5
    @ reserved (ignored, CRC-covered), CRC16 BE over first
    @ 6B -- SLOW.CFG shape.  Missing/short/bad magic/bad
    @ CRC/byte > 1: OFF, nothing created or rewritten at
    @ boot.  Valid ON: enabled 1, restored 1 (C adds the
    @ 5 s boot settle).  Preserves r4.  INIT only (SLOW).
    push.w {{r5, r6, lr}}
    sub sp, #32
    adr.w r0, rm_cfg_path
    movs r1, #0
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w rm_cfg_default
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_READ)}    mov r6, r0
    mov r0, r5
{call('r3', F_CLOSE)}    cmp r6, #0
    blt.w rm_cfg_default
    ldr r0, [sp, #16]
    cmp r0, #8
    bne.w rm_cfg_default
    ldr r0, [sp]
    movw r1, #0x365a
    movt r1, #0x4d52
    cmp r0, r1
    bne.w rm_cfg_default
    ldrb r6, [sp, #4]
    cmp r6, #1
    bhi.w rm_cfg_default
    mov r0, sp
    movs r1, #6
    bl rm_crc16
    ldrb r1, [sp, #6]
    lsl r1, r1, #8
    ldrb r2, [sp, #7]
    orrs r1, r1, r2
    cmp r0, r1
    bne.w rm_cfg_default
    str.w r6, [r4, #0x360]
    str.w r6, [r4, #0x404]
    b.w rm_cfg_done
rm_cfg_default:
    movs r0, #0
    str.w r0, [r4, #0x360]
    str.w r0, [r4, #0x404]
rm_cfg_done:
    add sp, #32
    pop.w {{r5, r6, pc}}
rm_config_write:
    @ Persist the switch just stored at +0x360.  Menu-action
    @ context (SLOW precedent).  Failure silent: the switch
    @ still applies this boot, next boot falls back to the
    @ previous config or default OFF.  Preserves r4.
    push.w {{r5, lr}}
    sub sp, #32
    movw r0, #0x365a
    movt r0, #0x4d52
    str r0, [sp]
    ldr.w r0, [r4, #0x360]
    and.w r0, r0, #1
    strb r0, [sp, #4]
    movs r0, #0
    strb r0, [sp, #5]
    mov r0, sp
    movs r1, #6
    bl rm_crc16
    lsr r1, r0, #8
    strb r1, [sp, #6]
    strb r0, [sp, #7]
    adr.w r0, rm_cfg_path
    movw r1, #0x302
    movs r2, #0x20
{call('r3', F_OPEN)}    cmp r0, #0
    blt.w rm_cfgw_done
    mov r5, r0
    mov r0, r5
    mov r1, sp
    movs r2, #8
    add r3, sp, #16
{call('r12', F_WRITE)}    mov r0, r5
{call('r3', F_CLOSE)}rm_cfgw_done:
    add sp, #32
    pop.w {{r5, pc}}
rm_boot:
    push.w {{lr}}
    adr.w r0, rm_cap_cb
    adds r0, #1
    str.w r0, [r4, #0x3c4]
    adr.w r0, rm_adv_cb
    adds r0, #1
    str.w r0, [r4, #0x3c8]
    adr.w r0, rm_ble_cb
    adds r0, #1
    str.w r0, [r4, #0x3d8]
    bl rm_config_read
    bl rm_ensure_worker
    bl rm_timer_ensure
    pop.w {{pc}}
rm_wrapper:
    @ Bluetooth dispatch context: memory only, no calls.
    @ r0=event r1=parsed.  Preserve r0-r3 exactly for the
    @ stock tail call.  Every year-2100 frame is swallowed
    @ (result word zeroed, return 0); only the exact code
    @ 2100-12-31 01:59:59 while ON counts one shot
    @ (shot_seq +0x368, dmb kept from the v10 log ring).
    @ The tick turns the count into the bounded queue.
    push.w {{r0, r1, r2, r3, r4, r7, lr}}
    adr.w r4, rm_state_lit
    ldr r4, [r4, #4]
    mov r7, r1
    cmp r7, #0
    beq.w rm_w_forward
    ldrh r0, [r7]
    movw r1, #2100
    cmp r0, r1
    bne.w rm_w_forward
    ldrb r0, [r7, #2]
    cmp r0, #12
    bne.w rm_w_swallow
    ldrb r0, [r7, #3]
    cmp r0, #31
    bne.w rm_w_swallow
    ldrb r0, [r7, #5]
    cmp r0, #59
    bne.w rm_w_swallow
    ldrb r0, [r7, #6]
    cmp r0, #59
    bne.w rm_w_swallow
    ldrb r0, [r7, #4]
    cmp r0, #1
    bne.w rm_w_swallow
    ldr.w r0, [r4, #0x360]
    cmp r0, #0
    beq.w rm_w_swallow
    ldr.w r0, [r4, #0x368]
    adds r0, #1
    str.w r0, [r4, #0x368]
    dmb sy
rm_w_swallow:
    movs r0, #0
    str r0, [r7, #0x10]
    pop.w {{r0, r1, r2, r3, r4, r7, lr}}
    movs r0, #0
    bx lr
rm_w_forward:
    pop.w {{r0, r1, r2, r3, r4, r7, lr}}
{mov32('r12', STOCK_CB)}    bx r12
rm_timer_ensure:
    push.w {{lr}}
    ldr r0, [r4, #0xc]
    cmp r0, #0
    bne.w rm_ensure_done
    movs r1, #100
    bl rm_timer_start
rm_ensure_done:
    pop.w {{pc}}
rm_timer_start:
    push.w {{lr}}
    movs r0, #{TIMER_ID}
    adr.w r2, rm_timer_cb
    adds r2, #1
{call('r3', TIMER_START)}    cmp r0, #0
    beq.w rm_tstart_fail
    movs r0, #1
    str r0, [r4, #0xc]
    movs r0, #{TIMER_ID}
    movs r1, #1
{call('r3', TIMER_SETEXTRA)}    pop.w {{pc}}
rm_tstart_fail:
    pop.w {{pc}}
rm_timer_cb:
    @ Wrap the stock CURRENT_TIME callback when (and only
    @ when) the exact stock callback is registered, run the
    @ C state machine, wake the worker iff it reports work
    @ pending (v11: state predicate, no log ring), rearm at
    @ the interval C chose (+0x3f4: 100 ON/in-flight, 500
    @ OFF idle; 0 before the first tick means 100).
    push.w {{r4, lr}}
    adr.w r4, rm_state_lit
    ldr r4, [r4, #4]
    movs r0, #0
    str r0, [r4, #0xc]
    sub sp, #8
    mov r0, sp
{call('r3', CLOCK_NOW)}    ldr r0, [sp, #4]
    add sp, #8
    str r0, [r4, #0x38]
{mov32('r0', CELL)}    ldr r0, [r0]
{mov32('r1', STOCK_CB)}    cmp r0, r1
    bne.w rm_cb_tick
    adr.w r0, rm_wrapper
    adds r0, #1
{mov32('r1', CELL)}    str r0, [r1]
    dmb sy
rm_cb_tick:
    mov r0, r4
    bl c_rm_tick
    cmp r0, #0
    beq.w rm_cb_arm
    bl rm_signal
rm_cb_arm:
    ldr r0, [r4, #0xc]
    cmp r0, #0
    bne.w rm_cb_done
    ldr.w r1, [r4, #0x3f4]
    cmp r1, #0
    bne.w rm_cb_arm2
    movs r1, #100
rm_cb_arm2:
    bl rm_timer_start
rm_cb_done:
    pop.w {{r4, pc}}
rm_signal:
    push.w {{lr}}
    ldr r0, [r4, #0x10]
    cmp r0, #0
    beq.w rm_sig_done
rm_sig_pend:
    ldrex r0, [r4, #0x14]
    orr.w r0, r0, #1
    strex r1, r0, [r4, #0x14]
    cmp r1, #0
    bne.w rm_sig_pend
    dmb sy
    ldr r0, [r4, #0x10]
    movs r1, #1
{call('r3', TASK_SIGNAL)}rm_sig_done:
    pop.w {{pc}}
rm_worker_cb:
    @ Event-woken: drain the pending bit, run the C worker
    @ (capture queue, then broadcast sections), repeat while
    @ a signal landed mid-run.  No card I/O here (v11).
    push.w {{r4, r5, lr}}
    adr.w r4, rm_state_lit
    ldr r4, [r4, #4]
rm_worker_drain:
    ldrex r5, [r4, #0x14]
    cmp r5, #0
    beq.w rm_worker_done
    movs r0, #0
    strex r1, r0, [r4, #0x14]
    cmp r1, #0
    bne.w rm_worker_drain
    dmb sy
    mov r0, r4
    bl c_rm_worker
    b.w rm_worker_drain
rm_worker_done:
    clrex
    pop.w {{r4, r5, pc}}
rm_ensure_worker:
    @ AF probe-proven task creation, renamed; any failure rolls back.
    push.w {{r5, r6, lr}}
    ldr r0, [r4, #0x10]
    cmp r0, #0
    bne.w rm_wok_done
    movs r0, #0x60
    movs r1, #0
{call('r3', F_MALLOC)}    cmp r0, #0
    beq.w rm_wok_fail
    mov r5, r0
    movs r1, #0
    movs r2, #0x60
rm_wok_zero:
    subs r2, #4
    str r1, [r5, r2]
    bne.w rm_wok_zero
    add.w r0, r5, #0x40
{mov32('r1', TASK_TEMPLATE)}    movs r2, #0x1c
rm_wok_copy:
    subs r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne.w rm_wok_copy
    movs r1, #0x1c
{call('r3', DCACHE_CLEAN)}    movw r0, #0x365a
    movt r0, #0x4d52
    str r0, [r5, #0x50]
    movs r0, #-1
    str r0, [r5, #0x5c]
    movs r0, #1
    str r0, [r5, #0x34]
    add.w r0, r5, #0x20
    add.w r1, r5, #0x50
{call('r3', TASK_EVENT_CREATE)}    ldr r0, [r5, #0x20]
    cmp r0, #0
    ble.w rm_wok_regfail
    adr.w r0, rm_worker_cb
    adds r0, #1
    str r0, [r5, #0x2c]
    movs r0, #1
    str r0, [r5, #0x30]
    mov r0, r5
{mov32('r1', TASK_ENTRY | 1)}    add.w r2, r5, #0x40
{call('r3', TASK_CREATE)}    mov r6, r0
    ldr r0, [r5]
    cmp r0, #0
    ble.w rm_wok_cleanup2
    cmp r6, #0
    bne.w rm_wok_cleanup1
    mov r0, r5
{call('r3', TASK_START)}    cmp r0, #0
    bne.w rm_wok_cleanup1
    dsb sy
    movs r0, #2
    str r0, [r5, #0x34]
    dmb sy
    str r5, [r4, #0x10]
    dmb sy
rm_wok_done:
    pop.w {{r5, r6, pc}}
rm_wok_cleanup1:
    ldr r0, [r5]
{call('r3', TASK_DELETE)}    cmp r0, #0
    bne.w rm_wok_regfail
    movs r0, #0
    str r0, [r5]
rm_wok_cleanup2:
    ldr r0, [r5, #0x20]
{call('r3', TASK_EVENT_DELETE)}    cmp r0, #0
    bne.w rm_wok_regfail
    movs r0, #0
    str r0, [r5, #0x20]
rm_wok_regfail:
    movs r0, #3
    str r0, [r5, #0x34]
    dmb sy
rm_wok_fail:
    pop.w {{r5, r6, pc}}
rm_adv_cb:
    @ stock stop callback: single arg r0 = ptr to 12B stack struct
    @ (0x1029FD64), NOT v3 (event, &result). Copy 3 words only.
    push.w {{r4, lr}}
    adr.w r4, rm_state_lit
    ldr r4, [r4, #4]
    cmp r0, #0
    beq.w rm_adv_cb_flag
    ldr r1, [r0]
    str.w r1, [r4, #0x3a0]
    ldr r1, [r0, #4]
    str.w r1, [r4, #0x3a4]
    ldr r1, [r0, #8]
    str.w r1, [r4, #0x390]
rm_adv_cb_flag:
    dmb sy
    movs r0, #1
    str.w r0, [r4, #0x39c]
    pop.w {{r4, pc}}
rm_ble_cb:
    @ stock stop-advertising callback: r0=0x040B0007 r1=&result
    @ (trampoline 0x102DF872, lock already released). Copy only.
    push.w {{r4, lr}}
    adr.w r4, rm_state_lit
    ldr r4, [r4, #4]
    str.w r0, [r4, #0x3e8]
    movs r0, #0
    cmp r1, #0
    beq.w rm_ble_cb_store
    ldr r0, [r1]
rm_ble_cb_store:
    str.w r0, [r4, #0x3ec]
    dmb sy
    movs r0, #1
    str.w r0, [r4, #0x3e4]
    pop.w {{r4, pc}}
rm_cap_cb:
    push.w {{r4, lr}}
    adr.w r4, rm_state_lit
    ldr r4, [r4, #4]
    str.w r0, [r4, #0x3ac]
    str.w r1, [r4, #0x3b0]
    dmb sy
    movs r0, #1
    str.w r0, [r4, #0x3a8]
    pop.w {{r4, pc}}
{stubs}rm_code_end:
    .hword 0xde00
    .balign 4
rm_on_str:
    .byte 79, 78, 0, 0
rm_off_str:
    .byte 79, 70, 70, 0
rm_cfg_path:
    .byte {", ".join(str(b) for b in cfg_path)}
    .balign 4
rm_state_lit:
    .word {MARKER}, state
rm_blob_lit:
    .word {MARKER}, rm_blob
rm_blob:
    .byte {", ".join(str(b) for b in blob)}
    .balign 4
"""

    def extra_relocs(tail):
        pos = [i for i in range(len(tail) - 3)
               if bytes(tail[i:i + 4]) == struct.pack("<I", MARKER)]
        assert len(pos) == 2, pos   # state/blob
        return [i + 4 for i in pos]

    fns = re.sub(r"@[^\n]*", "", fns)
    check_labels(CONFIG, ())
    tail, relocs, init_off = build_tail(
        CONFIG, man, fns, "    bl rm_boot\n", STATE_SIZE,
        LABEL_TABLES, extra_relocs=extra_relocs)
    return pack(CONFIG, tail, relocs, init_off, resident)
