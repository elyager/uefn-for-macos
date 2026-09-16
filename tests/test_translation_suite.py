import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from scripts.translation import translation_suite as m


class TranslationSuiteTests(unittest.TestCase):
    def test_cleanup_accepts_stopped_server_but_requires_confirmed_exit(self):
        stopped = {'exit_code': 1, 'timed_out': False}
        waited = {'exit_code': 0, 'timed_out': False}
        self.assertTrue(m.cleanup_succeeded([stopped, waited]))
        self.assertTrue(m.cleanup_succeeded([waited, waited]))
        self.assertFalse(m.cleanup_succeeded([stopped, stopped]))
        self.assertFalse(m.cleanup_succeeded([dict(stopped, exit_code=2), waited]))
        self.assertFalse(m.cleanup_succeeded([stopped, dict(waited, timed_out=True)]))

    def test_success_requires_exact_marker_zero_exit_and_no_timeout(self):
        result = {'exit_code': 0, 'timed_out': False}
        self.assertEqual(m.classify('gpu-clear', result, 'PASS gpu-clear\n'), 'PASS')
        for output in ('', 'not PASS gpu-clear\n', 'PASS gpu-clear-extra\n'):
            self.assertEqual(m.classify('gpu-clear', result, output), 'FAIL')
        self.assertEqual(m.classify('gpu-clear', dict(result, exit_code=1), 'PASS gpu-clear\n'), 'FAIL')
        self.assertEqual(m.classify('gpu-clear', dict(result, timed_out=True), 'PASS gpu-clear\n'), 'TIMEOUT')
        self.assertEqual(m.classify('dxmt-clear', result, 'PASS dxmt-clear\n'), 'PASS')
        self.assertEqual(m.classify('dxmt-clear', result, 'PASS gpu-clear\n'), 'FAIL')

    def test_unsupported_handle_is_a_regression_pass_not_feature_support(self):
        result = {'exit_code': 0, 'timed_out': False}
        self.assertEqual(m.classify('shared-handle', result, 'CreateSharedHandle=887a0004 handle=0\n'), 'PASS')
        self.assertEqual(m.classify('shared-handle', result, 'CreateSharedHandle=00000000 handle=0\n'), 'FAIL')

    def test_config_rejects_prefix_injection_and_unknown_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config.json'
            config = dict(schema_version=1, **{key: tmp for key in m.PATH_KEYS})
            for extra in ({'prefix': '/existing/editor'}, {'environment': {'WINEPREFIX': '/existing/editor'}},
                          {'environment': {'FEX_TSOENABLED': 0}}):
                path.write_text(json.dumps(dict(config, **extra)))
                with self.assertRaises(RuntimeError):
                    m.load_config(path)

    def test_config_requires_paired_dxmt_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config.json'
            config = dict(schema_version=1, **{key: tmp for key in m.PATH_KEYS})
            for extra in ({'dxmt_provider_dir': tmp}, {'dxmt_config': tmp}):
                path.write_text(json.dumps(dict(config, **extra)))
                with self.assertRaisesRegex(RuntimeError, 'configured together'):
                    m.load_config(path)

    def test_environment_does_not_inherit_runtime_overrides(self):
        config = {'runtime': '/candidate/runtime', 'environment': {'FEX_TSOENABLED': '0'}}
        from unittest.mock import patch
        with patch.dict(os.environ, {'FEX_MULTIBLOCK': '1', 'WINEPREFIX': '/editor',
                                     'DYLD_INSERT_LIBRARIES': '/unexpected', 'VK_DRIVER_FILES': '/wrong'}):
            env = m.environment(config, Path('/suite/owned'))
        self.assertEqual(env['WINEPREFIX'], '/suite/owned/prefix')
        self.assertEqual(env['FEX_TSOENABLED'], '0')
        for key in ('FEX_MULTIBLOCK', 'DYLD_INSERT_LIBRARIES', 'VK_DRIVER_FILES'):
            self.assertNotIn(key, env)

    def test_dxmt_environment_uses_same_isolated_prefix_and_native_modules(self):
        config = {'runtime': '/candidate/runtime', 'dxmt_provider_dir': '/candidate/dxmt',
                  'dxmt_config': '/candidate/dxmt.conf',
                  'metal_shader_shim': '/candidate/d3d12-shim.dylib', 'environment': {}}
        env = m.environment(config, Path('/suite/owned'), dxmt=True)
        self.assertEqual(env['WINEPREFIX'], '/suite/owned/prefix')
        self.assertEqual(env['WINEDLLOVERRIDES'],
                         'd3d11,dxgi,winemetal=n,b;d3d12,d3d12core=b')
        self.assertEqual(env['DXMT_CONFIG_FILE'], '/candidate/dxmt.conf')
        self.assertEqual(env['DXMT_SHADER_CACHE_PATH'], '/suite/owned/cache/dxmt-shaders')
        self.assertNotIn('DYLD_INSERT_LIBRARIES', env)

    def test_different_binary_or_settings_gets_a_different_prefix(self):
        first = m.candidate_key({'runtime': '/candidate', 'environment': {}}, {'sha': 'one'})
        self.assertNotEqual(first, m.candidate_key({'runtime': '/candidate', 'environment': {}}, {'sha': 'two'}))
        self.assertNotEqual(first, m.candidate_key({'runtime': '/candidate', 'environment': {'FEX_TSOENABLED': '1'}}, {'sha': 'one'}))

    def test_dxmt_overlay_does_not_duplicate_persistent_prefix(self):
        inputs = {'files': {'wine': {'sha256': 'base'}, 'dxmt-d3d11': {'sha256': 'one'}},
                  'native_architectures': {'wine': 'arm64', 'dxmt-winemetal-so': 'arm64'}}
        changed = {'files': {'wine': {'sha256': 'base'}, 'dxmt-d3d11': {'sha256': 'two'}},
                   'native_architectures': dict(inputs['native_architectures'])}
        config = {'runtime': '/candidate', 'dxmt_provider_dir': '/one', 'dxmt_config': '/one.conf'}
        other = dict(config, dxmt_provider_dir='/two', dxmt_config='/two.conf')
        self.assertEqual(m.candidate_key(config, inputs), m.candidate_key(other, changed))

    def test_lock_refuses_overlapping_runs_and_releases_after_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'fixture'):
                with m.locked(workspace):
                    with self.assertRaisesRegex(RuntimeError, 'already being tested'):
                        with m.locked(workspace):
                            self.fail('Concurrent lock was allowed')
                    raise ValueError('fixture')
            with m.locked(workspace):
                pass

    def test_timeout_stops_only_the_test_process_and_preserves_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            log = cwd / 'timeout.log'
            result = m.run_command([sys.executable, '-u', '-c',
                                    'import time; print("started"); time.sleep(10)'],
                                   os.environ.copy(), cwd, log, 0.15)
            self.assertTrue(result['timed_out'])
            self.assertEqual(result['exit_code'], 124)
            self.assertIn('started', log.read_text())
            with self.assertRaises(ProcessLookupError):
                os.kill(result['pid'], 0)

    def test_reused_prefix_detects_tampered_provider_without_launching_wine(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / 'prefix').mkdir()
            (workspace / 'prefix/system.reg').write_text('fixture')
            dll = workspace / 'candidate.dll'
            dll.write_bytes(b'expected')
            m.save(workspace / 'prepared.json', {'inputs': {}, 'staged': {'candidate.dll': m.digest(dll)}})
            dll.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError, 'Test copy changed'):
                m.prepare({}, {}, workspace, {}, workspace, 1)

    def test_dxmt_provider_swap_restores_files_symlinks_and_missing_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            system32 = workspace / 'prefix/drive_c/windows/system32'
            system32.mkdir(parents=True)
            (system32 / 'd3d11.dll').write_bytes(b'original-d3d11')
            (system32 / 'original-dxgi.dll').write_bytes(b'original-dxgi')
            (system32 / 'dxgi.dll').symlink_to('original-dxgi.dll')
            sources = {}
            for name, input_name in m.DXMT_PREFIX_FILES.items():
                source = workspace / ('source-' + name)
                source.write_bytes(('dxmt-' + name).encode())
                sources[input_name] = {'path': str(source), 'sha256': m.digest(source)}
            with self.assertRaisesRegex(ValueError, 'fixture'):
                with m.staged_dxmt_provider(workspace, {'files': sources}):
                    for name in m.DXMT_PREFIX_FILES:
                        self.assertEqual((system32 / name).read_bytes(), ('dxmt-' + name).encode())
                    raise ValueError('fixture')
            self.assertEqual((system32 / 'd3d11.dll').read_bytes(), b'original-d3d11')
            self.assertTrue((system32 / 'dxgi.dll').is_symlink())
            self.assertEqual(os.readlink(system32 / 'dxgi.dll'), 'original-dxgi.dll')
            self.assertFalse((system32 / 'winemetal.dll').exists())
            self.assertFalse((workspace / 'provider-swap.json').exists())


if __name__ == '__main__':
    unittest.main()
