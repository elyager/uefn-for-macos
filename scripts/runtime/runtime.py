#!/usr/bin/env python3
"""Check or launch the preserved Sikarugir Rosetta runtime with D3D12."""
import argparse
import contextlib
import datetime
import json
import os
from pathlib import Path
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys

from scripts.runtime.common import ROOT, digest, exclusive_operation, require


def safe_path(base, relative):
    p = Path(relative)
    require(not p.is_absolute() and p.parts and '..' not in p.parts,
            'Expected a nonempty relative path: ' + str(relative))
    current = base
    for part in p.parts:
        current = current / part
        require(not current.is_symlink(), 'Refusing symlink: ' + str(current))
    return current


class Runtime:
    def __init__(self, config, dry=False):
        self.config = json.loads(Path(config).read_text())
        c = self.config
        require(c['schema_version'] == 1, 'Unsupported configuration version')
        wrapper = Path(c['wrapper'])
        if wrapper.is_absolute():
            require(wrapper.parent == Path('/Applications') and wrapper.suffix == '.app',
                    'Installed wrapper must be an .app directly inside /Applications')
            self.app = safe_path(Path('/Applications'), wrapper.name)
        else:
            self.app = safe_path(ROOT, c['wrapper'])
            require(self.app.suffix == '.app' and self.app.is_relative_to(ROOT / '.runtime'),
                    'Wrapper must be an .app inside .runtime')
        self.contents = safe_path(self.app, 'Contents')
        self.prefix = safe_path(self.contents, 'SharedSupport/prefix')
        self.game = safe_path(self.prefix, 'drive_c/' + c['game_directory'])
        self.exe = safe_path(self.game, c['editor_executable'])
        self.launcher = safe_path(self.contents, 'MacOS/Sikarugir')
        self.plist = safe_path(self.contents, 'Info.plist')
        self.manifest = safe_path(ROOT, '.runtime/rosetta-manifest.json')
        self.logs = safe_path(ROOT, 'logs')
        self.dry = dry

    def environment(self):
        return {k: v for k, v in os.environ.items()
                if not k.startswith(('WINE', 'CX_', 'DYLD_', 'FEX_', 'VKD3D_', 'MVK_', 'DXMT_',
                                     'MADEIRA_', 'UEFN_WINDOW_'))}

    def dependencies(self):
        require(sys.version_info >= (3, 9), 'Python 3.9+ required')
        require(platform.system() == 'Darwin', 'This runtime requires macOS')
        require(platform.machine() == 'arm64', 'Native Apple Silicon Python required')
        version = tuple(int(part) for part in platform.mac_ver()[0].split('.')[:2])
        require(version >= (14, 6), 'macOS 14.6+ required for Sikarugir')
        receipt = subprocess.run(
            ['/usr/sbin/pkgutil', '--pkg-info', 'com.apple.pkg.RosettaUpdateAuto'],
            capture_output=True, text=True, timeout=10)
        require(receipt.returncode == 0,
                'Rosetta installation receipt missing; this prepared option requires existing Rosetta')
        print('Rosetta host checks passed (Sikarugir Intel Wine + D3DMetal).')

    def settings(self):
        result = dict(self.config['wrapper_settings'])
        result['Program Name and Path'] = '/' + self.config['game_directory'] + '/' + self.config['editor_executable']
        result['Program Flags'] = self.config['launch_arguments']
        return result

    def check(self):
        for path in (self.launcher, self.contents / 'SharedSupport/wine/bin/wine'):
            require(os.access(path, os.X_OK), 'Missing executable: ' + str(path))
        require((self.prefix / 'system.reg').is_file(), 'Preserved Rosetta prefix incomplete')
        require(self.exe.is_file(), 'Preserved UEFN executable missing')
        with self.plist.open('rb') as stream:
            data = plistlib.load(stream)
        for key, value in self.settings().items():
            require(data.get(key) == value, 'Preserved wrapper setting mismatch: ' + key)
        require(self.manifest.is_file(), 'Rosetta binary manifest missing')
        manifest = json.loads(self.manifest.read_text())
        require(manifest['schema_version'] == 1 and manifest['wrapper'] == self.config['wrapper'],
                'Rosetta binary manifest does not match the selected wrapper')
        required = {
            'Contents/MacOS/Sikarugir', 'Contents/SharedSupport/wine/bin/wine',
            'Contents/Frameworks/renderer/d3dmetal/external/libd3dshared.dylib',
            str(self.exe.relative_to(self.app)),
            str((self.game / 'FortniteGame/Binaries/Win64/UnrealEditorFortnite-Engine-Win64-Shipping.dll').relative_to(self.app)),
        }
        require(required.issubset(manifest['files']), 'Rosetta binary manifest is incomplete')
        for relative, expected in manifest['files'].items():
            path = safe_path(self.app, relative)
            require(path.is_file() and digest(path) == expected,
                    'Rosetta binary hash mismatch: ' + relative)
        print('Rosetta prepared binaries, D3D12 settings, and UEFN integrity checks passed.')

    def idle(self):
        result = subprocess.run(
            ['/bin/ps', '-axo', 'comm='], capture_output=True, text=True, timeout=10)
        require(result.returncode == 0, 'Cannot inspect running processes; operation aborted')
        paths = (str(self.launcher), str(self.contents / 'SharedSupport/wine') + '/')
        for line in result.stdout.splitlines():
            command = line.strip()
            require(not (command == paths[0] or command.startswith(paths[1])),
                    'Rosetta runtime is running; close it before another launch')

    @contextlib.contextmanager
    def locked(self):
        with exclusive_operation(ROOT):
            self.idle()
            yield

    @staticmethod
    def wait_owned_launcher(process):
        try:
            return process.wait()
        except KeyboardInterrupt:
            # The Popen handle belongs to this launch; never match or stop other runtimes.
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            return 130

    def launch(self):
        self.check()
        if self.dry:
            print('+ ' + shlex.join([str(self.launcher)]), flush=True)
            return 0
        self.logs.mkdir(mode=0o700, exist_ok=True)
        run = self.logs / ('rosetta-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + str(os.getpid()))
        run.mkdir(mode=0o700)
        print('Launching Rosetta UEFN. Logs: ' + str(run), flush=True)
        print('URC scratch transport is enabled at startup (1). Confirm Connect to Platform before launching a console session.', flush=True)
        with (run / 'launcher.log').open('w') as log:
            process = subprocess.Popen([str(self.launcher)], env=self.environment(), stdout=log, stderr=subprocess.STDOUT)
            code = self.wait_owned_launcher(process)
        wine_log = self.contents / 'SharedSupport/Logs/LastRunWine.log'
        if wine_log.is_file():
            shutil.copy2(wine_log, run / 'wine.log')
        for i, source in enumerate(self.prefix.glob('drive_c/users/*/AppData/Local/UnrealEditorFortnite/Saved/Logs/UnrealEditorFortnite.log')):
            shutil.copy2(source, run / ('editor.log' if i == 0 else 'editor-' + str(i) + '.log'))
        (run / 'launcher-exit-code.txt').write_text(str(code) + '\n')
        output = (run / 'launcher.log').read_text(errors='replace')
        print(output)
        status = code or (1 if any(line.startswith('ERROR:') for line in output.splitlines()) else 0)
        print('Rosetta launcher exited ' + str(status) + '; editor success and clean shutdown require log review.')
        prune_logs(self.logs, run)
        return status


def prune_logs(logs, current):
    previous = sorted(path for path in logs.glob('rosetta-*')
                      if path != current and path.is_dir() and not path.is_symlink())
    for path in previous[:-2]:
        shutil.rmtree(path)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['dependencies', 'check', 'launch'])
    parser.add_argument('--config', default=str(ROOT / 'config/uefn-runtime.json'))
    parser.add_argument('--dry-run', action='store_true', help='Preview without mutation or launch')
    args = parser.parse_args()
    runtime = Runtime(args.config, args.dry_run)
    runtime.dependencies()
    if args.command == 'dependencies':
        return 0
    if args.command == 'check':
        runtime.check()
        return 0
    with contextlib.nullcontext() if args.dry_run else runtime.locked():
        return runtime.launch()


if __name__ == '__main__':
    try:
        sys.exit(main() or 0)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print('Error: ' + str(error), file=sys.stderr)
        sys.exit(1)
