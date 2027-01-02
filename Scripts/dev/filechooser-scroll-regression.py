#!/usr/bin/env python3
"""Real wheel/finger input and frame observations over 2,000 mixed files."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import socket
import statistics
import time

from behavior_verdicts import scroll_behaves, scrollbar_baseline_matches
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
    parser.add_argument("--baseline-scrollbar", type=Path, action="append", default=[])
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
    def state():
        return json.loads(ipc("scrollState"))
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
    scrollbar_baselines = []
    for path in args.baseline_scrollbar:
        receipt = json.loads(path.read_text())
        for row in receipt.get("cases", [receipt]):
            scrollbar_baselines.append((str(path), row))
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
        s = state()
        bar = s["scroll"]["scrollbar"]
        x, y = center(bar)
        pointer(f"move {x} {y}")
        time.sleep(.3)
        ex, ey = (x + 80, y) if view == "compact" else (x, y + 80)
        pointer(f"drag {x} {y} {ex} {ey} 0")
        s = state()
        bar_passed = pos(s) > 0
        matches = [path for path, baseline in scrollbar_baselines if scrollbar_baseline_matches(baseline, s)]
        checks.append({"case": "scrollbar-drag-passes-through", "pass": bar_passed,
                       "known_on_main": matches if not bar_passed else [],
                       "detail": {"scroll": s["scroll"], "selected": s["selected"], "start": [x, y], "end": [ex, ey]}})
        stage_progress(output / "scroll-controls.json", checks)
        assert bar_passed or matches, f"{view}/scrollbar drag failed without a matching main receipt"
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
        return {"name": view + "/controls", "passed": all(row["pass"] or row.get("known_on_main") for row in checks), "checks": checks}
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
    required = [f"{view}/{axis}/{source}" for view, axis in (("grid", "vertical"), ("compact", "vertical"), ("compact", "horizontal"), ("list", "vertical")) if not args.view or view == args.view for source in ("wheel", "finger")]
    required += [view + "/controls" for view in ("grid", "compact", "list") if not args.view or view == args.view]
    result = case_verdict(cases, tuple(required))
    result["lifts"] = [json.loads(match.group(1)) for line in (output / "harness.log").read_text().splitlines()
                       if (match := re.search(r"ScrollLift.*?(\{.*\})", line))]
    stage_receipt(output / "scroll-result.json", result)
    print(json.dumps({"passed": result["passed"], "cases": [{k: v for k, v in c.items() if k not in ("frames", "inputs", "idleFrames")} for c in cases]}, indent=2))
    return 0 if result["passed"] or args.measure_only else 1


if __name__ == "__main__":
    raise SystemExit(main())
