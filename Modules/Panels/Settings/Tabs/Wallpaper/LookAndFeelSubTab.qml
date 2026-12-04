import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../../../../Helpers/WallpaperDrawer.js" as WallpaperDrawer
import qs.Commons
import qs.Services.UI
import qs.Widgets

ColumnLayout {
  id: root
  spacing: Style.marginL
  Layout.fillWidth: true
  enabled: Settings.data.wallpaper.enabled

  property var screen

  function setTransitionEnabled(transition, enabled) {
    Settings.data.wallpaper.transitionType = WallpaperDrawer.toggleTransition(Settings.data.wallpaper.transitionType, transition, enabled);
  }
  readonly property var parallax: Settings.data.wallpaper.parallax

  NComboBox {
    label: I18n.tr("panels.wallpaper.workspace-mode-label")
    description: I18n.tr("panels.wallpaper.workspace-mode-description")
    model: [
      {
        key: "shared",
        name: I18n.tr("panels.wallpaper.workspace-mode-shared")
      },
      {
        key: "perWorkspace",
        name: I18n.tr("panels.wallpaper.workspace-mode-per-workspace")
      }
    ]
    currentKey: Settings.data.wallpaper.workspaceMode
    onSelected: key => Settings.data.wallpaper.workspaceMode = key
    defaultValue: Settings.getDefaultValue("wallpaper.workspaceMode")
  }

  NComboBox {
    label: I18n.tr("panels.wallpaper.look-feel-fill-mode-label")
    description: I18n.tr("panels.wallpaper.look-feel-fill-mode-description")
    model: WallpaperService.fillModeModel
    currentKey: Settings.data.wallpaper.fillMode
    onSelected: key => Settings.data.wallpaper.fillMode = key
    defaultValue: Settings.getDefaultValue("wallpaper.fillMode")
  }

  RowLayout {
    NLabel {
      label: I18n.tr("bar.audio-visualizer.color-name-label")
      description: I18n.tr("panels.wallpaper.look-feel-fill-color-description")
      Layout.alignment: Qt.AlignTop
    }

    NColorPicker {
      screen: root.screen
      selectedColor: Settings.data.wallpaper.fillColor
      onColorSelected: color => Settings.data.wallpaper.fillColor = String(color)
    }
  }

  NDivider {
    Layout.fillWidth: true
  }

  ColumnLayout {
    spacing: Style.marginS
    Layout.fillWidth: true

    NLabel {
      label: I18n.tr("panels.wallpaper.look-feel-transition-type-label")
      description: I18n.tr("panels.wallpaper.look-feel-transition-type-description")
    }

    Repeater {
      model: ["fade", "none"]

      NCheckbox {
        required property string modelData
        label: modelData === "none" ? I18n.tr("common.none") : I18n.tr("wallpaper.transitions.fade")
        labelSize: Style.fontSizeM
        checked: Settings.data.wallpaper.transitionType.includes(modelData)
        onToggled: function updateTransition(checked) {
          root.setTransitionEnabled(modelData, checked);
        }
      }
    }
  }

  NDivider {
    Layout.fillWidth: true
  }

  NToggle {
    label: I18n.tr("panels.wallpaper.look-feel-skip-startup-transition-label")
    description: I18n.tr("panels.wallpaper.look-feel-skip-startup-transition-description")
    checked: Settings.data.wallpaper.skipStartupTransition
    onToggled: Settings.data.wallpaper.skipStartupTransition = checked
  }

  NValueSlider {
    Layout.fillWidth: true
    label: I18n.tr("panels.wallpaper.look-feel-transition-duration-label")
    description: I18n.tr("panels.wallpaper.look-feel-transition-duration-description")
    from: 500
    to: 10000
    stepSize: 100
    showReset: true
    value: Settings.data.wallpaper.transitionDuration
    onMoved: value => Settings.data.wallpaper.transitionDuration = value
    text: (Settings.data.wallpaper.transitionDuration / 1000).toFixed(1) + "s"
    defaultValue: Settings.getDefaultValue("wallpaper.transitionDuration")
  }

  NDivider {
    Layout.fillWidth: true
  }

  NToggle {
    label: I18n.tr("panels.wallpaper.parallax-label")
    description: I18n.tr("panels.wallpaper.parallax-description")
    checked: root.parallax.enabled
    onToggled: root.parallax.enabled = checked
  }

  ColumnLayout {
    Layout.fillWidth: true
    spacing: Style.marginL
    visible: root.parallax.enabled

    NValueSlider {
      Layout.fillWidth: true
      label: I18n.tr("panels.wallpaper.parallax-amount-label")
      description: I18n.tr("panels.wallpaper.parallax-amount-description")
      from: 0
      to: 200
      stepSize: 1
      showReset: true
      value: root.parallax.amount
      onMoved: value => root.parallax.amount = value
      text: root.parallax.amount + " px"
      defaultValue: Settings.getDefaultValue("wallpaper.parallax.amount")
    }

    NValueSlider {
      Layout.fillWidth: true
      label: I18n.tr("panels.wallpaper.parallax-duration-label")
      from: 0
      to: 2000
      stepSize: 10
      showReset: true
      value: root.parallax.duration
      onMoved: value => root.parallax.duration = value
      text: root.parallax.duration + " ms"
      defaultValue: Settings.getDefaultValue("wallpaper.parallax.duration")
    }

    NComboBox {
      label: I18n.tr("panels.wallpaper.parallax-easing-label")
      model: WallpaperService.parallaxEasingModel
      currentKey: root.parallax.easing
      onSelected: key => root.parallax.easing = key
      defaultValue: Settings.getDefaultValue("wallpaper.parallax.easing")
    }

    NToggle {
      label: I18n.tr("panels.wallpaper.parallax-invert-label")
      checked: root.parallax.invert
      onToggled: root.parallax.invert = checked
    }

    NToggle {
      label: I18n.tr("panels.wallpaper.parallax-auto-zoom-label")
      description: I18n.tr("panels.wallpaper.parallax-auto-zoom-description")
      checked: root.parallax.autoZoom
      onToggled: root.parallax.autoZoom = checked
    }

    NValueSlider {
      Layout.fillWidth: true
      label: I18n.tr("panels.wallpaper.parallax-zoom-label")
      from: 1
      to: 2
      stepSize: 0.01
      showReset: true
      value: root.parallax.zoom
      onMoved: value => root.parallax.zoom = value
      text: root.parallax.zoom.toFixed(2) + "x"
      defaultValue: Settings.getDefaultValue("wallpaper.parallax.zoom")
    }
  }
}
