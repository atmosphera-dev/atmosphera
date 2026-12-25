#!/usr/bin/env python3
"""Check that the Control Center controls the brightness of its own output, VM only.

Needs a Wayland session with two outputs.
Usage: python3 -B Scripts/dev/control-center-brightness-regression.py --workspace /guest/disk/fresh-run
"""
import os

from fixture_steps import check, parse_args, run_steps

BRIGHTNESSCTL = '''#!/bin/sh
percent=${4%\\%}
echo "$percent" > "$BACKLIGHT/$2/brightness"
'''


def main():
    args = parse_args(__doc__)
    backlight, programs = args.workspace / 'backlight', args.workspace / 'bin'
    for name, level in (('first', 80), ('second', 30)):
        device = backlight / name
        device.mkdir(parents=True)
        (device / 'brightness').write_text(f'{level}\n')
        (device / 'max_brightness').write_text('100\n')
    programs.mkdir()
    (programs / 'brightnessctl').write_text(BRIGHTNESSCTL)
    (programs / 'brightnessctl').chmod(0o755)
    receipt, _log = run_steps(args, 'brightness', 'control-center-brightness.qml',
                              dict(brightness=dict(enableDdcSupport=False),
                                   controlCenter=dict(cards=[dict(id='brightness-card', enabled=True)])),
                              dict(BACKLIGHT=str(backlight), PATH=f'{programs}:{os.environ["PATH"]}'))
    levels = [(backlight / name / 'brightness').read_text().strip() for name in ('first', 'second')]
    return 0 if check('only the second backlight was written', levels == ['80', '31'], levels) and receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
