"""Private, fixed-lifetime provider sessions shared by the guided Windows launchers."""

from contextlib import contextmanager
import hashlib
import json
import os
import re
import stat
import time

from pyicloud_ipd import PyiCloudService

from probe import PIN, save_new
from prototype import Blocked


LIFETIME = 7 * 24 * 60 * 60
MARKER = 'authenticated.json'
FILES = (MARKER, 'session.json', 'cookies.lwp')


class CachedService(PyiCloudService):
    """Use fixed filenames inside a directory dedicated to one account."""

    @property
    def session_path(self):
        return os.path.join(self._cookie_directory, 'session.json')

    @property
    def cookiejar_path(self):
        return os.path.join(self._cookie_directory, 'cookies.lwp')


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def check(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise Blocked('Unsafe entry in the shared session cache.')


def inspect_entry(path):
    check(path, directory=True)
    names = set()
    for child in path.iterdir():
        if child.name not in FILES:
            raise Blocked('Unexpected file in the shared session cache.')
        check(child)
        names.add(child.name)
    return names


def discard(path):
    names = inspect_entry(path)
    for name in FILES:
        if name in names:
            (path / name).unlink()
    path.rmdir()


def valid_marker(path, now):
    if inspect_entry(path) != set(FILES):
        return None
    try:
        data = json.loads((path / MARKER).read_text(encoding='utf-8'))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    started = data.get('authenticated_at')
    if (data.get('provider') != PIN or data.get('key') != path.name
            or not re.fullmatch('[0-9a-f]{64}', str(data.get('identity')))
            or type(started) is not int or not 0 <= now - started < LIFETIME):
        return None
    return data


class Session:
    def __init__(self, path, previous):
        self.path = path
        self.previous = previous
        self.authenticated = False

    def accept(self, account_id, *, fresh):
        identity = digest(account_id)
        now = int(time.time())
        if self.previous is not None and self.previous['identity'] != identity:
            raise Blocked('Authenticated account changed. Sign in again with the intended account.')
        if not fresh and self.previous is not None:
            started = self.previous['authenticated_at']
            if not 0 <= now - started < LIFETIME:
                raise Blocked('The saved session expired during validation. Sign in again.')
        else:
            started = now
        save_new(self.path / MARKER, dict(provider=PIN, key=self.path.name,
                                          identity=identity, authenticated_at=started))
        self.authenticated = True
        return started + LIFETIME


@contextmanager
def session_cache(smoke, account):
    # Serialize provider writes and expiry sweeps. OS locks release on process exit.
    for parent in (*reversed(smoke.parents), smoke):
        check(parent, directory=True)
    # Preserve existing sessions and one cross-launcher lock.
    root = smoke / 'cleanup-sessions'
    try:
        root.mkdir(mode=0o700)
    except FileExistsError:
        pass
    check(root, directory=True)
    lock = root / '.lock'
    try:
        lock.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass
    check(lock)
    with lock.open('r+b') as handle:
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Blocked('Cannot lock the session cache. Close other cloud runs first.') from None
        path = root / digest(account)
        previous = None
        now = int(time.time())
        for entry in list(root.iterdir()):
            if not re.fullmatch('[0-9a-f]{64}', entry.name):
                continue
            data = valid_marker(entry, now)
            if data is None:
                discard(entry)
            elif entry == path:
                previous = data
        if previous is None:
            path.mkdir(mode=0o700)
        else:
            # Interrupted sign-ins must never leave partial credentials eligible for reuse.
            (path / MARKER).unlink()
        session = Session(path, previous)
        try:
            if previous:
                print('Checking the saved session with Apple.')
            yield session
        finally:
            if not session.authenticated:
                discard(path)
