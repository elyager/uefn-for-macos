import importlib.util
from pathlib import Path
import plistlib
import tempfile
import unittest


spec = importlib.util.spec_from_file_location(
    'package_rosetta', Path(__file__).resolve().parents[1] / 'bin/package-rosetta.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class SharePackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='uefn-share-test-')
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name) / 'UEFN Rosetta.app'
        self.prefix = self.app / 'Contents/SharedSupport/prefix'
        self.prefix.mkdir(parents=True)
        defaults = ('WINE REGISTRY Version 2\n\n'
                    '[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Explorer\\\\Shell Folders]\n'
                    '"Personal"="C:\\\\users\\\\elyager\\\\Documents"\n')
        (self.prefix / 'userdef.reg').write_text(defaults)
        (self.prefix / 'user.reg').write_text(
            defaults + '\n[Software\\\\Wine\\\\Mac Driver]\n"LeftCommandIsCtrl"="Y"\n'
            '\n[Software\\\\Wine\\\\Credential Manager\\\\Generic: eos-sdk:test]\n'
            '"Password"="SECRET"\n'
            '\n[Software\\\\Epic Games\\\\Account]\n"Token"="SECRET"\n')
        (self.prefix / 'system.reg').write_text(
            'WINE REGISTRY Version 2\n\n[Software\\\\Fonts]\n'
            '"Private Font"="Z:\\\\Users\\\\elyager\\\\Library\\\\Fonts\\\\private.ttf"\n'
            '"Builtin Font"="C:\\\\windows\\\\Fonts\\\\arial.ttf"\n'
            '\n[System\\\\Computer]\n"Hostname"="ERIKS-MACBOOK-A"\n')
        (self.prefix / 'drive_c/windows/temp').mkdir(parents=True)
        for folder, name in (('drive_c/users/Sikarugir/Documents', 'private.uefnproject'),
                             ('drive_c/users/Sikarugir/AppData/Local/Epic Games', 'token'),
                             ('../Logs', 'account.log')):
            p = self.prefix / folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('SECRET')
        devices = self.prefix / 'dosdevices'
        devices.mkdir()
        (devices / 'c:').symlink_to('../drive_c')
        (devices / 'z:').symlink_to('/')
        (devices / 'd:').symlink_to('/Volumes/NO NAME')
        (self.app / m.GAME / 'Engine/Saved').mkdir(parents=True)
        resources = self.app / 'Contents/Resources'
        resources.mkdir()
        macos = self.app / 'Contents/MacOS'
        macos.mkdir()
        (macos / 'launcher').write_bytes(b'fixture')
        (self.app / 'Contents/Info.plist').write_bytes(plistlib.dumps({
            'D3DMETAL': 1, 'DXVK': 0, 'DXMT': 0, 'D9VK': 0,
            'Program Flags': '-d3d12 -ExecCmds="Valkyrie.SyncModule.EnableURCScratchTransport 1"',
        }))

    def test_private_state_is_removed_without_losing_runtime_settings(self):
        m.sanitize(self.app)
        m.verify(self.app, {'files': {}})
        text = (self.prefix / 'user.reg').read_text()
        self.assertIn('LeftCommandIsCtrl', text)
        self.assertNotIn('SECRET', text)
        self.assertNotIn('Credential Manager', text)
        self.assertNotIn('Epic Games', text)
        self.assertIn('Builtin Font', (self.prefix / 'system.reg').read_text())
        self.assertNotIn('Private Font', (self.prefix / 'system.reg').read_text())
        self.assertFalse((self.app / m.GAME / 'Engine/Saved').exists())
        self.assertFalse((self.prefix / 'dosdevices/d:').is_symlink())

    def test_verification_rejects_external_dependency(self):
        m.sanitize(self.app)
        (self.app / 'Contents/Resources/private-home').symlink_to('/Users')
        with self.assertRaisesRegex(RuntimeError, 'External dependency'):
            m.verify(self.app, {'files': {}})

    def test_verification_rejects_changed_game_binary(self):
        m.sanitize(self.app)
        binary = self.app / m.GAME / 'editor.exe'
        binary.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError, 'Prepared binary differs'):
            m.verify(self.app, {'files': {str(binary.relative_to(self.app)): '0' * 64}})


if __name__ == '__main__':
    unittest.main()
