#!/usr/bin/env python3
"""Headless harness: start tools/interactive.py, poll /api/status, save frame+status, stop.

Usage: run_session.py <label> <port> <timeout_s> -- <extra interactive.py args...>
Evidence written next to this script: <label>-status.json (both
statuses and the key reply/error live in it; no after-key JSON),
<label>-frame.png, <label>-after-key-frame.png, <label>-server.log
"""
import json, os, re, signal, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Emulator root (tools/ + .local/): $Z6_QEMU_DIR, else this emulator/ tree
REPO = Path(os.environ.get('Z6_QEMU_DIR', HERE.parent))
label, port, timeout = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
extra = sys.argv[sys.argv.index('--') + 1:]
base = f'http://127.0.0.1:{port}'

def get(path, binary=False):
    with urllib.request.urlopen(base + path, timeout=10) as r:
        data = r.read()
    return data if binary else json.loads(data)

proc = subprocess.Popen(
    [sys.executable, 'tools/interactive.py', '--port', str(port), '--no-current', *extra],
    cwd=REPO, stdout=open(HERE / f'{label}-server.log', 'w'),
    stderr=subprocess.STDOUT, start_new_session=True)
result = {'label': label, 'args': extra, 'started': time.time()}
try:
    deadline = time.time() + timeout
    status = None
    while time.time() < deadline:
        if proc.poll() is not None:
            result['server_exit'] = proc.returncode
            break
        try:
            status = get('/api/status')
        except Exception:
            time.sleep(1); continue
        if status.get('phase') in ('running', 'error', 'stopped') and not status.get('busy'):
            break
        time.sleep(2)
    result['status'] = status
    result['wait_s'] = round(time.time() - result['started'], 1)
    if status and status.get('phase') == 'running':
        # let a few frames render, then capture
        time.sleep(5)
        (HERE / f'{label}-frame.png').write_bytes(get('/api/frame', binary=True))
        result['status_after_wait'] = get('/api/status')
        # send one DOWN key via token from index page, verify frame/state reacts
        html = urllib.request.urlopen(base + '/', timeout=10).read().decode()
        m = re.search(r"const token='([^']+)'", html)
        tok = m.group(1) if m else None
        if tok:
            req = urllib.request.Request(base + '/api/action',
                data=json.dumps({'action': 'key', 'key': 'down'}).encode(),
                headers={'X-Z6-Token': tok, 'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    result['key_down_reply'] = json.loads(r.read())
            except Exception as e:
                result['key_down_error'] = str(e)
            time.sleep(5)
            try:
                (HERE / f'{label}-after-key-frame.png').write_bytes(get('/api/frame', binary=True))
            except Exception as e:
                result['after_key_frame_error'] = str(e)
            result['status_after_key'] = get('/api/status')
finally:
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait(timeout=10)
    result['server_exit'] = proc.returncode
    result['total_s'] = round(time.time() - result['started'], 1)
    (HERE / f'{label}-status.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result.get(k) for k in
          ('label', 'wait_s', 'total_s', 'server_exit')}, ensure_ascii=False))
    print('phase=', (result.get('status') or {}).get('phase'),
          'message=', (result.get('status') or {}).get('message'),
          'error=', (result.get('status') or {}).get('error'),
          'frame=', (result.get('status_after_wait') or {}).get('frame'))
