#!/usr/bin/env python3
"""Setup: what Finish does with the suggested wallpaper, on new and configured systems.

VM only: run inside the guest's Wayland session, with TMPDIR on its disk.
"""
import argparse
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import zlib

from plugin_core_probe import put_json, require, run_probe

SCENARIOS = ('fresh', 'resetFresh', 'skip', 'unreadable', 'changedFolder', 'configured', 'oneOutput', 'gone', 'pickGone')
# Finish also deploys key bindings. That part is not under test and must not
# reach the guest's own configuration.
STUB = '#!/usr/bin/env bash\nexit 0\n'


def picture(path, color):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = (b'\0' + bytes(color) * 32) * 18
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 32, 18, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def exercise(source, output, work, scenario):
    inputs, config, home = work / 'inputs', work / 'config', work / 'home'
    for index, name in enumerate(('first', 'second', 'one/a', 'one/b', 'two/c', 'two/d')):
        picture(inputs / f'{name}.png', (40 * index, 90, 200 - 30 * index))
    picture(home / 'Pictures/Wallpapers/default.png', (10, 200, 10))
    (inputs / 'unreadable').mkdir()
    (inputs / 'unreadable/broken.png').write_bytes(b'not a picture')
    config.mkdir()
    put_json(config / 'settings.json', {})
    stub = work / 'stub'
    stub.write_text(STUB)
    env = {'SETUP_INPUTS': str(inputs), 'SETUP_SCENARIO': scenario, 'HOME': str(home), 'NIRI_SOCKET': '',
           'XDG_CONFIG_HOME': str(home / '.config'), 'XDG_CACHE_HOME': str(home / '.cache'),
           'XDG_DATA_HOME': str(home / '.local/share')}
    code, log = run_probe(source, work, output, 'setup-wallpaper-choice.qml', env,
                       {'Scripts/bash/atmosphera': stub}, config=config, limit=180)
    require('SETUP_WALLPAPER|' in log, f'no report; see {output}/run.log')
    results = json.loads(log.split('SETUP_WALLPAPER|', 1)[1].split('|END', 1)[0])
    results['reached the end'] = code == 0
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--scenario', choices=SCENARIOS, action='append')
    args = parser.parse_args()
    if 'TMPDIR' not in os.environ:
        parser.error('set TMPDIR to the disk-backed workspace of the assigned VM')
    output = args.output.resolve()
    output.mkdir(parents=True)
    failed = False
    for scenario in args.scenario or SCENARIOS:
        (output / scenario).mkdir()
        with TemporaryDirectory(prefix='sw-') as work:
            results = exercise(args.source.resolve(), output / scenario, Path(work), scenario)
        for name, passed in results.items():
            print('PASS' if passed else 'FAIL', f'{scenario}: {name}', flush=True)
        failed = failed or not all(results.values())
    print('SETUP_WALLPAPER:', 'FAIL' if failed else 'PASS')
    return failed


if __name__ == '__main__':
    raise SystemExit(main())
