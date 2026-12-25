#!/usr/bin/env python3
"""Discover optional niri config drop-ins supplied by packages or the user."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from settings_profile import saved_sections, settings_profile


def snippet_directories(xdg_config_home=None, xdg_data_dirs=None):
    config = Path(xdg_config_home or os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    if xdg_data_dirs is None:
        xdg_data_dirs = os.environ.get('XDG_DATA_DIRS')
    data = (xdg_data_dirs or '/usr/local/share:/usr/share').split(':')
    return [(Path(path) / 'atmosphera/niri.d', 'system') for path in reversed(data) if Path(path).is_absolute()] + [
        (config.absolute() / 'atmosphera/niri.d', 'user'),
    ]


def parse_snippet_metadata(text, filename):
    metadata = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.startswith('//'):
            break
        key, _, value = line[2:].partition(':')
        if value.strip():
            metadata.setdefault(key.strip().lower(), value.strip())
    return metadata.get('name', Path(filename).stem), metadata.get('description', '')


def is_snippet_id(value):
    return (isinstance(value, str) and value.endswith('.kdl') and not value.startswith('.')
            and '/' not in value and all(ord(char) >= 32 and char != '\x7f' for char in value))


def snippet_paths(directory):
    """Entries that are snippets now, or links that become one with their target."""
    try:
        return [path for path in directory.iterdir()
                if is_snippet_id(path.name) and (path.is_symlink() or path.is_file())]
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return []


def snippet_files(directory):
    return [path for path in snippet_paths(directory) if path.is_file()]


def discover_snippets(xdg_config_home=None, xdg_data_dirs=None):
    entries = {}
    for directory, source in snippet_directories(xdg_config_home, xdg_data_dirs):
        for path in snippet_files(directory):
            try:
                text = path.read_text(encoding='utf-8', errors='replace')
            except FileNotFoundError:
                continue
            except OSError:
                text = ''  # Keep it visible so the compositor can report the read error.
            previous = entries.get(path.name)
            name, description = parse_snippet_metadata(text, path.name)
            entries[path.name] = dict(id=path.name, name=name, description=description, path=str(path),
                                      source=source, overridesSystem=source == 'user' and previous is not None)
    return [entries[key] for key in sorted(entries)]


def resolve_enabled_snippets(enabled_ids, discovered):
    for snippet_id in enabled_ids:
        if not is_snippet_id(snippet_id):
            raise ValueError(f'Invalid niri snippet filename: {snippet_id!r}')
    available = {entry['id']: entry for entry in discovered}
    requested = set(enabled_ids)
    return dict(active=[available[key] for key in sorted(requested & available.keys())],
                missing=sorted(requested - available.keys()))


def configured_snippets(profile):
    for values in saved_sections(profile, 'compositor'):
        niri = values.get('niri')
        enabled = niri.get('enabledSnippets') if isinstance(niri, dict) else None
        if isinstance(enabled, list) and all(is_snippet_id(value) for value in enabled):
            return enabled
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--list', action='store_true')
    command.add_argument('--configured', action='store_true')
    args = parser.parse_args()
    if args.list:
        print(json.dumps(discover_snippets()))
    else:
        for snippet_id in configured_snippets(settings_profile()):
            sys.stdout.buffer.write(os.fsencode(snippet_id) + b'\0')


if __name__ == '__main__':
    main()
