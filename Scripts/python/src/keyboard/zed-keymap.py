#!/usr/bin/env python3
"""Add the shipped Zed shortcuts to the user's keymap.json, or take them out again.

Only blocks and comments that are exactly as shipped are ever replaced or removed; everything else
in the file is the user's and stays byte for byte. The shipped blocks go first: for the same key and
context Zed uses the later binding, so the user's own wins.
"""
import argparse
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass, field
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
import tempfile
import time

# A line comment includes its line break, so text after it can be cut without ending up inside it.
TOKEN = re.compile(r'(?P<space>[ \t\r\n]+)|(?P<comment>//[^\n]*(?:\n|\Z)|/\*.*?\*/)|(?P<string>"(?:\\.|[^"\\])*")'
                   r'|(?P<mark>[\[\]{},:])|(?P<word>[^ \t\r\n\[\]{},:"/]+)', re.DOTALL)

ATTEMPTS = 5  # Each starts over from what was saved in the meantime.
WRITER_CHECKS, WRITER_PAUSE = 100, 0.02
RENAME_NOREPLACE, RENAME_EXCHANGE = 1, 2  # renameat2(2)
UNSAFE = 'a save during the edit could get lost here'
NO_EXCHANGE = f"{UNSAFE}, the file system can't exchange two files"


@dataclass
class Token:
    kind: str
    text: str
    start: int
    end: int
    gap: int  # Where the white space before it starts.


@dataclass
class Block:
    """One entry of the keymap list, with the comments before it and the comma after it."""
    comments: list
    tokens: list = field(default_factory=list)
    comma: Token = None


@dataclass
class Keymap:
    opening: Token
    blocks: list
    closing: Token


@dataclass
class Shipped:
    text: str
    blocks: set
    comments: set


@dataclass
class Snapshot:
    """The file behind the keymap's path; data is None if there is none."""
    target: Path
    data: bytes
    mode: int


@dataclass
class Version:
    """One file as it is under its name; a link has its target as data, what can't be read has None."""
    inode: tuple
    data: object
    mode: int


@dataclass
class Staged:
    """A new file of ours, and whether it was ever under a name that others open."""
    path: Path
    ours: Version
    exchanged: bool = False


def tokenize(text):
    found, position, gap = [], 0, 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None:
            raise ValueError(f'unexpected text at line {text.count(chr(10), 0, position) + 1}')
        position = match.end()
        if match.lastgroup != 'space':
            found.append(Token(match.lastgroup, match.group(), match.start(), position, gap))
            gap = position
    return found


def without_trailing_commas(tokens):
    """The token texts, without the comma that Zed allows before a closing bracket."""
    kept = []
    for token in tokens:
        if token.text in (']', '}'):
            last = next((i for i in range(len(kept) - 1, -1, -1) if kept[i].kind != 'comment'), None)
            if last and kept[last].text == ',' and kept[last - 1].text not in ('[', '{', ',', ':'):
                del kept[last]
        kept.append(token)
    return [token.text.strip() if token.kind == 'comment' else token.text for token in kept]


def signature(block):
    """The same for two blocks that differ only in white space and trailing commas."""
    return tuple(without_trailing_commas(block.tokens))


def refuse_constant(name):
    raise ValueError(f'{name} is not JSON')


def check_grammar(tokens):
    code = [token for token in tokens if token.kind != 'comment']
    try:
        value = json.loads(' '.join(without_trailing_commas(code)), strict=False, parse_constant=refuse_constant)
    except (ValueError, RecursionError) as error:
        raise ValueError('it is not valid JSON with comments') from error
    if not isinstance(value, list) or not all(isinstance(block, dict) for block in value):
        raise ValueError('it is not a list of shortcut blocks')


def read_keymap(text):
    tokens = tokenize(text)
    check_grammar(tokens)
    opening = closing = None
    depth, blocks, comments = 0, [], []
    for token in tokens:
        opens, closes = token.text in ('[', '{'), token.text in (']', '}')
        if depth == 0:
            if opens:
                opening = token
        elif depth == 1:
            if token.kind == 'comment':
                comments.append(token)
            elif opens:
                blocks.append(Block(comments, [token]))
                comments = []
            elif closes:
                closing = token
            else:
                blocks[-1].comma = token
        else:
            blocks[-1].tokens.append(token)
        depth += opens - closes
    return Keymap(opening, blocks, closing)


def read_shipped(directory):
    """The current keymap, and what identifies blocks of it and of the versions shipped before."""
    text = (directory / 'keymap.json').read_text(encoding='utf-8')
    versions = [text, *(path.read_text(encoding='utf-8') for path in sorted(directory.glob('previous/*.json')))]
    blocks = [block for version in versions for block in read_keymap(version).blocks]
    return Shipped(text, {signature(block) for block in blocks},
                   {comment.text.strip() for block in blocks for comment in block.comments})


def without_shipped(text, shipped):
    keymap = read_keymap(text)
    cuts, kept = [], []
    for block in keymap.blocks:
        if signature(block) not in shipped.blocks:
            kept.append(block)
            continue
        cuts += [(comment.gap, comment.end) for comment in block.comments if comment.text.strip() in shipped.comments]
        cuts.append((block.tokens[0].gap, block.tokens[-1].end))
        if block.comma:
            cuts.append((block.comma.gap, block.comma.end))
    if kept and kept[-1] is not keymap.blocks[-1] and keymap.blocks[-1].comma is None:
        cuts.append((kept[-1].comma.start, kept[-1].comma.end))  # It is the last one now.
    for start, end in sorted(cuts, reverse=True):
        text = text[:start] + text[end:]
    return text


def with_shipped(text, shipped):
    if not text.strip():
        return shipped.text
    text = without_shipped(text, shipped)
    source, keymap = read_keymap(shipped.text), read_keymap(text)
    added = shipped.text[source.opening.end:source.blocks[-1].tokens[-1].end]
    if keymap.blocks:
        added += ','
    elif '\n' not in text[keymap.opening.end:keymap.closing.start]:
        added += '\n'
    if '\r\n' in text:
        added = added.replace('\n', '\r\n')
    return text[:keymap.opening.end] + added + text[keymap.opening.end:]


def has_own_content(text, shipped):
    """Whether anything but the shipped shortcuts is in the file."""
    return bool(text.strip()) and len(tokenize(without_shipped(text, shipped))) > 2


def version(path):
    info, data = os.lstat(path), None
    if stat.S_ISLNK(info.st_mode):
        data = os.readlink(path)
    elif stat.S_ISREG(info.st_mode) and os.access(path, os.R_OK):
        data = path.read_bytes()
    return Version((info.st_dev, info.st_ino), data, info.st_mode)


def has_writer(path):
    """Whether somebody has the file open for writing: only then a read lease is refused with EAGAIN.

    Any other error means that it can't be known here.
    """
    with path.open('rb') as file:
        try:
            fcntl.fcntl(file, fcntl.F_SETLEASE, fcntl.F_RDLCK)
        except BlockingIOError:
            return True
        fcntl.fcntl(file, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        return False


def without_writers(path):
    """Wait until nobody has the file open for writing; False if somebody might.

    For a file that was taken from its name: a program that opened it before can still save into it,
    and a new one can't get at it.
    """
    if version(path).data is None or path.is_symlink():
        return True
    for _ in range(WRITER_CHECKS):
        try:
            if not has_writer(path):
                return True
        except OSError:
            return False
        time.sleep(WRITER_PAUSE)
    return False


def rename(source, destination, flags):
    """renameat2, or False where the system or the file system can't do it."""
    try:
        call = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        return False
    call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    call.restype = ctypes.c_int
    at_fdcwd = -100
    if call(at_fdcwd, os.fsencode(source), at_fdcwd, os.fsencode(destination), flags) == 0:
        return True
    code = ctypes.get_errno()
    if code in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
        return False
    raise OSError(code, os.strerror(code), os.fspath(source))


def create(staged, path):
    """Move a staged file to a free name. False if there is a file, which stays."""
    try:
        if not rename(staged, path, RENAME_NOREPLACE):
            os.link(staged, path)
            staged.unlink()
    except FileExistsError:
        return False
    return True


def check_saves_are_safe(target):
    """Refuse an edit where a save at the same moment could be lost. This changes nothing."""
    try:
        has_writer(target)
    except OSError as error:
        raise ValueError(f'{UNSAFE}, open files can\'t be checked ({error.strerror})') from error
    with tempfile.TemporaryDirectory(prefix=f'{target.name}.atmosphera-', dir=target.parent) as directory:
        files = Path(directory, 'a'), Path(directory, 'b')
        for file in files:
            file.touch()
        if not rename(*files, RENAME_EXCHANGE):
            raise ValueError(NO_EXCHANGE)


@contextmanager
def staged_file(path, data, mode):
    """A complete new file beside path. Afterwards it is removed only if it is still this file:
    anything exchanged into its place is the user's and stays."""
    descriptor, name = tempfile.mkstemp(prefix=f'{path.name}.atmosphera-', dir=path.parent)
    staged = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as file:
            file.write(data)
            file.flush()
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
    except BaseException:
        staged.unlink()
        raise
    held = Staged(staged, version(staged))
    try:
        yield held
    finally:
        if os.path.lexists(staged) and (not held.exchanged or without_writers(staged)) and version(staged) == held.ours:
            staged.unlink()


@contextmanager
def one_at_a_time(directory):
    """Let a second run wait. What the user saves doesn't depend on it, so go on where it isn't possible."""
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        except OSError:
            pass
        yield
    finally:
        os.close(descriptor)


def look(path):
    target = Path(os.path.realpath(path))  # A linked keymap stays a link.
    try:
        return Snapshot(target, target.read_bytes(), stat.S_IMODE(target.stat().st_mode))
    except FileNotFoundError:
        return Snapshot(target, None, 0o644)


def put_back(held, target):
    """Give the name its newest file again, after ours displaced one that wasn't seen before.

    If the exchange returns what was put there last, nothing newer came in between. Otherwise that is
    the newest one, and goes back in turn.
    """
    expected = held.ours
    while True:
        returned = version(held.path)
        try:
            rename(held.path, target, RENAME_EXCHANGE)
        except FileNotFoundError:
            if create(held.path, target):
                return
            continue
        without_writers(held.path)
        if version(held.path) == expected:
            return
        expected = returned


def exchange_seen(path, seen, staged):
    """Put the staged file in the keymap's place, or return False if that is another one by now.

    The exchange leaves no moment in which a save could get lost: whatever it displaced is looked at
    afterwards, and goes back unless it is what was seen.
    """
    try:
        if not rename(staged.path, seen.target, RENAME_EXCHANGE):
            raise ValueError(NO_EXCHANGE)
    except FileNotFoundError:
        return False  # Deleted just now.
    staged.exchanged = True
    settled, displaced = without_writers(staged.path), version(staged.path)
    if (settled and (displaced.data, stat.S_IMODE(displaced.mode)) == (seen.data, seen.mode)
            and look(path).target == seen.target):
        staged.path.unlink()
        return True
    put_back(staged, seen.target)
    return False


def replace_seen(path, seen, data, kept):
    """Replace the keymap that was seen, or return False if it is another one by now.

    An older save that a newer one had replaced during the exchange stays beside the keymap and is
    added to kept.
    """
    staged = None
    try:
        with staged_file(seen.target, data, seen.mode) as staged:
            if look(path) != seen:
                return False
            if seen.data is None:
                return create(staged.path, seen.target)
            return exchange_seen(path, seen, staged)
    finally:
        if staged and os.path.lexists(staged.path):
            kept.append(staged.path)


def back_up(backup, seen):
    """Keep the first copy: one that is there, from any run, is never replaced or removed."""
    with staged_file(backup, seen.data, seen.mode) as copy:
        create(copy.path, backup)


def edited(action, text, shipped):
    if action == 'apply':
        return with_shipped(text, shipped)
    return without_shipped(text, shipped) if text.strip() else text


def attempt(action, path, shipped, kept):
    """What was done, or None if the keymap was changed in the meantime."""
    seen = look(path)
    if seen.data is None:
        if action == 'remove':
            return 'there is none'
        return 'created with the shipped shortcuts' if replace_seen(path, seen, shipped.text.encode(), kept) else None
    before = seen.data.decode('utf-8')
    after = edited(action, before, shipped)
    if after == before:
        return 'nothing to change'
    check_saves_are_safe(seen.target)
    backup = path.with_name(path.name + '.pre-atmosphera')
    if not os.path.lexists(backup) and has_own_content(before, shipped):
        back_up(backup, seen)
    if not replace_seen(path, seen, after.encode(), kept):
        return None
    return 'shipped shortcuts added' if action == 'apply' else 'shipped shortcuts removed'


def kept_note(kept):
    return ''.join(f'; an older save is in {file}' for file in kept)


def update(action, path, shipped):
    """Apply or remove the shipped shortcuts and say what was done."""
    if action == 'remove' and not path.parent.is_dir():
        return 'there is none'
    kept = []
    try:
        with one_at_a_time(path.parent):
            results = (attempt(action, path, shipped, kept) for _ in range(ATTEMPTS))
            result = next((result for result in results if result), None)
        if result is None:
            raise ValueError('it kept changing while it was edited')
    except (OSError, ValueError) as error:
        raise ValueError(f'{error}{kept_note(kept)}') from error
    return result + kept_note(kept)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('apply', 'remove'))
    parser.add_argument('keymap', type=Path, help="The user's keymap.json")
    parser.add_argument('shipped', type=Path, help='Folder with the shipped keymap.json')
    args = parser.parse_args()
    # Sent when a program opens the keymap during the moment we have a lease on it. It just waits that long.
    signal.signal(signal.SIGIO, signal.SIG_IGN)
    try:
        print(update(args.action, args.keymap, read_shipped(args.shipped)))
    except (OSError, ValueError) as error:
        print(f'{args.keymap}: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
