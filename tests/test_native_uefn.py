import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts.runtime import native_uefn as m


class NativeUEFNCandidateTests(unittest.TestCase):
    def test_metal_shim_rejects_d3d11_or_missing_library(self):
        with mock.patch.object(m, 'check'):
            with tempfile.TemporaryDirectory() as tmp:
                shim = Path(tmp) / 'shim.dylib'
                shim.write_bytes(b'candidate')
                with self.assertRaisesRegex(RuntimeError, 'D3D12-only'):
                    m.launch(True, rhi='d3d11', metal_shader_shim=shim)
                with self.assertRaisesRegex(RuntimeError, 'D3D12-only'):
                    m.launch(True, retry_d3d11=True, metal_shader_shim=shim)
                with self.assertRaisesRegex(RuntimeError, 'shim missing'):
                    m.launch(True, metal_shader_shim=Path(tmp) / 'missing')

    def test_editor_command_uses_selected_game(self):
        command = m.editor_command(Path('/runtime/build'), Path('/game'))
        self.assertEqual(command[1], '/game/' + str(m.EDITOR_RELATIVE))
        self.assertIn('-r.RayTracing=0', command)
        self.assertNotIn('-nocrashreports', command)
        self.assertNotIn('-noexceptionhandler', command)

    def test_editor_command_accepts_d3d11(self):
        command = m.editor_command(Path('/runtime/build'), Path('/game'), rhi='d3d11')
        self.assertIn('-d3d11', command)

    def test_editor_command_accepts_dx11_alias(self):
        command = m.editor_command(
            Path('/runtime/build'), Path('/game'), rhi='d3d11',
            d3d11_flag='dx11')
        self.assertIn('-dx11', command)
        self.assertNotIn('-d3d11', command)

    def test_editor_command_accepts_sm5_with_d3d11(self):
        command = m.editor_command(
            Path('/runtime/build'), Path('/game'), rhi='d3d11', sm5=True)
        self.assertIn('-d3d11', command)
        self.assertIn('-sm5', command)

    def test_rhi_environment_uses_matching_graphics_pair(self):
        self.assertEqual(
            m.rhi_overrides('d3d11'),
            'd3d11,dxgi=n,b;d3d12,d3d12core=b')
        self.assertEqual(
            m.rhi_overrides('d3d12'),
            'd3d12,d3d12core,dxgi=n,b;d3d11=b')

    def test_explicit_rhi_provider_dir_resolves_candidate_graphics_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp)
            for name in m.RHI_PROVIDER_FILES['d3d12']:
                (candidate / name).write_bytes(b'candidate-' + name.encode())

            providers = m.check_rhi_provider('d3d12', candidate)

            self.assertEqual(
                set(providers), {'d3d12.dll', 'd3d12core.dll', 'dxgi.dll'})
            self.assertEqual(
                {name: path.read_bytes() for name, path in providers.items()},
                {name: b'candidate-' + name.encode()
                 for name in providers})

    def test_editor_command_can_request_sm5(self):
        command = m.editor_command(
            Path('/runtime/build'), Path('/game'), rhi='d3d12', sm5=True)
        self.assertIn('-sm5', command)

    def test_editor_command_can_disable_sm6(self):
        command = m.editor_command(
            Path('/runtime/build'), Path('/game'), rhi='d3d12',
            force_disable_sm6=True)
        self.assertIn('-ForceDisableSM6', command)

    def test_editor_command_can_disable_cef_gpu(self):
        command = m.editor_command(
            Path('/runtime/build'), Path('/game'), rhi='d3d12',
            disable_cef_gpu=True)
        self.assertIn('-r.CEFGPUAcceleration=0', command)

    def test_stage_cef_gpu_config_writes_engine_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_root = (Path(tmp) / 'drive_c/users/elyager/AppData/Local/'
                           'UnrealEditorFortnite/Saved/Config/WindowsEditor')
            config_root.mkdir(parents=True)
            m.stage_cef_gpu_config(Path(tmp))
            self.assertEqual(
                (config_root / 'Engine.ini').read_text(),
                '[ConsoleVariables]\nr.CEFGPUAcceleration=0\n')

    def test_base_environment_can_override_vkd3d_feature_level(self):
        env = m.base_environment(vkd3d_feature_level='12_2')
        self.assertEqual(env['VKD3D_FEATURE_LEVEL'], '12_2')

    def test_base_environment_can_override_vkd3d_shader_model(self):
        env = m.base_environment(vkd3d_shader_model='6_6')
        self.assertEqual(env['VKD3D_SHADER_MODEL'], '6_6')

    def test_base_environment_can_enable_vkd3d_diagnostics(self):
        with mock.patch.dict(m.os.environ, {'VKMT_VKD3D_DEBUG': 'all'}):
            env = m.base_environment()
        self.assertEqual(env['VKD3D_DEBUG'], 'all')

    def test_base_environment_can_override_vkd3d_present_pacing(self):
        overrides = {
            'VKMT_VKD3D_SWAPCHAIN_PRESENT_MODE': 'FIFO',
            'VKMT_VKD3D_FRAME_RATE': '30',
        }
        with mock.patch.dict(m.os.environ, overrides):
            env = m.base_environment()
        self.assertEqual(env['VKD3D_SWAPCHAIN_PRESENT_MODE'], 'FIFO')
        self.assertEqual(env['VKD3D_FRAME_RATE'], '30')

    def test_base_environment_can_enable_fex_diagnostics(self):
        with mock.patch.dict(os.environ, {'VKMT_FEX_SILENTLOG': '0'}, clear=False):
            env = m.base_environment()
        self.assertEqual(env['FEX_SILENTLOG'], '0')

    def test_base_environment_can_enable_moltenvk_diagnostics(self):
        with mock.patch.dict(os.environ, {'VKMT_MVK_LOG_LEVEL': '3'}, clear=False):
            env = m.base_environment()
        self.assertEqual(env['MVK_CONFIG_LOG_LEVEL'], '3')

    def test_dxmt_environment_is_explicit_and_prefix_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            env = m.base_environment('d3d11', runtime_prefix=prefix, dxmt=True)

        self.assertEqual(env['DXMT_CONFIG_FILE'], str(m.DXMT_CONFIG))
        self.assertNotIn(str(m.DXMT_UNIX), env['DYLD_LIBRARY_PATH'].split(':'))
        self.assertIn(str(m.build_directory() / 'dlls/ntdll'),
                      env['DYLD_LIBRARY_PATH'].split(':'))
        self.assertEqual(env['WINEDLLOVERRIDES'],
                         'd3d11,dxgi=n,b;d3d12,d3d12core=b')

    def test_dxmt_candidate_uses_winedllpath_without_shadowing_ntdll(self):
        candidate = Path('/candidate/dxmt')
        env = m.base_environment(
            'd3d11', dxmt=True, dxmt_provider_dir=candidate)

        self.assertEqual(env['WINEDLLPATH'], str(candidate))
        self.assertNotIn(str(candidate / 'aarch64-unix'),
                         env['DYLD_LIBRARY_PATH'].split(':'))

    def test_dxmt_bridge_is_staged_without_modifying_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root / 'prefix'
            source = root / 'provider/winemetal.dll'
            source.parent.mkdir()
            source.write_bytes(b'candidate-winemetal')

            m.stage_dxmt_bridge(prefix, {'winemetal.dll': source})

            self.assertEqual(source.read_bytes(), b'candidate-winemetal')
            self.assertEqual(
                (prefix / 'drive_c/windows/system32/winemetal.dll').read_bytes(),
                b'candidate-winemetal')

    def test_dxmt_candidate_clones_wine_build_and_overlays_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_build = root / 'runtime/wine/build-ec'
            source_provider = source_build / 'dxmt-v0.80'
            source_provider.mkdir(parents=True)
            candidate_provider = root / 'candidate'
            candidate_provider.mkdir()
            paths = {}
            for name in ('d3d11.dll', 'dxgi.dll', 'winemetal.dll',
                         'winemetal.so', 'libunwind.1.dylib'):
                path = candidate_provider / name
                path.write_bytes(b'candidate-' + name.encode())
                paths[name] = path

            with mock.patch.object(m, 'build_directory',
                                   return_value=source_build):
                with m.staged_dxmt_wine_build(paths, True) as staged:
                    self.assertNotEqual(staged, source_build)
                    for name in ('d3d11.dll', 'dxgi.dll', 'winemetal.dll'):
                        self.assertEqual(
                            (staged / 'dxmt-v0.80/aarch64-windows' / name).read_bytes(),
                            paths[name].read_bytes())
                    for name in ('winemetal.so', 'libunwind.1.dylib'):
                        self.assertEqual(
                            (staged / 'dxmt-v0.80/aarch64-unix' / name).read_bytes(),
                            paths[name].read_bytes())

            self.assertFalse(staged.exists())

    def test_base_environment_can_use_isolated_wine_build(self):
        candidate_build = Path('/tmp/candidate-wine/build-ec')
        env = m.base_environment(build=candidate_build)

        self.assertEqual(env['WINEBUILDDIR'], str(candidate_build))
        self.assertIn(str(candidate_build / 'dlls/ntdll'),
                      env['DYLD_LIBRARY_PATH'].split(':'))

    def test_dxmt_rejects_non_d3d11_launches(self):
        with self.assertRaisesRegex(RuntimeError, 'D3D11-only'):
            m.launch(True, rhi='d3d12', dxmt=True)

    def test_evidence_environment_keeps_only_diagnostic_settings(self):
        env = {
            'FEX_BLOCKJITNAMING': '1',
            'FEX_GDBSYMBOLS': '1',
            'MVK_CONFIG_LOG_LEVEL': '3',
            'VKD3D_CONFIG': 'nodxr',
            'VKD3D_SWAPCHAIN_PRESENT_MODE': 'FIFO',
            'ACCESS_TOKEN': 'secret',
        }

        self.assertEqual(
            m.evidence_environment(env),
            {
                'FEX_BLOCKJITNAMING': '1',
                'FEX_GDBSYMBOLS': '1',
                'MVK_CONFIG_LOG_LEVEL': '3',
                'VKD3D_CONFIG': 'nodxr',
                'VKD3D_SWAPCHAIN_PRESENT_MODE': 'FIFO',
            })

    def test_base_environment_keeps_candidate_cache_in_candidate_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / 'candidate-prefix'
            cache_root = prefix / '.vkmt/gpu-cache'
            cache = cache_root / 'v2-candidate'
            cache.mkdir(parents=True)
            (cache_root / 'MANIFEST.tsv').write_text(
                'generation\tv2-candidate\n')

            env = m.base_environment(runtime_prefix=prefix)

            self.assertEqual(env['WINEPREFIX'], str(prefix))
            for name in ('DXVK_SHADER_CACHE_PATH', 'VKD3D_SHADER_CACHE_PATH',
                         'XDG_CACHE_HOME', 'MTL_SHADER_CACHE_DIR'):
                self.assertTrue(
                    Path(env[name]).is_relative_to(prefix),
                    name + ' escaped the candidate prefix')

    def test_detects_d3d12_unsupported_output(self):
        self.assertTrue(m._is_d3d12_unsupported(
            'DirectX12 is not suported on your system, try running without '
            'the -d3d12 command line argument'))
        self.assertTrue(m._is_d3d12_unsupported(
            'DirectX12 is not supported on your platform'))
        self.assertFalse(m._is_d3d12_unsupported('DirectX12 renderer initialized'))

    def test_candidate_crash_reporter_purecall_dialog_is_bypassed_in_clone_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root / 'prefix'
            game = prefix / 'drive_c/Program Files/Epic Games/Fortnite'
            runtime = game / m.CRASH_REPORTER_VCRUNTIME_RELATIVE
            runtime.parent.mkdir(parents=True)
            original = b'before' + m.CRASH_REPORTER_PURECALL + b'after'
            runtime.write_bytes(original)

            original_prefix = m.PREFIX
            original_game = m.GAME
            m.PREFIX = prefix
            m.GAME = game
            try:
                selected = m.bypass_candidate_crash_reporter_purecall_dialog(prefix)
                self.assertEqual(selected, game)
                patched = runtime.read_bytes()
                self.assertEqual(len(patched), len(original))
                self.assertNotIn(m.CRASH_REPORTER_PURECALL, patched)
                self.assertIn(m.CRASH_REPORTER_PURECALL_ABORT, patched)
                self.assertEqual(
                    m.bypass_candidate_crash_reporter_purecall_dialog(prefix),
                    game)
            finally:
                m.PREFIX = original_prefix
                m.GAME = original_game

    def test_candidate_prefix_overlays_pair_without_modifying_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root / 'prefix'
            system32 = prefix / 'drive_c/windows/system32'
            system32.mkdir(parents=True)
            candidate = root / 'candidate'
            candidate.mkdir()
            for name in m.CPU_PROVIDERS:
                (system32 / name).write_bytes(b'installed-' + name.encode())
                (candidate / name).write_bytes(b'candidate-' + name.encode())

            original_prefix = m.PREFIX
            m.PREFIX = prefix
            try:
                providers = m.resolve_cpu_providers(candidate)
                with m.staged_cpu_provider_prefix(providers, True) as staged:
                    staged_root = staged.parent
                    for name in m.CPU_PROVIDERS:
                        self.assertEqual(
                            (staged / 'drive_c/windows/system32' / name).read_bytes(),
                            b'candidate-' + name.encode())
                        self.assertEqual(
                            (system32 / name).read_bytes(),
                            b'installed-' + name.encode())
                self.assertFalse(staged_root.exists())
            finally:
                m.PREFIX = original_prefix

    def test_candidate_directory_requires_both_providers(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp)
            (candidate / 'xtajit.dll').write_bytes(b'wow64')
            with self.assertRaisesRegex(RuntimeError,
                                        'Candidate provider missing: xtajit64.dll'):
                m.resolve_cpu_providers(candidate)


if __name__ == '__main__':
    unittest.main()
