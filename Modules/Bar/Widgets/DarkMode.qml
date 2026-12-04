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

  icon: Icon.darkMode
  tooltipText: Settings.data.colorSchemes.darkMode ? I18n.tr("tooltips.switch-to-light-mode") : I18n.tr("tooltips.switch-to-dark-mode")
  tooltipDirection: layout?.tooltipDirection ?? "bottom"
  baseSize: layout?.capsuleHeight ?? 0
  applyUiScale: false
  customRadius: root.pluginApi.theme.radiusL
  colorBg: root.pluginApi.theme.capsuleColor
  colorFg: root.pluginApi.theme.resolveColorKey(iconColorKey)
  onClicked: Settings.data.colorSchemes.darkMode = !Settings.data.colorSchemes.darkMode

  border.color: root.pluginApi.theme.capsuleBorderColor
  border.width: root.layout?.capsuleBorderWidth ?? 0

  onRightClicked: {
    root.pluginApi?.showContextMenu(root, []);
  }
}
