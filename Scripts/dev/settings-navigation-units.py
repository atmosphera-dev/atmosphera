#!/usr/bin/env python3
"""What becomes of a request for a Settings page, VM only."""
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
      same("tab and subtab", Navigation.request(10, 3), {"tabId": 10, "subTab": 3});
      same("first subtab", Navigation.request(0, 0), {"tabId": 0, "subTab": 0});
      for (const none of [undefined, null, -1, NaN, 1.5, "1"])
        same("no subtab in " + none, Navigation.request(10, none), {"tabId": 10, "subTab": -1});
      const request = Navigation.request(10, 3);
      same("page was already loaded", Navigation.nextStep(request, 10, 10), "apply");
      same("page is still loading", Navigation.nextStep(request, 10, 4), "wait");
      same("no page is loaded", Navigation.nextStep(request, 10, -1), "wait");
      same("another tab was selected", Navigation.nextStep(request, 4, 4), "drop");
      same("another tab was selected, old page still there", Navigation.nextStep(request, 4, 10), "drop");
      same("nothing was asked for", Navigation.nextStep(null, 10, 10), "drop");
      same("nothing is selected", Navigation.nextStep(request, -1, -1), "drop");
      return JSON.stringify(failures);
    }
''', 'import "Helpers/SettingsNavigation.js" as Navigation')


class SettingsNavigationUnits(unittest.TestCase):
    def test_decisions(self):
        with service_fixture('navigation') as fixture:
            fixture.start(UNITS)
            self.assertEqual(json.loads(fixture.call('run')), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
