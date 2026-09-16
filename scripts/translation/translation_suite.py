#!/usr/bin/env python3
"""Run bounded CPU/D3D translation regressions without launching UEFN."""
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / 'native/translation-tests'
WORK = ROOT / '.runtime/translation-suite'
TESTS = {
    'cpu-instructions': 'x64 CRC32, SIMD, integer division and floating point',
    'cpu-threading': 'Windows threads, interlocked increments and event waits',
    'cpu-exceptions': 'Windows software exception dispatch and nested SEH unwind',
    'gpu-clear': 'D3D12 clear/copy/fence and verification of 4096 RGBA pixels',
    'gpu-compute': 'D3D12 HLSL/DXBC compute and verification of 256 integers',
    'gpu-dxil': 'UEFN DXC -> DXIL cs_6_0 -> D3D12 -> GPU readback (or --dxil blob)',
    'dxmt-clear': 'D3D11/DXMT device, offscreen clear and verification of 4096 RGBA pixels',
    'cpu-suspend': '1000 suspend/context/set-context/resume cycles with guest PC, stack and register checks',
    'presentation': 'UEFN-format swapchain/Present API regression; opens a window',
    'shared-handle': 'Known unsupported shared-handle path returns safely; not feature support',
    'engine': 'Pinned real UEFN engine DLL load/SHA1/RSA; requires --engine-dir',
}
QUICK = tuple(TESTS)[:6]
PATH_KEYS = ('runtime', 'cpu_provider_dir', 'rhi_provider_dir', 'moltenvk_dir', 'toolchain')
DXMT_PATH_KEYS = ('dxmt_provider_dir', 'dxmt_config')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def save(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def resolve_path(value, base=ROOT):
    path = Path(value).expanduser()
    return (path if path.is_absolute() else base / path).resolve()


def load_config(path):
    config = json.loads(path.read_text())
    require(isinstance(config, dict), 'Configuration must be a JSON object')
    require(config.get('schema_version') == 1, 'Unsupported configuration schema')
    require(set(config) <= set(PATH_KEYS) | set(DXMT_PATH_KEYS) |
            {'schema_version', 'name', 'metal_shader_shim', 'dxcompiler_dir', 'environment'},
            'Unknown configuration key (possible typo)')
    for key in PATH_KEYS:
        require(isinstance(config.get(key), str) and config[key], 'Missing path: ' + key)
        config[key] = str(resolve_path(config[key]))
    require(('dxmt_provider_dir' in config) == ('dxmt_config' in config),
            'dxmt_provider_dir and dxmt_config must be configured together')
    for key in ('metal_shader_shim', 'dxcompiler_dir') + DXMT_PATH_KEYS:
        if config.get(key) is not None:
            require(isinstance(config[key], str) and config[key], 'Invalid path: ' + key)
            config[key] = str(resolve_path(config[key]))
    env = config.get('environment', {})
    require(isinstance(env, dict), 'environment must be an object')
    for key, value in env.items():
        require(key.startswith(('FEX_', 'VKD3D_', 'MVK_', 'VKMT_')) or key == 'OPENSSL_ia32cap',
                'Environment key is outside CPU/graphics tuning: ' + key)
        require(isinstance(value, str), 'Environment values must be strings: ' + key)
        require('CACHE' not in key and key not in ('VKD3D_SHADER_DUMP_PATH', 'VKD3D_SHADER_OVERRIDE'),
                'External cache/shader replacement paths are not allowed: ' + key)
    return config


def input_files(config):
    runtime = Path(config['runtime'])
    files = {name: runtime / relative for name, relative in {
        'wine': 'wine', 'wineserver': 'server/wineserver',
        'ntdll-unix': 'dlls/ntdll/ntdll.so',
        'ntdll-arm64x': 'dlls/ntdll/aarch64-windows/ntdll.dll',
        'winevulkan-unix': 'dlls/winevulkan/winevulkan.so',
        'winevulkan-arm64x': 'dlls/winevulkan/aarch64-windows/winevulkan.dll',
        'd3dcompiler47-x64': 'dlls/d3dcompiler_47/x86_64-windows/d3dcompiler_47.dll',
    }.items()}
    for name in ('xtajit.dll', 'xtajit64.dll'):
        files[name] = Path(config['cpu_provider_dir']) / name
    for name in ('d3d12.dll', 'd3d12core.dll', 'dxgi.dll'):
        files[name] = Path(config['rhi_provider_dir']) / name
    for name in ('libMoltenVK.dylib', 'MoltenVK_icd.json'):
        files[name] = Path(config['moltenvk_dir']) / name
    if config.get('metal_shader_shim'):
        files['metal-shader-shim'] = Path(config['metal_shader_shim'])
    if config.get('dxcompiler_dir'):
        for name in ('dxcompiler.dll', 'dxil.dll'):
            files[name] = Path(config['dxcompiler_dir']) / name
    if config.get('dxmt_provider_dir'):
        provider = Path(config['dxmt_provider_dir'])
        for key, relative in {
            'dxmt-d3d11': 'aarch64-windows/d3d11.dll',
            'dxmt-dxgi': 'aarch64-windows/dxgi.dll',
            'dxmt-winemetal-dll': 'aarch64-windows/winemetal.dll',
            'dxmt-winemetal-so': 'aarch64-unix/winemetal.so',
            'dxmt-libunwind': 'aarch64-unix/libunwind.1.dylib',
        }.items():
            files[key] = provider / relative
        files['dxmt-config'] = Path(config['dxmt_config'])
    return files


def inspect_inputs(config):
    files = input_files(config)
    runtime = Path(config['runtime'])
    for name, path in files.items():
        require(path.is_file(), f'Missing {name}: {path}. Update the candidate configuration; no fallback is used.')
    compiler = Path(config['toolchain']) / 'bin/x86_64-w64-mingw32-clang'
    require(compiler.is_file(), 'Missing Windows x64 compiler: ' + str(compiler))
    native_names = ('wine', 'wineserver', 'ntdll-unix', 'winevulkan-unix', 'libMoltenVK.dylib')
    if 'metal-shader-shim' in files:
        native_names += ('metal-shader-shim',)
    if 'dxmt-winemetal-so' in files:
        native_names += ('dxmt-winemetal-so', 'dxmt-libunwind')
    architectures = {}
    for name in native_names:
        result = subprocess.run(['/usr/bin/lipo', '-archs', str(files[name])],
                                capture_output=True, text=True, timeout=10, check=True)
        architectures[name] = result.stdout.strip()
        require('arm64' in result.stdout.split(), 'Native ARM64 component required: ' + name)
    icd = json.loads(files['MoltenVK_icd.json'].read_text())
    library = resolve_path(icd['ICD']['library_path'], Path(config['moltenvk_dir']))
    require(library == files['libMoltenVK.dylib'].resolve(), 'ICD selects a different MoltenVK library')
    if config.get('dxmt_provider_dir'):
        integrated = {
            'dxmt-d3d11': runtime / 'dlls/d3d11/aarch64-windows/d3d11.dll',
            'dxmt-dxgi': runtime / 'dlls/dxgi/aarch64-windows/dxgi.dll',
            'dxmt-winemetal-dll': runtime / 'dlls/winemetal/aarch64-windows/winemetal.dll',
            'dxmt-winemetal-so': runtime / 'dlls/winemetal/winemetal.so',
            'dxmt-libunwind': runtime / 'dlls/winemetal/libunwind.1.dylib',
        }
        for name, path in integrated.items():
            require(path.is_file() and path.resolve() == files[name].resolve(),
                    'Wine runtime is not integrated with selected ' + name + ': ' + str(path))
    return {
        'files': {name: {'path': str(path), 'sha256': digest(path)} for name, path in files.items()},
        'native_architectures': architectures,
        'compiler': {'path': str(compiler), 'wrapper_sha256': digest(compiler),
                     'clang_sha256': digest(Path(config['toolchain']) / 'bin/clang')},
        'scope': 'Selected translation components; not a recursive audit of all runtime dependencies.',
    }


def candidate_key(config, inputs):
    # DXMT is a transient overlay on the prepared D3D12 prefix. Keeping it out
    # of the persistent identity avoids a second multi-gigabyte Wine prefix.
    persistent_config = {key: value for key, value in config.items()
                         if key not in DXMT_PATH_KEYS}
    persistent = persistent_inputs(inputs)
    return hashlib.sha256(json.dumps(
        {'config': persistent_config, 'inputs': persistent},
        sort_keys=True).encode()).hexdigest()[:20]


def persistent_inputs(inputs):
    if 'files' not in inputs:
        return inputs
    persistent = dict(inputs)
    persistent['files'] = {name: value for name, value in inputs['files'].items()
                           if not name.startswith('dxmt-')}
    persistent['native_architectures'] = {
        name: value for name, value in inputs.get('native_architectures', {}).items()
        if not name.startswith('dxmt-')}
    return persistent


DXMT_PREFIX_FILES = {
    'd3d11.dll': 'dxmt-d3d11',
    'dxgi.dll': 'dxmt-dxgi',
    'winemetal.dll': 'dxmt-winemetal-dll',
}


def restore_provider_swap(workspace):
    manifest_path = workspace / 'provider-swap.json'
    if not manifest_path.is_file():
        return False
    manifest = json.loads(manifest_path.read_text())
    require(set(manifest) == set(DXMT_PREFIX_FILES),
            'Invalid provider swap manifest; manual recovery required: ' + str(manifest_path))
    system32 = workspace / 'prefix/drive_c/windows/system32'
    backup_dir = workspace / 'provider-swap-backup'
    for name, entry in manifest.items():
        require(entry.get('kind') in ('file', 'symlink', 'missing'),
                'Invalid provider backup type for ' + name)
        target = system32 / name
        if target.exists() or target.is_symlink():
            target.unlink()
        if entry['kind'] == 'file':
            backup = backup_dir / name
            require(backup.is_file() and digest(backup) == entry['sha256'],
                    'Provider backup changed; manual recovery required: ' + str(backup))
            shutil.copy2(backup, target)
        elif entry['kind'] == 'symlink':
            target.symlink_to(entry['target'])
    for name, entry in manifest.items():
        if entry['kind'] == 'file':
            (backup_dir / name).unlink()
    if backup_dir.exists():
        backup_dir.rmdir()
    manifest_path.unlink()
    return True


@contextlib.contextmanager
def staged_dxmt_provider(workspace, inputs):
    restore_provider_swap(workspace)
    system32 = workspace / 'prefix/drive_c/windows/system32'
    backup_dir = workspace / 'provider-swap-backup'
    backup_dir.mkdir(mode=0o700)
    manifest = {}
    for name in DXMT_PREFIX_FILES:
        target = system32 / name
        if target.is_symlink():
            manifest[name] = {'kind': 'symlink', 'target': os.readlink(target)}
        elif target.is_file():
            backup = backup_dir / name
            shutil.copy2(target, backup)
            manifest[name] = {'kind': 'file', 'sha256': digest(backup)}
        else:
            require(not target.exists(), 'Provider destination is not a file: ' + str(target))
            manifest[name] = {'kind': 'missing'}
    save(workspace / 'provider-swap.json', manifest)
    try:
        for name, input_name in DXMT_PREFIX_FILES.items():
            target = system32 / name
            if target.exists() or target.is_symlink():
                target.unlink()
            source = Path(inputs['files'][input_name]['path'])
            shutil.copy2(source, target)
            require(digest(target) == inputs['files'][input_name]['sha256'],
                    'DXMT staging hash mismatch: ' + name)
        yield
    finally:
        restore_provider_swap(workspace)


def environment(config, workspace, dxmt=False):
    runtime = Path(config['runtime'])
    graphics = workspace / 'graphics'
    # Do not inherit Wine, FEX, DYLD, ICD, graphics, or user cache settings.
    env = {
        'PATH': '/usr/bin:/bin:/usr/sbin:/sbin',
        'HOME': str(workspace / 'home'), 'TMPDIR': '/private/tmp',
        'WINEPREFIX': str(workspace / 'prefix'),
        'WINEBUILDDIR': str(runtime),
        'WINESERVER': str(runtime / 'server/wineserver'),
        'WINEDEBUG': '-all', 'WINEDEBUGGER': 'none',
        'WINEDLLOVERRIDES': 'd3d12,d3d12core,dxgi=n;dxcompiler,dxil=n;d3d11=b',
        'DYLD_LIBRARY_PATH': ':'.join(str(p) for p in (
            graphics, runtime / 'runtime/gstreamer-arm64/lib',
            runtime / 'dlls/winecoreaudio.drv', runtime / 'dlls/secur32',
            runtime / 'dlls/ntdll', runtime / 'dlls/win32u')),
        'VK_ICD_FILENAMES': str(graphics / 'MoltenVK_icd.json'),
        'FEX_SILENTLOG': '1', 'VKMT_ALLOW_NON_SINGLE_TEXEL_ALIGNMENT': '1',
        'MVK_PRESENT_MODE': '1', 'MVK_CONFIG_LOG_LEVEL': '1',
        'MVK_CONFIG_TRACE_VULKAN_CALLS': '0', 'MTL_CAPTURE_ENABLED': '0',
        'VKD3D_SHADER_CACHE_PATH': str(workspace / 'cache/vkd3d'),
        'XDG_CACHE_HOME': str(workspace / 'cache/xdg'),
        'MTL_SHADER_CACHE_DIR': str(workspace / 'cache/metal'),
    }
    env.update(config.get('environment', {}))
    if dxmt:
        require(config.get('dxmt_provider_dir'), 'dxmt-clear requires DXMT paths in the configuration')
        env.update({
            'WINEDEBUG': '+loaddll',
            'WINEDLLOVERRIDES': 'd3d11,dxgi,winemetal=n,b;d3d12,d3d12core=b',
            'DXMT_CONFIG_FILE': config['dxmt_config'],
            'DXMT_SHADER_CACHE_PATH': str(workspace / 'cache/dxmt-shaders'),
            'DXMT_PIPELINE_CACHE_PATH': str(workspace / 'cache/dxmt-pipelines'),
        })
    if config.get('metal_shader_shim') and not dxmt:
        env['DYLD_INSERT_LIBRARIES'] = config['metal_shader_shim']
    return env


@contextlib.contextmanager
def locked(workspace):
    workspace.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (workspace / 'suite.lock').open('a+') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('This candidate is already being tested; try again when it finishes.')
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def stop_process(process):
    # Only the session/process group created by run_command is signaled.
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=3)


def run_command(command, env, cwd, log, timeout):
    started = time.monotonic()
    timed_out = False
    with log.open('w') as stream:
        process = subprocess.Popen([str(x) for x in command], cwd=cwd, env=env,
                                   stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            stop_process(process)
            code = 124
        finally:
            stop_process(process)
    return {'command': [str(x) for x in command], 'pid': process.pid,
            'exit_code': code, 'timed_out': timed_out,
            'duration_seconds': round(time.monotonic() - started, 3), 'log': str(log)}


def cleanup(config, env, output, suffix=''):
    records = []
    # The suite owns this prefix and holds its exclusive lock. This cannot
    # address the editor's server, even when the Wine runtime is shared.
    for flag, name in (('-k', 'stop'), ('-w', 'wait')):
        records.append(run_command(
            ['/usr/bin/arch', '-arm64', Path(config['runtime']) / 'server/wineserver', flag],
            env, output, output / ('wineserver-' + name + suffix + '.log'), 10))
    return records


def cleanup_succeeded(records):
    # Wine's -k returns 1 when no server holds the prefix lock (including a
    # second cleanup after a timeout). -w must still confirm the server exited.
    return (len(records) == 2 and not any(x['timed_out'] for x in records)
            and records[0]['exit_code'] in (0, 1) and records[1]['exit_code'] == 0)


def prepare(config, inputs, workspace, env, output, timeout):
    for name in ('home', 'graphics', 'cache/vkd3d', 'cache/xdg', 'cache/metal',
                 'cache/dxmt-shaders', 'cache/dxmt-pipelines', 'isolated-executables'):
        (workspace / name).mkdir(parents=True, exist_ok=True, mode=0o700)
    prefix = workspace / 'prefix'
    receipt = workspace / 'prepared.json'
    prepared_inputs = persistent_inputs(inputs)
    if receipt.is_file():
        expected = json.loads(receipt.read_text())
        require(expected['inputs'] == prepared_inputs, 'Prepared candidate identity mismatch')
        require((prefix / 'system.reg').is_file(), 'Test prefix is incomplete; remove this candidate workspace to rebuild it')
        for relative, sha in expected['staged'].items():
            path = workspace / relative
            require(path.is_file() and digest(path) == sha,
                    'Test copy changed: ' + str(path) + '. Remove this candidate workspace to rebuild it.')
        return {'reused': True}
    require(not prefix.exists(), 'Incomplete test prefix: ' + str(prefix) + '. Remove this candidate workspace to retry preparation.')
    # Native Wine initializes an empty prefix. No editor prefix or user data is copied.
    result = run_command(['/usr/bin/arch', '-arm64', Path(config['runtime']) / 'wine', 'wineboot', '--init'],
                         env, workspace, output / 'prefix-init.log', max(120, timeout))
    require(result['exit_code'] == 0 and (prefix / 'system.reg').is_file(),
            'Test prefix initialization failed; see ' + result['log'])
    cleanup_results = cleanup(config, env, output)
    require(cleanup_succeeded(cleanup_results), 'Test prefix initialization cleanup failed')
    staged = {}
    names = ['xtajit.dll', 'xtajit64.dll', 'd3d12.dll', 'd3d12core.dll', 'dxgi.dll',
             'libMoltenVK.dylib', 'MoltenVK_icd.json']
    if config.get('dxcompiler_dir'):
        names += ['dxcompiler.dll', 'dxil.dll']
    for name in names:
        destination = (workspace / 'graphics' / name if name in ('libMoltenVK.dylib', 'MoltenVK_icd.json')
                       else prefix / 'drive_c/windows/system32' / name)
        # Never overwrite a link into the build tree made by wineboot.
        if destination.is_symlink():
            destination.unlink()
        shutil.copy2(inputs['files'][name]['path'], destination)
        require(digest(destination) == inputs['files'][name]['sha256'], 'Staging hash mismatch: ' + name)
        staged[str(destination.relative_to(workspace))] = digest(destination)
    save(receipt, {'inputs': prepared_inputs, 'staged': staged})
    return {'reused': False, 'initialization': result}


def build_probes(config, selected, workspace, output, timeout):
    toolchain = Path(config['toolchain']) / 'bin'
    specs = {}
    if any(name.startswith('cpu-') and name != 'cpu-suspend' for name in selected):
        specs['cpu'] = (toolchain / 'x86_64-w64-mingw32-clang', SOURCES / 'cpu.c', ['-msse4.2', '-fms-extensions'])
    if 'cpu-suspend' in selected:
        specs['suspend'] = (toolchain / 'x86_64-w64-mingw32-clang', SOURCES / 'suspend.c', [])
    if any(name.startswith('gpu-') for name in selected):
        specs['gpu'] = (toolchain / 'x86_64-w64-mingw32-clang++', SOURCES / 'gpu.cpp',
                        ['-ld3d12', '-ldxgi', '-ld3dcompiler', '-lole32', '-luuid'])
    if 'dxmt-clear' in selected:
        specs['dxmt'] = (toolchain / 'x86_64-w64-mingw32-clang++', SOURCES / 'dxmt.cpp',
                         ['-ldxgi', '-lole32', '-luuid'])
    for name, filename in (('presentation', 'uefn-swapchain-test.cpp'), ('shared-handle', 'uefn-shared-handle-test.cpp')):
        if name in selected:
            specs[name] = (toolchain / 'x86_64-w64-mingw32-clang++', ROOT / 'native/macos26/probes' / filename,
                           ['-ld3d12', '-ldxgi', '-lole32', '-luuid'])
    if 'engine' in selected:
        from scripts.reproducers.arm64ec_unwind_repro import SOURCE, TARGET_DLL
        specs['engine'] = (toolchain / 'x86_64-w64-mingw32-clang', SOURCE,
                           ['-msse4.2', '-nostdlib', '-fno-sanitize=all', f'-DTARGET_DLL="{TARGET_DLL}"',
                            '-lkernel32', '-Wl,-e,mainCRTStartup', '-Wl,--subsystem,console'])
    records, executables = {}, {}
    for name, (compiler, source, flags) in specs.items():
        executable = workspace / 'isolated-executables' / (name + '.exe')
        command = [compiler, '-O2', '-Wall', '-Wextra', '-Werror', '-static', source, '-o', executable] + flags
        identity = {'source_sha256': digest(source), 'compiler_wrapper_sha256': digest(compiler),
                    'clang_sha256': digest(toolchain / 'clang'),
                    'command': [str(x) for x in command]}
        receipt = executable.with_suffix('.build.json')
        reused = False
        if executable.is_file() and receipt.is_file():
            old = json.loads(receipt.read_text())
            reused = old.get('identity') == identity and old.get('executable_sha256') == digest(executable)
        record = {'reused': reused, 'identity': identity}
        if not reused:
            record.update(run_command(command, {'PATH': str(toolchain) + ':/usr/bin:/bin',
                                               'HOME': str(workspace / 'home'), 'TMPDIR': '/private/tmp'},
                                      workspace, output / ('build-' + name + '.log'), max(60, timeout)))
            require(record['exit_code'] == 0, 'Build failed; see ' + record['log'])
            save(receipt, {'identity': identity, 'executable_sha256': digest(executable)})
        record['executable_sha256'] = digest(executable)
        records[name], executables[name] = record, executable
    return records, executables


def classify(name, result, output):
    if result['timed_out']:
        return 'TIMEOUT'
    if result['exit_code'] != 0:
        return 'FAIL'
    if name == 'engine':
        from scripts.reproducers.arm64ec_unwind_repro import classify as classify_engine
        passed = classify_engine(0, output)['startup_path_passed']
    elif name == 'presentation':
        passed = 'PASS UEFN-format swapchain creation, buffer access and present' in output.splitlines()
    elif name == 'shared-handle':
        passed = 'CreateSharedHandle=887a0004 handle=0000000000000000' in output.splitlines()
        # The probe exits zero only on DXGI_ERROR_UNSUPPORTED; handle formatting
        # differs between CRT versions, so parse the HRESULT independently.
        passed = passed or any(line.startswith('CreateSharedHandle=887a0004 handle=') for line in output.splitlines())
    else:
        passed = ('PASS ' + name) in output.splitlines()
    return 'PASS' if passed else 'FAIL'


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'config/translation-suite.json')
    parser.add_argument('--test', action='append', choices=tuple(TESTS), help='Repeat to select tests; default: six quick CPU/GPU tests')
    parser.add_argument('--list', action='store_true', help='List tests without touching the runtime')
    parser.add_argument('--check', action='store_true', help='Read-only candidate/architecture/hash preflight')
    parser.add_argument('--prepare-only', action='store_true', help='Initialize the test prefix and build selected probes')
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--timeout', type=int, default=60, help='Per-test timeout in seconds (default 60)')
    parser.add_argument('--dxil', type=Path, help='compute.hlsl compiled by DXC as cs_6_0 or later; selects gpu-dxil')
    parser.add_argument('--engine-dir', type=Path, help='Directory containing the pinned engine DLL and its dependencies')
    args = parser.parse_args(argv)
    require(args.repeat > 0 and args.timeout > 0, '--repeat and --timeout must be positive')
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.list:
        for name, scope in TESTS.items():
            print(f'{name:18} {scope}')
        return 0
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64', 'Run on native Apple Silicon macOS')
    selected = list(dict.fromkeys(args.test or QUICK))
    if args.dxil and 'gpu-dxil' not in selected:
        selected.append('gpu-dxil')
    require('engine' not in selected or args.engine_dir is not None, 'engine requires --engine-dir')
    extra_inputs = {}
    if args.dxil:
        args.dxil = args.dxil.expanduser().resolve()
        require(args.dxil.is_file(), 'DXIL file missing')
        data = args.dxil.read_bytes()
        require(data.startswith(b'DXBC') and b'DXIL' in data, 'Expected a DXIL container from compute.hlsl')
        extra_inputs['dxil'] = {'path': str(args.dxil), 'sha256': digest(args.dxil)}
    if 'engine' in selected:
        from scripts.reproducers.arm64ec_unwind_repro import (
            ENGINE_RSA_SHA256, TARGET_DLL)
        args.engine_dir = args.engine_dir.expanduser().resolve()
        engine = args.engine_dir / TARGET_DLL
        require(engine.is_file() and digest(engine) == ENGINE_RSA_SHA256,
                'Engine version differs from the pinned RSA entry points; revalidate before using this test')
        extra_inputs['engine'] = {'path': str(engine), 'sha256': digest(engine)}
    config = load_config(args.config.expanduser().resolve())
    require('dxmt-clear' not in selected or config.get('dxmt_provider_dir'),
            'dxmt-clear requires dxmt_provider_dir and dxmt_config in the configuration')
    require('gpu-dxil' not in selected or args.dxil is not None or config.get('dxcompiler_dir'),
            'gpu-dxil requires dxcompiler_dir in the config or a --dxil blob')
    inputs = inspect_inputs(config)
    key = candidate_key(config, inputs)
    workspace = WORK / key
    summary = {'candidate': config.get('name', key), 'configuration': config, 'inputs': inputs,
               'extra_inputs': extra_inputs, 'workspace': str(workspace), 'selected_tests': selected}
    if args.check:
        print(json.dumps(summary, indent=2))
        return 0
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output = ROOT / 'logs/translation-suite' / (stamp + '-' + str(os.getpid()))
    report = dict(summary, schema_version=1, started_utc=stamp, tests=[], status='RUNNING',
                  host_macos=platform.mac_ver()[0], host_architecture=platform.machine(),
                  limitations=['Selected synthetic workloads, not every UEFN instruction or shader.',
                               'Presentation tests check APIs, not visual correctness.',
                               'DXBC compute does not establish DXIL/SM6.6 support.',
                               'Full editor/project/login/CEF behavior is not tested.'])
    with locked(workspace):
        output.mkdir(parents=True, mode=0o700)
        report['provider_swap_recovered'] = restore_provider_swap(workspace)
        env = environment(config, workspace)
        dxmt_env = environment(config, workspace, dxmt=True) if 'dxmt-clear' in selected else None
        report['environment'] = env
        if dxmt_env:
            report['dxmt_environment'] = dxmt_env
        started = time.monotonic()
        save(output / 'result.json', report)
        print('Candidate: ' + str(report['candidate']), flush=True)
        print('Report: ' + str(output / 'result.json'), flush=True)
        try:
            report['preparation'] = prepare(config, inputs, workspace, env, output, args.timeout)
            report['builds'], executables = build_probes(config, selected, workspace, output, args.timeout)
            shader = workspace / 'isolated-executables/compute.hlsl'
            shutil.copy2(SOURCES / 'compute.hlsl', shader)
            report['compute_hlsl_sha256'] = digest(shader)
            dxil = workspace / 'isolated-executables/compute.dxil'
            if args.dxil:
                shutil.copy2(args.dxil, dxil)
            if not args.prepare_only:
                for iteration in range(1, args.repeat + 1):
                    for name in selected:
                        group = ('cpu' if name.startswith('cpu-') else
                                 'gpu' if name.startswith('gpu-') else
                                 'dxmt' if name == 'dxmt-clear' else name)
                        if name == 'cpu-suspend':
                            group = 'suspend'
                        command = ['/usr/bin/arch', '-arm64', Path(config['runtime']) / 'wine', executables[group]]
                        if group in ('cpu', 'gpu'):
                            command.append('gpu-dxil-hlsl' if name == 'gpu-dxil' and not args.dxil else name)
                        if name in ('gpu-compute', 'gpu-dxil'):
                            command.append('Z:' + str(dxil if name == 'gpu-dxil' and args.dxil else shader).replace('/', '\\'))
                        cwd = args.engine_dir if name == 'engine' else workspace / 'isolated-executables'
                        test_env = dxmt_env if name == 'dxmt-clear' else env
                        if name == 'dxmt-clear':
                            stopped = cleanup(config, env, output, '-before-dxmt')
                            require(cleanup_succeeded(stopped),
                                    'Could not stop the test prefix before DXMT staging')
                            with staged_dxmt_provider(workspace, inputs):
                                try:
                                    result = run_command(
                                        command, test_env, cwd,
                                        output / f'{iteration:03}-{name}.log', args.timeout)
                                finally:
                                    stopped = cleanup(config, test_env, output, '-after-dxmt')
                                    require(cleanup_succeeded(stopped),
                                            'DXMT test server did not stop before provider restoration')
                        else:
                            result = run_command(
                                command, test_env, cwd,
                                output / f'{iteration:03}-{name}.log', args.timeout)
                        result.update(name=name, iteration=iteration, scope=TESTS[name])
                        result['status'] = classify(name, result, Path(result['log']).read_text(errors='replace'))
                        report['tests'].append(result)
                        print(f"{result['status']:7} {name:18} {result['duration_seconds']:.2f}s", flush=True)
                        save(output / 'result.json', report)
                        if result['timed_out'] and name != 'dxmt-clear':
                            stopped = cleanup(config, test_env, output)
                            require(cleanup_succeeded(stopped), 'Timed-out test server did not stop')
            report['status'] = ('PREPARED' if args.prepare_only else
                                'PASS' if all(x['status'] == 'PASS' for x in report['tests']) else 'FAIL')
        except (Exception, KeyboardInterrupt) as error:
            report['status'] = 'ERROR'
            report['error'] = str(error) or 'Interrupted'
            print('ERROR: ' + report['error'], file=sys.stderr)
        finally:
            try:
                report['cleanup'] = cleanup(config, env, output)
                report['inputs_unchanged'] = all(
                    Path(item['path']).is_file() and digest(item['path']) == item['sha256']
                    for item in inputs['files'].values())
                require(cleanup_succeeded(report['cleanup']), 'Test server cleanup failed')
                require(report['inputs_unchanged'], 'Candidate files changed during the run; results cannot be attributed to one candidate')
            except (Exception, KeyboardInterrupt) as error:
                report['status'] = 'ERROR'
                report['cleanup_error'] = str(error) or 'Interrupted during cleanup'
            report['duration_seconds'] = round(time.monotonic() - started, 3)
            save(output / 'result.json', report)
        print(f"{report['status']} — {report['duration_seconds']:.2f}s total; {output / 'result.json'}", flush=True)
    return 0 if report['status'] in ('PASS', 'PREPARED') else 1 if report['status'] == 'FAIL' else 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print('ERROR: ' + str(error), file=sys.stderr)
        sys.exit(2)
