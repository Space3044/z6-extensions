#!/usr/bin/env python3
"""Guest-side sector stub for the virtual card (see ../README.md).

Builds the small Thumb block that menu_walk.py injects into guest RAM and
registers as the stock filesystem's volume function table: info / read /
write. Read and write just program the virtual-card MMIO window at
0x2e000000 (LBA, buffer, count, command) and return its status; the
transfer itself is done synchronously by QEMU.

Requires keystone-engine.
"""


def build_stub(partition_type=7):
    """(code, offsets); partition_type is the MBR type byte the
    info function reports, which is how the stock mount chooses
    its parser (0x10256b78: 7 exFAT, 0x0b/0x0c FAT32,
    1/4/6/0x0e FAT12/16)."""
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)

    def asm(text):
        enc, _ = ks.asm(text, addr=0)
        return bytes(enc)

    info = asm(f"""
        movs r3, #{partition_type}
        strb r3, [r1]
        movw r3, #512
        str r3, [r2]
        movs r0, #0
        bx lr
    """)

    def rw(cmd):
        return asm(f"""
        push {{r4, lr}}
        movw r4, #0
        movt r4, #0x2e00
        str r1, [r4, #8]
        str r3, [r4, #12]
        str r2, [r4, #16]
        movs r0, #{cmd}
        str r0, [r4, #20]
        dsb sy
        ldr r0, [r4, #24]
        pop {{r4, pc}}
        """)

    read, write = rw(1), rw(2)
    code = info + read + write
    offs = {'info': 0, 'read': len(info), 'write': len(info) + len(read),
            'code_len': len(code)}
    return code, offs
