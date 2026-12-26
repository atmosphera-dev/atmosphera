#!/usr/bin/env python3
"""Add the shipped Zed shortcuts to the user's keymap.json, or take them out again.

Only blocks and comments that are exactly as shipped are ever replaced or removed; everything else
in the file is the user's and stays byte for byte. The shipped blocks go first: for the same key and
context Zed uses the later binding, so the user's own wins.
"""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

# A line comment includes its line break, so text after it can be cut without ending up inside it.
TOKEN = re.compile(r'(?P<space>[ \t\r\n]+)|(?P<comment>//[^\n]*(?:\n|\Z)|/\*.*?\*/)|(?P<string>"(?:\\.|[^"\\])*")'
                   r'|(?P<mark>[\[\]{},:])|(?P<word>[^ \t\r\n\[\]{},:"/]+)', re.DOTALL)

ATTEMPTS = 5  # Each starts over from what was saved in the meantime.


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


@contextmanager
def staged_file(path, data, mode):
    """A complete new file beside path, gone again unless it was moved there."""
    descriptor, name = tempfile.mkstemp(prefix=f'.{path.name}-', dir=path.parent)
    staged = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as file:
            file.write(data)
            file.flush()
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
        yield staged
    finally:
        staged.unlink(missing_ok=True)


def look(path):
    target = Path(os.path.realpath(path))  # A linked keymap stays a link.
    try:
        return Snapshot(target, target.read_bytes(), stat.S_IMODE(target.stat().st_mode))
    except FileNotFoundError:
        return Snapshot(target, None, 0o644)


def replace_seen(path, seen, data, backup=None):
    """Replace the keymap that was seen, or return False if it is another one by now.

    Only a save between the last look and the rename right after it can still be lost.
    """
    with staged_file(seen.target, data, seen.mode) as staged:
        if backup:
            with staged_file(backup, seen.data, seen.mode) as copy:
                os.replace(copy, backup)
        if look(path) == seen:
            os.replace(staged, seen.target)
            return True
        if backup:
            backup.unlink()  # The next try copies the newer file.
    return False


def edited(action, text, shipped):
    if action == 'apply':
        return with_shipped(text, shipped)
    return without_shipped(text, shipped) if text.strip() else text


def update(action, path, shipped):
    """Apply or remove the shipped shortcuts and say what was done."""
    backup = path.with_name(path.name + '.pre-atmosphera')
    for _ in range(ATTEMPTS):
        seen = look(path)
        if seen.data is None:
            if action == 'remove':
                return 'there is none'
            if replace_seen(path, seen, shipped.text.encode()):
                return 'created with the shipped shortcuts'
            continue
        before = seen.data.decode('utf-8')
        after = edited(action, before, shipped)
        if after == before:
            return 'nothing to change'
        first = not os.path.lexists(backup) and has_own_content(before, shipped)
        if replace_seen(path, seen, after.encode(), backup if first else None):
            return 'shipped shortcuts added' if action == 'apply' else 'shipped shortcuts removed'
    raise ValueError('it kept changing while it was edited')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('apply', 'remove'))
    parser.add_argument('keymap', type=Path, help="The user's keymap.json")
    parser.add_argument('shipped', type=Path, help='Folder with the shipped keymap.json')
    args = parser.parse_args()
    try:
        print(update(args.action, args.keymap, read_shipped(args.shipped)))
    except (OSError, ValueError) as error:
        print(f'{args.keymap}: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
