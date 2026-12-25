#!/usr/bin/env python3
"""Open a plugin's settings while one of its values is being saved, VM only.

Usage: python3 -B Scripts/dev/plugin-settings-during-save-regression.py --workspace /guest/disk/fresh-run
"""
import json

from fixture_steps import parse_args, run_steps, write_json

MANIFEST = dict(id='small', name='Small', version='1.0.0', author='Test', description='Test', entryPoints={},
                metadata=dict(defaultSettings=dict(count=1),
                              settingsSchema=dict(version=1, fields=dict(count=dict(type='Integer')))))


def main():
    args = parse_args(__doc__)
    plugin = args.workspace / 'plugin'
    write_json(plugin / 'manifest.json', MANIFEST)
    receipt, _ = run_steps(args, 'during-save', 'plugin-settings-during-save.qml', {},
                           dict(PLUGIN_DIRECTORY=str(plugin), PLUGIN_MANIFEST=json.dumps(MANIFEST)))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
