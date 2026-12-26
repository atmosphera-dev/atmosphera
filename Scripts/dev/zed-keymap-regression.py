#!/usr/bin/env python3
"""Guest-only: a shortcut style changes only its own blocks in the user's Zed keymap.

The deployment script runs offline as a copy whose keyd paths point into the disposable tree.
"""
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

from qml_tree import TreeTest, main

APPLY = "Scripts/bash/atmosphera-bindings-apply"
HELPER = "Scripts/python/src/keyboard/zed-keymap.py"
SHIPPED = "Bindings/environments/macos/zed"
SERVICE = "Services/Keyboard/BindingsService.qml"
# When this no longer matches: copy the old keymap.json to previous/ beside it, then update the value.
SHIPPED_SHA256 = "e48e7dda6222df55477dd48f9fd31fbc477d3e53ec314fa2b9ae18f559808f42"

USER = '''// My keymap
[
  // Saving is on F2
  {
    "context": "Editor",
    "bindings": {
      "f2": "workspace::Save", // not super-s
      "super-s": null,
    },
  },
  /* the panel */
  { "bindings": { "ctrl-j": "workspace::ToggleBottomDock", "x": "http://a//b" } }
  // end of mine
]
'''
SHIPPED_EDITOR = '"super-z": "editor::Undo"'

RULES = r'''
  Component.onCompleted: {
    const line = "[bindings-apply] zed keymap left unchanged: /k.json: it is not valid";
    check("reported", BindingsDeployment.zedKeymapProblem("[bindings-apply] environment: macos\n" + line + "\n[bindings-apply] done."), "/k.json: it is not valid");
    check("applied", BindingsDeployment.zedKeymapProblem("[bindings-apply] zed keymap: nothing to change\n"), "");
    check("no output", BindingsDeployment.zedKeymapProblem(""), "");
    finish();
  }
'''
QUEUE = r'''
  Component.onCompleted: BindingsService.init((style, complete) => complete(true, ""), () => {
    BindingsService.requestEnvironment("macos", (success, error) => {
      check("the style is applied", [success, error, BindingsService.state], [true, "", "Idle"]);
      check("the kept keymap is reported", ToastService.warnings.length, Number(Quickshell.env("WARNINGS")));
      check("it is named", ToastService.warnings.every(text => text.includes("zed/keymap.json")), true);
      finish();
    });
  })
'''
SETTINGS = '''
  signal bindingsEnvironmentRequested(string environment, string captureToken)
  signal bindingsResetRequested(var path)
  property var data: ({bindings: {environment: "none"}})
  readonly property string settingsFile: Quickshell.env("TREE") + "/config/atmosphera/settings.json"
  function beginManagedBindings() {}
  function setBindingsUnresolved(unresolved) {}
  function releaseManagedRequest(id) {}
  function saveBindingsEnvironment(environment, done) { done({status: "saved"}); }'''


def parsed(text):
    """The blocks of a keymap whose strings contain // only after a colon."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"(?<!:)(?<!a)//.*", "", text)
    return json.loads(re.sub(r",(\s*[\]}])", r"\1", text))


class ZedKeymapTest(TreeTest):
    def deployment(self, keymap=None):
        """A tree with the deployment script, and the user's keymap if there is one."""
        tree = self.tree()
        tree.product("Bindings/environments", APPLY, HELPER)
        script = tree.root / APPLY
        script.write_text(script.read_text().replace("/etc/keyd/atmosphera", str(tree.root / "keyd/atmosphera")))
        self.keymap = tree.root / "config/zed/keymap.json"
        self.backup = tree.root / "config/zed/keymap.json.pre-atmosphera"
        self.shipped = (self.source / SHIPPED / "keymap.json").read_text()
        if keymap is not None:
            self.keymap.parent.mkdir()
            self.write(keymap)
        return tree

    def write(self, text):
        self.keymap.write_bytes(text.encode())

    def text(self):
        return self.keymap.read_bytes().decode()

    def choose(self, tree, style):
        result = subprocess.run(["bash", str(tree.root / APPLY), "--apply-with-profile", "--environment", style],
                                env=tree.environment(ATMOSPHERA_SHELL_DIR=str(tree.root), ATMOSPHERA_APPLY_MODE="offline"),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[bindings-apply] done.", result.stderr)
        return result.stderr

    def assertApplied(self, own):
        """The shipped blocks come first, so that the user's own win."""
        self.assertEqual(parsed(self.text()), parsed(self.shipped) + own)

    def test_users_entries_and_comments_survive(self):
        tree = self.deployment(USER)
        self.choose(tree, "macos")
        self.assertApplied(parsed(USER))
        for comment in ("// My keymap", "// Saving is on F2", "// not super-s", "/* the panel */", "// end of mine"):
            self.assertEqual(self.text().count(comment), 1, comment)
        self.assertEqual(self.backup.read_text(), USER)

        later = '{ "context": "Later", "bindings": { "f3": "editor::Undo" } }'
        self.write(self.text().replace("  // end of mine", f"  // added later\n  , {later}\n  // end of mine"))
        edited = self.text()
        self.choose(tree, "macos")
        self.assertEqual(self.text(), edited)
        self.choose(tree, "none")
        self.assertEqual(parsed(self.text()), parsed(USER) + [json.loads(later)])
        self.assertIn("// added later", self.text())
        self.assertEqual(self.backup.read_text(), USER, "the first backup is the one that counts")

    def test_none_gives_back_the_same_bytes(self):
        block = '{"bindings": {"a": null}}'
        for name, text in (("plain", USER), ("one line", f"[{block}]"), ("trailing comma", f"[\n  {block},\n]\n"),
                           ("only comments inside", "[\n  // later\n]\n"), ("comment behind the bracket", f"[ // mine\n  {block}\n]"),
                           ("Windows line breaks", USER.replace("\n", "\r\n")), ("empty list", "[\n]\n")):
            with self.subTest(name):
                tree = self.deployment(text)
                self.choose(tree, "macos")
                self.assertApplied(parsed(text))
                self.choose(tree, "none")
                self.assertEqual(self.text(), text)

    def test_new_and_blank_files_get_the_shipped_keymap(self):
        for name, text in (("missing", None), ("blank", " \n"), ("compact empty list", "[]")):
            with self.subTest(name):
                tree = self.deployment(text)
                self.choose(tree, "macos")
                self.assertApplied([])
                self.choose(tree, "none")
                self.assertEqual(parsed(self.text()), [])
                self.assertFalse(self.backup.exists(), "nothing of the user's was there")

    def test_none_without_a_keymap_creates_nothing(self):
        tree = self.deployment()
        self.choose(tree, "none")
        self.assertFalse(self.keymap.parent.exists())

    def test_installed_whole_by_an_earlier_release(self):
        """Then edited: a block of ours the user changed is theirs, the untouched one is not."""
        own = '{ "bindings": { "f4": "editor::Redo" } }'
        text = (self.source / SHIPPED / "keymap.json").read_text().replace(SHIPPED_EDITOR, '"super-z": "editor::Redo"')
        text = text.rstrip().removesuffix("]").rstrip() + f",\n  // mine\n  {own}\n]\n"
        tree = self.deployment(text)
        edited = parsed(text)[0]
        self.choose(tree, "macos")
        self.assertApplied([edited, json.loads(own)])
        self.choose(tree, "none")
        self.assertEqual(parsed(self.text()), [edited, json.loads(own)])
        self.assertIn("// mine", self.text())
        self.assertEqual(self.backup.read_text(), text)

    def test_blocks_of_an_earlier_version_are_replaced(self):
        tree = self.deployment(USER)
        self.choose(tree, "macos")
        folder = tree.root / SHIPPED
        (folder / "previous").mkdir()
        (folder / "keymap.json").rename(folder / "previous/1.json")
        self.shipped = self.shipped.replace(SHIPPED_EDITOR, '"super-z": "editor::Redo"')
        (folder / "keymap.json").write_text(self.shipped)
        self.choose(tree, "macos")
        self.assertApplied(parsed(USER))
        self.choose(tree, "none")
        self.assertEqual(self.text(), USER)

    def test_reformatted_blocks_are_still_ours(self):
        tree = self.deployment(USER)
        self.choose(tree, "macos")
        self.write(re.sub(r'"\n(\s*)\}', r'",\n\1}', self.text()).replace("\n  ", "\n\t"))
        self.choose(tree, "none")
        self.assertEqual(parsed(self.text()), parsed(USER))

    def test_a_file_that_is_not_understood_stays_and_is_reported(self):
        for name, data in (("cut off", b'[ { "bindings": {'), ("not a list", b'{ "bindings": {} }'), ("other entries", b'[ 1 ]'),
                           ("doubled comma", b'[ {},, {} ]'), ("only a comma", b'[ , ]'), ("two values", b'[] []'),
                           ("open comment", b'[ {} /* ]'), ("only comments", b'// nothing yet\n'), ("not text", b'[ "\xff" ]'),
                           ("not a number", b'[ { "a": NaN } ]')):
            for style in ("macos", "none"):
                with self.subTest(name, style=style):
                    tree = self.deployment("")
                    self.keymap.write_bytes(data)
                    log = self.choose(tree, style)
                    self.assertEqual(self.keymap.read_bytes(), data)
                    self.assertIn(f"zed keymap left unchanged: {self.keymap}", log)
                    self.assertEqual(os.listdir(self.keymap.parent), ["keymap.json"])
                    self.assertEqual((tree.root / "config/niri/atmosphera-shortcuts-macos.kdl").is_file(), style == "macos")

    def test_a_file_that_cannot_be_replaced_stays_whole(self):
        self.assertNotEqual(os.geteuid(), 0, "root can write everywhere, so nothing would be tested")
        tree = self.deployment(USER)
        self.keymap.parent.chmod(0o555)
        self.addCleanup(self.keymap.parent.chmod, 0o755)
        self.assertIn("zed keymap left unchanged:", self.choose(tree, "macos"))
        self.assertEqual(self.text(), USER)
        self.assertEqual(os.listdir(self.keymap.parent), ["keymap.json"])

    def test_a_linked_keymap_stays_linked(self):
        tree = self.deployment("")
        self.keymap.unlink()
        dotfile = tree.write("home/dotfiles/zed.json", USER)
        dotfile.chmod(0o600)
        self.keymap.symlink_to(dotfile)
        self.choose(tree, "macos")
        self.assertTrue(self.keymap.is_symlink())
        self.assertEqual(dotfile.stat().st_mode & 0o777, 0o600)
        self.assertApplied(parsed(USER))
        self.choose(tree, "none")
        self.assertEqual(dotfile.read_text(), USER)

    def test_earlier_versions_are_kept_when_the_shipped_keymap_changes(self):
        digest = hashlib.sha256((self.source / SHIPPED / "keymap.json").read_bytes()).hexdigest()
        self.assertEqual(digest, SHIPPED_SHA256, "see the comment at SHIPPED_SHA256")

    def helper(self):
        spec = spec_from_file_location("zed_keymap", self.source / HELPER)
        helper = module_from_spec(spec)
        sys.modules[spec.name] = helper
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(helper)
        return helper

    def update_during_saves(self, action, text, saves):
        """Edit the keymap while each new file that is written meets the next of the saves (None deletes)."""
        helper, saves = self.helper(), iter(saves)
        self.deployment(text)
        self.keymap.parent.mkdir(exist_ok=True)
        real = os.fsync

        def save(descriptor):
            real(descriptor)
            for data in saves:
                if data is None:
                    self.keymap.unlink()
                else:
                    self.write(data)
                break

        with patch.object(helper.os, "fsync", save):
            return helper.update(action, self.keymap, helper.read_shipped(self.source / SHIPPED))

    def test_a_save_during_the_edit_is_kept(self):
        shipped = (self.source / SHIPPED / "keymap.json").read_text()
        newer = USER.replace("f2", "f9")
        merged = shipped.rstrip().removesuffix("]").rstrip() + ",\n  " + newer.split("[", 1)[1].lstrip()
        for name, action, text, saves, expected, copy in (
                ("apply", "apply", USER, [newer], parsed(shipped) + parsed(newer), newer),
                ("apply, saved twice", "apply", USER, ["[]", newer], parsed(shipped) + parsed(newer), newer),
                ("remove", "remove", shipped, [merged], parsed(newer), merged),
                ("created", "apply", None, [newer], parsed(shipped) + parsed(newer), newer),
                ("deleted", "apply", USER, [None], parsed(shipped), None),
                ("broken", "apply", USER, ["[ broken"], "[ broken", None)):
            with self.subTest(name):
                if isinstance(expected, str):
                    with self.assertRaises(ValueError):
                        self.update_during_saves(action, text, saves)
                    self.assertEqual(self.text(), expected)
                else:
                    self.update_during_saves(action, text, saves)
                    self.assertEqual(parsed(self.text()), expected)
                self.assertEqual(self.backup.read_text() if self.backup.exists() else None, copy)
                self.assertLessEqual(set(os.listdir(self.keymap.parent)), {self.keymap.name, self.backup.name})

    def test_a_file_that_keeps_changing_is_left_alone(self):
        shipped = (self.source / SHIPPED / "keymap.json").read_text()
        for action, text in (("apply", USER), ("remove", shipped)):
            with self.subTest(action):
                written = []

                def saves():
                    while True:
                        written.append(text + f"// save {len(written)}\n")
                        yield written[-1]

                with self.assertRaisesRegex(ValueError, "kept changing"):
                    self.update_during_saves(action, text, saves())
                self.assertEqual(self.text(), written[-1])
                self.assertEqual(os.listdir(self.keymap.parent), [self.keymap.name])

    def test_edits(self):
        helper = self.helper()
        folder = Path(self.tree().root)
        ours, mine = '{"a": 1}', '{"b": [2, 3]}'
        (folder / "keymap.json").write_text(f"[\n  // ours\n  {ours}\n]\n")
        shipped = helper.read_shipped(folder)
        for text, expected in ((f"[{ours}]", "[]"), (f"[{mine}, {ours}]", f"[{mine}]"), (f"[{ours}, {mine}]", f"[ {mine}]"),
                               (f"[{mine}, {ours},]", f"[{mine},]"), (f"[{mine}, {ours}, {mine}]", f"[{mine}, {mine}]"),
                               (f"[// mine\n{ours}\n]", "[// mine\n\n]"), (f"[// ours\n{mine}]", f"[// ours\n{mine}]"),
                               ('[{"a": 1, "c": 2}]', '[{"a": 1, "c": 2}]'), ('[{"a": /* why */ 1}]', '[{"a": /* why */ 1}]')):
            with self.subTest(text):
                self.assertEqual(helper.without_shipped(text, shipped), expected)
                added = helper.with_shipped(text, shipped)
                self.assertEqual(helper.with_shipped(added, shipped), added)
                self.assertEqual(helper.has_own_content(text, shipped), expected != "[]")

    def test_the_shell_reports_a_kept_keymap_and_goes_on(self):
        tree = self.tree()
        tree.product("Helpers/BindingsDeployment.js")
        tree.shell('import "Helpers/BindingsDeployment.js" as BindingsDeployment', RULES)
        self.assertShellPasses(tree)
        for text, warnings in (("[ broken", 1), (USER, 0)):
            with self.subTest(text):
                tree = self.deployment(text)
                tree.product("Helpers", SERVICE)
                tree.singleton("Commons/Logger.qml", "function d() {}\nfunction i() {}\nfunction w() {}\nfunction e() {}")
                tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
                tree.singleton("Commons/Settings.qml", SETTINGS)
                tree.singleton("Services/Keyboard/InputMethodBinds.qml", "function regenerate() {}")
                tree.singleton("Services/Compositor/NiriSessionInit.qml",
                               'function regenerate(environment, done) { done(true, "", false); }')
                tree.singleton("Services/UI/ToastService.qml", "property var warnings: []\nfunction showError(title, text) {}\n"
                               "function showWarning(title, text) { warnings = warnings.concat([text]); }")
                tree.write("Scripts/bash/atmosphera", '#!/bin/sh\nshift 2\nATMOSPHERA_APPLY_MODE=offline exec bash "$TREE/' + APPLY
                           + '" --apply-with-profile "$@"\n').chmod(0o755)
                tree.shell("import qs.Services.Keyboard\nimport qs.Services.UI", QUEUE)
                self.assertShellPasses(tree, seconds=40, WARNINGS=str(warnings))


if __name__ == "__main__":
    main()
