"""Native view controls, geometry, thumbnail consumers and preference reload."""
from pathlib import Path
import json
import math
import os
import time


def exercise(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus):
    base = runtime / "Views"
    base.mkdir()
    for i in range(93):
        path = base / f"Entry {i:03}.txt"
        path.write_text("view consumer bytes\n")
        os.utime(path, (1760000000, 1760000000))
    open_request("open", "dev.filechooser.views", str(base), multiple=True)
    ipc("grid")
    check("views-owner-controls-present", lambda s: "zoom" in s.get("views", {}))

    def absolute(rect):
        g = state()["layoutGeometry"]
        return dict(rect, x=rect["x"] + (1280 - g["width"]) / 2,
                    y=rect["y"] + (800 - g["height"]) / 2)

    def click(rect):
        rect = absolute(rect)
        command(["ydotool", "click", int(rect["x"] + rect["width"] / 2), int(rect["y"] + rect["height"] / 2), 272, 0])
        command(["ydotool", "move", 5, 5])

    def header(label):
        open_options()
        click(next(c for c in state()["views"]["controls"] if c["name"] == label))
        key(1)
        wait(lambda s: not s["views"]["optionsOpen"])

    def open_options():
        if not state()["views"]["optionsOpen"]:
            click(next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "View"))
            wait(lambda s: s["views"]["optionsOpen"] and bool(s["views"]["controls"]))

    open_options()
    check("view-controls-share-structural-centerline", lambda s: all(
          max(c["y"] + c["height"] / 2 for c in s["views"]["controls"] if c["row"] == row)
          - min(c["y"] + c["height"] / 2 for c in s["views"]["controls"] if c["row"] == row) < .5
          for row in ("layout", "size", "sort")))
    check("view-controls-do-not-overlap-dialog-resize-hitbox", lambda s: all(
          c["x"] + c["width"] <= s["views"]["resize"]["x"]
          or c["x"] >= s["views"]["resize"]["x"] + s["views"]["resize"]["width"]
          or c["y"] + c["height"] <= s["views"]["resize"]["y"]
          or c["y"] >= s["views"]["resize"]["y"] + s["views"]["resize"]["height"]
          for c in s["views"]["controls"]))
    key(1)
    check("View-Escape-closes-only-popup-and-returns-focus", lambda s: not s["views"]["optionsOpen"]
          and s["focusedControl"] == "View" and not s["settled"])
    open_options()
    click(next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "View"))
    check("View-real-button-click-closes-and-stays-closed", lambda s: not s["views"]["optionsOpen"]
          and s["focusedControl"] == "View" and not s["settled"])
    open_options()
    click(next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "Filter names"))
    check("View-outside-filter-press-keeps-target-focus", lambda s: not s["views"]["optionsOpen"]
          and s["focusedControl"] == "Filter names")
    open_options()
    g = state()["layoutGeometry"]
    tile = g["entries"]["tiles"][0]
    click(dict(tile, x=tile["x"] + g["listing"]["x"], y=tile["y"] + g["listing"]["y"]))
    check("View-outside-file-press-keeps-target-focus", lambda s: not s["views"]["optionsOpen"]
          and s["focus"] == "listing" and len(s["selected"]) == 1)
    open_options()
    allowed = {c["name"] for c in state()["views"]["controls"]}
    start = state()["focusedControl"]
    visited = []
    for _ in range(len(allowed)):
        key(15)
        visited.append(state()["focusedControl"])
    check("View-Tab-contained-complete-cycle", lambda s: set(visited) == allowed
          and s["views"]["optionsOpen"] and s["focusedControl"] == start)
    backwards = []
    for _ in range(len(allowed)):
        key(15, 42)
        backwards.append(state()["focusedControl"])
    check("View-Backtab-contained-complete-cycle", lambda s: set(backwards) == allowed
          and s["views"]["optionsOpen"] and s["focusedControl"] == start)
    for sort in ("size", "name"):
        click(next(c for c in state()["views"]["controls"] if c["name"] == "Sort by"))
        wait(lambda s: any(c.get("key") == sort for c in s["views"]["controls"]))
        click(next(c for c in state()["views"]["controls"] if c.get("key") == sort))
        check("View-real-sort-click-keeps-popup-open-" + sort, lambda s: s["sort"] == sort
              and s["views"]["optionsOpen"] and not any(c.get("key") for c in s["views"]["controls"]))
    focus("Sort by"); key(57)
    wait(lambda s: any(c.get("key") for c in s["views"]["controls"]))
    key(1)
    check("View-first-Escape-closes-sort-only", lambda s: s["views"]["optionsOpen"] and s["focusedControl"] == "Sort by")
    key(1)
    check("View-second-Escape-closes-options-only", lambda s: not s["views"]["optionsOpen"]
          and s["focusedControl"] == "View" and not s["settled"])
    check("resize-grip-does-not-push-actions-off-content-edge", lambda s:
          abs(next(c for c in s["layoutGeometry"]["footer"] if c["name"] == "Open")["x"]
              + next(c for c in s["layoutGeometry"]["footer"] if c["name"] == "Open")["width"]
              - (s["layoutGeometry"]["footerFrame"]["x"] + s["layoutGeometry"]["footerFrame"]["width"])) < .5
          and abs(s["views"]["resize"]["x"] + s["views"]["resize"]["width"] - s["layoutGeometry"]["width"]) < .5
          and abs(s["views"]["resize"]["y"] + s["views"]["resize"]["height"] - s["layoutGeometry"]["height"]) < .5
          and abs(s["views"]["resize"]["width"] - (s["layoutGeometry"]["footerFrame"]["x"]
                  - s["layoutGeometry"]["appearance"]["inset"])) < .5
          and abs(s["views"]["resize"]["height"]
                  - (s["layoutGeometry"]["height"] - s["layoutGeometry"]["footerFrame"]["y"]
                      - s["layoutGeometry"]["footerFrame"]["height"]
                      - s["layoutGeometry"]["appearance"]["inset"])) < .5
          and all(c["x"] + c["width"] <= s["views"]["resize"]["x"] + .5
                  or c["y"] + c["height"] <= s["views"]["resize"]["y"] + .5
                  for c in s["layoutGeometry"]["footer"]))
    ipc("focusListing")

    def drag(rect, dx, dy=0):
        r = absolute(rect)
        x, y = int(r["x"] + r["width"] / 2), int(r["y"] + r["height"] / 2)
        command(["ydotool", "drag", x, y, x + dx, y + dy, 0])
        command(["ydotool", "move", 5, 5])

    key(102)
    original = state()["views"]["zoom"]
    command(["ydotool", "key", "29:1", "42:1", "13:1", "13:0", "42:0", "29:0"])
    wait(lambda s: s["views"]["zoom"] == original + 1)
    check("Ctrl-plus-renders-larger-artwork", lambda s: s["icons"][0]["artwork"]["height"] == 112
          and s["icons"][0]["artwork"]["width"] >= 1.5 * 112)
    key(12, 29)
    check("Ctrl-minus-restores-zoom", lambda s: s["views"]["zoom"] == original)
    g = state()["layoutGeometry"]; v = g["entries"]["viewport"]
    x = int((1280 - g["width"]) / 2 + g["listing"]["x"] + v["x"] + v["width"] / 2)
    y = int((800 - g["height"]) / 2 + g["listing"]["y"] + v["y"] + v["height"] / 2)
    command(["ydotool", "move", x, y])
    command(["ydotool", "scroll-modified", "wheel", -15, 2])
    wait(lambda s: s["views"]["zoom"] == original + 1)
    check("Ctrl-wheel-zooms-without-scrolling", lambda s: s["scroll"]["y"] == 0)
    open_options()
    slider = next(c for c in state()["views"]["controls"] if c["name"] == "Zoom")
    drag(slider, -25)
    check("zoom-slider-pointer-changes-rendered-size", lambda s: s["views"]["zoom"] != original + 1
          and abs(s["icons"][0]["artwork"]["height"] - s["views"]["iconSize"]) < .5)
    focus("Zoom"); key(107)
    check("zoom-slider-keyboard-upper-bound", lambda s: s["views"]["zoom"] == 6)
    check("zoom-maximum-consumer-artwork", lambda s: s["icons"][0]["artwork"]["height"] == 160
          and s["icons"][0]["artwork"]["width"] >= 1.5 * 160)
    command(["grim", evidence / "views-grid-large.png"])
    slider_at_six = next(c for c in state()["views"]["controls"] if c["name"] == "Zoom")
    key(102)
    check("zoom-slider-keyboard-lower-bound", lambda s: s["views"]["zoom"] == 0)
    slider_at_zero = next(c for c in state()["views"]["controls"] if c["name"] == "Zoom")
    # Reset grid to its default for unchanged downstream scroll/layout journeys.
    for _ in range(3): key(106)
    slider_at_three = next(c for c in state()["views"]["controls"] if c["name"] == "Zoom")
    check("View-slider-geometry-stable-at-zero-three-six", lambda s: all(
          abs(slider[key] - slider_at_three[key]) < .5
          for slider in (slider_at_zero, slider_at_six) for key in ("x", "y", "width", "height")))
    key(1)
    command(["grim", evidence / "views-grid.png"])
    header("Compact view")
    wait(lambda s: s["view"] == "compact" and len(s["layoutGeometry"]["entries"]["tiles"]) > 2)
    check("compact-is-top-to-bottom-side-artwork", lambda s: s["views"]["flow"] == "columns"
          and s["layoutGeometry"]["entries"]["tiles"][1]["x"] == s["layoutGeometry"]["entries"]["tiles"][0]["x"]
          and s["layoutGeometry"]["entries"]["tiles"][1]["y"] > s["layoutGeometry"]["entries"]["tiles"][0]["y"]
          and s["icons"][0]["artwork"]["width"] == 20)
    ipc("focusListing"); key(102); key(108)
    check("compact-Down-next-row", lambda s: s["cursor"] == 1)
    key(106, 29)
    check("compact-Ctrl-Right-next-column-keeps-selection", lambda s: s["cursor"] == 1 + s["views"]["rows"] and len(s["selected"]) == 1)
    key(107)
    check("compact-End-reveals-horizontal-current", lambda s: s["views"]["x"] > 0 and s["cursor"] == 92)
    key(102)
    g = state()["layoutGeometry"]; v = g["entries"]["viewport"]
    command(["ydotool", "move", int((1280 - g["width"]) / 2 + g["listing"]["x"] + v["x"] + v["width"] / 2),
             int((800 - g["height"]) / 2 + g["listing"]["y"] + v["y"] + v["height"] / 2)])
    command(["ydotool", "scroll", "wheel", 15]); command(["ydotool", "scroll-stop"])
    immediate = state()["views"]["x"]
    time.sleep(.3)
    check("compact-wheel-exact-horizontal-travel-no-tail", lambda s: abs(s["views"]["x"] - s["scroll"]["wheelStep"]) < 1 and abs(s["views"]["x"] - immediate) < .5)
    key(102)
    command(["ydotool", "scroll", "finger", 8]); command(["ydotool", "scroll-stop"])
    immediate = state()["views"]["x"]
    time.sleep(.3)
    check("compact-finger-exact-horizontal-travel-no-tail", lambda s: abs(s["views"]["x"] - 8) < 1 and abs(s["views"]["x"] - immediate) < .5)
    key(102)
    g = state()["layoutGeometry"]; tiles = {t["index"]: t for t in g["entries"]["tiles"]}
    first, third = tiles[0], tiles[2]
    origin = {"x": g["listing"]["x"], "y": g["listing"]["y"]}
    start = absolute(dict(first, x=first["x"] + origin["x"], y=first["y"] + origin["y"]))
    end = absolute(dict(third, x=third["x"] + origin["x"], y=third["y"] + origin["y"]))
    command(["ydotool", "drag", int(start["x"] + 10), int(start["y"] + 10), int(end["x"] + end["width"] - 10), int(end["y"] + end["height"] - 10), 0])
    check("compact-band-uses-column-geometry", lambda s: sorted(Path(p).name for p in s["selected"]) == [f"Entry {i:03}.txt" for i in range(3)])
    key(13, 29)
    check("compact-zoom-is-independent", lambda s: s["views"]["iconSize"] == 24)
    command(["ydotool", "move", 5, 5])
    time.sleep(.3)  # Let the prior native hover tooltip leave the captured frame.
    command(["grim", evidence / "views-compact.png"])
    key(102)
    rows = state()["views"]["rows"]
    for _ in range(rows - 1): key(108)
    for _ in range(math.ceil(93 / rows) - 1): key(106)
    key(105)
    check("compact-incomplete-column-remembers-row", lambda s: s["cursor"] == (math.ceil(93 / rows) - 2) * rows + rows - 1)
    key(102)
    header("List view")
    wait(lambda s: len(s["views"].get("handles", [])) == 2)
    check("details-keeps-its-own-zoom", lambda s: s["views"]["iconSize"] == 20)
    check("details-resizers-stay-in-intercolumn-gaps", lambda s: all(
          handle["x"] >= s["views"]["cells"][i]["x"] + s["views"]["cells"][i]["width"] - .5
          and handle["x"] + handle["width"] <= s["views"]["cells"][i + 1]["x"] + .5
          for i, handle in enumerate(s["views"]["handles"])))
    before = state()["columnGeometry"]["header"]
    drag(state()["views"]["handles"][0], 25)
    check("details-column-pointer-resize-and-shared-geometry", lambda s: s["columnGeometry"]["header"][1] > before[1] + 20
          and all(abs(a-b) < .5 for a, b in zip(s["columnGeometry"]["header"], s["columnGeometry"]["row"])))
    focus("Size column width")
    before_key = state()["views"]["columnShares"]
    key(105)
    check("details-column-keyboard-resize", lambda s: s["views"]["columnShares"] != before_key
          and s["views"]["columnShares"][1] < before_key[1])
    command(["grim", evidence / "views-details.png"])
    before_size = state()["layoutGeometry"]
    ipc("panelWidth", "10000"); ipc("panelHeight", "10000")
    check("dialog-size-is-screen-contained", lambda s: s["layoutGeometry"]["width"] <= 1280 and s["layoutGeometry"]["height"] <= 800)
    # Grow from a smaller preferred size so both resize axes can travel.
    ipc("panelWidth", "1110"); ipc("panelHeight", "680")
    before_size = state()["layoutGeometry"]
    drag(state()["views"]["resize"], 32, 24)
    check("dialog-pointer-resizes-both-axes", lambda s: s["layoutGeometry"]["width"] >= before_size["width"] + 25
          and s["layoutGeometry"]["height"] >= before_size["height"] + 20)
    focus("Dialog size"); before_size = state()["layoutGeometry"]; key(105); key(103)
    check("dialog-keyboard-resizes-both-axes", lambda s: s["layoutGeometry"]["width"] < before_size["width"]
          and s["layoutGeometry"]["height"] < before_size["height"])
    settings = state()["views"]
    ipc("focusListing"); key(102); key(28)
    wait(lambda s: s["settled"])
    open_request("open", "dev.filechooser.views.reopen", str(base), multiple=True)
    check("views-reopen-restores-mode-zooms-columns-and-size", lambda s: all(s["views"][name] == settings[name]
          for name in ("mode", "zooms", "columnShares", "dialogWidth", "dialogHeight")))
    check("views-reopen-renders-size-and-aligned-columns", lambda s: abs(s["layoutGeometry"]["width"] - settings["dialogWidth"]) < 1
          and abs(s["layoutGeometry"]["height"] - settings["dialogHeight"]) < 1
          and all(abs(a-b) < .5 for a, b in zip(s["columnGeometry"]["header"], s["columnGeometry"]["row"])))
    on_disk = json.loads((runtime / "profile/cache/atmosphera/filechooser.json").read_text())
    check("views-persisted-json-matches-consumer", lambda s: on_disk["preferences"]["views"] == s["views"]["preferences"])
    # Real image decoding, then off must remove sources in every presentation.
    open_request("open", "dev.filechooser.views.thumbnails", str(runtime / "Fieldwork"))
    for label in ("Grid view", "Compact view", "List view"):
        header(label)
        wait(lambda s: any(t.get("imageReady") for t in s["thumbnails"]["tiles"]))
        check("thumbnails-on-consumer-" + label, lambda s: any(t.get("imageReady") for t in s["thumbnails"]["tiles"]))
        open_options()
        focus("Thumbnails"); key(57)
        wait(lambda s: not s["views"]["thumbnails"])
        check("thumbnails-off-removes-sources-" + label, lambda s: not s["thumbnails"]["tiles"] and bool(s["thumbnails"]["entries"])
              and all(not t.get("source") and not t.get("imageReady") for t in s["thumbnails"]["entries"]))
        command(["grim", evidence / ("views-no-thumbnails-" + state()["view"] + ".png")])
        key(57)
        key(1)
    ipc("grid"); key(1)
