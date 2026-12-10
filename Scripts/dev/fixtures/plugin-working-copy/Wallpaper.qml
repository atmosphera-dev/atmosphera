import QtQuick

Main {
  id: root
  required property string screenName
  required property string filterText
  required property bool active
  property var initialContext: null
  readonly property string filterPlaceholder: "Filter fixture pictures"

  Component.onCompleted: {
    initialContext = [screenName, filterText, active];
    console.log("WORKING_COPY_WALLPAPERS: mount " + root.labelText);
  }
  Component.onDestruction: console.log("WORKING_COPY_WALLPAPERS: destroy " + root.labelText)
}
