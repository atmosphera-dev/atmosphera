import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Modules.FileChooser
import qs.Modules.Panels.Settings.Tabs.Hooks
import qs.Modules.Panels.Settings.Tabs.Notifications
import qs.Widgets

ShellRoot {
  id: root
  property int buttonClicks: 0
  property int boxToggles: 0
  property int disabledToggles: 0
  property int discarded: 0
  property int savedHooks: 0
  property var slowAnswers: []
  property bool cancelFirst: false
  readonly property var activationKeys: [Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter]

  Window {
    width: 900
    height: 900
    visible: true

    Column {
      width: 600
      spacing: 20
      ToastSubTab {
        id: toasts
        width: 600
      }
      NCheckbox {
        id: disabledBox
        width: 600
        enabled: false
        label: "disabled"
        onToggled: root.disabledToggles++
      }
      ChooserCheckBox {
        id: chooserBox
        label: "chooser"
        onToggled: value => {
          root.boxToggles++;
          checked = value;
        }
      }
      ChooserButton {
        id: chooserButton
        text: "Open"
        primary: true
        onClicked: root.buttonClicks++
      }
      ChooserButton {
        id: iconButton
        icon: Icon.close
        tooltipText: "Close it"
      }
    }

    // Opens slowly, so keys and clicks arrive before it is open.
    NSettingsDiscardDialog {
      id: slowQuestion
      enter: Transition {
        PauseAnimation {
          duration: 1000
        }
      }
      onDiscard: {
        root.slowAnswers = root.slowAnswers.concat("discard");
        close();
      }
      onKeepEditing: {
        root.slowAnswers = root.slowAnswers.concat("keep");
        close();
      }
    }

    HookEditPopup {
      id: hook
      onSaved: root.savedHooks++
    }

    SharedControlSteps {
      id: steps
      anchors.fill: parent
      readonly property Item toastBox: toasts.children[0]
      readonly property Item hookInput: all(hook.contentItem, item => item.inputItem !== undefined)[0]

      function focusAndPress(item, keys) {
        item.forceActiveFocus();
        keys.forEach(code => key(code));
      }
      function editHook() {
        hook.openEditor({
                          discard: () => {
                            root.discarded++;
                            return true;
                          }
                        }, "old");
        // Opening retires the previous editor through the same callback.
        root.discarded = 0;
        hook.setValue("new");
        hook.requestClose();
      }
      function slowButtons() {
        return all(slowQuestion.contentItem, item => item.keyboardAccessible === true);
      }
      function editorFocused() {
        let item = steps.Window.activeFocusItem;
        while (item && item !== hook.contentItem)
          item = item.parent;
        return !!item;
      }
      function editorKept() {
        return hook.visible && !hook.discardPending && root.discarded === 0 && hookInput.text === "new" && editorFocused();
      }

      Component.onCompleted: run([
                                   {
                                     name: "Space on a toast checkbox changes the setting",
                                     act: () => {
                                       Settings.data.notifications.enableMediaToast = false;
                                       focusAndPress(toastBox, [Qt.Key_Space]);
                                     },
                                     until: () => Settings.data.notifications.enableMediaToast === true && toastBox.checked
                                   },
                                   {
                                     name: "Return and Enter each change it once more",
                                     act: () => focusAndPress(toastBox, [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space]),
                                     until: () => Settings.data.notifications.enableMediaToast === false && !toastBox.checked
                                   },
                                   {
                                     name: "the accessible toggle changes the setting",
                                     act: () => toastBox.Accessible.toggleAction(),
                                     until: () => Settings.data.notifications.enableMediaToast === true
                                   },
                                   same("the checkbox describes itself", () => [toastBox.Accessible.role === Accessible.CheckBox, toastBox.Accessible.name === toastBox.label, toastBox.Accessible.checked], [true, true, true]),
                                   {
                                     name: "the pointer still toggles it",
                                     act: () => click(all(toastBox, item => item.containsMouse !== undefined).pop()),
                                     until: () => Settings.data.notifications.enableMediaToast === false
                                   },
                                   {
                                     name: "a disabled checkbox ignores keys and accessible actions",
                                     act: () => {
                                       focusAndPress(disabledBox, root.activationKeys);
                                       disabledBox.Accessible.toggleAction();
                                     },
                                     settle: 3,
                                     until: () => root.disabledToggles === 0 && !disabledBox.activeFocusOnTab
                                   },
                                   {
                                     name: "every activation key toggles the chooser checkbox once",
                                     act: () => focusAndPress(chooserBox, root.activationKeys),
                                     until: () => root.boxToggles === 3 && chooserBox.checked
                                   },
                                   same("the chooser checkbox has one focus stop", () => all(chooserBox, item => item.activeFocusOnTab).length, 0),
                                   {
                                     name: "every activation key clicks a chooser button once",
                                     act: () => focusAndPress(chooserButton, root.activationKeys),
                                     until: () => root.buttonClicks === 3
                                   },
                                   {
                                     name: "the accessible press clicks it once",
                                     act: () => chooserButton.Accessible.pressAction(),
                                     until: () => root.buttonClicks === 4
                                   },
                                   same("an icon button is named by its tooltip", () => iconButton.Accessible.name, "Close it"),
                                   {
                                     name: "Escape on the discard question keeps the edit",
                                     act: () => editHook(),
                                     until: () => hook.discardPending
                                   },
                                   {
                                     name: "the edit is still there after Escape",
                                     act: () => key(Qt.Key_Escape),
                                     until: () => editorKept()
                                   },
                                   {
                                     name: "Return answers with Cancel first",
                                     act: () => {
                                       hook.requestClose();
                                       key(Qt.Key_Return);
                                     },
                                     until: () => editorKept()
                                   },
                                   {
                                     name: "Tab moves to Discard and Return closes once",
                                     act: () => {
                                       hook.requestClose();
                                       key(Qt.Key_Tab);
                                       key(Qt.Key_Return);
                                     },
                                     until: () => !hook.visible && root.discarded === 1 && root.savedHooks === 0
                                   },
                                   {
                                     name: "a reopened question starts on Cancel again",
                                     act: () => {
                                       editHook();
                                       key(Qt.Key_Space);
                                     },
                                     until: () => editorKept()
                                   },
                                   {
                                     name: "Discard answers a question that is open",
                                     act: () => slowQuestion.open(),
                                     until: () => {
                                       if (slowQuestion.opened && root.slowAnswers.length === 0) {
                                         key(Qt.Key_Tab);
                                         key(Qt.Key_Return);
                                       }
                                       return !slowQuestion.visible && root.slowAnswers.join() === "discard";
                                     }
                                   },
                                   {
                                     name: "asked again, keys and clicks decide nothing while it opens",
                                     act: () => {
                                       slowQuestion.open();
                                       root.cancelFirst = !slowQuestion.opened && slowButtons()[0].activeFocus;
                                       root.activationKeys.concat(Qt.Key_Escape).forEach(code => key(code));
                                       click(slowButtons()[1]);
                                       if (root.slowAnswers.length !== 1)
                                         throw new Error("answered " + root.slowAnswers.slice(1).join());
                                     },
                                     until: () => slowQuestion.opened && root.slowAnswers.join() === "discard"
                                   },
                                   {
                                     name: "Cancel had the focus from the start",
                                     until: () => root.cancelFirst
                                   },
                                   {
                                     name: "once open, Return keeps the edit",
                                     act: () => key(Qt.Key_Return),
                                     until: () => !slowQuestion.visible && root.slowAnswers.join() === "discard,keep"
                                   }
                                 ])
    }
  }
}
