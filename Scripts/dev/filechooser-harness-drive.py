#!/usr/bin/env python3
"""Exercise the dev harness with private Wayland keys and retain full captures."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from PIL import Image

from filechooser_isolation import checked, input_command
from filechooser_profile import workspace, current_profile, profile_argument


def stable_image_presentation(snapshot):
    """Once ready, the growing picture stays ready, proportional and finally fits."""
    samples = snapshot["imagePresentationSamples"]
    first_ready = next((i for i, sample in enumerate(samples) if sample["state"] == "ready"), None)
    if first_ready is None:
        return False
    ready = samples[first_ready:]
    if (not all(sample["state"] == "ready" for sample in ready)
            or not any(sample["growing"] for sample in samples)
            or not any(not sample["growing"] for sample in ready)
            or max(sample["sheetWidth"] for sample in samples) - min(sample["sheetWidth"] for sample in samples) <= .5):
        return False
    for sample in samples:
        if sample["state"] != "ready":
            continue
        pw, ph = sample["paintedWidth"], sample["paintedHeight"]
        sw, sh = sample["sourceWidth"], sample["sourceHeight"]
        if min(pw, ph, sw, sh) <= 0 or abs(pw - ph * sw / sh) > .5:
            return False
    final = ready[-1]
    scale = min(final["frameWidth"] / final["sourceWidth"], final["frameHeight"] / final["sourceHeight"])
    return (not final["growing"]
            and abs(final["paintedWidth"] - final["sourceWidth"] * scale) < .5
            and abs(final["paintedHeight"] - final["sourceHeight"] * scale) < .5)


def preview_pixel_sample(command, snapshot, path):
    """Read the picture's presented pixels, not a decoder's private frame index."""
    media = snapshot["previewPixelFrame"]
    geometry = f'{round(media["x"])},{round(media["y"])} {round(media["width"])}x{round(media["height"])}'
    command(["grim", "-g", geometry, path])
    with Image.open(path) as image:
        return hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest()


def tab_cycle(key, state):
    """Follow the actual focus cycle, regardless of places or breadcrumb count."""
    controls = []
    while True:
        key("Tab")
        snapshot = state()
        control = {"focus": snapshot["focus"], "name": snapshot["focusedControl"]}
        if controls and control == controls[0]:
            return controls
        controls.append(control)


def reduced_motion_at_final_frame(snapshot):
    motion = snapshot["motion"]
    geometry, frame = motion["geometry"], snapshot["previewFrame"]["frame"]
    return (motion["duration"] == 0 and not motion["running"]
            and geometry["x"] == geometry["y"] == 0
            and geometry["width"] == frame["width"] and geometry["height"] == frame["height"])



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    profile_argument(parser)
    args = parser.parse_args()
    runtime, output = args.runtime.resolve(), args.output.resolve()
    checked()
    current_profile().verify(private=True)
    assert runtime.is_relative_to(current_profile().runtime) and output.is_relative_to(current_profile().evidence) and not output.exists()
    output.mkdir()
    captures = runtime / "captures"
    captures.mkdir()
    env = dict(os.environ, LC_ALL="en_US.UTF-8", TMPDIR=str(runtime / "profile/tmp"))
    probe = runtime / "shell/filechooser-harness.qml"
    cases = []
    images = []
    completed = False
    failure = ""

    def run(command):
        if command[0] == "ydotool":
            command = input_command(command)
        return subprocess.run(["timeout", "10", *map(str, command)], env=env, capture_output=True, text=True, check=True, timeout=15).stdout.strip()

    def ipc(method, *values):
        return run(["qs", "-p", probe, "ipc", "call", "filechooserHarness", method, *values])

    def state():
        return json.loads(ipc("state"))

    def wait(predicate, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            s = state()
            if predicate(s):
                return s
            time.sleep(0.1)
        raise AssertionError(f"Timed out: {state()}")

    def check(name, predicate, snapshot=None):
        s = state() if snapshot is None else snapshot
        ok = bool(predicate(s))
        cases.append({"case": name, "pass": ok, "state": s})
        print(name, "PASS" if ok else "FAIL", flush=True)
        if not ok:
            raise AssertionError(name)
        return s

    def key(name, modifier=None, settle=.15):
        code = {"Home": 102, "End": 107, "Left": 105, "Right": 106, "Up": 103, "Down": 108, "Return": 28, "space": 57, "Escape": 1, "BackSpace": 14, "Tab": 15, "a": 30, "f": 33, "h": 35, "l": 38}[name]
        mod = {"shift": 42, "ctrl": 29, "alt": 56}.get(modifier)
        run(["ydotool", "key", *([f"{mod}:1"] if mod else []), f"{code}:1", f"{code}:0", *([f"{mod}:0"] if mod else [])])
        time.sleep(settle)

    def text(value):
        run(["ydotool", "type", "--", value])
        time.sleep(0.15)

    def capture(name):
        time.sleep(0.4)
        path = captures / (name + ".png")
        run(["grim", path])
        images.append({"scene": name, "path": str(path), "state": state()})

    def open_mode(mode="open"):
        ipc("open", mode)
        return wait(lambda s: s["ready"] and not s["settled"])

    def choose(prefix):
        if state()["filterText"] or state()["saveFilterText"]:
            key("Escape")
        ipc("focusListing")
        text(prefix)
        filtered = wait(lambda s: s["filterText"].lower() == prefix.lower() and s["count"] > 0)
        target = next(i for i, name in enumerate(filtered["names"]) if name.lower().startswith(prefix.lower()))
        ipc("focusListing")
        key("Home")
        for _ in range(target):
            key("Right")
        key("Escape")
        wait(lambda s: not s["filterText"])

    def focus(name):
        s = state()
        if name == "Filter names":
            key("f", "ctrl")
            wait(lambda s: s["pathEntry"]["filter"]["focused"])
            return
        if s["layoutGeometry"]["narrow"] and not s["layoutGeometry"]["placesOpen"] and (
                name == "Add current folder to favorites" or name in {r["name"] for r in s["placesState"]["rows"]}):
            focus("Expand sidebar"); key("Return")
            wait(lambda s: s["layoutGeometry"]["placesOpen"])
        for _ in range(45):
            if state()["focusedControl"] == name:
                return
            key("Tab")
        raise AssertionError(f"Control not reachable: {name}")

    try:
        open_mode()
        check("initial-open-focus", lambda s: s["focus"] == "listing")
        check("presentation-locale", lambda s: s["localeName"] == "en_US")
        check("empty-selection-count-hidden", lambda s: not s["selectionCountVisible"])
        check("breadcrumb-gaps", lambda s: len(s["breadcrumbGaps"]) == sum(c.get("kind") == "segment" for c in s["layoutGeometry"]["header"]) - 1
              and len(s["breadcrumbGaps"]) > 0 and all(abs(g["before"]-g["after"]) < 0.5 and 0 < g["before"] < 5 for g in s["breadcrumbGaps"]))
        check("breadcrumb-labels-fit", lambda s: all(not g["clipped"] for g in s["breadcrumbGaps"]))
        check("choice-centerline", lambda s: len(s["choiceCenters"]) == 2 and abs(s["choiceCenters"][0] - s["choiceCenters"][1]) < 0.5)
        key("Home")
        check("home-from-unset", lambda s: s["cursor"] == 0)
        key("End")
        check("end", lambda s: s["cursor"] == s["count"] - 1)
        key("Left")
        left = check("left", lambda s: s["cursor"] == s["count"] - 2)["cursor"]
        key("Right")
        check("right", lambda s: s["cursor"] == left + 1)
        key("Up")
        up = state()["cursor"]
        key("Down")
        check("up-down-grid", lambda s: up < s["cursor"])
        choose("co")
        check("type-ahead", lambda s: s["name"] == "Coast.png")
        check("open-selection-count-shown", lambda s: s["selectionCountVisible"])
        key("Right", "shift")
        check("shift-extend", lambda s: len(s["selected"]) == 2)
        key("a", "ctrl")
        check("ctrl-a", lambda s: len(s["selected"]) == 8)
        key("h", "ctrl")
        wait(lambda s: s["hidden"] and s["count"] == 12)
        check("ctrl-h-show", lambda s: s["hidden"] and s["count"] == 12)
        key("h", "ctrl")
        wait(lambda s: not s["hidden"] and s["count"] == 11)
        check("ctrl-h-hide", lambda s: not s["hidden"])
        choose("co")
        capture("open")
        for prefix, kind, scene in [("co", "image", "quick-look-image"), ("mo", "animatedImage", "quick-look-webp"), ("ti", "video", "quick-look-video"), ("fi", "text", "quick-look-text"), ("pl", "pdf", "quick-look-pdf"), ("wa", "audio", "quick-look-audio")]:
            choose(prefix)
            listing_before = state()["scroll"]
            key("space", settle=0)
            snapshot = wait(lambda s: s["preview"] and s["kind"] == kind and not s["motion"]["running"]
                            and (s["rendered"] == "ready" or kind == "pdf" and not s["pdfAvailable"] and s["rendered"] == "info")
                            and (kind != "image" or any(not sample["growing"] for sample in s["imagePresentationSamples"])))
            check(scene, lambda s: s["rendered"] == "ready" or kind == "pdf" and not s["pdfAvailable"] and s["rendered"] == "info", snapshot)
            def frame_contains_only_content(s):
                frame = s["previewFrame"]["frame"]
                footer = s["layoutGeometry"]["footerFrame"]
                rail = s["layoutGeometry"]["rail"]
                return (frame["x"] >= (0 if s["layoutGeometry"]["narrow"] else rail["x"] + rail["width"])
                        and frame["y"] >= max(c["y"] + c["height"] for c in s["layoutGeometry"]["header"])
                        and frame["y"] + frame["height"] <= footer["y"]
                        and "file" in s["previewFrame"]["details"])
            check(scene + "-content-frame-keeps-chrome", frame_contains_only_content, snapshot)
            def same_frame_alignment(s):
                frame = s["previewFrame"]
                content = frame["mediaFrame"]
                controls = [c for c in frame["controls"] if c["name"] in ("Previous", "Next")]
                transport = frame["transportFrame"]
                return (all(abs(c["y"] + c["height"] / 2 - content["y"] - content["height"] / 2) < .5 for c in controls)
                        and (transport is None or transport["y"] + transport["height"] <= frame["detailsFrame"]["y"]))
            check(scene + "-structural-centerline-and-transport", same_frame_alignment, snapshot)
            check(scene + "-covered-listing-retained", lambda s: s["scroll"]["contentHeight"] == listing_before["contentHeight"]
                  and s["scroll"]["y"] == listing_before["y"], snapshot)
            if kind == "image":
                check("quick-look-image-stable-presentation-during-growth", stable_image_presentation, snapshot)
            if kind == "animatedImage":
                frames = set()
                for index in range(6):
                    frames.add(preview_pixel_sample(run, state(), output / f"webp-pixels-{index}.png"))
                    time.sleep(0.2)
                cases.append({"case": "webp-picture-changes", "pass": len(frames) > 1, "pixelHashes": sorted(frames)})
                assert len(frames) > 1
            if kind in ("video", "audio"):
                before = state()["position"]
                time.sleep(0.3)
                check(scene + "-advances", lambda s: s["position"] > before)
            capture(scene)
            key("Escape")
            check(scene + "-escape", lambda s: not s["preview"] and not s["settled"] and s["focus"] == "listing")
            check(scene + "-list-position-returned", lambda s: s["scroll"]["y"] == listing_before["y"])
        choose("co")
        key("space")
        wait(lambda s: s["rendered"] == "ready" and not s["motion"]["running"])
        key("Right")
        wait(lambda s: s["preview"] and s["name"] == "Field notes.md" and s["rendered"] == "ready")
        check("preview-arrows", lambda s: s["kind"] == "text")
        key("space")
        check("space-closes-preview", lambda s: not s["preview"] and not s["settled"])
        choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready" and not s["motion"]["running"])
        focus("File name")
        cursor = state()["cursor"]
        key("Left")
        check("preview-name-field-usable", lambda s: s["preview"] and s["cursor"] == cursor and s["focus"] == "name")
        focus("Back to list"); key("Return")
        check("preview-back-to-list", lambda s: not s["preview"] and s["focus"] == "listing" and not s["settled"])
        choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        key("f", "ctrl"); text("Field")
        wait(lambda s: not s["preview"] and s["filterText"] == "Field")
        check("preview-filter-closes", lambda s: not s["settled"] and s["previewStatus"] == "idle")
        key("Escape")
        choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        ipc("failFolder")
        wait(lambda s: not s["preview"] and bool(s["error"]))
        check("preview-refused-navigation-keeps-list", lambda s: s["count"] == 11 and not s["settled"])
        open_mode(); choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        base = state()["path"]
        key("Up", "alt")
        wait(lambda s: not s["preview"] and s["ready"] and s["path"] != base)
        check("preview-navigation-closes", lambda s: s["path"] == str(Path(base).parent) and not s["settled"] and s["focus"] == "listing")
        open_mode(); choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        focus("New folder"); key("Return")
        wait(lambda s: not s["preview"] and s["creatingFolder"])
        check("preview-new-folder-returns-to-editor", lambda s: not s["settled"])
        key("Escape")
        wait(lambda s: not s["creatingFolder"])
        open_mode(); choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        focus("File type"); key("Return"); key("Down"); key("Return")
        wait(lambda s: not s["preview"])
        check("preview-type-control-closes", lambda s: not s["settled"])
        open_mode(); choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        chosen = state()["selected"]
        focus("Upload"); key("Return")
        wait(lambda s: s["settled"])
        check("preview-accept-returns-selection", lambda s: s["replies"][0]["response"] == 0
              and s["replies"][0]["results"]["uris"] == [Path(path).as_uri() for path in chosen])
        open_mode(); choose("co"); key("space")
        wait(lambda s: s["rendered"] == "ready")
        focus("Cancel"); key("Return")
        wait(lambda s: s["settled"])
        check("preview-Cancel-works", lambda s: s["replies"][0]["response"] == 1)
        open_mode()
        base = state()["path"]
        key("l", "ctrl")
        check("ctrl-l", lambda s: s["pathEditing"])
        text(base + "/References")
        key("Return")
        wait(lambda s: s["ready"] and s["path"] == base + "/References")
        check("path-enter", lambda s: s["focus"] == "listing")
        key("BackSpace")
        wait(lambda s: s["ready"] and s["path"] == base)
        check("backspace-history", lambda s: s["path"] == base)
        key("Right", "alt")
        wait(lambda s: s["ready"] and s["path"] == base + "/References")
        key("Up", "alt")
        wait(lambda s: s["ready"] and s["path"] == base)
        key("Left", "alt")
        wait(lambda s: s["ready"] and s["path"] == base + "/References")
        check("alt-left", lambda s: s["path"].endswith("/References"))
        key("Right", "alt")
        wait(lambda s: s["ready"] and s["path"] == base)
        check("alt-right", lambda s: s["path"] == base)
        choose("ref")
        key("Return")
        wait(lambda s: s["ready"] and s["path"] == base + "/References")
        check("enter-folder", lambda s: s["path"].endswith("/References"))
        key("Up", "alt")
        wait(lambda s: s["ready"] and s["path"] == base)
        check("alt-up", lambda s: s["path"] == base)
        text("/")
        check("slash-path", lambda s: s["pathEditing"])
        key("Escape")
        check("escape-path", lambda s: not s["pathEditing"] and not s["settled"])
        text("~")
        check("tilde-path", lambda s: s["pathEditing"])
        key("Escape")
        ipc("list")
        wait(lambda s: s["view"] == "list" and len(s["columnGeometry"]["row"]) == 5)
        check("modified-sort", lambda s: s["view"] == "list" and s["sort"] == "modified" and s["descending"])
        check("column-alignment", lambda s: len(s["columnGeometry"]["row"]) == 5 and all(abs(a-b) < 0.5 for a, b in zip(s["columnGeometry"]["header"], s["columnGeometry"]["row"])))
        capture("list-modified")
        key("Down")
        before = state()["cursor"]
        key("Down")
        check("list-down-one", lambda s: s["cursor"] == before + 1)
        key("Up")
        check("list-up-one", lambda s: s["cursor"] == before)
        focus("Name")
        key("Return")
        check("name-header-sorts", lambda s: s["sort"] == "name")
        focus("Modified")
        key("Return")
        check("modified-header-sorts", lambda s: s["sort"] == "modified" and not s["descending"])
        key("Return")
        check("modified-header-reverses", lambda s: s["descending"])
        before = state()["cursor"]
        key("Home")
        check("header-focus-isolated", lambda s: s["focus"] == "control" and s["cursor"] == before)
        ipc("failFolder")
        wait(lambda s: bool(s["error"]))
        check("inline-error-keeps-list", lambda s: s["path"] == base and s["count"] == 11 and not s["settled"])
        check("refused-navigation-does-not-replace-list", lambda s: s["emptyState"]["kind"] == "")
        capture("error")
        open_mode("empty")
        wait(lambda s: s["count"] == 0)
        check("empty-hidden-files-explained", lambda s: s["emptyState"]["kind"] == "hidden"
              and s["emptyState"]["explanation"] == "It has 1 hidden file."
              and s["emptyState"]["action"]["name"] == "Show hidden files")
        check("empty-state-centered-by-layout", lambda s: all(abs(
              s["emptyState"]["frame"][axis] + s["emptyState"]["frame"][size] / 2
              - s["emptyState"]["viewport"][axis] - s["emptyState"]["viewport"][size] / 2) < .5
              for axis, size in (("x", "width"), ("y", "height"))))
        capture("empty")
        focus("Show hidden files"); key("Return")
        wait(lambda s: s["count"] == 1)
        check("empty-action-shows-hidden-files", lambda s: s["hidden"] and s["focus"] == "listing")
        key("h", "ctrl")
        wait(lambda s: s["count"] == 0)
        key("h", "ctrl")
        wait(lambda s: s["count"] == 1)
        check("empty-show-hidden", lambda s: s["hidden"])
        open_mode()
        key("f", "ctrl"); text("no-such-name")
        wait(lambda s: s["count"] == 0)
        check("no-matches-names-filter-and-clear-action", lambda s: s["emptyState"]["kind"] == "filtered"
              and "no-such-name" in s["emptyState"]["sentence"] and s["emptyState"]["action"]["name"] == "Clear filter")
        focus("Clear filter"); key("Return")
        wait(lambda s: s["count"] == 11)
        check("clear-filter-restores-list-and-focus", lambda s: s["filterText"] == "" and s["focus"] == "listing")
        open_mode("save")
        check("initial-save-focus", lambda s: s["focus"] == "name" and s["nameSelection"] == [0, 11])
        check("save-count-hidden", lambda s: not s["selectionCountVisible"])
        capture("save")
        choose("fi")
        check("save-selected-count-hidden", lambda s: len(s["selected"]) == 1 and not s["selectionCountVisible"])
        focus("File name")
        key("a", "ctrl")
        text("A h.txt")
        key("Left")
        key("BackSpace")
        check("name-editing-isolated", lambda s: s["path"] == base and not s["hidden"] and s["saveName"] == "A h.tt")
        key("a", "ctrl")
        text("Field notes.md")
        key("Return")
        wait(lambda s: bool(s["replace"]))
        check("replace-default-is-safe", lambda s: s["focusedControl"] == "Change name")
        key("Tab")
        check("replace-focus", lambda s: s["focusedControl"] == "Replace")
        capture("save-replace")
        key("Return")
        wait(lambda s: s["settled"])
        check("replace-enter", lambda s: len(s["replies"]) == 1 and s["replies"][0]["response"] == 0)
        open_mode()
        choose("fi")
        key("Return")
        wait(lambda s: s["settled"])
        check("enter-file-accept", lambda s: s["replies"][0]["response"] == 0 and s["replies"][0]["results"]["uris"][0].endswith("Field%20notes.md"))
        open_mode()
        controls = tab_cycle(key, state)
        cases.append({"case": "tab-traversal", "pass": all(any(c["name"] == label for c in controls) for label in ["Cancel", "Upload", "File type", "Quality", "Keep metadata", "View"]), "controls": controls})
        assert cases[-1]["pass"]
        focus("View"); key("Return")
        wait(lambda s: s["views"]["optionsOpen"])
        view_controls = []
        expected = {c["name"] for c in state()["views"]["controls"]}
        for _ in range(len(expected)):
            key("Tab")
            view_controls.append(state()["focusedControl"])
        check("view-tab-contained", lambda s: s["views"]["optionsOpen"] and set(view_controls) == expected)
        reverse_controls = []
        for _ in range(len(expected)):
            key("Tab", "shift")
            reverse_controls.append(state()["focusedControl"])
        check("view-backtab-contained", lambda s: s["views"]["optionsOpen"] and set(reverse_controls) == expected)
        focus("Sort by"); key("space"); key("Escape")
        check("view-sort-first-escape", lambda s: s["views"]["optionsOpen"] and s["focusedControl"] == "Sort by")
        key("Escape")
        check("view-escape-focus-return", lambda s: not s["views"]["optionsOpen"] and s["focusedControl"] == "View" and not s["settled"])
        focus("File type")
        key("space")
        key("Down")
        key("Return")
        wait(lambda s: s["filter"] == "Images" and s["count"] == 5)
        check("filter-menu", lambda s: s["filter"] == "Images")
        focus("Quality")
        key("space")
        key("Down")
        key("Return")
        check("choice-menu", lambda s: s["choices"]["quality"] == "compact")
        focus("Keep metadata")
        key("space")
        check("choice-checkbox", lambda s: s["choices"]["metadata"] == "false")
        choose("co")
        key("Return")
        wait(lambda s: s["settled"])
        check("choices-at-consumer", lambda s: s["replies"][0]["results"]["choices"] == [["quality", "compact"], ["metadata", "false"]] and s["replies"][0]["results"]["current_filter"][0] == "Images")
        open_mode()
        ipc("focusListing")
        key("Tab", "shift")
        check("shift-tab-leaves", lambda s: s["focus"] == "control")
        ipc("reducedMotion", "true")
        choose("co")
        key("space")
        snapshot = wait(lambda s: s["rendered"] == "ready" and not s["motion"]["running"])
        check("reduced-motion", reduced_motion_at_final_frame, snapshot)
        key("Escape")
        ipc("reducedMotion", "false")
        key("Escape")
        wait(lambda s: s["settled"])
        check("escape-cancel", lambda s: s["replies"] == [{"response": 1, "results": {}}])
        completed = True
    except Exception as error:
        failure = str(error)
        raise
    finally:
        receipt = {"cases": cases, "captures": images, "complete": completed, "failure": failure, "status": "green" if completed and cases and all(c["pass"] for c in cases) and len(images) >= 10 else "red"}
        (output / "result.json").write_text(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
