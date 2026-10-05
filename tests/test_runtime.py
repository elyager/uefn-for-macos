import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts.runtime import common
from scripts.runtime import runtime as m

CONFIG = json.loads((m.ROOT / 'config/uefn-runtime.json').read_text())


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='uefn-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(m, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps({**CONFIG, 'wrapper': '.runtime/UEFN.app'}))
        self.r = m.Runtime(self.config)
        self.engine = self.r.game / 'FortniteGame/Binaries/Win64/UnrealEditorFortnite-Engine-Win64-Shipping.dll'
        self.paths = (self.r.launcher, self.r.contents / 'SharedSupport/wine/bin/wine',
                      self.r.contents / 'Frameworks/renderer/d3dmetal/external/libd3dshared.dylib',
                      self.r.exe, self.engine)
        for path in (*self.paths, self.r.prefix / 'system.reg'):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'fixture')
            path.chmod(0o700)
        self.r.plist.write_bytes(plistlib.dumps({**self.r.settings(), 'Unrelated': 'keep'}))
        self.manifest = {'schema_version': 1, 'wrapper': self.r.config['wrapper'],
                         'files': {str(path.relative_to(self.r.app)): common.digest(path) for path in self.paths}}
        self.r.manifest.write_text(json.dumps(self.manifest))

    def test_path_escape_and_symlink_refused(self):
        for value in ('../other', '/tmp/other'):
            with self.assertRaises(RuntimeError):
                m.safe_path(self.root, value)
        (self.root / 'redirect').symlink_to('/tmp')
        with self.assertRaises(RuntimeError):
            m.safe_path(self.root, 'redirect/file')

    def test_installed_app_path_is_used_without_creating_another_wrapper(self):
        self.config.write_text(json.dumps({**CONFIG, 'wrapper': '/Applications/UEFN Rossetta.app'}))
        runtime = m.Runtime(self.config)
        self.assertEqual(runtime.app, Path('/Applications/UEFN Rossetta.app'))
        self.assertEqual(runtime.manifest, self.root / '.runtime/rosetta-manifest.json')

    def test_external_or_nested_installed_paths_are_rejected(self):
        for wrapper in ('/tmp/UEFN.app', '/Applications/nested/UEFN.app',
                        '/Applications/../UEFN.app', '/Applications/UEFN'):
            self.config.write_text(json.dumps({**CONFIG, 'wrapper': wrapper}))
            with self.subTest(wrapper=wrapper), self.assertRaises(RuntimeError):
                m.Runtime(self.config)

    def test_check_preserves_existing_wrapper_and_creates_no_logs(self):
        before = {path: path.read_bytes() for path in self.r.app.rglob('*') if path.is_file()}
        self.r.check()
        after = {path: path.read_bytes() for path in self.r.app.rglob('*') if path.is_file()}
        self.assertEqual(before, after)
        self.assertFalse(self.r.logs.exists())

    def test_setting_mismatch_fails_without_repairing_wrapper(self):
        data = plistlib.loads(self.r.plist.read_bytes())
        data['D3DMETAL'] = 0
        before = plistlib.dumps(data)
        self.r.plist.write_bytes(before)
        with self.assertRaisesRegex(RuntimeError, 'setting mismatch: D3DMETAL'):
            self.r.check()
        self.assertEqual(self.r.plist.read_bytes(), before)

    def test_binary_hash_mismatch_stops_check(self):
        self.engine.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError, 'binary hash mismatch'):
            self.r.check()

    def test_incomplete_manifest_is_rejected(self):
        self.manifest['files'].pop(str(self.engine.relative_to(self.r.app)))
        self.r.manifest.write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(RuntimeError, 'manifest is incomplete'):
            self.r.check()

    def test_missing_manifest_is_rejected(self):
        self.r.manifest.unlink()
        with self.assertRaisesRegex(RuntimeError, 'manifest missing'):
            self.r.check()

    def test_environment_isolation(self):
        foreign = {'WINEPREFIX': '/foreign', 'WINEDLLPATH': '/foreign',
                   'CX_BOTTLE': 'foreign', 'DYLD_LIBRARY_PATH': '/foreign',
                   'FEX_TSOENABLED': '1', 'VKD3D_CONFIG': 'foreign',
                   'DXMT_CONFIG_FILE': '/foreign', 'MVK_CONFIG_LOG_LEVEL': '3',
                   'MADEIRA_DEBUG': '1', 'UEFN_WINDOW_PROBE': '/foreign'}
        with patch.dict(m.os.environ, foreign):
            env = self.r.environment()
        for key in foreign:
            self.assertNotIn(key, env)

    def test_log_pruning_keeps_current_and_two_latest_rosetta_runs_only(self):
        self.r.logs.mkdir()
        runs = [self.r.logs / ('rosetta-20261003-12000' + str(index) + '-123')
                for index in range(6)]
        for path in runs:
            path.mkdir()
            (path / 'launcher.log').write_text('fixture')
        other = self.r.logs / 'native-20261003-120001-456'
        other.mkdir()
        redirected = self.r.logs / 'rosetta-20261003-120009-789'
        redirected.symlink_to(other, target_is_directory=True)
        # Preserve the current run even if the clock moved backwards.
        m.prune_logs(self.r.logs, runs[0])
        self.assertEqual([path for path in runs if path.exists()], [runs[0], runs[4], runs[5]])
        self.assertTrue(other.is_dir())
        self.assertTrue(redirected.is_symlink())

    def test_rosetta_host_check_uses_only_existing_receipt(self):
        with patch.object(m.platform, 'system', return_value='Darwin'), \
             patch.object(m.platform, 'machine', return_value='arm64'), \
             patch.object(m.platform, 'mac_ver', return_value=('14.6', (), '')), \
             patch.object(m.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as process:
            self.r.dependencies()
        process.assert_called_once_with(
            ['/usr/sbin/pkgutil', '--pkg-info', 'com.apple.pkg.RosettaUpdateAuto'],
            capture_output=True, text=True, timeout=10)

    def test_missing_rosetta_is_not_installed(self):
        with patch.object(m.platform, 'system', return_value='Darwin'), \
             patch.object(m.platform, 'machine', return_value='arm64'), \
             patch.object(m.platform, 'mac_ver', return_value=('27.0', (), '')), \
             patch.object(m.subprocess, 'run', return_value=SimpleNamespace(returncode=1)) as process:
            with self.assertRaisesRegex(RuntimeError, 'existing Rosetta'):
                self.r.dependencies()
        self.assertEqual(process.call_count, 1)

    def test_translated_python_is_rejected_without_execution(self):
        with patch.object(m.platform, 'system', return_value='Darwin'), \
             patch.object(m.platform, 'machine', return_value='x86_64'), \
             patch.object(m.subprocess, 'run') as process:
            with self.assertRaisesRegex(RuntimeError, 'Native Apple Silicon Python'):
                self.r.dependencies()
            process.assert_not_called()

    def test_old_macos_is_rejected_without_execution(self):
        with patch.object(m.platform, 'system', return_value='Darwin'), \
             patch.object(m.platform, 'machine', return_value='arm64'), \
             patch.object(m.platform, 'mac_ver', return_value=('14.5.1', (), '')), \
             patch.object(m.subprocess, 'run') as process:
            with self.assertRaisesRegex(RuntimeError, 'macOS 14.6'):
                self.r.dependencies()
            process.assert_not_called()

    def test_dry_run_does_not_create_logs_lock_or_process(self):
        with patch.object(m.sys, 'argv', ['runtime.py', 'launch', '--config', str(self.config), '--dry-run']), \
             patch.object(m.Runtime, 'dependencies'), \
             patch.object(m.Runtime, 'locked') as locked, \
             patch.object(m.subprocess, 'Popen') as process:
            self.assertEqual(m.main(), 0)
        locked.assert_not_called()
        process.assert_not_called()
        self.assertFalse(self.r.logs.exists())
        self.assertFalse((self.root / '.runtime/.uefn-operation.lock').exists())

    def test_shared_lock_blocks_native_operation_and_releases(self):
        with patch.object(common, 'require_editor_idle'), patch.object(self.r, 'idle'):
            with self.r.locked():
                with self.assertRaisesRegex(RuntimeError, 'Another UEFN operation'):
                    with common.exclusive_operation(self.root):
                        pass
            with common.exclusive_operation(self.root):
                pass

    def test_idle_rejects_only_selected_wrapper_executables(self):
        with patch.object(m.subprocess, 'run', return_value=SimpleNamespace(
                returncode=0, stdout='/Applications/CrossOver.app/Contents/MacOS/wine\n')):
            self.r.idle()
        with patch.object(m.subprocess, 'run', return_value=SimpleNamespace(
                returncode=0, stdout=str(self.r.launcher) + '\n')):
            with self.assertRaisesRegex(RuntimeError, 'Rosetta runtime is running'):
                self.r.idle()

    def test_interrupt_terminates_only_owned_launcher(self):
        process = Mock()
        process.wait.side_effect = [KeyboardInterrupt, 0]
        process.poll.return_value = None
        self.assertEqual(m.Runtime.wait_owned_launcher(process), 130)
        process.terminate.assert_called_once_with()
        process.kill.assert_not_called()

    def test_interrupt_escalates_only_owned_unresponsive_launcher(self):
        process = Mock()
        process.wait.side_effect = [KeyboardInterrupt, subprocess.TimeoutExpired('fixture', 10), -9]
        process.poll.return_value = None
        self.assertEqual(m.Runtime.wait_owned_launcher(process), 130)
        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()

    def test_interrupt_does_not_signal_finished_process(self):
        process = Mock()
        process.wait.side_effect = KeyboardInterrupt
        process.poll.return_value = 0
        self.assertEqual(m.Runtime.wait_owned_launcher(process), 130)
        process.terminate.assert_not_called()
        process.kill.assert_not_called()


if __name__ == '__main__':
    unittest.main()
