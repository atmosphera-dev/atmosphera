import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Commons
import qs.Services.UI
import qs.Widgets

AtmoIconButton {
  id: root

  property ShellScreen screen
  property var pluginApi
  tooltipApi: root.pluginApi

  readonly property var layout: pluginApi?.layoutFor(root)

  // Widget properties passed from Bar.qml for per-instance settings
  property string widgetId: ""
  property string section: ""
  property int sectionWidgetIndex: -1
  property int sectionWidgetsCount: 0

  property var widgetMetadata: BarWidgetRegistry.widgetMetadata[widgetId] ?? {}
  // Explicit screenName property ensures reactive binding when screen changes
  readonly property string screenName: screen ? screen.name : ""
  property var widgetSettings: {
    if (section && sectionWidgetIndex >= 0 && screenName) {
      var widgets = Settings.getBarWidgetsForScreen(screenName)[section];
      if (widgets && sectionWidgetIndex < widgets.length) {
        return widgets[sectionWidgetIndex];
      }
    }
    return {};
  }

  readonly property string valueIconColor: widgetSettings.iconColor !== undefined ? widgetSettings.iconColor : widgetMetadata.iconColor

  readonly property color iconColor: root.pluginApi.theme.resolveColorKey(valueIconColor)

  icon: Icon.settings
  tooltipText: {
    if (PanelService.getPanel("settingsPanel", screen)?.isPanelOpen) {
      return "";
    } else {
      return I18n.tr("tooltips.open-settings");
    }
  }
  tooltipDirection: layout?.tooltipDirection ?? "bottom"
  baseSize: layout?.capsuleHeight ?? 0
  applyUiScale: false
  customRadius: root.pluginApi.theme.radiusL
  colorBg: root.pluginApi.theme.capsuleColor
  colorFg: iconColor
  colorBgHover: root.pluginApi.theme.mHover
  colorFgHover: root.pluginApi.theme.mOnHover
  colorBorder: root.pluginApi.theme.capsuleBorderColor
  colorBorderHover: root.pluginApi.theme.capsuleBorderColor

  onClicked: {
    if (Settings.data.ui.settingsPanelMode === "attached") {
      PanelService.getPanel("settingsPanel", screen)?.toggle(this);
    } else {
      PanelService.getPanel("settingsPanel", screen)?.toggle();
    }
  }
  onRightClicked: {
    root.pluginApi?.showContextMenu(root, []);
  }
}
