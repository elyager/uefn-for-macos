from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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

    def test_pe_only_manifest_rejects_changed_reused_unix_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime, pe, _ = self.runtime(Path(tmp))
            manifest = {
                'schema_version': 1,
                'scope': 'Windows ARM64X ntdll only; Unix runtime reused',
                'dll_sha256': m.digest(pe),
                'unix_ntdll_sha256': '0' * 64,
            }
            with self.assertRaisesRegex(RuntimeError, 'reused Unix manifest'):
                m.validate_build_manifest(manifest, runtime)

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


class CandidateLoaderTests(unittest.TestCase):
    def test_accepts_identical_bundle_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / 'runtime'
            runtime.mkdir()
            (runtime / 'wine').write_bytes(b'arm64 loader')
            loader = root / 'Candidate.app/Contents/MacOS/wine'
            loader.parent.mkdir(parents=True)
            loader.write_bytes(b'arm64 loader')
            self.assertEqual(m.candidate_loader(runtime, loader), loader.resolve())

    def test_rejects_different_bundle_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / 'runtime'
            runtime.mkdir()
            (runtime / 'wine').write_bytes(b'arm64 loader')
            loader = root / 'other-wine'
            loader.write_bytes(b'another runtime')
            with self.assertRaisesRegex(RuntimeError, 'byte-identical'):
                m.candidate_loader(runtime, loader)


class MadeiraProfileTests(unittest.TestCase):
    @patch.object(m.madeira.suite, 'load_config')
    @patch.object(m.native, 'base_environment')
    def test_direct_environment_ignores_vulkan_tuning_and_never_uses_native_vulkan_profile(self, baseline, config):
        config.return_value = {'environment': {
            'FEX_TSOENABLED': '0', 'VKMT_WOW64_SYNC_METRICS': '1',
            'VKD3D_FEATURE_LEVEL': '12_2', 'VKD3D_SHADER_MODEL': '6_6',
            'MVK_CONFIG_LOG_LEVEL': '3'}}
        env = m.candidate_environment(Path('/stage/runtime'), Path('/candidate/prefix'),
            None, madeira_stage=Path('/stage'), work=Path('/run/state'))
        baseline.assert_not_called()
        self.assertEqual(env['WINEBUILDDIR'], '/stage/runtime')
        self.assertEqual(env['WINESERVER'], '/stage/runtime/server/wineserver')
        self.assertEqual(env['VKMT_WOW64_SYNC_METRICS'], '1')
        self.assertEqual(env['VKMT_STEAM_BOOTSTRAP_WAKE_RECOVERY'], '1')
        for key in env:
            self.assertFalse(key.startswith(('VKD3D_', 'MVK_', 'VK_ICD_')))
        self.assertNotIn('DYLD_INSERT_LIBRARIES', env)

    @patch.object(m.madeira, 'environment')
    def test_direct_profile_has_only_window_diagnostic_and_no_capability_overrides(self, environment):
        environment.return_value = {
            'WINEDLLOVERRIDES': 'd3d12,dxgi,winemetal=n,b;madeira_d3d12=n;d3d12core=',
            'WINEPREFIX': '/candidate/prefix', 'WINEBUILDDIR': '/stage/runtime',
        }
        env = m.candidate_environment(Path('/stage/runtime'), Path('/candidate/prefix'),
            None, Path('/window-probe.dylib'), madeira_stage=Path('/stage'), work=Path('/run/state'))
        self.assertEqual(env['DYLD_INSERT_LIBRARIES'], '/window-probe.dylib')
        self.assertIn('d3d12core=', env['WINEDLLOVERRIDES'])
        self.assertIn('vcruntime140=n,b', env['WINEDLLOVERRIDES'])
        for key in ('VKD3D_FEATURE_LEVEL', 'VKD3D_SHADER_MODEL', 'VKD3D_CONFIG', 'VK_ICD_FILENAMES'):
            self.assertNotIn(key, env)
        environment.assert_called_once_with(Path('/stage/runtime'), Path('/candidate/prefix'), Path('/run/state'))

    def test_direct_profile_rejects_vulkan_shader_shim(self):
        with self.assertRaisesRegex(RuntimeError, 'cannot load the Vulkan Metal shim'):
            m.candidate_environment(Path('/stage/runtime'), Path('/candidate/prefix'),
                Path('/old-shim.dylib'), madeira_stage=Path('/stage'))

    @patch.object(m.madeira, 'validate_stage')
    def test_stage_selection_rejects_other_runtime(self, validate):
        validate.return_value = {'runtime': '/stage/runtime'}
        with self.assertRaisesRegex(RuntimeError, 'selected runtime'):
            m.validate_madeira_stage(Path('/stage'), Path('/another/runtime'))

    @patch.object(m, 'validate_madeira_stage')
    def test_direct_provider_staging_detaches_links_without_overwriting_original(self, validate):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'stage/prefix/drive_c/windows/system32'
            source.mkdir(parents=True)
            prefix = root / 'editor-prefix'
            target = prefix / 'drive_c/windows/system32'
            target.mkdir(parents=True)
            old = root / 'preserved.dll'
            old.write_bytes(b'old provider')
            for name in m.madeira.PE_NAMES:
                (source / name).write_bytes(name.encode())
                (target / name).symlink_to(old)
            validate.return_value = {'prefix': str(root / 'stage/prefix')}
            m.stage_madeira_providers(root / 'stage', root / 'stage/runtime', prefix)
            self.assertEqual(old.read_bytes(), b'old provider')
            for name in m.madeira.PE_NAMES:
                self.assertFalse((target / name).is_symlink())
                self.assertEqual((target / name).read_bytes(), name.encode())


if __name__ == '__main__':
    unittest.main()
