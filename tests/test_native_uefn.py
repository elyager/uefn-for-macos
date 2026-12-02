from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import signal
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts.runtime import common
from scripts.runtime import native_uefn as native


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.runtime = self.base / 'runtime'
        self.runtime.mkdir()
        prefix = self.base / 'prefix'
        prefix.mkdir()
        (prefix / 'system.reg').touch()
        self.loader = self.runtime / 'wine'
        self.loader.write_bytes(b'native-loader')
        self.loader.chmod(0o700)
        self.engine = prefix / 'engine.dll'
        self.engine.write_bytes(b'original-engine')
        self.project = self.base / 'MinimalTest.uefnproject'
        self.project.touch()
        self.manifest = {
            'schema_version': 1, 'minimum_macos': '27.0', 'graphics_path': 'D3D12 -> Madeira -> Metal',
            'engine_variant': 'original', 'runtime': 'runtime', 'prefix': 'prefix', 'loader': 'runtime/wine',
            'editor': 'prefix/engine.dll', 'project': 'Z:' + str(self.project).replace('/', '\\'),
            'arguments': ['-d3d12', '-nocefaccelpaint', '--disable-stack-profiler'],
            'environment': {'FEX_TSOENABLED': '0'}, 'arm64_macho': ['runtime/wine'],
            'critical_files': {'runtime/wine': common.digest(self.loader), 'prefix/engine.dll': common.digest(self.engine)},
        }
        self.save()

    def save(self):
        (self.base / 'manifest.json').write_text(json.dumps(self.manifest))

    def check(self):
        with patch.object(native.platform, 'system', return_value='Darwin'), \
             patch.object(native.platform, 'machine', return_value='arm64'), \
             patch.object(native.platform, 'mac_ver', return_value=('27.0', (), '')), \
             patch.object(native.subprocess, 'run'):
            native.NativeRuntime(self.base).check()

    def test_check_is_read_only_and_rejects_changed_binary(self):
        before = sorted(str(path.relative_to(self.base)) for path in self.base.rglob('*'))
        self.check()
        self.assertEqual(before, sorted(str(path.relative_to(self.base)) for path in self.base.rglob('*')))
        self.engine.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError, 'file changed'):
            self.check()

    def test_profile_cannot_escape_or_use_external_runtime_symlinks(self):
        for relative in ('../outside', '/tmp/outside'):
            with self.assertRaises(RuntimeError):
                native.profile_path(self.base, relative)
        (self.runtime / 'outside').symlink_to('/etc/hosts')
        with self.assertRaisesRegex(RuntimeError, 'dependency escapes'):
            self.check()

    def share_game(self):
        shared_temp = tempfile.TemporaryDirectory(prefix='uefn-shared-game-')
        self.addCleanup(shared_temp.cleanup)
        shared = Path(shared_temp.name).resolve()
        self.engine.rename(shared / 'engine.dll')
        game = self.base / 'prefix/drive_c/Program Files/Epic Games/Fortnite'
        game.parent.mkdir(parents=True)
        game.symlink_to(shared, target_is_directory=True)
        relative = str(game.relative_to(self.base) / 'engine.dll')
        self.manifest['editor'] = relative
        self.manifest['critical_files'][relative] = self.manifest['critical_files'].pop('prefix/engine.dll')
        self.manifest['shared_game_directory'] = str(shared)
        self.save()
        patcher = patch.object(native, 'Runtime', return_value=SimpleNamespace(game=shared))
        patcher.start()
        self.addCleanup(patcher.stop)
        return game, shared

    def test_shared_game_hashes_and_native_prefix_are_preserved(self):
        game, shared = self.share_game()
        self.check()
        instance = native.NativeRuntime(self.base)
        self.assertEqual(instance.editor, game / 'engine.dll')
        self.assertTrue(instance.editor.samefile(shared / 'engine.dll'))
        self.assertEqual(instance.game, game)
        self.assertEqual(instance.environment(self.base / 'state')['WINEPREFIX'], str(self.base / 'prefix'))
        (shared / 'engine.dll').write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError, 'file changed'):
            self.check()

    def test_shared_game_requires_exact_configured_link(self):
        game, shared = self.share_game()
        game.unlink()
        game.symlink_to(self.runtime, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, 'game link'):
            self.check()
        game.unlink()
        game.symlink_to(shared, target_is_directory=True)
        self.manifest['shared_game_directory'] = str(self.runtime)
        self.save()
        with self.assertRaisesRegex(RuntimeError, 'Rosetta configuration'):
            self.check()
        self.manifest.pop('shared_game_directory')
        self.save()
        with self.assertRaisesRegex(RuntimeError, 'escapes snapshot'):
            self.check()

    def test_shared_game_does_not_allow_nested_symlinks_or_other_prefix_escapes(self):
        game, shared = self.share_game()
        (shared / 'engine.dll').unlink()
        (shared / 'engine.dll').symlink_to(self.loader)
        with self.assertRaisesRegex(RuntimeError, 'Refusing symlink'):
            self.check()
        (shared / 'engine.dll').unlink()
        (shared / 'engine.dll').write_bytes(b'original-engine')
        (self.base / 'prefix/outside').symlink_to('/etc/hosts')
        instance = native.NativeRuntime(self.base)
        with self.assertRaisesRegex(RuntimeError, 'escapes snapshot'):
            instance.file_path('prefix/outside')

    def test_retired_engine_variant_is_rejected(self):
        self.manifest['engine_variant'] = 'cef-paint'
        self.save()
        with self.assertRaisesRegex(RuntimeError, 'original Engine'):
            self.check()

    def test_log_registration_fix_requires_the_pinned_build_and_binary(self):
        engine = self.base / 'prefix/drive_c/Program Files/Epic Games/Fortnite' / native.ENGINE_DLL
        engine.parent.mkdir(parents=True)
        self.engine.rename(engine)
        digest = self.manifest['critical_files'].pop('prefix/engine.dll')
        self.manifest['critical_files'][str(engine.relative_to(self.base))] = digest
        self.manifest.update(engine_variant='log-registration-43.00', uefn_version='43.00',
                             changelist=59596594, editor=str(engine.relative_to(self.base)))
        self.save()
        with self.assertRaisesRegex(RuntimeError, 'pinned Engine'):
            self.check()
        with patch.object(native, 'LOG_REGISTRATION_FIX_SHA256', digest):
            self.check()
            engine.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError, 'file changed'):
                self.check()

    def test_translated_host_is_rejected_before_runtime_execution(self):
        with patch.object(native.platform, 'system', return_value='Darwin'), \
             patch.object(native.platform, 'machine', return_value='x86_64'), \
             patch.object(native.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Native Apple Silicon'):
                native.NativeRuntime(self.base).check()
            run.assert_not_called()

    def test_environment_has_no_foreign_runtime_or_vulkan_overrides(self):
        with patch.dict('os.environ', {'CX_BOTTLE': 'foreign', 'WINEPREFIX': '/other', 'DYLD_INSERT_LIBRARIES': '/other'}):
            env = native.NativeRuntime(self.base).environment(self.base / 'state')
        self.assertNotIn('CX_BOTTLE', env)
        self.assertNotIn('VKD3D_SHADER_MODEL', env)
        self.assertNotIn('VKD3D_FEATURE_LEVEL', env)
        self.assertEqual(env['WINEPREFIX'], str(self.base / 'prefix'))
        self.assertEqual(env['DYLD_INSERT_LIBRARIES'], str(self.base / 'probes/libUEFNWindowProbe.dylib'))

    def test_diagnostic_switches_are_independent_and_override_injection(self):
        self.manifest['environment'].update({'DYLD_INSERT_LIBRARIES': '/manifest-probe',
                                             'UEFN_WINDOW_PROBE': '1'})
        self.save()
        instance = native.NativeRuntime(self.base)
        for window_probe in (True, False):
            for dll_logging in (True, False):
                with self.subTest(window_probe=window_probe, dll_logging=dll_logging), \
                     patch.dict('os.environ', {'DYLD_INSERT_LIBRARIES': '/shell-probe',
                                               'UEFN_WINDOW_PROBE': '1', 'WINEDEBUG': '+all'}):
                    env = instance.environment(self.base / 'state', window_probe=window_probe,
                                               dll_logging=dll_logging)
                    self.assertEqual(env['WINEDEBUG'], '+loaddll' if dll_logging else '-loaddll')
                    if window_probe:
                        self.assertEqual(env['DYLD_INSERT_LIBRARIES'],
                                         str(self.base / 'probes/libUEFNWindowProbe.dylib'))
                        self.assertEqual(env['UEFN_WINDOW_PROBE'], '1')
                    else:
                        self.assertNotIn('DYLD_INSERT_LIBRARIES', env)
                        self.assertNotIn('UEFN_WINDOW_PROBE', env)
                    self.assertEqual(env['FEX_TSOENABLED'], '0')
                    self.assertEqual(env['WINEPREFIX'], str(self.base / 'prefix'))

    def test_cli_propagates_diagnostic_switches_and_preserves_defaults(self):
        for flags, window_probe, dll_logging in (
                ([], True, True), (['--no-window-probe'], False, True),
                (['--no-dll-logging'], True, False),
                (['--no-window-probe', '--no-dll-logging'], False, False)):
            with self.subTest(flags=flags), patch.object(native, 'NativeRuntime') as runtime:
                runtime.return_value.launch.return_value = 0
                self.assertEqual(native.main(['--dry-run', '--timeout', '3600'] + flags), 0)
                runtime.return_value.launch.assert_called_once_with(
                    None, 3600, True, window_probe=window_probe, dll_logging=dll_logging)

    def test_launch_receipt_records_effective_diagnostic_environment(self):
        instance = native.NativeRuntime(self.base)
        child = Mock(pid=123, poll=Mock(return_value=0), wait=Mock(return_value=0))
        with patch.object(instance, 'check'), patch.object(native, 'ROOT', self.base), \
             patch.object(native, 'exclusive_operation'), \
             patch.object(native.shutil, 'disk_usage', return_value=SimpleNamespace(free=10 * 1024 ** 3)), \
             patch.object(native.subprocess, 'Popen', return_value=child) as launch, \
             patch.object(native.subprocess, 'run'), redirect_stdout(io.StringIO()):
            self.assertEqual(instance.launch(window_probe=False, dll_logging=False), 0)
        receipt = json.loads(next((self.base / 'logs').glob('native-*/run.json')).read_text())
        env = launch.call_args.kwargs['env']
        self.assertNotIn('DYLD_INSERT_LIBRARIES', env)
        self.assertNotIn('UEFN_WINDOW_PROBE', env)
        self.assertEqual(env['WINEDEBUG'], '-loaddll')
        self.assertEqual(receipt['diagnostics'], {key: env.get(key) for key in (
            'DYLD_INSERT_LIBRARIES', 'UEFN_WINDOW_PROBE', 'WINEDEBUG',
            'VKMT_WOW64_SYNC_METRICS', 'MADEIRA_FRAME_STATS', 'FEX_SILENTLOG')})
        events = [json.loads(line) for line in next((self.base / 'logs').glob('native-*/decisions.jsonl')).read_text().splitlines()]
        choices = {event['title']: event['selected'] for event in events if event['kind'] == 'decision'}
        self.assertEqual(choices, {'Runtime route': 'apple-silicon', 'Editor renderer': 'D3D12',
                                   'Window observer': 'disabled', 'DLL tracing': 'disabled'})
        self.assertEqual(events[-1]['exit_code'], 0)

    def test_default_project_and_arguments_preserved(self):
        command = native.NativeRuntime(self.base).command()
        self.assertEqual(command[2], self.manifest['project'])
        self.assertEqual(command[3:], self.manifest['arguments'])
        project = self.base / 'space project.uefnproject'
        project.touch()
        self.assertEqual(native.NativeRuntime(self.base).command(str(project))[2], 'Z:' + str(project).replace('/', '\\'))
        for wine_path in ('Z:' + str(project), 'Z:' + str(project).replace('/', '\\')):
            with self.subTest(wine_path=wine_path):
                self.assertEqual(native.NativeRuntime(self.base).command(wine_path)[2], wine_path)

    def test_missing_default_and_relative_z_project_are_rejected(self):
        self.project.unlink()
        with self.assertRaisesRegex(RuntimeError, 'Project file missing'):
            native.NativeRuntime(self.base).command()
        with self.assertRaisesRegex(RuntimeError, 'absolute macOS project path'):
            native.NativeRuntime(self.base).command(r'Z:relative\MinimalTest.uefnproject')

    def test_dry_run_never_creates_logs_state_or_lock(self):
        instance = native.NativeRuntime(self.base)
        before = sorted(self.base.rglob('*'))
        with patch.object(instance, 'check'), patch.object(native, 'exclusive_operation') as lock, \
             patch.object(native.subprocess, 'Popen') as launch, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(instance.launch(dry=True, window_probe=False, dll_logging=False), 0)
        preview = json.loads(output.getvalue())
        self.assertNotIn('DYLD_INSERT_LIBRARIES', preview['environment'])
        self.assertNotIn('UEFN_WINDOW_PROBE', preview['environment'])
        self.assertEqual(preview['environment']['WINEDEBUG'], '-loaddll')
        self.assertIsNone(preview['diagnostics']['DYLD_INSERT_LIBRARIES'])
        self.assertEqual(preview['diagnostics']['WINEDEBUG'], '-loaddll')
        lock.assert_not_called()
        launch.assert_not_called()
        self.assertEqual(before, sorted(self.base.rglob('*')))

    def test_stops_only_the_popen_child_and_escalates_after_timeout(self):
        child = Mock()
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired('owned-child', 15), 0]
        native.stop_child(child)
        child.send_signal.assert_called_once_with(signal.SIGTERM)
        child.kill.assert_called_once_with()

    def test_does_not_signal_finished_child(self):
        child = Mock()
        child.poll.return_value = 0
        native.stop_child(child)
        child.send_signal.assert_not_called()
        child.kill.assert_not_called()

    def test_log_retention_preserves_current_other_options_and_symlinks(self):
        logs = self.base / 'logs'
        logs.mkdir()
        for name in ('native-001', 'native-002', 'native-003', 'native-004', 'rosetta-001'):
            (logs / name).mkdir()
        (logs / 'native-link').symlink_to(self.runtime, target_is_directory=True)
        native.prune_logs(logs, logs / 'native-001')
        self.assertEqual({path.name for path in logs.iterdir()},
                         {'native-001', 'native-003', 'native-004', 'rosetta-001', 'native-link'})
        self.assertTrue(self.runtime.is_dir())


class SharedLockTests(unittest.TestCase):
    def test_two_options_share_one_lock_and_release_after_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(common, 'require_editor_idle'):
            root = Path(tmp)
            with common.exclusive_operation(root):
                with self.assertRaisesRegex(RuntimeError, 'Another UEFN operation'):
                    with common.exclusive_operation(root):
                        pass
            with self.assertRaisesRegex(ValueError, 'fixture'):
                with common.exclusive_operation(root):
                    raise ValueError('fixture')
            with common.exclusive_operation(root):
                pass

    def test_exact_editor_process_blocks_launch_but_command_text_does_not(self):
        with patch.object(common.subprocess, 'run') as run:
            run.return_value = Mock(stdout='1 /bin/python-name-with-UnrealEditorFortnite-Win64-Shipping.exe-text\n')
            common.require_editor_idle()
            run.return_value = Mock(stdout='2 /wine/UnrealEditorFortnite-Win64-Shipping.exe\n')
            with self.assertRaisesRegex(RuntimeError, 'PID 2'):
                common.require_editor_idle()

    def test_wine_startup_is_detected_before_guest_process_name_is_set(self):
        loader = '/runtime/UEFN Apple Silicon.app/Contents/MacOS/wine'
        editor = '/prefix/Program Files/Epic Games/' + common.EDITOR_NAME
        with patch.object(common.subprocess, 'run') as run:
            run.side_effect = [Mock(stdout='42 ' + loader + '\n'),
                               Mock(stdout='42 ' + loader + ' ' + editor + ' -d3d12\n')]
            with self.assertRaisesRegex(RuntimeError, 'starting.*PID 42'):
                common.require_editor_idle()
            self.assertTrue(all('-ww' in call.args[0] for call in run.call_args_list))

    def test_wine_first_guest_path_handles_spaces_and_rejects_helper_text(self):
        loader = '/runtime/UEFN Apple Silicon.app/Contents/MacOS/wine'
        editor = '/prefix/Program Files/Epic Games/' + common.EDITOR_NAME
        for argument in (editor + ' -d3d12', '"' + editor + '" -d3d12',
                         'C:\\Program Files\\Epic Games\\' + common.EDITOR_NAME):
            with self.subTest(argument=argument):
                self.assertTrue(common.wine_starts_editor(loader + ' ' + argument, loader))
        for argument in ('cmd.exe /c echo ' + editor, '/prefix/helper.exe ' + editor,
                         editor + '-text', '"' + editor, '"' + editor + '"-text'):
            with self.subTest(argument=argument):
                self.assertFalse(common.wine_starts_editor(loader + ' ' + argument, loader))
        self.assertFalse(common.wine_starts_editor('/usr/bin/python3 ' + editor, loader))


if __name__ == '__main__':
    unittest.main()
