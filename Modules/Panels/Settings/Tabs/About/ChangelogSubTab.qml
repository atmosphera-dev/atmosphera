import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Modules.Panels.Changelog
import qs.Services
import qs.Widgets

ColumnLayout {
  id: root
  // The scroll view of the page that this is in.
  property NScrollView viewport: null

  Layout.fillWidth: true
  Layout.fillHeight: true
  spacing: 0

  Component.onCompleted: Version.loadChangelog()

  ChangelogContent {
    scrollsNotes: false
    viewport: root.viewport
    Layout.fillWidth: true
    Layout.margins: Style.marginL
  }
}
