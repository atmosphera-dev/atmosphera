import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Modules.Bar.Extras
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

  enabled: Settings.data.wallpaper.enabled
  baseSize: layout?.capsuleHeight ?? 0
  applyUiScale: false
  customRadius: root.pluginApi.theme.radiusL
  icon: Icon.wallpaperSelector
  tooltipText: {
    if (PanelService.getPanel("wallpaperPanel", screen)?.isPanelOpen) {
      return "";
    } else {
      return I18n.tr("tooltips.wallpaper-selector");
    }
  }
  tooltipDirection: layout?.tooltipDirection ?? "bottom"
  colorBg: root.pluginApi.theme.capsuleColor
  colorFg: root.pluginApi.theme.resolveColorKey(iconColorKey)
  border.color: root.pluginApi.theme.capsuleBorderColor
  border.width: root.layout?.capsuleBorderWidth ?? 0

  function openWidgetMenu(item) {
    root.pluginApi?.showContextMenu(item, () => [
    {
      "label": I18n.tr("actions.random-wallpaper"),
      "id": "random-wallpaper",
      "icon": "dice"
    },
    ], action => {
      if (action === "random-wallpaper") {
        WallpaperService.setRandomWallpaper();
      }
    });
  }

  onClicked: {
    var wallpaperPanel = PanelService.getPanel("wallpaperPanel", screen);
    if (Settings.data.wallpaper.panelPosition === "follow_bar") {
      wallpaperPanel?.toggle(this);
    } else {
      wallpaperPanel?.toggle();
    }
  }
  onRightClicked: {
    root.openWidgetMenu(root);
  }
}
