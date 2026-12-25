#!/usr/bin/env python3
"""Check that the debug reload button acts on its own copy of a plugin, VM only.

Usage: python3 -B Scripts/dev/plugin-hot-reload-identity-regression.py --workspace /guest/disk/fresh-run
"""
import hashlib
import json

from fixture_steps import parse_args, run_steps, write_json

PLUGIN = 'twin'


def payload(folder, version, value):
    write_json(folder / 'manifest.json', dict(
        id=PLUGIN, name=PLUGIN, version=version, description='Two copies of one plugin', author='Atmosphera',
        minAtmospheraVersion='0.0.0', entryPoints=dict(main='Main.qml'),
        metadata=dict(settingsSchema=dict(version=1, fields={}))))
    (folder / 'Main.qml').write_text('import QtQuick\nItem { required property var pluginApi; '
                                     f'readonly property string value: {json.dumps(value)} }}\n')
    return json.loads((folder / 'manifest.json').read_text())


def seed(config, catalog, edited):
    """Install the plugin twice: without a source, and from a local source under development."""
    url = f'file://{catalog}'  # as the shell stores it, without percent-encoding
    sourced = hashlib.sha256(url.encode()).hexdigest()[:6] + ':' + PLUGIN
    listed = payload(catalog / PLUGIN, '1.0.0', 'sourced')
    write_json(catalog / 'registry.json', dict(plugins=[listed]))
    payload(edited, '1.1.0', 'edited')
    for key, value in ((PLUGIN, 'plain'), (sourced, 'sourced')):
        payload(config / 'plugins' / key / '1.0.0', '1.0.0', value)
        write_json(config / 'plugins' / key / '.versions.json', dict(active='1.0.0', previous=None))
    write_json(config / 'plugins.json', dict(
        version=6, sources=[dict(name='Fixture', url=url, enabled=True)],
        states={PLUGIN: dict(enabled=True, sourceUrl=None), sourced: dict(enabled=True, sourceUrl=url)}))
    write_json(config / 'settings.json', dict(settingsVersion=67))
    return sourced


def main():
    args = parse_args(__doc__)
    profile = args.workspace / 'profile'
    catalog, edited = args.workspace / 'catalog', args.workspace / 'edited'
    sourced = seed(profile, catalog, edited)
    receipt, _log = run_steps(args, 'hot-reload', 'plugin-hot-reload-identity.qml', {}, env=dict(
        ATMOSPHERA_CONFIG_DIR=f'{profile}/', ATMOSPHERA_SETTINGS_FILE=str(profile / 'settings.json'),
        ATMOSPHERA_DEBUG='1', TWIN_PLAIN=PLUGIN, TWIN_SOURCED=sourced,
        TWIN_EDITED=str(edited), TWIN_FOLDER=str(catalog / PLUGIN)))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
