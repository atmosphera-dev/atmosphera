#!/usr/bin/env python3
"""Check that a clicked tab and the panel behind it stay in step afterwards, VM only.

Needs a session with two outputs.
Usage: python3 -B Scripts/dev/panel-tabs-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps


def main():
    args = parse_args(__doc__)
    data = args.workspace / 'applications-data'
    (data / 'applications').mkdir(parents=True)
    for name, category in (('Tab Picture', 'Graphics'), ('Tab Browser', 'Network')):
        (data / 'applications' / (name.replace(' ', '-').lower() + '.desktop')).write_text(
            f'[Desktop Entry]\nType=Application\nName={name}\nExec=/usr/bin/true\nCategories={category};\n')
    settings = dict(wallpaper=dict(enabled=True, linkLightAndDarkWallpapers=False, setWallpaperOnAllMonitors=False),
                    appLauncher=dict(showCategories=True))
    receipt, _log = run_steps(args, 'panel-tabs', 'panel-tabs.qml', settings, env=dict(XDG_DATA_HOME=str(data)))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
