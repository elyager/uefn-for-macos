"""Small shared checks for the two prepared UEFN installations."""
import contextlib
import fcntl
import hashlib
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(os.environ.get('UEFN_PROJECT_ROOT', Path(__file__).resolve().parents[2])).resolve()
EDITOR_NAME = 'UnrealEditorFortnite-Win64-Shipping.exe'
UPDATE_PENDING = '.uefn-update-pending'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(path):
    checksum = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def wine_starts_editor(command, loader):
    if not command.startswith(loader + ' '):
        return False
    argument = command[len(loader):].lstrip()
    if argument.startswith(('"', "'")):
        end = argument.find(argument[0], 1)
        if end < 0 or (end + 1 < len(argument) and not argument[end + 1].isspace()):
            return False
        executable = argument[1:end]
    else:
        end = re.search(r'\.(?:exe|com|bat|cmd)(?=\s|$)', argument, re.IGNORECASE)
        if end is None:
            return False
        executable = argument[:end.end()]
    return Path(executable.replace('\\', '/')).name == EDITOR_NAME


def require_editor_idle():
    result = subprocess.run(['/bin/ps', '-ww', '-axo', 'pid=,comm='],
                            capture_output=True, text=True, check=True)
    loaders = {}
    for line in result.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) != 2:
            continue
        name = Path(fields[1].replace('\\', '/')).name
        if name == EDITOR_NAME:
            raise RuntimeError('UEFN editor is running (PID ' + fields[0] + '); close it first')
        if name in ('wine', 'wine64'):
            loaders[fields[0]] = fields[1]
    if loaders:
        # Wine initially reports its loader name, then replaces it with the guest executable.
        result = subprocess.run(['/bin/ps', '-ww', '-axo', 'pid=,args='],
                                capture_output=True, text=True, check=True)
        for line in result.stdout.splitlines():
            fields = line.strip().split(None, 1)
            if len(fields) == 2 and fields[0] in loaders and wine_starts_editor(fields[1], loaders[fields[0]]):
                raise RuntimeError('UEFN editor is starting (PID ' + fields[0] + '); close it first')


@contextlib.contextmanager
def exclusive_operation(root=ROOT):
    lock = root / '.runtime/.uefn-operation.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another UEFN operation is running') from None
        try:
            require_editor_idle()
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
