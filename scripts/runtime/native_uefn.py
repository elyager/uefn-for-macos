#!/usr/bin/env python3
"""Check or launch the prepared ARM64/FEX/Madeira UEFN snapshot."""
import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import time

from scripts.runtime.common import ROOT, digest, exclusive_operation, require
from scripts.runtime.runtime import Runtime, safe_path
from scripts.runtime.telemetry import DecisionLog

PROFILE = ROOT / '.runtime/apple-silicon'
MINIMUM_FREE_BYTES = 6 * 1024 ** 3
ENGINE_DLL = 'FortniteGame/Binaries/Win64/UnrealEditorFortnite-Engine-Win64-Shipping.dll'
LOG_REGISTRATION_FIX_SHA256 = '0320f718e0753cf20b48db3a74a06528590f88ca7d26adf7c9fd7e53e6ce2423'


def profile_path(base, relative):
    value = Path(relative)
    require(not value.is_absolute() and value.parts and '..' not in value.parts,
            'Expected an internal profile path')
    path = base / value
    require(path.resolve().is_relative_to(base.resolve()), 'Profile path escapes snapshot: ' + relative)
    return path


class NativeRuntime:
    def __init__(self, base=PROFILE):
        self.base = Path(base).resolve()
        self.manifest = json.loads((self.base / 'manifest.json').read_text())
        require(self.manifest.get('schema_version') == 1, 'Unsupported native manifest')
        require(self.manifest.get('graphics_path') == 'D3D12 -> Madeira -> Metal',
                'Unexpected native graphics path')
        self.runtime = profile_path(self.base, self.manifest['runtime'])
        self.prefix = profile_path(self.base, self.manifest['prefix'])
        self.loader = profile_path(self.base, self.manifest['loader'])
        self.game = self.prefix / 'drive_c/Program Files/Epic Games/Fortnite'
        self.shared_game = None
        if 'shared_game_directory' in self.manifest:
            self.shared_game = Runtime(ROOT / 'config/uefn-runtime.json').game
            require(self.manifest['shared_game_directory'] == str(self.shared_game),
                    'Shared game directory does not match the Rosetta configuration')
            require(self.game.is_symlink() and self.game.resolve() == self.shared_game.resolve(),
                    'Native game link does not point to the configured shared installation')
        self.editor = self.file_path(self.manifest['editor'])

    def file_path(self, relative):
        value = Path(relative)
        require(not value.is_absolute() and value.parts and '..' not in value.parts,
                'Expected an internal profile path')
        game_relative = self.game.relative_to(self.base)
        if self.shared_game is not None and value.is_relative_to(game_relative):
            suffix = value.relative_to(game_relative)
            safe_path(self.shared_game, suffix)
            # Keep the existing C: game path in the native Wine prefix.
            return self.game / suffix
        return profile_path(self.base, relative)

    def check(self):
        require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
                'Native Apple Silicon Python and macOS required')
        version = tuple(int(part) for part in platform.mac_ver()[0].split('.')[:2])
        minimum = tuple(int(part) for part in self.manifest['minimum_macos'].split('.'))
        require(version >= minimum, 'This prepared snapshot requires macOS ' + self.manifest['minimum_macos'] + '+')
        engine_variant = self.manifest.get('engine_variant')
        if engine_variant == 'log-registration-43.00':
            engine_key = str((self.game / ENGINE_DLL).relative_to(self.base))
            require(self.shared_game is None and self.manifest.get('uefn_version') == '43.00'
                    and self.manifest.get('changelist') == 59596594
                    and self.manifest['critical_files'].get(engine_key) == LOG_REGISTRATION_FIX_SHA256,
                    'The 43.00 log registration fix requires the pinned Engine in a private game directory')
        else:
            require(engine_variant == 'original', 'Expected the original Engine or the pinned 43.00 fix')
        require((self.prefix / 'system.reg').is_file(), 'Native prefix is incomplete')
        for relative, expected in self.manifest['critical_files'].items():
            path = self.file_path(relative)
            require(path.is_file() and digest(path) == expected, 'Native file changed or missing: ' + relative)
        for tree in (self.runtime, self.base / 'UEFN Apple Silicon.app', self.base / 'probes'):
            for path in tree.rglob('*'):
                if path.is_symlink():
                    require(path.exists() and path.resolve().is_relative_to(self.base),
                            'Native dependency escapes snapshot: ' + str(path.relative_to(self.base)))
        for relative in self.manifest['arm64_macho']:
            subprocess.run(['/usr/bin/lipo', str(profile_path(self.base, relative)), '-verify_arch', 'arm64'],
                           check=True, capture_output=True)
        require(os.access(self.loader, os.X_OK), 'Native loader is not executable')
        print('Apple Silicon snapshot checks passed. Editor usability remains unverified.')

    def command(self, project=None):
        selected = self.manifest.get('project') if project is None else project
        if selected:
            if selected.startswith('Z:'):
                path = Path(selected[2:].replace('\\', '/'))
                require(path.is_absolute(), 'Expected an absolute macOS project path on Wine Z:')
            else:
                path = Path(selected).expanduser().resolve()
                selected = 'Z:' + str(path).replace('/', '\\')
            require(path.is_file(), 'Project file missing: ' + str(path))
        return [str(self.loader), str(self.editor)] + ([selected] if selected else []) + self.manifest['arguments']

    def environment(self, work, *, window_probe=True, dll_logging=True):
        runtime = self.runtime
        env = {
            'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(work / 'home'),
            'TMPDIR': '/private/tmp', 'WINEPREFIX': str(self.prefix),
            'WINEBUILDDIR': str(runtime), 'WINESERVER': str(runtime / 'server/wineserver'),
            'WINEDEBUG': '+loaddll', 'WINEDEBUGGER': 'none', 'FEX_SILENTLOG': '1',
            'WINEDLLOVERRIDES': 'd3d12,dxgi,winemetal=n,b;madeira_d3d12=n;d3d12core=;vcruntime140=n,b',
            'DYLD_LIBRARY_PATH': ':'.join(str(runtime / path) for path in (
                'dlls/winemetal', 'dlls/winemac.drv', 'dlls/ntdll', 'dlls/win32u',
                'dlls/winecoreaudio.drv', 'dlls/secur32', 'runtime/gstreamer-arm64/lib')),
            'MADEIRA_MSC_DYLIB': str(runtime / 'dlls/winemetal/libmetalirconverter.dylib'),
            'MADEIRA_DOCS_DIR': str(work / 'docs'), 'MADEIRA_FRAME_STATS': '0',
            'MTL_SHADER_CACHE_DIR': str(work / 'cache/metal'),
            **self.manifest['environment'],
        }
        if window_probe:
            env['DYLD_INSERT_LIBRARIES'] = str(self.base / 'probes/libUEFNWindowProbe.dylib')
            env['UEFN_WINDOW_PROBE'] = '1'
        else:
            env.pop('DYLD_INSERT_LIBRARIES', None)
            env.pop('UEFN_WINDOW_PROBE', None)
        if not dll_logging:
            env['WINEDEBUG'] = '-loaddll'
        return env

    def launch(self, project=None, timeout=1500, dry=False, *, window_probe=True, dll_logging=True):
        self.check()
        command = self.command(project)
        work = self.base / 'state'
        env = self.environment(work, window_probe=window_probe, dll_logging=dll_logging)
        diagnostics = {key: env.get(key) for key in (
            'DYLD_INSERT_LIBRARIES', 'UEFN_WINDOW_PROBE', 'WINEDEBUG',
            'VKMT_WOW64_SYNC_METRICS', 'MADEIRA_FRAME_STATS', 'FEX_SILENTLOG')}
        if dry:
            print(json.dumps({'option': 'Apple Silicon — Experimental', 'command': command,
                              'graphics_path': self.manifest['graphics_path'],
                              'environment': env, 'diagnostics': diagnostics}, indent=2))
            return 0
        with exclusive_operation(ROOT):
            require(shutil.disk_usage(self.base).free >= MINIMUM_FREE_BYTES,
                    'Less than 6 GiB free; refusing editor launch')
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            output = ROOT / 'logs' / ('native-' + stamp)
            output.mkdir(parents=True, mode=0o700)
            decisions = DecisionLog(output / 'decisions.jsonl', 'apple-silicon')
            decisions.decision('Runtime route', 'apple-silicon', ['apple-silicon', 'rosetta'],
                               'The native launcher was invoked; the Windows editor uses FEX on an ARM64 host.', 'runtime')
            decisions.decision('Editor renderer', 'D3D12', ['D3D12'],
                               'The prepared profile requires D3D12 through Madeira and Metal.', 'graphics')
            decisions.decision('Window observer', 'enabled' if window_probe else 'disabled',
                               ['enabled', 'disabled'], 'Applied from --no-window-probe.', 'diagnostics')
            decisions.decision('DLL tracing', 'enabled' if dll_logging else 'disabled',
                               ['enabled', 'disabled'], 'Applied from --no-dll-logging.', 'diagnostics')
            for relative in ('home', 'docs', 'cache/metal'):
                (work / relative).mkdir(parents=True, exist_ok=True)
            record = {'schema_version': 1, 'option': 'apple-silicon', 'command': command,
                      'started_utc': stamp, 'startup_verified': False,
                      'diagnostics': diagnostics,
                      'profile_manifest_sha256': digest(self.base / 'manifest.json')}
            started = time.monotonic()
            stopped = None
            process = None
            try:
                with (output / 'launcher.log').open('w') as stream:
                    process = subprocess.Popen(command, cwd=self.game, env=env,
                                               stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
                    record['pid'] = process.pid
                    decisions.emit('milestone', 'Editor process started', pid=process.pid)
                    (output / 'run.json').write_text(json.dumps(record, indent=2) + '\n')
                    print('UEFN PID ' + str(process.pid) + '; logs: ' + str(output), flush=True)
                    while process.poll() is None:
                        stopped = ('low_disk' if shutil.disk_usage(self.base).free < MINIMUM_FREE_BYTES else
                                   'timeout' if time.monotonic() - started >= timeout else None)
                        if stopped:
                            decisions.decision('Execution guard', 'stop', ['continue', 'stop'],
                                               'Less than 6 GiB free.' if stopped == 'low_disk' else
                                               f'The {timeout}-second launch limit was reached.', 'shutdown')
                            stop_child(process)
                            break
                        time.sleep(2)
                    code = process.wait()
            finally:
                if process is not None and process.poll() is None:
                    stop_child(process)
                if process is not None:
                    # The server is scoped to this snapshot's prefix, never another Wine installation.
                    for flag in ('-k', '-w'):
                        subprocess.run([str(self.runtime / 'server/wineserver'), flag], env=env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            record.update({'exit_code': code, 'stopped_for': stopped,
                           'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                           'verification_note': 'Process exit and readiness logs do not prove a usable editor.'})
            (output / 'run.json').write_text(json.dumps(record, indent=2) + '\n')
            decisions.finish(code, stopped)
            print('Launcher exited ' + str(code) + '; inspect the editor and logs.')
            prune_logs(ROOT / 'logs', output)
            return 124 if stopped == 'timeout' else (1 if stopped else code)


def stop_child(process):
    if process.poll() is None:
        process.send_signal(signal.SIGTERM)
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)


def prune_logs(logs, current):
    previous = sorted(path for path in logs.glob('native-*')
                      if path != current and path.is_dir() and not path.is_symlink())
    for path in previous[:-2]:
        shutil.rmtree(path)


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--project', help='Optional .uefnproject path; defaults to the prepared profile project')
    parser.add_argument('--timeout', type=int, default=1500)
    parser.add_argument('--no-window-probe', action='store_true', help='Disable the Cocoa window/input observer')
    parser.add_argument('--no-dll-logging', action='store_true', help='Disable the Wine loaddll trace channel')
    args = parser.parse_args(argv)
    require(args.timeout > 0, 'Timeout must be positive')
    runtime = NativeRuntime()
    if args.check:
        runtime.check()
        return 0
    return runtime.launch(args.project, args.timeout, args.dry_run,
                          window_probe=not args.no_window_probe, dll_logging=not args.no_dll_logging)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print('Error: ' + str(error), file=sys.stderr)
        sys.exit(1)
