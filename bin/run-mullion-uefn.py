#!/usr/bin/env python3
"""Prepare and launch UEFN with MetalSharp Wine."""
import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.runtime.common import EDITOR_NAME, ROOT, digest, exclusive_operation, require
from scripts.runtime.epic_bottle import bottle_path, bottles, editor_installs, updater_shortcut
from scripts.runtime.wine_allocation_fix import build, has_expected_patch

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
ARGUMENTS = ('-d3d12', '-r.RayTracing=0', '-nohighdpi', '-nocefaccelpaint', '--disable-stack-profiler')
ROSETTA_ARGUMENTS = (*ARGUMENTS, '-ExecCmds=Valkyrie.SyncModule.EnableURCScratchTransport 1')
VIEWPORT_SECTION = '/Script/UnrealEd.LevelEditorViewportSettings'
SCALABILITY = ('ViewDistance', 'AntiAliasing', 'Shadow', 'GlobalIllumination', 'Reflection',
               'PostProcess', 'Texture', 'Effects', 'Foliage', 'Shading', 'Landscape')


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


def verify_runtime(runtime, rosetta):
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


def prepare_runtime(state, archive, rosetta):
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
                subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(app)], check=True)
                patched = stage / 'patched-ntdll.so'
                build(app / ARM64_NTDLL, patched)
                patched.replace(app / ARM64_NTDLL)
                install_lore_winsock(app / ARM64_WINSOCK)
            verify_runtime(app, rosetta)
            app.rename(runtime)
            if cached_archive is not None:
                cached_archive.unlink()
    else:
        if not rosetta:
            install_lore_winsock(runtime / ARM64_WINSOCK)
        verify_runtime(runtime, rosetta)
    return runtime / 'Contents'


def edit_ini(path, section, values):
    data = path.read_bytes() if path.exists() else b''
    newline = '\r\n' if b'\r\n' in data else '\n'
    source = data.decode('utf-8', errors='surrogateescape')
    lines = source.splitlines()
    header = f'[{section}]'
    if header in lines:
        start = lines.index(header) + 1
        end = next((i for i in range(start, len(lines)) if lines[i].startswith('[')), len(lines))
    else:
        lines.extend(['', header])
        start = end = len(lines)
    lines[start:end] = values(lines[start:end])
    result = (newline.join(lines) + newline).encode('utf-8', errors='surrogateescape')
    if result != data:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(result)
        Path(temp.name).replace(path)


def set_values(lines, pairs):
    return [line for line in lines if line.split('=', 1)[0] not in pairs] + [
        f'{key}={value}' for key, value in pairs.items()
    ]


def realtime_off(lines):
    output = []
    for line in lines:
        if line.startswith('PerInstanceSettings='):
            line, count = re.subn(r'\bbIsRealtime=True\b', 'bIsRealtime=False', line)
            if not count and 'bIsRealtime=' not in line:
                line = line.replace('ConfigSettings=(', 'ConfigSettings=(bIsRealtime=False,', 1)
        output.append(line)
    # Seed the perspective viewports used by the single- and four-pane layouts.
    for viewport in ('Viewport 1', 'Viewport 2'):
        for layout, index in (('OnePane', 0), ('FourPanes2x2', 1)):
            key = f'ConfigName="{layout}.{viewport}.Viewport{index}"'
            if not any(key in line for line in output):
                output.append(f'PerInstanceSettings=({key},ConfigSettings=(bIsRealtime=False))')
    return output


def apply_defaults(config):
    edit_ini(config / 'EditorPerProjectUserSettings.ini', VIEWPORT_SECTION, realtime_off)
    settings = config / 'GameUserSettings.ini'
    edit_ini(settings, 'ScalabilityGroups', lambda lines: set_values(lines, {
        'sg.ResolutionQuality': '50', **{f'sg.{group}Quality': '0' for group in SCALABILITY},
    }))
    edit_ini(settings, '/Script/FortniteGame.FortGameUserSettings', lambda lines: set_values(lines, {
        'bUseVSync': 'False', 'FrameRateLimit': '30.000000',
    }))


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
    parser.add_argument('--project', type=Path, help='Optional existing .uefnproject file')
    parser.add_argument('--runtime-archive', type=Path, help='Use an already downloaded official Wine ZIP')
    parser.add_argument('--state-dir', type=Path, help='Parent directory for the launcher profile')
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
        verify_runtime(runtime, args.rosetta)
        print(f'Runtime and UEFN executable checks passed. Game: {game}')
        return 0

    # Coordinate with the test launcher in a checkout, and with other copies of this package.
    state.mkdir(parents=True, exist_ok=True)
    with exclusive_operation(lock_root), tempfile.TemporaryFile() as setup_log:
        app = prepare_runtime(state, args.runtime_archive, args.rosetta)
        wine, server = (str(app / 'MacOS' / name) for name in ('wine', 'wineserver'))
        prefix, cache, wine_home = (state / name for name in ('prefix', 'cache/mullion', 'home'))
        wine_home.mkdir(parents=True, exist_ok=True)
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(wine_home), 'TMPDIR': '/private/tmp',
               'WINEPREFIX': str(prefix), 'WINESERVER': server, 'WINEDEBUG': '-all'}
        if args.rosetta:
            env.update(GRAPHICS_BACKEND='d3dmetal')
            graphics = 'D3D12/D3DMetal via Rosetta 2'
        else:
            metal_32 = macos < METAL_4_MACOS
            if metal_32:
                cache = cache / 'metal-3.2'
                env['MULLION_CONFIG'] = 'mullion.shaderMetalVersion = 320'
            cache.mkdir(parents=True, exist_ok=True)
            env.update(GRAPHICS_BACKEND='dxmt', DXMT_RUNTIME_DIR=str(app / 'lib/mullion'),
                       MULLION_SHADER_CACHE='1', MULLION_SHADER_CACHE_PATH=str(cache))
            metal = 'Metal 3.2' if metal_32 else 'automatic Metal version'
            graphics = f'D3D12/Mullion ({metal})'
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
            config = (prefix / 'drive_c' / Path(*windows.parts[1:]) /
                      'UnrealEditorFortnite/Saved/Config/WindowsEditor').resolve()
            require(config.is_relative_to(prefix), 'LocalAppData points outside the Wine prefix')
            apply_defaults(config)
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
            arguments = ROSETTA_ARGUMENTS if args.rosetta else ARGUMENTS
            print(f'Launching UEFN with {graphics}. Log: {log}', flush=True)
            with log.open('xb') as output:
                return subprocess.run([wine, editor, *target, *arguments], env=env, cwd=(link / EDITOR).parent,
                                      stdout=output, stderr=subprocess.STDOUT).returncode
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
