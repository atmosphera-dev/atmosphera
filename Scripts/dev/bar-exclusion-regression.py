#!/usr/bin/env python3
"""Verify the actual layer-shell reservations for normal and framed bars."""

import re
import tempfile
from pathlib import Path

from plugin_core_probe import parse_guest_args, put_json, require, run_probe


def check(source, output, env, mode, expected):
    output.mkdir()
    with tempfile.TemporaryDirectory(prefix="excl-") as sandbox:
        work = Path(sandbox)
        settings = work / "config/settings"
        settings.mkdir(parents=True)
        put_json(settings / "bar.json", {"barType": mode, "position": "top",
                                         "displayMode": "always_visible"})
        rc, log = run_probe(source, work, output, "bar-exclusion-probe.qml",
                            dict(env, WAYLAND_DEBUG="client"))
    require(rc == 0, f"{mode}: probe failed (rc={rc}; see {output}/run.log)")
    # zwlr_layer_surface_v1.anchor: top=1, bottom=2, left=4, right=8.
    actual = set()
    surfaces = re.findall(r'get_layer_surface\(new id (zwlr_layer_surface_v1[@#]\d+),.*?"atmosphera-bar-exclusion-([^-]+)-', log)
    for surface, edge in surfaces:
        calls = re.escape(surface)
        anchors = re.findall(calls + r"\.set_anchor\((\d+)\)", log)
        zones = re.findall(calls + r"\.set_exclusive_zone\((-?\d+)\)", log)
        if anchors and zones and int(zones[-1]) > 0:
            actual.add((edge, int(anchors[-1])))
    require(actual == expected, f"{mode}: expected {expected}, got {actual} (surfaces: {surfaces})")
    print(f"EXCLUSION_PASS: {mode}: {sorted(actual)}")


if __name__ == "__main__":
    source, output, env = parse_guest_args(__doc__)
    expected = {"simple": {("top", 13)}, "framed": {("top", 13), ("bottom", 14), ("left", 4), ("right", 8)}}
    errors = []
    for mode, edges in expected.items():
        try:
            check(source, output / mode, env, mode, edges)
        except AssertionError as exc:
            errors.append(str(exc))
    if errors:
        raise SystemExit("\n".join(errors))
