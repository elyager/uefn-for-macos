"""Crash, signal, and D3D12/SM6 map-load diagnostics for UEFN on Apple Silicon."""
from __future__ import annotations

import argparse
from collections.abc import Mapping
import datetime as dt
import json
import os
from pathlib import Path
import re
import signal
import sys
import xml.etree.ElementTree as ET

MAX_LOG_READ_BYTES = 512 * 1024

_SECRET_RE = re.compile(
    r'(?i)((?:[\w.-]*(?:token|password|secret|authorization|auth_password|exchange_code|'
    r'access[_-]?key|api[_-]?key|client[_-]?secret|cookie|exchange[_-]?code|'
    r'session[_-]?(?:id|key))[^\s:=]*)["\s]*[:=]["\s]*)([^\s,;"&]+)'
)
_BEARER_RE = re.compile(r'(?i)\b(Bearer|Basic)\s+[A-Za-z0-9+/_.=:-]+')

_RHI_FEATURE_RE = re.compile(
    r'(?:RHI\s+(D3D1[12])\s+with Feature Level\s+(SM[56])|'
    r'Using Highest Feature Level of\s+(D3D1[12]):\s*(SM[56]))'
)
_MAP_LOAD_RE = re.compile(r'Cmd:\s*MAP LOAD\s+FILE="([^"]+)"')
_OPEN_PROJECT_RE = re.compile(r"LogValkyrie:\s*Opening project\s+'([^']+)'")
_PSO_HITCH_RE = re.compile(r'Encountered\s+(\d+)\s+PSO creation hitches')
_GPU_TIMEOUT_RE = re.compile(
    r'LogD3D12RHI:\s*Warning:\s*GPU timeout:.*?,\s*([^\]]+)\]\s*queue has not completed after\s*([0-9.]+)\s*seconds'
)
_EXCEPT_RE = re.compile(r'(EXCEPTION_[A-Z0-9_]+(?:\s+(?:reading|writing)\s+address\s+0x[0-9a-fA-F]+)?)')
_FATAL_RE = re.compile(r'(Fatal error:\s*\[File:[^\]]+\].*|Fatal error:\s*[^\r\n]+)')
_D3D12_ERR_RE = re.compile(r'Log(?:D3D12)?RHI:\s*(?:Error|Fatal):.*')


def redact(text: str) -> str:
    return _SECRET_RE.sub(r'\1[redacted]', _BEARER_RE.sub(r'\1 [redacted]', text))


def normalize_exit_code(code: int | None) -> int:
    """Normalize subprocess return codes into POSIX 0..255 status codes.

    Python's ``subprocess`` reports signal terminations as ``-signum`` (for
    example ``-15`` for ``SIGTERM``). Passing ``-15`` directly to ``sys.exit``
    wraps unsigned 8-bit exit codes to ``241`` (``(-15) & 0xFF``). POSIX shells
    represent signal exits as ``128 + signum`` (``143`` for ``SIGTERM``).
    """
    if code is None:
        return 1
    if code < 0:
        signum = -code
        if signum >= 128:
            signum = signum & 0x7F
        return 128 + signum
    return code & 0xFF if code > 255 else int(code)


def decode_signal(code: int | None) -> tuple[int, str] | None:
    """Decode a negative, POSIX ``128+sig``, or wrapped ``256-sig`` signal code."""
    if code is None:
        return None
    if code < 0:
        signum = -code
    elif 129 <= code <= 192:
        signum = code - 128
    elif 224 <= code <= 255:
        signum = 256 - code
    else:
        return None
    if signum <= 0:
        return None
    try:
        name = signal.Signals(signum).name
    except ValueError:
        name = f'SIG{signum}'
    return signum, name


def read_bounded_text(path: Path | None, max_bytes: int = MAX_LOG_READ_BYTES) -> str:
    """Safely read head and tail of a log file without following symlinks."""
    if path is None:
        return ''
    try:
        path = Path(path)
        if path.is_symlink() or not path.is_file():
            return ''
        size = path.stat().st_size
        with path.open('rb') as stream:
            if size <= max_bytes:
                raw = stream.read(max_bytes)
            else:
                head_len = max_bytes // 4
                tail_len = max_bytes - head_len
                head = stream.read(head_len).rsplit(b'\n', 1)[0]
                stream.seek(-tail_len, os.SEEK_END)
                tail = stream.read(tail_len).split(b'\n', 1)[-1]
                raw = head + b'\n[diagnostic: middle of large log omitted]\n' + tail
        return raw.decode('utf-8', errors='replace')
    except OSError:
        return ''


def latest_crash_context(crashes_dir: Path | None, *, min_mtime: float | None = None) -> dict | None:
    """Return metadata from the most recent Unreal CrashContext directory if present."""
    if crashes_dir is None:
        return None
    crashes_dir = Path(crashes_dir)
    try:
        if crashes_dir.is_symlink() or not crashes_dir.is_dir():
            return None
        candidates: list[tuple[float, Path]] = []
        for entry in crashes_dir.iterdir():
            if entry.is_symlink() or not entry.is_dir() or not entry.name.startswith('UECC-'):
                continue
            xml_path = entry / 'CrashContext.runtime-xml'
            if xml_path.is_symlink() or not xml_path.is_file():
                continue
            mtime = xml_path.stat().st_mtime
            if min_mtime is not None and mtime + 2.0 < min_mtime:
                continue
            candidates.append((mtime, xml_path))
    except OSError:
        return None
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    mtime, xml_path = candidates[0]
    try:
        raw = read_bounded_text(xml_path, max_bytes=256 * 1024)
        if not raw:
            return None
        root = ET.fromstring(raw)
    except (OSError, ET.ParseError):
        return None
    runtime_props = root.find('RuntimeProperties')
    if runtime_props is None:
        return None
    crash_type = (runtime_props.findtext('CrashType') or '').strip()
    error_message = redact((runtime_props.findtext('ErrorMessage') or '').strip())
    engine_mode = (runtime_props.findtext('EngineMode') or '').strip()
    pcallstack_raw = (runtime_props.findtext('PCallStack') or '').strip()
    callstack = [redact(line.strip()) for line in pcallstack_raw.splitlines() if line.strip()][:8]
    return {
        'folder': xml_path.parent.name,
        'modified_utc': dt.datetime.fromtimestamp(mtime, dt.timezone.utc).isoformat(),
        'crash_type': crash_type or None,
        'engine_mode': engine_mode or None,
        'error_message': error_message[:600] if error_message else None,
        'callstack': callstack,
    }


def _safe_target_name(raw_path: str) -> str:
    cleaned = raw_path.replace('\\', '/').rstrip('/')
    return cleaned.rsplit('/', 1)[-1] or cleaned


def inspect_logs(
    launcher_log: Path | None = None,
    editor_log: Path | None = None,
    crash_context: Mapping[str, object] | None = None,
) -> dict:
    """Extract D3D12/SM6, map-load, CEF, and shutdown signatures from logs."""
    launcher_text = read_bounded_text(launcher_log)
    editor_text = read_bounded_text(editor_log)
    combined = '\n'.join(part for part in (launcher_text, editor_text) if part)

    rhi = None
    for match in _RHI_FEATURE_RE.finditer(editor_text or combined):
        api = match.group(1) or match.group(3)
        sm = match.group(2) or match.group(4)
        if api and sm:
            rhi = f'{api} / {sm}'

    map_target = None
    map_load_match = list(_MAP_LOAD_RE.finditer(editor_text))
    if map_load_match:
        map_target = _safe_target_name(map_load_match[-1].group(1))
    else:
        proj_match = list(_OPEN_PROJECT_RE.finditer(editor_text))
        if proj_match:
            map_target = _safe_target_name(proj_match[-1].group(1))

    map_load_started = bool(
        map_load_match
        or 'OpenProject_FinalizeAndLoadMap - Begin' in editor_text
        or 'LogValkyrie: Opening project' in editor_text
    )
    map_load_completed = (
        'OpenProject_End - Done (Success)' in editor_text
        or 'OpenProject_FinalizeAndLoadMap - Done' in editor_text
    )

    pso_counts = [int(m.group(1)) for m in _PSO_HITCH_RE.finditer(editor_text)]
    pso_hitches = max(pso_counts) if pso_counts else 0

    gpu_timeouts = [
        {'queue': m.group(1).strip(), 'seconds': float(m.group(2))}
        for m in _GPU_TIMEOUT_RE.finditer(editor_text)
    ]

    pipeline_archive_errors = len(
        re.findall(
            r'Failed to write the pipeline archive|MTLBinaryArchiveDomain|cannot pack .*\.metallib',
            launcher_text,
        )
    )

    device_removed = bool(
        re.search(
            r'DXGI_ERROR_DEVICE_REMOVED|DXGI_ERROR_DEVICE_HUNG|GetDeviceRemovedReason|GPU Crash|D3D12RHI.*Device lost',
            combined,
            re.IGNORECASE,
        )
    )

    d3d12_error_lines = [
        redact(m.group(0).strip())[:240]
        for m in _D3D12_ERR_RE.finditer(editor_text)
    ]

    crash_err = str((crash_context or {}).get('error_message') or '')
    crash_stack = '\n'.join((crash_context or {}).get('callstack') or [])
    crash_type = str((crash_context or {}).get('crash_type') or '')

    cef_errors = bool(
        re.search(
            r'dxgi_shared_handle_manager|ImportSharedTexture|GPU process exited unexpectedly|'
            r'FCEFWebBrowserWindowRHIHelper.*(?:CreateSharedHandle|not shareable)',
            combined,
        )
        or 'libcef' in crash_stack.lower()
    )

    saw_close_request = any(
        marker in editor_text
        for marker in ('UUnrealEdEngine::CloseEditor()', 'EngineExit() was called')
    )
    saw_named_pipe = (
        'WindowsPlatformNamedPipe.cpp' in editor_text
        and 'Disconnecting Named Pipe' in editor_text
    )
    named_pipe_teardown = saw_close_request and saw_named_pipe and (
        'EngineUnhandledExceptionFilter' not in editor_text
    )

    non_pipe_fatal = False
    for match in _FATAL_RE.finditer(editor_text):
        if 'WindowsPlatformNamedPipe.cpp' not in match.group(0):
            non_pipe_fatal = True
            break
    if 'WindowsPlatformNamedPipe.cpp' not in crash_err and crash_err:
        if crash_type in ('Crash', 'GPUCrash', 'Fatal') or 'EXCEPTION_' in crash_err:
            non_pipe_fatal = True

    exception_matches = [
        m.group(1)
        for m in _EXCEPT_RE.finditer(editor_text + '\n' + crash_err)
    ]
    unhandled_crash = bool(
        'EngineUnhandledExceptionFilter' in editor_text
        or exception_matches
        or non_pipe_fatal
        or ('LaunchWindowsStartup.ExceptionHandler' in editor_text and not saw_named_pipe)
    )

    gc_during_map_load = bool(
        map_load_started
        and not map_load_completed
        and 'LogGarbage: Collecting garbage' in editor_text
    )
    low_disk_or_oom = bool(
        re.search(
            r'Out of video memory|Ran out of memory|Memory allocation failed|No space left on device',
            combined,
            re.IGNORECASE,
        )
    )

    return {
        'rhi': rhi,
        'map_load_started': map_load_started,
        'map_load_completed': map_load_completed,
        'map_load_target': map_target,
        'pso_hitches': pso_hitches,
        'gpu_timeouts': gpu_timeouts[-8:],
        'pipeline_archive_errors': pipeline_archive_errors,
        'device_removed': device_removed,
        'd3d12_errors': len(d3d12_error_lines),
        'd3d12_error_samples': d3d12_error_lines[-5:],
        'cef_errors': cef_errors,
        'named_pipe_teardown': named_pipe_teardown,
        'unhandled_crash': unhandled_crash,
        'exceptions': list(dict.fromkeys(exception_matches))[:5],
        'gc_during_map_load': gc_during_map_load,
        'low_disk_or_oom': low_disk_or_oom,
    }


def diagnose_exit(
    raw_code: int | None,
    *,
    renderer: str = 'd3d12',
    known_teardown: bool = False,
    stopped_for: str | None = None,
    launcher_log: Path | None = None,
    editor_log: Path | None = None,
    crashes_dir: Path | None = None,
    min_mtime: float | None = None,
) -> dict:
    """Classify a UEFN exit status and emit structured evidence and recovery hints."""
    crash_ctx = latest_crash_context(crashes_dir, min_mtime=min_mtime)
    analysis = inspect_logs(launcher_log, editor_log, crash_ctx)
    sig = decode_signal(raw_code)
    normalized = normalize_exit_code(raw_code)
    renderer_norm = renderer.lower()

    evidence: list[str] = []
    hints: list[str] = []

    if analysis['rhi']:
        evidence.append(f"RHI reported in editor log: {analysis['rhi']}")
    if analysis['map_load_target']:
        state = 'completed' if analysis['map_load_completed'] else 'in progress'
        evidence.append(f"Map load {state}: {analysis['map_load_target']}")
    if analysis['pso_hitches']:
        evidence.append(f"PSO creation hitches recorded: {analysis['pso_hitches']}")
    if analysis['gpu_timeouts']:
        queues = ', '.join(f"{item['queue']} ({item['seconds']:.1f}s)" for item in analysis['gpu_timeouts'][-3:])
        evidence.append(f'D3D12 GPU queue timeout warnings: {queues}')
    if analysis['pipeline_archive_errors']:
        evidence.append(f"Mullion Metal pipeline archive write failures: {analysis['pipeline_archive_errors']}")
    if analysis['exceptions']:
        evidence.append(f"Windows exceptions: {', '.join(analysis['exceptions'])}")
    if crash_ctx and crash_ctx.get('error_message'):
        evidence.append(f"CrashContext ({crash_ctx.get('crash_type') or 'Unknown'}): {crash_ctx['error_message'][:200]}")

    is_named_pipe_teardown = (
        known_teardown
        or (raw_code == 3 and analysis['named_pipe_teardown'] and not analysis['unhandled_crash'])
    )

    if is_named_pipe_teardown:
        normalized = 0
        category = 'known_wine_named_pipe_teardown'
        severity = 'info'
        summary = (
            'UEFN exited with raw status 3 during CloseEditor() due to Wine '
            'WindowsPlatformNamedPipe.cpp teardown; normalized to exit code 0.'
        )
    elif normalized == 0 and raw_code == 0:
        category = 'clean_exit'
        severity = 'info'
        summary = 'UEFN exited cleanly (status 0).'
    elif sig is not None:
        signum, signame = sig
        posix_code = 128 + signum
        category = 'terminated_signal'
        severity = 'warning' if stopped_for else 'error'
        if 224 <= (raw_code or 0) <= 255:
            wrap_note = f' (legacy exit {raw_code} is unsigned 8-bit wrap of Python -{signum})'
        elif raw_code is not None and raw_code < 0:
            wrap_note = f' (raw subprocess status {raw_code}; legacy wrap {256 - signum})'
        else:
            wrap_note = ''
        reason_note = f' via {stopped_for}' if stopped_for else ''
        summary = f'UEFN terminated by {signame} (signal {signum}, POSIX exit {posix_code}){wrap_note}{reason_note}.'
        if analysis['gpu_timeouts'] or analysis['pso_hitches'] >= 100:
            hints.append(
                'D3D12/SM6 PSO compilation or GPU queue timeouts were active before termination; '
                'first map loads can stall while compiling un-cached shaders.'
            )
        if analysis['pipeline_archive_errors']:
            hints.append(
                'Run with --reset-shader-cache to clear truncated Mullion .metallib archives before relaunching.'
            )
        if not stopped_for:
            hints.append(
                'Check macOS memory pressure (16 GiB hosts can hit swap stalls) and ensure no competing Wine processes are running.'
            )
        hints.append('Keep --perf-profile fast (avoid aggressive D3D12 parallel/deferred flags) when testing D3D12/SM6 stability.')
    elif analysis['device_removed'] or analysis['gpu_timeouts'] or analysis['pipeline_archive_errors'] > 0 or (
        analysis['d3d12_errors'] > 0 and renderer_norm == 'd3d12'
    ):
        category = 'd3d12_failure'
        severity = 'error'
        summary = f'D3D12/SM6 graphics or Mullion pipeline failure (raw exit {raw_code}, normalized {normalized}).'
        if analysis['pipeline_archive_errors']:
            hints.append('Run with --reset-shader-cache to remove corrupt Mullion pipeline_400.metallib files.')
        hints.append('Use --perf-profile fast (default) instead of aggressive to keep Mullion D3D12 parallel command encoding disabled.')
        hints.append('Re-run with --d3d12-diag to record Mullion GPU errors alongside the launcher log.')
        hints.append('If D3D12/SM6 map loading continues failing, run a diagnostic comparison with --renderer d3d11.')
    elif analysis['cef_errors']:
        category = 'cef_browser_crash'
        severity = 'error'
        summary = f'Embedded CEF/EpicWebHelper failure or access violation (raw exit {raw_code}, normalized {normalized}).'
        hints.append('Verify r.CEFGPUAcceleration=0 is present in UnrealEditorFortnite Engine.ini (do not override it to 1).')
        hints.append('Avoid keeping embedded web panels open while loading or validating large maps.')
    elif analysis['map_load_started'] and not analysis['map_load_completed'] and (raw_code == 3 or analysis['unhandled_crash']):
        category = 'map_load_crash'
        severity = 'error'
        target = analysis['map_load_target'] or 'project map'
        gc_note = ' during garbage collection' if analysis['gc_during_map_load'] else ''
        summary = f'UEFN crashed while loading {target}{gc_note} (raw exit {raw_code}, normalized {normalized}).'
        hints.append('Try --reset-shader-cache and relaunch with --perf-profile fast and --power-mode lite.')
        if renderer_norm == 'd3d12':
            hints.append('Run with --d3d12-diag to check Mullion GPU errors, or compare with --renderer d3d11 to isolate RHI vs asset crash.')
    elif raw_code == 3 or analysis['unhandled_crash']:
        category = 'uefn_fatal_exit'
        severity = 'error'
        summary = f'UEFN aborted or hit an unhandled Windows exception (raw exit {raw_code}, normalized {normalized}).'
        if analysis['low_disk_or_oom']:
            hints.append('Free disk space (>= 6 GiB recommended) and close memory-heavy apps before relaunching.')
        hints.append('Inspect the newest CrashContext.runtime-xml under Saved/Crashes for the failing module and callstack.')
        hints.append('Run with --d3d12-diag (for DX12) or --power-mode lite to lower memory and GPU pressure.')
    else:
        category = 'nonzero_exit'
        severity = 'error'
        summary = f'UEFN exited unexpectedly (raw exit {raw_code}, normalized {normalized}).'
        hints.append('Check the launch log and UnrealEditorFortnite.log for the final error lines.')

    return {
        'schema_version': 1,
        'raw_exit_code': raw_code,
        'normalized_exit_code': normalized,
        'signal': {'number': sig[0], 'name': sig[1]} if sig else None,
        'category': category,
        'severity': severity,
        'renderer': renderer_norm,
        'stopped_for': stopped_for,
        'summary': summary,
        'evidence': evidence,
        'recovery_hints': hints,
        'log_analysis': analysis,
        'crash_report': crash_ctx,
    }


def format_diagnosis(diagnosis: Mapping[str, object]) -> str:
    lines = [f"UEFN Diagnostic [{diagnosis['category']}]: {diagnosis['summary']}"]
    for item in diagnosis.get('evidence') or ():
        lines.append(f'  Evidence: {item}')
    for hint in diagnosis.get('recovery_hints') or ():
        lines.append(f'  Recovery: {hint}')
    return '\n'.join(lines)


def write_diagnosis(path: Path, diagnosis: Mapping[str, object]) -> bool:
    try:
        path = Path(path)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(diagnosis, stream, indent=2)
            stream.write('\n')
        return True
    except OSError:
        return False


def latest_state_logs(state_dir: Path) -> tuple[Path | None, Path | None, Path | None]:
    """Locate the newest launcher log, editor log, and Crashes dir under a launcher state folder."""
    state_dir = Path(state_dir)
    launch_logs = sorted(state_dir.glob('launch-*.log'), key=lambda p: p.stat().st_mtime, reverse=True)
    launcher_log = launch_logs[0] if launch_logs else None
    local_app_data: Path | None = None
    prefs_file = state_dir / 'launcher.json'
    if prefs_file.is_file():
        try:
            prefs = json.loads(prefs_file.read_text(encoding='utf-8'))
            if isinstance(prefs, dict) and prefs.get('local_app_data'):
                local_app_data = Path(prefs['local_app_data'])
        except (OSError, ValueError):
            pass
    if local_app_data is None:
        users_dir = state_dir / 'prefix/drive_c/users'
        if users_dir.is_dir():
            for user_dir in sorted(users_dir.iterdir()):
                cand = user_dir / 'AppData/Local'
                if (cand / 'UnrealEditorFortnite/Saved').is_dir():
                    local_app_data = cand
                    break
    editor_log = (local_app_data / 'UnrealEditorFortnite/Saved/Logs/UnrealEditorFortnite.log') if local_app_data else None
    crashes_dir = (local_app_data / 'UnrealEditorFortnite/Saved/Crashes') if local_app_data else None
    return launcher_log, editor_log, crashes_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exit-code', type=int, default=3, help='Exit status to diagnose (e.g. 3, 241, -15, 143)')
    parser.add_argument('--renderer', choices=('d3d12', 'd3d11'), default='d3d12')
    parser.add_argument('--state-dir', type=Path, help='Launcher state directory to inspect')
    parser.add_argument('--launcher-log', type=Path)
    parser.add_argument('--editor-log', type=Path)
    parser.add_argument('--crashes-dir', type=Path)
    parser.add_argument('--json', action='store_true', help='Emit machine-readable JSON diagnosis')
    args = parser.parse_args(argv)

    launcher_log = args.launcher_log
    editor_log = args.editor_log
    crashes_dir = args.crashes_dir
    if args.state_dir:
        found_launch, found_editor, found_crashes = latest_state_logs(args.state_dir.expanduser().resolve())
        launcher_log = launcher_log or found_launch
        editor_log = editor_log or found_editor
        crashes_dir = crashes_dir or found_crashes

    diagnosis = diagnose_exit(
        args.exit_code,
        renderer=args.renderer,
        launcher_log=launcher_log,
        editor_log=editor_log,
        crashes_dir=crashes_dir,
    )
    if args.json:
        print(json.dumps(diagnosis, indent=2))
    else:
        print(format_diagnosis(diagnosis))
    return 0


if __name__ == '__main__':
    sys.exit(main())
