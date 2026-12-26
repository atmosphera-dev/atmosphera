"""Which contracts of Helpers/OwnedProcess.js each production importer relies on.

fixtures/owned-process-consumers.json lists every importer by hand, so a new one
fails until someone says what it needs. The contracts are run by
owned-process-regression.py and, for RUN_APART, owned-process-contract-regression.py.
They qualify the helper's call shapes, not what an importer does with a result.
"""
import json
from pathlib import Path
import re

CATALOG = 'Scripts/dev/fixtures/owned-process-consumers.json'
# The helper function each contract runs through.
CONTRACTS = {'arguments': 'run', 'json-input': 'run', 'environment': 'run', 'exit-status': 'run', 'sequence': 'run',
             'cancel': 'run', 'status-only': 'runStatus', 'built': 'runBuilt', 'stream': 'open', 'bus-lease': 'open',
             'group': 'runGroup', 'group-owner': 'runGroup', 'group-stop': 'stop'}
RUN_APART = {'bus-lease', 'group', 'group-owner', 'group-stop'}
# These only read a result. Any other function counts as a use, known here or not.
READERS = {'ranToEnd', 'exitCode'}
_CALL = re.compile(r'\bOwnedProcess\.(\w+)\s*\(')


def discover(source):
    """{importer: sorted helper functions it calls}. A mention of the file name counts as an
    import: a false hit has to be looked at, a missed importer would go unnoticed."""
    importers = {}
    for path in Path(source).rglob('*.qml'):
        relative = path.relative_to(source)
        if relative.parts[0] == 'Scripts':
            continue
        text = path.read_text()
        if 'OwnedProcess.js' in text:
            importers[str(relative)] = sorted(set(_CALL.findall(text)) - READERS)
    return importers


def catalog_problems(importers, rows):
    """What is wrong between the importers found and the catalog's rows; empty if nothing is."""
    problems = []
    paths = [row['path'] for row in rows]
    problems += [f'listed twice: {path}' for path in sorted({path for path in paths if paths.count(path) > 1})]
    problems += [f'importer without contracts: {path}' for path in sorted(importers.keys() - set(paths))]
    problems += [f'no longer an importer: {path}' for path in sorted(set(paths) - importers.keys())]
    for row in rows:
        path, contracts = row['path'], row['contracts']
        unknown = [name for name in contracts if name not in CONTRACTS]
        problems += [f'unknown contract: {path}: {name}' for name in unknown]
        if path in importers and row['calls'] != importers[path]:
            problems.append(f'calls changed: {path}: {row["calls"]} -> {importers[path]}')
        covered = {CONTRACTS[name] for name in contracts if name not in unknown}
        if covered != set(row['calls']) or not contracts:
            problems.append(f'contracts do not match the calls: {path}')
    return problems


def problems_in(source):
    return catalog_problems(discover(source), json.loads((Path(source) / CATALOG).read_text()))
