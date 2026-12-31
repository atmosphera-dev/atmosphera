import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: root
  property var feedback: null
  property NScrollView viewport: null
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
      text: I18n.tr("common.info")
      tabIndex: 0
      checked: subTabBar.currentIndex === 0
    }
    NTabButton {
      text: I18n.tr("common.changelog")
      tabIndex: 1
      checked: subTabBar.currentIndex === 1
    }
  }

  Item {
    Layout.fillWidth: true
    Layout.preferredHeight: Style.marginL
  }

  NTabView {
    id: tabView
    currentIndex: root.activeIndex

    VersionSubTab {
      feedback: root.feedback
    }
    ChangelogSubTab {
      viewport: root.viewport
    }
  }
}
