#!/usr/bin/env python3
"""The real CustomButton and its IPC service, on two offscreen outputs."""
import itertools
import json
import subprocess
import unittest

from service_fixture import probe, service_fixture, singleton


WIDGET = 'Modules/Bar/Widgets/CustomButton.qml'
SERVICE = 'Services/Control/CustomButtonIPCService.qml'
COMMAND_GROUP = 'Scripts/python/command-group.py'
SETTINGS = '''property QtObject data: QtObject {
  property QtObject bar: QtObject { property var widgets: (%s) }
}
property var perScreen: ({})
function getBarWidgetsForScreen(name) { return perScreen[name] ?? data.bar.widgets; }'''
REGISTRY = '''property var widgetMetadata: ({CustomButton: {
  icon: "heart", iconPosition: "left", showExecTooltip: true, showTextTooltip: true, generalTooltipText: "",
  leftClickExec: "", leftClickUpdateText: false, rightClickExec: "", rightClickUpdateText: false,
  middleClickExec: "", middleClickUpdateText: false, textCommand: "", textStream: false, textIntervalMs: 3000,
  textCollapse: "", parseJson: false, wheelExec: "", wheelUpExec: "", wheelDownExec: "", wheelMode: "unified",
  wheelUpdateText: false, wheelUpUpdateText: false, wheelDownUpdateText: false,
  maxTextLength: {horizontal: 10, vertical: 10}, colorizeSystemIcon: "none", colorizeSystemText: "none",
  ipcIdentifier: ""
}})'''
PILL = '''import QtQuick
Item {
  property var tooltipApi
  property var barLayout
  property var screen
  property bool oppositeDirection
  property string iconPosition
  property string icon
  property string text
  property bool rotateText
  property bool autoHide
  property bool forceOpen
  property bool forceClose
  property color customIconColor
  property color customTextColor
  property var tooltipText
  signal clicked
  signal rightClicked
  signal middleClicked
  signal wheel(int delta)
}
'''
PROBE = probe('''
    function configure(rows: string): void {
      Settings.data.bar.widgets = {"left": JSON.parse(rows), "center": [], "right": []};
    }
    function load(bar: int, shown: bool): void { probe.bars[bar].active = shown; }
    function state(): string {
      return JSON.stringify({
        "texts": probe.bars.map(bar => bar.item ? bar.item._dynamicText : null),
        "names": probe.bars.map(bar => bar.item ? bar.item.ipcIdentifier : null),
        "settingsOpened": api.settingsOpened
      });
    }
''', 'import qs.Commons\nimport qs.Modules.Bar.Widgets\nimport qs.Services.Control', '''
  QtObject {
    id: api
    property int settingsOpened: 0
    readonly property var theme: ({"mOnHover": "black", "mOnSurface": "white"})
    function layoutFor(item) { return {"barPosition": "top", "barIsVertical": false, "pillOppositeDirection": false}; }
    function openSettings(item) { settingsOpened++; return true; }
    function showContextMenu(item, rows) { return true; }
  }
  component Bar: Loader {
    id: bar
    active: false
    required property int output
    required property int index
    sourceComponent: CustomButton {
      widgetId: "CustomButton"
      section: "left"
      sectionWidgetIndex: bar.index
      screen: Quickshell.screens[bar.output]
      pluginApi: api
    }
    onLoaded: item.onLoaded()
  }
  // Two on the first output, one on the second. The test loads them in this order.
  readonly property var bars: [firstBar, secondBar, thirdBar]
  Bar { id: firstBar; output: 0; index: 0 }
  Bar { id: secondBar; output: 0; index: 1 }
  Bar { id: thirdBar; output: 1; index: 0 }
  Component.onCompleted: CustomButtonIPCService.init()
''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const button = fields => Object.assign({"ipcIdentifier": "a", "wheelMode": "unified"}, fields);

      const rows = ["a", "b", "a", "", "constructor", " a"].map(name => button({"ipcIdentifier": name}));
      const places = name => Actions.named(rows, name).map(row => rows.indexOf(row));
      same("every button with the name", places("a"), [0, 2]);
      same("spaces are part of a name", places(" a"), [5]);
      same("any word can be a name", [places("constructor"), places("toString")], [[4], []]);
      same("an empty name reaches nothing", [places(""), places(" ")], [[], []]);
      rows[1].ipcIdentifier = "a";
      same("the name it has now", [places("a"), places("b")], [[0, 1, 2], []]);

      const wheel = button({"wheelExec": "w", "wheelUpExec": "u", "wheelDownExec": "d"});
      const commands = target => ["up", "down", "wheel"].map(action => Actions.command(action, target));
      same("unified wheel", commands(wheel), ["", "", "w"]);
      wheel.wheelMode = "separate";
      same("separate wheel", commands(wheel), ["u", "d", ""]);
      same("wheel direction", ["up", "down", "wheel", "left"].map(Actions.wheelDelta), [1, -1, 1, 0]);
      same("clicks", ["left", "right", "middle"].map(action => Actions.command(action, button({"rightClickExec": "r"}))), ["", "r", ""]);

      const x = button({"leftClickExec": "x"}), text = button({"textCommand": "t"});
      same("a left click reaches text buttons", [x, text, button({})].map(target => Actions.accepts("left", target)), [true, true, false]);
      same("other actions need a command", [x, text, wheel].map(target => Actions.accepts("up", target)), [false, false, true]);
      same("refresh", [text, x, button({"textCommand": "t", "textStream": true})].map(Actions.refreshable), [true, false, false]);

      same("defaults fill the gaps", Actions.withDefaults({"wheelExec": "w"}, {"wheelExec": "", "wheelMode": "unified"}), {"wheelExec": "w", "wheelMode": "unified"});
      const custom = {"id": "CustomButton"};
      same("custom buttons of every section and bar", Actions.configured([{"left": [custom, {"id": "Clock"}], "right": [custom]}, null, {"center": [custom]}]).length, 3);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/CustomButtonActions.js" as Actions')


def button(**fields):
    # The interval only matters for text that updates by itself.
    return dict(id='CustomButton', ipcIdentifier='alpha', textIntervalMs=2000000000) | fields


# Prints something else every time.
TEXT = 'date +%N'


class CustomButtonIpc(unittest.TestCase):
    """The third bar shows the first row again, on the other output."""

    def started(self, *rows, probe_text=PROBE):
        context = service_fixture('custom-button')
        self.fixture = fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        layout = json.loads(fixture.screens.read_text())
        layout['screens'].append(dict(layout['screens'][0], name='TEST-2', x=800))
        fixture.screens.write_text(json.dumps(layout))
        fixture.copy(WIDGET, SERVICE, COMMAND_GROUP)
        fixture.write('Commons/Settings.qml', singleton(SETTINGS % json.dumps(dict(left=rows, center=[], right=[]))))
        fixture.write('Services/UI/BarWidgetRegistry.qml', singleton(REGISTRY))
        fixture.write('Modules/Bar/Extras/BarPill.qml', PILL)
        # Imported by the widget, not used here.
        for name in ('Modules/Panels/Settings/Unused.qml', 'Widgets/Unused.qml'):
            fixture.write(name, 'import QtQuick\nItem {}\n')
        fixture.start(probe_text)
        if probe_text == PROBE:
            for bar in range(3):
                fixture.call('load', bar, True)
        return fixture

    def with_text(self, first='alpha', second='alpha'):
        fixture = self.started(*[button(ipcIdentifier=name, textCommand=TEXT) for name in (first, second)])
        fixture.wait(lambda: all(fixture.state()['texts']), 'the first texts')
        return fixture

    def rename(self, first, second):
        self.fixture.call('configure', json.dumps([button(ipcIdentifier=name, textCommand=TEXT) for name in (first, second)]))
        self.fixture.wait(lambda: self.fixture.state()['names'] == [first, second, first], 'the new names')

    def show(self, bar, shown):
        self.fixture.call('load', bar, shown)
        self.fixture.wait(lambda: bool(self.fixture.state()['texts'][bar]) == shown, 'the bar changes')

    def cb(self, action, name, target='cb'):
        result = subprocess.run(['qs', '-p', str(self.fixture.shell), 'ipc', 'call', target, action, name],
                                env=self.fixture.environment(), text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def log(self):
        return self.fixture.log.read_text(errors='replace')

    def answers(self, name, expected):
        """Exactly one button refreshes its text. None: no button has the name."""
        before = self.fixture.state()['texts']
        asked = self.log().count('LOG CustomButtonIPCService')
        self.cb('refresh', name)
        self.fixture.wait(lambda: self.log().count('LOG CustomButtonIPCService') > asked, 'the reply')
        if expected is None:
            self.assertIn('not currently loaded', self.log().rsplit('LOG CustomButtonIPCService', 1)[1])
        else:
            self.fixture.wait(lambda: self.fixture.state()['texts'][expected] != before[expected], f'button {expected} answers')
        changed = [bar for bar, text in enumerate(self.fixture.state()['texts']) if text != before[bar]]
        self.assertEqual(changed, [] if expected is None else [expected])

    def ran(self, *commands):
        self.fixture.wait(lambda: self.fixture.lines('ran') == list(commands), f'{commands} ran')

    def test_helpers(self):
        fixture = self.started(button(), probe_text=UNITS)
        self.assertEqual(fixture.call('run'), '[]')

    def test_the_last_loaded_button_answers_whatever_leaves(self):
        for order in itertools.permutations(range(3)):
            with self.subTest(order=order):
                self.with_text()
                loaded = [0, 1, 2]
                for bar in order:
                    self.answers('alpha', loaded[-1])
                    self.show(bar, False)
                    loaded.remove(bar)
                self.answers('alpha', None)

    def test_a_button_that_comes_back_is_the_last_loaded(self):
        self.with_text()
        self.show(0, False)
        self.show(0, True)
        self.answers('alpha', 0)

    def test_renamed_buttons_answer_to_their_new_name_only(self):
        self.with_text('alpha', 'other')
        self.answers('alpha', 2)
        self.rename('beta', 'alpha')
        self.answers('beta', 2)
        self.answers('alpha', 1)
        self.answers('other', None)
        self.rename('', 'alpha')
        self.answers('beta', None)
        self.show(1, False)
        self.answers('alpha', None)

    def test_a_button_that_was_never_named_can_be_named(self):
        self.with_text('', '')
        self.rename('', 'alpha')
        self.answers('alpha', 1)

    def test_two_outputs_run_the_command_once(self):
        self.started(button(leftClickExec='echo left >> "$WORK/ran"'), button(ipcIdentifier='other'))
        self.cb('left', 'alpha')
        self.ran('left')
        self.assertEqual(self.log().count('Executing command: echo left'), 1)

    def test_custom_is_a_second_name_for_every_command(self):
        self.started(button(wheelMode='separate', textCommand=TEXT,
                            **{field: f'echo {name} >> "$WORK/ran"' for name, field in
                               (('left', 'leftClickExec'), ('right', 'rightClickExec'), ('middle', 'middleClickExec'),
                                ('up', 'wheelUpExec'), ('down', 'wheelDownExec'))}),
                     button(ipcIdentifier='other'))
        expected = []
        for action in ('left', 'right', 'middle', 'up', 'down'):
            for target in ('cb', 'custom'):
                self.cb(action, 'alpha', target)
                expected.append(action)
                self.ran(*expected)
        self.cb('wheel', 'alpha', 'custom')
        self.cb('refresh', 'alpha', 'custom')
        self.fixture.wait(lambda: "'wheel' action" in self.log() and 'Triggered refresh' in self.log(), 'wheel and refresh answer')

    def test_click_without_a_command_opens_settings_once(self):
        fixture = self.with_text()
        self.cb('left', 'alpha')
        self.assertEqual(fixture.state()['settingsOpened'], 1)

    def test_the_first_saved_button_answers_while_none_is_loaded(self):
        fixture = self.started(button(wheelMode='separate', wheelDownExec='echo "down $delta" >> "$WORK/ran"',
                                      leftClickExec='delta=kept; echo "left $delta" >> "$WORK/ran"'),
                               button(leftClickExec='echo second >> "$WORK/ran"'))
        for bar in range(3):
            fixture.call('load', bar, False)
        self.cb('down', 'alpha')
        self.ran('down -1')
        self.cb('left', 'alpha')
        self.ran('down -1', 'left kept')
        self.cb('wheel', 'alpha')
        self.cb('left', 'nobody')
        fixture.wait(lambda: "'wheel' action" in self.log() and "'nobody' not found" in self.log(), 'the refusals')
        self.assertEqual(len(fixture.lines('ran')), 2)


if __name__ == '__main__':
    unittest.main()
