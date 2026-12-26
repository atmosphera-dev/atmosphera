#!/usr/bin/env python3
"""Which outputs bar.monitors gives a bar, and how turning one on or off edits it, VM only."""
import json
import unittest

from service_fixture import probe, service_fixture

UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const none = [BarMonitors.NONE];
      const shown = list => ["A", "B", "", BarMonitors.NONE].filter(name => BarMonitors.includes(list, name));
      same("an empty list is every output", shown([]), ["A", "B", "", BarMonitors.NONE]);
      same("a missing list is every output", shown(undefined), ["A", "B", "", BarMonitors.NONE]);
      same("a list is only its outputs", shown(["B"]), ["B"]);
      same("no output", shown(none), []);

      same("one of all off keeps the others", BarMonitors.turnOff([], "A", ["A", "B", "C"]), ["B", "C"]);
      same("an output without a name is not kept", BarMonitors.turnOff([], "A", ["A", "", "B"]), ["B"]);
      same("the only output off", BarMonitors.turnOff([], "A", ["A"]), none);
      same("the last chosen output off", BarMonitors.turnOff(["A"], "A", ["A", "B"]), none);
      same("off keeps a disconnected output", BarMonitors.turnOff(["X", "A"], "A", ["A", "B"]), ["X"]);
      same("off twice", BarMonitors.turnOff(none, "A", ["A", "B"]), none);

      same("on after none", BarMonitors.turnOn(none, "A"), ["A"]);
      same("on keeps a disconnected output", BarMonitors.turnOn(["X"], "A"), ["X", "A"]);
      same("on twice", BarMonitors.turnOn(["A", "B"], "A"), ["A", "B"]);
      same("on while all are on", BarMonitors.turnOn([], "A"), []);

      const list = ["A", "B"];
      BarMonitors.turnOff(list, "A", list);
      BarMonitors.turnOn(list, "C");
      same("the given list is not changed", list, ["A", "B"]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/BarMonitors.js" as BarMonitors')


class BarMonitorsUnits(unittest.TestCase):
    def test_rule(self):
        with service_fixture('bar-monitors') as fixture:
            fixture.start(UNITS)
            self.assertEqual(json.loads(fixture.call('run')), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
