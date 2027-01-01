"""Native narrow popup, filter, footer and resize-retention walks."""
import json


def pointer_point(x, y, output):
    """The private native pointer's absolute coordinate space is 1280x800."""
    return [int(x * 1280 / output["width"]), int(y * 800 / output["height"])]


def exercise(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus):
    base = runtime / "Narrow"
    child = base / "Child"
    child.mkdir(parents=True)
    for i in range(100):
        (base / f"Entry {i:03}.txt").write_text("Retain this preview and scroll.\n")
    bookmarks = runtime / "profile/config/gtk-3.0/bookmarks"
    bookmarks.parent.mkdir(parents=True, exist_ok=True)
    previous = bookmarks.read_bytes() if bookmarks.exists() else b""

    def click(rect, button=272):
        g = state()["layoutGeometry"]
        command(["ydotool", "click", int(g["x"] + rect["x"] + rect["width"] / 2),
                 int(g["y"] + rect["y"] + rect["height"] / 2), button, 0])
        command(["ydotool", "move", 5, 5])

    def header(label):
        click(next(c for c in state()["layoutGeometry"]["header"] if c["name"] == label))

    def open_places():
        header("Expand sidebar")
        wait(lambda s: s["layoutGeometry"]["placesOpen"] and bool(s["popupFrames"]))

    def narrow():
        ipc("panelWidth", "560")
        wait(lambda s: abs(s["layoutGeometry"]["width"] - 560) < .5 and s["layoutGeometry"]["narrow"])

    def cursor_visible(s):
        entries = s["layoutGeometry"]["entries"]
        cursor, viewport = entries["cursor"], entries["viewport"]
        return (cursor["y"] >= viewport["y"] - .5
                and cursor["y"] + cursor["height"] <= viewport["y"] + viewport["height"] + .5)

    def at_bottom(s):
        scroll = s["scroll"]
        return abs(scroll["y"] + scroll["height"] - scroll["contentHeight"]) < .5 and cursor_visible(s)

    def resize_with_entry(kind, label):
        before = state()["pathEntry"][kind]
        limit = state()["layoutGeometry"]["wideMinimumWidth"]
        for width in (limit + 1, limit - 1, 560):
            ipc("panelWidth", str(width))
            wait(lambda s: abs(s["layoutGeometry"]["width"] - width) < .5)
            check("narrow-resize-retains-" + kind + "-" + str(width), lambda s:
                  s["focusedControl"] == label and s["pathEntry"][kind]["text"] == before["text"]
                  and s["pathEntry"][kind]["selection"] == before["selection"] and not s["settled"])

    try:
        bookmarks.write_text(base.as_uri() + " Narrow\n" + child.as_uri() + " Child\n")
        open_request("open", "dev.filechooser.narrow", str(base), multiple=True)
        ipc("refreshPlaces")
        wait(lambda s: not s["placesLoading"] and len(s["placesState"]["favorites"]) == 2)
        exercise_sidebar_threshold(ipc, state, wait, check)
        narrow()
        open_places()
        header("Collapse sidebar")
        check("narrow-sidebar-button-toggles-closed", lambda s: not s["layoutGeometry"]["placesOpen"])
        open_places()
        check("narrow-sidebar-popup-contained", lambda s: all(
            r["x"] >= s["layoutGeometry"]["x"] - .5
            and r["y"] >= s["layoutGeometry"]["y"] - .5
            and r["x"] + r["width"] <= s["layoutGeometry"]["x"] + s["layoutGeometry"]["width"] + .5
            and r["y"] + r["height"] <= s["layoutGeometry"]["y"] + s["layoutGeometry"]["height"] + .5
            for r in s["popupFrames"]))
        rows = [r for r in state()["placesState"]["rows"] if r["kind"] == "bookmark"]
        click(rows[0], 273)
        wait(lambda s: s["placesState"]["menu"]["open"])
        key(1)
        check("narrow-favorite-menu-Escape-keeps-sidebar", lambda s:
              not s["placesState"]["menu"]["open"] and s["layoutGeometry"]["placesOpen"]
              and s["focusedControl"] == "Narrow")
        # Moving the same focused rail back into the wide layout must not
        # rebuild it, lose the row, or leave a popup above the listing.
        ipc("panelWidth", str(state()["layoutGeometry"]["wideMinimumWidth"] + 1))
        wait(lambda s: not s["layoutGeometry"]["narrow"] and not s["layoutGeometry"]["placesOpen"])
        check("narrow-sidebar-to-wide-retains-exact-focus", lambda s: s["focusedControl"] == "Narrow")
        narrow()
        wait(lambda s: s["layoutGeometry"]["placesOpen"])
        check("narrow-wide-to-sidebar-retains-exact-focus", lambda s: s["focusedControl"] == "Narrow")
        rows = [r for r in state()["placesState"]["rows"] if r["kind"] == "bookmark"]
        source, target = rows[1], rows[0]
        g = state()["layoutGeometry"]
        start = (g["x"] + source["x"] + source["width"] / 2, g["y"] + source["y"] + source["height"] / 2)
        end = (g["x"] + target["x"] + target["width"] / 2, g["y"] + target["y"])
        command(["ydotool", "drag", *map(int, (*start, *end)), 0])
        wait(lambda s: not s["placesState"]["busy"] and not s["placesLoading"]
             and [p["path"] for p in s["placesState"]["favorites"]] == [str(child), str(base)])
        check("narrow-sidebar-drag-persists", lambda s:
              bookmarks.read_text().splitlines() == [child.as_uri() + " Child", base.as_uri() + " Narrow"]
              and s["layoutGeometry"]["placesOpen"])
        click(next(r for r in state()["placesState"]["rows"] if r["kind"] == "bookmark" and r["path"] == str(child)))
        wait(lambda s: s["ready"] and s["path"] == str(child) and not s["layoutGeometry"]["placesOpen"])
        check("narrow-choosing-place-closes-popup-not-dialog", lambda s: not s["settled"])
        open_places(); key(1)
        check("narrow-sidebar-Escape-returns-button", lambda s: not s["layoutGeometry"]["placesOpen"]
              and not s["settled"] and s["focusedControl"] == "Expand sidebar")
        header("Filter names")
        check("narrow-filter-icon-focuses-field", lambda s: s["focusedControl"] == "Filter names")
        ipc("focusListing")
        check("narrow-empty-filter-leaves-to-icon", lambda s:
              any(c["name"] == "Filter names" and c["iconOnly"] for c in s["layoutGeometry"]["header"]))
        header("Filter names"); command(["ydotool", "type", "Entry"])
        wait(lambda s: s["filterText"] == "Entry")
        key(105, 42)
        resize_with_entry("filter", "Filter names")
        ipc("focusListing")
        check("narrow-nonempty-filter-stays-visible", lambda s:
              any(c["name"] == "Filter names" and not c["iconOnly"] for c in s["layoutGeometry"]["header"])
              and s["filterText"] == "Entry")
        key(33, 29); key(1)
        check("narrow-filter-Escape-clears-and-collapses", lambda s: not s["filterText"] and not s["settled"]
               and any(c["name"] == "Filter names" and c["iconOnly"] for c in s["layoutGeometry"]["header"]))
        key(38, 29)
        command(["ydotool", "type", str(base / "Missing")])
        wait(lambda s: s["pathEntry"]["location"]["text"] == str(base / "Missing"))
        key(105, 42)
        resize_with_entry("location", "Location")
        key(1)
        wait(lambda s: not s["pathEntry"]["location"]["completionOpen"])
        if state()["pathEditing"]:
            key(1)
        key(103, 56)
        wait(lambda s: s["ready"] and s["path"] == str(base))
        ipc("list"); ipc("focusListing"); key(107)
        wait(lambda s: len(s["selected"]) == 1 and s["scroll"]["y"] > 0)
        wait(at_bottom)
        bottom = state()
        ipc("panelWidth", str(bottom["layoutGeometry"]["wideMinimumWidth"] + 1))
        wait(lambda s: not s["layoutGeometry"]["narrow"] and at_bottom(s))
        check("narrow-grow-at-end-clamps-with-last-row-visible", lambda s:
              at_bottom(s) and s["selected"] == bottom["selected"] and s["cursor"] == bottom["cursor"])
        (evidence / "narrow-bottom-resize.json").write_text(json.dumps({"before": bottom, "after": state()}, indent=2))
        narrow()
        key(107); key(104); key(104)
        wait(lambda s: cursor_visible(s) and 0 < s["scroll"]["y"]
             < s["scroll"]["contentHeight"] - s["scroll"]["height"] - 100)
        key(57)
        wait(lambda s: s["preview"])
        focus("File name"); key(30, 29); command(["ydotool", "type", "Typed text.txt"])
        key(105, 42)
        before = state()
        (evidence / "narrow-before-preview-resize.json").write_text(json.dumps(before, indent=2))
        for width in (before["layoutGeometry"]["wideMinimumWidth"] + 1,
                      before["layoutGeometry"]["wideMinimumWidth"] - 1, 560):
            ipc("panelWidth", str(width))
            wait(lambda s: abs(s["layoutGeometry"]["width"] - width) < .5)
            check("narrow-resize-retains-preview-selection-scroll-text-" + str(width), lambda s:
                  s["selected"] == before["selected"] and s["cursor"] == before["cursor"]
                  and abs(s["scroll"]["y"] - before["scroll"]["y"]) < 1
                  and s["pathEntry"]["name"]["text"] == "Typed text.txt"
                   and s["nameSelection"] == before["nameSelection"]
                   and s["focusedControl"] == "File name" and s["preview"]
                   and cursor_visible(s)
                   and s["name"] == before["name"] and s["previewFrame"]["details"] == before["previewFrame"]["details"])
        (evidence / "narrow-retained-state.json").write_text(json.dumps({"before": before, "after": state()}, indent=2))
        open_request("save", "dev.filechooser.narrow-save", str(base), current_name="New note.txt",
                     filters=[["Text", [[0, "*.txt"]]]])
        narrow()
        controls = state()["bottomGeometry"]["footer"]
        check("narrow-save-name-first-actions-second", lambda s:
              controls[0]["y"] + controls[0]["height"] <= controls[-1]["y"] + .5
              and all(abs(c["center"] - controls[-1]["center"]) < .5 for c in controls[2:]))
        focus("Save"); key(28)
        wait(lambda s: s["settled"])
        check("narrow-save-two-rows-returns-exact-path", lambda s:
              s["replies"][-1]["results"]["uris"] == [(base / "New note.txt").as_uri()]
              and not (base / "New note.txt").exists())
    finally:
        bookmarks.write_bytes(previous)
        ipc("refreshPlaces")
    exercise_small_output(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus)
    ipc("open", "open")
    wait(lambda s: s["ready"] and s["focus"] == "listing")


def exercise_sidebar_threshold(ipc, state, wait, check):
    """The same width must choose the same layout from either direction."""
    original = state()["layoutGeometry"]["appearance"]["sidebarCard"]
    try:
        for card in (False, True):
            ipc("sidebarCard", str(card).lower())
            limit = state()["layoutGeometry"]["wideMinimumWidth"]
            for origin in ("wide", "narrow"):
                for delta in (-1, 1):
                    ipc("panelWidth", str(limit + (50 if origin == "wide" else -50)))
                    wait(lambda s: s["layoutGeometry"]["narrow"] == (origin == "narrow"))
                    width = limit + delta
                    ipc("panelWidth", str(width))
                    wait(lambda s: abs(s["layoutGeometry"]["width"] - width) < .5)
                    check(f"sidebar-threshold-card-{str(card).lower()}-from-{origin}-{delta}", lambda s:
                        s["layoutGeometry"]["narrow"] == (delta < 0)
                        and s["layoutGeometry"]["wideMinimumWidth"] == limit)
    finally:
        ipc("sidebarCard", str(original).lower())


def exercise_small_output(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus):
    from filechooser_overlay import contained

    base = runtime / "Small output" / ("long-path-" * 8) / ("another-path-" * 7)
    base.mkdir(parents=True)
    name = "n" * 196 + ".txt"
    (base / name).write_text("small output consumer bytes\n")
    for i in range(60):
        (base / f"Folder {i:02}").mkdir()
    accept = "Choose " + "long label " * 20
    type_label = "Type " + "long label " * 20
    suffix = "extension" * 20
    choices = [[f"choice{i}", f"Option {i} " + "long label " * 20, [], "true"] for i in range(40)]
    output = next(o for o in json.loads(command(["swaymsg", "-r", "-t", "get_outputs"])) if o["active"])
    mode, scale = output["current_mode"], state()["interfaceScale"]
    memory = runtime / "profile/cache/atmosphera/filechooser.json"

    def fits(s):
        g = s["layoutGeometry"]
        frames = [*g["header"], g["listing"], *g["footer"], g["bandViewport"]]
        rows = [g["footer"][:2], g["footer"][2:]] if g["narrow"] else [g["footer"]]
        return (g["x"] >= 0 and g["y"] >= 0
                and g["x"] + g["width"] <= 800 and g["y"] + g["height"] <= 600
                and all(r["x"] >= -.5 and r["y"] >= -.5
                        and r["x"] + r["width"] <= g["width"] + .5
                        and r["y"] + r["height"] <= g["height"] + .5 for r in frames)
                and all(a["x"] + a["width"] <= b["x"] + .5 for row in rows for a, b in zip(row, row[1:]))
                and (not g["narrow"] or rows[0][-1]["y"] + rows[0][-1]["height"] <= rows[1][0]["y"] + .5)
                and g["bandViewport"]["height"] <= 600 / 4)

    def wheel(frame, delta):
        g = state()["layoutGeometry"]
        point = pointer_point(g["x"] + frame["x"] + frame["width"] / 2,
                              g["y"] + frame["y"] + frame["height"] / 2, g["output"])
        command(["ydotool", "move", *point])
        command(["ydotool", "scroll", "wheel", delta])
        command(["ydotool", "scroll-stop"])

    # Create a genuine saved preference through the successful request boundary.
    # The next window, not a helper invocation, must fit it without rewriting it.
    open_request("save", "dev.filechooser.saved-size", str(base), current_name="saved-size.txt")
    ipc("preferredSize", "1600", "900")
    focus("Save"); key(28)
    wait(lambda s: s["settled"] and not s["memorySavePending"])
    original, stamp = memory.read_bytes(), memory.stat().st_mtime_ns
    try:
        command(["swaymsg", "output", output["name"], "mode", "800x600"])
        ipc("interfaceScale", "1.2")
        open_request("save", "dev.filechooser.small", str(base), current_name=name,
                     accept_label=accept, filters=[[type_label, [[0, "*." + suffix]]]], choices=choices)
        wait(lambda s: s["layoutGeometry"]["output"] == {"width": 800, "height": 600}
             and s["interfaceScale"] == 1.2)
        check("small-output-800x600-largest-scale-no-overlap", fits)
        check("small-output-saved-preference-not-actual-size", lambda s:
              s["views"]["dialogWidth"] == 1600 and s["views"]["dialogHeight"] == 900
              and s["layoutGeometry"]["width"] < 800 and s["layoutGeometry"]["height"] < 600)
        check("small-output-long-labels-elide-not-resize", lambda s:
              s["layoutGeometry"]["footerLabels"]["accept"] == accept
              and s["layoutGeometry"]["footerLabels"]["acceptElided"]
              and s["layoutGeometry"]["footerLabels"]["typeElided"]
              and s["layoutGeometry"]["footerLabels"]["extensionElided"])
        wheel(state()["layoutGeometry"]["bandViewport"], 15)
        wait(lambda s: s["layoutGeometry"]["bandViewport"]["contentY"] > 0)
        check("small-output-options-pointer-scroll", fits)
        ipc("focusListing")
        focus(choices[-1][1]); key(57)
        check("small-output-last-option-key-scroll-and-toggle", lambda s:
              s["choices"]["choice39"] == "false" and s["layoutGeometry"]["bandViewport"]["contentY"] > 0 and fits(s))
        focus("File type"); key(57)
        wait(contained)
        check("small-output-type-popup-contained", contained)
        key(1)
        focus("View"); key(28)
        wait(contained)
        focus("Show hidden files"); key(57)
        check("small-output-View-last-control-reachable", lambda s: s["hidden"] and contained(s))
        key(1)
        # The directory menu has enough rows to require real scrolling.
        arrow = next(c for c in state()["layoutGeometry"]["header"] if c.get("kind") == "children" and c.get("path") == str(base))
        g = state()["layoutGeometry"]
        point = pointer_point(g["x"] + arrow["x"] + arrow["width"] / 2,
                              g["y"] + arrow["y"] + arrow["height"] / 2, g["output"])
        command(["ydotool", "click", *point, 272, 0])
        wait(lambda s: s["pathEntry"]["location"]["menuOpen"])
        key(107)
        check("small-output-menu-End-scrolls-current-row-inside", lambda s:
              s["pathEntry"]["location"]["menuGeometry"]["contentY"] > 0
              and s["pathEntry"]["location"]["menuGeometry"]["top"] >= -.5
              and s["pathEntry"]["location"]["menuGeometry"]["bottom"]
              <= s["pathEntry"]["location"]["menuGeometry"]["contentHeight"] + .5 and contained(s))
        menu = state()["popupFrames"][-1]
        before_scroll = state()["pathEntry"]["location"]["menuGeometry"]["contentY"]
        wheel(dict(menu, x=menu["x"] - g["x"], y=menu["y"] - g["y"]), -15)
        check("small-output-menu-pointer-scrolls-within-bounds", lambda s: contained(s)
              and s["pathEntry"]["location"]["menuGeometry"]["contentY"] < before_scroll)
        key(1)
        command(["grim", evidence / "small-output-800x600-scale-1.2.png"])
        ipc("focusListing")
        focus("Cancel"); key(28)
        wait(lambda s: s["settled"] and not s["memorySavePending"])
        check("small-output-open-and-close-preserve-saved-file", lambda s:
              memory.read_bytes() == original and memory.stat().st_mtime_ns == stamp)
        for method, options in (("open", {}), ("open", {"directory": True}),
                                ("saveFiles", {"files": [list(b"batch.txt\0")]})):
            open_request(method, "dev.filechooser.small-modes", str(base), choices=choices, **options)
            check("small-output-mode-contained-" + method + ("-folder" if options.get("directory") else ""), fits)
            focus("Cancel"); key(28); wait(lambda s: s["settled"])
        open_request("open", "dev.filechooser.small-accept", str(base), accept_label=accept, choices=choices)
        focus("File name"); command(["ydotool", "type", name])
        wait(lambda s: s["pathEntry"]["name"]["text"] == name)
        if state()["pathEntry"]["name"]["completionOpen"]:
            key(1)
        focus(accept); key(28)
        wait(lambda s: s["settled"])
        check("small-output-elided-accept-consumer", lambda s:
              s["replies"][0]["results"]["uris"] == [(base / name).as_uri()]
              and (base / name).read_text() == "small output consumer bytes\n")
    finally:
        ipc("interfaceScale", str(scale))
        command(["swaymsg", "output", output["name"], "mode", f'{mode["width"]}x{mode["height"]}'])
