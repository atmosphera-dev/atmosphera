#!/usr/bin/env python3
"""Terminal definitions with bad records, and the open shortcut editor that offers them.

VM only: run inside the guest's Wayland session, with TMPDIR on its disk.
"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugin_core_probe import put_json, run_probe
from service_fixture import ROOT, probe, service_fixture, singleton


SERVICE_PROBE = probe('''
    function load(): void { TerminalRegistry.init(); }
    function state(): string {
      return JSON.stringify({
        "count": Object.keys(TerminalRegistry.terminals).length,
        "installed": TerminalRegistry.getInstalledTerminals()
      });
    }
    function terminal(id: string): string {
      TerminalRegistry.defaultRunArgs(id).push("changed by a caller");
      return JSON.stringify([TerminalRegistry.hasTerminal(id), TerminalRegistry.defaultRunArgs(id), TerminalRegistry.workingDirectoryArg(id)]);
    }
''', 'import qs.Services.UI')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const good = {"name": "A", "runArgs": ["-e", ""]};
      for (const [record, wrong] of [[good, ""], [{"name": "A", "runArgs": [], "exec": "a", "workingDirectoryArg": "", "more": 1}, ""],
             [null, "not a record"], [[], "not a record"], ["A", "not a record"], [{}, ""], [{"name": ""}, ""], [{"name": null}, "name"],
             [{"name": 5, "runArgs": []}, "name"], [{"runArgs": null}, "runArgs"], [{"name": "A", "runArgs": "-e"}, "runArgs"],
             [{"name": "A", "runArgs": [1]}, "runArgs"], [Object.assign({"workingDirectoryArg": null}, good), "workingDirectoryArg"],
             [Object.assign({"exec": 1}, good), "exec"]])
        same("problem of " + JSON.stringify(record), Terminals.problem(record), wrong);
      for (const text of ["", " ", null])
        same("no file", Terminals.read(text), {"entries": [], "problems": []});
      same("broken file", Terminals.read("{").problems, ["not valid JSON"]);
      for (const text of ["[]", "null", "5"])
        same("wrong file", Terminals.read(text).problems, ["not an object"]);
      const mixed = Terminals.read(JSON.stringify({"a": good, "b": null, "": good}));
      same("good records stay", mixed.entries, [["a", good]]);
      same("each bad one is counted", mixed.problems, ["not a record", "empty id"]);
      const odd = Terminals.merge([[["a", good]], [["__proto__", good], ["a", {"name": "New", "runArgs": []}]]]);
      same("later sources win, any id works", Object.keys(odd).sort(), ["__proto__", "a"]);
      same("names", Terminals.installed(odd, () => true).map(row => row.name), ["A", "New"]);
      same("only installed ones", Terminals.installed(odd, id => id === "a"), [{"id": "a", "name": "New"}]);
      const bare = Terminals.merge([[["b", {}], ["c", {"name": ""}]]]);
      same("the id stands in for a name", Terminals.installed(bare, () => true), [{"id": "b", "name": "b"}, {"id": "c", "name": "c"}]);
      same("no run flags", Terminals.runArgs(bare, "b"), []);
      same("inherited names are not terminals", ["constructor", "toString", "", undefined].map(id => Terminals.has(odd, id)), [false, false, false, false]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/TerminalRegistryData.js" as Terminals')


def desktop_file(name):
    return f'[Desktop Entry]\nType=Application\nName={name}\nExec=true\n'


class TerminalRegistry(unittest.TestCase):
    def fixture(self):
        context = service_fixture('terminals')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return fixture

    def started(self, user, installed):
        fixture = self.fixture()
        fixture.copy('Services/UI/TerminalRegistry.qml', 'Assets/terminals.json')
        fixture.write('Commons/Settings.qml', singleton('property string configDir: Quickshell.env("WORK") + "/"',
                                                        'import QtQuick\nimport Quickshell'))
        (fixture.work / 'terminals.json').write_text(user)
        apps = fixture.work / 'data/applications'
        apps.mkdir(parents=True)
        for terminal in installed:
            (apps / f'{terminal}.desktop').write_text(desktop_file('A desktop file'))
        environment = patch.dict(os.environ, XDG_DATA_HOME=str(apps.parent), XDG_DATA_DIRS='/nonexistent')
        environment.start()
        self.addCleanup(environment.stop)
        fixture.start(SERVICE_PROBE)
        fixture.call('load')
        return fixture

    def test_a_bad_record_costs_only_itself(self):
        bundled = json.loads((ROOT / 'Assets/terminals.json').read_text())
        user = {'kitty': {'name': 7, 'runArgs': []}, 'foot': {'name': 'Zebra', 'runArgs': 'none'}, 'broken': None,
                'bare.terminal': {}, 'own.terminal': {'name': 'aardvark', 'runArgs': ['run'], 'workingDirectoryArg': '--in'},
                'xterm': {'name': 'my xterm', 'runArgs': ['-x']}}
        fixture = self.started(json.dumps(user), ['kitty', 'foot', 'broken', 'bare.terminal', 'own.terminal', 'xterm'])
        installed = [{'id': 'own.terminal', 'name': 'aardvark'}, {'id': 'bare.terminal', 'name': 'bare.terminal'}, {'id': 'foot', 'name': 'foot'},
                     {'id': 'kitty', 'name': 'kitty'}, {'id': 'xterm', 'name': 'my xterm'}]
        fixture.wait(lambda: fixture.state()['installed'], 'the installed terminals are found')
        self.assertEqual(fixture.state(), {'count': len(bundled) + 2, 'installed': installed})
        self.assertEqual(json.loads(fixture.call('terminal', 'own.terminal')), [True, ['run'], '--in'])
        self.assertEqual(json.loads(fixture.call('terminal', 'xterm')), [True, ['-x'], ''])
        self.assertEqual(json.loads(fixture.call('terminal', 'foot')),
                         [True, bundled['foot']['runArgs'], bundled['foot']['workingDirectoryArg']])
        self.assertEqual(json.loads(fixture.call('terminal', 'bare.terminal')), [True, [], ''])
        self.assertEqual(json.loads(fixture.call('terminal', 'constructor')), [False, [], ''])

    def test_an_unusable_file_leaves_the_bundled_terminals(self):
        count = len(json.loads((ROOT / 'Assets/terminals.json').read_text()))
        for text in ('{', '["kitty"]'):
            with self.subTest(text=text):
                fixture = self.started(text, ['kitty'])
                fixture.wait(lambda: fixture.state()['installed'], 'the installed terminal is found')
                self.assertEqual(fixture.state(), {'count': count, 'installed': [{'id': 'kitty', 'name': 'kitty'}]})

    def test_the_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])


class ShortcutEditor(unittest.TestCase):
    def test_the_open_editor_follows_installed_terminals(self):
        with TemporaryDirectory(prefix='te-', dir=os.environ['TMPDIR']) as scratch:
            work = Path(scratch)
            apps, spare, config, output = work / 'data/applications', work / 'spare', work / 'config', work / 'output'
            for folder in (apps, spare, config, output):
                folder.mkdir(parents=True)
            put_json(config / 'settings.json', {})
            put_json(config / 'terminals.json', {
                'fixture.one': {'name': 'Fixture One', 'runArgs': ['-e'], 'workingDirectoryArg': '--dir'},
                'fixture.two': {'name': 'Fixture Two', 'runArgs': []},
                'fixture.bad': {'name': None, 'runArgs': []}})
            for folder, names in ((apps, ('one', 'bad')), (spare, ('two',))):
                for name in names:
                    (folder / f'fixture.{name}.desktop').write_text(desktop_file(name))
            sockets = list(Path(f'/run/user/{os.getuid()}').glob('niri.*.sock'))
            env = {'XDG_DATA_HOME': str(apps.parent), 'TERMINAL_APPS': str(apps), 'TERMINAL_SPARE': str(spare),
                   'NIRI_SOCKET': str(sockets[0]) if sockets else ''}
            _, log = run_probe(ROOT, work, output, 'terminal-editor.qml', env, config=config)
            self.assertIn('TERMINAL_EDITOR|', log)
            results = json.loads(log.split('TERMINAL_EDITOR|', 1)[1].split('|END', 1)[0])
            self.assertEqual({name for name, passed in results.items() if not passed}, set(), log[-4000:])
            self.assertEqual(len(results), 4, results)


if __name__ == '__main__':
    unittest.main()
