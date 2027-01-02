pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FilePlaceLayout.js" as PlaceLayout
import qs.Commons
import qs.Services.Files
import qs.Widgets

ColumnLayout {
  id: root
  property var tooltipApi: null
  property Item popupBounds: Overlay.overlay
  required property var rows
  required property string currentPath
  required property bool currentGroup
  required property bool canAdd
  required property bool editing
  required property bool loading
  required property var add
  required property var remove
  required property var move
  required property var moveBefore
  required property var navigate
  required property var ensureVisible
  required property var focusFallback
  readonly property var displayRows: dragging ? _dragFavorites : rows
  readonly property bool dragging: _dragPath !== ""
  readonly property bool menuOpen: favoriteMenu.visible
  readonly property int currentIndex: currentGroup ? PlaceLayout.currentPlace(currentPath, displayRows) : -1
  NSidebarEntry {
    id: entryMeasure
    visible: false
    Accessible.ignored: true
  }
  property string _dragPath: ""
  property var _dragFavorites: []
  property var _dragRows: []
  property var _landing: ({
                            valid: false,
                            before: null,
                            index: -1,
                            changed: false
                          })
  property string _focusPath: ""
  property string _focusNeighbor: ""
  property bool _focusPending: false
  property string _focusedPath: ""
  spacing: Style.marginXS
  visible: displayRows.length > 0 || canAdd
  FileCallQueue {
    id: calls
  }
  onRowsChanged: calls.enqueue(restorePlaceFocus)
  onLoadingChanged: {
    if (loading && _focusedPath)
      prepareFocus(_focusedPath);
    else if (!loading)
      calls.enqueue(restorePlaceFocus);
  }

  function startDrag(path) {
    if (editing)
      return;
    favoriteMenu.close();
    // Keep the pressed delegate alive when a refreshed array arrives mid-drag.
    _dragFavorites = rows;
    var geometry = [];
    for (var i = 0; i < favoriteRepeater.count; i++) {
      var item = favoriteRepeater.itemAt(i), point = item.mapToItem(favoritesGroup, 0, 0);
      geometry.push({
                      path: item.modelData.path,
                      y: point.y,
                      height: item.height
                    });
    }
    _dragRows = geometry;
    _dragPath = path;
  }
  function updateDrag(item, position) {
    if (!dragging)
      return;
    var p = item.mapToItem(favoritesGroup, position.x, position.y);
    _landing = PlaceLayout.favoriteLanding(_dragRows, _dragPath, p.x, p.y, favoritesGroup.width, favoritesGroup.height);
  }
  function cancelDrag() {
    if (!dragging)
      return;
    prepareFocus(_dragPath);
    _dragPath = "";
    _dragFavorites = [];
    _dragRows = [];
    _landing = {
      valid: false,
      before: null,
      index: -1,
      changed: false
    };
    calls.enqueue(restorePlaceFocus);
  }
  function finishDrag(item, position) {
    if (!dragging)
      return;
    updateDrag(item, position);
    var path = _dragPath, landing = _landing;
    cancelDrag();
    if (landing.valid && landing.changed)
      moveBefore(path, landing.before);
  }
  function prepareFocus(path) {
    _focusPath = path;
    var index = rows.findIndex(entry => entry.path === path);
    _focusNeighbor = (rows[index + 1] || rows[index - 1] || {}).path || "";
    _focusPending = true;
  }
  function trackFocus(path, focused) {
    if (focused)
      _focusedPath = path;
    else if (_focusedPath === path)
      _focusedPath = "";
  }
  function restorePlaceFocus() {
    if (!_focusPending || loading || dragging || menuOpen)
      return;
    _focusPending = false;
    if (hasOutsideFocus())
      return;
    var target = null;
    for (var path of [_focusPath, _focusNeighbor]) {
      for (var i = 0; i < favoriteRepeater.count && !target; i++) {
        var item = favoriteRepeater.itemAt(i);
        if (item && item.modelData.path === path)
          target = item;
      }
    }
    if (!target && addFavorite.visible)
      target = addFavorite;
    if (target) {
      ensureVisible(target);
      target.forceActiveFocus();
    } else
      focusFallback();
  }
  function hasOutsideFocus() {
    var focused = root.Window.window?.activeFocusItem, control = false;
    for (var item = focused; item; item = item.parent) {
      if (item === root)
        return false;
      control = control || item.activeFocusOnTab;
    }
    // Losing a rebuilt row can leave focus on the window's content item.
    // A newer focusable control is the user's new intent, not a lost row.
    return control;
  }
  function dismissMenu() {
    favoriteMenu.close();
  }
  function snapshot(target) {
    var geometry = [];
    for (var i = 0; i < favoriteRepeater.count; i++) {
      var item = favoriteRepeater.itemAt(i), r = item.mapToItem(target, 0, 0, item.width, item.height);
      geometry.push({
                      name: item.modelData.name,
                      path: item.modelData.path,
                      kind: item.modelData.kind,
                      selected: item.selected,
                      x: r.x,
                      y: r.y,
                      width: r.width,
                      height: r.height
                    });
    }
    return {
      rows: geometry,
      marks: landingMarks(target),
      dragging: dragging,
      landing: _landing,
      menu: favoriteMenu.state(target),
      headingHeight: heading.parent.height,
      headingStyles: heading.visible ? [
                                         {
                                           color: String(heading.color),
                                           weight: heading.font.weight
                                         }
                                       ] : [],
      heading: heading.visible ? heading.text : ""
    };
  }
  function addCurrent() {
    prepareFocus(currentPath);
    add();
  }
  function landingMarks(target) {
    var marks = [];
    for (var i = 0; i <= favoriteRepeater.count; i++) {
      var item = i === favoriteRepeater.count ? endMark : favoriteRepeater.itemAt(i).children.find(child => child.objectName === "landingMark");
      if (!item || !item.visible)
        continue;
      var r = item.mapToItem(target, 0, 0, item.width, item.height);
      marks.push({
                   x: r.x,
                   y: r.y,
                   width: r.width,
                   height: r.height,
                   localY: item.y
                 });
    }
    return marks;
  }
  function editFavorite(item, entry, index) {
    prepareFocus(entry.path);
    favoriteMenu.entries = [
          {
            key: "remove",
            name: I18n.tr("widgets.file-picker.remove-favorite"),
            path: entry.path
          }
        ].concat(index > 0 ? [
                               {
                                 key: "up",
                                 name: I18n.tr("widgets.file-picker.move-up"),
                                 path: entry.path
                               }
                             ] : []).concat(index < rows.length - 1 ? [
                                                                        {
                                                                          key: "down",
                                                                          name: I18n.tr("widgets.file-picker.move-down"),
                                                                          path: entry.path
                                                                        }
                                                                      ] : []);
    favoriteMenu.anchorPosition = item.mapToItem(root, 0, item.height);
    favoriteMenu.open();
  }
  ChooserMenu {
    id: favoriteMenu
    opensAtPoint: true
    tooltipApi: root.tooltipApi
    popupBounds: root.popupBounds
    title: I18n.tr("widgets.file-picker.favorites")
    onClosed: calls.enqueue(root.restorePlaceFocus)
    onTriggered: entry => {
      if (entry.key === "remove")
        root.remove(entry.path);
      else
        root.move(entry.path, entry.key === "up" ? -1 : 1);
    }
  }
  RowLayout {
    Layout.fillWidth: true
    Layout.topMargin: Style.marginS
    visible: root.displayRows.length > 0 || (root.canAdd && !root.dragging)
    FilePlaceHeading {
      id: heading
      Layout.fillWidth: true
      Layout.leftMargin: entryMeasure.inset
      text: I18n.tr("widgets.file-picker.favorites")
    }
    ChooserButton {
      id: addFavorite
      tooltipApi: root.tooltipApi
      icon: Icon.add
      tooltipText: I18n.tr("widgets.file-picker.add-favorite")
      visible: root.canAdd && !root.dragging
      onClicked: root.addCurrent()
    }
  }
  Item {
    id: favoritesGroup
    readonly property real edgeMargin: Math.ceil((Style.marginXS + Style.borderM) / 2)
    Layout.fillWidth: true
    implicitHeight: favoritesColumn.implicitHeight + 2 * edgeMargin
    ColumnLayout {
      id: favoritesColumn
      y: favoritesGroup.edgeMargin
      width: parent.width
      spacing: Style.marginXS
      Repeater {
        id: favoriteRepeater
        model: root.displayRows
        FilePlaceButton {
          id: favorite
          tooltipApi: root.tooltipApi
          required property var modelData
          required property int index
          Layout.fillWidth: true
          text: modelData.name
          icon: Icon.star
          tooltipText: modelData.path
          selected: root.currentIndex === index
          onActiveFocusChanged: root.trackFocus(modelData.path, activeFocus)
          reorderEnabled: !root.editing || root.dragging
          onDragStarted: root.startDrag(modelData.path)
          onDragMoved: position => root.updateDrag(favorite, position)
          onDragFinished: position => root.finishDrag(favorite, position)
          onDragCancelled: root.cancelDrag()
          Rectangle {
            objectName: "landingMark"
            y: Math.round(-Style.marginXS / 2 - height / 2)
            width: parent.width
            height: Style.borderM
            color: AtmoColor.mPrimary
            visible: root.dragging && root._landing.valid && root._landing.index === favorite.index
          }
          onClicked: root.navigate(modelData.path)
          onContextRequested: if (!root.editing && !root.dragging)
                                root.editFavorite(favorite, modelData, index)
        }
      }
    }
    Rectangle {
      id: endMark
      y: Math.round(favoritesColumn.y + favoritesColumn.height + Style.marginXS / 2 - height / 2)
      width: parent.width
      height: Style.borderM
      color: AtmoColor.mPrimary
      visible: root.dragging && root._landing.valid && root._landing.before === null
    }
  }
}
