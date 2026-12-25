import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Services.Plugins
import qs.Widgets

// One plugin of the catalog in the Available page.
NBox {
  id: root

  required property var plugin
  property var tooltipApi: null
  property bool installing: false
  // Text about the newer shell it needs, or empty. The install itself decides.
  property string requirement: ""
  readonly property real descriptionWidth: contentColumn.width

  signal installRequested

  // Also measures the rows that aren't built, so both wrap alike.
  component Description: NText {
    font.pointSize: Style.fontSizeXS
    wrapMode: Text.WordWrap
    maximumLineCount: 2
    elide: Text.ElideRight
  }

  implicitHeight: Math.round(contentColumn.implicitHeight + Style.margin2L)
  color: AtmoColor.mSurface

  function stripAuthorEmail(author) {
    if (!author)
      return "";
    var lastBracket = author.lastIndexOf("<");
    if (lastBracket >= 0) {
      return author.substring(0, lastBracket).trim();
    }
    return author;
  }

  ColumnLayout {
    id: contentColumn
    anchors.fill: parent
    anchors.margins: Style.marginL
    spacing: Style.marginS

    RowLayout {
      spacing: Style.marginM
      Layout.fillWidth: true

      AtmoIcon {
        icon: Icon.plugin
        pointSize: Style.fontSizeL
        color: AtmoColor.mPrimary
      }

      NText {
        text: root.plugin.name
        color: AtmoColor.mPrimary
        elide: Text.ElideRight
      }

      // Official badge (Noctalia Team maintained)
      Rectangle {
        visible: root.plugin.official === true
        color: AtmoColor.mSecondary
        radius: Style.radiusXS
        implicitWidth: officialBadgeRow.implicitWidth + Style.margin2S
        implicitHeight: officialBadgeRow.implicitHeight + Style.margin2XS

        RowLayout {
          id: officialBadgeRow
          anchors.centerIn: parent
          spacing: Style.marginXS

          AtmoIcon {
            icon: Icon.officialPlugin
            pointSize: Style.fontSizeXXS
            color: AtmoColor.mOnSecondary
          }

          NText {
            text: I18n.tr("common.official")
            font.pointSize: Style.fontSizeXXS
            font.weight: Style.fontWeightMedium
            color: AtmoColor.mOnSecondary
          }
        }
      }

      // The newer shell it needs, beside the buttons
      NText {
        text: root.requirement
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mTertiary
        horizontalAlignment: Text.AlignRight
        Layout.fillWidth: true
      }

      // Open plugin page button
      AtmoIconButton {
        tooltipApi: root.tooltipApi
        icon: Icon.externalLink
        baseSize: Style.baseWidgetSize * 0.7
        tooltipText: I18n.tr("panels.plugins.open-plugin-page")
        onClicked: {
          var sourceUrl = root.plugin.source?.url || "";
          Qt.openUrlExternally(sourceUrl && !Registry.isMainSource(sourceUrl) ? sourceUrl : "https://noctalia.dev/plugins/" + root.plugin.id + "/");
        }
      }

      // Downloaded indicator
      AtmoIcon {
        icon: Icon.success
        pointSize: Style.baseWidgetSize * 0.5
        color: AtmoColor.mPrimary
        visible: root.plugin.downloaded === true
      }

      // Install button (only shown when not downloaded and not installing)
      AtmoIconButton {
        tooltipApi: root.tooltipApi
        visible: root.plugin.downloaded === false && !root.installing
        icon: Icon.download
        baseSize: Style.baseWidgetSize * 0.7
        tooltipText: I18n.tr("common.install")
        onClicked: root.installRequested()
      }

      // Installing spinner
      NBusyIndicator {
        visible: !root.plugin.downloaded && root.installing
        size: Style.baseWidgetSize * 0.5
        running: visible
      }
    }

    // Description
    Description {
      visible: root.plugin.description !== ""
      text: root.plugin.description
      color: AtmoColor.mOnSurface
      Layout.fillWidth: true
    }

    // Details row
    RowLayout {
      spacing: Style.marginS
      Layout.fillWidth: true

      NText {
        text: "v" + root.plugin.version
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      NText {
        text: "•"
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      NText {
        text: root.stripAuthorEmail(root.plugin.author)
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      NText {
        text: "•"
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      NText {
        text: root.plugin.source ? root.plugin.source.name : ""
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      NText {
        visible: !!root.plugin.lastUpdated
        text: "•"
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      NText {
        visible: !!root.plugin.lastUpdated
        text: root.plugin.lastUpdated ? Time.formatRelativeTime(new Date(root.plugin.lastUpdated)) : ""
        font.pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurfaceVariant
      }

      Item {
        Layout.fillWidth: true
      }
    }
  }
}
