#!/usr/bin/env python3
"""Program checks and client detection, with the checks held at chosen points."""
import json
import unittest

from service_fixture import probe, service_fixture, singleton


SETTINGS = '''property QtObject data: QtObject {
  property QtObject nightLight: QtObject { property bool enabled: true }
}'''
REGISTRY = '''property var discordClients: [{"name": "vesktop", "configPath": "~/.config/vesktop"}, {"name": "odd", "configPath": "~/.config/it's $HOME; odd"}]
property var codeClients: [{"name": "code", "configPath": "~/.vscode"}]
property var emacsClients: [{"name": "doom", "path": "~/.config/doom"}]'''
# Stands in for the shell. A held step waits until its file is gone.
SHELL = '''#!/bin/bash
real=/bin/sh
[ -x "$real" ] || real=/usr/bin/sh
case "$2" in
  "command -v "*) step=${2#command -v } ;;
  *) step=detect ;;
esac
echo "$step" >> "$WORK/steps"
# The answer is decided when the check starts, as for a slow program lookup.
if [ -e "$WORK/missing-$step" ]; then answer=1; else answer=0; fi
while [ -e "$WORK/hold-$step" ]; do sleep 0.02; done
[ "$step" = detect ] && exec "$real" "$@"
exit $answer
'''
PROBE = probe('''
    function all(): void { ProgramCheckerService.checkAllPrograms(); }
    function one(name: string): void { ProgramCheckerService.checkProgram(name); }
    function code(clients: string): void { TemplateRegistry.codeClients = JSON.parse(clients); }
    function state(): string {
      const service = ProgramCheckerService;
      return JSON.stringify({
        "bluetoothctl": service.bluetoothctlAvailable,
        "wlsunset": service.wlsunsetAvailable,
        "calendar": service.gnomeCalendarAvailable,
        "wtype": service.wtypeAvailable,
        "python3": service.pythonAvailable,
        "nightLight": Settings.data.nightLight.enabled,
        "rounds": probe.rounds,
        "discord": service.availableDiscordClients.map(client => client.name),
        "code": service.availableCodeClients.map(client => client.name)
      });
    }
''', 'import qs.Commons\nimport qs.Services.System\nimport qs.Services.Theming', '''
  property int rounds: 0
  Connections {
    target: ProgramCheckerService
    function onChecksCompleted() { probe.rounds++; }
  }
''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      let held = [];
      let log = [];
      const checks = Checks.create((command, done) => held.push({"command": command[0], "done": done}), (name, ok) => log.push([name, ok]), () => log.push("finished"));
      const end = ok => held.shift().done(ok);
      checks.all({"a": ["x"], "b": ["y"]});
      same("one at a time", held.map(check => check.command), ["x"]);
      const late = held[0].done;
      end(true);
      late(false);
      end(false);
      same("a round", log, [["a", true], ["b", false], "finished"]);
      log = [];
      checks.all({"a": ["x"], "b": ["y"]});
      end(true);
      checks.all({"a": ["x"], "b": ["y"]});
      checks.all({"a": ["x"], "b": ["y"]});
      same("the running check ends first", held.length, 1);
      end(true);
      same("its result does not count", log, [["a", true]]);
      end(false);
      end(true);
      same("one completion for the newest round", log, [["a", true], ["a", false], ["b", true], "finished"]);
      log = [];
      checks.one("b", ["y"]);
      checks.one("a", ["x"]);
      checks.one("a", ["x"]);
      end(true);
      end(true);
      same("single checks finish no round", [log, held.length], [[["b", true], ["a", true]], 0]);
      log = [];
      checks.one("a", ["x"]);
      checks.all({"b": ["y"]});
      end(true);
      end(true);
      same("a round replaces single checks", log, [["b", true], "finished"]);
      const rows = ["p", "q", "r"];
      same("rows by position", Checks.present(rows, "0\\n2\\n"), ["p", "r"]);
      same("none", Checks.present(rows, ""), []);
      same("unexpected output", ["3", "1\\n1", "x", "1 2"].map(text => Checks.present(rows, text).length), [0, 0, 0, 0]);
      same("home", ["~/a", "~", "/a", "~b"].map(path => Checks.expandHome(path, "/h")), ["/h/a", "/h", "/a", "~b"]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/ProgramCheckRun.js" as Checks')


class ProgramChecks(unittest.TestCase):
    def fixture(self):
        context = service_fixture('program-checks')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return fixture

    def prepared(self):
        fixture = self.fixture()
        fixture.copy('Services/System/ProgramCheckerService.qml')
        fixture.write('Commons/Settings.qml', singleton(SETTINGS))
        fixture.write('Services/Theming/TemplateRegistry.qml', singleton(REGISTRY))
        for name in ('.config/vesktop', ".config/it's $HOME; odd", '.vscode'):
            (fixture.work / name).mkdir(parents=True)
        fixture.program('sh', SHELL)
        return fixture

    def finished(self, fixture, rounds=1):
        return fixture.wait(lambda: (state := fixture.state())['rounds'] == rounds and state['code'] and state, f'round {rounds}')

    def test_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])

    def test_a_new_round_keeps_results_apart(self):
        fixture = self.prepared()
        (fixture.work / 'missing-bluetoothctl').touch()
        hold = fixture.work / 'hold-bluetoothctl'
        hold.touch()
        fixture.start(PROBE)
        fixture.state()
        fixture.wait(lambda: fixture.lines('steps') == ['bluetoothctl'], 'the held check')
        (fixture.work / 'missing-bluetoothctl').unlink()
        (fixture.work / 'missing-wtype').touch()
        fixture.call('all')
        hold.unlink()
        state = self.finished(fixture)
        self.assertEqual([state[name] for name in ('bluetoothctl', 'wlsunset', 'calendar', 'wtype', 'python3')],
                         [True, True, True, False, True])
        self.assertTrue(state['nightLight'])
        self.assertEqual(len([step for step in fixture.lines('steps') if step != 'detect']), 6)

    def test_an_old_result_does_not_turn_night_light_off(self):
        fixture = self.prepared()
        fixture.start(PROBE)
        self.finished(fixture)
        # The new round's first check is bluetoothctl. The old missing wlsunset
        # must not be taken for it, nor for anything else.
        (fixture.work / 'missing-wlsunset').touch()
        hold = fixture.work / 'hold-wlsunset'
        hold.touch()
        fixture.call('one', 'wlsunsetAvailable')
        fixture.wait(lambda: fixture.lines('steps')[-1] == 'wlsunset' and len(fixture.lines('steps')) > 8, 'the held check')
        (fixture.work / 'missing-wlsunset').unlink()
        fixture.call('all')
        hold.unlink()
        state = self.finished(fixture, 2)
        self.assertTrue(state['bluetoothctl'] and state['wlsunset'] and state['nightLight'])

    def test_detection_uses_the_newest_client_list(self):
        fixture = self.prepared()
        hold = fixture.work / 'hold-detect'
        hold.touch()
        fixture.start(PROBE)
        fixture.wait(lambda: fixture.state()['rounds'] == 1, 'the checks')
        fixture.call('code', json.dumps([{'name': 'codium', 'configPath': '~/.vscode'}]))
        hold.unlink()
        state = self.finished(fixture)
        self.assertEqual(state['code'], ['codium'])
        fixture.wait(lambda: fixture.state()['discord'] == ['vesktop', 'odd'], 'a path with shell characters')


if __name__ == '__main__':
    unittest.main()
