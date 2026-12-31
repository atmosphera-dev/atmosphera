import QtQuick
import QtQuick.Layouts
import qs.Commons

RowLayout {
  id: root
  property var tooltipApi: null
  required property var request
  property var editFilter: null
  property var createFolder: null
  property string homePath: ""
  readonly property bool editingText: pathField.inputItem.activeFocus || filterField.inputItem.activeFocus
  readonly property bool compactPath: crumbs.compact
  readonly property bool editing: pathField.visible
  readonly property var breadcrumbItems: crumbs.items.map(part => ({
    kind: part.kind,
    text: part.name,
    path: part.path
  }))
  readonly property bool dropdownValuesFit: viewOptions.valuesFit
  readonly property bool viewOptionsOpen: viewOptions.visible
  readonly property bool transientOpen: viewOptionsOpen || pathField.completionOpen || crumbs.menuOpen
  signal listingFocusRequested
  spacing: Style.marginXS

  function controlGeometry() {
    var controls = Array.from(children).filter(item => item.visible).map(item => ({
      x: item.x,
      y: item.y,
      width: item.width,
      height: item.height,
      iconOnly: item.iconOnly === true,
      name: item.Accessible.name || ""
    }));
    if (!editing) {
      var p = crumbs.mapToItem(root, 0, 0);
      controls = controls.concat(crumbs.controls().map(c => Object.assign({}, c, {
                                                                            x: c.x + p.x,
                                                                            y: c.y + p.y
                                                                          })));
    }
    return controls;
  }
  function pathState() {
    return {
      text: pathField.text,
      suggestions: pathField.suggestions,
      completionOpen: pathField.completionOpen,
      menuOpen: crumbs.menuOpen,
      menuEntries: crumbs.menuEntries,
      menuGeometry: crumbs.menuGeometry()
    };
  }
  function viewControls(target) {
    return viewOptions.geometry(target);
  }
  function dismissViewOptions() {
    viewOptions.dismiss();
  }
  function toggleViewOptions() {
    viewOptions.toggle();
  }
  function focusFilter(initial) {
    if (!editFilter)
      return;
    viewOptions.close();
    if (initial !== undefined)
      editFilter(request.browser.filterText + initial);
    filterField.inputItem.forceActiveFocus();
  }
  function editPath(initial) {
    viewOptions.close();
    pathField.visible = true;
    pathField.text = initial === undefined ? request.browser.currentPath : initial;
    pathField.inputItem.forceActiveFocus();
    if (initial === undefined)
      pathField.inputItem.selectAll();
  }
  function dismissTransient() {
    if (viewOptions.visible) {
      dismissViewOptions();
      return;
    }
    pathField.dismissCompletion();
    crumbs.dismissMenu();
  }
  function leavePathEditing() {
    dismissTransient();
    pathField.visible = false;
    listingFocusRequested();
  }
  function handleLocationEscape(event, dismiss) {
    const input = pathField.inputItem;
    if (event.key !== Qt.Key_Escape || event.modifiers !== Qt.NoModifier || !root.editing || !input.activeFocus || input.inputMethodComposing || input.preeditText.length > 0)
      return;
    event.accepted = true;
    if (!dismiss)
      return;
    if (pathField.completionOpen)
      pathField.dismissCompletion();
    else
      root.leavePathEditing();
  }
  // Reserve only the active location editor's Escape before host shortcuts.
  Keys.onShortcutOverride: event => root.handleLocationEscape(event, false)
  Keys.onPressed: event => root.handleLocationEscape(event, true)
  function breadcrumbGeometry() {
    return crumbs.geometry();
  }

  ChooserButton {
    icon: Icon.chevronLeft
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.back")
    visible: root.request.browser.canBack
    onClicked: root.request.browser.back()
  }
  ChooserButton {
    icon: Icon.chevronRight
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.forward")
    visible: root.request.browser.canForward
    onClicked: root.request.browser.forward()
  }
  ChooserButton {
    icon: Icon.filepickerHome
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.home-folder")
    visible: root.homePath !== ""
    onClicked: root.request.browser.navigate(root.homePath)
  }
  ChooserButton {
    icon: Icon.filepickerArrowUp
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.parent-folder")
    visible: root.request.browser.currentPath !== "" && root.request.browser.currentPath !== "/"
    onClicked: root.request.browser.up()
  }
  Item {
    Layout.fillWidth: true
    Layout.minimumWidth: crumbs.minimumWidth
    implicitHeight: Style.baseWidgetSize * 1.1 * Style.uiScaleRatio
    FileBreadcrumbs {
      id: crumbs
      tooltipApi: root.tooltipApi
      anchors.fill: parent
      visible: !root.editing
      browser: root.request.browser
      focusOwner: pathField.inputItem
      onEditRequested: root.editPath()
    }
    ChooserPathField {
      id: pathField
      anchors.fill: parent
      visible: false
      accessibleName: I18n.tr("widgets.file-picker.location")
      basePath: root.request.browser.currentPath
      showHidden: root.request.browser.showHidden
      directoriesOnly: true
      onAccepted: {
        dismissCompletion();
        root.request.submitPath(text, "location");
      }
    }
  }
  ChooserTextField {
    id: filterField
    visible: !!root.editFilter
    Layout.fillWidth: true
    Layout.minimumWidth: 110 * Style.uiScaleRatio
    Layout.preferredWidth: 180 * Style.uiScaleRatio
    Layout.maximumWidth: 220 * Style.uiScaleRatio
    icon: Icon.search
    accessibleName: I18n.tr("widgets.file-picker.filter-names")
    placeholderText: accessibleName
    text: root.request.browser.filterText
    onTextEdited: root.editFilter?.(text)
    onAccepted: root.listingFocusRequested()
  }
  ChooserButton {
    icon: ({
             type: "svg",
             source: Qt.resolvedUrl("folder-plus.svg")
           })
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.new-folder")
    visible: !!root.createFolder
    onClicked: root.createFolder?.()
  }
  ChooserButton {
    icon: Icon.filepickerRefresh
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.refresh")
    onClicked: root.request.browser.refresh()
  }
  ChooserButton {
    id: viewButton
    readonly property var layoutIcons: ({
                                          grid: Icon.filepickerLayoutGrid,
                                          compact: "columns-3",
                                          list: Icon.filepickerList
                                        })
    icon: layoutIcons[root.request.viewMode]
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.view")
    onClicked: root.toggleViewOptions()
    FileViewOptions {
      id: viewOptions
      parent: viewButton
      request: root.request
      tooltipApi: root.tooltipApi
      returnFocus: viewButton
      x: viewButton.width - width
      y: viewButton.height
    }
  }
}
