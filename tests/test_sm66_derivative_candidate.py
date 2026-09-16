import struct
import unittest

from scripts.candidates import sm66_derivative_candidate as m


class ShaderModel66DerivativeCandidateTests(unittest.TestCase):
    def test_spirv_fixture_declares_linear_compute_derivatives(self):
        data = m.linear_derivative_spirv()
        words = struct.unpack("<" + "I" * (len(data) // 4), data)
        self.assertEqual(words[:2], (0x07230203, 0x00010600))
        self.assertIn((2 << 16) | 17, words)  # OpCapability
        self.assertIn(5350, words)  # ComputeDerivativeGroupLinearKHR
        self.assertIn(5290, words)  # DerivativeGroupLinearKHR
        for opcode in (207, 208, 209):  # OpDPdx, OpDPdy, OpFwidth
            self.assertTrue(any((word & 0xffff) == opcode for word in words))

    def test_spirv_cross_patch_is_linear_compute_only(self):
        patch = m.SPIRV_PATCH.read_text()
        self.assertIn("ExecutionModeDerivativeGroupLinearKHR", patch)
        self.assertIn("simd_shuffle_xor(value, 1)", patch)
        self.assertIn("simd_shuffle_xor(value, 2)", patch)
        self.assertIn("else\n+\t\t\tMSL_UFOP(dfdx)", patch)
        self.assertNotIn("DerivativeGroupQuadsKHR", patch)

    def test_moltenvk_patch_advertises_only_proven_linear_feature(self):
        patch = m.MOLTENVK_PATCH.read_text()
        self.assertIn("KHR_compute_shader_derivatives", patch)
        self.assertIn("computeDerivativeGroupQuads = false", patch)
        self.assertIn("computeDerivativeGroupLinear", patch)
        self.assertIn("_gpuCapabilities.isAppleGPU", patch)
        self.assertNotIn("shaderBufferInt64Atomics", patch)

    def test_native_probes_cover_direct_metal_and_vulkan_dispatch(self):
        metal = m.METAL_RUNNER.read_text()
        vulkan = m.VULKAN_RUNNER.read_text()
        self.assertIn("newLibraryWithSource", metal)
        self.assertIn("pipeline.threadExecutionWidth", metal)
        self.assertIn("VK_KHR_COMPUTE_SHADER_DERIVATIVES_EXTENSION_NAME", vulkan)
        self.assertIn("vkCreateComputePipelines", vulkan)
        self.assertIn("vkCmdDispatch", vulkan)

    def test_launcher_forces_native_arm64(self):
        launcher = (m.ROOT / "scripts/candidates/"
                    "probe-sm66-derivative-candidate.sh").read_text()
        self.assertIn("/usr/bin/arch -arm64", launcher)
        self.assertIn("/usr/bin/python3 -m", launcher)


if __name__ == "__main__":
    unittest.main()
