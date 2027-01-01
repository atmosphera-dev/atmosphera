#!/usr/bin/env python3
"""Guest-only: everything in the setup wizard stays within its panel.

The real wizard is measured on an output of its own. Its sizes are those that a
scaled screen leaves for the shell: 960x540 is 1920x1080 at scale 2.
"""
from output_tree import OutputTest
from qml_tree import main

SCREENS = ((1920, 1080), (1280, 720), (960, 540), (1280, 800), (853, 533), (640, 400))

UNITS = r'''
  Component.onCompleted: {
    const names = [{regular: 0, bold: 0}, {regular: 100, bold: 110}, {regular: 50, bold: 70}];
    check("they fit exactly, with the one that grows most as the current one", Steps.namesFit(names, 30, 200), true);
    check("one pixel less is too little, whichever step is the current one", Steps.namesFit(names, 30, 199), false);
    check("no steps", Steps.namesFit([], 0, 0), true);
    check("the step gets as much as its header", Steps.headerFits(20 + 2 + 30 + 3 * 5 + 40 + 5 + 40, [20, 2, 30], 5, 40), true);
    check("or the header goes", Steps.headerFits(20 + 2 + 30 + 3 * 5 + 40 + 5 + 39, [20, 2, 30], 5, 40), false);
    finish();
  }
'''

FIXTURE = r'''import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Panels.SetupWizard
import qs.Services.Keyboard
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  readonly property var modelData: Quickshell.screens[0] ?? null

  function collect(item, test, found) {
    if (item && test(item))
      found.push(item);
    for (const child of item?.children || [])
      collect(child, test, found);
    return found;
  }
  function one(item, test) {
    return collect(item, test, [])[0] ?? null;
  }
  function bounds(item) {
    const place = item.mapToItem(null, 0, 0);
    return [place.x, place.y, item.width, item.height].map(value => Math.round(value * 100) / 100);
  }
  function scrollOf(item) {
    return item instanceof NScrollView ? item : scrollOf(item.parent);
  }
  function panel() {
    return one(wizard, item => item instanceof WizardPanel);
  }

  FileView {
    path: Quickshell.shellDir + "/builtin/plugins/atmosphera-icons/manifest.json"
    onLoaded: IconRegistry.register("fixture:atmosphera-icons", JSON.parse(text()), Quickshell.shellDir + "/builtin/plugins/atmosphera-icons")
  }
  PanelWindow {
    id: host
    screen: root.modelData
    color: "transparent"
    WlrLayershell.exclusionMode: ExclusionMode.Ignore
    anchors { top: true; bottom: true; left: true; right: true }
    SetupWizard {
      id: wizard
      objectName: "setupWizardPanel-" + root.modelData?.name
      screen: root.modelData
    }
  }
  IpcHandler {
    target: "fixture"
    function open(): void {
      Settings.data.general.animationDisabled = true;
      Qt.callLater(() => wizard.open());
    }
    function configure(language: string, scale: real): void {
      Settings.data.general.language = language;
      Settings.data.general.scaleRatio = scale;
    }
    // Somebody else's request has failed, and the wizard's own waits behind it.
    function fail(): void {
      BindingsService.init((environment, done) => done(true, ""));
      BindingsService.requestEnvironment("none", null, {
        work: {},
        prepare: (work, done) => done({status: "failed", error: {code: "setup-wallpaper-unavailable"}})
      });
      wizard.completeSetup();
    }
    function step(index: int): void { root.panel().currentStep = index; }
    function state(): string {
      const steps = root.panel();
      if (!steps || !wizard.isPanelVisible)
        return JSON.stringify({panel: null});
      const names = steps.steps.map(step => step.label);
      const shown = item => item.visible && item.width > 0;
      const row = steps.children[0];
      const texts = root.collect(row, item => item.text !== undefined && item.truncated !== undefined && item.visible && names.includes(item.text) && item.text !== "", []);
      return JSON.stringify({
        window: [host.width, host.height],
        language: I18n.publishedLanguage,
        scale: Style.uiScaleRatio,
        step: steps.currentStep,
        panel: root.bounds(wizard.panelRegion),
        content: root.bounds(steps),
        circles: root.collect(row, item => shown(item) && item.width === item.height && item.radius === item.width / 2, []).map(root.bounds),
        names: texts.map(item => item.text),
        allNames: names.filter(name => name),
        current: names[steps.currentStep],
        cut: texts.filter(item => item.truncated).map(item => item.text),
        nameBounds: texts.map(root.bounds),
        buttons: root.collect(steps, item => item instanceof NButton && item.visible && !root.one(row, child => child === item), [])
          .filter(item => item.mapToItem(steps, 0, 0).y > steps.height - item.height - 1).map(root.bounds),
        cutButtons: root.collect(steps, item => item instanceof NButton && item.visible && item.textElided, []).map(item => item.text),
        failed: wizard.failed,
        notice: root.collect(wizard, item => item instanceof NBindingsQueueStatus && item.visible, []).map(item => [root.bounds(root.scrollOf(item)), item.implicitHeight])[0] ?? null,
        scrolled: root.collect(steps, item => item instanceof NScrollView && item.visible, []).map(root.bounds)
      });
    }
  }
}
'''


def inside(rectangle, frame):
    (x, y, width, height), (left, top, across, down) = rectangle, frame
    return width > 0 and height > 0 and x >= left - .5 and y >= top - .5 and x + width <= left + across + .5 and y + height <= top + down + .5


class WizardFitTest(OutputTest):
    limit = 900

    def started(self, size):
        super().started(FIXTURE, size, lambda tree: tree.product("builtin/plugins/atmosphera-icons"))
        self.call("open")

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers")
        tree.shell('import "Helpers/WizardSteps.js" as Steps', UNITS)
        self.assertShellPasses(tree)

    def shown(self, size, language, scale, step):
        self.call("step", str(step))
        return self.settled(lambda state: state["panel"] and state["window"] == list(size) and state["language"] == language
                            and abs(state["scale"] - scale) < .001 and state["step"] == step and state["buttons"],
                            f"step {step} on {size} in {language} at {scale}")

    def check_step(self, state):
        frame = state["panel"]
        self.assertTrue(inside(frame, [0, 0, *state["window"]]), state)
        self.assertTrue(inside(state["content"], frame), state)
        self.assertEqual(len(state["circles"]), 6, state)
        self.assertEqual(len(state["buttons"]), (2 if state["step"] == 0 else 4 if state["step"] != 3 else 3), state)
        for rectangle in state["circles"] + state["nameBounds"] + state["buttons"] + state["scrolled"]:
            self.assertTrue(inside(rectangle, frame), (rectangle, state))
        self.assertIn(state["names"], (state["allNames"], [state["current"]] if state["current"] else []), state)

    def check_failed(self, state):
        self.check_step(state)
        (area, height), frame = state["notice"], state["panel"]
        self.assertTrue(inside(area, frame), state)
        self.assertGreaterEqual(area[1], state["content"][1] + state["content"][3], "below the buttons")
        self.assertLessEqual(area[3], height + .5, state)
        return area[3] >= height - .5

    def test_after_a_failure(self):
        self.started(SCREENS[0])
        self.call("fail")
        for language in ("en", "de"):
            for scale in (1, 1.2):
                self.call("configure", language, str(scale))
                for size in SCREENS:
                    self.output.resize(*size)
                    with self.subTest(size=size, language=language, scale=scale):
                        state = self.shown(size, language, scale, 5)
                        self.assertTrue(state["failed"])
                        whole = self.check_failed(state)
                        self.assertTrue(whole, ("the whole text is visible", state))

    def test_after_a_failure_in_every_language_on_the_smallest_screen(self):
        self.started(SCREENS[-1])
        self.call("fail")
        for path in sorted((self.source / "Assets/Translations").glob("*.json")):
            self.call("configure", path.stem, "1.2")
            with self.subTest(language=path.stem):
                self.check_failed(self.shown(SCREENS[-1], path.stem, 1.2, 5))

    def check_screens(self, language, scale, screens=SCREENS):
        self.call("configure", language, str(scale))
        for size in screens:
            self.output.resize(*size)
            named = set()
            for step in range(6):
                with self.subTest(size=size, language=language, scale=scale, step=step):
                    state = self.shown(size, language, scale, step)
                    self.check_step(state)
                    named.add(state["names"] == state["allNames"])
                    self.assertEqual((state["cut"], state["cutButtons"]), ([], []), state)
            with self.subTest(size=size, language=language, scale=scale):
                self.assertEqual(len(named), 1, "the row looks the same on every step")

    def test_steps_and_buttons(self):
        self.started(SCREENS[0])
        for language in ("en", "de"):
            for scale in (1, 1.2):
                self.check_screens(language, scale)

    def test_all_names_where_they_fit(self):
        self.started(SCREENS[0])
        for step in range(6):
            state = self.shown(SCREENS[0], "en", 1, step)
            self.assertEqual(state["names"], state["allNames"], "a large screen shows every name")

    def test_every_language_on_the_smallest_screen(self):
        self.started(SCREENS[-1])
        for path in sorted((self.source / "Assets/Translations").glob("*.json")):
            self.call("configure", path.stem, "1.2")
            for step in range(6):
                with self.subTest(language=path.stem, step=step):
                    self.check_step(self.shown(SCREENS[-1], path.stem, 1.2, step))


if __name__ == "__main__":
    main()
