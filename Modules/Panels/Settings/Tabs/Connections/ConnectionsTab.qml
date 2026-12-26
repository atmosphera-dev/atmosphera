import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Services.Networking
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
      text: I18n.tr("common.wifi")
      tabIndex: 0
      checked: subTabBar.currentIndex === 0
    }
    NTabButton {
      text: I18n.tr("common.bluetooth")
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

    WifiSubTab {
      feedback: root.feedback
    }
    BluetoothSubTab {
      feedback: root.feedback
    }
  }
}
