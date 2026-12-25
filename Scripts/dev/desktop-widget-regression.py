#!/usr/bin/env python3
"""Rendered desktop widget checks. Run only in the designated Niri test VMs."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import shlex
import shutil
import stat
import subprocess
import time

from fixture_profile import adopt_environment, without_shell_overrides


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


def wait_for(observe, description):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        result = observe()
        if result:
            return result
        time.sleep(0.1)
    raise AssertionError(f"did not observe {description}")


def capture_painted_tile(workspace, tag, regions, output=MAIN, reference=None, reference_regions=None):
    def painted_frame():
        if not outputs().get(output, {}).get("logical"):
            return None
        frame = capture(workspace, tag, output)
        for region in regions:
            rgb = crop(frame, region)
            if not rgb or rgb == rgb[:3] * (len(rgb) // 3):
                return None
        # A hotplug frame can already contain the tile while its output fade
        # still changes its colors. When a reference exists, wait for that
        # exact pixel oracle instead of selecting the first colorful frame.
        if reference is not None and not matches_strips(frame, regions, reference, reference_regions):
            return None
        return frame

    return wait_for(painted_frame, f"painted tile strips on {output} for {tag}")


def scaled_fit_reference(workspace, settings, widget):
    # Same compositor scale and expected absolute location, independent of
    # projecting the native output's end anchor. Include the painted border
    # and the 40 physical pixels of desktop below it in the comparison.
    previous = settings.read_bytes()
    save(settings, dict(enabled=True, gridSnap=False, monitorWidgets=[dict(
        name=EXTERNAL, widgets=[widget | dict(y=440, screenPlacement=dict(
            xAnchor="start", yAnchor="start", xOffset=300, yOffset=440,
            viewportWidth=960, viewportHeight=540))])]))
    try:
        set_output(EXTERNAL, "scale", "2")
        with shell(workspace, "fit-scale-reference"):
            return capture_painted_tile(workspace, "fit-scale-reference", tile_strips(300, 440, 2), EXTERNAL)
    finally:
        settings.write_bytes(previous)
        set_output(EXTERNAL, "scale", "1")


def persisted_widgets(settings, owner):
    monitors = json.loads(settings.read_bytes())["monitorWidgets"]
    return next(row for row in monitors if row["name"] == owner)["widgets"]


def persisted_placement(settings, owner):
    return persisted_widgets(settings, owner)[0].get("screenPlacement")


@contextmanager
def watch_setting_writes(settings, receipt):
    # Watch the directory: ConfigQml writes a temporary file and atomically
    # replaces the shard. Closing that renamed descriptor isn't another write.
    with receipt.open("w") as output, subprocess.Popen(
        ["inotifywait", "--monitor", "--event", "modify,moved_to",
         "--include", f"/{settings.name.replace('.', '[.]')}$", "--format", "%e %f",
         str(settings.parent)], stdout=output, stderr=subprocess.PIPE, bufsize=0,
        env=os.environ | {"LC_ALL": "C"}
    ) as watcher:
        try:
            for message in (b"Setting up watches.", b"Watches established."):
                assert select.select([watcher.stderr], [], [], 10)[0], "settings watcher did not become ready"
                assert watcher.stderr.readline().strip() == message
            yield
            assert watcher.poll() is None, "settings watcher ended before the scenario finished"
        finally:
            if watcher.poll() is None:
                watcher.terminate()
            watcher.wait(timeout=10)


def tile_strips(x, y, scale=1):
    return tuple(f"{64 * scale}x{8 * scale}+{(x + 8) * scale}+{(y + dy) * scale}"
                 for dy in (8, 64))


def matches_strips(frame, regions, reference, reference_regions):
    return all(same_crop(crop(frame, a), crop(reference, b))
               for a, b in zip(regions, reference_regions, strict=True))


def check_outputs(workspace, settings):
    region = "480x210+100+135"
    # This suite isolates role projection from its allowed one-time migration.
    first = [shortcut("vim", "Main layout", 112, 150, screenPlacement=dict(
        xAnchor="start", yAnchor="start", xOffset=112, yOffset=150,
        viewportWidth=1920, viewportHeight=1200))]
    second = [shortcut("bssh", "Secondary layout", 400, 190, screenPlacement=dict(
        xAnchor="start", yAnchor="start", xOffset=400, yOffset=190,
        viewportWidth=1920, viewportHeight=1080))]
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


def check_fit(workspace, settings):
    logical = {name: outputs()[name]["logical"] for name in (MAIN, EXTERNAL)}
    assert [(v["width"], v["height"], v["scale"]) for v in logical.values()] == [
        (1920, 1200, 1), (1920, 1080, 1)]
    widget = shortcut("vim", "Near bottom", 300, 1100, showLabel=False)
    save(settings, dict(enabled=True, gridSnap=False,
                        monitorWidgets=[dict(name=MAIN, widgets=[widget])]))
    before = settings.read_bytes()
    # Sample opaque tile pixels from the same fixture away from its edges.
    # Checking both ends catches a tile whose center is visible but clipped.
    native_regions = tile_strips(300, 1100)
    docked_regions = tile_strips(300, 1000)
    try:
        set_output(MAIN, "off")
        reference = scaled_fit_reference(workspace, settings, widget)
        with shell(workspace, "fit-cold-docked"):
            docked = capture(workspace, "fit-cold-docked", EXTERNAL)
            assert settings.read_bytes() == before, "non-native mount must not migrate"
            command("niri", "msg", "output", MAIN, "on")
            native = capture_painted_tile(workspace, "fit-native", native_regions)
            assert matches_strips(docked, docked_regions, native, native_regions), "docked tile was not fully visible"
            placement = wait_for(lambda: persisted_placement(settings, MAIN), "native placement on disk")
            assert placement == dict(xAnchor="start", yAnchor="end", xOffset=300, yOffset=-20,
                                     viewportWidth=1920, viewportHeight=1200), placement
            anchored = settings.read_bytes()
            set_output(MAIN, "off")
            # Anchored end gap is 20 logical px instead of the legacy full-fit
            # clamp. Follow that same gap through topology and transform changes.
            regions = tile_strips(300, 980)
            redocked = capture_painted_tile(workspace, "fit-redocked", regions, EXTERNAL)
            assert matches_strips(redocked, regions, native, native_regions), "redock lost the saved bottom gap"
            assert settings.read_bytes() == anchored, "redock rewrote anchored placement"

            set_output(EXTERNAL, "transform", "90")
            rotated = outputs()[EXTERNAL]["logical"]
            assert (rotated["width"], rotated["height"]) == (1080, 1920), rotated
            regions = tile_strips(300, 1820)
            portrait = capture_painted_tile(workspace, "fit-portrait", regions, EXTERNAL)
            assert matches_strips(portrait, regions, native, native_regions), "rotation lost the saved bottom gap"
            assert settings.read_bytes() == anchored, "rotation rewrote anchored placement"

            set_output(EXTERNAL, "transform", "normal")
            set_output(EXTERNAL, "scale", "2")
            scaled = outputs()[EXTERNAL]["logical"]
            assert (scaled["width"], scaled["height"], scaled["scale"]) == (960, 540, 2), scaled
            regions = tile_strips(300, 440, 2)
            capture_painted_tile(workspace, "fit-scaled", regions, EXTERNAL)
            bottom_edge = "160x56+600+1024"

            def scaled_gap_matches():
                frame = capture(workspace, "fit-scaled", EXTERNAL)
                return matches_strips(frame, (*regions, bottom_edge), reference, (*regions, bottom_edge))

            wait_for(scaled_gap_matches, "scale-2 tile and its exact 40-pixel bottom gap")
            assert settings.read_bytes() == anchored, "scale rewrote anchored placement"
            set_output(EXTERNAL, "scale", "1")
            set_output(MAIN, "on")
            restored = capture_painted_tile(workspace, "fit-restored", native_regions)
            assert matches_strips(restored, native_regions, native, native_regions), "undock did not restore native placement"
        with shell(workspace, "fit-anchored-restart"):
            restarted = capture_painted_tile(workspace, "fit-anchored-restart", native_regions)
            assert matches_strips(restarted, native_regions, native, native_regions), "restart changed the migrated position"
        assert settings.read_bytes() == anchored, "undock or restart rewrote anchored placement"
        print("Docked strips matched native; native conversion, redock, rotation, scale and restart preserved placement")
    finally:
        set_output(EXTERNAL, "transform", "normal")
        set_output(EXTERNAL, "scale", "1")
        if not outputs().get(MAIN, {}).get("logical"):
            set_output(MAIN, "on")


def check_partial(workspace, settings):
    reference_widget = shortcut("vim", "Partial", 300, 1000, showLabel=False)
    save(settings, dict(enabled=True, gridSnap=False,
                        monitorWidgets=[dict(name=MAIN, widgets=[reference_widget])]))
    full = tile_strips(300, 1000)
    partial = tile_strips(300, 1140)[:1]
    with shell(workspace, "partial-reference"):
        reference = capture_painted_tile(workspace, "partial-reference", full)
    for owner, rows in ((MAIN, [reference_widget | dict(y=1140)]),
                        ("@main", [reference_widget | dict(y=1140),
                                   reference_widget | dict(x=500, y=1000)])):
        tag = f"partial-{owner}"
        layouts = [dict(name=owner, widgets=rows)]
        if owner == "@main":
            # Claim the external connector in dual-output mode so @main is
            # mounted on Virtual-1 independently of compositor screen order.
            layouts.append(dict(name=EXTERNAL, widgets=[]))
        save(settings, dict(enabled=True, gridSnap=False,
                            monitorWidgets=layouts))
        before = settings.read_bytes()
        try:
            set_output(MAIN, "off")
            with shell(workspace, tag + "-dock"):
                dock = capture_painted_tile(workspace, tag + "-dock", full, EXTERNAL)
                assert matches_strips(dock, full, reference, full), "invalid dock mount did not fully fit"
                assert settings.read_bytes() == before, "invalid mount migrated a legacy layout"
                command("niri", "msg", "output", MAIN, "on")
                native = capture_painted_tile(workspace, tag + "-native", partial,
                                              reference=reference, reference_regions=full[:1])
                assert matches_strips(native, partial, reference, full[:1]), "native partial tile jumped"
                placement = wait_for(lambda: persisted_placement(settings, owner), "partial placement on disk")
                assert placement == dict(xAnchor="start", yAnchor="end", xOffset=300, yOffset=20,
                                         viewportWidth=1920, viewportHeight=1200), placement
                assert all("screenPlacement" in row for row in persisted_widgets(settings, owner)), "layout migrated only in part"
                anchored = settings.read_bytes()
            with shell(workspace, tag + "-restart"):
                restarted = capture_painted_tile(workspace, tag + "-restart", partial)
                assert matches_strips(restarted, partial, reference, full[:1]), "restart moved the partial tile"
            assert settings.read_bytes() == anchored, "restart rewrote partial placement"
        finally:
            if not outputs().get(MAIN, {}).get("logical"):
                set_output(MAIN, "on")
    print("Connector and @main legacy layouts fit on invalid mounts and keep the native partial tile after conversion and restart")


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
                saved = persisted_widgets(settings, MAIN)[1]
                assert saved["screenPlacement"] == dict(xAnchor="start", yAnchor="start",
                                                         xOffset=340, yOffset=198,
                                                         viewportWidth=logical["width"],
                                                         viewportHeight=logical["height"]), saved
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


def check_gestures(workspace, settings):
    saved = shortcut("vim", "Pointer", 300, 1100, showLabel=False)
    # The framed bar paints over the bottom eight rows even with a top bar.
    # Use the supported simple top bar to keep the entire probe strip clear.
    save(settings.with_name("bar.json"), {"position": "top", "barType": "simple"})
    save(settings, dict(enabled=True, gridSnap=False,
                        monitorWidgets=[dict(name=MAIN, widgets=[saved])]))
    receipt = workspace / "desktop-widget-writes.log"
    with watch_setting_writes(settings, receipt):
        drive_gestures(workspace, settings)
        wait_for(receipt.read_text, "the atomic shard write")
    assert receipt.read_text().splitlines() == [f"MOVED_TO {settings.name}"]
    print("Real fitted hit, press/release, viewport cancellation and partial drop verified on disk and screen (one write)")


def drive_gestures(workspace, settings):
    before = settings.read_bytes()
    try:
        set_output(MAIN, "off")
        assert outputs()[EXTERNAL]["logical"]["width"] == 1920
        assert outputs()[EXTERNAL]["logical"]["height"] == 1080
        with shell(workspace, "gestures-cold-docked"), pointer(workspace) as send:
            full = tile_strips(300, 1000)
            dock = capture_painted_tile(workspace, "gestures-dock", full, EXTERNAL)
            ipc("desktopWidgets", "edit")
            send("move 340 1016 1920 1080")
            editing = capture_painted_tile(workspace, "gestures-editing", full, EXTERNAL)
            send("button 272 1")
            send("button 272 0")
            idle = capture_painted_tile(workspace, "gestures-no-move", full, EXTERNAL)
            assert matches_strips(idle, full, editing, full), "press without movement changed the rendered rect"
            assert settings.read_bytes() == before, "press without movement wrote widget settings"

            send("button 272 1")
            send("move 410 866 1920 1080")
            moved = tile_strips(370, 850)
            held = capture_painted_tile(workspace, "gestures-canceled-preview", moved, EXTERNAL)
            assert matches_strips(held, moved, editing, full), "fitted hit target did not select the widget"
            assert settings.read_bytes() == before, "drag preview wrote widget settings"
            set_output(EXTERNAL, "scale", "2")
            send("button 272 0")
            capture_painted_tile(workspace, "gestures-canceled-scaled", tile_strips(300, 460, 2), EXTERNAL)
            assert settings.read_bytes() == before, "scale change or canceled release wrote widget settings"
            set_output(EXTERNAL, "scale", "1")
            canceled = capture_painted_tile(workspace, "gestures-canceled-restored", full, EXTERNAL)
            assert matches_strips(canceled, full, editing, full), "cancel did not restore fitted placement"

            send("move 340 1016 1920 1080")
            send("button 272 1")
            send("move 440 1076 1920 1080")
            partial = tile_strips(400, 1060)[:1]
            held = capture_painted_tile(workspace, "gestures-held", partial, EXTERNAL)
            assert matches_strips(held, partial, editing, full[:1]), "partial preview was not at the drop position"
            assert settings.read_bytes() == before, "drag wrote before release"
            send("button 272 0")
            placement = wait_for(lambda: persisted_placement(settings, MAIN), "drop placement on disk")
            assert placement == dict(xAnchor="start", yAnchor="end", xOffset=400, yOffset=60,
                                     viewportWidth=1920, viewportHeight=1080), placement
            anchored = settings.read_bytes()
            released = capture_painted_tile(workspace, "gestures-released", partial, EXTERNAL)
            assert matches_strips(released, partial, held, partial), "release moved the partial tile"
        with shell(workspace, "gestures-restarted"):
            restarted = capture_painted_tile(workspace, "gestures-restarted", partial, EXTERNAL)
            assert matches_strips(restarted, partial, dock, full[:1]), "restart moved the dropped tile"
        assert settings.read_bytes() == anchored, "restart rewrote the drop"
    finally:
        set_output(EXTERNAL, "scale", "1")
        set_output(MAIN, "on")


def changed_bounds(before, after, region, scale=1):
    """Bounding box of changed pixels in an otherwise quiet logical region."""
    x, y, w, h = (value * scale for value in region)
    geometry = f"{w}x{h}+{x}+{y}"
    a, b = crop(before, geometry), crop(after, geometry)
    left, top, right, bottom = w, h, 0, 0
    for i in range(0, len(a), 3):
        if a[i:i + 3] != b[i:i + 3]:
            row, col = divmod(i // 3, w)
            left, top = min(left, col), min(top, row)
            right, bottom = max(right, col + 1), max(bottom, row + 1)
    if right and bottom:
        return tuple((origin + edge) / scale for origin, edge in zip((x, y, x, y), (left, top, right, bottom)))
    return None


def click(send, x, y, width, height, button=272):
    send(f"move {x} {y} {width} {height}")
    send(f"button {button} 1")
    send(f"button {button} 0")


def check_overlays(workspace, settings):
    save(settings.with_name("bar.json"), dict(position="top", barType="simple"))
    save(settings, dict(enabled=True, gridSnap=False, monitorWidgets=[dict(
        name=MAIN, widgets=[shortcut("vim", "Overlays", 300, 1100, showLabel=False)])]))
    before = settings.read_bytes()
    try:
        set_output(MAIN, "off")
        with shell(workspace, "overlays-cold-docked"), pointer(workspace) as send:
            drive_overlays(workspace, send)
        assert settings.read_bytes() == before, "viewport and overlay interactions rewrote placement"
    finally:
        set_output(EXTERNAL, "scale", "1")
        set_output(MAIN, "on")


def drive_overlays(workspace, send):
    def frame(tag):
        return capture(workspace, tag, EXTERNAL)

    plain = frame("overlays-plain")
    ipc("desktopWidgets", "edit")
    # Drag from the explanation, clear of the toolbar buttons.
    send("move 1820 132 1920 1080")
    send("button 272 1")
    send("move 1820 1055 1920 1080")
    send("button 272 0")
    moved = changed_bounds(plain, frame("toolbar-moved"), (1500, 900, 420, 180))
    # The drag leaves the toolbar three pixels above the original bottom.
    assert moved == (1600, 963, 1911, 1077), moved
    check_toolbar_stationary_press(send, plain, frame, moved)
    set_output(EXTERNAL, "scale", "2")
    logical = outputs()[EXTERNAL]["logical"]
    assert (logical["width"], logical["height"]) == (960, 540)
    small = frame("toolbar-fitted")
    # Use the real fitted Exit button, not IPC, to turn off editing.
    click(send, 880, 461, 960, 540)
    exited = frame("toolbar-exited")
    toolbar = changed_bounds(exited, small, (600, 60, 360, 480), 2)
    assert toolbar and toolbar[2:] == (960, 540), toolbar
    assert abs((toolbar[2] - toolbar[0]) - (moved[2] - moved[0])) <= 1, (toolbar, moved)
    assert abs((toolbar[3] - toolbar[1]) - (moved[3] - moved[1])) <= 1, (toolbar, moved)

    # Fitted tile at (300, 460); its right-click menu flips upward near the edge.
    click(send, 340, 480, 960, 540, button=273)
    frame("widget-settings-menu")
    click(send, 400, 348, 960, 540)
    dialog = frame("widget-settings-fitted")
    region = (388, 60, 572, 480)
    popup = changed_bounds(exited, dialog, region, 2)
    assert popup and 388 < popup[0] < 400 and 60 < popup[1] < 120, popup
    assert popup[2] - popup[0] >= 500 and popup[3] - popup[1] >= 400, popup
    assert popup[2] < 960 and popup[3] < 540, popup
    click(send, 900, 134, 960, 540)
    wait_for(lambda: not changed_bounds(exited, frame("widget-settings-closed"), region, 2),
             "the fitted settings dialog to close after clicking Close")
    print(f"Toolbar refit {moved} -> {toolbar}; widget settings opened at {popup}. Both close buttons worked.")


def check_toolbar_stationary_press(send, plain, frame, remembered):
    # Holding the explanation across a viewport refit must not turn the
    # fitted preview into an intentional move. No motion is injected while held.
    send("move 1820 1055 1920 1080")
    send("button 272 1")
    set_output(EXTERNAL, "scale", "2")
    frame("toolbar-held-fitted")
    send("button 272 0")
    set_output(EXTERNAL, "scale", "1")
    restored = changed_bounds(plain, frame("toolbar-held-restored"), (600, 320, 1320, 760))
    assert restored == remembered, ("stationary press stored fitted toolbar position", restored, remembered)


def check_geometry(workspace):
    helpers = workspace / "Helpers"
    helpers.mkdir()
    for name in ("DesktopWidgetGeometry.js", "ViewportGeometry.js", "SectionWidgetCommands.js", "RecordListEditor.js"):
        shutil.copyfile(SOURCE / "Helpers" / name, helpers / name)
    fixture = SOURCE / "Scripts/dev/fixtures/desktop-widget-geometry.qml"
    (workspace / "shell.qml").write_text(fixture.read_text().replace("../../../Helpers/", "Helpers/"))
    result = subprocess.run(["qs", "--no-color", "-p", str(workspace)],
                            env=dict(without_shell_overrides(), QT_QPA_PLATFORM="offscreen"),
                            capture_output=True, text=True, timeout=20)
    log = result.stdout + result.stderr
    (workspace / "geometry.log").write_text(log)
    assert result.returncode == 0 and "desktop-widget-geometry: PASS" in log, log
    print("desktop-widget-geometry: PASS")


def check_smoke(workspace, settings):
    with shell(workspace, "cold-load"):
        pass
    print("Desktop widget shell cold load: PASS")


def check_placement_commands(workspace, settings, modes):
    save(settings, dict(enabled=False))
    probe = workspace / "probe"
    probe.mkdir()
    for entry in SOURCE.iterdir():
        if entry.name not in (".git", "shell.qml"):
            (probe / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
    shutil.copyfile(SOURCE / "Scripts/dev/fixtures/desktop-widget-placement-commands.qml", probe / "shell.qml")
    for mode in modes:
        if mode == "unmeasured":
            save(settings, dict(enabled=True, gridSnap=False, monitorWidgets=[
                dict(name=MAIN, widgets=[shortcut("vim", "Partial", 300, 1140, showLabel=False),
                                         dict(id="plugin:placement-fixture", x=500, y=300, scale=1)]),
                dict(name=EXTERNAL, widgets=[])]))
            save(workspace / "profile/fixture-plugin/manifest.json", dict(
                id="placement-fixture", version="1.0.0", metadata=dict(settingsSchema=dict(version=1, fields={}))))
        if mode == "save-failure":
            save(settings, dict(enabled=False, monitorWidgets=[
                dict(name=MAIN, widgets=[shortcut("vim", "Failure", 300, 300, showLabel=False)]),
                dict(name=EXTERNAL, widgets=[])]))
            original = settings.read_bytes()
            permissions = stat.S_IMODE(settings.parent.stat().st_mode)
        args = ["qs", "--no-color", "-p", str(probe)]
        env = dict(os.environ, ATMOSPHERA_PLACEMENT_PROBE=mode)
        receipt = workspace / f"{mode}.log"
        if mode == "gesture":
            status = run_sibling_gesture(workspace, settings, args, env, receipt)
        else:
            try:
                with receipt.open("wb") as stream:
                    status = subprocess.run(args, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=30).returncode
            finally:
                if mode == "save-failure":
                    settings.parent.chmod(permissions)
        log = receipt.read_text()
        assert status == 0 and f"desktop placement commands: {mode} PASS" in log, log[-6000:]
        assert not any(token in log for token in ("ReferenceError:", "TypeError:", "Failed to load configuration")), log[-6000:]
        if mode == "save-failure":
            assert settings.read_bytes() == original, "failed migration rewrote the shard"
            code = next(line.split()[-1] for line in log.splitlines() if "migration save: receipt " in line)
            assert f"Could not save migrated desktop widget placement: {MAIN} {code}" in log, log[-6000:]
        if mode == "unmeasured":
            rows = persisted_widgets(settings, MAIN)
            assert [(row["id"], row["y"], row["screenPlacement"]["yOffset"]) for row in rows] == [
                ("AppShortcut", 1140, 20), ("plugin:placement-fixture", 300, 300)]
        if mode == "gesture":
            primary, = persisted_widgets(settings, MAIN)
            sibling, = persisted_widgets(settings, EXTERNAL)
            assert primary["x"] == 460 and primary["y"] == 1120 and primary["screenPlacement"]["xOffset"] == 460, primary
            assert sibling["y"] == 900 and sibling["screenPlacement"]["viewportHeight"] == 1080, sibling
    print(f"Desktop placement commands: {', '.join(modes)} PASS")


def check_editor(workspace, settings):
    check_placement_commands(workspace, settings, ("editor", "restart"))


def check_unmeasured(workspace, settings):
    check_placement_commands(workspace, settings, ("unmeasured",))


def run_sibling_gesture(workspace, settings, args, env, receipt):
    save(settings, dict(enabled=True, gridSnap=False, monitorWidgets=[
        dict(name=MAIN, widgets=[shortcut("vim", "Drag", 300, 1300, showLabel=False)]),
        dict(name=EXTERNAL, widgets=[shortcut("vim", "Sibling", 300, 900, showLabel=False)])]))
    set_output(EXTERNAL, "scale", "2")
    try:
        with pointer(workspace) as send, receipt.open("wb") as stream, subprocess.Popen(
                args, env=env, stdout=stream, stderr=subprocess.STDOUT) as proc:
            def await_stage(stage):
                try:
                    wait_for(lambda: stage in receipt.read_text() or proc.poll() is not None, stage)
                    assert proc.poll() is None
                except AssertionError as error:
                    raise AssertionError(receipt.read_text()[-6000:]) from error

            def move_on_main(x, y):
                viewports = [output["logical"] for output in outputs().values() if output["logical"]]
                width = max(view["x"] + view["width"] for view in viewports)
                height = max(view["y"] + view["height"] for view in viewports)
                send(f"move {x} {y} {width} {height}")

            try:
                await_stage("gesture: ready to press")
                move_on_main(340, 1160)
                send("button 272 1")
                await_stage("gesture: captured")
                set_output(EXTERNAL, "scale", "1")
                await_stage("gesture: ready to drop")
                move_on_main(500, 1160)
                send("button 272 0")
                return proc.wait(timeout=30)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=5)
    finally:
        set_output(EXTERNAL, "scale", "1")


def check_sibling_gesture(workspace, settings):
    check_placement_commands(workspace, settings, ("gesture", "gesture-restart"))


def check_migration_save_failure(workspace, settings):
    check_placement_commands(workspace, settings, ("save-failure",))


def check_reset(workspace, settings):
    try:
        set_output(MAIN, "scale", "3")
        set_output(EXTERNAL, "scale", "3")
        check_placement_commands(workspace, settings, ("reset",))
    finally:
        set_output(MAIN, "scale", "1")
        set_output(EXTERNAL, "scale", "1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scenarios = {"outputs": check_outputs, "grid": check_grid, "fit": check_fit,
                 "partial": check_partial, "gestures": check_gestures, "overlays": check_overlays,
                 "editor": check_editor, "reset": check_reset, "unmeasured": check_unmeasured, "sibling-gesture": check_sibling_gesture,
                 "migration-save-failure": check_migration_save_failure, "smoke": check_smoke}
    parser.add_argument("scenario", choices=[*scenarios, "geometry"])
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    assert Path(os.environ["TMPDIR"]).is_dir(), "set TMPDIR to the guest workspace first"
    workspace.mkdir()
    if args.scenario == "geometry":
        check_geometry(workspace)
        return
    runtime = Path(f"/run/user/{os.getuid()}")
    niri, = runtime.glob("niri.*.sock")
    adopt_environment(dict(XDG_RUNTIME_DIR=str(runtime), NIRI_SOCKET=str(niri),
                           WAYLAND_DISPLAY=niri.name.split(".")[1], QT_QPA_PLATFORM="wayland",
                           DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/bus",
                           ATMOSPHERA_CONFIG_DIR=str(workspace / "profile"),
                           ATMOSPHERA_SETTINGS_FILE=str(workspace / "profile/settings.json"),
                           ATMOSPHERA_CACHE_DIR=str(workspace / "cache"),
                           ATMOSPHERA_STATE_DIR=str(workspace / "state")))
    save(workspace / "cache/shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (SOURCE / "VERSION").read_text().strip()}})
    save(workspace / "profile/settings/general.json", {"enableShadows": False})
    settings = workspace / "profile/settings/desktopWidgets.json"
    scenarios[args.scenario](workspace, settings)


if __name__ == "__main__":
    main()
