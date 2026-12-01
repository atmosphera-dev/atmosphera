"""Read KDL node structure for niri include and binding discovery."""
import json
import re


def kdl_nodes(text):
    """Preserve strings, comments, /- and line numbers; fail on unknown syntax."""
    tokens = []
    i, line = 0, 1
    while i < len(text):
        start = i
        c = text[i]
        if text.startswith('//', i):
            i = text.find('\n', i)
            if i < 0:
                break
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
        elif re.match(r'(?:r\#*|\#+)"', text[i:]):
            opening = re.match(r'(?:r\#*|\#+)"', text[i:])[0]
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
            decoded = json.loads(re.sub(r'\\u\{([0-9a-fA-F]+)\}', lambda m: chr(int(m[1], 16)), token))
            tokens.append((json.dumps(decoded), line))
            line += token.count('\n')
        elif c in '{};=\n':
            tokens.append((c, line))
            line += c == '\n'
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
