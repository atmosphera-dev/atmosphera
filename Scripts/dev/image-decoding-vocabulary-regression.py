#!/usr/bin/env python3
"""A saved image cohort counts only with exactly the reviewed case IDs, each once.

    TMPDIR=/guest/disk python3 -B Scripts/dev/image-decoding-vocabulary-regression.py

The names below were written down from what the cohorts assert, not read from
required-cases.json; docs/development/image-cohort-vocabulary.md says why each
one was added or retired.
"""
import json
import os
from pathlib import Path
import tempfile
import unittest

from image_decoding_review import inspect, vocabulary_problems

CONTRACT = json.loads((Path(__file__).resolve().parent / 'fixtures/image-decoding/required-cases.json').read_text())
RETIRED = [f'desktop-wallpaper-{consumer}-{transition}' for consumer in ('desktop', 'overview')
           for transition in ('wipe', 'disc', 'stripes', 'pixelate', 'honeycomb')]
# cohort: (number of cases, the ones the reviewed list lacked)
COHORTS = {
    'desktop-wallpaper': (32, ['desktop-wallpaper-' + name for name in (
        'none-does-not-animate', 'startup-fades-from-transparent', 'fade-starts-at-old-image-and-blends',
        'overview-retains-old-image-during-fade', 'startup-skip-presents-without-animation',
        'only-requested-pictures-acknowledged-in-order', 'new-overview-shows-the-current-wallpaper')]),
    'parallax-wallpaper': (33, ['parallax-wallpaper-only-requested-pictures-acknowledged-in-order',
                                'parallax-wallpaper-new-overview-shows-the-current-wallpaper']),
    'notification-service': (43, ['notification-service-same-provider-actual-pixels',
                                  'notification-service-last-reference-retires-original']),
    'wallpaper-setup': (12, ['setup-return-to-displayed-cancels-validation']),
    'backdrops': (34, ['backdrops-shared-download-worker-retires-at-exit', 'backdrops-installed-shared-download-worker-retires-at-exit']),
    'owner': (40, ['owner-' + name for name in (
        'normalized-and-thumbnail-use-imvqml', 'synchronous-error-keeps-render-interest', 'remote-one-bounded-owner-request',
        'source-too-large-declared', 'source-too-large-streamed', 'source-too-large-visible-badge-declared',
        'source-too-large-visible-badge-streamed', 'terminal-error-publishes-details-first', 'admitted-remote-presents-pixels',
        'admission-retires-all-interests')]),
    'text': (25, ['text-parser-resource-and-syntax-boundaries', 'text-only-update-retains-ready-image-sizes',
                  'markdown-backgrounds-blocked-before-conversion']),
    'launcher': (10, ['launcher-captures-complete']),
    'chooser': (44, ['chooser-fixture-exceeds-old-video-limit', 'chooser-exercises-every-view-and-recovers',
                     *(f'chooser-{view}-{name}' for name in ('Large.mp4', 'recovered-Still.webp') for view in ('grid', 'compact', 'list')),
                     'chooser-close-retires-presentations', 'chooser-video-honors-90-degree-display-rotation',
                     'last-picker-close-retires-presentation']),
    'notification-body': (8, []),
    'plugins': (23, ['plugin-mpv-panel-video-thumbnails', 'plugin-mpv-browse-during-export', 'plugin-vw-browse-during-export',
                     'plugin-vw-export-does-not-reload-folder', 'plugin-export-mpvPath', 'plugin-export-vwPath',
                     'plugin-wallcards-samples-literal-name']),
}


class Vocabulary(unittest.TestCase):
    def test_the_reviewed_cohorts(self):
        for cohort, (count, added) in COHORTS.items():
            with self.subTest(cohort):
                declared = CONTRACT[cohort]
                self.assertEqual((len(declared), len(set(declared))), (count, count))
                self.assertEqual([name for name in added if name not in declared], [])
                for common in ('genuine-qt-webp-package-condition', 'qualified-inputs-unchanged'):
                    self.assertIn(common, declared)
        self.assertEqual({*RETIRED, 'plugin-mpv-tiles-video-thumbnails'} & set(sum(CONTRACT.values(), [])), set())

    def test_every_difference_is_refused(self):
        for cohort in COHORTS:
            declared = CONTRACT[cohort]
            with self.subTest(cohort):
                self.assertEqual(vocabulary_problems(list(reversed(declared)), declared), [])
                self.assertEqual(vocabulary_problems(declared[1:], declared), [f'missing case IDs {[declared[0]]}'])
                self.assertEqual(vocabulary_problems([*declared, 'other'], declared), ["unexpected case IDs ['other']"])
                self.assertEqual(vocabulary_problems([*declared, declared[0]], declared), [f'duplicate observed case IDs {[declared[0]]}'])
                self.assertEqual(vocabulary_problems(declared, [*declared, declared[0]]), [f'duplicate declared case IDs {[declared[0]]}'])
        for cohort, old in (('desktop-wallpaper', RETIRED[0]), ('plugins', 'plugin-mpv-tiles-video-thumbnails')):
            self.assertEqual(vocabulary_problems([*CONTRACT[cohort], old], CONTRACT[cohort]), [f'unexpected case IDs {[old]}'])
        for wrong in ([], None, 'text', [''], [None], [7]):
            with self.subTest(wrong=wrong):
                self.assertEqual(vocabulary_problems(wrong, ['one']), ['malformed observed case IDs'])
                self.assertEqual(vocabulary_problems(['one'], wrong), ['malformed declared case IDs'])

    def test_a_saved_cohort_is_refused_before_its_pictures_are_read(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        contract, inputs = CONTRACT['launcher'], dict(source='pin')
        report = dict(inputs=inputs, state='complete', qtWebp='present', case='launcher',
                      cases=[dict(id=name, result='PASS') for name in contract])

        def refused(message, **change):
            (directory / 'result.json').write_text(json.dumps(dict(report, **change)))
            with self.assertRaisesRegex(AssertionError, message):
                inspect(directory, contract, inputs, 'present')
        refused('No saved consumer endpoints')  # all of its names are right
        refused("missing case IDs \\['launcher-captures-complete'\\]",
                cases=[row for row in report['cases'] if row['id'] != 'launcher-captures-complete'])
        refused('duplicate observed', cases=[*report['cases'], report['cases'][0]])
        refused('malformed observed', cases=[*report['cases'], dict(result='PASS')])
        refused('Nonpassing', cases=[dict(report['cases'][0], result='FAIL'), *report['cases'][1:]])
        refused('Mixed/stale', inputs=dict(source='other'))
        refused('Incomplete/wrong lane', qtWebp='absent')
        refused('Incomplete/wrong lane', state='failed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
