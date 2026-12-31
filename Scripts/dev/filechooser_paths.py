"""Real typed paths, local completion and breadcrumb intents."""
from pathlib import Path
from urllib.parse import unquote, urlsplit


def exercise(runtime, evidence, command, ipc, state, wait, check, open_request, key, focus):
    base = runtime / "Path entry"
    (base / "One/Child").mkdir(parents=True)
    (base / "Other").mkdir()
    (base / "Picture.txt").write_text("typed consumer bytes\n")
    (base / "Second.txt").write_text("second consumer bytes\n")

    def edit(label, text):
        focus(label); key(30, 29); command(["ydotool", "type", text])

    def click(control):
        g = state()["layoutGeometry"]
        x = g["x"] + control["x"] + control["width"] / 2
        y = g["y"] + control["y"] + control["height"] / 2
        command(["ydotool", "click", int(x), int(y), 272, 0])
        command(["ydotool", "move", 5, 5])

    open_request("open", "dev.filechooser.paths", str(base))
    home = str(Path.home())
    click(next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "Home folder"))
    wait(lambda s: s["ready"] and s["path"] == home)
    check("chooser-Home-opens-home-without-accepting", lambda s: not s["settled"] and not s["pathEditing"])
    key(38, 29); command(["ydotool", "type", str(base)]); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base) and not s["pathEditing"])
    edit("File name", "Pic")
    wait(lambda s: s.get("pathEntry", {}).get("name", {}).get("completionOpen", False))
    check("open-name-prefix-completion", lambda s: [e["name"] for e in s["pathEntry"]["name"]["suggestions"]] == ["Picture.txt"])
    wait(lambda s: s["pathEntry"]["name"]["completionRows"])
    check("name-completion-opens-up-inside-dialog", lambda s: bool(s["pathEntry"]["name"]["completionRows"]) and all(
          row["y"] >= s["layoutGeometry"]["y"] - .5
          and row["y"] + row["height"] <= s["pathEntry"]["name"]["field"]["y"] + .5
          and row["x"] >= s["layoutGeometry"]["x"] - .5
          and row["x"] + row["width"] <= s["layoutGeometry"]["x"] + s["layoutGeometry"]["width"] + .5
          for row in s["pathEntry"]["name"]["completionRows"]))
    key(108); key(28)
    check("completion-Enter-selects-without-accepting", lambda s: s["pathEntry"]["name"]["text"] == "Picture.txt" and not s["settled"])
    key(28); wait(lambda s: s["settled"])
    check("typed-open-consumer-bytes", lambda s: s["replies"][0]["results"]["uris"] == [(base / "Picture.txt").as_uri()]
          and Path(unquote(urlsplit(s["replies"][0]["results"]["uris"][0]).path)).read_text() == "typed consumer bytes\n")

    open_request("open", "dev.filechooser.paths", str(base))
    edit("File name", "Pic")
    wait(lambda s: s["pathEntry"]["name"]["completionOpen"])
    key(108); key(28)
    ipc("focusListing"); key(107)
    check("completion-keeps-owner-binding", lambda s: s["selected"] == [str(base / "Second.txt")]
          and s["pathEntry"]["name"]["text"] == "Second.txt")
    focus("Open"); key(28); wait(lambda s: s["settled"])
    check("completion-followed-by-selection-consumer", lambda s: s["replies"][0]["results"]["uris"] == [(base / "Second.txt").as_uri()]
          and Path(unquote(urlsplit(s["replies"][0]["results"]["uris"][0]).path)).read_text() == "second consumer bytes\n")

    open_request("open", "dev.filechooser.paths", str(base))
    edit("File name", "Sec")
    wait(lambda s: s["pathEntry"]["name"]["completionOpen"] and s["pathEntry"]["name"]["completionRows"])
    row = state()["pathEntry"]["name"]["completionRows"][0]
    command(["ydotool", "click", int(row["x"] + row["width"] / 2), int(row["y"] + row["height"] / 2), 272, 0])
    check("completion-mouse-selects-without-accepting", lambda s: s["pathEntry"]["name"]["text"] == "Second.txt" and not s["settled"] and s["focusedControl"] == "File name")
    key(28); wait(lambda s: s["settled"])
    check("completed-mouse-name-returned", lambda s: s["replies"][0]["results"]["uris"] == [(base / "Second.txt").as_uri()])

    escaped = base / "URI names"
    escaped.mkdir()
    for name in ("report%20draft.txt", "report draft.txt", "report#draft.txt", "report?draft.txt", "report-résumé.txt"):
        (escaped / name).write_text("literal " + name + "\n")
    for stem, name in (("report%", "report%20draft.txt"), ("report#", "report#draft.txt"),
                       ("report?", "report?draft.txt"), ("report ", "report draft.txt"),
                       ("report-ré", "report-résumé.txt")):
        open_request("open", "dev.filechooser.paths", str(base))
        edit("File name", (escaped / stem).as_uri())
        wait(lambda s: s["pathEntry"]["name"]["completionOpen"])
        key(15)
        check("uri-completion-displays-" + name, lambda s: s["pathEntry"]["name"]["text"] == (escaped / name).as_uri())
        key(28); wait(lambda s: s["settled"])
        check("uri-completion-consumer-" + name, lambda s: s["replies"][0]["results"]["uris"] == [(escaped / name).as_uri()]
              and Path(unquote(urlsplit(s["replies"][0]["results"]["uris"][0]).path)).read_text() == "literal " + name + "\n")

    links = base / "Links"
    (links / "target/sub").mkdir(parents=True)
    (links / "link").symlink_to(links / "target/sub", target_is_directory=True)
    (links / "Report.txt").write_text("wrong lexical file\n")
    (links / "target/Report.txt").write_text("physical parent file\n")
    open_request("open", "dev.filechooser.paths", str(base))
    edit("File name", str(links / "link") + "/../Report.txt"); key(28)
    wait(lambda s: s["settled"])
    check("symlink-parent-consumer-bytes", lambda s: s["replies"][0]["results"]["uris"] == [(links / "target/Report.txt").as_uri()]
          and Path(unquote(urlsplit(s["replies"][0]["results"]["uris"][0]).path)).read_text() == "physical parent file\n")
    open_request("open", "dev.filechooser.paths", str(base))
    invalid = str(links / "target/Report.txt") + "/."
    edit("File name", invalid); key(28)
    wait(lambda s: bool(s["error"]))
    check("file-dot-refused-with-input-kept", lambda s: not s["settled"] and s["pathEntry"]["name"]["text"] == invalid)

    open_request("save", "dev.filechooser.paths", str(base), current_name="draft.txt")
    edit("File name", "report.txt")
    key(38, 29); command(["ydotool", "type", str(base / "Other")]); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base / "Other"))
    check("location-preserves-edited-save-name", lambda s: s["saveName"] == "report.txt")

    open_request("open", "dev.filechooser.paths", str(base))
    click(next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "Edit location"))
    check("empty-location-bar-click-enters-editing", lambda s: s["pathEditing"] and s["focusedControl"] == "Location")
    key(1)
    key(38, 29); command(["ydotool", "type", str(base) + "/On"])
    wait(lambda s: s["pathEntry"]["location"]["completionOpen"])
    check("location-local-directory-completion", lambda s: [e["text"] for e in s["pathEntry"]["location"]["suggestions"]] == [str(base / "One") + "/"])
    command(["grim", evidence / "path-completion.png"])
    key(15); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base / "One") and not s["pathEditing"])
    check("location-Tab-completes-and-Enter-navigates", lambda s: s["names"] == ["Child"] and not s["settled"])
    segment = next(c for c in state()["layoutGeometry"]["header"] if c.get("kind") == "segment" and c.get("path") == str(base / "One"))
    click(segment)
    check("breadcrumb-click-targets-real-folder", lambda s: s["path"] == str(base / "One") and not s["pathEditing"])
    children = next(c for c in state()["layoutGeometry"]["header"] if c.get("kind") == "children" and c.get("path") == str(base / "One"))
    click(children)
    wait(lambda s: s["pathEntry"]["location"]["menuOpen"] and len(s["pathEntry"]["location"]["menuEntries"]) == 1)
    check("breadcrumb-menu-current-row-contained", lambda s: s["pathEntry"]["location"]["menuGeometry"]["rowHeight"] > 0
          and s["pathEntry"]["location"]["menuGeometry"]["top"] >= -.5
          and s["pathEntry"]["location"]["menuGeometry"]["bottom"] <= s["pathEntry"]["location"]["menuGeometry"]["contentHeight"] + .5)
    command(["grim", evidence / "breadcrumb-subfolders.png"])
    key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base / "One/Child"))
    check("breadcrumb-keyboard-child-menu-navigates", lambda s: not s["settled"])
    # Force a collapsed prefix regardless of remembered size/font preferences.
    deep = base / ("Leading " + "x" * 90) / ("Trailing " + "y" * 90) / "Leaf"
    deep.mkdir(parents=True)
    key(38, 29); command(["ydotool", "type", str(deep)]); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(deep))
    ipc("panelWidth", "0")
    wait(lambda s: any(c.get("name") == "Ancestor folders" for c in s["layoutGeometry"]["header"]))
    ancestor = next(c for c in state()["layoutGeometry"]["header"] if c.get("name") == "Ancestor folders")
    click(ancestor); wait(lambda s: s["pathEntry"]["location"]["menuOpen"])
    visible_paths = {c["path"] for c in state()["layoutGeometry"]["header"] if c.get("kind") == "segment" and c.get("path")}
    check("ancestor-menu-only-collapsed-prefix", lambda s: bool(s["pathEntry"]["location"]["menuEntries"])
          and all(e["path"] not in visible_paths for e in s["pathEntry"]["location"]["menuEntries"]))
    key(1)
    check("breadcrumb-menu-Escape-does-not-cancel", lambda s: not s["settled"] and not s["pathEntry"]["location"]["menuOpen"])
    click(ancestor); wait(lambda s: s["pathEntry"]["location"]["menuOpen"])
    target_index = next(i for i, e in enumerate(state()["pathEntry"]["location"]["menuEntries"]) if e["path"] == str(base))
    key(102)
    for _ in range(target_index):
        key(108)
    key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base))
    check("ancestor-menu-selects-exact-ancestor", lambda s: "One" in s["names"] and "Other" in s["names"] and not s["pathEditing"])
    ipc("panelWidth", "1100")

    open_request("open", "dev.filechooser.paths", str(base), multiple=True)
    edit("File name", '"Picture.txt" "Second.txt"'); key(28)
    wait(lambda s: s["settled"])
    check("open-quoted-multiple-names", lambda s: s["replies"][0]["results"]["uris"] == [(base / n).as_uri() for n in ("Picture.txt", "Second.txt")])

    # Folder mode excludes regular files, broken links and special entries.
    (base / "Broken").symlink_to(base / "Missing")
    open_request("open", "dev.filechooser.paths.folder", str(base), directory=True)
    check("folder-only-listing-and-current-name", lambda s:
          set(s["names"]) == {"One", "Other", "URI names", "Links", deep.relative_to(base).parts[0]}
          and s["pathEntry"]["name"]["text"] == base.name
          and s["omittedItemCount"] == 3)
    edit("Folder", "One")
    wait(lambda s: s["pathEntry"]["name"]["completionOpen"])
    key(1)  # Dismiss name completion, not the request.
    check("folder-name-edit-does-not-select-files", lambda s: not s["settled"] and s["pathEntry"]["name"]["text"] == "One")
    key(33, 29); command(["ydotool", "type", "One"])
    wait(lambda s: s["ready"] and s["filterText"] == "One" and s["names"] == ["One"])
    check("folder-filter-omits-count-line", lambda s: s["omittedItemCount"] == 0)
    key(1)
    focus("Folder"); key(28)
    wait(lambda s: s["settled"])
    check("folder-typed-reply", lambda s: s["replies"][0]["results"]["uris"] == [(base / "One").as_uri()])

    open_request("save", "dev.filechooser.paths", str(base), current_name="keep.txt", filters=[["Text", [[0, "*.txt"]]]])
    key(38, 29); command(["ydotool", "type", str(base / "Other")]); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base / "Other"))
    check("location-keeps-save-name", lambda s: s["saveName"] == "keep.txt")
    edit("File name", "../One/"); key(28)
    wait(lambda s: s["ready"] and s["path"] == str(base / "One"))
    check("typed-save-directory-keeps-prior-leaf", lambda s: s["saveName"] == "keep.txt" and not s["settled"])
    edit("File name", "./New file"); key(28)
    wait(lambda s: s["settled"])
    check("save-relative-path-derived-final-target", lambda s: s["saveName"] == "New file.txt"
          and s["replies"][0]["results"]["uris"] == [(base / "One/New file.txt").as_uri()]
          and not (base / "One/New file.txt").exists())

    open_request("open", "dev.filechooser.paths", str(base))
    key(38, 29); command(["ydotool", "type", "missing/folder"]); key(28)
    wait(lambda s: bool(s["error"]))
    check("invalid-location-keeps-editor-and-listing", lambda s: s["pathEditing"] and s["path"] == str(base) and "Picture.txt" in s["names"] and not s["settled"])
    key(30, 29); command(["ydotool", "type", str(base) + "/On"])
    wait(lambda s: s["pathEntry"]["location"]["completionOpen"])
    key(1)
    check("Escape-dismisses-completion-first", lambda s: s["pathEditing"] and not s["pathEntry"]["location"]["completionOpen"] and not s["settled"])
    key(1)
    check("Escape-leaves-path-editing-second", lambda s: not s["pathEditing"] and not s["settled"])
    ipc("open", "open"); wait(lambda s: s["ready"] and s["focus"] == "listing")
    ipc("panelWidth", "0")
    wait(lambda s: s["layoutGeometry"]["width"] == s["layoutGeometry"]["minimumWidth"])
    check("minimum-path-leaf-legible", lambda s: s["breadcrumbText"][-1] == "Fieldwork" and len(s["breadcrumbGaps"]) > 0
          and all(not gap["clipped"] for gap in s["breadcrumbGaps"]))
    command(["grim", evidence / "path-minimum.png"])
    ipc("panelWidth", "1100")
