#!/usr/bin/env python3
"""Maintain the isolated runtime with Rosetta execution prohibited."""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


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
        self.config_path = config
        self.config = json.loads(Path(config).read_text())
        c = self.config
        require(c['schema_version'] == 1, 'Unsupported configuration version')
        self.app = safe_path(ROOT, c['wrapper'])
        require(self.app.suffix == '.app' and self.app.is_relative_to(ROOT / '.runtime'),
                'Wrapper must be an .app inside .runtime')
        self.contents = safe_path(self.app, 'Contents')
        self.prefix = safe_path(self.contents, 'SharedSupport/prefix')
        self.game = safe_path(self.prefix, 'drive_c/' + c['game_directory'])
        self.exe = safe_path(self.game, c['editor_executable'])
        safe_path(self.contents, 'SharedSupport/wine')
        self.launcher = safe_path(self.contents, 'MacOS/Sikarugir')
        self.plist = safe_path(self.contents, 'Info.plist')
        self.logs = safe_path(ROOT, 'logs')
        self.dry = dry

    def run(self, args, **kwargs):
        print('+ ' + shlex.join([str(a) for a in args]), flush=True)
        if not self.dry:
            return subprocess.run([str(a) for a in args], check=True, **kwargs)

    def environment(self):
        return {k: v for k, v in os.environ.items() if not k.startswith(('WINE', 'CX_', 'DYLD_'))}

    def dependencies(self):
        require(sys.version_info >= (3, 9), 'Python 3.9+ required')
        require(platform.system() == 'Darwin', 'This runtime requires macOS')
        require(platform.machine() == 'arm64', 'Native Apple Silicon Python required; Rosetta is prohibited')
        version = tuple(int(part) for part in platform.mac_ver()[0].split('.')[:2])
        require(version >= (26, 5), 'macOS 26.5+ required for native ARM64 Wine')
        for command in ('curl', 'tar', 'cp'):
            require(shutil.which(command), 'Missing dependency: ' + command)
        # This backend is still the pinned Intel Sikarugir distribution. Do not
        # download it, initialize its bottle, or present it as a native runtime.
        raise RuntimeError(
            'Rosetta prohibited: the configured Sikarugir backend uses Intel Wine and D3DMetal. '
            'No verified free ARM64 Wine + FEX runtime is integrated yet. '
            'See README.md for the VKMT startup audit. CrossOver components are excluded; '
            'the existing Intel bottle is preserved.')

    def settings(self):
        result = dict(self.config['wrapper_settings'])
        result['Program Name and Path'] = '/' + self.config['game_directory'] + '/' + self.config['editor_executable']
        result['Program Flags'] = self.config['launch_arguments']
        return result

    def configure(self):
        require(self.plist.is_file(), 'Wrapper plist missing; run setup')
        with self.plist.open('rb') as f:
            data = plistlib.load(f)
        changes = {k: v for k, v in self.settings().items() if data.get(k) != v}
        print('Wrapper settings: ' + (json.dumps(changes) if changes else 'already match'))
        if changes and not self.dry:
            backup = self.plist.with_name('Info.plist.backup-' + datetime.datetime.now().strftime('%Y%m%d%H%M%S%f'))
            shutil.copy2(self.plist, backup)
            data.update(changes)
            with tempfile.NamedTemporaryFile(dir=self.contents, delete=False) as f:
                f.write(plistlib.dumps(data))
                temp = Path(f.name)
            temp.replace(self.plist)

    def check(self, game=True, settings=True):
        for path in (self.launcher, self.contents / 'SharedSupport/wine/bin/wine'):
            require(os.access(path, os.X_OK), 'Missing executable: ' + str(path))
        require((self.contents / 'Frameworks/renderer/d3dmetal/external/libd3dshared.dylib').is_file(), 'D3DMetal missing')
        require((self.prefix / 'system.reg').is_file(), 'Prefix incomplete; run setup')
        if settings:
            with self.plist.open('rb') as f:
                data = plistlib.load(f)
            for k, v in self.settings().items():
                require(data.get(k) == v, 'Setting mismatch: ' + k + '; run repair')
        if game:
            require(self.exe.is_file(), 'UEFN executable missing; run install')
        print('Runtime file checks passed' + (' including UEFN executable.' if game else '.'))

    def idle(self):
        result = subprocess.run(['/bin/ps', '-axo', 'command='], capture_output=True, text=True)
        require(result.returncode == 0, 'Cannot inspect running processes; operation aborted')
        for line in result.stdout.splitlines():
            if line.startswith(str(self.launcher)) or line.startswith(str(self.contents / 'SharedSupport/wine')):
                raise RuntimeError('UEFN runtime is running; close it before maintenance or another launch')

    @contextlib.contextmanager
    def locked(self):
        self.idle()
        self.logs.mkdir(mode=0o700, exist_ok=True)
        require(not (self.logs / '.launch-lock').exists(), 'Legacy launch lock exists; inspect it before proceeding')
        lock = self.logs / '.runtime-lock'
        try:
            lock.mkdir(mode=0o700)
        except FileExistsError:
            raise RuntimeError('Runtime lock exists; inspect logs/.runtime-lock. No automatic lock deletion.')
        try:
            (lock / 'owner.json').write_text(json.dumps({'pid': os.getpid(), 'command': sys.argv[1:]}))
            yield
        finally:
            (lock / 'owner.json').unlink(missing_ok=True)
            lock.rmdir()

    def archive(self, name):
        spec = self.config['archives'][name]
        cache = safe_path(ROOT, '.runtime/downloads')
        cache.mkdir(parents=True, exist_ok=True)
        target = safe_path(cache, spec['url'].rsplit('/', 1)[1])
        if not target.exists():
            partial = safe_path(cache, target.name + '.partial')
            self.run(['curl', '--fail', '--location', '--retry', '3', '--proto', '=https', '--proto-redir', '=https', '-o', partial, spec['url']])
            partial.replace(target)
        digest = hashlib.sha256()
        with target.open('rb') as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b''):
                digest.update(chunk)
        require(digest.hexdigest() == spec['sha256'], 'Archive checksum mismatch: ' + str(target))
        return target

    def setup(self):
        self.dependencies()
        if self.dry:
            print('Would verify pinned archives, create missing wrapper/engine, apply settings and initialize a missing prefix. Existing runtime files are preserved.')
            return
        safe_path(ROOT, '.runtime').mkdir(exist_ok=True)
        if not self.app.exists() or not (self.contents / 'SharedSupport/wine').exists():
            with tempfile.TemporaryDirectory(prefix='uefn-setup-', dir=ROOT / '.runtime') as tmp:
                for kind in ('wrapper', 'engine'):
                    dest = self.app if kind == 'wrapper' else self.contents / 'SharedSupport/wine'
                    if dest.exists():
                        continue
                    archive = self.archive(kind)
                    self.run(['tar', '-xf', archive, '-C', tmp])
                    source = safe_path(Path(tmp), self.config['archives'][kind]['directory'])
                    require(source.is_dir(), 'Unexpected archive layout')
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    source.rename(dest)
        # Recheck paths after unpacking before writing settings or initializing Wine.
        Runtime.__init__(self, self.config_path, self.dry)
        self.configure()
        if not (self.prefix / 'system.reg').exists():
            self.run([self.launcher, 'WSS-wineprefixcreate'], env=self.environment())
        self.check(game=False)

    def install(self, source, replace=False):
        self.check(game=False)
        require(source, 'Provide --source /path/to/Fortnite for the proven local clone installation')
        src = Path(source).expanduser().resolve()
        require(src.is_dir() and (src / self.config['editor_executable']).is_file(), 'Source is not a Fortnite/UEFN installation')
        require(src != self.game.resolve(), 'Source is the destination')
        if self.game.exists() and not replace:
            require(self.exe.is_file(), 'Destination is incomplete; preserve it and use a new wrapper path for a fresh clone')
            print('UEFN already installed; no files overwritten.')
            return
        for parent, dirs, files in os.walk(src):
            for name in dirs + files:
                require(not (Path(parent) / name).is_symlink(), 'Source contains symlinks; clone refused')
        if self.dry:
            print('Would APFS-clone game files only from ' + str(src) + ' to ' + str(self.game))
            if replace:
                print('Would preserve the previous installation in a timestamped sibling backup before replacement.')
            return
        self.game.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.uefn-install-', dir=self.game.parent) as tmp:
            staged = Path(tmp) / 'Fortnite'
            self.run(['/bin/cp', '-cR', src, staged])
            require((staged / self.config['editor_executable']).is_file(), 'Clone incomplete')
            backup = None
            if self.game.exists():
                backup = self.game.with_name(self.game.name + '.backup-' + datetime.datetime.now().strftime('%Y%m%d%H%M%S%f'))
                self.game.rename(backup)
            try:
                staged.rename(self.game)
            except OSError:
                if backup is not None:
                    backup.rename(self.game)
                raise
            if backup is not None:
                print('Previous installation preserved at: ' + str(backup))
        self.check()

    def launch(self):
        self.check()
        if self.dry:
            self.run([self.launcher])
            return 0
        run = self.logs / (datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + str(os.getpid()))
        run.mkdir(mode=0o700)
        print('Launching UEFN. Logs: ' + str(run), flush=True)
        print('Before a console session, reapply: Valkyrie.SyncModule.EnableURCScratchTransport 0\nConfirm Connect to Platform; persistence is not yet verified.', flush=True)
        with (run / 'launcher.log').open('w') as log:
            result = subprocess.run([str(self.launcher)], env=self.environment(), stdout=log, stderr=subprocess.STDOUT)
        wine_log = self.contents / 'SharedSupport/Logs/LastRunWine.log'
        if wine_log.is_file():
            shutil.copy2(wine_log, run / 'wine.log')
        for i, source in enumerate(self.prefix.glob('drive_c/users/*/AppData/Local/UnrealEditorFortnite/Saved/Logs/UnrealEditorFortnite.log')):
            shutil.copy2(source, run / ('editor.log' if i == 0 else 'editor-' + str(i) + '.log'))
        (run / 'launcher-exit-code.txt').write_text(str(result.returncode) + '\n')
        output = (run / 'launcher.log').read_text(errors='replace')
        print(output)
        status = result.returncode or (1 if any(line.startswith('ERROR:') for line in output.splitlines()) else 0)
        print('Launcher exited ' + str(status) + '; editor success and clean shutdown require log review.')
        return status


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['dependencies', 'setup', 'install', 'repair', 'check', 'launch'])
    p.add_argument('--config', default=str(ROOT / 'uefn-runtime.json'))
    p.add_argument('--dry-run', action='store_true', help='Preview without mutation, download, or launch')
    p.add_argument('--source')
    a = p.parse_args()
    r = Runtime(a.config, a.dry_run)
    r.config_path = a.config
    # Fail before locks, downloads, mutations or runtime execution on every CLI path.
    r.dependencies()
    if a.command in ('check', 'dependencies'):
        getattr(r, a.command)()
        return 0
    with contextlib.nullcontext() if a.dry_run else r.locked():
        if a.command == 'install':
            r.install(a.source)
        elif a.command == 'repair':
            r.configure()
            r.check(game=False, settings=not a.dry_run)
            if a.source:
                r.install(a.source, replace=True)
        else:
            return getattr(r, a.command)() or 0
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print('Error: ' + str(exc), file=sys.stderr)
        sys.exit(1)
