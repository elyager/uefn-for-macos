#!/usr/bin/env python3
"""Run the real x64 callback regression in a temporary APFS-cloned Wine prefix."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.runtime.common import digest
from scripts.runtime.native_uefn import NativeRuntime, PROFILE, stop_child


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, default=PROFILE)
    parser.add_argument('--provider', type=Path, help='Optional candidate to install only in the cloned prefix')
    parser.add_argument('--output', type=Path, required=True, help='New directory for the test and result')
    parser.add_argument('--threaded', action='store_true')
    args = parser.parse_args()
    runtime = NativeRuntime(args.profile)
    runtime.check()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).parent
    zig = shutil.which('zig')
    if not zig:
        raise RuntimeError('Zig is required to compile the Windows x64 regression')
    build_env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(output/'zig-cache'))
    # Query Zig itself instead of depending on a Homebrew versioned path.
    includes = subprocess.check_output([zig, 'cc', '-target', 'x86_64-windows-gnu', '-E', '-v', '-x', 'c', '/dev/null'],
                                      env=build_env, stderr=subprocess.STDOUT, text=True)
    windows_headers = next(Path(line.strip()) for line in includes.splitlines()
                           if line.strip().endswith('/any-windows-any'))
    exe = output/'callback.exe'
    command = [zig, 'cc', '-target', 'x86_64-windows-gnu', '-O1', '-nostdlib',
               '-isystem', str(windows_headers), '-Wl,--entry,start']
    if args.threaded:
        command.append('-DTHREADED')
    subprocess.run(command + [str(source/'probe.c'), str(source/'probe.S'), '-lkernel32', '-luser32', '-limm32',
                             '-o', str(exe)], env=build_env, check=True)
    prefix = output/'prefix'
    subprocess.run(['/bin/cp', '-cR', str(runtime.prefix), str(prefix)], check=True)
    provider = prefix/'drive_c/windows/system32/xtajit64.dll'
    if args.provider:
        shutil.copy2(args.provider, provider)
    provider_hash = digest(provider)
    env = runtime.environment(output/'state')
    env.update(WINEPREFIX=str(prefix), WINEDEBUG='-all')
    for key in ('DYLD_INSERT_LIBRARIES', 'UEFN_WINDOW_PROBE'):
        env.pop(key, None)
    for part in ('home', 'docs', 'cache/metal'):
        (output/'state'/part).mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    child = None
    timed_out = False
    try:
        with (output/'wine.log').open('w') as log:
            child = subprocess.Popen([str(runtime.loader), str(exe)], env=env, stdout=log,
                                     stderr=subprocess.STDOUT, start_new_session=True)
            try:
                child.wait(timeout=35)
            except subprocess.TimeoutExpired:
                timed_out = True
                stop_child(child)
    finally:
        if child is not None:
            if child.poll() is None:
                stop_child(child)
            for flag in ('-k', '-w'):
                subprocess.run([str(runtime.runtime/'server/wineserver'), flag], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        shutil.rmtree(prefix)
    markers = [line for line in (output/'wine.log').read_text(errors='replace').splitlines()
               if line.startswith('FEX_CALLBACK_')]
    verdict = ('PASS' if child.returncode == 0 and markers == ['FEX_CALLBACK_PASS'] else
               'FAIL' if child.returncode == 1 and markers == ['FEX_CALLBACK_FAIL'] else 'INVALID')
    if timed_out:
        verdict = 'INVALID'
    result = {'verdict': verdict, 'exit_code': child.returncode, 'timed_out': timed_out,
              'elapsed_seconds': time.monotonic()-started, 'provider_sha256': provider_hash,
              'threaded': args.threaded, 'markers': markers}
    (output/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
    return {'PASS': 0, 'FAIL': 1, 'INVALID': 2}[verdict]


if __name__ == '__main__':
    sys.exit(main())
