#!/usr/bin/env python3
"""Launch UEFN with a source-built Wine sync-config candidate.

The candidate runtime and prefix must be isolated copies.  This runner keeps
the D3D12 path, does not load the experimental execution-retry shim, and never
changes the installed runtime or its startup preference.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from scripts.runtime import native_uefn as native
from scripts.candidates import run_madeira_graphics as madeira


ARTIFACTS = native.ROOT / '.runtime/build-inputs/uefn-startup-fixes/artifacts'
METAL_DEPTH = ARTIFACTS / 'native/libUEFNMetalDepth.dylib'
METAL_DEPTH_SHA256 = '3ed6114cb84e47a0853046be6d6899e9aa3e8bd29b609cc5b73162ec348d0c50'
EDITOR_RELATIVE = native.EDITOR_RELATIVE


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require_path(path, message):
    native.require(path.is_file(), message + ': ' + str(path))
    return path


def candidate_loader(runtime, requested):
    original = runtime / 'wine'
    if requested is None:
        return original
    loader = requested.expanduser().resolve()
    require_path(loader, 'Candidate bundle loader missing')
    native.require(digest(loader) == digest(original),
                   'Bundle loader must be byte-identical to the selected Wine loader')
    return loader


def validate_build_manifest(manifest, runtime):
    native.require(manifest.get('schema_version') == 1,
                   'Unexpected candidate build manifest schema')
    pe_ntdll = runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll'
    unix_ntdll = runtime / 'dlls/ntdll/ntdll.so'
    if manifest.get('scope') == 'Windows ARM64X ntdll only; Unix runtime reused':
        expected_pe = manifest.get('dll_sha256')
        if manifest.get('unix_ntdll_sha256') is not None:
            native.require(digest(unix_ntdll) == manifest['unix_ntdll_sha256'],
                           'Runtime native ntdll does not match the reused Unix manifest')
        kind = 'pe-only'
    else:
        replacement = manifest.get('native_replacement', {})
        native.require(
            replacement.get('status') == 'SOURCE_FUNCTION_REPLACEMENT' and
            replacement.get('function') == '_signal_set_full_context' and
            replacement.get('baseline_function_reproduced_exactly') is True and
            replacement.get('unwind_prologue_and_epilogue_unchanged') is True,
            'Unexpected candidate build manifest')
        expected_pe = manifest.get('candidate_pe', {}).get('sha256')
        native.require(digest(unix_ntdll) == manifest.get('native_dll_sha256'),
                       'Runtime native ntdll does not match the replacement manifest')
        kind = 'pe-plus-native-function-replacement'
    native.require(digest(pe_ntdll) == expected_pe,
                   'Runtime ntdll does not match the source-build manifest')
    return kind


def process_lines():
    result = subprocess.run(['/bin/ps', '-axo', 'pid=,ppid=,command='],
                            check=True, capture_output=True, text=True)
    return result.stdout.splitlines()


def editor_already_running():
    needle = EDITOR_RELATIVE.name
    own = str(os.getpid())
    return [line.strip() for line in process_lines()
            if needle in line and not line.lstrip().startswith(own + ' ')]


def validate_madeira_stage(stage_dir, runtime):
    receipt = madeira.validate_stage(stage_dir)
    native.require(Path(receipt['runtime']).resolve() == runtime.resolve(),
                   'Madeira stage does not match the selected runtime')
    return receipt


def stage_madeira_providers(stage_dir, runtime, prefix):
    receipt = validate_madeira_stage(stage_dir, runtime)
    system32 = prefix / 'drive_c/windows/system32'
    native.require(system32.resolve().is_relative_to(prefix.resolve()),
                   'Candidate system32 directory escapes the isolated prefix')
    for name in madeira.PE_NAMES:
        madeira.replace(Path(receipt['prefix']) / 'drive_c/windows/system32' / name,
                        system32 / name)
    return receipt


def candidate_environment(runtime, prefix, metal_shim, window_probe=None,
                          window_focus_fix=False, madeira_stage=None, work=None):
    if madeira_stage is not None:
        native.require(metal_shim is None, 'Madeira direct Metal cannot load the Vulkan Metal shim')
        env = madeira.environment(runtime, prefix, work or madeira_stage)
        inserted = []
    else:
        env = native.base_environment('d3d12', '12_2', '6_6', prefix)
        installed_build = str(native.build_directory())
        env['WINEBUILDDIR'] = str(runtime)
        env['DYLD_LIBRARY_PATH'] = env['DYLD_LIBRARY_PATH'].replace(
            installed_build, str(runtime))
        inserted = [str(metal_shim)]
        env['VKD3D_CONFIG'] = 'nodxr'
        env['MVK_CONFIG_LOG_LEVEL'] = '3'
        env['WINEDEBUG'] = '-all'
    if window_probe is not None:
        inserted.append(str(window_probe))
        env['UEFN_WINDOW_PROBE'] = '1'
        if window_focus_fix:
            env['UEFN_WINDOW_FOCUS_FIX'] = '1'
    if inserted:
        env['DYLD_INSERT_LIBRARIES'] = ':'.join(inserted)
    env['WINEDLLOVERRIDES'] += ';vcruntime140=n,b'
    env['FEX_SILENTLOG'] = '1'
    env.pop('FEX_MULTIBLOCK', None)
    env.pop('FEX_MAXINST', None)
    # Exercise the same opt-in inputs that exposed the old lazy PEB lookup.
    # The rebuilt ntdll snapshots these during loader initialization and keeps
    # recovery disabled for this non-Steam executable.
    env['VKMT_WOW64_SYNC_METRICS'] = '1'
    env['VKMT_STEAM_BOOTSTRAP_WAKE_RECOVERY'] = '1'
    return env


def command(runtime, prefix, project, valkyrie_project=None):
    game = prefix / 'drive_c/Program Files/Epic Games/Fortnite'
    value = native.editor_command(runtime, game, rhi='d3d12',
                                  disable_cef_gpu=True)
    value.insert(2, project)
    if valkyrie_project is not None:
        value.append('-ValkyrieProject=' + valkyrie_project)
    value += ['-nocefaccelpaint', '--disable-stack-profiler']
    return value


def copy_editor_logs(prefix, output, started):
    copied = []
    for path in prefix.glob(
            'drive_c/users/*/AppData/Local/UnrealEditorFortnite/Saved/Logs/'
            'UnrealEditorFortnite.log'):
        if path.stat().st_mtime >= started:
            target = output / ('editor.log' if not copied else
                               'editor-' + str(len(copied)) + '.log')
            target.write_bytes(path.read_bytes())
            copied.append(str(target))
    return copied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--loader', type=Path,
                        help='Optional byte-identical Wine copy in a macOS app bundle')
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--rhi-provider-dir', type=Path,
                        help='optional candidate D3D12 provider directory')
    parser.add_argument('--madeira-stage', type=Path,
                        help='validated private Madeira direct D3D12/Metal stage')
    parser.add_argument('--cpu-provider-dir', type=Path,
                        help='optional candidate FEX provider directory')
    parser.add_argument('--metal-shader-shim', type=Path,
                        help='candidate Metal shader shim (defaults to depth shim)')
    parser.add_argument('--window-probe', type=Path,
                        help='optional native AppKit window/input diagnostic shim')
    parser.add_argument('--window-focus-fix', action='store_true',
                        help='activate the visible UEFN Wine window once')
    parser.add_argument('--cef-paint-receipt', type=Path,
                        help='receipt from patch_uefn_cef_software_paint.py')
    parser.add_argument('--cef-swiftshader-receipt', type=Path,
                        help='receipt from patch_uefn_cef_swiftshader.py')
    parser.add_argument('--project', default=(
        r'Z:\Users\elyager\Documents\Fortnite Projects\LoreTest\LoreTest.uefnproject'))
    parser.add_argument('--valkyrie-project',
                        help='also pass UEFN its native -ValkyrieProject argument')
    parser.add_argument('--timeout', type=int, default=900,
                        help='Stop this candidate after N seconds (default: 900)')
    args = parser.parse_args()
    native.require(args.timeout > 0, '--timeout must be positive')
    runtime, prefix, manifest_path, output = (
        p.expanduser().resolve() for p in
        (args.runtime, args.prefix, args.manifest, args.output))
    native.require(runtime != native.build_directory().resolve(),
                   'Use an isolated runtime')
    loader = candidate_loader(runtime, args.loader)
    native.require(prefix != native.PREFIX.resolve(), 'Use an isolated prefix')
    native.require(not output.exists(), 'Use a new output directory')
    native.require((prefix / 'system.reg').is_file(),
                   'Candidate prefix is not initialized')
    game = prefix / 'drive_c/Program Files/Epic Games/Fortnite'
    require_path(game / EDITOR_RELATIVE, 'Candidate editor missing')
    ntdll = runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll'
    require_path(ntdll, 'Candidate ARM64X ntdll missing')
    madeira_stage = (args.madeira_stage.expanduser().resolve()
                     if args.madeira_stage is not None else None)
    if madeira_stage is not None:
        native.require(args.rhi_provider_dir is None and args.metal_shader_shim is None,
                       '--madeira-stage cannot use Vulkan RHI providers or a Metal shader shim')
        validate_madeira_stage(madeira_stage, runtime)
        metal_shim = None
    else:
        metal_shim = ((args.metal_shader_shim or METAL_DEPTH)
                      .expanduser().resolve())
        require_path(metal_shim, 'Metal shader shim missing')
    window_probe = (args.window_probe.expanduser().resolve()
                    if args.window_probe is not None else None)
    if window_probe is not None:
        require_path(window_probe, 'Window probe shim missing')
    native.require(not args.window_focus_fix or window_probe is not None,
                   '--window-focus-fix requires --window-probe')
    if metal_shim == METAL_DEPTH:
        native.require(digest(metal_shim) == METAL_DEPTH_SHA256,
                       'Metal-depth shim hash mismatch')
    if args.cef_paint_receipt is not None:
        receipt_path = args.cef_paint_receipt.expanduser().resolve()
        native.require(receipt_path.is_file(),
                       'CEF paint receipt missing: ' + str(receipt_path))
        paint_receipt = json.loads(receipt_path.read_text())
        native.require(paint_receipt.get('behavior') ==
                       'force cached nocefaccelpaint flag true',
                       'Unexpected CEF paint receipt')
        native.require(paint_receipt.get('engine') == str(game / native.ENGINE_RELATIVE),
                       'CEF paint receipt targets a different engine')
    else:
        paint_receipt = None
    if args.cef_swiftshader_receipt is not None:
        swiftshader_receipt_path = args.cef_swiftshader_receipt.expanduser().resolve()
        native.require(swiftshader_receipt_path.is_file(),
                       'CEF SwiftShader receipt missing: ' +
                       str(swiftshader_receipt_path))
        swiftshader_receipt = json.loads(swiftshader_receipt_path.read_text())
        native.require(swiftshader_receipt.get('behavior') ==
                       'CEF internal ANGLE uses bundled SwiftShader; editor RHI unchanged',
                       'Unexpected CEF SwiftShader receipt')
        native.require(swiftshader_receipt.get('engine') ==
                       str(game / native.ENGINE_RELATIVE),
                       'CEF SwiftShader receipt targets a different engine')
        native.require(digest(game / native.ENGINE_RELATIVE) ==
                       swiftshader_receipt.get('patched_sha256'),
                       'CEF SwiftShader engine hash mismatch')
    else:
        swiftshader_receipt = None
    manifest = json.loads(manifest_path.read_text())
    manifest_kind = validate_build_manifest(manifest, runtime)

    running = editor_already_running()
    native.require(not running, 'UEFN editor already running; refusing a second '
                   'launch' + (': ' + running[0] if running else ''))
    output.mkdir(mode=0o700, parents=True)
    rhi_provider_dir = (args.rhi_provider_dir.expanduser().resolve()
                        if args.rhi_provider_dir is not None else None)
    if madeira_stage is not None:
        stage_madeira_providers(madeira_stage, runtime, prefix)
        for relative in ('home', 'docs', 'cache/metal'):
            (output / 'madeira-state' / relative).mkdir(parents=True, exist_ok=True)
    else:
        native.stage_graphics_provider(prefix, 'd3d12', rhi_provider_dir)
    cpu_provider_dir = (args.cpu_provider_dir.expanduser().resolve()
                        if args.cpu_provider_dir is not None else None)
    if cpu_provider_dir is not None:
        native.require(cpu_provider_dir.is_dir(),
                       'Candidate CPU provider directory missing: ' +
                       str(cpu_provider_dir))
        system32 = prefix / 'drive_c/windows/system32'
        for name in ('xtajit.dll', 'xtajit64.dll'):
            source = cpu_provider_dir / name
            require_path(source, 'Candidate CPU provider missing')
            target = system32 / name
            if target.is_symlink():
                target.unlink()
            target.write_bytes(source.read_bytes())
            native.require(digest(target) == digest(source),
                           'Candidate CPU provider staging mismatch: ' + name)
    native.stage_cef_gpu_config(prefix)
    env = candidate_environment(runtime, prefix, metal_shim, window_probe,
                                args.window_focus_fix, madeira_stage=madeira_stage,
                                work=output / 'madeira-state')
    launch_command = command(runtime, prefix, args.project,
                             args.valkyrie_project)
    launch_command[0] = str(loader)
    launch_started = time.time()
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    record = {
        'schema_version': 1,
        'started_utc': stamp,
        'runtime': str(runtime),
        'loader': str(loader),
        'loader_sha256': digest(loader),
        'prefix': str(prefix),
        'runtime_ntdll_sha256': digest(ntdll),
        'build_manifest': str(manifest_path),
        'build_manifest_kind': manifest_kind,
        'metal_shader_shim': str(metal_shim) if metal_shim else None,
        'metal_shader_shim_sha256': digest(metal_shim) if metal_shim else None,
        'graphics_provider': 'Madeira direct Metal' if madeira_stage else 'VKD3D-Proton/MoltenVK',
        'madeira_stage': str(madeira_stage) if madeira_stage else None,
        'madeira_stage_sha256': digest(madeira_stage / 'stage.json') if madeira_stage else None,
        'window_probe': str(window_probe) if window_probe else None,
        'window_probe_sha256': digest(window_probe) if window_probe else None,
        'window_focus_fix': args.window_focus_fix,
        'rhi_provider_dir': str(rhi_provider_dir) if rhi_provider_dir else None,
        'cpu_provider_dir': str(cpu_provider_dir) if cpu_provider_dir else None,
        'cef_paint_receipt': str(args.cef_paint_receipt.expanduser().resolve()) if args.cef_paint_receipt else None,
        'cef_swiftshader_receipt': str(
            args.cef_swiftshader_receipt.expanduser().resolve())
            if args.cef_swiftshader_receipt else None,
        'sync_options': {
            'VKMT_WOW64_SYNC_METRICS': env['VKMT_WOW64_SYNC_METRICS'],
            'VKMT_STEAM_BOOTSTRAP_WAKE_RECOVERY':
                env['VKMT_STEAM_BOOTSTRAP_WAKE_RECOVERY'],
        },
        'rhi': 'd3d12',
        'shader_model': None if madeira_stage else '6_6',
        'feature_level': None if madeira_stage else '12_2',
        'graphics_capabilities': 'unspecified; inspect runtime startup reports' if madeira_stage else 'configured overrides',
        'cef_gpu_acceleration': False,
        'valkyrie_project': args.valkyrie_project,
        'command': launch_command,
    }
    (output / 'run.json').write_text(json.dumps(record, indent=2) + '\n')
    log_path = output / 'launcher.log'
    with log_path.open('w') as log:
        process = subprocess.Popen(launch_command, cwd=game, env=env,
                                   stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        record['pid'] = process.pid
        (output / 'run.json').write_text(json.dumps(record, indent=2) + '\n')
        print('UEFN PID ' + str(process.pid) + '; logs: ' + str(output),
              flush=True)
        try:
            return_code = process.wait(timeout=args.timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            # This is the exact child started above. Do not use name-based
            # termination, which could affect a user's unrelated Wine session.
            process.send_signal(signal.SIGTERM)
            try:
                return_code = process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                return_code = process.wait()
    record.update({
        'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'exit_code': return_code,
        'timed_out': timed_out,
        'editor_logs': copy_editor_logs(prefix, output, launch_started),
        'startup_verified': False,
        'verification_note': (
            'Review launcher.log and editor.log. A process reaching CEF or '
            'returning zero does not prove a usable or responsive editor UI.'),
    })
    (output / 'run.json').write_text(json.dumps(record, indent=2) + '\n')
    (output / 'exit-code.txt').write_text(str(return_code) + '\n')
    print('UEFN exited ' + str(return_code) + (' after timeout.' if timed_out else '.') +
          ' Review ' + str(log_path))
    return 124 if timed_out else return_code


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, KeyError,
            subprocess.CalledProcessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
