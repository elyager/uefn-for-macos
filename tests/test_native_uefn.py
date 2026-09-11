import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest


MODULE = Path(__file__).resolve().parents[1] / 'scripts/native_uefn.py'
sys.path.insert(0, str(MODULE.parent))
spec = importlib.util.spec_from_file_location('native_uefn_candidate_test', MODULE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class NativeUEFNCandidateTests(unittest.TestCase):
    def test_editor_command_uses_selected_game(self):
        command = m.editor_command(Path('/runtime/build'), Path('/game'))
        self.assertEqual(command[1], '/game/' + str(m.EDITOR_RELATIVE))
        self.assertNotIn('-nocrashreports', command)
        self.assertNotIn('-noexceptionhandler', command)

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
