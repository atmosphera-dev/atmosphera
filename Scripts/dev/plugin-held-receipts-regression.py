#!/usr/bin/env python3
"""A settings page stays busy, and nothing acts, until a saved value is read back.

Runs the catalog, page action and effect fixtures on the real settings popup and native
writer, each once to save and once from a cold start. Named guest only.
"""
from fixture_receipts import receipt_run, stage_receipt
import argparse
import fcntl
import importlib.util
import json
from pathlib import Path
import shutil

from guest_profile import activate_profile, profile_argument

SPEC = importlib.util.spec_from_file_location('host_regression', Path(__file__).with_name('plugin-settings-host-assets-regression.py'))
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
# fixture file, end marker, plugin, saved key, value on disk at the end
CASES = dict(catalog=('plugin-catalog-pages.qml', 'I4_CATALOG', 'hello-world', 'message', 'final words'),
             actions=('plugin-page-actions.qml', 'I4_PAGE_ACTIONS', 'weather-indicator', 'label', 'second'),
             effects=('plugin-settings-effects.qml', 'I4_PLUGIN_EFFECTS', 'i4-effect', 'label', 'fourth'))


def install(config, source, name):
    """Copy an authored plugin under this name and return its manifest."""
    target = config / 'plugins' / name
    shutil.copytree(FIXTURES / 'held-receipts' / source, target)
    manifest = dict(json.loads((target / 'manifest.json').read_text()), id=name)
    runner.write_json(target / 'manifest.json', manifest)
    runner.select_fixture_version(target)
    return manifest


def prepare(name, case, config):
    """Write the case's plugins, saved files and inputs. Return its environment."""
    _fixture, _marker, plugin, key, value = CASES[name]
    manifest = install(config, plugin, plugin)
    if name == 'catalog':
        row = dict(manifest=manifest, key=key, field='valueMessage', finalValue=value, buffers=['valueMessage'])
        # A second plugin whose saved file can't be replaced until the fixture repairs its folder.
        install(config, plugin, 'i4-catalog-fail')
        readonly = case / 'readonly'
        readonly.mkdir()
        runner.write_json(readonly / 'preferences.json', dict(opaque=dict(keep=True)))
        (config / 'settings/plugins/i4-catalog-fail.json').symlink_to(readonly / 'preferences.json')
        repair = case / 'repair.py'
        repair.write_text(f'import os\nos.chmod({str(readonly)!r}, 0o755)\n')
        readonly.chmod(0o555)
        env = dict(I4_CATALOG_REPAIR=str(repair), I5_PLUGIN_SEED=str(FIXTURES / 'plugin-preference-seed.py'))
    elif name == 'actions':
        row = dict(plugin=plugin, manifest=manifest, action='closePanel', field='value', key=key, finalValue=value)
        env = dict(I4_ACTION_FAULT=str(FIXTURES / 'plugin-effect-fault.py'), I5_PLUGIN_SEED=str(FIXTURES / 'plugin-preference-seed.py'))
    else:
        row = dict(manifest=manifest, field='value', key=key, savedValue='second', retryValue='third', staleValue=value)
        runner.write_json(config / 'settings/plugins/i4-effect.json', dict(label='first', opaque=dict(keep=True)))
        env = dict(I4_EFFECT_FAULT=str(FIXTURES / 'plugin-effect-fault.py'))
    inputs = case / 'inputs.json'
    runner.write_json(inputs, [row])
    return dict(env, **{dict(catalog='I4_CATALOG_INPUTS', actions='I4_ACTION_INPUTS', effects='I4_EFFECT_INPUTS')[name]: str(inputs)})


@receipt_run
def run(args, profile, name):
    fixture, marker, plugin, key, value = CASES[name]
    case, out = args.work_root / name, args.output / name
    case.mkdir()
    out.mkdir()
    config = case / 'effect-config'  # The name plugin-effect-fault.py accepts.
    for folder in (config / 'settings/plugins', case / 'cache', case / 'state'):
        folder.mkdir(parents=True)
    runner.write_json(config / 'settings.json', dict(settingsVersion=62))
    shell = case / 'install'
    shutil.copytree(args.source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    entry = shell / fixture  # The shell starts from its root, so the imports do too.
    entry.write_text((FIXTURES / fixture).read_text().replace('"../../../Helpers/', '"Helpers/')
                     .replace('"plugin-editor-probe.js"', '"Scripts/dev/fixtures/plugin-editor-probe.js"'))
    env = dict(prepare(name, case, config), PHA_WORK_BASE=str(profile.work_base), ATMOSPHERA_CONFIG_DIR=str(config),
               ATMOSPHERA_SETTINGS_FILE=str(config / 'settings.json'))
    try:
        for leg, end in (('save', 'SAVED_PASS'), ('restart', 'RESTART_PASS')):
            (out / leg).mkdir()
            text = runner.run_fixture(profile, shell, case, out / leg, entry, installed=True,
                                      extra_env=dict(env, I4_VERIFY='1' if leg == 'restart' else '0'), timeout=130)
            if f'{marker}: {end}' not in text or any(error in text for error in ('TypeError:', 'ReferenceError:', 'SyntaxError:', '_ASSERT:')):
                raise RuntimeError(f'{name} {leg}: missing end marker or runtime errors; see runtime.log')
        saved = json.loads((config / 'settings/plugins' / (plugin + '.json')).read_text())
        if saved[key] != value or not saved['opaque']['keep']:
            raise RuntimeError(f'{name}: unexpected saved file: {saved}')
    finally:
        for folder in (config / 'settings/plugins', case / 'readonly'):
            if folder.is_dir():
                folder.chmod(0o755)
    stage_receipt(out / 'result.json', dict(status='PASS', case=name, legs=['save', 'restart'], saved=saved))
    print('CASE held-receipts.' + name + ': PASS', flush=True)


@receipt_run
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    for name in ('source', 'work-root', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--case', choices=tuple(CASES))
    args = parser.parse_args()
    profile = activate_profile(args.guest_profile)
    profile.prepare_roots()
    if Path(__file__).resolve() != args.source.resolve() / 'Scripts/dev' / Path(__file__).name:
        parser.error('execute supplied source')
    for path, parent in ((args.work_root, profile.work_base), (args.output, profile.journal_base)):
        if path != path.resolve() or path == parent or not path.is_relative_to(parent):
            parser.error('fresh roots must belong to the explicit guest profile')
    with (profile.work_base / '.plugin-settings-host-assets.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        args.work_root.mkdir()
        args.output.mkdir()
        cases = (args.case,) if args.case else tuple(CASES)
        for name in cases:
            run(args, profile, name)
        runner.remove_completed_installs(args.work_root, args.output)
        stage_receipt(args.output / 'result.json', dict(status='PASS', cases=list(cases)))
        print('PLUGIN_HELD_RECEIPTS: PASS', flush=True)


if __name__ == '__main__':
    main()
