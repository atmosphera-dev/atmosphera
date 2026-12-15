#!/usr/bin/env python3
"""Apply an application's owned TOML settings without rewriting user content."""

import argparse
from functools import partial
import sys

from config_toml import (
    ALACRITTY_THEME, capture_file, edit_file, starship_palette,
    transform_alacritty, transform_starship, transform_walker, transform_yazi,
)


def apply_theme(app, path, *, theme_path=ALACRITTY_THEME, palette_file=None):
    """Validate required inputs before handing the target to the shared owner."""
    if app == 'alacritty':
        transform = partial(transform_alacritty, theme_path=theme_path)
    elif app == 'yazi':
        transform = transform_yazi
    elif app == 'walker':
        transform = transform_walker
    elif app == 'starship':
        if palette_file is None:
            raise ValueError('Missing generated Starship palette path')
        generated = capture_file(palette_file).content.decode('utf-8')
        starship_palette(generated)
        transform = partial(transform_starship, generated_source=generated)
    else:
        raise ValueError(f'Unknown TOML application: {app}')
    return edit_file(path, transform, allow_missing=app != 'walker', allow_bom=app == 'alacritty')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    applications = parser.add_subparsers(dest='app', required=True)
    for app in ('alacritty', 'yazi', 'walker', 'starship'):
        command = applications.add_parser(app)
        command.add_argument('path', help='Application configuration file')
        if app == 'alacritty':
            command.add_argument('--theme-path', default=ALACRITTY_THEME)
        elif app == 'starship':
            command.add_argument('--palette-file', required=True)
    try:
        arguments = vars(parser.parse_args(argv))
    except SystemExit as status:
        return status.code
    try:
        apply_theme(**arguments)
    except (OSError, ValueError) as error:
        print(f'Error applying {arguments["app"]} TOML theme: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
