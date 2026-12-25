#!/usr/bin/env python3
"""Check what bars and panels paint and where they take input, VM only.

Usage: python3 -B Scripts/dev/bar-panel-input-regression.py --workspace /guest/disk/fresh-run
"""
import json
import re

from fixture_steps import check, parse_args, run_steps

BAR = dict(position='top', displayMode='auto_hide')
REQUEST = re.compile(r'-> (wl_compositor|wl_region|wl_surface|zwlr_layer_shell_v1)[@#](\d+)\.(\w+)\((.*)\)\s*$')
OBJECT = re.compile(r'(?:wl_region|wl_surface)[@#](\d+)')


def input_regions(log, output):
    """Map each step to the rectangles the output's main surface took input from.

    None means the whole surface, the Wayland default.
    """
    namespace = f'"atmosphera-background-{output}"'
    regions, inputs, surface, steps = {}, {}, None, {}
    for line in log.splitlines():
        step = re.search(r'STEP\|\{"name":"([^"]*)"', line)
        if step:
            steps[step.group(1)] = inputs.get(surface)
        request = REQUEST.search(line)
        if not request:
            continue
        kind, number, call, values = request.groups()
        ids = OBJECT.findall(values)
        if call == 'create_region':
            regions[ids[0]] = []
        elif kind == 'wl_region' and call == 'add':
            regions[number].append(tuple(int(value) for value in values.split(',')))
        elif call == 'set_input_region':
            inputs[number] = list(regions[ids[0]]) if ids else None
        elif call == 'get_layer_surface' and namespace in values:
            surface = ids[0]
    return steps


def takes_input(rectangles, x, y):
    return rectangles is None or any(left <= x < left + width and top <= y < top + height
                                     for left, top, width, height in rectangles)


def centre(rectangle):
    x, y, width, height = rectangle
    return x + width / 2, y + height / 2


def beside(panels, size):
    """A point on the screen that no panel covers."""
    width, height = size
    points = [(x, y) for x in (5, width / 2, width - 5) for y in (height - 5, height / 2, 5)]
    return next(point for point in points if not takes_input([tuple(panel) for panel in panels], *point))


def check_inputs(name, receipt, log):
    """Panels open on the first output; the others show only what is beside them."""
    sizes = json.loads(re.search(r'OUTPUTS\|(.*)', log).group(1))
    return all([check_output(f'{name} {output}', receipt, input_regions(log, output), size, index == 0)
                for index, (output, size) in enumerate(sizes)])


def check_output(name, receipt, regions, size, has_panels):
    results = []
    for step in receipt['steps']:
        title, detail, rectangles = step['name'], step['detail'], regions[step['name']]
        if not isinstance(detail, dict):
            results.append(check(f'{name}: {title}: the main surface takes no input', rectangles == [], rectangles))
            continue
        panels = detail['panels'] if has_panels else []
        for panel in panels:
            results.append(check(f'{name}: {title}: the panel takes input', takes_input(rectangles, *centre(panel)),
                                 (panel, rectangles)))
        outside = takes_input(rectangles, *beside(panels, size))
        wanted = 'dismissible' in title
        results.append(check(f"{name}: {title}: clicks beside panels {'reach the shell' if wanted else 'pass through'}",
                             outside == wanted, rectangles))
    return all(results)


def main():
    args = parse_args(__doc__)
    results = []
    for kind in ('simple', 'framed'):
        receipt, log = run_steps(args, kind, 'bar-panel-input.qml', dict(bar=dict(BAR, barType=kind)),
                                 dict(WAYLAND_DEBUG='client'))
        results += [receipt['passed'], check_inputs(kind, receipt, log)]
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
