#!/usr/bin/env python3
"""Prepare Epic content for the standalone MetalSharp launcher."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import run_mullion_uefn as launcher
from scripts.runtime.common import UPDATE_PENDING, digest, exclusive_operation, require

STATE = Path.home() / 'Library/Application Support/UEFN MetalSharp'
CONFIG = STATE / 'Epic'
CONTENT = STATE / 'Content'
GAME = CONTENT / 'Fortnite'
READY = CONTENT / 'build.txt'
TITLES = (('Fortnite', 'Fortnite'), ('Fortnite_Studio', 'UEFN'))
MANIFEST_APPS = {'FortniteReleaseBuilds': 'Fortnite', 'FortniteReleaseBuilds_Studio': 'Fortnite_Studio'}
BUILD_RECEIPT = '.uefn-builds.json'
BUILD_PATTERN = re.compile(r'\+\+Fortnite\+Release-\d+(?:\.\d+)+-CL-\d+-Windows')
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
    builds = {}
    for app, title in TITLES:
        info = epic_json('info', app, '--platform', 'Windows')
        version = info.get('manifest', {}).get('build_version', '')
        require(info.get('game', {}).get('version') == version and BUILD_PATTERN.fullmatch(version),
                f'{title} is unavailable. Add both titles to your Epic library, then try again.')
        builds[app] = version
    return builds


def manifest_path(app, build):
    require(BUILD_PATTERN.fullmatch(build), f'Invalid Epic build for {app}: {build}')
    return CONFIG / 'manifests' / f'{app}_Windows_{build}.manifest'


def manifest_files(manifest, game):
    require(manifest.is_file(), f'Missing Epic manifest: {manifest.name}')
    return checked_files(epic_json('list-files', '--manifest', str(manifest)), game, manifest.name)


def checked_files(files, game, source):
    require(files, f'Empty Epic manifest: {source}')
    expected = {}
    for entry in files:
        name = entry['filename']
        path = Path(name)
        require(not path.is_absolute() and '..' not in path.parts and '\\' not in name
                and (game / path).resolve().is_relative_to(game), f'Invalid Epic file path: {name}')
        expected[name] = entry
    return expected


def selected_files(files, app):
    return {name: (entry['file_size'], entry['sha_hash']) for name, entry in files.items()
            if app != 'Fortnite' or not entry['install_tags']
            or not set(entry['install_tags']).isdisjoint(FORTNITE_TAGS)}


def matches_file(path, identity):
    size, checksum = identity
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha1').hexdigest() == checksum


def write_state(path, value):
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        temporary = Path(work) / path.name
        temporary.write_text(value + '\n')
        temporary.replace(path)


def import_builds(game, folder):
    # Build.version belongs to UEFN. Fortnite has its own changelist and executable.
    game_build = (game / 'Engine/Build/Build.version').read_bytes()
    marker_hash = (len(game_build), hashlib.sha1(game_build).hexdigest())
    sources = {}
    for manifest in sorted(folder.glob('*.manifest')):
        info = epic_json('info', str(manifest), '--offline').get('manifest', {})
        app = MANIFEST_APPS.get(info.get('app_name'))
        build = info.get('build_version', '')
        if app is None or not BUILD_PATTERN.fullmatch(build):
            continue
        files = selected_files(manifest_files(manifest, game), app)
        if app == 'Fortnite_Studio':
            matches = files.get('Engine/Build/Build.version') == marker_hash
        else:
            executable = info['launch_exe']
            matches = executable in files and matches_file(game / executable, files[executable])
        if matches:
            require(app not in sources or sources[app][0] == build,
                    f'The folder contains multiple matching {app} manifests. Choose the installed pair.')
            sources[app] = (build, manifest)
    require(len(sources) == len(TITLES), 'Choose the folder with both Epic manifests for this installation.')
    for app, (build, source) in sources.items():
        target = manifest_path(app, build)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != target.resolve():
            with tempfile.TemporaryDirectory(dir=target.parent) as work:
                staged = Path(work) / target.name
                shutil.copyfile(source, staged)
                staged.replace(target)
    return {app: build for app, (build, _) in sources.items()}


def download_args(game, app, updating):
    action = ['update', app, '--update-only'] if updating else ['install', app]
    arguments = ['-y', *action, '--platform', 'Windows', '--base-path', str(game.parent),
                 '--game-folder', game.name, '--download-only', '--skip-dlcs', '--max-workers', '8']
    if app == 'Fortnite':
        arguments.extend(f'--install-tag={tag}' for tag in FORTNITE_TAGS)
    return arguments


def register_builds(game, builds):
    # Older download-only installs have no Legendary registration. Seed the
    # verified build for this destination so Legendary can request Epic's delta.
    installed = {app: {'app_name': app, 'title': title, 'version': builds[app],
                       'install_path': str(game), 'platform': 'Windows',
                       'install_tags': list(FORTNITE_TAGS) if app == 'Fortnite' else []}
                 for app, title in TITLES if app in builds}
    write_state(CONFIG / 'installed.json', json.dumps(installed))


def install(game, repair=False, manifests=None):
    managed = game is None
    game = (GAME if managed else game).resolve()
    receipt = game / BUILD_RECEIPT
    pending = game / UPDATE_PENDING
    builds = owned_builds()
    previous = {}
    if receipt.is_file():
        previous = json.loads(receipt.read_text())
    elif managed and READY.is_file():
        previous = dict.fromkeys(builds, READY.read_text().strip())
    elif not managed:
        require((game / launcher.EDITOR).is_file(), 'Choose the Fortnite folder containing UEFN.')
        require(manifests is not None, 'Select the original Epic manifests for the existing Fortnite folder.')
        previous = import_builds(game, manifests)

    if previous == builds and not pending.exists() and not repair:
        write_state(receipt, json.dumps(builds))
        register_builds(game, builds)
        if managed:
            write_state(READY, builds['Fortnite_Studio'])
        print(f'Already installed: {builds["Fortnite_Studio"]}', flush=True)
        return

    if not repair:
        for app, old_build in previous.items():
            manifest_files(manifest_path(app, old_build), game)

    print('Preparing download manifests…', flush=True)
    # Epic can publish different release numbers for the two Windows titles.
    # Check that their selected files can share a folder before changing the installation.
    expected_by_app = {}
    expected = {}
    for app, title in TITLES:
        files = epic_json('list-files', app, '--platform', 'Windows')
        expected_by_app[app] = selected_files(checked_files(files, game, title), app)
        for name, identity in expected_by_app[app].items():
            require(expected.setdefault(name, identity) == identity, f'Epic manifests disagree on {name}')
    require(launcher.EDITOR.as_posix() in expected_by_app['Fortnite_Studio'],
            'The UEFN manifest is missing the editor')
    require(owned_builds() == builds, 'Epic published another build during the update. Click Update again.')

    # Legendary stores resume data by app name. A different destination must not use it.
    resume_dir = CONFIG / 'tmp'
    resume_dir.mkdir(parents=True, exist_ok=True)
    destination = resume_dir / 'uefn-destination.txt'
    if not destination.is_file() or destination.read_text().rstrip('\n') != str(game):
        if destination.is_file() or not managed:
            for app, _ in TITLES:
                (resume_dir / f'{app}.resume').unlink(missing_ok=True)
        write_state(destination, str(game))

    game.mkdir(parents=True, exist_ok=True)
    write_state(receipt, json.dumps(previous))
    pending.touch()
    if managed:
        READY.unlink(missing_ok=True)

    register_builds(game, previous)
    download_steps = [app for app, _ in TITLES if repair or previous.get(app) != builds[app]]
    step_index = 0
    for app, title in TITLES:
        build = builds[app]
        old_build = previous.get(app)
        arguments = download_args(game, app, updating=old_build is not None)
        if repair or old_build != build:
            step_index += 1
            step_note = f' ({step_index}/{len(download_steps)})' if len(download_steps) > 1 else ''
            print(f'{title}: {build}{step_note}', flush=True)
            options = ['--force'] if repair else []
            legendary(*arguments, *options, stdin=subprocess.DEVNULL)
        manifest = manifest_path(app, build)
        require(manifest.is_file() and selected_files(manifest_files(manifest, game), app) == expected_by_app[app],
                f'{title} download did not use the expected Epic manifest. Click Update again.')
        previous[app] = build
        write_state(receipt, json.dumps(previous))

    # Verify after both downloads in case one update removed a file the other still needs.
    for app, title in TITLES:
        files = expected_by_app[app]
        total = len(files)
        print(f'Verifying {title} files…', flush=True)
        invalid = []
        last_reported = -1
        last_report_time = time.monotonic()
        for index, (name, identity) in enumerate(files.items(), 1):
            if not matches_file(game / name, identity):
                invalid.append(name)
            percent = (index * 100) // total if total else 100
            now = time.monotonic()
            if (index == total
                    or (percent >= last_reported + 5 and now - last_report_time >= 0.5)
                    or (now - last_report_time >= 1.5 and percent != last_reported)):
                print(f'Verifying {title} files: {percent}% ({index}/{total})', flush=True)
                last_reported = percent
                last_report_time = now
        if invalid:
            # Re-fetch files whose on-disk chunks could not be reused, such as locally modified DLLs.
            require(owned_builds() == builds, 'Epic published another build during the update. Click Update again.')
            print(f'Downloading {len(invalid)} missing or modified {title} files…', flush=True)
            arguments = download_args(game, app, updating=False)
            for offset in range(0, len(invalid), 100):
                batch = invalid[offset:offset + 100]
                legendary(*arguments, '--force', *(f'--prefix={name}' for name in batch), stdin=subprocess.DEVNULL)
                for name in batch:
                    require(matches_file(game / name, files[name]), f'File verification failed: {name}. Try again.')
    register_builds(game, builds)
    if managed:
        write_state(READY, builds['Fortnite_Studio'])
    pending.unlink()
    print('Fortnite and UEFN are ready.', flush=True)


def installed_builds(game):
    managed = game is None
    game = (GAME if managed else game).resolve()
    receipt = game / BUILD_RECEIPT
    if receipt.is_file():
        try:
            data = json.loads(receipt.read_text())
            if isinstance(data, dict) and data:
                return {app: str(data[app]) for app, _ in TITLES if app in data}
        except (OSError, ValueError, TypeError):
            pass
    if managed and READY.is_file():
        version = READY.read_text().strip()
        if version:
            return {app: version for app, _ in TITLES}
    version_file = game / 'Engine/Build/Build.version'
    if version_file.is_file():
        try:
            info = json.loads(version_file.read_text(encoding='utf-8-sig'))
            branch = info.get('BranchName')
            changelist = info.get('Changelist')
            if branch and changelist:
                version = f'{branch}-CL-{changelist}-Windows'
                return {app: version for app, _ in TITLES}
        except (OSError, ValueError, TypeError):
            pass
    return {}


def check_update(game):
    installed = installed_builds(game)
    latest = owned_builds()
    update_available = bool(installed) and installed != latest
    return {
        'update_available': update_available,
        'installed': installed,
        'latest': latest,
    }


def main():
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True)
    action, *arguments = sys.argv[1:]
    if action == 'launch':
        parser = argparse.ArgumentParser()
        parser.add_argument('game', type=Path, nargs='?')
        parser.add_argument('--renderer', choices=launcher.RENDERER_FLAGS, default=launcher.DEFAULT_RENDERER)
        parser.add_argument('--preset', choices=launcher.PRESET_NAMES)
        parser.add_argument('--power-mode', choices=launcher.POWER_MODES)
        options = parser.parse_args(arguments)
        game = options.game or GAME
        require(options.game is not None or READY.is_file(),
                'Click Install Fortnite + UEFN first, or choose existing files.')
        power_args = []
        if options.preset:
            power_args.extend(['--preset', options.preset])
        if options.power_mode:
            power_args.extend(['--power-mode', options.power_mode])
        elif not options.preset:
            power_args.extend(['--power-mode', launcher.DEFAULT_POWER_MODE])
        sys.argv = [sys.argv[0], '--state-dir', str(STATE), '--game', str(game),
                    '--renderer', options.renderer, *power_args]
        return launcher.main()
    if action == 'check-update':
        parser = argparse.ArgumentParser()
        parser.add_argument('game', type=Path, nargs='?')
        options = parser.parse_args(arguments)
        print(json.dumps(check_update(options.game)), flush=True)
        return 0
    with exclusive_operation(STATE):
        if action == 'sign-in':
            sign_in()
        elif action in ('install', 'repair'):
            parser = argparse.ArgumentParser()
            parser.add_argument('game', type=Path, nargs='?')
            parser.add_argument('--manifests', type=Path)
            options = parser.parse_args(arguments)
            install(options.game, repair=action == 'repair', manifests=options.manifests)
        else:
            raise RuntimeError(f'Unknown action: {action}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'UEFN: {error}', file=sys.stderr)
        sys.exit(1)
