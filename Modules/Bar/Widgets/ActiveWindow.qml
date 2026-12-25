pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import Quickshell.Widgets
import "../../../Helpers/WidgetSettingValue.js" as WidgetSettingValue
import qs.Commons
import qs.Modules.Bar.Extras
import qs.Services.Compositor
import qs.Services.UI
import qs.Widgets

Item {
  id: root
  Layout.preferredHeight: isVerticalBar ? -1 : (layout?.barHeight ?? 0)
  Layout.preferredWidth: isVerticalBar ? (layout?.barHeight ?? 0) : -1
  Layout.fillHeight: false
  Layout.fillWidth: false

  property ShellScreen screen
  property var pluginApi

  readonly property var layout: pluginApi?.layoutFor(root)

  // Widget properties passed from Bar.qml for per-instance settings
  property string widgetId: ""
  property string section: ""
  property int sectionWidgetIndex: -1
  property int visualWidgetIndex: -1
  property int sectionWidgetsCount: 0

  property var widgetMetadata: BarWidgetRegistry.widgetMetadata[widgetId] || {}
  // Explicit screenName property ensures reactive binding when screen changes
  readonly property string screenName: screen ? screen.name : ""
  property var widgetSettings: {
    if (section && sectionWidgetIndex >= 0 && screenName) {
      var widgets = Settings.getBarWidgetsForScreen(screenName)[section];
      if (widgets && sectionWidgetIndex < widgets.length && widgets[sectionWidgetIndex]) {
        return widgets[sectionWidgetIndex];
      }
    }
    return {};
  }

  // Widget settings - matching MediaMini pattern
  readonly property bool showIcon: (widgetSettings.showIcon !== undefined) ? widgetSettings.showIcon : (widgetMetadata.showIcon || false)
  readonly property bool showText: (widgetSettings.showText !== undefined) ? widgetSettings.showText : (widgetMetadata.showText || false)
  readonly property string hideMode: (widgetSettings.hideMode !== undefined) ? widgetSettings.hideMode : (widgetMetadata.hideMode || "hidden")
  readonly property string scrollingMode: (widgetSettings.scrollingMode !== undefined) ? widgetSettings.scrollingMode : (widgetMetadata.scrollingMode || "hover")

  // Maximum widget width with user settings support
  readonly property real maxWidth: (widgetSettings.maxWidth !== undefined) ? widgetSettings.maxWidth : Math.max(widgetMetadata.maxWidth || 0, screen ? screen.width * 0.06 : 0)
  readonly property bool useFixedWidth: (widgetSettings.useFixedWidth !== undefined) ? widgetSettings.useFixedWidth : (widgetMetadata.useFixedWidth || false)
  readonly property bool colorizeIcons: WidgetSettingValue.value(widgetSettings, widgetMetadata, "colorizeIcons") === true
  readonly property string textColorKey: (widgetSettings.textColor !== undefined) ? widgetSettings.textColor : widgetMetadata.textColor
  readonly property color textColor: root.pluginApi.theme.resolveColorKey(textColorKey)

  readonly property string barPosition: layout?.barPosition ?? "none"
  readonly property bool isVerticalBar: layout?.barIsVertical ?? false
  readonly property real barHeight: layout?.barHeight ?? 0
  readonly property real capsuleHeight: layout?.capsuleHeight ?? 0
  readonly property real barFontSize: layout?.barFontSize ?? 0
  readonly property bool hasFocusedWindow: CompositorService.getFocusedWindow() !== null
  readonly property string windowTitle: CompositorService.getFocusedWindowTitle() || "No active window"
  readonly property string fallbackIcon: "user-desktop"

  readonly property int iconSize: root.pluginApi.theme.toOdd(capsuleHeight * 0.75)
  readonly property int verticalSize: root.pluginApi.theme.toOdd(capsuleHeight * 0.85)

  // For horizontal bars, height is always barHeight (no animation needed)
  // For vertical bars, collapse to 0 when hidden
  implicitHeight: isVerticalBar ? (((!hasFocusedWindow) && hideMode === "hidden") ? 0 : verticalSize) : barHeight
  implicitWidth: isVerticalBar ? (((!hasFocusedWindow) && hideMode === "hidden") ? 0 : verticalSize) : (((!hasFocusedWindow) && hideMode === "hidden") ? 0 : dynamicWidth)

  // "visible": Always Visible, "hidden": Hide When Empty, "transparent": Transparent When Empty
  visible: (hideMode !== "hidden" || hasFocusedWindow) || opacity > 0
  opacity: ((hideMode !== "hidden" || hasFocusedWindow) && (hideMode !== "transparent" || hasFocusedWindow)) ? 1.0 : 0.0
  Behavior on opacity {
    NumberAnimation {
      duration: root.pluginApi.theme.animationNormal
      easing.type: Easing.OutCubic
    }
  }

  Behavior on implicitWidth {
    NumberAnimation {
      duration: root.pluginApi.theme.animationNormal
      easing.type: Easing.InOutCubic
    }
  }

  Behavior on implicitHeight {
    NumberAnimation {
      duration: root.pluginApi.theme.animationNormal
      easing.type: Easing.InOutCubic
    }
  }

  function calculateContentWidth() {
    // Calculate the actual content width based on visible elements
    var contentWidth = 0;
    var margins = root.pluginApi.theme.margin2S; // Left and right margins

    // Icon width (if visible)
    if (showIcon) {
      contentWidth += iconSize;
      if (showText) {
        contentWidth += root.pluginApi.theme.marginS; // Spacing after icon
      }
    }

    // Text width (use the measured width)
    if (showText) {
      contentWidth += titleContainer.measuredWidth;
      // Additional small margin for text
      contentWidth += root.pluginApi.theme.margin2XXS;
    }

    // Add container margins
    contentWidth += margins;

    return Math.ceil(contentWidth);
  }

  // Dynamic width: adapt to content but respect maximum width setting
  readonly property real dynamicWidth: {
    // If using fixed width mode, always use maxWidth
    if (useFixedWidth) {
      return maxWidth;
    }
    // Otherwise, adapt to content
    if (!hasFocusedWindow) {
      return Math.min(calculateContentWidth(), maxWidth);
    }
    // Use content width but don't exceed user-set maximum width
    return Math.min(calculateContentWidth(), maxWidth);
  }

  function getAppIconName() {
    try {
      const focusedWindow = CompositorService.getFocusedWindow();
      if (focusedWindow && focusedWindow.appId) {
        try {
          const idValue = focusedWindow.appId;
          const normalizedId = (typeof idValue === 'string') ? idValue : String(idValue);
          const iconName = ThemeIcons.iconNameForAppId(normalizedId.toLowerCase());
          if (iconName)
            return iconName;
        } catch (iconError) {
          Logger.w("ActiveWindow", "Error getting icon from CompositorService:", iconError);
        }
      }

      if (CompositorService.isHyprland) {
        if (ToplevelManager && ToplevelManager.activeToplevel) {
          try {
            const activeToplevel = ToplevelManager.activeToplevel;
            if (activeToplevel.appId) {
              const idValue2 = activeToplevel.appId;
              const normalizedId2 = (typeof idValue2 === 'string') ? idValue2 : String(idValue2);
              const iconName2 = ThemeIcons.iconNameForAppId(normalizedId2.toLowerCase());
              if (iconName2)
                return iconName2;
            }
          } catch (fallbackError) {
            Logger.w("ActiveWindow", "Error getting icon from ToplevelManager:", fallbackError);
          }
        }
      }

      return fallbackIcon;
    } catch (e) {
      Logger.w("ActiveWindow", "Error in getAppIconName:", e);
      return fallbackIcon;
    }
  }

  Rectangle {
    id: windowActiveRect
    visible: root.visible
    x: root.isVerticalBar ? root.pluginApi.theme.pixelAlignCenter(parent.width, width) : 0
    y: root.isVerticalBar ? 0 : root.pluginApi.theme.pixelAlignCenter(parent.height, height)
    width: isVerticalBar ? ((!hasFocusedWindow) && hideMode === "hidden" ? 0 : verticalSize) : ((!hasFocusedWindow) && (hideMode === "hidden") ? 0 : dynamicWidth)
    height: isVerticalBar ? ((!hasFocusedWindow) && hideMode === "hidden" ? 0 : verticalSize) : capsuleHeight
    radius: root.pluginApi.theme.radiusM
    color: root.pluginApi.theme.capsuleColor
    border.color: root.pluginApi.theme.capsuleBorderColor
    border.width: root.layout?.capsuleBorderWidth ?? 0

    // Smooth width transition
    Behavior on width {
      NumberAnimation {
        duration: root.pluginApi.theme.animationNormal
        easing.type: Easing.InOutCubic
      }
    }

    Item {
      id: mainContainer
      anchors.fill: parent
      anchors.leftMargin: root.isVerticalBar ? 0 : root.pluginApi.theme.marginS
      anchors.rightMargin: root.isVerticalBar ? 0 : root.pluginApi.theme.marginS

      // Horizontal layout for top/bottom bars
      RowLayout {
        id: rowLayout
        anchors.verticalCenter: parent.verticalCenter
        spacing: root.pluginApi.theme.marginS
        visible: !isVerticalBar
        z: 1

        // Window icon
        Item {
          Layout.preferredWidth: iconSize
          Layout.preferredHeight: iconSize
          Layout.alignment: Qt.AlignVCenter
          visible: showIcon

          AtmoAppIcon {
            id: windowIcon
            anchors.fill: parent
            name: getAppIconName()
            smooth: true

            // Apply dock shader to active window icon (always themed)
            layer.enabled: root.colorizeIcons
            layer.effect: ShaderEffect {
              property color targetColor: Settings.data.colorSchemes.darkMode ? root.pluginApi.theme.mOnSurface : root.pluginApi.theme.mSurfaceVariant
              property real colorizeMode: 0.0 // Dock mode (grayscale)

              fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/appicon_colorize.frag.qsb")
            }
          }
        }

        NScrollText {
          id: titleContainer
          text: windowTitle
          Layout.alignment: Qt.AlignVCenter
          Layout.preferredHeight: root.capsuleHeight
          fadeRoundLeftCorners: !showIcon
          visible: showText

          maxWidth: {
            // Calculate available width based on other elements
            var iconWidth = (root.showIcon && windowIcon.visible ? (root.iconSize + root.pluginApi.theme.marginS) : 0);
            var totalMargins = root.pluginApi.theme.margin2XXS;
            var availableWidth = mainContainer.width - iconWidth - totalMargins;
            return Math.max(20, availableWidth);
          }
          scrollMode: {
            if (scrollingMode === "always")
              return NScrollText.ScrollMode.Always;
            if (scrollingMode === "hover")
              return NScrollText.ScrollMode.Hover;
            return NScrollText.ScrollMode.Never;
          }
          forcedHover: mainMouseArea.containsMouse
          fadeExtent: 0.1
          fadeCornerRadius: root.pluginApi.theme.radiusM

          NText {
            text: windowTitle
            pointSize: barFontSize
            applyUiScale: false
            font.weight: root.pluginApi.theme.fontWeightMedium
            color: root.textColor
          }
        }
      }

      // Vertical layout for left/right bars - icon only
      Item {
        id: verticalLayout
        width: parent.width - root.pluginApi.theme.margin2M
        height: parent.height - root.pluginApi.theme.margin2M
        x: root.pluginApi.theme.pixelAlignCenter(parent.width, width)
        y: root.pluginApi.theme.pixelAlignCenter(parent.height, height)
        visible: isVerticalBar
        z: 1

        // Window icon
        Item {
          id: verticalIconContainer
          width: root.iconSize
          height: width
          x: root.pluginApi.theme.pixelAlignCenter(parent.width, width)
          y: root.pluginApi.theme.pixelAlignCenter(parent.height, height)
          visible: windowTitle !== ""

          AtmoAppIcon {
            id: windowIconVertical
            anchors.fill: parent
            name: getAppIconName()
            smooth: true

            // Apply dock shader to active window icon (always themed)
            layer.enabled: root.colorizeIcons
            layer.effect: ShaderEffect {
              property color targetColor: root.pluginApi.theme.mOnSurface
              property real colorizeMode: 0.0 // Dock mode (grayscale)

              fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/appicon_colorize.frag.qsb")
            }
          }
        }
      }

      // Mouse area moved to root
    }
  }

  // Mouse area for hover detection
  MouseArea {
    id: mainMouseArea
    anchors.fill: parent

    // Extend click area to screen edge if widget is at the start/end
    readonly property int edgeIndex: root.visualWidgetIndex >= 0 ? root.visualWidgetIndex : root.sectionWidgetIndex
    anchors.leftMargin: (!root.isVerticalBar && root.section === "left" && edgeIndex === 0) ? -root.pluginApi.theme.marginS : 0
    anchors.rightMargin: (!root.isVerticalBar && root.section === "right" && edgeIndex === root.sectionWidgetsCount - 1) ? -root.pluginApi.theme.marginS : 0
    anchors.topMargin: (root.isVerticalBar && root.section === "left" && edgeIndex === 0) ? -root.pluginApi.theme.marginM : 0
    anchors.bottomMargin: (root.isVerticalBar && root.section === "right" && edgeIndex === root.sectionWidgetsCount - 1) ? -root.pluginApi.theme.marginM : 0

    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    onEntered: {
      if ((windowTitle !== "") && isVerticalBar || (scrollingMode === "never")) {
        root.pluginApi?.showTooltip(root, windowTitle);
      }
    }
    onExited: {
      root.pluginApi?.hideTooltip(root);
    }
    onClicked: mouse => {
      if (mouse.button === Qt.RightButton) {
        root.pluginApi?.showContextMenu(root, []);
      }
    }
  }

  Connections {
    target: CompositorService
    function onActiveWindowChanged() {
      try {
        windowIcon.name = Qt.binding(getAppIconName);
        windowIconVertical.name = Qt.binding(getAppIconName);
      } catch (e) {
        Logger.w("ActiveWindow", "Error in onActiveWindowChanged:", e);
      }
    }
    function onWindowListChanged() {
      try {
        windowIcon.name = Qt.binding(getAppIconName);
        windowIconVertical.name = Qt.binding(getAppIconName);
      } catch (e) {
        Logger.w("ActiveWindow", "Error in onWindowListChanged:", e);
      }
    }
  }
}
