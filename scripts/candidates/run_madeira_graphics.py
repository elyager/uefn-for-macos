#!/usr/bin/env python3
"""Stage and exercise Madeira's direct D3D12/Metal runtime in private Wine.

Uses an APFS clone of the verified ARM64 Wine/VEH runtime and a prepared
synthetic Windows prefix. Does not launch UEFN or change the active profile.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess

from scripts.candidates.madeira_wine import ROOT, TOOLCHAIN, clone, digest, require
from scripts.translation import translation_suite as suite

PROVIDER = ROOT / '.runtime/build-inputs/madeira-candidate/provider'
WINE = ROOT / '.runtime/build-inputs/madeira-wine-20261003/runtime'
PE_NAMES = ('d3d12.dll', 'madeira_d3d12.dll', 'dxgi.dll', 'winemetal.dll')
PROBES = ('d3d12-m2-x64.exe', 'd3d12-vfetch-x64.exe')


def validate_stage(stage_dir):
    """Read and verify a staged direct-Metal profile without changing it."""
    stage_dir = Path(stage_dir).expanduser().resolve()
    receipt = json.loads((stage_dir / 'stage.json').read_text())
    require(receipt.get('schema_version') == 1, 'Unexpected Madeira stage schema')
    require(receipt.get('graphics_path') == 'D3D12 -> Madeira -> Metal', 'Unexpected stage graphics path')
    runtime = (stage_dir / 'runtime').resolve()
    prefix = (stage_dir / 'prefix').resolve()
    require(runtime.is_relative_to(stage_dir) and prefix.is_relative_to(stage_dir),
            'Stage runtime or prefix resolves outside its directory')
    require(Path(receipt['runtime']).resolve() == runtime, 'Stage runtime is outside its directory')
    require(Path(receipt['prefix']).resolve() == prefix,
            'Stage synthetic prefix is outside its directory')
    require(digest(PROVIDER / 'manifest.json') == receipt['provider_manifest_sha256'],
            'Provider manifest changed after graphics staging')
    provider_manifest = json.loads((PROVIDER / 'manifest.json').read_text())
    require(receipt.get('provider_manifest') == provider_manifest,
            'Stage provider manifest does not match its source')
    required = {'prefix/drive_c/windows/system32/' + name for name in PE_NAMES}
    required.update('runtime/dlls/' + Path(name).stem + '/aarch64-windows/' + name
                    for name in PE_NAMES)
    required.update(('runtime/dlls/winemetal/winemetal.so',
                     'runtime/dlls/winemetal/libmetalirconverter.dylib',
                     'runtime/dlls/winemetal/libunwind.1.dylib'))
    require(required <= set(receipt['staged']), 'Stage inventory is missing direct-Metal providers')
    for name in PE_NAMES:
        sha = provider_manifest['files']['aarch64-windows/' + name]
        for relative in ('prefix/drive_c/windows/system32/' + name,
                         'runtime/dlls/' + Path(name).stem + '/aarch64-windows/' + name):
            require(receipt['staged'][relative] == sha,
                    'Stage PE provenance mismatch: ' + relative)
    for relative, sha in provider_manifest['files'].items():
        if relative.startswith('aarch64-unix/'):
            staged = 'runtime/dlls/winemetal/' + Path(relative).name
            require(receipt['staged'].get(staged) == sha,
                    'Stage native provenance mismatch: ' + staged)
    for relative, sha in receipt['staged'].items():
        path = stage_dir / relative
        require(path.resolve().is_relative_to(stage_dir), 'Staged file is outside its directory')
        require(path.is_file() and digest(path) == sha, 'Changed Madeira stage file: ' + relative)
    ntdll = runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll'
    require(ntdll.resolve().is_relative_to(stage_dir), 'Stage ntdll resolves outside its directory')
    require(digest(ntdll) == receipt['ntdll_sha256'],
            'Changed staged ARM64X ntdll')
    if receipt.get('modern_wine_surface'):
        manifest_path = Path(receipt['modern_wine_surface_manifest'])
        require(digest(manifest_path) == receipt['modern_wine_surface_manifest_sha256'],
                'Native Wine surface build manifest changed')
        surface = json.loads(manifest_path.read_text())
        require(surface == receipt['modern_wine_surface'], 'Native Wine surface provenance mismatch')
        unix_ntdll = runtime / 'dlls/ntdll/ntdll.so'
        require(unix_ntdll.resolve().is_relative_to(stage_dir) and
                digest(unix_ntdll) == surface['reused_ntdll_sha256'],
                'Native Wine surface Unix ntdll mismatch')
        for relative, module in surface['native_modules'].items():
            staged = 'runtime/' + relative
            require(receipt['staged'].get(staged) == module['sha256'],
                    'Native Wine surface module provenance mismatch: ' + relative)
    return receipt


def replace(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink():
        target.unlink()
    shutil.copy2(source, target)
    require(digest(source) == digest(target), 'Staging hash mismatch: ' + str(target))


def environment(runtime, prefix, work):
    """Native direct-Metal profile reusable for probes and isolated UEFN."""
    runtime, prefix, work = (Path(path).resolve() for path in (runtime, prefix, work))
    baseline = suite.load_config(ROOT / 'config/translation-suite.json')
    tuning = {key: value for key, value in baseline.get('environment', {}).items()
              if key.startswith(('FEX_', 'VKMT_'))}
    return {
        'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(work / 'home'),
        'TMPDIR': '/private/tmp', 'WINEPREFIX': str(prefix),
        'WINEBUILDDIR': str(runtime), 'WINESERVER': str(runtime / 'server/wineserver'),
        'WINEDEBUG': '+loaddll', 'WINEDEBUGGER': 'none', 'FEX_SILENTLOG': '1',
        'WINEDLLOVERRIDES': 'd3d12,dxgi,winemetal=n,b;madeira_d3d12=n;d3d12core=',
        'DYLD_LIBRARY_PATH': ':'.join(str(runtime / path) for path in (
            'dlls/winemetal', 'dlls/winemac.drv', 'dlls/ntdll', 'dlls/win32u',
            'dlls/winecoreaudio.drv', 'dlls/secur32', 'runtime/gstreamer-arm64/lib')),
        'MADEIRA_MSC_DYLIB': str(runtime / 'dlls/winemetal/libmetalirconverter.dylib'),
        'MADEIRA_DOCS_DIR': str(work / 'docs'), 'MADEIRA_FRAME_STATS': '0',
        'MTL_SHADER_CACHE_DIR': str(work / 'cache/metal'),
        **tuning,
    }


def classify(name, result, output):
    if result['timed_out']:
        return 'TIMEOUT'
    if result['exit_code'] != 0:
        return 'FAIL'
    pattern = (r'^\s*(\d+) checks, 0 failures\s*$' if name.startswith('d3d12-m2')
               else r'^vfetch: (\d+) checks, 0 failed\s*$')
    return 'PASS' if re.search(pattern, output, re.M) else 'FAIL'


def stage(output, prepared, wine_surface=None):
    require(not output.exists(), 'Use a new private guest output directory')
    manifest = json.loads((PROVIDER / 'manifest.json').read_text())
    require(manifest.get('graphics_path') == 'D3D12 -> Madeira -> Metal', 'Unexpected graphics provider')
    for relative, sha in manifest['files'].items():
        require(digest(PROVIDER / relative) == sha, 'Changed Madeira provider input: ' + relative)
    for name in PE_NAMES:
        pe = PROVIDER / 'aarch64-windows' / name
        code = subprocess.check_output([str(TOOLCHAIN / 'bin/llvm-objdump'), '-d',
                                        '--no-show-raw-insn', str(pe)], text=True)
        require(not re.search(r'\[x18[,\]]', code), 'Unconverted VKMT TEB operand: ' + name)
    for source in (PROVIDER / 'aarch64-unix').iterdir():
        if source.is_file():
            subprocess.run(['/usr/bin/lipo', source, '-verify_arch', 'arm64'], check=True)
    wine_manifest = json.loads((WINE.parent / 'manifest.json').read_text())
    subprocess.run(['/usr/bin/lipo', WINE / 'wine', '-verify_arch', 'arm64'], check=True)
    require(digest(WINE / 'dlls/ntdll/aarch64-windows/ntdll.dll') == wine_manifest['dll_sha256'],
            'Changed isolated Wine/VEH input')
    require((prepared / 'prepared.json').is_file(), 'Prepared synthetic prefix receipt missing')
    receipt = json.loads((prepared / 'prepared.json').read_text())
    for relative, sha in receipt['staged'].items():
        require(digest(prepared / relative) == sha, 'Changed prepared test input: ' + relative)
    output.mkdir(parents=True, mode=0o700)
    runtime = output / 'runtime'
    clone(WINE, runtime)
    clone(prepared / 'prefix', output / 'prefix')
    replace(runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll',
            output / 'prefix/drive_c/windows/system32/ntdll.dll')
    for name in ('home', 'docs', 'cache/metal', 'isolated-executables', 'logs'):
        (output / name).mkdir(parents=True)
    for name in PE_NAMES:
        source = PROVIDER / 'aarch64-windows' / name
        replace(source, output / 'prefix/drive_c/windows/system32' / name)
        replace(source, runtime / 'dlls' / Path(name).stem / 'aarch64-windows' / name)
    for source in (PROVIDER / 'aarch64-unix').iterdir():
        if source.is_file():
            replace(source, runtime / 'dlls/winemetal' / source.name)
    surface = None
    if wine_surface:
        wine_surface = Path(wine_surface).expanduser().resolve()
        surface = json.loads(wine_surface.read_text())
        require(surface['wine_version'] == '11.12', 'Unexpected native Wine surface version')
        require(digest(runtime / 'dlls/ntdll/ntdll.so') == surface['reused_ntdll_sha256'],
                'Native Wine surface Unix ntdll mismatch')
        require(set(surface['native_modules']) == {'dlls/winemac.drv/winemac.so', 'dlls/win32u/win32u.so'},
                'Unexpected native Wine surface module set')
        for relative, module in surface['native_modules'].items():
            require(digest(Path(module['path'])) == module['sha256'], 'Changed native Wine surface module')
            require(digest(runtime / relative) == module['baseline_sha256'],
                    'Native Wine surface module baseline mismatch')
            replace(Path(module['path']), runtime / relative)
    # Keep the old provider for diagnosis, but remove it from the Windows
    # system directory and explicitly disable its Wine load order.
    agility = output / 'prefix/drive_c/windows/system32/d3d12core.dll'
    if agility.exists() or agility.is_symlink():
        agility.rename(output / 'd3d12core-baseline-disabled.dll')
    for name in PROBES:
        replace(PROVIDER / name, output / 'isolated-executables' / name)
    staged = {str(path.relative_to(output)): digest(path) for path in (
        [output / 'prefix/drive_c/windows/system32' / name for name in PE_NAMES] +
        [runtime / 'dlls' / Path(name).stem / 'aarch64-windows' / name for name in PE_NAMES] +
        [runtime / 'dlls/winemetal' / name.name for name in (PROVIDER / 'aarch64-unix').iterdir() if name.is_file()])}
    if surface:
        staged.update({'runtime/' + relative: digest(runtime / relative)
                       for relative in surface['native_modules']})
    env = environment(runtime, output / 'prefix', output)
    result = dict(schema_version=1, graphics_path=manifest['graphics_path'],
                  provider_manifest_sha256=digest(PROVIDER / 'manifest.json'),
                  provider_manifest=manifest, cloned_synthetic_prefix=str(prepared),
                  runtime=str(runtime), prefix=str(output / 'prefix'), environment=env,
                  staged=staged, ntdll_sha256=digest(runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll'))
    if surface:
        result.update(modern_wine_surface=surface, modern_wine_surface_manifest=str(wine_surface),
                      modern_wine_surface_manifest_sha256=digest(wine_surface))
    suite.save(output / 'stage.json', result)
    validate_stage(output)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prepared-workspace', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=60)
    parser.add_argument('--stage-only', action='store_true')
    parser.add_argument('--wine-surface', type=Path,
                        help='Verified isolated native Wine client-surface build manifest')
    args = parser.parse_args(argv)
    require(args.timeout > 0, 'Timeout must be positive')
    output = args.output.expanduser().resolve()
    prepared = args.prepared_workspace.expanduser().resolve()
    receipt = stage(output, prepared, args.wine_surface)
    if args.stage_only:
        print(json.dumps(receipt, indent=2))
        return 0
    env = receipt['environment']
    env = dict(env, DYLD_PRINT_LIBRARIES='1')
    config = {'runtime': receipt['runtime']}
    records = []
    with suite.locked(output):
        try:
            for name in PROBES:
                command = [Path(receipt['runtime']) / 'wine',
                           output / 'isolated-executables' / name]
                record = suite.run_command(command, env, output / 'isolated-executables',
                                           output / 'logs' / (name + '.log'), args.timeout)
                text = Path(record['log']).read_text(errors='replace')
                record.update(name=name, status=classify(name, record, text),
                              checks=[line.strip() for line in text.splitlines()
                                      if re.search(r'(checks,|implementation:|FAIL\s|\!\! pipeline)', line)],
                              native_modules=[line.strip() for line in text.splitlines()
                                              if 'dyld[' in line and re.search(r'(winemetal\.so|winemac\.so|win32u\.so|ntdll\.so|libmetalirconverter|libunwind)', line)])
                records.append(record)
                suite.save(output / 'result.json', dict(stage=receipt, tests=records, status='RUNNING'))
                print(json.dumps(record), flush=True)
                if record['timed_out']:
                    suite.cleanup(config, env, output / 'logs', '-' + name)
        finally:
            cleanup = suite.cleanup(config, env, output / 'logs')
    require(suite.cleanup_succeeded(cleanup), 'Private graphics-prefix cleanup failed')
    result = dict(stage=receipt, tests=records, cleanup=cleanup,
                  status='PASS' if all(item['status'] == 'PASS' for item in records) else 'FAIL',
                  limitation='Offscreen guest correctness only; visible presentation and UEFN remain separate tests.')
    suite.save(output / 'result.json', result)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
