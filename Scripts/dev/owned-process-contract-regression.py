#!/usr/bin/env python3
"""The catalog of OwnedProcess importers, the bus lease open() carries, and runGroup() with stop() (VM)."""
import copy
import json
import os
from pathlib import Path
import signal
import tempfile

from gi.repository import GLib

from owned_process_consumers import CATALOG, RUN_APART, catalog_problems, discover, problems_in
import session_bus_driver as bus
from session_ownership_support import arguments, finish

FILES = ('Helpers/BusLease.qml', 'Helpers/AsyncLease.js', 'Helpers/OwnedProcess.js', 'Helpers/OwnedProcessStream.qml',
         'Scripts/python/desktop-bus-lease.py')
SAVER = 'org.freedesktop.ScreenSaver'
SAVER_PATH = '/ScreenSaver'
ENTRY = r'''
import DBus 1.0
import QtQuick
import Quickshell
import "Helpers"

ShellRoot {
  id: root
  property var errors: []
  Component {
    id: leaseFactory
    BusLease {
      bus: SessionBus
      service: "org.freedesktop.ScreenSaver"
      kind: "screensaver"
      onFailed: error => root.errors = root.errors.concat([error])
    }
  }
  property var lease: null
  Control {
    _commands: ({
      state: () => ({phase: root.lease?.state.phase ?? "", error: root.lease?.state.error ?? "", errors: root.errors}),
      create: () => { root.errors = []; root.lease = leaseFactory.createObject(root); },
      want: reason => root.lease.setWanted("/ScreenSaver", reason ? {key: reason, reason: reason} : null),
      destroy: () => { root.lease.destroy(); root.lease = null; }
    })
  }
}
'''


class ScreenSaver:
    """The other end: it records who called, and refuses when it is told to."""
    XML = f'''<node><interface name="{SAVER}">
      <method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="out"/></method>
      <method name="UnInhibit"><arg type="u" direction="in"/></method></interface></node>'''

    def __init__(self):
        self.calls, self.refuse, self.gone, self.held = [], None, [], None
        self.connection = bus.connect()
        node = bus.Gio.DBusNodeInfo.new_for_xml(self.XML)
        self.connection.register_object(SAVER_PATH, node.interfaces[0], self.called, None, None)
        self.connection.signal_subscribe(bus.DBUS, bus.DBUS, 'NameOwnerChanged', '/org/freedesktop/DBus', None,
                                         bus.Gio.DBusSignalFlags.NONE, self.owner_changed)
        bus.own(self.connection, SAVER)

    def called(self, _connection, sender, _path, _interface, method, parameters, invocation):
        self.calls.append((method, sender, parameters.unpack()))
        if self.refuse == method:
            invocation.return_dbus_error(SAVER + '.Refused', 'told to refuse')
        elif self.held == method:
            self.invocation = invocation
        else:
            invocation.return_value(GLib.Variant('(u)', (len(self.calls),)) if method == 'Inhibit' else None)

    def owner_changed(self, *arguments):
        name, _old, new = arguments[5].unpack()
        if not new:
            self.gone.append(name)


def lease(work):
    saver = ScreenSaver()
    with bus.Shell(work) as shell:
        def phase(name, expected):
            bus.wait(lambda: shell.fixture('state')['phase'] == expected)
            bus.equal(name, shell.fixture('state')['phase'], expected)

        def closed(name, sender):
            bus.check(name, bus.wait(lambda: sender in saver.gone), dict(sender=sender, gone=saver.gone))

        def fresh():
            saver.calls.clear()
            shell.fixture('create')

        fresh()
        shell.fixture('want', 'playing')
        phase('a lease is held', 'held')
        method, sender, parameters = saver.calls[0]
        bus.equal('for the caller\'s reason', (method, parameters), ('Inhibit', ('Atmosphera', 'playing')))
        bus.check('from a connection of its own, open while it is held', sender not in saver.gone
                  and bus.call(saver.connection, bus.DBUS, '/org/freedesktop/DBus', bus.DBUS, 'NameHasOwner',
                               GLib.Variant('(s)', (sender,))) == (True,))
        shell.fixture('want')
        closed('closing its input ends that connection', sender)
        bus.equal('after the same sender gave the cookie back', saver.calls[1:], [('UnInhibit', sender, (1,))])
        phase('and the lease is over', 'idle')
        bus.equal('without an error', shell.fixture('state')['errors'], [])

        saver.calls.clear()
        shell.fixture('want', 'again')
        phase('it can be taken again', 'held')
        again = saver.calls[0][1]
        bus.check('on a new connection', again != sender)
        shell.fixture('destroy')
        closed('a destroyed owner ends the connection too', again)

        fresh()
        saver.refuse = 'Inhibit'
        shell.fixture('want', 'refused')
        bus.wait(lambda: shell.fixture('state')['errors'])
        state = shell.fixture('state')
        bus.check('a refused acquire is reported once', len(state['errors']) == 1 and 'acquire: ' in state['errors'][0]
                  and 'told to refuse' in state['errors'][0], state)
        bus.check('and holds nothing', state['phase'] != 'held', state)
        closed('its connection is closed', saver.calls[0][1])
        shell.fixture('destroy')

        fresh()
        saver.refuse = 'UnInhibit'
        shell.fixture('want', 'stuck')
        phase('a lease that cannot be given back is held', 'held')
        shell.fixture('want')
        closed('its connection is closed anyway', saver.calls[0][1])
        bus.wait(lambda: shell.fixture('state')['errors'])
        errors = shell.fixture('state')['errors']
        bus.check('and the refusal is reported', len(errors) == 1 and 'release: ' in errors[0], errors)
        shell.fixture('destroy')

        fresh()
        saver.refuse, saver.held = None, 'Inhibit'
        shell.fixture('want', 'slow')
        bus.check('an acquire without an answer is under way', bus.wait(lambda: saver.calls))
        bus.check('and not held', shell.fixture('state')['phase'] != 'held', shell.fixture('state'))
        shell.fixture('want')
        saver.held = None
        saver.invocation.return_value(GLib.Variant('(u)', (9,)))
        closed('withdrawn meanwhile, it ends once answered', saver.calls[0][1])
        bus.equal('after giving that cookie back', saver.calls[1:], [('UnInhibit', saver.calls[0][1], (9,))])
        phase('never having been held', 'idle')


GROUP_FILES = ('Helpers/OwnedProcess.js', 'Helpers/OwnedProcessChild.qml', 'Helpers/OwnedProcessStatus.qml', 'Helpers/CommandGroup.js', 'Scripts/python/command-group.py')
GROUP_ENTRY = r'''
import QtQuick
import Quickshell
import Quickshell.Io
import "Helpers/CommandGroup.js" as CommandGroup
import "Helpers/OwnedProcess.js" as OwnedProcess

ShellRoot {
  id: root
  property var results: ({})
  property var commands: ({})
  property var owners: ({})
  Component { id: ownerFactory; QtObject {} }
  Component { id: builtFactory; Process { stdout: StdioCollector {} } }
  function record(name, result) { results[name] = (results[name] ?? []).concat([result]); }
  function group(name, argv) {
    owners[name] = ownerFactory.createObject(root);
    commands[name] = OwnedProcess.runGroup(owners[name], CommandGroup.command(Quickshell.shellDir, "end", argv), result => record(name, result));
  }
  Control {
    _commands: ({
      results: () => root.results,
      group: ([name, argv]) => root.group(name, argv),
      // Not a command group: they show what the helper itself does with stdin.
      empty: ([name, argv]) => { OwnedProcess.run(root, argv, "", result => root.record(name, result)); },
      none: ([name, argv]) => { OwnedProcess.run(root, argv, null, result => root.record(name, result)); },
      status: ([name, argv]) => { OwnedProcess.runStatus(root, argv, result => root.record(name, result)); },
      built: ([name, argv]) => { OwnedProcess.runBuilt(() => builtFactory.createObject(root, {command: argv}), result => root.record(name, result)); },
      bare: ([name, argv]) => { root.commands[name] = OwnedProcess.runGroup(root, argv, result => root.record(name, result)); },
      stdin: name => root.commands[name].stdinEnabled,
      stop: name => OwnedProcess.stop(root.commands[name]),
      groupAndStop: ([name, argv]) => { root.group(name, argv); OwnedProcess.stop(root.commands[name]); },
      destroyOwner: name => root.owners[name].destroy()
    })
  }
}
'''
# A command with a job in the background, one that has a group of its own, and
# itself. Each writes down who it is; the last line says that all are there.
FAMILY = '''sleep 300 & echo $! >> "$1"
timeout 300 sleep 300 & echo $! >> "$1"
echo $$ >> "$1"; echo up >> "$1"
wait'''


def start_time(pid):
    """When this process started, or None if it is gone or only waits to be reaped."""
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None if fields[0] in 'ZX' else fields[19]


def family(shell, work, name, start='group'):
    """Start FAMILY as name, and return its running processes as {pid: start time}."""
    path = work / (name + '.pids')
    shell.fixture(start, [name, ['sh', '-c', FAMILY, 'sh', str(path)]])
    bus.wait(lambda: path.exists() and path.read_text().endswith('up\n'))
    pids = path.read_text().split()[:-1]
    running = {pid: start_time(pid) for pid in pids}
    bus.check(name + ': the command and its jobs run', len(running) == 3 and all(running.values()), running)
    return running


def check_gone(name, running):
    bus.check(name, bus.wait(lambda: not any(start and start_time(pid) == start for pid, start in running.items()), 20),
              {pid: start_time(pid) for pid in running})


def group(work):
    with bus.Shell(work) as shell:
        def results(name):
            return shell.fixture('results').get(name, [])

        shell.fixture('group', ['result', ['sh', '-c', 'printf "%s|" "$@"; printf wrong >&2; exit 3', 'sh', 'a b', '$HOME "é"', '']])
        bus.wait(lambda: results('result'))
        bus.equal('arguments, output and exit code arrive', results('result'), [
            {'success': False, 'error': 'Child failed (exit 3, status 0)', 'exitCode': 3, 'exitStatus': 0,
             'stdout': 'a b|$HOME "é"||', 'stderr': 'wrong'}])
        shell.fixture('group', ['success', ['sh', '-c', 'echo fine']])
        bus.wait(lambda: results('success'))
        bus.equal('so does a success', [(row['success'], row['stdout']) for row in results('success')], [(True, 'fine\n')])
        shell.fixture('group', ['missing', ['/nonexistent/command']])
        bus.wait(lambda: results('missing'))
        bus.equal('a command that is not there fails', [(row['success'], row['exitCode']) for row in results('missing')], [(False, 127)])
        bus.equal('each once, also after the others', len(results('result')), 1)

        # Each reads until its input ends, so none of them would end while that stays open.
        for how, output in (('none', 'end\n'), ('status', ''), ('built', 'end\n')):
            shell.fixture(how, [how, ['sh', '-c', 'cat; echo end']])
            bus.wait(lambda: results(how))
            bus.equal(f'without input the command reads its end: {how}', [(row['success'], row['stdout']) for row in results(how)], [(True, output)])

        # `cat` ends when its stdin does. The second one starts later and is the clock.
        shell.fixture('bare', ['open', ['cat']])
        shell.fixture('empty', ['closed', ['cat']])
        bus.wait(lambda: results('closed'))
        bus.equal('an empty input is an end of stdin for run()', [row['success'] for row in results('closed')], [True])
        bus.equal('and runGroup() keeps stdin open', (shell.fixture('stdin', 'open'), results('open')), (True, []))
        shell.fixture('stop', 'open')
        bus.wait(lambda: results('open'))
        bus.equal('until it is stopped', [row['success'] for row in results('open')], [False])


def group_stop(work):
    with bus.Shell(work) as shell:
        def results(name):
            return shell.fixture('results').get(name, [])

        running = family(shell, work, 'stopped')
        other = family(shell, work, 'other')
        shell.fixture('stop', 'stopped')
        check_gone('stop() ends the command and its jobs', running)
        bus.wait(lambda: results('stopped'))
        bus.equal('its caller hears of it once, as a failure', [row['success'] for row in results('stopped')], [False])
        bus.check('another command goes on', all(start_time(pid) == start for pid, start in other.items()) and not results('other'))

        marker = str(work / 'at once')
        shell.fixture('groupAndStop', ['at-once', ['sh', '-c', 'sleep 300 & wait', marker]])
        def left():
            return [entry.name for entry in Path('/proc').iterdir() if entry.name.isdigit() and entry.name != str(os.getpid())
                    and marker.encode() in read_command(entry) and start_time(entry.name)]
        bus.check('stopped in the same moment, nothing stays', bus.wait(lambda: not left(), 20), left())
        shell.fixture('stop', 'other')
        check_gone('the other one can be stopped later', other)
        bus.wait(lambda: results('other'))
        bus.check('and nobody is told twice', len(results('other')) == len(results('stopped')) == 1 and len(results('at-once')) <= 1
                  and not any(row['success'] for row in results('at-once')), shell.fixture('results'))


def read_command(entry):
    try:
        return (entry / 'cmdline').read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return b''


def group_owner(work):
    with bus.Shell(work) as shell:
        running = family(shell, work, 'owned')
        other = family(shell, work, 'other')
        shell.fixture('destroyOwner', 'owned')
        check_gone('the command and its jobs end with their parent', running)
        bus.equal('and nobody is told', shell.fixture('results'), {})
        bus.check('a command of another parent goes on', all(start_time(pid) == start for pid, start in other.items()))
        os.kill(shell.child.pid, signal.SIGKILL)
        check_gone('it ends with a shell that is killed', other)


# One for each contract of RUN_APART: what drives it, the files it needs, and its shell.
DRIVERS = {'bus-lease': (lease, FILES, ENTRY), 'group': (group, GROUP_FILES, GROUP_ENTRY),
           'group-stop': (group_stop, GROUP_FILES, GROUP_ENTRY), 'group-owner': (group_owner, GROUP_FILES, GROUP_ENTRY)}


def catalog(source):
    """The current tree passes, and each kind of drift is named."""
    rows = json.loads((source / CATALOG).read_text())
    importers = discover(source)
    path = rows[0]['path']
    row = copy.deepcopy(rows[0])

    def changed(**values):
        return [dict(row, **values), *rows[1:]]
    outcomes = [('current tree', problems_in(source), [])]
    for name, found, listed, expected in (
            ('new importer', dict(importers, **{'New.qml': ['run']}), rows, ['importer without contracts: New.qml']),
            ('removed importer', {key: value for key, value in importers.items() if key != path}, rows, [f'no longer an importer: {path}']),
            ('listed twice', importers, [*rows, row], [f'listed twice: {path}']),
            ('unknown contract', importers, changed(contracts=[*row['contracts'], 'magic']), [f'unknown contract: {path}: magic']),
            ('no contracts', importers, changed(contracts=[]), [f'contracts do not match the calls: {path}']),
            ('another call', dict(importers, **{path: ['open']}), rows, [f"calls changed: {path}: {row['calls']} -> ['open']"])):
        outcomes.append((name, catalog_problems(found, listed), expected))
    outcomes.append(('every contract that is run apart has a driver', sorted(DRIVERS), sorted(RUN_APART)))
    with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as folder:
        text = 'import "OwnedProcess.js" as OwnedProcess\nItem { function f() { OwnedProcess.launch(OwnedProcess.exitCode(1)); } }\n'
        Path(folder, 'New.qml').write_text(text)
        found = discover(folder)
        outcomes.append(('a helper function nobody listed is seen', found, {'New.qml': ['launch']}))
        outcomes.append(('and has no contract', catalog_problems(found, [dict(path='New.qml', calls=['launch'], contracts=['arguments'])]),
                         ['contracts do not match the calls: New.qml']))
    for name, actual, expected in outcomes:
        print(('PASS ' if actual == expected else 'FAIL ') + 'catalog: ' + name + ('' if actual == expected else f' {actual}'), flush=True)
    return all(actual == expected for _, actual, expected in outcomes)


if __name__ == '__main__':
    if not bus.main({name: driver for name, (driver, _, _) in DRIVERS.items()}):
        tree = arguments(__doc__)
        finish([catalog(tree), *[bus.run_driver(name, tree, files, {}, entry, __file__) for name, (_, files, entry) in DRIVERS.items()]])
