#!/usr/bin/env python3
"""What an application receives when the shell starts it.

Run inside the project VM, in its Sway session. The shell under test is a copy
of --source. Every started program is a recorder, so each case compares the
words, environment and folder that arrived with the ones that were asked for.
Sway is the session's real compositor. Hyprland and mangowc are peers on their
real sockets which take a request apart the way the compositor's source does
(Hyprland 0.54 and 0.55, mangowc 0.17.5 to 0.19.22) and then run it for real.
Requests to mangowc come from a private QML module which builds the same line as
qt6-mangowcqml. That module's 0.1.0 never sends an action: --real-mango uses the
installed one, for a version that does.
"""
import argparse
import ctypes
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

from fixture_profile import isolated_profile, without_compositors
from workspace_guard import check_execution_paths

RECORDER = '''#!/usr/bin/env python3
import json, os, sys, tempfile
from pathlib import Path
out = Path({out!r})
handle, name = tempfile.mkstemp(dir=out, suffix='.part')
row = dict(argv=sys.argv, cwd=os.getcwd(), env={{k: v for k, v in os.environ.items() if k.startswith('CONTRACT_')}})
with os.fdopen(handle, 'w') as file:
    json.dump(row, file)
os.rename(name, name[:-5] + '.json')
if Path(sys.argv[0]).name in ('prefix', 'terminal'):
    rest = sys.argv[2:]
    os.execvp(rest[0], rest)
'''
AWKWARD = ['', ' two  words ', 'it\'s "quoted"', '$HOME `id` $(id) ${x} $$', 'a,b,,c;client,12,0', 'client,12', 'line\nend\n',
           'tab\there', 'back\\slash\\', '[float] #;&|<>*?~!', '--batch', '/hyprpaper /instances', '%s %%b \\0101', '\u00fcn\u00ef \u2192 \U0001f600', '0']
PLAIN = ['two words', 'say hi', 'a;b,c', '--last']


def run_shell(text):
    subprocess.Popen(['sh', '-c', text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def hyprland_exec(text):
    """Executor::spawnWithRules: trim, take leading [rules] off, /bin/sh -c."""
    text = text.strip()
    if text.startswith('['):
        text = text[text.index(']') + 1:]
    run_shell(text)


def hyprland_request(request):
    """HyprCtl's getReply and dispatchRequest without a Lua configuration."""
    if not request.startswith('dispatch '):
        return 'unknown request' if request.startswith('j/status') else '[]'
    name, _, argument = request.removeprefix('dispatch ').partition(' ')
    if name != 'exec':
        return 'Invalid dispatcher'
    hyprland_exec(argument)
    return 'ok'


def lua_string(literal):
    """The escapes of a double-quoted Lua string; None if it isn't exactly one."""
    if not re.fullmatch(r'"(?:[^"\\\n]|\\.)*"', literal, re.S):
        return None
    names = dict(n='\n', r='\r', t='\t', a='\a', b='\b', f='\f', v='\v')
    return re.sub(r'\\(\d{1,3}|.)', lambda m: chr(int(m[1])) if m[1].isdigit() else names.get(m[1], m[1]), literal[1:-1], flags=re.S)


def hyprctl(arguments, lua):
    """hyprctl's own routing by words anywhere in the request, then hl.dispatch(...)."""
    request = '/' + ' '.join(word for word in arguments if word != '--')
    if any(word in request for word in ('/instances', '/--batch', '/hyprpaper', '/hyprsunset')):
        return 'sent elsewhere'
    call = re.fullmatch(r'/dispatch hl\.dsp\.(no_op|exec_cmd)\((.*)\)', request, re.S)
    if not lua or not call:
        return 'Invalid dispatcher'
    if call[1] == 'exec_cmd':
        text = lua_string(call[2])
        if text is None:
            return 'error: malformed string'
        hyprland_exec(text)
    return 'ok'


def expand_words(text):
    """glibc wordexp with no flags, as mangowc's spawn calls it."""
    class Result(ctypes.Structure):
        _fields_ = [('count', ctypes.c_size_t), ('words', ctypes.POINTER(ctypes.c_char_p)), ('offset', ctypes.c_size_t)]
    libc, result = ctypes.CDLL(None), Result()
    return [] if libc.wordexp(text.encode(), ctypes.byref(result), 0) else [result.words[i] for i in range(result.count)]


def mango_request(line):
    """ipc.c's dispatch branch, parse_func_name's joining and bind.c's two spawns."""
    if not line.startswith('dispatch '):
        return '{}'
    text = re.sub(r'client,[1-9]\d*(?:,|$)', '', line.removeprefix('dispatch '))
    fields, rest = [], text
    while rest and len(fields) < 5:
        field, _, rest = rest.lstrip(',').partition(',')
        fields.append(field.strip(' \t'))
    if rest:
        fields.append(rest.strip(' \t'))
    values = []
    for value in fields[1:]:
        if value in ('', '0'):
            break
        values.append(value)
    command = ','.join(values)
    if fields[0] == 'spawn_shell':
        run_shell(command)
    elif fields[0] == 'spawn':
        words = expand_words(command)
        if words and shutil.which(words[0]):
            subprocess.Popen(words, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return '{"success":true}'


def serve(path, answer, log, *, lines):
    """One request per connection; a mangowc request ends at its first line end."""
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    server.listen(32)

    def client(connection):
        data = b''
        while True:
            chunk = connection.recv(65536)
            data += chunk
            if not chunk or not lines or b'\n' in data:
                break
        if not data:
            return
        request = (data.split(b'\n')[0] if lines else data).decode()
        log.append(request)
        if lines and request.startswith('watch '):
            time.sleep(120)
        connection.sendall(answer(request).encode() + (b'\n' if lines else b''))
        connection.close()

    def accept():
        while True:
            connection, _ = server.accept()
            threading.Thread(target=client, args=(connection,), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()


def mango_module(tree, send):
    """qt6-mangowcqml's interface, its two ways to build a dispatch line, and send as its socket."""
    spec = importlib.util.spec_from_file_location('mango_windows', Path(__file__).with_name('mango-windows-regression.py'))
    windows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(windows)
    module = dict(windows.MODULE, MangoActions='''
  function dispatch(command: string, args: list<string>) { sendRaw("dispatch " + [command].concat(args).join(",")); }
  function spawn(command: string) { sendRaw("dispatch spawn," + command); }
  function sendRaw(line: string) { Quickshell.execDetached([SEND, line]); }'''.replace('SEND', json.dumps(send)))
    for name, body in module.items():
        script(tree / 'Mango' / f'{name}.qml', f'pragma Singleton\nimport QtQml\nimport Quickshell\nQtObject {{\n  id: root\n  {body.strip()}\n}}\n')
    script(tree / 'Mango/qmldir', 'module Mango\n' + ''.join(f'singleton {name} 1.0 {name}.qml\n' for name in module))


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return str(path)


def run_route(route, source, output, plan, real_mango=False, fixture='launch-contract.qml'):
    """Run plan's jobs in one shell; returns the recorded starts of each job, in order."""
    base = output / route
    base.mkdir()
    tree, records = base / 'tree', base / 'records'
    shutil.copytree(source, tree, symlinks=True)
    records.mkdir()
    (tree / 'shell.qml').write_text((Path(__file__).parent / 'fixtures' / fixture).read_text())
    recorder = RECORDER.format(out=str(records))
    # Each route adds its own compositor's variables below.
    env = without_compositors(isolated_profile(base / 'profile', home=True), *(['SWAYSOCK'] if route == 'sway' else []))
    runtime = Path(env['XDG_RUNTIME_DIR'])
    cleanup = Path(tempfile.mkdtemp(prefix='launch-contract-', dir=runtime))
    # Prefix and terminal settings are split at spaces, so programs are named by a link without any.
    (cleanup / 'tools').symlink_to(base / 'tools')
    tools = {}
    for name in ('app', 'odd, na\'me $x', 'prefix', 'terminal'):
        script(base / 'tools' / name, recorder)
        tools[name] = str(cleanup / 'tools' / name)
    folder = base / 'work folder'
    folder.mkdir()
    applications = Path(env['XDG_DATA_HOME'], 'applications')
    applications.mkdir()
    words = ' '.join([tools['app']] + ['"%s"' % word for word in PLAIN])
    for name, extra in (('contract-window', f'Path={folder}\n'), ('contract-console', 'Terminal=true\n')):
        (applications / f'{name}.desktop').write_text(f'[Desktop Entry]\nType=Application\nName={name}\nExec={words}\n{extra}'
            f'Actions=other;\n\n[Desktop Action other]\nName=Other\nExec={words} "--other window"\n')
    jobs = plan(tools, str(folder))
    settings = json.loads((source / 'Configs/defaults.json').read_text())
    Path(env['XDG_CONFIG_HOME'], 'atmosphera').mkdir()
    Path(env['XDG_CONFIG_HOME'], 'atmosphera/settings.json').write_text(json.dumps(settings))
    env.update(LAUNCH_ROUTE=route, LAUNCH_JOBS=json.dumps([job['request'] for job in jobs]))
    requests = []
    peer = None
    if route.startswith('hyprland'):
        peer = runtime / 'hypr' / cleanup.name
        peer.mkdir(parents=True)
        serve(peer / '.socket.sock', hyprland_request, requests, lines=False)
        serve(peer / '.socket2.sock', lambda _: '', [], lines=False)
        script(base / 'bin/hyprctl', f'#!/bin/sh\nexec {shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), "--hyprctl", route])} "$@"\n')
        env.update(HYPRLAND_INSTANCE_SIGNATURE=cleanup.name, XDG_CURRENT_DESKTOP='Hyprland', PATH=f"{base / 'bin'}:{env['PATH']}")
    elif route == 'mango':
        serve(cleanup / 'mango.sock', mango_request, requests, lines=True)
        if not real_mango:
            mango_module(tree, script(base / 'tools/send', f'''#!/usr/bin/env python3
import socket, sys
peer = socket.socket(socket.AF_UNIX)
peer.connect({str(cleanup / 'mango.sock')!r})
peer.sendall(sys.argv[1].encode() + b'\\n')
peer.recv(4096)
'''))
            env.update(QML_IMPORT_PATH=str(tree), QML2_IMPORT_PATH=str(tree))
        env.update(MANGO_INSTANCE_SIGNATURE=str(cleanup / 'mango.sock'), XDG_CURRENT_DESKTOP='mango')
    else:
        env['XDG_CURRENT_DESKTOP'] = 'sway'
    log_path = base / 'shell.log'
    try:
        with log_path.open('x') as log:
            process = subprocess.Popen(['timeout', '--kill-after=5', '90', 'qs', '-p', str(tree / 'shell.qml'), '--no-color'],
                                       env=env, cwd=tree, stdout=log, stderr=subprocess.STDOUT)
            process.wait(timeout=100)
        time.sleep(1.5)
    finally:
        shutil.rmtree(cleanup)
        if peer:
            shutil.rmtree(peer)
    (base / 'requests.json').write_text(json.dumps(requests, indent=1))
    log = log_path.read_text()
    rows = [json.loads(path.read_text()) for path in sorted(records.glob('*.json'), key=lambda p: p.stat().st_mtime_ns)]
    shutil.rmtree(tree)
    return jobs, rows, 'LAUNCH_CONTRACT_DONE' in log, re.findall(r'LAUNCH_CONTRACT_ERROR\|.*', log)


def spawn_plan(tools, _folder):
    return [dict(name='spawn-one-word', request=dict(name='spawn-one-word', spawn=[tools['app']]), starts=[dict(argv=[tools['app']])]),
            dict(name='spawn', request=dict(name='spawn', spawn=[tools['app']] + AWKWARD), starts=[dict(argv=[tools['app']] + AWKWARD)]),
            dict(name='spawn-odd-program', request=dict(name='spawn-odd-program', spawn=[tools["odd, na'me $x"], 'x']),
                 starts=[dict(argv=[tools["odd, na'me $x"], 'x'])])]


def entry_plan(tools, folder):
    prefix, terminal = tools['prefix'] + ' --slice=apps', tools['terminal'] + ' -e'
    app = [tools['app']] + PLAIN
    jobs = []

    def add(name, wrappers, app_argv=app, env=None, cwd=None, **request):
        starts = [dict(role=Path(wrapper.split()[0]).name) for wrapper in wrappers]
        jobs.append(dict(name=name, request=dict(request, name=name), starts=starts + [dict(argv=app_argv, env=env or {}, cwd=cwd)]))
    for origin in ('launcher', 'dock', 'taskbar', 'shortcut'):
        add(origin + '-plain', [], cwd=folder, **{'from': origin}, app='contract-window')
        add(origin + '-prefix', [prefix], cwd=folder, **{'from': origin}, app='contract-window', prefix=prefix)
        add(origin + '-terminal', [terminal], **{'from': origin}, app='contract-console', terminal=terminal)
        add(origin + '-prefix-terminal', [prefix, terminal], **{'from': origin}, app='contract-console', prefix=prefix, terminal=terminal)
    params = ['$HOME', '`id`', 'a&b', "it's", 'two words', '']
    environment = [dict(key='CONTRACT_A', value="1 $HOME `id` ' \" ; x"), dict(key=' CONTRACT_B ', value=''), dict(key='', value='dropped')]
    seen = dict(CONTRACT_A=environment[0]['value'], CONTRACT_B='')
    add('shortcut-environment', [], app + params, seen, folder, **{'from': 'shortcut'}, app='contract-window', params=params, environment=environment)
    add('shortcut-environment-all', [prefix, terminal], app + params, seen, **{'from': 'shortcut'}, app='contract-console', params=params,
        environment=environment, prefix=prefix, terminal=terminal)
    return jobs


def action_plan(tools, folder):
    """An app's own action from a bar menu: its command, everything else as for the app."""
    prefix, terminal = tools['prefix'] + ' --slice=apps', tools['terminal'] + ' -e'
    argv = [tools['app']] + PLAIN + ['--other window']
    jobs = []
    for origin in ('taskbar', 'workspace'):
        for app, cwd, terminal_role in (('contract-window', folder, []), ('contract-console', None, ['terminal'])):
            for name, words, roles in (('', '', []), ('-prefix', prefix, ['prefix'])):
                case = f'{origin}-{app}{name}'
                jobs.append(dict(name=case, request={'name': case, 'from': origin, 'app': app, 'action': 'Other', 'prefix': words, 'terminal': terminal},
                                 starts=[dict(role=role) for role in roles + terminal_role] + [dict(argv=argv, env={}, cwd=cwd)]))
    return jobs


def matches(wanted, row):
    if 'role' in wanted:
        return Path(row['argv'][0]).name == wanted['role'] and not row['env']
    return all(wanted.get(key) in (None, row[key]) for key in ('argv', 'env', 'cwd'))


def main():
    if sys.argv[1:2] == ['--hyprctl']:
        print(hyprctl(sys.argv[3:], sys.argv[2] == 'hyprland-lua'))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--route', action='append', choices=['entries', 'actions', 'sway', 'hyprland', 'hyprland-lua', 'mango'])
    parser.add_argument('--real-mango', action='store_true')
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    # The source is copied into the output, which can't be part of it.
    check_execution_paths(parser, output, source=source)
    if not os.environ.get('SWAYSOCK'):
        parser.error('run it inside a Sway session (SWAYSOCK)')
    output.mkdir()
    cases = []
    for route in args.route or ['entries', 'actions', 'sway', 'hyprland', 'hyprland-lua', 'mango']:
        if route in ('entries', 'actions'):
            folder = output / f'{route}-points'
            folder.mkdir()
            plan, fixture = (entry_plan, 'launch-contract.qml') if route == 'entries' else (action_plan, 'launch-actions.qml')
            jobs, rows, done, errors = run_route('sway', source, folder, plan, fixture=fixture)
        else:
            jobs, rows, done, errors = run_route(route, source, output, spawn_plan, args.real_mango)
        for job in jobs:
            count = len(job['starts'])
            got, rows = rows[:count], rows[count:]
            passed = done and len(got) == count and all(map(matches, job['starts'], got))
            cases.append(dict(name=f"{route}/{job['name']}", passed=passed, wanted=job['starts'], got=got))
        if rows or errors or not done:
            cases.append(dict(name=route + '/nothing-else', passed=False, got=rows, errors=errors, done=done))
    for case in cases:
        print(case['name'], 'PASS' if case['passed'] else 'FAIL')
        if not case['passed']:
            print('   wanted', json.dumps(case.get('wanted')), '\n   got   ', json.dumps(case['got']), case.get('errors', ''))
    passed = all(case['passed'] for case in cases)
    (output / 'result.json').write_text(json.dumps(dict(passed=passed, cases=cases), indent=1) + '\n')
    print(f"LAUNCH_CONTRACT: {'PASS' if passed else 'FAIL'} ({sum(case['passed'] for case in cases)}/{len(cases)})")
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
