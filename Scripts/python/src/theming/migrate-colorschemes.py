#!/usr/bin/env python3
"""Fill missing terminal colors in downloaded schemes.

Exit 0 once the known schemes are complete, updated, or permanently skipped.
Exit 1 on transient discovery, fetch, or publication failures so settings can retry.
"""

from copy import deepcopy
import errno
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
import urllib.parse
import urllib.request


RAW_BASE_URL = 'https://raw.githubusercontent.com/noctalia-dev/noctalia-colorschemes/main/'
REGISTRY_URL = RAW_BASE_URL + 'registry.json'
ANSI_COLORS = ('black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white')
DIRECT_COLORS = ('foreground', 'background', 'cursor', 'cursorText', 'selectionFg', 'selectionBg')
TERMINAL_GROUPS = {None: DIRECT_COLORS, 'normal': ANSI_COLORS, 'bright': ANSI_COLORS}


def terminal_missing(data):
    """Find missing supported leaves without treating authored values as holes."""
    missing = []
    for mode in ('dark', 'light'):
        variant = data.get(mode)
        if not isinstance(variant, dict):
            continue
        terminal = variant.get('terminal', {})
        if not isinstance(terminal, dict):
            continue
        for group, keys in TERMINAL_GROUPS.items():
            leaves = terminal if group is None else terminal.get(group, {})
            if isinstance(leaves, dict):
                missing.extend((mode, group, key) for key in keys if key not in leaves)
    return tuple(missing)


def terminal_color(data, mode, group, key):
    variant = data.get(mode)
    terminal = variant.get('terminal') if isinstance(variant, dict) else None
    if not isinstance(terminal, dict):
        return None
    leaves = terminal if group is None else terminal.get(group)
    value = leaves.get(key) if isinstance(leaves, dict) else None
    return value if isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?', value) else None


def merge_terminal(local, remote):
    """Copy only missing colors into variants that already exist locally."""
    result = deepcopy(local)
    for mode, group, key in terminal_missing(local):
        value = terminal_color(remote, mode, group, key)
        if value is None:
            continue
        terminal = result[mode].setdefault('terminal', {})
        leaves = terminal if group is None else terminal.setdefault(group, {})
        leaves[key] = value
    return result


def unique_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON member: {key}')
        result[key] = value
    return result


def json_object(raw):
    value = json.loads(raw, object_pairs_hook=unique_members)
    if not isinstance(value, dict):
        raise ValueError('expected a JSON object')
    # Reject non-JSON numbers without dropping authored keys or values on write.
    json.dumps(value, allow_nan=False)
    return value


def check_registry_origin(url):
    parts = urllib.parse.urlsplit(url)
    if (parts.scheme != 'https' or parts.hostname != 'raw.githubusercontent.com'
            or parts.port not in (None, 443) or parts.username is not None
            or parts.password is not None or parts.fragment):
        raise ValueError('expected the registry HTTPS origin')


class BrokenReply(Exception):
    """The server's answer isn't the document asked for; the next one can be."""


def reply_object(raw):
    try:
        return json_object(raw)
    except ValueError as error:
        raise BrokenReply(f'broken reply: {error}') from error


class RegistryRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_registry_origin(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_from_registry(url):
    check_registry_origin(url)
    with urllib.request.build_opener(RegistryRedirect()).open(url, timeout=15) as response:
        check_registry_origin(response.geturl())
        return reply_object(response.read())


def fetch_from_fixture(path, url):
    """Use explicit per-URL responses for subprocess tests, with no network fallback."""
    row = json_object(Path(path).read_bytes()).get(url, {})
    if 'status' in row:
        raise HTTPError(url, row['status'], 'fixture', {}, None)
    if 'body' in row:
        return reply_object(row['body'])
    if isinstance(row.get('json'), dict):
        return row['json']
    raise ValueError(f'missing fixture response for {url}')


def fetch_object(fetch_json, url):
    """Return (data, failed_transiently), classifying HTTP before socket I/O."""
    try:
        return fetch_json(url), False
    except (BrokenReply, HTTPException, OSError, ValueError) as error:
        if isinstance(error, HTTPError):
            retry = error.code == 429 or 500 <= error.code < 600
            error.close()
        else:
            retry = isinstance(error, (BrokenReply, HTTPException, OSError))
        print(f'Could not fetch {url}: {error}', file=sys.stderr)
        return None, retry


def registry_paths(registry):
    """Where each scheme is, or None when this isn't a registry."""
    themes = registry.get('themes')
    if not isinstance(themes, list):
        return None
    return {row['name']: row['path'] for row in themes
            if isinstance(row, dict) and isinstance(row.get('name'), str)
            and isinstance(row.get('path'), str)}


def scheme_url(name, relative_path):
    segments = relative_path.split('/')
    if any(part in ('', '.', '..') or '\\' in part for part in segments):
        return None
    return RAW_BASE_URL + '/'.join(urllib.parse.quote(part, safe='')
                                   for part in (*segments, name + '.json'))


def sync_directory(path):
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def pending_schemes(directory):
    try:
        entries = sorted(directory.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return
    for entry in entries:
        path = entry / f'{entry.name}.json'
        try:
            destination = path.resolve(strict=True)
            info = destination.stat()
            if not stat.S_ISREG(info.st_mode):
                continue
            original = destination.read_bytes()
            data = json_object(original)
        except (FileNotFoundError, NotADirectoryError, ValueError, RuntimeError):
            # Missing or malformed documents are intentional skips.
            continue
        except OSError as error:
            if error.errno == errno.ELOOP:
                continue
            raise
        if not any(isinstance(data.get(mode), dict) for mode in ('dark', 'light')):
            continue
        # Even a complete palette can be a prior replacement whose sync failed.
        sync_directory(destination.parent)
        if terminal_missing(data):
            yield path, destination, info, original, data


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def publish(path, destination, info, original, merged):
    content = json.dumps(merged, allow_nan=False, indent=2) + '\n'
    staged = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=destination.parent,
                                prefix='.palette-', delete=False) as file:
            staged = Path(file.name)
            file.write(content)
            file.flush()
            os.fchmod(file.fileno(), stat.S_IMODE(info.st_mode))
            os.fsync(file.fileno())
        if (path.resolve(strict=True) != destination
                or file_identity(destination.stat()) != file_identity(info)
                or destination.read_bytes() != original):
            raise OSError('palette changed during migration')
        os.replace(staged, destination)
        staged = None
        sync_directory(destination.parent)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def migrate(config_dir, fetch_json=fetch_from_registry):
    directory = Path(config_dir) / 'colorschemes'
    try:
        pending = list(pending_schemes(directory))
    except OSError as error:
        print(f'Cannot inspect local schemes: {error}', file=sys.stderr)
        return 1
    if not pending:
        return 0

    registry, retry = fetch_object(fetch_json, REGISTRY_URL)
    if registry is None:
        return int(retry)
    paths = registry_paths(registry)
    if paths is None:
        print('Broken registry: it has no list of themes', file=sys.stderr)
        return 1
    for path, destination, info, original, local in pending:
        name = path.parent.name
        url = scheme_url(name, paths[name]) if name in paths else None
        if not url:
            continue
        remote, transient = fetch_object(fetch_json, url)
        retry = retry or transient
        if remote is None:
            continue
        merged = merge_terminal(local, remote)
        if merged != local:
            try:
                publish(path, destination, info, original, merged)
            except (OSError, RuntimeError) as error:
                print(f'Cannot publish scheme {name}: {error}', file=sys.stderr)
                retry = True
    return int(retry)


def main(argv=None, *, fetch_json=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print('Usage: migrate-colorschemes.py <config_dir>', file=sys.stderr)
        return 2
    if fetch_json is None:
        fixture = os.environ.get('ATMOSPHERA_COLORSCHEME_MIGRATION_FIXTURE')
        if fixture:
            def fetch_json(url):
                return fetch_from_fixture(fixture, url)
        else:
            fetch_json = fetch_from_registry
    return migrate(args[0], fetch_json)


if __name__ == '__main__':
    sys.exit(main())
