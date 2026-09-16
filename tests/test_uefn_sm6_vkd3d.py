import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'native/macos26/manifests/uefn-sm6-vkd3d-manifest.json'


class UEFNSM6VKD3DCandidateTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST.read_text())

    def test_manifest_pins_source_patches_and_toolchain(self):
        self.assertEqual(
            self.manifest['source']['commit'],
            '3dfc6f07d0953b1e8b41705275c2c59cc7374fc5')
        self.assertEqual(len(self.manifest['source']['submodules']), 8)
        self.assertEqual(len(self.manifest['source']['patches']), 4)
        self.assertEqual(
            self.manifest['source']['patches'][-1]['git_apply_args'],
            ['--unidiff-zero'])
        self.assertEqual(self.manifest['toolchain']['clang_version'], '22.1.8')

    def test_preserved_and_historical_hashes_are_not_conflated(self):
        preserved = self.manifest['artifacts']['preserved_rebuild_sha256']
        historical = self.manifest['artifacts']['historical_successful_sha256']
        self.assertNotEqual(preserved['d3d12.dll'], historical['d3d12.dll'])
        self.assertNotEqual(
            preserved['d3d12core.dll'], historical['d3d12core.dll'])
        self.assertEqual(preserved['dxgi.dll'], historical['dxgi.dll'])

    def test_recovered_launch_profile_is_explicit(self):
        self.assertEqual(
            self.manifest['launch_profile'], {
                'rhi': 'd3d12',
                'vkd3d_config': 'nodxr',
                'vkd3d_feature_level': '12_2',
                'vkd3d_shader_model': '6_6',
                'editor_argument': '-r.RayTracing=0',
            })

    def test_rebuild_wrapper_forces_native_arm64(self):
        wrapper = (ROOT / 'scripts/candidates/'
                   'rebuild-uefn-sm6-vkd3d.sh').read_text()
        self.assertIn('/usr/bin/arch -arm64', wrapper)
        self.assertNotIn('arch -x86_64', wrapper)


if __name__ == '__main__':
    unittest.main()
