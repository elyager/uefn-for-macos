#!/usr/bin/env python3
"""Build the version-pinned FEX callback correction without installing it."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

BASELINE_SHA256 = '861ba7a22713ae68b8e253a67c1e3dc36b75f79eefb261918b00cb4e70d84eb2'
HELPER_RVA = 0x1f7800


def build(source, output):
    original = source.read_bytes()
    if hashlib.sha256(original).hexdigest() != BASELINE_SHA256:
        raise ValueError('Unsupported FEX provider; the correction requires the exact baseline SHA-256')
    if output.exists():
        raise ValueError('Output already exists; select a new candidate path')
    assembly = Path(__file__).with_name('fex_callback_guard.S')
    with tempfile.TemporaryDirectory(prefix='fex-callback-build-') as work:
        obj = Path(work) / 'guard.obj'
        subprocess.run(['clang', '-target', 'aarch64-windows-msvc', '-c', str(assembly), '-o', str(obj)], check=True)
        data = obj.read_bytes()
    machine, count, _, symtab, symbols_count, optional, _ = struct.unpack_from('<HHIIIHH', data)
    if machine != 0xaa64 or optional:
        raise ValueError('Expected an ARM64 COFF object')
    code = None
    for index in range(count):
        off = 20 + index * 40
        if data[off:off+8].rstrip(b'\0') == b'.text':
            size, raw, _, _, relocations = struct.unpack_from('<IIIIH', data, off+16)
            if relocations:
                raise ValueError('Assembly helpers must not have unresolved relocations')
            code = data[raw:raw+size]
            section_index = index+1
    if not code or len(code) > 0x100:
        raise ValueError('Unexpected helper size')
    symbols = {}
    index = 0
    strings = symtab + symbols_count * 18
    while index < symbols_count:
        off = symtab + index * 18
        name = data[off:off+8]
        if name[:4] == bytes(4):
            start = strings + struct.unpack_from('<I', name, 4)[0]
            name = data[start:data.index(b'\0', start)]
        value, section = struct.unpack_from('<Ih', data, off+8)
        if section == section_index:
            symbols[name.rstrip(b'\0').decode()] = value
        index += 1 + data[off+17]

    # This exact provider maps .text RVAs directly to file offsets. The helper
    # fits existing zero padding; section permissions and image size stay intact.
    nt = struct.unpack_from('<I', original, 0x3c)[0]
    section = nt + 24 + struct.unpack_from('<H', original, nt+20)[0]
    _, rva, size, raw = struct.unpack_from('<IIII', original, section+8)
    if original[section:section+8].rstrip(b'\0') != b'.text' or rva != raw or HELPER_RVA+len(code) > rva+size:
        raise ValueError('Unexpected .text layout')
    patched = bytearray(original)
    if patched[HELPER_RVA:HELPER_RVA+len(code)] != bytes(len(code)):
        raise ValueError('Helper area is occupied')
    patched[HELPER_RVA:HELPER_RVA+len(code)] = code
    changes = []
    for location, expected, helper in ((0xa1a94, 0xb9000509, 'emit_stack_guard'),
                                       (0xa21bc, 0xb900050a, 'emit_saved_stack'),
                                       (0xc4edc, 0xb900050a, 'emit_jit_saved_stack'),
                                       (0xc4de4, 0xb900050a, 'emit_jit_stack_guard')):
        if struct.unpack_from('<I', patched, location)[0] != expected:
            raise ValueError('Unexpected dispatcher emitter instruction')
        target = HELPER_RVA + symbols[helper]
        replacement = 0x94000000 | (((target-location)//4) & 0x3ffffff)
        struct.pack_into('<I', patched, location, replacement)
        changes.append({'rva': hex(location), 'before': hex(expected), 'after': hex(replacement), 'helper': helper})
    result = {'baseline_sha256': BASELINE_SHA256, 'candidate_sha256': hashlib.sha256(patched).hexdigest(),
              'assembly_sha256': hashlib.sha256(assembly.read_bytes()).hexdigest(),
              'helper_rva': hex(HELPER_RVA), 'helper_bytes': len(code), 'changes': changes}
    with output.open('xb') as stream:
        stream.write(patched)
    output.with_suffix(output.suffix + '.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output), indent=2))
