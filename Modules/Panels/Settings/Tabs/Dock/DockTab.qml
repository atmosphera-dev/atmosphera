import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: root

  property var feedback: null
  spacing: 0

  property int activeIndex: 0

  NTabBar {
    id: subTabBar
    Layout.fillWidth: true
    Layout.bottomMargin: Style.marginM
    distributeEvenly: true
    currentIndex: root.activeIndex
    requestIndexChange: (index, options) => {
      tabView.prepareIndex(index, options);
      root.activeIndex = index;
    }

    NTabButton {
      text: I18n.tr("common.appearance")
      tabIndex: 0
      checked: subTabBar.currentIndex === 0
    }
    NTabButton {
      text: I18n.tr("common.monitors")
      tabIndex: 1
      checked: subTabBar.currentIndex === 1
    }
    // Last, so "settings openTab dock/1" still opens the monitors
    NTabButton {
      text: I18n.tr("panels.dock.apps-title")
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
    currentIndex: root.activeIndex

    AppearanceSubTab {
      feedback: root.feedback
    }
    MonitorsSubTab {}
    AppsSubTab {
      feedback: root.feedback
    }
  }
}
