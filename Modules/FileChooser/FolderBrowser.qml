import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Services.Files
import qs.Widgets

FocusScope {
  id: root
  property string rootPath: FilePlaces.home
  readonly property string currentPath: controller.browser.currentPath
  property string filterText: ""
  property string mimeType: ""
  property alias priorityPaths: controller.priorityPaths
  property Component fileAccessory: null
  property real fileAccessoryWidth: 0
  property var navigationApi: null
  property alias viewMode: controller.viewMode
  signal fileActivated(string path)
  implicitWidth: body.implicitWidth
  implicitHeight: body.implicitHeight

  NScopedShortcut {
    scope: root
    sequence: "Alt+Left"
    onActivated: controller.browser.back()
  }
  NScopedShortcut {
    scope: root
    sequence: "Alt+Right"
    onActivated: controller.browser.forward()
  }
  NScopedShortcut {
    scope: root
    sequence: "Alt+Up"
    onActivated: controller.browser.up()
  }
  NScopedShortcut {
    scope: root
    sequence: "F5"
    onActivated: controller.browser.refresh()
  }

  FolderBrowserController {
    id: controller
    startPath: root.rootPath || FilePlaces.home
    filterText: root.filterText
    mimeType: root.mimeType
    onFileActivated: path => root.fileActivated(path)
    onLocationAccepted: header.leavePathEditing()
  }

  ColumnLayout {
    id: body
    anchors.fill: parent
    spacing: Style.marginS

    FileChooserHeader {
      id: header
      Layout.fillWidth: true
      request: controller
      homePath: controller.startPath
      onListingFocusRequested: listing.focusNavigation()
    }

    NText {
      Layout.fillWidth: true
      visible: text !== ""
      text: controller.errorText
      elide: Text.ElideRight
      color: AtmoColor.mError
    }

    FileListing {
      id: listing
      Layout.fillWidth: true
      Layout.fillHeight: true
      focus: true
      focusViewportByDefault: true
      request: controller
      fileAccessory: root.fileAccessory
      fileAccessoryWidth: root.fileAccessoryWidth
      navigationApi: root.navigationApi
      onEditPathRequested: initial => header.editPath(initial)
    }
  }
}
