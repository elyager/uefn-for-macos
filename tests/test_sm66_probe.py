import importlib.util
from pathlib import Path
import tempfile
import unittest


MODULE = Path(__file__).resolve().parents[1] / 'scripts/sm66_probe.py'
spec = importlib.util.spec_from_file_location('sm66_probe', MODULE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class ShaderModel66ProbeTests(unittest.TestCase):
    def test_finds_first_complete_vulkan_header_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            incomplete = root / 'incomplete'
            complete = root / 'complete'
            incomplete.mkdir()
            (complete / 'vulkan').mkdir(parents=True)
            (complete / 'vulkan/vulkan.h').touch()
            self.assertEqual(
                m.find_vulkan_headers((incomplete, complete)), complete)

    def test_build_is_native_arm64_and_links_only_moltenvk(self):
        command = m.build_vulkan_command('/usr/bin/clang', Path('/headers'), Path('/tmp/probe'))
        self.assertEqual(command[:4], ['/usr/bin/clang', '-arch', 'arm64', '-O2'])
        self.assertIn('-lMoltenVK', command)
        self.assertIn('-Wl,-rpath,' + str(m.PROVIDER), command)
        self.assertNotIn('wine', ' '.join(command).lower())
        self.assertNotIn('rosetta', ' '.join(command).lower())

    def test_run_is_forced_to_native_arm64(self):
        self.assertEqual(
            m.run_command(Path('/tmp/probe')),
            ['/usr/bin/arch', '-arm64', '/tmp/probe'])

    def test_native_probe_contains_the_exact_vkd3d_sm66_conjunction(self):
        source = m.VULKAN_SOURCE.read_text()
        for predicate in (
                'derivatives.computeDerivativeGroupLinear',
                'features12.shaderBufferInt64Atomics',
                'features12.shaderInt8',
                'subgroup_gate'):
            self.assertIn(predicate, source)
        self.assertIn('fixed_subgroup_size || compute_required_size', source)
        self.assertIn('return sm66_gate ? 0 : 2;', source)

    def test_metal_probe_exercises_candidate_primitives_without_advertising_them(self):
        command = m.build_metal_command('/usr/bin/clang', Path('/tmp/probe'))
        self.assertEqual(command[:4], ['/usr/bin/clang', '-arch', 'arm64', '-fobjc-arc'])
        source = m.METAL_SOURCE.read_text()
        for primitive in ('simd_shuffle_xor', 'atomic_min_explicit',
                          'atomic_fetch_add_explicit', 'dfdx'):
            self.assertIn(primitive, source)


if __name__ == '__main__':
    unittest.main()
