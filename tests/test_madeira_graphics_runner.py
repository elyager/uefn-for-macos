import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.candidates import run_madeira_graphics as m
from scripts.candidates.run_madeira_graphics import classify


class MadeiraGraphicsClassificationTests(unittest.TestCase):
    def test_success_requires_completed_checks_and_clean_exit(self):
        clean = dict(exit_code=0, timed_out=False)
        self.assertEqual(classify('d3d12-m2-x64.exe', clean, '123 checks, 0 failures\n'), 'PASS')
        self.assertEqual(classify('d3d12-vfetch-x64.exe', clean, 'vfetch: 41 checks, 0 failed\n'), 'PASS')
        for text in ('implementation: ARM64EC\n', 'device created\n', '41 checks, 1 failures\n'):
            self.assertEqual(classify('d3d12-m2-x64.exe', clean, text), 'FAIL')
        self.assertEqual(classify('d3d12-m2-x64.exe', dict(exit_code=1, timed_out=False),
                                  '123 checks, 0 failures\n'), 'FAIL')
        self.assertEqual(classify('d3d12-m2-x64.exe', dict(exit_code=0, timed_out=True),
                                  '123 checks, 0 failures\n'), 'TIMEOUT')

    def test_stage_validation_rejects_modified_provider_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            provider = root / 'provider'
            provider.mkdir()
            stage = root / 'stage'
            files = ['prefix/drive_c/windows/system32/' + name for name in m.PE_NAMES]
            files += ['runtime/dlls/' + Path(name).stem + '/aarch64-windows/' + name
                      for name in m.PE_NAMES]
            files += ['runtime/dlls/winemetal/winemetal.so',
                      'runtime/dlls/winemetal/libmetalirconverter.dylib',
                      'runtime/dlls/winemetal/libunwind.1.dylib',
                      'runtime/dlls/ntdll/aarch64-windows/ntdll.dll']
            inventory = {}
            for relative in files:
                file = stage / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b'original provider')
                inventory[relative] = m.digest(file)
            provider_files = {'aarch64-windows/' + name:
                              inventory['prefix/drive_c/windows/system32/' + name]
                              for name in m.PE_NAMES}
            provider_files.update({'aarch64-unix/' + name:
                                   inventory['runtime/dlls/winemetal/' + name]
                                   for name in ('winemetal.so', 'libmetalirconverter.dylib',
                                                'libunwind.1.dylib')})
            manifest = dict(files=provider_files)
            (provider / 'manifest.json').write_text(json.dumps(manifest))
            receipt = dict(schema_version=1, graphics_path='D3D12 -> Madeira -> Metal',
                           runtime=str(stage / 'runtime'), prefix=str(stage / 'prefix'),
                           provider_manifest_sha256=m.digest(provider / 'manifest.json'),
                           provider_manifest=manifest,
                           staged=inventory,
                           ntdll_sha256=inventory['runtime/dlls/ntdll/aarch64-windows/ntdll.dll'])
            (stage / 'stage.json').write_text(json.dumps(receipt))
            with patch.object(m, 'PROVIDER', provider):
                self.assertEqual(m.validate_stage(stage), receipt)
                (stage / files[0]).write_bytes(b'other provider')
                with self.assertRaisesRegex(SystemExit, 'Changed Madeira stage file'):
                    m.validate_stage(stage)
                inventory[files[0]] = m.digest(stage / files[0])
                (stage / 'stage.json').write_text(json.dumps(receipt))
                with self.assertRaisesRegex(SystemExit, 'Stage PE provenance mismatch'):
                    m.validate_stage(stage)
                (stage / files[0]).write_bytes(b'original provider')
                inventory[files[0]] = m.digest(stage / files[0])
                unix_ntdll = stage / 'runtime/dlls/ntdll/ntdll.so'
                unix_ntdll.write_bytes(b'paired native ntdll')
                native = {}
                for relative in ('dlls/winemac.drv/winemac.so', 'dlls/win32u/win32u.so'):
                    path = stage / 'runtime' / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'new native module')
                    native[relative] = dict(sha256=m.digest(path))
                    inventory['runtime/' + relative] = m.digest(path)
                surface = dict(reused_ntdll_sha256=m.digest(unix_ntdll), native_modules=native)
                surface_manifest = root / 'surface.json'
                surface_manifest.write_text(json.dumps(surface))
                receipt.update(modern_wine_surface=surface,
                               modern_wine_surface_manifest=str(surface_manifest),
                               modern_wine_surface_manifest_sha256=m.digest(surface_manifest))
                (stage / 'stage.json').write_text(json.dumps(receipt))
                self.assertEqual(m.validate_stage(stage), receipt)
                unix_ntdll.write_bytes(b'unpaired native ntdll')
                with self.assertRaisesRegex(SystemExit, 'Native Wine surface Unix ntdll mismatch'):
                    m.validate_stage(stage)
