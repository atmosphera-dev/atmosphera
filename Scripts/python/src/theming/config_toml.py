"""Source spans over tomllib-validated documents, never a second TOML parser.

Offsets refer to decoded source characters. Untouched slices (including newline
spelling) are copied verbatim; tomllib alone decides meaning and validity.
"""

from copy import deepcopy
from dataclasses import dataclass
from codecs import BOM_UTF8
from collections import deque
import errno
import json
import math
import os
from pathlib import Path
import secrets
import stat
import tomllib


@dataclass(frozen=True)
class Span:
    start: int
    end: int


@dataclass(frozen=True)
class Assignment:
    path: tuple
    value: Span
    statement: Span


@dataclass(frozen=True)
class Container:
    path: tuple
    insertion: int
    inline: bool = False
    populated: bool = False


def string_end(source, start):
    """Skip one already-validated quoted token, including multiline quote runs."""
    quote = source[start]
    multiline = source.startswith(quote * 3, start)
    cursor = start + (3 if multiline else 1)
    while cursor < len(source):
        if quote == '"' and source[cursor] == '\\':
            cursor += 2
        elif source[cursor] == quote:
            end = cursor
            while end < len(source) and source[end] == quote:
                end += 1
            if not multiline:
                return cursor + 1
            if end - cursor >= 3:
                return end
            cursor = end
        else:
            cursor += 1
    raise ValueError('Unterminated TOML string')


def skip_trivia(source, cursor, limit):
    """Skip whitespace/comments only outside a value or quoted key."""
    while cursor < limit:
        if source[cursor] in ' \t\r\n':
            cursor += 1
        elif source[cursor] == '#':
            newline = source.find('\n', cursor, limit)
            cursor = limit if newline < 0 else newline + 1
        else:
            break
    return cursor


def delimiter(source, cursor, stops, limit):
    """Find a delimiter outside strings and balanced array/inline-table values."""
    stack = []
    while cursor < limit:
        char = source[cursor]
        if char in '\"\'':
            cursor = string_end(source, cursor)
            continue
        if not stack and char in stops:
            return cursor
        if char == '#':
            newline = source.find('\n', cursor, limit)
            cursor = limit if newline < 0 else newline
            continue
        if char in '[{':
            stack.append(']' if char == '[' else '}')
        elif char in ']}':
            if not stack or char != stack.pop():
                raise ValueError('Unbalanced TOML value')
        cursor += 1
    if stack:
        raise ValueError('Unterminated TOML value')
    return limit


def decode_key(source):
    """Ask tomllib to decode dotted/quoted key segments using a scalar probe."""
    value = tomllib.loads(source.strip() + ' = 0')
    path = []
    while isinstance(value, dict) and len(value) == 1:
        key, value = next(iter(value.items()))
        path.append(key)
    if value != 0 or not path:
        raise ValueError('Expected a TOML key')
    return tuple(path)


def encode_value(value):
    """Encode only hook-owned strings, string arrays and string-valued maps."""
    if isinstance(value, str):
        # JSON allows literal DEL, whereas TOML basic strings require its escape.
        return json.dumps(value, ensure_ascii=False).replace('\x7f', '\\u007f')
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return '[' + ', '.join(encode_value(item) for item in value) + ']'
    if isinstance(value, dict) and all(isinstance(key, str) and isinstance(item, str)
                                       for key, item in value.items()):
        return '{' + ', '.join(encode_value(key) + ' = ' + encode_value(item)
                               for key, item in value.items()) + '}'
    raise ValueError('Unsupported hook-owned TOML value')


def semantic_equal(left, right):
    """Full typed equality, treating unchanged TOML NaNs as equal."""
    if type(left) is not type(right):
        return False
    if isinstance(left, float) and math.isnan(left) and math.isnan(right):
        return True
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            semantic_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(
            semantic_equal(a, b) for a, b in zip(left, right))
    return left == right


def apply_edits(source, edits):
    """Reject overlapping edits; compose disjoint spans back to front."""
    ordered = sorted(edits, key=lambda edit: (edit[0].start, edit[0].end))
    previous = None
    for span, replacement in ordered:
        if not 0 <= span.start <= span.end <= len(source):
            raise ValueError('Edit outside TOML source')
        if previous is not None and (span.start < previous.end
                                     or span.start == previous.start):
            raise ValueError('Overlapping TOML edits')
        previous = span
    for span, replacement in reversed(ordered):
        source = source[:span.start] + replacement + source[span.end:]
    return source


def expected_set(original, path, value):
    """Compute the intended delta separately from any source editing."""
    expected = deepcopy(original)
    parent = expected
    for key in path[:-1]:
        parent = parent.setdefault(key, {})
        if not isinstance(parent, dict):
            raise ValueError('Target parent is not a TOML table')
    parent[path[-1]] = deepcopy(value)
    return expected


def value_at(data, path, default=None):
    """Read an application path without treating scalar/array parents as tables."""
    for key in path:
        if not isinstance(data, dict):
            raise ValueError('Target parent is not a TOML table')
        if key not in data:
            return default
        data = data[key]
    return data


def validate_candidate(candidate, expected):
    """Require the entire parsed candidate to equal the independently planned delta."""
    if not semantic_equal(tomllib.loads(candidate), expected):
        raise ValueError('TOML edit changed unrelated values')
    return candidate


def string_array_items(source, span):
    """Locate string tokens and their following commas, leaving every comment alone."""
    if source[span.start] != '[' or source[span.end - 1] != ']':
        raise ValueError('Expected a TOML array span')
    items = []
    cursor = skip_trivia(source, span.start + 1, span.end - 1)
    while cursor < span.end - 1:
        if source[cursor] not in '\"\'':
            raise ValueError('Expected a string array member')
        end = string_end(source, cursor)
        following = skip_trivia(source, end, span.end - 1)
        comma = following if following < span.end - 1 and source[following] == ',' else None
        if following < span.end - 1 and comma is None:
            raise ValueError('Expected an array separator')
        items.append((Span(cursor, end), comma))
        cursor = skip_trivia(source, following + 1, span.end - 1) if comma is not None else following
    return items


def append_array_edits(source, span, items, entry, newline):
    """Append before the closing bracket without moving/removing authored comments."""
    edits = []
    close = span.end - 1
    separator = ''
    if items and items[-1][1] is None:
        end = items[-1][0].end
        if end == close:
            separator = ','
        else:
            edits.append((Span(end, end), ','))
    encoded = encode_value(entry)
    if '\n' in source[span.start:span.end]:
        line_start = source.rfind('\n', span.start, close) + 1
        indent = source[line_start:close]
        own_line = not indent.strip(' \t\r')
        text = ('' if own_line else newline) + encoded + ',' + newline
        if own_line:
            text += indent
    else:
        text = (' ' if items else '') + encoded
        if items and items[-1][1] is not None:
            text += ','
    edits.append((Span(close, close), separator + text))
    return edits


def inline_removal_edits(source, members, removed):
    """Remove members and only obsolete separators of one inline-table owner."""
    edits = [(member.statement, '') for member in members if member.path in removed]
    survivors = [member for member in members if member.path not in removed]
    last_survivor = survivors[-1] if survivors else None
    for member in members:
        end = member.statement.end
        if end < len(source) and source[end] == ',':
            if member.path in removed or member is last_survivor:
                edits.append((Span(end, end + 1), ''))
    return edits


class Document:
    def __init__(self, source):
        self.source = source
        self.data = tomllib.loads(source)
        self.newline = '\r\n' if '\r\n' in source else '\n'
        self.assignments = {}
        self.containers = []
        self.headers = []
        self.comments = []
        self.index_document()

    def index_inline(self, path, span):
        """Index direct members recursively, not apparent keys inside strings."""
        source = self.source
        cursor = skip_trivia(source, span.start + 1, span.end - 1)
        populated = cursor < span.end - 1
        self.containers.append(Container(path, span.end - 1, True, populated))
        while cursor < span.end - 1:
            equals = delimiter(source, cursor, '=', span.end - 1)
            key = decode_key(source[cursor:equals])
            start = skip_trivia(source, equals + 1, span.end - 1)
            end = delimiter(source, start, ',', span.end - 1)
            value_end = end
            while value_end > start and source[value_end - 1] in ' \t\r\n':
                value_end -= 1
            member = Assignment(path + key, Span(start, value_end), Span(cursor, end))
            self.assignments[member.path] = member
            if source[start] == '{':
                self.index_inline(member.path, member.value)
            cursor = skip_trivia(source, end + 1, span.end - 1)

    def index_document(self):
        source = self.source
        cursor = 0
        context = ()
        arrays = {}
        self.containers.append(Container((), 0))
        while cursor < len(source):
            if source[cursor] in ' \t\r\n':
                cursor += 1
                continue
            if source[cursor] == '#':
                end = source.find('\n', cursor)
                end = len(source) if end < 0 else end
                self.comments.append(Span(cursor, end))
                cursor = end
                continue
            start = cursor
            if source[cursor] == '[':
                is_array = source.startswith('[[', cursor)
                key_start = cursor + (2 if is_array else 1)
                end = delimiter(source, key_start, ']', len(source))
                key = decode_key(source[key_start:end])
                context = ()
                for index, segment in enumerate(key):
                    context += (segment,)
                    prefix = key[:index + 1]
                    if prefix in arrays:
                        context = arrays[prefix]
                if is_array:
                    # Discard stale descendant arrays when their parent advances.
                    arrays = {prefix: value for prefix, value in arrays.items()
                              if not (len(prefix) > len(key) and prefix[:len(key)] == key)}
                    prior = arrays.get(key)
                    if prior is not None:
                        context = prior[:-1] + (prior[-1] + 1,)
                    else:
                        context += (0,)
                    arrays[key] = context
                end += 2 if is_array else 1
                line_end = source.find('\n', end)
                insertion = len(source) if line_end < 0 else line_end + 1
                self.headers.append((context, Span(start, end)))
                self.containers.append(Container(context, insertion))
                cursor = end
                continue
            equals = delimiter(source, cursor, '=', len(source))
            key = decode_key(source[cursor:equals])
            start_value = skip_trivia(source, equals + 1, len(source))
            end = delimiter(source, start_value, '#\r\n', len(source))
            value_end = end
            while value_end > start_value and source[value_end - 1] in ' \t':
                value_end -= 1
            item = Assignment(context + key, Span(start_value, value_end), Span(start, value_end))
            self.assignments[item.path] = item
            if source[start_value] == '{':
                self.index_inline(item.path, item.value)
            cursor = end

    def set_value(self, path, value):
        """Return a validated single-target edit; sequential calls compose owners."""
        path = tuple(path)
        if not path or any(not isinstance(key, str) for key in path):
            raise ValueError('Expected a nonempty application key path')
        expected = expected_set(self.data, path, value)
        if semantic_equal(self.data, expected):
            return self.source
        encoded = encode_value(value)
        existing = self.assignments.get(path)
        if existing is not None:
            edits = [(existing.value, encoded)]
        else:
            # Replacing a header-defined map needs the map owner's removal logic,
            # not a second definition inserted into its ancestor.
            current = self.data
            for key in path:
                if not isinstance(current, dict) or key not in current:
                    break
                current = current[key]
            else:
                raise ValueError('Header-defined table requires a table edit')
            candidates = [container for container in self.containers
                          if len(container.path) < len(path)
                          and path[:len(container.path)] == container.path]
            container = max(candidates, key=lambda item: len(item.path))
            key = '.'.join(encode_value(segment) for segment in path[len(container.path):])
            text = key + ' = ' + encoded
            if container.inline:
                text = (', ' if container.populated else '') + text
            else:
                offset = container.insertion
                prefix = self.newline if offset and self.source[offset - 1] != '\n' else ''
                text = prefix + text + self.newline
            edits = [(Span(container.insertion, container.insertion), text)]
        candidate = apply_edits(self.source, edits)
        return validate_candidate(candidate, expected)

    def ensure_string_entry(self, path, entry, aliases=(), equivalent=None):
        """Normalize/deduplicate only the owned entry; retain all other array text."""
        path = tuple(path)
        current = value_at(self.data, path)
        if current is None:
            return self.set_value(path, [entry])
        if not isinstance(current, list) or any(not isinstance(item, str) for item in current):
            raise ValueError('Theme imports must be an array of strings')
        expected_items = []
        found = False
        edits = []
        assignment = self.assignments.get(path)
        if assignment is None:
            raise ValueError('Missing string array source span')
        items = string_array_items(self.source, assignment.value)
        if len(items) != len(current):
            raise ValueError('String array spans disagree with parsed values')
        for value, (span, comma) in zip(current, items):
            if value == entry or value in aliases or (equivalent is not None and equivalent(value, entry)):
                if found:
                    edits.append((span, ''))
                    if comma is not None:
                        edits.append((Span(comma, comma + 1), ''))
                    continue
                found = True
                if value in aliases:
                    expected_items.append(entry)
                    edits.append((span, encode_value(entry)))
                else:
                    expected_items.append(value)
            else:
                expected_items.append(value)
        if not found:
            expected_items.append(entry)
            edits.extend(append_array_edits(self.source, assignment.value, items, entry, self.newline))
        expected = expected_set(self.data, path, expected_items)
        return validate_candidate(apply_edits(self.source, edits), expected)

    def remove_map_members(self, path):
        """Remove owned declarations, not table sections or neighboring comments.

        An implicit map may be spread over dotted members of an inline ancestor,
        ordinary dotted assignments, headers and array-table descendants. Only
        outermost owned assignments are removed; their nested spans are covered.
        """
        owned = [item for key, item in self.assignments.items() if key[:len(path)] == path]
        outermost = [item for item in owned if not any(
            other.statement.start <= item.statement.start and item.statement.end <= other.statement.end
            and other is not item for other in owned)]
        groups = {}
        edits = []
        for item in outermost:
            enclosing = [parent for parent in self.assignments.values()
                         if parent.value.start < item.statement.start
                         and item.statement.end < parent.value.end
                         and self.source[parent.value.start] == '{']
            if enclosing:
                parent = max(enclosing, key=lambda member: member.value.start)
                groups.setdefault(parent.path, set()).add(item.path)
            else:
                edits.append((item.statement, ''))
        for parent_path, removed in groups.items():
            parent = self.assignments[parent_path]
            # Direct inline members only, excluding recursively indexed children.
            members = [item for item in self.assignments.values()
                       if parent.value.start < item.statement.start < parent.value.end
                       and not any(other.value.start < item.statement.start < other.value.end
                                   for other in self.assignments.values()
                                   if other is not parent and parent.value.start < other.value.start
                                   and other.value.end < parent.value.end)]
            members.sort(key=lambda item: item.statement.start)
            edits.extend(inline_removal_edits(self.source, members, removed))
        edits.extend((span, '') for key, span in self.headers if key[:len(path)] == path)
        return apply_edits(self.source, edits)

    def set_string_map(self, path, value):
        """Replace one owned map regardless of header/dotted/inline representation."""
        path = tuple(path)
        if not isinstance(value, dict):
            raise ValueError('Expected a string-valued palette map')
        encode_value(value)
        expected = expected_set(self.data, path, value)
        if semantic_equal(self.data, expected):
            return self.source
        if path in self.assignments or value_at(self.data, path) is None:
            return self.set_value(path, value)
        reduced = self.remove_map_members(path)
        candidate = Document(reduced).set_value(path, value)
        return validate_candidate(candidate, expected)


ALACRITTY_THEME = '~/.config/alacritty/themes/noctalia.toml'
STARSHIP_MARKERS = ('# >>> NOCTALIA STARSHIP PALETTE >>>',
                    '# <<< NOCTALIA STARSHIP PALETTE <<<')


def validate_starship_markers(document):
    """Admit one exact, ordered pair of standalone legacy marker comments.

    Markers no longer confer deletion authority over a block: the semantic map
    owns its declarations. Preserve the comments, and reject malformed fences.
    Quoted text and comments inside values are never legacy block markers.
    """
    seen = []
    for span in document.comments:
        comment = document.source[span.start:span.end].rstrip('\r')
        if comment.strip() not in STARSHIP_MARKERS:
            continue
        line_start = document.source.rfind('\n', 0, span.start) + 1
        if span.start != line_start or comment not in STARSHIP_MARKERS:
            raise ValueError('Malformed Starship palette marker')
        seen.append(comment)
    if seen and seen != list(STARSHIP_MARKERS):
        raise ValueError('Unpaired or repeated Starship palette markers')


def starship_palette(generated_source):
    """Read only the generated template's owned string-color map before editing."""
    if generated_source is None:
        raise ValueError('Missing generated Starship palette')
    generated = tomllib.loads(generated_source)
    palette = value_at(generated, ('palettes', 'noctalia'))
    if not isinstance(palette, dict):
        raise ValueError('Generated Starship palette is missing palettes.noctalia')
    encode_value(palette)
    return palette


def equivalent_alacritty_import(left, right):
    return os.path.expanduser(left) == os.path.expanduser(right)


def transform_alacritty(source, theme_path=ALACRITTY_THEME):
    return Document(source).ensure_string_entry(
        ('general', 'import'), theme_path, ('themes/noctalia.toml',), equivalent_alacritty_import)


def transform_yazi(source):
    document = Document(source)
    expected = expected_set(document.data, ('flavor', 'dark'), 'noctalia')
    expected = expected_set(expected, ('flavor', 'light'), 'noctalia')
    candidate = document.set_value(('flavor', 'dark'), 'noctalia')
    candidate = Document(candidate).set_value(('flavor', 'light'), 'noctalia')
    return validate_candidate(candidate, expected)


def transform_walker(source):
    return Document(source).set_value(('theme',), 'noctalia')


def transform_starship(source, generated_source):
    palette = starship_palette(generated_source)
    document = Document(source)
    validate_starship_markers(document)
    expected = expected_set(document.data, ('palettes', 'noctalia'), palette)
    expected = expected_set(expected, ('palette',), 'noctalia')
    candidate = document.set_string_map(('palettes', 'noctalia'), palette)
    candidate = Document(candidate).set_value(('palette',), 'noctalia')
    return validate_candidate(candidate, expected)


class PublicationError(OSError):
    """A publication failure with an explicit post-attempt uncertainty boundary."""

    def __init__(self, message, attempted=False):
        self.attempted = attempted
        state = 'publication may have occurred' if attempted else 'not published'
        super().__init__(f'{message} ({state})')


@dataclass(frozen=True)
class CapturedFile:
    requested: str
    destination: Path
    route: tuple
    identity: tuple | None
    content: bytes | None
    acl: bytes | None


ACL_ACCESS = 'system.posix_acl_access'


def access_acl(descriptor):
    try:
        return os.getxattr(descriptor, ACL_ACCESS)
    except OSError as error:
        if error.errno not in (errno.ENODATA, errno.ENOTSUP):
            raise
        return None


def stat_identity(info):
    """Directories retain identity/mode; file/link content metadata also matters.

    Staging a child changes directory timestamps, not its identity. File atime is
    deliberately excluded because reading the captured preimage can update it.
    """
    identity = (info.st_dev, info.st_ino, info.st_mode)
    if not stat.S_ISDIR(info.st_mode):
        identity += (info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return identity


def route_components(path):
    # pathlib strips trailing slashes and final "." components, which carry
    # directory requirements on both requested paths and symlink targets.
    parts = [part for part in path.split('/') if part]
    if path.endswith('/'):
        parts.append('.')
    return parts


def capture_route(path):
    """Capture every traversed parent/link, including intermediate symlink hops."""
    path = os.path.join(os.getcwd(), os.fspath(path))
    pending = deque(route_components(path))
    current = Path('/')
    route = [(current, stat_identity(current.lstat()), None)]
    followed = 0
    while pending:
        part = pending.popleft()
        if part in ('.', '..'):
            # A nonexistent or non-directory component cannot be traversed away.
            if not stat.S_ISDIR(current.lstat().st_mode):
                raise NotADirectoryError(errno.ENOTDIR, 'Not a directory', str(current))
            if part == '..':
                current = current.parent
            continue
        entry = current / part
        try:
            info = entry.lstat()
        except FileNotFoundError:
            route.append((entry, None, None))
            current = entry
            continue
        identity = stat_identity(info)
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(entry)
            route.append((entry, identity, target))
            followed += 1
            # Linux pathname resolution itself admits at most 40 symlink hops.
            if followed > 40:
                raise OSError(errno.ELOOP, 'Too many symbolic links', str(path))
            if os.path.isabs(target):
                current = Path('/')
            pending.extendleft(reversed(route_components(target)))
        else:
            if pending and not stat.S_ISDIR(info.st_mode):
                raise NotADirectoryError(errno.ENOTDIR, 'Not a directory', str(entry))
            route.append((entry, identity, None))
            current = entry
    return current, tuple(route)


def capture_file(path, allow_missing=False):
    """Capture exact bytes without accepting unreadable or special files as absent."""
    requested = os.path.join(os.getcwd(), os.fspath(path))
    destination, route = capture_route(requested)
    identity = route[-1][1]
    content = None
    acl = None
    if identity is None:
        if not allow_missing:
            raise FileNotFoundError(errno.ENOENT, 'TOML file is missing', str(requested))
    else:
        if not stat.S_ISREG(identity[2]):
            raise ValueError(f'Not a regular TOML file: {requested}')
        descriptor = os.open(destination, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, 'rb') as source:
            if stat_identity(os.fstat(source.fileno())) != identity:
                raise ValueError(f'TOML file changed while opening: {requested}')
            content = source.read()
            acl = access_acl(descriptor)
            if stat_identity(os.fstat(source.fileno())) != identity:
                raise ValueError(f'TOML file changed while reading: {requested}')
    if capture_route(requested) != (destination, route):
        raise ValueError(f'TOML path changed while reading: {requested}')
    return CapturedFile(requested, destination, route, identity, content, acl)


def require_preimage(captured):
    """Detect observed route, metadata and byte changes; this is not an atomic CAS."""
    if capture_file(captured.requested, allow_missing=True) != captured:
        raise ValueError(f'TOML preimage changed: {captured.requested}')


def prepare_parent(captured):
    """Create only captured missing parents after validation, rejecting mkdir races."""
    require_preimage(captured)
    route = list(captured.route)
    for index, (path, identity, link) in enumerate(route):
        if identity is not None or path == captured.destination:
            continue
        os.mkdir(path)
        route[index] = (path, stat_identity(path.lstat()), link)
        # Only our newly created directory is admitted into the captured route.
        captured = CapturedFile(captured.requested, captured.destination,
                                tuple(route), captured.identity, captured.content, captured.acl)
        require_preimage(captured)
    return captured


def descriptor_bytes(descriptor):
    """Read retained file bytes without reopening a mutable pathname."""
    chunks = []
    offset = 0
    while True:
        chunk = os.pread(descriptor, 65536, offset)
        if not chunk:
            return b''.join(chunks)
        chunks.append(chunk)
        offset += len(chunk)


@dataclass
class StagedFile:
    directory: int
    name: str
    descriptor: int
    identity: tuple
    content: bytes
    mode: int
    acl: bytes | None
    removed: bool = False

    def validate(self, name=None):
        """Check name, retained inode, bytes and mode around a descriptor read.

        Link/rename may legitimately change ctime/link count between validations;
        during each read, full metadata must remain stable. This is not rename CAS.
        """
        name = self.name if name is None else name
        entry = os.stat(name, dir_fd=self.directory, follow_symlinks=False)
        before = os.fstat(self.descriptor)
        if (not stat.S_ISREG(entry.st_mode)
                or (entry.st_dev, entry.st_ino) != self.identity
                or stat_identity(entry) != stat_identity(before)
                or stat.S_IMODE(before.st_mode) != self.mode):
            raise ValueError(f'TOML staged identity/mode conflict: {name}')
        content = descriptor_bytes(self.descriptor)
        acl = access_acl(self.descriptor)
        after = os.fstat(self.descriptor)
        final_entry = os.stat(name, dir_fd=self.directory, follow_symlinks=False)
        if (content != self.content or acl != self.acl
                or stat_identity(before) != stat_identity(after)
                or stat_identity(after) != stat_identity(final_entry)):
            raise ValueError(f'TOML staged content/identity conflict: {name}')
        return stat_identity(after)

    def cleanup(self, missing_ok=False):
        """Remove only our unchanged stage; retain foreign or edited entries."""
        if self.removed:
            return
        try:
            self.validate()
        except FileNotFoundError:
            if not missing_ok:
                raise
        else:
            os.unlink(self.name, dir_fd=self.directory)
        self.removed = True

    def close(self):
        """Descriptor cleanup remains independent of pathname cleanup failures."""
        if self.descriptor is not None:
            descriptor = self.descriptor
            self.descriptor = None
            os.close(descriptor)


def release_stage(staged, missing_ok=False):
    """Return all cleanup diagnostics while always attempting descriptor closure."""
    errors = []
    try:
        staged.cleanup(missing_ok=missing_ok)
    except (OSError, ValueError) as error:
        errors.append(f'TOML staging cleanup failed: {error}')
    finally:
        try:
            staged.close()
        except OSError as error:
            errors.append(f'TOML staging descriptor close failed: {error}')
    return errors


def write_stage(staged, content):
    offset = 0
    while offset < len(content):
        written = os.write(staged.descriptor, memoryview(content)[offset:])
        if not written:
            raise OSError(errno.EIO, 'TOML staging write made no progress')
        offset += written
        staged.content = content[:offset]


def stage_file(directory, content, mode, acl=None):
    """Write and validate an exclusively owned sibling using a pinned directory."""
    while True:
        name = '.atmosphera-toml-' + secrets.token_hex(16)
        try:
            descriptor = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600,
                                 dir_fd=directory)
            break
        except FileExistsError:
            continue
    try:
        info = os.fstat(descriptor)
        staged = StagedFile(directory, name, descriptor, (info.st_dev, info.st_ino),
                            b'', stat.S_IMODE(info.st_mode), access_acl(descriptor))
    except BaseException as error:
        try:
            os.close(descriptor)
        except OSError as close_error:
            raise PublicationError(f'{error}; TOML staging descriptor close failed: {close_error}') from error
        raise
    try:
        # The inherited ACL is masked by the exclusive 0600 creation. Remove
        # it before writing data or enabling group access with fchmod.
        if staged.acl is not None:
            os.removexattr(descriptor, ACL_ACCESS)
            staged.acl = None
        write_stage(staged, content)
        if acl is not None:
            os.setxattr(descriptor, ACL_ACCESS, acl)
            staged.acl = acl
            staged.mode = stat.S_IMODE(os.fstat(descriptor).st_mode)
        os.fchmod(descriptor, mode)
        staged.mode = mode
        staged.validate()
        tomllib.loads(content.decode('utf-8-sig'))
        os.fsync(descriptor)
        return staged
    except BaseException as error:
        cleanup = release_stage(staged)
        if cleanup:
            raise PublicationError('; '.join([str(error), *cleanup])) from error
        raise


def edit_file(path, transform, *, allow_missing=False, allow_bom=False):
    """Transform a captured preimage and publish without truncation or link loss.

    Transform must validate its complete semantic delta (the four app transforms
    above do). Required generated inputs must be read/validated before this call.
    False means unchanged bytes; True means publication and directory sync ended
    successfully. Errors after the publication attempt explicitly retain uncertainty.
    """
    captured = capture_file(path, allow_missing=allow_missing)
    original = captured.content or b''
    bom = BOM_UTF8 if allow_bom and original.startswith(BOM_UTF8) else b''
    source = original[len(bom):].decode('utf-8')
    tomllib.loads(source)
    candidate = transform(source)
    tomllib.loads(candidate)
    content = bom + candidate.encode('utf-8')
    if content == captured.content:
        require_preimage(captured)
        return False

    directory = None
    temporary = None
    attempted = False
    replaced = False
    primary = None
    cleanup = []
    try:
        captured = prepare_parent(captured)
        directory = os.open(captured.destination.parent,
                            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        parent_identity = stat_identity(os.fstat(directory))
        if parent_identity != stat_identity(captured.destination.parent.lstat()):
            raise ValueError('TOML parent changed while opening')
        require_preimage(captured)
        mode = stat.S_IMODE(captured.identity[2]) if captured.identity else 0o600
        temporary = stage_file(directory, content, mode, captured.acl)
        staged_identity = temporary.validate()
        # The live file may change while the entire staged document is read.
        require_preimage(captured)
        if stat_identity(captured.destination.parent.lstat()) != parent_identity:
            raise ValueError('TOML parent changed before publication')
        if stat_identity(os.stat(temporary.name, dir_fd=directory, follow_symlinks=False)) != staged_identity:
            raise ValueError('TOML staged identity changed before publication')
        attempted = True
        if captured.content is None:
            # Atomic no-clobber creation, even if another writer won after recheck.
            os.link(temporary.name, captured.destination.name, src_dir_fd=directory,
                    dst_dir_fd=directory, follow_symlinks=False)
        else:
            os.replace(temporary.name, captured.destination.name,
                       src_dir_fd=directory, dst_dir_fd=directory)
            replaced = True
        temporary.cleanup(missing_ok=replaced)
        os.fsync(directory)
        # Validate through the retained descriptor once, then prove that the
        # caller's path still resolves to the published file in that directory.
        identity = temporary.validate(captured.destination.name)
        destination, route = capture_route(captured.requested)
        if (destination != captured.destination or route[:-1] != captured.route[:-1]
                or route[-1][1] != identity):
            raise ValueError('TOML path changed during publication')
    except BaseException as error:
        primary = error
    finally:
        try:
            if temporary is not None:
                cleanup.extend(release_stage(temporary, missing_ok=replaced))
        finally:
            if directory is not None:
                try:
                    os.close(directory)
                except OSError as error:
                    cleanup.append(f'TOML directory close failed: {error}')
    if cleanup or isinstance(primary, (OSError, ValueError)):
        messages = ([str(primary)] if primary is not None else []) + cleanup
        raise PublicationError('; '.join(messages), attempted) from primary
    if primary is not None:
        raise primary
    return True
