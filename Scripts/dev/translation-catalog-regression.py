#!/usr/bin/env python3
"""Repaired catalog entries through the real I18n and language selector (VM only)."""
import translation_catalog_contract as contract
from translation_probe import parse_args, play, unreached

# Every entry whose placeholder did not match English: language, key, values.
REPAIRED = [
    ('de', 'panels.plugins.uninstalling', {'plugin': 'P1'}),
    ('ku', 'changelog.panel.title', {'version': 'V1'}),
    ('ku', 'panels.display.night-light-auto-schedule-description', {'location': 'L1'}),
    ('ku', 'system.location-display', {'name': 'N1', 'coordinates': 'C1'}),
    ('ku', 'toast.power-profile.profile-name', {'profile': 'P1'}),
    ('nn-NO', 'actions.connect-vpn', {'name': 'N1'}),
    ('nn-NO', 'battery.time-left', {'time': 'T1'}),
    ('nn-NO', 'battery.time-until-full', {'time': 'T1'}),
    ('pl', 'panels.plugins.updating', {}),
    ('pl', 'tooltips.move-to-section', {'section': 'S1'}),
    ('pt', 'panels.about.contributors-description', {'count': 'C1'}),
    ('ro', 'toast.power-profile.profile-name', {'profile': 'P1'}),
    ('sv', 'panels.color-scheme.download-success-description', {'scheme': 'S1'}),
    ('sv', 'panels.indicator.default-value', {'value': 'V1'}),
    ('sv', 'panels.wallpaper.view-mode-cycle-tooltip', {'mode': 'M1'}),
    ('sv', 'session-menu.action-in-seconds', {'action': 'A1', 'seconds': 'S1'}),
    ('sv', 'tooltips.power-profile', {'profile': 'P1'}),
    ('tr', 'panels.plugins.installing', {'plugin': 'P1'}),
    ('tr', 'system.location-display', {'name': 'N1', 'coordinates': 'C1'}),
    ('vi', 'toast.power-profile.profile-name', {'profile': 'P1'}),
]
ADDED = {
    'panels.plugins.sources-edit-tooltip': 'Edit plugin source',
    'panels.plugins.sources-edit-dialog-title': 'Edit plugin source',
    'panels.plugins.sources-edit-dialog-description': 'Change the name or location of this plugin source.',
    'panels.plugins.sources-add-dialog-url-placeholder': 'Repository URL or local folder',
    'panels.plugins.sources-add-dialog-browse': 'Choose a local folder',
    'panels.plugins.sources-add-dialog-browse-title': 'Choose a plugin source folder',
    'panels.plugins.sources-edit-dialog-success': 'Plugin source updated successfully',
    'panels.plugins.sources-edit-dialog-error': 'Failed to update plugin source',
    'toast.mangowcqml-missing': 'Degraded mangowc experience',
    'toast.mangowcqml-missing-desc': 'Install qt6-mangowcqml to enable mangowc integration (workspaces, windows, session config).',
}


def steps():
    added = [{'key': key} for key in ADDED]
    yield {'published': 'en', 'calls': added}
    yield {'select': 'hu', 'published': 'hu', 'calls': [{'key': 'common.result-count', 'count': 7, 'values': {}}] + added}
    # Romanian last: a tree that does not offer it still reports the others.
    for language in sorted({row[0] for row in REPAIRED}, key=lambda code: (code == 'ro', code)):
        calls = [{'key': key, 'values': values} for code, key, values in REPAIRED if code == language]
        yield {'select': language, 'published': language, 'calls': calls + added}


def problems(plan, found, shipped):
    failures = unreached('catalogs', plan, found)
    for step, report in zip(plan, found):
        language = step['published']
        for call, text in zip(step['calls'], report['texts']):
            expected = ADDED.get(call['key'])
            values = ['7'] if 'count' in call else list(call.get('values', {}).values())
            if expected is not None and text != expected:
                failures.append(f'{language} {call["key"]}: {text!r}')
            elif any(value not in text for value in values) or '{' in text or '!!' in text:
                failures.append(f'{language} {call["key"]}: {text!r}')
        if sorted(report['selector']) != sorted(['', *shipped]):
            failures.append(f'{language}: selector offers {report["selector"]}')
    return failures


def main():
    source, output = parse_args(__doc__)
    shipped = [path.stem for path in (source / 'Assets/Translations').glob('*.json')]
    plan = list(steps())
    failures = problems(plan, play(source, output, 'catalogs', plan), shipped)
    saved = [{'published': 'ro', 'calls': []}]
    failures += unreached('saved Romanian', saved, play(source, output, 'saved-romanian', saved, saved='ro'))
    failures += contract.check_tree(source)
    print('\n'.join(sorted(set(failures))))
    print('TRANSLATION_CATALOG:', 'FAIL' if failures else 'PASS')
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
