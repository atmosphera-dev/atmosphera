import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Bar.Extras
import qs.Services.Compositor
import qs.Services.Keyboard
import qs.Services.UI
import qs.Widgets

Item {
  id: root

  property ShellScreen screen
  property var pluginApi

  readonly property var layout: pluginApi?.layoutFor(root)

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

  readonly property string barPosition: layout?.barPosition ?? "none"
  readonly property bool isBarVertical: layout?.barIsVertical ?? false

  readonly property string displayMode: (widgetSettings.displayMode !== undefined) ? widgetSettings.displayMode : widgetMetadata.displayMode
  readonly property bool showIcon: (widgetSettings.showIcon !== undefined) ? widgetSettings.showIcon : widgetMetadata.showIcon
  readonly property string iconColorKey: widgetSettings.iconColor !== undefined ? widgetSettings.iconColor : widgetMetadata.iconColor
  readonly property string textColorKey: widgetSettings.textColor !== undefined ? widgetSettings.textColor : widgetMetadata.textColor

  property string currentLayout: KeyboardLayoutService.currentLayout

  readonly property bool imeActive: InputMethodService.fcitx5Available && InputMethodService.active
  readonly property string displayFlag: {
    if (imeActive) {
      var flag = InputMethodService.flagFor(InputMethodService.currentIMUniqueName, InputMethodService.currentIMLanguage);
      if (flag)
        return flag;
    }
    return xkbFlag(currentLayout);
  }
  readonly property string displayCode: {
    if (imeActive && InputMethodService.currentIMUniqueName) {
      var parts = InputMethodService.currentIMUniqueName.split("-");
      return parts[parts.length - 1].substring(0, 2).toUpperCase();
    }
    return currentLayout;
  }
  readonly property string displayName: {
    if (imeActive) {
      var found = InputMethodService.availableIMs.find(function (im) {
        return im.uniqueName === InputMethodService.currentIMUniqueName;
      });
      if (found && found.name)
        return found.name + " (" + (found.label || displayCode) + ")";
      return InputMethodService.currentIM || "IME";
    }
    return KeyboardLayoutService.fullLayoutName;
  }

  function xkbFlag(code) {
    var lc = (code || "").toLowerCase();
    return InputMethodService.flagFor("keyboard-" + lc, lc);
  }

  implicitWidth: pill.width
  implicitHeight: pill.height

  function openSwitcher() {
    const imPrefix = "im:";
    root.pluginApi?.showContextMenu(pill, () => {
      const code = root.currentLayout;
      const lower = code.toLowerCase();
      const flag = InputMethodService.flagFor("keyboard-" + lower, lower);
      const items = [
              {
                id: "xkb-cycle",
                label: (flag ? flag + "  " : "") + code.toUpperCase(),
                action: "xkb-cycle"
              }
            ];
      const methods = InputMethodService.availableIMs;
      if (methods?.length) {
        items.push({
                     id: "line",
                     label: "──────────",
                     action: "",
                     enabled: false
                   });
        for (const im of methods) {
          const imFlag = InputMethodService.flagFor(im.uniqueName, im.language);
          const name = im.name || im.uniqueName;
          items.push({
                       id: imPrefix + (im.uniqueName || ""),
                       label: imFlag ? imFlag + "  " + name : name,
                       action: "fctix5-select",
                       enabled: !root.imeActive || im.uniqueName !== InputMethodService.currentIMUniqueName
                     });
        }
      }
      return items;
    }, action => {
      if (action === "xkb-cycle") {
        CompositorService.cycleKeyboardLayout();
      } else if (action.startsWith(imPrefix)) {
        InputMethodService.switchTo(action.substring(imPrefix.length));
      }
    }, {
      kind: "content",
      _minWidth: 180
    });
  }

  BarPill {
    id: pill
    tooltipApi: root.pluginApi
    barLayout: root.layout
    anchors.verticalCenter: parent.verticalCenter
    screen: root.screen
    oppositeDirection: root.layout?.pillOppositeDirection ?? false
    customIconColor: root.pluginApi.theme.resolveColorKeyOptional(root.iconColorKey)
    customTextColor: root.pluginApi.theme.resolveColorKeyOptional(root.textColorKey)
    icon: root.showIcon ? "keyboard" : ""
    autoHide: false
    text: {
      if (isBarVertical) {
        if (root.displayMode === "flag")
          return root.displayFlag;
        if (root.displayMode === "text")
          return root.displayCode.substring(0, 3).toUpperCase();
        return root.displayFlag + root.displayCode.substring(0, 2);
      }
      if (root.displayMode === "flag")
        return root.displayFlag;
      if (root.displayMode === "text")
        return root.displayCode;
      return root.displayFlag + " " + root.displayCode;
    }
    tooltipText: root.displayName
    forceOpen: !root.showIcon || root.displayMode === "forceOpen"
    forceClose: root.showIcon && root.displayMode === "alwaysHide"
    onClicked: root.openSwitcher()
    onMiddleClicked: {
      if (root.imeActive) {
        InputMethodService.toggle();
      }
      CompositorService.cycleKeyboardLayout();
    }
    onRightClicked: root.pluginApi?.showContextMenu(pill, [])
  }
}
