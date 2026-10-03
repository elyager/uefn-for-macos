import unittest

from scripts.candidates import madeira_wine as m


class MadeiraWineTests(unittest.TestCase):
    def test_source_transform_preserves_surrounding_handlers(self):
        prefix, suffix = '/* preceding handler */\n', '\n/* following handler */\n'
        source = prefix + m.DECLARATION + '\n' + m.ANCHOR + suffix
        output = m.patch_source(source)
        self.assertTrue(output.startswith(prefix))
        self.assertTrue(output.endswith(suffix))
        with self.assertRaises(SystemExit):
            m.patch_source(output)

    def test_refuses_unknown_or_already_patched_source(self):
        for source in ('', m.ANCHOR + m.ANCHOR, m.GUARD):
            with self.assertRaises(SystemExit):
                m.patch_source(source)
