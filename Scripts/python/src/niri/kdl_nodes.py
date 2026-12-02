"""Read KDL node structure for niri include and binding discovery."""
import json
import re

NEWLINE = re.compile(r'\r\n|[\n\r\f\u0085\u2028\u2029]')
RAW = re.compile(r'(?:r\#*|\#+)"')
ESCAPE = re.compile(r'\\(?:u\{([0-9a-fA-F]+)\}|.)', re.DOTALL)


def quoted_value(token):
    def decode(match):
        if match[1] is not None:
            return chr(int(match[1], 16))
        if match[0] == r'\s':
            return ' '
        return json.loads('"' + match[0] + '"')
    return ESCAPE.sub(decode, token[1:-1])


def kdl_nodes(text):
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
            tokens.append(('/-', line))
            i += 2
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
            tokens.append((json.dumps(token), line))
            i = end + len(ending)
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
            tokens.append((json.dumps(decoded), line))
            line += token.count('\n')
        elif match := NEWLINE.match(text, i):
            tokens.append(('\n', line))
            line += 1
            i = match.end()
        elif c in '{};=':
            tokens.append((c, line))
            i += 1
        elif c.isspace():
            i += 1
        else:
            while i < len(text) and not text[i].isspace() and text[i] not in '{};="':
                i += 1
            tokens.append((text[start:i], line))
        if i == start:
            raise ValueError('unsupported token')

    def parse(index, nested=False):
        nodes = []
        while index < len(tokens):
            name, number = tokens[index]
            index += 1
            if name in (';', '\n'):
                continue
            if name == '}':
                if not nested:
                    raise ValueError('unexpected closing brace')
                return nodes, index
            disabled = name == '/-'
            if disabled:
                name, number = tokens[index]
                index += 1
            if name.startswith(('r#', '#', '"""')):
                raise ValueError('unsupported raw string')
            if name.startswith('"'):
                name = json.loads(name)
            args, children = [], []
            while index < len(tokens):
                t, _ = tokens[index]
                if t in (';', '\n', '}'):
                    break
                index += 1
                if t == '{':
                    children, index = parse(index, True)
                    break
                args.append(t)
            if not disabled:
                nodes.append((name, args, children, number))
        if nested:
            raise ValueError('unclosed node')
        return nodes, index
    return parse(0)[0]
