#!/usr/bin/env python3
"""Guest-only: what the shipped macOS xremap maps do with a key press in each application.

Needs PyYAML. Keys are looked up as xremap does it: among the maps that match the
application, one with exactly the pressed modifiers wins over one with fewer, and
the first in the file wins among equals. No key is sent and no remapper runs.
"""
import argparse
from pathlib import Path
import re
import sys
import unittest

import yaml

SOURCE = Path(__file__).resolve().parents[2]
MAPS = "Bindings/environments/macos/xremap/atmosphera-xremap.yml"
NIRI_MAPS = "Bindings/environments/macos/xremap/atmosphera-xremap-niri.yml"
TERMINALS = ["com.mitchellh.ghostty", "Alacritty", "kitty", "org.wezfurlong.wezterm", "foot"]
FIREFOX = ["firefox", "org.mozilla.firefox", "zen", "org.zen_browser.zen"]
CHROMIUM = ["chromium", "google-chrome", "brave-browser", "microsoft-edge"]
EDITOR = "org.gnome.TextEditor"


def matches_app(matcher, app):
    """One xremap application matcher: /regex/, exact.dotted.name, or a bare last component."""
    if matcher.startswith("/"):
        return re.search(matcher[1:-1], app) is not None
    return matcher == (app if "." in matcher else app.rpartition(".")[2])


def applies(entry, app):
    rule = entry.get("application")
    if rule is None:
        return True
    return (("only" not in rule or any(matches_app(m, app) for m in rule["only"]))
            and not any(matches_app(m, app) for m in rule.get("not", [])))


def parts(chord):
    """(modifiers, key) of a chord as written in the file; letter case doesn't count."""
    *modifiers, key = chord.lower().split("-")
    return frozenset(modifiers), key


def lookup(keymaps, app, chord):
    """What the pressed chord turns into, or None when it reaches the application unchanged."""
    pressed, key = parts(chord)
    for exact in (True, False):
        for entry in keymaps:
            if not applies(entry, app) or (entry.get("exact_match") and not exact):
                continue
            for source, action in entry["remap"].items():
                modifiers, trigger = parts(source)
                if trigger == key and (modifiers == pressed if exact else modifiers <= pressed):
                    return action
    return None


def exact_app(matcher):
    """The single app ID a matcher stands for, or None when it can match others."""
    if not matcher.startswith("/"):
        return matcher if "." in matcher else None
    found = re.fullmatch(r"/\^([\w-]+)\$/", matcher)
    return found and found[1]


def tabbed_apps(script):
    """The app IDs whose tab close-tab-or-window closes; it closes the window of any other."""
    body = re.search(r"^tabbed_apps=\(\n(.*?)^\)", script, re.S | re.M)[1]
    return {line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith("#")}


def load(path):
    return yaml.safe_load((SOURCE / path).read_text())


class LookupTests(unittest.TestCase):
    """The rules above, on maps where each of them decides."""
    def test_matchers(self):
        for matcher, app, expected in (("/foot/", "footclient", True), ("/^foot$/", "footclient", False),
                                       ("zen", "app.zen_browser.zen", True), ("zen", "zenity", False),
                                       ("a.b", "a.b", True), ("a.b", "x.a.b", False)):
            with self.subTest(matcher=matcher, app=app):
                self.assertIs(matches_app(matcher, app), expected)

    def test_order_and_modifiers(self):
        maps = [{"application": {"only": ["a"]}, "remap": {"Super-X": "first"}},
                {"remap": {"Super-X": "second", "Super-Shift-X": "both"}},
                {"exact_match": True, "remap": {"Ctrl-X": "exact"}}]
        for app, chord, expected in (("a", "Super-x", "first"), ("b", "Super-X", "second"), ("a", "Shift-Super-X", "both"),
                                     ("b", "Super-Alt-X", "second"), ("b", "Ctrl-X", "exact"), ("b", "Ctrl-Shift-X", None)):
            with self.subTest(app=app, chord=chord):
                self.assertEqual(lookup(maps, app, chord), expected)


class ShippedMapTests(unittest.TestCase):
    def setUp(self):
        # On niri xremap gets both files, the second one's maps after the first one's.
        self.keymaps = load(MAPS)["keymap"] + load(NIRI_MAPS)["keymap"]

    def assertMaps(self, apps, expected):
        for app in apps:
            for chord, action in expected.items():
                with self.subTest(app=app, chord=chord):
                    self.assertEqual(lookup(self.keymaps, app, chord), action)

    def test_reload_everywhere_but_in_terminals(self):
        self.assertMaps([*FIREFOX, *CHROMIUM, EDITOR], {"Super-R": "Ctrl-R"})
        self.assertMaps([*TERMINALS, "dev.zed.Zed"], {"Super-R": None})  # Zed has its own keymap.

    def test_browser_tabs_and_windows(self):
        self.assertMaps([*FIREFOX, *CHROMIUM], {
            "Super-T": "Ctrl-T", "Super-Shift-T": "Ctrl-Shift-T", "Super-W": "Ctrl-W",
            "Super-Shift-LeftBrace": "Ctrl-PageUp", "Super-Shift-RightBrace": "Ctrl-PageDown",
            "Super-N": "Ctrl-N", "Super-Shift-N": "Ctrl-Shift-N"})
        self.assertMaps(FIREFOX, {"Super-Shift-P": "Ctrl-Shift-P"})
        self.assertMaps(CHROMIUM, {"Super-Shift-P": None})
        self.assertMaps([*TERMINALS, EDITOR, "dev.zed.Zed"],
                        dict.fromkeys(("Super-T", "Super-Shift-T", "Super-W", "Super-N", "Super-Shift-N", "Super-Shift-P")))

    def test_close_tab_never_closes_a_browser_window(self):
        known = tabbed_apps((SOURCE / "Bindings/close-tab-or-window").read_text())
        closing = [entry for entry in self.keymaps if "Super-W" in entry["remap"]]
        self.assertTrue(closing)
        for entry in closing:
            for matcher in entry["application"]["only"]:
                with self.subTest(matcher=matcher):
                    self.assertIn(exact_app(matcher), known)

    def test_ctrl_arrows_navigate_niri_and_nothing_else_does(self):
        actions = {"Ctrl-Left": "focus-column-left", "Ctrl-Right": "focus-column-right",
                   "Ctrl-Up": "focus-workspace-up", "Ctrl-Down": "focus-workspace-down"}
        self.assertMaps([EDITOR, "firefox", "foot", "dev.zed.Zed"],
                        {chord: {"launch": ["niri", "msg", "action", action]} for chord, action in actions.items()})
        arrows = ("Left", "Right", "Up", "Down")
        self.assertMaps([EDITOR, "foot"], dict.fromkeys(
            [f"{held}-{arrow}" for held in ("Ctrl-Shift", "Ctrl-Alt", "Alt", "Alt-Shift", "Shift") for arrow in arrows]))

    def test_ctrl_arrows_stay_with_the_application_outside_niri(self):
        for arrow in ("Left", "Right", "Up", "Down"):
            with self.subTest(arrow=arrow):
                self.assertIsNone(lookup(load(MAPS)["keymap"], EDITOR, "Ctrl-" + arrow))

    def test_existing_shortcuts_stay(self):
        self.assertMaps(TERMINALS, {"Super-C": "Ctrl-Shift-c", "Super-V": "Ctrl-Shift-v", "Ctrl-C": None, "Super-S": None})
        self.assertMaps([EDITOR, "firefox"], {"Super-C": "Ctrl_L-Insert", "Super-V": "Shift_L-Insert", "Super-S": "Ctrl-S",
                                              "Super-Shift-Z": "Ctrl-Shift-Z", "Ctrl-C": None})
        self.assertMaps([EDITOR, "foot"], {"Super-Left": "Home", "Super-Right": "End", "Super-Up": "Ctrl-Home",
                                           "Super-Down": "Ctrl-End"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--source", type=Path)
    known, rest = parser.parse_known_args()
    SOURCE = (known.source or SOURCE).resolve()
    unittest.main(argv=[sys.argv[0], *rest], verbosity=2)
