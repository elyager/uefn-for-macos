#!/usr/bin/env python3
"""Verify or rebuild the preserved source-equivalent UEFN SM6 VKD3D candidate."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess


ROOT = Path(os.environ.get(
    'UEFN_PROJECT_ROOT', Path(__file__).resolve().parents[2]))
INPUTS = ROOT / '.runtime/build-inputs/uefn-sm6-vkd3d'
MANIFEST_PATH = ROOT / 'native/macos26/manifests/uefn-sm6-vkd3d-manifest.json'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def read_manifest():
    data = json.loads(MANIFEST_PATH.read_text())
    require(data.get('schema_version') == 1, 'Unsupported candidate manifest')
    return data


def verify_hashes(base, expected, label):
    for relative, digest in expected.items():
        path = base / relative
        require(path.is_file(), f'{label} missing: {path}')
        require(sha256(path) == digest, f'{label} hash mismatch: {path}')


def git_output(source, *args):
    return subprocess.run(
        ['git', '-C', str(source), *args], check=True,
        text=True, stdout=subprocess.PIPE).stdout.strip()


def submodule_revisions(source):
    result = {}
    output = git_output(source, 'submodule', 'status', '--recursive')
    for line in output.splitlines():
        fields = line.lstrip(' +-U').split()
        require(len(fields) >= 2, 'Unrecognized git submodule status: ' + line)
        result[fields[1]] = fields[0]
    return result


def verify_source(manifest):
    source = INPUTS / 'source'
    require(source.is_dir(), 'Preserved candidate source missing: ' + str(source))
    expected_source = manifest['source']
    require(git_output(source, 'rev-parse', 'HEAD') == expected_source['commit'],
            'Candidate source commit mismatch')
    require(submodule_revisions(source) == expected_source['submodules'],
            'Candidate recursive submodule revisions mismatch')
    verify_hashes(INPUTS,
                  {item['path']: item['sha256']
                   for item in expected_source['patches']},
                  'Candidate patch')
    verify_hashes(source, expected_source['patched_file_sha256'],
                  'Patched source')
    return source


def verify_toolchain(manifest):
    toolchain = ROOT / manifest['toolchain']['directory']
    binaries = {
        'bin/x86_64-w64-mingw32-clang': manifest['toolchain']['clang_sha256'],
        'bin/ld.lld': manifest['toolchain']['lld_sha256'],
    }
    verify_hashes(toolchain, binaries, 'Toolchain')
    return toolchain


def verify_artifacts(manifest):
    artifacts = INPUTS / 'artifacts/candidate-rhi'
    verify_hashes(artifacts,
                  manifest['artifacts']['preserved_rebuild_sha256'],
                  'Preserved candidate artifact')
    return artifacts


def verify_all(manifest):
    verify_source(manifest)
    verify_toolchain(manifest)
    artifacts = verify_artifacts(manifest)
    print('UEFN SM6 VKD3D source, toolchain, patches, and artifacts verified.')
    for name in sorted(manifest['artifacts']['preserved_rebuild_sha256']):
        print(sha256(artifacts / name) + '  ' + name)


def build(manifest):
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Native Apple Silicon macOS is required; Rosetta is prohibited')
    source = verify_source(manifest)
    toolchain = verify_toolchain(manifest)
    meson = shutil.which('meson')
    ninja = shutil.which('ninja')
    require(meson is not None, 'meson is required')
    require(ninja is not None, 'ninja is required')
    require(subprocess.run([meson, '--version'], check=True, text=True,
                           stdout=subprocess.PIPE).stdout.strip() ==
            manifest['toolchain']['meson_version'], 'Meson version mismatch')
    require(subprocess.run([ninja, '--version'], check=True, text=True,
                           stdout=subprocess.PIPE).stdout.strip() ==
            manifest['toolchain']['ninja_version'], 'Ninja version mismatch')

    build_dir = INPUTS / 'build64'
    install_dir = INPUTS / 'install'
    env = dict(os.environ)
    env['PATH'] = str(toolchain / 'bin') + ':/opt/homebrew/bin:' + env['PATH']
    if not (build_dir / 'meson-private/coredata.dat').is_file():
        command = [
            meson, 'setup', str(build_dir), str(source),
            '--cross-file', str(source / 'build-win64.txt'),
            '--buildtype', 'release', '--prefix', str(install_dir),
            '-Denable_tests=false', '-Denable_extras=false',
            '-Denable_profiling=false', '-Denable_renderdoc=false',
            '-Denable_descriptor_qa=false',
            '-Denable_extended_emulation=false', '-Denable_trace=false',
        ]
        subprocess.run(command, check=True, env=env)
    subprocess.run([ninja, '-C', str(build_dir), '-j', '4'], check=True, env=env)

    built = {
        'd3d12.dll': build_dir / 'libs/d3d12/d3d12.dll',
        'd3d12core.dll': build_dir / 'libs/d3d12core/d3d12core.dll',
        'dxgi.dll': (ROOT / '.runtime/vkmt-macos-26/graphics/'
                    'vkd3d-proton-macos-v1.0/dxgi.dll'),
    }
    for name, path in built.items():
        require(path.is_file(), 'Build output missing: ' + str(path))
        print(sha256(path) + '  ' + name)
    print('Build outputs verified. The preserved artifact snapshot was not overwritten.')


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--verify', action='store_true',
                      help='verify the permanent source and artifact snapshot')
    mode.add_argument('--build', action='store_true',
                      help='run the pinned build without replacing saved artifacts')
    args = parser.parse_args()
    manifest = read_manifest()
    if args.build:
        build(manifest)
    else:
        verify_all(manifest)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
