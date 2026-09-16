#!/usr/bin/env python3
"""Exercise a source-built ntdll in an explicitly isolated runtime and prefix."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess

from scripts.runtime import native_uefn as native
from scripts.candidates.build_wine_sync_config import (
    DLL, TOOLCHAIN, digest, require)


def symbols(dll, names):
    data = dll.read_bytes()
    pe = struct.unpack_from('<I', data, 60)[0]
    optional = struct.unpack_from('<H', data, pe + 20)[0]
    count = struct.unpack_from('<H', data, pe + 6)[0]
    sections = [struct.unpack_from('<I', data, pe + 24 + optional + i * 40 + 12)[0] for i in range(count)]
    table = subprocess.check_output([str(TOOLCHAIN / 'bin/llvm-objdump'), '-t', str(dll)], text=True)
    result = {}
    for name in names:
        matches = re.finditer(r'\(sec\s+(\d+)\).*?(0x[0-9a-f]+) ' + re.escape(name) + '$', table, re.M)
        result[name] = [sections[int(m[1]) - 1] + int(m[2], 16) for m in matches]
    return result


def environment(runtime, prefix):
    env = native.base_environment('d3d12', '12_2', '6_6', prefix)
    env['WINEBUILDDIR'] = str(runtime)
    env['DYLD_LIBRARY_PATH'] = env['DYLD_LIBRARY_PATH'].replace(str(native.build_directory()), str(runtime))
    env.update(WINEDEBUG='-all', FEX_SILENTLOG='1')
    env.pop('FEX_MULTIBLOCK', None)
    env.pop('FEX_MAXINST', None)
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    runtime, prefix, output = (p.expanduser().resolve() for p in (args.runtime, args.prefix, args.output))
    require(runtime != native.build_directory().resolve(), 'Use an isolated runtime')
    require(prefix != native.PREFIX.resolve(), 'Use an isolated prefix')
    require((prefix / 'system.reg').is_file(), 'Prepared test prefix missing')
    require(not output.exists(), 'Use a new output directory')
    offsets = symbols(runtime / DLL, ('wow64_sync_metrics', 'steam_wait_poll_enabled'))
    require(all(len(values) == 2 for values in offsets.values()), 'Expected both native and ARM64EC globals')
    # FEX in this release retains a view into a temporary executable path. A
    # nested test directory avoids its known short-path startup corruption;
    # this is a diagnostic workaround, not a fix to FEX.
    executables = output / 'isolated-executables'
    executables.mkdir(parents=True)
    records = []
    for index, arch in enumerate(('aarch64', 'x86_64')):
        exe = executables / ('sync-' + arch + '.exe')
        command = [TOOLCHAIN / ('bin/' + arch + '-w64-mingw32-clang'), '-O2', '-Wall', '-Wextra', '-Werror']
        if arch == 'aarch64':
            command += ['-ffixed-x18', '-ffixed-x28']
        subprocess.run([str(x) for x in command + [native.ROOT / 'native/macos26/probes/wine-sync-config-test.c', '-o', exe]], check=True)
        cases = [('sync-' + arch + '.exe', 0, 1, 0), ('sync-' + arch + '.exe', 1, 1, 0),
                 ('steam.exe', 0, 0, 0), ('StEaM.ExE', 1, 1, 1)]
        for number, (name, metrics, recovery, expected) in enumerate(cases):
            target = executables / name
            if target != exe:
                shutil.copy2(exe, target)
            env = environment(runtime, prefix)
            env.update(VKMT_WOW64_SYNC_METRICS=str(metrics), VKMT_STEAM_BOOTSTRAP_WAKE_RECOVERY=str(recovery))
            command = [runtime / 'wine', target, hex(offsets['wow64_sync_metrics'][index]),
                       hex(offsets['steam_wait_poll_enabled'][index]), str(metrics), str(expected)]
            log = output / (arch + '-' + str(number) + '.log')
            with log.open('w') as stream:
                process = subprocess.Popen([str(x) for x in command], env=env, cwd=executables,
                                           stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    code = process.wait(timeout=40)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    code = 124
            passed = code == 0 and 'code=0 snapshot=PASS' in log.read_text(errors='replace')
            record = dict(arch=arch, executable=name, metrics=metrics, recovery=recovery,
                          expected_recovery=expected, pid=process.pid, exit_code=code, passed=passed, log=str(log))
            records.append(record)
            print(json.dumps(record), flush=True)
    result = dict(dll_sha256=digest(runtime / DLL), offsets=offsets, tests=records)
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    return 0 if all(item['passed'] for item in records) else 1


if __name__ == '__main__':
    raise SystemExit(main())
