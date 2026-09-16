#!/usr/bin/env python3
"""Build and run the minimal UEFN engine-DLL FEX/ARM64EC reproducer."""
import argparse
import contextlib
import datetime
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from scripts.runtime.macos26_builder import sha256
from scripts.runtime.native_uefn import (
    CPU_PROVIDERS, GAME, PREFIX, base_environment, build_directory, host_check)
from scripts.runtime.runtime import ROOT, require


TARGET_DLL = 'UnrealEditorFortnite-Engine-Win64-Shipping.dll'
SOURCE = ROOT / 'native/arm64ec-unwind/dll_loader.c'
# Internal RSA context entry points are valid only for this inspected DLL.
ENGINE_RSA_SHA256 = '0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121'


def build_command(zig, output):
    return [
        zig, 'cc', '-target', 'x86_64-windows-gnu', '-nostdlib',
        '-msse4.2', '-fno-sanitize=all', f'-DTARGET_DLL="{TARGET_DLL}"',
        SOURCE, '-lkernel32',
        '-Wl,-e,mainCRTStartup', '-Wl,--subsystem,console', '-o', output,
    ]


def classify(exit_code, output):
    checks = {
        'sse42_available': 'ARM64EC_SSE42_AVAILABLE' in output,
        'sse42_missing': 'ARM64EC_SSE42_MISSING' in output,
        'crc32_executed': 'ARM64EC_CRC32_EXECUTED' in output,
        'crc32_correct': 'ARM64EC_CRC32_CORRECT' in output,
        'crc32_incorrect': 'ARM64EC_CRC32_INCORRECT' in output,
        'engine_load_started': 'ARM64EC_DLL_LOAD_BEGIN' in output,
        'engine_load_completed': 'ARM64EC_DLL_LOAD_OK' in output,
        'engine_rsa_correct': 'ARM64EC_ENGINE_RSA_CORRECT' in output,
        'engine_rsa_incorrect': 'ARM64EC_ENGINE_RSA_INCORRECT' in output,
        'engine_sha1_correct': 'ARM64EC_ENGINE_SHA1_CORRECT' in output,
        'engine_sha1_incorrect': 'ARM64EC_ENGINE_SHA1_INCORRECT' in output,
        'engine_sha1_unavailable': 'ARM64EC_ENGINE_SHA1_UNAVAILABLE' in output,
        'process_exited_zero': exit_code == 0,
        'execute_access_violation': (
            'EXCEPTION_ACCESS_VIOLATION' in output and
            re.search(r'info\[0\]=0*8(?:\s|$)', output) is not None
        ),
        'emulator_stack_frame_rejected': (
            'invalid frame' in output and
            'Exception frame is not in stack limits' in output
        ),
    }
    checks['startup_path_passed'] = (
        checks['sse42_available'] and
        not checks['sse42_missing'] and
        checks['crc32_executed'] and
        checks['crc32_correct'] and
        not checks['crc32_incorrect'] and
        checks['engine_load_started'] and
        checks['engine_load_completed'] and
        checks['engine_rsa_correct'] and
        not checks['engine_rsa_incorrect'] and
        checks['engine_sha1_correct'] and
        not checks['engine_sha1_incorrect'] and
        not checks['engine_sha1_unavailable'] and
        checks['process_exited_zero'] and
        not checks['execute_access_violation'] and
        not checks['emulator_stack_frame_rejected']
    )
    checks['known_blocker_reproduced'] = (
        checks['engine_load_started'] and
        not checks['engine_load_completed'] and
        exit_code == 5 and
        checks['execute_access_violation'] and
        checks['emulator_stack_frame_rejected']
    )
    return checks


def execution_timeout(trace_memory):
    # Wine's virtual-memory trace is several megabytes for this single DLL
    # load.  Once the early JIT crash is fixed, the loader needs a larger
    # budget to finish while emitting that diagnostic stream.
    return 120 if trace_memory else 60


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


def validate_inputs(provider_dir=None):
    host_check()
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Native Apple Silicon macOS required')
    require((PREFIX / 'system.reg').is_file(),
            'Native UEFN prefix missing; run ./run-native-uefn.sh --prepare')
    system32 = PREFIX / 'drive_c/windows/system32'
    for name, expected in CPU_PROVIDERS.items():
        require(sha256(system32 / name) == expected,
                'FEX provider mismatch: ' + name)
    require((GAME / 'FortniteGame/Binaries/Win64' / TARGET_DLL).is_file(),
            'UEFN engine DLL missing from the native prefix')
    require(sha256(GAME / 'FortniteGame/Binaries/Win64' / TARGET_DLL) ==
            ENGINE_RSA_SHA256,
            'Engine version changed; revalidate the RSA regression entry points')
    require(SOURCE.is_file(), 'Reproducer source missing: ' + str(SOURCE))
    return resolve_cpu_providers(provider_dir)


def clone_directory(source, destination):
    require(source.is_dir(), 'Prefix directory missing: ' + str(source))
    require(not destination.exists(),
            'Refusing to replace staged prefix path: ' + str(destination))
    subprocess.run(['/bin/cp', '-cR', str(source), str(destination)], check=True)


def stop_staged_wine(build, env):
    wineserver = build / 'server/wineserver'
    require(wineserver.is_file(), 'Native Wine server missing: ' + str(wineserver))
    for option in ('-k', '-w'):
        try:
            subprocess.run(
                [str(wineserver), option], env=env, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                timeout=10)
        except subprocess.TimeoutExpired:
            pass


@contextlib.contextmanager
def staged_prefix(providers, use_candidate):
    if not use_candidate:
        yield PREFIX
        return

    with tempfile.TemporaryDirectory(
            prefix='.arm64ec-unwind-candidate-', dir=PREFIX.parent) as tmp:
        staged = Path(tmp) / 'prefix'
        staged.mkdir(mode=0o700)
        for name in ('.update-timestamp', 'system.reg', 'user.reg', 'userdef.reg'):
            source = PREFIX / name
            if source.is_file():
                shutil.copy2(source, staged / name)
        for name in ('.vkmt', 'dosdevices'):
            source = PREFIX / name
            if source.is_dir():
                clone_directory(source, staged / name)

        source_drive = PREFIX / 'drive_c'
        staged_drive = staged / 'drive_c'
        staged_drive.mkdir()
        for name in ('Program Files (x86)', 'ProgramData', 'users', 'windows'):
            clone_directory(source_drive / name, staged_drive / name)

        source_program_files = source_drive / 'Program Files'
        staged_program_files = staged_drive / 'Program Files'
        staged_program_files.mkdir()
        for source in source_program_files.iterdir():
            if source.name != 'Epic Games':
                clone_directory(source, staged_program_files / source.name)
        staged_epic = staged_program_files / 'Epic Games'
        staged_epic.mkdir()
        (staged_epic / 'Fortnite').symlink_to(GAME, target_is_directory=True)

        system32 = staged_drive / 'windows/system32'
        for name, source in providers.items():
            shutil.copy2(source, system32 / name)
            require(sha256(system32 / name) == sha256(source),
                    'Candidate provider staging mismatch: ' + name)
        yield staged


def reproduce(trace_memory=False, provider_dir=None):
    providers = validate_inputs(provider_dir)
    zig = shutil.which('zig')
    require(zig is not None, 'Zig is required to build the reproducer')
    build = build_directory()
    wine = build / 'wine'
    require(wine.is_file(), 'Native Wine launcher missing: ' + str(wine))

    logs = ROOT / 'logs'
    logs.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    evidence = logs / f'arm64ec-unwind-repro-{stamp}-{os.getpid()}'
    evidence.mkdir(mode=0o700)
    executable = evidence / 'engine-dll-loader.exe'

    build_env = os.environ.copy()
    build_env.update({
        'ZIG_GLOBAL_CACHE_DIR': '/private/tmp/zig-global-cache-vkmt',
        'ZIG_LOCAL_CACHE_DIR': '/private/tmp/zig-local-cache-vkmt',
    })
    compile_command = build_command(zig, executable)
    compile_result = subprocess.run(
        [str(value) for value in compile_command], env=build_env,
        capture_output=True, text=True, timeout=30)
    build_output = compile_result.stdout + compile_result.stderr
    (evidence / 'build.log').write_text(build_output)
    require(compile_result.returncode == 0,
            'Reproducer compilation failed; see ' + str(evidence / 'build.log'))

    installed_before = {
        name: sha256(PREFIX / 'drive_c/windows/system32' / name)
        for name in CPU_PROVIDERS
    }
    command = ['/usr/bin/arch', '-arm64', wine, executable]
    with staged_prefix(providers, provider_dir is not None) as runtime_prefix:
        env = base_environment()
        env.update({
            'WINEPREFIX': str(runtime_prefix),
            'WINEDEBUG': '+seh',
            'MVK_CONFIG_LOG_LEVEL': '0',
        })
        if trace_memory:
            # Existing Wine/FEX diagnostics expose allocation, protection and
            # release boundaries without changing the provider under investigation.
            env.update({'WINEDEBUG': '+seh,+virtual', 'FEX_SILENTLOG': '0'})
        timed_out = False
        exit_code = 2
        output = ''
        try:
            try:
                # Wine descendants can inherit stdout after this process exits.
                # A file avoids waiting for an unrelated inherited pipe writer.
                with (evidence / 'runtime.log').open('w') as log:
                    result = subprocess.run(
                        [str(value) for value in command],
                        cwd=GAME / 'FortniteGame/Binaries/Win64', env=env,
                        stdout=log, stderr=subprocess.STDOUT,
                        timeout=execution_timeout(trace_memory))
                exit_code = result.returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                exit_code = 124
        finally:
            if provider_dir is not None:
                stop_staged_wine(build, env)
            output = (evidence / 'runtime.log').read_text(errors='replace')

    installed_after = {
        name: sha256(PREFIX / 'drive_c/windows/system32' / name)
        for name in CPU_PROVIDERS
    }

    checks = classify(exit_code, output)
    checks['timed_out'] = timed_out
    report = {
        'schema_version': 1,
        'target': 'macOS 26.6+',
        'host_macos': platform.mac_ver()[0],
        'host_architecture': platform.machine(),
        'runtime': str(build.parents[1].relative_to(ROOT)),
        'prefix': str(PREFIX.relative_to(ROOT)),
        'prefix_mode': ('candidate-clone' if provider_dir is not None else
                        'installed'),
        'target_dll': TARGET_DLL,
        'openssl_ia32cap': env.get('OPENSSL_ia32cap'),
        'trace_memory': trace_memory,
        'timeout_seconds': execution_timeout(trace_memory),
        'cpu_provider_sha256': {
            name: sha256(path) for name, path in providers.items()
        },
        'cpu_provider_source': {
            name: str(path) for name, path in providers.items()
        },
        'installed_cpu_provider_sha256': installed_after,
        'installed_cpu_providers_unchanged': installed_before == installed_after,
        'source_sha256': sha256(SOURCE),
        'target_dll_sha256': sha256(
            GAME / 'FortniteGame/Binaries/Win64' / TARGET_DLL),
        'executable_sha256': sha256(executable),
        'compile_command': [str(value) for value in compile_command],
        'command': [str(value) for value in command],
        'exit_code': exit_code,
        'checks': checks,
        'result': (
            'passed' if checks['startup_path_passed'] else
            'known-blocker-reproduced' if checks['known_blocker_reproduced'] else
            'unexpected-failure'
        ),
        'scope': (
            'Loads the main UEFN engine DLL, verifies its exported SHA-1 '
            'function against known digests across padding boundaries, verifies '
            'RSA public-decrypt with valid and invalid synthetic signatures, and '
            'checks for the known executable-code-buffer access '
            'violation followed by an out-of-stack ARM64EC exception frame.'
        ),
    }
    report_path = evidence / 'repro-result.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(checks, indent=2))
    print('Evidence: ' + str(report_path))
    if checks['startup_path_passed']:
        return 0
    if checks['known_blocker_reproduced']:
        print('Blocked: reproduced the known FEX/ARM64EC startup failure.',
              file=sys.stderr)
        return 1
    print('Blocked: the engine DLL failed with a different signature.',
          file=sys.stderr)
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--macos', required=True, choices=('26',))
    parser.add_argument('--trace-memory', action='store_true',
                        help='Enable Wine virtual-memory and FEX diagnostics')
    parser.add_argument(
        '--cpu-provider-dir', type=Path,
        help=('Test xtajit.dll and xtajit64.dll from this directory in a '
              'temporary cloned prefix; the installed prefix is not modified'))
    args = parser.parse_args()
    try:
        return reproduce(trace_memory=args.trace_memory,
                         provider_dir=args.cpu_provider_dir)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
