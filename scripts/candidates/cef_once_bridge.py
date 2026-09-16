#!/usr/bin/env python3
"""Build an isolated CEF callback candidate; never modify the input DLL.

The output directory must not exist. Copy its libcef.dll and uefnonce.dll
only into a stopped candidate prefix's matching CEF directory.
"""

import argparse
import hashlib
import json
import mmap
from pathlib import Path
import struct
import subprocess


ROOT = Path(__file__).resolve().parents[2]
CEF_SHA256 = '0a707ec184c84d3fe1f1a7ba0a7c93f1366102edcfb4a4fdf1d980ce8db4eb39'
TOOLCHAIN = ROOT / ('.runtime/build-inputs/vkmt-reconstruction/toolchains/'
                    'llvm-mingw-20260616-ucrt-macos-universal/bin')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def kernel32_imports(data):
    def unpack(fmt, offset):
        return struct.unpack_from(fmt, data, offset)

    pe, = unpack('<I', 0x3c)
    if data[pe:pe + 4] != b'PE\0\0' or unpack('<H', pe + 4)[0] != 0x8664:
        raise ValueError('Expected an x64 PE image')
    count, = unpack('<H', pe + 6)
    optional = pe + 24
    if unpack('<H', optional)[0] != 0x20b:
        raise ValueError('Expected PE32+')
    sections = optional + unpack('<H', pe + 20)[0]

    def offset(rva):
        for index in range(count):
            _, va, size, position = unpack('<IIII', sections + index * 40 + 8)
            if va <= rva < va + size:
                return position + rva - va
        raise ValueError(f'Unmapped RVA: {rva:#x}')

    def string(position):
        return data[position:data.find(b'\0', position)].decode('ascii')

    descriptor = offset(unpack('<I', optional + 120)[0])
    matches = []
    while any(data[descriptor:descriptor + 20]):
        original, _, _, name, _ = unpack('<IIIII', descriptor)
        if string(offset(name)).lower() == 'kernel32.dll':
            cursor = offset(original)
            names = []
            while (rva := unpack('<Q', cursor)[0]):
                if rva >> 63:
                    raise ValueError('Ordinal KERNEL32 imports are unsupported')
                names.append(string(offset(rva) + 2))
                cursor += 8
            matches.append((offset(name), names))
        descriptor += 20
    if len(matches) != 1 or 'InitOnceExecuteOnce' not in matches[0][1]:
        raise ValueError('Expected one KERNEL32 descriptor with InitOnceExecuteOnce')
    return matches[0]


def build(source, output):
    if sha256(source) != CEF_SHA256:
        raise ValueError('Unsupported CEF DLL: expected the unmodified UEFN CEF 147 image')
    with source.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        position, names = kernel32_imports(data)
    output.mkdir(parents=True, exist_ok=False)
    exports = ['LIBRARY uefnonce', 'EXPORTS']
    for name in sorted(set(names)):
        target = 'uefn_once' if name == 'InitOnceExecuteOnce' else 'KERNEL32.' + name
        exports.append(f' {name}={target}')
    definition = output / 'uefnonce.def'
    definition.write_text('\n'.join(exports) + '\n')
    bridge = output / 'uefnonce.dll'
    subprocess.run([
        str(TOOLCHAIN / 'x86_64-w64-mingw32-clang'), '-O2', '-Wall', '-Wextra',
        '-Werror', '-shared', '-nostdlib', '-Wl,--entry,DllMain',
        str(ROOT / 'native/macos26/shims/cef-once-bridge.c'), str(definition),
        '-lkernel32', '-o', str(bridge),
    ], check=True)
    candidate = output / 'libcef.dll'
    subprocess.run(['/bin/cp', '-c', str(source), str(candidate)], check=True)
    with candidate.open('r+b') as stream:
        stream.seek(position)
        stream.write(b'uefnonce.dll\0')
    record = {
        'source_sha256': CEF_SHA256,
        'candidate_sha256': sha256(candidate),
        'bridge_sha256': sha256(bridge),
        'import_module_name_offset': position,
        'forwarded_exports': len(set(names)) - 1,
        'source_modified': False,
    }
    (output / 'manifest.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-libcef', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_libcef.resolve(), args.output_dir.resolve()), indent=2))


if __name__ == '__main__':
    main()
