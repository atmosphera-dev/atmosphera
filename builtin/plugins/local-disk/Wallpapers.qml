pragma ComponentBehavior: Bound

import QtQuick

FocusScope {
  id: root
  required property var pluginApi
  required property string filterText

  Loader {
    id: browser
    anchors.fill: parent
    focus: true
    sourceComponent: root.pluginApi?.folderBrowser ?? null
    onLoaded: item.focus = true

    Binding {
      target: browser.item
      property: "rootPath"
      value: root.pluginApi?.wallpaper.directory ?? ""
      when: !!browser.item
    }

    Binding {
      target: browser.item
      property: "filterText"
      value: root.filterText
      when: !!browser.item
    }

    Binding {
      target: browser.item
      property: "mimeType"
      value: "image/*"
      when: !!browser.item
    }

    Connections {
      target: browser.item
      ignoreUnknownSignals: true
      function onFileActivated(path) {
        root.pluginApi.wallpaper.request(path);
      }
    }
  }
}
