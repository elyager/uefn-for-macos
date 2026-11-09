#!/usr/bin/env python3
"""Check compressed-mip footprints and Metal copies in a cloned Wine prefix."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time

ROOT = Path(os.environ.get('UEFN_PROJECT_ROOT', Path(__file__).resolve().parents[2])).resolve()
sys.path.insert(0, str(ROOT))
from scripts.runtime.common import exclusive_operation
from scripts.runtime.native_uefn import NativeRuntime, stop_child


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require_x64_pe(path):
    data = path.read_bytes()
    if len(data) < 64 or data[:2] != b'MZ':
        raise RuntimeError('Compiler did not produce a Windows PE executable')
    offset = struct.unpack_from('<I', data, 0x3c)[0]
    if offset + 6 > len(data) or data[offset:offset + 4] != b'PE\0\0' or struct.unpack_from('<H', data, offset + 4)[0] != 0x8664:
        raise RuntimeError('Regression executable must be Windows x86-64')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New directory under /private/tmp')
    parser.add_argument('--compiler', help='Path to x86_64-w64-mingw32-clang')
    parser.add_argument('--provider', type=Path, help='Candidate DLL; defaults to the installed provider')
    args = parser.parse_args()
    compiler = args.compiler or shutil.which('x86_64-w64-mingw32-clang')
    if not compiler:
        raise RuntimeError('Provide --compiler for an LLVM-MinGW x86_64-w64-mingw32-clang')
    output = args.output.resolve()
    if not output.is_relative_to(Path('/private/tmp')) or output.exists():
        raise RuntimeError('Output must be a new directory under /private/tmp')
    runtime = NativeRuntime()
    provider = (args.provider or runtime.prefix / 'drive_c/windows/system32/madeira_d3d12.dll').resolve()
    if not provider.is_file():
        raise RuntimeError('Provider does not exist')
    output.mkdir(parents=True, mode=0o700)
    source = Path(__file__).resolve().parent
    for name in ('footprints', 'transfer'):
        exe = output / (name + '.exe')
        subprocess.run([compiler, '-O1', '-Wall', '-Wextra', '-Wl,--no-insert-timestamp',
                        '-o', str(exe), str(source / (name + '.c')), '-luuid', '-lole32'], check=True)
        require_x64_pe(exe)

    results = []
    with exclusive_operation(ROOT):
        runtime.check()
        if output.stat().st_dev != runtime.prefix.stat().st_dev:
            raise RuntimeError('Output must share the prefix filesystem for an APFS clone')
        free_before = shutil.disk_usage(output).free
        if free_before < 8 * 1024**3:
            raise RuntimeError('At least 8 GiB of free disk is required')
        prefix = output / 'prefix'
        env = None
        child = None
        try:
            subprocess.run(['/bin/cp', '-cR', str(runtime.prefix), str(prefix)], check=True)
            if free_before - shutil.disk_usage(output).free > 1024**3:
                raise RuntimeError('Prefix clone used over 1 GiB of additional disk')
            for dll in ('madeira_d3d12.dll', 'd3d12.dll'):
                target = prefix / 'drive_c/windows/system32' / dll
                if target.is_symlink():
                    raise RuntimeError('Refusing to replace a symlink in the clone')
                shutil.copy2(provider, target)
                shutil.copy2(provider, output / dll)
            shutil.copy2(runtime.prefix / 'drive_c/windows/system32/winemetal.dll', output / 'winemetal.dll')
            state = output / 'state'
            for part in ('home', 'docs', 'cache/metal'):
                (state / part).mkdir(parents=True, exist_ok=True)
            env = runtime.environment(state, window_probe=False, dll_logging=False)
            env.update(WINEPREFIX=str(prefix), WINEDEBUG='-all', MTL_DEBUG_LAYER='1',
                       MTL_DEBUG_LAYER_ERROR_MODE='assert')
            cases = [('footprints', []), ('transfer-bc7', ['bc7']), ('transfer-wide', ['wide'])]
            for name, extra in cases:
                binary = 'footprints.exe' if name == 'footprints' else 'transfer.exe'
                log_path = output / (name + '.log')
                started = time.monotonic()
                timed_out = False
                with log_path.open('w') as log:
                    child = subprocess.Popen([str(runtime.loader), str(output / binary), *extra],
                                             cwd=output, env=env, stdout=log,
                                             stderr=subprocess.STDOUT, start_new_session=True)
                    try:
                        child.wait(timeout=45)
                    except subprocess.TimeoutExpired:
                        timed_out = True
                        stop_child(child)
                log_text = log_path.read_text(errors='replace')
                expected = r'^FOOTPRINT_PASS failures=0\s*$' if name == 'footprints' else r'^TRANSFER_PASS .* failures=0\s*$'
                marker_ok = bool(re.search(expected, log_text, re.M))
                validation = 'Metal API Validation Enabled' in log_text
                architecture = name != 'footprints' or '[arm64ec]' in log_text
                passed = child.returncode == 0 and not timed_out and marker_ok and validation and architecture
                record = {'test': name, 'passed': passed, 'exit_code': child.returncode,
                          'timed_out': timed_out, 'metal_validation_enabled': validation,
                          'seconds': round(time.monotonic() - started, 2)}
                results.append(record)
                print(json.dumps(record), flush=True)
        finally:
            if child is not None:
                if child.poll() is None:
                    stop_child(child)
                for flag in ('-k', '-w'):
                    subprocess.run([str(runtime.runtime / 'server/wineserver'), flag], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            if prefix.exists():
                shutil.rmtree(prefix)
    summary = {'passed': len(results) == 3 and all(r['passed'] for r in results),
               'provider_sha256': sha256(provider), 'tests': results}
    (output / 'result.json').write_text(json.dumps(summary, indent=2) + '\n')
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print('Error: ' + str(error), file=sys.stderr)
        sys.exit(2)
