#!/usr/bin/env python3
"""Which migration answers the launcher key runner accepts."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('keys', Path(__file__).with_name('launcher-key-owner-e2e.py'))
keys = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keys)


def answer(version):
    rows = [{'before': before, 'after': after, 'pass': True} for before, after in keys.REMOVE_MIGRATIONS]
    return copy.deepcopy(dict(rows=rows, declaredVersion=version, version=version, ready=True, remove=['Shift+Del']))


class MigrationAnswer(unittest.TestCase):
    def test_any_current_version_is_accepted(self):
        for version in (62, 67, 90):
            self.assertEqual(keys.migration_problems(answer(version)), [])

    def test_store_on_another_version_is_refused(self):
        self.assertTrue(keys.migration_problems(dict(answer(67), version=66)))
        self.assertTrue(keys.migration_problems(dict(answer(67), ready=False)))

    def test_live_binding_is_checked(self):
        self.assertEqual(keys.migration_problems(dict(answer(67), remove=['Del'])), ['live Remove binding'])

    def test_every_saved_binding_is_checked(self):
        for index in range(len(keys.REMOVE_MIGRATIONS)):
            missing, wrong, again = answer(67), answer(67), answer(67)
            del missing['rows'][index]
            wrong['rows'][index]['after'] = ['Del', 'Shift+Del']
            again['rows'][index]['pass'] = False
            for result in (missing, wrong, again):
                self.assertTrue(keys.migration_problems(result), result)
        self.assertTrue(keys.migration_problems(dict(answer(67), rows=[])))


if __name__ == '__main__':
    unittest.main()
