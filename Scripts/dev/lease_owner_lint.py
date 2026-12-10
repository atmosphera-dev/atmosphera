#!/usr/bin/env python3
"""Reject direct desktop lease operations outside their owners (not a sandbox)."""
import argparse
import ast
from dataclasses import dataclass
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
SHELL_TOKEN = re.compile(r'''(?P<boundary>[;&|()\n`])|(?P<comment>\#[^\n]*)|'''
                         r'''(?P<word>(?:'[^']*'|"(?:\\.|[^"\\])*"|\\[\s\S]|[^\s;&|()'"`\\])+)|'''
                         r'''(?P<invalid>['"\\])''')
EXEC_KEY = re.compile(r'^([ \t]*Exec(?:Start(?:Pre|Post)?|Stop(?:Post)?|Reload|Condition)?[ \t]*=[ \t]*)([@:+!|\-]*)', re.M)
ENV_ASSIGNMENT = re.compile(r'[A-Za-z_]\w*=')
SHELLS = {'sh', 'bash', 'dash', 'zsh', 'ksh', 'fish'}
# Short switches, long switches, and options taking a value (not argv).
LAUNCH_OPTIONS = {
    'setsid': ('cfw', {'--ctty', '--fork', '--wait'}, set()),
    'nohup': ('', set(), set()),
    'env': ('i0v', {'--ignore-environment', '--null', '--debug'},
            {'-u', '--unset', '-C', '--chdir', '-S', '--split-string', '-a', '--argv0'}),
    'exec': ('cl', set(), {'-a'}),
    'command': ('p', set(), set()),
    'sudo': ('bEHnPS', {'--background', '--preserve-env', '--set-home', '--non-interactive', '--stdin'},
             {'-u', '--user', '-g', '--group', '-D', '--chdir', '-R', '--chroot'}),
}
SHELL_OPTIONS = ('abefhiklmnprsuvxBCEHPT', {'--login', '--noprofile', '--norc', '--posix', '--restricted'},
                 {'-o', '+o', '-O', '+O', '--rcfile', '--init-file'})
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


@dataclass(frozen=True)
class LaunchWord:
    value: str
    offset: int


def shell_vectors(text, offset):
    """Split literal shell words, keeping quoted separators inside their word."""
    words = []
    valid = True
    for match in SHELL_TOKEN.finditer(text):
        if match.lastgroup == 'boundary':
            if words and valid:
                yield words
            words, valid = [], True
        elif match.lastgroup == 'word' and valid:
            raw = match.group()
            try:
                values = shlex.split(raw.replace('\\\n', ''))
            except ValueError:
                valid = False
                continue
            words.extend(LaunchWord(value, offset + match.start()) for value in values)
        elif match.lastgroup == 'invalid':
            valid = False
    if words and valid:
        yield words


def launcher_options(words, name):
    """Return the first operand and parsed options, or None for unknown syntax."""
    short, long, with_value = SHELL_OPTIONS if name in SHELLS else LAUNCH_OPTIONS[name]
    options = {}
    i = 0
    while i < len(words):
        raw = words[i].value
        if raw == '--':
            return i + 1, options
        if raw == '-' and name == 'env':
            i += 1
            continue
        if len(raw) < 2 or not (raw.startswith('-') or (name in SHELLS and raw.startswith('+'))):
            break
        i += 1
        if raw.startswith('--'):
            key, equal, value = raw.partition('=')
            parts = [(key, LaunchWord(value, words[i - 1].offset) if equal else None)]
        else:
            parts = []
            for j, letter in enumerate(raw[1:], 2):
                key = raw[0] + letter
                tail = raw[j:]
                parts.append((key, LaunchWord(tail, words[i - 1].offset) if key in with_value and tail else None))
                if key in with_value:
                    break
        for key, value in parts:
            if key in with_value:
                if value is None:
                    if i == len(words):
                        return None
                    value = words[i]
                    i += 1
                options[key] = value
            elif value is None and (key in long or (len(key) == 2 and key[1] in short)):
                continue
            elif name in SHELLS and key == '-c':
                options[key] = None
            else:
                # Probe/help flags and unsupported options don't give us argv.
                return None
        if name in SHELLS and '-c' in options:
            break
        if '-S' in options or '--split-string' in options:
            break
    return i, options


def normalize_launcher(words):
    """Yield executable argv from literal words in either source format.

    Follow only known launcher syntax; ordinary program arguments are never
    reinterpreted as commands. Inline shell scripts use the same normalizer.
    """
    while words:
        command, *args = words
        name = command.value.rsplit('/', 1)[-1]
        if command.value == '!' or ENV_ASSIGNMENT.match(command.value):
            words = args
            continue
        if name not in LAUNCH_OPTIONS and name not in SHELLS:
            yield command.offset, name, [arg.value for arg in args]
            return
        parsed = launcher_options(args, name)
        if parsed is None:
            return
        index, options = parsed
        words = args[index:]
        if name in SHELLS:
            if '-c' in options and words:
                yield from shell_commands(words[0].value, offset=words[0].offset)
            return
        split = options.get('-S') or options.get('--split-string')
        if split is not None:
            # env splits its argument; it does not interpret shell operators.
            try:
                words = [LaunchWord(value, split.offset) for value in shlex.split(split.value)] + words
            except ValueError:
                return


def shell_expansions(text):
    """Find outer command/arithmetic expansion spans without unquoting words."""
    # Per frame: start, closing delimiter, whether arithmetic, grouping depth, quote.
    frames = [[-1, '', False, 0, '']]
    i = 0
    while i < len(text):
        start, close, arithmetic, depth, quote = frames[-1]
        char = text[i]
        if quote == "'":
            if char == "'":
                frames[-1][4] = ''
        elif char == '\\':
            i += 2
            continue
        elif not quote and close == char and depth == 0:
            frames.pop()
            if len(frames) == 1:
                begin = start + (1 if char == '`' else 2)
                yield start, i + 1, begin, i, arithmetic
        elif not quote and char in "'\"":
            frames[-1][4] = char
        elif quote == char:
            frames[-1][4] = ''
        elif char == '`' or text.startswith('$(', i):
            frames.append([i, '`' if char == '`' else ')', text.startswith('$((', i), 0, ''])
            i += char == '$'
        elif not quote and char == '#' and (i == 0 or text[i - 1] in ' \t\n;|&()'):
            end = text.find('\n', i)
            i = len(text) if end == -1 else end
            continue
        elif not quote and close == ')':
            frames[-1][3] += (char == '(') - (char == ')')
        i += 1


def shell_commands(text, *, offset=0, exec_key=False, expansions_only=False):
    if exec_key:
        text = mask(text, (match.span() for match in EXEC_KEY.finditer(text)))
    expansions = list(shell_expansions(text))
    if expansions:
        for _, _, begin, end, arithmetic in expansions:
            # Arithmetic contents are not commands, but can contain substitutions.
            yield from shell_commands(text[begin:end], offset=offset + begin, expansions_only=arithmetic)
        # Use an inert word, not whitespace: expansion output is an operand,
        # and removing it could promote a later argument into command position.
        chars = list(text)
        for start, end, _, _, _ in expansions:
            chars[start:end] = '_' * (end - start)
        text = ''.join(chars)
    if not expansions_only:
        for argv in shell_vectors(text, offset):
            yield from normalize_launcher(argv)


def literal_word(match):
    if match.group('quote') == '`':
        value = match.group('value')
    else:
        try:
            value = ast.literal_eval(match.group('quote') + match.group('value') + match.group('quote'))
        except (SyntaxError, ValueError):
            value = match.group('value')
    return LaunchWord(value, match.start('value'))


def commands_in_source(text, suffix):
    """Recognize literal command vectors and commands in shell source/snippets."""
    if suffix not in QML | {'.py'}:
        yield from shell_commands(text, exec_key=suffix in {'.desktop', '.service'})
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
            yield from normalize_launcher([literal_word(arg) for arg in argv])
        elif COMMAND_CALL.search(before):
            word = literal_word(match)
            yield from shell_commands(word.value, offset=word.offset)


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

    for offset, name, args in commands_in_source(text, path.suffix):
        if name == 'wlsunset' or (name == 'systemd-inhibit' and idle_inhibit(args)):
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
            files.update(folder / name for name in names if Path(name).suffix in SUFFIXES and (folder / name).is_file())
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
