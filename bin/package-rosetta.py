#!/usr/bin/env python3
"""Prepare a private, account-free Rosetta app; optionally create a DMG."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SOURCE = Path('/Applications/UEFN Rossetta.app')
GAME = Path('Contents/SharedSupport/prefix/drive_c/Program Files/Epic Games/Fortnite')
WINE_KEYS = ('AppDefaults', 'Debug', 'Direct3D', 'DllOverrides', 'Mac Driver')
README = '''UEFN Rosetta — private test build

1. Drag UEFN Rosetta.app into Applications. Do not run it from this disk image.
2. Double-click UEFN Rosetta in Applications.
3. If macOS asks to install Rosetta, accept the installation.
4. Sign in with YOUR OWN Epic account and create or open your own project.

Requirements: Apple Silicon Mac, macOS 14.6 or later, internet access, an Epic
account, and approximately 100 GB for the app plus room for updates and projects.
The download also takes up disk space until you delete it. No Python, Homebrew,
CrossOver, repository checkout or separate Wine installation is required.

This is an unofficial compatibility build, not a native Mac release from Epic.
It contains Fortnite/UEFN 42.30 and runs the Windows editor through Rosetta/Wine,
with D3D12 translated to Metal. Future Epic updates may require a new package.

The app is unsigned and not notarized. If macOS blocks it, go to
System Settings > Privacy & Security > Open Anyway after attempting to open it.
Do not disable Gatekeeper globally.

For console sessions, confirm Connect to Platform before launching the session.
Personal projects, saved Epic credentials, account state and old logs were removed
from this copy. The original working installation was not modified.
Opening the editor and signing in under a fresh account remain unverified.
Third-party license notices are retained inside the app.
'''


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def default_profile(text):
    # Registry strings escape Windows backslashes twice.
    return re.sub(r'C:\\\\users\\\\[^\\"\n]+',
                  lambda _: r'C:\\users\\Sikarugir', text, flags=re.I)


def clean_user_registry(original, defaults):
    # Never copy account, browser, credential-manager, or Epic registry sections.
    kept = []
    for block in re.split(r'(?m)(?=^\[)', original):
        header = block.split(']', 1)[0] + ']'
        if any(header == '[Software\\\\Wine\\\\' + k + ']'
               or header.startswith('[Software\\\\Wine\\\\' + k + '\\\\')
               for k in WINE_KEYS):
            kept.append(block)
    return default_profile(defaults).rstrip() + '\n\n' + ''.join(kept)


def sanitize(app):
    prefix = app / 'Contents/SharedSupport/prefix'
    defaults = default_profile((prefix / 'userdef.reg').read_text())
    user = clean_user_registry((prefix / 'user.reg').read_text(), defaults)
    (prefix / 'user.reg').write_text(user)
    (prefix / 'userdef.reg').write_text(defaults)
    system = default_profile((prefix / 'system.reg').read_text())
    # Discard font mappings to the creator's macOS home and absolute app path.
    system = '\n'.join(line for line in system.splitlines()
                       if not (line.startswith('"') and
                               re.search(r'(/Users/|Z:\\\\Users\\\\|Z:\\\\Applications\\\\)',
                                         line, re.I))) + '\n'
    system = re.sub(r'(?m)^"(ComputerName|Hostname|NV Hostname)"=.*$',
                    lambda m: '"' + m.group(1) + '"="UEFN-MAC"', system)
    (prefix / 'system.reg').write_text(system)
    remove(prefix / 'drive_c/users')
    for user_name in ('Sikarugir', 'Public'):
        for folder in ('Desktop', 'Documents', 'Downloads', 'Favorites', 'Music',
                       'Pictures', 'Videos', 'Temp', 'AppData/Local', 'AppData/Roaming'):
            (prefix / 'drive_c/users' / user_name / folder).mkdir(parents=True)
    remove(app / 'Contents/SharedSupport/Logs')
    (app / 'Contents/SharedSupport/Logs').mkdir()
    for p in list((app / GAME).rglob('Saved')):
        if p.is_dir() and not p.is_symlink():
            remove(p)
    remove(prefix / 'drive_c/windows/logs')
    remove(prefix / 'drive_c/windows/temp')
    (prefix / 'drive_c/windows/temp').mkdir()
    # Keep only the normal Wine C: and Z: mappings, never creator-specific devices.
    for p in (prefix / 'dosdevices').iterdir():
        if p.name not in ('c:', 'z:'):
            remove(p)
    for root, dirs, files in os.walk(app, followlinks=False):
        for name in files:
            if name == '.DS_Store':
                (Path(root) / name).unlink()
    plist = app / 'Contents/Info.plist'
    with plist.open('rb') as stream:
        settings = plistlib.load(stream)
    settings.update(CFBundleName='UEFN Rosetta',
                    CFBundleIdentifier='com.elyager.uefn-rosetta-share',
                    LSMinimumSystemVersion='14.6',
                    **{'Debug Mode': 0, 'WINEDEBUG': '-all'})
    with plist.open('wb') as stream:
        plistlib.dump(settings, stream)
    # Give the share copy its own regular launcher so its incomplete source
    # signature can be removed without touching Sikarugir or the original app.
    launcher = app / 'Contents/MacOS/launcher'
    if launcher.is_symlink():
        executable = launcher.resolve()
        launcher.unlink()
        subprocess.run(['/bin/cp', '-c', str(executable), str(launcher)], check=True)
    (app / 'Contents/Resources/START HERE.txt').write_text(README)


def verify(app, manifest):
    prefix = app / 'Contents/SharedSupport/prefix'
    for relative, expected in manifest['files'].items():
        path = app / relative
        # Only the settings/registry are intentionally changed; binary hashes stay fixed.
        if relative.endswith(('.reg', 'Info.plist')):
            continue
        if not path.is_file() or digest(path) != expected:
            raise RuntimeError('Prepared binary differs from working source: ' + relative)
    for name in ('user.reg', 'userdef.reg', 'system.reg'):
        text = (prefix / name).read_text()
        if re.search(r'elyager|/Users/|Z:\\\\Users\\\\|Credential Manager|eos-sdk:|lore_encryption_key',
                     text, re.I):
            raise RuntimeError('Personal registry data remains in ' + name)
    for root, dirs, files in os.walk(app, followlinks=False):
        for name in dirs + files:
            p = Path(root) / name
            if p.is_symlink() and p != prefix / 'dosdevices/z:':
                if not p.resolve().is_relative_to(app.resolve()):
                    raise RuntimeError('External dependency remains: ' + str(p.relative_to(app)))
    users = prefix / 'drive_c/users'
    if any(p.is_file() for p in users.rglob('*')):
        raise RuntimeError('User profile is not empty')
    with (app / 'Contents/Info.plist').open('rb') as stream:
        settings = plistlib.load(stream)
    if settings['D3DMETAL'] != 1 or '-d3d12' not in settings['Program Flags']:
        raise RuntimeError('D3D12 configuration changed')
    if settings['DXVK'] or settings['DXMT'] or settings['D9VK']:
        raise RuntimeError('Unexpected renderer enabled')
    print('Verified: preserved binary hashes, D3D12 settings, empty profiles and portable links.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dmg', type=Path, help='Save a single DMG here (110 GB free recommended).')
    args = parser.parse_args()
    staging = ROOT / 'build/rosetta-share'
    app = staging / 'UEFN Rosetta.app'
    manifest = json.loads((ROOT / '.runtime/rosetta-manifest.json').read_text())
    if not app.exists():
        result = subprocess.run(['/bin/ps', '-axo', 'comm='], capture_output=True, text=True, check=True)
        if any(line.strip().startswith(str(SOURCE) + '/') for line in result.stdout.splitlines()):
            raise RuntimeError('Close the source Rosetta app before packaging.')
        staging.mkdir(parents=True, exist_ok=True)
        print('Creating APFS clone of working installation...', flush=True)
        subprocess.run(['/bin/cp', '-cR', str(SOURCE), str(app)], check=True)
    sanitize(app)
    verify(app, manifest)
    # This Wine wrapper places Windows DLLs in Frameworks, which macOS's bundle
    # signer expects to contain signed Mac code. Ship an explicitly unsigned
    # private build rather than retaining a broken bundle signature.
    launcher = app / 'Contents/MacOS/launcher'
    signed = subprocess.run(['/usr/bin/codesign', '--display', str(launcher)],
                            capture_output=True).returncode == 0
    if signed:
        subprocess.run(['/usr/bin/codesign', '--remove-signature', str(launcher)], check=True)
    signature = subprocess.run(['/usr/bin/codesign', '--display', str(app)],
                               capture_output=True, text=True)
    if 'code object is not signed at all' not in signature.stderr:
        raise RuntimeError('Unexpected app signing state: ' + signature.stderr)
    print('Private app is explicitly unsigned; first-open macOS approval is required.', flush=True)
    (staging / 'START HERE.txt').write_text(README)
    shortcut = staging / 'Applications'
    if not shortcut.exists():
        shortcut.symlink_to('/Applications')
    print('Clean app: ' + str(app), flush=True)
    if args.dmg:
        output = args.dmg.expanduser().resolve()
        if output.suffix != '.dmg' or output.exists():
            raise RuntimeError('Choose a new .dmg path; existing files are never overwritten.')
        if not output.parent.is_dir():
            raise RuntimeError('DMG destination folder does not exist.')
        if shutil.disk_usage(output.parent).free < 110 * 1024**3:
            raise RuntimeError('DMG destination needs at least 110 GiB free.')
        subprocess.run(['/usr/bin/hdiutil', 'create', '-srcfolder', str(staging),
                        '-volname', 'UEFN Rosetta', '-format', 'UDZO', '-fs', 'HFS+',
                        '-imagekey', 'zlib-level=6', str(output)], check=True)
        subprocess.run(['/usr/bin/hdiutil', 'verify', str(output)], check=True)
        print('DMG: ' + str(output), flush=True)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print('Packaging failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
