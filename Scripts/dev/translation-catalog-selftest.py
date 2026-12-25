#!/usr/bin/env python3
"""Shipped catalogs pass, and each kind of drift is named by file and key."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import translation_catalog_contract as contract

ROOT = Path(__file__).resolve().parents[2]
ENGLISH = {'menu.countdown': '{action} in {seconds} seconds', 'menu.updating': 'Updating...',
           'menu.count-plural': '{count} results', 'menu.count': '{count} result'}


class CatalogTests(unittest.TestCase):
    def errors(self, **changes):
        return contract.catalog_errors('xx.json', {key.replace('__', '.').replace('_', '-'): value
                                                   for key, value in changes.items()}, ENGLISH)

    def test_shipped_tree(self):
        self.assertEqual(contract.check_tree(ROOT), [])

    def test_sparse_and_reordered_translation_is_valid(self):
        self.assertEqual(self.errors(menu__countdown='{seconds} s: {action}'), [])

    def test_renamed_omitted_added_and_repeated_placeholders(self):
        for key, value in (('menu__countdown', '{action} om {sekunder} sekunder'), ('menu__count_plural', 'eredmények'),
                           ('menu__updating', 'Aktualizowanie {plugin}...'), ('menu__count', '{count} {count}'),
                           ('menu__count', '{Count} result')):
            with self.subTest(value=value):
                errors = self.errors(**{key: value})
                self.assertEqual(len(errors), 1)
                self.assertIn('xx.json: ' + key.replace('__', '.').replace('_', '-') + ': placeholders', errors[0])

    def test_unknown_key_and_unusable_value(self):
        self.assertEqual(self.errors(menu__extra='x'), ['xx.json: menu.extra: not in en.json'])
        for value in ('', None, 3, ['x']):
            self.assertEqual(self.errors(menu__updating=value), ['xx.json: menu.updating: expected a nonempty string'])

    def test_duplicate_member_and_wrong_root(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'xx.json'
            path.write_text('{"menu": {"a": "1", "a": "2"}}')
            with self.assertRaisesRegex(ValueError, 'duplicate key a'):
                contract.load_catalog(path)
            path.write_text('[]')
            with self.assertRaisesRegex(ValueError, 'expected an object'):
                contract.load_catalog(path)

    def test_language_list_matches_shipped_files(self):
        self.assertEqual(contract.declared_languages('  property var availableLanguages: ["en", "ro"]\n'), ['en', 'ro'])
        self.assertEqual(contract.inventory_errors(['en', 'ro'], ['en', 'ro']), [])
        self.assertEqual(contract.inventory_errors(['en'], ['en', 'ro']), ['availableLanguages: ro is shipped but not listed'])
        self.assertEqual(contract.inventory_errors(['en', 'ro'], ['en']), ['availableLanguages: ro has no catalog'])
        self.assertEqual(contract.inventory_errors(['en', 'en'], ['en']), ['availableLanguages: en listed twice'])

    def test_literal_callers(self):
        qml = 'text: I18n.tr("menu.updating") + I18n.trp("menu.count", n) + I18n.tr("menu." + kind) + I18n.tr("menu.gone", {})'
        self.assertEqual(contract.caller_errors('View.qml', qml, ENGLISH), ['View.qml: menu.gone: not in en.json'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
