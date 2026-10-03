import unittest

from scripts.candidates import run_visible_presentation_probe as probe


class VisiblePresentationProbeTests(unittest.TestCase):
    def test_readback_api_pass_requires_exact_marker_and_successful_exit(self):
        result = {'exit_code': 0, 'timed_out': False}
        self.assertEqual(probe.classify(result, probe.PASS_MARKER + '\n'), 'PASS')
        for text in ('', 'not ' + probe.PASS_MARKER, probe.PASS_MARKER + '-extra'):
            self.assertEqual(probe.classify(result, text), 'FAIL')
        self.assertEqual(probe.classify(dict(result, exit_code=1), probe.PASS_MARKER), 'FAIL')
        self.assertEqual(probe.classify(dict(result, timed_out=True), probe.PASS_MARKER), 'TIMEOUT')

    def test_present_api_only_and_gpu_readback_only_cannot_pass_combined_probe(self):
        result = {'exit_code': 0, 'timed_out': False}
        text = ('READBACK verified=216000 pixels bands=magenta,green,cyan before-first-present\n'
                'PRESENT first-frame=S_OK\n')
        self.assertEqual(probe.classify(result, text), 'FAIL')


if __name__ == '__main__':
    unittest.main()
