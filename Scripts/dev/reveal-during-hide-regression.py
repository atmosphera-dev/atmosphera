#!/usr/bin/env python3
"""Check tooltip click-through and repeated pill/tooltip reveals during hide, VM only.

Usage: python3 -B Scripts/dev/reveal-during-hide-regression.py --workspace /guest/disk/fresh-run
"""
import subprocess

from fixture_steps import parse_args, run_steps


def build_pointer(source, build):
    """Build the suite's real compositor pointer in its disk-backed workspace."""
    build.mkdir()
    protocol = source / 'Scripts/dev/wlr-virtual-pointer-unstable-v1.xml'
    for mode, name in (('client-header', 'virtual-pointer-client.h'), ('private-code', 'virtual-pointer-protocol.c')):
        subprocess.run(['wayland-scanner', mode, str(protocol), str(build / name)], check=True, timeout=15)
    flags = subprocess.run(['pkg-config', '--cflags', '--libs', 'wayland-client'], check=True,
                           capture_output=True, text=True, timeout=15).stdout.split()
    subprocess.run(['cc', '-Wall', '-Werror', '-I', str(build), str(source / 'Scripts/dev/edge-scroll-test-pointer.c'),
                    str(build / 'virtual-pointer-protocol.c'), *flags, '-o', str(build / 'pointer')],
                   check=True, timeout=30)
    return build / 'pointer'


def main():
    args = parse_args(__doc__)
    pointer = build_pointer(args.source, args.workspace / 'pointer-build')
    # Slow enough for a step to see a hide in progress.
    settings = dict(general=dict(animationSpeed=0.5), ui=dict(tooltipsEnabled=True))
    results = [run_steps(args, name, fixture, settings, env={'TOOLTIP_TEST_POINTER': str(pointer)})[0]['passed']
               for name, fixture in (('pills', 'bar-pill-transition.qml'), ('tooltips', 'tooltip-reveal.qml'))]
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
