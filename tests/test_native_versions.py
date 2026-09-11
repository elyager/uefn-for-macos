import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('native_versions', SCRIPTS / 'native_versions.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class NativeVersionTests(unittest.TestCase):
    def test_targets_never_share_runtime_or_prefix(self):
        a, runtime_a, prefix_a = m.selected_version('26')
        b, runtime_b, prefix_b = m.selected_version('27')
        self.assertNotEqual(runtime_a, runtime_b)
        self.assertNotEqual(prefix_a, prefix_b)
        self.assertEqual(a['minimum_macos'], '26.6')
        self.assertEqual(b['minimum_macos'], '27.0')

    def test_27_probe_on_26_stops_before_binary_execution_or_log_creation(self):
        with patch.object(sys, 'argv', ['check', '--macos', '27', '--probe']), \
                patch.object(m.platform, 'system', return_value='Darwin'), \
                patch.object(m.platform, 'machine', return_value='arm64'), \
                patch.object(m.platform, 'mac_ver', return_value=('26.6.2', (), '')), \
                patch.object(m.subprocess, 'run') as run, \
                patch.object(m.tempfile, 'mkdtemp') as mkdir, \
                patch('sys.stdout', new_callable=io.StringIO), \
                patch('sys.stderr', new_callable=io.StringIO) as errors:
            self.assertEqual(m.main(), 1)
            self.assertIn('requires macOS 27.0+', errors.getvalue())
            run.assert_not_called()
            mkdir.assert_not_called()

    def test_missing_build_cannot_be_probed(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(m.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Native build missing'):
                m.check_binaries(Path(directory))
            run.assert_not_called()

    def test_intel_host_is_refused(self):
        with patch.object(m.platform, 'system', return_value='Darwin'), \
                patch.object(m.platform, 'machine', return_value='x86_64'):
            with self.assertRaisesRegex(RuntimeError, 'Rosetta is prohibited'):
                m.check_host('26.6')

    def test_26_6_boundary(self):
        with patch.object(m.platform, 'system', return_value='Darwin'), \
                patch.object(m.platform, 'machine', return_value='arm64'):
            for version, allowed in [('26.5', False), ('26.6', True), ('26.6.2', True), ('27.0', True)]:
                with self.subTest(version=version), \
                        patch.object(m.platform, 'mac_ver', return_value=(version, (), '')):
                    if allowed:
                        m.check_host('26.6')
                    else:
                        with self.assertRaises(RuntimeError):
                            m.check_host('26.6')
