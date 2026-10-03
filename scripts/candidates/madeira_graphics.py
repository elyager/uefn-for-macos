#!/usr/bin/env python3
"""Build an isolated ARM64 Madeira D3D12-to-Metal provider and shader canary.

The public converter is an iOS Mach-O. A *copy* receives macOS platform metadata
and an ad hoc local signature. This experimentally verified compatibility path
does not turn it into an Apple-supported macOS distribution. Nothing is installed
in the production Wine runtime or UEFN prefix.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import tarfile
import urllib.request


MADEIRA_PIN = '8a5c39ab26bda0ea639857e22689a6c9f4638b14'
DXMT_PIN = '35a4db11bd1bda380c5176a3bc6c1878f7192101'
CONVERTER_SHA256 = '073f903be98e973ff38f4d79f2c48d61ef938754a77b1caedda79c9f05a068c2'
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE = ROOT / '.runtime/build-inputs/madeira-candidate'
TOOLCHAIN = ROOT / '.runtime/build-inputs/vkmt-reconstruction/toolchains/llvm-mingw-20260616-ucrt-macos-universal/bin'
TLS_FIXER = ROOT / '.runtime/build-inputs/wine-sync-config-repro2/wine-11.12/tools/vkmt-fix-x18-tls.py'


def fetch(url: str, destination: Path) -> bytes:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        return destination.read_bytes()
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    destination.write_bytes(data)
    return data


def git_blob_hash(data: bytes) -> str:
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def require_arm64ec_report(report: str) -> None:
    # ARM64EC images can carry 0x8664 in their on-disk header. LLVM also reads
    # their CHPE metadata; checking the raw machine field misidentifies them.
    if not re.search(r'^Format: COFF-ARM64EC$', report, re.MULTILINE) or not re.search(
            r'^Arch: aarch64$', report, re.MULTILINE):
        raise RuntimeError('expected LLVM-verified ARM64EC PE image')


def require_arm64_macho(data: bytes) -> None:
    if len(data) < 32 or struct.unpack_from('<II', data) != (0xFEEDFACF, 0x0100000C):
        raise RuntimeError('expected a thin native ARM64 Mach-O')


def prepare(base: Path) -> None:
    tree = json.loads(fetch(
        f'https://api.github.com/repos/willfaust/Madeira/git/trees/{MADEIRA_PIN}?recursive=1',
        base / 'tree.json'))
    if tree.get('sha') != MADEIRA_PIN or tree.get('truncated'):
        raise RuntimeError('unexpected or incomplete pinned Madeira tree')
    selected = [entry for entry in tree['tree'] if entry['type'] == 'blob' and (
        entry['path'].startswith(('madeira-d3d12/', 'build/madeira-d3d12/')) or
        entry['path'] in ('build/madeira_cfg.h', '.gitmodules') or
        entry['path'].startswith('research/remote-metal/') and entry['path'].endswith('.h'))]

    def one(entry: dict) -> None:
        relative = entry['path']
        target = base / ('source' if not relative.startswith('research/') else '') / relative
        data = fetch(f'https://raw.githubusercontent.com/willfaust/Madeira/{MADEIRA_PIN}/{relative}', target)
        if git_blob_hash(data) != entry['sha']:
            raise RuntimeError(f'pinned source hash mismatch: {relative}')

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(one, selected))
    converter = fetch(
        f'https://raw.githubusercontent.com/willfaust/Madeira/{MADEIRA_PIN}/app/Madeira/d3d12/libmetalirconverter.dylib',
        base / 'libmetalirconverter-ios.dylib')
    if hashlib.sha256(converter).hexdigest() != CONVERTER_SHA256:
        raise RuntimeError('public converter does not match upstream pinned SHA256')
    archive_data = fetch(f'https://codeload.github.com/willfaust/dxmt/tar.gz/{DXMT_PIN}', base / 'dxmt.tar.gz')
    if hashlib.sha256(archive_data).hexdigest() != '662a58cb183ae73717629ae8aca62d17805ce414e03797e023b0a97f735b75dd':
        raise RuntimeError('pinned DXMT source archive does not match the verified SHA256')
    dxmt = base / 'dxmt-source'
    if not dxmt.is_dir():
        with tarfile.open(base / 'dxmt.tar.gz') as archive:
            archive.extractall(base, filter='data')
        (base / f'dxmt-{DXMT_PIN}').rename(dxmt)
    (base / 'build').mkdir(exist_ok=True)
    shutil.copy2(base / 'source/build/madeira_cfg.h', base / 'build/madeira_cfg.h')
    print(f'Pinned Madeira {MADEIRA_PIN}; DXMT {DXMT_PIN}; converter SHA256 verified')


def run(command: list[str], log: Path, env: dict[str, str] | None = None) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('w') as stream:
        stream.write(shlex.join(command) + '\n')
        stream.flush()
        completed = subprocess.run(command, stdout=stream, stderr=stream, env=env)
    if completed.returncode:
        raise RuntimeError(f'command failed ({completed.returncode}); see {log}')


def build_canary(base: Path) -> None:
    out = base / 'out'
    source = base / 'source/madeira-d3d12'
    out.mkdir(exist_ok=True)
    converter = base / 'libmetalirconverter-macos-candidate.dylib'
    run(['xcrun', 'vtool', '-set-build-version', 'macos', '15.0', '27.0', '-replace',
         '-output', str(converter), str(base / 'libmetalirconverter-ios.dylib')], out / 'converter-platform.log')
    run(['codesign', '--force', '--sign', '-', str(converter)], out / 'converter-sign.log')
    run(['clang++', '-arch', 'arm64', '-O1', '-g', '-fobjc-arc', '-Wall',
         '-DIR_PRIVATE_IMPLEMENTATION', '-DCANARY_STANDALONE',
         '-I' + str(source / 'third_party/metal-shader-converter/include'),
         '-framework', 'Foundation', '-framework', 'Metal',
         '-o', str(out / 'msc_canary'), str(source / 'tests/native/msc_canary.mm')], out / 'canary-build.log')
    run([str(out / 'msc_canary'), str(source / 'shaders'), str(converter)], out / 'msc-canary-macos-candidate.log')
    print((out / 'msc-canary-macos-candidate.log').read_text().rstrip())


MACOS_MEMORY_QUERY = '''#if TARGET_OS_IOS
#include <os/proc.h>
#else
#include <mach/mach.h>
static size_t os_proc_available_memory(void) {
    vm_statistics64_data_t info;
    mach_msg_type_number_t count = HOST_VM_INFO64_COUNT;
    mach_port_t host = mach_host_self();
    kern_return_t result = host_statistics64(host, HOST_VM_INFO64,
                                            (host_info64_t)&info, &count);
    mach_port_deallocate(mach_task_self(), host);
    if (result != KERN_SUCCESS) return 0;
    return ((size_t)info.free_count + info.inactive_count) * vm_page_size;
}
#endif'''


def adapt_macos_memory_query(text: str) -> str:
    if MACOS_MEMORY_QUERY in text:
        return text
    if text.count('#include <os/proc.h>') != 1:
        raise RuntimeError('unexpected Madeira macOS memory-query patch context')
    return text.replace('#include <os/proc.h>', MACOS_MEMORY_QUERY)


def adapt_wine_window_abi(text: str) -> str:
    # Wine 11.12 merged the client view into this three-pointer prefix. The
    # iOS fork still reads a fourth pointer, which is a RECT in this runtime.
    old = '  macdrv_view cocoa_view;\n  macdrv_view client_cocoa_view;'
    new = '  macdrv_view client_view; /* Wine 11.12 window-data prefix */'
    if new not in text:
        if text.count(old) != 1:
            raise RuntimeError('unexpected Madeira Wine window-data patch context')
        text = text.replace(old, new)
    text = text.replace('win_data->client_cocoa_view', 'win_data->client_view')
    old_call = '''    macdrv_metal_view view =
        pfn_macdrv_view_create_metal_view(win_data->client_view, (macdrv_metal_device)params->device);'''
    new_call = '''    if (!win_data) {
      fprintf(stderr, "[madeira-macos] no Wine window data for HWND %p\\n", (void *)params->hwnd);
      return STATUS_SUCCESS;
    }
    macdrv_metal_view view = win_data->client_view ?
        pfn_macdrv_view_create_metal_view(win_data->client_view, (macdrv_metal_device)params->device) : NULL;'''
    if new_call not in text:
        if text.count(old_call) != 1:
            raise RuntimeError('unexpected Madeira Wine window-view patch context')
        text = text.replace(old_call, new_call)
    create_anchor = '  struct macdrv_win_data *(*pfn_get_win_data)(HWND hwnd) = NULL;'
    create_surface = '''  /* Current Wine creates client views on demand and owns their lifetime. */
  void *(*create_surface)(HWND, macdrv_metal_layer *) =
      dlsym(RTLD_DEFAULT, "macdrv_madeira_create_metal_surface");
  void (*release_surface)(void *) = dlsym(RTLD_DEFAULT, "client_surface_release");
  if (create_surface && release_surface) {
    macdrv_metal_layer layer = NULL;
    params->ret_view = (obj_handle_t)create_surface((HWND)params->hwnd, &layer);
    params->ret_layer = (obj_handle_t)layer;
    return STATUS_SUCCESS;
  }

'''
    if create_surface not in text:
        if text.count(create_anchor) != 1:
            raise RuntimeError('unexpected Madeira Wine client-surface creation context')
        text = text.replace(create_anchor, create_surface + create_anchor)
    release_anchor = '  void (*pfn_macdrv_view_release_metal_view)(macdrv_metal_view v) = NULL;'
    release_surface = '''  if (dlsym(RTLD_DEFAULT, "macdrv_madeira_create_metal_surface")) {
    void (*release_surface)(void *) = dlsym(RTLD_DEFAULT, "client_surface_release");
    if (release_surface) release_surface((void *)params->handle);
    return STATUS_SUCCESS;
  }

'''
    if release_surface not in text:
        if text.count(release_anchor) != 1:
            raise RuntimeError('unexpected Madeira Wine client-surface release context')
        text = text.replace(release_anchor, release_surface + release_anchor)
    return text


def require_wine_window_abi() -> None:
    header = (ROOT / '.runtime/build-inputs/wine-sync-config-repro2/wine-11.12/dlls/winemac.drv/macdrv.h').read_text()
    prefix = r'struct macdrv_win_data\s*\{\s*HWND\s+hwnd;[^\n]*\n\s*macdrv_window\s+cocoa_window;\s*macdrv_view\s+client_view;'
    if not re.search(prefix, header):
        raise RuntimeError('current Wine macdrv window-data prefix differs from the adapter')


def build_source(base: Path, original: Path, filename: str, patched: str, changes: list[str]) -> Path:
    target = base / 'out' / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(patched)
    receipt = base / 'out/source-patches.json'
    records = json.loads(receipt.read_text()) if receipt.exists() else {}
    records[filename] = {'original': str(original),
                         'original_sha256': hashlib.sha256(original.read_bytes()).hexdigest(),
                         'patched_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                         'changes': changes}
    receipt.write_text(json.dumps(records, indent=2) + '\n')
    return target


def native_bridge_source(base: Path) -> Path:
    original = base / 'dxmt-source/src/winemetal/unix/winemetal_unix.c'
    # Preserve the fetched pinned archive, including after an older candidate
    # adapted its working file in place. All adaptations compile from out/.
    with tarfile.open(base / 'dxmt.tar.gz') as archive:
        member = f'dxmt-{DXMT_PIN}/src/winemetal/unix/winemetal_unix.c'
        data = archive.extractfile(member).read()
    if original.read_bytes() != data:
        original.write_bytes(data)
    require_wine_window_abi()
    return build_source(base, original, 'winemetal_unix-macos.c',
                        adapt_wine_window_abi(adapt_macos_memory_query(data.decode())),
                        ['macOS host VM available-memory query',
                         'Wine 11.12 client-surface creation and managed lifetime; guarded legacy window-data prefix'])


def d3d12_source(base: Path) -> Path:
    original = base / 'source/madeira-d3d12/src/pe/madeira_d3d12.c'
    text = original.read_text()
    release = '        if (d->gpu_event) NSObject_release(d->gpu_event);\n'
    cleanup = '        DeleteCriticalSection(&d->fence_lock); DeleteCriticalSection(&d->ring_lock);'
    if text.count(release) != 1 or text.count(cleanup) != 1:
        raise RuntimeError('unexpected Madeira GPU-event destruction patch context')
    text = text.replace(release, '').replace(cleanup,
        '        /* Heap reclamation reads the GPU timeline; release it afterwards. */\n'
        '        if (d->gpu_event) { NSObject_release(d->gpu_event); d->gpu_event = NULL_OBJECT_HANDLE; }\n' + cleanup)
    blit = 'static int exec_begin_blit(struct mad_exec *e) {\n    if (e->benc) return 1;'
    if text.count(blit) != 1:
        raise RuntimeError('unexpected Madeira pending-clear blit patch context')
    text = text.replace(blit, 'static int exec_begin_blit(struct mad_exec *e) {\n'
                       '    /* Recorded clears must precede copies, even without a draw. */\n'
                       '    while (e->npend) exec_flush_clear(e, 0);\n'
                       '    if (e->benc) return 1;')
    changes = {
        '    LONG device_lost;': '    LONG device_lost;\n    volatile LONG removed_reason; /* First observed Metal command-buffer failure. */',
        'static void mad_cb_log_error(struct mad_device *d, obj_handle_t cb) {':
            'static void mad_cb_log_error(struct mad_device *d, obj_handle_t cb) {\n'
            '    if (d) InterlockedCompareExchange(&d->removed_reason, DXGI_ERROR_DRIVER_INTERNAL_ERROR, S_OK);',
        'static UINT STDMETHODCALLTYPE device_GetNodeCount(ID3D12Device *This) { (void)This; return 1; }':
            '''static HRESULT STDMETHODCALLTYPE device_GetDeviceRemovedReason(ID3D12Device *This) {
    struct mad_device *d = (struct mad_device *)This;
    HRESULT reason = (HRESULT)InterlockedCompareExchange(&d->removed_reason, S_OK, S_OK);
    if (FAILED(reason)) return reason;
    return InterlockedCompareExchange(&d->device_lost, 0, 0) ? DXGI_ERROR_DEVICE_REMOVED : S_OK;
}
static UINT STDMETHODCALLTYPE device_GetNodeCount(ID3D12Device *This) { (void)This; return 1; }''',
        '    g_device_vtbl.GetNodeCount = (void *)device_GetNodeCount;':
            '    g_device_vtbl.GetNodeCount = (void *)device_GetNodeCount;\n'
            '    g_device_vtbl.GetDeviceRemovedReason = (void *)device_GetDeviceRemovedReason;',
        '    d->vtbl = &g_device_vtbl; d->refs = 1; d->iid = &IID_ID3D12Device; d->name = "Device";':
            '    d->vtbl = &g_device_vtbl; d->refs = 1; d->iid = &IID_ID3D12Device; d->name = "Device";\n'
            '    d->removed_reason = S_OK;',
    }
    for old, new in changes.items():
        if text.count(old) != 1:
            raise RuntimeError('unexpected Madeira device-status patch context')
        text = text.replace(old, new)
    return build_source(base, original, 'madeira_d3d12-macos.c', text,
                        ['release GPU timeline event after heap reclamation to avoid use after free',
                         'materialize pending render-target clears before blit/copy commands',
                         'GetDeviceRemovedReason reports healthy state, explicit removal, and sticky actual Metal failures'])


def m2_source(base: Path) -> Path:
    original = base / 'source/madeira-d3d12/tests/windows/m2_abi.c'
    text = original.read_text()
    signal = '        if (FAILED(ID3D12CommandQueue_Signal(queue, fence, n))) { cycles_ok = 0; break; }'
    if text.count(signal) != 1:
        raise RuntimeError('unexpected Madeira M2 asynchronous fence patch context')
    text = text.replace(signal, signal + '''
        HANDLE done = CreateEventA(NULL, FALSE, FALSE, NULL);
        HRESULT wait_hr = done ? ID3D12Fence_SetEventOnCompletion(fence, n, done) : E_FAIL;
        DWORD wait_result = SUCCEEDED(wait_hr) ? WaitForSingleObject(done, 5000) : WAIT_FAILED;
        if (done) CloseHandle(done);
        if (wait_result != WAIT_OBJECT_0) { cycles_ok = 0; break; }''')
    # A zero write mask disables every colour output; zero rasterizer enum
    # values are invalid. Supply valid D3D12 state while keeping pixel checks.
    for name in ['pd', 'cpd', 'tpd']:
        anchor = f'        D3D12_GRAPHICS_PIPELINE_STATE_DESC {name}; ZeroMemory(&{name}, sizeof {name});'
        if text.count(anchor) != 1:
            raise RuntimeError('unexpected Madeira M2 pipeline state patch context')
        text = text.replace(anchor, anchor + f'''
        {name}.SampleMask = 0xffffffffu;
        {name}.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
        {name}.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
        {name}.RasterizerState.DepthClipEnable = TRUE;
        {name}.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;''')
    text = text.replace('        cpd.DSVFormat = DXGI_FORMAT_D32_FLOAT;', '''        cpd.DSVFormat = DXGI_FORMAT_D32_FLOAT;
        cpd.DepthStencilState.DepthEnable = TRUE;
        cpd.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
        cpd.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_LESS;''')
    srv_format = '            svd.Format = DXGI_FORMAT_R8G8B8A8_UNORM;'
    if text.count(srv_format) != 1:
        raise RuntimeError('unexpected Madeira M2 texture-view patch context')
    text = text.replace(srv_format, srv_format +
                        '\n            svd.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;')
    health_checks = {
        '    CHECK(ID3D12Device_GetNodeCount(dev) == 1, "GetNodeCount reports a single node");':
            '    CHECK(ID3D12Device_GetNodeCount(dev) == 1, "GetNodeCount reports a single node");\n'
            '    CHECK(ID3D12Device_GetDeviceRemovedReason(dev) == S_OK, "new Metal-backed device reports healthy");',
        '              "bytecode that is not real DXIL fails conversion rather than rendering something (%#lx)", hr);':
            '              "bytecode that is not real DXIL fails conversion rather than rendering something (%#lx)", hr);\n'
            '        CHECK(ID3D12Device_GetDeviceRemovedReason(dev) == S_OK, "rejected shader does not remove a healthy device");',
        '    CHECK(ID3D12Device_Release(dev) == 0, "device released to zero");':
            '''    CHECK(ID3D12Device_GetDeviceRemovedReason(dev) == S_OK, "successful GPU work leaves device healthy");
    ID3D12Device5 *status_dev = NULL;
    hr = ID3D12Device_QueryInterface(dev, &IID_ID3D12Device5, (void **)&status_dev);
    CHECK(SUCCEEDED(hr) && status_dev, "device removal interface is available");
    if (status_dev) {
        ID3D12Device5_RemoveDevice(status_dev);
        CHECK(ID3D12Device_GetDeviceRemovedReason(dev) == DXGI_ERROR_DEVICE_REMOVED,
              "explicit RemoveDevice is reported instead of healthy status");
        ID3D12Device5_Release(status_dev);
    }
    CHECK(ID3D12Device_Release(dev) == 0, "device released to zero");''',
    }
    for old, new in health_checks.items():
        if text.count(old) != 1:
            raise RuntimeError('unexpected Madeira M2 device-status test context')
        text = text.replace(old, new)
    return build_source(base, original, 'm2_abi-valid.c', text,
                        ['wait for each asynchronous fence cycle with a bounded event',
                         'valid rasterizer, colour write, sample mask, cube depth and RGBA view states; pixel checks unchanged',
                         'device status checks healthy GPU work, rejected shader, and explicit removal'])


def build_m2_probe(base: Path) -> None:
    source = base / 'source/madeira-d3d12'
    run([str(TOOLCHAIN / 'x86_64-w64-mingw32-clang'), '-O1', '-I' + str(source / 'tests/windows'),
         '-o', str(base / 'out/d3d12-m2-x64.exe'), str(m2_source(base)), '-luuid', '-lole32'],
        base / 'out/d3d12-m2-x64.exe-build.log')


def native_includes(base: Path, old: Path) -> list[str]:
    dxmt = base / 'dxmt-source'
    return ['-I' + str(path) for path in [
        dxmt / 'include/native/windows', old / 'source/include/native/directx', dxmt / 'include', dxmt / 'libs',
        dxmt / 'src/airconv', dxmt / 'src/winemetal',
        old / 'build/src/airconv/darwin/libairconv.a.p', Path('/opt/homebrew/opt/llvm@15/include')]]


def native_link_args(base: Path, old: Path) -> list[str]:
    ninja = (old / 'build/build.ninja').read_text()
    line = next(line for line in ninja.splitlines()
                if line.startswith(' LINK_ARGS = -Wl,-headerpad_max_install_names -shared -Wl,-install_name,@rpath/winemetal.so'))
    return [str(base / 'out/libairconv.a') if arg == 'src/airconv/darwin/libairconv.a' else
            str(old / 'build' / arg) if arg.startswith('libs/DXBCParser') else arg
            for arg in shlex.split(line.split('=', 1)[1])]


def link_native_bridge(base: Path, old: Path) -> None:
    objects = ['winemetal_unix', 'cache', 'madeira_ir_unix', 'madeira_sm5_ia', 'madeira_ags', 'madeira_macos_bridge']
    run(['clang++', '-o', str(base / 'out/winemetal.so'),
         *[str(base / 'out' / (name + '.o')) for name in objects], *native_link_args(base, old)],
        base / 'out/winemetal-unix-link.log')


def repair_window_abi(base: Path, stage: bool = True) -> None:
    old = ROOT / '.runtime/build-inputs/dxmt-macos26'
    path = native_bridge_source(base)
    run(['clang', '-arch', 'arm64', '-O1', '-fblocks', '-x', 'objective-c', *native_includes(base, old),
         '-iquote', str(base / 'dxmt-source/src/winemetal/unix'),
         '-c', str(path), '-o', str(base / 'out/winemetal_unix.o')], base / 'out/winemetal_unix-compile.log')
    link_native_bridge(base, old)
    if stage:
        stage_provider(base, old)


def repair_runtime(base: Path) -> None:
    repair_window_abi(base, stage=False)
    source = base / 'source/madeira-d3d12'
    dxmt = base / 'dxmt-source'
    out = base / 'out'
    run([str(TOOLCHAIN / 'arm64ec-w64-mingw32-clang'), '-shared', '-O1', '-ffixed-x18', '-ffixed-x28',
         '-o', str(out / 'madeira_d3d12.dll'), str(d3d12_source(base)), str(source / 'src/pe/d3d12.def'),
         '-I' + str(source / 'src/pe'), '-I' + str(source / 'src'), '-I' + str(dxmt / 'src/winemetal'),
         '-L' + str(out), '-lwinemetal', '-luuid', '-lole32'], out / 'd3d12-link.log')
    repair_pe_tls(base)
    build_m2_probe(base)
    stage_provider(base, ROOT / '.runtime/build-inputs/dxmt-macos26')


def build_backend(base: Path, jobs: int) -> None:
    old = ROOT / '.runtime/build-inputs/dxmt-macos26'
    dxmt = base / 'dxmt-source'
    source = base / 'source/madeira-d3d12'
    out = base / 'out'
    old_build = old / 'build'
    toolchain = TOOLCHAIN
    cc = str(toolchain / 'arm64ec-w64-mingw32-clang')
    public_directx = old / 'source/include/native/directx'
    llvm = Path('/opt/homebrew/opt/llvm@15')
    for dependency in [Path(cc), public_directx / 'd3d11.h', llvm / 'include/llvm/IR/Module.h',
                       old_build / 'build.ninja']:
        if not dependency.exists():
            raise RuntimeError(f'existing dependency missing: {dependency}')
    unix_source = native_bridge_source(base)
    native_inc = native_includes(base, old)
    converter_inc = ['-I' + str(source / 'third_party/metal-shader-converter/include'),
                     '-I' + str(source / 'src')]
    pe_inc = ['-I' + str(path) for path in [dxmt / 'include', dxmt / 'libs',
                                          dxmt / 'src/airconv', dxmt / 'src/winemetal']]

    for name in ['main', 'airconv_thunks', 'winemetal_thunks', 'wmt_api_census']:
        run([cc, '-O1', '-ffixed-x18', '-ffixed-x28', *pe_inc, '-c', str(dxmt / f'src/winemetal/{name}.c'),
             '-o', str(out / f'{name}.obj')], out / f'{name}-compile.log')
    run([cc, '-shared', '-static', '-Wl,--file-alignment=4096',
         '-Wl,--out-implib=' + str(out / 'winemetal.dll.a'), '-o', str(out / 'winemetal.dll'),
         *[str(out / f'{name}.obj') for name in ['main', 'airconv_thunks', 'winemetal_thunks', 'wmt_api_census']],
         str(old / 'wine-link/libs/winecrt0/aarch64-windows/libwinecrt0.a'),
         str(old / 'wine-link/dlls/dbghelp/aarch64-windows/dbghelp.dll'),
         '-lntdll', '-lkernel32', '-luser32', '-lgdi32', '-lole32', '-luuid', '-ladvapi32'],
        out / 'winemetal-pe-link.log')
    run([str(old / 'wine-link/tools/winebuild/winebuild'), '--builtin', str(out / 'winemetal.dll')],
        out / 'winemetal-builtin.log')
    run([cc, '-shared', '-O1', '-ffixed-x18', '-ffixed-x28', '-o', str(out / 'madeira_d3d12.dll'),
         str(d3d12_source(base)), str(source / 'src/pe/d3d12.def'),
         '-I' + str(source / 'src/pe'), '-I' + str(source / 'src'),
         '-I' + str(dxmt / 'src/winemetal'), '-L' + str(out), '-lwinemetal', '-luuid', '-lole32'],
        out / 'd3d12-link.log')
    repair_pe_tls(base)
    for name in ['winemetal_unix', 'cache']:
        run(['clang', '-arch', 'arm64', '-O1', '-fblocks', '-x', 'objective-c', *native_inc,
             '-iquote', str(dxmt / 'src/winemetal/unix'),
             '-c', str(unix_source if name == 'winemetal_unix' else dxmt / f'src/winemetal/unix/{name}.c'),
             '-o', str(out / f'{name}.o')],
            out / f'{name}-compile.log')
    run(['clang++', '-arch', 'arm64', '-O1', '-std=c++20', '-fobjc-arc', '-x', 'objective-c++',
         '-DMADEIRA_IR_HOST_TEST', *converter_inc, *native_inc, '-c',
         str(source / 'src/unix/madeira_ir_unix.mm'), '-o', str(out / 'madeira_ir_unix.o')],
        out / 'ir-compile.log')
    for name in ['madeira_sm5_ia', 'madeira_ags']:
        run(['clang++', '-arch', 'arm64', '-O1', '-std=c++20', '-Wno-extern-c-compat',
             *converter_inc, *native_inc, '-c', str(source / f'src/unix/{name}.cpp'),
             '-o', str(out / f'{name}.o')], out / f'{name}-compile.log')
    run(['clang', '-arch', 'arm64', '-O1', '-c', str(ROOT / 'native/macos26/madeira_macos_bridge.c'),
         '-o', str(out / 'madeira_macos_bridge.o')], out / 'macos-shim-compile.log')

    # Rebuild the matching AIR compiler, reusing only the installed LLVM and
    # public DirectX headers. Its extended structs differ from our earlier DXMT.
    section = (dxmt / 'src/airconv/meson.build').read_text().split('airconv_src = files([', 1)[1].split('])', 1)[0]
    air_sources = re.findall("'([^']+\\.cpp)'", section)
    air_out = out / 'airconv'
    air_out.mkdir(exist_ok=True)

    def compile_air(relative: str) -> Path:
        obj = air_out / (relative.replace('/', '_') + '.o')
        run(['clang++', '-arch', 'arm64', '-O1', '-std=c++20', '-fno-exceptions', '-fno-rtti',
             '-Wno-extern-c-compat', *native_inc, '-c', str(dxmt / 'src/airconv' / relative), '-o', str(obj)],
            air_out / (relative.replace('/', '_') + '.log'))
        return obj

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as executor:
        air_objects = list(executor.map(compile_air, air_sources))
    run(['ar', 'rcs', str(out / 'libairconv.a'), *map(str, air_objects)], out / 'air-archive.log')
    link_args = native_link_args(base, old)
    link_native_bridge(base, old)
    run(['clang++', '-arch', 'arm64', '-O1', '-std=c++20', '-x', 'objective-c++',
         '-I' + str(source / 'src'), '-I' + str(source / 'tests/windows'), '-c',
         str(source / 'tests/native/ir_roundtrip.mm'), '-o', str(out / 'ir_roundtrip.o')],
        out / 'ir-roundtrip-build.log')
    llvm_link_args = link_args[link_args.index('-lm'):]
    run(['clang++', '-arch', 'arm64', '-o', str(out / 'ir_roundtrip'),
         *[str(out / (name + '.o')) for name in ['ir_roundtrip', 'madeira_ir_unix', 'madeira_sm5_ia', 'madeira_ags']],
         str(out / 'libairconv.a'), str(old_build / 'libs/DXBCParser/libDXBCParserNative.a'),
         '-framework', 'Foundation', *llvm_link_args], out / 'ir-roundtrip-link.log')
    docs = base / 'runtime-data'
    docs.mkdir(exist_ok=True)
    run([str(out / 'ir_roundtrip')], out / 'ir-roundtrip.log', env={
        **os.environ, 'MADEIRA_MSC_DYLIB': str(base / 'libmetalirconverter-macos-candidate.dylib'),
        'MADEIRA_DOCS_DIR': str(docs), 'MADEIRA_D3D12_DXIL_CACHE': '0'})
    for name, relative in [('d3d12-m2-x64.exe', 'm2_abi.c'), ('d3d12-vfetch-x64.exe', 'vfetch_test.c'),
                           ('d3d12-cube-x64.exe', 'cube_window.c')]:
        run([str(toolchain / 'x86_64-w64-mingw32-clang'), '-O1', '-I' + str(source / 'tests/windows'),
             '-o', str(out / name), str(m2_source(base) if relative == 'm2_abi.c' else source / 'tests/windows' / relative),
             '-luuid', '-lole32'],
            out / (name + '-build.log'))
    stage_provider(base, old)


def repair_pe_tls(base: Path) -> None:
    if not TLS_FIXER.is_file():
        raise RuntimeError(f'existing VKMT TLS post-link fixer missing: {TLS_FIXER}')
    images = [base / 'out' / name for name in ['winemetal.dll', 'madeira_d3d12.dll']]
    run(['python3', str(TLS_FIXER), *map(str, images)], base / 'out/pe-tls-fix.log')
    for image in images:
        disassembly = subprocess.check_output([str(TOOLCHAIN / 'llvm-objdump'), '-d',
                                              '--no-show-raw-insn', str(image)], text=True)
        if re.search(r'\[x18[,\]]', disassembly):
            raise RuntimeError(f'VKMT-incompatible x18 TLS operands remain: {image}')


def stage_provider(base: Path, old: Path) -> None:
    provider = base / 'provider'
    windows = provider / 'aarch64-windows'
    unix = provider / 'aarch64-unix'
    windows.mkdir(parents=True, exist_ok=True)
    unix.mkdir(parents=True, exist_ok=True)
    for name in ['winemetal.dll', 'madeira_d3d12.dll']:
        shutil.copy2(base / 'out' / name, windows / name)
    shutil.copy2(base / 'out/madeira_d3d12.dll', windows / 'd3d12.dll')
    shutil.copy2(old / 'provider/aarch64-windows/dxgi.dll', windows / 'dxgi.dll')
    run(['python3', str(TLS_FIXER), str(windows / 'dxgi.dll')], base / 'out/dxgi-tls-fix.log')
    shutil.copy2(base / 'out/winemetal.so', unix / 'winemetal.so')
    shutil.copy2(base / 'libmetalirconverter-macos-candidate.dylib', unix / 'libmetalirconverter.dylib')
    unwind = unix / 'libunwind.1.dylib'
    # Homebrew's library mode is read-only; detach our previous copy on rebuild.
    if unwind.exists():
        unwind.unlink()
    shutil.copy2('/opt/homebrew/opt/llvm@15/lib/libunwind.1.dylib', unwind)
    run(['install_name_tool', '-change', '/opt/homebrew/opt/llvm@15/lib/libunwind.1.dylib',
         '@rpath/libunwind.1.dylib', str(unix / 'winemetal.so')], base / 'out/libunwind-rebase.log')
    # Wine's build tree stores these modules in sibling DLL directories. Rpaths
    # remain available when macOS strips DYLD_LIBRARY_PATH at a launch boundary.
    run(['install_name_tool', '-add_rpath', '@loader_path/../winemac.drv',
         '-add_rpath', '@loader_path/../ntdll', '-add_rpath', '@loader_path/../win32u',
         str(unix / 'winemetal.so')], base / 'out/wine-module-rpaths.log')
    run(['codesign', '--force', '--sign', '-', str(unix / 'winemetal.so')], base / 'out/bridge-sign.log')
    for name in ['d3d12-m2-x64.exe', 'd3d12-vfetch-x64.exe', 'd3d12-cube-x64.exe']:
        shutil.copy2(base / 'out' / name, provider / name)
    for path in windows.glob('*.dll'):
        readobj = TOOLCHAIN / 'llvm-readobj'
        report = subprocess.check_output([str(readobj), '--file-header', '--coff-load-config', str(path)], text=True)
        require_arm64ec_report(report)
        disassembly = subprocess.check_output([str(TOOLCHAIN / 'llvm-objdump'), '-d',
                                              '--no-show-raw-insn', str(path)], text=True)
        if re.search(r'\[x18[,\]]', disassembly):
            raise RuntimeError(f'VKMT-incompatible x18 TLS operands remain: {path}')
    for path in unix.iterdir():
        require_arm64_macho(path.read_bytes())
    manifest = {
        'experimental': True, 'madeira_revision': MADEIRA_PIN, 'dxmt_bridge_revision': DXMT_PIN,
        'architecture': 'ARM64EC PE + ARM64 Mach-O', 'graphics_path': 'D3D12 -> Madeira -> Metal',
        'architecture_verified': 'LLVM readobj COFF-ARM64EC + aarch64; ARM64 Mach-O headers',
        'source_patches': json.loads((base / 'out/source-patches.json').read_text()),
        'pe_tls_abi': {'teb_register': 'x28', 'post_link_fixer': str(TLS_FIXER),
                       'fixer_sha256': hashlib.sha256(TLS_FIXER.read_bytes()).hexdigest()},
        'native_wine_rpaths': ['@loader_path', '@loader_path/../winemac.drv',
                              '@loader_path/../ntdll', '@loader_path/../win32u'],
        'converter': {'public_ios_original_sha256': CONVERTER_SHA256,
                      'adaptation': 'candidate-only LC_BUILD_VERSION macOS 15.0, SDK 27.0; ad hoc local signature'},
        'dxgi': {'source': str(old / 'provider/aarch64-windows/dxgi.dll'),
                 'role': 'existing native DXMT factory, candidate-only VKMT TLS rewrite; Madeira implements IMTLDXGIDevice/swapchain'},
        'd3d12core': 'absent; Madeira handles device creation and refuses Agility SDK layering',
        'environment': {'MADEIRA_MSC_DYLIB': str(unix / 'libmetalirconverter.dylib'),
                        'MADEIRA_DOCS_DIR': str(base / 'runtime-data'),
                        'WINEDLLOVERRIDES': 'd3d12,dxgi,winemetal=n,b;madeira_d3d12=n;d3d12core=',
                        'MADEIRA_FRAME_STATS': '0'},
        'files': {str(path.relative_to(provider)): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in provider.rglob('*') if path.is_file() and path != provider / 'manifest.json'}}
    (provider / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Isolated provider staged: {provider}')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['prepare', 'canary', 'backend', 'm2-probe', 'repair-pe-tls', 'repair-window-abi', 'repair-runtime', 'all'])
    parser.add_argument('--base', type=Path, default=DEFAULT_BASE)
    parser.add_argument('--jobs', type=int, default=2, choices=[1, 2])
    options = parser.parse_args()
    base = options.base.resolve()
    base.mkdir(parents=True, exist_ok=True)
    if options.operation in ['prepare', 'all']:
        prepare(base)
    if options.operation in ['canary', 'all']:
        build_canary(base)
    if options.operation in ['backend', 'all']:
        build_backend(base, options.jobs)
    if options.operation == 'repair-pe-tls':
        repair_pe_tls(base)
        stage_provider(base, ROOT / '.runtime/build-inputs/dxmt-macos26')
    if options.operation == 'repair-window-abi':
        repair_window_abi(base)
    if options.operation == 'repair-runtime':
        repair_runtime(base)
    if options.operation == 'm2-probe':
        build_m2_probe(base)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
