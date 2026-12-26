#!/usr/bin/env python3
"""The plugin runners' controls are judged by a widget that can tell the difference."""
import unittest

from plugin_control_scopes import control_outcome, mismatched_rows, shared_reader_witness

EDITED, OLD = 'duration', 'icon-only'


def rows(scope):
    """The labels after an edit in scope: plugin, selected, sibling with its own value, inheriting."""
    shared = EDITED if scope == 'shared' else OLD
    return [shared, EDITED, OLD, shared]


class ControlScopes(unittest.TestCase):
    def test_a_shared_reader_is_wrong_in_exactly_its_witness(self):
        for scope in ('instance', 'shared'):
            with self.subTest(scope=scope):
                expected = rows(scope)
                self.assertEqual(mismatched_rows([expected[0]] * 4, expected), [shared_reader_witness(scope)])
                self.assertEqual(mismatched_rows(expected, expected), [])

    def test_a_control_fails_only_where_its_widget_differs(self):
        self.assertEqual(control_outcome('instance', True), 'REJECTED')
        self.assertEqual(control_outcome('shared', False), 'EQUIVALENT')
        for scope, rejected in (('instance', False), ('shared', True)):
            with self.subTest(scope=scope), self.assertRaises(RuntimeError):
                control_outcome(scope, rejected)

    def test_a_missing_row_is_no_match(self):
        with self.assertRaises(ValueError):
            mismatched_rows([OLD] * 3, rows('instance'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
