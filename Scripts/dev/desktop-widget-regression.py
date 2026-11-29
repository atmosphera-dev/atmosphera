#!/usr/bin/env python3
"""Rendered desktop widget checks. Run only in the designated Niri test VMs."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shlex
import subprocess
import time


SOURCE = Path(__file__).resolve().parents[2]
MAIN, EXTERNAL = "Virtual-1", "Virtual-2"


def command(*args):
    return subprocess.check_output(args, timeout=15)


def outputs():
    return json.loads(command("niri", "msg", "-j", "outputs"))


def set_output(name, *args):
    command("niri", "msg", "output", name, *args)
    time.sleep(1)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n")


def shortcut(app, label, x, y, **fields):
    return dict(id="AppShortcut", appId=app, customLabel=label, x=x, y=y,
                scale=1.0, showLabel=True, showBackground=True, roundedCorners=False) | fields


def ipc(*args):
    return command("qs", "-p", str(SOURCE), "ipc", "call", *args)


@contextmanager
def shell(workspace, tag):
    log = workspace / f"{tag}.log"
    with log.open("wb") as stream, subprocess.Popen(
        ["qs", "--no-color", "-p", str(SOURCE)], stdout=stream, stderr=subprocess.STDOUT
    ) as proc:
        try:
            for _ in range(40):
                if proc.poll() is not None:
                    raise RuntimeError(f"cold load failed: {log}")
                try:
                    listing = subprocess.check_output(
                        ["qs", "-p", str(SOURCE), "ipc", "show"],
                        stderr=subprocess.DEVNULL, timeout=5)
                    if b"desktopWidgets" not in listing:
                        raise subprocess.CalledProcessError(1, "ipc show")
                except subprocess.CalledProcessError:
                    time.sleep(0.25)
                else:
                    break
            else:
                raise RuntimeError(f"desktopWidgets IPC was not ready: {log}")
            time.sleep(2)
            yield
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)
    suspect = ("Failed to load configuration", "ReferenceError:", "TypeError:")
    faults = [line for line in log.read_text().splitlines() if any(s in line for s in suspect)]
    assert not faults, f"QML errors: {faults}"


def capture(workspace, tag, output=MAIN):
    path = workspace / f"{tag}.png"
    scale = outputs()[output]["logical"]["scale"]
    command("grim", "-o", output, "-s", str(scale), str(path))
    return path


def crop(path, geometry):
    return command("magick", str(path), "-crop", geometry, "+repage", "-depth", "8", "RGB:-")


def same_crop(a, b):
    # Allow one-byte compositor rounding differences, not shifted icon pixels.
    return len(a) == len(b) and all(abs(x - y) <= 1 for x, y in zip(a, b))


def check_outputs(workspace, settings):
    region = "480x210+100+135"
    first = [shortcut("vim", "Main layout", 112, 150)]
    second = [shortcut("bssh", "Secondary layout", 400, 190)]
    save(settings, dict(enabled=True, monitorWidgets=[dict(name=MAIN, widgets=first),
                                                      dict(name=EXTERNAL, widgets=second)]))
    before = settings.read_bytes()
    assert all(outputs()[name]["logical"] for name in (MAIN, EXTERNAL)), "requires two active outputs"
    try:
        with shell(workspace, "dual-cold-start"):
            a = crop(capture(workspace, "dual-main"), region)
            b = crop(capture(workspace, "dual-secondary", EXTERNAL), region)
            assert not same_crop(a, b), "main and secondary captures must be distinguishable"
            set_output(MAIN, "off")
            assert not outputs().get(MAIN, {}).get("logical"), "expected only external active"
            sole = crop(capture(workspace, "single-external", EXTERNAL), region)
            set_output(MAIN, "on")
            assert same_crop(crop(capture(workspace, "reconnect-main"), region), a), "main layout changed on reconnect"
            assert same_crop(crop(capture(workspace, "reconnect-secondary", EXTERNAL), region), b), "secondary layout changed on reconnect"
        set_output(MAIN, "off")
        with shell(workspace, "single-cold-start"):
            cold = crop(capture(workspace, "cold-single-external", EXTERNAL), region)
            set_output(MAIN, "on")
            assert same_crop(crop(capture(workspace, "cold-reconnect-main"), region), a)
            assert same_crop(crop(capture(workspace, "cold-reconnect-secondary", EXTERNAL), region), b)
    finally:
        if not outputs().get(MAIN, {}).get("logical"):
            set_output(MAIN, "on")
        (workspace / "settings-before.json").write_bytes(before)
        (workspace / "settings-after.json").write_bytes(settings.read_bytes())
    assert settings.read_bytes() == before, "topology must not write widget settings"
    live_ok, cold_ok = same_crop(sole, a), same_crop(cold, a)
    print(f"Main icon crop on sole output: live={live_ok}, cold={cold_ok}; reconnect and settings intact")
    assert live_ok and cold_ok, "sole external output did not render the main layout"
    before = settings.read_bytes().replace(b'"name": "Virtual-1"', b'"name": "@main"')
    settings.write_bytes(before)
    with shell(workspace, "explicit-main-dual-cold-start"):
        assert same_crop(crop(capture(workspace, "explicit-main-cold"), region), a), "logical main disappeared on dual cold start"
        assert same_crop(crop(capture(workspace, "explicit-secondary-cold", EXTERNAL), region), b), "logical main displaced the secondary layout"
    assert settings.read_bytes() == before, "role projection must not write widget settings"
    print("Explicit main and secondary layouts both survived a dual cold start")


class Pixels:
    def __init__(self, path):
        self.width, self.height = map(int, command("magick", "identify", "-format", "%w %h", str(path)).split())
        self.data = command("magick", str(path), "-depth", "8", "RGB:-")
        assert len(self.data) == self.width * self.height * 3

    def at(self, x, y):
        offset = (y * self.width + x) * 3
        return self.data[offset:offset + 3]


def grid_lines(edit, axis):
    # A quiet strip above or beside the fixtures, away from edit controls and bar.
    points = [(i, 611) if axis == "x" else (191, i) for i in range(130, 760)]
    colors = [edit.at(*point) for point in points]
    background = Counter(colors).most_common(1)[0][0]
    changed = [i for i, color in enumerate(colors, 130) if color[2] > background[2] + 8]
    return [i for i in changed if i - 1 not in changed]


def measure(workspace, tag, scale, row):
    plain = Pixels(workspace / f"{tag}-plain.png")
    edit = Pixels(workspace / f"{tag}-edit.png")
    x, y = [round(row[k] * scale) for k in ("x", "y")]
    # Get the opaque tile fill, then follow contiguous runs through it. The
    # border is one logical pixel; use grid stroke proximity at raster precision.
    horizontal = [plain.at(i, y + round(4 * scale)) for i in range(x - 6, x + 180)]
    vertical = [plain.at(x + round(6 * scale), i) for i in range(y - 6, y + 180)]
    bounds = []
    for pixels, origin, axis in ((horizontal, x - 6, "x"), (vertical, y - 6, "y")):
        inside = 6 + round(5 * scale)
        fill = pixels[inside]
        start = next(i + 1 for i in range(inside - 1, -1, -1) if pixels[i] != fill)
        end = next(i for i in range(inside + 1, len(pixels)) if pixels[i] != fill)
        lines = grid_lines(edit, axis)
        assert len(lines) >= 8, f"grid not visible on {axis}: {lines}"
        bounds.append((origin + start, origin + end, lines))
    aligned = []
    for axis, anchor, (start, end, lines) in zip("xy", (x, y), bounds):
        # Infer outer bounds from the single-pixel logical border. The
        # Canvas's antialiased stroke begins just before the cell edge.
        border = round(scale)
        outer = (start - border, end + border)
        errors = [min(abs(edge - (line + 1)) for line in lines) for edge in outer]
        print(f"{tag} {row['customLabel']} {axis}: outer={outer} px, grid errors={errors} px")
        aligned.append(abs(outer[0] - anchor) <= 1 and max(errors) <= 2)
    return all(aligned), bounds[0][0] - round(scale), bounds[0][1] + round(scale)


@contextmanager
def pointer(workspace):
    dev = SOURCE / "Scripts/dev"
    protocol = dev / "wlr-virtual-pointer-unstable-v1.xml"
    header = workspace / "virtual-pointer-client.h"
    code = workspace / "virtual-pointer-protocol.c"
    binary = workspace / "pointer"
    command("wayland-scanner", "client-header", str(protocol), str(header))
    command("wayland-scanner", "private-code", str(protocol), str(code))
    flags = shlex.split(command("pkg-config", "--cflags", "--libs", "wayland-client").decode())
    command("cc", "-I", str(workspace), str(dev / "edge-scroll-test-pointer.c"), str(code), *flags, "-o", str(binary))
    with subprocess.Popen([str(binary)], stdin=subprocess.PIPE, text=True) as proc:
        def send(text):
            proc.stdin.write(text + "\n")
            proc.stdin.flush()
            time.sleep(0.25)
            assert proc.poll() is None, "virtual pointer disconnected"

        try:
            yield send
        finally:
            proc.stdin.close()
            assert proc.wait(timeout=5) == 0


def check_grid(workspace, settings):
    initial = outputs()[MAIN]["logical"]["scale"]
    assert sum(bool(item["logical"]) for item in outputs().values()) == 1, "requires one active output"
    results = []
    try:
        for scale, bar in ((1, "top"), (1.5, "left")):
            tag = f"scale-{scale}-{bar}"
            set_output(MAIN, "scale", str(scale))
            save(settings.with_name("bar.json"), {"position": bar})
            # Same cells at each scale; adjacent on x. The same tile footprint
            # must also end on a painted row, not just a painted column.
            a = shortcut("vim", "Tile A", 260, 198)
            b = shortcut("vim", "Tile B", 560, 342, scale=1.25, showLabel=False) if scale == 1.5 else shortcut("vim", "Tile B", 560, 342)
            save(settings, dict(enabled=True, gridSnap=True, gridSnapScale=True,
                                monitorWidgets=[dict(name=MAIN, widgets=[a, b])]))
            with shell(workspace, tag):
                ipc("desktopWidgets", "edit")
                time.sleep(1)
                logical = outputs()[MAIN]["logical"]
                limits = f"{logical['width']} {logical['height']}"
                with pointer(workspace) as send:
                    send(f"move 590 378 {limits}")
                    send("button 272 1")
                    send(f"move 370 234 {limits}")
                    capture(workspace, f"{tag}-held")
                    send("button 272 0")
                capture(workspace, f"{tag}-edit")
                ipc("desktopWidgets", "edit")
                time.sleep(0.6)
                capture(workspace, f"{tag}-plain")
                saved = json.loads(settings.read_text())["monitorWidgets"][0]["widgets"][1]
                print(f"{tag} released positions: {saved['x']},{saved['y']}")
                probe_x, probe_y = (round((saved[k] + 18) * scale) for k in ("x", "y"))
                probe = f"45x45+{probe_x}+{probe_y}"
                assert same_crop(crop(workspace / f"{tag}-held.png", probe), crop(workspace / f"{tag}-edit.png", probe)), "release moved the preview"
                matched_a, _, a_right = measure(workspace, tag, scale, a)
                matched_b, b_left, _ = measure(workspace, tag, scale, saved)
                results.append(matched_a and matched_b and abs(a_right - b_left) <= 1
                               and (saved["x"], saved["y"]) == (340, 198))
            with shell(workspace, f"{tag}-cold"):
                cold = capture(workspace, f"{tag}-cold")
                region = "260x175+250+177" if scale == 1 else "290x230+375+280"
                assert same_crop(crop(cold, region), crop(workspace / f"{tag}-plain.png", region)), "cold load changed saved placement"
    finally:
        set_output(MAIN, "scale", str(initial))
    assert all(results), f"shortcut edges must meet painted grid strokes: {results}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("outputs", "grid"))
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    runtime = Path(f"/run/user/{os.getuid()}")
    niri, = runtime.glob("niri.*.sock")
    assert Path(os.environ["TMPDIR"]).is_dir(), "set TMPDIR to the guest workspace first"
    workspace.mkdir()
    os.environ.update(XDG_RUNTIME_DIR=str(runtime), NIRI_SOCKET=str(niri),
                      WAYLAND_DISPLAY=niri.name.split(".")[1], QT_QPA_PLATFORM="wayland",
                      DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/bus",
                      ATMOSPHERA_CONFIG_DIR=str(workspace / "profile"),
                      ATMOSPHERA_CACHE_DIR=str(workspace / "cache"),
                      ATMOSPHERA_STATE_DIR=str(workspace / "state"))
    save(workspace / "cache/shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (SOURCE / "VERSION").read_text().strip()}})
    save(workspace / "profile/settings/general.json", {"enableShadows": False})
    settings = workspace / "profile/settings/desktopWidgets.json"
    (check_outputs if args.scenario == "outputs" else check_grid)(workspace, settings)


if __name__ == "__main__":
    main()
