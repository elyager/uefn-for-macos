#!/usr/bin/env python3
"""Functional, latency, burst, and idle-CPU gate for macOS FSEvents wineserver."""
import argparse
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

DEFAULT_WINE_APP = Path.home() / 'Library/Caches/UEFN-Bench/MetalSharp-Wine-14.0-fsevents.app'
DEFAULT_WIN_PY = Path(
    '/Users/elyager/projects/uefn-for-macos/.runtime/apple-silicon/prefix/drive_c/'
    'Program Files/Epic Games/Fortnite/Engine/Binaries/ThirdParty/Python3/Win64/python.exe'
)

_LIBSYSTEM = ctypes.CDLL('/usr/lib/libSystem.B.dylib')


class _MachTimebaseInfo(ctypes.Structure):
    _fields_ = [('numer', ctypes.c_uint32), ('denom', ctypes.c_uint32)]


class _RusageInfoV4(ctypes.Structure):
    _fields_ = [
        ('ri_uuid', ctypes.c_uint8 * 16),
        ('ri_user_time', ctypes.c_uint64),
        ('ri_system_time', ctypes.c_uint64),
        ('ri_pkg_idle_wkups', ctypes.c_uint64),
        ('ri_interrupt_wkups', ctypes.c_uint64),
        ('ri_pageins', ctypes.c_uint64),
        ('ri_wired_size', ctypes.c_uint64),
        ('ri_resident_size', ctypes.c_uint64),
        ('ri_phys_footprint', ctypes.c_uint64),
        ('ri_proc_start_abstime', ctypes.c_uint64),
        ('ri_proc_exit_abstime', ctypes.c_uint64),
        ('ri_child_user_time', ctypes.c_uint64),
        ('ri_child_system_time', ctypes.c_uint64),
        ('ri_child_pkg_idle_wkups', ctypes.c_uint64),
        ('ri_child_interrupt_wkups', ctypes.c_uint64),
        ('ri_child_pageins', ctypes.c_uint64),
        ('ri_child_elapsed_abstime', ctypes.c_uint64),
        ('ri_diskio_bytesread', ctypes.c_uint64),
        ('ri_diskio_byteswritten', ctypes.c_uint64),
        ('ri_cpu_time_qos_default', ctypes.c_uint64),
        ('ri_cpu_time_qos_maintenance', ctypes.c_uint64),
        ('ri_cpu_time_qos_background', ctypes.c_uint64),
        ('ri_cpu_time_qos_utility', ctypes.c_uint64),
        ('ri_cpu_time_qos_legacy', ctypes.c_uint64),
        ('ri_cpu_time_qos_user_initiated', ctypes.c_uint64),
        ('ri_cpu_time_qos_user_interactive', ctypes.c_uint64),
        ('ri_billed_system_time', ctypes.c_uint64),
        ('ri_serviced_system_time', ctypes.c_uint64),
        ('ri_logical_writes', ctypes.c_uint64),
        ('ri_lifetime_max_phys_footprint', ctypes.c_uint64),
        ('ri_instructions', ctypes.c_uint64),
        ('ri_cycles', ctypes.c_uint64),
        ('ri_billed_energy', ctypes.c_uint64),
        ('ri_serviced_energy', ctypes.c_uint64),
        ('ri_interval_max_phys_footprint', ctypes.c_uint64),
        ('ri_runnable_time', ctypes.c_uint64),
    ]


_TIMEBASE = _MachTimebaseInfo()
_LIBSYSTEM.mach_timebase_info(ctypes.byref(_TIMEBASE))
_TICKS_TO_SEC = (_TIMEBASE.numer / _TIMEBASE.denom) / 1e9

WINDOWS_PROBE_SCRIPT = r"""
import ctypes
from ctypes import wintypes
import json
import os
import queue
import sys
import threading
import time

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

FILE_LIST_DIRECTORY = 0x0001
FILE_SHARE_ALL = 0x0001 | 0x0002 | 0x0004
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
FILE_NOTIFY_ALL = 0x01 | 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40 | 0x100

kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
kernel32.ReadDirectoryChangesW.restype = wintypes.BOOL
kernel32.ReadDirectoryChangesW.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p,
]
kernel32.CancelIoEx.restype = wintypes.BOOL
kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def open_dir(path):
    h = kernel32.CreateFileW(
        path, FILE_LIST_DIRECTORY, FILE_SHARE_ALL, None,
        OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, None,
    )
    if h == INVALID_HANDLE_VALUE or not h:
        raise OSError(f'CreateFileW failed for {path}: err={ctypes.get_last_error()}')
    return h


def parse_events(buf, nbytes):
    out = []
    offset = 0
    while offset < nbytes:
        next_off, action, name_len = ctypes.c_uint32.from_buffer(buf, offset).value, \
            ctypes.c_uint32.from_buffer(buf, offset + 4).value, \
            ctypes.c_uint32.from_buffer(buf, offset + 8).value
        name_start = offset + 12
        raw_name = bytes(buf[name_start:name_start + name_len])
        name = raw_name.decode('utf-16-le', errors='replace')
        out.append((action, name))
        if next_off == 0:
            break
        offset += next_off
    return out


def watch_loop(handle, subtree, ev_queue, stop_flag, ready_ev):
    buf = (ctypes.c_ubyte * 65536)()
    ret = wintypes.DWORD(0)
    # Arm the first ReadDirectoryChangesW before signaling ready by using a short timer on caller,
    # Wait: synchronous ReadDirectoryChangesW blocks inside the call, so mark ready right before call.
    ready_ev.set()
    while not stop_flag.is_set():
        ok = kernel32.ReadDirectoryChangesW(
            handle, ctypes.byref(buf), len(buf), bool(subtree),
            FILE_NOTIFY_ALL, ctypes.byref(ret), None, None,
        )
        ts = time.time()
        if not ok or ret.value == 0:
            break
        for action, name in parse_events(buf, ret.value):
            ev_queue.put((ts, action, name))


def wait_flag(path, timeout=30.0):
    deadline = time.time() + timeout
    while not os.path.exists(path):
        if time.time() > deadline:
            raise TimeoutError(f'Timed out waiting for {path}')
        time.sleep(0.01)


def main():
    ctrl = sys.argv[1]
    events = {'basic': [], 'nonrec': [], 'burst': [], 'idle_handles': 0}

    # Test 0: baseline idle wineserver CPU with 0 watches open
    open(os.path.join(ctrl, 'ready_0'), 'w').close()
    wait_flag(os.path.join(ctrl, 'done_0'))

    h_rec = open_dir(os.path.join(ctrl, 'watch_rec'))
    h_nonrec = open_dir(os.path.join(ctrl, 'watch_nonrec'))
    q_rec, q_nonrec = queue.Queue(), queue.Queue()
    stop_1 = threading.Event()
    r1, r2 = threading.Event(), threading.Event()
    t1 = threading.Thread(target=watch_loop, args=(h_rec, True, q_rec, stop_1, r1), daemon=True)
    t2 = threading.Thread(target=watch_loop, args=(h_nonrec, False, q_nonrec, stop_1, r2), daemon=True)
    t1.start()
    t2.start()
    r1.wait()
    r2.wait()
    time.sleep(0.2)
    open(os.path.join(ctrl, 'ready_1'), 'w').close()

    wait_flag(os.path.join(ctrl, 'done_1'))
    time.sleep(0.25)
    stop_1.set()
    kernel32.CancelIoEx(h_rec, None)
    kernel32.CancelIoEx(h_nonrec, None)
    t1.join(timeout=2)
    t2.join(timeout=2)
    kernel32.CloseHandle(h_rec)
    kernel32.CloseHandle(h_nonrec)
    while not q_rec.empty():
        events['basic'].append(q_rec.get())
    while not q_nonrec.empty():
        events['nonrec'].append(q_nonrec.get())

    # Test 2: 40 short-lived files
    h_burst = open_dir(os.path.join(ctrl, 'watch_burst'))
    q_burst = queue.Queue()
    stop_2 = threading.Event()
    rb = threading.Event()
    tb = threading.Thread(target=watch_loop, args=(h_burst, True, q_burst, stop_2, rb), daemon=True)
    tb.start()
    rb.wait()
    time.sleep(0.2)
    open(os.path.join(ctrl, 'ready_2'), 'w').close()

    wait_flag(os.path.join(ctrl, 'done_2'))
    time.sleep(0.25)
    stop_2.set()
    kernel32.CancelIoEx(h_burst, None)
    tb.join(timeout=2)
    kernel32.CloseHandle(h_burst)
    while not q_burst.empty():
        events['burst'].append(q_burst.get())

    # Test 3: 50 simultaneous recursive watches over populated directories
    handles = []
    threads = []
    stop_3 = threading.Event()
    q_idle = queue.Queue()
    for i in range(50):
        d = os.path.join(ctrl, 'watch_50', f'd_{i:02d}')
        h = open_dir(d)
        handles.append(h)
        ri = threading.Event()
        ti = threading.Thread(target=watch_loop, args=(h, True, q_idle, stop_3, ri), daemon=True)
        ti.start()
        ri.wait()
        threads.append(ti)
    events['idle_handles'] = len(handles)
    time.sleep(0.3)
    open(os.path.join(ctrl, 'ready_3'), 'w').close()

    wait_flag(os.path.join(ctrl, 'done_3'))
    stop_3.set()
    for h in handles:
        kernel32.CancelIoEx(h, None)
    for ti in threads:
        ti.join(timeout=2)
    for h in handles:
        kernel32.CloseHandle(h)

    with open(os.path.join(ctrl, 'results.json'), 'w') as f:
        json.dump(events, f, indent=2)


if __name__ == '__main__':
    main()
"""


def read_rusage(pid):
    buf = _RusageInfoV4()
    if _LIBSYSTEM.proc_pid_rusage(int(pid), 4, ctypes.byref(buf)) != 0:
        return None
    return (buf.ri_user_time + buf.ri_system_time) * _TICKS_TO_SEC


def list_pids(pattern):
    out = subprocess.check_output(['/bin/ps', '-axo', 'pid=,command='], text=True)
    found = []
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        cmd = parts[1]
        first = cmd.split()[0]
        if pattern == 'wineserver':
            if os.path.basename(first) == 'wineserver':
                found.append(int(parts[0]))
        elif pattern in cmd and os.path.basename(first) not in ('zsh', 'bash', 'sh', 'pkill', 'grep'):
            found.append(int(parts[0]))
    return found


def wait_for(path, timeout=45.0):
    deadline = time.monotonic() + timeout
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f'Timed out waiting for {path}')
        time.sleep(0.02)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-app', type=Path, default=DEFAULT_WINE_APP)
    parser.add_argument('--win-python', type=Path, default=DEFAULT_WIN_PY)
    args = parser.parse_args()

    wine = str(args.runtime_app / 'Contents/MacOS/wine')
    wineserver = str(args.runtime_app / 'Contents/MacOS/wineserver')

    with tempfile.TemporaryDirectory(prefix='fsevents-gate-') as tmp:
        root = Path(tmp).resolve()
        prefix = root / 'prefix'
        home = root / 'home'
        ctrl = root / 'ctrl'
        home.mkdir(parents=True)
        (ctrl / 'watch_rec/sub').mkdir(parents=True)
        (ctrl / 'watch_nonrec/sub').mkdir(parents=True)
        (ctrl / 'watch_burst').mkdir(parents=True)
        for i in range(50):
            d = ctrl / f'watch_50/d_{i:02d}'
            d.mkdir(parents=True)
            for j in range(45):
                (d / f'seed_{j:02d}.dat').write_bytes(b'x')

        probe_py = root / 'probe.py'
        probe_py.write_text(WINDOWS_PROBE_SCRIPT)

        env = os.environ.copy()
        env.update({
            'HOME': str(home),
            'WINEPREFIX': str(prefix),
            'WINEDLLOVERRIDES': 'mscoree=d;mshtml=d',
            'WINEDEBUG': '-all',
            'WINE_4K_PAGES': '0',
        })
        if list_pids('wineserver'):
            raise RuntimeError(f'Another wineserver is already running: {list_pids("wineserver")}')
        subprocess.run([wine, 'wineboot', '-i'], env=env, cwd=root,
                       stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, check=True, timeout=120)

        win_ctrl = 'Z:' + str(ctrl).replace('/', '\\')
        win_probe = 'Z:' + str(probe_py).replace('/', '\\')
        proc = subprocess.Popen(
            [wine, str(args.win_python), win_probe, win_ctrl],
            env=env, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            wait_for(ctrl / 'ready_0')
            srv_candidates = list_pids('wineserver')
            if len(srv_candidates) != 1:
                raise RuntimeError(f'Expected 1 wineserver PID, saw {srv_candidates}')
            srv_pid = srv_candidates[0]
            time.sleep(0.5)
            b0 = read_rusage(srv_pid)
            bt0 = time.monotonic()
            time.sleep(3.0)
            b1 = read_rusage(srv_pid)
            baseline_cpu_pct = 100.0 * (b1 - b0) / max(0.1, time.monotonic() - bt0)
            (ctrl / 'done_0').write_text('ok')

            wait_for(ctrl / 'ready_1')
            op_times = {}

            p_create = ctrl / 'watch_rec/hello.txt'
            op_times['create'] = time.time()
            p_create.write_text('one')
            time.sleep(0.05)

            op_times['modify'] = time.time()
            with open(p_create, 'a') as f:
                f.write('-two')
            time.sleep(0.05)

            p_renamed = ctrl / 'watch_rec/sub/hello_renamed.txt'
            op_times['rename'] = time.time()
            p_create.rename(p_renamed)
            time.sleep(0.05)

            op_times['delete'] = time.time()
            p_renamed.unlink()
            time.sleep(0.05)

            (ctrl / 'watch_nonrec/sub/ignored.txt').write_text('no')
            (ctrl / 'watch_nonrec/hit.txt').write_text('yes')
            (ctrl / 'done_1').write_text('ok')

            wait_for(ctrl / 'ready_2')
            for i in range(40):
                bp = ctrl / f'watch_burst/short_{i:02d}.txt'
                bp.write_text(str(i))
                time.sleep(0.060)
                bp.unlink()
            (ctrl / 'done_2').write_text('ok')

            wait_for(ctrl / 'ready_3')
            time.sleep(0.5)
            cpu_0 = read_rusage(srv_pid)
            t0 = time.monotonic()
            time.sleep(5.0)
            cpu_1 = read_rusage(srv_pid)
            dt = time.monotonic() - t0
            idle_cpu_pct = 100.0 * (cpu_1 - cpu_0) / max(0.1, dt)
            idle_delta_cpu_pct = max(0.0, idle_cpu_pct - baseline_cpu_pct)
            (ctrl / 'done_3').write_text('ok')

            out, _ = proc.communicate(timeout=30)
            if proc.returncode != 0:
                raise RuntimeError(f'Windows probe failed ({proc.returncode}):\n{out}')
        finally:
            if proc.poll() is None:
                proc.kill()
            subprocess.run([wineserver, '-k'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        import json
        res = json.loads((ctrl / 'results.json').read_text())

        # Check Test 1
        basic = res['basic']
        added = [e for e in basic if e[1] == 1 and e[2] == 'hello.txt']
        modified = [e for e in basic if e[1] == 3 and 'hello' in e[2] and e[0] >= op_times['modify']]
        renamed_old = [e for e in basic if e[1] == 4 and e[2] == 'hello.txt']
        renamed_new = [e for e in basic if e[1] == 5 and e[2] == r'sub\hello_renamed.txt']
        removed = [e for e in basic if e[1] == 2 and e[2] == r'sub\hello_renamed.txt']
        # Also accept ADDED/REMOVED equivalents if kernel split cross-dir rename
        rename_ok = (bool(renamed_old) and bool(renamed_new)) or (
            any(e[1] == 2 and e[2] == 'hello.txt' for e in basic)
            and any(e[1] == 1 and e[2] == r'sub\hello_renamed.txt' for e in basic)
        )
        nonrec_names = {e[2] for e in res['nonrec']}
        nonrec_ok = ('hit.txt' in nonrec_names) and (r'sub\ignored.txt' not in nonrec_names)

        latencies_ms = {}
        if added:
            latencies_ms['create'] = round((added[0][0] - op_times['create']) * 1000.0, 2)
        if modified:
            latencies_ms['modify'] = round((modified[0][0] - op_times['modify']) * 1000.0, 2)
        if renamed_new:
            latencies_ms['rename'] = round((renamed_new[0][0] - op_times['rename']) * 1000.0, 2)
        if removed:
            latencies_ms['delete'] = round((removed[0][0] - op_times['delete']) * 1000.0, 2)

        # Check Test 2: 40/40 creates & deletes
        burst = res['burst']
        burst_created = {e[2] for e in burst if e[1] == 1 and e[2].startswith('short_')}
        burst_deleted = {e[2] for e in burst if e[1] == 2 and e[2].startswith('short_')}

        summary = {
            'basic_create': bool(added),
            'basic_modify': bool(modified),
            'basic_rename_or_move': rename_ok,
            'basic_delete': bool(removed),
            'nonrec_filtered_ok': nonrec_ok,
            'latencies_ms': latencies_ms,
            'burst_created': len(burst_created),
            'burst_deleted': len(burst_deleted),
            'baseline_0_dirs_cpu_pct': round(baseline_cpu_pct, 3),
            'idle_50_dirs_handles': res['idle_handles'],
            'idle_50_dirs_cpu_pct': round(idle_cpu_pct, 3),
            'idle_delta_50_dirs_cpu_pct': round(idle_delta_cpu_pct, 3),
        }
        print(json.dumps(summary, indent=2))

        max_lat = max(latencies_ms.values()) if latencies_ms else 9999.0
        ok = (
            summary['basic_create']
            and summary['basic_modify']
            and summary['basic_rename_or_move']
            and summary['basic_delete']
            and summary['nonrec_filtered_ok']
            and max_lat < 100.0
            and len(burst_created) == 40
            and len(burst_deleted) == 40
            and idle_delta_cpu_pct < 0.5
        )
        if not ok:
            print('Raw basic events:', basic, file=sys.stderr)
            print('Raw nonrec events:', res['nonrec'], file=sys.stderr)
            sys.exit(1)


if __name__ == '__main__':
    main()
