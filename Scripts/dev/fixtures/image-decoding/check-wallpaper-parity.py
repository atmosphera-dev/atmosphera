"""Compare wallpaper-fill.qml captures with the frozen shader drawer."""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter


SIZE = (1280, 800)
FILL = (23, 57, 91, 255)
NATIVE = (300, 200)
GEOMETRY_LIMIT = 0.5
# Scan each repeat twice, including a tile near the far edge, to check phase
# and period. Each transform maps source pixel edges to output pixel edges.
TRANSFORMS = {
    'crop': ((0, (SIZE[1] - NATIVE[1] * SIZE[0] / NATIVE[0]) / 2,
              SIZE[0] / NATIVE[0], SIZE[0] / NATIVE[0]),),
    'fit': ((40, 0, 4, 4),),
    'stretch': ((0, 0, SIZE[0] / NATIVE[0], 4),),
    'center': ((490, 300, 1, 1),),
    'repeat': ((0, 0, 1, 1), (900, 600, 1, 1)),
}


def read(directory, mode):
    with Image.open(directory / f'{mode}.png') as image:
        assert image.size == SIZE, (mode, image.size)
        return image.convert('RGBA')


def projections(image, transform):
    x, y, sx, sy = transform

    def edge(axis, along, across, channel, low, high):
        origin, scale, cross_origin, cross_scale = (x, sx, y, sy) if axis == 0 else (y, sy, x, sx)
        target = origin + along * scale
        line = int(cross_origin + across * cross_scale)
        half = (low + high) / 2

        def sample(i):
            return image.getpixel((i, line) if axis == 0 else (line, i))[channel]

        # Interpolate between neighboring pixel centers. Alpha is measured
        # directly, avoiding unstable straight RGB near transparent edges.
        crossings = []
        for i in range(int(target) - 5, int(target) + 5):
            a, b = sample(i), sample(i + 1)
            if (a <= half < b and low < high) or (b < half <= a and low > high):
                crossings.append(i + 0.5 + (half - a) / (b - a))
        assert len(crossings) == 1, (axis, target, line, crossings)
        return crossings[0]

    def interval(axis, lo, hi, across, channel, outside, inside):
        left = edge(axis, lo, across, channel, outside, inside)
        right = edge(axis, hi, across, channel, inside, outside)
        return (left + right) / 2, right - left

    return (
        edge(1, 25, 100, 2, 235, 42),
        edge(0, 150, 48, 0, 205, 62),
        *interval(0, 125, 178, 92, 3, 255, 0),
        *interval(1, 70, 113, 151, 3, 255, 0),
        *interval(0, 253, 289, 150, 0, 62, 250),
        *interval(1, 128, 186, 270, 0, 62, 250),
    )


def combined(channels):
    result = channels[0]
    for channel in channels[1:]:
        result = ImageChops.lighter(result, channel)
    return result


def fill_mask(image):
    return combined(ImageChops.difference(image, Image.new('RGBA', SIZE, FILL)).split()).point(
        lambda value: 255 if value == 0 else 0)


def errors(reference, actual):
    return combined(ImageChops.difference(reference, actual).split())


def compare(base, candidate):
    # Measured on the reference and centered-Cover GPU fixture. Compare
    # premultiplied color at edges: hidden RGB under alpha=0 is not visible.
    edge_limits = {'crop': 13, 'fit': 3, 'stretch': 0, 'center': 24, 'repeat': 24}
    failed = False
    for mode, transforms in TRANSFORMS.items():
        reference, actual = read(base, mode), read(candidate, mode)
        deltas = [round(b - a, 6) for transform in transforms
                  for a, b in zip(projections(reference, transform), projections(actual, transform))]
        max_geometry_error = max(map(abs, deltas))
        # An edge neighborhood is derived only from the frozen reference, never
        # expanded to include displaced features in the candidate.
        radius = 1
        reference_edges = combined([ImageChops.difference(
            channel.filter(ImageFilter.MaxFilter(2 * radius + 1)),
            channel.filter(ImageFilter.MinFilter(2 * radius + 1))) for channel in reference.split()])
        outside_edges = reference_edges.point(lambda value: 255 if value == 0 else 0)
        difference = errors(reference, actual)
        outside = ImageChops.darker(difference, outside_edges).histogram()
        outside_count = sum(outside[1:])
        bands_match = not ImageChops.difference(fill_mask(reference), fill_mask(actual)).getbbox()
        premultiplied = errors(reference.convert('RGBa'), actual.convert('RGBa')).getextrema()[1]
        print(f'{mode}: geometry={deltas}, fill bands={bands_match}, outside={outside_count}, '
              f'peak RGBA={difference.getextrema()[1]}, '
              f'peak premultiplied RGBA={premultiplied}/{edge_limits[mode]}')
        failed |= (not bands_match or max_geometry_error > GEOMETRY_LIMIT or outside_count != 0
                   or premultiplied > edge_limits[mode])
    tiny_match = not errors(read(base, 'tiny-repeat'), read(candidate, 'tiny-repeat')).getbbox()
    print(f'tiny-repeat: exact={tiny_match}')
    return not failed and tiny_match


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    sys.exit(0 if compare(args.baseline, args.candidate) else 1)
