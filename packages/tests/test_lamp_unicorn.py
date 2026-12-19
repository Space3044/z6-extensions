#!/usr/bin/env python3
"""LAMP.PATCH through the real loader + menu host (Unicorn).

Reuses test_multi_unicorn's harness: real multi_run, real menu
registration/finalize, real firmware lamp host in the EG.  Cases:
default ON with a zero host flag, menu toggle off/on writing
LAMP.CFG and the host word, persisted OFF booting suppressed
(the INIT setter runs pre-finalize), corrupt config back to ON,
Traditional/other languages getting the English manual term,
and the scheme-B full-set row order and group ledger.
The hook's own states are loader/tests/test_lamp_unicorn.py.
Unicorn is not the camera: no lamp lights here.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_multi_unicorn as t  # noqa: E402
import lamp_host as lamp  # noqa: E402
import menu_host as host  # noqa: E402

A = 0x20
LAMP = t.pkg("LAMP.PATCH")


def cfg(enabled):
    body = b"Z6LA" + bytes([enabled, 0])
    return body + struct.pack(">H", t._crc16(body))


def flag(run):
    block = run.u32(t.m.OWN_PAGE_OBJ + 0x28) - 2496
    return run.u32(block + lamp.STATE_OFF)


def main():
    run, _ = t.check("lamp-default", {"LAMP.PATCH": (LAMP, A)},
                     [["LAMP.PATCH", "S=01", "M=5a364c31"], t.HOST1])
    assert run.last_slot(291) == "存储卡指示灯"
    assert run.last_slot(294) == "ON"          # default ON
    assert flag(run) == 0                      # host stock
    assert "LAMP.CFG" not in run.files         # not created
    timers = [e for e in run.events if e[0] == "timer_start"]
    # toggle off via the row: OFF, config, host word, no timer
    assert run.call(run.row_handler(0)) == 0
    assert run.last_slot(294) == "OFF"
    assert run.files["LAMP.CFG"][0] == cfg(0)
    assert flag(run) == lamp.OFF_MAGIC
    assert [e for e in run.events if e[0] == "timer_start"] == timers
    # toggle back on
    assert run.call(run.row_handler(0)) == 0
    assert run.last_slot(294) == "ON"
    assert run.files["LAMP.CFG"][0] == cfg(1)
    assert flag(run) == 0
    # persisted OFF: INIT (pre-finalize) already suppresses
    run, _ = t.check("lamp-cfg-off",
                     {"LAMP.PATCH": (LAMP, A),
                      "LAMP.CFG": (cfg(0), A)},
                     [["LAMP.PATCH", "S=01"], t.HOST1])
    assert run.last_slot(294) == "OFF"
    assert flag(run) == lamp.OFF_MAGIC
    # corrupt / out-of-range config: default ON, file untouched
    for name, data in (("corrupt", cfg(0)[:7] + b"\xff"),
                       ("range", cfg(2))):
        run, _ = t.check(f"lamp-cfg-{name}",
                         {"LAMP.PATCH": (LAMP, A),
                          "LAMP.CFG": (data, A)},
                         [["LAMP.PATCH", "S=01"], t.HOST1])
        assert run.last_slot(294) == "ON", name
        assert flag(run) == 0, name
        assert run.files["LAMP.CFG"][0] == data, name
    # language: Simplified only is Chinese; Traditional (27)
    # and everything else get the manual's English term
    for lang in (27, 0, 29):
        run, _ = t.check(f"lamp-lang{lang}",
                         {"LAMP.PATCH": (LAMP, A)},
                         [["LAMP.PATCH", "S=01"], t.HOST1], lang=lang)
        assert run.last_slot(291) == "Memory card access lamp", lang
        assert run.last_slot(294) == "ON", lang
    # scheme B full set: 8 daily rows in purpose order plus
    # DEMO last (9 rows, cap 10 -- probe room again), group
    # ledger [3,6,2,5,6,3,8,0] (group 7 still free)
    names = ("AF", "DEMO", "GRID", "JOY", "LAMP", "PIXEL",
             "REMOTE", "SLOW", "SOUND")
    run, _ = t.check("scheme-b-full",
                     {n + ".PATCH": (t.pkg(n + ".PATCH"), A)
                      for n in names},
                     [[n + ".PATCH", "S=01"] for n in names]
                     + [["MENUHOST", "S=01", "M=5a364839"]])
    assert run.own_rows()[0] == 9
    assert [run.last_slot(x) for x in host.LABEL_SLOTS[:9]] == \
        ["像素变化拍摄", "对焦扩展", "遥控快门", "长曝光",
         "画幅与辅助线", "快门声", "摇杆操作", "存储卡指示灯",
         "示范"], [run.last_slot(x) for x in host.LABEL_SLOTS[:9]]
    block = run.u32(t.m.OWN_PAGE_OBJ + 0x28) - 2496
    assert [run.u32(block + host.GROUP_CNT_OFF + 4 * i)
            for i in range(8)] == [3, 6, 2, 5, 6, 3, 8, 0]
    # 长曝光 parent blank, GRID parent OFF (value slots 288/286)
    assert (run.last_slot(288) or "").strip() == ""
    assert run.last_slot(286) == "OFF"
    # duplicate LAMP: S=10, first unaffected
    run, _ = t.check("lamp-dup",
                     {"LAMP.PATCH": (LAMP, A),
                      "LAMP2.PATCH": (LAMP, A)},
                     [["LAMP.PATCH", "S=01"], ["LAMP2.PATCH", "S=10"],
                      t.HOST1])
    assert run.own_rows()[0] == 1
    print("LAMP PACKAGE UNICORN PASS: default ON, toggle+cfg+host "
          "word, persisted OFF at INIT, corrupt->ON, en for "
          "Traditional/others, scheme-B 8+DEMO rows, no timer/group/"
          "input slot, duplicate S=10")


if __name__ == "__main__":
    main()
