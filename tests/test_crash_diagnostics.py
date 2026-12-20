import json
from pathlib import Path
import tempfile
import unittest

from scripts.runtime import crash_diagnostics as cd


class CrashDiagnosticsTests(unittest.TestCase):
    def test_normalize_exit_code_handles_signals_and_zero(self):
        self.assertEqual(cd.normalize_exit_code(0), 0)
        self.assertEqual(cd.normalize_exit_code(3), 3)
        self.assertEqual(cd.normalize_exit_code(-15), 143)
        self.assertEqual(cd.normalize_exit_code(-9), 137)
        self.assertEqual(cd.normalize_exit_code(-11), 139)
        self.assertEqual(cd.normalize_exit_code(None), 1)
        self.assertEqual(cd.normalize_exit_code(300), 300 & 0xFF)

    def test_decode_signal_supports_negative_posix_and_legacy_241(self):
        self.assertEqual(cd.decode_signal(-15), (15, 'SIGTERM'))
        self.assertEqual(cd.decode_signal(143), (15, 'SIGTERM'))
        self.assertEqual(cd.decode_signal(241), (15, 'SIGTERM'))
        self.assertEqual(cd.decode_signal(137), (9, 'SIGKILL'))
        self.assertIsNone(cd.decode_signal(0))
        self.assertIsNone(cd.decode_signal(3))

    def test_diagnose_exit_distinguishes_teardown_from_real_d3d12_and_map_crashes(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            launch_log = root / 'launch.log'
            editor_log = root / 'UnrealEditorFortnite.log'
            crashes_dir = root / 'Crashes'

            # 1. Benign Wine named-pipe shutdown assertion (raw exit 3 -> normalized 0)
            launch_log.write_text('Launching UEFN\n')
            editor_log.write_text(
                'LogRHI: Using Highest Feature Level of D3D12: SM6\n'
                'LogCore: Engine exit requested (reason: UUnrealEdEngine::CloseEditor())\n'
                'LogWindows: Error: appError called: Fatal error: '
                '[File:Z:/UEVFS/Root/Engine/Source/Runtime/Core/Private/Windows/WindowsPlatformNamedPipe.cpp] [Line: 33]\n'
                'FAILED (Disconnecting Named Pipe) with GetLastError() 0: Pipe listening.!\n'
                'LogWindows: FPlatformMisc::RequestExitWithStatus(1, 3, LaunchWindowsStartup.ExceptionHandler)\n'
            )
            diag_teardown = cd.diagnose_exit(3, launcher_log=launch_log, editor_log=editor_log)
            self.assertEqual(diag_teardown['category'], 'known_wine_named_pipe_teardown')
            self.assertEqual(diag_teardown['normalized_exit_code'], 0)

            # 2. Legacy 241 / -15 SIGTERM after D3D12 PSO hitches + GPU timeout + pipeline archive error
            launch_log.write_text(
                'err: Failed to write the pipeline archive /tmp/pipelines_400.metallib: '
                'Error Domain=MTLBinaryArchiveDomain Code=3\n'
            )
            editor_log.write_text(
                'LogRHI: RHI D3D12 with Feature Level SM6 is supported and will be used.\n'
                'Cmd: MAP LOAD FILE="../../../../../../Users/t/SmallTest/Content/NewMap.umap" TEMPLATE=0\n'
                'LogPSOHitching: Encountered 500 PSO creation hitches so far (217 graphics, 283 compute). 0 of them were precached.\n'
                'LogD3D12RHI: Warning: GPU timeout: A payload (0x1) on the [0x2, 3D] queue has not completed after 5.000842 seconds.\n'
            )
            diag_241 = cd.diagnose_exit(241, renderer='d3d12', launcher_log=launch_log, editor_log=editor_log)
            self.assertEqual(diag_241['category'], 'terminated_signal')
            self.assertEqual(diag_241['signal'], {'number': 15, 'name': 'SIGTERM'})
            self.assertIn('legacy exit 241', diag_241['summary'])
            self.assertTrue(any('--reset-shader-cache' in hint for hint in diag_241['recovery_hints']))
            self.assertEqual(diag_241['log_analysis']['pso_hitches'], 500)
            self.assertEqual(diag_241['log_analysis']['map_load_target'], 'NewMap.umap')

            # 3. Map load crash (exit 3) during GC with CrashContext XML (never masked)
            uecc = crashes_dir / 'UECC-Windows-1234_0000'
            uecc.mkdir(parents=True)
            (uecc / 'CrashContext.runtime-xml').write_text(
                '<FGenericCrashContext><RuntimeProperties>'
                '<CrashType>Crash</CrashType>'
                '<EngineMode>Editor</EngineMode>'
                '<ErrorMessage>Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0xfffffffa02940258</ErrorMessage>'
                '<PCallStack>UnrealEditorFortnite-Engine-Win64-Shipping 0x1 + 0x2</PCallStack>'
                '</RuntimeProperties></FGenericCrashContext>'
            )
            launch_log.write_text('Launching UEFN\n')
            editor_log.write_text(
                'LogRHI: RHI D3D12 with Feature Level SM6 is supported and will be used.\n'
                'Cmd: MAP LOAD FILE="../../../../../../Users/t/PillarsTest/Content/PillarsTest.umap"\n'
                'LogGarbage: Collecting garbage\n'
                'LogWindows: FPlatformMisc::RequestExitWithStatus(1, 3, WindowsPlatformCrashContext.EngineUnhandledExceptionFilter)\n'
            )
            diag_map = cd.diagnose_exit(3, renderer='d3d12', launcher_log=launch_log, editor_log=editor_log, crashes_dir=crashes_dir)
            self.assertEqual(diag_map['category'], 'map_load_crash')
            self.assertEqual(diag_map['normalized_exit_code'], 3)
            self.assertTrue(diag_map['log_analysis']['gc_during_map_load'])
            self.assertIn('PillarsTest.umap', diag_map['summary'])
            self.assertEqual(diag_map['crash_report']['crash_type'], 'Crash')

            # 4. CEF libcef crash
            (uecc / 'CrashContext.runtime-xml').write_text(
                '<FGenericCrashContext><RuntimeProperties>'
                '<CrashType>Crash</CrashType>'
                '<ErrorMessage>Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x0000000000000098</ErrorMessage>'
                '<PCallStack>libcef 0x00006fff53f90000 + 7d789e9</PCallStack>'
                '</RuntimeProperties></FGenericCrashContext>'
            )
            editor_log.write_text(
                'LogRHI: RHI D3D12 with Feature Level SM6 is supported and will be used.\n'
                'LogWindows: FPlatformMisc::RequestExitWithStatus(1, 3, WindowsPlatformCrashContext.EngineUnhandledExceptionFilter)\n'
            )
            diag_cef = cd.diagnose_exit(3, renderer='d3d12', launcher_log=launch_log, editor_log=editor_log, crashes_dir=crashes_dir)
            self.assertEqual(diag_cef['category'], 'cef_browser_crash')
            self.assertIn('CEFGPUAcceleration=0', ' '.join(diag_cef['recovery_hints']))

    def test_redacts_secrets_and_reads_large_logs_bounded(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            big = root / 'big.log'
            big.write_bytes(b'HEAD_LINE token=secret123\n' + b'middle\n' * 120_000 + b'TAIL_LINE Bearer abcdef.123\n')
            txt = cd.read_bounded_text(big, max_bytes=4096)
            self.assertIn('HEAD_LINE', txt)
            self.assertIn('TAIL_LINE', txt)
            self.assertIn('middle of large log omitted', txt)
            redacted = cd.redact(txt)
            self.assertNotIn('secret123', redacted)
            self.assertNotIn('abcdef.123', redacted)

    def test_cli_outputs_json_from_state_dir(self):
        with tempfile.TemporaryDirectory() as work:
            state = Path(work)
            (state / 'launch-100.log').write_text('err: Failed to write the pipeline archive /x.metallib\n')
            local = state / 'prefix/drive_c/users/tester/AppData/Local'
            ed_log = local / 'UnrealEditorFortnite/Saved/Logs/UnrealEditorFortnite.log'
            ed_log.parent.mkdir(parents=True)
            ed_log.write_text('LogRHI: RHI D3D12 with Feature Level SM6 is supported and will be used.\n')
            (state / 'launcher.json').write_text(json.dumps({'local_app_data': str(local)}))

            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cd.main(['--exit-code', '-15', '--state-dir', str(state), '--json'])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload['normalized_exit_code'], 143)
            self.assertEqual(payload['log_analysis']['pipeline_archive_errors'], 1)


if __name__ == '__main__':
    unittest.main()
