"""Exercise the pinned native runtime patch without changing the installed runtime."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.runtime import wine_watcher_fix as m


SOURCE = Path(os.environ.get('UEFN_WATCHER_TEST_BINARY', str(
    Path.home() / 'Library/Application Support/UEFN MetalSharp/MetalSharp-Wine.app/Contents/MacOS/wineserver')))


@unittest.skipUnless(SOURCE.is_file(), 'Set UEFN_WATCHER_TEST_BINARY to the pinned Wine 6.0 ARM64 wineserver')
class WatcherFixTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='wine-watcher-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runtime = self.root / 'Wine.app'
        self.targets = [self.runtime / name for name in m.SERVER_PATHS]
        for target in self.targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE, target)
        # The installed runtime can already be in experimental mode.
        m.install(self.runtime, 50)

    def test_signed_patch_and_standard_mode_round_trip(self):
        candidate = self.root / 'candidate'
        m.build(SOURCE, candidate, 500)
        self.assertEqual(m.poll_interval(candidate), 500)
        self.assertTrue(os.access(candidate, os.X_OK))
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', candidate], check=True)
        restored = self.root / 'restored'
        m.build(candidate, restored, 50)
        self.assertEqual(m.poll_interval(restored), 50)
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', restored], check=True)

    def test_unknown_binary_is_rejected_before_output_is_created(self):
        target = self.targets[0]
        data = bytearray(target.read_bytes())
        data[0x3000] ^= 1
        target.write_bytes(data)
        output = self.root / 'candidate'
        with self.assertRaisesRegex(ValueError, 'Unexpected'):
            m.build(target, output, 500)
        self.assertFalse(output.exists())

    def test_both_loader_paths_are_updated_idempotently_and_reversible(self):
        m.install(self.runtime, 500)
        self.assertEqual([m.poll_interval(p) for p in self.targets], [500, 500])
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in self.targets]
        m.install(self.runtime, 500)
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns) for p in self.targets])
        m.install(self.runtime, 50)
        self.assertEqual([m.poll_interval(p) for p in self.targets], [50, 50])

    def test_second_unknown_copy_prevents_partial_upgrade(self):
        original = self.targets[0].read_bytes()
        self.targets[1].write_bytes(b'unknown runtime')
        with self.assertRaisesRegex(ValueError, 'Unexpected'):
            m.install(self.runtime, 500)
        self.assertEqual(self.targets[0].read_bytes(), original)

    def test_signing_failure_leaves_existing_runtime_untouched(self):
        before = [p.read_bytes() for p in self.targets]
        with patch.object(m.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'codesign')):
            with self.assertRaises(subprocess.CalledProcessError):
                m.install(self.runtime, 500)
        self.assertEqual([p.read_bytes() for p in self.targets], before)

    def test_failed_second_replace_rolls_back_first_copy(self):
        before = [p.read_bytes() for p in self.targets]
        replace = Path.replace

        def fail_second(source, destination):
            if source.name == 'new-1':
                raise OSError('simulated replacement failure')
            return replace(source, destination)

        with patch.object(Path, 'replace', fail_second):
            with self.assertRaisesRegex(OSError, 'simulated'):
                m.install(self.runtime, 500)
        self.assertEqual([p.read_bytes() for p in self.targets], before)


if __name__ == '__main__':
    unittest.main()
