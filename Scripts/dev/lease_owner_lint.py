#!/usr/bin/env python3
"""Reject direct desktop lease operations outside their owners (not a sandbox)."""
import argparse
import io
import os
from pathlib import Path
import re
import shlex
import sys
import tokenize

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from qml_lexer import lex

QML = {'.qml', '.js', '.mjs'}
SUFFIXES = QML | {'.py', '.sh', '.bash', '.service', '.desktop'}
BLUETOOTH = 'Services/Networking/BluetoothService.qml'
IDLE = 'Services/Power/IdleInhibitorService.qml'
NIGHT_LIGHT = 'Services/Location/NightLightService.qml'
BUS_WORKER = 'Scripts/python/desktop-bus-lease.py'
ASSIGN = r'(?:=(?!=|>)|(?:\*\*|>>>|<<|>>|&&|\|\||\?\?|[+*/%&|^\-])=|\+\+|--)'
DISCOVERING = r'(?<![\w$])discovering(?![\w$])'
METHODS = r'StartDiscovery|StopDiscovery|Inhibit|UnInhibit'
SCREENSAVER = 'org.freedesktop.ScreenSaver'
EXECUTABLES = r'systemd-inhibit|wlsunset'
SHELL_COMMAND = re.compile(
    rf'(?:^|[;&|(`=])\s*[@:+!-]*(?:(?:exec|env|command|sudo|[\w]+=[^\s]+)\s+)*'
    rf'[\'\"]?(?:[\w./-]+/)?(?P<name>{EXECUTABLES})(?=\s|$|[\'\";&|)`])', re.M)
LITERAL = r'(?P<quote>[\'\"`])(?P<value>(?:\\.|(?!(?P=quote))[^\\\n])*)(?P=quote)'
ARRAY_ARGUMENT = re.compile(r',\s*' + LITERAL)
COMMAND_CALL = re.compile(r'\b(?:shell|os\.(?:system|popen)|subprocess\.'
                          r'(?:Popen|run|call|check_call|check_output))\s*\(\s*$')
CONDITIONAL_PUNCTUATION = re.compile(r'\?\?|\?\.|\?|[()\[\]{}:]')
PROPERTY_DECLARATION = re.compile(r'\bproperty\s+(?:[\w.]+(?:\s*<\s*[\w.]+\s*>)?)\s+$')
RULE_NAMES = {
    'bluetooth': 'BlueZ discovery', 'screensaver': 'ScreenSaver inhibition',
    'systemd-inhibit': 'idle subprocess inhibition', 'wlsunset': 'Night Light',
}
OWNERS = {
    'bluetooth': {BLUETOOTH, BUS_WORKER}, 'screensaver': {IDLE, BUS_WORKER},
    'systemd-inhibit': {IDLE}, 'wlsunset': {NIGHT_LIGHT},
}


def mask(source, ranges):
    """Blank non-code ranges while preserving offsets and line numbering."""
    chars = list(source)
    for start, end in ranges:
        chars[start:end] = ['\n' if char == '\n' else ' ' for char in source[start:end]]
    return ''.join(chars)


def python_comments(source):
    offsets = [0] + [item.end() for item in re.finditer('\n', source)]
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            yield offsets[tok.start[0] - 1] + tok.start[1], offsets[tok.end[0] - 1] + tok.end[1]


def idle_inhibit(args):
    """systemd-inhibit's default includes idle; explicit --what replaces it."""
    resource = 'idle'
    args = iter(args)
    for arg in args:
        if not arg.startswith('-') or arg == '--':
            break
        if arg in {'--list', '--help', '-h', '--version'}:
            return False
        if arg == '--what':
            resource = next(args, '')
        elif arg.startswith('--what='):
            resource = arg.split('=', 1)[1]
        elif arg in {'--who', '--why', '--mode'}:
            next(args, None)
    return 'idle' in resource.split(':')


def shell_commands(text):
    for match in SHELL_COMMAND.finditer(text):
        end = match.end('name')
        if text[end:end + 1] in {'"', "'"}:
            end += 1
        tail = re.split(r'[\n;&|`)]', text[end:], maxsplit=1)[0]
        try:
            args = shlex.split(tail, comments=True)
        except ValueError:
            # A dynamic argument is outside this static check's coverage.
            continue
        yield match.start('name'), match.group('name'), args


def argv_commands(argv):
    """Inspect the command position, not program names passed as arguments."""
    args = iter(argv)
    for arg in args:
        name = arg.group('value').rsplit('/', 1)[-1]
        if name in {'env', 'exec', 'sudo', 'command'} or re.match(r'\w+=', arg.group('value')):
            continue
        if re.fullmatch(EXECUTABLES, name):
            yield arg.start('value'), name, [item.group('value') for item in args]
        elif name in {'sh', 'bash', 'dash', 'zsh', 'ksh', 'fish'}:
            flag, script = next(args, None), next(args, None)
            if flag and script and re.fullmatch(r'-[A-Za-z]*c[A-Za-z]*', flag.group('value')):
                for offset, program, arguments in shell_commands(script.group('value')):
                    yield script.start('value') + offset, program, arguments
        break


def commands_in_source(text, shell_source):
    """Recognize literal command vectors and commands in shell source/snippets."""
    if shell_source:
        yield from shell_commands(text)
        return
    end = 0
    for match in re.finditer(LITERAL, text):
        if match.start() < end:
            continue
        before = text[:match.start()].rstrip()
        if before.endswith('[') or (before.endswith('(') and COMMAND_CALL.search(before[:-1])):
            argv, end = [match], match.end()
            while argument := ARRAY_ARGUMENT.match(text, end):
                argv.append(argument)
                end = argument.end()
            yield from argv_commands(argv)
        elif COMMAND_CALL.search(before):
            for offset, name, args in shell_commands(match.group('value')):
                yield match.start('value') + offset, name, args


def conditional_colons(code):
    """Find ternary separators at their own delimiter depth in masked code."""
    pending = [0]
    for match in CONDITIONAL_PUNCTUATION.finditer(code):
        punct = match.group()
        if punct in {'(', '[', '{'}:
            pending.append(0)
        elif punct in {')', ']', '}'} and len(pending) > 1:
            pending.pop()
        elif punct == '?':
            pending[-1] += 1
        elif punct == ':' and pending[-1]:
            pending[-1] -= 1
            yield match.start()


def discovery_writes(code):
    """Distinguish assignments and QML binding heads from reads/declarations."""
    colons = set(conditional_colons(code))
    for match in re.finditer(rf'{DISCOVERING}\s*(?:{ASSIGN}|:(?!:))|(?:\+\+|--)\s*[^\s;]*\.{DISCOVERING}', code):
        if match.group().endswith(':') and (match.end() - 1 in colons or PROPERTY_DECLARATION.search(code[:match.start()])):
            continue
        yield match.start()


def hits(path, source):
    if path.suffix in QML:
        _, spans = lex(source)
        text = mask(source, ((start, end) for kind, start, end in spans if kind in {'comment', 'regex'}))
        code = mask(source, ((start, end) for _, start, end in spans))
        for offset in discovery_writes(code):
            yield offset, 'bluetooth', 'discovering write'
        for match in re.finditer(rf'\[\s*([\'\"])discovering\1\s*\]\s*{ASSIGN}|\bproperty\s*:\s*([\'\"])discovering\2', text):
            yield match.start(), 'bluetooth', 'discovering write'
    elif path.suffix == '.py':
        text = mask(source, python_comments(source))
    else:
        text = mask(source, ((m.start(), m.end()) for m in re.finditer(r'^\s*#[^\n]*', source, re.M)))

    # Reserve static operation names, even if passed to a wrapper later.
    shell_source = path.suffix not in QML | {'.py'}
    for match in re.finditer(rf'\b(?:{METHODS})\b', text):
        start, end = match.span()
        name = match.group()
        quoted = text[start - 1:start] in {'"', "'", '`'} and text[end:end + 1] == text[start - 1:start]
        direct = re.match(r'\s*\(', text[end:])
        if name.endswith('Discovery'):
            if quoted or direct or shell_source:
                yield start, 'bluetooth', name
        elif SCREENSAVER in text and (quoted or direct or shell_source or text[:start].endswith(SCREENSAVER + '.')):
            yield start, 'screensaver', name

    for offset, name, args in commands_in_source(text, shell_source):
        if name == 'wlsunset' or idle_inhibit(args):
            yield offset, name, name


def findings(path, source, *, shell=False):
    """Return unique (line, message) findings for one relative source path."""
    errors = set()
    for offset, rule, operation in hits(path, source):
        if shell and path.as_posix() in OWNERS[rule]:
            continue
        errors.add((source.count('\n', 0, offset) + 1,
                    f'{operation}: use the shared lease owner for {RULE_NAMES[rule]}'))
    return sorted(errors)


def scan(root, paths=(), *, shell=False):
    """Scan whole roots or explicit paths; owner paths apply to shell only."""
    files = set()
    for path in paths or (root,):
        if path.is_file():
            files.add(path.resolve())
            continue
        for directory, dirs, names in os.walk(path, followlinks=False):
            folder = Path(directory).resolve()
            dirs[:] = [name for name in dirs if not name.startswith('.') and name != '__pycache__'
                       and not (shell and folder == root / 'Scripts' and name == 'dev')]
            files.update(folder / name for name in names if Path(name).suffix in SUFFIXES)
    errors = []
    for path in sorted(files):
        relative = path.relative_to(root) if path.is_relative_to(root) else path
        if path.suffix not in SUFFIXES or path.is_symlink() or (shell and relative.is_relative_to('Scripts/dev')):
            continue
        source = path.read_text(encoding='utf-8')
        # Fast path avoids tokenizing unrelated source, including most QML.
        if re.search(rf'discovering|{METHODS}|{EXECUTABLES}', source):
            errors.extend((relative, line, message) for line, message in findings(relative, source, shell=shell))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--shell', action='store_true', help='permit the named Atmosphera shell owners')
    parser.add_argument('paths', type=Path, nargs='*')
    args = parser.parse_args()
    errors = scan(args.root.resolve(), args.paths, shell=args.shell)
    for path, line, message in errors:
        print(f'{path}:{line}: {message}', file=sys.stderr)
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
