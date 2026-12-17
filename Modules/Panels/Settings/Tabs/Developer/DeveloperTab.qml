pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Services.System
import qs.Widgets

ColumnLayout {
  id: root

  readonly property bool supported: DevModeService.fuseAvailable && !DevModeService.nixUnsupported
  readonly property bool canAct: DevModeService.statusLoaded && !DevModeService.busy
  property bool confirmResetAll: false
  spacing: Style.marginM

  Component.onCompleted: DevModeService.refreshStatus()

  component Card: NBox {
    id: card
    default property alias content: body.data

    Layout.fillWidth: true
    implicitHeight: body.implicitHeight + Style.margin2M
    color: AtmoColor.mSurface

    ColumnLayout {
      id: body
      anchors.fill: parent
      anchors.margins: Style.marginM
      spacing: Style.marginM
    }
  }

  component Action: NButton {
    keyboardAccessible: true
    outlined: true
  }

  component Notice: NLabel {
    id: notice
    property color accent: AtmoColor.mError
    labelColor: accent
    iconColor: accent
  }

  component ErrorDetails: TextEdit {
    Layout.fillWidth: true
    visible: text !== ""
    color: AtmoColor.mOnSurface
    font.family: Settings.data.ui.fontFixed
    font.pointSize: Math.max(1, Style.fontSizeS * Style.uiScaleRatio * Settings.data.ui.fontFixedScale)
    readOnly: true
    selectByMouse: true
    textFormat: Text.PlainText
    wrapMode: TextEdit.Wrap
  }

  component Badge: Rectangle {
    id: badge
    property alias text: caption.text
    property color accent: AtmoColor.mPrimary

    implicitWidth: caption.implicitWidth + Style.margin2S
    implicitHeight: caption.implicitHeight + Style.margin2XS
    radius: Style.iRadiusS
    color: Qt.alpha(accent, Style.opacityLight)

    NText {
      id: caption
      anchors.centerIn: parent
      pointSize: Style.fontSizeS
      color: badge.accent
      textFormat: Text.PlainText
    }
  }

  Card {
    visible: DevModeService.safeMode
    border.color: AtmoColor.mError

    Notice {
      icon: "alert-triangle"
      label: I18n.tr("panels.developer.safe-mode-title")
      description: I18n.tr("panels.developer.safe-mode-description")
    }

    ErrorDetails {
      text: DevModeService.safeModeError
    }

    NText {
      Layout.fillWidth: true
      visible: DevModeService.mountBusy
      text: I18n.tr("panels.developer.mount-busy")
      color: AtmoColor.mError
      wrapMode: Text.WordWrap
    }

    RowLayout {
      Layout.fillWidth: true
      spacing: Style.marginS

      Action {
        text: I18n.tr("panels.developer.retry")
        enabled: root.canAct && root.supported
        onClicked: DevModeService.retry()
      }
      Action {
        text: I18n.tr("panels.developer.dismiss")
        enabled: root.canAct
        onClicked: DevModeService.dismissSafeMode()
      }
      Item {
        Layout.fillWidth: true
      }
    }
  }

  Card {
    visible: DevModeService.lastActionError !== ""
    border.color: AtmoColor.mError

    Notice {
      icon: "alert-triangle"
      label: I18n.tr("panels.developer.action-failed")
    }

    ErrorDetails {
      text: DevModeService.lastActionError
    }

    Action {
      text: I18n.tr("panels.developer.dismiss")
      enabled: root.canAct
      onClicked: DevModeService.clearActionError()
    }
  }

  Card {
    visible: DevModeService.lastReloadError !== ""
    border.color: AtmoColor.mError

    Notice {
      icon: "alert-triangle"
      label: I18n.tr("panels.developer.reload-failed")
      description: I18n.tr("panels.developer.reload-description")
    }

    ErrorDetails {
      text: DevModeService.lastReloadError
    }

    Action {
      text: I18n.tr("panels.developer.dismiss")
      onClicked: DevModeService.clearReloadError()
    }
  }

  Card {
    visible: DevModeService.active && DevModeService.upstreamVersionChanged
    border.color: AtmoColor.mPrimary

    Notice {
      accent: AtmoColor.mPrimary
      icon: "info-circle"
      label: I18n.tr("panels.developer.upstream-title")
      description: I18n.tr("panels.developer.upstream-description", {
                             "systemVersion": DevModeService.systemVersion,
                             "mountVersion": DevModeService.mountVersion
                           })
    }

    Action {
      text: I18n.tr("panels.developer.restart")
      enabled: root.canAct && root.supported
      onClicked: DevModeService.enable()
    }
  }

  Card {
    NToggle {
      label: I18n.tr("panels.developer.mode")
      description: I18n.tr("panels.developer.description")
      checked: DevModeService.enabled
      enabled: root.canAct && (DevModeService.enabled || root.supported)

      onToggled: checked => {
        if (checked)
          DevModeService.enable();
        else
          DevModeService.disable();
      }
    }

    NText {
      Layout.fillWidth: true
      visible: !DevModeService.statusLoaded || !root.supported
      color: AtmoColor.mOnSurface
      wrapMode: Text.WordWrap
      text: {
        if (!DevModeService.statusLoaded)
          return I18n.tr("panels.developer.loading");
        if (!DevModeService.fuseAvailable)
          return I18n.tr("panels.developer.missing-fuse");
        return I18n.tr("panels.developer.unsupported-lower");
      }
    }

    NDivider {
      Layout.fillWidth: true
      Layout.preferredHeight: Style.borderS
    }

    RowLayout {
      Layout.fillWidth: true
      spacing: Style.marginS

      NText {
        Layout.fillWidth: true
        text: I18n.tr("panels.developer.status")
        font.weight: Style.fontWeightSemiBold
      }

      Badge {
        visible: DevModeService.statusLoaded
        accent: DevModeService.safeMode ? AtmoColor.mError : DevModeService.active ? AtmoColor.mPrimary : AtmoColor.mOnSurfaceVariant
        text: {
          if (DevModeService.safeMode)
            return I18n.tr("panels.developer.safe-mode");
          return DevModeService.active ? I18n.tr("panels.developer.active") : I18n.tr("panels.developer.off");
        }
      }
    }

    NText {
      Layout.fillWidth: true
      visible: DevModeService.mountBusy && !DevModeService.safeMode
      text: I18n.tr("panels.developer.mount-busy")
      color: AtmoColor.mError
      wrapMode: Text.WordWrap
    }

    ColumnLayout {
      Layout.fillWidth: true
      visible: DevModeService.mergedDir !== ""
      spacing: Style.marginXXS

      NText {
        text: I18n.tr("panels.developer.merged-folder")
        font.weight: Style.fontWeightSemiBold
      }

      NText {
        Layout.fillWidth: true
        text: DevModeService.mergedDir
        textFormat: Text.PlainText
        family: Settings.data.ui.fontFixed
        pointSize: Style.fontSizeS
        wrapMode: Text.WrapAnywhere
      }
    }

    Flow {
      Layout.fillWidth: true
      Layout.preferredHeight: implicitHeight
      spacing: Style.marginS

      Action {
        text: I18n.tr("panels.developer.open-folder")
        icon: "folder-open"
        visible: DevModeService.active
        enabled: DevModeService.mergedDir !== ""
        onClicked: DevModeService.openMergedFolder()
      }
      Action {
        text: I18n.tr("panels.developer.reload")
        icon: "reload"
        visible: DevModeService.active
        onClicked: DevModeService.reload()
      }
      Action {
        text: I18n.tr("panels.developer.refresh")
        enabled: !DevModeService.busy
        onClicked: DevModeService.refreshStatus()
      }
    }
  }

  Card {
    RowLayout {
      Layout.fillWidth: true
      spacing: Style.marginS

      NText {
        text: I18n.tr("panels.developer.overrides")
        pointSize: Style.fontSizeL
        font.weight: Style.fontWeightSemiBold
      }
      Badge {
        visible: DevModeService.statusLoaded
        text: DevModeService.overrides.length.toLocaleString()
      }
      Item {
        Layout.fillWidth: true
      }
      Action {
        visible: DevModeService.overrides.length > 0 && !root.confirmResetAll
        enabled: root.canAct
        text: I18n.tr("panels.developer.reset-all")
        onClicked: root.confirmResetAll = true
      }
    }

    ColumnLayout {
      Layout.fillWidth: true
      visible: root.confirmResetAll
      spacing: Style.marginS

      NText {
        Layout.fillWidth: true
        text: I18n.tr("panels.developer.reset-all-description")
        wrapMode: Text.WordWrap
      }

      RowLayout {
        spacing: Style.marginS
        Action {
          text: I18n.tr("panels.developer.confirm-reset-all")
          backgroundColor: AtmoColor.mError
          enabled: root.canAct && DevModeService.overrides.length > 0
          onClicked: {
            root.confirmResetAll = false;
            DevModeService.resetAll();
          }
        }
        Action {
          text: I18n.tr("panels.developer.cancel")
          onClicked: root.confirmResetAll = false
        }
      }
    }

    NText {
      Layout.fillWidth: true
      visible: DevModeService.statusLoaded && DevModeService.overrides.length === 0
      text: I18n.tr("panels.developer.empty")
      color: AtmoColor.mOnSurfaceVariant
    }

    Repeater {
      model: DevModeService.overrides

      delegate: ColumnLayout {
        id: entry
        required property var modelData
        Layout.fillWidth: true
        spacing: Style.marginS

        NDivider {
          Layout.fillWidth: true
          Layout.preferredHeight: Style.borderS
        }

        RowLayout {
          Layout.fillWidth: true
          spacing: Style.marginS

          ColumnLayout {
            Layout.fillWidth: true
            spacing: Style.marginXS

            NText {
              Layout.fillWidth: true
              text: entry.modelData.path
              textFormat: Text.PlainText
              family: Settings.data.ui.fontFixed
              wrapMode: Text.WrapAnywhere
            }

            Flow {
              Layout.fillWidth: true
              Layout.preferredHeight: implicitHeight
              spacing: Style.marginXS

              Badge {
                text: I18n.tr("panels.developer." + entry.modelData.kind)
              }
              Badge {
                visible: entry.modelData.upstreamChanged
                accent: AtmoColor.mError
                text: I18n.tr("panels.developer.upstream-changed")
              }
            }
          }

          Action {
            text: I18n.tr("panels.developer.reset")
            enabled: root.canAct && !root.confirmResetAll
            onClicked: DevModeService.resetFile(entry.modelData.path)
          }
        }
      }
    }
  }

  NText {
    Layout.fillWidth: true
    text: I18n.tr("panels.developer.isolation")
    color: AtmoColor.mOnSurfaceVariant
    pointSize: Style.fontSizeS
    wrapMode: Text.WordWrap
  }
}
