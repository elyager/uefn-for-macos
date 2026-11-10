#!/usr/bin/env python3
"""Prepare Epic content for the standalone MetalSharp launcher."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import run_mullion_uefn as launcher
from scripts.runtime.common import digest, exclusive_operation, require

STATE = Path.home() / 'Library/Application Support/UEFN MetalSharp'
CONFIG = STATE / 'Epic'
CONTENT = STATE / 'Content'
GAME = CONTENT / 'Fortnite'
READY = CONTENT / 'build.txt'
TITLES = (('Fortnite', 'Fortnite'), ('Fortnite_Studio', 'UEFN'))
LEGENDARY_URL = (
    'https://github.com/legendary-gl/legendary/releases/download/0.21.1/legendary_macOS_arm64'
)
LEGENDARY_HASH = 'd87978321dba9cb731fab40c72f0a30bed55baca8b5341ab21024c5733cd837e'
# The same content selection used to stage the paired 43.00 install.
FORTNITE_TAGS = (
    '', 'CosmeticPreInstall', 'DefaultGameplayChunk', 'Encrypted', 'FNOne', 'FatCosmo',
    'FortniteBR', 'FortniteCatchAll', 'FrontEnd', 'GFP_BRCosmetics',
    'GFP_BRCosmeticsInstallOnDemand', 'GFP_BRCosmeticsInstallOnDemandFat', 'GFP_BRRoot',
    'GFP_BaseInstallRoot', 'GFP_BlitzRoot', 'GFP_CreativeRoot', 'GFP_DelMarRoot',
    'GFP_JunoRoot', 'GFP_SaveTheWorldRoot', 'GFP_Sparks', 'GFP_StrideMiceRoot',
    'Globals', 'Langde', 'Langfr', 'Langpl', 'Langru', 'Startup',
    'UnusedOldEarlyStartupPatcherChunk',
)


def legendary(*arguments, **options):
    tool = STATE / 'legendary-0.21.1'
    if not tool.is_file() or digest(tool) != LEGENDARY_HASH:
        print('Downloading Epic download support…', flush=True)
        with tempfile.TemporaryDirectory(dir=STATE) as temporary:
            download = Path(temporary) / tool.name
            subprocess.run(['/usr/bin/curl', '--fail', '--location', '--silent', '--show-error',
                            '--retry', '2', '--output', str(download), LEGENDARY_URL], check=True)
            require(digest(download) == LEGENDARY_HASH, 'Epic download tool checksum mismatch')
            download.chmod(0o700)
            download.replace(tool)
    return subprocess.run([tool, *arguments], env={**os.environ, 'LEGENDARY_CONFIG_PATH': str(CONFIG)},
                          text=True, check=True, **options)


def epic_json(*arguments):
    try:
        result = legendary(*arguments, '--json', stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return json.loads(result.stdout)
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        raise RuntimeError('Epic metadata unavailable. Check your internet connection and Epic sign-in.') from None


def sign_in():
    print('Sign in on the Epic page, then paste the authorization code into this app.', flush=True)
    # Legendary opens the Epic login page and takes the one-time code through stdin.
    # Suppress its login output so codes and account information stay out of the app log.
    legendary('auth', '--disable-webview', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    owned_builds()
    print('Epic sign-in is ready.', flush=True)


def owned_builds():
    builds = []
    for app, title in TITLES:
        info = epic_json('info', app, '--platform', 'Windows')
        version = info.get('manifest', {}).get('build_version', '')
        require(re.fullmatch(r'[+A-Za-z0-9._-]+', version),
                f'{title} is unavailable. Add both titles to your Epic library, then try again.')
        builds.append(version)
    require(builds[0] == builds[1], 'Epic is offering different builds of Fortnite and UEFN. Try again later.')
    return builds[0]


def verify_content(build):
    expected = {}
    for app, title in TITLES:
        manifest = CONFIG / 'manifests' / f'{app}_Windows_{build}.manifest'
        require(manifest.is_file(), f'{title} did not finish downloading build {build}. Retry the installation.')
        files = epic_json('list-files', '--manifest', str(manifest))
        require(files, f'{title} has an empty manifest')
        for entry in files:
            tags = entry['install_tags']
            if app == 'Fortnite' and tags and set(tags).isdisjoint(FORTNITE_TAGS):
                continue
            name = entry['filename']
            identity = entry['file_size'], entry['sha_hash']
            require(expected.setdefault(name, identity) == identity, f'Epic manifests disagree on {name}')
    require(launcher.EDITOR.as_posix() in expected, 'The UEFN manifest is missing the editor')
    print('Verifying Fortnite and UEFN files…', flush=True)
    root = GAME.resolve()
    for name, (size, checksum) in expected.items():
        path = GAME / name
        if not path.resolve().is_relative_to(root) or not path.is_file() or path.stat().st_size != size:
            raise RuntimeError(f'Missing or incomplete file: {name}. Run Repair.')
        with path.open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha1').hexdigest() == checksum,
                    f'File checksum mismatch: {name}. Run Repair.')


def install(repair=False):
    build = owned_builds()
    if READY.is_file() and READY.read_text().strip() == build and not repair:
        print(f'Already installed: {build}', flush=True)
        return
    CONTENT.mkdir(parents=True, exist_ok=True)
    READY.unlink(missing_ok=True)
    print(f'Epic build: {build}', flush=True)
    for app, title in TITLES:
        print(f'Downloading {title}…', flush=True)
        arguments = ['-y', 'install', app, '--platform', 'Windows', '--base-path', str(CONTENT),
                     '--game-folder', GAME.name, '--download-only', '--skip-dlcs', '--max-workers', '8']
        if app == 'Fortnite':
            arguments.extend(f'--install-tag={tag}' for tag in FORTNITE_TAGS)
        if repair:
            arguments.append('--force')
        legendary(*arguments, stdin=subprocess.DEVNULL)
    verify_content(build)
    temporary = READY.with_suffix('.tmp')
    temporary.write_text(build + '\n')
    temporary.replace(READY)
    print('Fortnite and UEFN are ready.', flush=True)


def main():
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True)
    action, *arguments = sys.argv[1:]
    if action == 'launch':
        game = Path(arguments[0]) if arguments else GAME
        require(arguments or READY.is_file(), 'Click Install Fortnite + UEFN first, or choose existing files.')
        sys.argv = [sys.argv[0], '--state-dir', str(STATE), '--game', str(game)]
        return launcher.main()
    with exclusive_operation(STATE):
        if action == 'sign-in':
            sign_in()
        elif action in ('install', 'repair'):
            install(repair=action == 'repair')
        else:
            raise RuntimeError(f'Unknown action: {action}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'UEFN: {error}', file=sys.stderr)
        sys.exit(1)
