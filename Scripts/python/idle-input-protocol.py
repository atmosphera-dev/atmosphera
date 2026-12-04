#!/usr/bin/env python3
"""Require genuine input-only idle notification, before Quickshell's v1 fallback.

Uses the runtime's libwayland-client registry, with no optional Python packages
or wayland-info dependency. The caller supplies a finite process deadline.
"""
import sys

from wayland_registry import globals_snapshot


def supported():
    globals_ = globals_snapshot()
    return globals_ is not None and any(
        interface == b'ext_idle_notifier_v1' and version >= 2
        for interface, version in globals_.values()
    )


if __name__ == '__main__':
    try:
        ok = supported()
    except (OSError, AttributeError) as error:
        print(str(error), file=sys.stderr)
        ok = False
    if not ok:
        print('Compositor does not provide input-only idle notification (version 2).', file=sys.stderr)
    sys.exit(0 if ok else 1)
