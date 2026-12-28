import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Connections
import qs.Services.Networking
import qs.Widgets

// Shows prompts in the Settings overlay without a helper: a prompt that is still set was not answered.
ShellRoot {
  id: root
  readonly property var prompt: BluetoothService.pairingPrompt
  property var steps: [oldPin, oldClick, placement]
  property bool busy: false

  function ask(id, kind) {
    BluetoothService.pairingPrompt = {
      id: id,
      kind: kind,
      code: "",
      entered: 0,
      service: "",
      deviceName: "Test Keyboard"
    };
  }

  function check(what, passed) {
    if (!passed)
      throw new Error(what);
  }

  function find(item, matches) {
    if (!item.visible)
      return null;
    if (matches(item))
      return item;
    for (const child of item.children) {
      const found = find(child, matches);
      if (found)
        return found;
    }
    return null;
  }

  function button(label) {
    return find(tab, item => item.text === I18n.tr(label) && typeof item.activate === "function");
  }

  function click(item) {
    input.mouseClick(item, item.width / 2, item.height / 2, Qt.LeftButton, Qt.NoModifier, -1);
  }

  // 0 is the top of the tab, 1 the bottom.
  function scrollTo(place) {
    const view = scroll.contentItem;
    view.contentY = (view.contentHeight - view.height) * place;
  }

  // Each step returns false until the overlay is ready for its next action.
  function oldPin() {
    if (!prompt)
      ask(1, "pin");
    const field = window.focusItem;
    if (field?.placeholderText !== "123456")
      return false;
    field.text = "0123";
    ask(2, "pin");
    input.keyClick(Qt.Key_Return, Qt.NoModifier, -1);
    check("The PIN of the previous prompt answered this one", prompt?.id === 2);
    BluetoothService.pairingPrompt = null;
    return true;
  }

  function oldClick() {
    if (!prompt) {
      scrollTo(0.5);
      ask(3, "confirm");
    }
    if (prompt.id === 3) {
      if (window.focusItem?.text !== I18n.tr("common.cancel"))
        return false;
      const confirm = button("common.confirm");
      ask(4, "service");
      click(confirm);
      check("A click on the previous prompt accepted this one", prompt?.id === 4);
      return false;
    }
    // Later clicks do count.
    click(button("common.confirm"));
    return prompt === null;
  }

  function placement() {
    if (!prompt) {
      scrollTo(1);
      ask(5, "authorize");
    }
    if (window.focusItem?.text !== I18n.tr("common.cancel"))
      return false;
    for (const place of [1, 0]) {
      scrollTo(place);
      for (const label of ["common.cancel", "common.confirm"]) {
        const item = button(label);
        const top = item.mapToItem(scroll, 0, 0).y;
        check(`${label} is out of view at ${top} when scrolled to ${place}`, top >= 0 && top + item.height <= scroll.height);
      }
    }
    return true;
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      // Synthetic input runs the event loop, so this can fire again half way through a step.
      if (root.busy)
        return;
      root.busy = true;
      try {
        if (root.steps[0]())
          root.steps.shift();
        if (root.steps.length === 0) {
          console.info("BLUETOOTH_PAIRING_OVERLAY: PASS");
          Qt.quit();
        }
      } catch (error) {
        console.error(error.stack, String(error));
        Qt.quit();
      } finally {
        root.busy = false;
      }
    }
  }

  FloatingWindow {
    id: window
    readonly property var focusItem: content.Window.activeFocusItem
    title: "Bluetooth Pairing Overlay Test"
    implicitWidth: 900
    implicitHeight: 600
    Item {
      id: content
      anchors.fill: parent
      NScrollView {
        id: scroll
        anchors.fill: parent
        // As tall as a tab with a long device list.
        Item {
          width: scroll.availableWidth
          implicitHeight: 3000
          BluetoothSubTab {
            id: tab
            anchors.fill: parent
          }
        }
      }
      TestEvent {
        id: input
      }
    }
  }
}
