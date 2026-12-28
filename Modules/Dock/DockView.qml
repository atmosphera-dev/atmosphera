pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import "../../Helpers/DockLayout.js" as DockLayout
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons

// Draws one dock along an edge of its own area and owns the pointer there. Every
// hit test asks the resting layout, which the pointer never changes; the entry
// under the pointer is the same one in the magnified layout.
Item {
  id: root

  // From DockModel.entries().
  property var entries: []
  property var activeWindow: null
  property var recentWindows: []
  property var launcherLook: null

  property string position: "bottom"
  property int wantedIconSize: 36
  property real maximumLength: 1000
  // The largest icon scale; 1 turns magnification off.
  property real peak: 1
  // Whether the hovered entry's name is shown inside this area.
  property bool inlineLabel: false
  // Keeps icons at rest and names hidden, for as long as a menu is open.
  property bool still: false
  property real backgroundOpacity: 1
  // Between the screen edge and the background. It belongs to the dock.
  property real edgeGap: 0
  // What something else takes from each end of the edge.
  property real startInset: 0
  property real endInset: 0

  signal activated(var entry, int button, Item item)
  signal menuRequested(var entry, Item item)
  signal backgroundPressed
  // `entry` was dragged to the place `target` has.
  signal moveRequested(var entry, var target)

  readonly property bool hovered: area.containsMouse
  readonly property bool dragging: dragId !== ""
  readonly property DockItem hoveredItem: hovered && !dragging && !still ? itemFor(entries[pointedIndex]) : null

  readonly property bool vertical: DockLayout.isVertical(position)
  readonly property int padding: Style.marginS
  readonly property real pixelRatio: QsWindow.window?.devicePixelRatio ?? Screen.devicePixelRatio
  readonly property var kinds: entries.map(entry => entry.kind)
  readonly property int iconSize: DockLayout.fitIconSize(wantedIconSize, kinds, maximumLength, peak, padding)
  readonly property int thickness: DockLayout.thickness(iconSize)
  // How far a magnified icon and its name reach from the screen edge at most,
  // whatever the dock shows.
  readonly property real depth: edgeGap + Math.max(DockLayout.thickness(wantedIconSize), DockLayout.edgePadding(wantedIconSize) + Math.ceil(wantedIconSize * peak)) + (inlineLabel ? Style.marginS + (vertical ? label.maximumWidth : label.implicitHeight) : 0)
  // The dock alone, for a host that is sized by it.
  readonly property int restLength: DockLayout.dockLength(kinds, iconSize, padding)

  readonly property rect backgroundRect: edgeRect(center + backgroundOffset, backgroundLength, edgeGap, thickness)
  // The background at rest, down to the screen edge.
  readonly property rect restRect: edgeRect(restStart - padding, restLength, 0, edgeGap + thickness)
  // Where the hovered icon and its neighbours reach past the background.
  readonly property rect hoverBand: {
    const band = hovered && amount > 0 ? DockLayout.hoverBand(rest, shown, cursor, iconSize) : null;
    return band ? edgeRect(restStart + band.start, band.length, edgeGap, DockLayout.edgePadding(iconSize) + band.height) : Qt.rect(0, 0, 0, 0);
  }

  // Positions along the dock are kept relative to the middle of the free span, so
  // they slide when the dock changes and not when its area does.
  readonly property real center: (startInset + (vertical ? height : width) - endInset) / 2
  readonly property var rest: DockLayout.restLayout(kinds, iconSize)
  readonly property real restStart: Math.round(center - rest.length / 2)
  readonly property var shown: DockLayout.magnify(rest, cursor, peak, amount, iconSize)

  property real pointer: 0
  readonly property real cursor: pointer - restStart
  // -1 beside the row, where only the background is.
  readonly property int pointedIndex: cursor >= 0 && cursor < rest.length ? DockLayout.cellAt(rest, cursor) : -1

  property real amount: peak > 1 && hovered && !dragging && !still ? 1 : 0
  Behavior on amount {
    NumberAnimation {
      duration: Style.animationFast
      easing.type: Easing.OutQuad
    }
  }
  readonly property bool resting: amount === 0

  property real backgroundOffset: settled(restStart + shown.start - padding)
  Behavior on backgroundOffset {
    enabled: root.resting
    Slide {}
  }
  property real backgroundLength: resting ? restLength : shown.length + 2 * padding
  Behavior on backgroundLength {
    enabled: root.resting
    Slide {}
  }

  // The entry being dragged, and where along its icon it was taken.
  property string dragId: ""
  property real grabFraction: 0
  readonly property int dragFrom: dragging ? indexOf(dragId) : -1
  readonly property int dropTo: {
    if (dragFrom < 0)
      return -1;
    const range = DockModel.dragRange(entries, dragFrom);
    return DockLayout.dropIndex(rest, cursor, range.first, range.last);
  }
  // As drawn: the others already make room for the dragged entry.
  readonly property var order: dragFrom < 0 ? entries : DockModel.moveRow(entries, dragFrom, dropTo)
  onEntriesChanged: {
    if (dragging && indexOf(dragId) < 0)
      dragId = "";
  }

  implicitWidth: vertical ? thickness : restLength
  implicitHeight: vertical ? restLength : thickness

  component Slide: NumberAnimation {
    duration: Style.animationFast
    easing.type: Easing.OutQuad
  }

  function edgeRect(start: real, length: real, distance: real, depth: real): rect {
    const place = DockLayout.edgeRect(position, width, height, start, length, distance, depth);
    return Qt.rect(place.x, place.y, place.width, place.height);
  }

  // Relative to the center, and on a device pixel while nothing is magnified.
  function settled(start: real): real {
    return (resting ? DockLayout.onPixel(start, pixelRatio) : start) - center;
  }

  // By id: icons change places a moment after the entries do.
  function itemFor(entry: var): DockItem {
    for (let i = 0; entry && i < icons.count; i++) {
      const item = icons.itemAt(i);
      if (item?.modelData === entry.id)
        return item;
    }
    return null;
  }

  function track(mouse: var): void {
    pointer = vertical ? mouse.y : mouse.x;
  }

  function indexOf(id: string): int {
    return entries.findIndex(entry => entry.id === id);
  }

  function startDrag(id: string, pressedAt: real): void {
    const place = itemFor(entries[indexOf(id)]).place;
    const start = vertical ? place.y : place.x, length = vertical ? place.height : place.width;
    grabFraction = Math.max(0, Math.min(1, (pressedAt - start) / length));
    dragId = id;
  }

  // Ends the drag before the order changes: both show the same row.
  function drop(): void {
    const entry = entries[dragFrom], target = entries[dropTo];
    dragId = "";
    if (entry && target && entry !== target)
      moveRequested(entry, target);
  }

  Rectangle {
    x: root.backgroundRect.x
    y: root.backgroundRect.y
    width: root.backgroundRect.width
    height: root.backgroundRect.height
    radius: Math.min(Style.radiusL, root.thickness / 2)
    color: Qt.alpha(AtmoColor.mSurface, root.backgroundOpacity)
    border.width: Style.borderS
    border.color: Qt.alpha(AtmoColor.mOutline, root.backgroundOpacity)
  }

  Repeater {
    id: icons
    // Ids, so an icon lives through every update of its entry.
    model: ScriptModel {
      values: root.entries.map(entry => entry.id)
    }

    delegate: DockItem {
      id: item
      required property string modelData
      required property int index
      readonly property int slot: root.order.findIndex(candidate => candidate.id === modelData)
      // Null while the row changes and only one of the layouts has the entry.
      readonly property var cell: {
        const rest = root.rest.cells[slot], shown = root.shown.cells[slot];
        return rest && shown ? {
                                 start: shown.start,
                                 length: shown.length,
                                 scale: shown.length / rest.length
                               } : null;
      }
      readonly property real targetLength: !cell ? root.iconSize : isDivider ? cell.length : cell.scale * root.iconSize
      property real shownLength: targetLength
      property real offset: lifted ? heldOffset() : cell ? root.settled(root.restStart + cell.start + (cell.length - targetLength) / 2) : 0
      readonly property rect place: root.edgeRect(root.center + offset, shownLength, root.edgeGap, root.thickness)

      // Under the pointer where it was taken, but never past the dock's ends.
      function heldOffset(): real {
        const start = root.pointer - root.grabFraction * root.iconSize;
        const first = root.restStart, last = root.restStart + root.rest.length - root.iconSize;
        return Math.max(first, Math.min(last, start)) - root.center;
      }

      Behavior on offset {
        enabled: root.resting && !item.lifted
        Slide {}
      }
      Behavior on shownLength {
        enabled: root.resting
        Slide {}
      }

      x: place.x
      y: place.y
      z: lifted ? 1 : 0
      width: place.width
      height: place.height

      entry: root.entries.find(candidate => candidate.id === modelData) ?? null
      position: root.position
      iconSize: root.iconSize
      peak: root.peak
      pixelRatio: root.pixelRatio
      shownSize: shownLength
      highlighted: root.hoveredItem === item
      lifted: root.dragId === modelData
      activeWindow: root.activeWindow
      recentWindows: root.recentWindows
      launcherLook: root.launcherLook
      onPressed: root.activated(entry, Qt.LeftButton, item)
    }
  }

  DockLabel {
    id: label
    readonly property DockItem target: root.inlineLabel && root.hoveredItem?.name ? root.hoveredItem : null
    readonly property real reach: root.vertical ? root.height : root.width
    readonly property real length: root.vertical ? height : width
    readonly property real middle: target ? root.center + target.offset + target.shownSize / 2 : 0
    readonly property rect place: root.edgeRect(Math.max(0, Math.min(reach - length, middle - length / 2)), length, root.edgeGap + Math.max(root.thickness, DockLayout.edgePadding(root.iconSize) + (target?.shownSize ?? 0)) + Style.marginS, root.vertical ? width : height)
    x: Math.round(place.x)
    y: Math.round(place.y)
    visible: target !== null
    text: target?.name ?? ""
  }

  MouseArea {
    id: area
    objectName: "dockPointer"
    property string pressedId: ""
    property real pressedAt: 0
    // Set once a press has done its work, so its release doesn't click as well.
    property bool spent: false

    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
    cursorShape: root.pointedIndex >= 0 && root.kinds[root.pointedIndex] !== "divider" ? Qt.PointingHandCursor : Qt.ArrowCursor

    onEntered: root.track({
                            x: mouseX,
                            y: mouseY
                          })
    onPressed: mouse => {
      root.track(mouse);
      pressedId = root.entries[root.pointedIndex]?.id ?? "";
      pressedAt = root.pointer;
      spent = false;
    }
    onPositionChanged: mouse => {
      root.track(mouse);
      if (!(pressedButtons & Qt.LeftButton) || spent || Math.abs(root.pointer - pressedAt) < Application.styleHints.startDragDistance)
        return;
      if (root.kinds[root.indexOf(pressedId)] === "app") {
        spent = true;
        root.startDrag(pressedId, pressedAt);
      }
    }
    onReleased: {
      if (root.dragging)
        root.drop();
    }
    onCanceled: root.dragId = ""
    onPressAndHold: {
      const entry = root.entries[root.indexOf(pressedId)];
      if (spent || !(pressedButtons & Qt.LeftButton) || !entry || entry.kind === "divider")
        return;
      spent = true;
      root.menuRequested(entry, root.itemFor(entry));
    }
    onClicked: mouse => {
      root.track(mouse);
      if (spent)
        return;
      const entry = root.entries[root.pointedIndex];
      if (!entry || entry.kind === "divider")
        root.backgroundPressed();
      else if (entry.id !== pressedId)
        return;
      else if (mouse.button === Qt.RightButton)
        root.menuRequested(entry, root.itemFor(entry));
      else
        root.activated(entry, mouse.button, root.itemFor(entry));
    }
  }
}
