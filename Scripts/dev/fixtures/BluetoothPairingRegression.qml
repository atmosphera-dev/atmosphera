import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Connections
import qs.Services.Networking

// Answers a real pairing helper with the keyboard, through the Settings overlay.
ShellRoot {
  id: root
  readonly property bool enterOnly: Quickshell.env("BLUEZ_QML_CASE") === "qml-enter"
  readonly property var prompt: BluetoothService.pairingPrompt
  property var seen: []
  property bool answering: false

  function texts(item, found) {
    if (!item.visible)
      return found;
    if (typeof item.text === "string")
      found.push(item.text);
    for (const child of item.children)
      texts(child, found);
    return found;
  }

  function expectShown(...expected) {
    const shown = texts(tab, []);
    for (const text of expected) {
      if (!shown.includes(text))
        throw new Error("The overlay does not show the expected text for " + prompt.kind);
    }
    if (texts(lists, []).includes(I18n.tr("common.cancel")))
      throw new Error("The list-only view shows the overlay");
  }

  function focused(label) {
    return window.focusItem?.text === I18n.tr(label);
  }

  function type(code) {
    for (const digit of code)
      input.keyClickChar(digit, Qt.NoModifier, -1);
    input.keyClick(Qt.Key_Return, Qt.NoModifier, -1);
  }

  // Each answer waits for the overlay to hand the focus to the expected control.
  function answer() {
    switch (prompt?.kind) {
    case "confirm":
      if (!focused("common.cancel") && !focused("common.confirm"))
        return;
      expectShown("Test Keyboard", "100200", I18n.tr("panels.connections.pairing-check-code"));
      if (focused("common.cancel") && !enterOnly) {
        input.keyClick(Qt.Key_Tab, Qt.NoModifier, -1);
        return;
      }
      break;
    case "pin":
    case "passkey":
      if (!window.focusItem || window.focusItem.placeholderText !== "123456")
        return;
      expectShown(I18n.tr("panels.connections.pin-instructions"));
      seen.push(prompt.kind);
      type(prompt.kind === "pin" ? "0123" : "456789");
      return;
    case "display":
      if (!focused("common.cancel") || seen.includes("display") || prompt.entered !== 2)
        return;
      expectShown("Test Keyboard", "271828", I18n.tr("panels.connections.pairing-type-code"));
      if (texts(tab, []).includes(I18n.tr("common.confirm")))
        throw new Error("A displayed code can be confirmed");
      seen.push("display");
      console.info("BLUEZ_QML: DISPLAYED");
      return;
    default:
      return;
    }
    // A press right after the prompt opened does not count, so this repeats until one does.
    if (!seen.includes(prompt.kind))
      seen.push(prompt.kind);
    input.keyClick(Qt.Key_Return, Qt.NoModifier, -1);
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      // Each synthetic key runs the event loop, so this can fire again half way through a code.
      if (root.answering)
        return;
      root.answering = true;
      try {
        root.answer();
      } catch (error) {
        console.error(error.stack, String(error));
        Qt.quit();
      } finally {
        root.answering = false;
      }
    }
  }

  Connections {
    target: BluetoothService
    function on_PairingSuspendedChanged() {
      if (BluetoothService._pairingSuspended)
        return;
      const expected = root.enterOnly ? ["confirm"] : ["confirm", "pin", "passkey", "display"];
      if (JSON.stringify(root.seen) === JSON.stringify(expected) && root.prompt === null)
        console.info("BLUEZ_QML: PASS");
      Qt.quit();
    }
  }

  FloatingWindow {
    id: window
    readonly property var focusItem: content.Window.activeFocusItem
    title: "Bluetooth Pairing Test"
    implicitWidth: 900
    implicitHeight: 900
    Item {
      id: content
      anchors.fill: parent
      BluetoothSubTab {
        id: tab
        anchors.fill: parent
      }
      BluetoothSubTab {
        id: lists
        width: parent.width
        showOnlyLists: true
      }
      TestEvent {
        id: input
      }
    }
  }

  Component.onCompleted: {
    BluetoothService.pairWithBluetoothctl({
                                            address: "00:11:22:33:44:55",
                                            name: "Test Keyboard"
                                          });
  }
}
