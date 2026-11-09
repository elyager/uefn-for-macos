#!/usr/bin/env python3
"""Prepare and launch the Apple Silicon UEFN test profile."""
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
from scripts.runtime.wine_allocation_fix import build

ARCHIVE_NAME = 'MetalSharp-Wine-6.0-arm64.zip'
ARCHIVE_SHA256 = '25f7dff91000c03c835b800980878acb12c1f952a4b7853f77de7f21fb87046f'
NTDLL_SHA256 = 'c545920a32ff20f19bee66eff416e6824df824d4901726a1a74eac72ce5a3a4d'
MINIMUM_MACOS = 15
METAL_4_MACOS = 27
EDITOR = Path('FortniteGame/Binaries/Win64') / EDITOR_NAME
GAME_LINK = Path('drive_c/Program Files/Epic Games/Fortnite')
ARGUMENTS = ('-d3d12', '-r.RayTracing=0', '-nohighdpi', '-nocefaccelpaint', '--disable-stack-profiler')
VIEWPORT_SECTION = '/Script/UnrealEd.LevelEditorViewportSettings'
SCALABILITY = ('ViewDistance', 'AntiAliasing', 'Shadow', 'GlobalIllumination', 'Reflection',
               'PostProcess', 'Texture', 'Effects', 'Foliage', 'Shading', 'Landscape')


def prepare_runtime(state, archive):
    runtime = state / 'MetalSharp-Wine.app'
    ntdll = Path('Contents/lib/wine/aarch64-unix/ntdll.so')
    if not runtime.exists():
        with tempfile.TemporaryDirectory(prefix='runtime-', dir=state) as work:
            stage = Path(work)
            if archive is None:
                archive = stage / ARCHIVE_NAME
                url = 'https://github.com/metalsharp/MetalSharp-Wine/releases/download/v6.0/' + ARCHIVE_NAME
                subprocess.run(['/usr/bin/curl', '--fail', '--location', '--retry', '2',
                                '--output', str(archive), url], check=True)
            require(digest(archive) == ARCHIVE_SHA256, 'Wine archive checksum mismatch')
            subprocess.run(['/usr/bin/ditto', '-x', '-k', str(archive), str(stage)], check=True)
            app = stage / runtime.name
            subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(app)], check=True)
            patched = stage / 'patched-ntdll.so'
            require(build(app / ntdll, patched)['candidate_sha256'] == NTDLL_SHA256,
                    'Patched Wine checksum mismatch')
            patched.replace(app / ntdll)
            app.rename(runtime)
    require(digest(runtime / ntdll) == NTDLL_SHA256, 'Installed Wine patch checksum mismatch')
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
    parser.add_argument('--game', type=Path, help='Fortnite installation folder containing FortniteGame')
    parser.add_argument('--project', type=Path, help='Optional existing .uefnproject file')
    parser.add_argument('--runtime-archive', type=Path, help='Use an already downloaded official Wine ZIP')
    parser.add_argument('--prepare-only', action='store_true', help='Prepare the runtime and defaults without opening UEFN')
    parser.add_argument('--state-dir', type=Path, default=Path.home() / 'Library/Application Support/UEFN Apple Silicon')
    args = parser.parse_args()
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Use native Python 3 on an Apple Silicon Mac')
    macos = int(platform.mac_ver()[0].split('.')[0])
    require(macos >= MINIMUM_MACOS, f'MetalSharp Wine 6.0 requires macOS {MINIMUM_MACOS} or later')
    os.umask(0o077)
    state = args.state_dir.expanduser().resolve()
    state.mkdir(parents=True, exist_ok=True)
    prefs = state / 'launcher.json'
    game = args.game or (Path(json.loads(prefs.read_text())['game']) if prefs.exists() else None)
    if game is not None:
        game = game.expanduser().resolve()
        require((game / EDITOR).is_file(), f'UEFN executable missing under {game}')
    require(args.prepare_only or game is not None, 'Supply --game "/path/to/Fortnite" on your first launch')
    project = args.project.expanduser().resolve() if args.project else None
    require(project is None or (project.is_file() and project.suffix.lower() == '.uefnproject'),
            'Supply an existing .uefnproject file')

    # Coordinate with the test launcher in a checkout, and with other copies of this package.
    lock_root = ROOT if (ROOT / 'bin/run-native-uefn.sh').exists() else state
    with exclusive_operation(lock_root), tempfile.TemporaryFile() as setup_log:
        app = prepare_runtime(state, args.runtime_archive)
        wine, server = (str(app / 'MacOS' / name) for name in ('wine', 'wineserver'))
        prefix, cache, wine_home = (state / name for name in ('prefix', 'cache/mullion', 'home'))
        metal_32 = macos < METAL_4_MACOS
        if metal_32:
            cache = cache / 'metal-3.2'
        for directory in (cache, wine_home):
            directory.mkdir(parents=True, exist_ok=True)
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(wine_home), 'TMPDIR': '/private/tmp',
               'WINEPREFIX': str(prefix), 'WINESERVER': server, 'GRAPHICS_BACKEND': 'dxmt',
               'DXMT_RUNTIME_DIR': str(app / 'lib/mullion'), 'WINEDEBUG': '-all',
               'MULLION_SHADER_CACHE': '1', 'MULLION_SHADER_CACHE_PATH': str(cache)}
        if metal_32:
            env['MULLION_CONFIG'] = 'mullion.shaderMetalVersion = 320'
        try:
            if not (prefix / 'system.reg').exists():
                subprocess.run([wine, 'wineboot', '-i'], env=env, cwd=state,
                               stdout=setup_log, stderr=subprocess.STDOUT, check=True, timeout=180)
            local = subprocess.check_output([wine, 'cmd', '/d', '/c', 'echo', '%LOCALAPPDATA%'],
                                            env=env, cwd=state, text=True, timeout=30).strip()
            windows = PureWindowsPath(local)
            require(windows.drive.lower() == 'c:' and len(windows.parts) > 1, 'Wine did not resolve LocalAppData')
            config = (prefix / 'drive_c' / Path(*windows.parts[1:]) /
                      'UnrealEditorFortnite/Saved/Config/WindowsEditor').resolve()
            require(config.is_relative_to(prefix), 'LocalAppData points outside the Wine prefix')
            apply_defaults(config)
            if game is not None:
                prefs.write_text(json.dumps({'game': str(game)}, indent=2) + '\n')
            if args.prepare_only:
                print(f'Profile ready: {state}\nMullion shader cache: {cache}')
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
            metal = 'Metal 3.2' if metal_32 else 'automatic Metal version'
            print(f'Launching UEFN with D3D12/Mullion ({metal}). Log: {log}', flush=True)
            with log.open('xb') as output:
                return subprocess.run([wine, editor, *target, *ARGUMENTS], env=env, cwd=(link / EDITOR).parent,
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
