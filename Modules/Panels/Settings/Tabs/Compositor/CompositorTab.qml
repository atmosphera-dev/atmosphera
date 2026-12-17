pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Services.Compositor
import qs.Widgets

ColumnLayout {
  id: root

  spacing: Style.marginM
  visible: CompositorService.isNiri

  Component.onCompleted: NiriSnippetsService.refresh()

  NHeader {
    label: I18n.tr("panels.compositor.snippets-title")
    description: I18n.tr("panels.compositor.snippets-description")
  }

  NBox {
    Layout.fillWidth: true
    color: AtmoColor.mSurface
    implicitHeight: folders.implicitHeight + 2 * Style.marginL

    ColumnLayout {
      id: folders
      anchors.fill: parent
      anchors.margins: Style.marginL
      spacing: Style.marginM

      NLabel {
        label: I18n.tr("panels.compositor.folders-label")
        description: I18n.tr("panels.compositor.folders-description")
      }

      RowLayout {
        spacing: Style.marginS

        NButton {
          text: I18n.tr("common.refresh")
          icon: Icon.refresh
          outlined: true
          keyboardAccessible: true
          onClicked: NiriSnippetsService.refresh()
        }

        NButton {
          text: I18n.tr("panels.compositor.open-user-folder")
          icon: Icon.folderOpen
          outlined: true
          keyboardAccessible: true
          onClicked: Quickshell.execDetached(["sh", "-c", 'mkdir -p -- "$1" && exec xdg-open "$1"', "sh", NiriSnippetsService.userDirectory])
        }

        Item {
          Layout.fillWidth: true
        }
      }
    }
  }

  NBox {
    Layout.fillWidth: true
    color: AtmoColor.mSurface
    implicitHeight: empty.implicitHeight + 2 * Style.marginL
    visible: NiriSnippetsService.entries.length === 0

    NText {
      id: empty
      anchors.fill: parent
      anchors.margins: Style.marginL
      text: I18n.tr("panels.compositor.empty")
      color: AtmoColor.mOnSurfaceVariant
    }
  }

  Repeater {
    model: NiriSnippetsService.entries.length

    NBox {
      id: row
      required property int index
      readonly property var snippet: NiriSnippetsService.entries[row.index]
      Layout.fillWidth: true
      color: AtmoColor.mSurface
      implicitHeight: details.implicitHeight + 2 * Style.marginL

      ColumnLayout {
        id: details
        anchors.fill: parent
        anchors.margins: Style.marginL
        spacing: Style.marginM

        RowLayout {
          Layout.fillWidth: true
          spacing: Style.marginM

          ColumnLayout {
            Layout.fillWidth: true
            spacing: Style.marginXXS

            NText {
              Layout.fillWidth: true
              text: row.snippet?.name ?? ""
              pointSize: Style.fontSizeL
              font.weight: Style.fontWeightSemiBold
            }

            NText {
              Layout.fillWidth: true
              text: row.snippet?.description ?? ""
              color: AtmoColor.mOnSurfaceVariant
              pointSize: Style.fontSizeS
              visible: text !== ""
            }
          }

          Rectangle {
            implicitWidth: badge.implicitWidth + 2 * Style.marginS
            implicitHeight: badge.implicitHeight + 2 * Style.marginXS
            radius: height / 2
            color: AtmoColor.mSurfaceVariant

            NText {
              id: badge
              anchors.centerIn: parent
              text: row.snippet?.overridesSystem ? I18n.tr("panels.compositor.user-override") : row.snippet?.source === "system" ? I18n.tr("panels.compositor.system-source") : I18n.tr("panels.compositor.user-source")
              pointSize: Style.fontSizeS
              color: AtmoColor.mOnSurface
            }
          }

          NToggle {
            Layout.fillWidth: false
            Accessible.name: row.snippet?.name ?? ""
            Accessible.description: row.snippet?.description ?? ""
            checked: row.snippet?.enabled === true
            enabled: !!row.snippet && !NiriSnippetsService.busy
            onToggled: checked => NiriSnippetsService.setSnippetEnabled(row.snippet.id, checked)
          }
        }

        NText {
          Layout.fillWidth: true
          text: row.snippet?.error ?? ""
          color: AtmoColor.mError
          pointSize: Style.fontSizeS
          wrapMode: Text.Wrap
          visible: text !== ""
        }
      }
    }
  }
}
