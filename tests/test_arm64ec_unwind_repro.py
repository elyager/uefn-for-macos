import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / 'scripts/arm64ec_unwind_repro.py'
sys.path.insert(0, str(MODULE.parent))
spec = importlib.util.spec_from_file_location('arm64ec_unwind_repro', MODULE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Arm64ECUnwindReproTests(unittest.TestCase):
    def test_success_requires_marker_and_zero_exit(self):
        checks = m.classify(
            0, ('ARM64EC_SSE42_AVAILABLE\nARM64EC_CRC32_EXECUTED\n'
                'ARM64EC_CRC32_CORRECT\n'
                'ARM64EC_DLL_LOAD_BEGIN\n'
                'ARM64EC_DLL_LOAD_OK\nARM64EC_ENGINE_SHA1_CORRECT\nARM64EC_ENGINE_RSA_CORRECT\n'))
        self.assertTrue(checks['startup_path_passed'])
        self.assertFalse(checks['known_blocker_reproduced'])

    def test_known_blocker_requires_exact_failure_shape(self):
        output = '''
ARM64EC_DLL_LOAD_BEGIN
dispatch_exception code=c0000005 (EXCEPTION_ACCESS_VIOLATION)
dispatch_exception info[0]=0000000000000008
call_seh_handlers invalid frame 304340008 (300518000-301510000)
NtRaiseException Exception frame is not in stack limits
'''
        checks = m.classify(5, output)
        self.assertFalse(checks['startup_path_passed'])
        self.assertTrue(checks['known_blocker_reproduced'])

    def test_success_rejects_remaining_fault_signatures(self):
        for signature in (
            'EXCEPTION_ACCESS_VIOLATION\ninfo[0]=0000000000000008\n',
            'invalid frame\nException frame is not in stack limits\n',
        ):
            with self.subTest(signature=signature):
                checks = m.classify(
                    0, 'ARM64EC_SSE42_AVAILABLE\nARM64EC_DLL_LOAD_BEGIN\n' + signature +
                    'ARM64EC_CRC32_EXECUTED\nARM64EC_CRC32_CORRECT\n'
                    'ARM64EC_DLL_LOAD_OK\nARM64EC_ENGINE_SHA1_CORRECT\nARM64EC_ENGINE_RSA_CORRECT\n')
                self.assertFalse(checks['startup_path_passed'])

    def test_success_requires_actual_engine_sha1_correctness(self):
        for marker in ('', 'ARM64EC_ENGINE_SHA1_INCORRECT\n',
                       'ARM64EC_ENGINE_SHA1_UNAVAILABLE\n'):
            with self.subTest(marker=marker):
                checks = m.classify(
                    0, 'ARM64EC_SSE42_AVAILABLE\nARM64EC_CRC32_EXECUTED\n'
                    'ARM64EC_CRC32_CORRECT\nARM64EC_DLL_LOAD_BEGIN\n'
                    'ARM64EC_DLL_LOAD_OK\n' + marker)
                self.assertFalse(checks['startup_path_passed'])

    def test_success_requires_actual_engine_rsa_correctness(self):
        for marker in ('', 'ARM64EC_ENGINE_RSA_INCORRECT\n'):
            with self.subTest(marker=marker):
                checks = m.classify(
                    0, 'ARM64EC_SSE42_AVAILABLE\nARM64EC_CRC32_EXECUTED\n'
                    'ARM64EC_CRC32_CORRECT\nARM64EC_DLL_LOAD_BEGIN\n'
                    'ARM64EC_DLL_LOAD_OK\nARM64EC_ENGINE_SHA1_CORRECT\n' + marker)
                self.assertFalse(checks['startup_path_passed'])

    def test_success_rejects_incorrect_crc32(self):
        checks = m.classify(
            0, ('ARM64EC_SSE42_AVAILABLE\nARM64EC_CRC32_EXECUTED\n'
                'ARM64EC_CRC32_INCORRECT\nARM64EC_DLL_LOAD_BEGIN\n'
                'ARM64EC_DLL_LOAD_OK\n'))
        self.assertFalse(checks['startup_path_passed'])

    def test_success_rejects_missing_sse42(self):
        checks = m.classify(
            0, ('ARM64EC_SSE42_MISSING\nARM64EC_DLL_LOAD_BEGIN\n'
                'ARM64EC_DLL_LOAD_OK\n'))
        self.assertFalse(checks['startup_path_passed'])

    def test_unrelated_failure_is_not_mislabeled(self):
        checks = m.classify(5, 'ARM64EC_DLL_LOAD_BEGIN\nmissing dependency\n')
        self.assertFalse(checks['startup_path_passed'])
        self.assertFalse(checks['known_blocker_reproduced'])

    def test_build_targets_x86_64_windows(self):
        command = [str(value) for value in m.build_command('zig', Path('out.exe'))]
        self.assertIn('x86_64-windows-gnu', command)
        self.assertIn('-nostdlib', command)
        self.assertIn('-msse4.2', command)
        self.assertIn('-lkernel32', command)

    def test_memory_trace_has_larger_execution_budget(self):
        self.assertEqual(m.execution_timeout(False), 60)
        self.assertEqual(m.execution_timeout(True), 120)

    def test_candidate_provider_directory_requires_matching_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider_dir = Path(tmp)
            (provider_dir / 'xtajit.dll').write_bytes(b'wow64')
            with self.assertRaisesRegex(RuntimeError,
                                        'Candidate provider missing: xtajit64.dll'):
                m.resolve_cpu_providers(provider_dir)
            (provider_dir / 'xtajit64.dll').write_bytes(b'arm64ec')
            providers = m.resolve_cpu_providers(provider_dir)
            self.assertEqual(set(providers), {'xtajit.dll', 'xtajit64.dll'})


if __name__ == '__main__':
    unittest.main()
