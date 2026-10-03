#!/usr/bin/env python3
"""Prepare and launch the isolated Madeira VEH candidate with D3D12.

APFS-clones the preserved CEF candidate and retains its CPU providers.
An explicit --madeira-stage selects direct D3D12/Metal without cloning the editor again.
--original-engine prepares a separate control with the pinned stock Engine DLL.
"""
import argparse
import datetime
import json
from pathlib import Path
import plistlib
import shutil
import signal
import subprocess
import sys
import time

from scripts.candidates import run_uefn_sync_config_candidate as runner
from scripts.candidates.patch_uefn_cef_software_paint import (
    EXPECTED_ENGINE_SHA256 as ORIGINAL_ENGINE_SHA256)
from scripts.runtime import native_uefn as native

SOURCE = native.ROOT / 'build/private-candidates/uefn-cef-paint-v3'
RECOVERY = native.ROOT / 'logs/recovery-20261002/candidate-manifest.json'


def inputs(candidate, madeira_stage=None):
    runtime = candidate / 'runtime'
    manifest = candidate / 'manifest.json'
    native.require(manifest.is_file(), 'Build the Madeira Wine candidate first')
    if madeira_stage is not None:
        receipt = runner.madeira.validate_stage(madeira_stage)
        runtime = Path(receipt['runtime']).resolve()
    runner.validate_build_manifest(json.loads(manifest.read_text()), runtime)
    recovery = json.loads(RECOVERY.read_text())
    # Verify only the inputs used here; pack integrity has a separate receipt.
    keys = ('patched_engine', 'window_probe') if madeira_stage else (
        'metal_shader_shim', 'patched_engine', 'window_probe')
    for key in keys:
        item = recovery['artifacts'][key]
        native.require(runner.digest(Path(item['path'])) == item['sha256'],
                       'Recovered candidate input changed: ' + key)
    groups = ('cpu-provider',) if madeira_stage else ('cpu-provider', 'rhi-provider')
    for group in groups:
        for name, item in recovery['artifacts'][group].items():
            native.require(runner.digest(Path(item['path'])) == item['sha256'],
                           'Recovered candidate provider changed: ' + name)
    return runtime, manifest, recovery


def refresh_bundle_loader(candidate, runtime):
    bundle = candidate / 'UEFN Madeira Candidate.app/Contents'
    (bundle / 'MacOS').mkdir(parents=True, exist_ok=True)
    loader = bundle / 'MacOS/wine'
    if loader.is_symlink():
        loader.unlink()
    shutil.copy2(runtime / 'wine', loader)
    (bundle / 'Info.plist').write_bytes(plistlib.dumps({
        'CFBundleExecutable': 'wine', 'CFBundleIdentifier': 'com.elyager.uefn-madeira-candidate',
        'CFBundleName': 'UEFN Madeira Candidate', 'CFBundlePackageType': 'APPL',
        'NSHighResolutionCapable': True,
    }))
    unix = bundle / 'lib/wine/aarch64-unix'
    unix.mkdir(parents=True, exist_ok=True)
    for name in ('ntdll.so', 'win32u.so'):
        target = runtime / 'dlls' / name.split('.')[0] / name
        runner.require_path(target, 'Candidate bundle native module missing')
        link = unix / name
        if link.is_symlink() or link.exists():
            native.require(not link.is_dir(), 'Unexpected directory in bundle native-module slot')
            link.unlink()
        link.symlink_to(target)
    # Preserve the original Mach-O bytes and launch the exact executable.
    signature = bundle / '_CodeSignature'
    if signature.is_dir():
        shutil.rmtree(signature)
    return runner.candidate_loader(runtime, loader)


def prepare(candidate, original_engine=None):
    runtime, manifest, recovery = inputs(candidate)
    prefix = candidate / 'uefn-prefix'
    native.require(not (candidate / 'uefn-prepared.json').exists(),
                   'Candidate editor is already prepared; use --check or --launch')
    paint = json.loads(Path(recovery['cef_receipt']).read_text())
    if original_engine is not None:
        original_engine = original_engine.expanduser().resolve()
        runner.require_path(original_engine, 'Original Engine DLL missing')
        native.require(runner.digest(original_engine) == ORIGINAL_ENGINE_SHA256,
                       'Original Engine DLL hash mismatch')
        native.require(paint.get('original_sha256') == ORIGINAL_ENGINE_SHA256,
                       'Recovered CEF receipt has an unexpected original Engine hash')
    native.require(shutil.disk_usage(candidate).free >= 6 * 1024 ** 3,
                   'Less than 6 GiB free; do not prepare another editor candidate')
    if not prefix.exists():
        subprocess.run(['/bin/cp', '-cR', str(SOURCE / 'prefix'), str(prefix)], check=True)
    native.require((prefix / 'system.reg').is_file(), 'Candidate clone is incomplete')
    prefix_ntdll = prefix / 'drive_c/windows/system32/ntdll.dll'
    # Detach a cloned symlink before staging so no source runtime is overwritten.
    if prefix_ntdll.is_symlink():
        prefix_ntdll.unlink()
    shutil.copy2(runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll', prefix_ntdll)
    native.require(runner.digest(prefix_ntdll) == json.loads(manifest.read_text())['dll_sha256'],
                   'Candidate prefix ntdll staging mismatch')
    engine = prefix / 'drive_c/Program Files/Epic Games/Fortnite' / native.ENGINE_RELATIVE
    native.require(runner.digest(engine) == recovery['artifacts']['patched_engine']['sha256'],
                   'Cloned CEF engine hash mismatch')
    if original_engine is not None:
        native.require(engine.parent.resolve().is_relative_to(prefix.resolve()),
                       'Candidate Engine directory escapes the isolated prefix')
        if engine.is_symlink():
            engine.unlink()
        shutil.copy2(original_engine, engine)
        native.require(runner.digest(engine) == ORIGINAL_ENGINE_SHA256,
                       'Original Engine DLL staging mismatch')
    else:
        paint['engine'] = str(engine)
        paint['cloned_from_receipt'] = recovery['cef_receipt']
        (candidate / 'uefn-cef-receipt.json').write_text(json.dumps(paint, indent=2) + '\n')
    loader = refresh_bundle_loader(candidate, runtime)
    receipt = {'schema_version': 1,
               'scope': ('Madeira VEH candidate; original Engine DLL control' if original_engine is not None
                         else 'Madeira VEH patch only; existing FEX and D3D12 graphics'),
               'source_prefix': str(SOURCE / 'prefix'), 'prefix': str(prefix),
               'runtime': str(runtime), 'manifest': str(manifest), 'loader': str(loader),
               'engine_variant': 'original' if original_engine is not None else 'cef-paint',
               'engine_source': str(original_engine) if original_engine is not None else
                   recovery['artifacts']['patched_engine']['path'],
               'engine_sha256': runner.digest(engine), 'startup_verified': False}
    (candidate / 'uefn-prepared.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


def command(candidate, output, timeout, madeira_stage=None):
    runtime, manifest, recovery = inputs(candidate, madeira_stage)
    receipt = json.loads((candidate / 'uefn-prepared.json').read_text())
    prefix = Path(receipt['prefix'])
    loader = candidate / 'UEFN Madeira Candidate.app/Contents/MacOS/wine'
    native.require(Path(receipt['loader']) == loader, 'Unexpected candidate bundle loader path')
    # --check previews synchronization; --launch refreshes the bundle first.
    if madeira_stage is None:
        loader = runner.candidate_loader(runtime, loader)
    native.require(prefix.resolve() == candidate / 'uefn-prefix' and prefix.resolve() != native.PREFIX.resolve(),
                   'Unexpected candidate editor prefix')
    native.require((prefix / 'system.reg').is_file(), 'Candidate editor prefix incomplete')
    engine = prefix / 'drive_c/Program Files/Epic Games/Fortnite' / native.ENGINE_RELATIVE
    variant = receipt.get('engine_variant', 'cef-paint')
    native.require(variant in ('original', 'cef-paint'), 'Unexpected prepared Engine variant')
    expected_engine = (ORIGINAL_ENGINE_SHA256 if variant == 'original' else
                       recovery['artifacts']['patched_engine']['sha256'])
    native.require(receipt['engine_sha256'] == expected_engine,
                   'Unexpected prepared Engine hash for variant: ' + variant)
    native.require(runner.digest(engine) == expected_engine, 'Candidate Engine changed')
    native.require(runner.digest(prefix / 'drive_c/windows/system32/ntdll.dll') ==
                   json.loads(manifest.read_text())['dll_sha256'], 'Candidate prefix ntdll changed')
    result = [sys.executable, '-m', 'scripts.candidates.run_uefn_sync_config_candidate',
            '--runtime', str(runtime), '--loader', str(loader), '--prefix', str(prefix),
            '--manifest', str(manifest), '--output', str(output), '--timeout', str(timeout),
            '--cpu-provider-dir', str(SOURCE / 'cpu-provider'),
            '--window-probe', recovery['artifacts']['window_probe']['path']]
    if variant == 'cef-paint':
        result += ['--cef-paint-receipt', str(candidate / 'uefn-cef-receipt.json')]
    if madeira_stage is not None:
        result += ['--madeira-stage', str(madeira_stage)]
    else:
        result += ['--rhi-provider-dir', str(SOURCE / 'rhi-provider'),
                   '--metal-shader-shim', recovery['artifacts']['metal_shader_shim']['path']]
    return result


def stop_owned_editor(record, runner_pid, signum=signal.SIGTERM):
    """Signal only a live editor that is still the child of this runner."""
    pid = record.get('pid')
    if not isinstance(pid, int):
        return False
    result = subprocess.run(['/bin/ps', '-p', str(pid), '-o', 'ppid='],
                            capture_output=True, text=True, timeout=10)
    if result.returncode == 0 and result.stdout.strip() == str(runner_pid):
        import os
        os.kill(pid, signum)
        return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--check', action='store_true')
    action.add_argument('--launch', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--original-engine', type=Path,
                        help='pinned stock Engine DLL; only for --prepare of a new control')
    parser.add_argument('--madeira-stage', type=Path,
                        help='validated private Madeira direct D3D12/Metal stage for --check/--launch')
    parser.add_argument('--timeout', type=int, default=1500)
    args = parser.parse_args(argv)
    candidate = args.candidate.expanduser().resolve()
    madeira_stage = (args.madeira_stage.expanduser().resolve()
                     if args.madeira_stage is not None else None)
    native.require(args.timeout > 0, 'Timeout must be positive')
    native.require(not args.prepare or madeira_stage is None,
                   '--madeira-stage applies to --check/--launch of an already prepared editor')
    native.require(args.original_engine is None or args.prepare,
                   '--original-engine applies only to --prepare')
    if args.check:
        cmd = command(candidate, Path('/private/tmp/uefn-madeira-check'), args.timeout, madeira_stage)
        print(json.dumps({'status': 'CHECKED', 'command': cmd,
                          'graphics_provider': 'Madeira direct Metal' if madeira_stage else 'VKD3D-Proton/MoltenVK',
                          'bundle_refresh_on_launch': True,
                          'feature_level': None if madeira_stage else '12_2',
                          'shader_model': None if madeira_stage else '6_6'}, indent=2))
        return 0
    with native.exclusive_native_operation():
        if args.prepare:
            print(json.dumps(prepare(candidate, args.original_engine), indent=2))
            return 0
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        output = (args.output or native.ROOT / ('logs/madeira-uefn/' + stamp)).resolve()
        native.require(not output.exists(), 'Use a new launch output directory')
        cmd = command(candidate, output, args.timeout, madeira_stage)
        runtime, _, recovery = inputs(candidate, madeira_stage)
        cleanup_env = runner.candidate_environment(runtime, candidate / 'uefn-prefix',
            None if madeira_stage else Path(recovery['artifacts']['metal_shader_shim']['path']),
            madeira_stage=madeira_stage, work=output / 'madeira-state')
        native.require(shutil.disk_usage(candidate).free >= 6 * 1024 ** 3,
                       'Less than 6 GiB free; refusing editor launch')
        refresh_bundle_loader(candidate, runtime)
        process = subprocess.Popen(cmd, cwd=native.ROOT)
        stopped_for_disk = False
        disk_stop_started = None
        forced_for_disk = False
        try:
            while process.poll() is None:
                if not stopped_for_disk and shutil.disk_usage(candidate).free < 6 * 1024 ** 3:
                    try:
                        record = json.loads((output / 'run.json').read_text())
                        stopped_for_disk = stop_owned_editor(record, process.pid)
                        if stopped_for_disk:
                            disk_stop_started = time.monotonic()
                            print('Stopped the owned editor: free disk fell below 6 GiB.', flush=True)
                    except (OSError, ValueError):
                        pass
                if (disk_stop_started is not None and not forced_for_disk and
                        time.monotonic() - disk_stop_started >= 15):
                    try:
                        record = json.loads((output / 'run.json').read_text())
                        forced_for_disk = stop_owned_editor(record, process.pid, signal.SIGKILL)
                        native.stop_candidate_wine(runtime, cleanup_env)
                    except (OSError, ValueError):
                        pass
                time.sleep(2)
        finally:
            if process.poll() is None:
                try:
                    stop_owned_editor(json.loads((output / 'run.json').read_text()), process.pid)
                except (OSError, ValueError):
                    pass
            native.stop_candidate_wine(runtime, cleanup_env)
            if process.poll() is None:
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=10)
        if output.is_dir():
            (output / 'disk-result.json').write_text(json.dumps({
                'stopped_for_low_disk': stopped_for_disk,
                'forced_for_low_disk': forced_for_disk,
                'minimum_free_gib': 6, 'free_gib_after_run': shutil.disk_usage(candidate).free / 1024 ** 3,
            }, indent=2) + '\n')
        return process.returncode


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
