#!/usr/bin/env python3
"""Inspect the two native runtime targets; optionally probe only Wine's loader."""
import argparse
import datetime
import json
import platform
from pathlib import Path
import subprocess
import sys
import tempfile

from scripts.runtime.runtime import ROOT, require, safe_path


def version_tuple(value):
    return tuple((list(map(int, value.split('.'))) + [0, 0])[:3])


def selected_version(target):
    data = json.loads((ROOT / 'config/native-runtime-versions.json').read_text())
    require(data['schema_version'] == 1, 'Unsupported native versions configuration')
    config = data['versions'][target]
    runtime = safe_path(ROOT, config['runtime'])
    prefix = safe_path(ROOT, config['prefix'])
    require(runtime.is_relative_to(ROOT / '.runtime') and
            prefix.is_relative_to(ROOT / '.runtime'), 'Native paths must stay inside .runtime')
    return config, runtime, prefix


def check_host(minimum):
    require(platform.system() == 'Darwin', 'macOS required')
    require(platform.machine() == 'arm64', 'Native ARM64 Python required; Rosetta is prohibited')
    current = platform.mac_ver()[0]
    require(version_tuple(current) >= version_tuple(minimum),
            f'This candidate requires macOS {minimum}+; this Mac runs {current}.')


def check_binaries(runtime):
    binaries = [runtime / 'wine/build-ec' / name for name in
                ('wine', 'server/wineserver', 'dlls/ntdll/ntdll.so')]
    for binary in binaries:
        require(binary.is_file(), 'Native build missing: ' + str(binary))
        require(binary.resolve().is_relative_to(runtime.resolve()),
                'Binary resolves outside its runtime: ' + str(binary))
        subprocess.run(['/usr/bin/lipo', str(binary), '-verify_arch', 'arm64'], check=True,
                       capture_output=True, text=True)
    return binaries[0]


def probe_loader(target, wine):
    # A new private HOME and prefix for every probe; never reuse an editor bottle.
    logs = safe_path(ROOT, 'logs')
    logs.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    evidence = Path(tempfile.mkdtemp(prefix=f'native-macos-{target}-{stamp}-', dir=logs))
    home = evidence / 'home'
    home.mkdir(mode=0o700)
    command = ['/usr/bin/arch', '-arm64', str(wine), '--version']
    env = {
        'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(home),
        'TMPDIR': '/tmp', 'WINEPREFIX': str(evidence / 'probe-prefix'),
        'WINEDEBUG': '-all', 'WINEDEBUGGER': 'none',
        'FEX_TSOENABLED': '0', 'FEX_VECTORTSOENABLED': '0',
        'FEX_MEMCPYSETTSOENABLED': '0',
    }
    report = {
        'target': target, 'macos': platform.mac_ver()[0], 'command': command,
        'host_architecture': platform.machine(),
        'scope': 'Native loader only. Windows/FEX, graphics and UEFN remain untested.',
    }
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=15)
        report.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
    except subprocess.TimeoutExpired:
        report.update(exit_code=124, error='Native loader timed out after 15 seconds.')
    output = evidence / 'startup-result.json'
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    print('Evidence: ' + str(output))
    return 0 if report['exit_code'] == 0 else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--macos', required=True, choices=('26', '27'))
    parser.add_argument('--probe', action='store_true', help='Run isolated ARM64 wine --version')
    args = parser.parse_args()
    try:
        config, runtime, prefix = selected_version(args.macos)
        print(f"macOS {args.macos}: {config['status']}")
        print(config['note'])
        print(f'Runtime: {runtime}\nReserved editor prefix: {prefix}')
        check_host(config['minimum_macos'])
        wine = check_binaries(runtime)
        if args.probe:
            return probe_loader(args.macos, wine)
        print('Host and core ARM64 file checks passed. Runtime execution remains unverified.')
        return 0
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
