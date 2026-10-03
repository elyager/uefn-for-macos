#!/usr/bin/env python3
"""Prepare, verify, or launch UEFN with the isolated macOS 26 VKMT runtime."""
import argparse
import contextlib
import datetime
import fcntl
import json
import mmap
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from scripts.runtime.macos26_builder import DESTINATION_RUNTIME, sha256
from scripts.runtime.macos26_smoke import D3D12_PROVIDER_FILES, validate_receipt
from scripts.runtime.runtime import ROOT, require, safe_path


PREFIX = ROOT / '.runtime/prefixes/vkmt-macos-26'
RUNTIME_HOME = ROOT / '.runtime/homes/vkmt-macos-26'
LOG_ROOT = Path(os.environ.get('UEFN_LOG_ROOT', ROOT / 'logs'))
SOURCE_GAME = (ROOT / '.runtime/UEFN.app/Contents/SharedSupport/prefix/drive_c/'
               'Program Files/Epic Games/Fortnite')
GAME = PREFIX / 'drive_c/Program Files/Epic Games/Fortnite'
EDITOR_RELATIVE = Path('FortniteGame/Binaries/Win64/'
                       'UnrealEditorFortnite-Win64-Shipping.exe')
ENGINE_RELATIVE = Path('FortniteGame/Binaries/Win64/'
                       'UnrealEditorFortnite-Engine-Win64-Shipping.dll')
CRASH_REPORTER_VCRUNTIME_RELATIVE = Path(
    'Engine/Binaries/Win64/vcruntime140.dll')
CRASH_REPORTER_PURECALL = bytes.fromhex(
    '48 83 ec 28 e8 e7 ff ff ff 48 85 c0 74 06 '
    'ff 15 34 ea 00 00 ff 15 de e9 00 00')
CRASH_REPORTER_PURECALL_ABORT = (
    bytes.fromhex('eb 12').ljust(20, b'\xcc') +
    bytes.fromhex('ff 15 de e9 00 00'))
PROVIDER = DESTINATION_RUNTIME / 'graphics/vkd3d-proton-macos-v1.0'
DXVK_X86_64 = DESTINATION_RUNTIME / 'graphics/dxvk/x86_64'
DXMT = DESTINATION_RUNTIME / 'graphics/dxmt'
DXMT_WINDOWS = DXMT / 'aarch64-windows'
DXMT_UNIX = DXMT / 'aarch64-unix'
DXMT_CONFIG = DESTINATION_RUNTIME / 'runtime/dxmt.conf'
SUPPORTED_RHIS = ('d3d11', 'd3d12')
SUPPORTED_VKD3D_FEATURE_LEVELS = ('12_2',)
SUPPORTED_VKD3D_SHADER_MODELS = ('6_6',)
EVIDENCE_ENVIRONMENT_KEYS = (
    'FEX_BLOCKJITNAMING',
    'FEX_GDBSYMBOLS',
    'FEX_MEMCPYSETTSOENABLED',
    'FEX_SILENTLOG',
    'FEX_TSOENABLED',
    'FEX_VECTORTSOENABLED',
    'DXMT_CONFIG_FILE',
    'DXMT_PIPELINE_CACHE_PATH',
    'DXMT_SHADER_CACHE_PATH',
    'MVK_CONFIG_LOG_LEVEL',
    'VKD3D_CONFIG',
    'VKD3D_DEBUG',
    'VKD3D_FEATURE_LEVEL',
    'VKD3D_FRAME_RATE',
    'VKD3D_SHADER_MODEL',
    'VKD3D_SWAPCHAIN_PRESENT_MODE',
    'WINEDEBUG',
    'WINEDLLPATH',
    'WINEDLLOVERRIDES',
)
# Canonical VKMT-1.0 providers pinned by its metadata/SHA256SUMS and
# scripts/stage-runtime-providers.sh; candidate providers stay opt-in.
CPU_PROVIDERS = {
    'xtajit64.dll': '0dde3c54ff286553b0592d58057e99f9ef4aca0d86436d1c1fa2e38d3fc14330',
    'xtajit.dll': 'e030b4d33909d6158bf1a8521f948a4ddde85da8368e2d605ced301ff14ffee1',
}
D3D11_PROVIDER_FILES = {
    'd3d11.dll': 'a84cb5adcac826244b4f0cd80846221a9c8a429a9e89905798b51f3683785af4',
    'dxgi.dll': '195afbaf872283e1da4b8bc52dba9a37c6ad714b6f75d0a037769d19c4e0252a',
}
DXMT_PROVIDER_FILES = {
    'd3d11.dll': '368e4fb0f95926c7f26ba2f449a63a40e5122fa10e887c2961ca0e36fc196522',
    'dxgi.dll': 'b46194ee6adef85b2f324fb5979673f0701c0e992b4b8a5b0bbf070e9bcfb581',
    'winemetal.dll': '1a6090d798b0f8f770c868ee23d1729c1541bb5eaa86b29dedf838a39cade3fd',
    'winemetal.so': '91bbdf3bc0de7455a4d6bfc30a014bbb969fed11c1c7776ce4f23b50c2040ada',
    'libunwind.1.dylib': '98f99a226129d22f5bf19e23dce54c3dd81461ea1ffb8d7112223a9f584cebbe',
    'dxmt.conf': '27899fb1f53001034665ffad5a3c2fa1c1cc28f98540498cc3b1c93a88778f92',
}
RHI_PROVIDER_FILES = {
    'd3d11': {name: DXVK_X86_64 / name for name in D3D11_PROVIDER_FILES},
    'd3d12': {
        name: PROVIDER / name
        for name in ('d3d12.dll', 'd3d12core.dll', 'dxgi.dll')
    },
}
RHI_PROVIDER_HASHES = {
    'd3d11': D3D11_PROVIDER_FILES,
    'd3d12': {
        name: D3D12_PROVIDER_FILES[name]
        for name in ('d3d12.dll', 'd3d12core.dll', 'dxgi.dll')
    },
}


def host_check():
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64',
            'Native Apple Silicon macOS required')
    version = tuple(int(part) for part in platform.mac_ver()[0].split('.')[:2])
    require(version >= (26, 6), 'macOS 26.6+ required')
    validate_receipt(DESTINATION_RUNTIME)


def require_editor_idle():
    try:
        result = subprocess.run(
            ['/bin/ps', '-axo', 'pid=,comm='], check=True,
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError('Cannot inspect running executables; operation aborted') from None
    for line in result.stdout.splitlines():
        fields = line.strip().split(maxsplit=1)
        if (len(fields) == 2 and fields[0].isdigit() and
                Path(fields[1]).name == EDITOR_RELATIVE.name):
            raise RuntimeError('UEFN editor is running (PID ' + fields[0] +
                               '); close it before native maintenance or another launch')


@contextlib.contextmanager
def exclusive_native_operation():
    lock = safe_path(ROOT, '.runtime/.native-uefn.lock')
    require(lock.parent.is_dir(), 'Native runtime directory missing; build it first')
    with lock.open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another native UEFN operation is running') from None
        try:
            require_editor_idle()
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def provider_check():
    for name, expected in D3D12_PROVIDER_FILES.items():
        require(sha256(PROVIDER / name) == expected,
                'D3D12 provider hash mismatch: ' + name)


def resolve_cpu_providers(provider_dir=None):
    system32 = PREFIX / 'drive_c/windows/system32'
    if provider_dir is None:
        return {name: system32 / name for name in CPU_PROVIDERS}
    provider_dir = provider_dir.expanduser().resolve()
    require(provider_dir.is_dir(),
            'Candidate provider directory missing: ' + str(provider_dir))
    providers = {name: provider_dir / name for name in CPU_PROVIDERS}
    for name, path in providers.items():
        require(path.is_file(), 'Candidate provider missing: ' + name)
    return providers


@contextlib.contextmanager
def staged_cpu_provider_prefix(providers, use_candidate):
    if not use_candidate:
        yield PREFIX
        return

    selected = os.environ.get('UEFN_CANDIDATE_PREFIX')
    if selected:
        staged = Path(selected)
        if not staged.exists():
            subprocess.run(['/bin/cp', '-cR', str(PREFIX), str(staged)],
                           check=True)
        require(staged.is_dir(),
                'Candidate prefix setup did not produce a directory')
        system32 = staged / 'drive_c/windows/system32'
        for name, source in providers.items():
            shutil.copy2(source, system32 / name)
            require(sha256(system32 / name) == sha256(source),
                    'Candidate provider staging mismatch: ' + name)
        yield staged
        return

    with tempfile.TemporaryDirectory(
            prefix='.uefn-candidate-', dir=Path(tempfile.gettempdir())) as tmp:
        staged = Path(tmp) / 'prefix'
        subprocess.run(['/bin/cp', '-cR', str(PREFIX), str(staged)],
                       check=True)
        system32 = staged / 'drive_c/windows/system32'
        for name, source in providers.items():
            shutil.copy2(source, system32 / name)
            require(sha256(system32 / name) == sha256(source),
                    'Candidate provider staging mismatch: ' + name)
        yield staged


def stop_candidate_wine(build, env):
    wineserver = build / 'server/wineserver'
    require(wineserver.is_file(),
            'Native Wine server missing: ' + str(wineserver))
    for option in ('-k', '-w'):
        try:
            subprocess.run(
                [str(wineserver), option], env=env, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                timeout=10)
        except subprocess.TimeoutExpired:
            pass


def build_directory():
    return DESTINATION_RUNTIME / 'wine/build-ec'


@contextlib.contextmanager
def staged_dxmt_wine_build(dxmt_paths, use_candidate):
    build = build_directory()
    if not use_candidate:
        yield build
        return

    with tempfile.TemporaryDirectory(
            prefix='.uefn-dxmt-wine-', dir=Path(tempfile.gettempdir())) as tmp:
        wine_root = Path(tmp) / 'wine'
        staged = wine_root / 'build-ec'
        wine_root.mkdir()
        subprocess.run(['/bin/cp', '-cR', str(build), str(staged)], check=True)

        # The build-tree loader resolves DXMT through links into this directory.
        # Overlay the provider in the clone so both the PE modules and Unix
        # bridge resolve to the same candidate without touching the runtime.
        staged_provider = staged / 'dxmt-v0.80'
        for architecture in ('aarch64-windows', 'aarch64-unix'):
            (staged_provider / architecture).mkdir(parents=True, exist_ok=True)
        for name in ('d3d11.dll', 'dxgi.dll', 'winemetal.dll'):
            target = staged_provider / 'aarch64-windows' / name
            shutil.copy2(dxmt_paths[name], target)
            require(sha256(target) == sha256(dxmt_paths[name]),
                    'Candidate Wine DXMT staging mismatch: ' + name)
        for name in ('winemetal.so', 'libunwind.1.dylib'):
            target = staged_provider / 'aarch64-unix' / name
            shutil.copy2(dxmt_paths[name], target)
            require(sha256(target) == sha256(dxmt_paths[name]),
                    'Candidate Wine DXMT staging mismatch: ' + name)

        source_tree = build.parent / 'wine-11.12'
        if source_tree.is_dir():
            (wine_root / 'wine-11.12').symlink_to(source_tree, target_is_directory=True)
        yield staged


def editor_command(build, game=GAME, rhi='d3d12', sm5=False,
                   force_disable_sm6=False, disable_cef_gpu=False,
                   d3d11_flag='d3d11'):
    require(rhi in SUPPORTED_RHIS, 'Unsupported RHI mode: ' + rhi)
    require(d3d11_flag in ('d3d11', 'dx11'),
            'Unsupported D3D11 selector: ' + d3d11_flag)
    selected_flag = d3d11_flag if rhi == 'd3d11' else rhi
    command = [str(build / 'wine'), str(game / EDITOR_RELATIVE), '-' + selected_flag]
    if rhi == 'd3d12':
        # The native MoltenVK provider deliberately has no DXR implementation.
        # UEFN's saved profile enables ray tracing later in startup, which
        # leaves the render thread spinning before it creates the editor UI.
        command.append('-r.RayTracing=0')
    if sm5:
        command.append('-sm5')
    if force_disable_sm6:
        require(rhi == 'd3d12',
                '--force-disable-sm6 requires the D3D12 RHI')
        command.append('-ForceDisableSM6')
    if disable_cef_gpu:
        command.append('-r.CEFGPUAcceleration=0')
    command.append('-nohighdpi')
    return command


def rhi_overrides(rhi):
    require(rhi in SUPPORTED_RHIS, 'Unsupported RHI mode: ' + rhi)
    if rhi == 'd3d11':
        return 'd3d11,dxgi=n,b;d3d12,d3d12core=b'
    return 'd3d12,d3d12core,dxgi=n,b;d3d11=b'


def resolve_rhi_providers(rhi, provider_dir=None):
    require(rhi in SUPPORTED_RHIS, 'Unsupported RHI mode: ' + rhi)
    if provider_dir is None:
        return RHI_PROVIDER_FILES[rhi]

    provider_dir = Path(provider_dir).expanduser().resolve()
    require(provider_dir.is_dir(),
            'Candidate RHI provider directory missing: ' + str(provider_dir))
    providers = {name: provider_dir / name for name in RHI_PROVIDER_FILES[rhi]}
    for name, path in providers.items():
        require(path.is_file(), 'Candidate RHI provider missing: ' + str(path))
    return providers


def check_rhi_provider(rhi, provider_dir=None):
    providers = resolve_rhi_providers(rhi, provider_dir)
    if provider_dir is None:
        for name, expected in RHI_PROVIDER_HASHES[rhi].items():
            path = providers[name]
            require(sha256(path) == expected,
                    'RHI provider hash mismatch: ' + name)
    return providers


def check_dxmt_provider(provider_root=None):
    pinned = provider_root is None
    provider_root = (DXMT if pinned else
                     Path(provider_root).expanduser().resolve())
    windows = provider_root / 'aarch64-windows'
    unix = provider_root / 'aarch64-unix'
    paths = {
        'd3d11.dll': windows / 'd3d11.dll',
        'dxgi.dll': windows / 'dxgi.dll',
        'winemetal.dll': windows / 'winemetal.dll',
        'winemetal.so': unix / 'winemetal.so',
        'libunwind.1.dylib': unix / 'libunwind.1.dylib',
        'dxmt.conf': DXMT_CONFIG,
    }
    for name, path in paths.items():
        require(path.is_file(), 'DXMT provider missing: ' + str(path))
        if pinned:
            require(sha256(path) == DXMT_PROVIDER_FILES[name],
                    'DXMT provider hash mismatch: ' + name)
    if not pinned:
        return paths
    build = build_directory()
    for name in ('d3d11', 'dxgi'):
        integrated = build / 'dlls' / name / 'aarch64-windows' / (name + '.dll')
        require(integrated.resolve() == paths[name + '.dll'].resolve(),
                'Wine build is not integrated with DXMT: ' + name)
    require((build / 'dlls/winemetal/winemetal.so').resolve() ==
            paths['winemetal.so'].resolve(),
            'Wine build is not integrated with the DXMT Metal bridge')
    return paths


def stage_graphics_provider(runtime_prefix, rhi='d3d12', provider_dir=None):
    providers = check_rhi_provider(rhi, provider_dir)
    system32 = runtime_prefix / 'drive_c/windows/system32'
    system32.mkdir(parents=True, exist_ok=True)
    for name, source in providers.items():
        target = system32 / name
        shutil.copy2(source, target)
        require(sha256(target) == sha256(source),
                'Staged RHI provider mismatch: ' + name)


def stage_dxmt_bridge(runtime_prefix, dxmt_paths):
    target = runtime_prefix / 'drive_c/windows/system32/winemetal.dll'
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dxmt_paths['winemetal.dll'], target)
    require(sha256(target) == sha256(dxmt_paths['winemetal.dll']),
            'Staged DXMT winemetal provider mismatch')


def stage_cef_gpu_config(runtime_prefix):
    config_roots = list(runtime_prefix.glob(
        'drive_c/users/*/AppData/Local/UnrealEditorFortnite/Saved/Config/WindowsEditor'))
    if not config_roots:
        users_root = runtime_prefix / 'drive_c/users'
        config_roots = [path / 'AppData/Local/UnrealEditorFortnite/Saved/Config/WindowsEditor'
                        for path in users_root.iterdir()
                        if path.is_dir() and path.name not in ('Public', 'Default')]
    require(config_roots,
            'Could not find a native UEFN user config directory in candidate prefix')
    for config_root in config_roots:
        config_root.mkdir(parents=True, exist_ok=True)
        config_path = config_root / 'Engine.ini'
        text = config_path.read_text() if config_path.is_file() else ''
        replacement = 'r.CEFGPUAcceleration=0'
        sections = list(re.finditer(
            r'(?mi)^[ \t]*\[ConsoleVariables\][ \t]*(?:\n|$)', text))
        if sections:
            # Work backwards so changing a later repeated section preserves
            # the original offsets of every earlier section header.
            for section in reversed(sections):
                next_section = re.search(
                    r'(?m)^[ \t]*\[[^\]\n]+\]', text[section.end():])
                end = (section.end() + next_section.start()
                       if next_section else len(text))
                values = text[section.end():end]
                variable = r'(?mi)^[ \t]*r\.CEFGPUAcceleration[ \t]*=.*$'
                if re.search(variable, values):
                    values = re.sub(variable, replacement, values)
                else:
                    values += ('\n' if values and not values.endswith('\n') else '')
                    values += replacement + '\n'
                header = text[:section.end()]
                if not header.endswith('\n'):
                    header += '\n'
                text = header + values + text[end:]
        else:
            prefix = text.rstrip('\n')
            text = (((prefix + '\n\n') if prefix else '') +
                    '[ConsoleVariables]\n' + replacement + '\n')
        config_path.write_text(text)


def maybe_copy_editor_log(runtime_prefix, logs, started):
    copied = False
    for editor_log in runtime_prefix.glob(
            'drive_c/users/*/AppData/Local/UnrealEditorFortnite/'
            'Saved/Logs/UnrealEditorFortnite.log'):
        if editor_log.stat().st_mtime >= started.timestamp():
            shutil.copy2(editor_log, logs / 'editor.log')
            copied = True
    return copied


def _read_launcher_tail(log_path, start_offset):
    with log_path.open('rb') as stream:
        stream.seek(start_offset)
        return stream.read().decode('utf-8', errors='ignore')


def _is_d3d12_unsupported(output):
    lowered = output.lower()
    return re.search(r'directx12|dx12', lowered) and (
        'not suported' in lowered or
        'not supported' in lowered
    )


def evidence_environment(env):
    return {
        key: env[key]
        for key in EVIDENCE_ENVIRONMENT_KEYS
        if key in env
    }


def bypass_candidate_crash_reporter_purecall_dialog(runtime_prefix):
    game = runtime_prefix / GAME.relative_to(PREFIX)
    runtime = game / CRASH_REPORTER_VCRUNTIME_RELATIVE
    require(runtime.is_file(),
            'Crash reporter vcruntime missing: ' + str(runtime))
    replacement = CRASH_REPORTER_PURECALL_ABORT
    with runtime.open('r+b') as stream:
        with mmap.mmap(stream.fileno(), 0) as mapped:
            offset = mapped.find(CRASH_REPORTER_PURECALL)
            if offset < 0 and mapped.find(replacement) >= 0:
                return game
            require(offset >= 0, 'Crash reporter purecall body not found')
            require(mapped.find(CRASH_REPORTER_PURECALL, offset + 1) < 0,
                    'Crash reporter purecall body is ambiguous')
            mapped[offset:offset + len(replacement)] = replacement
            mapped.flush()
            require(mapped.find(CRASH_REPORTER_PURECALL) < 0 and
                    mapped.find(CRASH_REPORTER_PURECALL_ABORT) == offset,
                    'Could not bypass candidate crash reporter purecall dialog')
    return game


def base_environment(rhi='d3d12', vkd3d_feature_level=None,
                     vkd3d_shader_model=None, runtime_prefix=PREFIX,
                     dxmt=False, dxmt_provider_dir=None, build=None):
    build = build or build_directory()
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('WINE', 'CX_', 'DYLD_', 'VK_ICD_', 'VKD3D_',
                                  'DXVK_', 'DXMT_'))}
    env.update({
        'HOME': str(RUNTIME_HOME),
        'WINEPREFIX': str(runtime_prefix),
        'WINEBUILDDIR': str(build),
        'WINEDEBUG': os.environ.get('VKMT_WINEDEBUG', '-all'),
        'WINEDEBUGGER': 'none',
        'WINEDLLOVERRIDES': rhi_overrides(rhi),
        'DYLD_LIBRARY_PATH': ':'.join(str(path) for path in (
            PROVIDER,
            build / 'runtime/gstreamer-arm64/lib',
            build / 'dlls/winecoreaudio.drv',
            build / 'dlls/secur32',
            build / 'dlls/ntdll',
            build / 'dlls/win32u',
        )),
        'VK_ICD_FILENAMES': str(PROVIDER / 'MoltenVK_icd.json'),
        'VKMT_ALLOW_NON_SINGLE_TEXEL_ALIGNMENT': '1',
        'MVK_PRESENT_MODE': '1',
        'FEX_TSOENABLED': '0',
        'FEX_VECTORTSOENABLED': '0',
        'FEX_MEMCPYSETTSOENABLED': '0',
        'FEX_SILENTLOG': os.environ.get('VKMT_FEX_SILENTLOG', '1'),
        'MVK_CONFIG_LOG_LEVEL': os.environ.get('VKMT_MVK_LOG_LEVEL', '0'),
        'MVK_CONFIG_TRACE_VULKAN_CALLS': '0',
        'MTL_CAPTURE_ENABLED': '0',
    })
    if dxmt:
        require(rhi == 'd3d11', 'DXMT requires the D3D11 RHI')
        env['DXMT_CONFIG_FILE'] = str(DXMT_CONFIG)
        if dxmt_provider_dir is not None:
            env['WINEDLLPATH'] = str(Path(dxmt_provider_dir).expanduser().resolve())
    vkd3d_debug = os.environ.get('VKMT_VKD3D_DEBUG')
    if vkd3d_debug:
        env['VKD3D_DEBUG'] = vkd3d_debug
    vkd3d_config = os.environ.get('VKMT_VKD3D_CONFIG')
    if vkd3d_config:
        env['VKD3D_CONFIG'] = vkd3d_config
    vkd3d_present_mode = os.environ.get('VKMT_VKD3D_SWAPCHAIN_PRESENT_MODE')
    if vkd3d_present_mode:
        env['VKD3D_SWAPCHAIN_PRESENT_MODE'] = vkd3d_present_mode
    vkd3d_frame_rate = os.environ.get('VKMT_VKD3D_FRAME_RATE')
    if vkd3d_frame_rate:
        env['VKD3D_FRAME_RATE'] = vkd3d_frame_rate
    if vkd3d_feature_level is not None:
        require(rhi == 'd3d12',
                '--vkd3d-feature-level requires the D3D12 RHI')
        require(vkd3d_feature_level in SUPPORTED_VKD3D_FEATURE_LEVELS,
                'Unsupported VKD3D feature level: ' + vkd3d_feature_level)
        env['VKD3D_FEATURE_LEVEL'] = vkd3d_feature_level
    if vkd3d_shader_model is not None:
        require(rhi == 'd3d12',
                '--vkd3d-shader-model requires the D3D12 RHI')
        require(vkd3d_shader_model in SUPPORTED_VKD3D_SHADER_MODELS,
                'Unsupported VKD3D shader model: ' + vkd3d_shader_model)
        env['VKD3D_SHADER_MODEL'] = vkd3d_shader_model
    manifest = runtime_prefix / '.vkmt/gpu-cache/MANIFEST.tsv'
    if manifest.is_file():
        generation = next((line.split('\t', 1)[1] for line in manifest.read_text().splitlines()
                           if line.startswith('generation\t')), '')
        cache = runtime_prefix / '.vkmt/gpu-cache' / generation
        require(generation.startswith('v2-') and cache.is_dir(),
                'Invalid VKMT GPU cache manifest')
        env.update({
            'DXVK_SHADER_CACHE': '1',
            'DXVK_SHADER_CACHE_PATH': str(cache / 'dxvk'),
            'VKD3D_SHADER_CACHE_PATH': str(cache / 'vkd3d'),
            'XDG_CACHE_HOME': str(cache / 'xdg'),
            'MTL_SHADER_CACHE_DIR': str(cache / 'metal'),
        })
        if dxmt:
            env['DXMT_SHADER_CACHE_PATH'] = str(cache / 'dxmt/shaders')
            env['DXMT_PIPELINE_CACHE_PATH'] = str(cache / 'dxmt/pipelines')
    return env


def initialize_prefix():
    PREFIX.mkdir(parents=True, exist_ok=True, mode=0o700)
    RUNTIME_HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = base_environment()
    build = build_directory()
    if not (PREFIX / 'system.reg').is_file():
        subprocess.run([str(build / 'wine'), 'wineboot', '--init'],
                       env=env, check=True)
        subprocess.run([str(build / 'server/wineserver'), '-w'], env=env, check=True)
    subprocess.run([str(DESTINATION_RUNTIME / 'scripts/stage-runtime-providers.sh'),
                    '--prefix', str(PREFIX)], env=env, check=True)


def clone_game(source):
    source = source.expanduser().resolve()
    require(source.is_dir() and (source / EDITOR_RELATIVE).is_file(),
            'Source is not a Fortnite/UEFN installation: ' + str(source))
    if GAME.exists():
        require((GAME / EDITOR_RELATIVE).is_file(),
                'Native UEFN destination is incomplete; it was preserved')
        print('Native UEFN game files already exist; no files overwritten.')
        return False
    GAME.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.uefn-native-install-', dir=GAME.parent) as tmp:
        staged = Path(tmp) / 'Fortnite'
        subprocess.run(['/bin/cp', '-cR', str(source), str(staged)], check=True)
        require((staged / EDITOR_RELATIVE).is_file(), 'APFS clone is incomplete')
        staged.rename(GAME)
    return True


def write_receipt(source):
    receipt = {
        'schema_version': 1,
        'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'target': 'macOS 26.6+',
        'runtime': str(DESTINATION_RUNTIME),
        'prefix': str(PREFIX),
        'source_game': str(source.expanduser().resolve()),
        'editor_sha256': sha256(GAME / EDITOR_RELATIVE),
        'graphics_provider_sha256': D3D12_PROVIDER_FILES,
    }
    target = PREFIX / '.vkmt/uefn-macos26.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(receipt, indent=2) + '\n')


def prepare(source, dry_run):
    host_check()
    provider_check()
    if dry_run:
        print('Would initialize ' + str(PREFIX))
        print('Would stage verified FEX and macOS D3D12 providers')
        print('Would APFS-clone ' + str(source) + ' to ' + str(GAME))
        return
    initialize_prefix()
    stage_graphics_provider(PREFIX)
    cloned = clone_game(source)
    if cloned or not (PREFIX / '.vkmt/uefn-macos26.json').is_file():
        write_receipt(source)
    check()


def check(cpu_provider_dir=None, rhi='d3d12', rhi_provider_dir=None):
    host_check()
    provider_check()
    check_rhi_provider(rhi, rhi_provider_dir)
    require((PREFIX / 'system.reg').is_file(), 'Native prefix missing; run --prepare')
    system32 = PREFIX / 'drive_c/windows/system32'
    if cpu_provider_dir is None:
        for name, expected in CPU_PROVIDERS.items():
            require(sha256(system32 / name) == expected, 'FEX provider mismatch: ' + name)
    else:
        for path in resolve_cpu_providers(cpu_provider_dir).values():
            require(path.is_file(), 'Candidate provider missing: ' + str(path))
    for name in ('d3d12.dll', 'd3d12core.dll', 'dxgi.dll'):
        require(sha256(system32 / name) == D3D12_PROVIDER_FILES[name],
                'Staged D3D12 provider mismatch: ' + name)
    require((GAME / EDITOR_RELATIVE).is_file(), 'UEFN game files missing; run --prepare')
    receipt_path = PREFIX / '.vkmt/uefn-macos26.json'
    require(receipt_path.is_file(), 'Native UEFN receipt missing; run --prepare')
    receipt = json.loads(receipt_path.read_text())
    require(receipt.get('schema_version') == 1 and
            receipt.get('target') == 'macOS 26.6+', 'Native UEFN receipt mismatch')
    require(receipt.get('editor_sha256') == sha256(GAME / EDITOR_RELATIVE),
            'Native UEFN executable changed after preparation')
    require(receipt.get('graphics_provider_sha256') == D3D12_PROVIDER_FILES,
            'Native UEFN graphics receipt mismatch')
    print('macOS 26 native UEFN files and providers verified.')


def launch(dry_run, provider_dir=None, rhi='d3d12', retry_d3d11=False,
           sm5=False, force_disable_sm6=False, vkd3d_feature_level=None,
           vkd3d_shader_model=None, rhi_provider_dir=None,
           disable_cef_gpu=False, metal_shader_shim=None, dxmt=False,
           dxmt_provider_dir=None, d3d11_flag='d3d11'):
    require(not dxmt or (rhi == 'd3d11' and not retry_d3d11),
            'DXMT is an explicit D3D11-only launch variant')
    require(not dxmt or rhi_provider_dir is None,
            '--dxmt cannot be combined with --rhi-provider-dir')
    require(dxmt or dxmt_provider_dir is None,
            '--dxmt-provider-dir requires --dxmt')
    dxmt_paths = None
    if dxmt:
        dxmt_paths = check_dxmt_provider(dxmt_provider_dir)
        rhi_provider_dir = dxmt_paths['d3d11.dll'].parent
    check(provider_dir, rhi, rhi_provider_dir)
    if metal_shader_shim is not None:
        metal_shader_shim = metal_shader_shim.expanduser().resolve()
        require(rhi == 'd3d12' and not retry_d3d11,
                'The Metal shader shim requires a D3D12-only candidate launch')
        require(metal_shader_shim.is_file(), 'Metal shader shim missing')
    if vkd3d_feature_level is not None:
        require(rhi == 'd3d12',
                '--vkd3d-feature-level requires the D3D12 RHI')
        require(vkd3d_feature_level in SUPPORTED_VKD3D_FEATURE_LEVELS,
                'Unsupported VKD3D feature level: ' + vkd3d_feature_level)
    if vkd3d_shader_model is not None:
        require(rhi == 'd3d12',
                '--vkd3d-shader-model requires the D3D12 RHI')
        require(vkd3d_shader_model in SUPPORTED_VKD3D_SHADER_MODELS,
                'Unsupported VKD3D shader model: ' + vkd3d_shader_model)
    build = build_directory()
    providers = resolve_cpu_providers(provider_dir)
    preview_command = editor_command(
        build, rhi=rhi, sm5=sm5, force_disable_sm6=force_disable_sm6,
        disable_cef_gpu=disable_cef_gpu, d3d11_flag=d3d11_flag)
    print('+ ' + shlex.join(preview_command))
    if dry_run:
        if provider_dir is not None:
            print('Would clone the native prefix and stage CPU providers from ' +
                  str(provider_dir.expanduser().resolve()))
        if rhi_provider_dir is not None:
            print('Would stage RHI providers from ' +
                  str(rhi_provider_dir.expanduser().resolve()))
        if metal_shader_shim is not None:
            print('Would load candidate Metal shader shim: ' + str(metal_shader_shim))
        if dxmt_provider_dir is not None:
            print('Would clone the Wine build and stage DXMT from ' +
                  str(dxmt_provider_dir.expanduser().resolve()))
        return 0
    logs_root = Path(LOG_ROOT)
    if not logs_root.is_dir():
        logs_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not os.access(logs_root, os.W_OK):
        logs_root = Path(os.environ.get('UEFN_LOG_ROOT', '/tmp/uefn-for-macos-native-logs'))
        logs_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    logs = logs_root / ('native-uefn-macos26-' +
                            datetime.datetime.now().strftime('%Y%m%d-%H%M%S') +
                            '-' + str(os.getpid()))
    logs.mkdir(mode=0o700)
    print('Launching UEFN. Logs: ' + str(logs), flush=True)
    started = datetime.datetime.now(datetime.timezone.utc)
    use_candidate_prefix = (
        provider_dir is not None or rhi_provider_dir is not None or
        rhi == 'd3d11' or metal_shader_shim is not None)
    launch_context = {
        'schema_version': 1,
        'openssl_ia32cap': base_environment().get('OPENSSL_ia32cap'),
        'prefix_mode': ('candidate-clone' if use_candidate_prefix else
                        'installed'),
        'default_rhi': rhi,
        'd3d11_selector': d3d11_flag if rhi == 'd3d11' else None,
        'd3d11_translation': ('dxmt-metal' if dxmt else
                              ('dxvk-vulkan-metal' if rhi == 'd3d11' else None)),
        'retry_d3d11_on_sm6': bool(retry_d3d11),
        'sm5': bool(sm5),
        'force_disable_sm6': bool(force_disable_sm6),
        'disable_cef_gpu': bool(disable_cef_gpu),
        'metal_shader_shim': str(metal_shader_shim) if metal_shader_shim else None,
        'metal_shader_shim_sha256': sha256(metal_shader_shim) if metal_shader_shim else None,
        'moltenvk_sha256': sha256(PROVIDER / 'libMoltenVK.dylib'),
        'vkd3d_feature_level': vkd3d_feature_level,
        'vkd3d_shader_model': vkd3d_shader_model,
        'rhi_provider_source': {
            name: str(path) for name, path in
            check_rhi_provider(rhi, rhi_provider_dir).items()
        },
        'rhi_provider_sha256': {
            name: sha256(path) for name, path in
            check_rhi_provider(rhi, rhi_provider_dir).items()
        },
        'cpu_provider_sha256': {
            name: sha256(path) for name, path in providers.items()
        },
        'cpu_provider_source': {
            name: str(path) for name, path in providers.items()
        },
    }
    if dxmt:
        launch_context['dxmt_runtime_sha256'] = {
            name: sha256(path) for name, path in dxmt_paths.items()
        }
        launch_context['dxmt_provider_root'] = str(
            dxmt_paths['d3d11.dll'].parent.parent)
    (logs / 'launch-context.json').write_text(
        json.dumps(launch_context, indent=2) + '\n')
    launch_attempts = []
    result = None
    interrupted = False
    attempt_order = [rhi]
    if retry_d3d11 and rhi == 'd3d12':
        attempt_order.append('d3d11')

    with staged_dxmt_wine_build(
            dxmt_paths, dxmt_provider_dir is not None) as build, \
            staged_cpu_provider_prefix(
                providers, use_candidate_prefix) as runtime_prefix:
        launch_context['wine_build'] = str(build)
        launch_context['runtime_prefix'] = str(runtime_prefix)
        (logs / 'launch-context.json').write_text(
            json.dumps(launch_context, indent=2) + '\n')
        runtime_game = (runtime_prefix / GAME.relative_to(PREFIX)
                        if use_candidate_prefix else GAME)
        if use_candidate_prefix:
            try:
                runtime_game = bypass_candidate_crash_reporter_purecall_dialog(
                    runtime_prefix)
            except RuntimeError as error:
                print('Warning: runtime crash-reporter patch skipped: ' +
                      str(error), file=sys.stderr)
        try:
            for attempt_index, attempt_rhi in enumerate(attempt_order, 1):
                attempt_provider_dir = (
                    rhi_provider_dir if attempt_rhi == rhi else None)
                stage_graphics_provider(
                    runtime_prefix, attempt_rhi, attempt_provider_dir)
                if dxmt:
                    stage_dxmt_bridge(runtime_prefix, dxmt_paths)
                if disable_cef_gpu:
                    stage_cef_gpu_config(runtime_prefix)
                env = base_environment(
                    attempt_rhi,
                    vkd3d_feature_level if attempt_rhi == 'd3d12' else None,
                    vkd3d_shader_model if attempt_rhi == 'd3d12' else None,
                    runtime_prefix, dxmt=dxmt,
                    dxmt_provider_dir=(dxmt_paths['d3d11.dll'].parent.parent
                                       if dxmt_provider_dir is not None else None),
                    build=build)
                if use_candidate_prefix:
                    env['WINEDLLOVERRIDES'] += ';vcruntime140=n,b'
                if dxmt:
                    env['WINEDLLOVERRIDES'] += ';winemetal=n,b'
                if metal_shader_shim is not None:
                    env['DYLD_INSERT_LIBRARIES'] = str(metal_shader_shim)
                command = editor_command(
                    build, runtime_game, rhi=attempt_rhi, sm5=sm5,
                    force_disable_sm6=force_disable_sm6,
                    disable_cef_gpu=disable_cef_gpu,
                    d3d11_flag=d3d11_flag)
                attempt_started = datetime.datetime.now(datetime.timezone.utc)
                launcher_log = logs / 'launcher.log'
                prior_log_size = launcher_log.stat().st_size if launcher_log.is_file() else 0
                launch_attempts.append({
                    'attempt': attempt_index,
                    'rhi': attempt_rhi,
                    'command': command,
                    'runtime_environment': evidence_environment(env),
                    'started_utc': attempt_started.isoformat(),
                })
                with (logs / 'launcher.log').open('a') as output:
                    output.write('\n===== launch attempt #' +
                                 str(attempt_index) + ' (' + attempt_rhi + ') =====\n')
                    try:
                        result = subprocess.run(
                            command, cwd=runtime_game / EDITOR_RELATIVE.parent, env=env,
                            stdout=output, stderr=subprocess.STDOUT)
                    except KeyboardInterrupt:
                        interrupted = True
                        result = subprocess.CompletedProcess(command, 130)
                attempt_log = _read_launcher_tail(launcher_log, prior_log_size)
                d3d12_unsupported = (
                    attempt_rhi == 'd3d12' and _is_d3d12_unsupported(attempt_log)
                )
                launch_attempts[-1]['d3d12_unsupported'] = d3d12_unsupported
                launch_attempts[-1]['finished_utc'] = (
                    datetime.datetime.now(datetime.timezone.utc).isoformat())
                launch_attempts[-1]['launcher_exit_code'] = result.returncode
                maybe_copy_editor_log(runtime_prefix, logs, attempt_started)
                if interrupted:
                    break
                if d3d12_unsupported and attempt_rhi == 'd3d12' and retry_d3d11:
                    continue
                if result.returncode == 0:
                    break
                if attempt_rhi == 'd3d11':
                    break
                if not retry_d3d11:
                    break
        finally:
            if use_candidate_prefix and 'env' in locals():
                stop_candidate_wine(build, env)
    (logs / 'launcher-exit-code.txt').write_text(str(result.returncode) + '\n')
    startup_result = {
        'schema_version': 1,
        'target': 'macOS 26.6+',
        'runtime': str(DESTINATION_RUNTIME),
        'prefix': str(PREFIX),
        'command': command,
        'started_utc': started.isoformat(),
        'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'launcher_exit_code': result.returncode,
        'launcher_process_exit_zero': result.returncode == 0,
        'launcher_interrupted': interrupted,
        **launch_context,
        'launch_attempts': launch_attempts,
        'editor_startup_verified': False,
        'verification_note': (
            'The launcher exit code alone does not establish that the editor '
            'opened, rendered, or remained stable. Review launcher.log and '
            'editor logs before changing editor_startup_verified.'),
    }
    (logs / 'startup-result.json').write_text(
        json.dumps(startup_result, indent=2) + '\n')
    print('UEFN exited ' + str(result.returncode) + '. Review ' + str(logs / 'launcher.log'))
    return result.returncode


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--macos', required=True, choices=('26',))
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--check', action='store_true')
    parser.add_argument('--source', type=Path, default=SOURCE_GAME)
    parser.add_argument(
        '--cpu-provider-dir', type=Path,
        help=('Launch from a temporary cloned prefix with xtajit.dll and '
              'xtajit64.dll from this directory'))
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--metal-shader-shim', type=Path,
                        help='Load a candidate-only Metal shader qualifier shim')
    parser.add_argument('--rhi', choices=SUPPORTED_RHIS, default='d3d12',
                        help='Launch editor using D3D RHI. Default: d3d12')
    parser.add_argument(
        '--dxmt', action='store_true',
        help=('Use the isolated D3D11 -> DXMT -> Metal variant. The default '
              'D3D11 provider remains DXVK.'))
    parser.add_argument(
        '--dxmt-provider-dir', type=Path,
        help=('Use an isolated DXMT provider root containing '
              'aarch64-windows and aarch64-unix. Requires --dxmt.'))
    parser.add_argument(
        '--d3d11-flag', choices=('d3d11', 'dx11'), default='d3d11',
        help='Select the equivalent Unreal D3D11 command-line spelling.')
    parser.add_argument(
        '--rhi-provider-dir', type=Path,
        help=('Launch from a temporary cloned prefix with d3d11/d3d12, '
              'd3d12core, and dxgi providers from this directory'))
    parser.add_argument(
        '--retry-d3d11',
        action='store_true',
        help=('If D3D12 fails due to a Feature Level SM6 gate, rerun once with '
              'D3D11.'))
    parser.add_argument(
        '--sm5', action='store_true',
        help='Add -sm5 to a D3D12 launch to avoid the SM6 feature-level gate.')
    parser.add_argument(
        '--force-disable-sm6', action='store_true',
        help='Add the UEFN-specific -ForceDisableSM6 D3D12 switch.')
    parser.add_argument(
        '--disable-cef-gpu', action='store_true',
        help='Disable CEF GPU acceleration for native startup compatibility.')
    parser.add_argument(
        '--vkd3d-feature-level', choices=SUPPORTED_VKD3D_FEATURE_LEVELS,
        help='Override VKD3D capability reporting for the D3D12 launch.')
    parser.add_argument(
        '--vkd3d-shader-model', choices=SUPPORTED_VKD3D_SHADER_MODELS,
        help='Override VKD3D shader-model reporting for the D3D12 launch.')
    args = parser.parse_args()
    require(args.metal_shader_shim is None or not (args.prepare or args.check),
            '--metal-shader-shim is only valid when launching UEFN')
    require(not args.dxmt or not (args.prepare or args.check),
            '--dxmt is only valid when launching UEFN')
    if args.check:
        require(args.cpu_provider_dir is None and args.rhi_provider_dir is None,
                'Provider override directories are only valid when launching UEFN')
        check()
        return 0
    if args.prepare:
        require(args.cpu_provider_dir is None and args.rhi_provider_dir is None,
                'Provider override directories are only valid when launching UEFN')
    with contextlib.nullcontext() if args.dry_run else exclusive_native_operation():
        if args.prepare:
            prepare(args.source, args.dry_run)
            return 0
        return launch(
            args.dry_run, args.cpu_provider_dir, args.rhi, args.retry_d3d11,
            args.sm5, args.force_disable_sm6, args.vkd3d_feature_level,
            args.vkd3d_shader_model, args.rhi_provider_dir,
            args.disable_cef_gpu, args.metal_shader_shim, args.dxmt,
            args.dxmt_provider_dir, args.d3d11_flag)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, KeyError,
            subprocess.CalledProcessError) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        sys.exit(1)
