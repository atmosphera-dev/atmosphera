"""Run the translation fixture against one source tree inside the test VM."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_core_probe import put_json, run_probe


def parse_args(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if 'TMPDIR' not in os.environ:
        parser.error('set TMPDIR to the disk-backed workspace of the assigned VM')
    args.output.mkdir(parents=True)
    return args.source.resolve(), args.output.resolve()


def reports(log):
    return [json.loads(line.split('TRANSLATIONS|', 1)[1].rsplit('|END', 1)[0])
            for line in log.splitlines() if 'TRANSLATIONS|' in line and '|END' in line]


def play(source, output, name, steps, saved='', system='en_US'):
    """Report each step reached, using a private profile and system locale."""
    destination = output / name
    destination.mkdir()
    env = {'QT_QPA_PLATFORM': 'wayland', 'QT_QUICK_BACKEND': 'software', 'NIRI_SOCKET': '',
           'TRANSLATION_STEPS': json.dumps(steps), 'LANG': system + '.UTF-8', 'LC_ALL': system + '.UTF-8',
           'LANGUAGE': ''}
    with TemporaryDirectory(prefix='tr-') as work:
        config = Path(work) / 'config'
        (config / 'settings').mkdir(parents=True)
        put_json(config / 'settings/general.json', {'language': saved})
        _, log = run_probe(source, Path(work), destination, 'translation-consumers.qml', env, config=config)
    return reports(log)


def unreached(name, steps, found):
    return [f'{name}: {step["published"]} was never published' for step in steps[len(found):]]
