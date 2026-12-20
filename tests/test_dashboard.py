from contextlib import redirect_stderr
from contextlib import nullcontext, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.dashboard import Dashboard, READ_LIMIT, bounded_log, decisions_for, discover, read_events, redact, timestamp
from scripts.runtime.telemetry import DecisionLog


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'logs/native-20261109T220327615616Z'
        self.folder.mkdir(parents=True)
        self.meta = self.folder / 'run.json'
        self.meta.write_text(json.dumps({
            'started_utc': '20261109T220327615616Z', 'finished_utc': '2026-11-09T22:32:33.639330+00:00',
            'pid': 112, 'exit_code': 3, 'command': ['wine', 'editor.exe', '-d3d12', '-AUTH_PASSWORD=private'],
            'diagnostics': {'UEFN_WINDOW_PROBE': None, 'WINEDEBUG': '+loaddll'},
        }))
        (self.folder / 'launcher.log').write_text('[2026.11.09-22.03.27:615]LogInit: Info: boot\n'
                                                 'LogRHI: Error: texture failed\n'
                                                 'Authorization: Bearer private-bearer-token\n')
        self.dashboard = Dashboard(self.root, state_dirs=[])

    def test_real_metadata_preserves_times_failure_and_unknown_decision_times(self):
        with patch('scripts.dashboard.processes', return_value=([], None)):
            snapshot = self.dashboard.snapshot()
        run = snapshot['runs'][0]
        self.assertEqual(run['status'], 'failed')
        self.assertEqual(run['started_at'], '2026-11-09T22:03:27.615616+00:00')
        self.assertAlmostEqual(run['duration_seconds'], 1746.023714)
        detail = self.dashboard.detail(run['id'])
        self.assertEqual(len(detail['decisions']), 4)
        self.assertTrue(all(not item['recorded'] and item['timestamp'] is None for item in detail['decisions']))
        renderer = next(item for item in detail['decisions'] if item['title'] == 'Editor renderer')
        self.assertEqual(renderer['options'], ['D3D12'])
        self.assertEqual(detail['log_counts']['error'], 1)
        self.assertEqual(detail['logs'][0]['timestamp'], '2026-11-09T22:03:27.615000+00:00')
        exported = json.dumps([snapshot, detail])
        self.assertNotIn('AUTH_PASSWORD', exported)
        self.assertNotIn('private-bearer-token', exported)

    def test_receipts_show_chosen_options_and_ignore_an_in_progress_last_line(self):
        receipts = self.folder / 'decisions.jsonl'
        log = DecisionLog(receipts, 'apple-silicon')
        log.decision('Directory polling', '500 ms', ['50 ms', '500 ms'], 'Lower CPU requested.', 'performance')
        log.finish(0)
        with receipts.open('a') as stream:
            stream.write('{"schema_version":1,"kind":')
        self.assertEqual(len(read_events(receipts)), 3)
        source = self.dashboard.sources()[0]
        decisions = decisions_for(source, {}, read_events(receipts))
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]['selected'], '500 ms')
        self.assertEqual(decisions[0]['options'], ['50 ms', '500 ms'])
        self.assertTrue(decisions[0]['recorded'])
        self.assertIsNotNone(decisions[0]['timestamp'])
        self.assertGreaterEqual(decisions[0]['elapsed_ms'], 0)
        self.assertEqual(receipts.stat().st_mode & 0o777, 0o600)

    def test_missing_result_is_not_success_or_an_assumed_running_process(self):
        self.meta.write_text(json.dumps({'started_utc':'2026-11-09T22:03:27+00:00', 'pid':112}))
        source = self.dashboard.sources()[0]
        run = self.dashboard.summarize(source, active=[{'pid':999}])
        self.assertEqual(run['status'], 'unfinished')
        self.assertIsNone(run['duration_seconds'])
        self.assertEqual(self.dashboard.summarize(source, active=[{'pid':112}])['status'], 'running')

    def test_portable_launch_is_discovered_and_uses_its_receipt(self):
        state = self.root / 'state'
        state.mkdir()
        log = state / 'launch-1794263776828100000.log'
        log.touch()
        receipt = DecisionLog(log.with_suffix('.decisions.jsonl'), 'metalsharp-arm64')
        receipt.decision('Runtime route', 'apple-silicon', ['apple-silicon', 'rosetta'], 'Default route.')
        receipt.finish(-15)
        sources = discover(self.root, [state, state])
        portable = next(source for source in sources if source.log == log)
        run = self.dashboard.summarize(portable)
        self.assertEqual(run['profile'], 'metalsharp-arm64')
        self.assertEqual(run['status'], 'failed')
        self.assertIsNotNone(run['duration_seconds'])
        self.assertEqual(len(sources), 2)

    def test_guard_stops_are_distinct_from_unexpected_failures(self):
        data = json.loads(self.meta.read_text())
        data.update(exit_code=-15, stopped_for='timeout')
        self.meta.write_text(json.dumps(data))
        run = self.dashboard.summarize(self.dashboard.sources()[0])
        self.assertEqual(run['status'], 'stopped')
        self.assertEqual(run['stopped_for'], 'timeout')
        self.assertEqual(run['exit_code'], -15)

    def test_experiment_without_a_recorded_profile_is_not_assigned_a_runtime(self):
        self.folder.rename(self.folder.with_name('perf-trial'))
        source = self.dashboard.sources()[0]
        run = self.dashboard.summarize(source)
        self.assertEqual(run['profile'], 'unknown')
        self.assertFalse(any(item['title'] == 'Runtime route' for item in
                             self.dashboard.detail(run['id'])['decisions']))

    def test_large_logs_are_bounded_and_include_both_ends(self):
        log = self.folder / 'launcher.log'
        log.write_bytes(b'first-line\n' + b'middle-line\n' * READ_LIMIT + b'last-line\n')
        raw, truncated = bounded_log(log)
        self.assertTrue(truncated)
        self.assertLess(len(raw), READ_LIMIT + 100)
        self.assertTrue(raw.startswith('first-line'))
        self.assertTrue(raw.endswith('last-line\n'))
        detail = self.dashboard.detail(self.dashboard.sources()[0].id)
        self.assertTrue(detail['logs_sampled'])
        self.assertLessEqual(len(detail['logs']), 600)

    def test_arbitrary_run_ids_and_external_log_paths_do_not_expose_files(self):
        self.assertIsNone(self.dashboard.detail('../../etc/passwd'))
        external = self.root / 'secret.log'
        external.write_text('external-should-not-be-read')
        data = json.loads(self.meta.read_text())
        data['ue_log'] = str(external)
        self.meta.write_text(json.dumps(data))
        (self.folder / 'editor.log').symlink_to(external)
        detail = self.dashboard.detail(self.dashboard.sources()[0].id)
        self.assertNotIn('external-should-not-be-read', json.dumps(detail))

    def test_telemetry_failure_warns_without_changing_a_launch(self):
        error = io.StringIO()
        with redirect_stderr(error):
            receipts = DecisionLog(self.root / 'missing/decisions.jsonl', 'apple-silicon')
            receipts.finish(0)
        self.assertIn('telemetry unavailable', error.getvalue())
        self.assertTrue(receipts.failed)

    def test_credential_redaction_handles_header_cli_and_query_formats(self):
        for text, secret in [
            ('Authorization: Bearer header-private', 'header-private'),
            ('-AUTH_PASSWORD=cli-private', 'cli-private'),
            ('https://example.invalid/?exchangeCode=query-private&x=1', 'query-private'),
            ('{"access_token":"json-private"}', 'json-private'),
            ('api_key=key-private', 'key-private'),
        ]:
            with self.subTest(text=text):
                self.assertNotIn(secret, redact(text))

    def test_legacy_local_times_are_not_invented_as_utc(self):
        self.assertIsNone(timestamp('2026-11-09T22:03:27'))
        self.assertEqual(timestamp('20261109T220327Z'), '2026-11-09T22:03:27+00:00')
        self.assertIsNone(timestamp('not-a-date'))

    def test_portable_launcher_receipts_match_applied_graphics_and_polling(self):
        spec = importlib.util.spec_from_file_location('dashboard_test_launcher',
            Path(__file__).resolve().parents[1] / 'bin/run-mullion-uefn.py')
        launcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launcher)
        for macos, expected in [('26.0', 'Metal 3.2'), ('27.0', 'automatic')]:
            with self.subTest(macos=macos):
                state = self.root / macos
                state.mkdir()
                game = state / 'game'
                editor = game / launcher.EDITOR
                editor.parent.mkdir(parents=True)
                editor.touch()
                with patch('sys.argv', ['launcher', '--game', str(game), '--state-dir', str(state),
                                        '--directory-poll-ms', '500']), \
                        patch.object(launcher.platform, 'system', return_value='Darwin'), \
                        patch.object(launcher.platform, 'machine', return_value='arm64'), \
                        patch.object(launcher.platform, 'mac_ver', return_value=(macos, (), '')), \
                        patch.object(launcher, 'exclusive_operation', return_value=nullcontext()), \
                        patch.object(launcher, 'prepare_runtime', return_value=state / 'runtime'), \
                        patch.object(launcher, 'install_lore_winsock'), \
                        patch.object(launcher, 'install_editor_defaults'), \
                        patch.object(launcher.subprocess, 'check_output', return_value='C:\\users\\fixture\\AppData\\Local'), \
                        patch.object(launcher.subprocess, 'Popen', return_value=SimpleNamespace(
                            returncode=0, wait=lambda: 0, poll=lambda: 0, terminate=lambda: None, kill=lambda: None,
                        )), \
                        patch.object(launcher.subprocess, 'run', return_value=SimpleNamespace(returncode=0)), \
                        redirect_stdout(io.StringIO()):
                    self.assertEqual(launcher.main(), 0)
                receipts = read_events(next(state.glob('launch-*.decisions.jsonl')))
                choices = {event['title']: event['selected'] for event in receipts if event['kind'] == 'decision'}
                self.assertEqual(choices['Metal shader target'], expected)
                self.assertEqual(choices['Directory polling'], '500 ms')
                self.assertEqual(choices['Editor renderer'], 'D3D12')
                self.assertEqual(receipts[-1]['exit_code'], 0)


if __name__ == '__main__':
    unittest.main()
