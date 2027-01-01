pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FilePlaceLayout.js" as PlaceLayout
import qs.Commons
import qs.Services.Files
import qs.Widgets

NSidebarBox {
  id: root
  property var tooltipApi: null
  property Item popupBounds: root
  required property var browser
  required property real titleRowHeight
  property string title: ""
  property real titleTopMargin: Style.marginM
  readonly property real entryInset: entryMeasure.inset
  implicitWidth: 190 * Style.uiScaleRatio
  readonly property bool menuOpen: favorites.menuOpen
  readonly property bool dragging: favorites.dragging
  property string pendingVolume: ""
  property bool _volumeAction: false
  readonly property var standard: PlaceLayout.standardPlaces(FilePlaces.places)
  readonly property var recent: PlaceLayout.recentPlaces(FilePlaces.recentFolders, standard.concat(favorites.displayRows, FilePlaces.removable))
  readonly property int currentIndex: PlaceLayout.currentPlace(browser.currentPath, standard.concat(favorites.displayRows, FilePlaces.removable, recent))
  signal listingFocusRequested
  NSidebarEntry {
    id: entryMeasure
    visible: false
    Accessible.ignored: true
  }

  function focusedPlace() {
    var focused = root.Window.window?.activeFocusItem;
    for (var item = focused; item; item = item.parent) {
      if (item === root)
        return focused;
    }
    return null;
  }
  function relocate(target) {
    var focused = focusedPlace();
    parent = target;
    if (focused)
      Qt.callLater(() => focused.forceActiveFocus());
  }

  function cancelDrag() {
    favorites.cancelDrag();
  }
  function dismissMenu() {
    favorites.dismissMenu();
  }
  function ensureVisible(target) {
    var view = placeScroll.contentItem;
    if (view && view.contentY !== undefined) {
      var p = target.mapToItem(view, 0, 0);
      if (p.y < 0)
        view.contentY += p.y;
      else if (p.y + target.height > view.height)
        view.contentY += p.y + target.height - view.height;
    }
  }
  function focusFirstPlace() {
    var target = standardRepeater.itemAt(0);
    if (target) {
      ensureVisible(target);
      target.forceActiveFocus();
    } else
      listingFocusRequested();
  }
  function openVolume(entry) {
    if (entry.mounted)
      browser.navigate(entry.path);
    else {
      pendingVolume = entry.id;
      FileVolumes.mount(entry.id);
    }
  }
  function volumeAction(entry) {
    if (!entry.mounted) {
      openVolume(entry);
      return;
    }
    _volumeAction = true;
    if (entry.ejectable)
      FileVolumes.eject(entry.id);
    else
      FileVolumes.unmount(entry.id);
    if (!FileVolumes.busy) {
      _volumeAction = false;
      listingFocusRequested();
    }
  }
  function snapshot(target) {
    var result = favorites.snapshot(target), rows = [];
    for (var repeater of [standardRepeater, volumeRepeater, recentRepeater]) {
      for (var i = 0; i < repeater.count; i++) {
        var item = repeater.itemAt(i), r = item.mapToItem(target, 0, 0, item.width, item.height);
        rows.push(Object.assign({
                                  name: item.modelData.name,
                                  path: item.modelData.path,
                                  id: item.modelData.id || "",
                                  kind: item.modelData.kind,
                                  selected: item.selected,
                                  x: r.x,
                                  y: r.y,
                                  width: r.width,
                                  height: r.height,
                                  textTruncated: item.textTruncated === true
                                }, typeof item.geometry === "function" ? item.geometry(target) : {}));
      }
    }
    // Snapshot order follows the mounted groups, just like keyboard traversal.
    rows.splice(standardRepeater.count, 0, ...result.rows);
    var t = titleLabel.mapToItem(target, 0, 0, titleLabel.width, titleLabel.height);
    return Object.assign(result, {
                           favorites: FilePlaces.favorites,
                           clip: scrollClip(target),
                           busy: FilePlaces.editing || FileVolumes.busy,
                           rows: rows,
                           title: title,
                           titleGeometry: {
                             x: t.x,
                             y: t.y,
                             width: t.width,
                             height: t.height,
                             truncated: titleLabel.truncated,
                             accessibleName: titleLabel.Accessible.name
                           },
                           headingStyles: result.headingStyles.concat([deviceHeading, recentHeading].filter(h => h.visible).map(h => ({
                             color: String(h.color),
                             weight: h.font.weight
                           }))),
    headings: [result.heading, deviceHeading.visible ? deviceHeading.text : "", recentHeading.visible ? recentHeading.text : ""].filter(text => text !== "")
  });
}
function scrollClip(target) {
  var r = placeScroll.mapToItem(target, 0, 0, placeScroll.width, placeScroll.height);
  return {
    x: r.x,
    y: r.y,
    width: r.width,
    height: r.height
  };
}
Connections {
  target: FileVolumes
  function onMounted(id, path) {
    if (root.pendingVolume === id) {
      root.pendingVolume = "";
      root.browser.navigate(path);
      root.listingFocusRequested();
    }
  }
  function onBusyChanged() {
    if (FileVolumes.busy)
      return;
    if (root._volumeAction || (root.pendingVolume && FileVolumes.errorText))
      root.listingFocusRequested();
    root._volumeAction = false;
    if (FileVolumes.errorText)
      root.pendingVolume = "";
  }
}
Connections {
  target: root.browser
  function onNavigationRequested() {
    root.pendingVolume = "";
    root.cancelDrag();
  }
}
function recentRows() {
  var rows = [];
  for (var i = 0; i < recentRepeater.count; i++) {
    var item = recentRepeater.itemAt(i);
    if (item)
      rows.push({
                  name: item.text,
                  path: item.tooltipText
                });
  }
  return rows;
}

ColumnLayout {
  anchors.fill: parent
  spacing: 0
  NText {
    id: titleLabel
    Layout.fillWidth: true
    Layout.margins: Style.marginM
    Layout.leftMargin: Style.marginM + root.entryInset
    Layout.topMargin: root.titleTopMargin
    Layout.minimumHeight: root.titleRowHeight
    Layout.maximumHeight: root.titleRowHeight
    Layout.preferredHeight: root.titleRowHeight
    verticalAlignment: Text.AlignVCenter
    text: root.title
    elide: Text.ElideRight
    onTruncatedChanged: if (!truncated)
    titleTooltip.hide(titleLabel, titleLabel)
    wrapMode: Text.NoWrap
    font.weight: Style.fontWeightSemiBold
    Accessible.role: Accessible.StaticText
    Accessible.name: root.title
    HostTooltip {
      id: titleTooltip
      api: root.tooltipApi
    }
    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      acceptedButtons: Qt.NoButton
      onEntered: if (titleLabel.truncated)
      titleTooltip.show(titleLabel, root.title)
      onExited: titleTooltip.hide(titleLabel, titleLabel)
    }
  }
  ScrollView {
    id: placeScroll
    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.margins: Style.marginM
    contentWidth: availableWidth
    clip: true
    ScrollBar.vertical: ScrollBar {
      Accessible.name: I18n.tr("widgets.file-picker.scroll-places")
    }
    ScrollBar.horizontal: ScrollBar {
      Accessible.name: I18n.tr("widgets.file-picker.scroll-places")
    }
    ColumnLayout {
      width: parent.width
      spacing: Style.marginXS
      Repeater {
        id: standardRepeater
        model: root.standard
        FilePlaceButton {
          tooltipApi: root.tooltipApi
          required property var modelData
          required property int index
          Layout.fillWidth: true
          text: modelData.name
          icon: Icon[PlaceLayout.standardIconName(modelData)]
          tooltipText: modelData.path
          selected: root.currentIndex === index
          onClicked: root.browser.navigate(modelData.path)
        }
      }
      FileFavorites {
        id: favorites
        Layout.fillWidth: true
        tooltipApi: root.tooltipApi
        popupBounds: root.popupBounds
        rows: FilePlaces.favorites
        currentPath: root.browser.currentPath
        currentGroup: root.currentIndex >= root.standard.length && root.currentIndex < root.standard.length + displayRows.length
        canAdd: FilePlaces.canFavorite(root.browser.currentPath) && !FilePlaces.isFavorite(root.browser.currentPath) && !FilePlaces.editing
        editing: FilePlaces.editing
        loading: FilePlaces.loading
        add: () => FilePlaces.addFavorite(root.browser.currentPath)
        remove: path => FilePlaces.removeFavorite(path)
        move: (path, direction) => FilePlaces.moveFavorite(path, direction)
        moveBefore: (path, before) => FilePlaces.moveFavoriteBefore(path, before)
        navigate: path => root.browser.navigate(path)
        ensureVisible: item => root.ensureVisible(item)
        focusFallback: () => root.focusFirstPlace()
      }
      NText {
        Layout.fillWidth: true
        visible: FilePlaces.errorText !== ""
        text: FilePlaces.errorText
        color: AtmoColor.mError
        wrapMode: Text.Wrap
        pointSize: Style.fontSizeS
      }
      FilePlaceHeading {
        id: deviceHeading
        visible: FilePlaces.removable.length > 0
        text: I18n.tr("common.devices")
        Layout.leftMargin: root.entryInset
        Layout.topMargin: Style.marginL
      }
      Repeater {
        id: volumeRepeater
        model: FilePlaces.removable
        RowLayout {
          id: volumeRow
          required property var modelData
          required property int index
          readonly property bool selected: root.currentIndex === root.standard.length + favorites.displayRows.length + index
          Layout.fillWidth: true
          Layout.minimumHeight: Math.max(volumePlace.implicitHeight, volumeAction.implicitHeight)
          spacing: 0
          function geometry(target) {
            function rect(item) {
              var r = item.mapToItem(target, 0, 0, item.width, item.height);
              return {
                x: r.x,
                y: r.y,
                width: r.width,
                height: r.height,
                visible: item.visible
              };
            }
            return {
              mount: rect(volumePlace),
              action: rect(volumeAction),
              actionIcon: volumeAction.icon
            };
          }
          FilePlaceButton {
            id: volumePlace
            tooltipApi: root.tooltipApi
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            text: volumeRow.modelData.name
            tooltipText: volumeRow.modelData.mounted ? volumeRow.modelData.path : I18n.tr("widgets.file-picker.mount")
            icon: Icon.systemStorage
            selected: volumeRow.selected
            visible: !FileVolumes.busy
            onClicked: root.openVolume(volumeRow.modelData)
          }
          NSidebarEntry {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            visible: FileVolumes.busy
            text: volumeRow.modelData.name
            icon: Icon.systemStorage
            selected: volumeRow.selected
          }
          ChooserButton {
            id: volumeAction
            tooltipApi: root.tooltipApi
            Layout.alignment: Qt.AlignVCenter
            visible: !FileVolumes.busy
            icon: volumeRow.modelData.mounted ? Icon.filepickerEject : "plug-connected"
            tooltipText: I18n.tr(!volumeRow.modelData.mounted ? "widgets.file-picker.mount" : volumeRow.modelData.ejectable ? "widgets.file-picker.eject" : "widgets.file-picker.unmount") + " " + volumeRow.modelData.name
            onClicked: root.volumeAction(volumeRow.modelData)
          }
        }
      }
      NText {
        Layout.fillWidth: true
        visible: FileVolumes.busy || FileVolumes.errorText !== ""
        text: FileVolumes.errorText || I18n.tr("common.loading")
        color: FileVolumes.errorText ? AtmoColor.mError : AtmoColor.mOnSurface
        wrapMode: Text.Wrap
        pointSize: Style.fontSizeS
      }
      FilePlaceHeading {
        id: recentHeading
        visible: root.recent.length > 0
        text: I18n.tr("widgets.file-picker.recent")
        Layout.leftMargin: root.entryInset
        Layout.topMargin: Style.marginL
      }
      Repeater {
        id: recentRepeater
        model: root.recent
        FilePlaceButton {
          tooltipApi: root.tooltipApi
          required property var modelData
          required property int index
          Layout.fillWidth: true
          text: modelData.name
          icon: Icon.clock
          tooltipText: modelData.path
          selected: root.currentIndex === root.standard.length + favorites.displayRows.length + FilePlaces.removable.length + index
          onClicked: root.browser.navigate(modelData.path)
        }
      }
    }
  }
}
}
