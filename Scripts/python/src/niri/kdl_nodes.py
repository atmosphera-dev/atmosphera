"""Read KDL node structure for niri include and binding discovery."""
import json
from pathlib import Path
import re

NEWLINE = re.compile(r'\r\n|[\n\r\f\u0085\u2028\u2029]')
RAW = re.compile(r'(?:r\#*|\#+)"')
ESCAPE = re.compile(r'\\(?:u\{([0-9a-fA-F]+)\}|.)', re.DOTALL)


def parse_niri_include(tokens, strict_properties=True):
    """Read the path and optional flag from a tokenized niri include node."""
    index, optional = niri_include_path_index(tokens, strict_properties)
    return Path(json.loads(tokens[index])), optional


def niri_include_path_index(tokens, strict_properties=True):
    """Identify the live path token, including when properties precede it."""
    index = 0
    path_index = None
    optional = False
    while index < len(tokens):
        disabled = tokens[index] == '/-'
        if disabled:
            index += 1
        if index == len(tokens) or tokens[index] in ('/-', '='):
            raise ValueError('malformed include argument')
        token = tokens[index]
        index += 1
        if index < len(tokens) and tokens[index] == '=':
            if index + 1 == len(tokens) or tokens[index + 1] in ('/-', '='):
                raise ValueError('missing include property value')
            value = tokens[index + 1]
            index += 2
            if disabled:
                continue
            name = json.loads(token) if token.startswith('"') else token
            if name == 'optional':
                if value not in ('true', 'false'):
                    raise ValueError('include optional must be a boolean')
                optional = value == 'true'
            elif strict_properties:
                raise ValueError(f'unknown include property: {name}')
        elif not disabled:
            if path_index is not None or not token.startswith('"'):
                raise ValueError('expected one string include path')
            path_index = index - 1
    if path_index is None:
        raise ValueError('missing include path')
    return path_index, optional


def live_arguments(tokens):
    """The decoded arguments of a node, without the ones /- comments out."""
    values, index = [], 0
    while index < len(tokens):
        disabled = tokens[index] == '/-'
        index += disabled
        if index == len(tokens):
            break  # The comment is for the children block.
        token, is_property = tokens[index], tokens[index + 1:index + 2] == ['=']
        index += 3 if is_property else 1
        if not disabled and not is_property:
            values.append(json.loads(token) if token.startswith('"') else token)
    return values


def resolve_niri_include(including, target):
    """Join an include as niri does: to the including path as written.

    The including path must not have its symlinks resolved first; a linked file's
    relative includes belong to the directory of the link.
    """
    if target.parts[:1] == ('~',):
        return Path.home().joinpath(*target.parts[1:])
    return including.parent / target


def quoted_value(token):
    def decode(match):
        if match[1] is not None:
            return chr(int(match[1], 16))
        if match[0] == r'\s':
            return ' '
        return json.loads('"' + match[0] + '"')
    return ESCAPE.sub(decode, token[1:-1])


def kdl_nodes(text, *, argument_spans=False):
    """Preserve strings, comments, /- and line numbers; fail on unknown syntax."""
    tokens = []
    i, line = 0, 1
    while i < len(text):
        start = i
        c = text[i]
        if text.startswith('//', i):
            match = NEWLINE.search(text, i)
            if match is None:
                break
            i = match.start()
        elif text.startswith('/*', i):
            depth = 1
            i += 2
            while depth:
                if i >= len(text):
                    raise ValueError('unterminated comment')
                if text.startswith('/*', i):
                    depth += 1
                    i += 2
                elif text.startswith('*/', i):
                    depth -= 1
                    i += 2
                else:
                    line += text[i] == '\n'
                    i += 1
        elif text.startswith('/-', i):
            i += 2
            tokens.append(('/-', line, start, i))
        elif c == '\\' and re.match(r'\\[ \t]*(?://[^\n]*)?\n', text[i:]):
            m = re.match(r'\\[ \t]*(?://[^\n]*)?\n', text[i:])
            i += len(m[0])
            line += 1
        elif match := RAW.match(text, i):
            opening = match[0]
            ending = '"' + opening.count('#') * '#'
            content = i + len(opening)
            end = text.find(ending, content)
            if end < 0:
                raise ValueError('unterminated raw string')
            token = text[content:end]
            i = end + len(ending)
            tokens.append((json.dumps(token), line, start, i))
            line += token.count('\n')
        elif c == '"':
            i += 1
            while i < len(text):
                if text[i] == '\\':
                    i += 2
                elif text[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            token = text[start:i]
            decoded = quoted_value(token)
            tokens.append((json.dumps(decoded), line, start, i))
            line += token.count('\n')
        elif match := NEWLINE.match(text, i):
            i = match.end()
            tokens.append(('\n', line, start, i))
            line += 1
        elif c in '{};=':
            i += 1
            tokens.append((c, line, start, i))
        elif c.isspace():
            i += 1
        else:
            while i < len(text) and not text[i].isspace() and text[i] not in '{};="':
                i += 1
            tokens.append((text[start:i], line, start, i))
        if i == start:
            raise ValueError('unsupported token')

    def parse(index, nested=False):
        nodes = []
        while index < len(tokens):
            name, number, _, _ = tokens[index]
            index += 1
            if name in (';', '\n'):
                continue
            if name == '}':
                if not nested:
                    raise ValueError('unexpected closing brace')
                return nodes, index
            disabled = name == '/-'
            if disabled:
                name, number, _, _ = tokens[index]
                index += 1
            if name.startswith(('r#', '#', '"""')):
                raise ValueError('unsupported raw string')
            if name.startswith('"'):
                name = json.loads(name)
            args, children = [], []
            while index < len(tokens):
                t, _, start, end = tokens[index]
                if t in (';', '\n', '}'):
                    break
                index += 1
                if t == '{':
                    children, index = parse(index, True)
                    break
                args.append((t, start, end) if argument_spans else t)
            if not disabled:
                nodes.append((name, args, children, number))
        if nested:
            raise ValueError('unclosed node')
        return nodes, index
    return parse(0)[0]
