"""Format checks prevent mislabeled native graphics candidates from staging."""
import struct
import unittest

from scripts.candidates import madeira_graphics as graphics


class MadeiraArchitectureTests(unittest.TestCase):
    def test_arm64ec_is_distinct_from_x64(self):
        # LLVM considers CHPE metadata rather than just the PE machine field.
        graphics.require_arm64ec_report('Format: COFF-ARM64EC\nArch: aarch64\n')
        with self.assertRaises(RuntimeError):
            graphics.require_arm64ec_report('Format: COFF-x86-64\nArch: x86_64\n')

    def test_missing_or_contradictory_architecture_is_refused(self):
        for report in ['', 'Format: COFF-ARM64EC\n', 'Format: COFF-ARM64EC\nArch: x86_64\n']:
            with self.subTest(report=report):
                with self.assertRaises(RuntimeError):
                    graphics.require_arm64ec_report(report)

    def test_native_macho_requires_arm64(self):
        native = struct.pack('<II', 0xFEEDFACF, 0x0100000C) + bytes(24)
        graphics.require_arm64_macho(native)
        intel = struct.pack('<II', 0xFEEDFACF, 0x01000007) + bytes(24)
        with self.assertRaises(RuntimeError):
            graphics.require_arm64_macho(intel)


if __name__ == '__main__':
    unittest.main()
