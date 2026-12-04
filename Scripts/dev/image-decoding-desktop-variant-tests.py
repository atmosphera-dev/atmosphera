#!/usr/bin/env python3
"""Regression tests for selecting the native or historical desktop fixture tree."""
import importlib.util
from pathlib import Path
import unittest


SPEC = importlib.util.spec_from_file_location(
    'image_regression', Path(__file__).with_name('image-decoding-regression.py'))
REGRESSION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REGRESSION)


class DesktopWallpaperVariantTests(unittest.TestCase):
    def test_candidate_and_historical_variants(self):
        candidate, historical = Path('candidate'), Path('historical')
        for case, baseline, expected in (
            ('parallax-wallpaper', historical, (candidate, True, False)),
            ('parallax-wallpaper', None, (candidate, True, False)),
            ('desktop-wallpaper', historical, (historical, False, True)),
            ('desktop-wallpaper', None, (candidate, False, False)),
        ):
            with self.subTest(case=case, baseline=baseline):
                self.assertEqual(REGRESSION.desktop_wallpaper_variant(case, candidate, baseline), expected)


if __name__ == '__main__':
    unittest.main()
