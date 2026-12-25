#!/usr/bin/env python3
"""Folder lists follow outside edits, and only the color output updates favorites.

VM only: run inside the guest's Wayland session, with TMPDIR on its disk.
"""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_core_probe import put_json, require, run_probe

# Wait for the shell's own save, then replace the folder as another program would.
EDIT = '''import os, sys, time
path = os.path.join(os.environ["ATMOSPHERA_CONFIG_DIR"], "settings", "wallpaper.json")
old, new = sys.argv[1:]
for _ in range(100):
    text = open(path).read() if os.path.exists(path) else ""
    if old in text:
        break
    time.sleep(.1)
with open(path + ".edit", "w") as stream:
    stream.write(text.replace(old, new))
os.replace(path + ".edit", path)
'''


def exercise(source, output, work):
    inputs, config = work / 'inputs', work / 'config'
    for name in ('one', 'two'):
        (inputs / name).mkdir(parents=True)
        (inputs / name / 'image.png').write_bytes(b'')
    config.mkdir()
    put_json(config / 'settings.json', {})
    (work / 'edit.py').write_text(EDIT)
    sockets = list(Path('/run/user/1000').glob('niri.*.sock'))
    env = {'WALLPAPER_INPUTS': str(inputs), 'WALLPAPER_EDIT': str(work / 'edit.py'),
           'NIRI_SOCKET': str(sockets[0]) if sockets else ''}
    _, log = run_probe(source, work, output, 'wallpaper-ownership.qml', env, config=config)
    require('WALLPAPER_OWNERSHIP|' in log, f'no report; see {output}/run.log')
    return json.loads(log.split('WALLPAPER_OWNERSHIP|', 1)[1].split('|END', 1)[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if 'TMPDIR' not in os.environ:
        parser.error('set TMPDIR to the disk-backed workspace of the assigned VM')
    output = args.output.resolve()
    output.mkdir(parents=True)
    with TemporaryDirectory(prefix='wo-') as work:
        results = exercise(args.source.resolve(), output, Path(work))
    for name, passed in results.items():
        print('PASS' if passed else 'FAIL', name)
    failed = not all(results.values())
    print('WALLPAPER_OWNERSHIP:', 'FAIL' if failed else 'PASS')
    return failed


if __name__ == '__main__':
    raise SystemExit(main())
