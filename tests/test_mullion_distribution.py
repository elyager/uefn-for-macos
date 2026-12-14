from contextlib import nullcontext, redirect_stderr, redirect_stdout
import importlib.util
import hashlib
import io
import json
from pathlib import Path
from subprocess import CompletedProcess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {name: module}):
        spec.loader.exec_module(module)
    return module


launcher = load('run_mullion_uefn', ROOT / 'bin/run-mullion-uefn.py')
with patch.dict(sys.modules, {'run_mullion_uefn': launcher}):
    distribution = load('watcher_distribution', ROOT / 'bin/uefn-distribution.py')


def _make_fake_popen(returncode=0, on_spawn=None):
    calls = []

    def _factory(cmd, **kwargs):
        calls.append(SimpleNamespace(args=(cmd,), kwargs=kwargs))
        code = on_spawn(cmd, **kwargs) if on_spawn else returncode
        return SimpleNamespace(
            returncode=code,
            wait=lambda timeout=None: code,
            poll=lambda: code,
            terminate=lambda: None,
            kill=lambda: None,
        )

    _factory.calls = calls
    return _factory


class DistributionWatcherTests(unittest.TestCase):
    def test_wrong_runtime_archive_cannot_reach_extraction(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work)
            archive = state / 'wrong.zip'
            archive.write_bytes(b'unverified archive')
            with self.assertRaisesRegex(RuntimeError, 'Wine archive checksum mismatch'):
                launcher.prepare_runtime(state, archive, False, 500)
            self.assertFalse(launcher.runtime_path(state, False).exists())

    def test_launch_options_and_existing_folder_reach_launcher(self):
        with tempfile.TemporaryDirectory() as work:
            for arguments, renderer, power_mode in (
                ([], 'd3d12', 'auto'),
                (['--renderer', 'd3d11'], 'd3d11', 'auto'),
                (['--renderer', 'd3d11', '--power-mode', 'battery'], 'd3d11', 'battery'),
                (['--power-mode', 'lite'], 'd3d12', 'lite'),
            ):
                with self.subTest(arguments=arguments), \
                        patch.object(distribution, 'STATE', Path(work)), \
                        patch.object(sys, 'argv', ['uefn-tool', 'launch', *arguments, '/game files']), \
                        patch.object(launcher, 'main', side_effect=lambda: list(sys.argv)):
                    received = distribution.main()
                    self.assertNotIn('--directory-poll-ms', received)
                    self.assertEqual(received[received.index('--renderer') + 1], renderer)
                    self.assertEqual(received[received.index('--power-mode') + 1], power_mode)
                    self.assertEqual(received[received.index('--game') + 1], '/game files')

            with patch.object(distribution, 'STATE', Path(work)), \
                    patch.object(sys, 'argv', ['uefn-tool', 'launch', '--preset', 'balanced', '/game files']), \
                    patch.object(launcher, 'main', side_effect=lambda: list(sys.argv)):
                received = distribution.main()
                self.assertEqual(received[received.index('--preset') + 1], 'balanced')
                self.assertNotIn('--power-mode', received)

    def test_managed_content_still_requires_completed_install(self):
        with tempfile.TemporaryDirectory() as work, \
                patch.object(distribution, 'STATE', Path(work)), \
                patch.object(distribution, 'READY', Path(work) / 'missing-ready'), \
                patch.object(sys, 'argv', ['uefn-tool', 'launch']), \
                patch.object(launcher, 'main') as main:
            with self.assertRaisesRegex(RuntimeError, 'Install Fortnite'):
                distribution.main()
            main.assert_not_called()


class LauncherRendererTests(unittest.TestCase):
    def test_switching_renderer_changes_the_launch_flags_and_cache(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            prefix.mkdir()
            (prefix / 'system.reg').touch()
            for options, flags, cache, polling in (
                (['--renderer', 'd3d11'], ['-dx11', '-sm5'], 'mullion-sm5', 500),
                ([], ['-d3d12'], 'mullion', 500),
                (['--directory-poll-ms', '50'], ['-d3d12'], 'mullion', 50),
            ):
                with self.subTest(options=options), \
                        patch.object(sys, 'argv', ['launcher', '--state-dir', work, '--game', str(game), *options]), \
                        patch.object(launcher, 'on_battery_power', return_value=False), \
                        patch.object(launcher.platform, 'system', return_value='Darwin'), \
                        patch.object(launcher.platform, 'machine', return_value='arm64'), \
                        patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                        patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                        patch.object(launcher, 'prepare_runtime', return_value=state / 'runtime') as prepare, \
                        patch.object(launcher, 'install_lore_winsock'), \
                        patch.object(launcher, 'install_editor_defaults'), \
                        patch.object(launcher.subprocess, 'check_output', return_value=r'C:\users\tester\AppData\Local'), \
                        patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                        patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                    self.assertEqual(launcher.main(), 0)
                    prepare.assert_called_once_with(state, None, False, polling)
                    launched = popen.calls[0]
                    self.assertIn('-PixelStreamingEncoderCodec=VP8', launcher.EDITOR_FLAGS)
                    self.assertEqual(
                        launched.args[0][2:],
                        [*flags, *launcher.EDITOR_FLAGS, f'-ModelContextProtocolPort={launcher.DEFAULT_MCP_PORT}'],
                    )
                    self.assertEqual(launched.kwargs['env']['MULLION_SHADER_CACHE_PATH'], str(state / 'cache' / cache))

    def test_perf_profiles_and_runtime_app_override(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            prefix.mkdir()
            (prefix / 'system.reg').touch()
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()

            for profile, expect_tso_zero, expect_4k_zero in (
                ('legacy', False, False),
                ('fast', False, True),
                ('aggressive', True, True),
            ):
                with self.subTest(profile=profile), \
                        patch.object(sys, 'argv', [
                            'launcher', '--state-dir', work, '--game', str(game),
                            '--renderer', 'd3d11', '--perf-profile', profile,
                            '--runtime-app', str(custom_app),
                        ]), \
                        patch.object(launcher.platform, 'system', return_value='Darwin'), \
                        patch.object(launcher.platform, 'machine', return_value='arm64'), \
                        patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                        patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                        patch.object(launcher, 'prepare_runtime') as prepare, \
                        patch.object(launcher, 'install_lore_winsock') as winsock, \
                        patch.object(launcher, 'install_editor_defaults'), \
                        patch.object(launcher.subprocess, 'check_output', return_value=r'C:\users\tester\AppData\Local'), \
                        patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                        patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                    self.assertEqual(launcher.main(), 0)
                    prepare.assert_not_called()
                    winsock.assert_not_called()
                    env = popen.calls[0].kwargs['env']
                    self.assertEqual(env.get('FEX_TSOENABLED') == '0', expect_tso_zero)
                    self.assertEqual(env.get('FEX_DISABLEL2CACHE') == '1', expect_tso_zero)
                    self.assertEqual(env.get('WINE_4K_PAGES') == '0', expect_4k_zero)

    def test_default_perf_profile_keeps_tso_enabled(self):
        self.assertEqual(launcher.DEFAULT_PERF_PROFILE, 'fast')
        env = {}
        launcher.apply_perf_profile(env, Path('/tmp'), 'd3d12', 27, launcher.DEFAULT_PERF_PROFILE)
        self.assertNotEqual(env.get('FEX_TSOENABLED'), '0')
        self.assertNotIn('MULLION_D3D12_PARALLEL_COMMANDS', env)
        self.assertNotIn('MULLION_D3D12_DEFER_PIPELINES', env)
        self.assertNotIn('MULLION_D3D12_ICB_DEVICE_POOL', env)

        aggressive_env = {}
        launcher.apply_perf_profile(aggressive_env, Path('/tmp'), 'd3d12', 27, 'aggressive')
        self.assertEqual(aggressive_env.get('MULLION_D3D12_PARALLEL_COMMANDS'), '1')
        self.assertEqual(aggressive_env.get('MULLION_D3D12_DEFER_PIPELINES'), '1')
        self.assertEqual(aggressive_env.get('MULLION_D3D12_ICB_DEVICE_POOL'), '1')
        self.assertEqual(aggressive_env.get('WINE_THREAD_QOS'), '2')

        battery_env = {}
        launcher.apply_perf_profile(battery_env, Path('/tmp'), 'd3d11', 27, 'fast', battery_saver=True)
        self.assertNotIn('WINE_THREAD_QOS', battery_env)
        self.assertEqual(battery_env.get('WINE_4K_PAGES'), '0')

    def test_power_mode_applies_30fps_and_relaxes_qos_when_battery_saver_active(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            local_app_data.mkdir(parents=True)
            (prefix / 'system.reg').touch()
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'runtime_app': str(custom_app),
                'local_app_data': str(local_app_data),
            }))

            cases = (
                ('auto', False, False),
                ('auto', True, True),
                ('performance', True, False),
                ('battery', False, True),
            )
            for mode, is_on_battery, expect_saver in cases:
                with self.subTest(mode=mode, is_on_battery=is_on_battery), \
                        patch.object(sys, 'argv', ['launcher', '--state-dir', work, '--power-mode', mode]), \
                        patch.object(launcher, 'on_battery_power', return_value=is_on_battery), \
                        patch.object(launcher.platform, 'system', return_value='Darwin'), \
                        patch.object(launcher.platform, 'machine', return_value='arm64'), \
                        patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                        patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                        patch.object(launcher, 'install_editor_defaults'), \
                        patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                        patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                    self.assertEqual(launcher.main(), 0)
                    launched = popen.calls[0]
                    cmd = launched.args[0]
                    env = launched.kwargs['env']
                    expected_exec = f'-ExecCmds={", ".join(launcher.BATTERY_SAVER_EXEC_CMDS)}'
                    if expect_saver:
                        self.assertIn(expected_exec, cmd)
                        self.assertIn('t.MaxFPS 30', expected_exec)
                        self.assertIn('t.IdleWhenNotForeground 1', expected_exec)
                        self.assertIn('sg.ShadowQuality 0', expected_exec)
                        self.assertIn('sg.TextureQuality 0', expected_exec)
                        self.assertIn('r.ScreenPercentage 40', expected_exec)
                        self.assertIn('r.Editor.Viewport.ScreenPercentage 40', expected_exec)
                        self.assertIn('r.Lumen.DiffuseIndirect.Allow 0', expected_exec)
                        self.assertIn('r.Shadow.Virtual.Enable 0', expected_exec)
                        self.assertNotIn('WINE_THREAD_QOS', env)
                    else:
                        self.assertNotIn(expected_exec, cmd)
                        self.assertEqual(env.get('WINE_THREAD_QOS'), '2')

    def test_preset_and_balanced_power_mode_with_override(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            local_app_data.mkdir(parents=True)
            (prefix / 'system.reg').touch()
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'runtime_app': str(custom_app),
                'local_app_data': str(local_app_data),
            }))

            with redirect_stdout(io.StringIO()), \
                    patch.object(sys, 'argv', ['launcher', '--state-dir', work, '--preset', 'balanced']), \
                    patch.object(launcher, 'on_battery_power', return_value=False), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher, 'install_editor_defaults'), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)
            cmd = popen.calls[0].args[0]
            env = popen.calls[0].kwargs['env']
            expected_exec = f'-ExecCmds={", ".join(launcher.BALANCED_EXEC_CMDS)}'
            self.assertIn(expected_exec, cmd)
            self.assertIn('t.MaxFPS 45', expected_exec)
            self.assertIn('r.ScreenPercentage 60', expected_exec)
            self.assertIn('sg.ShadowQuality 0', expected_exec)
            self.assertEqual(env.get('WINE_THREAD_QOS'), '2')

            # Explicit --power-mode lite overrides --preset balanced while keeping fast perf profile
            with redirect_stdout(io.StringIO()), \
                    patch.object(sys, 'argv', ['launcher', '--state-dir', work, '--preset', 'balanced', '--power-mode', 'lite']), \
                    patch.object(launcher, 'on_battery_power', return_value=False), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher, 'install_editor_defaults'), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)
            cmd = popen.calls[0].args[0]
            self.assertIn(f'-ExecCmds={", ".join(launcher.LITE_EXEC_CMDS)}', cmd)

            out = io.StringIO()
            with redirect_stdout(out), patch.object(sys, 'argv', ['launcher', '--list-presets']):
                self.assertEqual(launcher.main(), 0)
            self.assertIn('battery-saver', out.getvalue())
            self.assertIn('balanced', out.getvalue())

    def test_lite_power_mode_uses_low_gpu_active_bg_and_mcp_port_override(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            local_app_data.mkdir(parents=True)
            (prefix / 'system.reg').touch()
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'runtime_app': str(custom_app),
                'local_app_data': str(local_app_data),
            }))

            with patch.object(sys, 'argv', ['launcher', '--state-dir', work, '--power-mode', 'lite']), \
                    patch.object(launcher, 'on_battery_power', return_value=True), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)
                launched = popen.calls[0]
                cmd = launched.args[0]
                env = launched.kwargs['env']
                expected_exec = f'-ExecCmds={", ".join(launcher.LITE_EXEC_CMDS)}'
                self.assertIn(expected_exec, cmd)
                self.assertIn('t.IdleWhenNotForeground 0', expected_exec)
                self.assertIn('sg.ShadowQuality 0', expected_exec)
                self.assertIn('r.ScreenPercentage 40', expected_exec)
                self.assertIn(f'-ModelContextProtocolPort={launcher.DEFAULT_MCP_PORT}', cmd)
                self.assertNotIn('WINE_THREAD_QOS', env)
                engine_ini = (local_app_data / 'UnrealEditorFortnite/Saved/Config/WindowsEditor/Engine.ini').read_text()
                editor_ini = (local_app_data / 'UnrealEditorFortnite/Saved/Config/WindowsEditor/Editor.ini').read_text()
                settings_ini = (local_app_data / 'UnrealEngine/6.0/Saved/Config/WindowsEditor/EditorSettings.ini').read_text()
                self.assertIn('t.IdleWhenNotForeground=0\n', engine_ini)
                self.assertIn('t.IdleWhenNotForeground=0\n', editor_ini)
                self.assertIn('bThrottleCPUWhenNotForeground=False\n', settings_ini)

            # Switching back to performance restores background throttling and respects explicit MCP port
            with patch.object(sys, 'argv', [
                'launcher', '--state-dir', work, '--power-mode', 'performance',
                '--extra-arg=-ModelContextProtocolPort=8123',
            ]), \
                    patch.object(launcher, 'on_battery_power', return_value=False), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)
                cmd = popen.calls[0].args[0]
                mcp_args = [arg for arg in cmd if arg.startswith('-ModelContextProtocolPort=')]
                self.assertEqual(mcp_args, ['-ModelContextProtocolPort=8123'])
                engine_ini = (local_app_data / 'UnrealEditorFortnite/Saved/Config/WindowsEditor/Engine.ini').read_text()
                settings_ini = (local_app_data / 'UnrealEngine/6.0/Saved/Config/WindowsEditor/EditorSettings.ini').read_text()
                self.assertIn('t.IdleWhenNotForeground=1\n', engine_ini)
                self.assertIn('bThrottleCPUWhenNotForeground=True\n', settings_ini)

    def test_cached_local_app_data_and_runtime_fingerprint_skip_redundant_checks(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            local_app_data.mkdir(parents=True)
            (prefix / 'system.reg').touch()
            runtime = launcher.runtime_path(state, False)
            for rel in (launcher.ARM64_NTDLL, launcher.ARM64_WINSOCK, *launcher.SERVER_PATHS):
                target = runtime / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'stub')
            fp = launcher.runtime_fingerprint(runtime, False, 500)
            self.assertIsNotNone(fp)

            # First call with matching fingerprint skips verify_runtime
            with patch.object(launcher, 'install_lore_winsock') as winsock, \
                    patch.object(launcher, 'install_watchers') as watchers, \
                    patch.object(launcher, 'verify_runtime') as verify:
                launcher.prepare_runtime(state, None, False, 500, cached_verification=fp, force_verify=False)
                winsock.assert_not_called()
                watchers.assert_not_called()
                verify.assert_not_called()

            # Modifying a file invalidates the fingerprint and triggers verify_runtime
            (runtime / launcher.ARM64_NTDLL).write_bytes(b'modified-binary')
            with patch.object(launcher, 'install_lore_winsock') as winsock, \
                    patch.object(launcher, 'install_watchers') as watchers, \
                    patch.object(launcher, 'verify_runtime') as verify:
                launcher.prepare_runtime(state, None, False, 500, cached_verification=fp, force_verify=False)
                winsock.assert_called_once()
                watchers.assert_called_once()
                verify.assert_called_once()

            # Cached local_app_data in launcher.json skips wine cmd echo %LOCALAPPDATA%
            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'local_app_data': str(local_app_data),
            }))
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            with patch.object(sys, 'argv', [
                    'launcher', '--state-dir', work, '--game', str(game),
                    '--runtime-app', str(custom_app),
                ]), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher, 'install_editor_defaults'), \
                    patch.object(launcher.subprocess, 'check_output') as check_output, \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)), \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)
                check_output.assert_not_called()

    def test_persisted_runtime_app_reuses_bundle_and_syncs_winsock(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            sys32 = prefix / 'drive_c/windows/system32'
            sys32.mkdir(parents=True)
            (sys32 / 'ws2_32.dll').write_bytes(b'old-v6-ws2')
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            local_app_data.mkdir(parents=True)
            (prefix / 'system.reg').touch()

            v14_app = state / 'MetalSharp-Wine-14.0-fsevents.app'
            for name in ('wine', 'wineserver'):
                binary = v14_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            stock_ws2 = v14_app / 'Contents/lib/wine/aarch64-windows/ws2_32.dll'
            stock_ws2.parent.mkdir(parents=True, exist_ok=True)
            stock_ws2.write_bytes(b'new-v14-ws2')

            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'runtime_app': str(v14_app),
                'local_app_data': str(local_app_data),
            }))

            with patch.object(sys, 'argv', ['launcher', '--state-dir', work]), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher, 'prepare_runtime') as prepare, \
                    patch.object(launcher, 'install_editor_defaults'), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(0)) as popen, \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)
                prepare.assert_not_called()
                self.assertEqual(popen.calls[0].args[0][0], str(v14_app / 'Contents/MacOS/wine'))
                self.assertEqual((sys32 / 'ws2_32.dll').read_bytes(), b'new-v14-ws2')


class DistributionUpdateTests(unittest.TestCase):
    old_build = '++Fortnite+Release-43.00-CL-59596594-Windows'
    builds = {'Fortnite': '++Fortnite+Release-43.10-CL-60118918-Windows',
              'Fortnite_Studio': '++Fortnite+Release-43.10-CL-60458657-Windows'}

    def test_accepts_separate_changelists_for_same_release(self):
        def info(_command, app, *_args):
            version = self.builds[app]
            return {'game': {'version': version}, 'manifest': {'build_version': version}}

        with patch.object(distribution, 'epic_json', side_effect=info):
            self.assertEqual(distribution.owned_builds(), self.builds)

    def test_check_update_reports_outdated_and_current_builds(self):
        with tempfile.TemporaryDirectory() as work:
            game = Path(work).resolve() / 'Fortnite'
            game.mkdir()
            installed = {'Fortnite': self.old_build, 'Fortnite_Studio': self.old_build}
            (game / distribution.BUILD_RECEIPT).write_text(json.dumps(installed))

            with patch.object(distribution, 'owned_builds', return_value=self.builds):
                result = distribution.check_update(game)
            self.assertTrue(result['update_available'])
            self.assertEqual(result['installed'], installed)
            self.assertEqual(result['latest'], self.builds)

            (game / distribution.BUILD_RECEIPT).write_text(json.dumps(self.builds))
            stdout = io.StringIO()
            with redirect_stdout(stdout), \
                    patch.object(distribution, 'STATE', Path(work)), \
                    patch.object(distribution, 'owned_builds', return_value=self.builds), \
                    patch.object(sys, 'argv', ['uefn-tool', 'check-update', str(game)]):
                self.assertEqual(distribution.main(), 0)
            payload = json.loads(stdout.getvalue())
            self.assertFalse(payload['update_available'])
            self.assertEqual(payload['installed'], self.builds)

    def test_incompatible_manifests_leave_existing_install_ready(self):
        with tempfile.TemporaryDirectory() as work:
            game = Path(work).resolve() / 'Fortnite'
            game.mkdir()
            ready = game.parent / 'build.txt'
            ready.write_text(self.old_build + '\n')

            def game_files(_command, app, *_args):
                return [{'filename': 'shared.txt', 'install_tags': [],
                         'file_size': 1, 'sha_hash': app}]

            with patch.object(distribution, 'GAME', game), \
                    patch.object(distribution, 'READY', ready), \
                    patch.object(distribution, 'owned_builds', return_value=self.builds), \
                    patch.object(distribution, 'epic_json', side_effect=game_files), \
                    patch.object(distribution, 'legendary') as legendary:
                with self.assertRaisesRegex(RuntimeError, 'Epic manifests disagree on shared.txt'):
                    distribution.install(None, repair=True)
                legendary.assert_not_called()

            self.assertEqual(ready.read_text(), self.old_build + '\n')
            self.assertFalse((game / distribution.UPDATE_PENDING).exists())
            self.assertFalse((game / distribution.BUILD_RECEIPT).exists())

    def test_existing_install_resumes_second_title_in_same_folder(self):
        builds = {'Fortnite': '++Fortnite+Release-43.11-CL-60803671-Windows',
                  'Fortnite_Studio': '++Fortnite+Release-43.12-CL-60809112-Windows'}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            game = root / 'Existing Fortnite'
            marker = game / 'Engine/Build/Build.version'
            marker.parent.mkdir(parents=True)
            marker.write_bytes(b'old editor version')
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.write_bytes(b'old editor')
            fortnite = game / 'FortniteGame/Binaries/Win64/FortniteBootstrapper.exe'
            fortnite.write_bytes(b'old game')
            old = root / 'original manifests'
            old.mkdir()
            old_manifests = {app: old / f'{app}.manifest' for app in builds}
            for manifest in old_manifests.values():
                manifest.touch()

            def entry(path, data):
                return {'filename': path.relative_to(game).as_posix(), 'install_tags': [],
                        'file_size': len(data), 'sha_hash': hashlib.sha1(data).hexdigest()}

            old_files = {'Fortnite': [entry(fortnite, b'old game')],
                         'Fortnite_Studio': [entry(editor, b'old editor'), entry(marker, b'old editor version')]}
            new_files = {'Fortnite': [entry(fortnite, b'new game')],
                         'Fortnite_Studio': [entry(editor, b'new editor'), entry(marker, b'new editor version')]}

            def metadata(command, *args):
                if args[0] in builds:
                    app = args[0]
                    if command == 'info':
                        version = builds[app]
                        return {'game': {'version': version}, 'manifest': {'build_version': version}}
                    if command == 'list-files':
                        return new_files[app]
                path = Path(args[-1] if command == 'list-files' else args[0])
                for manifest_app, app in distribution.MANIFEST_APPS.items():
                    if path == old_manifests[app] and command == 'info':
                        return {'manifest': {'app_name': manifest_app, 'build_version': self.old_build,
                                             'launch_exe': fortnite.relative_to(game).as_posix()}}
                    if path in (old_manifests[app], distribution.manifest_path(app, self.old_build)):
                        return old_files[app]
                    if path == distribution.manifest_path(app, builds[app]):
                        return new_files[app]
                self.fail(f'Unexpected Epic metadata request: {command} {args}')

            def download(*args, **_options):
                app = args[2]
                registration = json.loads((distribution.CONFIG / 'installed.json').read_text())
                self.assertEqual(registration[app]['version'], self.old_build)
                self.assertEqual(registration[app]['install_path'], str(game))
                if app == 'Fortnite':
                    fortnite.write_bytes(b'new game')
                elif not editor.exists():
                    editor.write_bytes(b'new editor')
                    marker.write_bytes(b'new editor version')
                else:
                    editor.unlink()
                    raise OSError('interrupted')
                distribution.manifest_path(app, builds[app]).touch()

            config = root / 'Epic'
            with patch.object(distribution, 'CONFIG', config), \
                    patch.object(distribution, 'epic_json', side_effect=metadata), \
                    patch.object(distribution, 'legendary', side_effect=download) as legendary:
                with self.assertRaisesRegex(OSError, 'interrupted'):
                    distribution.install(game, manifests=old)
                self.assertTrue((game / distribution.UPDATE_PENDING).is_file())
                self.assertFalse(editor.exists())
                distribution.install(game)

            self.assertEqual([entry.args[:4] for entry in legendary.call_args_list],
                             [call('-y', 'update', app, '--update-only').args
                              for app in ('Fortnite', 'Fortnite_Studio', 'Fortnite_Studio')])
            self.assertFalse((game / distribution.UPDATE_PENDING).exists())
            self.assertEqual(json.loads((game / distribution.BUILD_RECEIPT).read_text()), builds)
            self.assertEqual(editor.read_bytes(), b'new editor')

    def test_install_emits_step_and_verification_progress(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            game = root / 'Fortnite'
            editor = game / launcher.EDITOR
            fortnite = game / 'FortniteGame/Binaries/Win64/FortniteBootstrapper.exe'

            def make_entry(path, data):
                return {'filename': path.relative_to(game).as_posix(), 'install_tags': [],
                        'file_size': len(data), 'sha_hash': hashlib.sha1(data).hexdigest()}

            files_by_app = {
                'Fortnite': [make_entry(fortnite, b'fn-data')],
                'Fortnite_Studio': [make_entry(editor, b'uefn-data')],
            }

            def metadata(command, *args):
                if command == 'list-files' and args[0] == '--manifest':
                    manifest = Path(args[1]).name
                    app = 'Fortnite_Studio' if manifest.startswith('Fortnite_Studio_') else 'Fortnite'
                    return files_by_app[app]
                app = args[0]
                if command == 'info':
                    version = self.builds[app]
                    return {'game': {'version': version}, 'manifest': {'build_version': version}}
                if command == 'list-files':
                    return files_by_app[app]
                self.fail(f'Unexpected metadata call: {command} {args}')

            def download(*args, **_options):
                app = args[2]
                target = fortnite if app == 'Fortnite' else editor
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'fn-data' if app == 'Fortnite' else b'uefn-data')
                manifest = distribution.manifest_path(app, self.builds[app])
                manifest.parent.mkdir(parents=True, exist_ok=True)
                manifest.touch()

            stdout = io.StringIO()
            with redirect_stdout(stdout), \
                    patch.object(distribution, 'CONFIG', root / 'Epic'), \
                    patch.object(distribution, 'GAME', game), \
                    patch.object(distribution, 'READY', root / 'build.txt'), \
                    patch.object(distribution, 'epic_json', side_effect=metadata), \
                    patch.object(distribution, 'legendary', side_effect=download):
                distribution.install(None)

            output = stdout.getvalue()
            self.assertIn('Preparing download manifests…', output)
            self.assertIn(f'Fortnite: {self.builds["Fortnite"]} (1/2)', output)
            self.assertIn(f'UEFN: {self.builds["Fortnite_Studio"]} (2/2)', output)
            self.assertIn('Verifying Fortnite files: 100% (1/1)', output)
            self.assertIn('Verifying UEFN files: 100% (1/1)', output)
            self.assertIn('Fortnite and UEFN are ready.', output)


class EditorDefaultsTests(unittest.TestCase):
    def test_fresh_profile_installs_editor_settings_for_the_game_engine_version(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            prefix = root / 'prefix'
            local = prefix / 'drive_c/users/Test/AppData/Local'
            game = root / 'Fortnite'
            version = game / 'Engine/Build/Build.version'
            version.parent.mkdir(parents=True)
            version.write_text('{"MajorVersion": 6, "MinorVersion": 1}')
            launcher.install_editor_defaults(prefix, local, game)

            config = local / 'UnrealEditorFortnite/Saved/Config/WindowsEditor'
            editor = (config / 'Editor.ini').read_text()
            self.assertIn('r.CEFGPUAcceleration=0\n', editor)
            self.assertIn('HomeScreen.EnableHomeScreen=0\n', editor)
            self.assertIn('t.IdleWhenNotForeground=1\n', editor)
            engine = (config / 'Engine.ini').read_text()
            self.assertIn('r.CEFGPUAcceleration=0\n', engine)
            self.assertIn('HomeScreen.EnableHomeScreen=0\n', engine)
            self.assertIn('t.IdleWhenNotForeground=1\n', engine)
            self.assertIn('r.Lumen.HardwareRayTracing=0\n', engine)
            self.assertIn('[/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings]\nCodec=VP8\n', engine)
            game_ini = (config / 'Game.ini').read_text()
            self.assertIn('[/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings]\nCodec=VP8\n', game_ini)
            self.assertIn('t.MaxFPS=60\n', editor)
            self.assertIn('r.Editor.Viewport.ScreenPercentage=40\n', editor)
            self.assertIn('r.ScreenPercentage=40\n', editor)
            self.assertIn('FrameRateLimit=30.000000\n', (config / 'GameUserSettings.ini').read_text())
            viewports = (config / 'EditorPerProjectUserSettings.ini').read_text()
            self.assertIn('bOnlyShowUnseenNewsOnStartup=True', viewports)
            self.assertIn('Viewport 1.LayoutType=OnePane\n', viewports)
            for viewport in ('OnePane.Viewport 1.Viewport0', 'OnePane.Viewport 2.Viewport0'):
                entry, = (line for line in viewports.splitlines() if f'ConfigName="{viewport}"' in line)
                self.assertIn('PerspViewModeIndex=VMI_Unlit,', entry)
            self.assertEqual(viewports.count('bIsRealtime=False'), 9)
            shared = local / 'UnrealEngine/6.1/Saved/Config/WindowsEditor'
            settings = (shared / 'EditorSettings.ini').read_text()
            self.assertIn('bThrottleCPUWhenNotForeground=True\n', settings)
            self.assertIn('ManualScreenPercentage=40.000000\n', settings)
            self.assertIn('sg.ResolutionQuality=40\n', settings)
            self.assertIn('~Quote~SaveAsset~Quote~', (shared / 'EditorKeyBindings.ini').read_text())

    def test_existing_profile_keeps_changed_and_removed_settings(self):
        with tempfile.TemporaryDirectory() as work:
            prefix = Path(work).resolve()
            local = prefix / 'drive_c/users/Test/AppData/Local'
            launcher.install_editor_defaults(prefix, local, None)
            config = local / 'UnrealEditorFortnite/Saved/Config/WindowsEditor'
            game_settings = config / 'GameUserSettings.ini'
            changed = game_settings.read_bytes().replace(b'30.000000', b'45.000000')
            game_settings.write_bytes(changed)
            shortcuts = local / 'UnrealEngine/6.0/Saved/Config/WindowsEditor/EditorKeyBindings.ini'
            shortcuts.unlink()

            launcher.install_editor_defaults(prefix, local, None)

            self.assertEqual(game_settings.read_bytes(), changed)
            self.assertFalse(shortcuts.exists())
            self.assertIn('r.CEFGPUAcceleration=0\n', (config / 'Engine.ini').read_text())

    def test_existing_profile_migrates_cef_gpu_off_without_overriding_explicit_value(self):
        with tempfile.TemporaryDirectory() as work:
            prefix = Path(work).resolve()
            local = prefix / 'drive_c/users/Test/AppData/Local'
            config = local / 'UnrealEditorFortnite/Saved/Config/WindowsEditor'
            config.mkdir(parents=True)
            (config / 'Editor.ini').write_text('[/Script/UnrealEd.UnrealEdOptions]\nUsingXGE=False\n')

            launcher.install_editor_defaults(prefix, local, None)
            engine_ini = config / 'Engine.ini'
            game_ini = config / 'Game.ini'
            user_ini = config / 'EditorPerProjectUserSettings.ini'
            self.assertIn('r.CEFGPUAcceleration=0\n', engine_ini.read_text())
            self.assertIn('HomeScreen.EnableHomeScreen=0\n', engine_ini.read_text())
            self.assertIn('t.IdleWhenNotForeground=1\n', engine_ini.read_text())
            self.assertIn('[/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings]\nCodec=VP8\n', engine_ini.read_text())
            self.assertIn('[/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings]\nCodec=VP8\n', game_ini.read_text())
            self.assertIn('bOnlyShowUnseenNewsOnStartup=True\n', user_ini.read_text())

            explicit_engine = (
                '[ConsoleVariables]\nr.CEFGPUAcceleration=1\nHomeScreen.EnableHomeScreen=1\nt.IdleWhenNotForeground=0\n'
                '[/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings]\nCodec=H264\n'
            )
            explicit_game = '[/Script/PixelStreaming2Settings.PixelStreaming2PluginSettings]\nCodec=H264\n'
            engine_ini.write_text(explicit_engine)
            game_ini.write_text(explicit_game)
            user_ini.write_text('[/Script/ValkyrieEditor.ValkyrieEditorConfig]\nbOnlyShowUnseenNewsOnStartup=False\n')
            launcher.install_editor_defaults(prefix, local, None)
            self.assertEqual(engine_ini.read_text(), explicit_engine)
            self.assertEqual(game_ini.read_text(), explicit_game)
            self.assertEqual(user_ini.read_text(), '[/Script/ValkyrieEditor.ValkyrieEditorConfig]\nbOnlyShowUnseenNewsOnStartup=False\n')


class EditorShutdownTests(unittest.TestCase):
    def test_monitor_ignores_previous_log_and_classifies_named_pipe_teardown(self):
        with tempfile.TemporaryDirectory() as work:
            log_path = Path(work) / 'UnrealEditorFortnite.log'
            log_path.write_text(
                'LogCore: Engine exit requested (reason: UUnrealEdEngine::CloseEditor())\n'
                'WindowsPlatformNamedPipe.cpp FAILED (Disconnecting Named Pipe)\n'
            )
            closing_calls = []
            monitor = launcher.EditorShutdownMonitor(log_path, on_closing=lambda: closing_calls.append(True))
            monitor.poll_once()
            self.assertEqual(closing_calls, [])
            self.assertFalse(monitor.is_known_teardown_exit(3))

            # Simulate UEFN rotating the log file on launch
            log_path.unlink()
            log_path.write_text('LogInit: Display: Starting UEFN\n')
            monitor.poll_once()
            self.assertEqual(closing_calls, [])

            with log_path.open('a') as stream:
                stream.write('LogCore: Engine exit requested (reason: UUnrealEdEngine::CloseEditor())\n')
            monitor.poll_once()
            self.assertEqual(closing_calls, [True])
            self.assertFalse(monitor.is_known_teardown_exit(3))

            with log_path.open('a') as stream:
                stream.write(
                    'LogWindows: Error: Fatal error: [File:Z:/UEVFS/Root/Engine/Source/Runtime/Core/Private/Windows/WindowsPlatformNamedPipe.cpp] [Line: 34]\n'
                    'FAILED (Disconnecting Named Pipe) with GetLastError() 0: Pipe listening.!\n'
                )
            monitor.poll_once()
            self.assertEqual(closing_calls, [True])
            self.assertTrue(monitor.is_known_teardown_exit(3))
            self.assertFalse(monitor.is_known_teardown_exit(1))

    def test_monitor_does_not_mask_real_crash_exit_code(self):
        with tempfile.TemporaryDirectory() as work:
            log_path = Path(work) / 'UnrealEditorFortnite.log'
            closing_calls = []
            monitor = launcher.EditorShutdownMonitor(log_path, on_closing=lambda: closing_calls.append(True))
            log_path.write_text(
                'LogWindows: FPlatformMisc::RequestExitWithStatus(1, 3, WindowsPlatformCrashContext.EngineUnhandledExceptionFilter)\n'
            )
            monitor.poll_once()
            self.assertFalse(monitor.is_known_teardown_exit(3))

    def test_launcher_normalizes_known_teardown_exit_and_prints_closing_feedback(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            editor_log = local_app_data / launcher.EDITOR_LOG_RELATIVE
            editor_log.parent.mkdir(parents=True)
            (prefix / 'system.reg').touch()
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'runtime_app': str(custom_app),
                'local_app_data': str(local_app_data),
            }))

            def fake_spawn(cmd, **_kwargs):
                if cmd[0].endswith('/wine'):
                    editor_log.write_text(
                        'LogCore: Engine exit requested (reason: UUnrealEdEngine::CloseEditor())\n'
                        'LogWindows: Error: Fatal error: [File:Z:/UEVFS/Root/Engine/Source/Runtime/Core/Private/Windows/WindowsPlatformNamedPipe.cpp] [Line: 34]\n'
                        'FAILED (Disconnecting Named Pipe) with GetLastError() 0: Pipe listening.!\n'
                    )
                    return 3
                return 0

            stdout = io.StringIO()
            with redirect_stdout(stdout), \
                    patch.object(sys, 'argv', ['launcher', '--state-dir', work]), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher, 'install_editor_defaults'), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(on_spawn=fake_spawn)), \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                self.assertEqual(launcher.main(), 0)

            output = stdout.getvalue()
            self.assertIn('Closing UEFN… waiting for the editor to finish shutting down.', output)
            self.assertIn('Stopping Wine background processes…', output)
            self.assertIn('UEFN closed.', output)

    def test_signal_exit_normalizes_minus_15_to_143_and_writes_diagnosis(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work).resolve()
            game = state / 'Fortnite'
            editor = game / launcher.EDITOR
            editor.parent.mkdir(parents=True)
            editor.touch()
            prefix = state / 'prefix'
            local_app_data = prefix / 'drive_c/users/tester/AppData/Local'
            editor_log = local_app_data / launcher.EDITOR_LOG_RELATIVE
            editor_log.parent.mkdir(parents=True)
            (prefix / 'system.reg').touch()
            custom_app = state / 'CustomWine.app'
            for name in ('wine', 'wineserver'):
                binary = custom_app / 'Contents/MacOS' / name
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
            (state / 'launcher.json').write_text(json.dumps({
                'game': str(game),
                'runtime_app': str(custom_app),
                'local_app_data': str(local_app_data),
            }))

            def fake_spawn(_cmd, **_kwargs):
                editor_log.write_text(
                    'LogRHI: RHI D3D12 with Feature Level SM6 is supported and will be used.\n'
                    'Cmd: MAP LOAD FILE="../../../../../../Users/t/SmallTest/Content/NewMap.umap"\n'
                    'LogPSOHitching: Encountered 200 PSO creation hitches so far (100 graphics, 100 compute). 0 of them were precached.\n'
                    'LogD3D12RHI: Warning: GPU timeout: A payload (0x1) on the [0x2, 3D] queue has not completed after 5.0 seconds.\n'
                )
                return -15

            stderr = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(stderr), \
                    patch.object(sys, 'argv', ['launcher', '--state-dir', work, '--d3d12-diag']), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')), \
                    patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                    patch.object(launcher, 'install_editor_defaults'), \
                    patch.object(launcher.subprocess, 'Popen', _make_fake_popen(on_spawn=fake_spawn)) as popen, \
                    patch.object(launcher.subprocess, 'run', return_value=CompletedProcess([], 0)):
                code = launcher.main()

            self.assertEqual(code, 143)
            env = popen.calls[0].kwargs['env']
            self.assertEqual(env['MULLION_D3D12_GPU_ERRORS'], '1')
            self.assertEqual(env['MULLION_LOG_LEVEL'], 'info')
            self.assertIn('SIGTERM', stderr.getvalue())
            diag_files = list(state.glob('launch-*.diagnosis.json'))
            self.assertEqual(len(diag_files), 1)
            diag = json.loads(diag_files[0].read_text())
            self.assertEqual(diag['raw_exit_code'], -15)
            self.assertEqual(diag['normalized_exit_code'], 143)
            self.assertEqual(diag['category'], 'terminated_signal')
            decisions_file = diag_files[0].with_suffix('').with_suffix('.decisions.jsonl')
            events = [json.loads(line) for line in decisions_file.read_text().splitlines()]
            self.assertEqual(events[-1]['exit_code'], 143)

    def test_shader_cache_validation_and_preflight_checks(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cache = root / 'cache/mullion'
            cache.mkdir(parents=True)
            (cache / 'pipelines_400.metallib').write_bytes(b'')
            (cache / 'stale.tmp').write_bytes(b'partial')
            (cache / 'good.metallib').write_bytes(b'valid')

            notes = launcher.validate_shader_cache(cache, reset=False)
            self.assertTrue(notes)
            self.assertFalse((cache / 'pipelines_400.metallib').exists())
            self.assertFalse((cache / 'stale.tmp').exists())
            self.assertTrue((cache / 'good.metallib').exists())

            reset_notes = launcher.validate_shader_cache(cache, reset=True)
            self.assertTrue(reset_notes)
            self.assertFalse((cache / 'good.metallib').exists())

            app = root / 'Wine.app/Contents'
            mullion_win = app / 'lib/mullion/aarch64-windows'
            mullion_win.mkdir(parents=True)
            (mullion_win / 'd3d12.dll').touch()
            with self.assertRaisesRegex(RuntimeError, 'Mullion graphics library missing'):
                launcher.preflight_launch_checks(root, app, 'd3d12', False)
            for dll in ('d3d12core.dll', 'dxgi.dll', 'winemetal.dll'):
                (mullion_win / dll).touch()
            with patch.object(launcher.shutil, 'disk_usage', return_value=SimpleNamespace(free=2 * 1024 ** 3)):
                warnings = launcher.preflight_launch_checks(root, app, 'd3d12', False)
            self.assertEqual(len(warnings), 1)
            self.assertIn('Low free disk space', warnings[0])

            stdout = io.StringIO()
            (root / 'launch-1.log').write_text('err: Failed to write the pipeline archive /tmp/a.metallib\n')
            with redirect_stdout(stdout), \
                    patch.object(sys, 'argv', ['launcher', '--state-dir', str(root), '--diagnose-last']), \
                    patch.object(launcher.platform, 'system', return_value='Darwin'), \
                    patch.object(launcher.platform, 'machine', return_value='arm64'), \
                    patch.object(launcher.platform, 'mac_ver', return_value=('27.2.1', (), '')):
                self.assertEqual(launcher.main(), 0)
            self.assertIn('UEFN Diagnostic', stdout.getvalue())


if __name__ == '__main__':
    unittest.main()
