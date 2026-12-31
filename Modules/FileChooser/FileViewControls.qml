import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: root
  property Item popupBounds: Overlay.overlay
  property var tooltipApi: null
  required property var request
  readonly property var settings: request.viewSettings
  readonly property bool valuesFit: !sortMenu.valueElided
  readonly property bool sortOpen: sortMenu.popup.visible
  spacing: Style.marginS

  function controls(target) {
    return [grid, compact, details, zoomOut, slider, zoomIn, sortMenu, reverseSort, thumbnails, hidden].filter(item => item.visible).map(item => {
      var r = item.mapToItem(target, 0, 0, item.width, item.height);
      return {
        name: item.Accessible.name,
        row: item === zoomOut || item === zoomIn ? "size" : item === reverseSort ? "sort" : item.parent.objectName || item.Accessible.name,
        x: r.x,
        y: r.y,
        width: r.width,
        height: r.height
      };
    }).concat(sortMenu.popupGeometry(target));
  }
  function focusLayout() {
    var layouts = {
      grid: grid,
      compact: compact,
      list: details
    };
    layouts[request.viewMode].forceActiveFocus();
  }
  function dismissSort() {
    if (!sortMenu.popup.visible)
      return false;
    sortMenu.popup.close();
    sortMenu.forceActiveFocus();
    return true;
  }
  RowLayout {
    objectName: "layout"
    Layout.fillWidth: true
    spacing: Style.marginXS
    ChooserButton {
      id: grid
      tooltipApi: root.tooltipApi
      Layout.fillWidth: true
      icon: Icon.filepickerLayoutGrid
      text: I18n.tr("widgets.file-picker.grid-view")
      Accessible.checkable: true
      Accessible.checked: root.request.viewMode === "grid"
      textColor: Accessible.checked ? AtmoColor.mPrimary : AtmoColor.mOnSurface
      onClicked: root.request.viewMode = "grid"
    }
    ChooserButton {
      id: compact
      tooltipApi: root.tooltipApi
      Layout.fillWidth: true
      icon: "columns-3"
      text: I18n.tr("widgets.file-picker.compact-view")
      Accessible.checkable: true
      Accessible.checked: root.request.viewMode === "compact"
      textColor: Accessible.checked ? AtmoColor.mPrimary : AtmoColor.mOnSurface
      onClicked: root.request.viewMode = "compact"
    }
    ChooserButton {
      id: details
      tooltipApi: root.tooltipApi
      Layout.fillWidth: true
      icon: Icon.filepickerList
      text: I18n.tr("widgets.file-picker.list-view")
      Accessible.checkable: true
      Accessible.checked: root.request.viewMode === "list"
      textColor: Accessible.checked ? AtmoColor.mPrimary : AtmoColor.mOnSurface
      onClicked: root.request.viewMode = "list"
    }
  }
  RowLayout {
    objectName: "size"
    Layout.fillWidth: true
    spacing: Style.marginS
    NText {
      text: I18n.tr("widgets.file-picker.size")
      pointSize: Style.fontSizeM
    }
    Item {
      Layout.preferredWidth: zoomOut.implicitHeight
      Layout.preferredHeight: zoomOut.implicitHeight
      ChooserButton {
        id: zoomOut
        anchors.fill: parent
        tooltipApi: root.tooltipApi
        icon: "zoom-out"
        tooltipText: I18n.tr("widgets.file-picker.zoom-out")
        visible: root.settings.zoom > 0
        onClicked: root.settings.zoomBy(-1)
      }
    }
    ChooserSlider {
      id: slider
      tooltipApi: root.tooltipApi
      Layout.fillWidth: true
      Layout.minimumWidth: 150 * Style.uiScaleRatio
      Accessible.name: I18n.tr("widgets.file-picker.zoom")
      from: 0
      to: 6
      stepSize: 1
      value: root.settings.zoom
      onMoved: root.settings.setZoom(value)
      Keys.onPressed: event => {
        if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
          root.settings.setZoom(event.key === Qt.Key_Home ? 0 : 6);
          event.accepted = true;
        } else
          event.accepted = false;
      }
    }
    Item {
      Layout.preferredWidth: zoomIn.implicitHeight
      Layout.preferredHeight: zoomIn.implicitHeight
      ChooserButton {
        id: zoomIn
        anchors.fill: parent
        tooltipApi: root.tooltipApi
        icon: "zoom-in"
        tooltipText: I18n.tr("widgets.file-picker.zoom-in")
        visible: root.settings.zoom < 6
        onClicked: root.settings.zoomBy(1)
      }
    }
  }
  Rectangle {
    Layout.fillWidth: true
    implicitHeight: Style.borderS
    color: AtmoColor.mOutline
  }
  RowLayout {
    objectName: "sort"
    Layout.fillWidth: true
    spacing: Style.marginS
    NText {
      text: I18n.tr("widgets.file-picker.sort-by")
      pointSize: Style.fontSizeM
    }
    ChooserComboBox {
      id: sortMenu
      popupBounds: root.popupBounds
      Layout.fillWidth: true
      Layout.minimumWidth: compactWidth
      accessibleName: I18n.tr("widgets.file-picker.sort-by")
      model: [
        {
          key: "name",
          name: I18n.tr("widgets.file-picker.name")
        },
        {
          key: "size",
          name: I18n.tr("widgets.file-picker.size")
        },
        {
          key: "type",
          name: I18n.tr("widgets.file-picker.type")
        },
        {
          key: "modified",
          name: I18n.tr("widgets.file-picker.modified")
        }
      ]
      currentKey: root.request.browser.sortKey
      onSelected: key => root.request.browser.sortKey = key
    }
    Item {
      Layout.preferredWidth: reverseSort.implicitHeight
      Layout.preferredHeight: reverseSort.implicitHeight
      Layout.fillHeight: true
      anchors.alignWhenCentered: false
      ChooserButton {
        id: reverseSort
        anchors.centerIn: parent
        anchors.alignWhenCentered: false
        icon: root.request.browser.sortDescending ? "sort-descending" : "sort-ascending"
        tooltipApi: root.tooltipApi
        tooltipText: I18n.tr("widgets.file-picker.reverse-sort")
        onClicked: root.request.browser.sortDescending = !root.request.browser.sortDescending
      }
    }
  }
  Rectangle {
    Layout.fillWidth: true
    implicitHeight: Style.borderS
    color: AtmoColor.mOutline
  }
  ChooserCheckBox {
    id: thumbnails
    Layout.fillWidth: true
    accessibleName: I18n.tr("widgets.file-picker.thumbnails")
    label: accessibleName
    checked: root.settings.thumbnails
    onToggled: value => root.settings.thumbnails = value
  }
  ChooserCheckBox {
    id: hidden
    Layout.fillWidth: true
    accessibleName: I18n.tr("widgets.file-picker.show-hidden")
    label: accessibleName
    checked: root.request.browser.showHidden
    onToggled: value => root.request.browser.showHidden = value
  }
}
