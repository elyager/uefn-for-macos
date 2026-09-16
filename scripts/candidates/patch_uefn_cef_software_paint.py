#!/usr/bin/env python3
"""Patch the current UEFN engine's cached CEF paint-mode flag in a clone.

The shipping engine parses ``-nocefaccelpaint`` once into an uninitialized
``.data`` tail byte.  The command-line bridge used by this Wine build drops
that switch before ``FCommandLine::Get`` sees it.  This candidate-only patch
keeps the parser call and changes its byte store to an increment, which sets
the zero-initialized cached flag to true without changing instruction length.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from scripts.runtime import native_uefn as native


ENGINE = native.ENGINE_RELATIVE
EXPECTED_ENGINE_SHA256 = (
    '0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121')
IMAGE_BASE = 0x180000000
FLAG_RVA = 0x2EA8AF6C
STORE_PREFIX = bytes.fromhex('88 05')
PATCH_PREFIX = bytes.fromhex('FE 05')


def digest(path):
    return hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()


def fail(message):
    raise RuntimeError(message)


def sections(data):
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if data[pe:pe + 4] != b'PE\0\0':
        fail('engine is not a PE image')
    section_count = struct.unpack_from('<H', data, pe + 6)[0]
    optional_size = struct.unpack_from('<H', data, pe + 20)[0]
    section_table = pe + 24 + optional_size
    result = []
    for index in range(section_count):
        offset = section_table + index * 40
        name = data[offset:offset + 8].rstrip(b'\0').decode(
            'ascii', errors='replace')
        virtual_size, virtual_address, raw_size, raw_offset = (
            struct.unpack_from('<IIII', data, offset + 8))
        result.append({
            'name': name,
            'va': virtual_address,
            'virtual_size': virtual_size,
            'raw_size': raw_size,
            'raw_offset': raw_offset,
        })
    return result


def raw_to_rva(raw, table):
    for section in table:
        start = section['raw_offset']
        end = start + section['raw_size']
        if start <= raw < end:
            return section['va'] + raw - start
    return None


def rva_to_raw(rva, table):
    for section in table:
        start = section['va']
        end = start + max(section['virtual_size'], section['raw_size'])
        if start <= rva < end:
            raw = section['raw_offset'] + rva - start
            return raw if raw < section['raw_offset'] + section['raw_size'] else None
    return None


def find_store(data, table, string_rva):
    text = next((section for section in table if section['name'] == '.text'), None)
    if text is None:
        fail('engine .text section missing')
    start = text['raw_offset']
    end = start + text['raw_size']
    references = []
    for opcode in (b'\x48\x8D\x15', b'\x48\x8D\x0D', b'\x4C\x8D\x05',
                   b'\x4C\x8D\x0D'):
        cursor = start
        while True:
            cursor = data.find(opcode, cursor, end)
            if cursor < 0:
                break
            instruction_rva = raw_to_rva(cursor, table)
            displacement = struct.unpack_from('<i', data, cursor + 3)[0]
            target = (IMAGE_BASE + instruction_rva + 7 + displacement
                      if instruction_rva is not None else None)
            if target == IMAGE_BASE + string_rva:
                references.append(cursor)
            cursor += 1
    if len(references) != 1:
        fail('expected one nocefaccelpaint code reference; found ' +
             str(len(references)))
    reference = references[0]
    call = data.find(b'\xFF\x15', reference + 7, reference + 32)
    if call < 0:
        fail('nocefaccelpaint parser call not found')
    store = call + 6
    current_prefix = bytes(data[store:store + 2])
    if current_prefix not in (STORE_PREFIX, PATCH_PREFIX):
        fail('parser result store instruction changed')
    store_rva = raw_to_rva(store, table)
    displacement_offset = store + 2
    displacement = struct.unpack_from('<i', data, displacement_offset)[0]
    flag = (IMAGE_BASE + store_rva + 6 + displacement
            if store_rva is not None else None)
    if flag != IMAGE_BASE + FLAG_RVA:
        fail('parser store does not target expected cached flag: ' + hex(flag or 0))
    return reference, call, store, flag


def patch_engine(engine, output):
    original_sha256 = digest(engine)
    if original_sha256 != EXPECTED_ENGINE_SHA256:
        fail('unexpected UEFN engine hash: ' + original_sha256)
    data = bytearray(engine.read_bytes())
    table = sections(data)
    string = 'nocefaccelpaint'.encode('utf-16le')
    string_raw = data.find(string)
    if string_raw < 0:
        fail('nocefaccelpaint string missing')
    string_rva = raw_to_rva(string_raw, table)
    if string_rva is None:
        fail('nocefaccelpaint string is outside PE sections')
    reference, call, store, flag = find_store(data, table, string_rva)
    original_instruction = bytes(data[store:store + 6])
    if original_instruction[:2] == PATCH_PREFIX:
        original_instruction = STORE_PREFIX + original_instruction[2:6]
    patched_instruction = PATCH_PREFIX + original_instruction[2:6]
    if original_instruction == patched_instruction:
        patched = False
    else:
        data[store:store + 6] = patched_instruction
        patched = True
    engine.write_bytes(data)
    patched_sha256 = digest(engine)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt = {
        'schema_version': 1,
        'engine': str(engine),
        'original_sha256': original_sha256,
        'patched_sha256': patched_sha256,
        'patched': patched,
        'image_base': hex(IMAGE_BASE),
        'nocefaccelpaint_string_rva': hex(string_rva),
        'parser_reference_rva': hex(raw_to_rva(reference, table)),
        'parser_call_rva': hex(raw_to_rva(call, table)),
        'cached_flag_rva': hex(FLAG_RVA),
        'store_file_offset': hex(store),
        'original_store_instruction': original_instruction.hex(),
        'patched_store_instruction': patched_instruction.hex(),
        'behavior': 'force cached nocefaccelpaint flag true',
    }
    (output / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True,
                        help='isolated UEFN prefix clone')
    parser.add_argument('--output', type=Path, required=True,
                        help='new receipt directory')
    args = parser.parse_args()
    prefix = args.prefix.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if prefix == native.PREFIX.resolve():
        fail('refusing to patch the installed prefix')
    engine = prefix / 'drive_c' / 'Program Files' / 'Epic Games' / 'Fortnite' / ENGINE
    if not engine.is_file():
        fail('candidate engine missing: ' + str(engine))
    if output.exists():
        fail('use a new receipt directory')
    receipt = patch_engine(engine, output)
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, KeyError,
            struct.error) as error:
        print('Blocked: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
