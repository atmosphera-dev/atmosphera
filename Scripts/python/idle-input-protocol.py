#!/usr/bin/env python3
"""Require genuine input-only idle notification, before Quickshell's v1 fallback.

Uses the runtime's libwayland-client registry, with no optional Python packages
or wayland-info dependency. The caller supplies a finite process deadline.
"""
import sys

from wayland_registry import advertises, exit_status


def supported():
    return advertises(b'ext_idle_notifier_v1', 2)


if __name__ == '__main__':
    sys.exit(exit_status(supported, 'Compositor does not provide input-only idle notification (version 2).'))
