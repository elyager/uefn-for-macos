from contextlib import redirect_stdout
import io
import json
import plistlib
import unittest

from scripts import benchmark
from scripts.runtime import presets


class PresetsTests(unittest.TestCase):
    def test_battery_saver_is_strictly_lower_or_equal_gpu_cost_than_balanced_and_lite(self):
        batt = presets.POWER_MODE_SPECS['battery']
        lite = presets.POWER_MODE_SPECS['lite']
        bal = presets.POWER_MODE_SPECS['balanced']

        self.assertEqual(batt.max_fps, 30)
        self.assertEqual(batt.screen_percentage, 40)
        self.assertEqual(batt.scalability_level, 0)
        self.assertEqual(batt.shadow_quality, 0)
        self.assertTrue(batt.idle_when_not_foreground)
        self.assertIsNone(batt.wine_thread_qos)

        # Battery saver and Lite share minimal GPU settings, differing on background idle throttling
        self.assertEqual(lite.screen_percentage, batt.screen_percentage)
        self.assertEqual(lite.scalability_level, batt.scalability_level)
        self.assertFalse(lite.idle_when_not_foreground)

        # Balanced sits above battery-saver/lite in FPS and scale while keeping shadows/Lumen/VSM off
        self.assertGreater(bal.max_fps, batt.max_fps)
        self.assertGreater(bal.screen_percentage, batt.screen_percentage)
        self.assertEqual(bal.shadow_quality, 0)
        self.assertFalse(bal.virtual_shadow_maps)
        self.assertFalse(bal.lumen_diffuse_indirect)

    def test_resolve_launch_config_applies_presets_and_explicit_overrides(self):
        cfg = presets.resolve_launch_config(preset='max-performance', on_battery_fn=lambda: True)
        self.assertEqual(cfg['resolved_power_mode'], 'performance')
        self.assertEqual(cfg['perf_profile'], 'aggressive')
        self.assertFalse(cfg['relax_qos'])

        overridden = presets.resolve_launch_config(
            preset='max-performance',
            power_mode='battery',
            perf_profile='fast',
            directory_poll_ms=60000,
        )
        self.assertEqual(overridden['resolved_power_mode'], 'battery')
        self.assertEqual(overridden['decision_power_label'], 'battery-saver')
        self.assertEqual(overridden['perf_profile'], 'fast')
        self.assertEqual(overridden['directory_poll_ms'], 60000)
        self.assertTrue(overridden['relax_qos'])

        # Balanced relaxes CPU QoS when on battery power
        bal_batt = presets.resolve_launch_config(preset='balanced', on_battery_fn=lambda: True)
        self.assertTrue(bal_batt['relax_qos'])
        bal_ac = presets.resolve_launch_config(preset='balanced', on_battery_fn=lambda: False)
        self.assertFalse(bal_ac['relax_qos'])

    def test_invalid_preset_and_profile_values_fail_fast(self):
        with self.assertRaises(ValueError):
            presets.resolve_launch_config(preset='nonexistent')
        with self.assertRaises(ValueError):
            presets.resolve_launch_config(power_mode='turbo')
        with self.assertRaises(ValueError):
            presets.resolve_launch_config(perf_profile='ultra')
        with self.assertRaises(ValueError):
            presets.resolve_launch_config(directory_poll_ms=123)

    def test_presets_cli_json_lists_all_presets(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(presets.main(['--json']), 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(set(payload.keys()), set(presets.PRESET_NAMES))
        self.assertIn('r.ScreenPercentage 40', payload['battery-saver']['exec_cmds'])
        self.assertIn('t.IdleWhenNotForeground 0', payload['lite']['exec_cmds'])


class BenchmarkPowerAndComparisonTests(unittest.TestCase):
    def test_parse_pmset_and_smart_battery_and_compute_delta(self):
        pmset_before = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t84%; discharging; 3:12 remaining present: true\n"
        pmset_after = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t80%; discharging; 2:50 remaining present: true\n"
        batt_before = plistlib.dumps([{
            'ExternalConnected': False,
            'IsCharging': False,
            'CurrentCapacity': 84,
            'AppleRawCurrentCapacity': 3200,
            'AppleRawMaxCapacity': 3800,
            'Voltage': 12100,
            'InstantAmperage': (1 << 64) - 1450,
            'PowerTelemetryData': {
                'SystemLoad': 16500,
                'SystemPowerIn': 0,
                'SystemEnergyConsumed': 1000,
            },
        }])
        batt_after = plistlib.dumps([{
            'ExternalConnected': False,
            'IsCharging': False,
            'CurrentCapacity': 80,
            'AppleRawCurrentCapacity': 3040,
            'AppleRawMaxCapacity': 3800,
            'Voltage': 12000,
            'InstantAmperage': (1 << 64) - 1500,
            'PowerTelemetryData': {
                'SystemLoad': 17500,
                'SystemPowerIn': 0,
                'SystemEnergyConsumed': 1150,
            },
        }])

        before = {**benchmark.parse_pmset_battery(pmset_before), **benchmark.parse_smart_battery_plist(batt_before)}
        after = {**benchmark.parse_pmset_battery(pmset_after), **benchmark.parse_smart_battery_plist(batt_after)}
        self.assertEqual(before['instant_amperage_ma'], -1450)
        self.assertEqual(before['percent'], 84)

        delta = benchmark.compute_power_delta(before, after, duration_s=1800.0)
        self.assertEqual(delta['battery_drain_pct'], 4)
        self.assertEqual(delta['drain_pct_per_hour'], 8.0)
        self.assertEqual(delta['battery_drain_mah'], 160)
        self.assertEqual(delta['drain_mah_per_hour'], 320.0)
        self.assertEqual(delta['system_energy_mwh_delta'], 150)
        self.assertEqual(delta['avg_system_load_w'], 17.0)

    def test_comparison_markdown_marks_unmeasured_metrics_honestly(self):
        report = {
            'timestamp': '2026-12-14-090000',
            'macos': '27.2.1',
            'machine': 'arm64',
            'power': "Now drawing from 'AC Power'",
            'workload': 'viewport',
            'trials': [
                {
                    'name': 'battery-saver',
                    'preset': 'battery-saver',
                    'power_mode': 'battery',
                    'renderer': 'd3d12',
                    'perf_profile': 'fast',
                    'wall_to_init_s': 61.5,
                    'peak_phys_footprint_gib': 11.2,
                    'steady_state': {'editor_cpu_pct': 82.0},
                    'power_delta': {},
                    'metal': None,
                    'rhi_errors': 0,
                },
                {
                    'name': 'performance',
                    'preset': 'performance',
                    'power_mode': 'performance',
                    'renderer': 'd3d12',
                    'perf_profile': 'fast',
                    'wall_to_init_s': 55.2,
                    'peak_phys_footprint_gib': 13.8,
                    'steady_state': {'editor_cpu_pct': 142.0},
                    'power_delta': {'battery_drain_pct': 5, 'drain_pct_per_hour': 10.0, 'avg_system_load_w': 18.5},
                    'metal': {'fps_median': 48.2, 'fps_mean': 46.1, 'avg_gpu_ms': 6.4},
                    'rhi_errors': 0,
                },
            ],
        }
        md = benchmark.format_comparison_markdown(report)
        self.assertIn('| battery-saver | battery-saver | d3d12 | 61.5 | not measured | not measured |', md)
        self.assertIn('| performance | performance | d3d12 | 55.2 | 48.2 | 6.4 | 142.0 | 13.8 | 5% (10.0%/h) | 18.5 | 0 |', md)

    def test_detect_seed_runtime_app_prefers_wine_14_fsevents(self):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            seed = Path(tmp)
            self.assertIsNone(benchmark.detect_seed_runtime_app(seed))
            v14 = seed / 'MetalSharp-Wine-14.0-fsevents.app'
            v14.mkdir()
            self.assertEqual(benchmark.detect_seed_runtime_app(seed), v14)


if __name__ == '__main__':
    unittest.main()
