#!/usr/bin/env python3
"""Real wheel/finger input and frame observations over 2,000 mixed files."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import socket
import statistics
import time

from behavior_verdicts import scroll_behaves
from filechooser_isolation import enter, input_command, checked
from filechooser_profile import current_profile, exact_source, profile_argument
from fixture_receipts import case_verdict, receipt_run, stage_progress, stage_receipt
from fixture_resources import FixtureResources, OwnedChild


@receipt_run
def main():
    os.environ["FILECHOOSER_RENDER_TIMING"] = "1"
    enter()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--measure-only", action="store_true")
    parser.add_argument("--view", choices=("grid", "compact", "list"))
    profile_argument(parser)
    args = parser.parse_args()
    assert exact_source(args.source)
    profile = current_profile()
    private = checked()
    runtime, output = profile.runtime / args.label, profile.evidence / args.label
    assert not runtime.exists() and not output.exists()
    scripts = Path(__file__).parent
    clock = profile.runtime / (args.label + "-clock")
    module = clock / "FileChooserTest"
    module.mkdir(parents=True)
    def build(argv):
        result = subprocess.run(["timeout", "45", *map(str, argv)], capture_output=True, text=True, timeout=50)
        with (clock / "build.log").open("a") as log:
            log.write(result.stdout + result.stderr)
        result.check_returncode()
        return result.stdout
    flags = build(["pkg-config", "--cflags", "--libs", "Qt6Qml"]).split()
    build(["/usr/lib/qt6/moc", *[f for f in flags if f.startswith(("-I", "-D"))],
           scripts / "fixtures/filechooser-frame-clock.cpp", "-o", clock / "filechooser-frame-clock.moc"])
    build(["c++", "-std=c++17", "-shared", "-fPIC", "-O2", "-I", clock,
           scripts / "fixtures/filechooser-frame-clock.cpp", *flags, "-o", module / "libfilechooserclock.so"])
    (module / "qmldir").write_text("module FileChooserTest\nplugin filechooserclock\n")
    os.environ["QML_IMPORT_PATH"] = str(clock)
    probe = runtime / "shell/filechooser-harness.qml"
    def command(argv):
        if argv[0] == "ydotool":
            argv = input_command(argv)
        return subprocess.run(["timeout", "12", *map(str, argv)], capture_output=True, text=True,
                              check=True, timeout=18).stdout.strip()
    def ipc(method, *values):
        return command(["qs", "-p", probe, "ipc", "call", "filechooserHarness", method, *values])
    lifts = []
    seen_lift_serial = None
    def observe_lift(snapshot):
        nonlocal seen_lift_serial
        lift = snapshot.get("scroll", {}).get("lastLift")
        if lift is None:
            seen_lift_serial = None
            return
        if lift["serial"] == seen_lift_serial:
            return
        seen_lift_serial = lift["serial"]
        observation = {"view": snapshot["view"], **lift}
        lifts.append(observation)
        with (output / "scroll-lifts.jsonl").open("a") as log:
            log.write(json.dumps(observation) + "\n")
    def state():
        snapshot = json.loads(ipc("scrollState"))
        observe_lift(snapshot)
        return snapshot
    def trace():
        # Quickshell closes a synchronous IPC connection after its reply.
        # Keep each reply small enough to drain before that close, preserving
        # every frame rather than truncating or retrying an empty large reply.
        count = int(ipc("scrollTraceCount"))
        frames = []
        for offset in range(0, count, 20):
            frames.extend(json.loads(ipc("scrollTrace", str(offset), "20")))
        assert len(frames) == count, (len(frames), count)
        return frames
    def pointer(line):
        # Same checked controller and persistent input owner, without spawning
        # an interpreter for each high-frequency touchpad sample.
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(5)
            client.connect(str(private / "run/input.sock"))
            client.sendall(("pointer " + line + "\n").encode())
            assert client.recv(256) == b"OK\n"
    def wait(predicate):
        end = time.monotonic() + 35
        while time.monotonic() < end:
            try:
                result = state()
                if predicate(result): return result
            except (subprocess.CalledProcessError, json.JSONDecodeError): pass
            time.sleep(.1)
        raise AssertionError("scroll readiness timeout")
    cases = []
    def key(code):
        command(["ydotool", "key", f"{code}:1", f"{code}:0"])
    def controls(view):
        checks = []
        coord = "x" if view == "compact" else "y"
        origin = "originX" if view == "compact" else "originY"
        extent = "width" if view == "compact" else "height"
        content = "contentWidth" if view == "compact" else "contentHeight"
        def pos(s):
            return s["scroll"][coord] - s["scroll"][origin]
        def check(name, condition, detail):
            checks.append({"case": name, "pass": bool(condition), "detail": detail})
            stage_progress(output / "scroll-controls.json", checks)
            assert condition, f"{view}/{name}: {detail}"
        def center(tile, xf=.5, yf=.5):
            g = state()["layoutGeometry"]
            return (int(g["x"] + g["listing"]["x"] + tile["x"] + tile["width"] * xf),
                    int(g["y"] + g["listing"]["y"] + tile["y"] + tile["height"] * yf))
        def point_viewport():
            g = state()["layoutGeometry"]
            v = g["entries"]["viewport"]
            pointer(f"move {int(g['x'] + g['listing']['x'] + v['x'] + v['width']/2)} {int(g['y'] + g['listing']['y'] + v['y'] + v['height']/2)}")
        def coast(visible_cursor=False):
            ipc("focusListing"); key(102)
            point_viewport()
            for _ in range(12):
                pointer("scroll finger 8"); time.sleep(.016)
            if visible_cursor:
                # Establish a cursor and its Down target inside the viewport
                # before lifting, so revealCursor need not move the content.
                s = state()
                viewport = s["layoutGeometry"]["entries"]["viewport"]
                visible = [tile for tile in s["layoutGeometry"]["entries"]["tiles"]
                           if tile["x"] >= viewport["x"] and tile["y"] >= viewport["y"]
                           and tile["x"] + tile["width"] <= viewport["x"] + viewport["width"]
                           and tile["y"] + tile["height"] <= viewport["y"] + viewport["height"]]
                candidates = {tile["index"]: tile for tile in visible}
                stride = s["scroll"]["columns"] if view == "grid" else 1
                eligible = [i for i in sorted(candidates) if i + stride in candidates]
                assert eligible, f"{view}/visible-row-setup: {viewport=}, {stride=}, {visible=}, tiles={s['layoutGeometry']['entries']['tiles']}"
                index = eligible[len(eligible) // 2]
                ipc("scrollSelect", str(index))
                point_viewport()
                # Selection is external movement; establish a new coast after it.
                for _ in range(12):
                    pointer("scroll finger -1"); time.sleep(.016)
            pointer("scroll-lift finger 8")
            return state()
        for interrupt in ("swipe", "wheel", "key", "visible-down", "press"):
            before = coast(interrupt == "visible-down")
            check("coast-before-" + interrupt, before["scroll"]["coasting"], before["scroll"])
            if interrupt == "swipe":
                pointer("scroll finger 8")
            elif interrupt == "wheel":
                pointer("scroll wheel 15")
            elif interrupt == "key":
                key(102)
            elif interrupt == "visible-down":
                target = before["cursor"] + (before["scroll"]["columns"] if view == "grid" else 1)
                viewport = before["layoutGeometry"]["entries"]["viewport"]
                tiles = {tile["index"]: tile for tile in before["layoutGeometry"]["entries"]["tiles"]}
                pair = [tiles.get(index) for index in (before["cursor"], target)]
                check("down-target-already-visible", all(tile is not None
                      and tile["x"] >= viewport["x"] and tile["y"] >= viewport["y"]
                      and tile["x"] + tile["width"] <= viewport["x"] + viewport["width"]
                      and tile["y"] + tile["height"] <= viewport["y"] + viewport["height"] for tile in pair),
                      {"viewport": viewport, "cursor": before["cursor"], "target": target, "tiles": pair})
                key(108)
            else:
                tiles = state()["layoutGeometry"]["entries"]["tiles"]
                tile = tiles[len(tiles) // 2]
                x, y = center(tile)
                pointer(f"click {x} {y} 272 0")
            stopped = state()
            if interrupt == "visible-down":
                check("down-reached-visible-row", stopped["cursor"] == target, [target, stopped["cursor"]])
            time.sleep(.12)
            after = state()
            check("cancel-" + interrupt, not stopped["scroll"]["coasting"] and abs(pos(after) - pos(stopped)) < .5, [stopped["scroll"], after["scroll"]])
            pointer("scroll-stop")
        ipc("focusListing"); key(102)
        point_viewport()
        pointer("scroll finger -1000"); pointer("scroll-lift finger -1000")
        time.sleep(.1)
        s = state()
        check("clamp-start", abs(pos(s)) < .5 and not s["scroll"]["coasting"], s["scroll"])
        key(107)
        pointer("scroll finger 1000"); pointer("scroll-lift finger 1000")
        time.sleep(.1)
        s = state()
        maximum = max(0, s["scroll"][content] - s["scroll"][extent])
        check("clamp-end", abs(pos(s) - maximum) < .5 and not s["scroll"]["coasting"], s["scroll"])
        ipc("focusListing"); key(102)
        for modifier in (1,):
            before = state()
            pointer(f"scroll-modified wheel 15 {modifier}")
            after = state()
            check("shift-wheel-direct", abs(pos(after) - pos(before) - after["scroll"]["wheelStep"]) < 1 and not after["scroll"]["coasting"], [before["scroll"], after["scroll"]])
        pointer("scroll finger 8")
        before = state()
        pointer("scroll-modified finger 8 2")
        after = state()
        check("ctrl-during-swipe-no-travel", abs(pos(after) - pos(before)) < .5 and not after["scroll"]["coasting"], [before["scroll"], after["scroll"]])
        pointer("scroll finger 8")
        released = state()
        check("release-ctrl-follows-input", abs(pos(released) - pos(after) - 16) < 1, [after["scroll"], released["scroll"]])
        time.sleep(.12); pointer("scroll-stop")
        ipc("scrollSelect", "1000")
        before = wait(lambda s: s["cursor"] == 1000)
        zoom = before["zoom"]
        pointer("scroll-modified wheel -15 2")
        enlarged = wait(lambda s: s["zoom"] == zoom + 1)
        pointer("scroll-modified wheel 15 2")
        restored = wait(lambda s: s["zoom"] == zoom)
        time.sleep(.15)
        after = state()
        check("ctrl-wheel-middle-zooms-no-native-scroll", all(not any(s["scroll"][k] for k in ("moving", "flicking", "dragging", "coasting")) and s["cursor"] == 1000 for s in (enlarged, restored, after)) and abs(pos(after) - pos(restored)) < .5, [before, enlarged, restored, after])
        if view == "compact":
            before = state()
            pointer("scroll-modified-horizontal finger 8 2")
            after = state()
            check("ctrl-sideways-no-op", before["zoom"] == after["zoom"] and abs(pos(after) - pos(before)) < .5, [before["scroll"], after["scroll"]])
            pointer("scroll-stop")
        ipc("focusListing"); key(102); key(60)
        renaming = wait(lambda s: s["operations"]["renaming"])
        tile = renaming["layoutGeometry"]["entries"]["tiles"][0]
        x, y = center(tile, .5 if view == "grid" else .6 if view == "compact" else .25, .83 if view == "grid" else .5)
        pointer(f"click {x} {y} 272 0")
        s = state()
        selection = s["operations"]["renameSelection"]
        check("rename-field-accepts-click", s["operations"]["renaming"] and len(selection) == 2 and selection[0] == selection[1], s["operations"])
        g = s["layoutGeometry"]; v = g["listing"]
        pointer(f"move {int(g['x'] + v['x'] + v['width']/2)} {int(g['y'] + v['y'] + v['height']/2)}")
        before = state()
        pointer("scroll wheel 15")
        after = state()
        check("scroll-while-renaming", after["operations"]["renaming"] and abs(pos(after) - pos(before) - after["scroll"]["wheelStep"]) < 1, [before["scroll"], after["scroll"]])
        key(1); ipc("focusListing"); key(102)
        s = state()
        tiles = s["layoutGeometry"]["entries"]["tiles"]
        first, third = tiles[0], tiles[2]
        x, y = center(first, .05, .05)
        ex, ey = center(third, .95, .95)
        pointer(f"drag {x} {y} {ex} {ey} 0")
        s = state()
        check("rubber-band-passes-through", len(s["selected"]) > 1 and not s["scroll"]["bandActive"], s["selected"])
        ipc("focusListing"); key(102)
        before = state()
        bar = before["scroll"]["scrollbar"]
        viewport = before["layoutGeometry"]["entries"]["viewport"]
        if view == "compact":
            check("horizontal-bar-ends-before-strip", abs(bar["track"]["x"] + bar["track"]["width"]
                  - viewport["x"] - viewport["width"]) < .5, {"bar": bar, "viewport": viewport})
        else:
            check("vertical-bar-outside-files", bar["track"]["x"] >= viewport["x"] + viewport["width"],
                  {"bar": bar, "viewport": viewport})
        x, y = center(bar)
        pointer(f"move {x} {y}")
        time.sleep(.3)
        ex, ey = (x + 80, y) if view == "compact" else (x, y + 80)
        pointer(f"drag {x} {y} {ex} {ey} 0")
        s = state()
        expected = 80 * (before["scroll"][content] - before["scroll"][extent]) / (bar["availableLength"] - bar[extent])
        check("scrollbar-drag-proportional", abs(pos(s) - pos(before) - expected) < max(3, expected * .01),
              {"before": before["scroll"], "after": s["scroll"], "expected": expected})
        check("scrollbar-selection-unchanged-no-band", s["selected"] == before["selected"] and not s["scroll"]["bandActive"],
              [before["selected"], s["selected"], s["scroll"]])
        pointer("scroll wheel 15")
        after = state()
        check("wheel-over-scrollbar", abs(pos(after) - pos(s) - after["scroll"]["wheelStep"]) < 1,
              [s["scroll"], after["scroll"]])
        before = coast()
        check("coast-before-bar-press", before["scroll"]["coasting"], before["scroll"])
        bar = before["scroll"]["scrollbar"]
        x, y = center(bar)
        g = before["layoutGeometry"]
        lx, ly = x, y
        try:
            ipc("placePointer", "press", str(lx), str(ly))
            stopped = state()
            time.sleep(.12)
            after = state()
            check("held-bar-press-cancels-coast", stopped["scroll"]["scrollbar"]["pressed"]
                  and not stopped["scroll"]["coasting"] and not after["scroll"]["coasting"]
                  and abs(pos(after) - pos(stopped)) < .5 and not after["scroll"]["bandActive"],
                  [stopped["scroll"], after["scroll"]])
        finally:
            ipc("placePointer", "release", str(lx), str(ly))
        edge_controls(check, view)
        ipc("focusListing"); key(102)
        s = state(); g = s["layoutGeometry"]; v = g["listing"]
        x, y = int(g["x"] + v["x"] + v["width"] * .7), int(g["y"] + v["y"] + v["height"] * .7)
        ipc("touchStart", str(x), str(y))
        for step in range(1, 9):
            ex, ey = (x - 18 * step, y) if view == "compact" else (x, y - 18 * step)
            ipc("touchMove", str(ex), str(ey))
        ipc("touchEnd", str(ex), str(ey))
        s = state()
        check("touch-drag-passes-through", pos(s) > 0, s["scroll"])
        ipc("focusListing"); key(102)
        ipc("reducedMotion", "true")
        point_viewport()
        for _ in range(12):
            pointer("scroll finger 8"); time.sleep(.016)
        pointer("scroll-lift finger 8")
        s = state(); time.sleep(.15); after = state()
        check("reduced-motion-no-coast", not s["scroll"]["coasting"] and abs(pos(s) - pos(after)) < .5, [s["scroll"], after["scroll"]])
        ipc("reducedMotion", "false")
        ipc("focusListing"); key(102)
        tile = state()["layoutGeometry"]["entries"]["tiles"][1]
        x, y = center(tile)
        pointer(f"click {x} {y} 272 0")
        s = state()
        check("tile-click-passes-through", s["cursor"] == tile["index"] and len(s["selected"]) == 1, [tile, s["cursor"], s["selected"]])
        pointer(f"double-click {x} {y} 272 0")
        s = wait(lambda s: s["settled"])
        check("tile-double-click-passes-through", len(s["replies"]) == 1, s["replies"])
        return {"name": view + "/controls", "passed": all(row["pass"] for row in checks), "checks": checks}
    def edge_controls(check, view, non_scrolling=False):
        """Hit visible tile edges and observe a real held rubber-band grab."""
        for edge in (("right", "bottom") if view != "compact" or non_scrolling else ("right",)):
            ipc("focusListing"); key(102)
            s = state()
            g = s["layoutGeometry"]; v = g["entries"]["viewport"]
            tiles = [t for t in g["entries"]["tiles"] if t["x"] < v["x"] + v["width"] and t["y"] < v["y"] + v["height"]
                     and t["x"] + t["width"] > v["x"] and t["y"] + t["height"] > v["y"]]
            axis, extent = ("x", "width") if edge == "right" else ("y", "height")
            tile = max(tiles, key=lambda t: min(v[axis] + v[extent], t[axis] + t[extent]))
            x = min(v["x"] + v["width"] - 1, tile["x"] + tile["width"] - 1) if edge == "right" else max(v["x"] + 1, tile["x"] + tile["width"] / 2)
            y = min(v["y"] + v["height"] - 1, tile["y"] + tile["height"] - 1) if edge == "bottom" else max(v["y"] + 1, tile["y"] + tile["height"] / 2)
            px, py = int(g["x"] + g["listing"]["x"] + x), int(g["y"] + g["listing"]["y"] + y)
            pointer(f"click {px} {py} 272 0")
            clicked = state()
            check(edge + "-edge-tile", clicked["cursor"] == tile["index"] and len(clicked["selected"]) == 1,
                  {"tile": tile, "point": [x, y], "cursor": clicked["cursor"], "selected": clicked["selected"]})
            lx, ly = px, py
            try:
                ipc("placePointer", "press", str(lx), str(ly))
                ipc("placePointer", "move", str(lx - 45), str(ly - 45))
                held = state()
                check(edge + "-edge-band", held["scroll"]["bandActive"], held["scroll"])
            finally:
                ipc("placePointer", "release", str(lx - 45), str(ly - 45))
            check(edge + "-edge-band-released", not state()["scroll"]["bandActive"], state()["scroll"])
    def compact_bottom(folder, count):
        checks = []
        def check(name, condition, detail):
            checks.append({"case": name, "pass": bool(condition), "detail": detail})
            stage_progress(output / "compact-bottom-controls.json", checks)
            assert condition, f"compact/{name}: {detail}"
        options = {"current_folder": list(os.fsencode(folder) + b"\0"), "multiple": True}
        ipc("openRequest", "open", "dev.filechooser.scroll", json.dumps(options))
        wait(lambda s: s["ready"] and s["count"] == count and s["nativeActive"])
        ipc("scrollView", "compact")
        s = wait(lambda s: s["view"] == "compact" and s["scroll"]["scrollbar"]["size"] >= 1)
        check("no-scroll-bar-disabled", not s["scroll"]["scrollbar"]["enabled"], s["scroll"])
        edge_controls(check, "compact", True)
        return {"name": "compact/non-scrolling-edges", "passed": all(row["pass"] for row in checks), "checks": checks}
    def wallpaper_controls(folder):
        ipc("wallpaperOpen", str(folder))
        deadline = time.monotonic() + 35
        while True:
            s = json.loads(ipc("wallpaperState"))
            if s["ready"] and s["count"] == 500 and s["stars"]: break
            assert time.monotonic() < deadline, s
            time.sleep(.1)
        viewport = s["viewport"]
        star = next(star for star in s["stars"] if star["x"] >= viewport["x"] and star["y"] >= viewport["y"]
                    and star["x"] + star["width"] <= viewport["x"] + viewport["width"]
                    and star["y"] + star["height"] <= viewport["y"] + viewport["height"])
        compositor = json.loads(command(["swaymsg", "-t", "get_tree", "-r"]))
        def find_window(node):
            if node.get("name") == "Wallpaper favorite input fixture":
                return node
            return next((found for child in node.get("nodes", []) + node.get("floating_nodes", [])
                         if (found := find_window(child)) is not None), None)
        window = find_window(compositor)
        assert window is not None, compositor
        offset = [window["rect"][axis] + window["window_rect"][axis] - s["windowOrigin"][axis] for axis in ("x", "y")]
        checks = []
        for xf, yf in ((.05, .05), (.95, .05), (.05, .95), (.95, .95), (.5, .5)):
            before = json.loads(ipc("wallpaperState"))
            x, y = int(star["x"] + star["width"] * xf + offset[0]), int(star["y"] + star["height"] * yf + offset[1])
            pointer(f"click {x} {y} 272 0")
            after = json.loads(ipc("wallpaperState"))
            passed = len(after["calls"]) == len(before["calls"]) + 1 and after["selected"] == before["selected"]
            checks.append({"case": f"favorite-{xf}-{yf}", "pass": passed,
                           "detail": {"star": star, "point": [x, y], "compositorOffset": offset,
                                      "before": before["calls"], "after": after["calls"], "selected": after["selected"]}})
            stage_progress(output / "wallpaper-controls.json", checks)
            assert passed, checks[-1]
        return {"name": "wallpaper/full-favorite-star", "passed": all(row["pass"] for row in checks), "checks": checks}
    with FixtureResources() as resources:
        harness = subprocess.Popen(["timeout", "800", "python3", "-B", str(scripts / "filechooser-harness.py"),
                                    "--source", str(args.source), "--label", args.label])
        OwnedChild(resources, "chooser harness", harness, request=lambda: ipc("quit"), timeout=15)
        wait(lambda s: s["ready"])
        stage_progress(output / "scroll-result.json", cases)
        folder = runtime / "Large"
        folder.mkdir()
        for i in range(2000):
            suffix, fixture = (("png", "Coast.png"), ("mp4", "Tide.mp4"), ("txt", "Read me.txt"), ("pdf", "Plan.pdf"))[i % 4]
            os.link(runtime / "Fieldwork" / fixture, folder / f"Item {i:04d}.{suffix}")
        for view, axis in (("grid", "vertical"), ("compact", "vertical"), ("compact", "horizontal"), ("list", "vertical")):
            if args.view and view != args.view:
                continue
            for source in ("wheel", "finger"):
                options = {"current_folder": list(os.fsencode(folder) + b"\0"), "multiple": True}
                ipc("openRequest", "open", "dev.filechooser.scroll", json.dumps(options))
                wait(lambda s: s["ready"] and s["count"] == 2000 and s["nativeActive"])
                ipc("scrollView", view)
                time.sleep(.6)
                coord = "x" if view == "compact" else "y"
                origin = "originX" if view == "compact" else "originY"
                extent = "width" if view == "compact" else "height"
                content = "contentWidth" if view == "compact" else "contentHeight"
                scroll_command = "scroll-horizontal" if axis == "horizontal" else "scroll"
                def position(s):
                    return s["scroll"][coord] - s["scroll"][origin]
                def send(delta):
                    pointer(f"{scroll_command} {source} {delta}")
                def native_idle(s):
                    return not any(s["scroll"][key] for key in ("moving", "flicking", "dragging"))
                geometry = state()["layoutGeometry"]
                viewport = geometry["listing"]
                # Use the actual position: the chooser can now be dragged.
                x = int(geometry["x"] + viewport["x"] + viewport["width"] / 2)
                y = int(geometry["y"] + viewport["y"] + viewport["height"] / 2)
                pointer(f"move {x} {y}")
                time.sleep(.15)
                ipc("startScrollTrace")
                time.sleep(.75)
                idle_frames = trace()
                idle_cpu = [f["cpuMs"] - p["cpuMs"] for p, f in zip(idle_frames, idle_frames[1:])]
                ipc("startScrollTrace")
                inputs = []
                steps, idle = [], []
                for step in range(30):
                    inputs.append(time.time_ns() / 1_000_000)
                    send(15 if source == "wheel" else 8)
                    observed = state()
                    steps.append(position(observed))
                    idle.append(native_idle(observed))
                    time.sleep(.016)
                resting = state()
                time.sleep(.12)
                still_resting = state()
                pointer("scroll-stop")
                lifted_at_rest = state()
                time.sleep(.25)
                after_rest = state()
                # A fresh in-motion lift, observed through the real frame clock.
                if source == "finger":
                    ipc("startScrollTrace")
                    for _ in range(12):
                        send(8); time.sleep(.016)
                    lift_position = position(after_rest) + 13 * 16
                    lift_command = "scroll-lift-horizontal" if axis == "horizontal" else "scroll-lift"
                    pointer(f"{lift_command} finger 8")
                    coast = wait(lambda s: not s["scroll"]["coasting"])
                else:
                    immediate, coast = after_rest, after_rest
                    lift_position = position(immediate)
                frames = trace()
                cpu_frames = [frame["cpuMs"] - previous["cpuMs"] for previous, frame in zip(frames, frames[1:])]
                last = state()["scroll"]
                expected = last["wheelStep"] if source == "wheel" else 16
                coast_frames = [f["view"] for f in frames if f["view"]["coasting"]]
                speeds = [abs(f["coastVelocity"]) for f in coast_frames]
                case = {"name": f"{view}/{axis}/{source}", "view": view, "axis": axis, "input": source, "inputs": inputs, "frames": frames,
                        "steps": steps, "final": last, "moved": position(after_rest) > 0,
                        "direct": all(abs(value - (n + 1) * expected) < 1 for n, value in enumerate(steps)),
                        "idleWhileFingerRests": abs(position(resting) - position(still_resting)) < .5,
                        "stopsAtRest": abs(position(lifted_at_rest) - position(after_rest)) < .5,
                        "coastsAfterLift": source == "wheel" or (position(coast) > lift_position and bool(speeds) and all(b <= a for a, b in zip(speeds, speeds[1:]))),
                        "nativeWheelIdle": all(idle) and native_idle(state()) and all(not any(f["view"][key] for key in ("moving", "flicking", "dragging")) for f in frames),
                        "clamped": all(f["view"][origin] <= f["view"][coord] <= f["view"][origin] + max(0, f["view"][content] - f["view"][extent]) for f in frames),
                        "noTrailingAnimation": abs(position(coast) - lift_position) < .5,
                        "guiCpuMaxMs": max(cpu_frames, default=0),
                        "idleGuiCpuMaxMs": max(idle_cpu, default=0),
                        "idleGuiCpuMedianMs": statistics.median(idle_cpu),
                        "scrollGuiCpuExtraMaxMs": max(0, max(cpu_frames, default=0) - statistics.median(idle_cpu)),
                        "idleFrames": idle_frames,
                        "reusesDelegates": last["reused"], "hiddenUnloaded": last["hiddenCount"] == 0}
                case["passed"] = scroll_behaves(case)
                cases.append(case)
                stage_progress(output / "scroll-result.json", cases)
            if axis == "vertical":
                cases.append(controls(view))
                stage_progress(output / "scroll-result.json", cases)
        if not args.view:
            small = runtime / "Small"
            small.mkdir()
            ipc("scrollView", "compact")
            rows = state()["scroll"]["rows"]
            for i in range(rows):
                os.link(runtime / "Fieldwork/Coast.png", small / f"Small {i}.png")
            cases.append(compact_bottom(small, rows))
            stage_progress(output / "scroll-result.json", cases)
            cases.append(wallpaper_controls(folder))
            stage_progress(output / "scroll-result.json", cases)
    required = [f"{view}/{axis}/{source}" for view, axis in (("grid", "vertical"), ("compact", "vertical"), ("compact", "horizontal"), ("list", "vertical")) if not args.view or view == args.view for source in ("wheel", "finger")]
    required += [view + "/controls" for view in ("grid", "compact", "list") if not args.view or view == args.view]
    if not args.view:
        required += ["compact/non-scrolling-edges", "wallpaper/full-favorite-star"]
    result = case_verdict(cases, tuple(required))
    result["lifts"] = lifts
    stage_receipt(output / "scroll-result.json", result)
    print(json.dumps({"passed": result["passed"], "cases": [{k: v for k, v in c.items() if k not in ("frames", "inputs", "idleFrames")} for c in cases]}, indent=2))
    return 0 if result["passed"] or args.measure_only else 1


if __name__ == "__main__":
    raise SystemExit(main())
