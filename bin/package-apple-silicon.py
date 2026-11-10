#!/usr/bin/env python3
"""Build the shareable Apple Silicon launcher ZIP from an explicit source list."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ('docs/APPLE-SILICON-LAUNCHER.md', 'README.md'),
    ('bin/run-mullion-uefn.py', 'bin/run-mullion-uefn.py'),
    ('scripts/runtime/common.py', 'scripts/runtime/common.py'),
    ('scripts/runtime/epic_bottle.py', 'scripts/runtime/epic_bottle.py'),
    ('scripts/runtime/wine_allocation_fix.py', 'scripts/runtime/wine_allocation_fix.py'),
    *(
        (f'scripts/runtime/lore-winsock/{name}', f'scripts/runtime/lore-winsock/{name}')
        for name in ('ws2_32.dll', 'lore-udp-compat.patch', 'README.md', 'LICENSE', 'COPYING.LIB')
    ),
)


if __name__ == '__main__':
    output = ROOT / 'build/UEFN-Apple-Silicon.zip'
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.tmp')
    with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
        for source, name in FILES:
            archive.write(ROOT / source, 'UEFN-Apple-Silicon/' + name)
    temporary.replace(output)
    print(output)
