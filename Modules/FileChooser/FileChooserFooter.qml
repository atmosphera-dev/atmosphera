import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FileChooserLayout.js" as ChooserLayout
import qs.Commons
import qs.Services.Files
import qs.Widgets

GridLayout {
  id: root
  property var tooltipApi: null
  required property var request
  property Item completionBounds: null
  property bool narrow: false
  readonly property bool folderMode: request.folderMode
  readonly property bool nameFocused: nameField.inputItem.activeFocus
  readonly property var nameFocusTarget: nameField.inputItem
  readonly property var nameSelection: [nameField.inputItem.selectionStart, nameField.inputItem.selectionEnd]
  readonly property bool completionOpen: nameField.completionOpen
  readonly property bool selectionCountVisible: request.method === "open" && !folderMode && summary.count > 0
  readonly property var summary: selectedSummary()
  readonly property bool dropdownValuesFit: !filterMenu.visible || !filterMenu.valueElided
  readonly property real rowHeight: Math.max(nameField.fieldHeight, filterMenu.implicitHeight, autoExtension.implicitHeight, cancelButton.implicitHeight, acceptButton.implicitHeight)
  Layout.fillHeight: false
  columns: narrow ? 1 : 2
  columnSpacing: Style.marginM
  rowSpacing: Style.marginM
  readonly property real narrowMinimumWidth: Math.max(nameGroup.Layout.minimumWidth, actionGroup.Layout.minimumWidth)

  function selectedSummary() {
    void request.browser.listingRevision;
    return ChooserLayout.selectionSummary(request.selection.selectedPaths.map(path => request.browser.entry(request.browser.indexOfPath(path))));
  }
  function focusName() {
    nameField.inputItem.forceActiveFocus();
    if (request.method === "save") {
      var dot = request.saveName.lastIndexOf(".");
      nameField.inputItem.select(0, dot > 0 ? dot : request.saveName.length);
    }
  }
  function dismissCompletion() {
    nameField.dismissCompletion();
  }
  function nameState(relativeTo) {
    return {
      text: nameField.text,
      suggestions: nameField.suggestions,
      completionOpen: nameField.completionOpen,
      completionRows: nameField.completionGeometry(relativeTo),
      field: nameField.fieldGeometry(relativeTo),
      summary: selectionCountVisible ? selectionText() : "",
      filter: request.method === "save"
    };
  }
  function selectionText() {
    var text = I18n.trp("widgets.file-picker.selected-file", summary.count);
    return summary.bytes === null ? text : I18n.tr("widgets.file-picker.selection-size", {
                                                     count: text,
                                                     size: FileTypes.formatSize(summary.bytes)
                                                   });
  }
  function controlGeometry() {
    return [nameLabel, nameField, filterMenu, autoExtension, cancelButton, acceptButton].filter(control => control.visible).map(control => ({
      name: control === nameLabel ? "name-label" : control.Accessible.name || nameField.accessibleName,
      x: control.mapToItem(root, 0, 0).x,
      y: control.mapToItem(root, 0, 0).y,
      width: control.width,
      height: control.height,
      center: control.mapToItem(root, 0, control.height / 2).y
    }));
  }
    function labelState() {
    return {
    type: filterMenu.currentText,
    typeElided: filterMenu.valueElided,
    extension: autoExtension.label,
    extensionElided: autoExtension.labelElided,
    accept: acceptButton.text,
    acceptElided: acceptButton.textElided,
    acceptVisible: acceptButton.visible && acceptButton.opacity > 0,
    acceptEnabled: acceptButton.enabled
  };
  }

    RowLayout {
    id: nameGroup
    Layout.fillWidth: true
    spacing: root.columnSpacing
    NText {
    id: nameLabel
    Layout.minimumWidth: 0
    Layout.maximumWidth: implicitWidth
    elide: Text.ElideRight
    Layout.minimumHeight: root.rowHeight
    Layout.maximumHeight: root.rowHeight
    verticalAlignment: Text.AlignVCenter
    text: I18n.tr(root.folderMode ? "widgets.file-picker.folder" : "widgets.file-picker.file-name")
  }
    ChooserPathField {
    id: nameField
    Layout.fillWidth: true
    Layout.minimumWidth: fieldHeight + trailingWidth
    Layout.preferredWidth: 160 * Style.uiScaleRatio + trailingWidth
    Layout.minimumHeight: root.rowHeight
    Layout.maximumHeight: root.rowHeight
    accessibleName: nameLabel.text
    text: root.request.method === "save" ? root.request.saveName : root.folderMode ? root.request.folderDisplayName : root.request.openDisplayName
    basePath: root.request.browser.currentPath
    nameFilter: root.request.currentFilter
    directoriesOnly: root.folderMode
    readOnly: root.request.method === "saveFiles"
    showHidden: root.request.browser.showHidden
    completionAbove: true
    completionBounds: root.completionBounds
    fontSize: Style.fontSizeM
    onTextEdited: root.request.method === "save" ? root.request.editSaveName(text) : root.request.editOpenName(text)
    onEditingStarted: root.request.beginNameEdit()
    onAccepted: {
    dismissCompletion();
    root.request.accept();
  }
    trailingContent: Component {
    RowLayout {
    spacing: 0
    NText {
    visible: root.selectionCountVisible
    text: root.selectionText()
    pointSize: Style.fontSizeS
    color: AtmoColor.mOnSurfaceVariant
  }
    ChooserButton {
    Layout.preferredWidth: nameField.fieldHeight
    Layout.preferredHeight: nameField.fieldHeight
    visible: root.request.method === "save"
    icon: Icon.filter
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.filter-by-name")
    Accessible.checkable: true
    Accessible.checked: root.request.saveFilterEnabled
    textColor: root.request.saveFilterEnabled ? AtmoColor.mPrimary : AtmoColor.mOnSurface
    onClicked: root.request.saveFilterEnabled = !root.request.saveFilterEnabled
  }
  }
  }
  }
  }
    RowLayout {
    id: actionGroup
    Layout.fillWidth: true
    Layout.maximumWidth: root.narrow ? Infinity : implicitWidth
    spacing: root.columnSpacing
    ChooserComboBox {
    id: filterMenu
    popupBounds: root.completionBounds ?? Overlay.overlay
    Layout.minimumHeight: root.rowHeight
    Layout.maximumHeight: root.rowHeight
    Layout.minimumWidth: implicitHeight
    // Extra width goes to these labels only after the accept label fits.
    Layout.preferredWidth: root.narrow ? 0 : implicitWidth
    Layout.fillWidth: true
    accessibleName: I18n.tr("widgets.file-picker.file-type")
    visible: !root.folderMode && (root.request.options.filters || []).length > 0
    minimumWidth: 120
    model: (root.request.options.filters || []).map((filter, index) => ({
    key: String(index),
    name: filter[0]
  }))
    currentKey: String((root.request.options.filters || []).findIndex(filter => JSON.stringify(filter) === JSON.stringify(root.request.currentFilter)))
    onSelected: key => root.request.currentFilter = root.request.options.filters[Number(key)]
  }
    ChooserCheckBox {
    id: autoExtension
    Layout.minimumWidth: root.rowHeight
    Layout.preferredWidth: root.narrow ? 0 : implicitWidth
    Layout.fillWidth: true
    Layout.minimumHeight: root.rowHeight
    Layout.maximumHeight: root.rowHeight
    visible: root.request.method === "save" && root.request.preferredSuffix !== ""
    accessibleName: I18n.tr("widgets.file-picker.auto-extension")
    label: accessibleName + " (." + root.request.preferredSuffix + ")"
    checked: root.request.autoExtension
    onToggled: value => root.request.autoExtension = value
  }
    Item {
    visible: root.narrow
    Layout.fillWidth: true
  }
    ChooserButton {
    id: cancelButton
    Layout.minimumHeight: root.rowHeight
    Layout.maximumHeight: root.rowHeight
    text: I18n.tr("common.cancel")
    onClicked: root.request.cancel()
  }
    ChooserButton {
    id: acceptButton
    elideText: true
    Layout.fillWidth: true
    Layout.maximumWidth: implicitWidth
    Layout.minimumWidth: root.rowHeight
    Layout.minimumHeight: root.rowHeight
    Layout.maximumHeight: root.rowHeight
    text: root.request.acceptLabel
    primary: true
    opacity: root.request.busy ? 0 : 1
    enabled: !root.request.busy
    onClicked: root.request.accept()
  }
  }
  }
