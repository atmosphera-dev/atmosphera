#!/usr/bin/env python3
"""Check that showing a pill or tooltip again during its hide wins, VM only.

Usage: python3 -B Scripts/dev/reveal-during-hide-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps


def main():
    args = parse_args(__doc__)
    # Slow enough for a step to see a hide in progress.
    settings = dict(general=dict(animationSpeed=0.5), ui=dict(tooltipsEnabled=True))
    results = [run_steps(args, name, fixture, settings)[0]['passed']
               for name, fixture in (('pills', 'bar-pill-transition.qml'), ('tooltips', 'tooltip-reveal.qml'))]
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
