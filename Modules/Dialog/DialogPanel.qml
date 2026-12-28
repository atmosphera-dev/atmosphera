import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import "../../Helpers/DialogFields.js" as DialogFields
import qs.Commons
import qs.Services.UI
import qs.Widgets

PanelWindow {
  id: root

  property int dialogType: -1
  property string dialogQuestion: ""
  property string dialogDefault: ""
  property bool responded: false
  property int presentationGeneration: 0
  // Identifies the open request, and is where its caller waits for the reply.
  property string replyPath: ""
  property var _surveyFields: []
  // One input per field position, as labels may repeat. Every survey gets a new list.
  property var _surveyInputs: []
  readonly property int _maxCardHeight: screen ? Math.round(screen.height * 0.75) : 600

  objectName: "dialogPanel-" + (screen?.name || "unknown")

  color: "#80000000"
  WlrLayershell.layer: WlrLayer.Overlay
  WlrLayershell.namespace: "atmosphera-dialog"
  WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
  WlrLayershell.exclusionMode: ExclusionMode.Ignore

  visible: false

  Component.onCompleted: {
    PanelService.registerPanel(root);
  }

  // initial: the default text, or the fields of a survey
  function showFor(type, question, initial, path) {
    const fields = type === 3 ? DialogFields.read(initial, Qt.atob) : [];
    if (!fields) {
      DialogService.replyEmpty(path, "Malformed survey fields");
      return;
    }
    // The caller of the dialog this one replaces is still waiting.
    if (path !== replyPath)
      leaveUnanswered();
    const defaultText = type === 3 ? "" : initial || "";
    presentationGeneration++;
    dialogType = type;
    dialogQuestion = question;
    dialogDefault = defaultText;
    replyPath = path;
    responded = false;
    _surveyInputs = [];
    _surveyFields = fields;

    if (inputField)
      inputField.text = defaultText;
    releaseButtons();

    if (screen) {
      width = screen.width;
      height = screen.height;
    }

    visible = true;
    focusTimer.restart();
  }

  Timer {
    id: focusTimer
    interval: 0
    property int generation: -1
    onRunningChanged: {
      if (running)
        generation = root.presentationGeneration;
    }
    onTriggered: {
      if (generation === root.presentationGeneration)
        root._focusInput();
    }
  }

  function _focusInput() {
    if (!root.visible)
      return;
    if (root.dialogType === 2 && inputField && inputField.inputItem)
      inputField.inputItem.forceActiveFocus();
    else if (root.dialogType === 3) {
      const first = root._surveyInputs[0];
      if (first && first.inputItem)
        first.inputItem.forceActiveFocus();
    }
  }

  // The button that Return presses: the one with the focus, else OK.
  function returnButton(buttons, fallback) {
    return buttons.find(button => button.activeFocus) ?? fallback;
  }

  // The panel is reused, so a button can still have the focus from the last dialog.
  function releaseButtons() {
    cancelBtn.focus = false;
    okBtn.focus = false;
  }

  function _registerInput(index, input) {
    _surveyInputs[index] = input;
  }

  function _surveyReply() {
    return DialogFields.reply(_surveyFields, _surveyFields.map((field, index) => _surveyInputs[index] ? _surveyInputs[index].text : ""));
  }

  function writeReply(text) {
    if (!replyPath)
      return;
    DialogService.sendReply(replyPath, text);
    replyPath = "";
  }

  // The dialog goes and nobody answered or cancelled it.
  function leaveUnanswered() {
    if (!replyPath)
      return;
    DialogService.replyEmpty(replyPath, "Dialog closed without an answer");
    replyPath = "";
  }

  // Cancelled by the user or the caller.
  function dismiss() {
    writeReply("");
    visible = false;
  }

  // Only the request that is open here: a late cancel must not close the dialog
  // that replaced it.
  function cancelRequest(path) {
    if (path && path === replyPath)
      dismiss();
  }

  Connections {
    target: DialogService
    function onCancelRequested(replyPath) {
      root.cancelRequest(replyPath);
    }
  }

  // The caller of an open dialog is still waiting when the panel goes.
  Component.onDestruction: leaveUnanswered()

  onVisibleChanged: {
    presentationGeneration++;
    // Also closed by the compositor, as when its monitor goes.
    if (!visible && !responded)
      leaveUnanswered();
  }

  NScopedShortcut {
    scope: root.contentItem
    sequence: "Return"
    onActivated: root.returnButton([cancelBtn, okBtn], okBtn).clicked()
  }

  NScopedShortcut {
    scope: root.contentItem
    sequence: "Escape"
    onActivated: root.dismiss()
  }

  // Background click = dismiss (cancel)
  MouseArea {
    anchors.fill: parent
    z: 0
    onClicked: root.dismiss()
  }

  // Dialog card
  Item {
    width: 420
    height: root.dialogType === 3 ? Math.min(root._maxCardHeight, Math.max(220, root._surveyFields.length * 60 + 140)) : 220
    anchors.centerIn: parent
    z: 1

    // Blocks background clicks from reaching bgDismiss
    MouseArea {
      anchors.fill: parent
    }

    Rectangle {
      anchors.fill: parent
      color: AtmoColor.mSurface
      radius: Style.radiusS
      border.color: AtmoColor.mOutline
      border.width: Style.borderS

      ColumnLayout {
        anchors.fill: parent
        anchors.margins: Style.marginL
        spacing: Style.marginM

        // The question comes from an outside caller (IPC): light markup,
        // images through the shared owner.
        NImageText {
          text: root.dialogQuestion
          format: "styled"
          wrapMode: Text.WordWrap
          Layout.fillWidth: true
          color: AtmoColor.mOnSurface
          pointSize: Style.fontSizeL
          applyUiScale: false
        }

        FocusScope {
          Layout.fillWidth: true
          visible: root.dialogType === 2

          NTextInput {
            id: inputField
            anchors.fill: parent
            text: root.dialogDefault
            onAccepted: okBtn.clicked()
          }
        }

        // Survey fields
        ScrollView {
          Layout.fillWidth: true
          Layout.fillHeight: root.dialogType === 3
          visible: root.dialogType === 3
          clip: true
          ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

          ColumnLayout {
            width: parent.width
            spacing: Style.marginXS

            Repeater {
              model: root._surveyFields

              delegate: ColumnLayout {
                required property var modelData
                required property int index
                Layout.fillWidth: true
                spacing: 2

                Text {
                  textFormat: Text.PlainText
                  text: modelData.label || ""
                  color: AtmoColor.mOnSurfaceVariant
                  font.pointSize: Style.fontSizeXS
                  font.weight: Style.fontWeightMedium
                }

                NTextInput {
                  id: fieldInput
                  Layout.fillWidth: true
                  text: modelData.default || ""
                  Component.onCompleted: root._registerInput(index, fieldInput)
                }
              }
            }
          }
        }

        Item {
          Layout.fillHeight: root.dialogType !== 3
        }

        RowLayout {
          spacing: Style.marginM
          Layout.alignment: Qt.AlignRight

          NButton {
            id: cancelBtn
            text: "Cancel"
            keyboardAccessible: true
            visible: root.dialogType !== 0
            outlined: true
            onClicked: root.dismiss()
          }

          NButton {
            id: okBtn
            text: "OK"
            keyboardAccessible: true
            focusBorderColor: AtmoColor.mOnPrimary
            icon: root.dialogType === 1 ? "check" : ""
            onClicked: {
              root.responded = true;
              var v = "";
              if (root.dialogType === 2) {
                v = inputField.text;
              } else if (root.dialogType === 3) {
                v = root._surveyReply();
              } else if (root.dialogType === 1) {
                v = "true";
              }
              root.writeReply(v);
              root.visible = false;
            }
          }
        }
      }
    }
  }
}
