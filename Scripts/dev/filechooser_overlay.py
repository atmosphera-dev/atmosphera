"""Real compositor click-through, edge dragging and contained chooser popups."""


def contained(s):
    g = s["layoutGeometry"]
    return bool(s["popupFrames"]) and all(
        r["x"] >= g["x"] - .5 and r["y"] >= g["y"] - .5
        and r["x"] + r["width"] <= g["x"] + g["width"] + .5
        and r["y"] + r["height"] <= g["y"] + g["height"] + .5
        and (not r.get("control") or r["y"] + r["height"] <= r["control"]["y"] + .5
             or r["y"] >= r["control"]["y"] + r["control"]["height"] - .5)
        for r in s["popupFrames"])


def exercise(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus):
    base = runtime / "Fieldwork"
    open_request("open", "dev.filechooser.overlay", str(base), multiple=True,
                 filters=[["All files", [[0, "*"]]], ["Text", [[0, "*.txt"]]]],
                 choices=[["quality", "Quality", [["one", "Original"], ["two", "Compact"]], "one"]])

    def click(rect, button=272):
        g = state()["layoutGeometry"]
        command(["ydotool", "click", int(g["x"] + rect["x"] + rect["width"] / 2),
                 int(g["y"] + rect["y"] + rect["height"] / 2), button, 0])
        command(["ydotool", "move", 5, 5])

    def drag_to(x, y):
        g = state()["layoutGeometry"]
        # Use the title when present, otherwise the top row's free padding.
        title = state()["placesState"]["titleGeometry"]
        sx, sy = ((g["x"] + g["width"] / 2, g["y"] + min(c["y"] for c in g["header"]) / 2)
                  if g["narrow"] else
                  (g["x"] + title["x"] + title["width"] / 2, g["y"] + title["y"] + title["height"] / 2))
        command(["ydotool", "drag", int(sx), int(sy), int(sx + x - g["x"]), int(sy + y - g["y"]), 0])
        command(["ydotool", "move", 5, 5])

    initial = state()["layoutGeometry"]
    check("overlay-starts-centered", lambda s: abs(s["layoutGeometry"]["x"] * 2 + s["layoutGeometry"]["width"]
          - s["layoutGeometry"]["output"]["width"]) < 1
          and abs(s["layoutGeometry"]["y"] * 2 + s["layoutGeometry"]["height"]
                  - s["layoutGeometry"]["output"]["height"]) < 1)
    for edge in ("left", "right", "top", "bottom"):
        g = state()["layoutGeometry"]
        x = 0 if edge == "left" else g["output"]["width"] - g["width"] if edge == "right" else g["x"]
        y = 0 if edge == "top" else g["output"]["height"] - g["height"] if edge == "bottom" else g["y"]
        drag_to(x, y)
        wait(lambda s: abs(s["layoutGeometry"]["x"] - x) < 1 and abs(s["layoutGeometry"]["y"] - y) < 1)
        check("overlay-drag-" + edge, lambda s: not s["settled"] and s["nativeActive"]
              and s["layoutGeometry"]["x"] >= 0 and s["layoutGeometry"]["y"] >= 0
              and s["layoutGeometry"]["x"] + s["layoutGeometry"]["width"] <= s["layoutGeometry"]["output"]["width"] + .5
              and s["layoutGeometry"]["y"] + s["layoutGeometry"]["height"] <= s["layoutGeometry"]["output"]["height"] + .5)
        focus("View"); key(28)
        wait(lambda s: contained(s))
        check("overlay-View-contained-" + edge, contained)
        focus("Sort by"); key(57)
        wait(lambda s: len(s["popupFrames"]) == 2)
        check("overlay-nested-sort-contained-" + edge, contained)
        key(1); key(1)

    # Real windows below the masked overlay, not Qt-injected presses on the
    # chooser. The bar is a test layer-shell surface; the target is a toplevel.
    ipc("panelWidth", str(initial["minimumWidth"]))
    g = state()["layoutGeometry"]
    drag_to(g["output"]["width"] - g["width"], g["output"]["height"] - g["height"])
    ipc("outsideTargets", "true")
    try:
        focused = state()["focusedControl"]
        wait(lambda s: s["outside"]["window"]["width"] > 0)
        command(["ydotool", "click", 5, 5, 272, 0])
        wait(lambda s: s["outside"]["barOpen"])
        check("overlay-bar-button-opens-panel-dialog-stays", lambda s: not s["settled"] and s["nativeActive"])
        g = state()["layoutGeometry"]
        r = state()["outside"]["window"]
        candidates = [(r["x"] + dx, r["y"] + dy) for dx in (10, r["width"] - 10)
                      for dy in (10, r["height"] - 10)]
        x, y = next((x, y) for x, y in candidates if 0 <= x < g["output"]["width"]
                    and 120 < y < g["output"]["height"]
                    and not (g["x"] <= x <= g["x"] + g["width"] and g["y"] <= y <= g["y"] + g["height"]))
        command(["ydotool", "click", int(x), int(y), 272, 0])
        wait(lambda s: s["outside"]["clicks"] == 1)
        check("overlay-window-click-delivered-keyboard-stays", lambda s: not s["settled"] and s["nativeActive"]
              and s["focusedControl"] == focused)
        key(33, 29)
        command(["ydotool", "type", "Read"])
        wait(lambda s: s["filterText"] == "Read")
        check("overlay-outside-click-keeps-real-keys", lambda s: s["focusedControl"] == "Filter names")
        key(1)
    finally:
        ipc("outsideTargets", "false")
    ipc("panelWidth", str(initial["width"]))
    drag_to(initial["x"], initial["y"])

    for label in ("File type", "Quality"):
        focus(label); key(57)
        wait(lambda s: contained(s))
        check("overlay-combo-contained-" + label, contained)
        key(1)
    focus("File name"); command(["ydotool", "type", "Re"])
    wait(lambda s: s["pathEntry"]["name"]["completionOpen"])
    check("overlay-name-completion-contained", contained)
    key(1)
    key(38, 29); command(["ydotool", "type", str(base) + "/R"])
    wait(lambda s: s["pathEntry"]["location"]["completionOpen"])
    check("overlay-location-completion-contained", contained)
    key(1); key(1)
    child = next(c for c in state()["layoutGeometry"]["header"] if c.get("kind") == "children")
    click(child)
    wait(lambda s: bool(s["popupFrames"]))
    check("overlay-breadcrumb-menu-contained", contained)
    key(1)
    ipc("focusListing"); key(102); key(127)  # Menu key
    wait(lambda s: s["operations"]["menu"]["open"])
    check("overlay-file-menu-contained", contained)
    key(1)
    if not state()["placesState"]["favorites"]:
        focus("Add current folder to favorites"); key(28)
        wait(lambda s: bool(s["placesState"]["favorites"]) and not s["placesState"]["busy"])
    if state()["layoutGeometry"]["narrow"] and not state()["layoutGeometry"]["placesOpen"]:
        focus("Expand sidebar"); key(28)
        wait(lambda s: s["layoutGeometry"]["placesOpen"])
    click(next(r for r in state()["placesState"]["rows"] if r["kind"] == "bookmark"), 273)
    wait(lambda s: s["placesState"]["menu"]["open"])
    check("overlay-favorite-menu-contained", contained)
    key(1)
    before = state()["layoutGeometry"]
    click(next(c for c in before["header"] if c.get("name") == "View"))
    check("overlay-control-does-not-drag", lambda s: (s["layoutGeometry"]["x"], s["layoutGeometry"]["y"]) == (before["x"], before["y"]))
    key(1)
    for dx, dy in ((-80, -40), (80, 40)):
        g = state()["layoutGeometry"]
        grip = state()["views"]["resize"]
        x, y = int(g["x"] + grip["x"] + grip["width"] / 2), int(g["y"] + grip["y"] + grip["height"] / 2)
        command(["ydotool", "drag", x, y, x + dx, y + dy, 0])
        wait(lambda s: (s["layoutGeometry"]["width"] < g["width"] if dx < 0 else s["layoutGeometry"]["width"] > g["width"]))
        # On growth this button occupies the newly added input area.
        click(next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "View"))
        wait(lambda s: s["views"]["optionsOpen"])
        check("overlay-mask-follows-pointer-resize-" + str(dx), lambda s: contained(s)
              and not s["settled"] and s["nativeActive"])
        key(1)
    ipc("open", "open")
    wait(lambda s: s["ready"] and s["focus"] == "listing")
