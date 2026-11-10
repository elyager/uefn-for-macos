"""Read Epic's installed Windows content and find its CrossOver updater shortcut."""
import json
from pathlib import Path, PureWindowsPath
import plistlib

MANIFESTS = Path('drive_c/ProgramData/Epic/EpicGamesLauncher/Data/Manifests')
APP_NAMES = ('Fortnite', 'Fortnite_Studio')


def bottles():
    root = Path.home() / 'Library/Application Support/CrossOver/Bottles'
    return sorted(path for path in root.glob('*') if (path / 'drive_c').is_dir())


def bottle_path(value):
    path = Path(value).expanduser()
    if not path.is_absolute() and len(path.parts) == 1 and not (path / 'drive_c').is_dir():
        path = Path.home() / 'Library/Application Support/CrossOver/Bottles' / path
    path = path.resolve()
    if not (path / 'drive_c').is_dir():
        raise RuntimeError(f'No CrossOver bottle at {path}; pass a bottle name or its full path')
    return path


def windows_path(bottle, location):
    path = PureWindowsPath(location)
    if not path.is_absolute() or '..' in path.parts or len(path.parts) < 2:
        return None
    if path.drive.lower() == 'c:':
        drive = bottle / 'drive_c'
    elif len(path.drive) == 2 and path.drive[0].isascii() and path.drive[0].isalpha():
        drive = bottle / 'dosdevices' / path.drive.lower()
        if not drive.is_dir():
            return None
    else:
        return None
    return drive.joinpath(*path.parts[1:]).resolve()


def editor_installs(bottle, editor):
    """Yield (folder, build) for complete Fortnite and UEFN pairs."""
    games = {name: set() for name in APP_NAMES}
    blocked = set()
    for manifest in (bottle / MANIFESTS).glob('*.item'):
        try:
            item = json.loads(manifest.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if not isinstance(item, dict) or item.get('AppName') not in APP_NAMES:
            continue
        location, build = item.get('InstallLocation'), item.get('AppVersionString')
        if not isinstance(location, str):
            continue
        folder = windows_path(bottle, location)
        if folder is None:
            continue
        if item.get('bIsIncompleteInstall') or item.get('bNeedsValidation'):
            blocked.add(folder)
        elif isinstance(build, str) and build:
            games[item['AppName']].add((folder, build))
    shared = games['Fortnite'] & games['Fortnite_Studio']
    return sorted((folder, build) for folder, build in shared
                  if folder not in blocked and (folder / editor).is_file())


def updater_shortcut(bottle):
    root = Path.home() / 'Applications/CrossOver'
    for shortcut in sorted(root.rglob('*.app')):
        try:
            with (shortcut / 'Contents/Info.plist').open('rb') as stream:
                info = plistlib.load(stream)
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
        if info.get('CXOriginalMenuName') != 'Epic Games Launcher':
            continue
        command = info.get('CrossOverHelperCommand')
        if isinstance(command, str):
            target = Path(command.removeprefix('"').removesuffix('"'))
            if target.is_file() and target.resolve().is_relative_to(bottle.resolve()):
                return shortcut
    raise RuntimeError(f'No Epic Games Launcher shortcut found for {bottle.name}; '
                       'open Epic Games Launcher from that bottle in CrossOver')
