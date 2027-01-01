#!/usr/bin/env python3
"""Guest-only: a keyd layer nobody can write stops only the style that needs it.

The product files run as copies whose keyd paths point into the disposable tree,
so the real /etc/keyd and keyd are never read or changed.
"""
import json
import os
import subprocess

from qml_tree import TreeTest, main

KEYD_PATHS = {"/etc/keyd/atmosphera": "keyd/atmosphera", "/var/run/keyd.socket": "keyd/socket"}
SERVICE = "Services/Keyboard/KeydService.qml"
APPLY = "Scripts/bash/atmosphera-bindings-apply"
OLD_LAYER = "# an older layer\n"

UNITS = r'''
  Component.onCompleted: {
    const states = {absent: {present: false, writable: false}, writable: {present: true, writable: true},
      locked: {present: true, writable: false}};
    const steps = style => Object.keys(states).map(state => KeydLayer.step(style, states[state]));
    check("none never needs the layer", steps("none"), ["absent", "write", "unneeded"]);
    check("macos needs a layer that is there", steps("macos"), ["absent", "write", "refused"]);
    finish();
  }
'''

STARTUP = r'''
  Component.onCompleted: KeydService.init(Quickshell.env("STYLE"), (success, error, applicable) => {
    check("startup", [success, error, applicable], JSON.parse(Quickshell.env("EXPECTED")));
    finish();
  })
'''

# The real queue, startup step and deployment script, with only their surroundings replaced.
QUEUE = r'''
  function request(style, done) {
    BindingsService.requestEnvironment(style, (success, error) => done(success, error));
  }
  Component.onCompleted: BindingsService.init((style, complete) => KeydService.init(style, complete), (success, error) => {
    check("startup", [success, error], [true, ""]);
    if (!success) {
      finish();
      return;
    }
    request("none", (chosen, problem) => {
      check("none is applied", [chosen, problem], [true, ""]);
      if (!chosen) {
        finish();
        return;
      }
      request("macos", refused => {
        check("macos is refused", [refused, BindingsService.state, BindingsService.headEnvironment], [false, "Stopped", "macos"]);
        finish();
      });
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


class KeydLayerTest(TreeTest):
    def setUp(self):
        self.assertNotEqual(os.geteuid(), 0, "root can write every file, so nothing would be tested")

    def redirect(self, tree, path):
        """Point a product copy at the tree's own keyd files."""
        text = (tree.root / path).read_text()
        for real, own in KEYD_PATHS.items():
            self.assertIn(real, text, path)
            text = text.replace(real, str(tree.root / own))
        self.assertNotIn("/etc/keyd", text, path)
        (tree.root / path).write_text(text)

    def keyd_tree(self, layer):
        """layer: absent, writable or locked. An existing one holds OLD_LAYER."""
        tree = self.tree()
        tree.product("Helpers", "Bindings/environments", "Scripts/python/src/keyboard", SERVICE, APPLY)
        self.redirect(tree, SERVICE)
        self.redirect(tree, APPLY)
        tree.write("Helpers/SystemdJob.js", ".pragma library\nfunction run(owner, bus, method, unit, done) { done(true, ''); }\n")
        tree.singleton("Commons/Logger.qml", "function d() {}\nfunction i() {}\nfunction w() {}\nfunction e() {}")
        (tree.root / "keyd").mkdir()
        if layer != "absent":
            tree.write("keyd/atmosphera", OLD_LAYER).chmod(0o444 if layer == "locked" else 0o644)
        return tree

    def layer(self, tree):
        path = tree.root / "keyd/atmosphera"
        return path.read_text() if path.exists() else None

    def assertLayer(self, tree, style, layer):
        text = self.layer(tree)
        if layer != "writable":
            self.assertEqual(text, None if layer == "absent" else OLD_LAYER)
            return
        self.assertNotIn(OLD_LAYER, text)
        self.assertNotIn("[ids]", text.splitlines(), "an included keyd file can't have an [ids] section")
        self.assertEqual("leftalt = layer(meta)" in text.splitlines(), style == "macos")

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers/KeydLayer.js")
        tree.shell('import "Helpers/KeydLayer.js" as KeydLayer', UNITS)
        self.assertShellPasses(tree)

    def test_startup(self):
        locked = "Managed keyd layer is not writable"
        for style, layer, active, expected in (
                ("none", "locked", False, [True, "", False]), ("none", "locked", True, [True, "", False]),
                ("macos", "locked", False, [False, locked, True]), ("macos", "locked", True, [False, locked, True]),
                ("none", "writable", False, [True, "", False]), ("macos", "writable", True, [True, "", True]),
                ("macos", "absent", False, [True, "", False])):
            with self.subTest(style=style, layer=layer, active=active):
                tree = self.keyd_tree(layer)
                if active:
                    (tree.root / "keyd/socket").touch()
                tree.shell("import qs.Services.Keyboard", STARTUP)
                self.assertShellPasses(tree, STYLE=style, EXPECTED=json.dumps(expected))
                self.assertLayer(tree, style, layer)

    def test_deployment(self):
        for style, layer, succeeds in (("none", "locked", True), ("macos", "locked", False), ("none", "writable", True),
                                       ("macos", "writable", True), ("none", "absent", True), ("macos", "absent", True)):
            with self.subTest(style=style, layer=layer):
                tree = self.keyd_tree(layer)
                result = subprocess.run(["bash", str(tree.root / APPLY), "--apply-with-profile", "--environment", style],
                                        env=tree.environment(ATMOSPHERA_SHELL_DIR=str(tree.root), ATMOSPHERA_APPLY_MODE="offline"),
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode == 0, succeeds, result.stderr)
                self.assertLayer(tree, style, layer)

    def test_later_choices_run_although_the_layer_is_locked(self):
        tree = self.keyd_tree("locked")
        tree.product("Services/Keyboard/BindingsService.qml")
        tree.singleton("Commons/Settings.qml", SETTINGS)
        tree.singleton("Services/Keyboard/InputMethodBinds.qml", "function regenerate() {}")
        tree.singleton("Services/Compositor/NiriSessionInit.qml", 'function regenerate(environment, done) { done(true, "", false); }')
        tree.singleton("Services/UI/ToastService.qml", "function showError(title, text) {}")
        tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
        # `atmosphera bindings apply ...` without a session: the deployment script itself, offline.
        tree.write("Scripts/bash/atmosphera", '#!/bin/sh\nshift 2\nATMOSPHERA_APPLY_MODE=offline exec bash "$TREE/' + APPLY
                   + '" --apply-with-profile "$@"\n').chmod(0o755)
        tree.shell("import qs.Services.Keyboard", QUEUE)
        self.assertShellPasses(tree, seconds=40)
        self.assertEqual(self.layer(tree), OLD_LAYER)


if __name__ == "__main__":
    main()
