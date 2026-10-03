#!/usr/bin/env python3
"""Run bounded native, prefix, FEX, and graphics smoke checks for macOS 26."""
import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from scripts.runtime.macos26_builder import (
    DESTINATION_RUNTIME, NTDLL_HASHES, SHIM_NAME, sha256)
from scripts.runtime.runtime import ROOT, require


D3D12_PROVIDER_FILES = {
    'd3d12.dll': 'ac2b8674798bdbdd21ce1aa48daf1e2657813ecc878b80e2641bf0d2c3f2a43e',
    'd3d12core.dll': '78ab917a20dbc050ba3d0def8c0241e53c90ded0a036462955108e0ef78022a8',
    'dxgi.dll': '16af74bca22dfc108e94c52c21d34fe6863aaebe8a9b635385a7523bf7e5b266',
    'libMoltenVK.dylib': '8249d81ebf2d46f82b16ca166c2e5cca5d76d91d0a412cd6d3db1aaa6e8430bf',
    'MoltenVK_icd.json': '578ff08cd0d8734619357541771a5abc9c3470ca300030219a971a9e9dbbe466',
}


def validate_receipt(runtime):
    receipt_path = runtime / 'metadata/UEFN-MACOS26-COMPAT.json'
    require(receipt_path.is_file(), 'macOS 26 compatibility receipt missing')
    receipt = json.loads(receipt_path.read_text())
    require(receipt.get('schema_version') == 1, 'Unsupported compatibility receipt')
    require(receipt.get('target') == 'macOS 26.6+', 'Compatibility target mismatch')
    patched = receipt.get('patched_files', [])
    require({item.get('path') for item in patched} == set(NTDLL_HASHES),
            'Compatibility receipt patch set mismatch')
    for item in patched:
        target = runtime / item['path']
        shim = target.parent / SHIM_NAME
        require(target.is_file() and shim.is_file(), 'Compatibility files missing: ' + item['path'])
        require(sha256(target) == item['patched_sha256'],
                'Patched runtime hash mismatch: ' + item['path'])
        require(sha256(shim) == item['shim_sha256'],
                'Compatibility library hash mismatch: ' + str(shim.relative_to(runtime)))
    return receipt


def environment(evidence, build):
    home = evidence / 'home'
    home.mkdir(mode=0o700)
    return {
        'PATH': '/usr/bin:/bin:/usr/sbin:/sbin',
        'HOME': str(home),
        'TMPDIR': '/tmp',
        'WINEPREFIX': str(evidence / 'prefix'),
        'WINEBUILDDIR': str(build),
        'WINEDEBUG': '-all',
        'WINEDEBUGGER': 'none',
        'FEX_TSOENABLED': '0',
        'FEX_VECTORTSOENABLED': '0',
        'FEX_MEMCPYSETTSOENABLED': '0',
        'FEX_SILENTLOG': '1',
        'MVK_CONFIG_LOG_LEVEL': '3',
        'MVK_CONFIG_TRACE_VULKAN_CALLS': '0',
        'MTL_CAPTURE_ENABLED': '0',
    }


def run_step(name, command, env, timeout=90):
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True,
                                timeout=timeout)
        return {
            'name': name, 'command': [str(value) for value in command],
            'exit_code': result.returncode, 'stdout': result.stdout,
            'stderr': result.stderr,
        }
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout or ''
        stderr = error.stderr or ''
        if isinstance(stdout, bytes):
            stdout = stdout.decode('utf-8', errors='replace')
        if isinstance(stderr, bytes):
            stderr = stderr.decode('utf-8', errors='replace')
        return {
            'name': name, 'command': [str(value) for value in command],
            'exit_code': 124, 'stdout': stdout,
            'stderr': stderr, 'error': f'timed out after {timeout} seconds',
        }


def prepare_d3d12_probe(runtime, evidence):
    provider = runtime / 'graphics/vkd3d-proton-macos-v1.0'
    probe_source = ROOT / 'native/macos26/probes/d3d12_probe.c'
    zig = shutil.which('zig')
    require(zig is not None, 'Zig is required to build the D3D12 smoke probe')
    require(probe_source.is_file(), 'D3D12 smoke probe source missing')
    probe = evidence / 'd3d12'
    probe.mkdir(mode=0o700)
    for name, expected_hash in D3D12_PROVIDER_FILES.items():
        source = provider / name
        require(source.is_file(), 'D3D12 provider file missing: ' + name)
        require(sha256(source) == expected_hash,
                'D3D12 provider hash mismatch: ' + name)
        shutil.copy2(source, probe / name)
    executable = probe / 'd3d12_probe.exe'
    build_env = os.environ.copy()
    build_env.update({
        'ZIG_GLOBAL_CACHE_DIR': '/private/tmp/zig-global-cache-vkmt',
        'ZIG_LOCAL_CACHE_DIR': '/private/tmp/zig-local-cache-vkmt',
    })
    result = run_step('build-d3d12-probe', [
        zig, 'cc', '-target', 'x86_64-windows-gnu', '-O2', probe_source,
        '-o', executable, '-ld3d12', '-ldxgi', '-lole32', '-luuid',
    ], build_env)
    return probe, executable, result


def graphics_environment(base, build, probe):
    env = base.copy()
    env.update({
        'DYLD_LIBRARY_PATH': ':'.join(str(path) for path in (
            probe,
            build / 'runtime/gstreamer-arm64/lib',
            build / 'dlls/winecoreaudio.drv',
            build / 'dlls/secur32',
            build / 'dlls/ntdll',
            build / 'dlls/win32u',
        )),
        'VK_ICD_FILENAMES': str(probe / 'MoltenVK_icd.json'),
        'VKMT_ALLOW_NON_SINGLE_TEXEL_ALIGNMENT': '1',
        'MVK_PRESENT_MODE': '1',
        'WINEDLLOVERRIDES': 'd3d12,d3d12core,dxgi=n,b',
        'VKD3D_DEBUG': 'info',
        'DXVK_LOG_LEVEL': 'info',
    })
    return env


def smoke(runtime):
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Native Apple Silicon macOS required')
    validate_receipt(runtime)
    build = runtime / 'wine/build-ec'
    wine = build / 'wine'
    wineserver = build / 'server/wineserver'
    require(wine.is_file() and wineserver.is_file(), 'Native Wine host is incomplete')

    logs = ROOT / 'logs'
    logs.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    evidence = logs / f'native-macos26-smoke-{stamp}-{os.getpid()}'
    evidence.mkdir(mode=0o700)
    env = environment(evidence, build)
    probe, probe_executable, probe_build = prepare_d3d12_probe(runtime, evidence)
    commands = [
        ('loader', ['/usr/bin/arch', '-arm64', wine, '--version']),
        ('fresh-prefix', ['/usr/bin/arch', '-arm64', wine, 'wineboot', '--init']),
        ('windows-arm64', ['/usr/bin/arch', '-arm64', wine,
                           build / 'programs/cmd/aarch64-windows/cmd.exe',
                           '/d', '/c', 'echo', 'VKMT_MACOS26_ARM64_OK']),
        ('windows-x86_64-fex', ['/usr/bin/arch', '-arm64', wine,
                               build / 'programs/cmd/x86_64-windows/cmd.exe',
                               '/d', '/c', 'echo', 'VKMT_MACOS26_X64_FEX_OK']),
    ]
    results = [probe_build]
    try:
        for name, command in commands:
            if results[-1]['exit_code'] != 0:
                break
            result = run_step(name, command, env)
            results.append(result)
            if result['exit_code'] != 0:
                break
        if results[-1]['exit_code'] == 0:
            results.append(run_step(
                'd3d12-offscreen-submit', [wine, probe_executable],
                graphics_environment(env, build, probe), timeout=120))
    finally:
        cleanup = run_step('stop-wineserver', [wineserver, '-k'], env, timeout=15)
        wait = run_step('wait-wineserver', [wineserver, '-w'], env, timeout=15)

    combined = ''.join(item.get('stdout', '') + item.get('stderr', '') for item in results)
    checks = {
        'all_commands_exited_zero': len(results) == len(commands) + 2 and
                                    all(item['exit_code'] == 0 for item in results),
        'native_arm64_marker': 'VKMT_MACOS26_ARM64_OK' in combined,
        'x86_64_fex_marker': 'VKMT_MACOS26_X64_FEX_OK' in combined,
        'vulkan_instance_created': 'Created VkInstance' in combined,
        'd3d12_device_created': 'D3D12CreateDevice(FL_11_0): 0x00000000' in combined,
        'd3d12_feature_level_12_2': 'max feature level: 0xc200' in combined,
        'd3d12_offscreen_submit': 'offscreen clear/submit: 0x00000000' in combined,
        'd3d12_probe_ok': 'PROBE OK' in combined,
        'prefix_registry_created': (evidence / 'prefix/system.reg').is_file(),
        # `-k` returns 1 when the bounded commands already let the server exit.
        # `-w` is the authoritative no-server-remains check.
        'wineserver_stopped': wait['exit_code'] == 0,
    }
    report = {
        'schema_version': 1,
        'target': 'macOS 26.6+',
        'host_macos': platform.mac_ver()[0],
        'host_architecture': platform.machine(),
        'runtime': str(runtime),
        'checks': checks,
        'steps': results,
        'cleanup': [cleanup, wait],
        'scope': 'Native loader, fresh prefix, ARM64 Windows, x86-64 FEX, Vulkan, D3D12 feature-level 12.2 device creation, and an offscreen clear/submit/fence wait. UEFN is untested.',
    }
    report_path = evidence / 'smoke-result.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(checks, indent=2))
    print('Evidence: ' + str(report_path))
    require(all(checks.values()), 'macOS 26 smoke verification failed')
    return report_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--macos', required=True, choices=('26',))
    parser.parse_args()
    try:
        smoke(DESTINATION_RUNTIME)
        return 0
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
