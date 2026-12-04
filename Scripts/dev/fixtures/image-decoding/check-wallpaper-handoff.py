"""Assert that the drawer retains image pixels throughout each live fill change."""

import sys
from pathlib import Path

from PIL import Image


def check_handoff(captures):
    failed = False
    for mode in ('fit', 'stretch', 'center', 'repeat'):
        frames = sorted(captures.glob(f'handoff-{mode}-*.png'))
        assert frames, f'{mode}: no frames observed during the fill change'
        for frame in frames:
            # The asymmetric fixture has opaque red, green, blue and yellow
            # regions in every mode. Neither transparent nor fill pixels count.
            with Image.open(frame) as image:
                has_image = any(count and color in {
                    (205, 35, 42, 255), (62, 208, 91, 255), (40, 90, 235, 255), (250, 173, 18, 255)
                } for count, color in image.convert('RGBA').getcolors(image.width * image.height))
            if not has_image:
                print(f'{frame.name}: blank frame')
                failed = True
        print(f'{mode}: checked {len(frames)} rendered frames')
    return not failed


if __name__ == '__main__':
    sys.exit(0 if check_handoff(Path(sys.argv[1])) else 1)
