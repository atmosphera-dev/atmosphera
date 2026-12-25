#!/usr/bin/env python3
"""Rendered shader pixels: opacity, premultiplied colors and edges (VM only).

Run inside the guest's Wayland session. --baseline renders another tree and checks
that opaque colors look the same in both. "magick" reads the saved images.
"""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from plugin_core_probe import put_json, require, run_probe

TILE, COLUMNS = 64, 6
TOLERANCE = 6
CENTER, EDGE = (32, 32), (0, 32)
CLEAR = (None, None, None, 0)
RED, GREEN = (255, 0, 0), (0, 255, 0)
# name, then {pixel: straight RGBA}. Order is shared with fixtures/shader-contracts.qml.
TILES = [
    ('picker red at half opacity', {CENTER: (64, 128, 128, 128)}),
    ('picker green at half opacity', {CENTER: (128, 64, 128, 128)}),
    ('picker blue at half opacity', {CENTER: (128, 128, 64, 128)}),
    ('picker hue at half opacity', {CENTER: (96, 128, 64, 128)}),
    ('picker saturation at half opacity', {CENTER: (96, 128, 128, 128)}),
    ('picker value at half opacity', {CENTER: (32, 64, 64, 128)}),
    ('picker at full opacity', {CENTER: (64, 128, 128, 255)}),
    ('rain over a translucent source', {CENTER: (*RED, 128), EDGE: (*RED, 64)}),
    ('rain at half opacity', {CENTER: (*RED, 64)}),
    # Worked out from the formulas in weather_sun.frag; without its reflections it is (91, 86, 65).
    ('sun', {(45, 13): (123, 117, 88, 255)}),
    ('primary graph line', {CENTER: (*RED, 128), (32, 8): CLEAR}),
    ('secondary graph line at half opacity', {CENTER: (*GREEN, 64), (32, 8): CLEAR}),
    ('graph line without antialiasing', {CENTER: (*RED, 128), (32, 8): CLEAR}),
    ('graph fill', {CENTER: (*RED, 63)}),
    ('mirrored wave', {CENTER: (*GREEN, 128), (32, 4): CLEAR}),
    ('linear wave at half opacity', {CENTER: (*GREEN, 64), (32, 4): CLEAR}),
    ('vertical wave', {CENTER: (*GREEN, 128), (4, 32): CLEAR}),
    ('silent wave', {(32, 16): CLEAR}),
]
# Opaque tiles checked by value: an older tree may have no defined result to compare with.
OPAQUE = {'graph line without antialiasing': {CENTER: (*RED, 255), (32, 8): CLEAR}}


def pixels(image):
    return subprocess.check_output(['timeout', '10', 'magick', str(image), '-depth', '8', 'rgba:-'], timeout=15)


def pixel(raw, tile, point):
    x, y = tile % COLUMNS * TILE + point[0], tile // COLUMNS * TILE + point[1]
    start = (y * COLUMNS * TILE + x) * 4
    return tuple(raw[start:start + 4])


def matches(actual, expected):
    return all(want is None or abs(have - want) <= TOLERANCE for have, want in zip(actual, expected))


def contract_errors(sheet, raw, contracts):
    return [f'{sheet} {name} at {point}: {pixel(raw, tile, point)}, expected {expected}'
            for tile, (name, _) in enumerate(TILES) for point, expected in contracts.get(name, {}).items()
            if not matches(pixel(raw, tile, point), expected)]


def largest_difference(first, second):
    require(len(first) == len(second), 'sheets differ in size')
    return max(abs(a - b) for tile, (name, _) in enumerate(TILES) if name not in OPAQUE
               for y in range(TILE) for x in range(TILE)
               for a, b in zip(pixel(first, tile, (x, y)), pixel(second, tile, (x, y))))


def render(source, output):
    """Return the translucent and opaque sheets rendered from one tree."""
    output.mkdir()
    sockets = list(Path('/run/user/1000').glob('niri.*.sock'))
    env = {'SHADER_OUTPUT': str(output), 'NIRI_SOCKET': str(sockets[0]) if sockets else '', 'QT_SCALE_FACTOR': '1'}
    with TemporaryDirectory(prefix='sh-') as work:
        config = Path(work) / 'config'
        config.mkdir()
        put_json(config / 'settings.json', {})
        code, log = run_probe(source, Path(work), output, 'shader-contracts.qml', env, config=config)
    require(code == 0 and 'SHADERS|' in log, f'fixture exit {code}; see {output}/run.log')
    print(output.name, 'graphics API', log.split('SHADERS|', 1)[1].split()[0])
    return pixels(output / 'translucent.png'), pixels(output / 'opaque.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if 'TMPDIR' not in os.environ:
        parser.error('set TMPDIR to the disk-backed workspace of the assigned VM')
    output = args.output.resolve()
    output.mkdir(parents=True)
    translucent, opaque = render(args.source.resolve(), output / 'source')
    failures = contract_errors('translucent', translucent, dict(TILES)) + contract_errors('opaque', opaque, OPAQUE)
    if args.baseline:
        difference = largest_difference(opaque, render(args.baseline.resolve(), output / 'baseline')[1])
        print('largest opaque difference from baseline:', difference)
        failures += [f'opaque sheet differs from baseline by {difference}'] if difference > TOLERANCE else []
    print('\n'.join(failures))
    print('SHADER_CONTRACTS:', 'FAIL' if failures else 'PASS')
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
