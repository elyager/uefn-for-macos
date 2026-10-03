#!/usr/bin/env python3
"""Build/run a bounded visible D3D12 probe in the translation suite's isolated prefix.

API/readback success does not establish visible presentation. Keep a separate
native screenshot while the named magenta/green/cyan window is alive.
"""
import argparse
import datetime
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import time

from scripts.translation import translation_suite as suite


SOURCE = suite.ROOT / 'native/macos26/probes/uefn-visible-present-test.cpp'
PASS_MARKER = 'PASS d3d12-visible-present-api-readback'


def bundle_loader(config, output):
    contents = output / 'D3D12 Presentation Probe.app/Contents'
    (contents / 'MacOS').mkdir(parents=True)
    source = Path(config['runtime']) / 'wine'
    loader = contents / 'MacOS/wine'
    shutil.copy2(source, loader)
    suite.require(suite.digest(source) == suite.digest(loader), 'Copied Wine loader hash mismatch')
    (contents / 'Info.plist').write_bytes(plistlib.dumps({
        'CFBundleExecutable': 'wine', 'CFBundleIdentifier': 'com.elyager.uefn-visible-presentation',
        'CFBundleName': 'D3D12 Presentation Probe', 'CFBundlePackageType': 'APPL',
        'NSHighResolutionCapable': True,
    }))
    unix = contents / 'lib/wine/aarch64-unix'
    unix.mkdir(parents=True)
    for name in ('ntdll.so', 'win32u.so'):
        (unix / name).symlink_to(Path(config['runtime']) / 'dlls' / name.split('.')[0] / name)
    return loader


def build(config, output):
    compiler = Path(config['toolchain']) / 'bin/x86_64-w64-mingw32-clang++'
    suite.require(compiler.is_file(), 'Missing Windows x64 C++ compiler: ' + str(compiler))
    executable = output / 'uefn-visible-present-test.exe'
    command = [str(compiler), '-O2', '-Wall', '-Wextra', '-Werror', '-static',
               str(SOURCE), '-o', str(executable), '-ld3d12', '-ldxgi', '-lole32', '-luuid']
    result = suite.run_command(command,
        {'PATH': str(compiler.parent) + ':/usr/bin:/bin', 'TMPDIR': '/private/tmp'},
        output, output / 'build.log', 60)
    result['source_sha256'] = suite.digest(SOURCE)
    result['compiler_wrapper_sha256'] = suite.digest(compiler)
    suite.require(result['exit_code'] == 0 and not result['timed_out'],
                  'Probe build failed; see ' + result['log'])
    result['executable_sha256'] = suite.digest(executable)
    return result, executable


def classify(result, text):
    if result['timed_out']:
        return 'TIMEOUT'
    return ('PASS' if result['exit_code'] == 0 and PASS_MARKER in text.splitlines()
            else 'FAIL')


def run_probe(command, env, output, duration):
    started = time.monotonic()
    with (output / 'probe.log').open('w') as log:
        process = subprocess.Popen(command, cwd=output, env=env, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        record = {'pid': process.pid, 'command': command, 'prefix': env['WINEPREFIX'],
                  'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'duration_seconds': duration, 'log': str(output / 'probe.log')}
        suite.save(output / 'run.json', record)
        print('Owned D3D12 probe PID ' + str(process.pid) + '; logs: ' + str(output), flush=True)
        timed_out = False
        try:
            code = process.wait(timeout=duration + 30)
        except subprocess.TimeoutExpired:
            timed_out = True
            code = 124
        finally:
            suite.stop_process(process)
    record.update({'exit_code': code, 'timed_out': timed_out,
                   'elapsed_seconds': round(time.monotonic() - started, 3)})
    suite.save(output / 'run.json', record)
    return record


def run_madeira(stage, executable, output, duration, format_name, report, single_color=False):
    from scripts.candidates import run_madeira_graphics as madeira
    receipt = madeira.validate_stage(stage)
    config = {'runtime': receipt['runtime']}
    env = madeira.environment(receipt['runtime'], receipt['prefix'], stage)
    env['DYLD_PRINT_LIBRARIES'] = '1'
    loader = bundle_loader(config, output)
    report.update({'workspace': str(stage), 'graphics_path': receipt['graphics_path'],
                   'provider_manifest_sha256': receipt['provider_manifest_sha256'],
                   'runtime_ntdll_sha256': receipt['ntdll_sha256']})
    with suite.locked(stage):
        try:
            # The verified loader is native ARM64. Avoid macOS's SIP-protected
            # arch trampoline, which strips DYLD_* needed by private modules.
            command = [str(loader), str(executable), format_name, str(duration)]
            if single_color:
                command.append('single')
            report['run'] = run_probe(command, env, output, duration)
            report['status'] = classify(report['run'], (output / 'probe.log').read_text(errors='replace'))
        finally:
            report['cleanup'] = suite.cleanup(config, env, output)
            if not suite.cleanup_succeeded(report['cleanup']):
                report['status'] = 'FAIL'
                report['cleanup_error'] = 'Isolated Madeira wineserver did not confirm exit'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=suite.ROOT / 'config/translation-suite.json')
    parser.add_argument('--output', type=Path, required=True, help='new diagnostic output directory')
    parser.add_argument('--format', choices=('rgba8', 'uefn'), default='rgba8')
    parser.add_argument('--duration', type=int, default=30, help='visible run length, 1..300 seconds')
    parser.add_argument('--build-only', action='store_true', help='compile only; no Wine or visible UI')
    parser.add_argument('--single-color', action='store_true',
                        help='separate whole-target clear diagnostic; default retains three-band rectangle checks')
    parser.add_argument('--madeira-stage', type=Path,
                        help='validated private direct-Metal stage; retains the same D3D12 probe')
    args = parser.parse_args(argv)
    suite.require(1 <= args.duration <= 300, '--duration must be between 1 and 300 seconds')
    suite.require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
                  'Native ARM64 macOS host required')
    output = args.output.expanduser().resolve()
    suite.require(not output.exists(), 'Use a new output directory')
    config = suite.load_config(args.config.expanduser().resolve())
    output.mkdir(parents=True, mode=0o700)
    report = {'schema_version': 1, 'format': args.format, 'rhi': 'd3d12',
              'pattern': 'single-magenta' if args.single_color else 'three-bands',
              'status': 'FAIL', 'visible_pixels': 'UNVERIFIED',
              'verification_limit': 'Native screen capture is required; API/readback is not a visible-presentation claim.'}
    try:
        report['build'], executable = build(config, output)
        if args.build_only:
            report['status'] = 'BUILT'
            return 0
        if args.madeira_stage is not None:
            run_madeira(args.madeira_stage.expanduser().resolve(), executable, output,
                        args.duration, args.format, report, args.single_color)
            return 0 if report['status'] == 'PASS' else 1
        inputs = suite.inspect_inputs(config)
        loader = bundle_loader(config, output)
        workspace = suite.WORK / suite.candidate_key(config, inputs)
        report.update({'workspace': str(workspace), 'inputs': inputs})
        env = suite.environment(config, workspace)
        with suite.locked(workspace):
            # Restore the suite's transient DXMT overlay before using its D3D12 prefix.
            report['provider_swap_recovered'] = suite.restore_provider_swap(workspace)
            try:
                report['preparation'] = suite.prepare(config, inputs, workspace, env, output, 60)
                command = ['/usr/bin/arch', '-arm64', str(loader),
                           str(executable), args.format, str(args.duration)]
                if args.single_color:
                    command.append('single')
                report['run'] = run_probe(command, env, output, args.duration)
                report['status'] = classify(report['run'], (output / 'probe.log').read_text(errors='replace'))
            finally:
                report['cleanup'] = suite.cleanup(config, env, output)
                if not suite.cleanup_succeeded(report['cleanup']):
                    report['status'] = 'FAIL'
                    report['cleanup_error'] = 'Isolated probe wineserver did not confirm exit'
        return 0 if report['status'] == 'PASS' else 1
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        report['error'] = str(error)
        print('FAIL ' + str(error), file=sys.stderr)
        return 1
    finally:
        suite.save(output / 'report.json', report)
        print(report['status'] + '; visible pixels ' + report['visible_pixels'] + '; ' + str(output), flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
