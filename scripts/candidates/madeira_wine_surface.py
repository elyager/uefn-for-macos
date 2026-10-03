#!/usr/bin/env python3
"""Build isolated native Wine 11.12 client-surface exports for Madeira.

Rebuilds win32u/winemac from the matched source, reuses only verified native
ntdll and generated headers/tools, and leaves every active runtime untouched.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess

from scripts.candidates.madeira_wine import INPUT, ROOT, TOOLS, clone, digest, require

RUNTIME = ROOT / '.runtime/build-inputs/madeira-wine-20261003/runtime'
WINDOW = Path('dlls/winemac.drv/window.c')
HEADER = Path('include/wine/gdi_driver.h')
LOCK_SOURCE = Path('dlls/win32u/sysparams.c')
LOCK_HEADER = Path('dlls/win32u/win32u_private.h')
CLASS_SOURCE = Path('dlls/win32u/class.c')
THREAD_HEADER = Path('dlls/win32u/ntuser_private.h')
ANCHOR = '/**********************************************************************\n *              SetDesktopWindow   (MACDRV.@)'
HELPER = '''/* Madeira uses Wine's registered client surface even for hidden HWNDs.
 * The returned initial reference belongs to the caller. client_surface_release
 * detaches the view and destroys its Metal swapchain when that reference dies. */
DECLSPEC_EXPORT struct client_surface *macdrv_madeira_create_metal_surface(HWND hwnd,
                                                                         macdrv_metal_layer *layer)
{
    struct client_surface *client;
    struct macdrv_client_surface *surface;

    if (!layer) return NULL;
    *layer = NULL;
    if (!(client = macdrv_CreateClientSurface(hwnd, 0))) return NULL;
    surface = impl_from_client_surface(client);
    if (!macdrv_client_surface_acquire_metal_swapchain(surface))
    {
        client_surface_release(client);
        return NULL;
    }
    add_window_client_surface(hwnd, client);
    if (!(*layer = macdrv_swapchain_get_layer(surface->metal_swapchain)))
    {
        client_surface_release(client);
        return NULL;
    }
    return client;
}

'''


def patch_source(window, header):
    require(window.count(ANCHOR) == 1, 'Unexpected native Wine surface helper anchor')
    require('macdrv_madeira_create_metal_surface' not in window, 'Surface helper already exists')
    declaration = 'W32KAPI void detach_client_surfaces( HWND hwnd );'
    require(header.count(declaration) == 1, 'Unexpected Wine client surface header')
    return window.replace(ANCHOR, HELPER + ANCHOR), header.replace(declaration,
        declaration + '\nW32KAPI void add_window_client_surface( HWND hwnd, struct client_surface *surface );')


def complete_lock_helpers(source, header):
    """Complete the packaged driver.c's existing unlock-around-load patch."""
    anchor = 'void user_check_not_lock(void)\n'
    declaration = 'extern void user_unlock(void);'
    require(source.count(anchor) == 1 and 'unsigned int user_unlock_all(void)' not in source,
            'Unexpected native USER lock helper context')
    require(header.count(declaration) == 1, 'Unexpected native USER lock declaration')
    helpers = '''/* Complete the existing driver-load wrapper without dropping recursive locks. */
unsigned int user_unlock_all(void)
{
    unsigned int count = user_lock_thread == GetCurrentThreadId() ? user_lock_rec : 0;
    unsigned int i;
    for (i = 0; i < count; ++i) user_unlock();
    return count;
}

void user_relock(unsigned int count)
{
    unsigned int i;
    for (i = 0; i < count; ++i) user_lock();
}

'''
    return source.replace(anchor, helpers + anchor), header.replace(declaration,
        declaration + '\nextern unsigned int user_unlock_all(void);\nextern void user_relock(unsigned int count);')


def complete_class_guard(source, header):
    """Restore the baseline native binary's omitted recursive-class guard."""
    old = '''    static pthread_once_t init_once = PTHREAD_ONCE_INIT;
    pthread_once( &init_once, register_builtins );'''
    new = '''    static pthread_once_t init_once = PTHREAD_ONCE_INIT;
    struct user_thread_info *thread_info = get_user_thread_info();
    if (!user32_module || thread_info->registering_builtin_classes) return;
    thread_info->registering_builtin_classes = TRUE;
    pthread_once( &init_once, register_builtins );
    thread_info->registering_builtin_classes = FALSE;'''
    field = '    struct ntuser_thread_info    *client_info;            /* Data shared with client */'
    require(source.count(old) == 1 and header.count(field) == 1,
            'Unexpected native builtin-class recursion context')
    return source.replace(old, new), header.replace(field, field +
        '\n    BOOL                          registering_builtin_classes; /* recursive builtin registration */')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--resume', action='store_true', help='Resume only this verified partial source build')
    args = parser.parse_args(argv)
    output = args.output.expanduser().resolve()
    require(output.is_dir() if args.resume else not output.exists(),
            'Resume requires an existing private build; otherwise use a new output')
    require(args.jobs > 0, 'Build jobs must be positive')
    guard = json.loads((RUNTIME.parent / 'manifest.json').read_text())
    require(digest(RUNTIME / 'dlls/ntdll/ntdll.so') == guard['unix_ntdll_sha256'],
            'Changed native Wine ntdll input')
    require(digest(RUNTIME / 'dlls/ntdll/aarch64-windows/ntdll.dll') == guard['dll_sha256'],
            'Changed ARM64X guard input')
    if not args.resume:
        output.mkdir(mode=0o700, parents=True)
    source = output / 'wine-11.12'
    original = INPUT / 'wine-11.12'
    if not args.resume:
        clone(original, source)
    paths = (WINDOW, HEADER, LOCK_SOURCE, LOCK_HEADER, CLASS_SOURCE, THREAD_HEADER)
    old = {str(path): digest(original / path) for path in paths}
    patched = patch_source((original / WINDOW).read_text(), (original / HEADER).read_text())
    patched += complete_lock_helpers((original / LOCK_SOURCE).read_text(), (original / LOCK_HEADER).read_text())
    patched += complete_class_guard((original / CLASS_SOURCE).read_text(), (original / THREAD_HEADER).read_text())
    for path, content in zip(paths, patched):
        target = source / path
        require(target.read_text() in ((original / path).read_text(), content),
                'Changed private source input: ' + str(path))
        if target.read_text() != content:
            target.write_text(content)
    build = output / 'build'
    if not args.resume:
        build.mkdir()
        clone(INPUT / 'build/include', build / 'include')
    for tool in TOOLS:
        target = build / 'tools' / tool
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(INPUT / 'build/tools' / tool, target)
    config = (INPUT / 'makefile-config').read_text().replace(str(INPUT / 'wine-11.12'), str(source))
    native_headers = ROOT / '.runtime/build-inputs/FEX-2607-vkmt-reconstructed-baseline/External/Vulkan-Headers/include'
    config = re.sub(r'^CC = .*$', 'CC = /usr/bin/clang -std=gnu23 -arch arm64', config, flags=re.M)
    config = re.sub(r'^CPPFLAGS = .*$', 'CPPFLAGS = -I' + str(native_headers), config, flags=re.M)
    config = re.sub(r'^LDFLAGS = .*$', 'LDFLAGS = -L' + str(RUNTIME / 'dlls/win32u'), config, flags=re.M)
    config = re.sub(r'^FONTCONFIG_CFLAGS = .*$', 'FONTCONFIG_CFLAGS = -I/opt/homebrew/opt/fontconfig/include', config, flags=re.M)
    config_path = output / 'makefile-config'
    config_path.write_text(config)
    subprocess.run([str(build / 'tools/makedep'), '-C', '-i' + str(config_path)], cwd=build, check=True)
    native_ntdll = build / 'dlls/ntdll/ntdll.so'
    native_ntdll.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUNTIME / 'dlls/ntdll/ntdll.so', native_ntdll)
    command = ['make', '-j' + str(args.jobs)]
    for target in ['tools/' + tool for tool in TOOLS] + [str(native_ntdll.relative_to(build)),
                                                       'Makefile', 'config.status', 'include/config.h']:
        command += ['-o', target]
    command += ['dlls/win32u/win32u.so', 'dlls/winemac.drv/winemac.so']
    log_path = output / 'build.log'
    if log_path.exists():
        log_path.rename(output / ('build-attempt-' + str(len(list(output.glob('build-attempt-*.log'))) + 1) + '.log'))
    with log_path.open('w') as log:
        subprocess.run(command, cwd=build, stdout=log, stderr=subprocess.STDOUT, check=True)
    modules = ('dlls/win32u/win32u.so', 'dlls/winemac.drv/winemac.so')
    for relative in modules:
        subprocess.run(['/usr/bin/lipo', build / relative, '-verify_arch', 'arm64'], check=True)
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', build / relative], check=True)
    symbols = subprocess.check_output(['/usr/bin/nm', '-g', build / modules[1]], text=True)
    require('_macdrv_madeira_create_metal_surface' in symbols, 'Native surface creation export absent')
    symbols = subprocess.check_output(['/usr/bin/nm', '-g', build / modules[0]], text=True)
    require('_add_window_client_surface' in symbols, 'Native surface registration export absent')
    manifest = dict(schema_version=1, wine_version='11.12',
                    scope='Native ARM64 win32u/winemac client-surface exports only',
                    source_input=str(INPUT / 'wine-11.12'),
                    source_patches={str(path): dict(original_sha256=old[str(path)],
                                                  patched_sha256=digest(source / path))
                                    for path in paths},
                    object_reuse='none; every win32u/winemac object rebuilt',
                    reused_ntdll_sha256=digest(native_ntdll),
                    source_base_manifest_sha256=digest(INPUT / 'manifest.json'),
                    native_compiler_sha256=digest(Path('/usr/bin/clang').resolve()),
                    native_compiler_version=subprocess.check_output(['/usr/bin/clang', '--version'], text=True),
                    generated_config_sha256=digest(build / 'include/config.h'),
                    build_tools={tool: digest(build / 'tools' / tool) for tool in TOOLS},
                    surface_api='Wine11.12 registered client_surface initial-reference ownership',
                    native_modules={relative: dict(path=str(build / relative), sha256=digest(build / relative),
                                                  baseline_sha256=digest(RUNTIME / relative))
                                    for relative in modules},
                    lifetime='caller owns initial client_surface ref; Wine list tracks HWND resize/detach; release via client_surface_release',
                    build_command=command)
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
