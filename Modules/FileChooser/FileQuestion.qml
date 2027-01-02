import QtQuick
import QtQuick.Layouts
import "FileQuestionState.js" as QuestionState
import qs.Commons
import qs.Services.Files
import qs.Widgets

// One presentation for questions. Callers supply data and handle the answers;
// this component owns only its checkbox and modal focus.
ChooserFocusScope {
  id: root
  property string title: ""
  property string description: ""
  property var items: []
  property string safeLabel: I18n.tr("common.cancel")
  property string confirmLabel: ""
  property bool canConfirm: true
  property string applyAllLabel: ""
  property string questionIdentity: ""
  property Item returnFocus: null
  property Item safeFocusTarget: null
  property bool focusHistoryActive: true
  property Item _previousFocus: null
  property bool _applyAll: false
  readonly property var shown: QuestionState.summary(items)
  signal safeAnswer
  signal confirmed(bool applyAll)
  Accessible.role: Accessible.Dialog
  Accessible.name: title
  Accessible.description: description + "\n" + items.map(item => item.path).join("\n")
  onQuestionIdentityChanged: _applyAll = false
  onVisibleChanged: if (visible)
                      _applyAll = false

  function rememberFocus() {
    if (visible || !focusHistoryActive || !root.Window.window)
      return;
    var item = root.Window.window.activeFocusItem, owner = item;
    while (owner && owner !== root)
      owner = owner.parent;
    if (item && !owner && item.activeFocusOnTab && item.visible && item.enabled)
      _previousFocus = item;
  }
  function focusQuestion() {
    if (visible)
      safeButton.forceActiveFocus();
  }
  function controlGeometry(target) {
    if (!visible)
      return [];
    return [safeButton, confirmButton, applyAll].filter(item => item.visible).map(item => {
      var rect = item.mapToItem(target, 0, 0, item.width, item.height);
      return {
        name: item.Accessible.name,
        x: rect.x,
        y: rect.y,
        width: rect.width,
        height: rect.height
      };
    });
  }
  function snapshot(target) {
    var frame = card.mapToItem(target, 0, 0, card.width, card.height);
    return {
      title: title,
      description: description,
      titleLines: questionTitle.lineCount,
      titleTruncated: questionTitle.truncated,
      items: shown.items.map(item => ({
        path: item.path,
        name: item.name,
        details: QuestionState.details(item, FileTypes.formatSize, FileTypes.formatDate)
      })),
    remaining: shown.remaining,
    applyAll: _applyAll,
    controls: controlGeometry(target),
    frame: {
    x: frame.x,
    y: frame.y,
    width: frame.width,
    height: frame.height
  },
    veilOpacity: veil.color.a
  };
  }
    Connections {
    target: root.Window.window
    function onActiveFocusItemChanged() {
    root.rememberFocus();
  }
  }
    Component.onCompleted: rememberFocus()
    NInputGuard {
    target: root
    focusTarget: safeButton
    focusOwner: root.safeFocusTarget || root._previousFocus || root.returnFocus
    focusOnActivation: true
  }
    NScopedShortcut {
    scope: root
    sequence: "Escape"
    onActivated: root.safeAnswer()
  }
    Rectangle {
    id: veil
    objectName: "questionVeil"
    anchors.fill: parent
    color: Qt.alpha(AtmoColor.mSurface, 0.55)
    radius: Style.radiusL
  }
    MouseArea {
    anchors.fill: parent
  }
    Rectangle {
    id: card
    objectName: "questionCard"
    anchors.centerIn: parent
    width: Math.min(parent.width - Style.margin2XL, 480 * Style.uiScaleRatio)
    implicitHeight: content.implicitHeight + Style.marginL * 2
    height: implicitHeight
    color: AtmoColor.mSurfaceVariant
    radius: Style.radiusM
    border.width: Style.borderS
    border.color: AtmoColor.mOutline
    ColumnLayout {
    id: content
    anchors.fill: parent
    anchors.margins: Style.marginL
    spacing: Style.marginL
    NText {
    id: questionTitle
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    text: root.title
    pointSize: Style.fontSizeL
    font.weight: Style.fontWeightSemiBold
    wrapMode: Text.WrapAnywhere
    maximumLineCount: 2
    elide: Text.ElideRight
  }
    NText {
    Layout.fillWidth: true
    text: root.description
    wrapMode: Text.Wrap
    Accessible.name: text
  }
    Rectangle {
    Layout.fillWidth: true
    implicitHeight: files.implicitHeight + Style.marginM * 2
    color: AtmoColor.mSurface
    radius: Style.radiusS
    ColumnLayout {
    id: files
    anchors.fill: parent
    anchors.margins: Style.marginM
    spacing: Style.marginM
    Repeater {
    model: root.shown.items
    delegate: RowLayout {
    required property var modelData
    Layout.fillWidth: true
    spacing: Style.marginM
    FileEntryArtwork {
    Layout.preferredWidth: Style.baseWidgetSize * 2
    Layout.preferredHeight: Style.baseWidgetSize * 1.25
    name: modelData.name
    path: modelData.path
    directory: modelData.directory === true
    modified: modelData.modified
    descriptor: FileTypes.artwork(name, directory, directory ? path : "")
    thumbnailActive: root.visible
  }
    ColumnLayout {
    Layout.fillWidth: true
    spacing: Style.marginXS
    NText {
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    text: modelData.name
    elide: Text.ElideMiddle
  }
    NText {
    Layout.fillWidth: true
    text: QuestionState.details(modelData, FileTypes.formatSize, FileTypes.formatDate)
    visible: text !== ""
    pointSize: Style.fontSizeS
  }
  }
  }
  }
    NText {
    Layout.fillWidth: true
    visible: root.shown.remaining > 0
    text: I18n.trp("widgets.file-picker.more-items", root.shown.remaining)
    pointSize: Style.fontSizeS
  }
  }
  }
    ChooserCheckBox {
    id: applyAll
    Layout.fillWidth: true
    visible: root.applyAllLabel !== ""
    label: root.applyAllLabel
    checked: root._applyAll
    onToggled: value => root._applyAll = value
  }
    RowLayout {
    Layout.alignment: Qt.AlignRight
    spacing: Style.marginM
    ChooserButton {
    id: confirmButton
    text: root.confirmLabel
    visible: root.canConfirm
    onClicked: root.confirmed(root._applyAll)
  }
    ChooserButton {
    id: safeButton
    text: root.safeLabel
    primary: true
    onClicked: root.safeAnswer()
  }
  }
  }
  }
  }
