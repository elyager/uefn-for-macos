#!/usr/bin/env python3
"""Prepare, verify, or launch UEFN with the isolated macOS 26 VKMT runtime."""
import argparse
import contextlib
import datetime
import json
import mmap
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile

from macos26_builder import DESTINATION_RUNTIME, sha256
from macos26_smoke import D3D12_PROVIDER_FILES, validate_receipt
from runtime import ROOT, require


PREFIX = ROOT / '.runtime/prefixes/vkmt-macos-26'
RUNTIME_HOME = ROOT / '.runtime/homes/vkmt-macos-26'
SOURCE_GAME = (ROOT / '.runtime/UEFN.app/Contents/SharedSupport/prefix/drive_c/'
               'Program Files/Epic Games/Fortnite')
GAME = PREFIX / 'drive_c/Program Files/Epic Games/Fortnite'
EDITOR_RELATIVE = Path('FortniteGame/Binaries/Win64/'
                       'UnrealEditorFortnite-Win64-Shipping.exe')
ENGINE_RELATIVE = Path('FortniteGame/Binaries/Win64/'
                       'UnrealEditorFortnite-Engine-Win64-Shipping.dll')
CRASH_REPORTER_VCRUNTIME_RELATIVE = Path(
    'Engine/Binaries/Win64/vcruntime140.dll')
CRASH_REPORTER_PURECALL = bytes.fromhex(
    '48 83 ec 28 e8 e7 ff ff ff 48 85 c0 74 06 '
    'ff 15 34 ea 00 00 ff 15 de e9 00 00')
CRASH_REPORTER_PURECALL_ABORT = (
    bytes.fromhex('eb 12').ljust(20, b'\xcc') +
    bytes.fromhex('ff 15 de e9 00 00'))
PROVIDER = DESTINATION_RUNTIME / 'graphics/vkd3d-proton-macos-v1.0'
CPU_PROVIDERS = {
    'xtajit64.dll': '0dde3c54ff286553b0592d58057e99f9ef4aca0d86436d1c1fa2e38d3fc14330',
    'xtajit.dll': 'e030b4d33909d6158bf1a8521f948a4ddde85da8368e2d605ced301ff14ffee1',
}


def host_check():
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Native Apple Silicon macOS required')
    version = tuple(int(part) for part in platform.mac_ver()[0].split('.')[:2])
    require(version >= (26, 6), 'macOS 26.6+ required')
    validate_receipt(DESTINATION_RUNTIME)


def provider_check():
    for name, expected in D3D12_PROVIDER_FILES.items():
        require(sha256(PROVIDER / name) == expected,
                'D3D12 provider hash mismatch: ' + name)


def resolve_cpu_providers(provider_dir=None):
    system32 = PREFIX / 'drive_c/windows/system32'
    if provider_dir is None:
        return {name: system32 / name for name in CPU_PROVIDERS}
    provider_dir = provider_dir.expanduser().resolve()
    require(provider_dir.is_dir(),
            'Candidate provider directory missing: ' + str(provider_dir))
    providers = {name: provider_dir / name for name in CPU_PROVIDERS}
    for name, path in providers.items():
        require(path.is_file(), 'Candidate provider missing: ' + name)
    return providers


@contextlib.contextmanager
def staged_cpu_provider_prefix(providers, use_candidate):
    if not use_candidate:
        yield PREFIX
        return

    with tempfile.TemporaryDirectory(
            prefix='.uefn-candidate-', dir=PREFIX.parent) as tmp:
        staged = Path(tmp) / 'prefix'
        subprocess.run(['/bin/cp', '-cR', str(PREFIX), str(staged)],
                       check=True)
        system32 = staged / 'drive_c/windows/system32'
        for name, source in providers.items():
            shutil.copy2(source, system32 / name)
            require(sha256(system32 / name) == sha256(source),
                    'Candidate provider staging mismatch: ' + name)
        yield staged


def stop_candidate_wine(build, env):
    wineserver = build / 'server/wineserver'
    require(wineserver.is_file(),
            'Native Wine server missing: ' + str(wineserver))
    for option in ('-k', '-w'):
        try:
            subprocess.run(
                [str(wineserver), option], env=env, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                timeout=10)
        except subprocess.TimeoutExpired:
            pass


def build_directory():
    return DESTINATION_RUNTIME / 'wine/build-ec'


def editor_command(build, game=GAME):
    return [str(build / 'wine'), str(game / EDITOR_RELATIVE),
            '-d3d12', '-nohighdpi']


def bypass_candidate_crash_reporter_purecall_dialog(runtime_prefix):
    game = runtime_prefix / GAME.relative_to(PREFIX)
    runtime = game / CRASH_REPORTER_VCRUNTIME_RELATIVE
    require(runtime.is_file(),
            'Crash reporter vcruntime missing: ' + str(runtime))
    replacement = CRASH_REPORTER_PURECALL_ABORT
    with runtime.open('r+b') as stream:
        with mmap.mmap(stream.fileno(), 0) as mapped:
            offset = mapped.find(CRASH_REPORTER_PURECALL)
            require(offset >= 0, 'Crash reporter purecall body not found')
            require(mapped.find(CRASH_REPORTER_PURECALL, offset + 1) < 0,
                    'Crash reporter purecall body is ambiguous')
            mapped[offset:offset + len(replacement)] = replacement
            mapped.flush()
            require(mapped.find(CRASH_REPORTER_PURECALL) < 0 and
                    mapped.find(CRASH_REPORTER_PURECALL_ABORT) == offset,
                    'Could not bypass candidate crash reporter purecall dialog')
    return game


def base_environment():
    build = build_directory()
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('WINE', 'CX_', 'DYLD_', 'VK_ICD_', 'VKD3D_', 'DXVK_'))}
    env.update({
        'HOME': str(RUNTIME_HOME),
        'WINEPREFIX': str(PREFIX),
        'WINEBUILDDIR': str(build),
        'WINEDEBUG': os.environ.get('VKMT_WINEDEBUG', '-all'),
        'WINEDEBUGGER': 'none',
        'WINEDLLOVERRIDES': 'd3d12,d3d12core,dxgi=n,b',
        'DYLD_LIBRARY_PATH': ':'.join(str(path) for path in (
            PROVIDER,
            build / 'runtime/gstreamer-arm64/lib',
            build / 'dlls/winecoreaudio.drv',
            build / 'dlls/secur32',
            build / 'dlls/ntdll',
            build / 'dlls/win32u',
        )),
        'VK_ICD_FILENAMES': str(PROVIDER / 'MoltenVK_icd.json'),
        'VKMT_ALLOW_NON_SINGLE_TEXEL_ALIGNMENT': '1',
        'MVK_PRESENT_MODE': '1',
        'FEX_TSOENABLED': '0',
        'FEX_VECTORTSOENABLED': '0',
        'FEX_MEMCPYSETTSOENABLED': '0',
        'FEX_SILENTLOG': '1',
        'MVK_CONFIG_LOG_LEVEL': '0',
        'MVK_CONFIG_TRACE_VULKAN_CALLS': '0',
        'MTL_CAPTURE_ENABLED': '0',
    })
    manifest = PREFIX / '.vkmt/gpu-cache/MANIFEST.tsv'
    if manifest.is_file():
        generation = next((line.split('\t', 1)[1] for line in manifest.read_text().splitlines()
                           if line.startswith('generation\t')), '')
        cache = PREFIX / '.vkmt/gpu-cache' / generation
        require(generation.startswith('v2-') and cache.is_dir(),
                'Invalid VKMT GPU cache manifest')
        env.update({
            'DXVK_SHADER_CACHE': '1',
            'DXVK_SHADER_CACHE_PATH': str(cache / 'dxvk'),
            'VKD3D_SHADER_CACHE_PATH': str(cache / 'vkd3d'),
            'XDG_CACHE_HOME': str(cache / 'xdg'),
            'MTL_SHADER_CACHE_DIR': str(cache / 'metal'),
        })
    return env


def initialize_prefix():
    PREFIX.mkdir(parents=True, exist_ok=True, mode=0o700)
    RUNTIME_HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = base_environment()
    build = build_directory()
    if not (PREFIX / 'system.reg').is_file():
        subprocess.run([str(build / 'wine'), 'wineboot', '--init'],
                       env=env, check=True)
        subprocess.run([str(build / 'server/wineserver'), '-w'], env=env, check=True)
    subprocess.run([str(DESTINATION_RUNTIME / 'scripts/stage-runtime-providers.sh'),
                    '--prefix', str(PREFIX)], env=env, check=True)


def stage_graphics_provider():
    system32 = PREFIX / 'drive_c/windows/system32'
    system32.mkdir(parents=True, exist_ok=True)
    for name in ('d3d12.dll', 'd3d12core.dll', 'dxgi.dll'):
        shutil.copy2(PROVIDER / name, system32 / name)


def clone_game(source):
    source = source.expanduser().resolve()
    require(source.is_dir() and (source / EDITOR_RELATIVE).is_file(),
            'Source is not a Fortnite/UEFN installation: ' + str(source))
    if GAME.exists():
        require((GAME / EDITOR_RELATIVE).is_file(),
                'Native UEFN destination is incomplete; it was preserved')
        print('Native UEFN game files already exist; no files overwritten.')
        return False
    GAME.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.uefn-native-install-', dir=GAME.parent) as tmp:
        staged = Path(tmp) / 'Fortnite'
        subprocess.run(['/bin/cp', '-cR', str(source), str(staged)], check=True)
        require((staged / EDITOR_RELATIVE).is_file(), 'APFS clone is incomplete')
        staged.rename(GAME)
    return True


def write_receipt(source):
    receipt = {
        'schema_version': 1,
        'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'target': 'macOS 26.6+',
        'runtime': str(DESTINATION_RUNTIME),
        'prefix': str(PREFIX),
        'source_game': str(source.expanduser().resolve()),
        'editor_sha256': sha256(GAME / EDITOR_RELATIVE),
        'graphics_provider_sha256': D3D12_PROVIDER_FILES,
    }
    target = PREFIX / '.vkmt/uefn-macos26.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(receipt, indent=2) + '\n')


def prepare(source, dry_run):
    host_check()
    provider_check()
    if dry_run:
        print('Would initialize ' + str(PREFIX))
        print('Would stage verified FEX and macOS D3D12 providers')
        print('Would APFS-clone ' + str(source) + ' to ' + str(GAME))
        return
    initialize_prefix()
    stage_graphics_provider()
    cloned = clone_game(source)
    if cloned or not (PREFIX / '.vkmt/uefn-macos26.json').is_file():
        write_receipt(source)
    check()


def check():
    host_check()
    provider_check()
    require((PREFIX / 'system.reg').is_file(), 'Native prefix missing; run --prepare')
    system32 = PREFIX / 'drive_c/windows/system32'
    for name, expected in CPU_PROVIDERS.items():
        require(sha256(system32 / name) == expected, 'FEX provider mismatch: ' + name)
    for name in ('d3d12.dll', 'd3d12core.dll', 'dxgi.dll'):
        require(sha256(system32 / name) == D3D12_PROVIDER_FILES[name],
                'Staged D3D12 provider mismatch: ' + name)
    require((GAME / EDITOR_RELATIVE).is_file(), 'UEFN game files missing; run --prepare')
    receipt_path = PREFIX / '.vkmt/uefn-macos26.json'
    require(receipt_path.is_file(), 'Native UEFN receipt missing; run --prepare')
    receipt = json.loads(receipt_path.read_text())
    require(receipt.get('schema_version') == 1 and
            receipt.get('target') == 'macOS 26.6+', 'Native UEFN receipt mismatch')
    require(receipt.get('editor_sha256') == sha256(GAME / EDITOR_RELATIVE),
            'Native UEFN executable changed after preparation')
    require(receipt.get('graphics_provider_sha256') == D3D12_PROVIDER_FILES,
            'Native UEFN graphics receipt mismatch')
    print('macOS 26 native UEFN files and providers verified.')


def launch(dry_run, provider_dir=None):
    check()
    build = build_directory()
    providers = resolve_cpu_providers(provider_dir)
    preview_command = editor_command(build)
    print('+ ' + shlex.join(preview_command))
    if dry_run:
        if provider_dir is not None:
            print('Would clone the native prefix and stage CPU providers from ' +
                  str(provider_dir.expanduser().resolve()))
        return 0
    logs = ROOT / 'logs' / ('native-uefn-macos26-' +
                            datetime.datetime.now().strftime('%Y%m%d-%H%M%S') +
                            '-' + str(os.getpid()))
    logs.mkdir(mode=0o700)
    print('Launching UEFN. Logs: ' + str(logs), flush=True)
    started = datetime.datetime.now(datetime.timezone.utc)
    launch_context = {
        'schema_version': 1,
        'openssl_ia32cap': base_environment().get('OPENSSL_ia32cap'),
        'prefix_mode': ('candidate-clone' if provider_dir is not None else
                        'installed'),
        'cpu_provider_sha256': {
            name: sha256(path) for name, path in providers.items()
        },
        'cpu_provider_source': {
            name: str(path) for name, path in providers.items()
        },
    }
    (logs / 'launch-context.json').write_text(
        json.dumps(launch_context, indent=2) + '\n')
    with staged_cpu_provider_prefix(
            providers, provider_dir is not None) as runtime_prefix:
        env = base_environment()
        env['WINEPREFIX'] = str(runtime_prefix)
        runtime_game = GAME
        if provider_dir is not None:
            runtime_game = bypass_candidate_crash_reporter_purecall_dialog(
                runtime_prefix)
            env['WINEDLLOVERRIDES'] += ';vcruntime140=n,b'
        command = editor_command(build, runtime_game)
        interrupted = False
        try:
            with (logs / 'launcher.log').open('w') as output:
                try:
                    result = subprocess.run(
                        command, cwd=GAME / EDITOR_RELATIVE.parent, env=env,
                        stdout=output, stderr=subprocess.STDOUT)
                except KeyboardInterrupt:
                    interrupted = True
                    result = subprocess.CompletedProcess(command, 130)
        finally:
            if provider_dir is not None:
                stop_candidate_wine(build, env)
            for editor_log in runtime_prefix.glob(
                    'drive_c/users/*/AppData/Local/UnrealEditorFortnite/'
                    'Saved/Logs/UnrealEditorFortnite.log'):
                if editor_log.stat().st_mtime >= started.timestamp():
                    shutil.copy2(editor_log, logs / 'editor.log')
    (logs / 'launcher-exit-code.txt').write_text(str(result.returncode) + '\n')
    startup_result = {
        'schema_version': 1,
        'target': 'macOS 26.6+',
        'runtime': str(DESTINATION_RUNTIME),
        'prefix': str(PREFIX),
        'command': command,
        'started_utc': started.isoformat(),
        'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'launcher_exit_code': result.returncode,
        'launcher_process_exit_zero': result.returncode == 0,
        'launcher_interrupted': interrupted,
        **launch_context,
        'editor_startup_verified': False,
        'verification_note': (
            'The launcher exit code alone does not establish that the editor '
            'opened, rendered, or remained stable. Review launcher.log and '
            'editor logs before changing editor_startup_verified.'),
    }
    (logs / 'startup-result.json').write_text(
        json.dumps(startup_result, indent=2) + '\n')
    print('UEFN exited ' + str(result.returncode) + '. Review ' + str(logs / 'launcher.log'))
    return result.returncode


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--macos', required=True, choices=('26',))
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--check', action='store_true')
    parser.add_argument('--source', type=Path, default=SOURCE_GAME)
    parser.add_argument(
        '--cpu-provider-dir', type=Path,
        help=('Launch from a temporary cloned prefix with xtajit.dll and '
              'xtajit64.dll from this directory'))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.prepare:
        require(args.cpu_provider_dir is None,
                '--cpu-provider-dir is only valid when launching UEFN')
        prepare(args.source, args.dry_run)
        return 0
    if args.check:
        require(args.cpu_provider_dir is None,
                '--cpu-provider-dir is only valid when launching UEFN')
        check()
        return 0
    return launch(args.dry_run, args.cpu_provider_dir)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, KeyError,
            subprocess.CalledProcessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        sys.exit(1)
