import QtQuick
import QtQuick.Layouts
import "FileEmptyState.js" as EmptyState
import qs.Commons
import qs.Widgets

// Presentation only. The listing supplies the state and owns the action.
ColumnLayout {
  id: root
  required property string kind
  property string filter: ""
  property int hiddenCount: 0
  property bool foldersOnly: false
  property string unavailableName: ""
  property string unavailableReason: ""
  property string recoveryName: ""
  property bool canRecover: false
  property bool canClearFilter: false
  signal actionRequested
  function snapshot(target) {
    var frame = root.mapToItem(target, 0, 0, width, height);
    var action = actionButton.mapToItem(target, 0, 0, actionButton.width, actionButton.height);
    return {
      kind: kind,
      sentence: sentence,
      explanation: explanation.visible ? explanation.text : "",
      icon: {
        width: stateIcon.width,
        height: stateIcon.height,
        fileSize: stateIcon.fileSize
      },
      frame: {
        x: frame.x,
        y: frame.y,
        width: frame.width,
        height: frame.height
      },
      action: actionButton.visible ? {
                                       name: actionText,
                                       x: action.x,
                                       y: action.y,
                                       width: action.width,
                                       height: action.height
                                     } : null
    };
  }
  spacing: Style.marginL
  readonly property string sentence: kind === "unavailable" ? I18n.tr("widgets.file-picker.cant-open-folder", {
                                                                        folder: unavailableName
                                                                      }) : kind === "filtered" ? I18n.tr("widgets.file-picker.no-matches", {
                                                                                                           text: filter
                                                                                                         }) : I18n.tr(kind === "folders" || (kind === "hidden" && foldersOnly) ? "widgets.file-picker.no-folders" : "widgets.file-picker.empty-folder")
  readonly property string actionText: kind === "filtered" && canClearFilter ? I18n.tr("widgets.file-picker.clear-filter") : kind === "hidden" ? I18n.tr("widgets.file-picker.show-hidden") : kind === "unavailable" && canRecover ? I18n.tr("widgets.file-picker.back-to-folder", {
                                                                                                                                                                                                                                               folder: recoveryName
                                                                                                                                                                                                                                             }) : ""
  AtmoIcon {
    id: stateIcon
    Layout.alignment: Qt.AlignHCenter
    icon: root.kind === "filtered" ? Icon.search : root.kind === "unavailable" ? Icon.lock : Icon.filepickerFolder
    pointSize: Style.fontSizeXXXL
    color: AtmoColor.mOnSurfaceVariant
  }
  NText {
    Layout.alignment: Qt.AlignHCenter
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    horizontalAlignment: Text.AlignHCenter
    text: root.sentence
    wrapMode: Text.Wrap
    maximumLineCount: 2
    elide: Text.ElideRight
    pointSize: Style.fontSizeL
    Accessible.name: text
  }
  NText {
    id: explanation
    Layout.alignment: Qt.AlignHCenter
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    visible: root.kind === "hidden" || root.kind === "unavailable"
    horizontalAlignment: Text.AlignHCenter
    wrapMode: Text.Wrap
    text: root.kind === "unavailable" ? EmptyState.reasonSentence(root.unavailableReason) : I18n.trp("widgets.file-picker.hidden-count", root.hiddenCount)
    color: AtmoColor.mOnSurfaceVariant
    pointSize: Style.fontSizeS
  }
  ChooserButton {
    id: actionButton
    Layout.alignment: Qt.AlignHCenter
    visible: root.actionText !== ""
    text: root.actionText
    onClicked: root.actionRequested()
  }
}
