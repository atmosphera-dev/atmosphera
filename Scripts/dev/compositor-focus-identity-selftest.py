#!/usr/bin/env python3
"""The focus runner compares niri's integer ids with the shell's text ids."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('focus_identity', Path(__file__).with_name('compositor-focus-identity.py'))
focus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(focus)

WIDE = 2 ** 63 + 1  # A JavaScript number can't tell this from its neighbours.


def native(*ids, focused=None):
    return {i: dict(id=i, title=f'Focus {i}', is_focused=i == focused) for i in ids}


def shell(*ids, focused=None, **changes):
    rows = [dict(id=str(i), title=f'Focus {i}', isFocused=i == focused) for i in ids]
    current = None if focused is None else dict(id=str(focused), title=f'Focus {focused}')
    view = dict(rows=rows, focused=current, title=current['title'] if current else '',
                focusedWindowId=None if focused is None else str(focused))
    return dict(view, **changes)


def failed(windows, view):
    return [name for name, passed in focus.focus_checks(windows, view)[1].items() if not passed]


class FocusChecks(unittest.TestCase):
    def test_same_windows_agree_in_both_forms(self):
        for ids, focused in (((), None), ((1, 2), None), ((0, 7), 0), ((10, 9), 9), ((WIDE, WIDE + 1), WIDE)):
            self.assertEqual(failed(native(*ids, focused=focused), shell(*ids, focused=focused)), [])

    def test_a_neighbouring_id_is_another_window(self):
        self.assertEqual(failed(native(WIDE, focused=WIDE), shell(WIDE + 1, focused=WIDE + 1, title=f'Focus {WIDE}')),
                         ['rows_match_native', 'get_focused_window', 'one_flagged_row', 'focused_window_id'])

    def test_each_view_is_checked_alone(self):
        windows = native(1, 2, focused=1)
        self.assertEqual(failed(windows, shell(1, 2, focused=1, focusedWindowId='2')), ['focused_window_id'])
        self.assertEqual(failed(windows, shell(1, 2, focused=1, focusedWindowId=None)), ['focused_window_id'])
        self.assertEqual(failed(windows, shell(1, 2, focused=1, title='Focus 2')), ['title'])
        self.assertEqual(failed(windows, shell(1, 2, 2, focused=1)), ['rows_match_native'])
        self.assertEqual(failed(windows, dict(shell(1, 2, focused=1), focused=dict(id='2'))), ['get_focused_window'])

    def test_no_focus_is_not_window_zero(self):
        self.assertIn('focused_window_id', failed(native(0), shell(0, focusedWindowId='0')))

    def test_missing_owner_is_left_out_so_the_run_cannot_pass(self):
        self.assertNotIn('focused_window_id', focus.focus_checks(native(1, focused=1), shell(1, focused=1, focusedWindowId='absent'))[1])

    def test_other_values_are_refused(self):
        for value in (True, 1.0, -1, '-1', '1.0', '', ' 1', '0x1', 2 ** 64):
            with self.assertRaises(ValueError, msg=repr(value)):
                focus.normalize_window_id(value)


if __name__ == '__main__':
    unittest.main()
