"""Select directory polling for the exact MetalSharp Wine 6.0 ARM64 server.

Polling at 500 ms reduces CPU usage and can miss short-lived files.
Use 50 ms for faster file detection.
Both loader paths must agree, including after replacing their original hard link.
"""
import hashlib
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import tempfile

SERVER_PATHS = (Path('Contents/MacOS/wineserver'), Path('Contents/bin/wineserver'))
BASELINE_SHA256 = 'a6cba2892f66711145ceeb856e52c01097d5610724aa530e8274ec79818b10d0'
CONTENT_SHA256 = {
    50: 'e023f8cfd9da6ff2debc3e731e02c1679c641b2894cd477f78273377fca5c2ad',
    500: '5f30c154cd88f9994deade949820131d71f27782bbf657099c5f335118582330',
    60000: 'cce1ffeea5b0dcff45d5bba2d40cb249545254894dbac1953bce9ef1f8812776',
}
SIGNATURE_OFFSET = 695504
INSTRUCTION_OFFSETS = (0x3994, 0x465c)


def poll_interval(path):
    data = path.read_bytes()
    if len(data) <= SIGNATURE_OFFSET:
        return None
    if struct.unpack_from('<II', data) != (0xfeedfacf, 0x0100000c):
        return None
    if struct.unpack_from('<III', data, 1544) != (0x1d, 16, SIGNATURE_OFFSET):
        return None
    signature_size, = struct.unpack_from('<I', data, 1556)
    if SIGNATURE_OFFSET + signature_size != len(data):
        return None
    # Ad hoc signing changes only the signature and __LINKEDIT size fields.
    content = bytearray(data[:SIGNATURE_OFFSET])
    struct.pack_into('<I', content, 1556, 0)
    for offset in (1152, 1168):
        struct.pack_into('<Q', content, offset, 0)
    checksum = hashlib.sha256(content).hexdigest()
    return next((ms for ms, expected in CONTENT_SHA256.items() if checksum == expected), None)


def build(source, output, interval_ms):
    if interval_ms not in CONTENT_SHA256:
        raise ValueError('Directory polling must be 50, 500, or 60000 ms')
    if poll_interval(source) is None:
        raise ValueError(f'Unexpected MetalSharp Wine 6.0 ARM64 server: {source}')
    data = bytearray(source.read_bytes())
    # The pinned vendor binary has an invalid embedded signature. Its exact
    # archive-verified bytes are trusted; every output is signed and verified.
    if hashlib.sha256(data).hexdigest() != BASELINE_SHA256:
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(source)], check=True)
    ticks = (-interval_ms * 10000) & ((1 << 64) - 1)
    instructions = (0x92800000 | ((~ticks & 0xffff) << 5),
                    0xf2a00000 | (((ticks >> 16) & 0xffff) << 5))
    for offset in INSTRUCTION_OFFSETS:
        struct.pack_into('<II', data, offset, *instructions)
    with tempfile.TemporaryDirectory(prefix='watcher-sign-', dir=output.parent) as work:
        candidate = Path(work) / 'wineserver'
        candidate.write_bytes(data)
        candidate.chmod(stat.S_IMODE(source.stat().st_mode))
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(candidate)], check=True)
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(candidate)], check=True)
        if poll_interval(candidate) != interval_ms:
            raise ValueError('Signed watcher patch checksum mismatch')
        with output.open('xb') as stream:
            stream.write(candidate.read_bytes())
        shutil.copymode(source, output)


def install(runtime, interval_ms):
    if interval_ms not in CONTENT_SHA256:
        raise ValueError('Directory polling must be 50, 500, or 60000 ms')
    targets = [runtime / relative for relative in SERVER_PATHS]
    intervals = [poll_interval(target) for target in targets]
    if None in intervals:
        raise ValueError('Unexpected MetalSharp Wine server; refusing to change this runtime')
    pending = [target for target, current in zip(targets, intervals)
               if current != interval_ms or hashlib.sha256(target.read_bytes()).hexdigest() == BASELINE_SHA256]
    if not pending:
        return
    with tempfile.TemporaryDirectory(prefix='watcher-', dir=runtime / 'Contents') as work:
        stage = Path(work)
        replacements = []
        for index, target in enumerate(pending):
            candidate, backup = stage / f'new-{index}', stage / f'old-{index}'
            build(target, candidate, interval_ms)
            shutil.copy2(target, backup)
            replacements.append((target, candidate, backup))
        replaced = []
        try:
            for target, candidate, backup in replacements:
                candidate.replace(target)
                replaced.append((target, backup))
        except OSError:
            for target, backup in reversed(replaced):
                backup.replace(target)
            raise
