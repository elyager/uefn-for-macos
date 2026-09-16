#!/usr/bin/env python3
"""Launch the verified startup candidate in an already prepared prefix.

This is a version-specific diagnostic launcher. It writes the browser startup
setting in the prepared prefix. Startup alone does not prove editor usability.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess

from scripts.runtime import native_uefn as native

ARTIFACTS = native.ROOT / '.runtime/build-inputs/uefn-startup-fixes/artifacts'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inside(base, relative):
    path = (base / relative).resolve()
    native.require(path.is_relative_to(base.resolve()), 'Path escapes candidate directory')
    return path


def configuration(prefix):
    native.host_check()
    manifest = json.loads((ARTIFACTS / 'manifest.json').read_text())
    native.require(manifest['schema_version'] == 1 and manifest['rhi'] == 'd3d12',
                   'Unsupported candidate manifest')
    ntdll = native.build_directory() / 'dlls/ntdll/aarch64-windows/ntdll.dll'
    original_ntdll = '60e50074e6ff32694581aea2c54667c39c92b9aee65ec75daf4c69f86a5c88c7'
    wait_scope_ntdll = 'e860aea37efa13373563c632f483a196f43901b58a5629fdc304f2f85b72b992'
    accepted_ntdll = {manifest['native_ntdll_sha256']}
    # This exact candidate preserves the retry code and PE layout.
    if manifest['native_ntdll_sha256'] == original_ntdll:
        accepted_ntdll.add(wait_scope_ntdll)
    native.require(digest(ntdll) in accepted_ntdll,
                   'Native ntdll differs from the tested retry candidate')
    for item in manifest['files']:
        artifact = inside(ARTIFACTS, item['artifact'])
        native.require(digest(artifact) == item['sha256'],
                       'Candidate artifact changed: ' + str(artifact))
        if 'prefix_path' in item:
            installed = inside(prefix, item['prefix_path'])
            native.require(digest(installed) == item['sha256'],
                           'Prefix is not the tested candidate: ' + str(installed))
    game = prefix / 'drive_c/Program Files/Epic Games/Fortnite'
    native.require((game / native.EDITOR_RELATIVE).is_file(), 'Editor executable missing')
    env = native.base_environment('d3d12', '12_2', '6_6', prefix)
    env['DYLD_INSERT_LIBRARIES'] = ':'.join(str(ARTIFACTS / 'native' / name) for name in
        ('libUEFNMetalDepth.dylib', 'libUEFNExecRetry.dylib'))
    env['VKD3D_CONFIG'] = 'nodxr'
    env['WINEDLLOVERRIDES'] += ';vcruntime140=n,b'
    env['MVK_CONFIG_LOG_LEVEL'] = '3'
    env['WINEDEBUG'] = '-all'
    env['FEX_SILENTLOG'] = '1'
    env.pop('FEX_MULTIBLOCK', None)
    env.pop('FEX_MAXINST', None)
    command = native.editor_command(native.build_directory(), game, disable_cef_gpu=True)
    return game, env, command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--check', action='store_true', help='Validate files without launching')
    args = parser.parse_args()
    prefix = args.prefix.expanduser().resolve()
    game, env, command = configuration(prefix)
    if args.check:
        print(json.dumps({'verified_prefix': str(prefix), 'command': command,
                          'rhi': 'd3d12', 'cef_gpu': False}, indent=2))
        return 0
    processes = subprocess.run(['/bin/ps', '-axo', 'comm'], check=True,
                               capture_output=True, text=True).stdout.splitlines()
    native.require(not any(line.strip().endswith(native.EDITOR_RELATIVE.name)
                           for line in processes),
                   'UEFN is already running; refusing to start a second editor')
    native.stage_cef_gpu_config(prefix)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    logs = native.LOG_ROOT / ('startup-candidate-' + stamp)
    logs.mkdir(parents=True, exist_ok=False)
    with (logs / 'launcher.log').open('w') as output:
        process = subprocess.Popen(command, cwd=game, env=env, stdout=output,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        record = {'pid': process.pid, 'prefix': str(prefix), 'command': command,
                  'rhi': 'd3d12', 'native_retry_scope': 'Pinned Wine mapping at 0x6fffff960000; diagnostic only'}
        (logs / 'run.json').write_text(json.dumps(record, indent=2) + '\n')
        print('UEFN PID ' + str(process.pid) + '; logs: ' + str(logs), flush=True)
        code = process.wait()
    (logs / 'exit-code.txt').write_text(str(code) + '\n')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
