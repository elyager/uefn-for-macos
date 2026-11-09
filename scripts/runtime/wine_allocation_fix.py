#!/usr/bin/env python3
"""Build the aligned-allocation fix for the exact MetalSharp Wine 6.0 ARM64 ntdll.so."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

BASELINE_SHA256 = '0ae47db1e47f1b972d11365d6c97f79862914424ec5c89069c8c0a2dff82a5cf'

# map_reserved_area is inlined into map_view in this build. In each search
# direction, rounding the start up can put it past the end. SUBS detects that
# underflow. CCMP clears carry on underflow so the existing branch skips the gap.
ALLOCATION_CHECKS = (
    (0x555e8, (0xcb1c0021, 0xeb14003f), (0xeb1c0021, 0xfa542020)),
    (0x5563c, (0xcb100190, 0xeb14021f), (0xeb100190, 0xfa542200)),
)


def build(source, output):
    original = source.read_bytes()
    if hashlib.sha256(original).hexdigest() != BASELINE_SHA256:
        raise ValueError('Expected the original MetalSharp Wine 6.0 ARM64 ntdll.so')

    patched = bytearray(original)
    for offset, expected, replacement in ALLOCATION_CHECKS:
        if struct.unpack_from('<II', patched, offset) != expected:
            raise ValueError(f'Unexpected allocation instructions at {offset:#x}')
        struct.pack_into('<II', patched, offset, *replacement)

    with tempfile.TemporaryDirectory(prefix='wine-allocation-fix-') as directory:
        candidate = Path(directory) / 'ntdll.so'
        candidate.write_bytes(patched)
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(candidate)], check=True)
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(candidate)], check=True)
        signed = candidate.read_bytes()
        with output.open('xb') as stream:
            stream.write(signed)
    return {'baseline_sha256': BASELINE_SHA256, 'candidate_sha256': hashlib.sha256(signed).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output), indent=2))
