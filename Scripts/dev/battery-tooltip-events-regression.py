#!/usr/bin/env python3
"""Exercise the bar's Battery widget with controlled battery and hover signals."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from fixture_profile import without_shell_overrides


ROOT = Path(__file__).resolve().parents[2]
SHELL = '''import QtQuick
import qs.Commons
import qs.Services.Hardware
import qs.Modules.Bar.Widgets

Item {
  Battery { id: widget; widgetId: "Battery"; pluginApi: api }
  QtObject {
    id: api
    property bool ownsTooltip: false
    property var rendered: null
    readonly property var theme: ({
      margin2S: 4, radiusL: 4, mHover: "white", capsuleColor: "black",
      capsuleBorderColor: "transparent", isTransitioning: false, animationFast: 0,
      fontSizeXXS: 12, mOnHover: "black", mOnSurface: "white", mSurface: "black"
    })
    function layoutFor(item) { return {capsuleHeight: 24, barHeight: 24}; }
    function showTooltip(item, content) {
      ownsTooltip = true;
      rendered = content;
      return true;
    }
    function updateTooltip(item, content) {
      if (ownsTooltip)
        rendered = content;
      return ownsTooltip;
    }
    function hideTooltip(item) {
      ownsTooltip = false;
      rendered = null;
    }
  }

  function expectText(value, event) {
    if (!JSON.stringify(api.rendered).includes(value))
      throw new Error(`${event}: expected ${value}, observed ${JSON.stringify(api.rendered)}`);
  }

  function checkTooltipEvents() {
    const hover = widget.children.find(item => item.objectName === "fixture-hover");
    BatteryService.internal.percentage = 51;
    if (api.rendered !== null)
      throw new Error("battery update opened a tooltip without hover");
    hover.containsMouse = true;
    hover.entered();
    expectText("51%", "pointer entered");
    BatteryService.internal.percentage = 62;
    expectText("62%", "UPower update while hovered");
    BatteryService.external.percentage = 37;
    expectText("37%", "Bluetooth battery update while hovered");
    hover.containsMouse = false;
    hover.exited();
    BatteryService.internal.percentage = 70;
    if (api.rendered !== null)
      throw new Error("battery update opened a tooltip after exit");
    hover.containsMouse = true;
    hover.entered();
    expectText("70%", "new hover uses current battery state");
  }

  // Each row: hide when missing, hide when idle, missing, charged, shown.
  function checkVisibility() {
    const device = BatteryService.internal;
    for (const [hideIfNotDetected, hideIfIdle, missing, charged, shown] of [
           [false, true, false, true, false], [false, true, false, false, true], [false, true, true, false, true],
           [true, false, false, true, true], [true, false, true, false, false], [true, true, false, true, false],
           [false, false, false, true, true]]) {
      BatteryService.internal = missing ? null : device;
      BatteryService.charged = charged;
      widget.widgetSettings = {hideIfNotDetected, hideIfIdle};
      if (widget.visible !== shown || widget.opacity !== (shown ? 1 : 0))
        throw new Error(`visibility ${[hideIfNotDetected, hideIfIdle, missing, charged]}: expected ${shown}`);
    }
    BatteryService.internal = device;
  }

  function runTest() {
    try {
      checkTooltipEvents();
      checkVisibility();
      console.info("PASS battery tooltip events");
      Qt.quit();
    } catch (error) {
      console.error(String(error));
      Qt.exit(1);
    }
  }
  Component.onCompleted: Qt.callLater(runTest)
}
'''


class BatteryTooltipEventsTest(unittest.TestCase):
    def write(self, root, name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def singleton(self, root, name, body):
        self.write(root, name, f'pragma Singleton\nimport QtQuick\nQtObject {{\n{body}\n}}')

    def test_tooltip_and_visibility_follow_battery_changes(self):
        with tempfile.TemporaryDirectory(prefix='battery-') as directory:
            root = Path(directory)
            self.singleton(root, 'Commons/BarWidgetRegistry.qml', '''
property var widgetMetadata: ({Battery: {displayMode: "graphic", hideIfNotDetected: false, hideIfIdle: false, deviceNativePath: "BAT0"}})''')
            self.singleton(root, 'Commons/Settings.qml', 'function getBarWidgetsForScreen(screen) { return {}; }')
            self.singleton(root, 'Commons/I18n.qml', 'function tr(key) { return key; }')
            self.singleton(root, 'Services/UI/PanelService.qml', 'function getPanel(name, screen) { return null; }')
            self.singleton(root, 'Services/Hardware/BatteryService.qml', '''
property QtObject internal: QtObject { property int percentage: 40; property bool isLaptopBattery: true; property bool healthSupported: false }
property QtObject external: QtObject { property int percentage: 30 }
property var laptopBatteries: [internal]
property var bluetoothBatteries: [external]
function findDevice(path) { return internal; }
function isDeviceReady(device) { return !!device; }
function isDevicePresent(device) { return !!device; }
function getPercentage(device) { return device.percentage; }
function isCharging(device) { return false; }
property bool charged: false
function isCharged(device) { return charged; }
function isPluggedIn(device) { return false; }
function isUnderpowered(device) { return false; }
function isLowBattery(device) { return false; }
function isCriticalBattery(device) { return false; }
function getTimeRemainingText(device) { return ""; }
function getRateText(device) { return ""; }
function getDeviceName(device) { return "Bluetooth mouse"; }
function getIcon(...args) { return ""; }''')
            self.write(root, 'Widgets/NBattery.qml', '''import QtQuick
Item {
  property real baseSize
  property bool showPercentageText
  property bool vertical
  property real percentage
  property bool ready
  property bool charging
  property bool pluggedIn
  property bool charged
  property bool low
  property bool critical
  property color baseColor
  property color textColor
}
''')
            self.write(root, 'Modules/Bar/Extras/BarPill.qml', '''import QtQuick
Item {
  property var tooltipApi
  property var barLayout
  property var screen
  property bool oppositeDirection
  property string icon
  property string text
  property string suffix
  property bool autoHide
  property bool forceOpen
  property bool forceClose
  property color customBackgroundColor
  property color customTextIconColor
  property var tooltipText
  signal clicked()
  signal rightClicked()
}
''')
            self.write(root, 'Modules/Bar/Widgets/FixtureHover.qml', '''import QtQuick
Item {
  objectName: "fixture-hover"
  property bool containsMouse
  property bool hoverEnabled
  property int acceptedButtons
  property int cursorShape
  signal entered()
  signal exited()
  signal clicked(var mouse)
}
''')
            widget = (ROOT / 'Modules/Bar/Widgets/Battery.qml').read_text()
            self.write(root, 'Modules/Bar/Widgets/Battery.qml',
                       widget.replace('import qs.Services.Networking\n', '').replace('MouseArea {', 'FixtureHover {'))
            helper = ROOT / 'Helpers/BatteryVisibility.js'
            if helper.exists():
                self.write(root, 'Helpers/BatteryVisibility.js', helper.read_text())
            self.write(root, 'shell.qml', SHELL)
            result = subprocess.run(['qs', '--no-color', '-p', str(root / 'shell.qml')],
                                    env=dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen'),
                                    capture_output=True, text=True, timeout=15)
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertIn('PASS battery tooltip events', output)


if __name__ == '__main__':
    unittest.main()
