#!/usr/bin/env python3
"""Report the workspace protocol used by Quickshell's generic backend."""
import sys

from wayland_registry import globals_snapshot


def main():
    try:
        globals_ = globals_snapshot()
    except (OSError, AttributeError) as error:
        print(error, file=sys.stderr)
        return 1
    if globals_ is None:
        print('Could not read Wayland workspace globals.', file=sys.stderr)
        return 1
    supported = any(interface == b'ext_workspace_manager_v1' for interface, _ in globals_.values())
    print('supported' if supported else 'unsupported')
    return 0


if __name__ == '__main__':
    sys.exit(main())
