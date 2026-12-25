#!/usr/bin/env python3
"""Schema contract negatives; execute inside the assigned project VM."""
import argparse
import importlib.util
import json
from pathlib import Path
import tempfile
import shutil
import subprocess

from fixture_profile import without_shell_overrides

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('schema', Path(__file__).with_name('build-settings-schema.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
INPUTS = ('Configs/defaults.json', 'Configs/settings-schema-overlay.json')


def assert_rejected(label, admit, reason):
    """admit() refuses its input for this reason. Another error, or a later one, is no rejection."""
    try:
        admit()
    except ValueError as error:
        if reason not in str(error):
            raise AssertionError(f'{label}: refused for another reason: {error}') from error
    else:
        raise AssertionError('negative control admitted: '+label)


def assert_changed(label, before, after, names):
    """A valid edit reaches each of these generated files."""
    same = [name for name in names if before[name] == after[name]]
    assert not same, f'{label}: generated files did not change: {same}'


def check_controls():
    """The two checks above fail when they should."""
    def refuse(error):
        def admit():
            raise error
        return admit

    def fails(check, *arguments):
        try:
            check(*arguments)
        except AssertionError:
            return True
        return False

    assert_rejected('expected reason', refuse(ValueError('open must be Boolean')), 'open must be Boolean')
    assert fails(assert_rejected, 'admitted', lambda: 'changed output', 'open must be Boolean')
    assert fails(assert_rejected, 'stale output', refuse(ValueError('stale generated resources')), 'open must be Boolean')
    try:
        assert_rejected('broken generator', refuse(KeyError('open must be Boolean')), 'open must be Boolean')
    except KeyError:
        pass
    else:
        raise AssertionError('a crash counted as a rejection')
    assert_changed('one file', dict(a=1, b=1), dict(a=2, b=1), ['a'])
    assert fails(assert_changed, 'unchanged', dict(a=1, b=1), dict(a=2, b=1), ['a', 'b'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qml',action='store_true',help='also observe the installed module through actual qs')
    args = parser.parse_args()
    check_controls()
    defaults, tree, paths = module.schema(ROOT)
    assert len([p for p in paths if paths[p]['type']=='List']) == 37
    retired_plugins = paths[('wallpaper','retiredPlugins')]
    assert retired_plugins['type']=='List' and retired_plugins['element']['type']=='String'
    assert retired_plugins['machineLocal'] is True
    snippets = paths[('compositor', 'niri', 'enabledSnippets')]
    assert snippets['type'] == 'List' and snippets['element']['type'] == 'String'
    assert defaults['compositor']['niri']['enabledSnippets'] == []
    assert len(defaults)-1 == 30
    assert paths[('bar','fontScale')]['type']=='Real'
    assert paths[('dock','deadOpacity')]['type']=='Real'
    assert paths[('wallpaper','wallhavenApiKey')]['sensitive']
    assert paths[('bar','screenOverrides')]['machineLocal']
    assert all(not node.get('idField') for node in paths.values())
    assert paths[('bar','widgets','left')]['element']['fields']['instanceSettings']['optional']
    assert paths[('bar','widgets','left')]['element']['open']
    assert paths[('bar','widgets','left')]['element']['fields']['instanceSettings']['open']
    assert 'stringPattern' in paths[('wallpaper','fillColor')]
    rejected = changed = 0
    with tempfile.TemporaryDirectory(prefix='schema-contract-') as name:
        root = Path(name)
        for relative in ('Configs/defaults.json', 'Configs/settings-schema-overlay.json',
                         'Modules/OSD/OSD.qml'):
            dest = root/relative
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/relative,dest)
        def edit(relative, change):
            path = root/relative
            data = json.loads(path.read_text())
            change(data)
            path.write_text(json.dumps(data))
        def restore():
            for relative in INPUTS:
                shutil.copyfile(ROOT/relative,root/relative)
        def overlay_entry(data, path):
            return next(entry for entry in data['entries'] if entry['path'] == path)
        def drop_entry(data, path):
            data['entries'].remove(overlay_entry(data, path))
        for label, reason, change in (
                ('unknown overlay path', "nonexistent paths: [('bar', 'typo')]",
                 lambda d: d['entries'].append({'path':['bar','typo'],'type':'Boolean'})),
                ('missing empty list descriptor', "list requires overlay even when nonempty: ('bar', 'screenOverrides')",
                 lambda d: drop_entry(d, ['bar','screenOverrides'])),
                ('unreviewed identity', 'no unique row identity',
                 lambda d: overlay_entry(d, ['calendar','cards']).update(idField='id')),
                ('cyclic reference', 'cyclic descriptor reference: strings',
                 lambda d: d['definitions'].update(strings={'ref':'strings'})),
                ('open on scalar', 'open is valid only on Record',
                 lambda d: d['definitions']['color'].update(open=True)),
                ('non-Boolean open', 'open must be Boolean',
                 lambda d: d['definitions']['widget'].update(open='yes')),
                ('bad element default', 'default type mismatch at ',
                 lambda d: d['definitions'].update(strings={'type':'List','element':{'type':'Boolean'}}))):
            restore()
            edit(INPUTS[1], change)
            assert_rejected(label, lambda: module.schema(root), reason)
            rejected += 1
        # These edits are valid: they change what is generated, and the production
        # --check gate finds the files that were not generated again.
        restore()
        before = module.outputs(root)
        schema_file, defaults_file = 'Commons/SettingsSchema.qml', 'Helpers/SettingsDefaults.js'
        for label, relative, change, observed, files in (
                ('integral real without its annotation', INPUTS[1], lambda d: drop_entry(d, ['bar','fontScale']),
                 lambda _defaults, nodes: nodes[('bar','fontScale')]['type'] == 'Integer', [schema_file]),
                ('color without its validation', INPUTS[1], lambda d: drop_entry(d, ['wallpaper','fillColor']),
                 lambda _defaults, nodes: 'stringPattern' not in nodes[('wallpaper','fillColor')], [schema_file]),
                ('default value', INPUTS[0], lambda d: d['bar'].update(widgetSpacing=d['bar']['widgetSpacing']+1),
                 lambda values, _nodes: values['bar']['widgetSpacing'] == defaults['bar']['widgetSpacing']+1,
                 [schema_file, defaults_file])):
            restore()
            edit(relative, change)
            changed_defaults, _, changed_paths = module.schema(root)
            assert observed(changed_defaults, changed_paths), label+': the edit had no effect on the schema'
            assert_changed(label, before, module.outputs(root), files)
            changed += 1
    for name,text in module.outputs(ROOT).items():
        assert (ROOT/name).read_bytes()==text.encode(), 'stale: '+name
    print(f'SETTINGS_SCHEMA_SELFTEST: PASS ({rejected} rejected inputs, {changed} valid changes; 37 lists, 30 shards)')
    if args.qml:
        probe = ROOT/'settings-schema-selftest.qml'
        fixture = (ROOT/'Scripts/dev/fixtures/settings-schema.qml').read_text()
        with probe.open('x') as stream:
            stream.write(fixture.replace('"../../../Helpers/SettingsDefaults.js"','"Helpers/SettingsDefaults.js"'))
        try:
            result = subprocess.run(['timeout','20','qs','-p',str(probe),'--no-color'],
                                    env=without_shell_overrides(),capture_output=True,text=True,timeout=25)
            print(result.stdout+result.stderr)
            assert result.returncode==0 and 'SETTINGS_SCHEMA_QML: PASS' in result.stdout+result.stderr
        finally:
            probe.unlink()


if __name__ == '__main__':
    main()
