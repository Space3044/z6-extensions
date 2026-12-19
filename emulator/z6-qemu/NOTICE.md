# Notice

The Z6 overlay and tools are adapted from [WonderLantern Z7 QEMU](https://github.com/WonderLantern/z7-qemu), authored by [R3tr0ooo](https://github.com/R3tr0ooo) and its contributors. We thank them for publishing the experimental Nikon machine, graphics pipeline and research tools that made this port possible. The Z6 board/profile, grid scanout and command-dial work are developed separately. Shared functional GPU/ISP implementations remain shared code, rather than an exact EXPEED hardware model.

Overlay, tools, tests and documentation: **GPL-2.0-or-later**, unless a file states otherwise. See COPYING. Upstream QEMU retains its own per-file licensing; see LICENSES/QEMU-LICENSE.txt. No license here applies to Nikon firmware or private camera material. Nikon is not affiliated with this independent project.

## This copy

This directory is a copy of [WonderLantern/z6-qemu](https://github.com/WonderLantern/z6-qemu) at commit `419a1f2`, by WonderLantern and contributors, itself adapted from R3tr0ooo's Z7 QEMU as noted above. Local changes in this repository: a virtual memory card device and a writable-firmware switch in `qemu/nikon-z6.c`, oversize MAIN support, and a sales-region flash partition with Simplified Chinese selection, the latter two in `qemu/nikon-z6.c` and the web UI's `tools/interactive.py` (see `../../patches/`; applied in the order virtual card, oversize MAIN, region/language). Everything else is upstream.
