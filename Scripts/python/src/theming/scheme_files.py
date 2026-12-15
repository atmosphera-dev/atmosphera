#!/usr/bin/env python3
"""Install or delete a downloaded color scheme from a literal JSON request."""

from contextlib import contextmanager
import ctypes
import fcntl
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler

from lib.scheme import normalize_scheme


STAGE_PREFIX = '.atmosphera-scheme-stage-'
LOCK_NAME = '.atmosphera-scheme-files.lock'
RENAME_NOREPLACE = 1
RENAME_EXCHANGE = 2
REQUIRED_ROLES = ('mPrimary', 'mOnPrimary', 'mSecondary', 'mOnSecondary', 'mTertiary',
                  'mOnTertiary', 'mStandout', 'mOnStandout', 'mError', 'mOnError', 'mSurface',
                  'mOnSurface', 'mSurfaceVariant', 'mOnSurfaceVariant', 'mOutline', 'mHover')


def valid_component(name):
    return (isinstance(name, str) and name not in ('', '.', '..')
            and not any(character in name for character in ('/', '\\', '\0')))


def admit_name(name):
    if not valid_component(name) or name == LOCK_NAME or name.startswith(STAGE_PREFIX):
        raise ValueError('invalid scheme name')


def admit_url(url):
    if not isinstance(url, str):
        raise ValueError('expected a file URL')
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.hostname != 'raw.githubusercontent.com'
            or parts.port not in (None, 443) or parts.username is not None
            or parts.password is not None or parts.fragment):
        raise ValueError('expected a GitHub raw HTTPS URL')


class RawRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        admit_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_bytes(url):
    admit_url(url)
    with build_opener(RawRedirect()).open(url, timeout=15) as response:
        return response.read()


def members(request, primary):
    files = {}
    for row in request:
        path = row['path']
        if not isinstance(path, str) or not all(map(valid_component, path.split('/'))) or path in files:
            raise ValueError('invalid or duplicate downloaded file path')
        admit_url(row['url'])
        files[path] = row['url']
    if primary not in files:
        raise ValueError('download did not contain the named scheme JSON')
    return files


def validate_json(payload, palette):
    data = json.loads(payload.decode('utf-8'))
    json.dumps(data, allow_nan=False)
    if palette:
        if not isinstance(data, dict) or any(
                data.get(key) is not None and (not isinstance(data[key], dict) or not data[key])
                for key in ('dark', 'light')):
            raise ValueError('expected a color scheme object')
        normalized = normalize_scheme(data)
        for mode in ('dark', 'light'):
            variant = normalized[mode]
            colors = [variant.get(key) for key in REQUIRED_ROLES]
            colors.extend(variant[key] for key in ('mShadow', 'mOnHover') if key in variant)
            if any(not isinstance(color, str) or not re.fullmatch(
                    r'#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?', color) for color in colors):
                raise ValueError('missing or invalid shell color')


@contextmanager
def locked_root(root):
    if not root.is_absolute():
        raise ValueError('download directory must be absolute')
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve(strict=True)
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        lock = os.open(LOCK_NAME, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                       0o600, dir_fd=directory)
        with os.fdopen(lock, 'rb') as handle:
            if not stat.S_ISREG(os.fstat(lock).st_mode):
                raise ValueError('scheme lock is not a regular file')
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield root, directory
    finally:
        os.close(directory)


def entry_mode(directory, name):
    try:
        return os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
    except FileNotFoundError:
        return None


def rename_directory(directory, source, destination, flags):
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(directory, os.fsencode(source), directory, os.fsencode(destination), flags):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), destination)


def install(root, name, files, *, fetch=fetch_bytes):
    admit_name(name)
    primary = name + '.json'
    entries = members(files, primary)
    with locked_root(root) as (directory, fd):
        mode = entry_mode(fd, name)
        if mode is not None and not stat.S_ISDIR(mode):
            raise ValueError('existing scheme is not a real directory')
        with TemporaryDirectory(dir=directory, prefix=STAGE_PREFIX, ignore_cleanup_errors=True) as stage:
            stage = Path(stage)
            ready = stage / 'ready'
            for name_in_scheme, url in entries.items():
                payload = fetch(url)
                if name_in_scheme.endswith('.json'):
                    validate_json(payload, name_in_scheme == primary)
                destination = ready / name_in_scheme
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open('xb') as file:
                    file.write(payload)
                    file.flush()
                    os.fsync(file.fileno())
            # Exchange has no window in which a re-download leaves the live name vacant.
            rename_directory(fd, f'{stage.name}/ready', name,
                             RENAME_NOREPLACE if mode is None else RENAME_EXCHANGE)


def delete(root, name):
    admit_name(name)
    with locked_root(root) as (directory, fd):
        mode = entry_mode(fd, name)
        if mode is None:
            return
        if stat.S_ISLNK(mode):
            os.unlink(name, dir_fd=fd)
        elif stat.S_ISDIR(mode):
            with TemporaryDirectory(dir=directory, prefix=STAGE_PREFIX, ignore_cleanup_errors=True) as stage:
                os.rename(name, Path(stage).name + '/retired', src_dir_fd=fd, dst_dir_fd=fd)
        else:
            raise ValueError('scheme entry is neither a directory nor a symbolic link')


def main():
    try:
        request = json.load(sys.stdin)
        root, name = Path(request['root']), request['name']
        if sys.argv[1:] == ['install']:
            install(root, name, request['files'])
        elif sys.argv[1:] == ['delete']:
            delete(root, name)
        else:
            raise ValueError('expected install or delete')
    except (KeyError, TypeError, ValueError, HTTPException, OSError, RuntimeError) as error:
        print(f'Cannot update scheme files: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
