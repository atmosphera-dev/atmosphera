#!/usr/bin/env python3
"""Exercise the actual desktop acknowledgment decision against authored event/pixel receipts."""
import argparse
import importlib.util
import json
from pathlib import Path

from guest_profile import activate_profile, profile_argument
from image_decoding_fixtures import COLORS, colored_png

SOLID = (18, 52, 86, 255)
# What the desktop acknowledged, and the capture color taken at that moment.
PICTURES = (('/fixtures/frame-1.png', COLORS[1]), ('/fixtures/frame-2.png', COLORS[2]), ('/fixtures/frame-0.png', COLORS[0]),
            ('/fixtures/Motion.webp', COLORS[0]), ('solid://#123456', SOLID))


def receipts(folder, *, path=None, visible=True, transitioning=False, color=None, captured=True, count=len(PICTURES)):
    """Events and captures of one run, with one property of the last picture changed."""
    events = []
    for index, (picture, shown) in enumerate(PICTURES[:count]):
        last = index == count - 1
        events.append(dict(path=path if last and path else picture, visible=visible if last else True,
                           transitioning=transitioning if last else False))
        if captured or not last:
            (folder / ('ack-' + str(index) + '.png')).write_bytes(colored_png(color if last and color else shown))
    return events


# id, changed property, whether the desktop may count as presented
CASES = (
    ('valid', {}, True),
    ('invisible-with-valid-pixels', dict(visible=False), False),
    ('unknown-without-captures', dict(path='/fixtures/unknown-source', captured=False), False),
    ('known-without-captures', dict(captured=False), False),
    ('transitioning', dict(transitioning=True), False),
    ('unknown-with-valid-pixels', dict(path='/fixtures/unknown-source'), False),
    ('unlisted-frame', dict(path='/fixtures/frame-9.png'), False),
    ('cut-off-frame-name', dict(path='/fixtures/frame-'), False),
    ('another-solid-color', dict(path='solid://#654321'), False),
    ('wrong-pixels', dict(color=COLORS[0]), False),
    ('too-few-pictures', dict(count=len(PICTURES) - 1), False),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    profile = activate_profile(args.guest_profile)
    assert args.output == args.output.resolve() and args.output.is_relative_to(profile.journal_base)
    args.output.mkdir(mode=0o700)
    spec = importlib.util.spec_from_file_location('image_regression', Path(__file__).with_name('image-decoding-regression.py'))
    regression = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(regression)
    rows = []
    for name, changes, expected in CASES:
        folder = args.output / name
        folder.mkdir()
        pictures = regression.acknowledged_pictures(receipts(folder, **changes), folder)
        accepted = regression.acknowledged_after_presented(pictures, len(PICTURES))
        rows.append(dict(id=name, passed=accepted is expected, accepted=accepted, expected=expected, pictures=pictures))
        print('CASE ' + name + ': ' + ('PASS' if accepted is expected else 'FAIL'), flush=True)
    profile.verify()
    passed = all(row['passed'] for row in rows)
    (args.output / 'result.json').write_text(json.dumps(dict(passed=passed, cases=rows), indent=2) + '\n')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
