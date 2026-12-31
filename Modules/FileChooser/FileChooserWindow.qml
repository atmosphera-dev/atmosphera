import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import "../../Services/Files/FilePaths.js" as Paths
import "FileChooserLayout.js" as ChooserLayout
import "FileQuestionState.js" as QuestionState
import qs.Commons
import qs.Services.Files
import qs.Services.Plugins
import qs.Widgets

PanelWindow {
  id: root
  required property var request
  FileCallQueue {
    id: calls
  }
  PluginViewFeedback {
    id: feedback
    view: root.contentItem
    api: root
    screen: root.screen
    available: root.isTooltipAvailable()
  }
  function isTooltipAvailable(): bool {
    return visible && !request.settled;
  }
  readonly property var operations: request.browser.operations
  readonly property bool deleteConfirmOpen: operations.pendingDelete.length > 0
  function questionState() {
    return request.pendingReplace ? replaceOverlay.snapshot(root.contentItem) : deleteConfirmOpen ? deleteOverlay.snapshot(root.contentItem) : null;
  }
  function emptyState() {
    return listing.emptyStateSnapshot(panel);
  }
  function operationState() {
    var focused = root.contentItem.Window.activeFocusItem;
    return {
      busy: operations.busy,
      renaming: operations.renaming,
      renamePath: operations.renamePath,
      renameName: operations.renameName,
      renameError: operations.renameError,
      renameSelection: operations.renaming && focused && focused.selectionStart !== undefined ? [focused.selectionStart, focused.selectionEnd] : [],
      error: operations.errorText,
      pendingDelete: operations.pendingDelete,
      deleteButtons: deleteOverlay.controlGeometry(root.contentItem),
      menu: listing.contextState(root.contentItem)
    };
  }
  property real preferredPanelWidth: request.viewSettings.dialogWidth * Style.uiScaleRatio
  property real preferredPanelHeight: request.viewSettings.dialogHeight * Style.uiScaleRatio
  readonly property real titleRowHeight: header.implicitHeight
  function resizePanel(dx, dy) {
    var width = Math.max(minimumPanelSize.width, Math.min(panel.width + dx, root.width - Style.margin2XL));
    var height = Math.max(minimumPanelSize.height, Math.min(panel.height + dy, root.height - Style.margin2XL));
    request.viewSettings.setDialogSize(width / Style.uiScaleRatio, height / Style.uiScaleRatio);
    preferredPanelWidth = Qt.binding(() => request.viewSettings.dialogWidth * Style.uiScaleRatio);
    preferredPanelHeight = Qt.binding(() => request.viewSettings.dialogHeight * Style.uiScaleRatio);
  }
  function viewState() {
    var view = listing.viewState(panel), settings = request.viewSettings;
    var r = resizeGrip.mapToItem(panel, 0, 0, resizeGrip.width, resizeGrip.height);
    return Object.assign(view, {
                           dialogWidth: settings.dialogWidth,
                           dialogHeight: settings.dialogHeight,
                           preferences: settings.snapshot(),
                           resize: {
                             x: r.x,
                             y: r.y,
                             width: r.width,
                             height: r.height
                           },
                           optionsOpen: header.viewOptionsOpen,
                           controls: header.viewControls(panel)
                         });
  }
  readonly property size minimumPanelSize: Qt.size(Math.ceil(contentLayout.Layout.minimumWidth), Math.ceil(contentLayout.Layout.minimumHeight))
  readonly property var bottomGeometry: ({
                                           width: panel.width,
                                           bandHeight: appOptions.visible ? appOptions.height : 0,
                                           footer: footer.controlGeometry()
                                         })
  readonly property var preview: filePreview
  readonly property bool quickLookOpen: quickLook.opened
  readonly property bool pathEditing: header.editing
  function pathEntryState() {
    return {
      location: header.pathState(),
      name: footer.nameState(root.contentItem)
    };
  }
  readonly property bool textEntryFocused: footer.nameFocused || header.editingText || request.browser.creatingFolder || operations.renaming
  readonly property string announcementError: request.errorText || request.browser.errorText || request.browser.createFolderError || operations.renameError || operations.errorText || FilePlaces.errorText || FileVolumes.errorText
  onAnnouncementErrorChanged: if (visible && announcementError)
                                panel.Accessible.announce(announcementError, Accessible.Assertive)
  Timer {
    id: countAnnouncement
    interval: 300
    onTriggered: if (root.visible && root.request.browser.status === "ready")
                   panel.Accessible.announce(I18n.tr("widgets.file-picker.item-count", {
                                                       count: root.request.browser.count
                                                     }))
  }
  Connections {
    target: root.request.browser
    function onCountChanged() {
      countAnnouncement.restart();
    }
    function onStatusChanged() {
      if (root.request.browser.status === "loading")
        panel.Accessible.announce(I18n.tr("common.loading"));
      else
        countAnnouncement.restart();
    }
  }
  readonly property var breadcrumbText: header.breadcrumbItems.filter(part => part.kind === "segment").map(part => part.text)
  readonly property var previewRenderer: quickLook.renderer
  function previewState() {
    return quickLook.snapshot(panel);
  }
  readonly property var playbackState: quickLook.playbackState
  function transportGeometry() {
    return quickLook.transportGeometry();
  }
  readonly property var columnGeometry: listing.columnGeometry
  readonly property var nameSelection: footer.nameSelection
  readonly property bool selectionCountVisible: footer.selectionCountVisible
  readonly property int omittedItemCount: ChooserLayout.omittedItemCount(request.folderMode, request.browser.filtering, request.browser.excludedCount)
  readonly property var previewMotion: ({
                                          duration: Style.animationNormal,
                                          running: quickLook.expanding,
                                          geometry: quickLook.geometry
                                        })
  readonly property string focusedControl: panel.Window.window && panel.Window.window.activeFocusItem ? (panel.Window.window.activeFocusItem.Accessible.name || panel.Window.window.activeFocusItem.objectName || "unnamed") : ""
  readonly property string focusArea: footer.nameFocused ? "name" : header.editing ? "path" : listing.navigationFocused ? "listing" : quickLook.activeFocus ? "preview" : "control"
  anchors {
    top: true
    bottom: true
    left: true
    right: true
  }
  visible: !request.settled
  color: Qt.rgba(0, 0, 0, 0.35)
  WlrLayershell.namespace: "atmosphera-filechooser"
  WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
  WlrLayershell.layer: WlrLayer.Overlay
  WlrLayershell.exclusionMode: ExclusionMode.Ignore

  FilePreview {
    id: filePreview
    item: quickLook.opened ? listing.cursorItem : null
  }

  function focusListing() {
    listing.focusNavigation();
  }
  function createFolderFromView() {
    quickLook.updateContext("create");
    request.beginCreateFolder();
  }
  function scrollState() {
    return listing.scrollState();
  }
  function folderEditorState() {
    return listing.folderEditorState();
  }
  function recentRows() {
    return rail.recentRows();
  }
  function placesState() {
    return rail.snapshot(panel);
  }
  function iconState() {
    return listing.iconState();
  }
  function layoutGeometry() {
    function rect(item) {
      var r = item.mapToItem(panel, 0, 0, item.width, item.height);
      return {
        x: r.x,
        y: r.y,
        width: r.width,
        height: r.height
      };
    }
    function controls(item, entries) {
      var origin = item.mapToItem(panel, 0, 0);
      return entries.map(entry => ({
        x: entry.x + origin.x,
        y: entry.y + origin.y,
        width: entry.width,
        height: entry.height,
        iconOnly: entry.iconOnly === true,
        kind: entry.kind || "",
        path: entry.path || "",
        color: entry.color || "",
        name: entry.name || ""
      }));
    }
      return {
      minimumWidth: minimumPanelSize.width,
      minimumHeight: minimumPanelSize.height,
      x: panel.x,
      y: panel.y,
      width: panel.width,
      height: panel.height,
      header: controls(header, header.controlGeometry()),
      listing: rect(listing),
      entries: listing.controlGeometry(),
      footer: controls(footer, footer.controlGeometry()),
      footerLabels: footer.labelState(),
      footerFrame: rect(footer),
      viewControls: header.viewControls(panel),
      band: appOptions.visible ? controls(appOptions, appOptions.controlGeometry()) : [],
      rail: rect(rail),
      appearance: {
      radius: panel.radius,
      sidebarRadius: rail.topLeftRadius,
      inset: contentLayout.anchors.margins,
      border: panel.border.width
    }
    };
    }
      function choiceGeometry() {
      return appOptions.choiceGeometry();
    }
      function thumbnailState() {
      return listing.thumbnailState();
    }
      function choiceValuesFit() {
      return appOptions.choiceValuesFit();
    }
      function dropdownValuesFit() {
      return header.dropdownValuesFit && footer.dropdownValuesFit && (!appOptions.visible || appOptions.choiceValuesFit());
    }
      function breadcrumbGeometry() {
      return header.breadcrumbGeometry();
    }
      function dismissLayer() {
      if (rail.dragging) {
      rail.cancelDrag();
    } else if (header.viewOptionsOpen) {
      header.dismissViewOptions();
    } else if (rail.menuOpen) {
      rail.dismissMenu();
    } else if (listing.contextOpen) {
      listing.dismissContext();
    } else if (deleteConfirmOpen) {
      operations.declineDelete();
    } else if (operations.renaming) {
      operations.cancelRename();
      listing.focusNavigation();
    } else if (header.transientOpen || footer.completionOpen) {
      header.dismissTransient();
      footer.dismissCompletion();
    } else if (request.pendingReplace) {
      editAfterReplace();
    } else if (quickLook.opened) {
      quickLook.close(true);
    } else if (header.editing)
      header.leavePathEditing();
      else if (request.browser.creatingFolder) {
      request.browser.cancelCreateFolder();
      listing.focusNavigation();
    } else if (request.browser.filtering)
      request.clearFilters();
      else
      request.cancel();
    }
      function editAfterReplace() {
      request.declineReplace();
      if (request.method === "save")
      calls.enqueue(footer.focusName);
    }
      function initialFocus() {
      if (!visible || request.settled)
      return;
      if (request.method === "save")
      footer.focusName();
      else
      listing.focusNavigation();
    }
      Component.onCompleted: calls.enqueue(initialFocus)
      Connections {
      target: root.request
      function onPathNavigation() {
      header.leavePathEditing();
    }
    }
      Connections {
      target: root.request.browser
      function onNavigationRequested(path, context) {
      quickLook.updateContext("navigation");
    }
      function onFilterTextChanged() {
      quickLook.updateContext("filter");
    }
      function onSaveFilterTextChanged() {
      quickLook.updateContext("filter");
    }
      function onNameFilterChanged() {
      quickLook.updateContext("filter");
    }
      function onStatusChanged() {
      if (root.request.browser.status === "ready" && !root.quickLookOpen && !root.pathEditing && root.focusArea === "name")
      root.initialFocus();
    }
    }
      Connections {
      target: listing
      function onCursorItemChanged() {
      quickLook.updateContext("listing");
    }
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Escape"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.dismissLayer()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl+L"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: header.editPath()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl+F"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: header.focusFilter()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl+Shift+N"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen && !root.operations.busy
      onActivated: root.createFolderFromView()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Alt+Left"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.browser.back()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Alt+Right"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.browser.forward()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Alt+Up"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.browser.up()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "F5"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.browser.refresh()
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl++"
      enabled: !root.quickLookOpen && !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.viewSettings.zoomBy(1)
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl+="
      enabled: !root.quickLookOpen && !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.viewSettings.zoomBy(1)
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl+-"
      enabled: !root.quickLookOpen && !root.request.pendingReplace && !root.deleteConfirmOpen
      onActivated: root.request.viewSettings.zoomBy(-1)
    }
      NScopedShortcut {
      scope: root.contentItem
      sequence: "Ctrl+H"
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen && !root.textEntryFocused
      onActivated: root.request.browser.showHidden = !root.request.browser.showHidden
    }

      Rectangle {
      id: panel
      Accessible.role: Accessible.Dialog
      Accessible.name: root.request.options.title || I18n.tr("widgets.file-picker.title")
      anchors.centerIn: parent
      width: Math.max(root.minimumPanelSize.width, Math.min(root.preferredPanelWidth, parent.width - Style.margin2XL))
      height: Math.max(root.minimumPanelSize.height, Math.min(root.preferredPanelHeight, parent.height - Style.margin2XL))
      color: AtmoColor.mSurface
      radius: Style.radiusL
      border.width: Style.borderS
      border.color: AtmoColor.mOutline
      clip: true
      DropArea {
      anchors.fill: parent
      enabled: !root.request.pendingReplace && !root.deleteConfirmOpen
      // Native offers transfer their payload on drop, not on enter. Inspect
      // the advertised MIME here; the request validates URLs before acting.
      onEntered: drag => {
      drag.accepted = drag.source === null && drag.hasUrls;
    }
      onDropped: drop => {
      if (drop.source === null && root.request.locateDrop(drop.urls)) {
      drop.acceptProposedAction();
      root.focusListing();
    }
    }
    }
      ColumnLayout {
      id: contentLayout
      anchors.fill: parent
      anchors.margins: panel.border.width
      spacing: 0
      enabled: root.request.pendingReplace === "" && !root.deleteConfirmOpen
      RowLayout {
      id: browserLayout
      Layout.fillWidth: true
      Layout.fillHeight: true
      spacing: 0
      FilePlacesRail {
      id: rail
      tooltipApi: feedback
      title: root.request.options.title || I18n.tr("widgets.file-picker.title")
      titleRowHeight: root.titleRowHeight
      cornerRadius: Math.max(0, panel.radius - panel.border.width)
      Layout.minimumWidth: implicitWidth
      Layout.maximumWidth: implicitWidth
      Layout.preferredWidth: implicitWidth
      Layout.fillHeight: true
      browser: root.request.browser
      onListingFocusRequested: listing.focusNavigation()
    }
      ColumnLayout {
      Layout.fillWidth: true
      Layout.fillHeight: true
      spacing: 0
      ColumnLayout {
      Layout.fillWidth: true
      Layout.margins: Style.marginM
      spacing: Style.marginS
      FileChooserHeader {
      id: header
      tooltipApi: feedback
      Layout.fillWidth: true
      Layout.minimumHeight: root.titleRowHeight
      Layout.maximumHeight: root.titleRowHeight
      Layout.preferredHeight: root.titleRowHeight
      request: root.request
      homePath: FilePlaces.home
      editFilter: query => root.request.filterText = query
      createFolder: root.createFolderFromView
      onListingFocusRequested: listing.focusNavigation()
    }
      NText {
      Layout.fillWidth: true
      visible: text !== ""
      text: root.request.errorText || (!root.request.browser.folderUnavailable ? root.request.browser.errorText : "") || root.operations.renameError || root.operations.errorText
      color: AtmoColor.mError
      wrapMode: Text.Wrap
      pointSize: Style.fontSizeS
    }
    }
      Rectangle {
      Layout.fillWidth: true
      implicitHeight: Style.borderS
      color: AtmoColor.mOutline
    }
      Item {
      id: browserArea
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumWidth: listing.Layout.minimumWidth + Style.marginM * 2
      Layout.minimumHeight: listing.Layout.minimumHeight + Style.marginM * 2
      ColumnLayout {
      id: listingColumn
      anchors.fill: parent
      anchors.margins: Style.marginM
      visible: !root.quickLookOpen
      spacing: Style.marginM
      FileListing {
      id: listing
      tooltipApi: feedback
      Layout.fillWidth: true
      Layout.fillHeight: true
      request: root.request
      fileActions: root.request.browser.operations
      retainViewModel: !root.request.settled
      clearFilter: root.request.clearFilters
      onEditPathRequested: initial => header.editPath(initial)
      onFilterRequested: initial => header.focusFilter(initial)
      onQuickLookRequested: tile => {
      var mapped = listing.mapToItem(browserArea, tile.x, tile.y, tile.width, tile.height);
      quickLook.openFrom(mapped);
    }
    }
      NText {
      Layout.fillWidth: true
      visible: root.omittedItemCount > 0
      text: I18n.trp("widgets.file-picker.items-not-shown", root.omittedItemCount)
      pointSize: Style.fontSizeS
      color: AtmoColor.mOnSurfaceVariant
    }
    }
      FileQuickLook {
      id: quickLook
      tooltipApi: feedback
      keyFocusOwner: listing
      anchors.fill: parent
      preview: filePreview
      cursor: root.request.selection.cursor
      count: root.request.browser.count
      onCloseRequested: quickLook.close(true)
      onMoveRequested: delta => root.request.selection.move(delta, false)
    }
    }
    }
    }
      Rectangle {
      Layout.fillWidth: true
      implicitHeight: Style.borderS
      color: AtmoColor.mOutline
    }
      FileAppOptions {
      id: appOptions
      Layout.fillWidth: true
      visible: root.request.choices.length > 0
      request: root.request
      enabled: !root.request.pendingReplace
    }
      FileChooserFooter {
      id: footer
      tooltipApi: feedback
      Layout.fillWidth: true
      Layout.margins: Style.marginL
      request: root.request
      completionBounds: panel
      enabled: !root.request.pendingReplace
    }
    }
      FileDialogResizeGrip {
      id: resizeGrip
      anchors.right: parent.right
      anchors.bottom: parent.bottom
      width: Style.marginL
      height: width
      visible: !root.request.pendingReplace && !root.deleteConfirmOpen
      onResizeRequested: (dx, dy) => root.resizePanel(dx, dy)
    }
      FileDeleteConfirmation {
      id: deleteOverlay
      anchors.fill: parent
      anchors.margins: panel.border.width
      operations: root.operations
      returnFocus: listing
    }
      FileQuestion {
      id: replaceOverlay
      anchors.fill: parent
      anchors.margins: panel.border.width
      visible: root.request.pendingReplace !== ""
      readonly property var location: QuestionState.replacementLocation(root.request.pendingReplace)
      title: I18n.tr("widgets.file-picker.overwrite-file-title", {
      name: location.name
    })
      description: I18n.tr("widgets.file-picker.overwrite-folder-description", {
      folder: location.folder
    })
      questionIdentity: root.request.pendingReplace
      items: root.request.pendingReplaceItem ? [root.request.pendingReplaceItem] : []
      safeLabel: I18n.tr(root.request.method === "saveFiles" ? "widgets.file-picker.back" : "widgets.file-picker.change-name")
      confirmLabel: I18n.tr("widgets.file-picker.replace")
      canConfirm: !root.request.busy
      applyAllLabel: root.request.method === "saveFiles" && root.request.pendingReplaceCount > 1 ? I18n.trp("widgets.file-picker.apply-all", root.request.pendingReplaceCount) : ""
      returnFocus: root.request.method === "save" ? footer.nameFocusTarget : listing
      safeFocusTarget: root.request.method === "save" ? footer.nameFocusTarget : null
      onSafeAnswer: root.editAfterReplace()
      onConfirmed: applyAll => root.request.confirmReplace(applyAll)
    }
    }
    }
