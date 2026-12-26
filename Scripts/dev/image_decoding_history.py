"""The reviewed history in the image manifest: what was found when, and where.

The baseline lists every image site of the shell and the plugins at one pinned
revision each; the research rows link the original findings to it. Both describe
the past: a site that is gone today keeps its row, and
image-decoding-boundary-check.py reports what became of it. Nothing here is ever
updated to match the current tree.
"""
import hashlib
import json
import re

# The first committed inventory, 709e985157f395b524ca3df8406c0a726dd433b3. Taken
# from there, not from the manifest that is checked against them.
BASELINE_COUNT = 1134
BASELINE_SHA256 = 'fc93e1ea5d0f5b1756ac4ad8242cc12367b542ed1d68fff24184ffa9e8440b67'
RESEARCH_COUNT = 171
RESEARCH_SHA256 = '9bd1ab28db88a6da455aca7cdbd7e95bc0bd450d5b69897fe49638b989091c31'
RESEARCH_SOURCE_SHA256 = '217a2a10eca6cb09b67a1b8fd4ef484b9b75afbcac51bd83a8156ac7a88a6a0d'
SOURCE_PINS = {'shell': '702b62f2212a319fd0667386e93e1be8c7f2f4c4', 'plugins': '685169497bd4b0cffe3b6d3aaa6b1225caed474d'}
# The research read the plugins at an earlier revision than the inventory.
RESEARCH_PINS = {'shell': SOURCE_PINS['shell'], 'plugins': '6aa40e5b6e52ac13d7db1cd043cc8cd21f8c3540'}
BASELINE_FIELDS = {'key', 'repository', 'path', 'node', 'nodeSha256', 'disposition'}
# Research rows without one site of their own: a PDF, which is no image, and a
# text format that two sites use.
PDF_ROW, SHARED_FORMAT_ROW = 28, 46
_SHA256 = re.compile(r'[0-9a-f]{64}')


def digest(rows):
    text = json.dumps(rows, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def is_hash(value):
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def is_name(value):
    return isinstance(value, str) and value != ''


def research_targets(row):
    """The baseline keys a research row is about; none for the audited PDF."""
    return list(row['sites']) if 'sites' in row else [row['site']] if row['site'] is not None else []


def duplicates(values):
    seen = set()
    return sorted({value for value in values if value in seen or seen.add(value)})


def baseline_problems(baseline):
    if not isinstance(baseline, dict) or not isinstance(baseline.get('sites'), list):
        return [dict(problem='malformed baseline')]
    problems = []
    if baseline.get('sourcePins') != SOURCE_PINS:
        problems.append(dict(problem='wrong baseline source pins'))
    if baseline.get('researchSha256') != RESEARCH_SOURCE_SHA256:
        problems.append(dict(problem='wrong research source hash'))
    rows = baseline['sites']
    if len(rows) != BASELINE_COUNT:
        problems.append(dict(problem='wrong baseline count', count=len(rows)))
    malformed = [index for index, row in enumerate(rows) if not isinstance(row, dict) or row.keys() != BASELINE_FIELDS
                 or not all(map(is_name, row.values())) or not is_hash(row['nodeSha256'])]
    if malformed:
        return problems + [dict(problem='malformed baseline row', index=index) for index in malformed]
    problems += [dict(problem='duplicate baseline key', site=key) for key in duplicates(row['key'] for row in rows)]
    if digest(sorted(rows, key=lambda row: row['key'])) != BASELINE_SHA256:
        problems.append(dict(problem='changed baseline content'))
    return problems


def is_research_id(value):
    return type(value) is int and 1 <= value <= RESEARCH_COUNT


def target_problems(row, keys):
    """What is wrong with the sites one research row points at."""
    number, site = row['id'], row.get('site')
    if 'sites' in row:
        if site is not None:
            return [dict(problem='research row with both a site and sites', id=number)]
        if number != SHARED_FORMAT_ROW:
            return [dict(problem='research row with an unknown exception', id=number)]
        targets = row['sites']
        if not isinstance(targets, list) or not targets or not all(map(is_name, targets)) or duplicates(targets):
            return [dict(problem='malformed research targets', id=number)]
    elif site is None:
        return [] if number == PDF_ROW else [dict(problem='research row without a site', id=number)]
    elif not is_name(site):
        return [dict(problem='malformed research targets', id=number)]
    else:
        targets = [site]
    return [dict(problem='dangling research target', id=number, site=target) for target in targets if target not in keys]


def research_problems(rows, keys):
    if not isinstance(rows, list):
        return [dict(problem='malformed research rows')]
    malformed = [index for index, row in enumerate(rows) if not isinstance(row, dict) or not is_research_id(row.get('id'))
                 or not is_name(row.get('repository')) or not is_name(row.get('path')) or not is_name(row.get('reconciliation'))]
    if malformed:
        return [dict(problem='malformed research row', index=index) for index in malformed]
    ids = [row['id'] for row in rows]
    problems = [dict(problem='duplicate research id', id=number) for number in duplicates(ids)]
    problems += [dict(problem='missing research id', id=number) for number in range(1, RESEARCH_COUNT + 1) if number not in ids]
    for row in rows:
        if row.get('historicalRevision') != RESEARCH_PINS.get(row['repository']):
            problems.append(dict(problem='wrong historical revision', id=row['id']))
        if not is_hash(row.get('contextSha256')):
            problems.append(dict(problem='malformed research hash', id=row['id']))
        problems += target_problems(row, keys)
    if digest(sorted(rows, key=lambda row: row['id'])) != RESEARCH_SHA256:
        problems.append(dict(problem='changed research content'))
    return problems


def history_problems(manifest):
    """Everything in the manifest's history that is not the reviewed original; empty if it is."""
    baseline = manifest.get('baseline')
    rows = baseline.get('sites') if isinstance(baseline, dict) else None
    keys = {row['key'] for row in rows if isinstance(row, dict) and is_name(row.get('key'))} if isinstance(rows, list) else set()
    return baseline_problems(baseline) + research_problems(manifest.get('researchRows'), keys)


def research_outcomes(rows, final):
    """What became of each research row's sites; final maps a baseline key to its state today."""
    return [dict(id=row['id'], outcomes={target: final[target] for target in research_targets(row)} or row['reconciliation'])
            for row in rows]
