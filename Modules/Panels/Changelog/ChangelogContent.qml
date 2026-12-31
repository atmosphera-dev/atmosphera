import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: contentRoot
  spacing: Style.marginM

  // The installed version, the version it was updated from (empty for a new
  // install) and the notes, whose relative links and images start at notesUrl.
  property string version: ""
  property string previousVersion: ""
  property string notes: ""
  property string notesUrl: ""
  readonly property bool hasPreviousVersion: previousVersion.length > 0
  // By default the notes scroll below the title. A host that scrolls all of
  // this itself turns that off and says which view it scrolls in.
  property bool scrollsNotes: true
  property NScrollView viewport: null

  function colorizeHeaders(text) {
    if (!text)
      return "";
    const color = AtmoColor.mPrimary;
    return text.replace(/^# (.*)$/gm, `<br/><h1 style="color:${color}">$1</h1><br/>`).replace(/^## (.*)$/gm, `<br/><h2 style="color:${color}">$1</h2><br/>`);
  }

  readonly property string notesText: colorizeHeaders(notes)

  readonly property string subtitleText: hasPreviousVersion ? I18n.tr("changelog.panel.subtitle-updated", {
                                                                        "previousVersion": previousVersion
                                                                      }) : I18n.tr("changelog.panel.subtitle-fresh")

  RowLayout {
    Layout.fillWidth: true
    spacing: Style.marginM

    AtmoIcon {
      icon: Icon.changelog
      color: AtmoColor.mPrimary
      pointSize: Style.fontSizeXXL
    }

    ColumnLayout {
      Layout.fillWidth: true
      spacing: Style.marginXS

      NText {
        text: I18n.tr("changelog.panel.title", {
                        "version": contentRoot.version
                      })
        pointSize: Style.fontSizeXL
        font.weight: Style.fontWeightBold
        color: AtmoColor.mPrimary
        wrapMode: Text.WordWrap
      }

      NText {
        text: subtitleText
        color: AtmoColor.mOnSurface
        opacity: Style.opacityMedium
        wrapMode: Text.WordWrap
      }
    }
  }

  Rectangle {
    clip: true
    Layout.fillWidth: true
    color: Qt.alpha(AtmoColor.mPrimary, 0.08)
    radius: Style.radiusS
    border.color: AtmoColor.mPrimary
    border.width: Style.borderS

    RowLayout {
      anchors.fill: parent
      anchors.margins: Style.marginM
      spacing: Style.marginS

      NText {
        text: hasPreviousVersion ? previousVersion : I18n.tr("changelog.panel.version-new-user")
        font.weight: Style.fontWeightSemiBold
        color: AtmoColor.mPrimary
      }

      AtmoIcon {
        icon: Icon.uiArrowRight
        color: AtmoColor.mPrimary
      }

      NText {
        text: contentRoot.version
        font.weight: Style.fontWeightSemiBold
        color: AtmoColor.mPrimary
      }
    }
  }

  NDivider {
    Layout.fillWidth: true
  }

  Loader {
    active: contentRoot.scrollsNotes
    visible: active
    Layout.fillWidth: true
    Layout.fillHeight: true
    sourceComponent: NScrollView {
      id: releaseScrollView
      horizontalPolicy: ScrollBar.AlwaysOff
      verticalPolicy: ScrollBar.AsNeeded
      padding: 0

      ReleaseNotes {
        width: releaseScrollView.availableWidth
        viewport: releaseScrollView
        text: contentRoot.notesText
        baseUrl: contentRoot.notesUrl
      }
    }
  }

  Loader {
    active: !contentRoot.scrollsNotes
    visible: active
    Layout.fillWidth: true
    sourceComponent: ReleaseNotes {
      viewport: contentRoot.viewport
      text: contentRoot.notesText
      baseUrl: contentRoot.notesUrl
    }
  }
}
