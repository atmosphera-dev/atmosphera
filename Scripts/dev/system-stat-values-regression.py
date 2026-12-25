#!/usr/bin/env python3
"""CPU usage and compact speeds, as SystemStatService publishes them."""
import json
import unittest

from service_fixture import probe
from system_stat_fixture import system_stats


# The machine's own /proc/stat is read only while a component is registered, so
# nothing else changes these values here.
PROBE = probe('''
    function cpu(texts: string): string {
      return JSON.stringify(JSON.parse(texts).map(text => {
        SystemStatService.calculateCpuUsage(text);
        const history = SystemStatService.cpuHistory;
        return [SystemStatService.cpuUsage, SystemStatService.coresUsage[0] ?? null, Number(history[history.length - 1])];
      }));
    }
    function usage(lines: string): string {
      const read = JSON.parse(lines).map(line => SystemStatService.calculateLineUsage(line));
      return JSON.stringify(Number(SystemStatService.computeUsage(read[0], read[1])));
    }
    function speeds(values: string): string {
      return JSON.stringify(JSON.parse(values).map(value => SystemStatService.formatCompactSpeed(value)));
    }
''', 'import qs.Services.System')


class SystemStatValues(unittest.TestCase):
    def setUp(self):
        self.fixture = system_stats(self)
        self.fixture.start(PROBE)

    def ask(self, member, value):
        return json.loads(self.fixture.call(member, json.dumps(value)))

    def usage(self, first, second):
        return self.ask('usage', [first, second])

    def test_guest_time_counts_once(self):
        # 40 of 100 ticks busy, all of it in a guest.
        first = 'cpu  0 0 0 0 0 0 0 0 0 0\ncpu0 0 0 0 0 0 0 0 0 0 0\nintr 1\n'
        second = 'cpu  30 10 0 60 0 0 0 0 30 10\ncpu0 30 10 0 60 0 0 0 0 30 10\nintr 1\n'
        self.assertEqual(self.ask('cpu', [first, second])[1], [40, 40, 40])

    def test_usage(self):
        base = 'cpu 100 0 100 700 100 0 0 0 0 0'
        self.assertEqual(self.usage(base, 'cpu 110 5 105 750 120 5 3 2 0 0'), 30)
        self.assertEqual(self.usage('cpu 1 1 1 1', 'cpu 2 1 1 4'), 25, 'an older kernel')
        self.assertEqual(self.usage(base, base), -1, 'no time passed')
        self.assertEqual(self.usage(base, 'cpu 1 0 1 7 1 0 0 0 0 0'), -1, 'the counters started over')
        self.assertEqual(self.usage(base, 'cpu 200 0 100 700 90 0 0 0 0 0'), -1, 'idle time stepped back')

    def test_compact_speeds(self):
        expected = {0: '0', -5: '0', 0.2: '1', 99: '99', 100: '0.1K', 499: '0.5K', 500: '0.5K', 999: '1K', 1000: '1K',
                    1600: '2K', 99000: '99K', 99999: '0.1M', 100000: '0.1M', 499999: '0.5M', 500000: '0.5M', 999999: '1M',
                    20000000: '20M', 100000000: '0.1G', 250000000000: '250G'}
        self.assertEqual(self.ask('speeds', list(expected)), list(expected.values()))


if __name__ == '__main__':
    unittest.main()
