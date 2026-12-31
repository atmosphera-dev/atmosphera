import QtQuick
import "FileMenuState.js" as MenuState
import qs.Commons

ChooserMenu {
  id: root
  required property var request
  property bool backgroundMenu: false
  property point anchorPosition: Qt.point(0, 0)
  x: Math.max(0, Math.min((parent ? parent.width : width) - width, anchorPosition.x))
  y: Math.max(0, Math.min((parent ? parent.height : height) - height, anchorPosition.y))
  maximumHeight: Math.min(440 * Style.uiScaleRatio, parent ? parent.height : 440 * Style.uiScaleRatio)
  readonly property var operations: request.browser.operations
  signal previewRequested
  title: I18n.tr(backgroundMenu ? "widgets.file-picker.folder-actions" : "widgets.file-picker.file-actions")
  entries: MenuState.entries({
                               background: backgroundMenu,
                               targets: operations.targets().length,
                               available: operations.available,
                               path: request.browser.currentPath,
                               hidden: request.browser.showHidden,
                               sort: request.browser.sortKey,
                               reverse: request.browser.sortDescending,
                               view: request.viewMode,
                               thumbnails: request.viewSettings.thumbnails
                             }, I18n.tr)
  onTriggered: entry => {
    if (entry.key === "preview")
      previewRequested();
    else if (entry.key === "rename")
      operations.beginRename();
    else if (entry.key === "trash")
      operations.trash();
    else if (entry.key === "delete")
      operations.requestDelete();
    else if (entry.key === "new")
      request.beginCreateFolder();
    else if (entry.key === "copy")
      operations.copyPath(backgroundMenu);
    else if (entry.key === "hidden")
      request.browser.showHidden = !request.browser.showHidden;
    else if (entry.key === "reverse")
      request.browser.sortDescending = !request.browser.sortDescending;
    else if (entry.key.startsWith("sort-"))
      request.browser.sortKey = entry.key.slice(5);
    else if (entry.key.startsWith("view-"))
      request.viewMode = entry.key.slice(5);
    else if (entry.key === "thumbnails")
      request.viewSettings.thumbnails = !request.viewSettings.thumbnails;
    else if (entry.key === "refresh")
      request.browser.refresh();
  }
}
