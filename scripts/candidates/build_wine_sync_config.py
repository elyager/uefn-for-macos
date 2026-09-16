#!/usr/bin/env python3
"""Build an isolated ARM64X ntdll with process-start synchronization options.

Reuses the release's native build tools and generated headers. Only the Windows
PE component is rebuilt; the bundled Unix ntdll.so is not rebuilt or installed.
The output directory must be new. No installed runtime or prefix is modified.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / '.runtime/vkmt-1.0-candidate/source'
BASE = ROOT / '.runtime/vkmt-macos-26/wine/build-ec'
TOOLCHAIN = ROOT / '.runtime/build-inputs/vkmt-reconstruction/toolchains/llvm-mingw-20260616-ucrt-macos-universal'
OVERLAY = RELEASE / 'nested-source/Wine-14c236a84fdb'
PATCH = ROOT / 'native/macos26/patches/wine-sync-startup-config.patch'
DLL = Path('dlls/ntdll/aarch64-windows/ntdll.dll')
TOOLS = ('makedep', 'winebuild/winebuild', 'winegcc/winegcc', 'wrc/wrc', 'widl/widl', 'wmc/wmc')
ARCHIVE_SHA = 'd3bc091192d985846c9f20065cc81f21331f01e22b736b131e3449e1306671bc'
BASE_PATCH_SHA = 'db3a34ad487d6c36055a40f3098226066992bfbab4e0883eee762596ae121713'
OVERLAY_SHA = '0e6b5139a62a9679f9b11e36b7dc95af8d4a4ee1a494a9a44fa22d8467d237fb'
CONFIG_SHA = 'da95ec88be0e99f2473f247679f9fe21d9ac1ab31b61b1e24875d9cebcd79d32'


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def run(command, **kwargs):
    subprocess.run([str(item) for item in command], check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True, help='Official wine-11.12.tar.xz')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    require(not output.exists(), 'Output already exists; use a new isolated directory')
    require(args.jobs > 0, '--jobs must be positive')
    require(digest(args.archive) == ARCHIVE_SHA, 'Unexpected Wine archive')
    base_patch = RELEASE / 'VKMT/patches/wine-11.12-vkmt.patch'
    require(digest(base_patch) == BASE_PATCH_SHA, 'Unexpected VKMT base patch')
    require(digest(BASE / 'config.status') == CONFIG_SHA, 'Unexpected release build configuration')
    files = sorted(p for p in OVERLAY.rglob('*') if p.is_file() and not p.name.startswith('._'))
    inventory = ''.join(p.relative_to(OVERLAY).as_posix() + '\t' + digest(p) + '\n' for p in files)
    require(hashlib.sha256(inventory.encode()).hexdigest() == OVERLAY_SHA, 'Unexpected Wine source overlay')
    for tool in TOOLS:
        run(['/usr/bin/lipo', BASE / 'tools' / tool, '-verify_arch', 'arm64'])
    require((TOOLCHAIN / 'bin/aarch64-w64-mingw32-clang').is_file(), 'Pinned LLVM toolchain missing')
    output.mkdir(parents=True)
    # The exact trusted archive is checked before extraction.
    with tarfile.open(args.archive) as archive:
        archive.extractall(output)
    source = output / 'wine-11.12'
    # Base patches include files absent from the later source overlay, notably
    # ntdll/thread.c and signal_arm64.c. Applying only the overlay is insufficient.
    normalized = re.sub(r'^--- /tmp/wine-11\.12/', '--- a/', base_patch.read_text(), flags=re.M)
    normalized = re.sub(r'^\+\+\+ wine/wine-11\.12/', '+++ b/', normalized, flags=re.M)
    run(['patch', '--batch', '--forward', '-p1'], input=normalized, text=True, cwd=source)
    for item in files:
        target = source / item.relative_to(OVERLAY)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
    run(['patch', '--batch', '--forward', '-p1', '-i', PATCH], cwd=source)
    # Unix msync sources are absent from the published subset. Do not substitute
    # stubs: retain the existing Unix library and scope generation to the PE DLL.
    makefile = source / 'dlls/ntdll/Makefile.in'
    makefile.write_text(''.join(line for line in makefile.read_text().splitlines(True)
                                if not line.startswith(('UNIXLIB =', 'EXTRA_OBJS =', '\tunix/'))))
    old_toolchain = '/Volumes/AverySSD/toolchains/llvm-mingw-20260616-ucrt-macos-universal'
    fixer = source / 'tools/vkmt-fix-x18-tls.py'
    fixer.write_text(fixer.read_text().replace(old_toolchain, str(TOOLCHAIN)))
    config = (BASE / 'config.status').read_text().split('cat <<\\_WINE_EOF >$tmp/makefile', 1)[1]
    config = config.split('\n', 1)[1].split('\n_WINE_EOF', 1)[0]
    config = config.replace('/Volumes/AverySSD/VKMT/wine/wine-11.12', str(source))
    config = config.replace(old_toolchain, str(TOOLCHAIN)).replace('CC = gcc -std=gnu23', 'CC = clang -std=gnu23')
    (output / 'makefile-config').write_text(config + '\n')
    build = output / 'build'
    build.mkdir()
    shutil.copytree(BASE / 'include', build / 'include')
    for tool in TOOLS:
        target = build / 'tools' / tool
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BASE / 'tools' / tool, target)
    run([build / 'tools/makedep', '-C', '-i' + str(output / 'makefile-config')], cwd=build)
    env = dict(os.environ, PATH=str(TOOLCHAIN / 'bin') + os.pathsep + os.environ['PATH'])
    command = ['make', '-j' + str(args.jobs)]
    for target in ['tools/' + tool for tool in TOOLS[1:]] + ['Makefile', 'config.status', 'include/config.h']:
        command += ['-o', target]
    with (output / 'build.log').open('w') as log:
        run(command + [str(DLL)], cwd=build, env=env, stdout=log, stderr=subprocess.STDOUT)
    # Independently verify the release's post-link TEB rewrite completed.
    code = subprocess.check_output([str(TOOLCHAIN / 'bin/llvm-objdump'), '-d', '--no-show-raw-insn', str(build / DLL)], text=True)
    require(not re.search(r'\[x18[,\]]', code), 'Unconverted x18 TEB operand in candidate')
    manifest = {'schema_version': 1, 'scope': 'Windows ARM64X ntdll only; Unix runtime reused',
                'archive_sha256': ARCHIVE_SHA, 'base_patch_sha256': BASE_PATCH_SHA,
                'overlay_sha256': OVERLAY_SHA, 'sync_patch_sha256': digest(PATCH),
                'build_config_sha256': CONFIG_SHA, 'dll': str(build / DLL),
                'dll_sha256': digest(build / DLL), 'unix_ntdll_sha256': digest(BASE / 'dlls/ntdll/ntdll.so'),
                'tools': {tool: digest(BASE / 'tools' / tool) for tool in TOOLS},
                'compiler_sha256': digest((TOOLCHAIN / 'bin/clang').resolve())}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
