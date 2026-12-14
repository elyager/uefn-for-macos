#!/usr/bin/env python3
"""Prepare and launch UEFN with MetalSharp Wine."""
import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.runtime.common import EDITOR_NAME, ROOT, UPDATE_PENDING, digest, exclusive_operation, require
from scripts.runtime.crash_diagnostics import (
    diagnose_exit,
    format_diagnosis,
    latest_state_logs,
    normalize_exit_code,
    write_diagnosis,
)
from scripts.runtime.epic_bottle import bottle_path, bottles, editor_installs, updater_shortcut
from scripts.runtime.wine_allocation_fix import build, has_expected_patch
from scripts.runtime.wine_watcher_fix import SERVER_PATHS, install as install_watchers, poll_interval
from scripts.runtime.telemetry import DecisionLog

ARCHIVE_NAME = 'MetalSharp-Wine-6.0-arm64.zip'
ARCHIVE_SHA256 = '25f7dff91000c03c835b800980878acb12c1f952a4b7853f77de7f21fb87046f'
ROSETTA_ARCHIVE_NAME = 'MetalSharp-Wine-6.0-x86_64.zip'
ROSETTA_ARCHIVE_SHA256 = '97c892de1273d116132654df6c51824a40e25d4405f0463da301437f8209dedc'
ARM64_NTDLL = Path('Contents/lib/wine/aarch64-unix/ntdll.so')
ARM64_WINSOCK = Path('Contents/lib/wine/aarch64-windows/ws2_32.dll')
WINSOCK_PAYLOAD = ROOT / 'scripts/runtime/lore-winsock/ws2_32.dll'
STOCK_WINSOCK_SHA256 = '452f14c6424ec0a77edfa15879c9a2c7ed544c7d3c703d80b3c36e70e2ab42dd'
PATCHED_WINSOCK_SHA256 = '0ace212b23fe94ad0fbe1699e41d1fd890470bf9b3eca01c1f00bf9c34443ebc'
MINIMUM_MACOS = 15
METAL_4_MACOS = 27
EDITOR = Path('FortniteGame/Binaries/Win64') / EDITOR_NAME
GAME_LINK = Path('drive_c/Program Files/Epic Games/Fortnite')
DEFAULT_RENDERER = 'd3d12'
DEFAULT_DIRECTORY_POLL_MS = 500
DEFAULT_PERF_PROFILE = 'fast'
PERF_PROFILES = ('legacy', 'fast', 'aggressive')
DEFAULT_POWER_MODE = 'auto'
POWER_MODES = ('auto', 'performance', 'battery', 'lite')
DEFAULT_MCP_PORT = 8000
BATTERY_SAVER_MAX_FPS = 30
BATTERY_SAVER_EXEC_CMDS = (
    f't.MaxFPS {BATTERY_SAVER_MAX_FPS}',
    't.IdleWhenNotForeground 1',
    'sg.ViewDistanceQuality 1',
    'sg.ShadowQuality 1',
    'sg.GlobalIlluminationQuality 1',
    'sg.ReflectionQuality 1',
    'sg.AntiAliasingQuality 1',
    'sg.TextureQuality 2',
    'sg.EffectsQuality 1',
    'sg.PostProcessQuality 1',
    'sg.ShadingQuality 1',
    'r.ScreenPercentage 75',
    'r.Shadow.Virtual.Enable 0',
    'r.Lumen.DiffuseIndirect.Allow 0',
)
LITE_MAX_FPS = 30
LITE_EXEC_CMDS = (
    f't.MaxFPS {LITE_MAX_FPS}',
    't.IdleWhenNotForeground 0',
    'r.CEFGPUAcceleration 0',
    'sg.ViewDistanceQuality 0',
    'sg.ShadowQuality 0',
    'sg.GlobalIlluminationQuality 0',
    'sg.ReflectionQuality 0',
    'sg.AntiAliasingQuality 0',
    'sg.TextureQuality 0',
    'sg.EffectsQuality 0',
    'sg.PostProcessQuality 0',
    'sg.ShadingQuality 0',
    'sg.LandscapeQuality 0',
    'r.ScreenPercentage 40',
    'r.Editor.Viewport.ScreenPercentage 40',
    'r.Shadow.Virtual.Enable 0',
    'r.Lumen.DiffuseIndirect.Allow 0',
)
RENDERER_FLAGS = {'d3d12': ('-d3d12',), 'd3d11': ('-dx11', '-sm5')}
EDITOR_FLAGS = (
    '-r.RayTracing=0',
    '-nohighdpi',
    '-nocefaccelpaint',
    '--disable-stack-profiler',
    '-PixelStreamingEncoderCodec=VP8',
)
EDITOR_DEFAULTS = ROOT / 'config/uefn-editor-defaults'
EDITOR_LOG_RELATIVE = Path('UnrealEditorFortnite/Saved/Logs/UnrealEditorFortnite.log')
CLOSE_REQUEST_MARKERS = (
    b'Engine exit requested (reason: UUnrealEdEngine::CloseEditor())',
    b'EngineExit() was called',
)
NAMED_PIPE_FILE_MARKER = b'WindowsPlatformNamedPipe.cpp'
NAMED_PIPE_MSG_MARKER = b'Disconnecting Named Pipe'
UNHANDLED_CRASH_MARKERS = (
    b'EngineUnhandledExceptionFilter',
    b'EXCEPTION_ACCESS_VIOLATION',
    b'DXGI_ERROR_DEVICE_REMOVED',
    b'DXGI_ERROR_DEVICE_HUNG',
    b'GPU Crash',
)


class EditorShutdownMonitor:
    """Watch UEFN's log during a launch to report shutdown progress and classify teardown errors."""

    def __init__(self, log_path, on_closing, poll_interval=0.5):
        self.log_path = Path(log_path)
        self.on_closing = on_closing
        self.poll_interval = poll_interval
        self.saw_close_request = False
        self.saw_unhandled_crash = False
        self._saw_pipe_file = False
        self._saw_pipe_msg = False
        self._closing_announced = False
        try:
            stat = self.log_path.stat()
            self._initial = (stat.st_ino, stat.st_size)
        except OSError:
            self._initial = None
        self._active_ino = None
        self._offset = 0
        self._carry = b''
        self._stop = threading.Event()
        self._thread = None

    def poll_once(self):
        try:
            stat = self.log_path.stat()
        except OSError:
            return
        if self._active_ino is None:
            if self._initial is None:
                self._active_ino = stat.st_ino
                self._offset = 0
            else:
                init_ino, init_size = self._initial
                if stat.st_ino != init_ino or stat.st_size < init_size:
                    self._active_ino = stat.st_ino
                    self._offset = 0
                elif stat.st_size > init_size:
                    self._active_ino = stat.st_ino
                    self._offset = init_size
                else:
                    return
        elif stat.st_ino != self._active_ino or stat.st_size < self._offset:
            self._active_ino = stat.st_ino
            self._offset = 0
            self._carry = b''
        if stat.st_size <= self._offset:
            return
        try:
            with self.log_path.open('rb') as stream:
                stream.seek(self._offset)
                data = stream.read()
        except OSError:
            return
        if not data:
            return
        self._offset += len(data)
        window = self._carry + data
        self._carry = window[-256:]
        if not self.saw_close_request and any(marker in window for marker in CLOSE_REQUEST_MARKERS):
            self.saw_close_request = True
        if not self._closing_announced and (self.saw_close_request or b'Engine exit requested' in window):
            self._closing_announced = True
            self.on_closing()
        if any(marker in window for marker in UNHANDLED_CRASH_MARKERS):
            self.saw_unhandled_crash = True
        if NAMED_PIPE_FILE_MARKER in window:
            self._saw_pipe_file = True
        if NAMED_PIPE_MSG_MARKER in window:
            self._saw_pipe_msg = True

    def is_known_teardown_exit(self, code):
        return (
            code == 3
            and self.saw_close_request
            and self._saw_pipe_file
            and self._saw_pipe_msg
            and not self.saw_unhandled_crash
        )

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self.poll_interval):
            self.poll_once()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.poll_once()


def on_battery_power():
    """Return True when macOS reports the Mac is currently running on battery power."""
    try:
        result = subprocess.run(
            ['/usr/bin/pmset', '-g', 'batt'],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and 'Battery Power' in (getattr(result, 'stdout', None) or '')


def resolve_battery_saver(power_mode):
    if power_mode == 'battery':
        return True
    if power_mode in ('performance', 'lite'):
        return False
    return on_battery_power()


def apply_perf_profile(env, state, renderer, macos, profile, battery_saver=False):
    if profile == 'legacy':
        return None
    env.update(
        WINE_4K_PAGES='0',
        FEX_VECTORTSOENABLED='0',
        FEX_MEMCPYSETTSOENABLED='0',
        FEX_HALFBARRIERTSOENABLED='1',
        FEX_X87REDUCEDPRECISION='1',
        FEX_MULTIBLOCK='1',
        FEX_DYNAMICL1CACHE='1',
        MULLION_LOG_LEVEL='none',
    )
    if not battery_saver:
        env['WINE_THREAD_QOS'] = '2'
    if profile == 'aggressive':
        if renderer == 'd3d12' and macos >= METAL_4_MACOS:
            env.update(
                MULLION_D3D12_PARALLEL_COMMANDS='1',
                MULLION_D3D12_ENCODE_THREADS='4',
                MULLION_D3D12_DEFER_PIPELINES='1',
                MULLION_D3D12_ICB_DEVICE_POOL='1',
            )
        env.update(
            FEX_TSOENABLED='0',
            FEX_SMCCHECKS='mtrack',
            FEX_DISABLEL2CACHE='1',
        )
    return None


def runtime_path(state, rosetta):
    return state / ('MetalSharp-Wine-x86_64.app' if rosetta else 'MetalSharp-Wine.app')


def install_lore_winsock(target):
    checksum = digest(target)
    if checksum == PATCHED_WINSOCK_SHA256:
        return
    require(checksum == STOCK_WINSOCK_SHA256, f'Unexpected MetalSharp Winsock build: {target}')
    require(digest(WINSOCK_PAYLOAD) == PATCHED_WINSOCK_SHA256, 'Packaged Winsock checksum mismatch')
    with tempfile.TemporaryDirectory(prefix='lore-winsock-', dir=target.parent) as work:
        patched = Path(work) / target.name
        shutil.copyfile(WINSOCK_PAYLOAD, patched)
        shutil.copymode(target, patched)
        patched.replace(target)


def verify_runtime(runtime, rosetta, directory_poll_ms=DEFAULT_DIRECTORY_POLL_MS):
    if rosetta:
        for name in ('wine', 'wineserver'):
            binary = runtime / 'Contents/MacOS' / name
            architectures = subprocess.check_output(['/usr/bin/lipo', '-archs', str(binary)], text=True)
            require(architectures.strip() == 'x86_64', f'Expected x86_64 MetalSharp binary: {binary}')
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(runtime)], check=True)
    else:
        ntdll = runtime / ARM64_NTDLL
        require(has_expected_patch(ntdll), 'Installed Wine patch checksum mismatch')
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(ntdll)], check=True)
        require(digest(runtime / ARM64_WINSOCK) == PATCHED_WINSOCK_SHA256,
                'MetalSharp Winsock patch missing or invalid. Run the launcher to prepare the runtime.')
        for relative in SERVER_PATHS:
            server = runtime / relative
            require(poll_interval(server) == directory_poll_ms,
                    'Wine directory polling differs from the selected mode. Run the launcher to prepare it.')
            subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(server)], check=True)


def runtime_fingerprint(runtime, rosetta, directory_poll_ms):
    targets = ([runtime / 'Contents/MacOS/wine', runtime / 'Contents/MacOS/wineserver']
               if rosetta else [runtime / ARM64_NTDLL, runtime / ARM64_WINSOCK, *(runtime / p for p in SERVER_PATHS)])
    entries = {}
    for target in targets:
        if not target.is_file():
            return None
        stat = target.stat()
        entries[str(target.relative_to(runtime))] = [stat.st_mtime_ns, stat.st_size]
    return {'rosetta': bool(rosetta), 'directory_poll_ms': int(directory_poll_ms), 'files': entries}


def prepare_runtime(state, archive, rosetta, directory_poll_ms=DEFAULT_DIRECTORY_POLL_MS,
                    cached_verification=None, force_verify=False):
    runtime = runtime_path(state, rosetta)
    archive_name = ROSETTA_ARCHIVE_NAME if rosetta else ARCHIVE_NAME
    checksum = ROSETTA_ARCHIVE_SHA256 if rosetta else ARCHIVE_SHA256
    if not runtime.exists():
        with tempfile.TemporaryDirectory(prefix='runtime-', dir=state) as work:
            stage = Path(work)
            cached_archive = None
            if archive is None:
                archive = cached_archive = state / archive_name
                if not archive.is_file() or digest(archive) != checksum:
                    download = stage / archive_name
                    url = 'https://github.com/metalsharp/MetalSharp-Wine/releases/download/v6.0/' + archive_name
                    print(f'Downloading {archive_name} for first-time Wine setup.', flush=True)
                    subprocess.run(['/usr/bin/curl', '--fail', '--location', '--retry', '2',
                                    '--output', str(download), url], check=True)
                    require(digest(download) == checksum, 'Wine archive checksum mismatch')
                    download.replace(archive)
                else:
                    print(f'Reusing verified {archive_name}.', flush=True)
            else:
                require(digest(archive) == checksum, 'Wine archive checksum mismatch')
            subprocess.run(['/usr/bin/ditto', '-x', '-k', str(archive), str(stage)], check=True)
            app = stage / runtime.name
            if not rosetta:
                # The exact SHA-256-pinned ARM64 archive has an invalid outer
                # bundle signature. Verify the locally patched code below.
                patched = stage / 'patched-ntdll.so'
                build(app / ARM64_NTDLL, patched)
                patched.replace(app / ARM64_NTDLL)
                install_lore_winsock(app / ARM64_WINSOCK)
                install_watchers(app, directory_poll_ms)
            verify_runtime(app, rosetta, directory_poll_ms)
            app.rename(runtime)
            if cached_archive is not None:
                cached_archive.unlink()
    else:
        fp = runtime_fingerprint(runtime, rosetta, directory_poll_ms)
        if force_verify or fp is None or fp != cached_verification:
            if not rosetta:
                install_lore_winsock(runtime / ARM64_WINSOCK)
                install_watchers(runtime, directory_poll_ms)
            verify_runtime(runtime, rosetta, directory_poll_ms)
    return runtime / 'Contents'


def engine_settings_version(game):
    if game is not None:
        try:
            build = json.loads((game / 'Engine/Build/Build.version').read_text(encoding='utf-8-sig'))
            return f'{int(build["MajorVersion"])}.{int(build["MinorVersion"])}'
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return '6.0'  # UEFN 43.00, also used when preparing without a game folder.


def ensure_ini_defaults(ini_path, section, entries):
    header = f'[{section}]'
    if ini_path.is_file():
        text = ini_path.read_text(encoding='utf-8', errors='replace')
        missing = [f'{key}={value}' for key, value in entries if f'{key}=' not in text]
        if not missing:
            return
        block = '\n'.join(missing)
        if header in text:
            text = text.replace(header, f'{header}\n{block}', 1)
        else:
            sep = '' if (not text or text.endswith('\n')) else '\n'
            text = f'{text}{sep}\n{header}\n{block}\n'
        ini_path.write_text(text, encoding='utf-8')
    else:
        block = '\n'.join(f'{key}={value}' for key, value in entries)
        ini_path.write_text(f'{header}\n{block}\n', encoding='utf-8')


def set_ini_values(ini_path, section, entries):
    header = f'[{section}]'
    if not ini_path.is_file():
        block = '\n'.join(f'{key}={value}' for key, value in entries)
        ini_path.write_text(f'{header}\n{block}\n', encoding='utf-8')
        return
    text = ini_path.read_text(encoding='utf-8', errors='replace')
    updates = dict(entries)
    seen = set()
    new_lines = []
    for line in text.splitlines():
        replaced = False
        for key, value in updates.items():
            if line.startswith(f'{key}='):
                new_lines.append(f'{key}={value}')
                seen.add(key)
                replaced = True
                break
        if not replaced:
            new_lines.append(line)
    missing = [f'{key}={value}' for key, value in entries if key not in seen]
    result = '\n'.join(new_lines)
    if result and text.endswith('\n'):
        result += '\n'
    if missing:
        block = '\n'.join(missing)
        if header in result:
            result = result.replace(header, f'{header}\n{block}', 1)
        else:
            sep = '' if (not result or result.endswith('\n')) else '\n'
            result = f'{result}{sep}\n{header}\n{block}\n'
    ini_path.write_text(result, encoding='utf-8')


def ensure_editor_runtime_defaults(config):
    ensure_ini_defaults(
        config / 'Engine.ini',
        'ConsoleVariables',
        (
            ('r.CEFGPUAcceleration', '0'),
            ('HomeScreen.EnableHomeScreen', '0'),
            ('t.IdleWhenNotForeground', '1'),
        ),
    )
    for ini_name in ('Engine.ini', 'Game.ini'):
        ensure_ini_defaults(
            config / ini_name,
            '/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings',
            (('Codec', 'VP8'),),
        )
    ensure_ini_defaults(
        config / 'EditorPerProjectUserSettings.ini',
        '/Script/ValkyrieEditor.ValkyrieEditorConfig',
        (('bOnlyShowUnseenNewsOnStartup', 'True'),),
    )


def ensure_unreal_engine_defaults(config):
    ensure_ini_defaults(
        config / 'EditorSettings.ini',
        '/Script/UnrealEd.EditorPerformanceSettings',
        (('bThrottleCPUWhenNotForeground', 'True'),),
    )


def validate_shader_cache(cache_dir, reset=False):
    """Prepare the Mullion shader cache and remove truncated archives from aborted runs."""
    notes = []
    if reset and cache_dir.exists():
        shutil.rmtree(cache_dir)
        notes.append(f'Cleared Mullion shader cache: {cache_dir}')
    cache_dir.mkdir(parents=True, exist_ok=True)
    require(os.access(cache_dir, os.W_OK), f'Shader cache directory is not writable: {cache_dir}')
    cleaned = 0
    for entry in cache_dir.iterdir():
        if entry.is_symlink() or not entry.is_file():
            continue
        try:
            if entry.suffix == '.tmp' or (entry.suffix == '.metallib' and entry.stat().st_size == 0):
                entry.unlink()
                cleaned += 1
        except OSError:
            pass
    if cleaned:
        notes.append(f'Removed {cleaned} truncated Mullion shader cache file(s) from {cache_dir}')
    return notes


def preflight_launch_checks(state, app, renderer, rosetta, *, min_free_gib=1.0, warn_free_gib=6.0):
    """Run lightweight preflight checks before launching UEFN."""
    warnings = []
    free_bytes = shutil.disk_usage(state).free
    free_gib = free_bytes / (1024 ** 3)
    require(
        free_gib >= min_free_gib,
        f'Insufficient free disk space under {state}: {free_gib:.2f} GiB free (need at least {min_free_gib:.1f} GiB).',
    )
    if free_gib < warn_free_gib:
        warnings.append(
            f'Low free disk space ({free_gib:.2f} GiB under {state}); '
            'at least 6.0 GiB is recommended for D3D12/SM6 shader caches and swap.'
        )
    if not rosetta:
        mullion_dir = app / 'lib/mullion'
        if mullion_dir.is_dir():
            mullion_win = mullion_dir / 'aarch64-windows'
            required_dlls = ['d3d12.dll', 'd3d12core.dll', 'dxgi.dll', 'winemetal.dll']
            if renderer == 'd3d11':
                required_dlls.append('d3d11.dll')
            for dll_name in required_dlls:
                require(
                    (mullion_win / dll_name).is_file(),
                    f'Mullion graphics library missing ({dll_name}) under {mullion_win}',
                )
    return warnings


def _run_editor_process(command, *, env, cwd, log_path):
    """Run the UEFN process via Popen with signal forwarding and clean termination."""
    stopped_for = None
    proc = None
    prev_sigterm = signal.getsignal(signal.SIGTERM)
    prev_sigint = signal.getsignal(signal.SIGINT)

    def _forward_signal(signum, _frame):
        nonlocal stopped_for
        if stopped_for is None:
            stopped_for = 'sigterm' if signum == signal.SIGTERM else 'sigint'
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    signal.signal(signal.SIGTERM, _forward_signal)
    signal.signal(signal.SIGINT, _forward_signal)
    try:
        with log_path.open('xb') as output:
            proc = subprocess.Popen(command, env=env, cwd=cwd, stdout=output, stderr=subprocess.STDOUT)
            try:
                returncode = proc.wait()
            except (KeyboardInterrupt, SystemExit):
                if stopped_for is None:
                    stopped_for = 'interrupted'
                if proc.poll() is None:
                    try:
                        proc.terminate()
                        proc.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        if proc.poll() is None:
                            proc.kill()
                            proc.wait()
                returncode = proc.returncode
    finally:
        signal.signal(signal.SIGTERM, prev_sigterm)
        signal.signal(signal.SIGINT, prev_sigint)
    return returncode, stopped_for


def install_editor_defaults(prefix, local_app_data, game, background_active=None):
    locations = (
        ('UnrealEditorFortnite', local_app_data / 'UnrealEditorFortnite'),
        ('UnrealEngine', local_app_data / 'UnrealEngine' / engine_settings_version(game)),
    )
    for profile, location in locations:
        config = (location / 'Saved/Config/WindowsEditor').resolve()
        require(config.is_relative_to(prefix), 'Editor settings point outside the Wine prefix')
        if not config.is_dir():
            config.parent.mkdir(parents=True, exist_ok=True)
            # Publish the whole directory at once so a failed copy can be retried.
            with tempfile.TemporaryDirectory(dir=config.parent) as work:
                staged = Path(work) / config.name
                shutil.copytree(EDITOR_DEFAULTS / profile, staged)
                staged.rename(config)
            print(f'Installed bundled {profile} settings.', flush=True)
        if profile == 'UnrealEditorFortnite':
            ensure_editor_runtime_defaults(config)
            if background_active is not None:
                idle_value = '0' if background_active else '1'
                set_ini_values(config / 'Engine.ini', 'ConsoleVariables', (('t.IdleWhenNotForeground', idle_value),))
                if (config / 'Editor.ini').is_file():
                    set_ini_values(config / 'Editor.ini', 'ConsoleVariables', (('t.IdleWhenNotForeground', idle_value),))
        elif profile == 'UnrealEngine':
            ensure_unreal_engine_defaults(config)
            if background_active is not None:
                throttle_value = 'False' if background_active else 'True'
                set_ini_values(
                    config / 'EditorSettings.ini',
                    '/Script/UnrealEd.EditorPerformanceSettings',
                    (('bThrottleCPUWhenNotForeground', throttle_value),),
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--game', type=Path, help='Fortnite installation folder containing FortniteGame')
    source.add_argument('--bottle', help='CrossOver bottle name or path; use its Epic files in place')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--list-installs', action='store_true', help='List complete Epic Fortnite and UEFN installs')
    mode.add_argument('--open-updater', action='store_true', help='Open Epic Games Launcher in the selected bottle')
    mode.add_argument('--prepare-only', action='store_true', help='Prepare the runtime and defaults without opening UEFN')
    mode.add_argument('--check', action='store_true', help='Verify the prepared runtime and game without launching UEFN')
    mode.add_argument('--diagnose-last', action='store_true',
                      help='Inspect the newest launch and UEFN crash logs in --state-dir without launching')
    parser.add_argument('--rosetta', action='store_true', help='Use MetalSharp x86_64 Wine and D3DMetal')
    parser.add_argument('--renderer', choices=RENDERER_FLAGS, default=DEFAULT_RENDERER,
                        help='Select DX12 / SM6 (default) or DX11 / SM5')
    parser.add_argument('--project', type=Path, help='Optional existing .uefnproject file')
    parser.add_argument('--runtime-archive', type=Path, help='Use an already downloaded official Wine ZIP')
    parser.add_argument('--runtime-app', type=Path,
                        help='Use an explicit MetalSharp-Wine.app bundle (skips pinned v6.0 binary patching)')
    parser.add_argument('--state-dir', type=Path, help='Parent directory for the launcher profile')
    parser.add_argument('--directory-poll-ms', type=int, choices=(50, 500, 60000), default=DEFAULT_DIRECTORY_POLL_MS,
                        help='Directory polling in ms (default %(default)s). Use 50 for faster detection or 60000 for minimal CPU.')
    parser.add_argument('--perf-profile', choices=PERF_PROFILES, default=DEFAULT_PERF_PROFILE,
                        help='Performance tuning profile for Apple Silicon (legacy, fast, aggressive; default %(default)s).')
    parser.add_argument('--power-mode', choices=POWER_MODES, default=DEFAULT_POWER_MODE,
                        help='Power mode (auto enables 30 FPS + Medium viewport battery saver on battery; performance keeps 60 FPS; battery forces battery saver; lite uses Low GPU settings with active background).')
    parser.add_argument('--env', action='append', default=[], metavar='KEY=VALUE',
                        help='Extra environment override passed to Wine/FEX/Mullion (repeatable).')
    parser.add_argument('--extra-arg', action='append', default=[], metavar='ARG',
                        help='Extra argument appended to the UEFN editor command line (repeatable).')
    parser.add_argument('--reset-shader-cache', action='store_true',
                        help='Clear the Mullion shader cache for the selected renderer before launching.')
    parser.add_argument('--d3d12-diag', action='store_true',
                        help='Enable Mullion D3D12 GPU error and info logging for crash/map-load triage.')
    args = parser.parse_args()
    if args.game and (args.list_installs or args.open_updater):
        parser.error('--list-installs and --open-updater use bottles, not --game')
    selected_bottle = bottle_path(args.bottle) if args.bottle else None
    if args.list_installs:
        installs = [(bottle, folder, build)
                    for bottle in ([selected_bottle] if selected_bottle else bottles())
                    for folder, build in editor_installs(bottle, EDITOR)]
        for bottle, folder, build in installs:
            print(f'{bottle.name}: {build}\n  {folder}')
        if not installs:
            print('No complete paired Fortnite and UEFN install found in the selected bottles.')
        return 0
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Use native Python 3 on an Apple Silicon Mac')
    macos = int(platform.mac_ver()[0].split('.')[0])
    require(macos >= MINIMUM_MACOS, f'MetalSharp Wine 6.0 requires macOS {MINIMUM_MACOS} or later')
    os.umask(0o077)
    state = (args.state_dir or Path.home() / 'Library/Application Support/UEFN Apple Silicon').expanduser().resolve()
    lock_root = ROOT if (ROOT / 'bin/build-metalsharp-dmg.sh').exists() else state
    if args.rosetta:
        state = state / 'rosetta'
    if args.diagnose_last:
        launch_log, editor_log, crashes_dir = latest_state_logs(state)
        if launch_log is None and editor_log is None:
            print(f'No launch or editor logs found under {state}.')
            return 0
        raw_code = 3
        decisions_file = launch_log.with_suffix('.decisions.jsonl') if launch_log else None
        if decisions_file and decisions_file.is_file():
            for line in decisions_file.read_text(encoding='utf-8', errors='replace').splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get('kind') == 'result' and isinstance(event.get('exit_code'), int):
                    raw_code = event['exit_code']
        diagnosis = diagnose_exit(
            raw_code,
            renderer=args.renderer,
            launcher_log=launch_log,
            editor_log=editor_log,
            crashes_dir=crashes_dir,
        )
        print(format_diagnosis(diagnosis))
        return 0
    prefs = state / 'launcher.json'
    stored_prefs = json.loads(prefs.read_text()) if prefs.exists() else {}
    saved = stored_prefs if not args.game and not args.bottle else {}
    if args.open_updater:
        if not selected_bottle and saved.get('bottle'):
            selected_bottle = bottle_path(saved['bottle'])
        require(selected_bottle is not None, 'Supply --bottle NAME for the Epic updater')
        shortcut = updater_shortcut(selected_bottle)
        with exclusive_operation(lock_root):
            subprocess.run(['/usr/bin/open', str(shortcut)], check=True)
        print('Finish installing or updating Fortnite and UEFN in Epic, then quit Epic before opening UEFN.')
        return 0

    game = args.game or (Path(saved['game']) if saved.get('game') and not saved.get('bottle') else None)
    if not game and saved.get('bottle'):
        selected_bottle = bottle_path(saved['bottle'])
    if not game:
        installs = [(bottle, folder, build)
                    for bottle in ([selected_bottle] if selected_bottle else bottles())
                    for folder, build in editor_installs(bottle, EDITOR)]
        require(len(installs) <= 1, 'Multiple installs found; use --list-installs, then --bottle NAME or --game PATH')
        if installs:
            selected_bottle, game, build = installs[0]
            print(f'Using {selected_bottle.name}: {build}', flush=True)
        elif selected_bottle:
            raise RuntimeError(f'No complete matching Fortnite and UEFN build in {selected_bottle.name}; '
                               'finish installing or updating both in Epic Games Launcher')
    if game is not None:
        game = game.expanduser().resolve()
        require((game / EDITOR).is_file(), f'UEFN executable missing under {game}')
    require(args.prepare_only or game is not None,
            'Install Fortnite and UEFN in Epic, or supply --game "/path/to/Fortnite"')
    project = args.project.expanduser().resolve() if args.project else None
    require(project is None or (project.is_file() and project.suffix.lower() == '.uefnproject'),
            'Supply an existing .uefnproject file')

    if args.rosetta:
        result = subprocess.run(['/usr/bin/arch', '-x86_64', '/usr/bin/true'], capture_output=True)
        require(result.returncode == 0, 'Rosetta 2 must be installed to use MetalSharp x86_64 Wine')
    selected_runtime_app = args.runtime_app
    if selected_runtime_app is None and not args.rosetta and stored_prefs.get('runtime_app'):
        candidate = Path(stored_prefs['runtime_app']).expanduser()
        if (candidate / 'Contents/MacOS/wine').is_file() and (candidate / 'Contents/MacOS/wineserver').is_file():
            selected_runtime_app = candidate
    if args.check:
        if selected_runtime_app:
            runtime = selected_runtime_app.expanduser().resolve()
            require((runtime / 'Contents/MacOS/wine').is_file()
                    and (runtime / 'Contents/MacOS/wineserver').is_file(),
                    f'Expected Wine binaries under {runtime}')
        else:
            runtime = runtime_path(state, args.rosetta)
            require(runtime.is_dir(), f'Runtime missing at {runtime}. Run with --prepare-only first.')
            verify_runtime(runtime, args.rosetta, args.directory_poll_ms)
        print(f'Runtime and UEFN executable checks passed. Game: {game}')
        return 0

    # Coordinate with the test launcher in a checkout, and with other copies of this package.
    state.mkdir(parents=True, exist_ok=True)
    with exclusive_operation(lock_root), tempfile.TemporaryFile() as setup_log:
        if game is not None:
            require(not (game / UPDATE_PENDING).exists(), 'Finish the Fortnite and UEFN update before launching.')
        if selected_runtime_app:
            runtime = selected_runtime_app.expanduser().resolve()
            require((runtime / 'Contents/MacOS/wine').is_file()
                    and (runtime / 'Contents/MacOS/wineserver').is_file(),
                    f'Expected Wine binaries under {runtime}')
            app = runtime / 'Contents'
            verified_fp = None
        else:
            cached_fp = stored_prefs.get('runtime_verification')
            prepare_kwargs = {}
            if cached_fp is not None or args.prepare_only:
                prepare_kwargs = {'cached_verification': cached_fp, 'force_verify': args.prepare_only}
            app = prepare_runtime(state, args.runtime_archive, args.rosetta, args.directory_poll_ms, **prepare_kwargs)
            verified_fp = runtime_fingerprint(runtime_path(state, args.rosetta), args.rosetta, args.directory_poll_ms)
            if not args.rosetta:
                polling_descriptions = {
                    50: 'faster file detection',
                    500: 'lower CPU, short-lived files may be missed',
                    60000: 'minimal CPU, directory polling effectively disabled',
                }
                polling_description = polling_descriptions.get(args.directory_poll_ms, 'custom interval')
                print(f'Directory polling: {args.directory_poll_ms} ms ({polling_description})', flush=True)
        wine, server = (str(app / 'MacOS' / name) for name in ('wine', 'wineserver'))
        prefix, wine_home = state / 'prefix', state / 'home'
        wine_home.mkdir(parents=True, exist_ok=True)
        renderer = args.renderer.upper()
        renderer_flags = RENDERER_FLAGS[args.renderer]
        lite_mode = args.power_mode == 'lite'
        battery_saver = resolve_battery_saver(args.power_mode)
        has_mcp_port = any(arg.lower().startswith('-modelcontextprotocolport=') for arg in args.extra_arg)
        mcp_flags = () if has_mcp_port else (f'-ModelContextProtocolPort={DEFAULT_MCP_PORT}',)
        arguments = (*renderer_flags, *EDITOR_FLAGS, *mcp_flags, *args.extra_arg)
        exec_cmds = []
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(wine_home), 'TMPDIR': '/private/tmp',
               'WINEPREFIX': str(prefix), 'WINESERVER': server, 'WINEDEBUG': '-all'}
        if args.rosetta:
            exec_cmds.append('Valkyrie.SyncModule.EnableURCScratchTransport 1')
            env.update(GRAPHICS_BACKEND='d3dmetal')
            graphics = f'{renderer}/D3DMetal via Rosetta 2'
        else:
            cache = state / 'cache' / ('mullion-sm5' if args.renderer == 'd3d11' else 'mullion')
            metal_32 = macos < METAL_4_MACOS
            if metal_32:
                cache = cache / 'metal-3.2'
                env['MULLION_CONFIG'] = 'mullion.shaderMetalVersion = 320'
            for cache_note in validate_shader_cache(cache, reset=args.reset_shader_cache):
                print(cache_note, flush=True)
            env.update(GRAPHICS_BACKEND='dxmt', DXMT_RUNTIME_DIR=str(app / 'lib/mullion'),
                       MULLION_SHADER_CACHE='1', MULLION_SHADER_CACHE_PATH=str(cache))
            apply_perf_profile(env, state, args.renderer, macos, args.perf_profile,
                               battery_saver=battery_saver or lite_mode)
            metal = 'Metal 3.2' if metal_32 else 'automatic Metal version'
            graphics = f'{renderer}/Mullion ({metal})'
        if lite_mode:
            exec_cmds.extend(LITE_EXEC_CMDS)
            print(
                f'Lite mode active: {LITE_MAX_FPS} FPS cap, Low viewport scalability '
                '(40% resolution, Lumen/VSM off), active background (no idle throttle), automatic CPU QoS.',
                flush=True,
            )
        elif battery_saver:
            exec_cmds.extend(BATTERY_SAVER_EXEC_CMDS)
            print(
                f'Battery saver active: {BATTERY_SAVER_MAX_FPS} FPS cap, Medium viewport scalability '
                '(Lumen/VSM off, 75% resolution), automatic CPU QoS.',
                flush=True,
            )
        if exec_cmds:
            arguments += (f'-ExecCmds={", ".join(exec_cmds)}',)
        for item in args.env:
            require('=' in item, f'Expected KEY=VALUE for --env: {item}')
            key, value = item.split('=', 1)
            env[key] = value
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        def _handle_sigterm(_signum, _frame):
            raise SystemExit(143)
        signal.signal(signal.SIGTERM, _handle_sigterm)
        editor_launched = False
        editor_exit_code = None
        try:
            fresh_prefix = not (prefix / 'system.reg').exists()
            if fresh_prefix:
                subprocess.run([wine, 'wineboot', '-i'], env=env, cwd=state,
                               stdout=setup_log, stderr=subprocess.STDOUT, check=True, timeout=180)
            if not args.rosetta and not selected_runtime_app:
                ws2 = prefix / 'drive_c/windows/system32/ws2_32.dll'
                if fresh_prefix or not ws2.exists() or stored_prefs.get('winsock_mtime_ns') != ws2.stat().st_mtime_ns:
                    install_lore_winsock(ws2)
            elif not args.rosetta and selected_runtime_app:
                # Keep a custom runtime's own ws2_32.dll synced (e.g. Wine 12-rc1 vs Wine 11.20).
                stock_ws2 = app / 'lib/wine/aarch64-windows/ws2_32.dll'
                sys_ws2 = prefix / 'drive_c/windows/system32/ws2_32.dll'
                if stock_ws2.is_file() and sys_ws2.parent.is_dir():
                    if not sys_ws2.is_file() or digest(sys_ws2) != digest(stock_ws2):
                        shutil.copy2(stock_ws2, sys_ws2)
            cached_local = None if (fresh_prefix or args.prepare_only) else stored_prefs.get('local_app_data')
            local_app_data = Path(cached_local) if cached_local else None
            if (local_app_data is None or not local_app_data.is_dir()
                    or not local_app_data.resolve().is_relative_to(prefix.resolve())):
                local = subprocess.check_output([wine, 'cmd', '/d', '/c', 'echo', '%LOCALAPPDATA%'],
                                                env=env, cwd=state, text=True, timeout=30).strip()
                windows = PureWindowsPath(local)
                require(windows.drive.lower() == 'c:' and len(windows.parts) > 1, 'Wine did not resolve LocalAppData')
                local_app_data = prefix / 'drive_c' / Path(*windows.parts[1:])
            install_editor_defaults(prefix, local_app_data, game,
                                    background_active=None if args.prepare_only else lite_mode)
            if game is not None or verified_fp is not None:
                settings = dict(stored_prefs)
                if game is not None:
                    settings['game'] = str(game)
                    if selected_bottle:
                        settings['bottle'] = str(selected_bottle.resolve())
                    else:
                        settings.pop('bottle', None)
                if verified_fp is not None:
                    settings['runtime_verification'] = verified_fp
                if args.runtime_app is not None:
                    settings['runtime_app'] = str(selected_runtime_app.expanduser().resolve())
                if local_app_data.is_dir():
                    settings['local_app_data'] = str(local_app_data)
                if not args.rosetta and not selected_runtime_app:
                    ws2 = prefix / 'drive_c/windows/system32/ws2_32.dll'
                    if ws2.is_file():
                        settings['winsock_mtime_ns'] = ws2.stat().st_mtime_ns
                prefs.write_text(json.dumps(settings, indent=2) + '\n')
            if args.prepare_only:
                print(f'Profile ready: {state}')
                if not args.rosetta:
                    print(f'Mullion shader cache: {cache}')
                return 0
            for preflight_warning in preflight_launch_checks(state, app, args.renderer, args.rosetta):
                print(f'Warning: {preflight_warning}', file=sys.stderr, flush=True)
            link = prefix / GAME_LINK
            link.parent.mkdir(parents=True, exist_ok=True)
            require(link.is_symlink() or not link.exists(), f'Expected a game link at {link}')
            if link.is_symlink():
                link.unlink()
            link.symlink_to(game, target_is_directory=True)
            editor = 'C:\\' + str(PureWindowsPath(GAME_LINK.relative_to('drive_c') / EDITOR))
            target = ['Z:' + str(PureWindowsPath(project))] if project else []
            log = state / f'launch-{time.time_ns()}.log'
            if args.d3d12_diag and not args.rosetta:
                env['MULLION_D3D12_GPU_ERRORS'] = '1'
                env['MULLION_LOG_LEVEL'] = 'info'
                env['MULLION_LOG_PATH'] = str(log.with_suffix('.mullion.log'))
                env['MULLION_DIAG_PATH'] = str(log.with_suffix('.mullion-diag'))
            decisions = DecisionLog(log.with_suffix('.decisions.jsonl'),
                                    'metalsharp-rosetta' if args.rosetta else 'metalsharp-arm64')
            decisions.decision('Runtime route', 'rosetta' if args.rosetta else 'apple-silicon',
                               ['apple-silicon', 'rosetta'], 'Applied from the --rosetta launch option.', 'runtime')
            decisions.decision('Editor renderer', renderer, [option.upper() for option in RENDERER_FLAGS],
                               f'The launcher applies {" ".join(renderer_flags)} with {graphics}.', 'graphics')
            if not args.rosetta:
                decisions.decision('Metal shader target', 'Metal 3.2' if metal_32 else 'automatic',
                                   ['Metal 3.2', 'automatic'],
                                   f'macOS {macos}: Metal 3.2 below macOS {METAL_4_MACOS}; automatic otherwise.', 'graphics')
                if not selected_runtime_app:
                    decisions.decision('Directory polling', str(args.directory_poll_ms) + ' ms', ['50 ms', '500 ms', '60000 ms'],
                                       '500 ms is the default and can miss short-lived files.', 'performance')
                decisions.decision('Performance profile', args.perf_profile, list(PERF_PROFILES),
                                   f'Applied from --perf-profile {args.perf_profile}.', 'performance')
            resolved_power_mode = 'lite' if lite_mode else ('battery-saver' if battery_saver else 'performance')
            decisions.decision('Power mode', resolved_power_mode,
                               ['performance', 'battery-saver', 'lite'],
                               f'Resolved from --power-mode {args.power_mode}.', 'performance')
            decisions.emit('milestone', 'Editor process starting')
            print(f'Launching UEFN with {graphics}. Log: {log}', flush=True)
            editor_log_path = local_app_data / EDITOR_LOG_RELATIVE
            crashes_dir = local_app_data / 'UnrealEditorFortnite/Saved/Crashes'
            launch_started_epoch = time.time()
            monitor = EditorShutdownMonitor(
                editor_log_path,
                on_closing=lambda: print('Closing UEFN… waiting for the editor to finish shutting down.', flush=True),
            )
            monitor.start()
            editor_launched = True
            stopped_for = None
            try:
                raw_code, stopped_for = _run_editor_process(
                    [wine, editor, *target, *arguments],
                    env=env,
                    cwd=(link / EDITOR).parent,
                    log_path=log,
                )
            finally:
                monitor.stop()
            teardown_ignored = monitor.is_known_teardown_exit(raw_code)
            if teardown_ignored:
                decisions.emit('milestone', 'Ignored known Wine named-pipe shutdown error (raw exit code 3)')
            diagnosis = diagnose_exit(
                raw_code,
                renderer=args.renderer,
                known_teardown=teardown_ignored,
                stopped_for=stopped_for,
                launcher_log=log,
                editor_log=editor_log_path,
                crashes_dir=crashes_dir,
                min_mtime=launch_started_epoch,
            )
            code = diagnosis['normalized_exit_code']
            log_analysis = diagnosis['log_analysis']
            if code != 0 or log_analysis['gpu_timeouts'] or log_analysis['pipeline_archive_errors'] or log_analysis['device_removed']:
                write_diagnosis(log.with_suffix('.diagnosis.json'), diagnosis)
                decisions.emit(
                    'milestone',
                    diagnosis['summary'],
                    category=diagnosis['category'],
                    raw_exit_code=raw_code,
                    normalized_exit_code=code,
                )
                print(format_diagnosis(diagnosis), file=sys.stderr, flush=True)
            editor_exit_code = code
            decisions.finish(code, stopped_for=stopped_for)
            return code
        finally:
            signal.signal(signal.SIGTERM, prev_sigterm)
            if editor_launched:
                print('Stopping Wine background processes…', flush=True)
            escalate = False
            for flag, timeout in (('-k', 5), ('-w', 5)):
                try:
                    subprocess.run([server, flag], env=env, cwd=state,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
                except (OSError, subprocess.TimeoutExpired):
                    escalate = True
                    break
            if escalate:
                for flag in ('-k9', '-w'):
                    try:
                        subprocess.run([server, flag], env=env, cwd=state,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            if editor_launched and editor_exit_code == 0:
                print('UEFN closed.', flush=True)


if __name__ == '__main__':
    try:
        sys.exit(normalize_exit_code(main()))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'UEFN: {error}', file=sys.stderr)
        sys.exit(1)
