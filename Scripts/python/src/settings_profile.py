#!/usr/bin/env python3
"""Locate and read the settings the shell uses, without starting the shell.

Paths follow Commons/SettingsPaths.qml: the same variables, defaults and
textual cleaning. Keep both in step.
"""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys


@dataclass(frozen=True)
class SettingsProfile:
    config_home: Path
    settings_file: Path
    overrides_dir: Path


def absolute_path(value, directory=None):
    """SettingsPaths.absolute(): clean the text, without resolving links."""
    clean = []
    for part in (value if value.startswith('/') else f'{directory or os.getcwd()}/{value}').split('/'):
        if part == '..':
            del clean[-1:]
        elif part not in ('', '.'):
            clean.append(part)
    return Path('/' + '/'.join(clean))


def settings_profile(environment=None, directory=None):
    environment = os.environ if environment is None else environment
    config_home = absolute_path(environment.get('XDG_CONFIG_HOME') or environment.get('HOME', '') + '/.config', directory)
    config_dir = absolute_path(environment.get('ATMOSPHERA_CONFIG_DIR') or f'{config_home}/atmosphera', directory)
    settings_file = absolute_path(environment.get('ATMOSPHERA_SETTINGS_FILE') or f'{config_dir}/settings.json', directory)
    return SettingsProfile(config_home, settings_file, config_dir / 'settings')


def saved_sections(profile, section):
    """Yield the saved layers of a section: its own file, then the legacy file."""
    for path, legacy in ((profile.overrides_dir / f'{section}.json', False), (profile.settings_file, True)):
        try:
            values = json.loads(path.read_text(encoding='utf-8'))
            values = values.get(section) if legacy else values
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(values, dict):
            yield values


def configured_environment(profile):
    """The saved shortcut environment, or None when nothing is saved."""
    for values in saved_sections(profile, 'bindings'):
        environment = values.get('environment')
        if isinstance(environment, str) and environment:
            return environment
    return None


def legacy_i18n_checked(profile):
    for values in saved_sections(profile, 'inputMethod'):
        if 'legacyI18nChecked' in values:
            return values['legacyI18nChecked'] is True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query', choices=('environment', 'legacy-i18n-checked'))
    args = parser.parse_args()
    profile = settings_profile()
    if args.query == 'legacy-i18n-checked':
        print('yes' if legacy_i18n_checked(profile) else 'no')
        return
    environment = configured_environment(profile)
    if environment is None:
        print(f'No saved shortcut environment in {profile.overrides_dir}/bindings.json or {profile.settings_file}; '
              'using none', file=sys.stderr)
    print(environment or 'none')


if __name__ == '__main__':
    main()
