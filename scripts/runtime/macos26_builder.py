#!/usr/bin/env python3
"""Create an isolated macOS 26 VKMT runtime from the audited VKMT-1.0 candidate."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from scripts.runtime.runtime import ROOT, require

SOURCE_RUNTIME = ROOT / '.runtime/vkmt-1.0-candidate'
DESTINATION_RUNTIME = ROOT / '.runtime/vkmt-macos-26'
COMPAT_SOURCE = ROOT / 'native/macos26/shims/pipe2_compat.c'
SHIM_NAME = 'libvkmt-macos26-compat.dylib'
SHIM_REFERENCE = '@loader_path/' + SHIM_NAME
LIBSYSTEM = '/usr/lib/libSystem.B.dylib'
NTDLL_HASHES = {
    'wine/build-ec/dlls/ntdll/ntdll.so':
        '5c673934969d4aa4f921cd4825d39952ae06024614c3f6e9c1bfcb30549c865f',
    'wine/build-ec/dxmt-v0.80/aarch64-unix/ntdll.so':
        '1b8aee85fe86fdf735a522910be293d5a3d63b47500948c8a4b4d0ae76d7b503',
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def command(args, **kwargs):
    print('+ ' + ' '.join(str(value) for value in args), flush=True)
    return subprocess.run([str(value) for value in args], check=True, **kwargs)


def validate_host():
    require(platform.system() == 'Darwin', 'macOS required')
    require(platform.machine() == 'arm64', 'Native ARM64 Python required; Rosetta is prohibited')
    version = tuple(map(int, platform.mac_ver()[0].split('.')[:2]))
    require(version >= (26, 6), 'macOS 26.6+ required')
    for tool in ('clang', 'install_name_tool', 'vtool', 'codesign', 'lipo', 'otool'):
        require(shutil.which(tool), 'Missing build tool: ' + tool)


def validate_candidate(runtime):
    require(runtime.is_dir(), 'Audited VKMT candidate missing: ' + str(runtime))
    actual = {}
    for relative, expected in NTDLL_HASHES.items():
        path = runtime / relative
        require(path.is_file() and not path.is_symlink(), 'Candidate file missing: ' + str(path))
        actual[relative] = sha256(path)
        require(actual[relative] == expected,
                f'Candidate hash mismatch: {relative}; preserve it and re-audit before building')
    return actual


def validate_candidate_manifest(runtime):
    manifest = runtime / 'metadata/SHA256SUMS'
    require(manifest.is_file(), 'Candidate checksum manifest missing')
    checked = 0
    for number, line in enumerate(manifest.read_text().splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split(maxsplit=1)
        require(len(fields) == 2 and len(fields[0]) == 64,
                f'Invalid checksum manifest line {number}')
        expected, relative = fields
        relative = relative.lstrip('*')
        require(relative.startswith('./'), f'Unsafe manifest path on line {number}')
        relative = relative[2:]
        require(relative and '..' not in Path(relative).parts,
                f'Unsafe manifest path on line {number}')
        if relative == '.metalsharp-runtime-install':
            continue
        path = runtime / relative
        require(path.is_file(), 'Candidate manifest file missing: ' + relative)
        require(sha256(path) == expected, 'Candidate checksum mismatch: ' + relative)
        checked += 1
    require(checked > 10000, 'Candidate checksum manifest is unexpectedly small')
    print(f'Candidate manifest verified: {checked} files.')
    return checked


def clone_candidate(source, destination):
    require(source.is_dir(), 'Candidate runtime missing: ' + str(source))
    require(not destination.exists(), 'macOS 26 runtime already exists: ' + str(destination))
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.vkmt-macos26-build-', dir=destination.parent))
    runtime = staging / 'runtime'
    command(['/bin/cp', '-cR', source, runtime])
    return staging, runtime


def build_shim(output):
    require(COMPAT_SOURCE.is_file(), 'Compatibility source missing: ' + str(COMPAT_SOURCE))
    command([
        'clang', '-dynamiclib', '-arch', 'arm64', '-mmacosx-version-min=26.0',
        '-nostdlib', '-Wl,-install_name,' + SHIM_REFERENCE,
        '-Wl,-reexport_library,' + LIBSYSTEM, '-o', output, COMPAT_SOURCE,
    ])
    command(['/usr/bin/codesign', '--force', '--sign', '-', output])
    exported = command(['/usr/bin/nm', '-gU', output], capture_output=True, text=True).stdout
    require(any(line.rstrip().endswith(' _pipe2') for line in exported.splitlines()),
            'Compatibility library does not export pipe2')
    require(any(line.rstrip().endswith(' _sysctlbyname') for line in exported.splitlines()),
            'Compatibility library does not export sysctlbyname')


def patch_ntdll(runtime, relative, shim):
    target = runtime / relative
    local_shim = target.parent / SHIM_NAME
    shutil.copy2(shim, local_shim)
    command(['/usr/bin/codesign', '--force', '--sign', '-', local_shim])
    command(['/usr/bin/install_name_tool', '-change', LIBSYSTEM, SHIM_REFERENCE, target])
    updated = target.with_suffix('.macos26.tmp')
    command(['xcrun', 'vtool', '-set-build-version', 'macos', '26.0', '26.5',
             '-replace', '-output', updated, target])
    updated.replace(target)
    command(['/usr/bin/codesign', '--force', '--sign', '-', target])
    command(['/usr/bin/lipo', str(target), '-verify_arch', 'arm64'],
            capture_output=True, text=True)
    linked = command(['/usr/bin/otool', '-L', target], capture_output=True, text=True).stdout
    require(SHIM_REFERENCE in linked, 'Patched ntdll does not load the compatibility library')
    build = command(['xcrun', 'vtool', '-show-build', target],
                    capture_output=True, text=True).stdout
    require('minos 26.0' in build, 'Patched ntdll minimum OS was not updated')
    command(['/usr/bin/codesign', '--verify', '--strict', target],
            capture_output=True, text=True)
    return {
        'path': relative,
        'source_sha256': NTDLL_HASHES[relative],
        'patched_sha256': sha256(target),
        'shim_sha256': sha256(local_shim),
    }


def write_receipt(runtime, source_files, manifest_count, patched):
    sdk = command(['xcrun', '--show-sdk-version'], capture_output=True, text=True).stdout.strip()
    receipt = {
        'schema_version': 1,
        'created_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'target': 'macOS 26.6+',
        'host_macos': platform.mac_ver()[0],
        'host_architecture': platform.machine(),
        'sdk': sdk,
        'source_runtime': str(SOURCE_RUNTIME.relative_to(ROOT)),
        'source_manifest_files_verified': manifest_count,
        'source_ntdll_sha256': source_files,
        'patch': ('pipe2 compatibility plus 64-byte Windows cache-line '
                  'topology for OpenUSD'),
        'shim_reference': SHIM_REFERENCE,
        'patched_files': patched,
        'scope': 'Native compatibility build; runtime execution is verified separately.',
    }
    (runtime / 'metadata/UEFN-MACOS26-COMPAT.json').write_text(
        json.dumps(receipt, indent=2) + '\n')
    return receipt


def build():
    validate_host()
    source_files = validate_candidate(SOURCE_RUNTIME)
    manifest_count = validate_candidate_manifest(SOURCE_RUNTIME)
    require(not DESTINATION_RUNTIME.exists(),
            'macOS 26 runtime already exists: ' + str(DESTINATION_RUNTIME))
    staging, runtime = clone_candidate(SOURCE_RUNTIME, DESTINATION_RUNTIME)
    print('Staging: ' + str(staging))
    try:
        shim = staging / SHIM_NAME
        build_shim(shim)
        patched = [patch_ntdll(runtime, relative, shim) for relative in NTDLL_HASHES]
        shim.unlink()
        write_receipt(runtime, source_files, manifest_count, patched)
        validate_candidate(SOURCE_RUNTIME)
        runtime.replace(DESTINATION_RUNTIME)
        staging.rmdir()
    except Exception:
        print('Build failed; preserved staging directory: ' + str(staging), file=sys.stderr)
        raise
    print('Created isolated macOS 26 runtime: ' + str(DESTINATION_RUNTIME))


def refresh_shim():
    validate_host()
    receipt_path = DESTINATION_RUNTIME / 'metadata/UEFN-MACOS26-COMPAT.json'
    require(receipt_path.is_file(), 'macOS 26 compatibility receipt missing')
    receipt = json.loads(receipt_path.read_text())
    patched = receipt.get('patched_files', [])
    require(len(patched) == len(NTDLL_HASHES),
            'Compatibility receipt has an unexpected patch set')

    targets = []
    for entry in patched:
        target = DESTINATION_RUNTIME / entry['path']
        shim = target.parent / SHIM_NAME
        require(target.is_file() and sha256(target) == entry['patched_sha256'],
                'Patched ntdll changed since the compatibility build: ' + str(target))
        require(shim.is_file() and sha256(shim) == entry['shim_sha256'],
                'Compatibility shim changed since the compatibility build: ' + str(shim))
        targets.append((entry, shim))

    with tempfile.TemporaryDirectory(prefix='vkmt-macos26-shim-') as directory:
        rebuilt = Path(directory) / SHIM_NAME
        build_shim(rebuilt)
        rebuilt_hash = sha256(rebuilt)
        for entry, shim in targets:
            shutil.copy2(rebuilt, shim)
            command(['/usr/bin/codesign', '--verify', '--strict', shim],
                    capture_output=True, text=True)
            entry['shim_sha256'] = rebuilt_hash

    receipt['updated_at_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    receipt['patch'] = ('pipe2 compatibility plus 64-byte Windows cache-line '
                        'topology for OpenUSD')
    receipt_path.write_text(json.dumps(receipt, indent=2) + '\n')
    print('Refreshed macOS 26 compatibility shim: ' + rebuilt_hash)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-shim', action='store_true',
                        help='rebuild only the verified compatibility shim')
    args = parser.parse_args()
    try:
        if args.refresh_shim:
            refresh_shim()
        else:
            build()
        return 0
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
