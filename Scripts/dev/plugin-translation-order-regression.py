#!/usr/bin/env python3
"""Plugin translation publication, through the actual Service and plugin API. Guest only."""
import argparse
import fcntl
import importlib.util
import json
from pathlib import Path
import re
import shutil

from fixture_receipts import receipt_run, stage_receipt
from guest_profile import activate_profile, profile_argument


SPEC = importlib.util.spec_from_file_location(
    'entry_routes', Path(__file__).with_name('plugin-settings-entry-routes-regression.py'))
routes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(routes)
runner = routes.runner
CASES = ('order', 'startup', 'retired', 'fileview')


def instrument(install):
    # Hold production read completions, not Service policy. Only this disposable
    # install is changed, and the fileview case uses a separate pristine copy.
    service = install / 'Services/Plugins/Service.qml'
    original = service.read_text()
    # Bind to the delivery callback, not to the preceding location inputs.
    matches = re.findall(
        r'^\s*(function (?:loadPluginTranslationsAsync|_readPluginTranslation)'
        r'\((?:[A-Za-z_]\w*, )*language, callback\) \{)', original, re.MULTILINE)
    if len(matches) != 1:
        raise RuntimeError(f'expected one translation delivery hook, found {len(matches)}')
    needle, = matches
    service.write_text(original.replace(needle, 'property var _fixtureTranslationDelivery: null\n\n  ' + needle + '''
    const deliver = callback;
    callback = function (...result) {
      if (root._fixtureTranslationDelivery)
        root._fixtureTranslationDelivery(language, () => deliver(...result));
      else
        deliver(...result);
    };''', 1))


def run_case(args, profile, name):
    case, out = args.work_root / name, args.output / name
    case.mkdir()
    out.mkdir()
    routes.seed(case, args.source, 'global-bar', '')
    plugin = case / 'config/plugins/values-fixture'
    manifest = json.loads((plugin / 'manifest.json').read_text())
    manifest['entryPoints']['main'] = 'Main.qml'
    runner.write_json(plugin / 'manifest.json', manifest)
    (plugin / 'Main.qml').write_text('''import QtQuick
Item {
  property var pluginApi
  property string atCreation
  Component.onCompleted: atCreation = pluginApi.currentLanguage + ":" + pluginApi.tr("word")
}
''')
    i18n = plugin / 'i18n'
    i18n.mkdir()
    for code, word in [('en', 'English'), ('fr', 'French'), ('de', 'German')]:
        values = dict(word=word)
        if code == 'en':
            values.update(other='Fallback', items='{count} item', **{'items-plural': '{count} items'})
        runner.write_json(i18n / f'{code}.json', values)
    (i18n / 'es.json').write_text('{broken json\n')
    (i18n / 'it.json').write_text('[]\n')
    routes.select_fixture_version(plugin, manifest['version'])
    install = case / 'install'
    shutil.copytree(args.source, install, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    if name != 'fileview':
        instrument(install)
    text = runner.run_fixture(profile, install, case, out,
                              args.source / 'Scripts/dev/fixtures/plugin-translation-order.qml',
                              extra_env={'PHA_TRANSLATION_CASE': name}, timeout=25)
    if 'TRANSLATION_ORDER: PASS ' + name not in text or any(marker in text for marker in runner.QML_DIAGNOSTICS):
        raise RuntimeError('translation contract failed; see ' + str(out / 'runtime.log'))
    runner.remove_completed_installs(case, out)
    stage_receipt(out / 'result.json', dict(status='PASS', case=name, realService=True))
    print('TRANSLATION_ORDER: PASS', name, flush=True)


@receipt_run
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    for name in ('source', 'work-root', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--case', action='append', choices=CASES)
    args = parser.parse_args()
    profile = activate_profile(args.guest_profile)
    profile.prepare_roots()
    if args.source.resolve() != Path(__file__).resolve().parents[2]:
        parser.error('execute supplied source')
    for path, parent in ((args.work_root, profile.work_base), (args.output, profile.journal_base)):
        if path != path.resolve() or path == parent or not path.is_relative_to(parent) or path.exists():
            parser.error('fresh roots must belong to the verified guest profile')
    with (profile.work_base / '.plugin-settings-host-assets.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        args.work_root.mkdir()
        args.output.mkdir()
        for name in args.case or CASES:
            run_case(args, profile, name)


if __name__ == '__main__':
    main()
