import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FileChooserLayout.js" as ChooserLayout
import qs.Commons

RowLayout {
  id: root
  property var tooltipApi: null
  property Item popupBounds: Overlay.overlay
  required property var request
  property var editFilter: null
  property var clearFilters: null
  property var createFolder: null
  property string homePath: ""
  property bool narrow: false
  property bool filterExpanded: false
  readonly property bool filterVisible: !!editFilter && ChooserLayout.filterFieldVisible(narrow, filterExpanded, request.browser.filterText, editing)
  readonly property real wideMinimumWidth: ChooserLayout.rowMinimum([navigation.Layout.minimumWidth, crumbs.minimumWidth, editFilter ? filterMinimumWidth : 0, tools.Layout.minimumWidth], spacing)
  readonly property real narrowMinimumWidth: narrowMeasure.Layout.minimumWidth
  readonly property real filterMinimumWidth: 110 * Style.uiScaleRatio
  readonly property bool editingText: pathField.inputItem.activeFocus || filterField.inputItem.activeFocus
  readonly property bool compactPath: crumbs.compact
  property bool editing: false
  readonly property var breadcrumbItems: crumbs.items.map(part => ({
    kind: part.kind,
    text: part.name,
    path: part.path
  }))
  readonly property bool dropdownValuesFit: viewOptions.valuesFit
  readonly property bool viewOptionsOpen: viewOptions.visible
  readonly property bool transientOpen: viewOptionsOpen || pathField.completionOpen || crumbs.menuOpen
  signal listingFocusRequested
  signal placesRequested
  property bool placesOpen: false
  readonly property alias placesAnchor: placesButton
  spacing: Style.marginXS

  function controlGeometry() {
    var controls = [placesButton, backButton, forwardButton, homeButton, pathSlot, filterField, filterButton, newFolderButton, viewButton].filter(item => item.visible).map(item => ({
      x: item.mapToItem(root, 0, 0).x,
      y: item.mapToItem(root, 0, 0).y,
      width: item.width,
      height: item.height,
      iconOnly: item.iconOnly === true,
      name: item.accessibleName || item.Accessible.name || ""
    }));
    if (pathSlot.visible && !editing) {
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
      selection: [pathField.inputItem.selectionStart, pathField.inputItem.selectionEnd],
      suggestions: pathField.suggestions,
      completionOpen: pathField.completionOpen,
      menuOpen: crumbs.menuOpen,
      menuEntries: crumbs.menuEntries,
      menuGeometry: crumbs.menuGeometry()
    };
  }
  function filterState() {
    return {
      text: filterField.text,
      selection: [filterField.inputItem.selectionStart, filterField.inputItem.selectionEnd],
      visible: filterVisible,
      focused: filterField.inputItem.activeFocus
    };
  }
  function viewControls(target) {
    return viewOptions.geometry(target);
  }
  function viewScrollState(target) {
    return viewOptions.scrollState(target);
  }
  function dismissViewOptions() {
    viewOptions.dismiss();
  }
  function toggleViewOptions() {
    viewOptions.toggle();
  }
  function navigateHome() {
    request.browser.navigate(homePath);
  }
  function focusFilter(initial) {
    if (!editFilter)
      return;
    viewOptions.close();
    editing = false;
    filterExpanded = true;
    if (initial !== undefined)
      editFilter(request.browser.filterText + initial);
    filterField.inputItem.forceActiveFocus();
  }
  function editPath(initial) {
    viewOptions.close();
    editing = true;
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
    editing = false;
    listingFocusRequested();
  }
  function updateFilterFocus() {
    if (filterField.inputItem.activeFocus)
      filterExpanded = true;
    else if (request.browser.filterText === "")
      filterExpanded = false;
  }
  function handleFilterEscape(event, dismiss) {
    const input = filterField.inputItem;
    if (!narrow || event.key !== Qt.Key_Escape || event.modifiers !== Qt.NoModifier || !input.activeFocus || input.inputMethodComposing || input.preeditText.length > 0)
      return false;
    event.accepted = true;
    if (dismiss) {
      if (clearFilters)
        clearFilters();
      else
        editFilter("");
      filterExpanded = false;
      filterButton.forceActiveFocus();
    }
    return true;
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
  Keys.onShortcutOverride: event => {
    if (!root.handleFilterEscape(event, false))
      root.handleLocationEscape(event, false);
  }
  Keys.onPressed: event => {
    if (!root.handleFilterEscape(event, true))
      root.handleLocationEscape(event, true);
  }
  function breadcrumbGeometry() {
    return crumbs.geometry();
  }

  ChooserButton {
    id: placesButton
    visible: root.narrow
    icon: "layout-sidebar"
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr(root.placesOpen ? "tooltips.collapse" : "tooltips.expand")
    onClicked: root.placesRequested()
  }
  function focusPlacesButton() {
    placesButton.forceActiveFocus();
  }
  RowLayout {
    id: navigation
    spacing: root.spacing
    visible: root.request.browser.canBack || root.request.browser.canForward || root.homePath !== ""
    ChooserButton {
      id: backButton
      icon: Icon.chevronLeft
      tooltipApi: root.tooltipApi
      tooltipText: I18n.tr("widgets.file-picker.back")
      visible: root.request.browser.canBack
      onClicked: root.request.browser.back()
    }
    ChooserButton {
      id: forwardButton
      icon: Icon.chevronRight
      tooltipApi: root.tooltipApi
      tooltipText: I18n.tr("widgets.file-picker.forward")
      visible: root.request.browser.canForward
      onClicked: root.request.browser.forward()
    }
    ChooserButton {
      id: homeButton
      icon: Icon.filepickerHome
      tooltipApi: root.tooltipApi
      tooltipText: I18n.tr("widgets.file-picker.home-folder")
      visible: root.homePath !== ""
      onClicked: root.navigateHome()
    }
  }
  Item {
    id: pathSlot
    visible: !root.narrow || !root.filterVisible
    Layout.fillWidth: true
    Layout.minimumWidth: crumbs.minimumWidth
    implicitHeight: crumbs.implicitHeight
    // A structural measurement of the alternate row, not the selected layout
    // or assigned widths. No controls or focus owners are duplicated.
    RowLayout {
      id: narrowMeasure
      visible: false
      spacing: root.spacing
      Item {
        Layout.minimumWidth: placesButton.implicitHeight
      }
      Item {
        visible: navigation.visible
        Layout.minimumWidth: navigation.Layout.minimumWidth
      }
      Item {
        Layout.minimumWidth: Math.max(crumbs.minimumWidth, root.editFilter ? root.filterMinimumWidth : 0)
      }
      Item {
        visible: !!root.editFilter
        Layout.minimumWidth: filterButton.implicitHeight
      }
      Item {
        Layout.minimumWidth: tools.Layout.minimumWidth
      }
    }
    FileBreadcrumbs {
      id: crumbs
      tooltipApi: root.tooltipApi
      popupBounds: root.popupBounds
      popupAnchor: root
      anchors.fill: parent
      visible: !root.editing
      browser: root.request.browser
      focusOwner: pathField.inputItem
      onEditRequested: root.editPath()
    }
    ChooserPathField {
      id: pathField
      anchors.fill: parent
      visible: root.editing
      accessibleName: I18n.tr("widgets.file-picker.location")
      basePath: root.request.browser.currentPath
      showHidden: root.request.browser.showHidden
      directoriesOnly: true
      completionBounds: root.popupBounds
      completionAnchor: root
      onAccepted: {
        dismissCompletion();
        root.request.submitPath(text, "location");
      }
    }
  }
  ChooserTextField {
    id: filterField
    visible: root.filterVisible
    Layout.fillWidth: root.narrow
    Layout.minimumWidth: root.filterMinimumWidth
    Layout.preferredWidth: 180 * Style.uiScaleRatio
    Layout.maximumWidth: root.narrow ? Infinity : 220 * Style.uiScaleRatio
    icon: Icon.search
    accessibleName: I18n.tr("widgets.file-picker.filter-names")
    placeholderText: accessibleName
    text: root.request.browser.filterText
    onTextEdited: root.editFilter?.(text)
    onAccepted: root.listingFocusRequested()
    Connections {
      target: filterField.inputItem
      function onActiveFocusChanged() {
        root.updateFilterFocus();
      }
    }
  }
  ChooserButton {
    id: filterButton
    visible: !!root.editFilter && root.narrow && !root.filterVisible
    icon: Icon.search
    tooltipApi: root.tooltipApi
    tooltipText: I18n.tr("widgets.file-picker.filter-names")
    onClicked: root.focusFilter()
    onVisibleChanged: if (!visible && activeFocus && !root.narrow)
                        root.focusFilter()
  }
  RowLayout {
    id: tools
    spacing: root.spacing
    ChooserButton {
      id: newFolderButton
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
        popupBounds: root.popupBounds
        anchorItem: root
        anchorPosition: Qt.point(viewButton.width - implicitWidth, viewButton.height)
      }
    }
  }
}
