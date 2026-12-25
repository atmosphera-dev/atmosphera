#!/usr/bin/env python3
"""Check the shipped translation catalogs against English and their callers."""
from collections import Counter
import json
from pathlib import Path
import re
import sys

QML_TREES = ('Commons', 'Modules', 'Services', 'Widgets')
PLACEHOLDER = re.compile(r'\{([^{}]*)\}')
LITERAL_CALL = re.compile(r'\bI18n\.(trp?)\(\s*"([^"]+)"\s*[,)]')
LANGUAGES = re.compile(r'property var availableLanguages:\s*(\[[^\]]*\])')


def _unique_members(pairs):
    members = dict(pairs)
    if len(members) != len(pairs):
        repeated = [key for key, count in Counter(key for key, _ in pairs).items() if count > 1]
        raise ValueError('duplicate key ' + ', '.join(repeated))
    return members


def load_catalog(path):
    catalog = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_members)
    if not isinstance(catalog, dict):
        raise ValueError('expected an object')
    return catalog


def leaves(catalog, prefix=''):
    """Flatten nested objects to {dotted key: value}."""
    flat = {}
    for key, value in catalog.items():
        path = f'{prefix}.{key}' if prefix else key
        if isinstance(value, dict):
            flat.update(leaves(value, path))
        else:
            flat[path] = value
    return flat


def placeholders(text):
    return Counter(PLACEHOLDER.findall(text))


def catalog_errors(name, flat, english):
    """Missing keys fall back to English; present ones must match its placeholders."""
    errors = []
    for key, value in flat.items():
        if key not in english:
            errors.append(f'{name}: {key}: not in en.json')
        elif not isinstance(value, str) or not value:
            errors.append(f'{name}: {key}: expected a nonempty string')
        elif placeholders(value) != placeholders(english[key]):
            errors.append(f'{name}: {key}: placeholders {sorted(placeholders(value))}, '
                          f'expected {sorted(placeholders(english[key]))}')
    return errors


def declared_languages(qml):
    match = LANGUAGES.search(qml)
    if not match:
        raise ValueError('availableLanguages not found')
    return json.loads(match[1])


def inventory_errors(declared, shipped):
    errors = [f'availableLanguages: {code} listed twice' for code, count in Counter(declared).items() if count > 1]
    errors += [f'availableLanguages: {code} has no catalog' for code in sorted(set(declared) - set(shipped))]
    errors += [f'availableLanguages: {code} is shipped but not listed' for code in sorted(set(shipped) - set(declared))]
    return errors


def literal_keys(qml):
    """Keys passed as plain literals. Computed keys are not covered."""
    keys = []
    for function, key in LITERAL_CALL.findall(qml):
        keys += [key] if function == 'tr' else [key, key + '-plural']
    return keys


def caller_errors(name, qml, english):
    return [f'{name}: {key}: not in en.json' for key in literal_keys(qml) if key not in english]


def check_tree(root):
    catalogs, errors = {}, []
    for path in sorted((root / 'Assets/Translations').glob('*.json')):
        try:
            catalogs[path.stem] = leaves(load_catalog(path))
        except ValueError as error:
            errors.append(f'{path.name}: {error}')
    if 'en' not in catalogs:
        return errors + ['en.json: required catalog is missing or invalid']
    english = catalogs['en']
    for code, flat in catalogs.items():
        errors += catalog_errors(code + '.json', flat, english)
    errors += inventory_errors(declared_languages((root / 'Commons/I18n.qml').read_text(encoding='utf-8')), catalogs)
    for tree in QML_TREES:
        for path in sorted((root / tree).rglob('*.qml')):
            errors += caller_errors(str(path.relative_to(root)), path.read_text(encoding='utf-8'), english)
    return errors


if __name__ == '__main__':
    problems = check_tree(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
    print('\n'.join(problems) or 'translation catalogs: clean')
    sys.exit(bool(problems))
