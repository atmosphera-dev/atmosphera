import QtQuick

Rectangle {
  id: root

  required property var pluginApi
  property var screen: null
  readonly property var theme: pluginApi?.theme ?? null
  readonly property var fixtureMain: pluginApi?.mainInstance
  readonly property int margin: theme?.marginM ?? 3
  readonly property int doubleMargin: theme?.margin2M ?? 6
  readonly property int borderSize: theme?.borderM ?? 1
  readonly property int corner: theme?.radiusXS ?? 2
  readonly property int inputCorner: theme?.iRadiusXS ?? 2
  readonly property real fontToken: theme?.fontSizeM ?? 7
  readonly property real scaledText: fontToken * (theme?.uiScaleRatio ?? 1)
  property list<string> transitionSamples: []

  implicitWidth: 32 + doubleMargin
  implicitHeight: 18
  color: theme?.mPrimary ?? "#131415"
  border.width: borderSize
  border.color: "black"

  function registerView(): void {
    if (fixtureMain && screen)
      fixtureMain.bars[screen.name] = root;
  }

  function recordFrame(): void {
    if (theme?.isTransitioning)
      transitionSamples.push(String(color));
  }

  onColorChanged: recordFrame()
  Component.onCompleted: registerView()
  onFixtureMainChanged: registerView()
  onScreenChanged: registerView()
}
