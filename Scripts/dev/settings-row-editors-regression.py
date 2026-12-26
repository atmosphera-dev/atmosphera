#!/usr/bin/env python3
"""Card and session action pages change the row the user changed, VM only.

Runs the row helpers, then the real pages on saved lists with rows of others.
Usage: python3 -B Scripts/dev/settings-row-editors-regression.py --workspace /guest/disk/fresh-run
"""
import json
import shutil

from fixture_steps import check, parse_args, run_steps
from service_fixture import probe, service_fixture

UNITS = '''
    function units(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const list = {key: "id", blank: {enabled: false}, options: ["a", "b", "c", "d"].map(id => ({id: id, text: id.toUpperCase(), required: id === "a"}))};
      const saved = [{id: "b", enabled: true}, {id: "x", enabled: true}, {id: "a", enabled: true}, {id: "b", enabled: false}];
      const rows = Rows.shown(saved, list);
      same("shown", rows.map(row => [row.id, row.text, row.enabled, row.required, row.nth, row.savedIndex]),
           [["b", "B", true, false, 0, 0], ["a", "A", true, true, 0, 2], ["b", "B", false, false, 1, 3], ["c", "C", false, false, 0, -1], ["d", "D", false, false, 0, -1]]);
      same("nothing saved", Rows.shown([], list).map(row => row.enabled || row.required), [false, false, false, false]);
      same("withheld", Rows.withheld(rows, ["b"]).map(row => row.enabled), [false, true, false, false, false]);
      same("the second of two", Rows.position(saved, list, rows[2]), 3);
      same("not saved", Rows.position(saved, list, rows[3]), -1);
      same("a field", Rows.fieldEdits(saved, list, rows[1], {enabled: false}), [{op: "set", index: 2, field: "enabled", value: false}]);
      same("the same value", Rows.fieldEdits(saved, list, rows[1], {enabled: true}), []);
      same("a new row", Rows.fieldEdits(saved, list, rows[3], {enabled: true}), [{op: "insert", index: 4, value: {id: "c", enabled: true}}]);
      same("a new row that came meanwhile", Rows.fieldEdits([{id: "c", enabled: false}], list, rows[3], {enabled: true}), [{op: "set", index: 0, field: "enabled", value: true}]);
      same("a row that is gone", Rows.fieldEdits([], list, rows[1], {enabled: false}), null);
      same("on to off", Rows.toggleEdits(saved, list, rows[0], "enabled"), [{op: "set", index: 0, field: "enabled", value: false}]);
      same("changed since it was shown", Rows.toggleEdits([{id: "b", enabled: false}], list, rows[0], "enabled"), [{op: "set", index: 0, field: "enabled", value: true}]);
      same("a new row on", Rows.toggleEdits(saved, list, rows[3], "enabled"), [{op: "insert", index: 4, value: {id: "c", enabled: true}}]);
      same("a field that isn't saved", Rows.toggleEdits(saved, Object.assign({}, list, {blank: {loud: true}}), rows[0], "loud"), [{op: "set", index: 0, field: "loud", value: false}]);
      same("a required row stays on", Rows.toggleEdits(saved, list, rows[1], "enabled"), []);
      same("a required row comes back", Rows.toggleEdits([{id: "a", enabled: false}], list, rows[1], "enabled"), [{op: "set", index: 0, field: "enabled", value: true}]);
      same("a toggled row that is gone", Rows.toggleEdits([], list, rows[1], "enabled"), null);
      same("down", Rows.orderEdits(saved, list, rows, 0, 2), [{op: "move", index: 0, to: 3}]);
      same("up", Rows.orderEdits(saved, list, rows, 1, 0), [{op: "move", index: 2, to: 0}]);
      same("nowhere", Rows.orderEdits(saved, list, rows, 1, 1), []);
      same("a new row above a saved one", Rows.orderEdits(saved, list, rows, 4, 1), [{op: "insert", index: 2, value: {id: "d", enabled: false}}]);
      same("below a new row", Rows.orderEdits(saved, list, rows, 1, 3), [{op: "insert", index: 4, value: {id: "c", enabled: false}}, {op: "move", index: 2, to: 4}]);
      same("new rows among each other", Rows.orderEdits(saved, list, rows, 4, 3),
           [{op: "insert", index: 4, value: {id: "c", enabled: false}}, {op: "insert", index: 5, value: {id: "d", enabled: false}}, {op: "move", index: 5, to: 4}]);
      same("the target is gone", Rows.orderEdits(saved.slice(0, 1), list, rows, 0, 1), null);

      const log = [];
      const refused = code => log.push(code);
      same("no editor", [Rows.change(null, list, rows[0], {}, refused), log], [false, ["settings-owner"]]);
      const editor = {detach: () => log.push("detached"), submit: (edits, done) => {
        log.push(edits(saved));
        done({status: "failed", error: {code: "why"}});
        return true;
      }};
      Rows.reorder(editor, Object.assign({complete: (now, own, edits) => edits.concat(now.length)}, list), rows, 1, 0, refused);
      same("submitted", log.slice(1), [[{op: "move", index: 2, to: 0}, 4], "detached", "why"]);

      const actions = Object.assign({}, list, {key: "action"});
      const powers = [["a", true, "1"], ["x", true, "5"], ["b", true, "Ctrl+B"], ["c", true, "3"], ["d", false, ""]]
        .map(([action, enabled, keybind]) => ({action: action, enabled: enabled, keybind: keybind}));
      const key = (index, value) => ({op: "set", index: index, field: "keybind", value: value});
      const off = {op: "set", index: 0, field: "enabled", value: false};
      const on = {op: "set", index: 4, field: "enabled", value: true};
      same("numbers", Numbers.numbers(powers, actions), ["1", null, "2", "3", ""]);
      same("off", Numbers.renumbered(powers, actions, [off]), [off, key(0, ""), key(3, "2")]);
      same("on", Numbers.renumbered(powers, actions, [on]), [on, key(4, "4")]);
      const move = {op: "move", index: 3, to: 0};
      same("moved", Numbers.renumbered(powers, actions, [move]), [move, key(0, "1"), key(1, "2")]);
      const command = {op: "set", index: 3, field: "command", value: "x"};
      same("another field", Numbers.renumbered(powers, actions, [command]), [command]);
      same("a typed number", Numbers.renumbered(powers, actions, [key(3, "8")]), [key(3, "8"), key(3, "3")]);
      same("a typed shortcut", Numbers.renumbered(powers, actions, [key(3, "F5")]), [key(3, "F5")]);
      const added = {op: "insert", index: 5, value: {action: "d", enabled: true, keybind: ""}};
      same("a new action", Numbers.renumbered(powers.slice(0, 4), actions, [Object.assign({}, added, {index: 4})]).slice(1), [key(4, "4")]);
      return JSON.stringify(failures);
    }
'''

LISTS = dict(
    controlCenter=dict(cards=[dict(id='weather-card', enabled=True), dict(id='plugin:other', enabled=True, note='theirs'),
                              dict(id='profile-card', enabled=True), dict(id='audio-card', enabled=False, note='mine'),
                              dict(id='media-sysmon-card', enabled=True)]),
    calendar=dict(cards=[dict(id='weather-card', enabled=True), dict(id='calendar-month-card', enabled=False),
                         dict(id='plugin:agenda', enabled=True), dict(id='calendar-header-card', enabled=True)]),
    sessionMenu=dict(powerOptions=[dict(action='lock', enabled=True, keybind='1'),
                                   dict(action='plugin:nap', enabled=True, keybind='9', command='nap'),
                                   dict(action='suspend', enabled=True, keybind='Ctrl+S'),
                                   dict(action='reboot', enabled=True, keybind='3', note='mine'),
                                   dict(action='logout', enabled=False, keybind='')]),
    location=dict(weatherEnabled=True))


def units(source):
    if not (source / 'Helpers/OfferedRows.js').is_file():
        return check('row helpers', False, 'not in this source')
    with service_fixture('row-editors') as fixture:
        # The fixture brings this runner's helpers; the tested ones replace them.
        shutil.rmtree(fixture.shell / 'Helpers')
        shutil.copytree(source / 'Helpers', fixture.shell / 'Helpers')
        fixture.start(probe(UNITS, 'import "Helpers/OfferedRows.js" as Rows\nimport "Helpers/SessionActionNumbers.js" as Numbers', ''))
        failures = json.loads(fixture.call('units'))
        return check('row helpers', failures == [], failures)


def main():
    args = parse_args(__doc__)
    receipt, _log = run_steps(args, 'pages', 'settings-row-editors.qml', LISTS)
    return 0 if units(args.source) and receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
