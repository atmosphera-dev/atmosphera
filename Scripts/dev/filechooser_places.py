"""Native favorite controls, history viewport/selection and external Wayland drop."""
import ctypes
import json
import os
from pathlib import Path
import struct
import subprocess
import time


def exercise(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus):
    base = runtime / "Places"
    (base / "Child").mkdir(parents=True)
    for i in range(70): (base / f"Place {i:03}.txt").write_text("history fixture\n")
    long_title = "Choose a file " + "with its complete accessible title " * 8
    open_request("open", "dev.filechooser.places", str(base), multiple=True, title=long_title)
    # This centerline contract is the mounted wide sidebar, not the popup below
    # the header. The narrow suite separately exercises that same rail in it.
    # Keep the saved wide size: navigating can reveal Back/Forward and raise the
    # header's wide minimum. A one-pixel initial margin hides the rail mid-walk.
    ipc("panelWidth", str(state()["views"]["dialogWidth"]))
    wait(lambda s: not s["layoutGeometry"]["narrow"])
    wait(lambda s: not s["placesLoading"])
    check("sidebar-long-title-elides-with-full-accessible-name", lambda s:
          s["placesState"]["titleGeometry"]["truncated"]
          and s["placesState"]["titleGeometry"]["accessibleName"] == long_title)
    exercise_sidebar_layout(runtime, ipc, state, wait, check)
    check("sidebar-empty-favorites-keeps-add-heading", lambda s:
          not s["placesState"]["favorites"] and "Favorites" in s["placesState"]["headings"])
    check("sidebar-empty-devices-has-no-heading", lambda s:
          not s["removable"] and "Devices" not in s["placesState"]["headings"])
    bookmarks = runtime / "profile/config/gtk-3.0/bookmarks"
    bookmarks.parent.mkdir(parents=True, exist_ok=True)
    # Listing every recent folder above it must remove the whole Recent group.
    bookmarks.write_text("".join(Path(p["path"]).as_uri() + "\n" for p in state()["recentRows"]))
    ipc("refreshPlaces")
    wait(lambda s: not s["placesLoading"] and not s["recentRows"])
    check("sidebar-empty-recent-has-no-heading", lambda s: "Recent" not in s["placesState"]["headings"])
    bookmarks.write_bytes(b"")
    ipc("refreshPlaces")
    wait(lambda s: not s["placesLoading"] and not s["placesState"]["favorites"])
    check("places-edit-controls-present", lambda s: "favorites" in s.get("placesState", {}))
    focus("Add current folder to favorites"); key(28)
    wait(lambda s: any(p["path"] == str(base) for p in s["placesState"]["favorites"]) and not s["placesState"]["busy"])
    check("favorite-add-persists-GTK-bookmark", lambda s: base.as_uri() in bookmarks.read_text())
    focus("Places"); ipc("refreshPlaces")
    wait(lambda s: not s["placesLoading"])
    check("places-unchanged-refresh-retains-native-focus", lambda s: s["focusedControl"] == "Places")
    key(103, 56)  # Alt+Up, then add another folder through the same control.
    wait(lambda s: s["ready"] and s["path"] == str(runtime))
    focus("Add current folder to favorites"); key(28)
    wait(lambda s: len(s["placesState"]["favorites"]) == 2 and not s["placesState"]["busy"])

    def click(rect, button=272):
        g = state()["layoutGeometry"]
        command(["ydotool", "click", int(g["x"]+rect["x"]+rect["width"]/2),
                 int(g["y"]+rect["y"]+rect["height"]/2), button, 0])
        command(["ydotool", "move", 5, 5])

    def menu(action, pointer=False):
        if pointer:
            click(next(row for row in state()["placesState"]["rows"] if row["kind"] == "bookmark" and row["path"] == str(base)), 273)
        else:
            focus("Places"); key(68, 42)
        wait(lambda s: s["placesState"]["menu"]["open"])
        menu = state()["placesState"]["menu"]
        check("favorite-menu-contained-" + action, lambda s: menu["frame"]["x"] >= -.5 and menu["frame"]["y"] >= -.5
              and menu["frame"]["x"] + menu["frame"]["width"] <= s["layoutGeometry"]["width"] + .5
              and menu["frame"]["y"] + menu["frame"]["height"] <= s["layoutGeometry"]["height"] + .5)
        index = next(i for i, e in enumerate(menu["entries"]) if e["key"] == action)
        if pointer: click(next(row for row in menu["rows"] if row["key"] == action))
        else:
            key(102)
            for _ in range(index): key(108)
            key(28)
        wait(lambda s: not s["placesState"]["menu"]["open"] and not s["placesState"]["busy"])

    menu("down")
    check("favorite-keyboard-reorder-persists", lambda s: s["placesState"]["favorites"][-1]["path"] == str(base)
          and bookmarks.read_text().splitlines()[-1] == base.as_uri())
    check("favorite-reorder-returns-visible-focus", lambda s: s["focusedControl"] == "Places")
    menu("up", pointer=True)
    check("favorite-mouse-reorder-up-persists", lambda s: s["placesState"]["favorites"][0]["path"] == str(base))
    focus("Places"); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base))
    check("sidebar-deepest-place-selected-exactly-once", lambda s:
          [p["path"] for p in s["placesState"]["rows"] if p["selected"]] == [str(base)])
    # Mounted group order must agree with the rows' actual vertical geometry.
    order = {"home": 0, "standard": 0, "bookmark": 1, "volume": 2, "recent": 3}
    check("sidebar-group-order-and-geometry", lambda s:
          [order[p["kind"]] for p in s["placesState"]["rows"]] == sorted(order[p["kind"]] for p in s["placesState"]["rows"])
          and all(a["y"] + a["height"] <= b["y"] + .5 for a, b in zip(s["placesState"]["rows"], s["placesState"]["rows"][1:])))
    command(["grim", evidence / "places-favorites.png"])
    exercise_favorite_drag(runtime, evidence, command, ipc, state, wait, check, key, bookmarks, base)

    def header(name):
        focus("View"); key(28)
        wait(lambda s: s["views"]["optionsOpen"])
        s = state(); g = s["layoutGeometry"]
        rect = next(c for c in s["views"]["controls"] if c.get("name") == name)
        command(["ydotool", "click", int(g["x"]+rect["x"]+rect["width"]/2),
                 int(g["y"]+rect["y"]+rect["height"]/2), 272, 0])
        command(["ydotool", "move", 5, 5])
        key(1)

    for name, mode in [("Grid view", "grid"), ("List view", "list"), ("Compact view", "compact")]:
        header(name); ipc("focusListing"); key(107); key(105, 42)
        s = state(); selected, cursor = s["selected"], s["cursor"]
        g = s["layoutGeometry"]; viewport = g["entries"]["viewport"]
        command(["ydotool", "move", int(g["x"]+g["listing"]["x"]+viewport["x"]+viewport["width"]/2),
                 int(g["y"]+g["listing"]["y"]+viewport["y"]+viewport["height"]/2)])
        command(["ydotool", "scroll", "finger", -17]); command(["ydotool", "scroll-stop"])
        saved = state(); x, y = saved["views"]["x"]-saved["views"]["originX"], saved["scroll"]["y"]-saved["views"]["originY"]
        key(38, 29); command(["ydotool", "type", str(base / "Child")]); key(28)
        wait(lambda s: s["ready"] and s["path"] == str(base / "Child"))
        check("sidebar-deepest-ancestor-selected-" + mode, lambda s:
              [p["path"] for p in s["placesState"]["rows"] if p["selected"]] == [str(base)])
        key(105, 56)
        wait(lambda s: s["ready"] and s["path"] == str(base) and s["cursor"] == cursor)
        time.sleep(.25)
        (evidence / ("history-" + mode + ".json")).write_text(json.dumps({"saved": saved, "restored": state()}, indent=2))
        check("history-restores-" + mode + "-selection-and-exact-scroll", lambda s: s["selected"] == selected
              and abs(s["views"]["x"]-s["views"]["originX"]-x) < 1 and abs(s["scroll"]["y"]-s["views"]["originY"]-y) < 1)
        before = {t["path"]: t for t in saved["layoutGeometry"]["entries"]["tiles"]}
        check("history-restores-" + mode + "-visible-file-geometry", lambda s: bool(before)
              and {t["path"] for t in s["layoutGeometry"]["entries"]["tiles"]} == set(before) and all(
              abs(t["x"]-before[t["path"]]["x"]) < 1 and abs(t["y"]-before[t["path"]]["y"]) < 1
              for t in s["layoutGeometry"]["entries"]["tiles"]))
        key(106, 56)
        wait(lambda s: s["ready"] and s["path"] == str(base / "Child"))
        key(105, 56); wait(lambda s: s["ready"] and s["path"] == str(base))

    menu("remove", pointer=True)
    check("favorite-remove-persists", lambda s: not any(p["path"] == str(base) for p in s["placesState"]["favorites"])
          and base.as_uri() not in bookmarks.read_text())
    check("favorite-remove-returns-neighbor-focus", lambda s: s["focusedControl"] == runtime.name)
    exercise_drop(runtime, evidence, command, ipc, state, wait, check, key)


def exercise_sidebar_layout(runtime, ipc, state, wait, check):
    """Measure the mounted consumer at the smallest width that stays wide."""
    original = state()["layoutGeometry"]["appearance"]["sidebarCard"]
    width = state()["layoutGeometry"]["width"]
    config = runtime / "profile/config/user-dirs.dirs"
    previous = config.read_bytes()
    folders = ("DESKTOP", "DOWNLOAD", "DOCUMENTS", "PICTURES", "MUSIC", "VIDEOS", "TEMPLATES", "PUBLICSHARE")
    expected = {"Home", "Desktop", "Downloads", "Documents", "Pictures", "Music", "Videos", "Templates", "Publicshare"}
    try:
        for folder in folders:
            (runtime / "Standard places" / folder).mkdir(parents=True)
        config.write_text("".join(f'XDG_{folder}_DIR="{runtime / "Standard places" / folder}"\n' for folder in folders))
        ipc("refreshPlaces")
        wait(lambda s: not s["placesLoading"] and len([r for r in s["placesState"]["rows"]
             if r["kind"] in ("home", "standard")]) == len(expected))
        for card in (False, True):
            ipc("sidebarCard", str(card).lower())
            limit = state()["layoutGeometry"]["wideMinimumWidth"]
            ipc("panelWidth", str(limit))
            wait(lambda s: not s["layoutGeometry"]["narrow"]
                 and abs(s["layoutGeometry"]["width"] - limit) < .5)
            suffix = "-card-" + str(card).lower()
            check("sidebar-title-and-path-share-centerline" + suffix, lambda s: all(
                abs(s["placesState"]["titleGeometry"]["y"] + s["placesState"]["titleGeometry"]["height"] / 2
                    - c["y"] - c["height"] / 2) < .5 for c in s["layoutGeometry"]["header"]))
            check("sidebar-narrowest-wide-listing-minimum" + suffix, lambda s:
                s["layoutGeometry"]["listing"]["width"] >= s["layoutGeometry"]["listingMinimumWidth"] - .5)
            check("sidebar-standard-names-fit" + suffix, lambda s:
                {r["name"] for r in s["placesState"]["rows"] if r["kind"] in ("home", "standard")} == expected
                and all(not r["textTruncated"]
                    for r in s["placesState"]["rows"] if r["kind"] in ("home", "standard")))
    finally:
        config.write_bytes(previous)
        ipc("refreshPlaces")
        wait(lambda s: not s["placesLoading"])
        ipc("sidebarCard", str(original).lower())
        ipc("panelWidth", str(width))
        wait(lambda s: not s["layoutGeometry"]["narrow"])


class BookmarkWrites:
    """Count completed atomic replacements, not coalesced file-watch refreshes."""
    def __init__(self, path):
        self.name = path.name.encode()
        libc = ctypes.CDLL(None, use_errno=True)
        self.fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        if libc.inotify_add_watch(self.fd, os.fsencode(path.parent), 0x80) < 0:  # IN_MOVED_TO
            os.close(self.fd)
            raise OSError(ctypes.get_errno(), "inotify_add_watch")
        self.total = 0

    def count(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                return self.total
            offset = 0
            while offset < len(data):
                _, mask, _, size = struct.unpack_from("iIII", data, offset)
                name = data[offset + 16:offset + 16 + size].rstrip(b"\0")
                self.total += bool(mask & 0x80 and name == self.name)
                offset += 16 + size


def exercise_favorite_drag(runtime, evidence, command, ipc, state, wait, check, key, bookmarks, base):
    writes = BookmarkWrites(bookmarks)
    try:
        favorite_drag_cases(runtime, evidence, command, ipc, state, wait, check, key, bookmarks, base, writes)
    finally:
        os.close(writes.fd)


def favorite_drag_cases(runtime, evidence, command, ipc, state, wait, check, key, bookmarks, base, writes):
    third = runtime / "Drag third"
    third.mkdir()
    foreign = b"smb://server/share Keep network label\n"
    missing = b"file:///missing Keep missing\n"
    a = (base.as_uri() + " Places\n").encode()
    b = (runtime.as_uri() + " " + runtime.name + "\n").encode()
    c = (third.as_uri() + " Drag third\n").encode()
    initial = foreign + a + missing + b + c.rstrip(b"\n")
    bookmarks.write_bytes(initial)
    ipc("refreshPlaces")
    wait(lambda s: [p["path"] for p in s["placesState"]["favorites"]] == [str(base), str(runtime), str(third)]
         and not s["placesLoading"])

    def row(path):
        return next(p for p in state()["placesState"]["rows"] if p["kind"] == "bookmark" and p["path"] == str(path))

    def point(rect, fraction=.5):
        g = state()["layoutGeometry"]
        return (g["x"] + rect["x"] + rect["width"] / 2,
                g["y"] + rect["y"] + rect["height"] * fraction)

    def pointer(kind, position):
        ipc("placePointer", kind, str(position[0]), str(position[1]))

    def begin(destination):
        pointer("press", point(row(third)))
        pointer("move", destination)
        wait(lambda s: s["placesState"]["dragging"])

    def release(destination):
        pointer("release", destination)
        wait(lambda s: not s["placesState"]["dragging"] and not s["placesState"]["busy"] and not s["placesLoading"])

    up = point(row(base), .1)
    before_writes = writes.count()
    begin(up)
    check("favorite-drag-up-line-and-no-early-write", lambda s: s["placesState"]["landing"]["before"] == str(base)
          and bookmarks.read_bytes() == initial and writes.count() == before_writes
          and s["focusedControl"] == "Drag third")
    ipc("refreshPlaces")
    wait(lambda s: not s["placesLoading"])
    check("favorite-drag-refresh-keeps-focus-grab-and-order", lambda s: s["placesState"]["dragging"]
          and s["focusedControl"] == "Drag third"
          and [p["path"] for p in s["placesState"]["rows"] if p["kind"] == "bookmark"] == [str(base), str(runtime), str(third)]
          and writes.count() == before_writes)
    command(["grim", evidence / "places-drag-line.png"])
    release(up)
    raised = foreign + c + a + missing + b
    check("favorite-drag-up-disk-bytes", lambda s: bookmarks.read_bytes() == raised
          and [p["path"] for p in s["placesState"]["favorites"]] == [str(third), str(base), str(runtime)]
          and s["focusedControl"] == "Drag third" and writes.count() == before_writes + 1)

    down = point(row(runtime), .9)
    begin(down)
    check("favorite-drag-down-line-and-no-early-write", lambda s: s["placesState"]["landing"]["valid"]
          and s["placesState"]["landing"]["before"] is None and bookmarks.read_bytes() == raised)
    release(down)
    returned = foreign + a + missing + b + c
    check("favorite-drag-down-disk-bytes", lambda s: bookmarks.read_bytes() == returned)

    up = point(row(base), .1)
    begin(up)
    key(1)
    wait(lambda s: not s["placesState"]["dragging"])
    release(up)
    check("favorite-drag-Escape-disk-bytes-and-dialog", lambda s: bookmarks.read_bytes() == returned
          and not s["settled"] and s["focusedControl"] == "Drag third")

    outside = point(state()["layoutGeometry"]["listing"])
    begin(outside)
    check("favorite-drag-outside-no-line", lambda s: not s["placesState"]["landing"]["valid"])
    release(outside)
    check("favorite-drag-outside-disk-bytes", lambda s: bookmarks.read_bytes() == returned and not s["settled"])

    up = point(row(base), .1)
    begin(up)
    extra = b"sftp://server/new External editor\n"
    duplicate = (third.as_uri() + " Duplicate source label\n").encode()
    edited = extra + foreign + b + missing + a + c + duplicate.rstrip(b"\n")
    bookmarks.write_bytes(edited)
    ipc("refreshPlaces")
    wait(lambda s: s["placesState"]["dragging"] and s["placesState"]["favorites"][0]["path"] == str(runtime)
         and not s["placesLoading"])
    check("favorite-drag-external-edit-retains-grab-and-no-write", lambda s: bookmarks.read_bytes() == edited
          and s["placesState"]["landing"]["before"] == str(base) and s["focusedControl"] == "Drag third"
          and [p["path"] for p in s["placesState"]["rows"] if p["kind"] == "bookmark"] == [str(base), str(runtime), str(third)])
    release(up)
    check("favorite-drag-external-edit-resolves-path-disk-bytes", lambda s:
          bookmarks.read_bytes() == extra + foreign + b + missing + c + duplicate + a
          and [p["path"] for p in s["placesState"]["favorites"]] == [str(runtime), str(third), str(base)]
          and next(p["name"] for p in s["placesState"]["favorites"] if p["path"] == str(third)) == "Drag third")
    # Keep the frozen destination visible while an external edit removes it.
    bookmarks.write_bytes(initial)
    ipc("refreshPlaces")
    wait(lambda s: not s["placesLoading"] and s["placesState"]["favorites"][0]["path"] == str(base))
    up = point(row(base), .1)
    begin(up)
    without_target = foreign + missing + b + c.rstrip(b"\n")
    bookmarks.write_bytes(without_target)
    ipc("refreshPlaces")
    wait(lambda s: not s["placesLoading"] and not any(p["path"] == str(base) for p in s["placesState"]["favorites"]))
    before_writes = writes.count()
    release(up)
    check("favorite-drag-missing-destination-no-write-and-focus", lambda s:
          bookmarks.read_bytes() == without_target and writes.count() == before_writes
          and s["focusedControl"] == "Drag third" and not s["settled"])
    # Restore the previous native-menu scenario's first two identities/order.
    bookmarks.write_bytes(initial)
    ipc("refreshPlaces")
    wait(lambda s: s["placesState"]["favorites"][0]["path"] == str(base) and not s["placesLoading"])
    before_writes = writes.count()
    position = point(row(third))
    pointer("press", position)
    pointer("release", position)
    wait(lambda s: s["ready"] and s["path"] == str(third))
    check("favorite-plain-click-navigates-without-reorder", lambda s: not s["placesState"]["dragging"]
          and bookmarks.read_bytes() == initial and writes.count() == before_writes and not s["settled"])
    key(38, 29); command(["ydotool", "type", str(base)]); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base))


def exercise_drop(runtime, evidence, command, ipc, state, wait, check, key):
    # A separate GTK client sends the real Wayland text/uri-list offer. It does
    # not advertise Qt's document-portal filetransfer MIME on this private bus.
    sender = runtime / "drop-source.py"
    uri = (runtime / "Fieldwork/Read me.txt").as_uri()
    sender.write_text('''import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, Gdk, GtkLayerShell
window = Gtk.Window()
GtkLayerShell.init_for_window(window)
GtkLayerShell.set_layer(window, GtkLayerShell.Layer.OVERLAY)
GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.TOP, True)
GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.LEFT, True)
GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
window.set_default_size(140, 60)
item = Gtk.EventBox()
item.set_size_request(140, 60)
item.add(Gtk.Label(label="External file"))
item.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
item.connect("drag-begin", lambda *args: print("DRAG_BEGIN", flush=True))
item.connect("drag-end", lambda *args: print("DRAG_END", flush=True))
def data(widget, context, selection, info, time):
    print("DRAG_DATA_GET", flush=True)
    selection.set_uris([''' + json.dumps(uri) + '''])
item.connect("drag-data-get", data)
window.add(item)
window.show_all()
Gtk.main()
''')
    with (evidence / "drop-source.log").open("w") as log:
        child = subprocess.Popen(["timeout", "30", "python3", "-B", str(sender)], stdout=log, stderr=subprocess.STDOUT)
        try:
            time.sleep(1)
            command(["grim", evidence / "drop-source-ready.png"])
            g = state()["layoutGeometry"]
            command(["ydotool", "drag", 65, 30, int(g["x"] + g["width"] / 2), int(g["y"] + g["height"] / 2), 0])
            wait(lambda s: s["ready"] and s["path"] == str(runtime / "Fieldwork") and s["name"] == "Read me.txt")
            check("external-Wayland-drop-locates-without-accept", lambda s: s["selected"] == [str(runtime / "Fieldwork/Read me.txt")] and not s["settled"])
        finally:
            child.terminate(); child.wait(timeout=10)
    key(1)
    ipc("open", "open"); wait(lambda s: s["ready"] and s["focus"] == "listing")
