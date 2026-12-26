#!/usr/bin/env python3
"""Cases for shared_control_owners; run in the VM or the development container."""
from pathlib import Path
import tempfile
import unittest

import shared_control_owners as owners


class Owners(unittest.TestCase):
    def found(self, body):
        return [row for row in owners.without_callback('import QtQuick\nimport qs.Widgets as W\nItem {\n' + body + '\n}\n')]

    def test_each_control_needs_all_its_callbacks(self):
        for control, callbacks in owners.CALLBACKS.items():
            every = [(4, control, callback) for callback in callbacks]
            given = [f'{callback}: x => root.stored = x' for callback in callbacks]
            self.assertEqual(self.found(f'{control} {{ {"; ".join(given)} }}'), [])
            self.assertEqual(self.found(f'{control} {{ }}'), every)
            self.assertEqual(self.found(f'W.{control} {{ onSelected: x => root.stored = x }}'), every)
            for missing, callback in enumerate(callbacks):
                others = given[:missing] + given[missing + 1:]
                self.assertEqual(self.found(f'{control} {{ {"; ".join(others)} }}'), [(4, control, callback)])
                self.assertEqual(self.found(f'{control} {{ {"; ".join(others + [callback + ": null"])} }}'), [(4, control, callback)])

    def test_nested_uses_and_a_callback_of_something_else(self):
        control, (callback,) = next(iter(owners.CALLBACKS.items()))
        self.assertEqual(self.found(f'Repeater {{ delegate: Item {{ {control} {{ Item {{ property var {callback}: 1 }} }} }} }}'),
                         [(4, control, callback)])
        self.assertEqual(self.found(f'Item {{ {callback}: 1 }}\n// {control} {{ }}'), [])

    def test_only_the_shell_is_searched(self):
        control = next(iter(owners.CALLBACKS))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('Modules/A/Page.qml', 'Widgets/Wrap.qml', 'Scripts/dev/fixture.qml'):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(f'Item {{\n  {control} {{}}\n}}\n')
            self.assertEqual([row.split(': ')[0] for row in owners.unowned(root)], ['Modules/A/Page.qml:2', 'Widgets/Wrap.qml:2'])


if __name__ == '__main__':
    unittest.main()
