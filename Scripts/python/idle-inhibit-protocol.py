#!/usr/bin/env python3
"""Require native idle inhibition: without it a Wayland inhibitor does nothing.

The caller supplies a finite process deadline.
"""
import sys

from wayland_registry import advertises, exit_status


def supported():
    return advertises(b'zwp_idle_inhibit_manager_v1')


if __name__ == '__main__':
    sys.exit(exit_status(supported, 'Compositor does not provide native idle inhibition.'))
