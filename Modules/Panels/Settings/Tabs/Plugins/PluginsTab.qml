import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Services.UI
import qs.Widgets

ColumnLayout {
  id: root

  property var feedback: null
  // The Flickable this page scrolls in; see AvailableSubTab
  property var viewport: undefined
  spacing: 0

  NTabBar {
    id: subTabBar
    changeAdmission: SettingsPanelService.admitPresentationChange
    Layout.fillWidth: true
    Layout.bottomMargin: Style.marginM
    distributeEvenly: true
    currentIndex: tabView.currentIndex

    NTabButton {
      text: I18n.tr("common.installed")
      tabIndex: 0
      checked: subTabBar.currentIndex === 0
    }
    NTabButton {
      text: I18n.tr("common.available")
      tabIndex: 1
      checked: subTabBar.currentIndex === 1
    }
    NTabButton {
      text: I18n.tr("common.sources")
      tabIndex: 2
      checked: subTabBar.currentIndex === 2
    }
  }

  Item {
    Layout.fillWidth: true
    Layout.preferredHeight: Style.marginL
  }

  NTabView {
    id: tabView
    currentIndex: subTabBar.currentIndex

    InstalledSubTab {
      feedback: root.feedback
    }
    AvailableSubTab {
      feedback: root.feedback
      viewport: root.viewport
    }
    SourcesSubTab {
      feedback: root.feedback
    }
  }
}
