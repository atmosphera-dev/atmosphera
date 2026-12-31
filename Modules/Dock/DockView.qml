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
  // IDs of the apps that have been started and have no window yet.
  property var startingApps: []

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
  // A right-click on the divider or beside the icons. `item` is the divider or the
  // nearest icon.
  signal dockMenuRequested(Item item)
  signal backgroundPressed
  // `entry` was dragged to the place `target` has. Keeping is for an app dropped
  // among the kept items; the divider as its target is the place after them.
  signal moveRequested(var entry, var target)
  signal keepRequested(var entry, var target)
  // `entry` was dragged out of the dock.
  signal removeRequested(var entry)

  readonly property bool hovered: area.containsMouse && !astray
  readonly property bool dragging: dragId !== ""
  readonly property DockItem hoveredItem: hovered && !dragging && !still ? itemFor(entries[pointedIndex]) : null
  readonly property DockItem namedItem: hoveredItem?.nameable ? hoveredItem : null
  // The dragged item while releasing it would remove it.
  readonly property DockItem removedItem: dragAction === "remove" ? itemFor(entries[dragFrom]) : null
  readonly property string removalText: I18n.tr(entries[dragFrom]?.kind === "separator" ? "actions.remove-separator" : "actions.remove-from-dock")

  readonly property bool vertical: DockLayout.isVertical(position)
  readonly property int padding: Style.marginS
  readonly property real pixelRatio: QsWindow.window?.devicePixelRatio ?? Screen.devicePixelRatio
  // The scale of the screen, for a host whose surface comes and goes: at a
  // fractional scale a new one starts with the next whole ratio. 0 if unknown.
  property real screenScale: 0
  readonly property var kinds: entries.map(entry => entry.kind)
  readonly property int iconSize: DockLayout.fitIconSize(wantedIconSize, kinds, maximumLength, peak, padding)
  readonly property int thickness: DockLayout.thickness(iconSize)
  // How far icons and a name reach from the screen edge at most, whatever the
  // dock shows.
  readonly property real depth: edgeGap + DockLayout.iconReach(wantedIconSize, peak) + (inlineLabel ? Style.marginS + (vertical ? label.maximumWidth : label.implicitHeight) : 0)
  // Whether every picture has been loaded, or can't be.
  readonly property bool picturesSettled: createdIcons >= entries.length && entries.every(entry => itemFor(entry)?.settled ?? false)
  // Counted because Repeater.itemAt() doesn't tell when an icon is created.
  property int createdIcons: 0
  // The dock alone, for a host that is sized by it.
  readonly property int restLength: DockLayout.dockLength(kinds, iconSize, padding)

  readonly property rect backgroundRect: edgeRect(center + backgroundOffset, backgroundLength, edgeGap, thickness)
  // The background at rest, down to the screen edge.
  readonly property rect restRect: edgeRect(restStart - padding, restLength, 0, edgeGap + thickness)
  // Where the hovered icon and its neighbours reach past the background.
  readonly property rect hoverBand: {
    // Not `shown`, which can still have the previous entries when `rest` changes
    const band = hovered && !dragging && amount > 0 ? DockLayout.hoverBand(rest, DockLayout.magnify(rest, cursor, peak, amount, iconSize), cursor, iconSize) : null;
    return band ? edgeRect(restStart + band.start, band.length, edgeGap, DockLayout.edgePadding(iconSize) + band.height) : Qt.rect(0, 0, 0, 0);
  }

  // Positions along the dock are kept relative to the middle of the free span, so
  // they slide when the dock changes and not when its area does.
  readonly property real center: (startInset + extent - endInset) / 2
  readonly property var rest: DockLayout.restLayout(kinds, iconSize)
  readonly property real restStart: Math.round(center - rest.length / 2)
  // The row as drawn: during a drag, what releasing the icon would make of it.
  readonly property var drawnEntries: dragging ? DockModel.dragPreview(entries, dragFrom, dropTo, dragAction, !fitsOutside) : entries
  readonly property var drawnKinds: drawnEntries.map(entry => entry.kind)
  readonly property var drawn: DockLayout.restLayout(drawnKinds, iconSize)
  readonly property real drawnStart: Math.round(center - drawn.length / 2)
  readonly property var shown: DockLayout.magnify(drawn, pointer - drawnStart, peak, amount, iconSize)

  // The pointer's place along the dock, and its distance from the screen edge.
  property real pointer: 0
  property real pointerDistance: 0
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

  property real backgroundOffset: settled(drawnStart + shown.start - padding)
  Behavior on backgroundOffset {
    enabled: root.resting
    Slide {}
  }
  property real backgroundLength: resting ? DockLayout.dockLength(drawnKinds, iconSize, padding) : shown.length + 2 * padding
  Behavior on backgroundLength {
    enabled: root.resting
    Slide {}
  }

  // The entry being dragged, and where it was taken, as parts of what is drawn.
  property string dragId: ""
  property real grab: 0
  property real grabDistance: 0
  readonly property int dragFrom: dragging ? indexOf(dragId) : -1
  readonly property int dropTo: {
    if (dragFrom < 0)
      return -1;
    const range = DockModel.dragRange(entries, dragFrom);
    // Its middle counts, not the pointer: an icon taken at its end would start out
    // nearer to a separator beside it than to its own place.
    return DockLayout.dropIndex(rest, DockLayout.heldMiddle(cursor, grab, restingSize(dragFrom)), range.first, range.last);
  }
  readonly property bool fitsOutside: DockLayout.fitsOutside(iconSize, surfaceDepth - label.room - edgeGap - thickness)
  readonly property bool away: dragging && DockLayout.isAway(pointer, pointerDistance, restStart - padding, restLength, edgeGap + thickness, iconSize)
  readonly property string dragAction: dragging ? DockModel.dropAction(entries, dragFrom, dropTo, away) : ""
  onEntriesChanged: {
    if (dragging && indexOf(dragId) < 0)
      endDrag();
  }
  // A drag ended beside the dock. The compositor says only later that the pointer
  // is no longer here; until then nothing under it is hovered.
  property bool astray: false

  implicitWidth: vertical ? thickness : restLength
  implicitHeight: vertical ? restLength : thickness

  component Slide: NumberAnimation {
    duration: Style.animationFast
    easing.type: Easing.OutQuad
  }

  // This area along the dock, and away from the screen edge.
  readonly property real extent: vertical ? height : width
  readonly property real surfaceDepth: vertical ? width : height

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
    pointerDistance = DockLayout.edgeDistance(position, width, height, mouse.x, mouse.y);
    astray = astray && besideDock();
  }

  function besideDock(): bool {
    return DockLayout.isAway(pointer, pointerDistance, restStart - padding, restLength, edgeGap + thickness, 0);
  }

  function indexOf(id: string): int {
    return entries.findIndex(entry => entry.id === id);
  }

  // How long the entry itself is, inside the cell of an icon.
  function restingSize(index: int): real {
    return kinds[index] === "separator" ? rest.cells[index].length : iconSize;
  }

  function startDrag(id: string, pressedAt: real, pressedDistance: real): void {
    const index = indexOf(id), item = itemFor(entries[index]);
    // The magnified icons have followed the pointer since the press. At rest the same
    // spot of the same icon was there.
    grab = DockLayout.grabbed(rest, index, pressedAt - restStart, restingSize(index));
    grabDistance = (pressedDistance - edgeGap - item.edgePadding) / item.shownDepth;
    dragId = id;
  }

  function endDrag(): void {
    dragId = "";
    astray = besideDock();
  }

  // Ends the drag before the entries change: both show the same row.
  function drop(): void {
    const entry = entries[dragFrom], target = entries[dropTo], action = dragAction;
    endDrag();
    if (action === "move")
      moveRequested(entry, target);
    else if (action === "keep")
      keepRequested(entry, target);
    else if (action === "remove")
      removeRequested(entry);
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
    onItemAdded: root.createdIcons++
    onItemRemoved: root.createdIcons--
    // Ids, so an icon lives through every update of its entry.
    model: ScriptModel {
      values: root.entries.map(entry => entry.id)
    }

    delegate: DockItem {
      id: item
      required property string modelData
      required property int index
      readonly property int slot: root.drawnEntries.findIndex(candidate => candidate.id === modelData)
      // Null while the row changes and only one of the layouts has the entry.
      readonly property var cell: {
        const rest = root.drawn.cells[slot], shown = root.shown.cells[slot];
        return rest && shown ? {
                                 start: shown.start,
                                 length: shown.length,
                                 scale: rest.length > 0 ? shown.length / rest.length : 1
                               } : null;
      }
      // A held line keeps its length while its cell is closed
      readonly property real targetLength: !cell ? root.iconSize : isLine ? (lifted ? root.restingSize(root.dragFrom) : cell.length) : cell.scale * root.iconSize
      property real shownLength: targetLength
      // A dragged icon stays under the pointer where it was taken, inside this area
      // and clear of the room for the name.
      property real offset: lifted ? DockLayout.heldStart(root.pointer, root.grab, shownLength, root.extent) - root.center : cell ? root.settled(root.drawnStart + cell.start + (cell.length - targetLength) / 2) : 0
      raise: lifted ? DockLayout.heldStart(root.pointerDistance, root.grabDistance, shownDepth, root.surfaceDepth - label.room) - root.edgeGap - edgePadding : 0
      readonly property rect place: root.edgeRect(root.center + offset, shownLength, root.edgeGap + raise, root.thickness)

      Behavior on offset {
        enabled: root.resting && !item.lifted
        Slide {}
      }
      Behavior on raise {
        enabled: !item.lifted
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
      screenScale: root.screenScale || root.pixelRatio
      shownSize: shownLength
      highlighted: root.hoveredItem === item
      lifted: root.dragId === modelData
      leaving: root.removedItem === item
      starting: isApp && root.startingApps.includes(appId)
      headroom: root.surfaceDepth - root.edgeGap - raise
      activeWindow: root.activeWindow
      recentWindows: root.recentWindows
      launcherLook: root.launcherLook
      onPressed: root.activated(entry, Qt.LeftButton, item)
    }
  }

  DockLabel {
    id: label
    readonly property DockItem target: root.inlineLabel ? root.removedItem ?? root.namedItem : null
    readonly property real length: root.vertical ? height : width
    // What it takes beyond an icon
    readonly property real room: root.inlineLabel ? Style.marginS + (root.vertical ? width : height) : 0
    readonly property real middle: target ? root.center + target.offset + target.shownSize / 2 : 0
    readonly property rect place: root.edgeRect(Math.max(0, Math.min(root.extent - length, middle - length / 2)), length, root.edgeGap + Math.max(root.thickness, target?.farSide ?? 0) + Style.marginS, root.vertical ? width : height)
    x: Math.round(place.x)
    y: Math.round(place.y)
    visible: target !== null
    // For the whole drag, so the room for it doesn't change on the way out
    text: root.dragging ? root.removalText : target?.name ?? ""
  }

  MouseArea {
    id: area
    objectName: "dockPointer"
    property string pressedId: ""
    property real pressedAt: 0
    property real pressedDistance: 0
    // Set once a press has done its work, so its release doesn't click as well.
    property bool spent: false

    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
    cursorShape: ({
                    app: Qt.PointingHandCursor,
                    launcher: Qt.PointingHandCursor,
                    separator: Qt.OpenHandCursor
                  })[root.kinds[root.pointedIndex]] ?? Qt.ArrowCursor

    onEntered: {
      root.astray = false;
      root.track({
                   x: mouseX,
                   y: mouseY
                 });
    }
    onPressed: mouse => {
      root.track(mouse);
      pressedId = root.entries[root.pointedIndex]?.id ?? "";
      pressedAt = root.pointer;
      pressedDistance = root.pointerDistance;
      spent = false;
    }
    onPositionChanged: mouse => {
      root.track(mouse);
      const travelled = Math.max(Math.abs(root.pointer - pressedAt), Math.abs(root.pointerDistance - pressedDistance));
      if (!(pressedButtons & Qt.LeftButton) || spent || travelled < Application.styleHints.startDragDistance)
        return;
      if (DockModel.isMovable(root.entries[root.indexOf(pressedId)])) {
        spent = true;
        root.startDrag(pressedId, pressedAt, pressedDistance);
      }
    }
    onReleased: {
      if (root.dragging)
        root.drop();
    }
    onCanceled: {
      if (root.dragging)
        root.endDrag();
    }
    onPressAndHold: mouse => {
      const entry = root.entries[root.indexOf(pressedId)];
      if (spent || !(pressedButtons & Qt.LeftButton) || !entry || entry.kind === "divider") {
        // However long it takes, it stays a click
        mouse.accepted = false;
        return;
      }
      spent = true;
      root.menuRequested(entry, root.itemFor(entry));
    }
    onClicked: mouse => {
      root.track(mouse);
      if (spent)
        return;
      const entry = root.entries[root.pointedIndex];
      if ((entry?.id ?? "") !== pressedId)
        return;
      if (mouse.button === Qt.RightButton) {
        if (!entry || entry.kind === "divider")
          root.dockMenuRequested(root.itemFor(root.entries[DockLayout.cellAt(root.rest, root.cursor)]));
        else
          root.menuRequested(entry, root.itemFor(entry));
      } else if (!entry || root.itemFor(entry).isLine)
        root.backgroundPressed();
      else
        root.activated(entry, mouse.button, root.itemFor(entry));
    }
  }
}
