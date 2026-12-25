#!/usr/bin/env python3
"""Random editors, saves, failures and outside changes against a plain reference, VM only.

Usage: settings-edit-model-regression.py [--seeds N] [--first N]
"""
import argparse
import json

from service_fixture import ROOT, probe, service_fixture

RUN = probe('    function run(from: int, to: int): string { return Model.runAll(from, to); }', 'import "Model.js" as Model')
QUEUE, LISTS = 'Helpers/SettingsEditQueue.js', 'Helpers/SettingsListCommands.js'
# Each breaks one rule. The model has to notice every one of them.
FAULTS = [
    ('new rows ignore rows added since', QUEUE, 'index : index + size.grown', 'index : index'),
    ('shown rows move with the added ones', QUEUE, 'return index < size.kept ?', 'return index < 0 ?'),
    ('a removed row still counts as shown', QUEUE, '            size.kept--;', '            size.kept;'),
    ('an added row does not count', QUEUE, '            size.kept++;', '            size.kept;'),
    ('a copy is made again', QUEUE, 'return !done;', 'return true;'),
    ('moved rows count as kept', QUEUE, 'return step.kept;', 'return true;'),
    ("another writer's rows count as kept", QUEUE, 'return kept && from === to ? copies : null;', 'return copies;'),
    ('later edits overtake', QUEUE, 'blocked = blocked.concat(entry.keys);', ''),
    ('an edit gets two turns', QUEUE, 'entry.run(store.ready);', 'entry.run(store.ready); entry.run(store.ready);'),
    ('a turn is dropped', QUEUE, 'waiting.splice(i, 1);', 'waiting.splice(i, 1); if (waiting.length === 2) continue;'),
    ('removals are not noticed', LISTS, 'edit.op === "remove" || edit.op === "move" || (edit.op === "insert"', 'edit.op === "move" || (edit.op === "insert"'),
    ('replaced monitor lists are not noticed', LISTS, 'else if (edit.field === "widgets") disturbed[target] = true;', ''),
    ('a refusal after closing is not reported', LISTS, 'queue.unheard(code);', 'void code;'),
]
CHUNK = 50
COUNTS = ('asked', 'admitted', 'afterWait', 'ontoGrown', 'copiedBefore', 'refused', 'unheard')


def useful(totals, seeds):
    """Refusing everything would be safe too, and useless."""
    return (totals['admitted'] > seeds and totals['afterWait'] > seeds / 20 and totals['ontoGrown'] > seeds / 100
            and totals['copiedBefore'] > seeds / 500)


def model(first, count, fault=None):
    with service_fixture('edit-model') as fixture:
        (fixture.shell / 'Model.js').write_text((ROOT / 'Scripts/dev/fixtures/settings-edit-model.js').read_text())
        if fault:
            path = fixture.shell / fault[1]
            source = path.read_text()
            assert source.count(fault[2]) == 1, fault
            path.write_text(source.replace(fault[2], fault[3]))
        fixture.start(RUN)
        problems, found, totals = 0, [], dict.fromkeys(COUNTS, 0)
        for start in range(first, first + count, CHUNK):
            part = json.loads(fixture.call('run', start, min(start + CHUNK, first + count)))
            problems += part['problems']
            found += part['first']
            for name, value in part['totals'].items():
                totals[name] += value
            if fault and problems:
                break
        return problems, found, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', type=int, default=4000)
    parser.add_argument('--first', type=int, default=1)
    args = parser.parse_args()
    problems, found, totals = model(args.first, args.seeds)
    print(f'{args.seeds} sequences: {problems} problems, {json.dumps(totals)}')
    for text in found[:3]:
        print('FAIL', text)
    # A fault only counts as noticed where the unbroken code has none.
    if problems or not useful(totals, args.seeds):
        print('SETTINGS_EDIT_MODEL: FAIL')
        return 1
    missed = 0
    for fault in FAULTS:
        count, texts, totals = model(args.first, 1500, fault)
        noticed = count > 0 or not useful(totals, 1500)
        missed += not noticed
        print('PASS' if noticed else 'FAIL', 'noticed:', fault[0], '|', (texts or ['only refusals'])[0][:140])
    ok = not missed
    print('SETTINGS_EDIT_MODEL:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
