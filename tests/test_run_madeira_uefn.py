import signal
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.candidates import run_madeira_uefn as m


class OwnedEditorTests(unittest.TestCase):
    @patch('os.kill')
    @patch.object(m.subprocess, 'run')
    def test_does_not_stop_a_pid_that_no_longer_belongs_to_our_runner(self, run, kill):
        run.return_value = SimpleNamespace(returncode=0, stdout='999\n')
        self.assertFalse(m.stop_owned_editor({'pid': 123}, 456))
        kill.assert_not_called()

    @patch('os.kill')
    @patch.object(m.subprocess, 'run')
    def test_stops_only_the_verified_child_pid(self, run, kill):
        run.return_value = SimpleNamespace(returncode=0, stdout='456\n')
        self.assertTrue(m.stop_owned_editor({'pid': 123}, 456))
        kill.assert_called_once_with(123, signal.SIGTERM)


class MadeiraGraphicsSelectionTests(unittest.TestCase):
    def test_bundle_refresh_selects_new_native_runtime_without_changing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            candidate = root / 'candidate'
            preserved = root / 'preserved-loader'
            preserved.write_bytes(b'preserved')
            slot = candidate / 'UEFN Madeira Candidate.app/Contents/MacOS/wine'
            slot.parent.mkdir(parents=True)
            slot.symlink_to(preserved)
            for label in ('baseline', 'direct'):
                runtime = root / label
                runtime.mkdir()
                (runtime / 'wine').write_bytes(label.encode())
                for name in ('ntdll.so', 'win32u.so'):
                    module = runtime / 'dlls' / name.split('.')[0] / name
                    module.parent.mkdir(parents=True)
                    module.write_bytes(label.encode())
                loader = m.refresh_bundle_loader(candidate, runtime)
                self.assertFalse(loader.is_symlink())
                self.assertEqual(loader.read_bytes(), label.encode())
                unix = candidate / 'UEFN Madeira Candidate.app/Contents/lib/wine/aarch64-unix'
                for name in ('ntdll.so', 'win32u.so'):
                    self.assertEqual((unix / name).resolve(), runtime / 'dlls' / name.split('.')[0] / name)
            self.assertEqual(preserved.read_bytes(), b'preserved')

    @patch.object(m, 'inputs')
    def test_direct_command_reuses_prefix_and_omits_vulkan_provider_and_shim(self, inputs):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp).resolve()
            prefix = candidate / 'uefn-prefix'
            prefix.mkdir()
            (prefix / 'system.reg').write_bytes(b'initialized')
            engine = prefix / 'drive_c/Program Files/Epic Games/Fortnite' / m.native.ENGINE_RELATIVE
            engine.parent.mkdir(parents=True)
            engine.write_bytes(b'patched CEF')
            ntdll = prefix / 'drive_c/windows/system32/ntdll.dll'
            ntdll.parent.mkdir(parents=True)
            ntdll.write_bytes(b'VEH ntdll')
            manifest = candidate / 'manifest.json'
            manifest.write_text(json.dumps({'dll_sha256': m.runner.digest(ntdll)}))
            loader = candidate / 'UEFN Madeira Candidate.app/Contents/MacOS/wine'
            (candidate / 'uefn-prepared.json').write_text(json.dumps({
                'prefix': str(prefix), 'loader': str(loader), 'engine_sha256': m.runner.digest(engine)}))
            recovery = {'artifacts': {
                'window_probe': {'path': '/window-probe.dylib'},
                'patched_engine': {'sha256': m.runner.digest(engine)}}}
            inputs.return_value = (Path('/stage/runtime'), manifest, recovery)
            cmd = m.command(candidate, Path('/run'), 300, Path('/stage'))
            self.assertEqual(cmd[cmd.index('--prefix') + 1], str(prefix))
            self.assertEqual(cmd[cmd.index('--runtime') + 1], '/stage/runtime')
            self.assertEqual(cmd[cmd.index('--madeira-stage') + 1], '/stage')
            self.assertNotIn('--rhi-provider-dir', cmd)
            self.assertNotIn('--metal-shader-shim', cmd)
            self.assertIn('--cpu-provider-dir', cmd)
            self.assertIn('--cef-paint-receipt', cmd)


class OriginalEngineControlTests(unittest.TestCase):
    def fixture(self, root):
        root = root.resolve()
        candidate = root / 'candidate'
        prefix = candidate / 'uefn-prefix'
        prefix.mkdir(parents=True)
        (prefix / 'system.reg').write_bytes(b'initialized')
        engine = prefix / 'drive_c/Program Files/Epic Games/Fortnite' / m.native.ENGINE_RELATIVE
        engine.parent.mkdir(parents=True)
        engine.write_bytes(b'patched CEF')
        original = root / 'original.dll'
        original.write_bytes(b'stock Engine')
        runtime = root / 'runtime'
        runtime_ntdll = runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll'
        runtime_ntdll.parent.mkdir(parents=True)
        runtime_ntdll.write_bytes(b'VEH ntdll')
        prefix_ntdll = prefix / 'drive_c/windows/system32/ntdll.dll'
        prefix_ntdll.parent.mkdir(parents=True)
        prefix_ntdll.write_bytes(runtime_ntdll.read_bytes())
        manifest = candidate / 'manifest.json'
        manifest.write_text(json.dumps({'dll_sha256': m.runner.digest(runtime_ntdll)}))
        cef_receipt = root / 'cef-paint.json'
        cef_receipt.write_text(json.dumps({'original_sha256': m.runner.digest(original)}))
        recovery = {'cef_receipt': str(cef_receipt), 'artifacts': {
            'window_probe': {'path': '/window-probe.dylib'},
            'patched_engine': {'path': str(engine), 'sha256': m.runner.digest(engine)}}}
        loader = candidate / 'UEFN Madeira Candidate.app/Contents/MacOS/wine'
        receipt = {'prefix': str(prefix), 'loader': str(loader),
                   'engine_sha256': m.runner.digest(original), 'engine_variant': 'original'}
        return candidate, engine, original, runtime, manifest, recovery, loader, receipt

    @patch.object(m.subprocess, 'run')
    @patch.object(m, 'inputs')
    def test_prepare_rejects_wrong_original_hash_before_changing_prefix(self, inputs, run):
        with tempfile.TemporaryDirectory() as tmp:
            candidate, engine, original, runtime, manifest, recovery, _, _ = self.fixture(Path(tmp))
            inputs.return_value = (runtime, manifest, recovery)
            before = engine.read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'Original Engine DLL hash mismatch'):
                m.prepare(candidate, original)
            self.assertEqual(engine.read_bytes(), before)
            self.assertFalse((candidate / 'uefn-prepared.json').exists())
            run.assert_not_called()

    @patch.object(m, 'refresh_bundle_loader')
    @patch.object(m.shutil, 'disk_usage')
    @patch.object(m, 'inputs')
    def test_prepare_original_detaches_engine_link_and_preserves_patched_target(self, inputs, disk, loader):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate, engine, original, runtime, manifest, recovery, requested, _ = self.fixture(root)
            preserved = root / 'preserved-patched.dll'
            preserved.write_bytes(engine.read_bytes())
            engine.unlink()
            engine.symlink_to(preserved)
            inputs.return_value = (runtime, manifest, recovery)
            disk.return_value = SimpleNamespace(free=7 * 1024 ** 3)
            loader.return_value = requested
            with patch.object(m, 'ORIGINAL_ENGINE_SHA256', m.runner.digest(original)):
                receipt = m.prepare(candidate, original)
            self.assertFalse(engine.is_symlink())
            self.assertEqual(engine.read_bytes(), original.read_bytes())
            self.assertEqual(preserved.read_bytes(), b'patched CEF')
            self.assertEqual(receipt['engine_variant'], 'original')
            self.assertEqual(receipt['engine_source'], str(original.resolve()))
            self.assertEqual(receipt['engine_sha256'], m.runner.digest(original))
            self.assertFalse((candidate / 'uefn-cef-receipt.json').exists())

    @patch.object(m, 'inputs')
    def test_original_command_omits_cef_receipt_and_preserves_direct_provider(self, inputs):
        with tempfile.TemporaryDirectory() as tmp:
            candidate, engine, original, runtime, manifest, recovery, _, receipt = self.fixture(Path(tmp))
            engine.write_bytes(original.read_bytes())
            (candidate / 'uefn-prepared.json').write_text(json.dumps(receipt))
            inputs.return_value = (runtime, manifest, recovery)
            with patch.object(m, 'ORIGINAL_ENGINE_SHA256', m.runner.digest(original)):
                cmd = m.command(candidate, Path('/run'), 300, Path('/stage'))
            self.assertNotIn('--cef-paint-receipt', cmd)
            self.assertIn('--cpu-provider-dir', cmd)
            self.assertEqual(cmd[cmd.index('--madeira-stage') + 1], '/stage')
            self.assertNotIn('--rhi-provider-dir', cmd)
            self.assertNotIn('--metal-shader-shim', cmd)

    @patch.object(m, 'inputs')
    def test_command_rejects_tampered_variant_or_receipt_hash(self, inputs):
        with tempfile.TemporaryDirectory() as tmp:
            candidate, engine, original, runtime, manifest, recovery, _, receipt = self.fixture(Path(tmp))
            engine.write_bytes(original.read_bytes())
            inputs.return_value = (runtime, manifest, recovery)
            for changes, expected in (
                    ({'engine_variant': 'unverified'}, 'Unexpected prepared Engine variant'),
                    ({'engine_variant': 'cef-paint'}, 'Unexpected prepared Engine hash'),
                    ({'engine_sha256': '0' * 64}, 'Unexpected prepared Engine hash')):
                with self.subTest(changes=changes):
                    (candidate / 'uefn-prepared.json').write_text(json.dumps({**receipt, **changes}))
                    with patch.object(m, 'ORIGINAL_ENGINE_SHA256', m.runner.digest(original)):
                        with self.assertRaisesRegex(RuntimeError, expected):
                            m.command(candidate, Path('/run'), 300, Path('/stage'))

    @patch.object(m, 'inputs')
    def test_command_rejects_changed_original_engine(self, inputs):
        with tempfile.TemporaryDirectory() as tmp:
            candidate, engine, original, runtime, manifest, recovery, _, receipt = self.fixture(Path(tmp))
            (candidate / 'uefn-prepared.json').write_text(json.dumps(receipt))
            inputs.return_value = (runtime, manifest, recovery)
            with patch.object(m, 'ORIGINAL_ENGINE_SHA256', m.runner.digest(original)):
                with self.assertRaisesRegex(RuntimeError, 'Candidate Engine changed'):
                    m.command(candidate, Path('/run'), 300, Path('/stage'))

    def test_original_engine_option_requires_prepare(self):
        with self.assertRaisesRegex(RuntimeError, 'only to --prepare'):
            m.main(['--candidate', '/tmp/candidate', '--check', '--original-engine', '/stock.dll'])


if __name__ == '__main__':
    unittest.main()
