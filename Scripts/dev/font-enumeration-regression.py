#!/usr/bin/env python3
"""The font lists, over a controlled fc-list."""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from service_fixture import probe, service_fixture


SERVICE = 'Services/System/FontService.qml'
DEFAULTS = ['panels.indicator.system-default']
ALL = 'constructor\nAtlas\nAlpha,Alpha Light\nBeta Mono\nBookish\nAlpha\n'
MONO = 'Bookish\n'
LISTED = DEFAULTS + ['Alpha', 'Alpha Light', 'Atlas', 'Beta Mono', 'Bookish', 'constructor']
LISTED_MONO = DEFAULTS + ['Beta Mono', 'Bookish']
# Each run is noted, then waits for the test to say how it ends.
FC_LIST = '''#!/bin/bash
part=all; [ "$1" = :mono ] && part=mono
echo "$part" >> "$WORK/runs"
turn=$(grep -cx "$part" "$WORK/runs")
until [ -e "$WORK/$part-$turn" ]; do
  [ -d "$WORK" ] || exit 1
  sleep 0.02
done
read -r code < "$WORK/$part-$turn"
tail -n +2 "$WORK/$part-$turn"
exit "$code"
'''
SERVICE_PROBE = probe('''
    function start(): void { FontService.init(); }
    function load(): void { FontService.loadFontsViaFcList(); }
    function state(): string {
      return JSON.stringify({
        "loading": FontService.isLoading,
        "loaded": FontService.fontsLoaded,
        "all": probe.names(all),
        "mono": probe.names(mono)
      });
    }
''', 'import QtQml\nimport qs.Services.System', '''
  // What a font picker shows for each list.
  component Rows: Instantiator {
    delegate: QtObject { required property string name }
  }
  Rows { id: all; model: FontService.availableFonts }
  Rows { id: mono; model: FontService.monospaceFonts }
  function names(rows) { return Array.from({"length": rows.count}, (_, i) => rows.objectAt(i).name); }
''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      same("families", Array.from(Fonts.families(" A , B\\n\\nA\\n__proto__,\\n")), ["A", "B", "__proto__"]);
      const listed = Fonts.choices("b\\na Mono\\nc\\n", "c\\nmissing\\n");
      same("sorted", listed.all.map(font => font.key), ["a Mono", "b", "c"]);
      same("mono by list or by name", listed.mono, [{"key": "a Mono", "name": "a Mono"}, {"key": "c", "name": "c"}]);
      same("nothing listed", Fonts.choices("", ""), {"all": [], "mono": []});
      const ends = [];
      const settle = Fonts.attempt((all, mono) => ends.push([all, mono]));
      settle("mono", 1);
      settle("mono", 2);
      same("waits for both", ends, []);
      settle("all", 3);
      settle("all", 4);
      same("ends once with the first answers", ends, [[3, 1]]);
      const good = {"success": true, "stderr": "warning", "error": ""};
      same("no failure", Fonts.failure(good, good), "");
      same("program's own reason", Fonts.failure(good, {"success": false, "stderr": "why\\n", "error": "exit 1"}), "why");
      same("exit reason", Fonts.failure({"success": false, "stderr": "", "error": "exit 1"}, good), "exit 1");
      same("retries", [0, 250, 16000, 30000].map(Fonts.nextRetry), [250, 500, 30000, 30000]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/FontEnumeration.js" as Fonts')


class FontEnumeration(unittest.TestCase):
    def fixture(self):
        context = service_fixture('fonts')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return fixture

    def started(self, program=True):
        self.shell = fixture = self.fixture()
        fixture.copy(SERVICE)
        if program:
            fixture.program('fc-list', FC_LIST)
        else:
            self.hide('fc-list')
        fixture.start(SERVICE_PROBE)

    def hide(self, program):
        """Offer every program of this system except one."""
        tools = self.shell.work / 'tools'
        tools.mkdir()
        for folder in os.environ['PATH'].split(':'):
            for path in Path(folder).iterdir() if Path(folder).is_dir() else ():
                if path.name != program and not (tools / path.name).is_symlink():
                    (tools / path.name).symlink_to(path)
        path = patch.dict(os.environ, PATH=str(tools))
        path.start()
        self.addCleanup(path.stop)

    def runs(self, part):
        return self.shell.lines('runs').count(part)

    def finish(self, part, turn, code=0, text=''):
        self.shell.wait(lambda: self.runs(part) >= turn, f'{part} listing {turn} runs')
        staged = self.shell.work / 'staged'
        staged.write_text(f'{code}\n{text}')
        staged.rename(self.shell.work / f'{part}-{turn}')

    def assert_state(self, **expected):
        self.assertEqual({key: value for key, value in self.shell.state().items() if key in expected}, expected)

    def test_both_lists_appear_together(self):
        self.started()
        self.assert_state(loading=False, loaded=False, all=DEFAULTS, mono=DEFAULTS)
        self.shell.call('start')
        self.finish('all', 1, text=ALL)
        self.shell.wait(lambda: self.runs('mono') == 1, 'the second listing runs')
        self.assert_state(loading=True, loaded=False, all=DEFAULTS, mono=DEFAULTS)
        self.finish('mono', 1, text=MONO)
        self.shell.wait(lambda: self.shell.state()['loaded'], 'fonts are loaded')
        self.assert_state(loading=False, all=LISTED, mono=LISTED_MONO)
        self.shell.call('start')
        self.assertEqual(self.shell.lines('runs').count('all'), 1)

    def test_a_failure_settles_and_the_next_try_succeeds(self):
        self.started()
        self.shell.call('start')
        self.finish('all', 1, code=1, text='Half\n')
        self.finish('mono', 1, text=MONO)
        # The retry starts by itself; its first listing is held here.
        self.shell.wait(lambda: self.runs('all') == 2, 'the listing is tried again')
        self.assert_state(loaded=False, all=DEFAULTS, mono=DEFAULTS)
        self.finish('all', 2, text=ALL)
        self.finish('mono', 2, text=MONO)
        self.shell.wait(lambda: self.shell.state()['loaded'], 'fonts are loaded')
        self.assert_state(loading=False, all=LISTED, mono=LISTED_MONO)

    def test_a_program_that_cannot_start_can_appear_later(self):
        self.started(program=False)
        self.shell.call('start')
        self.shell.wait(lambda: not self.shell.state()['loading'], 'the failed start settles')
        self.assert_state(loaded=False, all=DEFAULTS, mono=DEFAULTS)
        self.shell.program('fc-list', FC_LIST)
        self.finish('all', 1, text=ALL)
        self.finish('mono', 1, text=MONO)
        self.shell.wait(lambda: self.shell.state()['loaded'], 'fonts are loaded')
        self.assert_state(loading=False, all=LISTED, mono=LISTED_MONO)

    def test_a_failed_reload_keeps_the_fonts(self):
        self.started()
        self.shell.call('start')
        self.finish('all', 1, text=ALL)
        self.finish('mono', 1, text=MONO)
        self.shell.wait(lambda: self.shell.state()['loaded'], 'fonts are loaded')
        self.shell.call('load')
        self.shell.call('load')
        self.finish('all', 2, text='Other\n')
        self.finish('mono', 2, code=1)
        self.shell.wait(lambda: self.runs('all') == 3, 'the listing is tried again')
        self.assert_state(loaded=True, all=LISTED, mono=LISTED_MONO)

    def test_the_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])


if __name__ == '__main__':
    unittest.main()
