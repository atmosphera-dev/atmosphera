pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Modules.Panels.Settings
import qs.Services.Theming
import qs.Services.UI
import qs.Widgets

SmartPanel {
  id: root

  preferredWidth: 800 * Style.uiScaleRatio
  preferredHeight: 650 * Style.uiScaleRatio
  preferredWidthRatio: 0.5
  preferredHeightRatio: 0.5

  // Positioning
  readonly property string screenBarPosition: Settings.getBarPositionForScreen(screen?.name)
  readonly property string panelPosition: {
    if (Settings.data.wallpaper.panelPosition === "follow_bar") {
      if (screenBarPosition === "left" || screenBarPosition === "right") {
        return `center_${screenBarPosition}`;
      } else {
        return `${screenBarPosition}_center`;
      }
    } else {
      return Settings.data.wallpaper.panelPosition;
    }
  }
  panelAnchorHorizontalCenter: panelPosition === "center" || panelPosition.endsWith("_center")
  panelAnchorVerticalCenter: panelPosition === "center"
  panelAnchorLeft: panelPosition !== "center" && panelPosition.endsWith("_left")
  panelAnchorRight: panelPosition !== "center" && panelPosition.endsWith("_right")
  panelAnchorBottom: panelPosition.startsWith("bottom_")
  panelAnchorTop: panelPosition.startsWith("top_")

  // Store direct reference to content for instant access
  property var contentItem: null
  contentOwnsNavigation: true

  panelContent: Rectangle {
    id: panelContent

    property string selectedScreenName: root.screen?.name ?? ""
    readonly property int currentScreenIndex: Quickshell.screens.findIndex(output => output.name === selectedScreenName)
    property var currentScreen: Quickshell.screens[currentScreenIndex]
    readonly property var pluginSource: WallpaperSources.activeSource
    property int appearanceTabIndex: 0
    readonly property bool headerScreensStripAvailable: !Settings.data.wallpaper.setWallpaperOnAllMonitors || Settings.data.wallpaper.enableMultiMonitorDirectories
    readonly property bool headerDevicesButtonVisible: Quickshell.screens.length > 1 || Settings.data.wallpaper.enableMultiMonitorDirectories

    Component.onCompleted: {
      root.contentItem = panelContent;
    }

    function focusSource() {
      sourceView.forceActiveFocus();
    }

    function focusFilter() {
      if (searchInput.inputItem?.visible)
        searchInput.inputItem.forceActiveFocus();
    }

    NScopedShortcut {
      scope: panelContent
      sequence: "Ctrl+F"
      enabled: root.keyboardActive && !root.isClosing && !PanelService.isKeybindRecording
      onActivated: panelContent.focusFilter()
    }

    function selectScreen(index) {
      const output = Quickshell.screens[index];
      if (!output)
        return false;
      selectedScreenName = output.name;
      return true;
    }

    function selectSource(key) {
      WallpaperSources.selectSource(key);
    }

    color: "transparent"

    // Solid color picker dialog
    NColorPickerDialog {
      id: solidColorPicker
      feedback: root.panelFeedback
      screen: root.screen
      selectedColor: Settings.data.wallpaper.solidColor
      onColorSelected: color => WallpaperService.setSolidColor(color.toString())
    }

    // Focus management
    Connections {
      target: root
      function onOpened() {
        // Ensure contentItem is set
        if (!root.contentItem) {
          root.contentItem = panelContent;
        }
        panelContent.appearanceTabIndex = Settings.data.colorSchemes.darkMode ? 1 : 0;
        WallpaperService.wallpaperSelectionAppearance = panelContent.appearanceTabIndex === 1 ? "dark" : "light";
        Qt.callLater(panelContent.pluginSource ? panelContent.focusSource : panelContent.focusFilter);
      }
    }

    ColumnLayout {
      anchors.fill: parent
      anchors.margins: Style.marginL
      spacing: Style.marginM

      // Header
      NBox {
        Layout.fillWidth: true
        Layout.preferredHeight: headerColumn.implicitHeight + Style.margin2L
        color: AtmoColor.mSurfaceVariant

        ColumnLayout {
          id: headerColumn
          anchors.fill: parent
          anchors.margins: Style.marginL
          spacing: Style.marginM

          RowLayout {
            Layout.fillWidth: true
            spacing: Style.marginM

            AtmoIcon {
              icon: Icon.settingsWallpaperSelector
              pointSize: Style.fontSizeXXL
              color: AtmoColor.mPrimary
            }

            NText {
              text: I18n.tr("wallpaper.panel.title")
              pointSize: Style.fontSizeL
              font.weight: Style.fontWeightBold
              color: AtmoColor.mOnSurface
              Layout.fillWidth: true
            }

            AtmoIconButton {
              tooltipApi: root.panelFeedback
              visible: Settings.data.wallpaper.enabled
              icon: Icon.darkMode
              tooltipText: Settings.data.wallpaper.linkLightAndDarkWallpapers ? I18n.tr("wallpaper.panel.header-separate-light-dark-tooltip") : I18n.tr("wallpaper.panel.header-link-light-dark-tooltip")
              baseSize: Style.baseWidgetSize * 0.8
              colorBg: !Settings.data.wallpaper.linkLightAndDarkWallpapers ? AtmoColor.mPrimary : AtmoColor.smartAlpha(AtmoColor.mSurfaceVariant)
              colorFg: !Settings.data.wallpaper.linkLightAndDarkWallpapers ? AtmoColor.mOnPrimary : AtmoColor.mPrimary
              onClicked: Settings.data.wallpaper.linkLightAndDarkWallpapers = !Settings.data.wallpaper.linkLightAndDarkWallpapers
            }

            AtmoIconButton {
              tooltipApi: root.panelFeedback
              visible: Settings.data.wallpaper.enabled && panelContent.headerDevicesButtonVisible
              icon: Icon.devices
              tooltipText: Settings.data.wallpaper.setWallpaperOnAllMonitors ? I18n.tr("wallpaper.panel.header-devices-apply-all-tooltip") : I18n.tr("wallpaper.panel.header-devices-per-monitor-tooltip")
              baseSize: Style.baseWidgetSize * 0.8
              colorBg: !Settings.data.wallpaper.setWallpaperOnAllMonitors ? AtmoColor.mPrimary : AtmoColor.smartAlpha(AtmoColor.mSurfaceVariant)
              colorFg: !Settings.data.wallpaper.setWallpaperOnAllMonitors ? AtmoColor.mOnPrimary : AtmoColor.mPrimary
              onClicked: Settings.data.wallpaper.setWallpaperOnAllMonitors = !Settings.data.wallpaper.setWallpaperOnAllMonitors
            }

            AtmoIconButton {
              tooltipApi: root.panelFeedback
              icon: Icon.palette
              tooltipText: I18n.tr("wallpaper.panel.solid-color-tooltip")
              baseSize: Style.baseWidgetSize * 0.8
              colorBg: Settings.data.wallpaper.useSolidColor ? AtmoColor.mPrimary : AtmoColor.mSurfaceVariant
              colorFg: Settings.data.wallpaper.useSolidColor ? AtmoColor.mOnPrimary : AtmoColor.mPrimary
              onClicked: solidColorPicker.open()
            }

            AtmoIconButton {
              tooltipApi: root.panelFeedback
              icon: Icon.settings
              tooltipText: I18n.tr("panels.wallpaper.settings-title")
              baseSize: Style.baseWidgetSize * 0.8
              onClicked: {
                var settingsPanel = PanelService.getPanel("settingsPanel", screen);
                settingsPanel.openToTab(SettingsPanel.Tab.Wallpaper, -1);
              }
            }

            AtmoIconButton {
              tooltipApi: root.panelFeedback
              icon: Icon.close
              tooltipText: I18n.tr("common.close")
              baseSize: Style.baseWidgetSize * 0.8
              onClicked: root.close()
            }
          }

          NDivider {
            Layout.fillWidth: true
          }

          NTabBar {
            id: appearanceTabBar
            visible: Settings.data.wallpaper.enabled && !Settings.data.wallpaper.linkLightAndDarkWallpapers
            Layout.fillWidth: true
            currentIndex: panelContent.appearanceTabIndex
            spacing: Style.marginM
            distributeEvenly: true

            requestIndexChange: index => {
              panelContent.appearanceTabIndex = index;
              WallpaperService.wallpaperSelectionAppearance = index === 1 ? "dark" : "light";
              Settings.data.colorSchemes.darkMode = index === 1;
            }

            NTabButton {
              text: I18n.tr("wallpaper.panel.appearance-light-tab")
              tabIndex: 0
              checked: appearanceTabBar.currentIndex === 0
            }
            NTabButton {
              text: I18n.tr("wallpaper.panel.appearance-dark-tab")
              tabIndex: 1
              checked: appearanceTabBar.currentIndex === 1
            }
          }

          NTabBar {
            id: screenTabBar
            visible: panelContent.headerScreensStripAvailable
            Layout.fillWidth: true
            currentIndex: panelContent.currentScreenIndex
            requestIndexChange: index => panelContent.selectScreen(index)
            spacing: Style.marginM
            distributeEvenly: true

            Repeater {
              model: Quickshell.screens
              NTabButton {
                required property var modelData
                required property int index
                text: modelData.name || `Screen ${index + 1}`
                tabIndex: index
                checked: panelContent.currentScreenIndex === index
              }
            }
          }

          // Unified search input and source
          RowLayout {
            Layout.fillWidth: true
            spacing: Style.marginM

            NTextInput {
              id: searchInput
              tooltipApi: root.panelFeedback
              placeholderText: sourceView.filterPlaceholder || I18n.tr("placeholders.search-wallpapers")
              fontSize: Style.fontSizeM
              Layout.fillWidth: true

              NInputGuard {
                target: searchInput
                focusTarget: searchInput.inputItem
              }
              Keys.onPressed: event => {
                if (!Keybinds.lockEditingEvent(event) && Keybinds.pickerNavigationCommand(event, Settings.data.general.keybinds) === 'down') {
                  panelContent.focusSource();
                  event.accepted = true;
                }
              }
            }

            AtmoIconButton {
              tooltipApi: root.panelFeedback
              icon: Icon.colorSwatch
              tooltipText: Settings.data.colorSchemes.useWallpaperColors ? I18n.tr("wallpaper.panel.color-extraction-enabled") : I18n.tr("wallpaper.panel.color-extraction-disabled")
              baseSize: Style.baseWidgetSize * 0.8
              onClicked: {
                Settings.data.colorSchemes.useWallpaperColors = !Settings.data.colorSchemes.useWallpaperColors;
                if (Settings.data.colorSchemes.useWallpaperColors) {
                  AppThemeService.generate();
                } else {
                  ColorSchemeService.setPredefinedScheme(Settings.data.colorSchemes.predefinedScheme);
                }
              }
            }

            NComboBox {
              id: colorSchemeComboBox
              tooltipApi: root.panelFeedback
              Layout.fillWidth: false
              Layout.minimumWidth: 200
              minimumWidth: 200

              property bool _initialized: false
              property bool _userChanging: false
              Component.onCompleted: Qt.callLater(() => {
                _initialized = true;
              })

              model: Settings.data.colorSchemes.useWallpaperColors ? TemplateProcessor.schemeTypes : ColorSchemeService.schemes.map(s => ({
                "key": ColorSchemeService.getBasename(s),
                "name": ColorSchemeService.getBasename(s)
              }))
              currentKey: Settings.data.colorSchemes.useWallpaperColors ? Settings.data.colorSchemes.generationMethod : Settings.data.colorSchemes.predefinedScheme
              onCurrentKeyChanged: {
                if (!_initialized)
                  return;
                if (_userChanging) {
                  _userChanging = false;
                  return;
                }
                schemeGlowAnimation.restart();
              }
              onSelected: key => {
                _userChanging = true;
                if (Settings.data.colorSchemes.useWallpaperColors) {
                  Settings.data.colorSchemes.generationMethod = key;
                  AppThemeService.generate();
                } else {
                  ColorSchemeService.setPredefinedScheme(key);
                }
                Qt.callLater(() => {
                  _userChanging = false;
                });
              }

              SequentialAnimation {
                id: schemeGlowAnimation
                NumberAnimation {
                  target: colorSchemeComboBox
                  property: "opacity"
                  to: 0.3
                  duration: Style.animationSlow
                  easing.type: Easing.OutCubic
                }
                NumberAnimation {
                  target: colorSchemeComboBox
                  property: "opacity"
                  to: 1.0
                  duration: Style.animationSlow
                  easing.type: Easing.InCubic
                }
              }
            }

            NComboBox {
              id: sourceComboBox
              tooltipApi: root.panelFeedback
              Layout.fillWidth: false
              model: WallpaperSources.entries
              showIcons: true
              currentKey: panelContent.pluginSource?.key ?? ""
              onSelected: key => panelContent.selectSource(key)
            }

            AtmoIconButton {
              objectName: "wallpaperSourceSettings"
              tooltipApi: root.panelFeedback
              icon: Icon.settings
              tooltipText: I18n.tr("panels.plugins.plugin-settings-title", {
                                     plugin: WallpaperSources.settingsManifest?.name ?? ""
                                   })
              baseSize: Style.baseWidgetSize * 0.8
              visible: !!WallpaperSources.settingsManifest
              onClicked: WallpaperSources.openSettings(root.screen)
            }
          }
        }
      }

      NBox {
        Layout.fillWidth: true
        Layout.fillHeight: true
        color: AtmoColor.mSurfaceVariant

        WallpaperSourceView {
          id: sourceView
          anchors.fill: parent
          anchors.margins: Style.marginL
          source: panelContent.pluginSource
          screenName: panelContent.currentScreen?.name ?? ""
          filterText: searchInput.text
          active: !!source && root.isPanelOpen && !root.isClosing
          allOutputs: Settings.data.wallpaper.setWallpaperOnAllMonitors
          appearance: panelContent.appearanceTabIndex === 1 ? "dark" : "light"
          hostId: "wallpaper:" + (root.screen?.name ?? "")
        }
      }
    }
  }
}
