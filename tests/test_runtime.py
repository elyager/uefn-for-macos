import importlib.util
import json
import hashlib
import shutil
import tarfile
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('runtime', Path(__file__).resolve().parents[1] / 'scripts/runtime.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
CONFIG = json.loads((m.ROOT / 'uefn-runtime.json').read_text())


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='uefn-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(m, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps(CONFIG))
        self.r = m.Runtime(self.config)
        for path in (self.r.launcher, self.r.contents / 'SharedSupport/wine/bin/wine',
                     self.r.contents / 'Frameworks/renderer/d3dmetal/external/libd3dshared.dylib',
                     self.r.prefix / 'system.reg'):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            path.chmod(0o700)
        self.r.plist.write_bytes(plistlib.dumps({**self.r.settings(), 'Unrelated': 'keep'}))

    def test_path_escape_and_symlink_refused(self):
        for value in ('../other', '/tmp/other'):
            with self.assertRaises(RuntimeError):
                m.safe_path(self.root, value)
        (self.root / 'redirect').symlink_to('/tmp')
        with self.assertRaises(RuntimeError):
            m.safe_path(self.root, 'redirect/file')

    def test_repair_backs_up_and_preserves_unrelated_settings(self):
        data = plistlib.loads(self.r.plist.read_bytes())
        data['D3DMETAL'] = 0
        original = plistlib.dumps(data)
        self.r.plist.write_bytes(original)
        self.r.configure()
        self.r.check(game=False)
        self.assertEqual(plistlib.loads(self.r.plist.read_bytes())['Unrelated'], 'keep')
        backups = list(self.r.contents.glob('Info.plist.backup-*'))
        self.assertEqual(backups[0].read_bytes(), original)
        self.r.configure()
        self.assertEqual(len(list(self.r.contents.glob('Info.plist.backup-*'))), 1)

    def test_install_clone_and_repeat_preserve_source_and_destination(self):
        src = self.root / 'source with spaces'
        exe = src / CONFIG['editor_executable']
        exe.parent.mkdir(parents=True)
        exe.write_text('fixture')
        self.r.install(str(src))
        self.assertEqual(self.r.exe.read_text(), 'fixture')
        self.r.exe.write_text('independent')
        self.assertEqual(exe.read_text(), 'fixture')
        self.r.install(str(src))
        self.assertEqual(self.r.exe.read_text(), 'independent')

    def test_game_repair_preserves_previous_installation(self):
        src = self.root / 'source'
        exe = src / CONFIG['editor_executable']
        exe.parent.mkdir(parents=True)
        exe.write_text('fresh')
        self.r.game.mkdir(parents=True)
        (self.r.game / 'old').write_text('preserved')
        self.r.install(str(src), replace=True)
        self.assertEqual(self.r.exe.read_text(), 'fresh')
        backups = list(self.r.game.parent.glob('Fortnite.backup-*'))
        self.assertEqual((backups[0] / 'old').read_text(), 'preserved')

    def test_incomplete_destination_is_not_overwritten(self):
        src = self.root / 'source'
        exe = src / CONFIG['editor_executable']
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.r.game.mkdir(parents=True)
        sentinel = self.r.game / 'preserve'
        sentinel.touch()
        with self.assertRaises(RuntimeError):
            self.r.install(str(src))
        self.assertTrue(sentinel.exists())

    def test_lock_blocks_second_operation_and_cleans_up(self):
        with patch.object(self.r, 'idle'):
            with self.r.locked():
                with self.assertRaises(RuntimeError):
                    with self.r.locked():
                        pass
            self.assertFalse((self.r.logs / '.runtime-lock').exists())

    def test_dry_configuration_does_not_write(self):
        self.r.dry = True
        before = self.r.plist.read_bytes()
        self.r.config['launch_arguments'] = '-changed'
        self.r.configure()
        self.assertEqual(self.r.plist.read_bytes(), before)

    def test_environment_isolation(self):
        with patch.dict(m.os.environ, {'WINEPREFIX': '/foreign', 'CX_BOTTLE': 'foreign', 'DYLD_LIBRARY_PATH': '/foreign'}):
            env = self.r.environment()
        self.assertNotIn('WINEPREFIX', env)
        self.assertNotIn('CX_BOTTLE', env)
        self.assertNotIn('DYLD_LIBRARY_PATH', env)

    def test_setup_from_archives_and_repeat(self):
        # Real archive extraction and plist writes; Wine initialization is a fixture.
        build = self.root / 'archive-build'
        build.mkdir()
        wrapper = build / CONFIG['archives']['wrapper']['directory']
        shutil.copytree(self.r.app, wrapper)
        shutil.rmtree(wrapper / 'Contents/SharedSupport/prefix')
        engine = build / CONFIG['archives']['engine']['directory']
        (wrapper / 'Contents/SharedSupport/wine').rename(engine)
        cache = self.root / '.runtime/downloads'
        cache.mkdir()
        config = json.loads(self.config.read_text())
        for kind, directory in [('wrapper', wrapper), ('engine', engine)]:
            archive = cache / config['archives'][kind]['url'].rsplit('/', 1)[1]
            with tarfile.open(archive, 'w:xz') as tar:
                tar.add(directory, arcname=directory.name)
            config['archives'][kind]['sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.config.write_text(json.dumps(config))
        shutil.rmtree(self.r.app)
        runtime = m.Runtime(self.config)
        actual_run = runtime.run
        calls = []
        def run(args, **kwargs):
            if len(args) > 1 and args[1] == 'WSS-wineprefixcreate':
                calls.append(args)
                runtime.prefix.mkdir(parents=True)
                (runtime.prefix / 'system.reg').touch()
            else:
                return actual_run(args, **kwargs)
        with patch.object(runtime, 'dependencies'), patch.object(runtime, 'run', side_effect=run):
            runtime.setup()
            runtime.setup()
        self.assertEqual(len(calls), 1)
        runtime.check(game=False)

    def test_no_rosetta_policy_blocks_all_cli_commands_before_side_effects(self):
        for command in ('dependencies', 'check', 'setup', 'install', 'repair', 'launch'):
            for dry in ([], ['--dry-run']):
                with self.subTest(command=command, dry=dry), \
                     patch.object(m.sys, 'argv', ['runtime.py', command, '--config', str(self.config)] + dry), \
                     patch.object(m.platform, 'system', return_value='Darwin'), \
                     patch.object(m.platform, 'machine', return_value='arm64'), \
                     patch.object(m.platform, 'mac_ver', return_value=('26.6.2', (), '')), \
                     patch.object(m.shutil, 'which', return_value='/usr/bin/tool'), \
                     patch.object(m.subprocess, 'run') as process, \
                     patch.object(m.Runtime, 'locked') as lock, \
                     patch.object(m.Runtime, 'archive') as download:
                    before = self.r.plist.read_bytes()
                    with self.assertRaisesRegex(RuntimeError, 'Rosetta prohibited'):
                        m.main()
                    process.assert_not_called()
                    lock.assert_not_called()
                    download.assert_not_called()
                    self.assertEqual(self.r.plist.read_bytes(), before)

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
             patch.object(m.platform, 'mac_ver', return_value=('26.4.1', (), '')), \
             patch.object(m.subprocess, 'run') as process:
            with self.assertRaisesRegex(RuntimeError, 'macOS 26.5'):
                self.r.dependencies()
            process.assert_not_called()

    def test_checksum_mismatch_prevents_extraction(self):
        cache = self.root / '.runtime/downloads'
        cache.mkdir()
        (cache / CONFIG['archives']['wrapper']['url'].rsplit('/', 1)[1]).write_text('corrupt')
        with self.assertRaisesRegex(RuntimeError, 'checksum mismatch'):
            self.r.archive('wrapper')


if __name__ == '__main__':
    unittest.main()
