#!/usr/bin/env python3
"""Cases for shared_control_owners; run in the VM or the development container."""
from pathlib import Path
import tempfile
import unittest

import shared_control_owners as owners


class Owners(unittest.TestCase):
    def found(self, body):
        return [row[:2] for row in owners.without_callback('import QtQuick\nimport qs.Widgets as W\nItem {\n' + body + '\n}\n')]

    def test_each_control_needs_its_own_callback(self):
        for control, callback in owners.CALLBACKS.items():
            self.assertEqual(self.found(f'{control} {{ {callback}: x => root.stored = x }}'), [])
            self.assertEqual(self.found(f'{control} {{ }}'), [(4, control)])
            self.assertEqual(self.found(f'W.{control} {{ onSelected: x => root.stored = x }}'), [(4, control)])
            self.assertEqual(self.found(f'{control} {{ {callback}: null }}'), [(4, control)])

    def test_nested_uses_and_a_callback_of_something_else(self):
        control, callback = next(iter(owners.CALLBACKS.items()))
        self.assertEqual(self.found(f'Repeater {{ delegate: Item {{ {control} {{ Item {{ property var {callback}: 1 }} }} }} }}'),
                         [(4, control)])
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
