import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / 'scripts/macos26_builder.py'
sys.path.insert(0, str(MODULE.parent))
spec = importlib.util.spec_from_file_location('macos26_builder', MODULE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class MacOS26BuilderTests(unittest.TestCase):
    def test_candidate_hash_mismatch_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            for relative in m.NTDLL_HASHES:
                path = runtime / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'wrong')
            with self.assertRaisesRegex(RuntimeError, 'Candidate hash mismatch'):
                m.validate_candidate(runtime)

    def test_exact_candidate_hashes_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            contents = {}
            for index, relative in enumerate(m.NTDLL_HASHES):
                contents[relative] = f'fixture-{index}'.encode()
                path = runtime / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(contents[relative])
            expected = {path: hashlib.sha256(data).hexdigest()
                        for path, data in contents.items()}
            with patch.object(m, 'NTDLL_HASHES', expected):
                self.assertEqual(m.validate_candidate(runtime), expected)

    def test_existing_destination_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            destination = root / 'destination'
            source.mkdir()
            destination.mkdir()
            sentinel = destination / 'preserve'
            sentinel.write_text('keep')
            with self.assertRaisesRegex(RuntimeError, 'already exists'):
                m.clone_candidate(source, destination)
            self.assertEqual(sentinel.read_text(), 'keep')

    def test_patch_dependency_is_loader_relative(self):
        self.assertEqual(m.SHIM_REFERENCE,
                         '@loader_path/libvkmt-macos26-compat.dylib')
        self.assertNotIn('/Users/', m.SHIM_REFERENCE)

    def test_only_known_ntdll_copies_are_patch_targets(self):
        self.assertEqual(set(m.NTDLL_HASHES), {
            'wine/build-ec/dlls/ntdll/ntdll.so',
            'wine/build-ec/dxmt-v0.80/aarch64-unix/ntdll.so',
        })

    def test_pipe2_fallback_rejects_unknown_flags_and_preserves_errno(self):
        source = m.COMPAT_SOURCE.read_text()
        self.assertIn('flags & ~(O_CLOEXEC | O_NONBLOCK)', source)
        self.assertIn('saved = errno;', source)
        self.assertIn('errno = saved;', source)

    def test_shim_reports_windows_cache_line_size_to_wine(self):
        source = m.COMPAT_SOURCE.read_text()
        self.assertIn('!strcmp(name, "hw.cachelinesize")', source)
        self.assertIn('windows_cache_line_size = 64', source)
        self.assertIn('dlsym(RTLD_NEXT, "sysctlbyname")', source)


if __name__ == '__main__':
    unittest.main()
