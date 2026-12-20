#!/usr/bin/env python3
"""Reproducible A/B performance benchmark harness for UEFN on Apple Silicon.

Clones a warm UEFN MetalSharp seed via APFS copy-on-write so trials never mutate
the user's live profile, runs UEFN through bin/run-mullion-uefn.py, samples
macOS kernel rusage_info_v4 counters, vm_stat/swap deltas, Metal performance
metrics via /usr/bin/metalperftrace, and optional MCP viewport/selection latency.
"""
import argparse
import ctypes
import datetime
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.runtime.presets import LAUNCH_PRESETS, PRESET_NAMES

DEFAULT_SEED = Path.home() / 'Library/Application Support/UEFN MetalSharp'
DEFAULT_GAME = ROOT / '.runtime/apple-silicon/prefix/drive_c/Program Files/Epic Games/Fortnite'
DEFAULT_PROJECT = ROOT / '.runtime/projects/SmallTest-Recovered/SmallTest.uefnproject'
V6_FSEVENTS_APP = Path.home() / 'Library/Caches/UEFN-Bench/MetalSharp-Wine-6.0-fsevents.app'
V14_APP = Path.home() / 'Library/Caches/UEFN-Bench/MetalSharp-Wine-14.0.app'
V14_FSEVENTS_APP = Path.home() / 'Library/Caches/UEFN-Bench/MetalSharp-Wine-14.0-fsevents.app'
LOG_REL = Path('prefix/drive_c/users/elyager/AppData/Local/UnrealEditorFortnite/Saved/Logs/UnrealEditorFortnite.log')
EDITOR_INI_REL = Path('prefix/drive_c/users/elyager/AppData/Local/UnrealEditorFortnite/Saved/Config/WindowsEditor/Editor.ini')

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


def read_rusage(pid):
    buf = _RusageInfoV4()
    if _LIBSYSTEM.proc_pid_rusage(int(pid), 4, ctypes.byref(buf)) != 0:
        return None
    return {
        'user_s': buf.ri_user_time * _TICKS_TO_SEC,
        'sys_s': buf.ri_system_time * _TICKS_TO_SEC,
        'pageins': buf.ri_pageins,
        'rss_gib': buf.ri_resident_size / (1024 ** 3),
        'phys_footprint_gib': buf.ri_phys_footprint / (1024 ** 3),
        'max_phys_footprint_gib': buf.ri_lifetime_max_phys_footprint / (1024 ** 3),
        'disk_read_mib': buf.ri_diskio_bytesread / (1024 ** 2),
        'disk_write_mib': buf.ri_diskio_byteswritten / (1024 ** 2),
        'qos_default_s': buf.ri_cpu_time_qos_default * _TICKS_TO_SEC,
        'qos_user_initiated_s': buf.ri_cpu_time_qos_user_initiated * _TICKS_TO_SEC,
        'qos_user_interactive_s': buf.ri_cpu_time_qos_user_interactive * _TICKS_TO_SEC,
        'instructions': buf.ri_instructions,
        'cycles': buf.ri_cycles,
        'billed_energy': buf.ri_billed_energy,
        'serviced_energy': buf.ri_serviced_energy,
    }


def parse_pmset_battery(output):
    """Parse ``pmset -g batt`` output into power source, charge percent, and remaining time."""
    if not output:
        return {}
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    info = {}
    if lines:
        m_src = re.search(r"Now drawing from '([^']+)'", lines[0])
        if m_src:
            info['power_source'] = m_src.group(1)
    for line in lines[1:]:
        m_pct = re.search(r'(\d+)%', line)
        if m_pct:
            info['percent'] = int(m_pct.group(1))
        m_rem = re.search(r'(\d+:\d+)\s+remaining', line)
        if m_rem:
            info['remaining'] = m_rem.group(1)
        break
    return info


def parse_smart_battery_plist(raw_bytes):
    """Parse ``ioreg -r -c AppleSmartBattery -a`` XML plist output."""
    if not raw_bytes:
        return {}
    try:
        entries = plistlib.loads(raw_bytes)
    except Exception:
        return {}
    if not isinstance(entries, list) or not entries:
        return {}
    batt = entries[0]
    if not isinstance(batt, dict):
        return {}
    telemetry = batt.get('PowerTelemetryData') or {}
    raw_amp = batt.get('InstantAmperage')
    if isinstance(raw_amp, int) and raw_amp >= (1 << 63):
        raw_amp -= (1 << 64)
    return {
        'external_connected': batt.get('ExternalConnected'),
        'is_charging': batt.get('IsCharging'),
        'current_capacity_pct': batt.get('CurrentCapacity'),
        'raw_current_mah': batt.get('AppleRawCurrentCapacity'),
        'raw_max_mah': batt.get('AppleRawMaxCapacity'),
        'voltage_mv': batt.get('Voltage'),
        'instant_amperage_ma': raw_amp,
        'system_load_mw': telemetry.get('SystemLoad'),
        'system_power_in_mw': telemetry.get('SystemPowerIn'),
        'system_energy_consumed_mwh': telemetry.get('SystemEnergyConsumed'),
    }


def read_power_telemetry():
    """Capture host power source, battery percentage/capacity, and energy telemetry."""
    data = {}
    try:
        pmset_out = subprocess.check_output(['/usr/bin/pmset', '-g', 'batt'], text=True, timeout=3)
        data.update(parse_pmset_battery(pmset_out))
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        ioreg_bytes = subprocess.check_output(['/usr/sbin/ioreg', '-r', '-c', 'AppleSmartBattery', '-a'], timeout=3)
        data.update(parse_smart_battery_plist(ioreg_bytes))
    except (OSError, subprocess.SubprocessError):
        pass
    return data


def compute_power_delta(before, after, duration_s):
    """Compute battery drain and energy deltas across a benchmark trial."""
    if not before and not after:
        return {}
    elapsed_h = max(duration_s, 0.1) / 3600.0
    delta = {
        'power_source_start': before.get('power_source'),
        'power_source_end': after.get('power_source'),
        'duration_s': round(duration_s, 2),
    }
    pct_before = before.get('current_capacity_pct', before.get('percent'))
    pct_after = after.get('current_capacity_pct', after.get('percent'))
    if isinstance(pct_before, (int, float)) and isinstance(pct_after, (int, float)):
        pct_drop = round(pct_before - pct_after, 2)
        delta['battery_pct_start'] = pct_before
        delta['battery_pct_end'] = pct_after
        delta['battery_drain_pct'] = pct_drop
        delta['drain_pct_per_hour'] = round(pct_drop / elapsed_h, 2)
    mah_before = before.get('raw_current_mah')
    mah_after = after.get('raw_current_mah')
    if isinstance(mah_before, (int, float)) and isinstance(mah_after, (int, float)):
        mah_drop = round(mah_before - mah_after, 2)
        delta['battery_mah_start'] = mah_before
        delta['battery_mah_end'] = mah_after
        delta['battery_drain_mah'] = mah_drop
        delta['drain_mah_per_hour'] = round(mah_drop / elapsed_h, 2)
    e_before = before.get('system_energy_consumed_mwh')
    e_after = after.get('system_energy_consumed_mwh')
    if isinstance(e_before, (int, float)) and isinstance(e_after, (int, float)) and e_after >= e_before:
        delta['system_energy_mwh_delta'] = round(e_after - e_before, 2)
    load_vals = [v for v in (before.get('system_load_mw'), after.get('system_load_mw')) if isinstance(v, (int, float))]
    if load_vals:
        delta['avg_system_load_w'] = round((sum(load_vals) / len(load_vals)) / 1000.0, 2)
    return delta


def read_host_vm():
    vm_out = subprocess.check_output(['/usr/bin/vm_stat'], text=True)
    stats = {}
    for line in vm_out.splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            v = v.strip().rstrip('.')
            if v.isdigit():
                stats[k.strip()] = int(v)
    swap_out = subprocess.check_output(['/usr/sbin/sysctl', '-n', 'vm.swapusage'], text=True)
    m = re.search(r'used\s*=\s*([0-9.]+)([MG])', swap_out)
    swap_used_mib = 0.0
    if m:
        val = float(m.group(1))
        swap_used_mib = val * 1024.0 if m.group(2) == 'G' else val
    return {
        'pages_free': stats.get('Pages free', 0),
        'pageins': stats.get('Pageins', 0),
        'pageouts': stats.get('Pageouts', 0),
        'swapins': stats.get('Swapins', 0),
        'swapouts': stats.get('Swapouts', 0),
        'swap_used_mib': round(swap_used_mib, 2),
    }


WINE_PROC_PATTERNS = (
    'UnrealEditorFortnite-Win64-Shipping.exe',
    'wineserver',
    'EpicWebHelper.exe',
    'winedevice.exe',
    'CrashReportClientEditor.exe',
    'services.exe',
    'plugplay.exe',
    'svchost.exe',
    'explorer.exe',
    'rpcss.exe',
    'lsass.exe',
)


def _cmd_matches_pattern(cmd, pat):
    first = cmd.split(None, 1)[0]
    base = os.path.basename(first)
    if base in ('zsh', 'bash', 'sh', 'pkill', 'pgrep', 'grep', 'rg', 'python3', 'python', 'Python'):
        return False
    if pat == 'wineserver':
        return cmd.rstrip().endswith('/wineserver') or base == 'wineserver'
    return pat in cmd


def list_matching_pids(pattern):
    out = subprocess.check_output(['/bin/ps', '-axo', 'pid=,command='], text=True)
    found = set()
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        pid, cmd = int(parts[0]), parts[1]
        if _cmd_matches_pattern(cmd, pattern):
            found.add(pid)
    return found


def list_all_wine_pids():
    out = subprocess.check_output(['/bin/ps', '-axo', 'pid=,command='], text=True)
    found = set()
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        pid, cmd = int(parts[0]), parts[1]
        if any(_cmd_matches_pattern(cmd, pat) for pat in WINE_PROC_PATTERNS):
            found.add(pid)
    return found


def check_wine_hygiene():
    stray = {}
    for pat in WINE_PROC_PATTERNS:
        pids = sorted(list_matching_pids(pat))
        if pids:
            stray[pat] = pids
    return stray


def find_trial_pids(baseline_editors, baseline_servers):
    """Find editor and wineserver PIDs newly spawned by this trial."""
    new_editors = sorted(list_matching_pids('UnrealEditorFortnite-Win64-Shipping.exe') - baseline_editors)
    new_servers = sorted(list_matching_pids('wineserver') - baseline_servers)
    return (new_editors[-1] if new_editors else None, new_servers[-1] if new_servers else None)


def capture_vmmap_summary(pid):
    if not pid:
        return None
    try:
        out = subprocess.check_output(['/usr/bin/vmmap', '--summary', str(pid)],
                                      text=True, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    regions = []
    in_table = False
    for line in out.splitlines():
        if line.startswith('REGION TYPE'):
            in_table = True
            continue
        if in_table:
            if line.startswith('===='):
                continue
            if not line.strip() or line.startswith('TOTAL'):
                if line.startswith('TOTAL'):
                    regions.append(line.strip())
                break
            regions.append(line.strip())
    return regions


_IDLE_WAIT_SYSCALLS = (
    '__ulock_wait', '__semwait_signal', '__wait4', 'mach_msg2_trap',
    '__workq_kernreturn', 'semaphore_wait_signal_trap', '__psynch_cvwait',
    'kevent', '__select', 'poll', 'read  (in libsystem_kernel',
)


def _classify_sample_frame(frame):
    low = frame.lower()
    if any(tok in low for tok in _IDLE_WAIT_SYSCALLS):
        return 'idle_wait'
    if 'lock_shared' in low or 'writeprioritymutex' in low:
        return 'fex_lock_shared'
    if 'fex' in low or 'xtajit' in low:
        return 'fex'
    if 'ntdll' in low or 'win32u' in low or 'wine' in low:
        return 'wine_ntdll'
    if 'mullion' in low or 'dxmt' in low or 'd3d11' in low or 'd3d12' in low:
        return 'mullion_dxmt'
    if 'metal' in low or 'agx' in low or 'ioaccelerator' in low or 'quartzcore' in low:
        return 'metal'
    if 'libsystem_kernel' in low or 'libsystem_pthread' in low or 'libsystem_c' in low or 'swtch' in low:
        return 'kernel_active'
    if '???' in low or '<unknown' in low or 'jit' in low or '0x' in low:
        return 'jit_anon'
    return 'other'


def capture_cpu_sample(pid, duration_s=5):
    if not pid:
        return None
    try:
        out = subprocess.check_output(
            ['/usr/bin/sample', str(pid), str(max(1, int(duration_s))), '-mayDie'],
            text=True, stderr=subprocess.DEVNULL, timeout=max(20, int(duration_s) + 15),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    buckets = {
        'idle_wait': 0,
        'jit_anon': 0,
        'fex_lock_shared': 0,
        'fex': 0,
        'wine_ntdll': 0,
        'mullion_dxmt': 0,
        'metal': 0,
        'kernel_active': 0,
        'other': 0,
    }
    top_active = []
    in_top = False
    for line in out.splitlines():
        if line.startswith('Sort by top of stack'):
            in_top = True
            continue
        if in_top:
            if not line.strip():
                if sum(buckets.values()) > 0:
                    break
                continue
            m = re.match(r'^\s*(.+?)\s+(\d+)\s*$', line)
            if not m:
                continue
            frame, count = m.group(1).strip(), int(m.group(2))
            bucket = _classify_sample_frame(frame)
            buckets[bucket] += count
            if bucket != 'idle_wait' and len(top_active) < 15:
                top_active.append({'frame': frame, 'samples': count, 'bucket': bucket})
    total = sum(buckets.values())
    if total == 0:
        return None
    active_total = total - buckets['idle_wait']
    active_pct = ({k: round(100.0 * v / active_total, 1) for k, v in buckets.items() if k != 'idle_wait' and v > 0}
                  if active_total > 0 else {})
    return {
        'total_samples': total,
        'active_samples': active_total,
        'active_buckets_pct': active_pct,
        'top_active_frames': top_active,
    }


def inspect_runtime_metadata(app_dir):
    wine_bin = app_dir / 'Contents/MacOS/wine'
    has_hw_tso = False
    if wine_bin.is_file():
        try:
            ent = subprocess.check_output(
                ['/usr/bin/codesign', '-d', '--entitlements', ':-', str(wine_bin)],
                text=True, stderr=subprocess.DEVNULL, timeout=10,
            )
            has_hw_tso = 'com.apple.developer.cross-architecture-support' in ent
        except (OSError, subprocess.SubprocessError):
            pass
    fex_dir = app_dir / 'Contents/lib/wine/aarch64-windows'
    fex_bins = sorted(p.name for p in fex_dir.glob('*fex*.dll')) if fex_dir.is_dir() else []
    return {
        'app': str(app_dir),
        'has_hw_tso_entitlement': has_hw_tso,
        'fex_binaries': fex_bins,
    }


def ensure_cef_gpu_off_ini(state_dir):
    ini = state_dir / EDITOR_INI_REL
    if not ini.is_file():
        return
    text = ini.read_text(encoding='utf-8', errors='replace')
    if 'r.CEFGPUAcceleration=' in text:
        return
    if '[ConsoleVariables]' in text:
        text = text.replace('[ConsoleVariables]', '[ConsoleVariables]\nr.CEFGPUAcceleration=0', 1)
    else:
        text += '\n[ConsoleVariables]\nr.CEFGPUAcceleration=0\n'
    ini.write_text(text, encoding='utf-8')


def detect_seed_runtime_app(seed_dir):
    """Return a newer bundled Wine runtime (e.g. 14.0 FSEvents) if present in seed_dir."""
    candidate = Path(seed_dir) / 'MetalSharp-Wine-14.0-fsevents.app'
    return candidate if candidate.is_dir() else None


def clone_seed(seed_dir, target_dir, *, clone_runtime=False, cef_gpu_off=False, runtime_app=None):
    target_dir.mkdir(parents=True, exist_ok=True)
    app_src = seed_dir / 'MetalSharp-Wine.app'
    if runtime_app is not None:
        (target_dir / 'MetalSharp-Wine.app').symlink_to(runtime_app, target_is_directory=True)
    elif app_src.exists():
        if clone_runtime:
            subprocess.run(['/bin/cp', '-cR', str(app_src), str(target_dir / 'MetalSharp-Wine.app')], check=True)
        else:
            (target_dir / 'MetalSharp-Wine.app').symlink_to(app_src, target_is_directory=True)
    for item in ('prefix', 'cache', 'home'):
        src = seed_dir / item
        if src.exists():
            subprocess.run(['/bin/cp', '-cR', str(src), str(target_dir / item)], check=True)
    if runtime_app is not None and '14.0' in runtime_app.name:
        # Keep Wine 12-rc1's own ws2_32.dll so it never loads Wine 11.20's system32 DLL.
        stock_ws2 = runtime_app / 'Contents/lib/wine/aarch64-windows/ws2_32.dll'
        sys_ws2 = target_dir / 'prefix/drive_c/windows/system32/ws2_32.dll'
        if stock_ws2.is_file() and sys_ws2.parent.is_dir():
            shutil.copy2(stock_ws2, sys_ws2)
    old_log = target_dir / LOG_REL
    if old_log.exists():
        old_log.unlink()
    lock_file = old_log.parent / 'lock'
    if lock_file.exists():
        lock_file.unlink()
    if cef_gpu_off:
        ensure_cef_gpu_off_ini(target_dir)


def parse_uefn_log(log_path):
    if not log_path.is_file():
        return {}
    text = log_path.read_text(encoding='utf-8', errors='replace')
    info = {}
    m = re.search(r'RHI (D3D1[12] with Feature Level SM[56] is supported and will be used\.)', text)
    if m:
        info['rhi'] = m.group(1)
    m = re.search(r'\(Engine Initialization\) Total time:\s*([0-9.]+)\s*seconds', text)
    if m:
        info['engine_init_s'] = float(m.group(1))
    info['init_done'] = 'Leaving FEngineLoop::Init()' in text
    m = re.search(r'LogModelContextProtocol: Starting MCP server on port (\d+)', text)
    if m:
        info['mcp_port'] = int(m.group(1))
    info['mcp_ready'] = 'LogModelContextProtocol: Starting MCP server' in text
    info['project_opened'] = 'OpenProject_End - Done (Success)' in text
    info['cef_gpu_disabled'] = 'LogCEFBrowser: CEF GPU acceleration disabled' in text
    info['rhi_errors'] = len(re.findall(r'Log(?:D3D1[12])?RHI:\s*Error:', text))
    return info


def dir_stats(path):
    if not path.exists():
        return {'files': 0, 'mib': 0.0}
    files = [p for p in path.rglob('*') if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    return {'files': len(files), 'mib': round(total / (1024 ** 2), 2)}


class McpClient:
    """Minimal HTTP/SSE JSON-RPC 2.0 client for UEFN's ModelContextProtocol server."""

    def __init__(self, port):
        self.url = f'http://127.0.0.1:{port}/mcp'
        self.session_id = None
        self.req_id = 0

    def _post(self, payload, timeout=10.0):
        body = json.dumps(payload).encode('utf-8')
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
        }
        if self.session_id:
            headers['Mcp-Session-Id'] = self.session_id
        req = urllib.request.Request(self.url, data=body, headers=headers, method='POST')
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sid = resp.headers.get('Mcp-Session-Id') or resp.headers.get('mcp-session-id')
            if sid:
                self.session_id = sid
            raw = resp.read().decode('utf-8', errors='replace')
            ctype = resp.headers.get('Content-Type', '')
            if 'text/event-stream' in ctype:
                msgs = []
                for line in raw.splitlines():
                    if line.startswith('data:'):
                        chunk = line[5:].strip()
                        if chunk:
                            msgs.append(json.loads(chunk))
                return msgs[-1] if msgs else {}
            return json.loads(raw) if raw.strip() else {}

    def call_rpc(self, method, params=None, timeout=10.0):
        self.req_id += 1
        payload = {'jsonrpc': '2.0', 'id': self.req_id, 'method': method}
        if params is not None:
            payload['params'] = params
        return self._post(payload, timeout=timeout)

    def notify(self, method, params=None):
        payload = {'jsonrpc': '2.0', 'method': method}
        if params is not None:
            payload['params'] = params
        try:
            self._post(payload, timeout=5.0)
        except urllib.error.HTTPError as err:
            if err.code not in (200, 202, 204):
                raise

    def initialize(self):
        init = self.call_rpc('initialize', {
            'protocolVersion': '2025-03-26',
            'capabilities': {},
            'clientInfo': {'name': 'uefn-bench', 'version': '1.0'},
        })
        self.notify('notifications/initialized')
        return init

    def list_tools(self):
        return self.call_rpc('tools/list', {})

    def call_tool(self, name, arguments=None, timeout=15.0):
        return self.call_rpc('tools/call', {'name': name, 'arguments': arguments or {}}, timeout=timeout)


def _extract_mcp_text(resp):
    res = resp.get('result') if isinstance(resp, dict) else None
    if isinstance(res, dict):
        content = res.get('content')
        if isinstance(content, list):
            return '\n'.join(str(c.get('text', '')) for c in content if isinstance(c, dict))
        return json.dumps(res)
    if isinstance(resp, dict) and resp.get('error'):
        return json.dumps(resp['error'])
    return str(resp)


def run_mcp_viewport_workload(mcp_port, log_path, duration_s=12.0):
    """Probe UEFN MCP schemas/toolsets and run a viewport or RTT probe workload."""
    info = {
        'port': mcp_port,
        'tools': [],
        'tool_schemas': {},
        'described_toolsets': {},
        'toolsets_sample': None,
        'workload_ran': False,
        'note': None,
    }
    client = McpClient(mcp_port)
    last_err = None
    for _ in range(8):
        try:
            client.initialize()
            last_err = None
            break
        except Exception as exc:
            last_err = exc
            time.sleep(0.5)
    if last_err is not None:
        info['note'] = f'MCP probe failed: {last_err}'
        return info
    try:
        tl = client.list_tools()
        tools = (tl.get('result') or {}).get('tools') or []
        tools_by_name = {t.get('name'): t for t in tools if t.get('name')}
        info['tools'] = list(tools_by_name.keys())
        info['tool_schemas'] = {
            n: sorted(((t.get('inputSchema') or {}).get('properties') or {}).keys())
            for n, t in tools_by_name.items()
        }

        parsed_toolsets = {}
        if 'describe_toolset' in tools_by_name:
            desc_props = info['tool_schemas'].get('describe_toolset') or []
            ts_key = next((k for k in ('toolset', 'toolset_name', 'name') if k in desc_props),
                          desc_props[0] if desc_props else 'name')
            for target_ts in (
                'EditorToolset.EditorAppToolset',
                'EditorToolset.LevelToolset',
                'editor_toolset.toolsets.python_scripting.PythonScriptingTools',
            ):
                try:
                    dresp = client.call_tool('describe_toolset', {ts_key: target_ts})
                    raw_text = _extract_mcp_text(dresp)
                    try:
                        parsed = json.loads(raw_text)
                        parsed_toolsets[target_ts] = parsed.get('tools') or []
                        info['described_toolsets'][target_ts] = [
                            {
                                'name': t.get('name'),
                                'required': (t.get('inputSchema') or {}).get('required') or [],
                                'props': sorted(((t.get('inputSchema') or {}).get('properties') or {}).keys()),
                            }
                            for t in parsed_toolsets[target_ts]
                        ]
                    except json.JSONDecodeError:
                        info['described_toolsets'][target_ts] = raw_text[:2000]
                except Exception as exc:
                    info['described_toolsets'][target_ts] = f'error: {exc}'

        # Attempt interactive call_tool invocation if schema allows
        call_props = info['tool_schemas'].get('call_tool') or []
        if 'call_tool' in tools_by_name and call_props:
            ts_arg = next((k for k in ('toolset', 'toolset_name') if k in call_props), None)
            tool_arg = next((k for k in ('tool', 'tool_name', 'name') if k in call_props), None)
            params_arg = next((k for k in ('arguments', 'args', 'parameters', 'params', 'input') if k in call_props), None)

            probe_candidates = []
            home_safe_tools = ('GetCameraTransform', 'GetActiveEditorModes', 'ListEditorModes', 'ListShowFlags', 'GetOpenAssets')
            app_tools = parsed_toolsets.get('EditorToolset.EditorAppToolset', [])
            for preferred in home_safe_tools:
                for t in app_tools:
                    tname = t.get('name') or ''
                    short = tname.split('.')[-1]
                    req = (t.get('inputSchema') or {}).get('required') or []
                    if short == preferred and not req:
                        probe_candidates.append(('EditorToolset.EditorAppToolset', tname, short, {}))
            for t in parsed_toolsets.get('editor_toolset.toolsets.python_scripting.PythonScriptingTools', []):
                tname = t.get('name') or ''
                short = tname.split('.')[-1]
                props = ((t.get('inputSchema') or {}).get('properties') or {})
                code_key = next((k for k in ('code', 'script', 'python_code') if k in props), None)
                if code_key:
                    probe_candidates.append((
                        'editor_toolset.toolsets.python_scripting.PythonScriptingTools',
                        tname,
                        short,
                        {code_key: 'import unreal; print(len(unreal.EditorLevelLibrary.get_all_level_actors()))'},
                    ))

            for ts_cand, full_t, short_t, a_cand in probe_candidates:
                for t_cand in (short_t, full_t):
                    call_args = {}
                    if ts_arg:
                        call_args[ts_arg] = ts_cand
                    if tool_arg:
                        call_args[tool_arg] = t_cand
                    if params_arg:
                        call_args[params_arg] = a_cand
                    try:
                        probe_res = client.call_tool('call_tool', call_args)
                        probe_txt = _extract_mcp_text(probe_res)
                        info.setdefault('probe_calls', []).append({'tool': t_cand, 'response': probe_txt[:400]})
                        is_err = bool(probe_res.get('error')) or (probe_res.get('result') or {}).get('isError')
                        if not is_err:
                            rtts = []
                            n_calls = 12
                            for _ in range(n_calls):
                                s0 = time.monotonic()
                                client.call_tool('call_tool', call_args)
                                rtts.append((time.monotonic() - s0) * 1000.0)
                                time.sleep(max(0.0, (min(duration_s, 10.0) / n_calls) - (time.monotonic() - s0)))
                            info['workload_ran'] = True
                            info['workload_tool'] = t_cand
                            info['mcp_call_median_ms'] = round(statistics.median(rtts), 2)
                            info['mcp_call_p95_ms'] = round(sorted(rtts)[max(0, int(0.95 * len(rtts)) - 1)], 2)
                            return info
                    except Exception as exc:
                        info.setdefault('probe_calls', []).append({'tool': t_cand, 'error': str(exc)})

        # Fallback: measure 12 lightweight read-only MCP RTT calls on list_toolsets
        rtts = []
        n_calls = 12
        for i in range(n_calls):
            s0 = time.monotonic()
            ts_resp = client.call_tool('list_toolsets', {}) if 'list_toolsets' in tools_by_name else client.list_tools()
            rtts.append((time.monotonic() - s0) * 1000.0)
            if i == 0 and info.get('toolsets_sample') is None:
                info['toolsets_sample'] = ts_resp.get('result') or ts_resp.get('error')
            time.sleep(max(0.0, (min(duration_s, 10.0) / n_calls) - (time.monotonic() - s0)))
        info['mcp_rtt_median_ms'] = round(statistics.median(rtts), 2)
        info['mcp_rtt_p95_ms'] = round(sorted(rtts)[max(0, int(0.95 * len(rtts)) - 1)], 2)
        last_probe = (info.get('probe_calls') or [{}])[-1].get('response')
        info['note'] = last_probe or 'MCP active on Home screen; described EditorApp/Level/Python toolsets and measured list_toolsets RTT.'
        return info
    except Exception as exc:
        info['note'] = f'MCP probe failed: {exc}'
        return info


def parse_metalperftrace(path):
    if not path.is_file():
        return None
    raw = path.read_text(encoding='utf-8', errors='replace').strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Handle incomplete NDJSON lines if interrupted before final array rewrite
        rows = []
        for line in raw.splitlines():
            line = line.strip().rstrip(',')
            if line.startswith('{') and line.endswith('}'):
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        data = rows
    if not isinstance(data, list) or not data:
        return None
    # Aggregate across snapshots or pick the primary layer from snapshots
    fps_samples = []
    gpu_ms_samples = []
    cpu_ms_samples = []
    glass_ms_samples = []
    cb_per_s_samples = []
    metal_alloc_mib = None
    pcore_user_s = None
    total_frames = 0
    skipped_frames = 0
    layer_dims = None

    def _layer_stats(layer):
        perf = layer.get('Performance Stats')
        if isinstance(perf, dict) and perf.get('Presented Frame Stats'):
            return perf, perf.get('Presented Frame Stats') or {}, True
        sess = layer.get('Total Session Stats') or {}
        return sess, sess.get('Presented Frame Stats') or {}, False

    for snap in data:
        ru = snap.get('Resource Usage') or {}
        if 'Metal Device Allocated Size (MiB)' in ru:
            metal_alloc_mib = ru['Metal Device Allocated Size (MiB)']
        if 'CPU P-Core User Time (Seconds)' in ru:
            pcore_user_s = ru['CPU P-Core User Time (Seconds)']
        layers = snap.get('Layers') or []
        if not layers:
            continue
        # Select primary layer by active presented frame count first, then largest pixel area
        best = max(layers, key=lambda l: (
            _layer_stats(l)[1].get('Frame Count', 0),
            (l.get('Configuration', {}).get('Width (pixels)', 0) * l.get('Configuration', {}).get('Height (pixels)', 0)),
        ))
        cfg = best.get('Configuration') or {}
        if cfg.get('Width (pixels)'):
            layer_dims = [cfg.get('Width (pixels)'), cfg.get('Height (pixels)')]
        stats_block, pfs, is_interval = _layer_stats(best)
        fc = pfs.get('Frame Count', 0)
        if fc:
            total_frames = (total_frames + fc) if is_interval else max(total_frames, fc)
        sk = (stats_block.get('Skipped Frame Stats') or {}).get('Frame Count', 0)
        if sk:
            skipped_frames = (skipped_frames + sk) if is_interval else max(skipped_frames, sk)
        if pfs.get('FPS', 0) > 0:
            fps_samples.append(pfs['FPS'])
        gpu_avg = (pfs.get('On-GPU Walltime Stats') or {}).get('Average (ms)')
        if gpu_avg is not None and fc > 0:
            gpu_ms_samples.append(gpu_avg)
        cpu_avg = (pfs.get('End-to-end Walltime Stats (CPU)') or {}).get('Average (ms)')
        if cpu_avg is not None and fc > 0:
            cpu_ms_samples.append(cpu_avg)
        glass_avg = (stats_block.get('Frame-On-Glass Interval Stats') or {}).get('Average (ms)')
        if glass_avg is not None and fc > 0:
            glass_ms_samples.append(glass_avg)
        cbps = pfs.get('Command Buffers Per Second')
        if cbps is not None and fc > 0:
            cb_per_s_samples.append(cbps)
    return {
        'snapshots': len(data),
        'layer_size': layer_dims,
        'presented_frames': total_frames,
        'skipped_frames': skipped_frames,
        'fps_mean': round(statistics.mean(fps_samples), 2) if fps_samples else None,
        'fps_median': round(statistics.median(fps_samples), 2) if fps_samples else None,
        'avg_gpu_ms': round(statistics.mean(gpu_ms_samples), 3) if gpu_ms_samples else None,
        'avg_cpu_frame_ms': round(statistics.mean(cpu_ms_samples), 3) if cpu_ms_samples else None,
        'avg_glass_interval_ms': round(statistics.mean(glass_ms_samples), 3) if glass_ms_samples else None,
        'cmd_buffers_per_s': round(statistics.mean(cb_per_s_samples), 2) if cb_per_s_samples else None,
        'metal_alloc_mib': round(metal_alloc_mib, 2) if metal_alloc_mib is not None else None,
        'pcore_user_s': round(pcore_user_s, 3) if pcore_user_s is not None else None,
    }


def run_trial(name, *, seed_dir, game_dir, work_root, renderer, perf_profile,
              directory_poll_ms=500, runtime_app=None, extra_env=None, extra_args=None,
              cef_gpu_off=False, reuse_state_dir=None, workload='startup',
              project_seed=None, settle_s=15.0, timeout_s=300.0, mcp_port=8123,
              capture_vmmap=False, capture_metal=False, capture_sample=False,
              power_mode='auto', preset=None):
    if reuse_state_dir is not None:
        state_dir = reuse_state_dir
        old_log = state_dir / LOG_REL
        if old_log.exists():
            old_log.unlink()
    else:
        state_dir = work_root / name
        clone_seed(seed_dir, state_dir,
                   clone_runtime=(directory_poll_ms != 500 and runtime_app is None),
                   cef_gpu_off=cef_gpu_off,
                   runtime_app=runtime_app)

    project_arg = []
    if workload == 'viewport' and project_seed and project_seed.is_file():
        proj_copy_dir = state_dir / 'bench_project'
        if not proj_copy_dir.exists():
            subprocess.run(['/bin/cp', '-cR', str(project_seed.parent), str(proj_copy_dir)], check=True)
        project_arg = ['--project', str(proj_copy_dir / project_seed.name)]

    cmd = [
        sys.executable, str(ROOT / 'bin/run-mullion-uefn.py'),
        '--state-dir', str(state_dir),
        '--game', str(game_dir),
        '--renderer', renderer,
        '--directory-poll-ms', str(directory_poll_ms),
        '--perf-profile', perf_profile,
        '--power-mode', power_mode,
        *project_arg,
        f'--extra-arg=-ModelContextProtocolPort={mcp_port}',
    ]
    if preset is not None:
        cmd.extend(['--preset', preset])
    if runtime_app is not None:
        cmd.extend(['--runtime-app', str(runtime_app)])
    for item in (extra_env or []):
        cmd.append(f'--env={item}')
    for arg in (extra_args or []):
        cmd.append(f'--extra-arg={arg}')

    vm_before = read_host_vm()
    power_before = read_power_telemetry()
    baseline_all_wine = list_all_wine_pids()
    baseline_editors = list_matching_pids('UnrealEditorFortnite-Win64-Shipping.exe')
    baseline_servers = list_matching_pids('wineserver')
    log_path = state_dir / LOG_REL
    metal_json_path = state_dir / 'metal.json'
    if metal_json_path.exists():
        metal_json_path.unlink()

    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, start_new_session=True)
    metal_proc = None
    wall_to_init = None
    wall_to_mcp = None
    settle_start = None
    settle_editor_start = None
    settle_server_start = None
    last_editor = None
    last_server = None
    peak_footprint = 0.0
    vmmap_summary = None
    cpu_sample = None
    mcp_info = None
    timed_out = False
    launcher_output = ''
    try:
        while proc.poll() is None:
            now = time.monotonic()
            elapsed = now - started
            ed_pid, srv_pid = find_trial_pids(baseline_editors, baseline_servers)
            ed_u = read_rusage(ed_pid) if ed_pid else None
            srv_u = read_rusage(srv_pid) if srv_pid else None
            if ed_u:
                last_editor = ed_u
                peak_footprint = max(peak_footprint, ed_u['max_phys_footprint_gib'], ed_u['phys_footprint_gib'])
            if srv_u:
                last_server = srv_u

            log_info = parse_uefn_log(log_path)
            if wall_to_init is None and log_info.get('init_done'):
                wall_to_init = elapsed
            if wall_to_mcp is None and log_info.get('mcp_ready'):
                wall_to_mcp = elapsed
                settle_start = now
                settle_editor_start = ed_u
                settle_server_start = srv_u
                if capture_metal and ed_pid and Path('/usr/bin/metalperftrace').is_file():
                    metal_proc = subprocess.Popen(
                        ['/usr/bin/metalperftrace', 'listen', '--pid', str(ed_pid),
                         '--interval', '1.0', '--json', '--output', str(metal_json_path)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                if workload == 'viewport':
                    actual_port = log_info.get('mcp_port') or mcp_port
                    mcp_info = run_mcp_viewport_workload(actual_port, log_path, duration_s=settle_s)
            if settle_start is not None and (now - settle_start) >= settle_s:
                if capture_sample and ed_pid:
                    cpu_sample = capture_cpu_sample(ed_pid, duration_s=min(10, max(3, int(settle_s // 2))))
                if capture_vmmap and ed_pid:
                    vmmap_summary = capture_vmmap_summary(ed_pid)
                break
            if elapsed >= timeout_s:
                timed_out = True
                break
            time.sleep(0.5)
    finally:
        if metal_proc is not None and metal_proc.poll() is None:
            metal_proc.send_signal(signal.SIGINT)
            try:
                metal_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                metal_proc.kill()
                metal_proc.wait(timeout=3)
        server_bin = (runtime_app / 'Contents/MacOS/wineserver') if runtime_app else (state_dir / 'MetalSharp-Wine.app/Contents/MacOS/wineserver')
        if server_bin.exists():
            for flag in ('-k9', '-w'):
                try:
                    subprocess.run([str(server_bin), flag],
                                   env={'WINEPREFIX': str(state_dir / 'prefix')},
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        try:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    launcher_output, _ = proc.communicate(timeout=10)
                except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                    if proc.poll() is None:
                        proc.kill()
                    try:
                        launcher_output, _ = proc.communicate(timeout=5)
                    except subprocess.TimeoutExpired:
                        launcher_output = ''
            else:
                try:
                    launcher_output, _ = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    launcher_output = ''
        except OSError:
            launcher_output = ''
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            leaked = list_all_wine_pids() - baseline_all_wine
            if not leaked:
                break
            for pid in leaked:
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            time.sleep(0.2)
        time.sleep(2.0)
    leaked_after = sorted(list_all_wine_pids() - baseline_all_wine)
    if wall_to_init is None and launcher_output.strip():
        print('Launcher output:\n' + launcher_output.strip(), flush=True)

    vm_after = read_host_vm()
    power_after = read_power_telemetry()
    wall_total_s = time.monotonic() - started
    power_delta = compute_power_delta(power_before, power_after, wall_total_s)
    final_log = parse_uefn_log(log_path)
    steady = {}
    if settle_start and settle_editor_start and last_editor:
        dt = max(0.1, time.monotonic() - settle_start)
        ed_cpu = (last_editor['user_s'] + last_editor['sys_s']) - (settle_editor_start['user_s'] + settle_editor_start['sys_s'])
        steady['editor_cpu_pct'] = round(100.0 * ed_cpu / dt, 1)
        if 'billed_energy' in last_editor and 'billed_energy' in settle_editor_start:
            steady['editor_billed_energy_delta'] = max(0, last_editor['billed_energy'] - settle_editor_start['billed_energy'])
        if settle_server_start and last_server:
            srv_cpu = (last_server['user_s'] + last_server['sys_s']) - (settle_server_start['user_s'] + settle_server_start['sys_s'])
            steady['wineserver_cpu_pct'] = round(100.0 * srv_cpu / dt, 1)

    result = {
        'name': name,
        'preset': preset,
        'power_mode': power_mode,
        'renderer': renderer,
        'perf_profile': perf_profile,
        'directory_poll_ms': directory_poll_ms,
        'runtime_app': str(runtime_app) if runtime_app else None,
        'cef_gpu_off': cef_gpu_off,
        'extra_env': extra_env or [],
        'reused_state': reuse_state_dir is not None,
        'timed_out': timed_out,
        'rhi': final_log.get('rhi'),
        'rhi_errors': final_log.get('rhi_errors', 0),
        'cef_gpu_disabled_logged': final_log.get('cef_gpu_disabled', False),
        'project_opened': final_log.get('project_opened', False),
        'engine_init_s': final_log.get('engine_init_s'),
        'wall_to_init_s': round(wall_to_init, 2) if wall_to_init is not None else None,
        'wall_to_mcp_s': round(wall_to_mcp, 2) if wall_to_mcp is not None else None,
        'wall_total_s': round(wall_total_s, 2),
        'peak_phys_footprint_gib': round(peak_footprint, 3),
        'editor_final': {k: round(v, 3) if isinstance(v, float) else v for k, v in (last_editor or {}).items()},
        'wineserver_final': {k: round(v, 3) if isinstance(v, float) else v for k, v in (last_server or {}).items()},
        'steady_state': steady,
        'power_delta': power_delta,
        'host_vm_delta': {
            'pageouts': vm_after['pageouts'] - vm_before['pageouts'],
            'swapouts': vm_after['swapouts'] - vm_before['swapouts'],
            'swap_used_delta_mib': round(vm_after['swap_used_mib'] - vm_before['swap_used_mib'], 2),
            'free_pages_start': vm_before['pages_free'],
        },
        'metal': parse_metalperftrace(metal_json_path) if capture_metal else None,
        'mcp': mcp_info,
        'leaked_wine_pids': len(leaked_after),
        'fex_cache': {
            'cache_fex': dir_stats(state_dir / 'cache/fex'),
            'local_fex': dir_stats(state_dir / 'prefix/drive_c/users/elyager/AppData/Local/FEX'),
            'home_fex': dir_stats(state_dir / 'home/.fex-emu'),
        },
        'runtime_meta': inspect_runtime_metadata(runtime_app or (state_dir / 'MetalSharp-Wine.app')),
        'cpu_sample': cpu_sample,
        'vmmap_summary': vmmap_summary,
    }
    return result, state_dir


def summarize_comparison_table(report):
    """Build structured comparison rows from recorded trials without fabricating missing values."""
    rows = []
    for trial in report.get('trials') or []:
        metal = trial.get('metal') or {}
        steady = trial.get('steady_state') or {}
        power = trial.get('power_delta') or {}
        rows.append({
            'name': trial.get('name'),
            'preset': trial.get('preset'),
            'power_mode': trial.get('power_mode'),
            'renderer': trial.get('renderer'),
            'perf_profile': trial.get('perf_profile'),
            'wall_to_init_s': trial.get('wall_to_init_s'),
            'fps_median': metal.get('fps_median'),
            'fps_mean': metal.get('fps_mean'),
            'avg_gpu_ms': metal.get('avg_gpu_ms'),
            'editor_cpu_pct': steady.get('editor_cpu_pct'),
            'peak_phys_footprint_gib': trial.get('peak_phys_footprint_gib'),
            'battery_drain_pct': power.get('battery_drain_pct'),
            'drain_pct_per_hour': power.get('drain_pct_per_hour'),
            'avg_system_load_w': power.get('avg_system_load_w'),
            'rhi_errors': trial.get('rhi_errors'),
        })
    return rows


def format_comparison_markdown(report):
    """Format recorded benchmark trials as a Markdown table, marking missing measurements honestly."""
    def _fmt(val, suffix=''):
        return f'{val}{suffix}' if val is not None else 'not measured'

    lines = [
        f"# Benchmark Report ({report.get('timestamp', 'unknown')})",
        '',
        f"- Host: macOS {report.get('macos', 'unknown')} ({report.get('machine', 'unknown')})",
        f"- Power: {report.get('power', 'unknown')}",
        f"- Workload: {report.get('workload', 'unknown')}",
        '',
        '| Trial | Preset / Power | Renderer | Init (s) | FPS med | GPU (ms) | CPU (%) | Peak RAM (GiB) | Batt Drain | Avg Load (W) | RHI Err |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ]
    for row in summarize_comparison_table(report):
        mode_label = row['preset'] or row['power_mode'] or 'default'
        drain = (
            f"{row['battery_drain_pct']}% ({row['drain_pct_per_hour']}%/h)"
            if row['battery_drain_pct'] is not None and row['drain_pct_per_hour'] is not None
            else 'not measured'
        )
        lines.append(
            f"| {row['name']} | {mode_label} | {row['renderer']} | "
            f"{_fmt(row['wall_to_init_s'])} | {_fmt(row['fps_median'])} | {_fmt(row['avg_gpu_ms'])} | "
            f"{_fmt(row['editor_cpu_pct'])} | {_fmt(row['peak_phys_footprint_gib'])} | "
            f"{drain} | {_fmt(row['avg_system_load_w'])} | {_fmt(row['rhi_errors'])} |"
        )
    return '\n'.join(lines) + '\n'


NAMED_EXPERIMENTS = {
    'legacy': ('legacy', [], [], 500, False, None, None),
    'fast': ('fast', [], [], 500, True, None, None),
    'aggressive': ('aggressive', [], [], 500, True, None, None),
    'aggressive-zeropoll': ('aggressive', [], [], 60000, True, None, None),
    'aggressive-16k': ('aggressive', ['WINE_4K_PAGES=0'], [], 500, True, None, None),
    'aggressive-4p': ('aggressive', [], ['-NumberOfWorkerThreadsToSpawn=4', '-NoVerifyGC'], 500, True, None, None),
    'aggressive-no-l2': ('aggressive', ['FEX_DISABLEL2CACHE=1'], [], 500, True, None, None),
    'v6-dx11-aggressive': ('aggressive', [], [], 500, True, 'd3d11', None),
    'v6-fsevents-dx11': ('aggressive', [], [], 500, True, 'd3d11', V6_FSEVENTS_APP),
    'v14-dx11': ('aggressive', [], [], 500, True, 'd3d11', V14_APP),
    'v14-dx12': ('aggressive', ['MULLION_PIPELINE_REPLAY=1'], [], 500, True, 'd3d12', V14_APP),
    'v14-fsevents-dx11': ('aggressive', [], [], 500, True, 'd3d11', V14_FSEVENTS_APP),
    'v14-fsevents-dx11-fexcache': ('aggressive', ['FEX_DISKCACHE=1'], [], 500, True, 'd3d11', V14_FSEVENTS_APP),
    'v14-mem-fex': ('aggressive', ['FEX_DISABLEL2CACHE=1', 'FEX_MAXCODEBUFFERSIZE=67108864'], [], 500, True, 'd3d11', V14_FSEVENTS_APP),
    'v14-mem-uefn': ('aggressive', ['FEX_DISABLEL2CACHE=1'], [
        '-ExecCmds=r.Streaming.PoolSize 512,r.ShaderCompiler.MaxJobCacheMemoryMB 512,gc.TimeBetweenPurgingPendingKillObjects 15',
        '-NumberOfWorkerThreadsToSpawn=4',
    ], 500, True, 'd3d11', V14_FSEVENTS_APP),
    'v14-fsevents-dx12': ('aggressive', ['MULLION_PIPELINE_REPLAY=1'], [], 500, True, 'd3d12', V14_FSEVENTS_APP),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed-dir', type=Path, default=DEFAULT_SEED)
    parser.add_argument('--game', type=Path, default=DEFAULT_GAME)
    parser.add_argument('--project', type=Path, default=DEFAULT_PROJECT)
    parser.add_argument('--runtime-app', type=Path, help='Optional override MetalSharp-Wine.app for all trials')
    parser.add_argument('--renderer', choices=('d3d11', 'd3d12'), default='d3d11')
    parser.add_argument('--workload', choices=('startup', 'viewport'), default='startup')
    parser.add_argument('--profiles', nargs='+', default=['legacy', 'aggressive'])
    parser.add_argument('--presets', nargs='+', choices=PRESET_NAMES,
                        help='Benchmark named launcher presets (e.g. battery-saver lite balanced performance)')
    parser.add_argument('--settle-s', type=float, default=15.0)
    parser.add_argument('--timeout-s', type=float, default=240.0)
    parser.add_argument('--vmmap', action='store_true', help='Capture vmmap --summary on each trial')
    parser.add_argument('--sample', action='store_true', help='Capture CPU attribution via /usr/bin/sample on each trial')
    parser.add_argument('--no-metal', action='store_true', help='Disable metalperftrace collection')
    parser.add_argument('--allow-running-wine', action='store_true', help='Skip pre-flight orphan Wine check')
    parser.add_argument('--tag', default='bench')
    args = parser.parse_args()

    stray = check_wine_hygiene()
    if stray and not args.allow_running_wine:
        raise RuntimeError(f'Active/orphan Wine processes detected before benchmark: {stray}. '
                           'Clean them up first or pass --allow-running-wine.')

    power = subprocess.check_output(['/usr/bin/pmset', '-g', 'batt'], text=True).splitlines()[0]
    stamp = datetime.datetime.now().strftime('%Y-%m-%d-%H%M%S')
    out_dir = ROOT / 'logs/performance' / f'{stamp}-{args.tag}-{args.renderer}'
    out_dir.mkdir(parents=True, exist_ok=True)

    report_path = out_dir / 'report.json'
    comparison_path = out_dir / 'comparison.md'
    results = []
    states = {}
    trial_specs = list(args.presets) if args.presets else list(args.profiles)
    with tempfile.TemporaryDirectory(prefix='uefn-bench-') as tmp:
        work_root = Path(tmp)
        for idx, spec in enumerate(trial_specs):
            warm = spec.endswith('-warm')
            base_key = spec[:-5] if warm else spec
            trial_preset = None
            trial_power_mode = 'auto'
            if args.presets or base_key in LAUNCH_PRESETS:
                preset_cfg = LAUNCH_PRESETS[base_key]
                trial_preset = preset_cfg.name
                trial_power_mode = preset_cfg.power_mode
                base_profile = preset_cfg.perf_profile
                extra_env, extra_args, poll_ms, cef_gpu_off, exp_renderer, exp_runtime = [], [], preset_cfg.directory_poll_ms, True, None, None
            elif base_key in NAMED_EXPERIMENTS:
                base_profile, extra_env, extra_args, poll_ms, cef_gpu_off, exp_renderer, exp_runtime = NAMED_EXPERIMENTS[base_key]
            else:
                base_profile, extra_env, extra_args, poll_ms, cef_gpu_off, exp_renderer, exp_runtime = base_key, [], [], 500, True, None, None
            trial_renderer = exp_renderer or args.renderer
            trial_runtime = args.runtime_app or exp_runtime or detect_seed_runtime_app(args.seed_dir)
            reuse = states.get(base_key) if warm else None
            print(f'\n=== Trial {idx + 1}/{len(trial_specs)}: {spec} ({trial_renderer}, poll={poll_ms}ms) ===', flush=True)
            res, state_dir = run_trial(
                spec,
                seed_dir=args.seed_dir,
                game_dir=args.game,
                work_root=work_root,
                renderer=trial_renderer,
                perf_profile=base_profile,
                directory_poll_ms=poll_ms,
                runtime_app=trial_runtime,
                extra_env=extra_env,
                extra_args=extra_args,
                cef_gpu_off=cef_gpu_off,
                reuse_state_dir=reuse,
                workload=args.workload,
                project_seed=args.project,
                settle_s=args.settle_s,
                timeout_s=args.timeout_s,
                mcp_port=8120 + idx,
                capture_vmmap=args.vmmap,
                capture_metal=(not args.no_metal),
                capture_sample=args.sample,
                power_mode=trial_power_mode,
                preset=trial_preset,
            )
            states[base_key] = state_dir
            results.append(res)
            trial_log = state_dir / LOG_REL
            if trial_log.is_file():
                shutil.copy2(trial_log, out_dir / f'{spec}.uefn.log')
            report = {
                'timestamp': stamp,
                'macos': platform.mac_ver()[0],
                'machine': platform.machine(),
                'power': power,
                'renderer': args.renderer,
                'workload': args.workload,
                'trials': results,
            }
            report_path.write_text(json.dumps(report, indent=2) + '\n')
            comparison_path.write_text(format_comparison_markdown(report))
            print(json.dumps({
                'name': res['name'],
                'preset': res['preset'],
                'power_mode': res['power_mode'],
                'engine_init_s': res['engine_init_s'],
                'wall_to_init_s': res['wall_to_init_s'],
                'wall_to_mcp_s': res['wall_to_mcp_s'],
                'peak_phys_footprint_gib': res['peak_phys_footprint_gib'],
                'editor_user_s': res['editor_final'].get('user_s'),
                'editor_sys_s': res['editor_final'].get('sys_s'),
                'editor_pageins': res['editor_final'].get('pageins'),
                'wineserver_cpu_s': round(res['wineserver_final'].get('user_s', 0) + res['wineserver_final'].get('sys_s', 0), 2),
                'steady_state': res['steady_state'],
                'power_delta': res['power_delta'],
                'metal': res['metal'],
                'mcp_tools': (res['mcp'] or {}).get('tools'),
                'mcp_note': (res['mcp'] or {}).get('note'),
                'rhi_errors': res['rhi_errors'],
                'timed_out': res['timed_out'],
            }, indent=2), flush=True)

    print(f'\nSaved benchmark report: {report_path}', flush=True)
    print(f'Saved comparison table: {comparison_path}', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as err:
        traceback.print_exc()
        print(f'Benchmark error: {err}', file=sys.stderr)
        sys.exit(1)
