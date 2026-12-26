pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../../Helpers/DesktopWidgetGeometry.js" as Geometry
import qs.Commons
import qs.Modules.DesktopWidgets
import qs.Services.Theming
import qs.Services.UI
import qs.Widgets

DraggableDesktopWidget {
  id: root

  required property PluginThemeSource.Values theme

  readonly property var widgetMetadata: DesktopWidgetRegistry.widgetMetadata["AppShortcut"]
  readonly property string appId: (widgetData && widgetData.appId !== undefined) ? widgetData.appId : widgetMetadata.appId
  readonly property string customLabel: (widgetData && widgetData.customLabel !== undefined) ? widgetData.customLabel : widgetMetadata.customLabel
  readonly property bool showLabel: (widgetData && widgetData.showLabel !== undefined) ? widgetData.showLabel : widgetMetadata.showLabel
  readonly property bool singleClick: (widgetData && widgetData.singleClick !== undefined) ? widgetData.singleClick : widgetMetadata.singleClick
  readonly property real _blendStrength: widgetData?.blendStrength ?? Settings.data.desktopWidgets.iconBlendStrength
  readonly property real _hueAdjustment: widgetData?.hueAdjustment ?? Settings.data.desktopWidgets.iconHueAdjustment

  readonly property var _entry: appId ? ThemeIcons.findAppEntry(appId) : null
  readonly property string _displayLabel: customLabel || (_entry ? _entry.name : appId)

  readonly property string _iconName: {
    var iconType = (widgetData && widgetData.iconType) || "auto";
    var iconSrc = (widgetData && widgetData.iconSource) || "";
    if (iconType === "file" && iconSrc)
      return iconSrc;
    if (iconType === "icons" && iconSrc)
      return iconSrc;
    if (iconType === "theme" && iconSrc)
      return iconSrc;
    if (appId)
      return ThemeIcons.iconNameForAppId(appId);
    return "";
  }

  // Extra params from widget data (e.g. ["-e", "neomutt"] or ["--xwayland"])
  readonly property var _params: (widgetData && widgetData.params) || []

  readonly property var _tile: Geometry.shortcutSize(widgetScale, showLabel, Settings.data.desktopWidgets.gridSnap)
  implicitWidth: _tile.width
  implicitHeight: _tile.height
  width: implicitWidth
  height: implicitHeight

  Item {
    anchors.fill: parent
    scale: pressArea.pressed ? 0.95 : 1.0
    Behavior on scale {
      NumberAnimation {
        duration: 80
        easing.type: Easing.OutQuad
      }
    }

    ColumnLayout {
      anchors.fill: parent
      spacing: 4 * root.widgetScale

      AtmoAppIcon {
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredWidth: 64 * root.widgetScale
        Layout.preferredHeight: 64 * root.widgetScale
        name: root._iconName
        size: 64 * root.widgetScale
        layer.enabled: true
        layer.smooth: true
        layer.effect: AtmoIconColorizeEffect {
          targetColor: root.theme.mPrimary
          blendStrength: root._blendStrength
          hueAdjustment: root._hueAdjustment
        }
      }

      Text {
        textFormat: Text.PlainText
        Layout.alignment: Qt.AlignHCenter
        Layout.fillWidth: true
        visible: root.showLabel
        text: root._displayLabel
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        color: "white"
        font.pointSize: Math.max(1, root.theme.fontSizeS * root.widgetScale)
      }
    }

    MouseArea {
      id: pressArea
      anchors.fill: parent
      cursorShape: Qt.PointingHandCursor
      enabled: !DesktopWidgetRegistry.editMode && root.appId !== ""
      onClicked: if (root.singleClick)
                   root.launch()
      onDoubleClicked: root.launch()
    }
  }

  function launch() {
    if (!appId)
      return;
    if (!_entry) {
      Logger.w("DesktopAppShortcut", "No desktop entry for", appId);
      return;
    }
    LauncherActionService.launchApplication(_entry, {
                                              arguments: root._params,
                                              environment: widgetData?.environmentVars
                                            });
  }
}
