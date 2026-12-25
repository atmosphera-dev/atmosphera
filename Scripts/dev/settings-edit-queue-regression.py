#!/usr/bin/env python3
"""Changes asked for while an earlier one is still being saved, VM only.

Runs the real settings owner on real files. Both changes of a case are made in one
call, so the second always arrives before the first has settled.
"""
import json
import os
import unittest

from service_fixture import probe, service_fixture

UNITS = '''
    function units(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const moved = (name, edits, lists, expected, copied) => {
        let result;
        try {
          result = Queue.moveEdits(edits, lists, at => at === undefined ? 0 : at.list, (from, to) => copied === from + ">" + to);
        } catch (error) {
          result = error.message;
        }
        same(name, result, expected);
      };
      const one = [{shown: 2, grown: 1}];
      moved("a row keeps its index", [{op: "set", index: 1}], one, [{op: "set", index: 1}]);
      moved("a new row goes to the new end", [{op: "insert", index: 2}, {op: "set", index: 2}], one,
            [{op: "insert", index: 3}, {op: "set", index: 3}]);
      moved("a row in between stays in between", [{op: "insert", index: 1}, {op: "set", index: 2}], one,
            [{op: "insert", index: 1}, {op: "set", index: 2}]);
      moved("removed first, then added at the end", [{op: "remove", index: 0}, {op: "insert", index: 1}], one,
            [{op: "remove", index: 0}, {op: "insert", index: 2}]);
      moved("moved to the end", [{op: "move", index: 0, to: 1}], one, [{op: "move", index: 0, to: 2}]);
      moved("a row that was not shown", [{op: "remove", index: 2}], one, "list-edit-operation");
      moved("unchanged lists change nothing", [{op: "insert", index: 2}, {op: "move", index: 0, to: 2}], [{shown: 2, grown: 0}],
            [{op: "insert", index: 2}, {op: "move", index: 0, to: 2}]);
      moved("to the end of another list", [{op: "transfer", from: {list: 0, index: 0}, to: {list: 1, index: 1}}, {op: "set", index: 1, at: {list: 1}}],
            [{shown: 2, grown: 0}, {shown: 1, grown: 2}],
            [{op: "transfer", from: {list: 0, index: 0}, to: {list: 1, index: 3}}, {op: "set", index: 3, at: {list: 1}}]);
      const copy = {op: "copy", from: {list: 1}, to: {list: 0}};
      moved("a copy that still has to be made", [copy, {op: "set", index: 1}], [{shown: 0, grown: 0}, {shown: 2, grown: 0}],
            [copy, {op: "set", index: 1}], "");
      moved("a copy an earlier edit has made", [copy, {op: "insert", index: 2}], [{shown: 0, grown: 3}, {shown: 2, grown: 0}],
            [{op: "insert", index: 3}], "1>0");
      moved("a copy that has lost rows since", [copy], [{shown: 0, grown: 1}, {shown: 2, grown: 0}], "list-edit-conflict", "1>0");

      const rows = [{name: "A", enabled: true}, {name: "B", density: "x", enabled: true}];
      same("a known monitor", Screens.setField(rows, "B", "density", "y"), [{op: "set", index: 1, field: "density", value: "y"}]);
      same("a new monitor", Screens.setField(rows, "C", "density", "y"), [{op: "insert", index: 2, value: {name: "C", density: "y"}}]);
      same("one of several fields", Screens.clearField(rows, "B", "density"), [{op: "unset", index: 1, field: "density"}]);
      same("the last field", Screens.clearField(rows, "A", "enabled"), [{op: "remove", index: 0}]);
      same("the whole record", Screens.clearField(rows, "B"), [{op: "remove", index: 1}]);
      same("nothing to clear", Screens.clearField(rows, "C", "density"), []);

      for (const output of ["eDP-1", "global", "output:global", "output:", "DP 1"]) {
        const list = BarLists.ownList(output);
        same("the list of " + output, [list === BarLists.SHARED, BarLists.outputOf(list)], [false, output]);
      }
      same("an ordinary name stays as it is", BarLists.ownList("eDP-1"), "eDP-1");

      const busy = {a: true, b: false};
      const store = {ready: true, info: path => path[0]};
      const later = [];
      const order = [];
      const queue = Queue.create(store, name => !busy[name], callback => later.push(callback), () => {});
      const pass = () => { while (later.length) later.shift()(); };
      queue.whenSettled([["a"]], ready => order.push("a1 " + ready));
      queue.whenSettled([["a"], ["b"]], ready => order.push("ab " + ready));
      queue.whenSettled([["b"]], ready => { order.push("b " + ready); busy.b = true; });
      queue.whenSettled([["c"]], ready => order.push("c " + ready));
      pass();
      same("only a free setting has its turn", order, ["c true"]);
      busy.a = false;
      queue.advance();
      same("never inside the completion itself", order, ["c true"]);
      pass();
      same("in the order asked", order, ["c true", "a1 true", "ab true", "b true"]);
      queue.whenSettled([["b"]], ready => order.push("last " + ready));
      pass();
      store.ready = false;
      queue.advance();
      pass();
      same("a closed store lets nothing wait", order[4], "last false");
      store.ready = true;
      queue.started([["c"]]);
      same("an edit without its result is on its way", [queue.pending([["c"]]), queue.pending([["d"]])], [true, false]);
      queue.whenSettled([["c"]], () => {
        same("rows kept", queue.rowsKept(["c"], "1", "3"), ["x"]);
        same("rows moved since", queue.rowsKept(["c"], "1", "4"), null);
        same("someone else's change", queue.rowsKept(["c"], "1", "9"), null);
        same("no change", queue.rowsKept(["c"], "7", "7"), []);
        order.push("checked");
      });
      queue.finished([["c"]], [
        {path: ["c"], from: "1", to: "2", kept: true, copies: ["x"]},
        {path: ["c"], from: "2", to: "3", kept: true, copies: []},
        {path: ["c"], from: "3", to: "4", kept: false, copies: []}
      ]);
      pass();
      same("the steps were looked up", order[5], "checked");
      return JSON.stringify(failures);
    }
'''

CASES = '''
    function seed(): void {
      Settings.data.bar.widgets.left = [{id: "Spacer"}, {id: "Spacer"}, {id: "Clock", tag: "clock"}];
      Settings.data.bar.widgets.center = [{id: "Volume", tag: "volume"}];
      Settings.data.bar.screenOverrides = [];
      probe.results = [];
    }
    function state(): string {
      const info = path => Settings.store.info(path);
      const paths = [["bar", "widgets", "left"], ["bar", "widgets", "center"], ["bar", "screenOverrides"], ["idle", "customCommands"]];
      return JSON.stringify({
        ready: Settings.isLoaded,
        settled: Settings.isLoaded && paths.every(path => info(path).latestInput === "0" || Lists.settled(info(path))),
        results: probe.results,
        left: Settings.data.bar.widgets.left,
        center: Settings.data.bar.widgets.center,
        screens: Settings.data.bar.screenOverrides,
        commands: Settings.data.idle.customCommands
      });
    }
    function save(): void {
      Settings.saveResult(result => probe.note("final", result));
    }
    function twoFields(): void {
      Settings.setScreenOverride("TEST-1", "position", "left");
      Settings.saveResult(result => probe.note("save", result));
      Settings.setScreenOverride("TEST-1", "density", "compact");
      Settings.setScreenOverride("TEST-1", "position", "right");
    }
    function setAndClear(): void {
      Settings.setScreenOverride("TEST-1", "position", "left");
      Settings.setScreenOverride("TEST-1", "density", "compact");
      Settings.clearScreenOverride("TEST-1", "position");
      Settings.clearScreenOverride("OTHER");
    }
    function twoWidgets(): void {
      for (const tag of ["first", "second"]) {
        const added = probe.editor();
        added.submit([{op: "insert", index: 3, value: {id: "Launcher", tag: tag}}], result => probe.note(tag, result));
      }
      const removed = probe.editor();
      removed.submit([{op: "remove", index: 2}], result => probe.note("remove", result));
    }
    function sameRowTwice(): void {
      for (const name of ["first", "second"])
        probe.editor().submit([{op: "remove", index: 0}], result => probe.note(name, result));
    }
    function otherWriter(): void {
      probe.editor().submit([{op: "set", index: 2, field: "tag", value: "mine"}], result => probe.note("first", result));
      const waiting = probe.editor();
      Settings.data.bar.widgets.left = [{id: "Volume", tag: "theirs"}];
      waiting.submit([{op: "remove", index: 0}], result => probe.note("second", result));
    }
    function shownRows(): void {
      probe.editor().submit([{op: "set", index: 2, field: "tag", value: "new"}], () => {});
      const dialog = probe.editor();
      dialog.submit([{op: "set", index: 2, field: "extra", value: true}], result => {
        probe.note("dialog", result);
        probe.results = probe.results.concat([{name: "row", row: dialog.initialValue[2], waited: dialog.waited}]);
      });
      dialog.submit([{op: "remove", index: 0}], result => probe.note("busy", result));
    }
    // What the monitor page does for a monitor that still shows the shared widgets.
    function ownWidgets(): void {
      const at = section => [{field: "name", equals: "TEST-1"}, {key: "widgets"}, {key: section}];
      for (const tag of ["first", "second"]) {
        const lists = Settings.createRecordListEditor(["bar", "screenOverrides"], at("left"), [
          {path: ["bar", "screenOverrides"], listAddress: at("center"), ensure: true},
          {path: ["bar", "widgets", "left"], listAddress: []},
          {path: ["bar", "widgets", "center"], listAddress: []}
        ], {ensure: true});
        lists.submit([
          {op: "copy", from: lists.target(2, false), to: lists.target()},
          {op: "copy", from: lists.target(3, false), to: lists.target(1)},
          {op: "set", index: 2, field: tag, value: true},
          {op: "insert", index: 3, value: {id: "Launcher", tag: tag}}
        ], result => probe.note(tag, result));
      }
    }
    function replacedLists(): void {
      const lists = first => ({left: [{id: first}, {id: "Clock"}], center: [], right: []});
      Settings.setScreenOverride("TEST-1", "widgets", lists("Volume"), () => Qt.callLater(() => {
        Settings.setScreenOverride("TEST-1", "widgets", lists("Launcher"));
        const waiting = Settings.createRecordListEditor(["bar", "screenOverrides"], [{index: 0}, {key: "widgets"}, {key: "left"}]);
        waiting.submit([{op: "remove", index: 0}], result => probe.note("second", result));
      }));
    }
    // One batch for a monitor's record and for the lists in it
    function recordAndList(): void {
      const lists = left => ({left: left, center: [], right: []});
      Settings.setScreenOverride("TEST-1", "widgets", lists([]), () => Qt.callLater(() => {
        const both = Settings.createRecordListEditor(["bar", "screenOverrides"], [], [
          {path: ["bar", "screenOverrides"], listAddress: [{index: 0}, {key: "widgets"}, {key: "left"}]}
        ]);
        both.submit([
          {op: "set", index: 0, field: "widgets", value: lists([{id: "Volume"}, {id: "Clock"}])},
          {op: "remove", index: 0, at: both.target(1)}
        ], result => {
          probe.note("inside", result);
          both.submit([{op: "remove", index: 9, at: both.target(1)}], refused => probe.note("range", refused));
        });
      }));
    }
    function unusedList(): void {
      Settings.setScreenOverride("TEST-1", "widgets", {left: [{id: "Volume"}], center: [], right: []}, () => Qt.callLater(() => {
        const lists = Settings.createRecordListEditor(["bar", "widgets", "left"], [], [
          {path: ["bar", "screenOverrides"], listAddress: [{index: 0}, {key: "widgets"}, {key: "left"}]}
        ]);
        Settings.clearScreenOverride("TEST-1", "", () => lists.submit([{op: "remove", index: 0}], result => probe.note("other", result)));
      }));
    }
    function closedEditor(): void {
      Settings.setScreenOverride("TEST-1", "position", "left");
      probe.editor().submit([{op: "set", index: 2, field: "tag", value: "one"}], result => probe.note("first", result));
      const dialog = probe.editor();
      dialog.submit([{op: "set", index: 2, field: "extra", value: true}], result => probe.note("dialog", result));
      dialog.detach();
    }
    function command(): void {
      Settings.data.idle.customCommands = "[1]";
      const draft = Settings.createEditor("idle.customCommands");
      probe.results = probe.results.concat([{name: "shown", value: draft?.initialValue ?? null}]);
      draft?.apply("[1,2]", result => probe.note("draft", result));
      const late = Settings.createEditor("idle.customCommands");
      late?.apply("[4]", result => probe.note("late", result));
    }
'''


class SettingsEditQueue(unittest.TestCase):
    def setUp(self):
        for name in [name for name in os.environ if name.startswith('ATMOSPHERA_') or name in ('XDG_CONFIG_HOME', 'XDG_STATE_HOME')]:
            self.addCleanup(os.environ.__setitem__, name, os.environ.pop(name))

    def shell(self, fixture, body, imports):
        fixture.real_settings()
        fixture.start(probe(body, 'import qs.Commons\n' + imports, '''
  property var results: []
  function editor() {
    return Settings.createRecordListEditor(["bar", "widgets", "left"], []);
  }
  function note(name, result) {
    results = results.concat([{name: name, status: result.status, refresh: result.refreshState ?? "", code: result.error?.code ?? ""}]);
  }
'''))

    def test_units(self):
        with service_fixture('edit-queue') as fixture:
            self.shell(fixture, UNITS, 'import "Helpers/SettingsEditQueue.js" as Queue\nimport "Helpers/ScreenOverrideEdits.js" as Screens\nimport "Helpers/BarLists.js" as BarLists')
            self.assertEqual(json.loads(fixture.call('units')), [])

    def run_case(self, name, done):
        """Returns the state shown at the end and the file after a save."""
        with service_fixture('edit-queue') as fixture:
            self.shell(fixture, CASES, 'import "Helpers/SettingsListCommands.js" as Lists')
            fixture.wait(lambda: fixture.state()['ready'], 'settings loaded')
            fixture.call('seed')
            fixture.wait(lambda: fixture.state()['settled'], 'seed settled')
            fixture.call(name)
            state = fixture.wait(lambda: (lambda s: s if s['settled'] and done(s) else None)(fixture.state()), name)
            fixture.call('save')
            fixture.wait(lambda: any(r['name'] == 'final' for r in fixture.state()['results']), 'saved')
            files = {}
            for path in (fixture.work / '.config/atmosphera/settings').glob('*.json'):
                files[path.stem] = json.loads(path.read_text())
            self.assertNotIn('TypeError', fixture.log.read_text(errors='replace'))
            return state, files

    @staticmethod
    def codes(state):
        return {r['name']: r['code'] or r['status'] for r in state['results'] if 'status' in r}

    def test_two_changes_to_one_monitor(self):
        state, files = self.run_case('twoFields', lambda s: s['screens'] and s['screens'][0].get('position') == 'right')
        self.assertEqual(state['screens'], [{'name': 'TEST-1', 'position': 'right', 'density': 'compact'}])
        self.assertEqual(files['bar']['screenOverrides'], state['screens'])

    def test_clearing_follows_setting(self):
        state, files = self.run_case('setAndClear', lambda s: s['screens'] and 'position' not in s['screens'][0])
        self.assertEqual(files['bar']['screenOverrides'], [{'name': 'TEST-1', 'density': 'compact'}])

    def test_widgets_land_once_and_in_order(self):
        state, files = self.run_case('twoWidgets', lambda s: len(s['results']) == 3)
        self.assertEqual(self.codes(state), {'first': 'admitted', 'second': 'admitted', 'remove': 'admitted'})
        self.assertEqual([row.get('tag', row['id']) for row in files['bar']['widgets']['left']], ['Spacer', 'Spacer', 'first', 'second'])

    def test_a_second_click_does_not_remove_the_next_row(self):
        state, files = self.run_case('sameRowTwice', lambda s: len(s['results']) == 2)
        self.assertEqual(self.codes(state), {'first': 'admitted', 'second': 'list-edit-conflict'})
        self.assertEqual([row['id'] for row in files['bar']['widgets']['left']], ['Spacer', 'Clock'])

    def test_another_writer_is_a_conflict(self):
        state, files = self.run_case('otherWriter', lambda s: len(s['results']) == 2)
        self.assertEqual(self.codes(state)['second'], 'list-edit-conflict')
        self.assertEqual(files['bar']['widgets']['left'], [{'id': 'Volume', 'tag': 'theirs'}])

    def test_a_waiting_editor_shows_the_new_rows(self):
        state, _ = self.run_case('shownRows', lambda s: any(r['name'] == 'row' for r in s['results']))
        self.assertEqual(self.codes(state), {'dialog': 'admitted', 'busy': 'list-editor-busy'})
        row = next(r for r in state['results'] if r['name'] == 'row')
        self.assertEqual((row['row']['tag'], row['row']['extra'], row['waited']), ('new', True, False))

    def test_a_monitor_gets_its_own_widgets_once(self):
        state, files = self.run_case('ownWidgets', lambda s: len(s['results']) == 2)
        self.assertEqual(self.codes(state), {'first': 'admitted', 'second': 'admitted'})
        [monitor] = files['bar']['screenOverrides']
        left = monitor['widgets']['left']
        self.assertEqual([row.get('tag', row['id']) for row in left], ['Spacer', 'Spacer', 'clock', 'first', 'second'])
        self.assertTrue(left[2]['first'] and left[2]['second'])
        self.assertEqual([row['id'] for row in monitor['widgets']['center']], ['Volume'])
        self.assertEqual(len(files['bar']['widgets']['left']), 3)

    def test_a_replaced_list_is_a_conflict(self):
        state, files = self.run_case('replacedLists', lambda s: len(s['results']) == 1)
        self.assertEqual(self.codes(state), {'second': 'list-edit-conflict'})
        self.assertEqual([row['id'] for row in files['bar']['screenOverrides'][0]['widgets']['left']], ['Launcher', 'Clock'])

    def test_a_list_replaced_in_the_same_batch(self):
        state, files = self.run_case('recordAndList', lambda s: len(s['results']) == 2)
        self.assertEqual(self.codes(state), {'inside': 'admitted', 'range': 'list-edit-operation'})
        self.assertEqual([row['id'] for row in files['bar']['screenOverrides'][0]['widgets']['left']], ['Clock'])

    def test_a_list_that_is_gone_and_not_used(self):
        state, files = self.run_case('unusedList', lambda s: len(s['results']) == 1)
        self.assertEqual(self.codes(state), {'other': 'admitted'})
        self.assertEqual([row['id'] for row in files['bar']['widgets']['left']], ['Spacer', 'Clock'])

    def test_a_taken_edit_survives_its_editor(self):
        state, files = self.run_case('closedEditor', lambda s: s['left'][2].get('extra') is True)
        self.assertEqual(files['bar']['widgets']['left'][2], {'id': 'Clock', 'tag': 'one', 'extra': True})

    def test_a_text_setting(self):
        state, files = self.run_case('command', lambda s: len(self.codes(s)) == 2)
        self.assertEqual(next(r for r in state['results'] if r['name'] == 'shown')['value'], '[1]')
        self.assertEqual(self.codes(state)['late'], 'editor-conflict')
        self.assertEqual(self.codes(state)['draft'], 'saved')
        self.assertEqual(files['idle']['customCommands'], '[1,2]')


if __name__ == '__main__':
    unittest.main(verbosity=2)
