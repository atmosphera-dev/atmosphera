import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Services.Power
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

  readonly property string iconColorKey: widgetSettings.iconColor !== undefined ? widgetSettings.iconColor : widgetMetadata.iconColor

  baseSize: layout?.capsuleHeight ?? 0
  applyUiScale: false
  customRadius: root.pluginApi.theme.radiusL
  colorBg: PowerProfileService.atmospheraPerformanceMode ? root.pluginApi.theme.mPrimary : root.pluginApi.theme.capsuleColor
  colorFg: PowerProfileService.atmospheraPerformanceMode ? root.pluginApi.theme.mOnPrimary : root.pluginApi.theme.resolveColorKey(iconColorKey)
  border.color: root.pluginApi.theme.capsuleBorderColor
  border.width: root.layout?.capsuleBorderWidth ?? 0

  icon: PowerProfileService.atmospheraPerformanceMode ? "rocket" : "rocket-off"
  tooltipText: PowerProfileService.atmospheraPerformanceMode ? I18n.tr("tooltips.atmosphera-performance-enabled") : I18n.tr("tooltips.atmosphera-performance-enabled")
  tooltipDirection: layout?.tooltipDirection ?? "bottom"
  onClicked: PowerProfileService.toggleAtmospheraPerformance()

  onRightClicked: {
    root.pluginApi?.showContextMenu(root, []);
  }
}
