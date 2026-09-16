#!/usr/bin/env python3
"""Build and run the native ARM64 VKD3D-Proton Shader Model 6.6 gate probe."""
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / '.runtime/vkmt-macos-26'
PROVIDER = RUNTIME / 'graphics/vkd3d-proton-macos-v1.0'
VULKAN_SOURCE = ROOT / 'native/macos26/probes/sm66_capability_probe.c'
METAL_SOURCE = ROOT / 'native/macos26/probes/metal_sm66_primitives_probe.m'
MOLTENVK_SHA256 = '8249d81ebf2d46f82b16ca166c2e5cca5d76d91d0a412cd6d3db1aaa6e8430bf'
VULKAN_HEADER_CANDIDATES = (
    ROOT / '.runtime/build-inputs/FEX-2607-upstream/External/Vulkan-Headers/include',
    ROOT / '.runtime/build-inputs/FEX-2607-vkmt-reconstructed-baseline/External/Vulkan-Headers/include',
    ROOT / '.runtime/vkmt-macos-26/source/nested-source/MoltenVK-1be06988/External/Vulkan-Headers/include',
    Path('/opt/homebrew/include'),
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def find_vulkan_headers(candidates=VULKAN_HEADER_CANDIDATES):
    for candidate in candidates:
        if (candidate / 'vulkan/vulkan.h').is_file():
            return candidate
    raise RuntimeError('Vulkan headers missing; preserve the runtime and restore its pinned source inputs')


def build_vulkan_command(clang, headers, output):
    return [
        clang, '-arch', 'arm64', '-O2', '-I', str(headers), str(VULKAN_SOURCE),
        '-L', str(PROVIDER), '-lMoltenVK',
        '-Wl,-rpath,' + str(PROVIDER),
        '-framework', 'Metal', '-framework', 'Foundation',
        '-framework', 'QuartzCore', '-framework', 'IOSurface',
        '-o', str(output),
    ]


def build_metal_command(clang, output):
    return [
        clang, '-arch', 'arm64', '-fobjc-arc', str(METAL_SOURCE),
        '-framework', 'Foundation', '-framework', 'Metal', '-o', str(output),
    ]


def run_command(executable):
    return ['/usr/bin/arch', '-arm64', str(executable)]


def validate():
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Native Apple Silicon macOS required; Rosetta is prohibited')
    require(VULKAN_SOURCE.is_file(), 'SM6.6 capability probe source missing')
    require(METAL_SOURCE.is_file(), 'Metal SM6.6 primitives probe source missing')
    moltenvk = PROVIDER / 'libMoltenVK.dylib'
    require(moltenvk.is_file(), 'Pinned MoltenVK provider missing')
    require(sha256(moltenvk) == MOLTENVK_SHA256,
            'MoltenVK provider hash mismatch; preserve it and re-audit before probing')
    clang = shutil.which('clang')
    require(clang is not None, 'clang is required to build the native probe')
    return clang, find_vulkan_headers()


def main():
    try:
        clang, headers = validate()
        with tempfile.TemporaryDirectory(prefix='uefn-sm66-probe-') as directory:
            directory = Path(directory)
            vulkan_probe = directory / 'sm66-capability-probe'
            metal_probe = directory / 'metal-sm66-primitives-probe'
            subprocess.run(build_vulkan_command(clang, headers, vulkan_probe), check=True)
            subprocess.run(build_metal_command(clang, metal_probe), check=True)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(('WINE', 'CX_', 'DYLD_'))}
            env['MVK_CONFIG_LOG_LEVEL'] = '0'
            print('Metal primitive behavior:', flush=True)
            metal_result = subprocess.run(run_command(metal_probe), env=env)
            if metal_result.returncode != 0:
                return metal_result.returncode
            print('VKD3D-Proton SM6.6 capability gate:', flush=True)
            vulkan_result = subprocess.run(run_command(vulkan_probe), env=env)
            return vulkan_result.returncode
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
