#!/usr/bin/env python3
"""The image manifest's history is the reviewed original, and every change to it is named.

    TMPDIR=/guest/disk python3 -B Scripts/dev/image-decoding-history-regression.py [--manifest FILE]
"""
import argparse
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from image_decoding_history import history_problems  # noqa: E402

MANIFEST = HERE / 'fixtures/image-decoding/consumers.json'
TILES = ['shell:Modules/Panels/Wallpaper/WallpaperPanel.qml:NImageRounded:' + number for number in '12']


def boundary():
    spec = importlib.util.spec_from_file_location('boundary', HERE / 'image-decoding-boundary-check.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class History(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads(MANIFEST.read_text())

    def setUp(self):
        self.manifest = copy.deepcopy(self.original)
        self.sites = self.manifest['baseline']['sites']
        self.research = self.manifest['researchRows']

    def row(self, number):
        return next(row for row in self.research if row['id'] == number)

    def assertProblems(self, *expected):
        found = [(row['problem'], row.get('site', row.get('id', row.get('index')))) for row in history_problems(self.manifest)]
        for problem in expected:
            self.assertIn(problem, found)
        return found

    def test_the_manifest_has_its_whole_history(self):
        self.assertEqual(history_problems(self.manifest), [])
        self.assertEqual((len({row['key'] for row in self.sites}), len({row['id'] for row in self.research})), (1134, 171))
        self.assertEqual([self.row(61)['site'], self.row(62)['site']], TILES)

    def test_a_deleted_row_is_missed(self):
        for key, number in ((TILES[0], 61), (TILES[1], 62)):
            with self.subTest(key):
                self.setUp()
                self.sites[:] = [row for row in self.sites if row['key'] != key]
                self.assertProblems(('dangling research target', key), ('wrong baseline count', None), ('changed baseline content', None))
        self.setUp()
        used = {row['site'] for row in self.research} | set(self.row(46)['sites'])
        self.sites.remove(next(row for row in self.sites if row['key'] not in used))
        found = self.assertProblems(('wrong baseline count', None), ('changed baseline content', None))
        self.assertEqual(len(found), 2)

    def test_changed_baseline_rows(self):
        self.sites[5]['disposition'] = 'owner-renderer'
        self.assertEqual(self.assertProblems(), [('changed baseline content', None)])
        self.sites[5] = dict(self.sites[6])
        self.assertProblems(('duplicate baseline key', self.sites[6]['key']))
        for change in (dict(nodeSha256='ABC'), dict(key=''), dict(path=7), dict(extra='x')):
            with self.subTest(change):
                self.setUp()
                self.sites[5].update(change)
                self.assertProblems(('malformed baseline row', 5))
        self.setUp()
        del self.sites[5]['node']
        self.sites[6] = 'text'
        self.assertProblems(('malformed baseline row', 5), ('malformed baseline row', 6))

    def test_research_ids(self):
        self.research.append(dict(self.row(7)))
        self.assertProblems(('duplicate research id', 7))
        self.setUp()
        self.research.remove(self.row(7))
        self.assertProblems(('missing research id', 7), ('changed research content', None))
        for number in (True, 0, 172, '7', None):
            with self.subTest(number=number):
                self.setUp()
                self.research[3]['id'] = number
                self.assertProblems(('malformed research row', 3))

    def test_research_facts(self):
        for number, change, problem in (
                (7, dict(historicalRevision='0' * 40), 'wrong historical revision'), (7, dict(contextSha256='0'), 'malformed research hash'),
                (7, dict(contextSha256='0' * 64), 'changed research content'), (28, dict(reason='because'), 'changed research content'),
                (28, dict(fileSha256='0' * 64), 'changed research content')):
            with self.subTest(change):
                self.setUp()
                self.row(number).update(change)
                self.assertIn(problem, [row['problem'] for row in history_problems(self.manifest)])

    def test_research_targets(self):
        both = self.row(46)['sites']
        for number, change, problem in (
                (7, dict(site='shell:Gone.qml:Image:1'), 'dangling research target'), (7, dict(site=None), 'research row without a site'),
                (7, dict(site=''), 'malformed research targets'), (7, dict(site=None, sites=both), 'research row with an unknown exception'),
                (46, dict(sites=[]), 'malformed research targets'), (46, dict(sites=[both[0], both[0]]), 'malformed research targets'),
                (46, dict(sites=both[0]), 'malformed research targets'), (46, dict(site=both[0]), 'research row with both a site and sites'),
                (46, dict(sites=[both[0], 'shell:Gone.qml:NText:1']), 'dangling research target'),
                (46, dict(sites=['shell:Gone.qml:NText:1', both[1]]), 'dangling research target')):
            with self.subTest(change):
                self.setUp()
                self.row(number).update(change)
                self.assertIn(problem, [row['problem'] for row in history_problems(self.manifest)])

    def test_pins_and_containers(self):
        self.manifest['baseline']['sourcePins']['shell'] = '0' * 40
        self.manifest['baseline']['researchSha256'] = '0' * 64
        self.assertProblems(('wrong baseline source pins', None), ('wrong research source hash', None))
        for change, problem in ((dict(baseline=None), 'malformed baseline'), (dict(baseline=dict(sites={})), 'malformed baseline'),
                                (dict(researchRows=None), 'malformed research rows')):
            with self.subTest(change):
                self.assertIn(problem, [row['problem'] for row in history_problems(dict(self.original, **change))])

    def test_a_site_that_is_gone_today_keeps_its_row(self):
        result = boundary().reconcile([], self.manifest)
        self.assertEqual((result['baseline'], result['baselineCount']), ({'replaced-or-removed': 1134}, 1134))
        self.assertEqual((sum(result['research'].values()), len(result['researchRows'])), (171, 171))
        rows = {row['id']: row['outcomes'] for row in result['researchRows']}
        self.assertEqual(rows[61], {TILES[0]: 'replaced-or-removed'})
        self.assertEqual(rows[46], dict.fromkeys(self.row(46)['sites'], 'replaced-or-removed'))
        self.assertEqual(rows[28], 'audited-pdf-not-raster-image')

    def test_the_boundary_check_fails_on_it(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        module = boundary()
        for sites, status in ((self.sites, 0), (self.sites[1:], 1)):
            path, report = work / 'manifest.json', work / 'report.json'
            path.write_text(json.dumps(dict(self.manifest, baseline=dict(self.manifest['baseline'], sites=sites))))
            argv = ['check', '--source', str(work), '--plugins', str(work), '--manifest', str(path), '--report', str(report)]
            # A tree whose sites are all in order; only the history differs.
            with (mock.patch.multiple(module, scan=mock.Mock(return_value=([], {})), check=mock.Mock(return_value=[]),
                                      discover=mock.Mock(return_value=[])),
                  mock.patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()) as output):
                self.assertEqual(module.main(), status)
            self.assertEqual(json.loads(report.read_text())['status'], 'FAIL' if status else 'PASS')
            self.assertIn('IMAGE_DECODING_BOUNDARY: ' + ('FAIL' if status else 'PASS'), output.getvalue())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--manifest', type=Path, default=MANIFEST)
    MANIFEST = parser.parse_args().manifest
    unittest.main(argv=sys.argv[:1], verbosity=2)
