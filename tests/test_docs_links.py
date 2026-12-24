"""Tests verifying documentation consolidation, packaging invariants, and relative links."""

import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r'\[[^\]]*\]\(([^)]+)\)')

ACTIVE_DOCS = (
    'README.md',
    'CONTEXT.md',
    'THIRD_PARTY_NOTICES.md',
    'docs/README.md',
    'docs/ARCHITECTURE.md',
    'docs/STATUS.md',
    'docs/TROUBLESHOOTING.md',
    'docs/PERFORMANCE-AND-PRESETS.md',
    'docs/TECHNOLOGY-GLOSSARY.md',
    'docs/APPLE-SILICON-LAUNCHER.md',
    'docs/adr/0001-wine-arm64-fex-madeira.md',
    'docs/history/README.md',
)

HISTORICAL_DOCS_MOVED = (
    'AUDITORIA-2026-10-02.md',
    'RECUPERACION-2026-10-02.md',
    'HALLAZGOS-ARQUITECTURA-2026-10-03.md',
    'LIMPIEZA-2026-10-03.md',
    'MADEIRA-2026-10-03.md',
    'AVANCE-APPLE-SILICON-2026-10-04.md',
    'AVANCE-APPLE-SILICON-2026-10-22.md',
    'AVANCE-APPLE-SILICON-2026-11-08.md',
    'ESTADO-DEL-PROYECTO.md',
    'VALIDACION-APPLE-SILICON.md',
    'PROJECT-STRUCTURE.md',
    'opus5.5-findings.md',
)


def _load_package_module():
    path = ROOT / 'bin/package-apple-silicon.py'
    spec = importlib.util.spec_from_file_location('package_apple_silicon', path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DocsAndPackagingTests(unittest.TestCase):
    """Ensure active docs resolve cleanly and packaged doc paths remain stable."""

    def test_packaged_docs_stay_at_canonical_paths(self) -> None:
        self.assertTrue((ROOT / 'docs/APPLE-SILICON-LAUNCHER.md').is_file())
        self.assertTrue((ROOT / 'docs/METALSHARP-DMG.txt').is_file())

        pkg = _load_package_module()
        for source, _ in pkg.FILES:
            self.assertTrue((ROOT / source).exists(), f'Missing packaged source: {source}')

        dmg_script = (ROOT / 'bin/build-metalsharp-dmg.sh').read_text(encoding='utf-8')
        self.assertIn('docs/METALSHARP-DMG.txt', dmg_script)
        for license_name in (
            'LICENSE.txt',
            'Python License.txt',
            'OpenSSL License.txt',
            'mpdecimal License.txt',
            'Wine License.txt',
            'Wine LGPL-2.1.txt',
            'Sparkle License.txt',
            'Third-Party Notices.txt',
        ):
            self.assertIn(license_name, dmg_script, f'Missing bundled license in DMG script: {license_name}')

        patch_text = (ROOT / 'scripts/runtime/lore-winsock/lore-udp-compat.patch').read_text(encoding='utf-8')
        self.assertIn('Modified 2026-11-10', patch_text)
        self.assertIn('LGPL-2.1', patch_text)

    def test_historical_docs_are_archived_out_of_docs_root(self) -> None:
        docs_dir = ROOT / 'docs'
        history_dir = docs_dir / 'history'
        for name in HISTORICAL_DOCS_MOVED:
            self.assertFalse((docs_dir / name).exists(), f'Expected {name} to be moved out of docs/')
            self.assertTrue((history_dir / name).is_file(), f'Missing archived doc docs/history/{name}')
        for legacy_subdir in ('audits', 'experiments', 'plans'):
            self.assertFalse((docs_dir / legacy_subdir).exists())
            self.assertTrue((history_dir / legacy_subdir).is_dir())

    def test_active_markdown_relative_links_resolve(self) -> None:
        broken: list[str] = []
        for rel in ACTIVE_DOCS:
            md_path = ROOT / rel
            self.assertTrue(md_path.is_file(), f'Missing expected doc: {rel}')
            text = md_path.read_text(encoding='utf-8')
            for lineno, line in enumerate(text.splitlines(), 1):
                for match in LINK_RE.finditer(line):
                    raw_target = match.group(1).strip()
                    target = raw_target.split('#', 1)[0].strip()
                    if not target or target.startswith(('http://', 'https://', 'mailto:', 'file://')):
                        continue
                    resolved = (md_path.parent / target).resolve()
                    if not resolved.exists():
                        broken.append(f'{rel}:{lineno} -> {raw_target}')
        self.assertEqual(broken, [], f'Broken relative links found: {broken}')


if __name__ == '__main__':
    unittest.main()
