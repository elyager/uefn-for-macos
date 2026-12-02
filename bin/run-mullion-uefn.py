#!/usr/bin/env python3
"""Prepare and launch UEFN with MetalSharp Wine."""
import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.runtime.common import EDITOR_NAME, ROOT, UPDATE_PENDING, digest, exclusive_operation, require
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
RENDERER_FLAGS = {'d3d12': ('-d3d12',), 'd3d11': ('-dx11', '-sm5')}
EDITOR_FLAGS = ('-r.RayTracing=0', '-nohighdpi', '-nocefaccelpaint', '--disable-stack-profiler')
EDITOR_DEFAULTS = ROOT / 'config/uefn-editor-defaults'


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


def prepare_runtime(state, archive, rosetta, directory_poll_ms=DEFAULT_DIRECTORY_POLL_MS):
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


def install_editor_defaults(prefix, local_app_data, game):
    locations = (
        ('UnrealEditorFortnite', local_app_data / 'UnrealEditorFortnite'),
        ('UnrealEngine', local_app_data / 'UnrealEngine' / engine_settings_version(game)),
    )
    for profile, location in locations:
        config = (location / 'Saved/Config/WindowsEditor').resolve()
        require(config.is_relative_to(prefix), 'Editor settings point outside the Wine prefix')
        if config.is_dir():
            continue
        config.parent.mkdir(parents=True, exist_ok=True)
        # Publish the whole directory at once so a failed copy can be retried.
        with tempfile.TemporaryDirectory(dir=config.parent) as work:
            staged = Path(work) / config.name
            shutil.copytree(EDITOR_DEFAULTS / profile, staged)
            staged.rename(config)
        print(f'Installed bundled {profile} settings.', flush=True)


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
    parser.add_argument('--rosetta', action='store_true', help='Use MetalSharp x86_64 Wine and D3DMetal')
    parser.add_argument('--renderer', choices=RENDERER_FLAGS, default=DEFAULT_RENDERER,
                        help='Select DX12 / SM6 (default) or DX11 / SM5')
    parser.add_argument('--project', type=Path, help='Optional existing .uefnproject file')
    parser.add_argument('--runtime-archive', type=Path, help='Use an already downloaded official Wine ZIP')
    parser.add_argument('--state-dir', type=Path, help='Parent directory for the launcher profile')
    parser.add_argument('--directory-poll-ms', type=int, choices=(50, 500), default=DEFAULT_DIRECTORY_POLL_MS,
                        help='Directory polling in ms (default %(default)s). Use 50 for faster file detection.')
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
    lock_root = ROOT if (ROOT / 'bin/run-native-uefn.sh').exists() else state
    if args.rosetta:
        state = state / 'rosetta'
    prefs = state / 'launcher.json'
    saved = json.loads(prefs.read_text()) if prefs.exists() and not args.game and not args.bottle else {}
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
    if args.check:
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
        app = prepare_runtime(state, args.runtime_archive, args.rosetta, args.directory_poll_ms)
        if not args.rosetta:
            polling_description = ('lower CPU, short-lived files may be missed' if args.directory_poll_ms == 500
                                   else 'faster file detection')
            print(f'Directory polling: {args.directory_poll_ms} ms ({polling_description})', flush=True)
        wine, server = (str(app / 'MacOS' / name) for name in ('wine', 'wineserver'))
        prefix, wine_home = state / 'prefix', state / 'home'
        wine_home.mkdir(parents=True, exist_ok=True)
        renderer = args.renderer.upper()
        renderer_flags = RENDERER_FLAGS[args.renderer]
        arguments = (*renderer_flags, *EDITOR_FLAGS)
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(wine_home), 'TMPDIR': '/private/tmp',
               'WINEPREFIX': str(prefix), 'WINESERVER': server, 'WINEDEBUG': '-all'}
        if args.rosetta:
            arguments += ('-ExecCmds=Valkyrie.SyncModule.EnableURCScratchTransport 1',)
            env.update(GRAPHICS_BACKEND='d3dmetal')
            graphics = f'{renderer}/D3DMetal via Rosetta 2'
        else:
            cache = state / 'cache' / ('mullion-sm5' if args.renderer == 'd3d11' else 'mullion')
            metal_32 = macos < METAL_4_MACOS
            if metal_32:
                cache = cache / 'metal-3.2'
                env['MULLION_CONFIG'] = 'mullion.shaderMetalVersion = 320'
            cache.mkdir(parents=True, exist_ok=True)
            env.update(GRAPHICS_BACKEND='dxmt', DXMT_RUNTIME_DIR=str(app / 'lib/mullion'),
                       MULLION_SHADER_CACHE='1', MULLION_SHADER_CACHE_PATH=str(cache))
            metal = 'Metal 3.2' if metal_32 else 'automatic Metal version'
            graphics = f'{renderer}/Mullion ({metal})'
        try:
            if not (prefix / 'system.reg').exists():
                subprocess.run([wine, 'wineboot', '-i'], env=env, cwd=state,
                               stdout=setup_log, stderr=subprocess.STDOUT, check=True, timeout=180)
            if not args.rosetta:
                install_lore_winsock(prefix / 'drive_c/windows/system32/ws2_32.dll')
            local = subprocess.check_output([wine, 'cmd', '/d', '/c', 'echo', '%LOCALAPPDATA%'],
                                            env=env, cwd=state, text=True, timeout=30).strip()
            windows = PureWindowsPath(local)
            require(windows.drive.lower() == 'c:' and len(windows.parts) > 1, 'Wine did not resolve LocalAppData')
            local_app_data = prefix / 'drive_c' / Path(*windows.parts[1:])
            install_editor_defaults(prefix, local_app_data, game)
            if game is not None:
                settings = {'game': str(game)}
                if selected_bottle:
                    settings['bottle'] = str(selected_bottle.resolve())
                prefs.write_text(json.dumps(settings, indent=2) + '\n')
            if args.prepare_only:
                print(f'Profile ready: {state}')
                if not args.rosetta:
                    print(f'Mullion shader cache: {cache}')
                return 0
            link = prefix / GAME_LINK
            link.parent.mkdir(parents=True, exist_ok=True)
            require(link.is_symlink() or not link.exists(), f'Expected a game link at {link}')
            if link.is_symlink():
                link.unlink()
            link.symlink_to(game, target_is_directory=True)
            editor = 'C:\\' + str(PureWindowsPath(GAME_LINK.relative_to('drive_c') / EDITOR))
            target = ['Z:' + str(PureWindowsPath(project))] if project else []
            log = state / f'launch-{time.time_ns()}.log'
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
                decisions.decision('Directory polling', str(args.directory_poll_ms) + ' ms', ['50 ms', '500 ms'],
                                   '500 ms is the default and can miss short-lived files.', 'performance')
            decisions.emit('milestone', 'Editor process starting')
            print(f'Launching UEFN with {graphics}. Log: {log}', flush=True)
            with log.open('xb') as output:
                code = subprocess.run([wine, editor, *target, *arguments], env=env, cwd=(link / EDITOR).parent,
                                      stdout=output, stderr=subprocess.STDOUT).returncode
            decisions.finish(code)
            return code
        finally:
            for flag in ('-k', '-w'):
                subprocess.run([server, flag], env=env, cwd=state,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'UEFN: {error}', file=sys.stderr)
        sys.exit(1)
