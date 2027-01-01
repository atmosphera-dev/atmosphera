import QtQuick
import QtQuick.Layouts
import "../Helpers/BindingsStatus.js" as BindingsStatus
import qs.Commons

// What is going on with the keyboard shortcuts, in plain words. Empty if all is well.
ColumnLayout {
  id: root
  property var queueStatus: ({
                               "state": "Idle"
                             })
  property string reason: ""
  property bool slow: false
  // Shows "Try again" below the text, if set
  property var retry: null
  readonly property string message: BindingsStatus.message(root.queueStatus, root.slow)
  readonly property bool failed: root.queueStatus.state === "Stopped"
  spacing: Style.marginS
  visible: root.message !== ""

  NText {
    Layout.fillWidth: true
    wrapMode: Text.WordWrap
    pointSize: Style.fontSizeM
    color: root.failed ? AtmoColor.mError : AtmoColor.mOnSurface
    text: root.message ? I18n.tr(root.message) : ""
  }
  NText {
    Layout.fillWidth: true
    visible: text !== ""
    wrapMode: Text.Wrap
    maximumLineCount: 4
    pointSize: Style.fontSizeS
    color: AtmoColor.mOnSurfaceVariant
    text: (root.failed ? [root.reason, root.queueStatus.choiceWaits ? I18n.tr("bindings.status.waiting") : ""] : []).filter(line => line).join("\n")
  }
  NButton {
    objectName: "bindingsQueueRetry"
    visible: typeof root.retry === "function" && (root.failed || root.queueStatus.state === "Idle")
    text: I18n.tr("common.try-again")
    onClicked: root.retry()
  }
}
