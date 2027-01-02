#!/usr/bin/env python3
"""Run real file chooser QML services in an isolated shell in the assigned VM."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave

from filechooser_regression import desktop_fixture
from filechooser_isolation import enter, guest, profile_env
from filechooser_profile import current_profile, workspace, exact_source, profile_argument
from filechooser_operation_files import prepare as prepare_operations, operation_mounts, CASES as OPERATION_FILE_CASES
from filechooser_fixture import listing_socket, shell_settings
from filechooser_location_files import prepare as prepare_locations, decoder_cases, disk_cases
from filechooser_known_main import known_main_errors
PREFIX = "FILECHOOSER_UNITS|"
ERRORS = re.compile(r"TypeError|ReferenceError|Cannot assign|Binding loop|Failed to load configuration|is not a type|Unable to assign|Error:")

def queue_callback_errors(log):
    """Require the intentional throwing unit's QML warning; keep all others."""
    expected = re.compile(r"(?:filechooser-units|probe)\.qml(?:\[\d+:-?\d+\]|:\d+(?::\d+)?): Error: FileCallQueue intentional callback failure$")
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in log.splitlines() if ERRORS.search(line)]
    warnings = [line for line in lines if expected.search(line)]
    return [line for line in lines if not expected.search(line)], warnings


def fixture_cases(process):
    """The rows of the fixture self-test, or one failed case if it crashed; both can end with 1."""
    try:
        rows = json.loads(process.stdout) if process.returncode in (0, 1) else None
    except ValueError:
        rows = None
    return rows if isinstance(rows, list) else [{"case": "fixtures.filesystem", "pass": False, "error": process.stderr[-2000:]}]


def target_file_case(fixtures, overwrite, extensions):
    """Report missing late-step files too, so an early stop still gets a report."""
    name = "request.no-target-file-writes"
    try:
        untouched = all(not (fixtures / name).exists() for name in ("draft.txt", "new # résumé.txt", "brand-new.txt", "stale.txt", "folder/child.txt"))
        untouched = untouched and (fixtures / "item2.txt").read_bytes() == b"x" * 30 and (fixtures / "item10.png").read_bytes() == b"x" * 10
        untouched = untouched and (overwrite / "protected.txt").read_text() == "ORIGINAL protected\n" and (overwrite / "other.txt").read_text() == "ORIGINAL other\n"
        untouched = untouched and (overwrite / "third.txt").read_text() == "ORIGINAL third\n"
        untouched = untouched and (overwrite / "late-fourth.txt").read_text() == "APPEARED fourth\n"
        untouched = untouched and not (overwrite / "new target.txt").exists() and not (overwrite / "A.txt").exists()
        untouched = untouched and (extensions / "protected.png").read_text() == "protected extension target\n"
        untouched = untouched and (extensions / "raw").read_text() == "raw existing target\n"
        untouched = untouched and sorted(p.name for p in extensions.iterdir()) == ["directory", "protected.png", "raw"]
    except OSError as error:
        return {"case": name, "pass": False, "error": str(error)}
    return {"case": name, "pass": untouched}


def enter_with_operation_mounts():
    # Both runs may take 600 seconds each, plus the checks before them.
    seconds = 1500
    # Mount outside the private user namespace, then inherit those real drives.
    # The outer controller owns their lifetime even when a shell check fails.
    if "FILECHOOSER_ISOLATION" in os.environ:
        enter(runtime_seconds=seconds)
        return
    output = Path(sys.argv[sys.argv.index("--output") + 1])
    current_profile().verify(private=False)
    current_profile().prepare_roots()
    root = current_profile().runtime / (output.name + "-operation-files")
    prepare_operations(root)
    with operation_mounts(root.with_name(root.name + "-gates"), root):
        enter(runtime_seconds=seconds)


def main():
    enter_with_operation_mounts()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--mascot-scheme", type=Path)
    profile_argument(parser)
    args = parser.parse_args()
    guest()
    source, output = args.source.resolve(), args.output.resolve()
    runtime = current_profile().runtime / output.name
    if not exact_source(source) or not output.is_relative_to(current_profile().evidence):
        parser.error("source/output must be inside the assigned guest workspace")
    if output.exists() or runtime.exists():
        parser.error("new output/runtime label required")
    output.mkdir(parents=True)
    runtime.mkdir(parents=True)
    shell = runtime / "shell"
    shutil.copytree(source, shell, symlinks=True)
    probe = shell / "filechooser-units.qml"
    probe_text = (source / "Scripts/dev/fixtures/filechooser-units.qml").read_text().replace('"../../../Helpers/', '"Helpers/').replace('"../../../Services/', '"Services/')
    probe_text = probe_text.replace('"filechooser-preview-samples.js"', '"Scripts/dev/fixtures/filechooser-preview-samples.js"')
    probe_text = probe_text.replace('"../../../Modules/', '"Modules/')
    for name in ("filechooser-icon-cases.js", "filechooser-listing.js", "filechooser-locations.js", "filechooser-extensions.js", "filechooser-navigation.js", "filechooser-paths.js", "filechooser-path-layout.js", "filechooser-bar-layout.js", "filechooser-questions.js", "filechooser-preview-layout.js", "filechooser-empty-menu.js", "filechooser-overlay.js", "filechooser-operations.js", "filechooser-operation-files.js", "filechooser-views.js", "filechooser-places.js"):
        probe_text = probe_text.replace('"' + name + '"', '"Scripts/dev/fixtures/' + name + '"')
    probe.write_text(shell_settings((source / "shell.qml").read_text(), probe_text))
    fixtures = runtime / "fixtures"
    fixtures.mkdir()
    (fixtures / "folder").mkdir()
    (fixtures / "empty").mkdir()
    for name, size, stamp in [("item2.txt", 30, 1000000000), ("item10.png", 10, 1200000000), ("Alpha.txt", 20, 1100000000), (".hidden.txt", 1, 900000000)]:
        path = fixtures / name
        path.write_bytes(b"x" * size)
        os.utime(path, (stamp, stamp))
    aux = runtime / "aux"
    aux.mkdir()
    for name in ["documents", "bookmark", "removed", "vanish", "denied", "unreadable", "no-search", "creation", "write-denied"] + [f"memory{i}" for i in range(12)]:
        (aux / name).mkdir()
    for name in ('item.png', 'other.png'):
        (aux / 'documents' / name).touch()
    (aux / "creation/Taken").mkdir()
    (aux / "creation/Existing.txt").write_text("existing fixture\n")
    operations = aux / "operations"
    (operations / "directory").mkdir(parents=True)
    (operations / "directory/child.txt").write_text("recursive delete fixture\n")
    (operations / "first.txt").write_text("rename then trash bytes\n")
    (operations / "taken.txt").write_text("never overwritten\n")
    overwrite = aux / "overwrite"
    overwrite.mkdir(); (overwrite / "child").mkdir(); (overwrite / "directory").mkdir()
    extensions = aux / "extensions"
    extensions.mkdir(); (extensions / "directory").mkdir()
    (extensions / "protected.png").write_text("protected extension target\n")
    (extensions / "raw").write_text("raw existing target\n")
    (overwrite / "protected.txt").write_text("ORIGINAL protected\n")
    (overwrite / "other.txt").write_text("ORIGINAL other\n")
    (overwrite / "third.txt").write_text("ORIGINAL third\n")
    (overwrite / "a.txt").write_text("case-sensitive\n")
    (overwrite / "unwritable.txt").write_text("read only\n")
    (overwrite / "unwritable.txt").chmod(0o444)
    os.mkfifo(overwrite / "fifo")
    (overwrite / "regular-link").symlink_to(overwrite / "protected.txt")
    (overwrite / "directory-link").symlink_to(overwrite / "directory", target_is_directory=True)
    (overwrite / "dangling").symlink_to(overwrite / "missing")
    (aux / "write-denied").chmod(0o555)
    for i in range(7):
        (aux / f"recent{i}").mkdir()
    readonly = current_profile().workspace / "fixtures/read-only"
    assert readonly.is_dir() and os.statvfs(readonly).f_flag & os.ST_RDONLY, "provision the owned guest's read-only fixture first"
    (aux / "readonly").symlink_to(readonly, target_is_directory=True)
    for name in ["With space", "hash#name", "percent%20literal", "question?mark", "résumé", "a b/c d"]:
        folder = aux / "escaped" / name
        folder.mkdir(parents=True)
        (folder / "fixture.txt").write_text(name, encoding="utf-8")
    for i in range(6): (aux / ("model%watch" + str(i))).mkdir()
    listing = aux / "listing"
    (listing / "a").mkdir(parents=True)
    (listing / "b").mkdir()
    (listing / "a/child").mkdir()
    (listing / "a/needle.txt").write_text("needle")
    for name in ("target.txt", "hash#question?percent%.txt", "literal\ufffd.txt", "invalid\ufffd.txt", ".hidden.txt"):
        (listing / name).write_text(name)
    raw_name = os.fsencode(listing) + b"/invalid\xff.txt"
    with open(raw_name, "wb") as output_file:
        output_file.write(b"raw name, distinct identity")
    (listing / "alias").symlink_to(listing / "a/child", target_is_directory=True)
    (listing / "same-a").symlink_to(listing / "a", target_is_directory=True)
    (listing / "broken").symlink_to(listing / "missing")
    (listing / "file-link").symlink_to(listing / "target.txt")
    os.mkfifo(listing / "pipe")
    (listing / "pipe-link").symlink_to(listing / "pipe")
    listing_socket(listing)
    (listing / "b/target.txt").write_text("intended selection")
    mime_filter = aux / "mime-filter"
    mime_filter.mkdir()
    (mime_filter / "document.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    (mime_filter / "picture.png").write_bytes(bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"))
    for number in range(20000):
        (listing / "b" / f"bulk{number:05d}.txt").touch()
    links = aux / "path-links"
    (links / "target/sub").mkdir(parents=True)
    (links / "link").symlink_to(links / "target/sub", target_is_directory=True)
    (links / "Report.txt").write_text("wrong lexical target\n")
    (links / "target/Report.txt").write_text("physical parent target\n")
    uri_names = aux / "completion-uris"
    uri_names.mkdir()
    for name in ("report%20draft.txt", "report draft.txt", "report#draft.txt", "report?draft.txt", "report-résumé.txt"):
        (uri_names / name).write_text(name)
    (aux / "vanish/selected.txt").write_text("selected")
    (aux / "unreadable/selected.txt").write_text("unreadable")
    (aux / "unreadable/selected.txt").chmod(0)
    (aux / "denied").chmod(0)
    (aux / "no-search").chmod(0o400)
    previews = aux / "previews"
    previews.mkdir()
    with wave.open(str(previews / "unit.wav"), "wb") as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(8000)
        audio.writeframes(b"\0\0" * 8000 * 8)
    for name, content in {
        "small.txt": "Hello, 世界\n".encode(),
        "large.txt": b"a" * 262_145,
        "limit.txt": b"b" * 262_144,
        "cut.txt": b"c" * 262_143 + "界".encode(),
        "invalid.txt": b"hello\xffworld",
        "nul.txt": b"hello\x00world",
        "invalid-cut.txt": b"x\xff" + b"x" * 262_144,
        "unreadable.txt": b"private",
    }.items():
        (previews / name).write_bytes(content)
    (previews / "unreadable.txt").chmod(0)
    (previews / "failed.png").write_bytes(b"not an image")
    subprocess.run(["timeout", "15", "ffmpeg", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=blue:s=128x96:r=1", "-t", "1",
                    "-c:v", "mpeg4", str(previews / "marks.mp4")],
                   check=True, timeout=20)
    # A valid literal image is the control for the raw-name library fallback.
    import struct
    import zlib
    def chunk(kind, data):
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\x00\x00\x80\xff\xff")) + chunk(b"IEND", b"")
    location_cases = prepare_locations(aux / "locations", png)
    os.mkfifo(previews / "stale.txt")
    profile = runtime / "profile"
    for directory in ("config", "cache", "state", "tmp", "data"):
        (profile / directory).mkdir(parents=True)
    (profile / "config/user-dirs.dirs").write_text(f'XDG_DOCUMENTS_DIR="{aux}/documents"\n')
    (profile / "config/gtk-3.0").mkdir()
    (profile / "config/gtk-3.0/bookmarks").write_text(f'{(aux / "bookmark").as_uri()}/ Test bookmark\n')
    (profile / "data/recently-used.xbel").write_text(f'<xbel><bookmark href="{(fixtures / "Alpha.txt").as_uri()}" modified="2026-10-18T00:00:00Z"/></xbel>')
    desktop_fixture(profile / "data")
    schemes = []
    for name in ("MacOS", "Catppuccin", "Gruvbox", "Ayu"):
        for mode, colors in json.loads((source / f"Assets/ColorScheme/{name}/{name}.json").read_text()).items():
            if mode in ("dark", "light"):
                schemes.append({"name": name + "-" + mode, "colors": colors})
    mascot = args.mascot_scheme or source / "Scripts/dev/fixtures/filechooser-mascot-scheme.json"
    for mode, colors in json.loads(mascot.read_text())["schemes"].items():
        schemes.append({"name": "mascot-" + mode, "colors": colors})
    env = dict(profile_env(profile), FILECHOOSER_ICON_SCHEMES=json.dumps(schemes),
               FILECHOOSER_LOCATION_CASES=json.dumps(location_cases),
               QT_FORCE_STDERR_LOGGING="1", FILECHOOSER_UNIT_ROOT=str(fixtures), FILECHOOSER_UNIT_AUX=str(aux),
               FILECHOOSER_OPERATION_FIXTURE=str(shell / "Scripts/dev/filechooser_operation_files.py"),
               FILECHOOSER_OPERATION_ROOT=str(runtime.with_name(runtime.name + "-operation-files")),
               ATMOSPHERA_DEBUG="0")
    bookmark_tests = subprocess.run([sys.executable, "-B", str(source / "Scripts/dev/filechooser-bookmarks-test.py"), str(runtime / "bookmark-files")],
                                    env=env, capture_output=True, text=True, timeout=90)
    (output / "bookmarks-filesystem.log").write_text(bookmark_tests.stdout + bookmark_tests.stderr)
    fixture_tests = subprocess.run([sys.executable, "-B", str(source / "Scripts/dev/filechooser-fixture-test.py"), str(runtime / "fixture-files")],
                                   env=env, capture_output=True, text=True, timeout=30)
    (output / "fixture-filesystem.log").write_text(fixture_tests.stdout + fixture_tests.stderr)
    snapshot_tests = subprocess.run([sys.executable, "-B", str(source / "Scripts/dev/filechooser-snapshot-test.py")],
                                   env=env, capture_output=True, text=True, timeout=30)
    (output / "snapshot.log").write_text(snapshot_tests.stdout + snapshot_tests.stderr)
    save_check = subprocess.run([sys.executable, "-B", str(source / "Scripts/dev/filechooser-save-check-test.py"), str(source)],
                                env=env, capture_output=True, text=True, timeout=30)
    (output / "save-check.log").write_text(save_check.stdout + save_check.stderr)
    runs = []
    for mode in ("main", "reload"):
        try:
            # Includes the 60 real window/navigation unload cycles. This is the
            # whole-suite watchdog, not a per-behavior speed assertion.
            process = subprocess.run(["timeout", "--kill-after=5s", "600", "qs", "-p", str(probe)],
                                     cwd=shell, env=dict(env, FILECHOOSER_UNIT_RELOAD="1" if mode == "reload" else "0"),
                                     capture_output=True, text=True, timeout=610)
        except subprocess.TimeoutExpired as error:
            def decoded(value):
                return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
            (output / f"{mode}.log").write_text(decoded(error.stdout) + decoded(error.stderr))
            raise
        text = process.stdout + process.stderr
        (output / f"{mode}.log").write_text(text)
        runs.append(dict(mode=mode, exit=process.returncode, log=text))
        if process.returncode != 0:
            break
    log = "".join(run["log"] for run in runs)
    (output / "run.log").write_text(log)
    rows = [json.loads(line.split(PREFIX, 1)[1]) for line in log.splitlines() if PREFIX in line]
    errors, queue_warnings = queue_callback_errors(log)
    errors, known_on_main = known_main_errors(errors)
    cases = [row for row in rows if "case" in row]
    cases.append(dict(case="queue.callback-error-logged", **{"pass": len(queue_warnings) == 1},
                      actual=queue_warnings))
    cases += json.loads(bookmark_tests.stdout) if bookmark_tests.returncode == 0 else [dict(case="bookmarks.filesystem", **{"pass": False})]
    cases += fixture_cases(fixture_tests)
    cases += json.loads(snapshot_tests.stdout) if snapshot_tests.returncode == 0 else [{"case": "snapshot.runner", "pass": False}]
    cases += decoder_cases(source, location_cases)
    if any(row.get("case") == "locations.complete" for row in cases):
        cases += disk_cases(location_cases, profile / "data")
    cases += json.loads(save_check.stdout) if save_check.returncode == 0 else [dict(case="overwrite.worker", **{"pass": False})]
    complete = sum(row.get("complete") is True for row in rows) == 2
    failures = [row for row in cases if not row["pass"]]
    required = {"browser.navigate", "browser.failure-keeps-folder", "browser.failure-keeps-listing", "browser.natural-name",
                "browser.missing-copy", "browser.permission-copy", "browser.search-permission-copy", "browser.not-folder-copy",
                "browser.descending-folders-first", "browser.size", "browser.type", "browser.modified", "browser.mime-filter",
                "browser.glob-filter-keeps-folders", "browser.show-hidden", "browser.removed-parent-fallback",
                "selection.range", "selection.type-ahead", "selection.filter-revalidation", "selection.sort-remaps-cursor",
                "selection.all-files", "selection.all-folders", "request.no-disk-before-accept", "request.cancel-once",
                "request.success-once", "request.replace-confirmed", "request.saveFiles-order", "request.choices",
                 "request.current-filter", "request.cancel-inflight", "request.remembered-folder-drives-listing", "request.missing-app-folder-fallback",
                 "request.app-entry", "request.app-empty", "request.app-unknown", "request.choices-order", "request.choices-defaults",
                "memory.per-app-a", "memory.shared-fallback", "memory.top-ten", "memory.newest-first-dedupe",
                 "memory.missing-hidden", "memory.reload-app", "memory.reload-preferences",
                 "preview.small", "preview.large", "preview.exact-limit", "preview.multibyte-cut",
                 "preview.invalid-utf8", "preview.missing", "preview.kind-switch", "preview.stale-reply", "preview.pdf-detection",
                 "types.bytes-small", "types.size-scaled", "types.size-german", "types.date-us", "types.date-british", "types.date-german", "types.date-system"}
    for name in ["With space", "résumé", "a b/c d", "hash#name", "percent%20literal", "question?mark"]:
        required.update(f"paths.{name}.{case}" for case in ("ready", "listing", "breadcrumbs", "request-ready", "request-result"))
    required.update(f"paths.helper.{name}" for name in ("With space", "hash#name", "percent%20literal", "question?mark", "résumé", "a b/c d", "strict-portal-spaces", "invalid-urls"))
    required.update("filter." + name for name in ("substring-case", "type-intersection", "folders", "hidden-respected", "hidden-opt-in", "combined-substrings", "navigation-clears", "save-prefill", "save-name-revalidation", "save-toggle"))
    required.update("create." + name for name in ("success-model", "exists-directory", "exists-file", "permission", "readonly", "folder-selection", "save-stays-in-folder"))
    required.update("create.invalid-" + str(i) for i in range(5))
    required.add("create.error-completes-at-ready")
    required.update("preview-samples." + name for name in ("initial", "while-growing", "first-after-growth", "until-ready", "finished", "pixel-frame", "pixel-frame-empty"))
    required.update({'places.elided-title-has-tooltip', 'places.full-title-no-tooltip', 'View.checkbox-focus-box-only', 'overlay.drag-retires-all-tooltip-origins', 'questions.checkbox-focus-box-only', 'overlay.release-restores-tooltip-capability', 'bar.checkbox-focus-box-only'})
    required.add("breadcrumbs.settings-ready")
    required.update("sidebar.box-" + str(card).lower() for card in (False, True))
    required.add("sidebar.entry-icon-descriptor")
    required.add("places.mounting-entry-keeps-name-geometry")
    required.update(f"places.entry-{str(selected).lower()}-{str(hovered).lower()}"
                    for selected in (False, True) for hovered in (False, True))
    required.update(f"places.{kind}-{scale}-{str(card).lower()}"
                    for kind in ("box", "mark-first", "mark-last", "mark-scrolled-last")
                    for scale in (1, 0.8) for card in (False, True))
    required.update("sidebar.entry-" + "-".join((str(selected).lower(), str(hovered).lower()))
                    for selected in (False, True) for hovered in (False, True))
    required.add("look.path-separators-muted")
    required.update("translucency." + name for name in (
        "blur-off", "widgets-off", "panel-dark", "panel-light", "widgets-dark", "widgets-light",
        "blur-initial", "blur-moved", "blur-resized", "resize-changed-panel", "performance",
        "popup-rail-no-second-layer", "popups-opaque", "preview-opaque",
        "question-cards-opaque", "question-veils-unchanged"))
    required.update({"small-bar.options-shrink-before-footer-overflow",
                     "look.sidebar-popup-clears-row-and-footer", "look.sidebar-popup-surface",
                     "popup.full-row-is-vertical-anchor"})
    required.update("scroll-focus." + name for name in (
        "initial", "viewport-resized", "content-resized", "target-resized",
        "unload-after-resize"))
    required.update("artwork.marks-" + name for name in
                    ("plain", "video", "failed", "reused-plain", "reused-video", "reused-failed"))
    required.update("artwork.warning-" + name + "-" + state for name in
                    ("accessible-name", "accessible-description", "reason") for state in ("failed", "reused-failed"))
    required.update(("artwork.warning-on-icon-corner", "bar.name-takes-free-width",
                     "bar.busy-keeps-action-geometry", "bar.busy-hides-and-disables-accept"))
    required.update(("place-layout.current-byte-location", "place-layout.recent-location-identity"))
    required.update(("places.unselected-keeps-text-family", "places.selected-keeps-text-family",
                     "look.panel-rounded-sidebar-and-outline", "look.place-headings-share-style",
                     "favorites.heading-stable-without-add", "favorites.heading-stable-during-drag"))
    required.update("breadcrumbs." + name for name in ("measured-widths", "measured-fonts", "current-font",
                    "overflow-fonts", "minimum-independent-of-fit", "navigation-fonts", "slots-grow",
                    "slots-preserve-focus-owners", "single-current-font"))
    required.update("path-layout." + name for name in ("empty", "all-fit", "exact-fit", "trailing-two",
                    "trailing-one", "oversized-leaf", "single-leaf", "no-mutation", "minimum-empty",
                    "minimum-single", "minimum-prefix", "minimum-short-leaf"))
    required.update(f"completion.unload-navigation-{i}" for i in range(60))
    required.update("completion." + name for name in ("inactive-query", "inactive-inputs-unwatched", "active-query", "inactive-query-clears"))
    required.add("browser.presentation-starts")
    required.add("listing.readiness")
    required.add("locations.complete")
    required.add("completion.empty-input-folder-paths")
    for location in location_cases:
        required.update("locations." + location["label"] + "-" + name for name in (
            "representation", "path-helpers", "decode-eligibility", "selection", "copy", "text-preview",
            "text-source", "text-frame", "open", "save-name", "save-replace", "save", "folder",
            "breadcrumbs", "favorite-offer", "favorite", "favorite-error", "memory", "relative-resolver",
            "text-leaf-in-folder", "replace-in-folder", "save-folder", "open-folder", "completion-folder",
            "completion-uri-folder", "completion-twin", "completion-uri-stem", "completion-open",
            "rename", "trash", "delete-confirmation", "delete", "create-folder"))
        required.add("locations." + location["label"] + ("-typed-save-refuses-loss" if location["raw"] else "-typed-save-confirmation"))
        required.update("locations." + location["label"] + "-" + name for name in (
            [kind + "-" + form for kind in ("image", "video", "audio", "pdf") for form in ("info", "icon")]
            if location["raw"] else ["literal-image"]))
        required.add("locations.disk-" + location["label"])
    required.update("queue." + name for name in ("independent-callbacks", "callback-error-logged", "asynchronous", "order-once-newest",
                    "reentrant-next-event", "dropped-on-unload", "unload-during-drain"))
    required.update(f"queue.browser-unload-{i}" for i in range(4))
    required.add("queue.navigation-unload")
    required.update(f"queue.entrance-after-unload-{i}" for i in range(60))
    required.update(f"queue.entrance-dropped-{i}" for i in range(60))
    required.add("queue.empty-callback-ignored")
    required.update("bar-window." + name for name in ("waits-for-width", "waits-for-height", "configured"))
    required.update("queue.view-unload-" + kind for kind in (
        "completion", "window-replace", "focus", "zoom", "mode", "history", "create", "rename-cancel", "rename-editor",
        "cursor", "current-item", "places-refreshed", "places-menu", "menu-forward", "menu-back"))
    required.update(("queue.view-rename-started", "queue.view-editor-started",
                     "queue.viewport-restored", "queue.folder-editor-selected"))
    required.update(f"operations.destroy-settled-{i}" for i in range(8))
    required.update("overlay." + name for name in ("centered", "inside", "top-left", "bottom-right",
                    "output-shrinks", "dialog-grows", "not-yet-fitted"))
    required.update("popup." + name for name in ("control-below", "control-above-falls-below",
                    "control-below-falls-above", "control-above", "control-shrinks-above",
                    "control-shrinks-below", "control-tie-prefers-above", "control-tie-prefers-below"))
    required.update("narrow." + name for name in ("below-measured-minimum", "at-measured-minimum",
                    "above-measured-minimum", "scale-is-measured", "stable-at-boundary", "row-minimum",
                    "empty-row", "filter-wide", "filter-icon", "filter-open", "filter-text-stays",
                    "location-keeps-editor"))
    required.update("overlay." + case for case in ("saved-size-fits-output", "minimum-gives-way-to-output",
                    "small-preference-keeps-minimum", "saved-size-not-overwritten"))
    required.update("narrow." + case for case in ("header-contract-independent-of-layout", "header-measured-minimum",
                    "sidebar-button-names-target", "filter-field-replaces-path", "filter-resize-keeps-text",
                    "filter-Escape-returns-icon", "filter-empty-blur-collapses"))
    required.update(("narrow.footer-two-aligned-rows", "narrow.footer-retains-field-focus-text-selection"))
    required.update("small-bar." + case for case in (
        "type-extension-yield-before-accept", "footer-contained", "options-height-bounded",
        "accept-keeps-full-name", "focus-scrolls-last-option", "last-option-key-works",
        "options-pointer-scroll", "View-key-scroll-contained", "View-last-toggle-works", "View-pointer-scroll"))
    required.update(("popup.menu-key-scroll-contained", "popup.menu-pointer-scroll"))
    required.update("popup." + name for name in ("inside", "top-left", "bottom-right", "oversized",
                    "before-layout", "inputs-unchanged", "mapped-parent-origin", "open-anchor-move", "open-bounds-resize"))
    required.update("bar." + name for name in (
        "focus-save-stem", "control-centerline", "control-no-overlap", "funnel-slot-padding",
        "name-state", "options-wrap-contained", "options-values-fit", "checkbox-found",
        "checkbox-elides-one-control", "checkbox-label-click", "checkbox-key-toggle",
        "completion-upwards-contained", "dismiss-completion", "summary-selected-bytes",
        "summary-slot-padding", "open-no-funnel", "focus-open-keeps-selection",
        "folder-listing-only", "folder-current-display", "folder-label", "folder-type-hidden",
        "folder-selected-display", "folder-no-early-reply", "saveFiles-readonly-folder", "saveFiles-no-completion"))
    required.update("bar-omitted." + name for name in ("folder", "filtering", "files", "none"))
    required.update("bar-summary." + name for name in (
        "empty", "two-files", "zero-is-known", "missing-snapshot", "folder", "mixed-no-zero-folder"))
    required.update("bar-grid." + name for name in (
        "fills-row", "wide-artwork", "one-cell-contract", "no-empty-lane", "unlaid-out"))
    required.update("bar-option." + name for name in ("fits", "long", "before-layout"))
    required.update("bar-folder." + name for name in ("current", "root", "selected", "multiple", "leading-quote-roundtrip"))
    required.update("folder-browser." + case for case in ("start", "directory-activation", "location", "file-activation",
                    "view-mode", "reject-file-location", "navigation-clears-error", "presentation-starts", "instance-api"))
    required.update("folder-browser." + case for case in ("view-closed-geometry", "view-controls", "view-initial-focus",
                    "view-toggle-focus-return", "view-hidden-geometry", "view-dismiss", "view-Escape",
                    "Home-keeps-own-filter", "Home-and-View-present"))
    required.update("folder-browser." + case for case in ("Alt-Left", "Alt-Right", "Alt-Up", "F5"))
    required.update("folder-browser." + case for case in ("location-key-delivered", "escape-dismisses-completion",
                    "escape-restores-listing", "escape-reaches-host", "return-submits-location"))
    required.add("tooltip.owner-lifetime")
    required.update("snapshot." + name for name in (
        "active-range", "no-mutation", "same-records", "decoded-entries",
        "decoded-tiles", "decoded-unrelated", "empty-window", "no-window-field"))
    required.update("places.recent-folders-" + name for name in ("merge-order", "dedup", "missing", "limit", "directories"))
    required.update("selection." + name for name in ("ctrl-toggle-removes", "ctrl-toggle-adds", "anchor-stable-range", "range-shrinks-from-anchor", "folder-range-kinds", "single-range-keeps-one"))
    required.add("browser.path-index-no-prototype-keys")
    required.add("selection.revalidation-noop")
    required.update("overwrite." + name for name in ("appears-before-return", "decline-keeps-request", "decline-keeps-name", "name-invalidates", "final-target", "case-sensitive", "regular-link", "request-scope", "batch-no-partial", "batch-decline-clears-all", "batch-all-approved", "filter-clears-approval", "folder-clears-approval"))
    required.update("overwrite.refuse-" + name for name in ("directory", "unwritable.txt", "fifo", "dangling", "directory-link"))
    required.update("overwrite." + name for name in ("three-no-early-return", "three-manual-result", "apply-all-count",
                    "apply-all-result", "apply-all-new-path-asked", "apply-all-Back-forgets", "apply-all-late-result", "facts-without-listing"))
    required.update("questions." + name for name in (
        "delete-one-title", "delete-many-title", "replace-location", "replace-root",
        "title-two-lines-elided",
        "approve-one", "remaining-order", "approve-known-all", "late-path-asks", "path-not-leaf", "literal-paths",
        "approval-dedup", "inputs-unchanged", "empty-approval", "first-three-and-count", "no-extra-count",
        "empty-summary", "details", "folder-no-size", "unknown-no-invented-facts", "item-exact-path", "item-absent",
        "safe-default", "a11y-keeps-path", "card-over-light-veil", "file-facts-visible", "buttons-share-row", "Tab-contained", "Enter-safe-and-exact-return",
        "Escape-safe-and-button-return", "batch-off-default", "batch-toggle-reachable", "batch-toggle-on",
        "reopen-forgets-toggle", "new-target-forgets-toggle", "confirm-callback"))
    required.update("overwrite.worker-" + name for name in ("vanished-not-replacement", "dangling-refused", "stable-error-key"))
    required.update("preview-layout." + name for name in (
        "close-intents", "keep-live-row", "close-missing", "returns-focus", "ends", "single", "type", "folder-type",
        "no-extension", "absent", "details", "no-type-details", "unknown-facts", "folder-details", "retain-active-view"))
    required.update("preview-frame." + name for name in (
        "idle-before-open", "details-and-ends", "Tab-leaves-preview", "outside-arrows-not-navigation",
        "filter-keeps-outside-focus", "close-releases-text", "last-end", "live-row-retained",
        "explicit-close-returns", "navigation-closes", "details-follow-name", "long-name-yields-to-details"))
    required.update("empty." + name for name in ("states", "filters", "recovery-label", "folder-availability", "reason-starts-sentence", "announced-error"))
    required.update({"look.empty-icon-mock-size", "preview-frame.short-name-not-elided", "preview-frame.player-gets-only-real-outputs",
                     "preview-frame.other-short-name-not-elided", "preview-frame.spaced-name-not-elided",
                     "preview-frame.first-height-exact-centerline", "preview-frame.opposite-parity-exact-centerline",
                     "questions.replace-uri", "questions.replace-empty",
                     "overwrite.worker-exact-location-facts", "overwrite.worker-text-location-facts"})
    required.update("listing." + name for name in ("refused-navigation-not-unavailable", "first-error-nearest-recovery", "nearest-recovery-opens-existing"))
    required.update("menu." + name for name in ("file-order", "multiple", "busy", "no-target", "background", "no-folder", "sort-and-layout-checks"))
    required.update("extensions." + name for name in ("default-on", "append-and-display", "dotfile", "compound", "suppression",
        "existing-raw-confirm", "existing-raw", "no-guess", "allowed-alternative", "type-change-compound", "type-change-result", "type-change-selected",
        "final-target-confirm", "directory-not-retargeted", "opt-out", "opt-out-remembered", "bracket-glob", "no-wildcard-invention", "mime-suffix"))
    required.update("navigation." + name for name in ("cursor-only-keeps-selection", "cursor-only-keeps-anchor", "keyboard-toggle-adds",
        "keyboard-toggle-removes", "single-Ctrl-deselects", "single-Ctrl-keeps-one", "band-symmetric", "band-idempotent", "band-retract-restores", "band-additive",
        "modified-background-keeps", "background-clears", "single-band-ignored"))
    required.update("path-entry." + name for name in ("relative-open", "location-navigates", "history-invalidates-typed-intent", "history-does-not-accept", "literal-local-name", "quoted-multiple", "local-uri", "navigation-keeps-save-name", "typed-folder-keeps-save-leaf", "save-path-extension", "type-change-only-leaf", "missing-save-parent-keeps-input", "missing-keeps-dialog", "folder-watches-bounded"))
    required.update("completion." + name for name in ("case-prefix", "directories", "explicit-hidden", "type-filter", "literal-folder", "quoted-last-name", "inactive-invalidates"))
    required.update("completion." + name for name in ("file-uri-roundtrip", "file-uri-encoded-stem"))
    required.update(("completion.decoded-query", "completion.invalid-query", "path-entry.encoded-slash-uri"))
    required.update("completion.encoded-slash-" + suffix for suffix in ("%2Frep", "%2f", "/"))
    required.update("path-entry." + name for name in ("band-name-intent", "all-name-intent", "restore-name-intent", "same-selection-keeps-acceptance", "location-navigation-ready", "location-keeps-edited-save-name",
        "symlink-parent-open", "symlink-parent-new-save", "missing-parent-not-invented", "file-dot-not-a-file", "symlink-parent-browser"))
    required.update("extensions.unknown-" + kind + suffix for kind in ("numeric", "text") for suffix in ("-suffix-preserved", "-suffix-append"))
    required.update("operations." + name for name in ("single-owner", "rename-model-selection-name", "rename-no-overwrite", "rename-invalid", "trash-reconciles", "delete-awaits-confirmation", "delete-decline-retains", "delete-reconciles", "create-shares-owner", "navigation-retires-intents"))
    required.add("operations.rename-filtered-out-finishes")
    required.add("operations.rename-event-order")
    required.add("operations.rename-noop")
    required.add("operations.delete-question-items")
    required.add("operations.fs-refused-batch-message")
    required.update(("operations.fs-replaced-folder-told", "operations.told-without-rows", "path-entry.leaf-of-plain-name"))
    required.update("operations." + name for name in (
        "message-refused-batch", "message-own-reasons", "message-batch-fallback",
        "message-partial-no-batch-promise", "delete-checked-facts", "delete-checked-identity"))
    required.update("operations.missing-row-" + kind for kind in ("rename", "inspect", "trash"))
    required.update("operations.fs-" + name for name in OPERATION_FILE_CASES)
    required.update(("operations.fs-partial-result-retained", "operations.fs-partial-result-items",
                     "operations.fs-partial-result-after-preflight"))
    required.update("operations.fs-replaced-folder-" + name for name in (
        "held", "still-running", "released", "error", "ui", "state", "listing-published", "snapshot", "outcome", "no-rename",
        "preview-before", "preview-gone"))
    required.update("listing.outcome-" + name for name in ("pending", "settled", "retained"))
    required.update(("fixtures.reply-whole", "fixtures.socket-long-label", "fixtures.socket-restores-cwd", "fixtures.shell-settings"))
    required.update("fixtures.runner-files-" + name for name in (
        "early-stop", "report", "unchanged", "changed", "missing", "crash"))
    required.update("operations." + name for name in (
        "state-valid-name", "message-aliases", "message-trash-untouched", "message-trash-certain",
        "message-mounted-untouched", "message-mounted-uncertain", "message-mounted-no-item-promise",
        "message-mounted-look-partial", "message-mounted-look-unknown",
        "message-fallback-look-partial", "message-fallback-look-unknown",
        "message-done", "message-fallback", "message-create", "message-create-exists",
        "message-look-partial", "message-look-unknown", "message-mixed",
        "confirmation-entries", "confirmation-refuses", "inspection-missing",
        "current-row-entries", "no-path-entries", "rename-cursor"))
    required.update("operations.message-" + code for code in ("exists", "invalid", "permission", "missing", "changed", "mounted", "unavailable"))
    required.update("views." + name for name in ("owner", "defaults", "per-mode-zoom", "zoom-upper-bound", "zoom-lower-bound", "partial-wheel", "accumulated-wheel", "pixel-wheel", "column-adjacent-resize", "column-minima", "no-write-before-success", "persist-success", "next-request", "cancel-no-write", "sanitize"))
    required.update(("views.reload-process-consumer", "views.reload-process-columns"))
    required.add("views.no-arbitrary-dialog-cap")
    required.update("places." + name for name in ("editable-owner", "favorite-add", "favorite-reorder", "favorite-remove", "history-selection", "history-cursor", "drop-owner", "drop-locates-file", "drop-does-not-accept", "drop-rejects-network", "drop-rejects-many", "drop-invalid-keeps-path"))
    required.update(("places.drop-pretty-QUrl", "places.drop-pretty-consumer"))
    required.add("places.favorite-edit-completes-at-consumer")
    required.update("favorites." + name for name in ("empty-add-heading", "add-callback", "empty-no-add-hidden",
                    "populated-heading", "current-one-row", "other-group-wins", "drag-retains-original-model",
                    "cancel-no-edit", "release-publishes-refreshed-rows"))
    required.update(("favorites.refresh-keeps-new-focus", "favorites.refresh-restores-lost-row"))
    required.update("questions.sidebar-" + case + "-" + kind
                    for case in ("closed", "return") for kind in ("delete", "replace"))
    required.update("bookmarks." + name for name in ("add", "dedup", "reorder", "preserve-foreign-labels", "remove", "external-edits", "invalid-no-write", "permission-no-write", "symlink-preserved"))
    required.update(("bookmarks.trailing-reorder", "bookmarks.trailing-remove"))
    required.update("bookmarks." + name for name in ("before-up", "before-down", "before-noop",
                    "before-external-edit", "before-target-gone-no-write", "before-source-gone-no-write",
                    "before-invalid-no-write", "before-unterminated-up", "before-unterminated-down", "before-CRLF-preserved"))
    required.update("bookmarks.duplicates-" + name for name in (
        "before-up", "before-down", "before-first-target", "before-end",
        "arrow-up", "arrow-down", "arrow-last", "arrow-first-noop",
        "arrow-last-noop", "before-self-noop", "unterminated-up", "unterminated-end"))
    required.update("place-layout." + name for name in ("current-deepest", "current-exact-one", "current-components",
                    "current-root", "current-trailing", "current-none", "current-unmounted", "recent-filter",
                    "recent-no-mutation", "standard-order", "standard-icons", "drag-up", "drag-down", "drag-middle", "drag-same-slot",
                    "drag-outside", "drag-outside-y", "drag-missing-source", "drag-no-mutation", "drag-threshold"))
    required.update("listing." + name for name in (
        "navigation-path", "empty-first-path", "portal-rules", "folder-reasons", "health-decisions", "history-policy",
        "path-string", "unknown-facts", "special-files", "invalid-utf8-identities", "index-roundtrip",
        "invalid-indices", "pending-facts-visible", "navigation-event-order", "old-rows-before-leaving", "old-listing-before-leaving",
        "new-path-has-new-rows", "navigation-token", "bound-view-during-switch", "history-event-order", "history-restores-selection-cursor",
        "coalesced-change", "settled-barrier", "stale-completion-ignored", "newest-navigation",
        "alias-physical-path", "alias-reread-start", "alias-no-early-finish", "alias-reread-complete",
        "refused-navigation-keeps-rows", "refused-navigation-live-count", "refresh-repairs-request", "refresh-stays-ready",
        "refresh-token-after-refreshed", "priority-order-live-add", "priority-order-live",
        "no-sorter-keeps-fio-order", "refresh-with-unchanged-rows", "filter-keeps-ready",
        "applied-filter-rows", "dot-create-applied-query"))
    required.update(f"listing.priority-{key}-{descending}" for key in ("name", "size", "type", "modified") for descending in ("false", "true"))
    required.update(f"listing.stored-count-{key}-{descending}" for key in ("name", "size", "type", "modified") for descending in ("false", "true"))
    required.update(f"listing.applied-query-{kind}-{attempt}" for kind in ("navigation", "history") for attempt in range(3))
    required.update("listing." + name for name in (
        "image-wildcard-excludes-pdf", "exact-image-pdf-alias", "typed-alias-physical-parent"))
    for alias in ("/a/child/..", "/same-a/child/.."):
        required.update("listing." + name + alias for name in (
            "first-alias-async-", "first-alias-finishes-", "first-alias-token-",
            "first-alias-no-reset-", "bookmark-alias-finished-", "typed-alias-finished-"))
    for kind, events in (("navigation", ("leaving", "path", "status", "listing", "finished")),
                         ("history", ("listing", "restored", "finished"))):
        required.add(f"listing.{kind}-order-present")
        required.add(f"listing.{kind}-order-reversed")
        required.update(f"listing.{kind}-order-missing-{event}" for event in events)
    missing = sorted(required - {case["case"] for case in cases})
    required_media = {"playback." + name for name in ("initial", "inactive-intents", "volume-low", "volume-high", "volume-step", "invalid-volume", "times", "autoplay", "seek-low", "seek-high", "close-stops", "close-destroys-engine")}
    required_labels = {"labels." + name for name in ("extension-attached", "dots", "long-word", "cjk", "extension-only", "two-lines-only")}
    missing += sorted((required_media | required_labels) - {case["case"] for case in cases})
    required_icons = {"icons.network-mount", "icons.xdg-settings", "icons.hidden", "icons.directory-precedence",
                      "icons.preview-independent", "icons.heic-preview"}
    required_icons.update("icons.type." + t for t in ("image", "video", "audio", "text", "markdown", "pdf", "document", "spreadsheet", "presentation", "ebook", "web", "code", "data", "zip", "tar", "gzip", "xz", "bzip", "zstd", "sevenzip", "rar", "archive", "executable", "disk", "font", "unknown"))
    required_icons.update("icons." + kind + "." + scheme["name"] + "." + group for kind in ("tones", "ink") for scheme in schemes for group in ("media", "text", "rest", "archives"))
    missing += sorted(required_icons - {case["case"] for case in cases})
    cases.append(target_file_case(fixtures, overwrite, extensions))
    if not cases[-1]["pass"]:
        failures.append(cases[-1])
    result = dict(exit=process.returncode, runs=[{k: v for k, v in run.items() if k != "log"} for run in runs], cases=cases, failures=failures, missing_cases=missing, error_lines=errors, known_on_main=known_on_main,
                  complete=complete, source=str(source), runtime=str(runtime))
    result["status"] = "green" if process.returncode == 0 and complete and cases and not failures and not errors and not missing else "red"
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({**{key: value for key, value in result.items() if key != "cases"}, "case_count": len(cases)}, indent=2))
    return 0 if result["status"] == "green" else 1


if __name__ == "__main__":
    sys.exit(main())
