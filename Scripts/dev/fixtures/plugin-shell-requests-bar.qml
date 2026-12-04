import QtQuick

Item {
  id: root

  required property var pluginApi
  required property var screen
  readonly property alias fixtureAnchor: child
  readonly property var fixtureMain: pluginApi?.mainInstance
  implicitWidth: 40
  implicitHeight: 24

  function registerView(): void {
    if (fixtureMain && screen)
      fixtureMain.bars[screen.name] = root;
  }

  Component.onCompleted: registerView()
  onFixtureMainChanged: registerView()

  Rectangle {
    id: child
    anchors.centerIn: parent
    width: 18
    height: 12
    color: "white"
  }
}
