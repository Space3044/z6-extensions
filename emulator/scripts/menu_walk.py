#!/usr/bin/env python3
"""Menu dynamic-tracking harness (simulator only, local).

Replicates the assisted menu boot + interactive.py key
injection (pause -> run_to menu-idle 0x100531bc -> AO key fixture call
0x10526d92 -> continue), plus QMP screendump screenshots and optional
pmemsave RAM snapshots for before/after key diffs.

Usage:
  menu_walk.py --eg EG --label stock --steps down,down,right,left,...
  step tokens: key names (menu/play/delete/i/ok/up/down/left/right/half)
               or 'wait<N>' seconds, 'shot:<name>' (RAM snapshots: --mem-each)
  A screenshot is taken before the first step (00-boot) and after every key.
  With --mem-each, a RAM snapshot is taken at every screenshot point.
"""
import argparse, hashlib, json, os, socket, struct, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Emulator root (tools/ + .local/): $Z6_QEMU_DIR, else this emulator/ tree
REPO = Path(os.environ.get("Z6_QEMU_DIR", HERE.parent))
sys.path.insert(0, str(REPO / "tools"))
import probe
from probe import call_fixture, Remote
from interactive import (QMP, ppm_pixels, rgb_png, KEYS,
                         add_language_arguments, apply_language,
                         resolve_language)

SYSTEM_REPORT = bytes.fromhex(
    '000100000200000000000000000000000000000002000000000000000000000000000000')
MENU_IDLE = 0x100531BC
# RAM snapshot regions (physical == VA identity for these windows).
MEM_REGIONS = [(0xC0000000, 0x1000000), (0xC1000000, 0x800000),
               (0xC1800000, 0x1800000)]


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


class MenuSession:
    def __init__(self, firmware, logpath, extra_env=None, enter_menu=True,
                 language_selection=None):
        self.firmware = Path(firmware)
        self.enter_menu = enter_menu
        self.language_selection = language_selection
        build = json.loads((REPO / '.local/build-manifest.json').read_text())
        port, qmp = free_port(), free_port()
        cmd = [build['binary'], '-M', 'nikon-z6-display', '-smp', '2',
               '-display', 'none', '-serial', 'none', '-monitor', 'none',
               '-nic', 'none', '-bios', str(self.firmware),
               '-device', 'loader,addr=0x10020000,cpu-num=0',
               '-device', 'loader,addr=0x10020000,cpu-num=1',
               '-S', '-gdb', f'tcp:127.0.0.1:{port}',
               '-qmp', f'tcp:127.0.0.1:{qmp},server=on,wait=off',
               '-accel', 'tcg,one-insn-per-tb=off',
               '-icount', 'shift=6,align=off,sleep=off']
        env = dict(os.environ, Z6_MMIO_QUIET='1', Z6_LCD_SCANOUT_TEST='1')
        env.pop('Z6_REGION', None)  # only an explicit selection sets it
        if extra_env: env.update(extra_env)
        self.log = open(logpath, 'w')
        self.proc = subprocess.Popen(cmd, stdout=self.log,
                                     stderr=subprocess.STDOUT, env=env)
        self.remote = Remote(port)
        self.remote.command('qSupported:multiprocess+;xmlRegisters=arm')
        self.remote.command('qXfer:features:read:target.xml:0,fff')
        self.remote.command('Hg0'); self.remote.command('?')
        self.remote.sock.settimeout(60)
        self.monitor = QMP(qmp)
        self.running = False
        self.inject_at_first_ready = None
        self.injected = False
        self.watch = {0x1002DE50: 'wl_ready_check'}

    # --- RSP plumbing (from sd-sim harness, trimmed) ---
    def _receive_stop(self):
        pkt = self.remote.receive()
        assert 'thread:' in pkt, pkt
        thread = pkt.split('thread:')[1].split(';')[0]
        self.remote.command('Hg' + thread)
        self.running = False
        return pkt, thread

    def run_until(self, target, timeout=60, watch_ready=False):
        assert not self.running
        assert self.remote.command(f'Z1,{target:x},2') == 'OK'
        if watch_ready:
            assert self.remote.command('Z1,1002de50,2') == 'OK'
        deadline = time.time() + timeout
        try:
            while True:
                self.remote.sock.settimeout(max(1, deadline - time.time()))
                self.remote.send('c'); self.running = True
                pkt, thread = self._receive_stop()
                pc = int(self.remote.registers()['r15'], 16)
                if pc == target:
                    assert self.remote.command(f'z1,{target:x},2') == 'OK'
                    return pkt
                if watch_ready and pc == 0x1002DE50:
                    if self.inject_at_first_ready and not self.injected:
                        self.injected = True
                        self.remote.command('z1,1002de50,2')
                        self.remote.command(f'z1,{target:x},2')
                        try:
                            pkt = self.inject_at_first_ready(pkt)
                        finally:
                            assert self.remote.command('Z1,1002de50,2') == 'OK'
                            assert self.remote.command(f'Z1,{target:x},2') == 'OK'
                        thread = pkt.split('thread:')[1].split(';')[0]
                        self.remote.command('Hg' + thread)
                    # step over ready-check
                    self.remote.command('z1,1002de50,2')
                    assert self.remote.command('Hc' + thread) == 'OK'
                    self.remote.send('s'); step = self.remote.receive()
                    assert step.startswith('T05'), step
                    assert self.remote.command('Hc-1') == 'OK'
                    assert self.remote.command('Z1,1002de50,2') == 'OK'
                    continue
                raise RuntimeError(f'unexpected stop pc={pc:#x} pkt={pkt}')
        finally:
            if watch_ready:
                self.remote.command('z1,1002de50,2')
            self.remote.sock.settimeout(60)

    def call(self, packet, name, function, payload, arguments):
        result = call_fixture(self.remote, packet, function, payload, arguments)
        print(f"CALL {name} fn={function:#x} -> r0={result['return_r0']}",
              flush=True)
        return 'T05thread:' + result['return_cpu'] + ';', result

    def boot(self):
        packet = self.run_until(0x103FC996, timeout=45, watch_ready=True)
        packet, _ = self.call(packet, 'init_image_mem', 0x10123560,
                              bytes(12), [('scratch', 0)])
        packet = self.run_until(0x100531B8, timeout=45, watch_ready=True)
        packet, _ = self.call(packet, 'load_power_report', 0x101FBB82,
                              bytes(64), [0x43090010, ('scratch', 0)])
        packet, _ = self.call(packet, 'init_sys_state', 0x10058B90,
                              SYSTEM_REPORT, [0x03040002, ('scratch', 0)])
        # Same checkpoint and shared logic as the web UI: earliest safe
        # point, before card packages register (tools/interactive.py).
        packet = apply_language(self.remote, packet, self.language_selection,
                                lambda record: print('LANGUAGE', record,
                                                     flush=True))
        packet = self.run_until(0x1026B558, timeout=45, watch_ready=True)
        power = bytearray(self.remote.memory(0xC1F90DF8, 0x30))
        struct.pack_into('<I', power, 0,
                         struct.unpack_from('<I', power)[0] | 0x200)
        packet, _ = self.call(packet, 'virtual_power', 0x101B63E6,
                              bytes(power), [('scratch', 0)])
        packet = self.run_until(MENU_IDLE, timeout=45, watch_ready=True)
        packet, _ = self.call(packet, 'wait_app_service', 0x1005CBF8,
                              bytes(8), [0xC1819748, 0])
        packet = self.run_until(MENU_IDLE, timeout=45, watch_ready=True)
        if self.enter_menu:
            packet = self.key_now(packet, 'menu')
        self.continue_guest()
        return packet

    def key_now(self, packet, name):
        values = [0] * 8
        idx = KEYS[name]
        values[idx // 32] = 1 << (idx % 32)
        values[4] = 10
        packet, _ = self.call(packet, 'key_' + name, 0x10526D92,
                              struct.pack('<8I', *values),
                              [('scratch', 0), 5, ('scratch', 20)])
        return packet

    def pause(self):
        assert self.running
        self.remote.sock.sendall(b'\x03')
        pkt, _ = self._receive_stop()
        return pkt

    def continue_guest(self):
        self.remote.send('c')
        until = time.monotonic() + 2
        while True:
            if self.monitor.command('query-status')['running']:
                self.running = True
                return
            if time.monotonic() >= until:
                raise RuntimeError('QEMU did not acknowledge continue')
            time.sleep(.01)

    def key(self, name):
        """interactive.py worker flow: pause, run to menu idle, inject, run."""
        self.pause()
        packet = self.run_until(MENU_IDLE, timeout=30)
        packet = self.key_now(packet, name)
        self.continue_guest()

    def screenshot(self, path):
        ppm = Path(str(path) + '.ppm')
        self.monitor.command('screendump', {'filename': str(ppm)})
        w, h, pixels = ppm_pixels(ppm.read_bytes())
        Path(path).write_bytes(rgb_png(w, h, pixels))
        ppm.unlink()
        return {'w': w, 'h': h,
                'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest()}

    def mem_snapshot(self, prefix):
        """pmemsave each region; guest must be paused for consistency."""
        was_running = self.running
        if was_running:
            self.pause()
        files = []
        for addr, size in MEM_REGIONS:
            f = f'{prefix}-{addr:08x}.bin'
            out = self.monitor.command(
                'human-monitor-command',
                {'command-line': f'pmemsave {addr} {size} "{f}"'})
            if out.strip():
                print('pmemsave:', out.strip(), flush=True)
            files.append(f)
        if was_running:
            self.continue_guest()
        return files

    def dump(self, addr, length):
        return self.remote.memory(addr, length)

    def menu_state(self):
        """Parse the 0x2c-stride page-record array at 0xc18335cc (paused)."""
        was = self.running
        if was: self.pause()
        try:
            raw = self.dump(0xC18335CC, 0x2C * 600)
        finally:
            if was: self.continue_guest()
        recs = []
        for k in range(600):
            f = struct.unpack_from('<11I', raw, k * 0x2C)
            typ, ident = f[1] & 0xFFFF, f[1] >> 16
            if typ != 2 or ident == 0 or ident > 0x400:
                continue
            cnt, sel = f[6] & 0xFFFF, f[6] >> 16
            if cnt or sel or f[3] or f[10] or ident == 1:
                recs.append({'addr': hex(0xC18335CC + k * 0x2C), 'id': ident,
                             'obj': hex(f[0]), 'parent': hex(f[2]),
                             'cur': hex(f[3]), 'f4': hex(f[4]),
                             'eg_vtbl': hex(f[5]), 'cnt': cnt, 'sel': sel,
                             'heap': hex(f[10])})
        return recs

    def close(self):
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                try: self.proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.proc.kill(); self.proc.wait(timeout=10)
        finally:
            self.log.close()
        print(f"qemu exit={self.proc.returncode}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eg', required=True)
    ap.add_argument('--label', required=True)
    ap.add_argument('--steps', default='')
    ap.add_argument('--mem-each', action='store_true')
    ap.add_argument('--mem-c180-only', action='store_true')
    ap.add_argument('--no-menu', action='store_true',
                    help='boot without pressing MENU (shooting/idle screen)')
    ap.add_argument('--settle', type=float, default=2.5,
                    help='seconds to wait after boot/each key before shot')
    ap.add_argument('--vcard-img', default=None,
                    help='virtual card image (enables assisted mount inject)')
    ap.add_argument('--eg-ram', action='store_true')
    add_language_arguments(ap)
    args = ap.parse_args()
    try:
        language_selection = resolve_language(args.language, args.region)
    except ValueError as exc:
        ap.error(str(exc))

    env = {}
    if language_selection is not None:
        env['Z6_REGION'] = str(language_selection['region'])
    inject = None
    if args.vcard_img:
        env['Z6_VCARD_IMAGE'] = str(Path(args.vcard_img).resolve())
        sys.path.insert(0, str(HERE))
        from vcard_stub import build_stub
        # The stock mount picks its parser from the partition
        # type byte the stub reports, so report the image's own:
        # exFAT 7, FAT32 0x0c (scripts/fat32.py).  Anything else
        # keeps the exFAT default and fails the mount as before.
        with open(args.vcard_img, 'rb') as f:
            boot = f.read(512)
        partition_type = 0x0C if boot[82:90] == b'FAT32   ' else 7
        print(f'vcard partition type {partition_type:#x}', flush=True)
        stub_code, offs = build_stub(partition_type)

        def make_inject(session):
            def inject(packet):
                print('=== INJECT mount (no page-table scaffolding)',
                      flush=True)
                packet, r = session.call(packet, 'op0_fs_init', 0x1027DAA6,
                                         bytes(8), [])
                packet, r = session.call(packet, 'malloc_stub', 0x10164A44,
                                         bytes(8), [0x10000, 0])
                base = int(r['return_r0'], 16)
                assert base
                block = bytearray(0x200)
                block[0:len(stub_code)] = stub_code
                struct.pack_into('<III', block, 0x110,
                                 base + offs['info'] + 1,
                                 base + offs['read'] + 1,
                                 base + offs['write'] + 1)
                block[0x120:0x124] = b'A:\x00\x00'
                assert session.remote.command(
                    f'M{base:x},{len(block):x}:' + block.hex()) == 'OK'
                packet, r = session.call(packet, 'fs_mount_A', 0x1025715E,
                                         bytes(8),
                                         [base + 0x120, base + 0x100,
                                          base + 0x110])
                print('inject mount r0=', r['return_r0'], flush=True)
                return packet
            return inject
    if args.eg_ram:
        env['Z6_VCARD_EG_RAM'] = '1'

    out = HERE
    session = MenuSession(args.eg, out / f'{args.label}-qemu.log',
                          extra_env=env, enter_menu=not args.no_menu,
                          language_selection=language_selection)
    if args.vcard_img:
        session.inject_at_first_ready = make_inject(session)
    if args.mem_c180_only:
        globals()['MEM_REGIONS'] = [(0xC1800000, 0x1800000)]
    record = {'label': args.label, 'eg': args.eg,
              'language': language_selection, 'steps': []}
    try:
        session.boot()
        time.sleep(args.settle)
        seq = 0

        def snap(name):
            nonlocal seq
            shot = out / f'{args.label}-{seq:02d}-{name}.png'
            info = session.screenshot(shot)
            entry = {'seq': seq, 'name': name, 'shot': shot.name, **info}
            try:
                entry['menu_state'] = session.menu_state()
            except Exception as e:
                entry['menu_state_error'] = repr(e)
            if args.mem_each:
                entry['mem'] = [Path(f).name for f in session.mem_snapshot(
                    str(out / f'{args.label}-{seq:02d}-{name}'))]
                time.sleep(0.5)
            record['steps'].append(entry)
            print('SHOT', entry, flush=True)
            seq += 1

        snap('boot-menu' if not args.no_menu else 'boot-nomenu')
        for token in [t for t in args.steps.split(',') if t]:
            if token.startswith('wait'):
                time.sleep(float(token[4:]))
                snap('wait')
            elif token.startswith('shot:'):
                snap(token[5:])
            elif token in KEYS:
                session.key(token)
                time.sleep(args.settle)
                snap('key-' + token)
            else:
                raise SystemExit(f'unknown step {token}')
    finally:
        session.close()
        (out / f'{args.label}-record.json').write_text(
            json.dumps(record, indent=2, ensure_ascii=False))
    print(json.dumps(record, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
