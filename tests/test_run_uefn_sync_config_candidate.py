from pathlib import Path
import tempfile
import unittest

from scripts.candidates import run_uefn_sync_config_candidate as m


class BuildManifestTests(unittest.TestCase):
    def runtime(self, root):
        runtime = root / 'runtime'
        pe = runtime / 'dlls/ntdll/aarch64-windows/ntdll.dll'
        unix = runtime / 'dlls/ntdll/ntdll.so'
        pe.parent.mkdir(parents=True)
        unix.parent.mkdir(parents=True, exist_ok=True)
        pe.write_bytes(b'pe')
        unix.write_bytes(b'unix')
        return runtime, pe, unix

    def test_accepts_pe_only_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, pe, _ = self.runtime(Path(tmp))
            manifest = {
                'schema_version': 1,
                'scope': 'Windows ARM64X ntdll only; Unix runtime reused',
                'dll_sha256': m.digest(pe),
            }
            self.assertEqual(m.validate_build_manifest(manifest, runtime),
                             'pe-only')

    def test_accepts_verified_native_function_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, pe, unix = self.runtime(Path(tmp))
            manifest = {
                'schema_version': 1,
                'candidate_pe': {'sha256': m.digest(pe)},
                'native_dll_sha256': m.digest(unix),
                'native_replacement': {
                    'status': 'SOURCE_FUNCTION_REPLACEMENT',
                    'function': '_signal_set_full_context',
                    'baseline_function_reproduced_exactly': True,
                    'unwind_prologue_and_epilogue_unchanged': True,
                },
            }
            self.assertEqual(m.validate_build_manifest(manifest, runtime),
                             'pe-plus-native-function-replacement')

    def test_rejects_native_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, pe, _ = self.runtime(Path(tmp))
            manifest = {
                'schema_version': 1,
                'candidate_pe': {'sha256': m.digest(pe)},
                'native_dll_sha256': '0' * 64,
                'native_replacement': {
                    'status': 'SOURCE_FUNCTION_REPLACEMENT',
                    'function': '_signal_set_full_context',
                    'baseline_function_reproduced_exactly': True,
                    'unwind_prologue_and_epilogue_unchanged': True,
                },
            }
            with self.assertRaisesRegex(RuntimeError, 'native ntdll'):
                m.validate_build_manifest(manifest, runtime)


if __name__ == '__main__':
    unittest.main()
